"""0.10.0: an amount says its currency. ``Money``, ``Currency``, ``Customer``, ``Country`` and ``PaymentMethod``
are objects in front of the thin payment client: each test reads the request that leaves, body for body. The old
form (a bare number, a dict, texts) sends exactly what it sent in 0.9.0."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from technas_pay import TechnasPayError

import technas
from technas import Technas
from technas import pay as module
from technas.cli import main
from technas.pay import Country, Currency, Customer, Money, PaymentMethod

ROOT = Path(__file__).resolve().parent.parent
SECRET = "tps_test_pk_demo12345678.whsec_demo"


def _client():
    """A client whose requests stop here: (t, the bodies sent, in order)."""
    sent: list = []

    def answer(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append((request.url.path, body))
        if request.url.path == "/v1/balance/top-ups":
            return httpx.Response(200, json={"id": "t-1", "amount": body["amount"], "currency": body["currency"],
                                             "status": "pending", "checkout_url": "https://pay.example.com/t/1"})
        return httpx.Response(200, json={"id": "p-1", "status": "pending", "reference": body["reference"],
                                         "amount": body["amount"], "currency": body.get("currency"),
                                         "checkout_url": "https://pay.example.com/p/1"})

    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer))), sent


def _refusal(build) -> TechnasPayError:
    with pytest.raises(TechnasPayError) as refused:
        build()
    assert refused.value.status == 0          # before any call
    return refused.value


# ── The constants ────────────────────────────────────────────────────────────────────────────

def test_the_currencies_are_the_ones_the_payment_service_knows_each_with_its_decimals():
    assert {c.name: c.decimals for c in Currency} == {
        "XOF": 0, "XAF": 0,
        "GHS": 2, "NGN": 2, "KES": 2, "GNF": 0, "CDF": 2, "RWF": 0, "UGX": 0, "TZS": 2, "ZMW": 2, "MWK": 2, "MZN": 2, "SLE": 2,
        "EUR": 2, "USD": 2,
        "BIF": 0, "CLP": 0, "DJF": 0, "JPY": 0, "KMF": 0, "KRW": 0, "MGA": 0, "PYG": 0, "VND": 0, "VUV": 0, "XPF": 0,
        "BHD": 3, "JOD": 3, "KWD": 3, "OMR": 3, "TND": 3,
    }
    assert all(c.value == c.name for c in Currency)
    # What a person reads: FCFA for the two CFA francs, the code for every other currency.
    assert {c.name: c.label for c in Currency if c.label != c.value} == {"XOF": "FCFA", "XAF": "FCFA"} and type(Currency.EUR.label) is str
    assert Currency.XOF == "XOF" and str(Currency.EUR) == "EUR" and f"{Currency.XAF}" == "XAF" and repr(Currency.XOF) == "Currency.XOF"


def test_the_countries_are_the_cfa_franc_zone_and_the_ones_open_outside_it():
    assert {c.name: c.currency for c in Country} == {
        "BJ": Currency.XOF, "BF": Currency.XOF, "CI": Currency.XOF, "GW": Currency.XOF, "ML": Currency.XOF, "NE": Currency.XOF,
        "SN": Currency.XOF, "TG": Currency.XOF,
        "CM": Currency.XAF, "CF": Currency.XAF, "CG": Currency.XAF, "GA": Currency.XAF, "GQ": Currency.XAF, "TD": Currency.XAF,
        "GH": None, "NG": None, "KE": None, "GN": None, "CD": None, "RW": None, "UG": None, "TZ": None, "ZM": None, "MW": None,
        "MZ": None, "SL": None,
    }
    assert all(c.value == c.name for c in Country) and Country.TG == "TG" and repr(Country.TG) == "Country.TG"


def test_the_thin_client_agrees_on_the_cfa_franc_zone():
    from technas_pay import CURRENCY_BY_COUNTRY

    assert {c.value: c.currency.value for c in Country if c.currency} == CURRENCY_BY_COUNTRY
    assert (PaymentMethod.MOBILE_MONEY, PaymentMethod.CARD) == ("mobile_money", "card")
    assert module.__all__ == ["Pay", "Money", "Currency", "Customer", "Country", "PaymentMethod", "PaymentStatus", "PayLimitReached"]


# ── Money ────────────────────────────────────────────────────────────────────────────────────

def test_a_money_holds_its_amount_and_its_currency_and_reads_well():
    price = Money(5000, Currency.XOF)
    assert (price.amount, price.currency, str(price), repr(price)) == (5000, Currency.XOF, "5 000 FCFA", "Money(5000, Currency.XOF)")
    assert isinstance(price.amount, Decimal) and price.to_wire() == 5000 and isinstance(price.to_wire(), int)
    euros = Money(12.5, Currency.EUR)
    assert (euros.amount, str(euros), euros.to_wire()) == (Decimal("12.50"), "12.50 EUR", 12.5)
    assert str(Money(1234567, Currency.XAF)) == "1 234 567 FCFA" and repr(Money(5, Currency.XAF)) == "Money(5, Currency.XAF)" and str(Money("1.5", Currency.TND)) == "1.500 TND"
    assert str(Money(12, Currency.EUR)) == "12.00 EUR" and Money(12, Currency.EUR).to_wire() == 12
    # The same amount, however it was written.
    assert Money(12.5, Currency.EUR) == Money("12.50", Currency.EUR) == Money(Decimal("12.5"), Currency.EUR)
    assert Money(5000.0, Currency.XOF) == price and hash(Money("5000", Currency.XOF)) == hash(price)
    assert price != Money(5000, Currency.XAF) and price != Money.cfa(5000) and price != 5000


def test_money_cfa_writes_no_currency():
    price = Money.cfa(5000)
    assert (price.amount, price.currency, str(price), repr(price), price.to_wire()) == (5000, None, "5 000 FCFA", "Money.cfa(5000)", 5000)
    assert Money.cfa("5000") == Money.cfa(Decimal("5000")) == price


def test_a_money_never_changes():
    price = Money(5000, Currency.XOF)
    with pytest.raises(AttributeError, match="A Money never changes"):
        price.amount = 1
    with pytest.raises(AttributeError, match="A Money never changes"):
        price.other = 1
    with pytest.raises(AttributeError, match="A Money never changes"):
        del price._amount
    assert price.amount == 5000


@pytest.mark.parametrize("build, said", [
    (lambda: Money(0, Currency.XOF), "An amount is greater than zero (got 0): write Money(5000, Currency.XOF)."),
    (lambda: Money(-3, Currency.EUR), "An amount is greater than zero (got -3): write Money(12.5, Currency.EUR)."),
    (lambda: Money(True, Currency.XOF), "An amount is a number (got a bool): write Money(5000, Currency.XOF)."),
    (lambda: Money(None, Currency.EUR), "An amount is a number (got nothing): write Money(12.5, Currency.EUR)."),
    (lambda: Money([5000], Currency.XOF), "An amount is a number (got a list): write Money(5000, Currency.XOF)."),
    (lambda: Money("cinq", Currency.XOF), "An amount is a number, and 'cinq' is not one: write Money(5000, Currency.XOF)."),
    (lambda: Money(float("nan"), Currency.EUR), "An amount is a number, and nan is not one: write Money(12.5, Currency.EUR)."),
    (lambda: Money(float("inf"), Currency.EUR), "An amount is a number, and inf is not one: write Money(12.5, Currency.EUR)."),
    (lambda: Money(12.5, Currency.XOF),
     "An amount in XOF is a whole number (got 12.5): it is written in the main unit, never multiplied by 100."),
    (lambda: Money("5000.5", Currency.XAF),
     "An amount in XAF is a whole number (got '5000.5'): it is written in the main unit, never multiplied by 100."),
    (lambda: Money(12.345, Currency.EUR),
     "An amount in EUR has 2 decimals at most (got 12.345): it is written in the main unit, never multiplied by 100."),
    (lambda: Money(0.1 + 0.2, Currency.EUR),
     "An amount in EUR has 2 decimals at most (got 0.30000000000000004): it is written in the main unit, never multiplied by 100."),
    (lambda: Money(Decimal("1.2345"), Currency.TND),
     "An amount in TND has 3 decimals at most (got Decimal('1.2345')): it is written in the main unit, never multiplied by 100."),
    (lambda: Money(5000, "XOF"),
     "The currency of an amount is a Currency (got a str): write Money(5000, Currency.XOF), or Money.cfa(5000) for CFA francs "
     "whose currency follows the country of the customer."),
    (lambda: Money(5000),
     "The currency of an amount is a Currency (got nothing): write Money(5000, Currency.XOF), or Money.cfa(5000) for CFA francs "
     "whose currency follows the country of the customer."),
    (lambda: Money.cfa(12.5),
     "An amount in CFA francs is a whole number (got 12.5): it is written in the main unit, never multiplied by 100."),
    (lambda: Money.cfa(0), "An amount is greater than zero (got 0): write Money.cfa(5000)."),
    (lambda: Money.cfa(False), "An amount is a number (got a bool): write Money.cfa(5000)."),
])
def test_money_refuses_what_is_not_an_amount_with_a_sentence(build, said):
    refused = _refusal(build)
    assert (str(refused), refused.code) == (said, "invalid_amount")


# ── Customer ─────────────────────────────────────────────────────────────────────────────────

def test_a_customer_holds_what_was_said_and_sends_nothing_else():
    awa = Customer(email=" awa@example.com ", name=" Awa Mensah ", phone="+22890000000", country=Country.TG)
    assert (awa.email, awa.name, awa.phone, awa.country) == ("awa@example.com", "Awa Mensah", "+22890000000", Country.TG)
    assert awa.to_wire() == {"email": "awa@example.com", "name": "Awa Mensah", "phone": "+22890000000", "country": "TG"}
    assert type(awa.to_wire()["country"]) is str
    assert Customer(email="awa@example.com", name="Awa").to_wire() == {"email": "awa@example.com", "name": "Awa"}
    assert repr(awa) == "Customer(email='awa@example.com', name='Awa Mensah', phone='+22890000000', country=Country.TG)"
    assert Customer(email="awa@example.com", name="A" * 120).name == "A" * 120
    assert awa == Customer(email="awa@example.com", name="Awa Mensah", phone="+22890000000", country="tg")
    with pytest.raises(AttributeError, match="A Customer never changes"):
        awa.name = "Kofi"


def test_a_country_without_a_constant_is_written_in_two_letters():
    assert Customer(email="awa@example.com", name="Awa", country="tg").country is Country.TG
    paris = Customer(email="lea@example.com", name="Léa", country="fr")
    assert paris.country == "FR" and not isinstance(paris.country, Country) and paris.to_wire()["country"] == "FR"


CUSTOMER = 'Customer(email="awa@example.com", name="Awa")'


@pytest.mark.parametrize("given, said", [
    ({"email": 3, "name": "Awa"}, f"The e-mail of a customer is a text (got a int): write {CUSTOMER}."),
    ({"email": None, "name": "Awa"}, f"The e-mail of a customer is a text (got nothing): write {CUSTOMER}."),
    ({"email": "", "name": "Awa"}, f"The e-mail of a customer is ONE address, and '' is not one: write {CUSTOMER}."),
    ({"email": "awa", "name": "Awa"}, f"The e-mail of a customer is ONE address, and 'awa' is not one: write {CUSTOMER}."),
    ({"email": "awa@example.com, kofi@example.com", "name": "Awa"},
     f"The e-mail of a customer is ONE address, and 'awa@example.com, kofi@example.com' is not one: write {CUSTOMER}."),
    ({"email": "awa@example.com", "name": None}, f"The name of a customer is a text (got nothing): write {CUSTOMER}."),
    ({"email": "awa@example.com", "name": "  "}, f"The name of a customer is empty: write the name of the person, e.g. {CUSTOMER}."),
    ({"email": "awa@example.com", "name": "A" * 121}, "The name of a customer has 121 characters, 120 at most."),
    ({"email": "awa@example.com", "name": "Awa", "phone": "90000000"},
     'The phone of a customer starts with + and the country code, 7 to 15 digits in all, e.g. "+22890000000" (got \'90000000\'). '
     "Leave it out when you do not know it."),
    ({"email": "awa@example.com", "name": "Awa", "phone": "+228 90 00 00 00"},
     'The phone of a customer starts with + and the country code, 7 to 15 digits in all, e.g. "+22890000000" '
     "(got '+228 90 00 00 00'). Leave it out when you do not know it."),
    ({"email": "awa@example.com", "name": "Awa", "phone": 22890000000},
     'The phone of a customer starts with + and the country code, 7 to 15 digits in all, e.g. "+22890000000" (got 22890000000). '
     "Leave it out when you do not know it."),
    ({"email": "awa@example.com", "name": "Awa", "phone": "+123456"},
     'The phone of a customer starts with + and the country code, 7 to 15 digits in all, e.g. "+22890000000" (got \'+123456\'). '
     "Leave it out when you do not know it."),
    ({"email": "awa@example.com", "name": "Awa", "country": "Togo"},
     "The country of a customer is a Country, e.g. Country.TG, or the two letters of a country that has no constant here "
     "(got 'Togo'). Leave it out when you do not know it."),
    ({"email": "awa@example.com", "name": "Awa", "country": 228},
     "The country of a customer is a Country, e.g. Country.TG, or the two letters of a country that has no constant here "
     "(got 228). Leave it out when you do not know it."),
])
def test_customer_refuses_what_the_service_would_refuse_with_a_sentence(given, said):
    refused = _refusal(lambda: Customer(**given))
    assert (str(refused), refused.code) == (said, "invalid_request")


# ── The request that leaves ──────────────────────────────────────────────────────────────────

AWA = {"email": "awa@example.com", "name": "Awa"}
COMMON = {"reference": "order-42", "return_url": "https://example.com/thanks"}


def test_a_money_with_its_currency_sends_the_amount_as_it_is_and_the_currency():
    t, sent = _client()
    payment = t.pay.payments.create(amount=Money(5000, Currency.XOF), customer=Customer(**AWA), **COMMON)
    assert sent == [("/v1/payments", {"amount": 5000, "reference": "order-42", "customer": AWA,
                                      "return_url": "https://example.com/thanks", "metadata": {}, "currency": "XOF"})]
    assert (payment.checkout_url, payment.currency) == ("https://pay.example.com/p/1", "XOF")       # what create gives did not change


def test_money_cfa_without_a_country_sends_no_currency_the_payer_chooses():
    t, sent = _client()
    t.pay.payments.create(amount=Money.cfa(5000), customer=Customer(**AWA), **COMMON)
    assert sent[0][1] == {"amount": 5000, "reference": "order-42", "customer": AWA,
                          "return_url": "https://example.com/thanks", "metadata": {}}


@pytest.mark.parametrize("country, currency", [(Country.TG, "XOF"), (Country.CM, "XAF")])
def test_money_cfa_with_a_country_of_the_zone_takes_its_cfa_franc(country, currency):
    t, sent = _client()
    t.pay.payments.create(amount=Money.cfa(5000), customer=Customer(country=country, **AWA), **COMMON)
    assert sent[0][1] == {"amount": 5000, "reference": "order-42", "customer": {**AWA, "country": country.value},
                          "return_url": "https://example.com/thanks", "metadata": {}, "currency": currency}


def test_money_cfa_is_exactly_the_bare_number():
    t, sent = _client()
    for customer in (AWA, {**AWA, "country": "TG"}, {**AWA, "country": "GH"}):
        t.pay.payments.create(amount=5000, customer=customer, **COMMON)
        t.pay.payments.create(amount=Money.cfa(5000), customer=Customer(**customer), **COMMON)
    assert sent[0] == sent[1] and sent[2] == sent[3] and sent[4] == sent[5]
    assert "currency" not in sent[4][1]                    # outside the zone nothing is guessed: the service answers


def test_a_card_payment_sends_its_decimals_and_its_currency():
    t, sent = _client()
    t.pay.payments.create(amount=Money(12.5, Currency.EUR), customer=Customer(**AWA), method=PaymentMethod.CARD, **COMMON)
    t.pay.payments.create(amount=Money(Decimal("12.50"), Currency.EUR), customer=AWA, method="card", **COMMON)
    t.pay.payments.create(amount=12.5, customer=AWA, method="card", currency="EUR", **COMMON)          # the old form
    expected = {"amount": 12.5, "reference": "order-42", "customer": AWA, "return_url": "https://example.com/thanks",
                "metadata": {}, "method": "card", "currency": "EUR"}
    assert [body for _, body in sent] == [expected, expected, expected]
    assert type(json.loads(json.dumps(sent[0][1]))["method"]) is str


def test_the_old_form_sends_exactly_the_request_of_0_9_0():
    # 0.9.0 handed everything to the thin client untouched: the bodies below were read on the tag v0.9.0.
    t, sent = _client()
    t.pay.payments.create(amount=5000, reference="order-42", customer={"email": "awa@example.com", "name": "Awa Mensah"},
                          return_url="https://shop.example/thanks", currency="XOF")
    t.pay.payments.create(amount=5000, reference="order-43",
                          customer={"email": "awa@example.com", "name": "Awa", "phone": "+22890000000", "country": "tg"},
                          return_url="https://example.com/thanks", description="Robe", metadata={"panier": 7})
    t.pay.payments.create(amount=5000, reference="order-44", customer={"email": "awa@example.com", "name": "Awa"},
                          return_url="https://example.com/thanks")
    t.pay.payments.create(amount=12.5, reference="order-45", customer={"email": "awa@example.com", "name": "Awa"},
                          return_url="https://example.com/thanks", method="card", currency="eur")
    assert [body for _, body in sent] == [
        {"amount": 5000, "reference": "order-42", "customer": {"email": "awa@example.com", "name": "Awa Mensah"},
         "return_url": "https://shop.example/thanks", "metadata": {}, "currency": "XOF"},
        {"amount": 5000, "reference": "order-43",
         "customer": {"email": "awa@example.com", "name": "Awa", "phone": "+22890000000", "country": "tg"},
         "return_url": "https://example.com/thanks", "metadata": {"panier": 7}, "currency": "XOF", "description": "Robe"},
        {"amount": 5000, "reference": "order-44", "customer": {"email": "awa@example.com", "name": "Awa"},
         "return_url": "https://example.com/thanks", "metadata": {}},
        {"amount": 12.5, "reference": "order-45", "customer": {"email": "awa@example.com", "name": "Awa"},
         "return_url": "https://example.com/thanks", "metadata": {}, "method": "card", "currency": "EUR"},
    ]
    # And byte for byte what the thin client sends when it is called directly, key order included.
    direct, through = _client(), _client()
    given = dict(amount=5000, reference="order-43", customer={"email": "awa@example.com", "name": "Awa", "country": "CM"},
                 return_url="https://example.com/thanks", ask_country=True, allowed_countries=["CM", "GA"])
    direct[0].pay.client.ask_for_payment(**given)
    through[0].pay.payments.create(**given)
    assert json.dumps(direct[1]) == json.dumps(through[1])


def test_the_old_form_is_never_looked_at(monkeypatch):
    # A bare number and a dict reach the thin client as the very objects that were given.
    t, _ = _client()
    seen = {}
    monkeypatch.setattr(t.pay.client, "ask_for_payment", lambda **given: seen.update(given))
    customer, metadata = {"email": "awa@example.com"}, {"a": 1}
    t.pay.payments.create(amount=5000, reference="r", customer=customer, return_url="u", method="card", currency="eur", metadata=metadata)
    assert seen == {"amount": 5000, "reference": "r", "customer": customer, "return_url": "u", "method": "card", "currency": "eur",
                    "metadata": metadata}
    assert seen["customer"] is customer and seen["metadata"] is metadata


def test_two_different_currencies_for_one_payment_are_refused_before_any_call():
    t, sent = _client()
    refused = _refusal(lambda: t.pay.payments.create(amount=Money(5000, Currency.XOF), customer=AWA, currency="EUR", **COMMON))
    assert (refused.code, str(refused)) == ("invalid_request", "Two currencies for one payment: the amount says XOF and currency= "
                                            "says EUR. Write it once, in the amount: Money(5000, Currency.XOF).")
    assert sent == []
    # The same currency twice is not a conflict, however it is written.
    for same in ("XOF", " xof ", Currency.XOF):
        t.pay.payments.create(amount=Money(5000, Currency.XOF), customer=AWA, currency=same, **COMMON)
    assert [body["currency"] for _, body in sent] == ["XOF", "XOF", "XOF"]
    # currency= still names the currency of an amount that writes none.
    t.pay.payments.create(amount=Money.cfa(5000), customer=AWA, currency=Currency.XAF, **COMMON)
    assert sent[-1][1]["currency"] == "XAF" and type(sent[-1][1]["currency"]) is str


def test_a_card_payment_without_a_currency_keeps_the_error_of_the_thin_client():
    t, sent = _client()
    for amount in (Money.cfa(5000), 5000):
        assert _refusal(lambda: t.pay.payments.create(amount=amount, customer=AWA, method=PaymentMethod.CARD, **COMMON)).code == "currency_required"
    assert sent == []


def test_decimals_are_for_the_card():
    t, sent = _client()
    refused = _refusal(lambda: t.pay.payments.create(amount=Money(12.5, Currency.GHS), customer=AWA, **COMMON))
    assert (refused.code, str(refused)) == ("invalid_amount", "A mobile money payment takes a whole amount (got 12.50 GHS): decimals "
                                            "are for a card payment, method=PaymentMethod.CARD.")
    t.pay.payments.create(amount=Money(120, Currency.GHS), customer=Customer(country=Country.GH, **AWA), **COMMON)
    assert sent == [("/v1/payments", {"amount": 120, "reference": "order-42", "customer": {**AWA, "country": "GH"},
                                      "return_url": "https://example.com/thanks", "metadata": {}, "currency": "GHS"})]


def test_a_top_up_takes_a_money_and_the_old_form_did_not_change():
    t, sent = _client()
    t.pay.balance.top_up(amount=Money(5000, Currency.XOF), return_url="https://example.com/back")
    t.pay.balance.top_up(amount=5000, currency="XOF", return_url="https://example.com/back")
    t.pay.balance.top_up(amount=Money.cfa(5000), currency=Currency.XAF)
    assert sent == [("/v1/balance/top-ups", {"amount": 5000, "currency": "XOF", "return_url": "https://example.com/back"})] * 2 + [
        ("/v1/balance/top-ups", {"amount": 5000, "currency": "XAF"})]
    assert str(_refusal(lambda: t.pay.balance.top_up(amount=Money.cfa(5000)))) == (
        "A top-up has its currency written: write Money(5000, Currency.XOF) or Money(5000, Currency.XAF) instead of Money.cfa(5000).")
    assert str(_refusal(lambda: t.pay.balance.top_up(amount=Money(5000, Currency.XOF), currency="XAF"))) == (
        "Two currencies for one top-up: the amount says XOF and currency= says XAF. Write it once, in the amount: "
        "Money(5000, Currency.XOF).")
    assert str(_refusal(lambda: t.pay.balance.top_up(amount=Money(12.5, Currency.EUR)))) == (
        "A mobile money top-up takes a whole amount (got 12.50 EUR): decimals are for a card payment, method=PaymentMethod.CARD.")
    assert len(sent) == 3


# ── The model, the guide and the docs ────────────────────────────────────────────────────────

def _run(arguments, capsys):
    code = main(arguments)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_the_complete_model_writes_the_currency_and_plays_the_payment(tmp_path, capsys):
    python, node = tmp_path / "py", tmp_path / "js"
    assert _run(["init", str(python), "--more"], capsys)[0] == 0
    assert _run(["init", str(node), "--more", "--runtime", "node"], capsys)[0] == 0
    source = (python / "bot.py").read_text(encoding="utf-8")
    for said in ("from technas.pay import Currency, Customer, Money",
                 "# The price, with its currency written HERE: Currency.XOF is the CFA franc of West Africa (Currency.XAF",
                 "# by 100: 5000 is 5 000 CFA francs. In CFA francs it is a whole number; Money refuses anything else.",
                 "PRICE = Money(5000, Currency.XOF)\n",
                 '# The sentence reads the same Money: "Votre commande : 5 000 FCFA." The price is written once.',
                 "                amount=PRICE,",
                 '                customer=Customer(email="client@example.com", name=message.name or "Client", phone=f"+{message.sender}"),',
                 '            return Reply.text(f"Votre commande : {PRICE}.")'):
        assert said in source, said
    assert "5 000 XOF" not in source and "customer={" not in source and source.count("5 000 FCFA") == 1   # only the comment
    source = (node / "bot.mjs").read_text(encoding="utf-8")
    for said in ('import { Currency, Customer, Money } from "technas/pay";', "      const price = new Money(5000, Currency.XOF);",
                 "        amount: price,", "        customer: new Customer({ email:", "Reply.text(`Votre commande : ${price}.`)",
                 '// The sentence reads the same Money: "Votre commande : 5 000 FCFA." The price is written once.',
                 "never multiplied"):
        assert said in source, said
    assert "5 000 XOF" not in source and source.count("5 000 FCFA") == 1
    tests = (node / "bot.test.mjs").read_text(encoding="utf-8")
    assert 'assert.equal(paid.reply.texts[0], "Votre commande : 5 000 FCFA.");' in tests and '["5 000 FCFA", "Awa", "+22890000000"]' in tests

    # Played on this machine, the real client behind ctx.technas and no network: the request that leaves says the currency.
    played = subprocess.run([sys.executable, "-B", "-c", PLAY, str(python), SECRET], capture_output=True, text=True, timeout=120,
                            env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
    assert played.returncode == 0, played.stderr
    result = json.loads(played.stdout)
    assert result["texts"] == ["Votre commande : 5 000 FCFA."] and result["link"] == "https://pay.example.com/p/1"
    assert len(result["sent"]) == 1 and list(result["sent"][0]) == ["amount", "reference", "customer", "return_url", "metadata", "currency"]
    assert (result["sent"][0]["amount"], result["sent"][0]["currency"]) == (5000, "XOF")
    assert result["sent"][0]["customer"] == {"email": "client@example.com", "name": "Awa", "phone": "+22890000000"}
    assert not list(python.rglob("__pycache__"))


#: The complete model answers "payer" with the real ``Technas`` client, whose requests stop at a stand-in server.
PLAY = """
import importlib.util, json, sys
import httpx
from technas import Technas
sys.path.insert(0, sys.argv[1])
spec = importlib.util.spec_from_file_location("bot", sys.argv[1] + "/bot.py")
code = importlib.util.module_from_spec(spec); sys.modules["bot"] = code; spec.loader.exec_module(code)
sent = []
def answer(request):
    sent.append(json.loads(request.content))
    return httpx.Response(200, json={"id": "p-1", "status": "pending", "reference": sent[-1]["reference"], "amount": 5000,
                                     "currency": "XOF", "checkout_url": "https://pay.example.com/p/1"})
technas = Technas(sys.argv[2], http_client=httpx.Client(transport=httpx.MockTransport(answer)))
turn = code.bot.test_message(code.Word.PAY, technas=technas, name="Awa")
print(json.dumps({"texts": list(turn.reply.texts), "link": turn.reply.links[0].url, "sent": sent}))
"""


def test_the_guide_says_which_currency_applies(capsys):
    guide = _run(["guide"], capsys)[1]
    for said in ("from technas.pay import Country, Currency, Customer, Money, PaymentMethod", "amount=Money(5000, Currency.XOF)",
                 "Which currency applies, in this order: the one written", "otherwise the country of the customer",
                 "otherwise the payer chooses their country on the payment page", "the currency is always written",
                 "never multiplied by 100", "a whole number in CFA francs", "XOF and XAF: the same amount",
                 f"(technas {technas.__version__})"):
        assert said in " ".join(guide.split()), said
    assert "payment" in json.loads(_run(["guide", "--json"], capsys)[1])["server"]
    assert "\u2014" not in guide and technas.__version__ == "0.100.0"


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_say_which_currency_applies_in_the_same_order(name):
    text = " ".join((ROOT / name).read_text(encoding="utf-8").split())
    for said in ("Money(5000, Currency.XOF)", "Money.cfa(5000)", "Customer(email=", "Country.TG", "PaymentMethod.CARD",
                 "currency_required", "Currency.EUR.decimals", "from technas.pay import Country, Currency, Customer, Money, PaymentMethod",
                 f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    english = name == "README.md"
    order = [("The currency written", "a devise écrite"), ("therwise the country of the customer", "inon le pays du client"),
             ("therwise the payer chooses", "inon le payeur choisit"), ("always written", "toujours écrite"),
             ("ever multiplied by 100", "amais multiplié par 100"), ("XOF and XAF", "XOF et XAF")]
    paragraph = text[text.index("Which currency applies" if english else "uelle devise s'applique"):]
    places = [paragraph.find(said[0 if english else 1]) for said in order]
    assert -1 not in places and places == sorted(places), f"{name}: {places}"
    assert "\u2014" not in text and [word for word in ("AWS", "Lambda", "Amazon") if word in text] == []
    assert "@exemple.com" not in text


def test_the_docstrings_say_the_unit_and_the_order():
    for doc in (Money.__doc__, module.__doc__, module._Payments.create.__doc__):
        assert "never multiplied by 100" in " ".join((doc or "").split())
    said = " ".join((module._Payments.create.__doc__ or "").split())
    assert said.index("the one written") < said.index("otherwise the CFA franc of the customer's country") < said.index(
        "otherwise the payer chooses")
