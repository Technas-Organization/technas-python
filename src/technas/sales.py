"""``technas.sales``: take a payment in a bot, the same way on every channel.

    from technas.bot import Bot, Channel, Reply
    from technas.sales import Kind, Product

    bot = Bot("tutor", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
    bot.sell(
        Product("exam", "Mock exam", description="A full exam, corrected.", stars=77),     # digital: Telegram Stars
        Product("book", "Workbook", description="Printed, sent home.", kind=Kind.OBJECT),   # an object: Technas Pay
        support="help@example.com", terms="https://example.com/terms",
    )

    @bot.on_message
    def answer(message, ctx):
        return ctx.sales.request("exam", data={"level": "B1"}).reply    # the invoice, or a sentence that says no

    @bot.on_paid
    def paid(sale, ctx):                                                # once per payment: deliver here
        return Reply.text(f"Paid. Here is your {sale.title}.")

You say what the product is; the SDK and Technas choose the means, or refuse with a reason (``RefusalReason``):

    kind                        Telegram        WhatsApp        Instagram, Messenger
    Kind.DIGITAL                Telegram Stars  refused         refused
    Kind.OBJECT, APPOINTMENT    Technas Pay     Technas Pay     Technas Pay

- **Telegram Stars** (currency ``XTR``) stay on the balance of YOUR Telegram bot, then leave through Fragment. They are
  not euros received: Technas Pay lists them apart and never adds them to your balance.
- **Technas Pay** needs the page your code created: ``request("book", payment=pay.payments.create(…))``. Its result
  reaches you as any Technas Pay payment (webhook, or ``get_by_reference``), not ``@bot.on_paid``.
- Selling in Stars is off until you turn it on for the bot: ``Technas().functions.sales.open("tutor")``.
- Try it without money: ``bot.test_message("buy", channel=Channel.TELEGRAM)`` then ``bot.test_paid("exam")``.

This file travels with your code (with ``technas/bot.py``): it imports the standard library only.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Mapping, Optional, Tuple

__all__ = ["Kind", "Product", "Sales", "Method", "RefusalReason", "Request", "Sale", "SalesView", "SalesError", "STARS"]

#: The currency of Telegram Stars.
STARS = "XTR"
#: What a price in money may be on Technas Chat.
MAX_CFA, MAX_EUR = 1_000_000, 9_999.99
MAX_PRODUCTS, MAX_NAME, MAX_DESCRIPTION, MAX_STARS, MAX_DATA_BYTES = 50, 32, 255, 100_000, 1024
_ID = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_CONTACT = re.compile(r"^(?:[^@\s]+@[^@\s]+\.[^@\s]+|https://[^\s]+)$")
_PAGE = re.compile(r"^https://pay-api\.technas\.fr/checkout/[^\s]+$")


class SalesError(Exception):
    """A sale declared or asked the wrong way: a mistake in the code. A refused payment is never an exception."""


class Kind(str, Enum):
    """What is sold. It decides how a person may pay: say it truthfully, the channels close bots that do not."""

    #: Used on a screen: credits, a lesson, a file, access to a feature.
    DIGITAL = "digital"
    #: A thing that is delivered.
    OBJECT = "object"
    #: A service given in person, at a time and a place.
    APPOINTMENT = "appointment"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


_WIRE_KINDS = {Kind.DIGITAL: "numerique", Kind.OBJECT: "objet", Kind.APPOINTMENT: "rendez_vous"}


class Method(str, Enum):
    """How the person pays."""

    TELEGRAM_STARS = "telegram_stars"
    TECHNAS_PAY = "technas_pay"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class RefusalReason(str, Enum):
    """Why nothing can be paid here (``request.reason``). The same codes as Technas and technas-node."""

    #: This channel forbids selling a digital product. Only Telegram allows it, in Stars.
    DIGITAL_NOT_ALLOWED = "digital_not_allowed"
    #: Selling in Stars is off for this bot: ``Technas().functions.sales.open(name)``.
    STARS_OFF = "stars_off"
    #: The person writes to the shared Telegram bot of Technas: connect your own Telegram bot to sell in Stars.
    SHARED_BOT = "shared_bot"
    #: The product has no price in Stars: ``Product(…, stars=77)``.
    NO_STAR_PRICE = "no_star_price"
    #: An object or an appointment needs its Technas Pay page: ``request(…, payment=payment)``.
    NO_PAYMENT_PAGE = "no_payment_page"
    #: ``bot.sell`` declares no product with this id.
    UNKNOWN_PRODUCT = "unknown_product"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


@dataclass(frozen=True)
class Product:
    """One thing the bot sells. ``id``: lower-case letters, digits and _. ``name``: 32 characters at most, what the
    invoice shows. ``stars``: its price in Telegram Stars, for a digital product only. ``photo``: an https image.
    ``cfa`` and ``eur``: its price in Technas Chat (mobile money, card), for a digital product only; the packs of
    ``bot.credits`` fill them by themselves."""

    id: str
    name: str
    description: str = ""
    kind: Kind = Kind.DIGITAL
    stars: Optional[int] = None
    photo: Optional[str] = None
    cfa: Optional[int] = None
    eur: Optional[float] = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not _ID.match(self.id):
            raise SalesError(f"Product({self.id!r}, …): an id in lower-case letters, digits and _, e.g. \"exam\".")
        if not isinstance(self.name, str) or not 1 <= len(self.name.strip()) <= MAX_NAME:
            raise SalesError(f"The name of the product {self.id!r} has 1 to {MAX_NAME} characters.")
        object.__setattr__(self, "description", self.description or self.name)
        if not isinstance(self.description, str) or not 1 <= len(self.description.strip()) <= MAX_DESCRIPTION:
            raise SalesError(f"The description of the product {self.id!r} has 1 to {MAX_DESCRIPTION} characters.")
        try:
            object.__setattr__(self, "kind", Kind(self.kind))
        except ValueError:
            raise SalesError(f"The kind of the product {self.id!r} is Kind.DIGITAL, Kind.OBJECT or Kind.APPOINTMENT.") from None
        if self.stars is not None:
            if self.kind is not Kind.DIGITAL:
                raise SalesError(f"The product {self.id!r} is not digital: Telegram Stars only pay for digital products. "
                                 "Remove stars=…, it is paid with Technas Pay.")
            if isinstance(self.stars, bool) or not isinstance(self.stars, int) or not 1 <= self.stars <= MAX_STARS:
                raise SalesError(f"Product({self.id!r}, stars=…): a whole number of Stars from 1 to {MAX_STARS:,}.")
        if self.in_money and self.kind is not Kind.DIGITAL:
            raise SalesError(f"The product {self.id!r} is not digital: remove cfa=… and eur=…, its Technas Pay page has its price.")
        if self.cfa is not None and (isinstance(self.cfa, bool) or not isinstance(self.cfa, int) or not 1 <= self.cfa <= MAX_CFA):
            raise SalesError(f"Product({self.id!r}, cfa=…): a whole number of CFA francs from 1 to {MAX_CFA:,}.")
        if self.eur is not None and (isinstance(self.eur, bool) or not isinstance(self.eur, (int, float))
                                     or not 0.01 <= self.eur <= MAX_EUR or round(self.eur, 2) != self.eur):
            raise SalesError(f"Product({self.id!r}, eur=…): a price in euros with 2 decimals at most, e.g. eur=0.99.")
        if self.photo is not None and (not isinstance(self.photo, str) or not self.photo.startswith("https://")):
            raise SalesError(f"The photo of the product {self.id!r} is an https:// address.")

    @property
    def in_money(self) -> bool:
        """Has it a price in Technas Chat?"""
        return self.cfa is not None or self.eur is not None

    def to_wire(self) -> Dict[str, Any]:
        money = {**({"cfa": self.cfa} if self.cfa is not None else {}),
                 **({"eur": f"{self.eur:.2f}"} if self.eur is not None else {})}
        return {"id": self.id, "titre": self.name.strip(), "description": self.description.strip(),
                "nature": _WIRE_KINDS[self.kind], **({"etoiles": self.stars} if self.stars is not None else {}),
                **({"prix": money} if money else {}), **({"photo": self.photo} if self.photo else {})}


@dataclass(frozen=True)
class Sales:
    """What a bot sells (``bot.sell`` builds it). ``support``: the e-mail or https page where a buyer writes to you;
    ``terms``: the https page of your terms of sale. Telegram requires both for Stars: Technas answers ``/paysupport``
    and ``/terms`` with them."""

    products: Tuple[Product, ...]
    support: Optional[str] = None
    terms: Optional[str] = None

    def __post_init__(self) -> None:
        if any(not isinstance(p, Product) for p in self.products):
            raise SalesError("bot.sell(Product(…), …): Product objects.")
        if len(self.products) > MAX_PRODUCTS:
            raise SalesError(f"A bot sells {MAX_PRODUCTS} products at most.")
        if len({p.id for p in self.products}) != len(self.products):
            raise SalesError("Two products with the same id.")
        if self.support is not None and (not isinstance(self.support, str) or not _CONTACT.match(self.support)):
            raise SalesError("support: an e-mail address, or an https:// page, where a buyer writes to you.")
        if self.terms is not None and (not isinstance(self.terms, str) or not self.terms.startswith("https://")):
            raise SalesError("terms: the https:// page of your terms of sale.")
        if self.in_stars and not (self.support and self.terms):
            raise SalesError("Selling in Telegram Stars needs support= and terms=: Telegram requires a contact for "
                             "payments and terms of sale. bot.sell(…, support=\"help@example.com\", "
                             "terms=\"https://example.com/terms\").")

    @property
    def in_stars(self) -> bool:
        return any(p.stars is not None for p in self.products)

    @property
    def in_money(self) -> bool:
        return any(p.in_money for p in self.products)

    def get(self, product: Any) -> Optional[Product]:
        named = product.id if isinstance(product, Product) else product
        return next((p for p in self.products if p.id == named), None)

    def to_wire(self) -> Dict[str, Any]:
        return {"produits": [p.to_wire() for p in self.products], **({"aide": self.support} if self.support else {}),
                **({"conditions": self.terms} if self.terms else {})}


def choose(product: Optional[Product], channel: str, stars: str,
           page: Optional[str] = None, technas_chat: str = "") -> Tuple[Optional[Method], Optional[RefusalReason]]:
    """(the means, None) or (None, why not). ``stars``: ``"open"``, or the reason Technas gives. ``technas_chat``:
    ``"open"`` when Technas Chat sells for this bot. The same table as Technas, which decides again when the reply leaves."""
    if product is None:
        return None, RefusalReason.UNKNOWN_PRODUCT
    if product.kind is not Kind.DIGITAL:
        if isinstance(page, str) and _PAGE.match(page):
            return Method.TECHNAS_PAY, None
        return None, RefusalReason.NO_PAYMENT_PAGE
    if channel == "technas_chat" and technas_chat == "open" and product.in_money:
        return Method.TECHNAS_PAY, None
    if channel != "telegram":
        return None, RefusalReason.DIGITAL_NOT_ALLOWED
    if product.stars is None:
        return None, RefusalReason.NO_STAR_PRICE
    if stars == "open":
        return Method.TELEGRAM_STARS, None
    return None, RefusalReason.SHARED_BOT if stars == RefusalReason.SHARED_BOT.value else RefusalReason.STARS_OFF


_CHANNEL_NAMES = {"whatsapp": "WhatsApp", "instagram": "Instagram", "messenger": "Messenger", "telegram": "Telegram",
                  "technas_chat": "Technas Chat"}
_NO = {"fr": "On ne peut pas payer ici, sur {channel}.", "en": "You can't pay here, on {channel}.",
       "es": "No se puede pagar aquí, en {channel}.", "pt": "Não é possível pagar aqui, no {channel}.",
       "de": "Hier auf {channel} kannst du nicht bezahlen.", "it": "Qui, su {channel}, non si può pagare."}


@dataclass(frozen=True)
class Request:
    """What ``ctx.sales.request`` answers. ``ok``: the reply holds the payment. Otherwise ``reason`` says why, and the
    reply a short sentence without any price: return yours instead if you prefer."""

    ok: bool
    reply: Any
    method: Optional[Method] = None
    reason: Optional[RefusalReason] = None


class SalesView:
    """``ctx.sales``: what the person of this turn may buy, here."""

    def __init__(self, ctx: Any, declared: Sales, language: Optional[str], stars: Optional[str],
                 technas_chat: Optional[str] = None, test: bool = False) -> None:
        self._ctx, self._declared, self._language, self._stars = ctx, declared, language, stars or "stars_off"
        self._technas_chat = technas_chat or ""
        #: ``True``: what this person buys in Technas Chat is a test, no money moves. Only your testers see it.
        self.test = test

    @property
    def channel(self) -> str:
        """Where the person writes: their id says so (``telegram-…``, ``tc-…`` on Technas Chat), on every event."""
        from .bot import _channel_of
        return _channel_of(str(getattr(getattr(self._ctx, "user", None), "phone", "") or ""))

    def method(self, product: Any) -> Optional[Method]:
        """How ``product`` is paid on this channel, or ``None``: do not show its price here. For an object or an
        appointment it is ``Method.TECHNAS_PAY`` before you create the page."""
        found = self._declared.get(product)
        if found is not None and found.kind is not Kind.DIGITAL:
            return Method.TECHNAS_PAY
        return choose(found, self.channel, self._stars, technas_chat=self._technas_chat)[0]

    @property
    def products(self) -> List[Product]:
        """The products this person can pay for on this channel."""
        return [p for p in self._declared.products if self.method(p) is not None]

    def request(self, product: Any, *, payment: Any = None, data: Optional[Mapping[str, Any]] = None,
                text: Optional[str] = None, button: Optional[str] = None, language: Optional[str] = None) -> Request:
        """Ask the person to pay for ``product`` (its id, or the ``Product``). Return ``.reply``.

            asked = ctx.sales.request("exam", data={"level": "B1"})
            if not asked.ok:
                ctx.log(asked.reason)                    # RefusalReason.DIGITAL_NOT_ALLOWED on WhatsApp
            return asked.reply

        ``data``: what ``sale.data`` gives back once paid (JSON, 1,024 bytes at most). ``text``: a sentence above.
        ``payment``: for an object or an appointment, what ``ctx.technas.pay.payments.create(…)`` returned (or its
        ``checkout_url``); ``button``: its button, 20 characters at most."""
        from .bot import Payment, Reply

        page = payment if isinstance(payment, str) else getattr(payment, "checkout_url", None)
        found = self._declared.get(product)
        method, reason = choose(found, self.channel, self._stars, page, self._technas_chat)
        if method is None:
            spoken = (language or self._language or "fr")[:2]
            sentence = _NO.get(spoken, _NO["fr"]).format(channel=_CHANNEL_NAMES[self.channel])
            return Request(False, Reply.text(sentence), None, reason)
        assert found is not None
        plain = None if data is None else dict(data)
        try:
            heavy = plain is not None and len(json.dumps(plain).encode()) > MAX_DATA_BYTES
        except (TypeError, ValueError):
            raise SalesError("data is plain JSON: texts, numbers, lists and dicts.") from None
        if heavy:
            raise SalesError(f"data has {MAX_DATA_BYTES:,} bytes at most: keep an id, and the rest in ctx.db.")
        for what, value, most in (("text", text, 1000), ("button", button, 20)):
            if value is not None and (not isinstance(value, str) or not 1 <= len(value.strip()) <= most):
                raise SalesError(f"{what} has 1 to {most:,} characters.")
        return Request(True, Reply((Payment(found.id, plain, text, button,
                                            page if found.kind is not Kind.DIGITAL else None),)), method)


def _when(value: Any) -> Optional[datetime]:
    return datetime.fromtimestamp(value, tz=timezone.utc) if isinstance(value, (int, float)) and value > 0 else None


@dataclass(frozen=True)
class Sale:
    """A payment received (``@bot.on_paid``) or given back (``@bot.on_refunded``): in Telegram Stars, or in money in
    Technas Chat.

    ``id`` names this payment for ever: Technas calls ``@bot.on_paid`` once, and again only if your code failed. Keep
    ``id`` with what you deliver, and the same payment never delivers twice."""

    id: str
    product: str
    title: str = ""
    #: The price paid, in Stars. Never euros: 0 for a payment in money.
    stars: int = 0
    #: ``"XTR"`` (Stars), or in Technas Chat ``"XOF"``, ``"XAF"`` or ``"EUR"``.
    currency: str = STARS
    #: What ``ctx.sales.request(data=…)`` gave.
    data: Dict[str, Any] = field(default_factory=dict)
    paid_at: Optional[datetime] = None
    refunded_at: Optional[datetime] = None
    #: The payment of Telegram, the one a buyer may quote to you.
    charge_id: str = ""
    #: True on the test servers of Telegram: these Stars cost nothing.
    test: bool = False
    #: The person: ``"telegram-…"``, as ``message.sender``.
    sender: str = ""
    #: The price paid, as written, in ``currency``: ``"77"``, ``"500"``, ``"0.99"``.
    amount: str = ""

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "Sale":
        p = event.get("payment") if isinstance(event.get("payment"), Mapping) else {}
        assert isinstance(p, Mapping)
        data, currency = p.get("data"), str(p.get("currency") or STARS)
        return Sale(id=str(p.get("id") or ""), product=str(p.get("product") or ""), title=str(p.get("title") or ""),
                    stars=int(p.get("amount") or 0) if currency == STARS else 0, currency=currency,
                    amount=str(p.get("amount") or ""),
                    data=dict(data) if isinstance(data, Mapping) else {}, paid_at=_when(p.get("paid_at")),
                    refunded_at=_when(p.get("refunded_at")), charge_id=str(p.get("charge_id") or ""),
                    test=p.get("test") is True, sender=str(event.get("from") or ""))
