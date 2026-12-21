"""The listing of a hosted bot (``technas.listing``): what a store shows of it.

Built as objects (``Listing``, ``Texts``, ``Price``, ``Publisher``), checked when built with the rules of
Technas, sent by ``technas deploy`` under ``fiche``, written without deploying by ``t.functions.listing``, and
shown by ``technas list`` with the link and the QR code of the bot. The rules are held equal to the server and
to the Node SDK by ``tests/listing_cases.json``, the same file in the three repositories. No test reaches a real
network."""
from __future__ import annotations

import copy
import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any, List

import httpx
import pytest

from technas import listing as rules
from technas.bot import Bot, Reply
from technas.cli import main
from technas.functions import (Function, Functions, FunctionsError, ListingState, ListingStatus, ListingSummary, pack,
                               qr_text)
from technas.limits import Country
from technas.listing import (Categorie, Category, Editeur, Fiche, Listing, ListingError, Price, PriceUnit, Prix, Publisher,
                             Textes, Texts, Unite)

CASES_FILE = Path(__file__).resolve().parent / "listing_cases.json"
CASES = json.loads(CASES_FILE.read_text(encoding="utf-8"))
GOOD = CASES["bonne"]
#: The same file in technas-bot (the server), here and in technas-node. Changing a rule changes the three, and this.
CONTRACT_SHA256 = "c8304b3c9b77087b607e6b84e201645a45561eaae5a74dec7dd0c29be7f5cf41"
SECRET = "tps_test_pk_x.whsec_y"
LINK = "https://wa.me/22872096926?text=Ouvrir%20Exemple"
QR = ["0000", "0110", "0101", "0000"]


def _play(moves: List[dict]) -> dict:
    raw = copy.deepcopy(GOOD)
    for move in moves:
        path = move.get("poser") or move["retirer"]
        target = raw
        for key in path[:-1]:
            target = target[key]
        if "poser" in move:
            target[path[-1]] = move["valeur"]
        else:
            target.pop(path[-1])
    return raw


def _listing(**changes: Any) -> Listing:
    given = dict(slug="exemple-bot", name="Exemple", icon=GOOD["icone"], screenshots=GOOD["captures"],
                 tagline=Texts(**GOOD["accroche"]), description=Texts(**GOOD["description"]),
                 category=Category.EDUCATION,
                 prices=[Price(500, "XOF", per=PriceUnit.MONTH, countries=[Country.TG, Country.BJ], label=Texts.same("Pack")),
                         Price(1.99, "EUR")],
                 countries=[Country.TG, Country.BJ, Country.FR],
                 publisher=Publisher("Technas OÜ", website="https://technas.fr", email="hello@technas.fr"))
    given.update(changes)
    return Listing(**given)


# ── The contract shared with the server and the Node SDK ─────────────────────────────────────

def test_the_contract_file_is_the_one_of_the_server_and_of_node():
    assert hashlib.sha256(CASES_FILE.read_bytes()).hexdigest() == CONTRACT_SHA256


def test_the_constants_are_the_ones_of_the_contract():
    c = CASES["constantes"]
    assert c["langues"] == list(rules.LANGUAGES) and c["categories"] == list(rules.CATEGORIES)
    assert c["unites"] == list(rules.UNITS) and c["reserves"] == sorted(rules.RESERVED)
    assert c["limites"] == {"nom": [rules.NAME_MIN, rules.NAME_MAX], "accroche": [rules.TAGLINE_MIN, rules.TAGLINE_MAX],
                            "description": [rules.DESCRIPTION_MIN, rules.DESCRIPTION_MAX], "libelle": [1, rules.LABEL_MAX],
                            "captures": rules.MAX_SCREENSHOTS, "prix": rules.MAX_PRICES, "pays": rules.MAX_COUNTRIES,
                            "adresse": rules.MAX_URL, "montant": rules.MAX_AMOUNT,
                            "editeur_nom": [rules.PUBLISHER_NAME_MIN, rules.PUBLISHER_NAME_MAX]}


@pytest.mark.parametrize("case", CASES["valides"], ids=lambda c: c["nom"])
def test_every_valid_case_is_accepted_and_kept_as_the_server_keeps_it(case):
    wire = Listing.from_wire(_play(case["gestes"])).to_wire()
    for key, expected in (case.get("propre") or {}).items():
        assert wire.get(key) == expected, key
    assert Listing.from_wire(wire).to_wire() == wire


@pytest.mark.parametrize("case", CASES["refus"], ids=lambda c: c["nom"])
def test_every_refused_case_is_refused_on_its_field(case):
    with pytest.raises(ListingError) as caught:
        Listing.from_wire(_play(case["gestes"]))
    assert caught.value.field == case["champ"]


# ── Objects, never raw JSON ──────────────────────────────────────────────────────────────────

def test_a_listing_built_from_objects_is_the_one_of_the_contract():
    listing = _listing()
    assert listing.to_wire() == GOOD and listing == Listing.from_wire(GOOD)
    assert listing.category is Category.EDUCATION and listing.prices[0].per is PriceUnit.MONTH
    assert listing.prices[0].countries == ("TG", "BJ") and listing.countries == ("TG", "BJ", "FR")
    assert listing.tagline["de"] == GOOD["accroche"]["de"] and listing.publisher.email == "hello@technas.fr"
    assert not listing.free and _listing(prices=None).free and _listing(countries=None).countries is None
    assert "exemple-bot" in repr(listing)


def test_the_french_names_are_the_same_classes():
    assert (Fiche, Textes, Prix, Unite, Categorie, Editeur) == (Listing, Texts, Price, PriceUnit, Category, Publisher)
    assert Bot.fiche is Bot.listing


@pytest.mark.parametrize("changes, field, words", [
    (dict(slug="Exemple"), "identifiant", "slug='Exemple'"),
    (dict(slug="technas"), "identifiant", "reserved"),
    (dict(name="X"), "nom", "2 to 30"),
    (dict(icon="http://media.technas.fr/i.png"), "icone", "https"),
    (dict(screenshots="https://media.technas.fr/1.png"), "captures", "list"),
    (dict(tagline="Your level"), "accroche", "Texts(fr="),
    (dict(description={"fr": "x"}), "description", "Texts(fr="),
    (dict(category="jeux"), "categorie", "Category.EDUCATION"),
    (dict(prices=[{"montant": 5}]), "prix", "Price("),
    (dict(countries=["tg"]), "pays", "Country.TG"),
    (dict(publisher="Technas"), "editeur", "Publisher("),
    (dict(publisher=Publisher("T")), "editeur.nom", "2 to 60"),
    (dict(publisher=Publisher("Technas", website="technas.fr")), "editeur.site", "https://example.com"),
    (dict(publisher=Publisher("Technas", email="hello")), "editeur.email", "hello@example.com"),
])
def test_a_mistake_raises_when_the_object_is_built_and_says_what_to_write(changes, field, words):
    with pytest.raises(ListingError) as caught:
        _listing(**changes)
    assert caught.value.field == field and words in str(caught.value)


@pytest.mark.parametrize("build", [
    lambda: Price(0, "XOF"), lambda: Price(5, "xof"), lambda: Price(1.999, "EUR"), lambda: Price("5", "EUR"),
    lambda: Price(5, "EUR", per="trimestre"), lambda: Price(5, "EUR", countries=["Togo"]),
    lambda: Price(5, "EUR", countries="TG"), lambda: Price(5, "EUR", label=Texts.same("x" * 61)),
])
def test_a_price_is_checked_when_it_is_built(build):
    with pytest.raises(ListingError) as caught:
        build()
    assert caught.value.field == "prix"


def test_texts_holds_the_six_languages_and_nothing_else():
    assert Texts.same("Pack").to_wire() == {language: "Pack" for language in rules.LANGUAGES}
    with pytest.raises(TypeError):
        Texts(fr="a", en="b")                       # a language is missing
    with pytest.raises(TypeError):
        Texts(**{**GOOD["accroche"], "nl": "x"})     # a language of too many
    with pytest.raises(KeyError):
        Texts.same("x")["nl"]


def test_a_status_is_never_declared():
    with pytest.raises(TypeError):
        _listing(status="public")
    with pytest.raises(ListingError) as caught:
        Listing.from_wire({**GOOD, "statut": "public"})
    assert caught.value.field == "statut" and "never declared" in str(caught.value)


# ── The bot declares it, technas deploy sends it ─────────────────────────────────────────────

def _bot() -> Bot:
    bot = Bot("anglais")
    bot.on_message(lambda message, ctx: Reply.text("ok"))
    return bot


def test_the_manifest_carries_the_listing_under_fiche_and_nothing_without_one():
    assert "fiche" not in _bot().manifest()
    bot = _bot()
    assert bot.listing(_listing()) == _listing()
    assert bot.manifest()["fiche"] == GOOD
    with pytest.raises(ListingError, match="once per bot"):
        bot.listing(_listing())
    with pytest.raises(ListingError, match="takes a Listing"):
        _bot().listing(GOOD)                         # never raw JSON


def test_listing_py_travels_only_when_the_bot_imports_it(tmp_path):
    def archive(code: str) -> List[str]:
        (tmp_path / "bot.py").write_text(code)
        return zipfile.ZipFile(io.BytesIO(pack(tmp_path, cache=False))).namelist()

    assert "technas/listing.py" not in archive("from technas.bot import Bot\nbot = Bot('essai')\n")
    assert "technas/listing.py" in archive("from technas.bot import Bot\nfrom technas.listing import Listing\n"
                                           "bot = Bot('essai')\n")


def test_technas_check_does_not_warn_about_the_import_of_the_listing(tmp_path):
    from technas.functions import check

    (tmp_path / "bot.py").write_text(
        "from technas.bot import Bot, Reply\nfrom technas.listing import Category, Listing, Publisher, Texts\n"
        "bot = Bot('essai', fallback='Un instant.')\n"
        "bot.listing(Listing(slug='essai-bot', name='Essai', icon='https://example.com/i.png',\n"
        "    tagline=Texts.same('Une accroche assez longue'), description=Texts.same('x' * 50),\n"
        "    category=Category.OTHER, publisher=Publisher('Essai')))\n"
        "@bot.on_message\ndef answer(message, ctx):\n    return Reply.text('ok')\nhandle = bot.handle\n")
    (tmp_path / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}')
    checked = check(tmp_path, cache=False)
    assert checked.manifest["fiche"]["identifiant"] == "essai-bot"
    assert [w for w in checked.warnings if "technas.listing" in w] == []


def test_listing_py_needs_the_standard_library_only():
    import ast

    tree = ast.parse((Path(rules.__file__)).read_text(encoding="utf-8"))
    imported = {(node.module if isinstance(node, ast.ImportFrom) else alias.name).split(".")[0]
                for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names}
    assert imported <= {"__future__", "re", "enum", "typing"}


# ── Written without deploying: t.functions.listing ───────────────────────────────────────────

STATE = {"listing": GOOD, "status": "draft", "source": "sdk", "updated_at": 1766300000, "link": LINK, "qr": QR,
         "page": None, "languages": list(rules.LANGUAGES), "categories": [], "units": []}


def _functions(seen: List[httpx.Request], status: int = 200, payload: Any = None) -> Functions:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json=payload)
        return httpx.Response(200, json={"removed": True} if request.method == "DELETE" else STATE)
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer)))


def test_the_client_reads_writes_and_removes_by_the_public_route():
    seen: List[httpx.Request] = []
    functions = _functions(seen)
    state = functions.listing.get("anglais")
    assert isinstance(state, ListingState) and state.listing == _listing() and state.status is ListingStatus.DRAFT
    assert (state.source, state.updated_at, state.link, state.qr, state.page) == ("sdk", 1766300000, LINK, QR, None)
    assert functions.listing.put("anglais", _listing()).listing.slug == "exemple-bot"
    assert functions.listing.remove("anglais") is True
    assert [(r.method, r.url.path) for r in seen] == [("GET", "/v1/functions/anglais/listing"),
                                                      ("PUT", "/v1/functions/anglais/listing"),
                                                      ("DELETE", "/v1/functions/anglais/listing")]
    assert json.loads(seen[1].content) == {"listing": GOOD}       # the listing, and no status


def test_the_client_takes_a_listing_never_raw_json_and_says_what_technas_refuses():
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError, match="listing is a Listing"):
        _functions(seen).listing.put("anglais", GOOD)
    assert seen == []
    refused = _functions(seen, 422, {"code": "invalid_function", "message": "The function has defects",
                                     "defects": ["fiche.identifiant : « exemple-bot » est déjà pris par un autre bot"]})
    with pytest.raises(FunctionsError) as caught:
        refused.listing.put("anglais", _listing())
    assert caught.value.code == "invalid_function" and "déjà pris" in str(caught.value.defects)


def test_a_bot_without_a_listing_reads_none():
    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"listing": None, "status": None, "link": None, "qr": []}))))
    state = functions.listing.get("anglais")
    assert state.listing is None and state.status is None and state.qr == []


# ── technas list: the link and the QR code of each bot ───────────────────────────────────────

FUNCTION = {"name": "anglais", "runtime": "python", "version": 3, "events": ["whatsapp.message"], "tools": [],
            "listing": {"slug": "exemple-bot", "name": "Exemple", "status": "preview", "link": LINK, "qr": QR,
                        "page": "https://bot.technas.fr/b/exemple-bot"}}


def _list(functions_json: Any, argv: Any = ("list",)) -> str:
    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"functions": functions_json}))))
    stdout = io.StringIO()
    assert main(list(argv), functions=functions, stdin=io.StringIO(""), stdout=stdout, stderr=io.StringIO()) == 0
    return stdout.getvalue()


def test_technas_list_shows_the_link_the_page_and_the_qr_code_of_a_bot():
    shown = _list([FUNCTION])
    assert "listing: Exemple (exemple-bot), preview" in shown and f"link:    {LINK}" in shown
    assert "page:    https://bot.technas.fr/b/exemple-bot" in shown
    assert qr_text(QR).split("\n")[0] in shown and len(qr_text(QR).split("\n")) == 2
    parsed = Function.parse(FUNCTION)
    assert isinstance(parsed.listing, ListingSummary) and parsed.listing.status is ListingStatus.PREVIEW


def test_technas_list_says_so_when_a_bot_has_no_link_and_nothing_without_a_listing():
    without_link = {**FUNCTION, "listing": {"slug": "exemple-bot", "name": "Exemple", "status": "draft", "link": None,
                                            "qr": [], "page": None}}
    shown = _list([without_link])
    assert "draft" in shown and "none yet" in shown and "page:" not in shown and "\u2588" not in shown
    bare = _list([{k: v for k, v in FUNCTION.items() if k != "listing"}])
    assert "listing" not in bare and "link" not in bare and Function.parse({"name": "x"}).listing is None


def test_technas_list_json_carries_the_listing():
    data = json.loads(_list([FUNCTION], ("list", "--json")))
    assert data[0]["listing"]["slug"] == "exemple-bot" and data[0]["listing"]["link"] == LINK
    assert data[0]["listing"]["qr"] == QR


def test_the_qr_code_is_drawn_two_rows_per_line_dark_on_light():
    assert qr_text([]) == ""
    assert qr_text(["10", "01"]) == "\u2584\u2580"                       # without colours: blocks are the light squares
    assert qr_text(["10", "01"], color=True) == "\x1b[30;47m\u2580\u2584\x1b[0m"
    assert len(qr_text(["1", "0", "1"]).split("\n")) == 2                 # an odd number of rows gets a light one
