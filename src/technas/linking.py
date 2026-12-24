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
The first channel is told, and can cancel for 24 hours. These messages are written and sent by Technas: your code never
sees the link code.

What Technas guarantees:

- the code works once, for 10 minutes, on another channel than the one that gave it, five tries per hour; a wrong code
  gets the same answer whatever is wrong with it;
- a channel belongs to one account at a time, and an account has one conversation per channel;
- the link is yours alone: another customer's bot sees another id, or nothing;
- your bot receives ``ctx.account.id`` and the names of the channels, never the number or the id of the other one.

What it does NOT do: ``ctx.profile``, ``ctx.state`` and the credits stay those of each channel. Nothing is merged.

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

from .bot import AccountLink, LinkingError

__all__ = ["LinkAnswer", "LinkingStep", "LinkingRehearsal"]

_PROPOSE, _UNLINK = "proposer", "delier"


# ── The whole journey, on your machine ───────────────────────────────────────────────────────

class LinkAnswer(str, Enum):
    """What Technas said to the person at this step of ``bot.test_linking()``."""

    CODE_SENT = "code_sent"
    #: The code was right: Technas asks to confirm, here.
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
    CANCELLED = "cancelled"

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


_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE = re.compile(rf"^([{_ALPHABET}]{{4}})\s*([-\u2010-\u2015 ]?)\s*([{_ALPHABET}]{{4}})$")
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
        self._waiting: Dict[_Who, Tuple[_Who, float]] = {}
        self._account_of: Dict[_Who, str] = {}
        self._undo: Dict[_Who, Tuple[_Who, str, float]] = {}
        self._tries: Dict[_Who, Tuple[int, float]] = {}

    # ── What people do ──

    def write(self, text: str, *, on: Any = "whatsapp", person: str = "me") -> LinkingStep:
        """The person writes. A link code is read by Technas; anything else goes to your bot."""
        who = self._who(person, on)
        read = _CODE.match((text or "").strip().strip("*").upper())
        code = read.group(1) + read.group(3) if read else ""
        if read and any(c.isdigit() for c in code) and any(c.isalpha() for c in code):
            answer = self._try(who, code, read.group(2) not in ("", " "))
            if answer is not None:
                return LinkingStep(answer=answer)
        state, profile = self._memory.get(who, (None, None))
        turn = self._bot.test_message(text, channel=who[1], sender=self._sender(who), state=state, profile=profile,
                                      account=self._wire(who))
        self._memory[who] = (turn.state, turn.profile)
        asked = turn.wire.get("liaison")
        if asked == _PROPOSE:
            code = self._new_code(who)
            return LinkingStep(turn, LinkAnswer.CODE_SENT, code)
        return LinkingStep(turn, self._leave(who) if asked == _UNLINK else None)

    def confirm(self, *, on: Any, person: str = "me") -> LinkingStep:
        """The person accepts, on the channel where they wrote the code."""
        who = self._who(person, on)
        first, until = self._waiting.pop(who, (who, 0.0))
        if until <= self._now:
            return LinkingStep(answer=LinkAnswer.EXPIRED)
        a, b = self._account_of.get(first), self._account_of.get(who)
        if a and b:
            return LinkingStep(answer=LinkAnswer.ALREADY_LINKED if a == b else LinkAnswer.TWO_ACCOUNTS)
        account = a or b or "acc_" + secrets.token_hex(12)
        joining = who if a or not b else first
        if any(one[1] == joining[1] for one, its in self._account_of.items() if its == account):
            return LinkingStep(answer=LinkAnswer.CHANNEL_TAKEN)
        self._account_of[first] = self._account_of[who] = account
        self._undo[first] = (joining, account, self._now + _CANCEL_SECONDS)
        return LinkingStep(answer=LinkAnswer.LINKED)

    def refuse(self, *, on: Any, person: str = "me") -> LinkingStep:
        """The person refuses, on the channel where they wrote the code: it no longer works."""
        _, until = self._waiting.pop(self._who(person, on), ("", 0.0))
        return LinkingStep(answer=LinkAnswer.REFUSED if until > self._now else LinkAnswer.EXPIRED)

    def not_me(self, *, on: Any, person: str = "me") -> LinkingStep:
        """« It wasn't me », on the channel that gave the code: the link is undone, for 24 hours after it was made."""
        joined, account, until = self._undo.pop(self._who(person, on), (("", ""), "", 0.0))
        if until <= self._now or self._account_of.get(joined) != account:
            return LinkingStep(answer=LinkAnswer.EXPIRED)
        del self._account_of[joined]
        return LinkingStep(answer=LinkAnswer.CANCELLED)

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
        return f"2289000{n:04d}" if who[1] == "whatsapp" else f"{who[1]}-1784000000{n:04d}"

    def _wire(self, who: _Who) -> Dict[str, Any]:
        account = self._account_of.get(who)
        present = [c for c in ("whatsapp", "instagram", "messenger", "telegram")
                   if account and any(one[1] == c for one, its in self._account_of.items() if its == account)]
        return {"id": account, "linked": len(present) > 1, "channels": present}

    def _new_code(self, who: _Who) -> str:
        self._codes = {c: kept for c, kept in self._codes.items() if kept[0] != who}      # the previous one is dead
        code = ""
        while not (any(c.isdigit() for c in code) and any(c.isalpha() for c in code)):
            code = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        self._codes[code] = (who, self._now + _CODE_SECONDS)
        return f"{code[:4]}-{code[4:]}"

    def _try(self, who: _Who, code: str, dashed: bool) -> Optional[LinkAnswer]:
        count, until = self._tries.get(who, (0, 0.0))
        if until <= self._now:
            count, until = 0, self._now + _TRIES_SECONDS
        self._tries[who] = (count + 1, until)
        if count + 1 > _TRIES:
            return LinkAnswer.TOO_MANY_TRIES if dashed else None
        first, alive = self._codes.get(code, (None, 0.0))
        if first is None or alive <= self._now:
            return LinkAnswer.INVALID_CODE if dashed else None         # « test 2222 » is a message for the bot
        if first[1] == who[1]:
            return LinkAnswer.INVALID_CODE
        del self._codes[code]
        del self._tries[who]
        self._waiting[who] = (first, self._now + _CODE_SECONDS)
        return LinkAnswer.ASKED

    def _leave(self, who: _Who) -> LinkAnswer:
        return LinkAnswer.UNLINKED if self._account_of.pop(who, None) else LinkAnswer.NOT_LINKED
