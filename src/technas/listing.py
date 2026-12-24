"""The listing of a hosted bot: what a store shows of it. Standard library only.

    from technas.bot import Bot
    from technas.limits import Country
    from technas.listing import Category, Listing, Price, PriceUnit, Publisher, Texts

    bot = Bot("anglais")
    bot.listing(Listing(
        slug="dodokpo",                               # its public name: bots.technas.fr/dodokpo
        name="Dodokpo",
        icon="https://media.example.com/dodokpo/icon.png",
        screenshots=["https://media.example.com/dodokpo/1.png"],
        tagline=Texts(fr="Ton niveau en langues, en quelques minutes", en="Your language level in a few minutes",
                      pt="…", es="…", de="…", it="…"),
        description=Texts(fr="…", en="…", pt="…", es="…", de="…", it="…"),
        category=Category.EDUCATION,
        prices=[Price(500, "XOF", per=PriceUnit.MONTH, countries=[Country.TG])],     # none: the bot is free
        countries=[Country.TG, Country.BJ],                                          # left out: every country
        publisher=Publisher("Technas OÜ", website="https://technas.fr", email="hello@technas.fr"),
    ))

``technas deploy`` sends it with the bot. ``t.functions.listing.put("anglais", listing)`` writes it without
deploying; the Console edits it too. A deploy replaces the listing kept by Technas only when the one of the code
changed since the deploy before: an edit made in the Console stays until the code says something else.

A listing is born a DRAFT and nothing here publishes it: the status is never declared. Technas decides when a
listing is shown.

The rules are the ones Technas applies (the same cases run on the server, here and in the Node SDK:
``tests/listing_cases.json``). A mistake raises ``ListingError`` when the object is built; ``error.field`` names
the key of ``technas.json`` at fault (``identifiant``, ``editeur.nom``…).

``Fiche``, ``Textes``, ``Prix``, ``Unite``, ``Categorie`` and ``Editeur`` are the same classes, in French.
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Optional, Tuple

__all__ = ["Listing", "Texts", "Price", "PriceUnit", "Category", "Publisher", "ListingError", "LANGUAGES",
           "Fiche", "Textes", "Prix", "Unite", "Categorie", "Editeur"]

#: The six languages of a listing. Every text is written in each of them.
LANGUAGES: Tuple[str, ...] = ("fr", "en", "pt", "es", "de", "it")


class Category(str, Enum):
    """Where the store files the bot. A closed list."""

    EDUCATION = "education"
    SHOPPING = "commerce"
    BEAUTY = "beaute"
    REAL_ESTATE = "immobilier"
    HEALTH = "sante"
    FINANCE = "finance"
    PUBLIC_SERVICES = "services_publics"
    TRANSPORT = "transport"
    FOOD = "restauration"
    ENTERTAINMENT = "divertissement"
    PRODUCTIVITY = "productivite"
    JOBS = "emploi"
    OTHER = "autre"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class PriceUnit(str, Enum):
    """What a price pays for: once, or per message, minute, session, day, week, month or year."""

    ONCE = "unique"
    MESSAGE = "message"
    MINUTE = "minute"
    SESSION = "seance"
    DAY = "jour"
    WEEK = "semaine"
    MONTH = "mois"
    YEAR = "an"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


CATEGORIES: Tuple[str, ...] = tuple(c.value for c in Category)
UNITS: Tuple[str, ...] = tuple(u.value for u in PriceUnit)
#: Addresses of the site and bots of Technas: no listing takes them.
RESERVED = frozenset({"technas", "admin", "api", "www", "bot", "bots", "magasin", "store", "catalogue", "categories",
                      "editeur", "editeurs", "signaler", "aide", "legal", "static", "assets",
                      "sena", "alma", "mofiala", "afa", "atelier"})
NAME_MIN, NAME_MAX = 2, 30
TAGLINE_MIN, TAGLINE_MAX = 10, 80
DESCRIPTION_MIN, DESCRIPTION_MAX = 40, 1500
LABEL_MAX = 60
MAX_SCREENSHOTS = 8
MAX_PRICES = 12
MAX_COUNTRIES = 250
MAX_URL = 300
MAX_AMOUNT = 1_000_000_000
PUBLISHER_NAME_MIN, PUBLISHER_NAME_MAX = 2, 60

_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,30}[a-z0-9]\Z")
_IMAGE = re.compile(r"^https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}(/[A-Za-z0-9._~%+-]+)+\.(png|jpg|jpeg|webp)\Z")
_SITE = re.compile(r"^https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?\.[a-z]{2,}(/[A-Za-z0-9._~%+/-]*)?\Z")
_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}\Z")
_CURRENCY = re.compile(r"^[A-Z]{3}\Z")
_COUNTRY = re.compile(r"^[A-Z]{2}\Z")
_KEYS = ("identifiant", "nom", "icone", "captures", "accroche", "description", "categorie", "prix", "pays", "editeur")
_REQUIRED = ("identifiant", "nom", "icone", "accroche", "description", "categorie", "editeur")


class ListingError(ValueError):
    """A listing Technas would refuse. ``field``: the key of ``technas.json`` at fault (``nom``, ``editeur.site``…)."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field


# ── The rules, on the format of technas.json (the same on the server and in the Node SDK) ─────

def _text(value: Any, low: int, high: int) -> Optional[str]:
    if not isinstance(value, str):
        return None
    clean = value.strip()
    if not low <= len(clean) <= high or any(ord(c) < 32 and c != "\n" for c in clean):
        return None
    return clean


def _texts(value: Any, low: int, high: int, lines: bool = False) -> Optional[Dict[str, str]]:
    if not isinstance(value, Mapping) or set(value) != set(LANGUAGES):
        return None
    clean: Dict[str, str] = {}
    for language in LANGUAGES:
        text = _text(value[language], low, high)
        if text is None or (not lines and "\n" in text):
            return None
        clean[language] = text
    return clean


def _codes(value: Any, most: int) -> Optional[List[str]]:
    if (not isinstance(value, list) or not 1 <= len(value) <= most
            or any(not isinstance(c, str) or not _COUNTRY.match(c) for c in value) or len(set(value)) != len(value)):
        return None
    return list(value)


def _amount(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or not 0 < value <= MAX_AMOUNT:
        return False
    return abs(value * 100 - round(value * 100)) < 1e-6


def _price(raw: Any) -> Optional[Dict[str, Any]]:
    if (not isinstance(raw, Mapping) or set(raw) - {"montant", "devise", "unite", "pays", "libelle"}
            or not _amount(raw.get("montant")) or not isinstance(raw.get("devise"), str)
            or not _CURRENCY.match(raw["devise"]) or raw.get("unite") not in UNITS):
        return None
    amount = raw["montant"]
    clean: Dict[str, Any] = {"montant": int(amount) if float(amount).is_integer() else round(float(amount), 2),
                             "devise": raw["devise"], "unite": raw["unite"]}
    if "pays" in raw:
        codes = _codes(raw["pays"], MAX_COUNTRIES)
        if codes is None:
            return None
        clean["pays"] = codes
    if "libelle" in raw:
        label = _texts(raw["libelle"], 1, LABEL_MAX)
        if label is None:
            return None
        clean["libelle"] = label
    return clean


def check(raw: Any) -> Dict[str, Any]:
    """The listing as Technas keeps it (texts trimmed, amounts tidied), from the ``fiche`` of ``technas.json``.
    Raises ``ListingError`` on the first mistake."""
    six = ", ".join(LANGUAGES)
    if not isinstance(raw, Mapping):
        raise ListingError("fiche", "A listing is an object: build it with Listing(slug=…, name=…, icon=…, tagline=…, "
                                    "description=…, category=…, publisher=…).")
    for key in sorted(map(str, set(raw) - set(_KEYS))):
        raise ListingError(key, f"A listing has no {key!r}: its keys are {', '.join(_KEYS)}. The status of a listing "
                                "is never declared: Technas decides when it is shown.")
    for key in _REQUIRED:
        if key not in raw:
            raise ListingError(key, f"A listing needs {key!r}.")
    slug = raw["identifiant"]
    if not isinstance(slug, str) or not _SLUG.match(slug) or "--" in slug:
        raise ListingError("identifiant", f"slug={slug!r}: the public name of the bot in its address, 3 to 32 "
                           "characters: a lowercase letter, then lowercase letters, digits or single hyphens, "
                           "e.g. slug=\"my-bot\".")
    if slug in RESERVED:
        raise ListingError("identifiant", f"slug={slug!r} is reserved: choose another one.")
    name = _text(raw["nom"], NAME_MIN, NAME_MAX)
    if name is None or "\n" in name:
        raise ListingError("nom", f"name is the name people see, {NAME_MIN} to {NAME_MAX} characters on one line "
                                  f"(got {raw['nom']!r}).")
    icon = raw["icone"]
    if not isinstance(icon, str) or len(icon) > MAX_URL or not _IMAGE.match(icon):
        raise ListingError("icone", f"icon is the https address of a square image (png, jpg or webp), without ? or #, "
                                    f"{MAX_URL} characters at most (got {icon!r}).")
    screenshots = raw.get("captures", [])
    if (not isinstance(screenshots, list) or len(screenshots) > MAX_SCREENSHOTS
            or len(set(map(str, screenshots))) != len(screenshots)
            or any(not isinstance(s, str) or len(s) > MAX_URL or not _IMAGE.match(s) for s in screenshots)):
        raise ListingError("captures", f"screenshots is a list of {MAX_SCREENSHOTS} https addresses of images at most "
                                       "(png, jpg or webp), all different.")
    tagline = _texts(raw["accroche"], TAGLINE_MIN, TAGLINE_MAX)
    if tagline is None:
        raise ListingError("accroche", f"tagline is one sentence per language ({six}), {TAGLINE_MIN} to {TAGLINE_MAX} "
                                       "characters each, on one line: tagline=Texts(fr=…, en=…, pt=…, es=…, de=…, it=…).")
    description = _texts(raw["description"], DESCRIPTION_MIN, DESCRIPTION_MAX, lines=True)
    if description is None:
        raise ListingError("description", f"description is one text per language ({six}), {DESCRIPTION_MIN} to "
                                          f"{DESCRIPTION_MAX} characters each: description=Texts(fr=…, en=…, pt=…, "
                                          "es=…, de=…, it=…).")
    if raw["categorie"] not in CATEGORIES:
        raise ListingError("categorie", "category is a constant of Category, e.g. category=Category.EDUCATION (one of "
                                        + ", ".join(c.name for c in Category) + ").")
    prices = raw.get("prix", [])
    clean_prices: List[Dict[str, Any]] = []
    if isinstance(prices, list) and len(prices) <= MAX_PRICES:
        clean_prices = [p for p in map(_price, prices) if p is not None]
    if not isinstance(prices, list) or len(prices) > MAX_PRICES or len(clean_prices) != len(prices):
        raise ListingError("prix", f"prices is a list of {MAX_PRICES} Price at most (none: the bot is free), each "
                                   "Price(amount, currency, per=PriceUnit.MONTH): an amount above 0 with two decimals "
                                   "at most, a currency of three capital letters (\"XOF\", \"EUR\"), a PriceUnit, and "
                                   f"if you like countries=[Country.TG] and label=Texts(…) of {LABEL_MAX} characters "
                                   "at most.")
    countries: Optional[List[str]] = None
    if "pays" in raw:
        countries = _codes(raw["pays"], MAX_COUNTRIES)
        if countries is None:
            raise ListingError("pays", "countries is the list of the countries where the bot is offered, each once: "
                                       "countries=[Country.TG, Country.FR]. Left out: every country.")
    publisher = raw["editeur"]
    if not isinstance(publisher, Mapping) or set(publisher) - {"nom", "site", "email"}:
        raise ListingError("editeur", "publisher is a Publisher: publisher=Publisher(\"My company\", "
                                      "website=\"https://example.com\", email=\"hello@example.com\").")
    clean_publisher: Dict[str, str] = {}
    publisher_name = _text(publisher.get("nom"), PUBLISHER_NAME_MIN, PUBLISHER_NAME_MAX)
    if publisher_name is None or "\n" in publisher_name:
        raise ListingError("editeur.nom", f"The name of a publisher is who publishes the bot, {PUBLISHER_NAME_MIN} to "
                                          f"{PUBLISHER_NAME_MAX} characters: Publisher(\"My company\").")
    clean_publisher["nom"] = publisher_name
    if "site" in publisher:
        site = publisher["site"]
        if not isinstance(site, str) or len(site) > MAX_URL or not _SITE.match(site):
            raise ListingError("editeur.site", f"The website of a publisher is an https address, e.g. "
                                               f"website=\"https://example.com\" (got {site!r}).")
        clean_publisher["site"] = site
    if "email" in publisher:
        email = publisher["email"]
        if not isinstance(email, str) or len(email) > 120 or not _EMAIL.match(email):
            raise ListingError("editeur.email", f"The email of a publisher is one contact address, e.g. "
                                                f"email=\"hello@example.com\" (got {email!r}).")
        clean_publisher["email"] = email
    clean: Dict[str, Any] = {"identifiant": slug, "nom": name, "icone": icon, "captures": list(screenshots),
                             "accroche": tagline, "description": description, "categorie": raw["categorie"],
                             "prix": clean_prices}
    if countries is not None:
        clean["pays"] = countries
    clean["editeur"] = clean_publisher
    return clean


# ── The objects ──────────────────────────────────────────────────────────────────────────────

def _plain(value: Any) -> Any:
    """A constant (``Country.TG``, ``Category.EDUCATION``) as its value; anything else as it is."""
    return value.value if isinstance(value, Enum) else value


def _list(value: Any, what: str, field: str) -> List[Any]:
    if value is None:
        return []
    if isinstance(value, (str, bytes, Mapping)) or not isinstance(value, Iterable):
        raise ListingError(field, f"{what} is a list.")
    return [_plain(x) for x in value]


class Texts:
    """One text per language, the six of them: ``Texts(fr="…", en="…", pt="…", es="…", de="…", it="…")``.

    ``Texts.same("Pack")`` writes the same text in every language (a brand name, a number)."""

    __slots__ = LANGUAGES

    def __init__(self, *, fr: str, en: str, pt: str, es: str, de: str, it: str) -> None:
        for language, text in zip(LANGUAGES, (fr, en, pt, es, de, it)):
            object.__setattr__(self, language, text)

    @staticmethod
    def same(text: str) -> "Texts":
        return Texts(**{language: text for language in LANGUAGES})

    def to_wire(self) -> Dict[str, Any]:
        return {language: getattr(self, language) for language in LANGUAGES}

    @staticmethod
    def from_wire(raw: Mapping[str, Any]) -> "Texts":
        return Texts(**{language: raw[language] for language in LANGUAGES})

    def __getitem__(self, language: str) -> str:
        if language not in LANGUAGES:
            raise KeyError(f"No language {language!r}: one of {', '.join(LANGUAGES)}.")
        return getattr(self, language)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Texts) and self.to_wire() == other.to_wire()

    def __hash__(self) -> int:
        return hash(tuple(self.to_wire().items()))

    def __repr__(self) -> str:
        return "Texts(" + ", ".join(f"{language}={getattr(self, language)!r}" for language in LANGUAGES) + ")"


def _wire_texts(value: Any) -> Any:
    return value.to_wire() if isinstance(value, Texts) else value


class Price:
    """One price of the bot: ``Price(500, "XOF", per=PriceUnit.MONTH)``.

    ``amount``: above 0, two decimals at most. ``currency``: three capital letters (``"XOF"``, ``"EUR"``).
    ``per``: a ``PriceUnit`` (``ONCE`` by default). ``countries``: where this price applies
    (``[Country.TG]``); left out: wherever the bot is offered. ``label``: a ``Texts`` of 60 characters at most
    (« Pack of 100 credits »)."""

    __slots__ = ("amount", "currency", "per", "countries", "label")

    def __init__(self, amount: Any, currency: str, *, per: PriceUnit = PriceUnit.ONCE,
                 countries: Optional[Iterable[Any]] = None, label: Optional[Texts] = None) -> None:
        wire: Dict[str, Any] = {"montant": amount, "devise": currency, "unite": _plain(per)}
        if countries is not None:
            wire["pays"] = _list(countries, "countries of a price", "prix")
        if label is not None:
            wire["libelle"] = _wire_texts(label)
        clean = _price(wire)
        if clean is None:
            raise ListingError("prix", f"Price({amount!r}, {currency!r}, …): an amount above 0 with two decimals at "
                                       "most, a currency of three capital letters (\"XOF\", \"EUR\"), per=a PriceUnit, "
                                       f"and if you like countries=[Country.TG] (each once) and label=Texts(…) of "
                                       f"{LABEL_MAX} characters at most in each language.")
        self.amount = clean["montant"]
        self.currency: str = clean["devise"]
        self.per = PriceUnit(clean["unite"])
        self.countries: Optional[Tuple[str, ...]] = tuple(clean["pays"]) if "pays" in clean else None
        self.label: Optional[Texts] = Texts.from_wire(clean["libelle"]) if "libelle" in clean else None

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"montant": self.amount, "devise": self.currency, "unite": self.per.value}
        if self.countries is not None:
            wire["pays"] = list(self.countries)
        if self.label is not None:
            wire["libelle"] = self.label.to_wire()
        return wire

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Price) and self.to_wire() == other.to_wire()

    def __repr__(self) -> str:
        return f"Price({self.amount!r}, {self.currency!r}, per=PriceUnit.{self.per.name})"


class Publisher:
    """Who publishes the bot: ``Publisher("My company", website="https://example.com", email="hello@example.com")``.

    Shown on the listing. Whether a publisher is VERIFIED is decided by Technas, never declared here."""

    __slots__ = ("name", "website", "email")

    def __init__(self, name: str, *, website: Optional[str] = None, email: Optional[str] = None) -> None:
        self.name = name
        self.website = website
        self.email = email

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"nom": self.name}
        if self.website is not None:
            wire["site"] = self.website
        if self.email is not None:
            wire["email"] = self.email
        return wire

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Publisher) and self.to_wire() == other.to_wire()

    def __repr__(self) -> str:
        return f"Publisher({self.name!r})"


class Listing:
    """What a store shows of the bot. See the module for an example; every argument is checked when it is built.

    ``slug``: the public name of the bot in its address (3 to 32: a lowercase letter, then lowercase letters,
    digits or single hyphens), unique among all the bots of Technas: the first to take it keeps it.
    ``name``: 2 to 30 characters. ``icon``: the https address of a square image (png, jpg, webp).
    ``tagline`` (10 to 80 characters, one line) and ``description`` (40 to 1500) are ``Texts``: the six languages.
    ``category``: a ``Category``. ``publisher``: a ``Publisher``. ``screenshots``: 8 https images at most.
    ``prices``: 12 ``Price`` at most; none: the bot is free. ``countries``: where the bot is offered; left out:
    every country.
    """

    __slots__ = ("slug", "name", "icon", "screenshots", "tagline", "description", "category", "prices", "countries",
                 "publisher")

    def __init__(self, *, slug: str, name: str, icon: str, tagline: Texts, description: Texts, category: Category,
                 publisher: Publisher, screenshots: Optional[Iterable[str]] = None,
                 prices: Optional[Iterable[Price]] = None, countries: Optional[Iterable[Any]] = None) -> None:
        if not isinstance(tagline, Texts):
            raise ListingError("accroche", "tagline is a Texts: tagline=Texts(fr=…, en=…, pt=…, es=…, de=…, it=…).")
        if not isinstance(description, Texts):
            raise ListingError("description", "description is a Texts: description=Texts(fr=…, en=…, pt=…, es=…, "
                                              "de=…, it=…).")
        if not isinstance(publisher, Publisher):
            raise ListingError("editeur", "publisher is a Publisher: publisher=Publisher(\"My company\").")
        given_prices = _list(prices, "prices", "prix")
        if any(not isinstance(p, Price) for p in given_prices):
            raise ListingError("prix", "prices holds Price(…): prices=[Price(500, \"XOF\", per=PriceUnit.MONTH)].")
        wire: Dict[str, Any] = {"identifiant": slug, "nom": name, "icone": icon,
                                "captures": _list(screenshots, "screenshots", "captures"),
                                "accroche": tagline.to_wire(), "description": description.to_wire(),
                                "categorie": _plain(category), "prix": [p.to_wire() for p in given_prices],
                                "editeur": publisher.to_wire()}
        if countries is not None:
            wire["pays"] = _list(countries, "countries", "pays")
        self._fill(check(wire))

    def _fill(self, clean: Mapping[str, Any]) -> None:
        self.slug: str = clean["identifiant"]
        self.name: str = clean["nom"]
        self.icon: str = clean["icone"]
        self.screenshots: Tuple[str, ...] = tuple(clean["captures"])
        self.tagline = Texts.from_wire(clean["accroche"])
        self.description = Texts.from_wire(clean["description"])
        self.category = Category(clean["categorie"])
        self.prices: Tuple[Price, ...] = tuple(
            Price(p["montant"], p["devise"], per=PriceUnit(p["unite"]), countries=p.get("pays"),
                  label=Texts.from_wire(p["libelle"]) if "libelle" in p else None) for p in clean["prix"])
        self.countries: Optional[Tuple[str, ...]] = tuple(clean["pays"]) if "pays" in clean else None
        editor = clean["editeur"]
        self.publisher = Publisher(editor["nom"], website=editor.get("site"), email=editor.get("email"))

    @property
    def free(self) -> bool:
        """True when the listing has no price."""
        return not self.prices

    @classmethod
    def from_wire(cls, raw: Any) -> "Listing":
        """The listing of a ``technas.json`` (its ``fiche``), or the one Technas gives back. Checked the same way."""
        listing = cls.__new__(cls)
        listing._fill(check(raw))
        return listing

    def to_wire(self) -> Dict[str, Any]:
        """What ``technas deploy`` writes under ``fiche`` in the manifest."""
        wire: Dict[str, Any] = {"identifiant": self.slug, "nom": self.name, "icone": self.icon,
                                "captures": list(self.screenshots), "accroche": self.tagline.to_wire(),
                                "description": self.description.to_wire(), "categorie": self.category.value,
                                "prix": [p.to_wire() for p in self.prices]}
        if self.countries is not None:
            wire["pays"] = list(self.countries)
        wire["editeur"] = self.publisher.to_wire()
        return wire

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Listing) and self.to_wire() == other.to_wire()

    def __repr__(self) -> str:
        return f"Listing(slug={self.slug!r}, name={self.name!r}, category=Category.{self.category.name})"


#: The same classes, in French.
Fiche = Listing
Textes = Texts
Prix = Price
Unite = PriceUnit
Categorie = Category
Editeur = Publisher
