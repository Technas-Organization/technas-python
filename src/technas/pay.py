"""``t.pay``: the payment client, grouped by resource.

``t.pay.payments.create(...)`` is ``TechnasPay.ask_for_payment(...)`` and so on: the same code
as the thin ``technas-pay`` package, nothing reimplemented. Everything the thin client offers and
this grouping does not name stays reachable as ``t.pay.client``.

An amount and a customer are written with objects, so that the currency is read on the line::

    from technas.pay import Country, Currency, Customer, Money, PaymentMethod

    payment = t.pay.payments.create(
        amount=Money(5000, Currency.XOF),            # 5 000 CFA francs: the main unit, never multiplied by 100
        reference="order-42",
        customer=Customer(email="awa@example.com", name="Awa", phone="+22890000000", country=Country.TG),
        return_url="https://example.com/thanks",
    )

Which currency applies, in this order: the one written (``Money(5000, Currency.XOF)``, or
``currency=``); otherwise the one of the customer's country when it is in the CFA franc zone
(``Country.TG`` gives XOF, ``Country.CM`` gives XAF); otherwise the payer chooses their country on
the payment page. A card payment always has its currency written. A bare number and a ``dict``
are still accepted, and send what they always sent.
"""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Dict, Optional, Union

from technas_pay import TechnasPay, TechnasPayError

from . import limits as _limits
from .limits import LimitReached

__all__ = ["Pay", "Money", "Currency", "Customer", "Country", "PaymentMethod", "PaymentStatus", "PayLimitReached"]


# ── Constants instead of strings: the editor completes them, and a typo never reaches the server ─────

class _Constant(str, Enum):
    """A value written once, here. It IS its text: ``Currency.XOF == "XOF"``."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    def __format__(self, spec: str) -> str:
        return format(str(self.value), spec)


class PaymentMethod(_Constant):
    """How the customer pays: ``payments.create(…, method=PaymentMethod.CARD)``."""

    #: The default. A whole amount; the currency may follow the country of the customer.
    MOBILE_MONEY = "mobile_money"
    #: By card: the currency is always written, and decimals are allowed where the currency has some.
    CARD = "card"


class PaymentStatus(_Constant):
    """Where a payment stands (``payment.status``)."""

    CREATING = "creating"
    #: The person has not paid yet.
    PENDING = "pending"
    #: Paid: deliver.
    COMPLETED = "completed"
    FAILED = "failed"
    #: Another amount was received: do not deliver.
    AMOUNT_MISMATCH = "amount_mismatch"
    EXPIRED = "expired"


class Currency(_Constant):
    """The currency of an amount: ``Money(5000, Currency.XOF)``. The value is the ISO 4217 code.

    ``Currency.EUR.decimals`` says how many decimals an amount in this currency may have: 0 (a whole
    number, as for the CFA franc), 2 or 3. The list is the one the payment service knows: the two
    CFA francs, the mobile money currencies outside the CFA franc zone, and the card currencies it
    names. Which of them YOUR account may charge is decided on the account (``currency_not_enabled``).
    """

    #: The CFA franc of West Africa (BJ, BF, CI, GW, ML, NE, SN, TG). No decimals.
    XOF = "XOF"
    #: The CFA franc of Central Africa (CM, CF, CG, GA, GQ, TD). No decimals. Same amount as XOF: fixed parity.
    XAF = "XAF"
    # Mobile money outside the CFA franc zone (open account by account).
    GHS = "GHS"
    NGN = "NGN"
    KES = "KES"
    GNF = "GNF"
    CDF = "CDF"
    RWF = "RWF"
    UGX = "UGX"
    TZS = "TZS"
    ZMW = "ZMW"
    MWK = "MWK"
    MZN = "MZN"
    SLE = "SLE"
    # Card.
    EUR = "EUR"
    USD = "USD"
    # Card, no decimals.
    BIF = "BIF"
    CLP = "CLP"
    DJF = "DJF"
    JPY = "JPY"
    KMF = "KMF"
    KRW = "KRW"
    MGA = "MGA"
    PYG = "PYG"
    VND = "VND"
    VUV = "VUV"
    XPF = "XPF"
    # Card, three decimals.
    BHD = "BHD"
    JOD = "JOD"
    KWD = "KWD"
    OMR = "OMR"
    TND = "TND"

    @property
    def decimals(self) -> int:
        """How many decimals an amount in this currency may have: 0, 2 or 3."""
        if self.value in _NO_DECIMALS:
            return 0
        return 3 if self.value in _THREE_DECIMALS else 2

    @property
    def label(self) -> str:
        """How the currency is written for a person: ``FCFA`` for the two CFA francs, the ISO code for every other one."""
        return "FCFA" if self.value in ("XOF", "XAF") else str(self.value)


#: The currencies whose amount is a whole number, and those with three decimals: every other one has two.
_NO_DECIMALS = frozenset({"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF",
                          "XOF", "XPF"})
_THREE_DECIMALS = frozenset({"BHD", "JOD", "KWD", "OMR", "TND"})


class Country(_Constant):
    """The country of a customer: ``Customer(…, country=Country.TG)``. The value is the ISO code in two letters.

    ``Country.TG.currency`` is ``Currency.XOF``: the currency of a country of the CFA franc zone, the
    one a payment takes when none is written. It is ``None`` for every other country: there, write
    the currency.
    """

    # The CFA franc zone, West Africa (XOF).
    BJ = "BJ"
    BF = "BF"
    CI = "CI"
    GW = "GW"
    ML = "ML"
    NE = "NE"
    SN = "SN"
    TG = "TG"
    # The CFA franc zone, Central Africa (XAF).
    CM = "CM"
    CF = "CF"
    CG = "CG"
    GA = "GA"
    GQ = "GQ"
    TD = "TD"
    # Outside the CFA franc zone (mobile money there is opened account by account).
    GH = "GH"
    NG = "NG"
    KE = "KE"
    GN = "GN"
    CD = "CD"
    RW = "RW"
    UG = "UG"
    TZ = "TZ"
    ZM = "ZM"
    MW = "MW"
    MZ = "MZ"
    SL = "SL"

    @property
    def currency(self) -> Optional[Currency]:
        """The CFA franc of this country (``Currency.XOF`` or ``Currency.XAF``), or ``None`` outside the zone."""
        if self.value in _XOF_COUNTRIES:
            return Currency.XOF
        return Currency.XAF if self.value in _XAF_COUNTRIES else None


_XOF_COUNTRIES = frozenset({"BJ", "BF", "CI", "GW", "ML", "NE", "SN", "TG"})
_XAF_COUNTRIES = frozenset({"CM", "CF", "CG", "GA", "GQ", "TD"})


# ── An amount and its currency ───────────────────────────────────────────────────────────────

def _got(value: Any) -> str:
    return "nothing" if value is None else f"a {type(value).__name__}"


def _refused_amount(message: str) -> TechnasPayError:
    return TechnasPayError("invalid_amount", message)


def _refused(message: str) -> TechnasPayError:
    return TechnasPayError("invalid_request", message)


def _number(amount: Any, example: str) -> Decimal:
    """The amount as an exact number, or the error that says what is wrong with it."""
    if isinstance(amount, bool) or not isinstance(amount, (int, float, str, Decimal)):
        raise _refused_amount(f"An amount is a number (got {_got(amount)}): write {example}.")
    try:
        # repr() of a float is the shortest text that reads back as the same float: 12.5 stays 12.5,
        # and 0.1 + 0.2 shows the 0.30000000000000004 it really is.
        number = amount if isinstance(amount, Decimal) else Decimal(repr(amount) if isinstance(amount, float) else str(amount).strip())
    except InvalidOperation:
        number = Decimal("NaN")
    if not number.is_finite():
        raise _refused_amount(f"An amount is a number, and {amount!r} is not one: write {example}.")
    if number <= 0:
        raise _refused_amount(f"An amount is greater than zero (got {amount!r}): write {example}.")
    return number


def _decimals_of(number: Decimal) -> int:
    exponent = number.normalize().as_tuple().exponent
    return -exponent if isinstance(exponent, int) and exponent < 0 else 0


def _written(number: Decimal, decimals: int) -> str:
    return f"{number:,.{decimals}f}".replace(",", " ")


class Money:
    """An amount and its currency: ``Money(5000, Currency.XOF)`` is 5 000 CFA francs.

    The amount is in the MAIN unit, never multiplied by 100: ``Money(5000, Currency.XOF)`` is
    5 000 CFA francs, ``Money(12.5, Currency.EUR)`` is 12.50 euros. An amount in CFA francs is a whole
    number. ``Currency.EUR.decimals`` says how many decimals a currency allows.

    ``amount``: an ``int`` or a ``Decimal``; a ``float`` or a text only when it lands exactly on the
    decimals of the currency (``12.5``, ``"12.50"``). ``money.amount`` is always a ``Decimal``, and
    ``money.currency`` the ``Currency``. ``str(money)`` is what a person reads: ``5 000 FCFA`` (XOF and
    XAF are both written FCFA, ``Currency.XOF.label``; the ISO code stays in ``money.currency``) or ``12.50 EUR``. A
    ``Money`` never changes once built.

    ``Money.cfa(5000)`` is an amount in CFA francs whose currency (XOF or XAF, the same amount) is
    not written: it follows the country of the customer, or the payer chooses their country on the
    payment page. That is what a bare number does.
    """

    __slots__ = ("_amount", "_currency")

    def __init__(self, amount: Any, currency: "Currency" = None) -> None:  # type: ignore[assignment]
        if not isinstance(currency, Currency):
            raise _refused_amount(
                f"The currency of an amount is a Currency (got {_got(currency)}): write Money(5000, Currency.XOF), "
                "or Money.cfa(5000) for CFA francs whose currency follows the country of the customer.")
        example = "Money(5000, Currency.XOF)" if currency.decimals == 0 else f"Money(12.5, Currency.{currency.name})"
        number = _number(amount, example)
        if _decimals_of(number) > currency.decimals:
            if currency.decimals == 0:
                raise _refused_amount(f"An amount in {currency} is a whole number (got {amount!r}): it is written in the "
                                      "main unit, never multiplied by 100.")
            raise _refused_amount(f"An amount in {currency} has {currency.decimals} decimals at most (got {amount!r}): it is "
                                  "written in the main unit, never multiplied by 100.")
        object.__setattr__(self, "_amount", number.quantize(Decimal(1).scaleb(-currency.decimals)))
        object.__setattr__(self, "_currency", currency)

    @classmethod
    def cfa(cls, amount: Any) -> "Money":
        """CFA francs whose currency follows the customer: ``Money.cfa(5000)``. A whole number.

        No currency is written: the payment takes XOF or XAF from the country of the customer
        (``Customer(…, country=Country.TG)``), and without a country the payer chooses theirs on the
        payment page. The amount is the same in XOF and in XAF. Not for a card payment, which always
        has its currency written.
        """
        number = _number(amount, "Money.cfa(5000)")
        if _decimals_of(number) > 0:
            raise _refused_amount(f"An amount in CFA francs is a whole number (got {amount!r}): it is written in the "
                                  "main unit, never multiplied by 100.")
        money = object.__new__(cls)
        object.__setattr__(money, "_amount", number.quantize(Decimal(1)))
        object.__setattr__(money, "_currency", None)
        return money

    @property
    def amount(self) -> Decimal:
        """The amount, in the main unit: ``Decimal("5000")``, ``Decimal("12.50")``."""
        return self._amount

    @property
    def currency(self) -> Optional[Currency]:
        """The currency written, or ``None`` for ``Money.cfa(…)``: XOF or XAF, decided by the country of the customer."""
        return self._currency

    def to_wire(self) -> Union[int, float]:
        """The number that is sent: the amount as it is, in the main unit."""
        return int(self._amount) if self._amount == self._amount.to_integral_value() else float(self._amount)

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError(f"A Money never changes: build another one instead of setting {name}.")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"A Money never changes: {name} stays.")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Money):
            return NotImplemented
        return (self._amount, self._currency) == (other._amount, other._currency)

    def __hash__(self) -> int:
        return hash((self._amount, self._currency))

    def __str__(self) -> str:
        if self._currency is None:
            return f"{_written(self._amount, 0)} FCFA"
        return f"{_written(self._amount, self._currency.decimals)} {self._currency.label}"

    def _with_code(self) -> str:
        """The amount with the ISO code, for an error sentence: ``12.50 GHS``."""
        return str(self) if self._currency is None else f"{_written(self._amount, self._currency.decimals)} {self._currency}"

    def __repr__(self) -> str:
        if self._currency is None:
            return f"Money.cfa({self._amount})"
        return f"Money({self._amount}, Currency.{self._currency.name})"


# ── The customer ─────────────────────────────────────────────────────────────────────────────

MAX_CUSTOMER_NAME = 120
_EMAIL_RE = re.compile(r"[^@\s,;<>\"()]+@[^@\s,;<>\"()]+\.[^@\s,;<>\"().]+")
_PHONE_RE = re.compile(r"\+[1-9][0-9]{6,14}")
_COUNTRY_RE = re.compile(r"[A-Za-z]{2}")
_CUSTOMER = 'Customer(email="awa@example.com", name="Awa")'


class Customer:
    """Who pays: ``Customer(email="awa@example.com", name="Awa", phone="+22890000000", country=Country.TG)``.

    ``email`` and ``name`` are required: real fields of the person, never made up (they are printed
    on their receipt). ``name``: 1 to 120 characters. ``phone``, when you know it: ``+``, the country
    code, then the number, 7 to 15 digits in all. ``country``, when you know it: a ``Country``; it
    decides the currency of a payment that writes none. For a country that has no constant here, its
    two letters are accepted: ``"FR"``. A ``Customer`` never changes once built.
    """

    __slots__ = ("_email", "_name", "_phone", "_country")

    def __init__(self, *, email: str, name: str, phone: Optional[str] = None,
                 country: Union[Country, str, None] = None) -> None:
        if not isinstance(email, str):
            raise _refused(f"The e-mail of a customer is a text (got {_got(email)}): write {_CUSTOMER}.")
        if not _EMAIL_RE.fullmatch(email.strip()):
            raise _refused(f"The e-mail of a customer is ONE address, and {email!r} is not one: write {_CUSTOMER}.")
        if not isinstance(name, str):
            raise _refused(f"The name of a customer is a text (got {_got(name)}): write {_CUSTOMER}.")
        if not name.strip():
            raise _refused(f"The name of a customer is empty: write the name of the person, e.g. {_CUSTOMER}.")
        if len(name.strip()) > MAX_CUSTOMER_NAME:
            raise _refused(f"The name of a customer has {len(name.strip())} characters, {MAX_CUSTOMER_NAME} at most.")
        if phone is not None and not (isinstance(phone, str) and _PHONE_RE.fullmatch(phone.strip())):
            raise _refused(f"The phone of a customer starts with + and the country code, 7 to 15 digits in all, e.g. "
                           f"\"+22890000000\" (got {phone!r}). Leave it out when you do not know it.")
        if country is not None and not isinstance(country, Country):
            if not (isinstance(country, str) and _COUNTRY_RE.fullmatch(country.strip())):
                raise _refused(f"The country of a customer is a Country, e.g. Country.TG, or the two letters of a country "
                               f"that has no constant here (got {country!r}). Leave it out when you do not know it.")
            code = country.strip().upper()
            country = Country(code) if code in Country._value2member_map_ else code
        object.__setattr__(self, "_email", email.strip())
        object.__setattr__(self, "_name", name.strip())
        object.__setattr__(self, "_phone", phone.strip() if phone is not None else None)
        object.__setattr__(self, "_country", country)

    @property
    def email(self) -> str:
        return self._email

    @property
    def name(self) -> str:
        return self._name

    @property
    def phone(self) -> Optional[str]:
        return self._phone

    @property
    def country(self) -> Union[Country, str, None]:
        """A ``Country``, the two letters of a country that has no constant here, or ``None``."""
        return self._country

    def to_wire(self) -> Dict[str, str]:
        """What is sent: the fields that are set, nothing else."""
        wire = {"email": self._email, "name": self._name}
        if self._phone is not None:
            wire["phone"] = self._phone
        if self._country is not None:
            wire["country"] = str(self._country)
        return wire

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError(f"A Customer never changes: build another one instead of setting {name}.")

    def __delattr__(self, name: str) -> None:
        raise AttributeError(f"A Customer never changes: {name} stays.")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Customer):
            return NotImplemented
        return self.to_wire() == other.to_wire()

    def __hash__(self) -> int:
        return hash(tuple(sorted(self.to_wire().items())))

    def __repr__(self) -> str:
        said = [f"email={self._email!r}", f"name={self._name!r}"]
        if self._phone is not None:
            said.append(f"phone={self._phone!r}")
        if self._country is not None:
            said.append(f"country={self._country!r}")
        return f"Customer({', '.join(said)})"


def _amount_and_currency(amount: Any, options: Dict[str, Any], whole: bool, what: str) -> Any:
    """A ``Money`` becomes the number and the ``currency`` the thin client takes. Anything else passes untouched."""
    if not isinstance(amount, Money):
        return amount
    if amount.currency is not None:
        given = options.get("currency")
        if given is not None and str(given).strip().upper() != amount.currency.value:
            raise _refused(f"Two currencies for one {what}: the amount says {amount.currency} and currency= says "
                           f"{str(given).strip().upper()}. Write it once, in the amount: {amount!r}.")
        options["currency"] = amount.currency.value
    if whole and amount.amount != amount.amount.to_integral_value():
        raise _refused_amount(f"A mobile money {what} takes a whole amount (got {amount._with_code()}): decimals are for a card "
                              "payment, method=PaymentMethod.CARD.")
    return amount.to_wire()


class PayLimitReached(TechnasPayError, LimitReached):
    """A limit reached (``technas.limits``) on a payment call: ``limit``, ``value``, ``period``,
    ``retry_after``. Also a ``TechnasPayError``: code that catches it keeps working."""


class _Limits:
    """The thin client, whose 429 becomes ``PayLimitReached`` (the other errors pass unchanged)."""

    def __init__(self, client: TechnasPay) -> None:
        self._client = client

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._client, name)
        if not callable(attribute):
            return attribute

        def call(*args: Any, **kwargs: Any) -> Any:
            try:
                return attribute(*args, **kwargs)
            except TechnasPayError as exc:
                if isinstance(exc, LimitReached) or not _limits.is_limit(exc.status, {"code": exc.code}):
                    raise
                details = getattr(exc, "details", None)
                body = {name: getattr(details, name, None) for name in ("limit_code", "limit", "period", "retry_after")}
                error = PayLimitReached(exc.code, exc.message, exc.status, getattr(exc, "errors", None), details)
                raise _limits.fill(error, body) from exc

        return call


class _Payments:
    def __init__(self, client: TechnasPay) -> None:
        self._c = client

    def create(self, *, amount: Union[Money, int, float], reference: str, customer: Union[Customer, Dict[str, Any]],
               return_url: str, **options: Any) -> Any:
        """Ask a customer for a payment. Send them to the returned ``checkout_url``.

        ``amount``: a ``Money``, in the main unit, never multiplied by 100: ``Money(5000, Currency.XOF)``.
        ``customer``: a ``Customer``. ``method``: ``PaymentMethod.MOBILE_MONEY`` (the default, a whole
        amount) or ``PaymentMethod.CARD`` (the currency is always written; decimals where the currency
        has some).

        Which currency applies, in this order: the one written (in the ``Money``, or ``currency=``);
        otherwise the CFA franc of the customer's country (``Country.TG``: XOF, ``Country.CM``: XAF,
        the same amount); otherwise the payer chooses their country on the payment page. A bare number
        and a ``dict`` are still accepted: a bare number is ``Money.cfa(…)``.
        """
        if isinstance(options.get("method"), PaymentMethod):
            options["method"] = options["method"].value
        amount = _amount_and_currency(amount, options, whole=options.get("method", "mobile_money") != "card", what="payment")
        if isinstance(customer, Customer):
            customer = customer.to_wire()
        return self._c.ask_for_payment(amount=amount, reference=reference, customer=customer, return_url=return_url, **options)

    def get(self, payment_id: str) -> Any:
        return self._c.get_payment(payment_id)

    def get_by_reference(self, reference: str) -> Any:
        return self._c.get_payment_by_reference(reference)

    def cancel(self, payment_id: str) -> Any:
        return self._c.cancel_payment(payment_id)

    def refund(self, payment_id: str, **options: Any) -> Any:
        return self._c.refund(payment_id, **options)

    def list(self, **options: Any) -> Any:
        return self._c.list_transactions(**options)


class _Refunds:
    def __init__(self, client: TechnasPay) -> None:
        self._c = client

    def get(self, refund_id: str) -> Any:
        return self._c.get_refund(refund_id)


class _Balance:
    def __init__(self, client: TechnasPay) -> None:
        self._c = client

    def get(self) -> Any:
        return self._c.get_balance()

    def top_up(self, **options: Any) -> Any:
        """Top up your balance by mobile money: ``top_up(amount=Money(5000, Currency.XOF))``. The currency is always written."""
        amount = options.get("amount")
        if isinstance(amount, Money):
            if amount.currency is None and options.get("currency") is None:
                raise _refused("A top-up has its currency written: write Money(5000, Currency.XOF) or "
                               "Money(5000, Currency.XAF) instead of Money.cfa(5000).")
            options["amount"] = _amount_and_currency(amount, options, whole=True, what="top-up")
        return self._c.top_up_balance(**options)


class _Webhooks:
    def __init__(self, client: TechnasPay) -> None:
        self._c = client

    def verify(self, raw_body: Any, signature_header: Optional[str]) -> Any:
        """The event of a signed webhook, or ``WebhookVerificationError``."""
        return self._c.verify_webhook(raw_body, signature_header)

    def handle(self, raw_body: Any, signature_header: Optional[str], handlers: Any) -> Any:
        return self._c.handle_webhook(raw_body, signature_header, handlers)


class Pay:
    def __init__(self, secret: Optional[str] = None, **options: Any) -> None:
        #: The thin ``technas-pay`` client, for everything not grouped here.
        self.client = TechnasPay(secret, **options)
        limited = _Limits(self.client)
        self.payments = _Payments(limited)  # type: ignore[arg-type]
        self.refunds = _Refunds(limited)  # type: ignore[arg-type]
        self.balance = _Balance(limited)  # type: ignore[arg-type]
        self.webhooks = _Webhooks(self.client)

    @property
    def test_mode(self) -> bool:
        return self.client.test_mode

    def close(self) -> None:
        self.client.close()
