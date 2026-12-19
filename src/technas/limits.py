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
from typing import Any, List, Mapping, Optional, Union

__all__ = ["Limit", "Period", "LimitReached", "PerUser", "Threshold", "Seuil", "TopUpMethod", "AutoTopUp", "RechargeAuto",
           "LimitMessage", "MessageDeLimite", "EnvelopeAlert"]


class Limit(str, Enum):
    """The limits, with the codes the Console shows."""

    # WhatsApp messages (per person: the bot stops answering that person until midnight UTC)
    MESSAGES_PER_PERSON_DAY = "messages_per_person_day"
    TEAM_MESSAGES_PER_PERSON_DAY = "team_messages_per_person_day"
    BURST_PER_PERSON = "burst_per_person"
    MESSAGE_SIZE = "message_size"
    HANDOFF_NOTICES_PER_HOUR = "handoff_notices_per_hour"
    # AI
    AI_TOKENS_PER_DAY = "ai_tokens_per_day"
    AI_CREDITS = "ai_credits"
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


class PerUser:
    """A limit YOU put on each person who writes to your bot: ``messages`` per ``Period.DAY`` or ``Period.MONTH``.

        bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(messages=1000, per=Period.MONTH))

    The day and the month are those of the conversation (the time zone of the bot). Past a limit, the message
    does not reach ``@bot.on_message``: ``@bot.on_limit`` receives it (a ``PersonLimitReached``), or, without
    it, the person gets a short default sentence once per period. Each limit is also a setting of the bot
    (``messages_per_day``, ``messages_per_month``, or ``setting=``): change it with ``technas settings set``,
    without deploying. ``ctx.limits.grant(…)`` lifts it for one person. Without ``bot.limits``, Technas still
    puts 100 messages a day and 1,500 a month on each person, and a daily limit is held to 500 at most: you adjust
    it, you never remove it. The anti-abuse cap of Technas (500 messages a day per person) stays above it.
    """

    __slots__ = ("messages", "per", "setting")

    def __init__(self, *, messages: int, per: Period = Period.DAY, setting: Optional[str] = None) -> None:
        if isinstance(messages, bool) or not isinstance(messages, int) or not 1 <= messages <= MAX_MESSAGES_PER_USER:
            raise ValueError(f"PerUser(messages=…) is a whole number from 1 to {MAX_MESSAGES_PER_USER:,} "
                             f"(got {messages!r}).")
        if per not in (Period.DAY, Period.MONTH):
            raise ValueError(f"PerUser(per=…) is Period.DAY or Period.MONTH (got {per!r}).")
        self.messages = messages
        self.per = Period(per)
        self.setting = setting or _SETTING_OF[self.per]

    def __repr__(self) -> str:
        return f"PerUser(messages={self.messages}, per=Period.{self.per.name})"

    def to_wire(self) -> dict:
        return {"messages": self.messages, "periode": "jour" if self.per is Period.DAY else "mois",
                "reglage": self.setting}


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


class LimitMessage:
    """What a person gets when they go past a limit, without writing a function::

        bot.limits(PerUser(messages=50, per=Period.DAY), message=LimitMessage("See you tomorrow!", times=1))

    ``times``: how many times this text is sent to one person in a period (1 to 5); after that, silence. A
    ``@bot.on_limit`` you write comes first. This refusal does not count in the limit of the person, and the
    anti-abuse cap of Technas stays above. ``MessageDeLimite("À demain !", fois=1)`` is the same object in French.
    """

    __slots__ = ("text", "times")

    def __init__(self, text: str, times: int = 1) -> None:
        if not isinstance(text, str) or not 1 <= len(text.strip()) <= MAX_LIMIT_MESSAGE:
            raise ValueError(f"LimitMessage(text) is a text of 1 to {MAX_LIMIT_MESSAGE} characters.")
        if isinstance(times, bool) or not isinstance(times, int) or not 1 <= times <= MAX_LIMIT_MESSAGE_TIMES:
            raise ValueError(f"LimitMessage(times=…) is a whole number from 1 to {MAX_LIMIT_MESSAGE_TIMES} "
                             f"(got {times!r}).")
        self.text = text.strip()
        self.times = times

    def __repr__(self) -> str:
        return f"LimitMessage({self.text!r}, times={self.times})"

    def to_wire(self) -> dict:
        return {"texte": self.text, "fois": self.times}


class MessageDeLimite(LimitMessage):
    """``LimitMessage`` in French: ``MessageDeLimite("À demain !", fois=1)``."""

    __slots__ = ()

    def __init__(self, texte: str, fois: int = 1) -> None:
        super().__init__(texte, times=fois)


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

_COUNTRY_CODES = (
    "AE AF AL AM AO AR AT AU AZ BD BE BF BG BH BI BJ BO BR BW BY CA CG CH CI CL CM CN CO CR CZ DE DK DO DZ EC EG ER ES "
    "ET FI FR GA GB GE GH GM GR GT GW HK HN HR HT HU ID IE IL IN IQ IT JM JO JP KE KH KW KZ LA LB LK LR LS LT LV LY MA "
    "MD MG MK ML MN MR MW MX MY MZ NA NE NG NI NL NO NP NZ OM PA PE PG PH PK PL PR PT PY QA RO RS RU RW SA SD SE SG SI "
    "SK SL SN SO SS SV SZ TD TG TH TJ TM TN TR TW TZ UA UG US UY UZ VE VN YE ZA ZM ZW").split()

#: A country, by its ISO code: ``Country.TG``, ``Country.FR``. The same table as the prices
#: (``t.functions.message_prices()``): the country of a person is read on their calling code.
Country = Enum("Country", {code: code for code in _COUNTRY_CODES}, type=str)
Country.__doc__ = ("A country, by its ISO code (Country.TG). The same table as the prices: the country of a person is "
                   "read on their calling code. Pays in French.")
#: ``Country`` in French: ``Pays.TG``.
Pays = Country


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
        else:
            raise ValueError(f"countries take Allowed(…), Blocked(…) or MaxPricePerMessage(eur=…) (got {rule!r}).")
    if not wire:
        raise ValueError("countries(Allowed(Country.TG)): at least one rule.")
    if message is not None:
        if not isinstance(message, LimitMessage):
            raise ValueError("message=LimitMessage(\"…\", times=1), never a bare text.")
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
