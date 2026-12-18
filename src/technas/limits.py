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
from typing import Any, Mapping, Optional, Union

__all__ = ["Limit", "Period", "LimitReached", "PerUser"]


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
