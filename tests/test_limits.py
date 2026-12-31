"""A limit reached is a typed error, never raw JSON (18/12/2026).

That day the WhatsApp hub cut a number without saying so. Now every limit is shown in the Console, and a call that
hits one raises ``LimitReached`` with the limit as a ``Limit`` constant, whatever the product. ``LimitReached`` is
also the error of its product: code that already catches ``WhatsAppError`` or ``TechnasPayError`` keeps working.
"""

from __future__ import annotations

import httpx
import pytest
from technas_pay import TechnasPayError

from technas import Limit, LimitReached, Period, Technas
from technas.functions import FunctionsError
from technas.pay import Country, Currency, Customer, Money, PayLimitReached
from technas.whatsapp import WhatsAppError

SECRET = "tps_test_pk_demo12345678.whsec_demo"
SANDBOX_DAY = {"code": "sandbox_rate_limited", "message": "Test keys are limited to 5000 requests per day.",
               "limit": 5000, "period": "day", "limit_code": "sandbox_requests_per_day", "retry_after": 3600}


def _technas(status: int, body: dict, headers: dict | None = None) -> Technas:
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(status, json=body, headers=headers or {}))))


def test_whatsapp_a_test_key_out_of_requests_for_the_day():
    t = _technas(429, SANDBOX_DAY)
    with pytest.raises(LimitReached) as caught:
        t.whatsapp.lines.list()
    e = caught.value
    assert e.limit is Limit.SANDBOX_REQUESTS_PER_DAY and e.value == 5000 and e.period is Period.DAY
    assert e.retry_after == 3600
    assert isinstance(e, WhatsAppError) and e.code == "sandbox_rate_limited" and e.status == 429


def test_functions_the_key_per_minute():
    t = _technas(429, {"code": "rate_limited", "message": "Too many requests", "limit_code": "api_requests_per_minute",
                       "limit": 120, "period": "minute", "retry_after": 60})
    with pytest.raises(FunctionsError) as caught:
        t.functions.list()
    assert isinstance(caught.value, LimitReached) and caught.value.limit is Limit.API_REQUESTS_PER_MINUTE


def test_ai_reads_retry_after_from_the_header():
    t = _technas(429, {"code": "rate_limited", "message": "Too many requests"}, {"Retry-After": "17"})
    with pytest.raises(LimitReached) as caught:
        t.llm.chat(model="fast", messages=[{"role": "user", "content": "Bonjour"}])
    assert caught.value.retry_after == 17 and caught.value.limit is None       # the server named no limit


def test_a_limit_this_version_does_not_know_stays_readable():
    t = _technas(429, {**SANDBOX_DAY, "limit_code": "a_limit_from_tomorrow", "period": "fortnight"})
    with pytest.raises(LimitReached) as caught:
        t.whatsapp.lines.list()
    assert caught.value.limit == "a_limit_from_tomorrow" and caught.value.period == "fortnight"


def test_other_errors_are_not_limits():
    t = _technas(404, {"code": "not_found", "message": "No such line"})
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.lines.list()
    assert not isinstance(caught.value, LimitReached)


def test_pay_a_429_is_a_limit_and_still_a_technas_pay_error():
    t = _technas(429, SANDBOX_DAY, {"Retry-After": "3600"})
    with pytest.raises(PayLimitReached) as caught:
        t.pay.payments.create(amount=Money(5000, Currency.XOF), reference="order-42",
                              customer=Customer(email="awa@example.com", name="Awa", country=Country.TG),
                              return_url="https://example.com/thanks")
    assert isinstance(caught.value, TechnasPayError) and isinstance(caught.value, LimitReached)
    assert caught.value.status == 429 and caught.value.code == "sandbox_rate_limited"


def test_pay_other_refusals_pass_unchanged():
    t = _technas(409, {"code": "reference_conflict", "message": "Reference already used"})
    with pytest.raises(TechnasPayError) as caught:
        t.pay.payments.get_by_reference("order-42")
    assert not isinstance(caught.value, LimitReached) and caught.value.code == "reference_conflict"


def test_each_limit_of_the_console_is_a_constant():
    codes = {"messages_per_person_day", "team_messages_per_person_day", "burst_per_person", "message_size",
             "handoff_notices_per_hour", "group_turns_per_hour",
             "group_taps_per_person_hour", "group_taps_per_day", "ai_tokens_per_day", "ai_credits", "function_calls_per_day",
             "function_calls_per_minute", "function_concurrent_calls", "pending_reminders", "scheduled_sends_per_run",
             "web_requests_per_day",
             "web_requests_per_minute", "web_requests_per_visitor_minute", "api_requests_per_minute",
             "sandbox_requests_per_minute", "sandbox_requests_per_day", "collect_cap_individual",
             "account_messages_per_day", "account_messages_per_month", "bot_messages_per_user_day",
             "bot_messages_per_user_month", "images_per_day", "images_concurrent"}
    assert {limit.value for limit in Limit} == codes
    assert str(Limit.AI_CREDITS) == "ai_credits"
