"""``technas.credits``: credits your bot sells and spends, in a few lines (extracted from Dodokpo, 0.42.0).

    from technas.bot import Bot, Reply
    from technas.credits import Credits, Free, Pack

    bot = Bot("tutor")
    bot.credits(Credits(
        prices={"lesson": 5, "exam": 60},                    # credits per activity
        packs=[Pack(50, cfa=250), Pack(100, cfa=500, eur=0.99), Pack(1000, cfa=3500, eur=6.99)],
        free=[Free.daily("lesson"), Free.once("exam")],      # the first lesson of each day, the first exam ever
        messages={"lesson": 15, "exam": 84},                 # WhatsApp bubbles each activity sends: never at a loss
        names={"lesson": "A lesson", "exam": "A mock exam"},
    ))

    @bot.on_message
    def answer(message, ctx):
        charge = ctx.credits.charge("exam")                   # BEFORE the activity: checks AND takes the price
        if not charge.ok:
            return charge.reply                               # price, balance, "Buy credits" button, written for you
        ...                                                   # the activity, never cut afterwards
        if it_failed:
            charge.refund()                                   # given back once; a free use becomes free again

What it does for you:

- **a balance per person**, a short ledger, a validity (365 days after the last purchase by default, then the
  balance is gone), and never the same purchase or gift credited twice;
- **prices per activity**, changed without deploying by one setting (``credits_prix``: ``"lesson=5 exam=60"``);
- **a floor per country**: with ``messages=…``, the price of an activity is raised in the person's country so that
  it always covers the WhatsApp messages it sends (Meta has charged every service message since 1 October 2026,
  beyond 1,000 a month and per number). The rate card is Technas's (Meta's rate × 2, ``MESSAGE_PRICES``);
  ``pays=non`` in the setting turns the floor off. A price set to 0 stays free;
- **free uses**: ``Free.once`` (ever, optionally per key: ``Free.once("test", per="language")``),
  ``Free.daily``, ``Free.monthly``;
- **packs sold through Technas Pay**: CFA francs by mobile money in the CFA zone, euros by card elsewhere
  (``ctx.credits.checkout(pack, …)`` then ``ctx.credits.settle(…)`` when Technas Pay says it is paid);
- **ready sentences** in French, English, Spanish and German (``Credits(language=…)`` or ``charge(…, language=…)``).

Where the balance lives: in the person's profile (``ctx.profile``, key ``"_cr"``, a few hundred bytes), the one
place the module writes. ``ctx.db`` will take over once Technas serves it with atomic updates; the profile balance
will move there on its first read, with nothing to change in your code.

This file travels with your code (with ``technas/bot.py``): it imports the standard library only.
"""

from __future__ import annotations

import math
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

__all__ = [
    "Credits", "Pack", "Free", "Period", "Charge", "Reason", "CreditsView", "CreditsError", "MESSAGE_PRICES",
    "PROFILE_KEY", "PRICE_SETTING", "BUY_CHOICE", "BALANCE_CHOICE",
]

#: Where the balance lives in ``ctx.profile``.
PROFILE_KEY = "_cr"
#: The setting that changes prices without deploying: ``"lesson=5 exam=60"`` (``pays=non``: no country floor).
PRICE_SETTING = "credits_prix"
#: The ids of the buttons this module offers (``message.choice``).
BUY_CHOICE = "credits_buy"
BALANCE_CHOICE = "credits_balance"
MENU_CHOICE = "credits_menu"
PACK_PREFIX = "credits_pack_"

LEDGER_MAX = 15            # movements kept in the profile
DONE_MAX = 10              # references already credited, kept so that a repeated notice credits nothing
PENDING_MAX = 3            # payment links open at once (the oldest goes)
EUROS_PER_CFA = 1 / 655.957
CFA_ZONE = frozenset({"BJ", "BF", "CI", "GW", "ML", "NE", "SN", "TG", "CM", "CF", "CG", "GA", "GQ", "TD"})
XAF_ZONE = frozenset({"CM", "CF", "CG", "GA", "GQ", "TD"})
_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")

#: One WhatsApp service message, in euros, as Technas charges the account (Meta's rate × 2), by country, read from
#: ``t.functions.message_prices()`` on 20/12/2026. A country absent from it pays the dearest: never at a loss.
_RATES = (
    "AE:0.025502,AF:0.018802,AL:0.065202,AM:0.065202,AO:0.016802,AR:0.050802,AT:0.087202,AU:0.032402,"
    "AZ:0.065202,BA:0.065202,BD:0.018802,BE:0.087202,BF:0.006602,BG:0.065202,BH:0.025502,BI:0.006602,"
    "BJ:0.006602,BO:0.050802,BR:0.050802,BW:0.006602,BY:0.065202,CA:0.005602,CD:0.006602,CF:0.006602,"
    "CG:0.006602,CH:0.087202,CI:0.006602,CL:0.050802,CM:0.006602,CN:0.018802,CO:0.006402,CR:0.050802,"
    "CZ:0.065202,DE:0.091202,DK:0.087202,DO:0.050802,DZ:0.016802,EC:0.050802,EE:0.065202,EG:0.030602,"
    "ES:0.040002,ET:0.006602,FI:0.087202,FR:0.049602,GA:0.006602,GB:0.036402,GE:0.065202,GH:0.006602,"
    "GM:0.006602,GN:0.006602,GQ:0.006602,GR:0.065202,GT:0.050802,GW:0.006602,HK:0.018802,HN:0.050802,"
    "HR:0.065202,HT:0.050802,HU:0.065202,ID:0.020002,IE:0.087202,IL:0.019002,IN:0.002802,IQ:0.025502,"
    "IT:0.040202,JM:0.050802,JO:0.025502,JP:0.018802,KE:0.006602,KH:0.018802,KR:0.018802,KW:0.025502,"
    "KZ:0.065202,LA:0.018802,LB:0.025502,LK:0.018802,LR:0.006602,LS:0.006602,LT:0.065202,LV:0.065202,"
    "LY:0.016802,MA:0.016802,MD:0.065202,MG:0.006602,MK:0.065202,ML:0.006602,MN:0.018802,MR:0.006602,"
    "MW:0.006602,MX:0.017002,MY:0.026802,MZ:0.006602,NA:0.006602,NE:0.006602,NG:0.011202,NI:0.050802,"
    "NL:0.087202,NO:0.087202,NP:0.018802,NZ:0.018802,OM:0.025502,PA:0.050802,PE:0.050802,PH:0.018802,"
    "PK:0.009802,PL:0.065202,PR:0.050802,PT:0.087202,PY:0.050802,QA:0.025502,RO:0.065202,RS:0.065202,"
    "RU:0.065202,RW:0.006602,SA:0.009102,SD:0.016802,SE:0.087202,SG:0.018802,SK:0.065202,SL:0.006602,"
    "SN:0.006602,SO:0.006602,SS:0.006602,SV:0.050802,SZ:0.006602,TD:0.006602,TG:0.006602,TH:0.018802,"
    "TJ:0.065202,TM:0.065202,TN:0.016802,TR:0.010802,TW:0.018802,TZ:0.006602,UA:0.065202,UG:0.006602,"
    "US:0.005602,UY:0.050802,UZ:0.065202,VE:0.050802,VN:0.018802,YE:0.025502,ZA:0.009802,ZM:0.006602,"
    "ZW:0.006602"
)
MESSAGE_PRICES: Dict[str, float] = {k: float(v) for k, v in (p.split(":") for p in _RATES.split(","))}
DEAREST_MESSAGE = max(MESSAGE_PRICES.values())


FREE_USES_MAX = 10_000


class CreditsError(Exception):
    """A declaration that cannot work, said on your machine with what to write instead."""


# ── What you declare ──────────────────────────────────────────────────────────────────────

class Period(str, Enum):
    EVER = "ever"
    DAY = "day"
    MONTH = "month"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


@dataclass(frozen=True)
class Free:
    """Free uses of an activity: ``Free.once("exam")``, ``Free.once("test", per="language")`` (once per value of
    ``charge(…, key=…)``), ``Free.daily("lesson")``, ``Free.monthly("review")``, and the free trial
    ``Free.first("message", 20)``: the first 20 uses are free for each person, then the price applies.
    ``uses``: how many free uses per period (``Free.daily("lesson", uses=3)``)."""

    activity: str
    period: Period = Period.EVER
    per: Optional[str] = None
    uses: int = 1

    def __post_init__(self) -> None:
        if isinstance(self.uses, bool) or not isinstance(self.uses, int) or not 1 <= self.uses <= FREE_USES_MAX:
            raise CreditsError(f"Free(…, uses=…): a whole number of free uses from 1 to {FREE_USES_MAX:,}, "
                               "e.g. Free.first(\"message\", 20).")

    @staticmethod
    def once(activity: str, per: Optional[str] = None) -> "Free":
        return Free(activity, Period.EVER, per)

    @staticmethod
    def first(activity: str, uses: int, per: Optional[str] = None) -> "Free":
        """The free trial: the first ``uses`` uses of ``activity`` are free for each person, for good."""
        return Free(activity, Period.EVER, per, uses)

    @staticmethod
    def daily(activity: str, uses: int = 1) -> "Free":
        return Free(activity, Period.DAY, uses=uses)

    @staticmethod
    def monthly(activity: str, uses: int = 1) -> "Free":
        return Free(activity, Period.MONTH, uses=uses)


@dataclass(frozen=True)
class Pack:
    """A pack of credits and its prices: ``cfa`` in the CFA franc zone (XOF or XAF, same amount, mobile money),
    ``eur`` elsewhere (card), ``stars`` on Telegram (Telegram Stars, the only means Telegram allows for credits).
    A pack without ``eur`` is sold in the CFA zone only; without ``stars``, it is not sold on Telegram."""

    credits: int
    cfa: Optional[int] = None
    eur: Optional[float] = None
    stars: Optional[int] = None

    def __post_init__(self) -> None:
        if isinstance(self.credits, bool) or not isinstance(self.credits, int) or not 1 <= self.credits <= 1_000_000:
            raise CreditsError("Pack(credits, …): a whole number of credits from 1 to 1,000,000, e.g. Pack(100, cfa=500).")
        if self.cfa is None and self.eur is None and self.stars is None:
            raise CreditsError("Pack(…) needs a price: Pack(100, cfa=500, eur=0.99, stars=77).")
        if self.stars is not None and (isinstance(self.stars, bool) or not isinstance(self.stars, int)
                                       or not 1 <= self.stars <= 100_000):
            raise CreditsError("Pack(…, stars=…) is a whole number of Telegram Stars, e.g. stars=77.")
        if self.cfa is not None and (isinstance(self.cfa, bool) or not isinstance(self.cfa, int) or self.cfa < 1):
            raise CreditsError("Pack(…, cfa=…) is a whole number of CFA francs, e.g. cfa=500.")
        if self.eur is not None and (isinstance(self.eur, bool) or not isinstance(self.eur, (int, float)) or self.eur <= 0):
            raise CreditsError("Pack(…, eur=…) is a price in euros above 0, e.g. eur=0.99.")

    @property
    def id(self) -> str:
        return f"{PACK_PREFIX}{self.credits}"

    def price_in(self, country: Optional[str]) -> Optional[Tuple[float, str]]:
        """(amount, currency) for a buyer in ``country``, or ``None``: not sold there."""
        country = (country or "").upper()
        if country in CFA_ZONE and self.cfa is not None:
            return float(self.cfa), "XAF" if country in XAF_ZONE else "XOF"
        return (float(self.eur), "EUR") if self.eur is not None else None

    def euros_in(self, country: Optional[str]) -> Optional[float]:
        price = self.price_in(country)
        if price is None:
            return None
        return price[0] if price[1] == "EUR" else price[0] * EUROS_PER_CFA


@dataclass(frozen=True)
class Credits:
    """The credits of a bot (``bot.credits(Credits(…))``).

    ``prices``: credits per activity (a lower-case name), the floor of the price. ``packs``: what is sold.
    ``free``: the free uses. ``validity_days``: the balance ends that many days after the last purchase (0: never).
    ``messages``: the WhatsApp bubbles an activity sends (measure them with ``turn.bubbles_sent``): the price is
    then raised in the person's country to cover them. ``names``: how an activity is said to the person.
    ``language``: ``"fr"``, ``"en"``, ``"es"`` or ``"de"``. ``round_to``: a raised price is rounded up to it."""

    prices: Mapping[str, int]
    packs: Sequence[Pack] = ()
    free: Sequence[Free] = ()
    validity_days: int = 365
    messages: Mapping[str, int] = field(default_factory=dict)
    names: Mapping[str, str] = field(default_factory=dict)
    language: str = "fr"
    round_to: int = 5
    price_setting: str = PRICE_SETTING

    def __post_init__(self) -> None:
        if not isinstance(self.prices, Mapping) or not self.prices:
            raise CreditsError("Credits(prices={\"lesson\": 5}): at least one activity and its price in credits.")
        for name, price in self.prices.items():
            if not isinstance(name, str) or not _NAME.match(name):
                raise CreditsError(f"Activity {name!r}: a lower-case name, letters, digits and _, e.g. \"exam\".")
            if isinstance(price, bool) or not isinstance(price, int) or not 0 <= price <= 1_000_000:
                raise CreditsError(f"The price of {name!r} is a whole number of credits from 0 to 1,000,000.")
        for f in self.free:
            if not isinstance(f, Free) or f.activity not in self.prices:
                raise CreditsError(f"free=[Free.daily(\"lesson\")]: each Free names an activity of prices ({f!r}).")
        for name, n in dict(self.messages).items():
            if name not in self.prices or isinstance(n, bool) or not isinstance(n, int) or n < 0:
                raise CreditsError(f"messages={{\"{name}\": 15}}: an activity of prices and a whole number of bubbles.")
        if any(not isinstance(p, Pack) for p in self.packs):
            raise CreditsError("packs=[Pack(100, cfa=500, eur=0.99)]: Pack objects.")
        if len({p.credits for p in self.packs}) != len(self.packs):
            raise CreditsError("Two packs with the same number of credits: one pack per size.")
        if isinstance(self.validity_days, bool) or not isinstance(self.validity_days, int) or self.validity_days < 0:
            raise CreditsError("validity_days: a whole number of days, 0 for a balance that never ends.")
        if self.language not in _TEXTS:
            raise CreditsError(f"language: one of {', '.join(sorted(_TEXTS))}.")
        if isinstance(self.round_to, bool) or not isinstance(self.round_to, int) or self.round_to < 1:
            raise CreditsError("round_to: a whole number of credits, 1 or more.")

    def star_products(self, language: Optional[str] = None) -> Tuple[Any, ...]:
        """The packs with a price in Stars, as products of ``technas.sales`` (``bot.sell`` adds them by itself)."""
        if not any(p.stars is not None for p in self.packs):
            return ()
        from .sales import Product
        word = _WORD.get((language or self.language)[:2], _WORD["en"])
        return tuple(Product(p.id, f"{p.credits} {word}", stars=p.stars) for p in self.packs if p.stars is not None)

    def settings(self) -> List[Any]:
        """The setting ``bot.credits`` declares: the prices, changed without deploying."""
        from .bot import Setting
        default = " ".join(f"{a}={p}" for a, p in self.prices.items())
        return [Setting(self.price_setting, default=default[:200],
                        description="Prix en crédits, « activité=prix » (pays=non : pas de plancher par pays)")]


# ── The sentences ─────────────────────────────────────────────────────────────────────────

_TEXTS: Dict[str, Dict[str, str]] = {
    "fr": {"short": "{what} coûte *{price} crédits*, et ton solde est de *{balance} crédit{s}*.",
           "buy": "Acheter des crédits", "menu": "Menu", "next": "Que veux-tu faire maintenant ?",
           "balance": "💳 Ton solde : *{balance} crédit{s}*.", "until": " Valable jusqu'au {date}.",
           "packs": "💳 *Acheter des crédits*\n\n{balance}\n\nLes paquets :\n{lines}",
           "pack": "• *{credits} crédits* : {price}", "pick": "Quel paquet veux-tu ?",
           "none": "Aucun paquet n'est proposé dans ton pays pour le moment.",
           "link": "Voici ton lien de paiement pour *{credits} crédits* ({price}) :\n{url}",
           "paid": "✅ Paiement reçu : *+{credits} crédits*. Ton solde : *{balance} crédits*."},
    "en": {"short": "{what} costs *{price} credits*, and your balance is *{balance} credit{s}*.",
           "buy": "Buy credits", "menu": "Menu", "next": "What would you like to do now?",
           "balance": "💳 Your balance: *{balance} credit{s}*.", "until": " Valid until {date}.",
           "packs": "💳 *Buy credits*\n\n{balance}\n\nThe packs:\n{lines}",
           "pack": "• *{credits} credits*: {price}", "pick": "Which pack would you like?",
           "none": "No pack is offered in your country for now.",
           "link": "Here is your payment link for *{credits} credits* ({price}):\n{url}",
           "paid": "✅ Payment received: *+{credits} credits*. Your balance: *{balance} credits*."},
    "es": {"short": "{what} cuesta *{price} créditos* y tu saldo es de *{balance} crédito{s}*.",
           "buy": "Comprar créditos", "menu": "Menú", "next": "¿Qué quieres hacer ahora?",
           "balance": "💳 Tu saldo: *{balance} crédito{s}*.", "until": " Válido hasta el {date}.",
           "packs": "💳 *Comprar créditos*\n\n{balance}\n\nLos paquetes:\n{lines}",
           "pack": "• *{credits} créditos*: {price}", "pick": "¿Qué paquete quieres?",
           "none": "Por ahora no hay ningún paquete en tu país.",
           "link": "Aquí tienes tu enlace de pago para *{credits} créditos* ({price}):\n{url}",
           "paid": "✅ Pago recibido: *+{credits} créditos*. Tu saldo: *{balance} créditos*."},
    "de": {"short": "{what} kostet *{price} Credits*, dein Guthaben beträgt *{balance} Credit{s}*.",
           "buy": "Credits kaufen", "menu": "Menü", "next": "Was möchtest du jetzt tun?",
           "balance": "💳 Dein Guthaben: *{balance} Credit{s}*.", "until": " Gültig bis {date}.",
           "packs": "💳 *Credits kaufen*\n\n{balance}\n\nDie Pakete:\n{lines}",
           "pack": "• *{credits} Credits*: {price}", "pick": "Welches Paket möchtest du?",
           "none": "In deinem Land wird gerade kein Paket angeboten.",
           "link": "Hier ist dein Zahlungslink für *{credits} Credits* ({price}):\n{url}",
           "paid": "✅ Zahlung erhalten: *+{credits} Credits*. Dein Guthaben: *{balance} Credits*."},
}


_WORD = {"fr": "crédits", "en": "credits", "es": "créditos", "pt": "créditos", "de": "Credits", "it": "crediti"}


def _money_text(amount: float, currency: str) -> str:
    if currency == "XTR":
        return f"{int(amount)} Stars"
    if currency == "EUR":
        return f"{amount:.2f} €".replace(".", ",")
    return f"{int(amount):,} FCFA".replace(",", " ")


# ── What a turn sees ──────────────────────────────────────────────────────────────────────

class Reason(str, Enum):
    PAID = "paid"                  # the price was taken
    FREE = "free"                  # a free use (Free.once / daily / monthly)
    ZERO = "zero"                  # the price is 0
    OFFERED = "offered"            # charge(…, offered=True): your code offers it
    INSUFFICIENT = "insufficient"  # not enough credits: nothing was taken

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


@dataclass
class Charge:
    """What ``ctx.credits.charge`` says. ``ok``: the activity may start (the price is already taken).
    ``reply``: when ``ok`` is false, the answer to send (price, balance, buttons)."""

    ok: bool
    activity: str
    price: int
    reason: Reason
    balance: int
    reply: Any = None
    reference: str = ""
    _view: Any = field(default=None, repr=False)
    _free_key: str = field(default="", repr=False)

    def refund(self) -> bool:
        """Give back what this charge took (once): the credits, or the free use. True if something came back."""
        return self._view._refund(self) if self._view is not None else False


def _now(ctx: Any) -> int:
    try:
        return int(ctx.now().timestamp())
    except Exception:  # noqa: BLE001 — a context without a clock (a test double)
        return int(time.time())


def _country(ctx: Any) -> Optional[str]:
    user = getattr(ctx, "user", None)
    country = getattr(user, "country", None) if user is not None else None
    if country is None:
        return None
    return str(getattr(country, "value", country)).upper()


def _on_telegram(ctx: Any) -> bool:
    """Is this person on Telegram? Their id says so (``telegram-…``), on every event."""
    return str(getattr(getattr(ctx, "user", None), "phone", "") or "").startswith("telegram-")


def _free_used(value: Any, stamp: str) -> int:
    """The free uses already taken in the period ``stamp``. Stored as the stamp alone for one use (what every
    profile written before ``uses`` holds), then ``"<stamp>#<n>"``."""
    if not isinstance(value, str):
        return 0
    seen, _, n = value.partition("#")
    if seen != stamp:
        return 0
    return int(n) if n.isdigit() and int(n) > 0 else 1


def _free_mark(stamp: str, used: int) -> str:
    return stamp if used <= 1 else f"{stamp}#{used}"


class CreditsView:
    """``ctx.credits``: the credits of the person of this turn."""

    def __init__(self, ctx: Any, declared: Credits) -> None:
        self._ctx = ctx
        self._declared = declared

    # ── the store (the profile) ──
    def _read(self) -> Dict[str, Any]:
        raw = self._ctx.profile.get(PROFILE_KEY)
        c = dict(raw) if isinstance(raw, dict) else {}
        c["s"] = int(c.get("s") or 0) if not isinstance(c.get("s"), bool) else 0
        for k, kind in (("j", list), ("d", list), ("a", dict), ("f", dict), ("m", dict)):
            c[k] = kind(c.get(k) or kind())
        days = self._declared.validity_days
        if days and c["s"] > 0 and isinstance(c.get("x"), (int, float)) and _now(self._ctx) - int(c["x"]) > days * 86400:
            self._move(c, -c["s"], "expired", "")
            c["s"] = 0
            self._write(c)
        return c

    def _write(self, c: Dict[str, Any]) -> None:
        c["j"] = c["j"][-LEDGER_MAX:]
        c["d"] = c["d"][-DONE_MAX:]
        self._ctx.profile[PROFILE_KEY] = {k: v for k, v in c.items() if v not in ({}, [], None)} or {"s": 0}

    def _move(self, c: Dict[str, Any], delta: int, code: str, reference: str, kind: str = "") -> None:
        now = _now(self._ctx)
        c["j"].append([now, int(delta), code, reference[:40]])
        # The counters of the month, added up by Technas for the Console (bought, used per activity, offered,
        # expired): the ledger keeps only the last moves.
        month = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m")
        m = c.get("m") if isinstance(c.get("m"), dict) and c["m"].get("k") == month else {"k": month}
        kind = kind or ("bought" if code == "purchase" else "expired" if code == "expired" else
                        "refund" if code == "refund" else "used" if delta < 0 else "offered")
        if kind == "bought":
            m["a"] = int(m.get("a") or 0) + int(delta)
        elif kind == "expired":
            m["e"] = int(m.get("e") or 0) - int(delta)
        elif kind == "offered":
            m["o"] = int(m.get("o") or 0) + int(delta)
        else:                                            # used (negative) or refunded (positive), per activity
            per = m.get("u") if isinstance(m.get("u"), dict) else {}
            activity = code if kind == "used" else (reference.rsplit("-", 1)[0] if "-" in reference else "refund")
            per[activity[:24]] = int(per.get(activity[:24]) or 0) - int(delta)
            m["u"] = {k: v for k, v in per.items() if v}
        c["m"] = m

    # ── reading ──
    @property
    def balance(self) -> int:
        return self._read()["s"]

    @property
    def expires_at(self) -> Optional[datetime]:
        """When the balance ends (``validity_days`` after the last purchase), or ``None``."""
        c, days = self._read(), self._declared.validity_days
        if not days or not isinstance(c.get("x"), (int, float)):
            return None
        return datetime.fromtimestamp(int(c["x"]) + days * 86400, tz=timezone.utc)

    def ledger(self) -> List[Tuple[datetime, int, str, str]]:
        """The last movements: (when, credits, what, reference), oldest first."""
        return [(datetime.fromtimestamp(m[0], tz=timezone.utc), m[1], m[2], m[3]) for m in self._read()["j"]]

    def price(self, activity: str) -> int:
        """The price of ``activity`` for this person: the setting (or ``prices``), raised in their country to cover
        the messages it sends. 0 stays 0."""
        declared = self._declared
        if activity not in declared.prices:
            raise CreditsError(f"{activity!r} is not an activity of Credits(prices=…): {', '.join(declared.prices)}.")
        text = self._setting()
        read = _read_prices(text, declared.prices)
        base = read.get(activity, declared.prices[activity])
        if base == 0 or not _floor_on(text) or not declared.messages.get(activity):
            return base
        country = _country(self._ctx)
        value = min((e / p.credits for p in declared.packs if (e := p.euros_in(country))), default=0.0)
        if value <= 0:
            return base
        cost = declared.messages[activity] * MESSAGE_PRICES.get(country or "", DEAREST_MESSAGE)
        r = declared.round_to
        return max(base, r * math.ceil(cost / value / r))

    def _setting(self) -> Any:
        try:
            return self._ctx.settings.get(self._declared.price_setting)
        except Exception:  # noqa: BLE001
            return None

    # ── spending ──
    def charge(self, activity: str, *, key: Optional[str] = None, offered: bool = False,
               language: Optional[str] = None) -> Charge:
        """BEFORE an activity: a free use if one is left, else the price taken now (the activity is never cut for
        want of credits later). Not enough credits: ``ok`` is false, nothing is taken, ``reply`` is ready.
        ``key``: for ``Free.once(…, per=…)``, the value it is counted for (a language, a level…)."""
        price = self.price(activity)
        c, now = self._read(), _now(self._ctx)
        reference = f"{activity}-{now}"
        if offered:
            return Charge(True, activity, 0, Reason.OFFERED, c["s"], reference=reference, _view=self)
        for f in self._declared.free:
            if f.activity != activity:
                continue
            stamp, slot = self._free_slot(f, key, now)
            used = _free_used(c["f"].get(slot), stamp)
            if used < f.uses:
                c["f"][slot] = _free_mark(stamp, used + 1)
                self._write(c)
                return Charge(True, activity, 0, Reason.FREE, c["s"], reference=reference, _view=self, _free_key=slot)
        if price == 0:
            return Charge(True, activity, 0, Reason.ZERO, c["s"], reference=reference, _view=self)
        if c["s"] < price:
            return Charge(False, activity, price, Reason.INSUFFICIENT, c["s"],
                          reply=self._short_reply(activity, price, c["s"], language))
        c["s"] -= price
        self._move(c, -price, activity, reference)
        self._write(c)
        return Charge(True, activity, price, Reason.PAID, c["s"], reference=reference, _view=self)

    def _free_slot(self, f: Free, key: Optional[str], now: int) -> Tuple[str, str]:
        day = datetime.fromtimestamp(now, tz=timezone.utc).date()
        stamp = {Period.EVER: "1", Period.DAY: day.isoformat(), Period.MONTH: day.isoformat()[:7]}[f.period]
        slot = f"{f.activity}:{f.period.value}" + (f":{str(key)[:24]}" if f.per and key is not None else "")
        return stamp, slot

    def free_left(self, activity: str, *, key: Optional[str] = None) -> int:
        """How many free uses of ``activity`` this person still has now (all the ``Free`` of the activity added
        up): what a bot says before the trial ends (« il te reste 3 messages offerts »)."""
        if activity not in self._declared.prices:
            raise CreditsError(f"{activity!r} is not an activity of Credits(prices=…): "
                               f"{', '.join(self._declared.prices)}.")
        c, now, left = self._read(), _now(self._ctx), 0
        for f in self._declared.free:
            if f.activity == activity:
                stamp, slot = self._free_slot(f, key, now)
                left += max(0, f.uses - _free_used(c["f"].get(slot), stamp))
        return left

    def _refund(self, charge: Charge) -> bool:
        if not charge.ok or not charge.reference:
            return False
        c = self._read()
        if any(m[2] == "refund" and m[3] == charge.reference[:40] for m in c["j"]):
            return False
        if charge.price > 0:
            c["s"] += charge.price
        elif charge._free_key and charge._free_key in c["f"]:
            stamp, _, _ = str(c["f"][charge._free_key]).partition("#")
            left = _free_used(c["f"][charge._free_key], stamp) - 1
            if left > 0:
                c["f"][charge._free_key] = _free_mark(stamp, left)
            else:
                del c["f"][charge._free_key]
        else:
            return False
        self._move(c, charge.price, "refund", charge.reference)
        self._write(c)
        return True

    def grant(self, credits: int, reason: str, reference: str) -> bool:
        """Credits your code offers (a trial, a referral, a gesture), once per ``reference``. True if added."""
        if isinstance(credits, bool) or not isinstance(credits, int) or credits < 1:
            raise CreditsError("grant(credits, …): a whole number of credits, 1 or more.")
        if not isinstance(reference, str) or not reference:
            raise CreditsError("grant(…, reference=…): a text that names this gift, so it is never given twice.")
        c = self._read()
        if reference in c["d"]:
            return False
        c["d"].append(reference)
        c["s"] += credits
        self._move(c, credits, str(reason)[:16] or "grant", reference)
        self._write(c)
        return True

    # ── buying ──
    def packs(self) -> List[Tuple[Pack, float, str]]:
        """The packs sold to this person: (pack, amount, currency). On Telegram, the packs with a price in Stars
        (currency ``XTR``), once selling in Stars is open for the bot; never another price: Telegram closes the bots
        that sell digital goods another way."""
        if _on_telegram(self._ctx):
            if getattr(self._ctx, "_sales_stars", None) != "open":
                return []
            return [(p, float(p.stars), "XTR") for p in self._declared.packs if p.stars is not None]
        country = _country(self._ctx)
        return [(p, *price) for p in self._declared.packs if (price := p.price_in(country))]

    def balance_text(self, language: Optional[str] = None) -> str:
        t, c = self._t(language), self._read()
        text = t["balance"].format(balance=c["s"], s="s" if c["s"] > 1 else "")
        end = self.expires_at
        return text + (t["until"].format(date=end.strftime("%d/%m/%Y")) if end and c["s"] > 0 else "")

    def packs_reply(self, language: Optional[str] = None) -> Any:
        """The answer that lists the packs of this country, one button each (``message.choice`` = ``pack.id``)."""
        from .bot import Choice, Reply
        t, sold = self._t(language), self.packs()
        if not sold:
            return Reply.text(t["none"])
        lines = "\n".join(t["pack"].format(credits=p.credits, price=_money_text(a, cur)) for p, a, cur in sold)
        return Reply.text(t["packs"].format(balance=self.balance_text(language), lines=lines)).choices(
            t["pick"], *[Choice(p.id, f"{p.credits}") for p, _, _ in sold])

    def pack_of(self, choice: Optional[str]) -> Optional[Pack]:
        """The pack a button named (``message.choice``), if it is sold in this country."""
        return next((p for p, _, _ in self.packs() if p.id == choice), None)

    def checkout(self, pack: Pack, *, pay: Any = None, customer: Any = None, reference: Optional[str] = None,
                 language: Optional[str] = None, **options: Any) -> Any:
        """Ask Technas Pay for a payment link for ``pack`` (``pay``: ``ctx.technas.pay``, ``customer``: a
        ``technas.pay.Customer``), note it as pending, and return the answer with the link. Credited only by
        ``settle``. Mobile money in the CFA zone, card elsewhere. ``reference``: yours, unique per purchase (Technas Pay
        answers the same payment to the same reference); without it, one is drawn.

        On Telegram: the invoice in Stars of the pack (``pay`` and ``customer`` are not needed), credited by itself
        once paid."""
        from .bot import Reply
        if _on_telegram(self._ctx) and any(p.id == pack.id for p, _, _ in self.packs()):
            return self._ctx.sales.request(pack.id).reply
        if _on_telegram(self._ctx):
            raise CreditsError("Nothing can be sold on Telegram: it only allows its own Stars for digital goods, and "
                               "closes a bot that takes another payment. ctx.credits.packs() is empty there: show no "
                               "pack, no price and no payment link when message.channel is Channel.TELEGRAM. "
                               "To sell there: Pack(…, stars=77), then open the Stars of the bot.")
        if pay is None:
            raise CreditsError("checkout(pack, pay=ctx.technas.pay, customer=Customer(…)): both are needed off Telegram.")
        price = pack.price_in(_country(self._ctx))
        if price is None:
            raise CreditsError(f"The pack of {pack.credits} credits is not sold in this country.")
        from .pay import Currency, Money, PaymentMethod
        amount, currency = price
        method = PaymentMethod.CARD if currency == "EUR" else PaymentMethod.MOBILE_MONEY
        # One reference is one payment for Technas Pay: two people buying the same pack in the same second need two.
        reference = reference or f"cr-{_now(self._ctx)}-{pack.credits}-{secrets.token_hex(4)}"
        payment = pay.payments.create(amount=Money(amount if currency == "EUR" else int(amount), Currency(currency)),
                                      reference=reference, customer=customer, method=method, **options)
        c = self._read()
        c["a"][reference] = [pack.credits, _now(self._ctx), str(int(amount) if currency != "EUR" else amount), currency]
        while len(c["a"]) > PENDING_MAX:
            c["a"].pop(min(c["a"], key=lambda r: c["a"][r][1]))
        self._write(c)
        url = getattr(payment, "checkout_url", None) or getattr(payment, "url", None) or ""
        return Reply.text(self._t(language)["link"].format(credits=pack.credits, price=_money_text(amount, currency),
                                                           url=url))

    def pending(self) -> Dict[str, List[Any]]:
        """Payment links not paid yet: reference → [credits, when, amount, currency]."""
        return self._read()["a"]

    def settle(self, reference: str, status: str, amount: Any, currency: Optional[str]) -> Optional[int]:
        """What Technas Pay says of ``reference`` (a webhook, or ``pay.payments.get_by_reference``): credits the pack
        ONCE when ``status`` is ``completed`` and the amount and currency are those asked. Returns the credits added,
        or ``None`` (not paid, unknown, already credited, or a different amount)."""
        c = self._read()
        if status != "completed" or reference in c["d"] or reference not in c["a"]:
            return None
        credits, _, asked, asked_currency = c["a"][reference][:4]
        if _number(amount) != _number(asked) or (asked_currency and currency and currency != asked_currency):
            return None
        del c["a"][reference]
        c["d"].append(reference)
        c["s"] += int(credits)
        c["x"] = _now(self._ctx)                                   # the validity starts again from this purchase
        self._move(c, int(credits), "purchase", reference)
        self._write(c)
        return int(credits)

    def _sold(self, sale: Any, paid: bool) -> Any:
        """A pack paid in Stars, or given back: moves the balance once. Its sentence, or ``None``: not a pack."""
        from .bot import Reply
        pack = next((p for p in self._declared.packs if p.stars is not None and p.id == sale.product), None)
        if pack is None:
            return None
        c, reference = self._read(), sale.id if paid else f"r-{sale.id}"
        if reference not in c["d"]:
            taken = pack.credits if paid else -min(pack.credits, c["s"])       # never below zero
            c["d"].append(reference)
            c["s"] += taken
            if paid:
                c["x"] = _now(self._ctx)
            if taken:
                self._move(c, taken, "purchase" if paid else "returned", reference, "bought")
            self._write(c)
        return Reply.text(self.paid_text(pack.credits) if paid else self.balance_text())

    def paid_text(self, credits: int, language: Optional[str] = None) -> str:
        return self._t(language)["paid"].format(credits=credits, balance=self.balance)

    # ── sentences ──
    def _t(self, language: Optional[str]) -> Dict[str, str]:
        return _TEXTS.get((language or self._declared.language)[:2], _TEXTS[self._declared.language])

    def _short_reply(self, activity: str, price: int, balance: int, language: Optional[str]) -> Any:
        from .bot import Choice, Reply
        t = self._t(language)
        what = self._declared.names.get(activity, activity)
        text = t["short"].format(what=what, price=price, balance=balance, s="s" if balance > 1 else "")
        buttons = ([Choice(BUY_CHOICE, t["buy"])] if self.packs() else []) + [Choice(MENU_CHOICE, t["menu"])]
        return Reply.text(text).choices(t["next"], *buttons)


def _number(v: Any) -> Optional[float]:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _read_prices(text: Any, known: Mapping[str, int]) -> Dict[str, int]:
    """``"lesson=5 exam=60"`` → ``{"lesson": 5, "exam": 60}``; an unknown name or a bad number is IGNORED (that
    activity keeps its declared price: never 0 by mistake)."""
    read: Dict[str, int] = {}
    if not isinstance(text, str):
        return read
    for piece in re.split(r"[\s,;]+", text.strip().lower()):
        name, eq, value = piece.partition("=")
        if eq and name in known and re.fullmatch(r"\d{1,7}", value) and int(value) <= 1_000_000:
            read[name] = int(value)
    return read


def _floor_on(text: Any) -> bool:
    return not (isinstance(text, str) and re.search(r"(?:^|[\s,;])pays=non(?:$|[\s,;])", text.strip().lower()))
