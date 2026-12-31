"""``technas.limits``: a limit reached is a typed error, never raw JSON.

Every limit that can stop a bot or a call is listed in the Console (Developers › Limits), with its value,
today's usage and what happens when it is reached. When a call hits one, the SDK raises ``LimitReached``
(whatever the product: payments, WhatsApp, functions, AI), with the limit as a constant::

    from technas.limits import Limit, LimitReached

    try:
        t.pay.payments.create(...)
    except LimitReached as e:
        if e.limit is Limit.SANDBOX_REQUESTS_PER_DAY:
            ...                                   # use a live key, or wait until tomorrow
        time.sleep(e.retry_after or 60)           # seconds, when Technas says it

``LimitReached`` is ALSO the error of its product (``WhatsAppError``, ``FunctionsError``, ``AIError``,
``TechnasPayError``): code that already catches those keeps working. The owner and the team of the account
are told too, once a day per limit (Console › Messages and e-mail).
"""

from __future__ import annotations

from enum import Enum
from types import MappingProxyType
from typing import Any, List, Mapping, Optional, Union

__all__ = ["Limit", "Period", "Periode", "LimitReached", "PerUser", "ParPersonne", "PerBot", "ParBot", "LimitScope",
           "Portee", "MaxCallDuration", "DureeMaxDAppel", "LimitAlert", "AlerteDeLimite", "Threshold", "Seuil",
           "TopUpMethod", "AutoTopUp", "RechargeAuto", "LimitMessage", "MessageDeLimite", "EnvelopeAlert",
           "MaxPricePerMinute", "PrixMaxParMinute"]


class Limit(str, Enum):
    """The limits, with the codes the Console shows."""

    # WhatsApp messages (per person: the bot stops answering that person until midnight UTC)
    MESSAGES_PER_PERSON_DAY = "messages_per_person_day"
    TEAM_MESSAGES_PER_PERSON_DAY = "team_messages_per_person_day"
    BURST_PER_PERSON = "burst_per_person"
    MESSAGE_SIZE = "message_size"
    HANDOFF_NOTICES_PER_HOUR = "handoff_notices_per_hour"
    # A group of Technas Chat: the turns a hosted bot answers in ONE group (30 per hour)
    GROUP_TURNS_PER_HOUR = "group_turns_per_hour"
    # The silent buttons of a group: what ONE person taps (60 per hour), and all the taps of your account (20,000 per day)
    GROUP_TAPS_PER_PERSON_HOUR = "group_taps_per_person_hour"
    GROUP_TAPS_PER_DAY = "group_taps_per_day"
    # AI
    AI_TOKENS_PER_DAY = "ai_tokens_per_day"
    AI_CREDITS = "ai_credits"
    # Images (t.images)
    IMAGES_PER_DAY = "images_per_day"
    IMAGES_CONCURRENT = "images_concurrent"
    # Hosted bots and functions
    FUNCTION_CALLS_PER_DAY = "function_calls_per_day"
    FUNCTION_CALLS_PER_MINUTE = "function_calls_per_minute"
    FUNCTION_CONCURRENT_CALLS = "function_concurrent_calls"
    PENDING_REMINDERS = "pending_reminders"
    SCHEDULED_SENDS_PER_RUN = "scheduled_sends_per_run"
    # Web addresses of hosted bots
    WEB_REQUESTS_PER_DAY = "web_requests_per_day"
    WEB_REQUESTS_PER_MINUTE = "web_requests_per_minute"
    WEB_REQUESTS_PER_VISITOR_MINUTE = "web_requests_per_visitor_minute"
    # API
    API_REQUESTS_PER_MINUTE = "api_requests_per_minute"
    SANDBOX_REQUESTS_PER_MINUTE = "sandbox_requests_per_minute"
    SANDBOX_REQUESTS_PER_DAY = "sandbox_requests_per_day"
    # Technas Pay
    COLLECT_CAP_INDIVIDUAL = "collect_cap_individual"
    # The envelope of the account: the messages served by its hosted bots
    ACCOUNT_MESSAGES_PER_DAY = "account_messages_per_day"
    ACCOUNT_MESSAGES_PER_MONTH = "account_messages_per_month"
    # The limits YOU put on each person who writes to your bot (``bot.limits(PerUser(…))``)
    BOT_MESSAGES_PER_USER_DAY = "bot_messages_per_user_day"
    BOT_MESSAGES_PER_USER_MONTH = "bot_messages_per_user_month"

    def __str__(self) -> str:
        return self.value


class Period(str, Enum):
    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    MONTH = "month"

    def __str__(self) -> str:
        return self.value


#: ``Period`` in French: ``Periode.DAY``, ``Periode.MONTH``.
Periode = Period


class LimitScope(str, Enum):
    """Whom a limit counts: each person (``USER``, a ``PerUser``) or everyone together (``BOT``, a ``PerBot``).
    ``Portee`` in French."""

    USER = "user"
    BOT = "bot"

    def __str__(self) -> str:
        return self.value


#: ``LimitScope`` in French: ``Portee.USER``, ``Portee.BOT``.
Portee = LimitScope


#: The error codes that mean "a limit was reached" when the server names no limit.
_CODES = {"rate_limited", "sandbox_rate_limited", "too_many_requests", "limit_reached"}


class LimitReached(Exception):
    """A limit was reached. ``limit``: a ``Limit`` (a plain text when this SDK does not know it yet, ``None``
    when the server did not name it); ``value``: the limit itself; ``period``: a ``Period`` or ``None``;
    ``retry_after``: seconds to wait, when Technas says it."""

    limit: Union[Limit, str, None] = None
    value: Optional[int] = None
    period: Union[Period, str, None] = None
    retry_after: Optional[int] = None


def _constant(kind: Any, raw: Any) -> Any:
    if not isinstance(raw, str) or not raw:
        return None
    try:
        return kind(raw)
    except ValueError:
        return raw


def _whole(raw: Any) -> Optional[int]:
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    return None


def is_limit(status: int, data: Any) -> bool:
    """Whether a refusal is a limit reached: a 429, or a body that names a limit."""
    if status == 429:
        return True
    return isinstance(data, Mapping) and (bool(data.get("limit_code")) or data.get("code") in _CODES)


def fill(error: LimitReached, data: Any, retry_after: Any = None) -> LimitReached:
    """Sets the fields of ``error`` from the body of the refusal (and the ``Retry-After`` header)."""
    data = data if isinstance(data, Mapping) else {}
    error.limit = _constant(Limit, data.get("limit_code"))
    error.value = _whole(data.get("limit"))
    error.period = _constant(Period, data.get("period"))
    error.retry_after = _whole(retry_after) if _whole(retry_after) is not None else _whole(data.get("retry_after"))
    return error


#: The name of the setting each ``PerUser`` limit declares, by period: ``technas settings set`` changes it.
_SETTING_OF = {Period.DAY: "messages_per_day", Period.MONTH: "messages_per_month"}
MAX_MESSAGES_PER_USER = 1_000_000


#: The most YOU may declare for the calls of a bot: Technas holds these caps whatever the code says (you lower
#: them, never raise them). By measure (``calls`` or ``call_minutes``), scope and period.
MAX_CALLS = {
    ("calls", LimitScope.USER, Period.DAY): 20,
    ("calls", LimitScope.USER, Period.MONTH): 200,
    ("call_minutes", LimitScope.USER, Period.DAY): 120,
    ("call_minutes", LimitScope.USER, Period.MONTH): 1_200,
    ("calls", LimitScope.BOT, Period.DAY): 2_000,
    ("calls", LimitScope.BOT, Period.MONTH): 30_000,
    ("call_minutes", LimitScope.BOT, Period.DAY): 6_000,
    ("call_minutes", LimitScope.BOT, Period.MONTH): 100_000,
}
#: The longest call, in minutes.
MAX_CALL_DURATION_MIN = 30
#: Alerts before a call limit (``LimitAlert.percent(80)``), in one bot.
MAX_LIMIT_ALERTS = 5


def _day_or_month(per: Any, owner: str) -> Period:
    if per not in (Period.DAY, Period.MONTH):
        raise ValueError(f"{owner}(per=…) is Period.DAY or Period.MONTH (got {per!r}).")
    return Period(per)


def _call_measure(owner: str, scope: LimitScope, calls: Any, call_minutes: Any, per: Period) -> None:
    """One of ``calls`` / ``call_minutes``, from 1 to the cap Technas holds for this scope and period."""
    for name, value in (("calls", calls), ("call_minutes", call_minutes)):
        if value is None:
            continue
        cap = MAX_CALLS[(name, scope, per)]
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= cap:
            whom = "per person" if scope is LimitScope.USER else "for the whole bot"
            raise ValueError(f"{owner}({name}=…, per=Period.{per.name}) is a whole number from 1 to {cap:,} "
                             f"(got {value!r}): {cap:,} is the cap Technas holds {whom} per {per.value}.")


def _call_wire(calls: Optional[int], call_minutes: Optional[int], per: Period, scope: LimitScope) -> dict:
    wire: dict = {"appels": calls} if calls is not None else {"minutes": call_minutes}
    wire["periode"] = "jour" if per is Period.DAY else "mois"
    if scope is LimitScope.BOT:
        wire["portee"] = "bot"
    return wire


class PerUser:
    """A limit YOU put on each person: ``messages`` they write to your bot, ``calls`` they place or
    ``call_minutes`` they spend on the phone with it, per ``Period.DAY`` or ``Period.MONTH``.

        bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(messages=1000, per=Period.MONTH),
                   PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, per=Period.MONTH))

    One measure per ``PerUser``. The day and the month are those of the conversation (the time zone of the bot).

    Messages: past a limit, the message does not reach ``@bot.on_message``: ``@bot.on_limit`` receives it (a
    ``PersonLimitReached``), or, without it, the person gets a short default sentence once per period. Each limit
    is also a setting of the bot (``messages_per_day``, ``messages_per_month``, or ``setting=``): change it with
    ``technas settings set``, without deploying. ``PerUser(messages=500, per=Period.DAY, adjustable=False)`` fixes it
    in the code instead: no setting, so it takes none of the 20 settings of the bot (``reglable=False`` in French).
    ``ctx.limits.grant(…)`` lifts it for one person. Without
    ``bot.limits``, Technas still puts 100 messages a day and 1,500 a month on each person, and a daily limit is
    held to 500 at most: you adjust it, you never remove it. The anti-abuse cap of Technas (500 messages a day per
    person) stays above it.

    Calls: past a limit the call is not taken (the voice says when the person may call again, then hangs up) and
    ``@bot.on_limit`` receives it with ``hit.channel is Channel.CALL``. From 1 to the cap of Technas: 20 calls a
    day, 200 a month, 120 minutes a day, 1,200 a month per person (``MAX_CALLS``); without a limit of yours, the
    cap applies. ``ParPersonne(appels=3, par=Periode.DAY)`` is the same object in French.
    """

    __slots__ = ("messages", "calls", "call_minutes", "per", "setting", "adjustable")

    #: Whom the limit counts.
    scope = LimitScope.USER

    def __init__(self, *, messages: Optional[int] = None, calls: Optional[int] = None,
                 call_minutes: Optional[int] = None, per: Period = Period.DAY, setting: Optional[str] = None,
                 adjustable: bool = True) -> None:
        if sum(v is not None for v in (messages, calls, call_minutes)) != 1:
            raise ValueError("PerUser(…) counts ONE thing: PerUser(messages=50, per=Period.DAY), PerUser(calls=3, "
                             "per=Period.DAY) or PerUser(call_minutes=60, per=Period.MONTH). Two measures are two "
                             "PerUser.")
        if messages is not None and (isinstance(messages, bool) or not isinstance(messages, int)
                                     or not 1 <= messages <= MAX_MESSAGES_PER_USER):
            raise ValueError(f"PerUser(messages=…) is a whole number from 1 to {MAX_MESSAGES_PER_USER:,} "
                             f"(got {messages!r}).")
        self.per = _day_or_month(per, "PerUser")
        _call_measure("PerUser", LimitScope.USER, calls, call_minutes, self.per)
        if messages is None and setting is not None:
            raise ValueError("PerUser(setting=…) names the setting of a limit of messages; a limit of calls has none.")
        self.messages = messages
        self.calls = calls
        self.call_minutes = call_minutes
        if not isinstance(adjustable, bool):
            raise ValueError(f"PerUser(adjustable=…) is True or False (got {adjustable!r}).")
        if not adjustable and setting is not None:
            raise ValueError("PerUser(adjustable=False) is a limit without a setting: remove setting=….")
        #: False: the limit is fixed in the code and takes none of the 20 settings of the bot.
        self.adjustable = adjustable and messages is not None
        self.setting = (setting or _SETTING_OF[self.per]) if self.adjustable else None

    @property
    def for_calls(self) -> bool:
        """True for a limit of calls or call minutes, False for a limit of messages."""
        return self.messages is None

    def __repr__(self) -> str:
        name, value = next((n, getattr(self, n)) for n in ("messages", "calls", "call_minutes")
                           if getattr(self, n) is not None)
        return f"PerUser({name}={value}, per=Period.{self.per.name})"

    def to_wire(self) -> dict:
        if self.for_calls:
            return _call_wire(self.calls, self.call_minutes, self.per, LimitScope.USER)
        wire = {"messages": self.messages, "periode": "jour" if self.per is Period.DAY else "mois"}
        return {**wire, "reglage": self.setting} if self.setting else wire


class ParPersonne(PerUser):
    """``PerUser`` in French: ``ParPersonne(messages=50, par=Periode.DAY)``, ``ParPersonne(appels=3)``,
    ``ParPersonne(minutes_d_appel=60, par=Periode.MONTH)``."""

    __slots__ = ()

    def __init__(self, *, messages: Optional[int] = None, appels: Optional[int] = None,
                 minutes_d_appel: Optional[int] = None, par: Period = Period.DAY, reglage: Optional[str] = None,
                 reglable: bool = True) -> None:
        super().__init__(messages=messages, calls=appels, call_minutes=minutes_d_appel, per=par, setting=reglage,
                         adjustable=reglable)


class PerBot:
    """A limit on the calls of the WHOLE bot, everyone together: ``calls`` or ``call_minutes`` per ``Period.DAY`` or
    ``Period.MONTH``.

        bot.limits(PerBot(call_minutes=2000, per=Period.MONTH))

    Past it no call is taken until the period ends, and ``@bot.on_limit`` receives each refusal with
    ``hit.scope is LimitScope.BOT``. From 1 to the cap of Technas: 2,000 calls a day, 30,000 a month, 6,000 minutes
    a day, 100,000 a month (``MAX_CALLS``). ``ctx.limits.grant`` never lifts it: a grant is for one person.
    ``ParBot(minutes_d_appel=2000, par=Periode.MONTH)`` is the same object in French.
    """

    __slots__ = ("calls", "call_minutes", "per")

    scope = LimitScope.BOT
    for_calls = True

    def __init__(self, *, calls: Optional[int] = None, call_minutes: Optional[int] = None,
                 per: Period = Period.DAY) -> None:
        if (calls is None) == (call_minutes is None):
            raise ValueError("PerBot(…) counts ONE thing: PerBot(calls=500, per=Period.DAY) or "
                             "PerBot(call_minutes=2000, per=Period.MONTH). Two measures are two PerBot.")
        self.per = _day_or_month(per, "PerBot")
        _call_measure("PerBot", LimitScope.BOT, calls, call_minutes, self.per)
        self.calls = calls
        self.call_minutes = call_minutes

    def __repr__(self) -> str:
        name = "calls" if self.calls is not None else "call_minutes"
        return f"PerBot({name}={getattr(self, name)}, per=Period.{self.per.name})"

    def to_wire(self) -> dict:
        return _call_wire(self.calls, self.call_minutes, self.per, LimitScope.BOT)


class ParBot(PerBot):
    """``PerBot`` in French: ``ParBot(appels=500, par=Periode.DAY)``, ``ParBot(minutes_d_appel=2000, par=Periode.MONTH)``."""

    __slots__ = ()

    def __init__(self, *, appels: Optional[int] = None, minutes_d_appel: Optional[int] = None,
                 par: Period = Period.DAY) -> None:
        super().__init__(calls=appels, call_minutes=minutes_d_appel, per=par)


class MaxCallDuration:
    """The longest one call may last, from 1 to 30 minutes (30 without it): ``bot.limits(MaxCallDuration(minutes=10))``.
    One minute before the end the voice tells the person, then the call ends. ``DureeMaxDAppel(minutes=10)`` in French."""

    __slots__ = ("minutes",)

    def __init__(self, *, minutes: int) -> None:
        if isinstance(minutes, bool) or not isinstance(minutes, int) or not 1 <= minutes <= MAX_CALL_DURATION_MIN:
            raise ValueError(f"MaxCallDuration(minutes=…) is a whole number from 1 to {MAX_CALL_DURATION_MIN} "
                             f"(got {minutes!r}).")
        self.minutes = minutes

    def __repr__(self) -> str:
        return f"MaxCallDuration(minutes={self.minutes})"


#: ``MaxCallDuration`` in French: ``DureeMaxDAppel(minutes=10)``.
DureeMaxDAppel = MaxCallDuration


class LimitAlert:
    """A point BEFORE a limit of calls where your bot is told: ``LimitAlert.percent(80)`` (80 % of the limit used).
    Never a dict, never a bare number::

        bot.limits(PerUser(call_minutes=60, per=Period.MONTH),
                   call_alerts=[LimitAlert.percent(80), LimitAlert.percent(95)])

        @bot.on_limit_near
        def nearly(near: LimitNear, ctx: Context) -> None: ...

    From 1 to 99, five at most; each fires once per limit and per period. ``AlerteDeLimite.pourcentage(80)`` is the
    same object in French.
    """

    __slots__ = ("value",)

    def __init__(self, percent: int) -> None:
        if isinstance(percent, bool) or not isinstance(percent, int) or not 1 <= percent <= 99:
            raise ValueError(f"LimitAlert.percent(n) takes a whole number from 1 to 99 (got {percent!r}).")
        self.value = percent

    @classmethod
    def percent(cls, n: int) -> "LimitAlert":
        return cls(n)

    pourcentage = percent

    def __eq__(self, other: object) -> bool:
        return isinstance(other, LimitAlert) and self.value == other.value

    def __hash__(self) -> int:
        return hash(("limit_alert", self.value))

    def __repr__(self) -> str:
        return f"LimitAlert.percent({self.value})"

    def to_wire(self) -> int:
        return self.value


#: The same object, in French: ``AlerteDeLimite.pourcentage(80)``.
AlerteDeLimite = LimitAlert


def call_limits_to_wire(limits: tuple, duration: Optional[MaxCallDuration], alerts: tuple,
                        message: Optional["LimitMessage"]) -> dict:
    """The ``limites_d_appel`` field of the manifest: the limits of calls, the longest call, the alerts, the text."""
    seen = set()
    for limit in limits:
        key = ("calls" if limit.calls is not None else "call_minutes", limit.scope, limit.per)
        if key in seen:
            raise ValueError(f"Two limits count the same thing ({limit!r}): one per measure, scope and period.")
        seen.add(key)
    if not all(isinstance(alert, LimitAlert) for alert in alerts):
        raise ValueError("call_alerts=[LimitAlert.percent(80), LimitAlert.percent(95)]: LimitAlert objects, never a "
                         "bare number.")
    percents = sorted({alert.value for alert in alerts})
    if len(percents) > MAX_LIMIT_ALERTS:
        raise ValueError(f"call_alerts: {MAX_LIMIT_ALERTS} alerts at most (got {len(percents)}).")
    if message is not None and not isinstance(message, LimitMessage):
        raise ValueError("call_message=LimitMessage(\"… {reprise}\", times=1), never a bare text.")
    wire: dict = {}
    if limits:
        wire["limites"] = [limit.to_wire() for limit in limits]
    if duration is not None:
        wire["duree_max_min"] = duration.minutes
    if percents:
        wire["alertes"] = percents
    if message is not None:
        wire["mot"] = message.to_wire()
    return wire


# ── The envelope of the account: thresholds, automatic top-up, the text at a limit ──────────────────────────────

MAX_LIMIT_MESSAGE = 1000
MAX_LIMIT_MESSAGE_TIMES = 5


class Threshold:
    """A point where the envelope of the account tells you: ``Threshold.percent(20)`` (20 % of the envelope left)
    or ``Threshold.messages(100)`` (100 messages left). Never a dict, never a bare number::

        @bot.on_envelope(Threshold.percent(20), Threshold.messages(100))
        def low(alert: EnvelopeAlert, ctx: Context) -> None: ...

    The envelope is the messages included this month plus what your credits still pay (at the price of the last
    message sent); a percentage is of the envelope after the last top-up. Each threshold fires once a month, and
    again after a top-up. ``Seuil.pourcentage(20)`` and ``Seuil.messages(100)`` are the same objects in French.
    """

    __slots__ = ("kind", "value")

    def __init__(self, kind: str, value: int) -> None:
        if kind == "percent":
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 99:
                raise ValueError(f"Threshold.percent(n) takes a whole number from 1 to 99 (got {value!r}).")
        elif kind == "messages":
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_MESSAGES_PER_USER:
                raise ValueError(f"Threshold.messages(n) takes a whole number from 1 to 1,000,000 (got {value!r}).")
        else:
            raise ValueError("A Threshold is Threshold.percent(n) or Threshold.messages(n).")
        self.kind = kind
        self.value = value

    @classmethod
    def percent(cls, n: int) -> "Threshold":
        return cls("percent", n)

    @classmethod
    def messages(cls, n: int) -> "Threshold":
        return cls("messages", n)

    pourcentage = percent

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Threshold) and (self.kind, self.value) == (other.kind, other.value)

    def __hash__(self) -> int:
        return hash((self.kind, self.value))

    def __repr__(self) -> str:
        return f"Threshold.{self.kind}({self.value})"

    def to_wire(self) -> dict:
        """As the hub reads it, in the manifest of a bot."""
        return {"pourcentage": self.value} if self.kind == "percent" else {"messages": self.value}

    def to_api(self) -> dict:
        return {self.kind: self.value}

    @staticmethod
    def parse(raw: Any) -> Optional["Threshold"]:
        raw = raw if isinstance(raw, Mapping) else {}
        for kind in ("percent", "messages"):
            v = raw.get(kind)
            if isinstance(v, int) and not isinstance(v, bool):
                try:
                    return Threshold(kind, v)
                except ValueError:
                    return None
        return None


#: The same object, in French: ``Seuil.pourcentage(20)``, ``Seuil.messages(100)``.
Seuil = Threshold


class TopUpMethod(str, Enum):
    """How the automatic top-up pays. ``CARD``: the card kept by Stripe (Technas Pay), charged by itself, a receipt
    each time; no card number ever passes through Technas. ``MOBILE_MONEY``: never charged by itself; at the
    threshold you get a top-up request to confirm."""

    CARD = "card"
    MOBILE_MONEY = "mobile_money"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


def _euros(name: str, v: Any, low: float, high: float) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise ValueError(f"{name} is an amount in euros from {low:g} to {high:,g} (got {v!r}).")
    return round(float(v), 2)


class AutoTopUp:
    """The automatic top-up of the credits: at ``threshold``, ``amount_eur`` more, never past ``monthly_cap_eur``
    in a month (required: there is no default amount)::

        t.functions.set_auto_top_up(AutoTopUp(threshold=Threshold.percent(30), amount_eur=20, monthly_cap_eur=60))

    ``RechargeAuto(seuil=Seuil.pourcentage(30), montant=20, plafond_par_mois=60)`` is the same object in French.
    """

    __slots__ = ("threshold", "amount_eur", "monthly_cap_eur", "method")

    def __init__(self, *, threshold: Threshold, amount_eur: float, monthly_cap_eur: float,
                 method: TopUpMethod = TopUpMethod.CARD) -> None:
        if not isinstance(threshold, Threshold):
            raise ValueError(f"AutoTopUp(threshold=…) is a Threshold, e.g. Threshold.percent(30) (got {threshold!r}).")
        self.threshold = threshold
        self.amount_eur = _euros("AutoTopUp(amount_eur=…)", amount_eur, 1, 1000)
        self.monthly_cap_eur = _euros("AutoTopUp(monthly_cap_eur=…)", monthly_cap_eur, 1, 10000)
        if self.monthly_cap_eur < self.amount_eur:
            raise ValueError("AutoTopUp(monthly_cap_eur=…) is at least amount_eur: otherwise no top-up could happen.")
        self.method = TopUpMethod(method)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, AutoTopUp) and self.to_api() == other.to_api()

    def __repr__(self) -> str:
        return (f"AutoTopUp(threshold={self.threshold!r}, amount_eur={self.amount_eur:g}, "
                f"monthly_cap_eur={self.monthly_cap_eur:g}, method=TopUpMethod.{self.method.name})")

    def to_api(self) -> dict:
        return {"threshold": self.threshold.to_api(), "amount_eur": self.amount_eur,
                "monthly_cap_eur": self.monthly_cap_eur, "method": self.method.value}

    @staticmethod
    def parse(raw: Any) -> Optional["AutoTopUp"]:
        raw = raw if isinstance(raw, Mapping) else None
        seuil = Threshold.parse(raw.get("threshold")) if raw else None
        if seuil is None:
            return None
        try:
            return AutoTopUp(threshold=seuil, amount_eur=raw.get("amount_eur"), monthly_cap_eur=raw.get("monthly_cap_eur"),
                             method=TopUpMethod(raw.get("method", "card")))
        except ValueError:
            return None


class RechargeAuto(AutoTopUp):
    """``AutoTopUp`` in French: ``RechargeAuto(seuil=Seuil.pourcentage(30), montant=20, plafond_par_mois=60)``."""

    __slots__ = ()

    def __init__(self, *, seuil: Threshold, montant: float, plafond_par_mois: float,
                 moyen: TopUpMethod = TopUpMethod.CARD) -> None:
        super().__init__(threshold=seuil, amount_eur=montant, monthly_cap_eur=plafond_par_mois, method=moyen)


#: The languages a text per language is written in (``LimitMessage.per_language``): the ones Technas writes itself.
LIMIT_MESSAGE_LANGUAGES = ("fr", "en", "de", "es", "pt", "it")


def _limit_text(text: Any, what: str) -> str:
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_LIMIT_MESSAGE:
        raise ValueError(f"{what} is a text of 1 to {MAX_LIMIT_MESSAGE} characters.")
    return text.strip()


def _limit_times(times: Any) -> int:
    if isinstance(times, bool) or not isinstance(times, int) or not 1 <= times <= MAX_LIMIT_MESSAGE_TIMES:
        raise ValueError(f"LimitMessage(times=…) is a whole number from 1 to {MAX_LIMIT_MESSAGE_TIMES} "
                         f"(got {times!r}).")
    return times


class LimitMessage:
    """What a person gets when they go past a limit, without writing a function::

        bot.limits(PerUser(messages=50, per=Period.DAY), message=LimitMessage("See you tomorrow!", times=1))

    ``times``: how many times this text is sent to one person in a period (1 to 5); after that, silence. A
    ``@bot.on_limit`` you write comes first. This refusal does not count in the limit of the person, and the
    anti-abuse cap of Technas stays above. ``MessageDeLimite("À demain !", fois=1)`` is the same object in French.

    ``LimitMessage("…")`` is sent AS WRITTEN to everyone: Technas does not translate it, only ``{reprise}`` is
    written in the language of the person. One text per language of the person::

        LimitMessage.per_language({Language.FR: "Tu pourras me rappeler {reprise}.",
                                   Language.EN: "You can call me again {reprise}."}, default=None, times=1)
    """

    __slots__ = ("text", "times", "texts")

    def __init__(self, text: str, times: int = 1) -> None:
        self.text: Optional[str] = _limit_text(text, "LimitMessage(text)")
        self.times = _limit_times(times)
        self.texts: Optional[Mapping[Any, str]] = None

    @classmethod
    def per_language(cls, texts: Mapping[Any, str], *, default: Optional[str] = None,
                     times: int = 1) -> "LimitMessage":
        """One text per language of the PERSON, for ``bot.limits(message=…)`` and ``call_message=…``::

            LimitMessage.per_language({Language.FR: "À demain, {reprise}.", Language.EN: "See you {reprise}."})

        The keys are ``Language.FR``, ``EN``, ``DE``, ``ES``, ``PT`` or ``IT``. The language of a person is the one
        of their profile, else the one of the country of their number, else the one of the bot. ``default``: the
        text of every language you did not write; without it, they get the sentence of Technas, in their language.
        ``MessageDeLimite.par_langue({Langue.FR: "…"}, defaut=None, fois=1)`` in French."""
        if not isinstance(texts, Mapping) or not texts:
            raise ValueError("LimitMessage.per_language({Language.FR: \"…\", Language.EN: \"…\"}): at least one text, "
                             "in a dictionary.")
        from .bot import Language

        written = {}
        for language, text in texts.items():
            code = language.value if isinstance(language, Language) else None
            if code not in LIMIT_MESSAGE_LANGUAGES:
                raise ValueError(f"LimitMessage.per_language: {language!r} is not a language of a text. The keys are "
                                 "Language.FR, Language.EN, Language.DE, Language.ES, Language.PT or Language.IT "
                                 "(from technas.bot import Language), never a bare text; default=\"…\" is the text "
                                 "of every other language.")
            written[language] = _limit_text(text, f"LimitMessage.per_language: the text of Language.{language.name}")
        message = cls.__new__(cls)
        message.text = None if default is None else _limit_text(default, "LimitMessage.per_language(default=…)")
        message.times = _limit_times(times)
        message.texts = MappingProxyType(written)
        return message

    @property
    def is_per_language(self) -> bool:
        """Whether it was written with ``LimitMessage.per_language``."""
        return self.texts is not None

    def text_for(self, language: Any) -> Optional[str]:
        """The text a person of this language gets: ``message.text_for(Language.DE)``. ``None``: you wrote nothing
        for it, Technas sends its own sentence, in that language. ``{reprise}`` is filled by Technas."""
        if not isinstance(language, Enum) or not isinstance(language.value, str):
            raise ValueError(f"LimitMessage.text_for takes Language.FR (got {language!r}), never a bare text.")
        code = language.value[:2].lower()
        for written, text in (self.texts or {}).items():
            if written.value == code:
                return text
        return self.text

    def __repr__(self) -> str:
        if self.texts is None:
            return f"LimitMessage({self.text!r}, times={self.times})"
        texts = ", ".join(f"Language.{language.name}: {text!r}" for language, text in self.texts.items())
        return f"LimitMessage.per_language({{{texts}}}, default={self.text!r}, times={self.times})"

    def to_wire(self) -> dict:
        if self.texts is None:
            return {"texte": self.text, "fois": self.times}
        wire: dict = {"textes": {language.value: text for language, text in sorted(self.texts.items(),
                                                                                key=lambda one: one[0].value)},
                      "fois": self.times}
        if self.text is not None:
            wire["texte"] = self.text
        return wire


def _one_text(message: "LimitMessage", where: str) -> None:
    """Refuses a text per language where Technas takes one text for everyone."""
    if message.is_per_language:
        raise ValueError(f"{where} takes ONE text for everyone, LimitMessage(\"…\"): a text per language "
                         "(LimitMessage.per_language) is for bot.limits(message=…) and call_message=… only.")


class MessageDeLimite(LimitMessage):
    """``LimitMessage`` in French: ``MessageDeLimite("À demain !", fois=1)``, ou un texte par langue de la personne,
    ``MessageDeLimite.par_langue({Langue.FR: "À demain.", Langue.EN: "See you tomorrow."}, defaut=None, fois=1)``."""

    __slots__ = ()

    def __init__(self, texte: str, fois: int = 1) -> None:
        super().__init__(texte, times=fois)

    @classmethod
    def par_langue(cls, textes: Mapping[Any, str], *, defaut: Optional[str] = None, fois: int = 1) -> "LimitMessage":
        """``LimitMessage.per_language`` in French."""
        return cls.per_language(textes, default=defaut, times=fois)


class EnvelopeAlert:
    """What ``@bot.on_envelope`` receives: ``threshold`` (the ``Threshold`` crossed), ``remaining`` (messages the
    envelope still serves), ``total`` (the envelope after the last top-up) and ``credits`` (the balance)."""

    __slots__ = ("threshold", "remaining", "total", "credits")

    def __init__(self, *, threshold: Threshold, remaining: int, total: int, credits: Optional[float]) -> None:
        self.threshold = threshold
        self.remaining = remaining
        self.total = total
        self.credits = credits

    def __repr__(self) -> str:
        return f"EnvelopeAlert(threshold={self.threshold!r}, remaining={self.remaining}, total={self.total})"

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "EnvelopeAlert":
        seuil = Threshold.parse(event.get("threshold")) or Threshold.percent(1)
        credits = event.get("credits")
        return EnvelopeAlert(threshold=seuil, remaining=int(event.get("remaining") or 0), total=int(event.get("total") or 0),
                             credits=float(credits) if isinstance(credits, (int, float)) and not isinstance(credits, bool)
                             else None)


# ── The countries a bot serves (19/12/2026) ──────────────────────────────────

#: Each country of the table of the prices: its calling code, the prefixes that read it on a number (the longest
#: wins: ``1`` is the United States, ``1416`` Canada), its name in French, English, German, Spanish, Portuguese
#: and Italian, and its time zones (IANA). The hub reads the country of a person with the same table.
_COUNTRY_DATA = {
    "AE": ("971", "971", "Émirats arabes unis|United Arab Emirates|Vereinigte Arabische Emirate|Emiratos Árabes Unidos|Emirados Árabes Unidos|Emirati Arabi Uniti",
           "Asia/Dubai"),
    "AF": ("93", "93", "Afghanistan|Afghanistan|Afghanistan|Afganistán|Afeganistão|Afghanistan",
           "Asia/Kabul"),
    "AL": ("355", "355", "Albanie|Albania|Albanien|Albania|Albânia|Albania",
           "Europe/Tirane"),
    "AM": ("374", "374", "Arménie|Armenia|Armenien|Armenia|Armênia|Armenia",
           "Asia/Yerevan"),
    "AO": ("244", "244", "Angola|Angola|Angola|Angola|Angola|Angola",
           "Africa/Luanda"),
    "AR": ("54", "54", "Argentine|Argentina|Argentinien|Argentina|Argentina|Argentina",
           "America/Argentina/Buenos_Aires America/Argentina/Cordoba America/Argentina/Salta America/Argentina/Jujuy America/Argentina/Tucuman America/Argentina/Catamarca America/Argentina/La_Rioja America/Argentina/San_Juan America/Argentina/Mendoza America/Argentina/San_Luis America/Argentina/Rio_Gallegos America/Argentina/Ushuaia"),
    "AT": ("43", "43", "Autriche|Austria|Österreich|Austria|Áustria|Austria",
           "Europe/Vienna"),
    "AU": ("61", "61", "Australie|Australia|Australien|Australia|Austrália|Australia",
           "Australia/Lord_Howe Antarctica/Macquarie Australia/Hobart Australia/Melbourne Australia/Sydney Australia/Broken_Hill Australia/Brisbane Australia/Lindeman Australia/Adelaide Australia/Darwin Australia/Perth Australia/Eucla"),
    "AZ": ("994", "994", "Azerbaïdjan|Azerbaijan|Aserbaidschan|Azerbaiyán|Azerbaijão|Azerbaigian",
           "Asia/Baku"),
    "BD": ("880", "880", "Bangladesh|Bangladesh|Bangladesch|Bangladesh|Bangladesh|Bangladesh",
           "Asia/Dhaka"),
    "BE": ("32", "32", "Belgique|Belgium|Belgien|Bélgica|Bélgica|Belgio",
           "Europe/Brussels"),
    "BF": ("226", "226", "Burkina Faso|Burkina Faso|Burkina Faso|Burkina Faso|Burquina Faso|Burkina Faso",
           "Africa/Ouagadougou"),
    "BG": ("359", "359", "Bulgarie|Bulgaria|Bulgarien|Bulgaria|Bulgária|Bulgaria",
           "Europe/Sofia"),
    "BH": ("973", "973", "Bahreïn|Bahrain|Bahrain|Bahráin|Bahrain|Bahrain",
           "Asia/Bahrain"),
    "BI": ("257", "257", "Burundi|Burundi|Burundi|Burundi|Burundi|Burundi",
           "Africa/Bujumbura"),
    "BJ": ("229", "229", "Benin|Benin|Benin|Benín|Benin|Benin",
           "Africa/Porto-Novo"),
    "BO": ("591", "591", "Bolivie|Bolivia|Bolivien|Bolivia|Bolívia|Bolivia",
           "America/La_Paz"),
    "BR": ("55", "55", "Brésil|Brazil|Brasilien|Brasil|Brasil|Brasile",
           "America/Noronha America/Belem America/Fortaleza America/Recife America/Araguaina America/Maceio America/Bahia America/Sao_Paulo America/Campo_Grande America/Cuiaba America/Santarem America/Porto_Velho America/Boa_Vista America/Manaus America/Eirunepe America/Rio_Branco"),
    "BW": ("267", "267", "Botswana|Botswana|Botsuana|Botsuana|Botsuana|Botswana",
           "Africa/Gaborone"),
    "BY": ("375", "375", "Biélo-Russie|Belarus|Belarus|Bielorrusia|Belarus|Bielorussia",
           "Europe/Minsk"),
    "CA": ("1", "1204 1226 1236 1249 1250 1257 1263 1273 1289 1306 1343 1354 1365 1367 1368 1382 1403 1416 1418 1428 1431 1437 1438 1450 1468 1474 1506 1514 1519 1548 1579 1581 1584 1587 1600 1604 1613 1622 1633 1639 1647 1672 1683 1705 1709 1742 1753 1778 1780 1782 1807 1819 1825 1867 1873 1879 1902 1905 1942", "Canada|Canada|Kanada|Canadá|Canadá|Canada",
           "America/St_Johns America/Halifax America/Glace_Bay America/Moncton America/Goose_Bay America/Blanc-Sablon America/Toronto America/Iqaluit America/Atikokan America/Winnipeg America/Resolute America/Rankin_Inlet America/Regina America/Swift_Current America/Edmonton America/Cambridge_Bay America/Inuvik America/Vancouver America/Creston America/Dawson_Creek America/Fort_Nelson America/Whitehorse America/Dawson"),
    "CG": ("242", "242", "Congo|Congo|Kongo|Congo|Congo - Brazzaville|Congo",
           "Africa/Brazzaville"),
    "CH": ("41", "41", "Suisse|Switzerland|Schweiz|Suiza|Suíça|Svizzera",
           "Europe/Zurich"),
    "CI": ("225", "225", "Côte d'Ivoire|Côte d'Ivoire|Elfenbeinküste|Costa de Marfil|Costa do Marfim|Costa d'Avorio",
           "Africa/Abidjan"),
    "CL": ("56", "56", "Chili|Chile|Chile|Chile|Chile|Cile",
           "America/Santiago America/Coyhaique America/Punta_Arenas Pacific/Easter"),
    "CM": ("237", "237", "Cameroun|Cameroon|Kamerun|Camerún|República dos Camarões|Camerun",
           "Africa/Douala"),
    "CN": ("86", "86", "Chine|China|China|China|China|Cina",
           "Asia/Shanghai Asia/Urumqi"),
    "CO": ("57", "57", "Colombie|Colombia|Kolumbien|Colombia|Colômbia|Colombia",
           "America/Bogota"),
    "CR": ("506", "506", "Costa Rica|Costa Rica|Costa Rica|Costa Rica|Costa Rica|Costa Rica",
           "America/Costa_Rica"),
    "CZ": ("420", "420", "République Tchèque|Czech Republic|Tschechische Republik|Chequia|República Tcheca|Repubblica Ceca",
           "Europe/Prague"),
    "DE": ("49", "49", "Allemagne|Germany|Deutschland|Alemania|Alemanha|Germania",
           "Europe/Berlin Europe/Busingen"),
    "DK": ("45", "45", "Danemark|Denmark|Dänemark|Dinamarca|Dinamarca|Danimarca",
           "Europe/Copenhagen"),
    "DO": ("1", "1809 1829 1849", "République Dominicaine|Dominican Republic|Dominikanische Republik|República Dominicana|República Dominicana|Repubblica Dominicana",
           "America/Santo_Domingo"),
    "DZ": ("213", "213", "Algérie|Algeria|Algerien|Argelia|Argélia|Algeria",
           "Africa/Algiers"),
    "EC": ("593", "593", "Équateur|Ecuador|Ecuador|Ecuador|Equador|Ecuador",
           "America/Guayaquil Pacific/Galapagos"),
    "EG": ("20", "20", "Égypte|Egypt|Ägypten|Egipto|Egito|Egitto",
           "Africa/Cairo"),
    "ER": ("291", "291", "Érythrée|Eritrea|Eritrea|Eritrea|Eritreia|Eritrea",
           "Africa/Asmara"),
    "ES": ("34", "34", "Espagne|Spain|Spanien|España|Espanha|Spagna",
           "Europe/Madrid Africa/Ceuta Atlantic/Canary"),
    "ET": ("251", "251", "Éthiopie|Ethiopia|Äthiopien|Etiopía|Etiópia|Etiopia",
           "Africa/Addis_Ababa"),
    "FI": ("358", "358", "Finlande|Finland|Finnland|Finlandia|Finlândia|Finlandia",
           "Europe/Helsinki"),
    "FR": ("33", "33", "France|France|Frankreich|Francia|França|Francia",
           "Europe/Paris"),
    "GA": ("241", "241", "Gabon|Gabon|Gabun|Gabón|Gabão|Gabon",
           "Africa/Libreville"),
    "GB": ("44", "44", "Royaume-Uni|United Kingdom|Vereinigtes Königreich|Reino Unido|Reino Unido|Regno Unito",
           "Europe/London"),
    "GE": ("995", "995", "Géorgie|Georgia|Georgien|Georgia|Geórgia|Georgia",
           "Asia/Tbilisi"),
    "GH": ("233", "233", "Ghana|Ghana|Ghana|Ghana|Gana|Ghana",
           "Africa/Accra"),
    "GM": ("220", "220", "Gambie|Gambia|Gambia|Gambia|Gâmbia|Gambia",
           "Africa/Banjul"),
    "GR": ("30", "30", "Grèce|Greece|Griechenland|Grecia|Grécia|Grecia",
           "Europe/Athens"),
    "GT": ("502", "502", "Guatemala|Guatemala|Guatemala|Guatemala|Guatemala|Guatemala",
           "America/Guatemala"),
    "GW": ("245", "245", "Guinée-Bissau|Guinea-Bissau|Guinea-Bissau|Guinea-Bissau|Guiné Bissau|Guinea Bissau",
           "Africa/Bissau"),
    "HK": ("852", "852", "Hong-Kong|Hong Kong|Hongkong|Hong Kong|Hong Kong, Região Admin. Especial da China|Hong Kong",
           "Asia/Hong_Kong"),
    "HN": ("504", "504", "Honduras|Honduras|Honduras|Honduras|Honduras|Honduras",
           "America/Tegucigalpa"),
    "HR": ("385", "385", "Croatie|Croatia|Kroatien|Croacia|Croácia|Croazia",
           "Europe/Zagreb"),
    "HT": ("509", "509", "Haïti|Haiti|Haiti|Haití|Haiti|Haiti",
           "America/Port-au-Prince"),
    "HU": ("36", "36", "Hongrie|Hungary|Ungarn|Hungría|Hungria|Ungheria",
           "Europe/Budapest"),
    "ID": ("62", "62", "Indonésie|Indonesia|Indonesien|Indonesia|Indonésia|Indonesia",
           "Asia/Jakarta Asia/Pontianak Asia/Makassar Asia/Jayapura"),
    "IE": ("353", "353", "Irlande|Ireland|Irland|Irlanda|Irlanda|Irlanda",
           "Europe/Dublin"),
    "IL": ("972", "972", "Israël|Israel|Israel|Israel|Israel|Israele",
           "Asia/Jerusalem"),
    "IN": ("91", "91", "Inde|India|Indien|India|Índia|India",
           "Asia/Kolkata"),
    "IQ": ("964", "964", "Irak|Iraq|Irak|Iraq|Iraque|Iraq",
           "Asia/Baghdad"),
    "IT": ("39", "39", "Italie|Italy|Italien|Italia|Itália|Italia",
           "Europe/Rome"),
    "JM": ("1", "1658 1876", "Jamaïque|Jamaica|Jamaika|Jamaica|Jamaica|Giamaica",
           "America/Jamaica"),
    "JO": ("962", "962", "Jordanie|Jordan|Jordanien|Jordania|Jordânia|Giordania",
           "Asia/Amman"),
    "JP": ("81", "81", "Japon|Japan|Japan|Japón|Japão|Giappone",
           "Asia/Tokyo"),
    "KE": ("254", "254", "Kenya|Kenya|Kenia|Kenia|Quênia|Kenya",
           "Africa/Nairobi"),
    "KH": ("855", "855", "Cambodge|Cambodia|Kambodscha|Camboya|Camboja|Cambogia",
           "Asia/Phnom_Penh"),
    "KW": ("965", "965", "Koweit|Kuwait|Kuwait|Kuwait|Kuwait|Kuwait",
           "Asia/Kuwait"),
    "KZ": ("7", "76 77", "Kazakhstan|Kazakhstan|Kasachstan|Kazajstán|Casaquistão|Kazakhstan",
           "Asia/Almaty Asia/Qyzylorda Asia/Qostanay Asia/Aqtobe Asia/Aqtau Asia/Atyrau Asia/Oral"),
    "LA": ("856", "856", "Laos|Laos|Laos|Laos|República Popular Democrática do Laos|Laos",
           "Asia/Vientiane"),
    "LB": ("961", "961", "Liban|Lebanon|Libanon|Líbano|Líbano|Libano",
           "Asia/Beirut"),
    "LK": ("94", "94", "Sri Lanka|Sri Lanka|Sri Lanka|Sri Lanka|Sri Lanka|Sri Lanka",
           "Asia/Colombo"),
    "LR": ("231", "231", "Liberia|Liberia|Liberia|Liberia|Libéria|Liberia",
           "Africa/Monrovia"),
    "LS": ("266", "266", "Lesotho|Lesotho|Lesotho|Lesoto|Lesoto|Lesotho",
           "Africa/Maseru"),
    "LT": ("370", "370", "Lithuanie|Lithuania|Litauen|Lituania|Lituânia|Lituania",
           "Europe/Vilnius"),
    "LV": ("371", "371", "Lettonie|Latvia|Lettland|Letonia|Letônia|Lettonia",
           "Europe/Riga"),
    "LY": ("218", "218", "Libye|Libya|Libyen|Libia|Líbia|Libia",
           "Africa/Tripoli"),
    "MA": ("212", "212", "Maroc|Morocco|Marokko|Marruecos|Marrocos|Marocco",
           "Africa/Casablanca"),
    "MD": ("373", "373", "Moldavie|Moldova|Moldau|Moldavia|Moldávia|Moldavia",
           "Europe/Chisinau"),
    "MG": ("261", "261", "Madagascar|Madagascar|Madagaskar|Madagascar|Madagascar|Madagascar",
           "Indian/Antananarivo"),
    "MK": ("389", "389", "Macédoine|Macedonia|Mazedonien|Macedonia|Macedônia|Macedonia",
           "Europe/Skopje"),
    "ML": ("223", "223", "Mali|Mali|Mali|Malí|Mali|Mali",
           "Africa/Bamako"),
    "MN": ("976", "976", "Mongolie|Mongolia|Mongolei|Mongolia|Mongólia|Mongolia",
           "Asia/Ulaanbaatar Asia/Hovd"),
    "MR": ("222", "222", "Mauritanie|Mauritania|Mauretanien|Mauritania|Mauritânia|Mauritania",
           "Africa/Nouakchott"),
    "MW": ("265", "265", "Malawi|Malawi|Malawi|Malaui|Malawi|Malawi",
           "Africa/Blantyre"),
    "MX": ("52", "52", "Mexique|Mexico|Mexiko|México|México|Messico",
           "America/Mexico_City America/Cancun America/Merida America/Monterrey America/Matamoros America/Chihuahua America/Ciudad_Juarez America/Ojinaga America/Mazatlan America/Bahia_Banderas America/Hermosillo America/Tijuana"),
    "MY": ("60", "60", "Malaisie|Malaysia|Malaysia|Malasia|Malásia|Malaysia",
           "Asia/Kuala_Lumpur Asia/Kuching"),
    "MZ": ("258", "258", "Mozambique|Mozambique|Mosambik|Mozambique|Moçambique|Mozambico",
           "Africa/Maputo"),
    "NA": ("264", "264", "Namibie|Namibia|Namibia|Namibia|Namíbia|Namibia",
           "Africa/Windhoek"),
    "NE": ("227", "227", "Niger|Niger|Niger|Níger|Níger|Niger",
           "Africa/Niamey"),
    "NG": ("234", "234", "Nigéria|Nigeria|Nigeria|Nigeria|Nigéria|Nigeria",
           "Africa/Lagos"),
    "NI": ("505", "505", "Nicaragua|Nicaragua|Nicaragua|Nicaragua|Nicarágua|Nicaragua",
           "America/Managua"),
    "NL": ("31", "31", "Pays-Bas|Netherlands|Niederlande|Holanda|Holanda|Paesi Bassi",
           "Europe/Amsterdam"),
    "NO": ("47", "47", "Norvège|Norway|Norwegen|Noruega|Noruega|Norvegia",
           "Europe/Oslo"),
    "NP": ("977", "977", "Népal|Nepal|Nepal|Nepal|Nepal|Nepal",
           "Asia/Kathmandu"),
    "NZ": ("64", "64", "Nouvelle-Zélande|New Zealand|Neuseeland|Nueva Zelanda|Nova Zelândia|Nuova Zelanda",
           "Pacific/Auckland Pacific/Chatham"),
    "OM": ("968", "968", "Oman|Oman|Oman|Omán|Omã|Oman",
           "Asia/Muscat"),
    "PA": ("507", "507", "Panama|Panama|Panama|Panamá|Panamá|Panama",
           "America/Panama"),
    "PE": ("51", "51", "Pérou|Peru|Peru|Perú|Peru|Perù",
           "America/Lima"),
    "PG": ("675", "675", "Papouasie-Nouvelle-Guinée|Papua New Guinea|Papua-Neuguinea|Papúa New Guinea|Papua-Nova Guiné|Papua Nuova Guinea",
           "Pacific/Port_Moresby Pacific/Bougainville"),
    "PH": ("63", "63", "Philippines|Philippines|Philippinen|Filipinas|Filipinas|Filippine",
           "Asia/Manila"),
    "PK": ("92", "92", "Pakistan|Pakistan|Pakistan|Paquistán|Paquistão|Pakistan",
           "Asia/Karachi"),
    "PL": ("48", "48", "Pologne|Poland|Polen|Polonia|Polônia|Polonia",
           "Europe/Warsaw"),
    "PR": ("1", "1787 1939", "Porto Rico|Puerto Rico|Puerto Rico|Puerto Rico|Porto Rico|Puerto Rico",
           "America/Puerto_Rico"),
    "PT": ("351", "351", "Portugal|Portugal|Portugal|Portugal|Portugal|Portogallo",
           "Europe/Lisbon Atlantic/Madeira Atlantic/Azores"),
    "PY": ("595", "595", "Paraguay|Paraguay|Paraguay|Paraguay|Paraguai|Paraguay",
           "America/Asuncion"),
    "QA": ("974", "974", "Qatar|Qatar|Katar|Qatar|Catar|Qatar",
           "Asia/Qatar"),
    "RO": ("40", "40", "Roumanie|Romania|Rumänien|Rumania|Romênia|Romania",
           "Europe/Bucharest"),
    "RS": ("381", "381", "Serbie|Serbia|Serbien|Serbia|Sérvia|Serbia",
           "Europe/Belgrade"),
    "RU": ("7", "7", "Russie|Russia|Russland|Rusia|Rússia|Russia",
           "Europe/Kaliningrad Europe/Moscow Europe/Kirov Europe/Volgograd Europe/Astrakhan Europe/Saratov Europe/Ulyanovsk Europe/Samara Asia/Yekaterinburg Asia/Omsk Asia/Novosibirsk Asia/Barnaul Asia/Tomsk Asia/Novokuznetsk Asia/Krasnoyarsk Asia/Irkutsk Asia/Chita Asia/Yakutsk Asia/Khandyga Asia/Vladivostok Asia/Ust-Nera Asia/Magadan Asia/Sakhalin Asia/Srednekolymsk Asia/Kamchatka Asia/Anadyr"),
    "RW": ("250", "250", "Rwanda|Rwanda|Ruanda|Ruanda|Ruanda|Ruanda",
           "Africa/Kigali"),
    "SA": ("966", "966", "Arabie saoudite|Saudi Arabia|Saudi-Arabien|Arabia Saudita|Arábia Saudita|Arabia Saudita",
           "Asia/Riyadh"),
    "SD": ("249", "249", "Soudan|Sudan|Sudan|Sudán|Sudão|Sudan",
           "Africa/Khartoum"),
    "SE": ("46", "46", "Suède|Sweden|Schweden|Suecia|Suécia|Svezia",
           "Europe/Stockholm"),
    "SG": ("65", "65", "Singapour|Singapore|Singapur|Singapur|Cingapura|Singapore",
           "Asia/Singapore"),
    "SI": ("386", "386", "Slovénie|Slovenia|Slowenien|Eslovenia|Eslovênia|Slovenia",
           "Europe/Ljubljana"),
    "SK": ("421", "421", "Slovaquie|Slovakia|Slowakei|Eslovaquia|Eslováquia|Slovacchia",
           "Europe/Bratislava"),
    "SL": ("232", "232", "Sierra Leone|Sierra Leone|Sierra Leone|Sierra Leona|Serra Leoa|Sierra Leone",
           "Africa/Freetown"),
    "SN": ("221", "221", "Sénégal|Senegal|Senegal|Senegal|Senegal|Senegal",
           "Africa/Dakar"),
    "SO": ("252", "252", "Somalie|Somalia|Somalia|Somalia|Somália|Somalia",
           "Africa/Mogadishu"),
    "SS": ("211", "211", "Sud-Soudan|South Sudan|Südsudan|Sudán del Sur|South Sudan|Sudan del Sud",
           "Africa/Juba"),
    "SV": ("503", "503", "El Salvador|El Salvador|El Salvador|El Salvador|El Salvador|El Salvador",
           "America/El_Salvador"),
    "SZ": ("268", "268", "Swaziland|Swaziland|Swasiland|Suazilandia|Suazilândia|Swaziland",
           "Africa/Mbabane"),
    "TD": ("235", "235", "Tchad|Chad|Tschad|Chad|Chade|Ciad",
           "Africa/Ndjamena"),
    "TG": ("228", "228", "Togo|Togo|Togo|Togo|Togo|Togo",
           "Africa/Lome"),
    "TH": ("66", "66", "Thaïlande|Thailand|Thailand|Tailandia|Tailândia|Thailandia",
           "Asia/Bangkok"),
    "TJ": ("992", "992", "Tadjikistan|Tajikistan|Tadschikistan|Tayikistán|Tadjiquistão|Tagikistan",
           "Asia/Dushanbe"),
    "TM": ("993", "993", "Turkménistan|Turkmenistan|Turkmenistan|Turkmenistán|Turcomenistão|Turkmenistan",
           "Asia/Ashgabat"),
    "TN": ("216", "216", "Tunisie|Tunisia|Tunesien|Túnez|Tunísia|Tunisia",
           "Africa/Tunis"),
    "TR": ("90", "90", "Turquie|Turkey|Türkei|Turquía|Turquia|Turchia",
           "Europe/Istanbul"),
    "TW": ("886", "886", "Taiwan|Taiwan|Taiwan|Taiwán|Taiwan|Taiwan",
           "Asia/Taipei"),
    "TZ": ("255", "255", "Tanzanie|Tanzania|Tansania|Tanzania|Tanzânia|Tanzania",
           "Africa/Dar_es_Salaam"),
    "UA": ("380", "380", "Ukraine|Ukraine|Ukraine|Ucrania|Ucrânia|Ucraina",
           "Europe/Simferopol Europe/Kyiv"),
    "UG": ("256", "256", "Ouganda|Uganda|Uganda|Uganda|Uganda|Uganda",
           "Africa/Kampala"),
    "US": ("1", "1", "États-Unis|United States|Vereinigte Staaten von Amerika|Estados Unidos|Estados Unidos|Stati Uniti",
           "America/New_York America/Detroit America/Kentucky/Louisville America/Kentucky/Monticello America/Indiana/Indianapolis America/Indiana/Vincennes America/Indiana/Winamac America/Indiana/Marengo America/Indiana/Petersburg America/Indiana/Vevay America/Chicago America/Indiana/Tell_City America/Indiana/Knox America/Menominee America/North_Dakota/Center America/North_Dakota/New_Salem America/North_Dakota/Beulah America/Denver America/Boise America/Phoenix America/Los_Angeles America/Anchorage America/Juneau America/Sitka America/Metlakatla America/Yakutat America/Nome America/Adak Pacific/Honolulu"),
    "UY": ("598", "598", "Uruguay|Uruguay|Uruguay|Uruguay|Uruguai|Uruguay",
           "America/Montevideo"),
    "UZ": ("998", "998", "Ouzbékistan|Uzbekistan|Usbekistan|Uzbekistán|Uzbequistão|Uzbekistan",
           "Asia/Samarkand Asia/Tashkent"),
    "VE": ("58", "58", "Vénézuela|Venezuela|Venezuela|Venezuela|Venezuela|Venezuela",
           "America/Caracas"),
    "VN": ("84", "84", "Vietnam|Vietnam|Vietnam|Vietnam|Vietnã|Vietnam",
           "Asia/Ho_Chi_Minh"),
    "YE": ("967", "967", "Yémen|Yemen|Jemen|Yemen|Iêmen|Yemen",
           "Asia/Aden"),
    "ZA": ("27", "27", "Afrique du Sud|South Africa|Südafrika|Sudáfrica|África do Sul|Sudafrica",
           "Africa/Johannesburg"),
    "ZM": ("260", "260", "Zambie|Zambia|Sambia|Zambia|Zâmbia|Zambia",
           "Africa/Lusaka"),
    "ZW": ("263", "263", "Zimbabwe|Zimbabwe|Simbabwe|Zimbabue|Zimbábue|Zimbabwe",
           "Africa/Harare"),
}
_NAME_LANGUAGES = ("fr", "en", "de", "es", "pt", "it")
_COUNTRY_CODES = tuple(sorted(_COUNTRY_DATA))


def _language_code(language: Any, where: str) -> str:
    if not isinstance(language, Enum) or not isinstance(language.value, str):
        raise ValueError(f"{where} takes Language.FR (got {language!r}), never a bare text.")
    code = language.value[:2].lower()
    return code if code in _NAME_LANGUAGES else "en"


class _CountryBehaviour(str):
    """What every ``Country`` knows: ``Country.from_phone("+22890…")``, ``.name_in(Language.FR)``,
    ``.timezones``, ``.calling_code``."""

    __slots__ = ()

    @classmethod
    def from_phone(cls, number: str) -> Optional["Country"]:
        """The country of a phone number, read on its calling code: ``Country.from_phone("+228 90 00 00 00")`` is
        ``Country.TG``. ``None`` when no country of the table has this code. The same reading as the hub's (the
        country a message comes from, ``bot.countries``)."""
        if not isinstance(number, str):
            raise ValueError(f"Country.from_phone(number) takes the number as written, \"+22890000000\" (got {number!r}).")
        if any(ch.isalpha() for ch in number):          # "telegram-22890…", "tc-0b6e…": the id of a channel, not a number
            return None
        digits = "".join(ch for ch in number if ch.isdigit())
        best: Optional[str] = None
        size = 0
        for code, (_, prefixes, _, _) in _COUNTRY_DATA.items():
            for prefix in prefixes.split():
                if len(prefix) > size and digits.startswith(prefix):
                    best, size = code, len(prefix)
        return Country(best) if best else None

    @classmethod
    def depuis_le_numero(cls, numero: str) -> Optional["Country"]:
        """``Country.from_phone`` in French: ``Pays.depuis_le_numero("+22890000000")`` is ``Pays.TG``."""
        return cls.from_phone(numero)

    def name_in(self, language: Any) -> str:
        """The name of the country for a person: ``Country.BR.name_in(Language.FR)`` is ``"Brésil"``. French,
        English, German, Spanish, Portuguese and Italian; English for every other language."""
        names = _COUNTRY_DATA[str(self.value)][2].split("|")
        return names[_NAME_LANGUAGES.index(_language_code(language, "Country.name_in"))]

    def nom_en(self, langue: Any) -> str:
        """``name_in`` in French: ``Pays.BR.nom_en(Langue.FR)`` is ``"Brésil"``."""
        return self.name_in(langue)

    @property
    def calling_code(self) -> str:
        """The calling code, without ``+``: ``Country.TG.calling_code`` is ``"228"``."""
        return _COUNTRY_DATA[str(self.value)][0]

    @property
    def indicatif(self) -> str:
        """``calling_code`` in French."""
        return self.calling_code

    @property
    def timezones(self) -> tuple:
        """The time zones of the country, as ``Timezone`` constants: ``(Timezone.AFRICA_LOME,)`` for ``Country.TG``,
        several for ``Country.US``. Empty when ``technas/bot.py`` is not next to this file."""
        try:
            from .bot import Timezone
        except ImportError:
            return ()
        known = {t.value: t for t in Timezone}
        return tuple(known[z] for z in _COUNTRY_DATA[str(self.value)][3].split() if z in known)

    @property
    def fuseaux(self) -> tuple:
        """``timezones`` in French."""
        return self.timezones


#: A country, by its ISO code: ``Country.TG``, ``Country.FR``. The same table as the prices
#: (``t.functions.message_prices()``): the country of a person is read on their calling code.
Country = Enum("Country", {code: code for code in _COUNTRY_CODES}, type=_CountryBehaviour)
setattr(Country, "__str__", lambda self: str(self.value))      # "TG" on every Python version, as every constant
Country.__doc__ = ("A country, by its ISO code (Country.TG). The same table as the prices: the country of a person is "
                   "read on their calling code (Country.from_phone). Pays in French.")
#: ``Country`` in French: ``Pays.TG``.
Pays = Country


class CountryMessage:
    """What a person of a refused country gets (``bot.countries(…, refusal_message=…)``)::

        CountryMessage("Sorry, we do not deliver to {country} yet.", times=1)
        CountryMessage.silent()                   # nothing at all

    ``{country}`` is the name of the country of the person, in their language. ``times``: at most this many per
    person and per day (1 to 5). Without it, Technas sends its own apology, once a day, in the language of the
    person (« Sorry, this service is not available in your country (Brazil) yet. »). Each one sent is a service
    message: counted in your envelope, at the price of that country. ``MessageDePays("Désolé, {pays} …")`` in French.
    """

    __slots__ = ("text", "times", "is_silent")

    def __init__(self, text: str, times: int = 1) -> None:
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_LIMIT_MESSAGE:
            raise ValueError(f"CountryMessage(text) is a text of 1 to {MAX_LIMIT_MESSAGE} characters; "
                             "CountryMessage.silent() sends nothing.")
        if isinstance(times, bool) or not isinstance(times, int) or not 1 <= times <= MAX_LIMIT_MESSAGE_TIMES:
            raise ValueError(f"CountryMessage(times=…) is a whole number from 1 to {MAX_LIMIT_MESSAGE_TIMES} "
                             f"(got {times!r}).")
        self.text: Optional[str] = text.strip()
        self.times = times
        self.is_silent = False

    @classmethod
    def silent(cls) -> "CountryMessage":
        """No answer to a refused country: the message is only logged."""
        message = cls.__new__(cls)
        message.text, message.times, message.is_silent = None, 1, True
        return message

    def __repr__(self) -> str:
        return f"{type(self).__name__}.silent()" if self.is_silent else f"{type(self).__name__}({self.text!r}, times={self.times})"

    def to_wire(self) -> dict:
        return {"silence": True} if self.is_silent else {"texte": self.text, "fois": self.times}


class MessageDePays(CountryMessage):
    """``CountryMessage`` in French: ``MessageDePays("Désolé, nous ne livrons pas encore {pays}.", fois=1)``,
    ``MessageDePays.silence()``. ``{pays}`` : le nom du pays de la personne, dans sa langue."""

    __slots__ = ()

    def __init__(self, texte: str, fois: int = 1) -> None:
        super().__init__(texte, fois)

    @classmethod
    def silence(cls) -> "MessageDePays":
        return cls.silent()  # type: ignore[return-value]


def _countries(given: tuple, what: str) -> List[str]:
    if not given:
        raise ValueError(f"{what}(Country.TG, …): at least one country.")
    codes = []
    for c in given:
        if not isinstance(c, Country):
            raise ValueError(f"{what} takes Country.XX (got {c!r}), never a bare text.")
        codes.append(c.value)
    return sorted(set(codes))


class Allowed:
    """Only these countries reach the bot: ``bot.countries(Allowed(Country.TG, Country.BJ))``. ``Autorises`` in
    French."""

    __slots__ = ("countries",)

    def __init__(self, *countries: Country) -> None:
        self.countries = _countries(countries, "Allowed")

    def __repr__(self) -> str:
        return "Allowed(" + ", ".join(f"Country.{c}" for c in self.countries) + ")"


class Blocked:
    """Every country but these: ``bot.countries(Blocked(Country.FR))``. ``Interdits`` in French."""

    __slots__ = ("countries",)

    def __init__(self, *countries: Country) -> None:
        self.countries = _countries(countries, "Blocked")

    def __repr__(self) -> str:
        return "Blocked(" + ", ".join(f"Country.{c}" for c in self.countries) + ")"


#: The highest price of a minute ``MaxPricePerMinute`` takes, in euros.
MAX_PRICE_PER_MINUTE_EUR = 10


class MaxPricePerMessage:
    """Refuses every country whose message costs more (a service message, Meta's price × 2):
    ``bot.countries(MaxPricePerMessage(eur=0.01))``. ``PrixMaxParMessage(euros=0.01)`` in French."""

    __slots__ = ("eur",)

    def __init__(self, *, eur: float) -> None:
        if isinstance(eur, bool) or not isinstance(eur, (int, float)) or not 0 < eur <= 1:
            raise ValueError(f"MaxPricePerMessage(eur=…) is a price in euros, above 0 and at most 1 (got {eur!r}).")
        self.eur = float(eur)

    def __repr__(self) -> str:
        return f"MaxPricePerMessage(eur={self.eur})"


class MaxPricePerMinute:
    """Refuses the calls of every country whose minute costs more: ``bot.countries(MaxPricePerMinute(eur=0.08))``.
    The same rule as ``MaxPricePerMessage``, for calls: the voice says the apology, then hangs up.
    ``PrixMaxParMinute(euros=0.08)`` in French."""

    __slots__ = ("eur",)

    def __init__(self, *, eur: float) -> None:
        if (isinstance(eur, bool) or not isinstance(eur, (int, float)) or not 0 < eur <= MAX_PRICE_PER_MINUTE_EUR
                or int(round(eur * 1_000_000)) < 1):
            raise ValueError(f"MaxPricePerMinute(eur=…) is a price in euros, above 0 and at most "
                             f"{MAX_PRICE_PER_MINUTE_EUR} (got {eur!r}).")
        self.eur = float(eur)

    def __repr__(self) -> str:
        return f"MaxPricePerMinute(eur={self.eur})"


class Autorises(Allowed):
    """``Allowed`` in French: ``Autorises(Pays.TG, Pays.BJ)``."""
    __slots__ = ()


class Interdits(Blocked):
    """``Blocked`` in French: ``Interdits(Pays.FR)``."""
    __slots__ = ()


class PrixMaxParMessage(MaxPricePerMessage):
    """``MaxPricePerMessage`` in French: ``PrixMaxParMessage(euros=0.01)``."""
    __slots__ = ()

    def __init__(self, *, euros: float) -> None:
        super().__init__(eur=euros)


class PrixMaxParMinute(MaxPricePerMinute):
    """``MaxPricePerMinute`` in French: ``PrixMaxParMinute(euros=0.08)``."""
    __slots__ = ()

    def __init__(self, *, euros: float) -> None:
        super().__init__(eur=euros)


def countries_to_wire(rules: tuple, message: Optional["LimitMessage"]) -> dict:
    """The ``pays`` field of the manifest (and the body the hub keeps when it is set without deploying)."""
    wire: dict = {}
    for rule in rules:
        if isinstance(rule, (Allowed, Blocked)):
            if "autorises" in wire or "interdits" in wire:
                raise ValueError("One Allowed(…) OR one Blocked(…), not both and not twice.")
            wire["autorises" if isinstance(rule, Allowed) else "interdits"] = list(rule.countries)
        elif isinstance(rule, MaxPricePerMessage):
            if "prix_max_ueur" in wire:
                raise ValueError("One MaxPricePerMessage(eur=…) at most.")
            wire["prix_max_ueur"] = int(round(rule.eur * 1_000_000))
        elif isinstance(rule, MaxPricePerMinute):
            if "prix_max_minute_ueur" in wire:
                raise ValueError("One MaxPricePerMinute(eur=…) at most.")
            wire["prix_max_minute_ueur"] = int(round(rule.eur * 1_000_000))
        else:
            raise ValueError("countries take Allowed(…), Blocked(…), MaxPricePerMessage(eur=…) or "
                             f"MaxPricePerMinute(eur=…) (got {rule!r}).")
    if not wire:
        raise ValueError("countries(Allowed(Country.TG)): at least one rule.")
    if message is not None:
        if not isinstance(message, (LimitMessage, CountryMessage)):
            raise ValueError("refusal_message=CountryMessage(\"…{country}…\", times=1), never a bare text.")
        if isinstance(message, LimitMessage):
            _one_text(message, "The message of a refused country")
        wire["mot"] = message.to_wire()
    return wire


#: The longest wait for a burst, in seconds.
MAX_BURST_WAIT_S = 5.0


class BurstGrouping:
    """How long Technas waits for the person to stop typing before your bot gets their messages::

        bot.group_bursts(BurstGrouping(wait_s=3))

    A person who writes in three bubbles, or forwards five photos at once, reaches ``@bot.on_message`` ONCE:
    ``message.texts`` holds every text in order (``message.text`` joins them with a new line), ``message.medias``
    every file (``message.media`` is the first one). A message alone is unchanged (``texts`` has one text).
    ``wait_s``: 0 (every message reaches your code at once, as before) to 5 seconds. Without this call Technas waits
    2.5 seconds. A tap, a shared place, « stop » or a payment word never waits.
    ``Regroupement(attente_s=3)`` is the same object in French.
    """

    __slots__ = ("wait_s",)

    def __init__(self, wait_s: float = 2.5) -> None:
        if isinstance(wait_s, bool) or not isinstance(wait_s, (int, float)) or not 0 <= wait_s <= MAX_BURST_WAIT_S:
            raise ValueError(f"BurstGrouping(wait_s=…) is a number of seconds from 0 to {MAX_BURST_WAIT_S:g} "
                             f"(got {wait_s!r}).")
        self.wait_s = float(wait_s)

    def __repr__(self) -> str:
        return f"BurstGrouping(wait_s={self.wait_s:g})"

    def to_wire(self) -> dict:
        return {"attente_s": self.wait_s}


class Regroupement(BurstGrouping):
    """``BurstGrouping`` in French: ``bot.regrouper(Regroupement(attente_s=3))``."""

    __slots__ = ()

    def __init__(self, attente_s: float = 2.5) -> None:
        super().__init__(wait_s=attente_s)
