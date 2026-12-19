"""``technas.referral``: a referral programme for a hosted bot, in typed objects. Nothing to store yourself.

Each person has their own link (the code is hidden in the pre-filled WhatsApp text, e.g. ``Dodokpo K7F2``: the friend
types nothing). When the friend reaches the milestone you name, BOTH are rewarded: your ``@bot.on_referral_reward``
runs once for each of them, and what it returns is their message::

    from technas.bot import Bot, Context, Message, Reply
    from technas.referral import Milestone, PerMonth, Referral, ReferralReward, ReferralRole

    TEST_DONE = Milestone("test_done")
    bot = Bot("english_level")
    bot.referral(Referral(reward="one free lesson", when=TEST_DONE, cap=PerMonth(5)))

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if test_is_done(ctx):
            ctx.referral.reach(TEST_DONE)                     # the friend who came by a link is rewarded now
            return Reply.text("Your level: B1.").text(f"Invite a friend: {ctx.referral.link()}")
        ...

    @bot.on_referral_reward
    def rewarded(reward: ReferralReward, ctx: Context) -> Reply:
        ctx.profile["lessons"] = ctx.profile.get("lessons", 0) + 1     # give it: you decide what a reward is
        if reward.role is ReferralRole.REFERRER:
            return Reply.text("Your friend finished the test: one free lesson for you!")
        return Reply.text("Welcome gift: one free lesson!")

What Technas guarantees (the rules of the Technas referral package, the same as in its apps):

- one referrer per person, never yourself, never a loop between two people; a person who already talked to the bot
  is not "invited" by a link they open later;
- the milestone rewards ONCE, and a reward is never lost: it reaches your code like a reminder (``task.due``), within
  WhatsApp's 24 hours (``reward.can_reply``; outside them, give it anyway: the message just does not leave);
- over the cap of the month (``PerMonth``), the friend is still rewarded, the referrer is not (``reward.capped``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping, Optional, Union

__all__ = ["Milestone", "Jalon", "PerMonth", "ParMois", "Referral", "Parrainage", "ReferralRole", "ReferralReward",
           "ReferralLink", "ReferralError"]

_NAME = re.compile(r"^[a-z0-9_]{1,40}$")
MAX_PER_MONTH = 100


class ReferralError(Exception):
    """A referral declared or used the wrong way: the message says how to write it."""


@dataclass(frozen=True)
class Milestone:
    """What the friend must reach for the rewards to fall, named by you: ``Milestone("test_done")``. Lowercase
    letters, digits and ``_``, 40 at most. A first message is never a milestone: name what shows real use."""

    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _NAME.match(self.name):
            raise ReferralError(f"Milestone(name) is lowercase letters, digits and _ (40 at most), e.g. "
                                f"Milestone(\"test_done\") (got {self.name!r}).")

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class PerMonth:
    """The cap: rewards for ONE referrer per calendar month (UTC), from 1 to 100. Over it, only the friend is rewarded."""

    rewards: int

    def __post_init__(self) -> None:
        if isinstance(self.rewards, bool) or not isinstance(self.rewards, int) or not 1 <= self.rewards <= MAX_PER_MONTH:
            raise ReferralError(f"PerMonth(rewards) is a whole number from 1 to {MAX_PER_MONTH} (got {self.rewards!r}).")

    def to_wire(self) -> Mapping[str, int]:
        return {"par_mois": self.rewards}


@dataclass(frozen=True)
class Referral:
    """The programme of a bot: ``Referral(reward="one free lesson", when=Milestone("test_done"), cap=PerMonth(5))``.

    ``reward``: what you give, in your words; ``reward.reward`` hands it back in ``@bot.on_referral_reward`` (Technas
    gives nothing by itself: your code does). ``when``: the ``Milestone``. ``cap``: a ``PerMonth`` (default 100)."""

    reward: Any
    when: Milestone
    cap: PerMonth = PerMonth(MAX_PER_MONTH)

    def __post_init__(self) -> None:
        if not isinstance(self.when, Milestone):
            raise ReferralError("Referral(when=…) is a Milestone: when=Milestone(\"test_done\").")
        if not isinstance(self.cap, PerMonth):
            raise ReferralError("Referral(cap=…) is a PerMonth: cap=PerMonth(5).")
        if self.reward is None:
            raise ReferralError("Referral(reward=…) says what you give, e.g. reward=\"one free lesson\".")

    def to_wire(self) -> Mapping[str, Any]:
        return {"jalon": self.when.name, "plafond": dict(self.cap.to_wire())}


class ReferralRole(str, Enum):
    """Who is rewarded in this run: the person who shared the link, or the friend who came by it."""

    REFERRER = "referrer"
    REFERRED = "referred"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class ReferralReward:
    """Given to ``@bot.on_referral_reward``: one reward, for the person of this run (``ctx.profile`` is theirs)."""

    role: ReferralRole
    milestone: Milestone
    #: The friend was rewarded but the referrer had reached the cap of the month (only in the friend's run).
    capped: bool
    #: What ``Referral(reward=…)`` declared.
    reward: Any
    #: False outside WhatsApp's 24 hours (or while your team has the conversation): give it, nothing is sent.
    can_reply: bool

    @staticmethod
    def from_event(event: Mapping[str, Any], reward: Any) -> "ReferralReward":
        raw = event.get("referral_reward") or {}
        role = raw.get("role")
        return ReferralReward(role=ReferralRole(role if role in ("referrer", "referred") else "referred"),
                              milestone=Milestone(str(raw.get("milestone") or "milestone")),
                              capped=bool(raw.get("capped")), reward=reward,
                              can_reply=bool(event.get("can_reply", True)))


class ReferralLink:
    """``ctx.referral``: this person's own link and code, and the milestone this turn reaches."""

    def __init__(self, given: Any, declared: Optional[Referral]) -> None:
        self._given = given if isinstance(given, Mapping) else {}
        self._declared = declared
        self._reached: Optional[str] = None

    def _ready(self, what: str) -> None:
        if self._declared is None:
            raise ReferralError(f"ctx.referral.{what} needs a programme: bot.referral(Referral(reward=…, "
                                "when=Milestone(\"…\"), cap=PerMonth(5))).")

    @property
    def code(self) -> Optional[str]:
        """This person's code (``K7F2``), or None when Technas gave none (no person, e.g. a web request)."""
        self._ready("code")
        code = self._given.get("code")
        return str(code) if code else None

    def link(self) -> Optional[str]:
        """This person's link to share (``https://wa.me/…?text=Dodokpo%20K7F2``), or None (no person)."""
        self._ready("link()")
        link = self._given.get("link")
        return str(link) if link else None

    def reach(self, milestone: Union[Milestone, str]) -> None:
        """This person reached ``milestone`` in this turn. Only the declared one rewards; asking again does nothing
        (a milestone rewards once). Works in any turn of a conversation: a message, a call, a reminder."""
        self._ready("reach(…)")
        name = milestone.name if isinstance(milestone, Milestone) else Milestone(str(milestone)).name
        if name != self._declared.when.name:
            raise ReferralError(f"ctx.referral.reach({name!r}): this bot's milestone is "
                                f"{self._declared.when.name!r} (bot.referral(Referral(when=…))).")
        self._reached = name

    def to_wire(self) -> Optional[str]:
        return self._reached


# The same, in French, like the rest of the SDK.
Jalon = Milestone
ParMois = PerMonth
Parrainage = Referral
