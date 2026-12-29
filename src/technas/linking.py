"""``technas.linking``: one person, one account, on every channel of your bot. Nothing to store yourself.

A person who writes to your bot on WhatsApp and on Telegram is two people for your code, until they link the two
themselves. Your bot proposes it; Technas does the rest::

    from technas.bot import Bot, Channel, Context, Message, Reply

    bot = Bot("english_level", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
    bot.link_accounts()

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if message.text == "link my accounts" and ctx.account.propose_link():
            return Reply.text("Here is how:")                     # Technas sends the code right after
        if message.text == "unlink":
            ctx.account.unlink()
            return Reply.text("Done.")
        if ctx.account.linked:
            return Reply.text(f"Same account everywhere: {ctx.account.id}")
        return Reply.text("Hello!")

What the person lives: they receive a short code here, write it to the same bot on the other channel, and confirm there.
Every channel of the account is told, and can cancel for 24 hours. These messages are written and sent by Technas: your code never
sees the link code.

What Technas guarantees:

- the code works once, for 10 minutes, on another channel than the one that gave it, five tries per hour; a wrong code
  gets the same answer whatever is wrong with it;
- a channel belongs to one account at a time, and an account has one conversation per channel;
- a channel linked less than 24 hours ago can only remove itself; « it wasn't me » also removes what came in through the channel
  it cancels;
- after 90 days without a word from a channel, its link sleeps: a new code brings it back;
- the link is yours alone: another customer's bot sees another id, or nothing;
- your bot receives ``ctx.account.id`` and the names of the channels, never the number or the id of the other one.

What it does NOT do: ``ctx.profile`` and ``ctx.state`` stay those of each channel. The credits of ``bot.credits`` do
become one balance, 24 hours after the link (``technas.credits.AccountBalance``, 0.92.0).

Technas opens it bot by bot: until then ``ctx.account.available`` is False and ``propose_link()`` answers False. Play the
whole journey on your machine with ``bot.test_linking()``: this module is for your tests, it does not travel with the bot
(``AccountLink`` and ``LinkingError`` are in ``technas.bot``).
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from .bot import _WRITTEN, _test_person, AccountChange, AccountChangeKind, AccountLink, Channel, LinkingError

__all__ = ["LinkAnswer", "LinkingStep", "LinkingRehearsal"]

_PROPOSE, _MANAGE, _UNLINK, _UNLINK_ALL = "proposer", "gerer", "delier", "delier_tout"


# ── The whole journey, on your machine ───────────────────────────────────────────────────────

class LinkAnswer(str, Enum):
    """What Technas said to the person at this step of ``bot.test_linking()``."""

    CODE_SENT = "code_sent"
    #: Technas asks to confirm, here: the code was right, or another channel is about to leave.
    ASKED = "asked"
    LINKED = "linked"
    REFUSED = "refused"
    #: Unknown, already used, too old, or written on the channel that gave it: always the same answer.
    INVALID_CODE = "invalid_code"
    TOO_MANY_TRIES = "too_many_tries"
    #: The account already has another conversation on that channel.
    CHANNEL_TAKEN = "channel_taken"
    #: Each side already has its own account: accounts never merge.
    TWO_ACCOUNTS = "two_accounts"
    ALREADY_LINKED = "already_linked"
    #: The button is no longer worth anything (used, too old, or not for this person).
    EXPIRED = "expired"
    UNLINKED = "unlinked"
    NOT_LINKED = "not_linked"
    #: This channel joined the account less than 24 hours ago: until then it can only remove itself.
    TOO_RECENT = "too_recent"
    CANCELLED = "cancelled"
    #: The screen of ``ctx.account.manage()``: ``step.channels`` are those it lists.
    MENU = "menu"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class LinkingStep:
    """One step of ``bot.test_linking()``."""

    #: What your bot answered (a ``Turn``), or None when Technas answered in its place (a code, a button).
    turn: Any = None
    #: What Technas said, or None when it said nothing.
    answer: Optional[LinkAnswer] = None
    #: The code Technas gave (``"K7F2-9QXM"``), to write on the other channel.
    code: Optional[str] = None
    #: Who joined or left, one per conversation, each already given to your ``@bot.on_account_change``.
    changes: Tuple[AccountChange, ...] = ()
    #: The channels the screen lists, or those about to leave when Technas asks to confirm.
    channels: Tuple[Any, ...] = ()


_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE = re.compile(rf"^([{_ALPHABET}]{{4}})\s*([-\u2010-\u2015 ]?)\s*([{_ALPHABET}]{{4}})$")
_IN_A_SENTENCE = re.compile(rf"(?<![A-Z0-9])([{_ALPHABET}]{{4}})[-\u2010-\u2015]([{_ALPHABET}]{{4}})(?![A-Z0-9])")
_LINK_SLEEPS = 90 * 86_400
_CODE_SECONDS, _CANCEL_SECONDS, _TRIES_SECONDS, _TRIES = 600, 86_400, 3_600, 5
_Who = Tuple[str, str]          # (person, channel)


class LinkingRehearsal:
    """``bot.test_linking()``: people who write to your bot on several channels, with Technas played here, in memory::

        play = bot.test_linking()
        code = play.write("link my accounts", on=Channel.WHATSAPP).code
        assert play.write(code, on=Channel.TELEGRAM).answer is LinkAnswer.ASKED
        assert play.confirm(on=Channel.TELEGRAM).answer is LinkAnswer.LINKED
        assert play.account(on=Channel.WHATSAPP).id == play.account(on=Channel.TELEGRAM).id

    ``person="someone else"`` on any method is another person. Each conversation keeps its own ``ctx.state`` and
    ``ctx.profile`` from one message to the next, as in production."""

    def __init__(self, bot: Any) -> None:
        self._bot = bot
        self._now = 0.0
        self._people: List[str] = []
        self._memory: Dict[_Who, Tuple[Any, Any]] = {}
        self._codes: Dict[str, Tuple[_Who, float]] = {}
        self._waiting: Dict[_Who, Tuple[_Who, float, str]] = {}
        self._leaving: Dict[_Who, Tuple[str, List[str], float]] = {}
        self._account_of: Dict[_Who, str] = {}
        self._manages: Dict[_Who, float] = {}                   # from when it may remove another channel
        self._seen: Dict[_Who, float] = {}
        self._entries: List[Dict[str, Any]] = []                # every link made: who joined, through whom, who may cancel
        self._tries: Dict[_Who, Tuple[int, float]] = {}

    # ── What people do ──

    def write(self, text: str, *, on: Any = "whatsapp", person: str = "me") -> LinkingStep:
        """The person writes. A link code is read by Technas; anything else goes to your bot."""
        who = self._who(person, on)
        if self._account_of.get(who) and self._asleep(who):
            del self._account_of[who]
        self._seen[who] = self._now
        clean = (text or "").strip().strip("*").upper()
        read = _CODE.match(clean)
        inside = _IN_A_SENTENCE.search(clean) if not read and len(clean) <= 80 else None
        code = read.group(1) + read.group(3) if read else inside.group(1) + inside.group(2) if inside else ""
        if any(c.isdigit() for c in code) and any(c.isalpha() for c in code):
            answer = self._try(who, code, bool(read) and read.group(2) not in ("", " "))
            if answer is not None:
                return LinkingStep(answer=answer)
        state, profile = self._memory.get(who, (None, None))
        turn = self._bot.test_message(text, channel=who[1], sender=self._sender(who), state=state, profile=profile,
                                      account=self._wire(who))
        self._memory[who] = (turn.state, turn.profile)
        asked = turn.wire.get("liaison")
        if asked == _PROPOSE:
            return LinkingStep(turn, LinkAnswer.CODE_SENT, self._new_code(who))
        if asked == _MANAGE:
            return LinkingStep(turn, LinkAnswer.MENU, channels=self.account(on=on, person=person).channels)
        if asked == _UNLINK_ALL:
            return self._ask_to_leave(who, None, turn)
        if asked and asked.startswith(_UNLINK):
            channel = asked.partition(":")[2]
            return self._ask_to_leave(who, channel, turn) if channel not in ("", who[1]) else self._leave(who, turn)
        return LinkingStep(turn)

    # The three buttons of the screen of ``ctx.account.manage()``.

    def link_another(self, *, on: Any, person: str = "me") -> LinkingStep:
        """« Link another », in the screen."""
        return LinkingStep(answer=LinkAnswer.CODE_SENT, code=self._new_code(self._who(person, on)))

    def unlink(self, channel: Any, *, on: Any, person: str = "me") -> LinkingStep:
        """« Unlink » in front of ``channel``, in the screen: Technas asks to confirm, even for the channel you are on."""
        return self._ask_to_leave(self._who(person, on), str(getattr(channel, "value", channel)))

    def unlink_all(self, *, on: Any, person: str = "me") -> LinkingStep:
        """« Unlink all », in the screen: every other channel."""
        return self._ask_to_leave(self._who(person, on), None)

    def confirm(self, *, on: Any, person: str = "me") -> LinkingStep:
        """The person accepts what Technas just asked on this channel: to link, or to unlink."""
        who = self._who(person, on)
        if who in self._leaving:
            return self._let_go(who)
        first, until, way = self._waiting.pop(who, (who, 0.0, ""))
        if until <= self._now:
            return LinkingStep(answer=LinkAnswer.EXPIRED)
        a, b = self._account_of.get(first), self._account_of.get(who)
        if a and b:
            return LinkingStep(answer=LinkAnswer.ALREADY_LINKED if a == b else LinkAnswer.TWO_ACCOUNTS)
        if way != self._way(first, who):                # who joins whom changed since the question
            return LinkingStep(answer=LinkAnswer.EXPIRED)
        account = a or b or "acc_" + secrets.token_hex(12)
        joining, through = (who, first) if a or not b else (first, who)
        if any(one[1] == joining[1] for one, its in self._account_of.items() if its == account):
            return LinkingStep(answer=LinkAnswer.CHANNEL_TAKEN)
        joined = [one for one in (first, who) if one not in self._account_of]
        if not a and not b:
            self._manages[first] = self._now
        self._account_of[first] = self._account_of[who] = account
        self._seen[first] = self._seen[who] = self._now
        self._manages[joining] = self._now + _CANCEL_SECONDS
        may = {one for one, its in self._account_of.items() if its == account and self._manages[one] <= self._now}
        self._entries.append({"account": account, "who": joining, "through": through, "at": self._now, "open": True,
                              "may": may | {through} | ({joining} if joining == first else set())})
        return LinkingStep(answer=LinkAnswer.LINKED, changes=self._tell(AccountChangeKind.LINKED, account, joined))

    def refuse(self, *, on: Any, person: str = "me") -> LinkingStep:
        """The person refuses what Technas just asked on this channel: nothing changes, a code no longer works."""
        who = self._who(person, on)
        until = self._leaving.pop(who)[2] if who in self._leaving else self._waiting.pop(who, (who, 0.0, ""))[1]
        return LinkingStep(answer=LinkAnswer.REFUSED if until > self._now else LinkAnswer.EXPIRED)

    def not_me(self, *, on: Any, person: str = "me", joined: Any = None) -> LinkingStep:
        """« It wasn't me », on a channel Technas told: the link is undone, for 24 hours after it was made, with everything that
        came in through it. ``joined``: the channel that joined (each one has its own button), else the last one."""
        who, wanted = self._who(person, on), str(getattr(joined, "value", joined) or "")
        entry = next((one for one in reversed(self._entries) if one["open"] and who in one["may"]
                      and one["at"] + _CANCEL_SECONDS > self._now and wanted in ("", one["who"][1])), None)
        if entry is None:
            return LinkingStep(answer=LinkAnswer.EXPIRED)
        entry["open"], account, out = False, entry["account"], [entry["who"]]
        for later in self._entries[self._entries.index(entry) + 1:]:
            if later["account"] == account and later["through"] in out and later["who"] not in out + [who]:
                out.append(later["who"])
        gone = [one for one in out if self._account_of.get(one) == account]
        for one in gone:
            del self._account_of[one]
        changes = self._tell(AccountChangeKind.CANCELLED, account, gone)
        there = [one[1] for one, its in self._account_of.items() if its == account]
        if who not in out and who not in self._account_of and who[1] not in there:      # it had left: its account is back
            self._account_of[who], self._manages[who], self._seen[who] = account, self._now, self._now
            changes += self._tell(AccountChangeKind.LINKED, account, [who])
        return LinkingStep(answer=LinkAnswer.CANCELLED if changes else LinkAnswer.EXPIRED, changes=changes)

    def wait(self, seconds: float) -> None:
        """Time passes: a code lives 600 seconds, the tries are counted for 3,600, a link can be undone for 86,400."""
        self._now += seconds

    def account(self, *, on: Any, person: str = "me") -> AccountLink:
        """What ``ctx.account`` says to your bot at the next message of this person on this channel."""
        return AccountLink(self._wire(self._who(person, on)), True)

    # ── What Technas does ──

    def _who(self, person: str, on: Any) -> _Who:
        channel = str(getattr(on, "value", on))
        if channel not in [c.value for c in self._bot._channels]:
            raise LinkingError(f"The bot {self._bot.name!r} does not answer on {channel!r}: add it to Bot(…, channels=[…]).")
        if person not in self._people:
            self._people.append(person)
        return person, channel

    def _sender(self, who: _Who) -> str:
        n = self._people.index(who[0])
        return f"2289000{n:04d}" if who[1] == "whatsapp" else _test_person(who[1], f"1784000000{n:04d}")

    def _asleep(self, who: _Who) -> bool:
        return self._now - self._seen.get(who, self._now) > _LINK_SLEEPS

    def _way(self, first: _Who, who: _Who) -> str:
        a, b = self._account_of.get(first), self._account_of.get(who)
        return "both" if a and b else "first" if b else "who" if a else "new"

    def _recent(self, who: _Who) -> bool:
        return self._manages.get(who, 0.0) > self._now

    def _wire(self, who: _Who) -> Dict[str, Any]:
        account = None if self._asleep(who) else self._account_of.get(who)
        present = [c for c in (one.value for one in _WRITTEN)
                   if account and any(one[1] == c for one, its in self._account_of.items() if its == account)]
        return {"id": account, "linked": len(present) > 1, "channels": present}

    def _new_code(self, who: _Who) -> str:
        self._codes = {c: kept for c, kept in self._codes.items() if kept[0] != who}      # the previous one is dead
        self._waiting = {one: asked for one, asked in self._waiting.items() if asked[0] != who}
        code = ""
        while not (any(c.isdigit() for c in code) and any(c.isalpha() for c in code)):
            code = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        self._codes[code] = (who, self._now + _CODE_SECONDS)
        return f"{code[:4]}-{code[4:]}"

    def _try(self, who: _Who, code: str, dashed: bool) -> Optional[LinkAnswer]:
        if dashed and self._count(who) > _TRIES:
            return LinkAnswer.TOO_MANY_TRIES
        first, alive = self._codes.get(code, (None, 0.0))
        if first is None or alive <= self._now:
            return LinkAnswer.INVALID_CODE if dashed else None         # « test 2222 » is a message for the bot
        if first[1] == who[1]:
            return LinkAnswer.INVALID_CODE
        if not dashed and self._count(who) > _TRIES:
            return LinkAnswer.TOO_MANY_TRIES
        del self._codes[code]
        self._leaving.pop(who, None)                    # one question at a time
        self._waiting[who] = (first, self._now + _CODE_SECONDS, self._way(first, who))
        return LinkAnswer.ASKED

    def _count(self, who: _Who) -> int:
        count, until = self._tries.get(who, (0, 0.0))
        if until <= self._now:
            count, until = 0, self._now + _TRIES_SECONDS
        self._tries[who] = (count + 1, until)
        return count + 1

    def _leave(self, who: _Who, turn: Any = None) -> LinkingStep:
        account = self._account_of.pop(who, None)
        if not account:
            return LinkingStep(turn, LinkAnswer.NOT_LINKED)
        return LinkingStep(turn, LinkAnswer.UNLINKED, changes=self._tell(AccountChangeKind.UNLINKED, account, [who]))

    def _ask_to_leave(self, who: _Who, channel: Optional[str], turn: Any = None) -> LinkingStep:
        there = self._wire(who)
        leaving = [c for c in there["channels"] if (c != who[1] if channel is None else c == channel)]
        if not leaving:
            return LinkingStep(turn, LinkAnswer.NOT_LINKED)
        if leaving != [who[1]] and self._recent(who):
            return LinkingStep(turn, LinkAnswer.TOO_RECENT)
        self._waiting.pop(who, None)
        self._leaving[who] = (there["id"], leaving, self._now + _CODE_SECONDS)
        return LinkingStep(turn, LinkAnswer.ASKED, channels=tuple(Channel(c) for c in leaving))

    def _let_go(self, who: _Who) -> LinkingStep:
        account, leaving, until = self._leaving.pop(who)
        if until <= self._now:
            return LinkingStep(answer=LinkAnswer.EXPIRED)
        if leaving == [who[1]]:
            return self._leave(who)
        gone = [one for c in leaving for one, its in self._account_of.items() if its == account and one[1] == c]
        if self._account_of.get(who) != account or not gone:
            return LinkingStep(answer=LinkAnswer.NOT_LINKED)          # it changed between the question and the answer
        for one in gone:
            del self._account_of[one]
        return LinkingStep(answer=LinkAnswer.UNLINKED, changes=self._tell(AccountChangeKind.UNLINKED, account, gone))

    def _tell(self, kind: AccountChangeKind, account: str, people: List[_Who]) -> Tuple[AccountChange, ...]:
        changes = tuple(AccountChange(kind, Channel(who[1]), account, self._sender(who)) for who in people)
        if self._bot._on_account_change is not None:
            for who, change in zip(people, changes):
                state, profile = self._memory.get(who, (None, None))
                turn = self._bot.test_account_change(kind, channel=change.channel, account_id=account, sender=change.sender,
                                                     account=self._wire(who), state=state, profile=profile)
                self._memory[who] = (turn.state, turn.profile)
        return changes
