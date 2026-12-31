"""0.12.0: a tool and a route give back typed objects. ``ToolResult(content)`` and ``Json(value)`` unfold a dataclass
through ONE converter (``technas.bot._unfold``); what cannot be written as JSON is refused when the object is built;
a dict, a list and a str give the very answer they gave before."""

import json
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Dict, List, Optional, Tuple

import pytest

import technas
from technas import bot as bot_module, web as web_module
from technas.bot import Bot, Context, Link, ToolError, ToolResult
from technas.pay import Currency, Money
from technas.web import App, Json, Request, Status, WebError


class State(Enum):
    SHIPPED = "expédiée"


class Rank(Enum):
    FIRST = 1


@dataclass(frozen=True)
class Line:
    name: str
    quantity: int
    price: Money


@dataclass
class Order:
    number: str
    state: State
    placed: datetime
    due: date
    weight: Decimal
    total: Money
    lines: List[Line]
    tags: Tuple[str, ...] = ()
    extra: Dict[str, Optional[Rank]] = field(default_factory=dict)


ORDER = Order("42", State.SHIPPED, datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc), date(2026, 12, 20), Decimal("2.5"),
              Money(15000, Currency.XOF), [Line("Sac", 1, Money(12.5, Currency.EUR)), Line("Robe", 2, Money.cfa(1500))],
              tags=("neuf", "fragile"), extra={"rank": Rank.FIRST, "none": None})
PLAIN = {
    "number": "42", "state": "expédiée", "placed": "2026-12-14T12:00:00+00:00", "due": "2026-12-20", "weight": 2.5,
    "total": {"amount": 15000, "currency": "XOF"},
    "lines": [{"name": "Sac", "quantity": 1, "price": {"amount": 12.5, "currency": "EUR"}},
              {"name": "Robe", "quantity": 2, "price": {"amount": 1500, "currency": None}}],
    "tags": ["neuf", "fragile"], "extra": {"rank": 1, "none": None},
}


def test_a_dataclass_is_unfolded_the_same_way_in_a_tool_result_and_in_a_json():
    result, answer = ToolResult(ORDER), Json(ORDER, status=Status.CREATED)
    assert result.content == PLAIN and result.to_wire() == {"contenu": PLAIN}
    assert answer.value == PLAIN and answer.to_wire() == {"status": 201, "json": PLAIN}
    assert json.loads(json.dumps(result.to_wire())) == {"contenu": PLAIN}          # plain JSON: nothing left to convert
    # The same answer as the dict written by hand, links included.
    link = Link("Suivre", button="Ouvrir", url="https://example.com/c/42")
    assert ToolResult(ORDER, links=[link]) == ToolResult(PLAIN, links=[link]) == ToolResult(ORDER).link(
        "Suivre", button="Ouvrir", url="https://example.com/c/42")
    assert Json(ORDER) == Json(PLAIN)


def test_one_converter_for_both():
    assert web_module._as_json is bot_module._as_json
    for value in (ORDER, [ORDER, ORDER], {"order": ORDER}, Money(5000, Currency.XOF), [date(2026, 1, 2)]):
        assert ToolResult(value).content == Json(value).value == bot_module._unfold(value, "x", ToolError)


@pytest.mark.parametrize("value, plain", [
    (Decimal("5000"), 5000), (Decimal("12.50"), 12.5), (Decimal("-0.125"), -0.125), (Decimal("1E+3"), 1000),
    (State.SHIPPED, "expédiée"), (Rank.FIRST, 1), (Currency.XOF, "XOF"),
    (datetime(2026, 12, 14, 9, 30), "2026-12-14T09:30:00"), (date(2026, 12, 14), "2026-12-14"),
    (Money(5000, Currency.XOF), {"amount": 5000, "currency": "XOF"}),
    (Money(12.5, Currency.EUR), {"amount": 12.5, "currency": "EUR"}),
    (Money.cfa(5000), {"amount": 5000, "currency": None}),
    ((1, "a"), [1, "a"]), (True, True), (None, None), (1.5, 1.5), ("é", "é"),
])
def test_each_type_has_one_wire_form(value, plain):
    assert json.loads(json.dumps(ToolResult({"v": value}).to_wire())) == {"contenu": {"v": plain}}
    assert Json({"v": value}).value == {"v": plain}
    assert ToolResult([value, {"in": ORDER.lines[0]}]).to_wire()["contenu"][0] == plain
    assert type(Json(value).value) is type(plain) or isinstance(value, (str, Enum))


def test_a_tool_returns_the_dataclass_directly():
    bot = Bot("essai_bot")

    @bot.tool
    def commande(numero: str, ctx: Context) -> Order:
        """La commande, par son numéro, telle que la boutique la connaît."""
        return ORDER

    @bot.tool
    def lignes(numero: str) -> List[Line]:
        """Les lignes de la commande, par son numéro, dans l'ordre."""
        return ORDER.lines

    assert bot.test_tool("commande", numero="42").content == PLAIN
    assert bot.test_tool("lignes", numero="42").to_wire() == {"contenu": PLAIN["lines"]}
    event = {"type": "connector.tool", "outil": "commande", "arguments": {"numero": "42"}, "from": "22890000000"}
    assert bot.handle(event, None)["contenu"] == PLAIN


def test_a_route_returns_the_dataclass():
    app = App("essai_api")

    @app.get("/api/commande")
    def order(request: Request, ctx: Context) -> Json:
        return Json(ORDER)

    @app.get("/api/lignes")
    def lines(request: Request, ctx: Context) -> List[Line]:
        return ORDER.lines

    assert app.test_get("/api/commande").json == PLAIN and app.test_get("/api/lignes").json == PLAIN["lines"]


# ── The old forms: the very same answer as 0.11.0 ─────────────────────────────────────────────

#: Written by 0.11.0 for these values, byte for byte (json.dumps(…, ensure_ascii=False, sort_keys=True)).
OLD_TOOL_RESULTS = [
    ({"numero": "42", "etat": "expédiée"}, '{"contenu": {"etat": "expédiée", "numero": "42"}}'),
    ("Commande expédiée.", '{"contenu": "Commande expédiée."}'),
    ([{"a": 1}, "b", 2, 2.5, True, None], '{"contenu": [{"a": 1}, "b", 2, 2.5, true, null]}'),
    ({"n": {"deep": [1, [2, {"x": None}]]}, "t": (1, 2)}, '{"contenu": {"n": {"deep": [1, [2, {"x": null}]]}, "t": [1, 2]}}'),
    ({1: "a", 2.5: "b"}, '{"contenu": {"1": "a", "2.5": "b"}}'),
    ({"devise": Currency.XOF}, '{"contenu": {"devise": "XOF"}}'),
    ({}, '{"contenu": {}}'), ([], '{"contenu": []}'), ("", '{"contenu": ""}'),
]
OLD_JSONS = [
    ({"price": 15000}, 200, '{"json": {"price": 15000}, "status": 200}'),
    ([{"code": "vidange", "name": "Vidange", "price": 15000}], 200,
     '{"json": [{"code": "vidange", "name": "Vidange", "price": 15000}], "status": 200}'),
    ("texte", 201, '{"json": "texte", "status": 201}'), (None, 200, '{"json": null, "status": 200}'),
    (12, 200, '{"json": 12, "status": 200}'), (2.5, 200, '{"json": 2.5, "status": 200}'), (True, 200, '{"json": true, "status": 200}'),
    ({"day": date(2026, 12, 20), "at": datetime(2026, 12, 20, 9, 0), "state": State.SHIPPED, "t": (1, 2)}, 200,
     '{"json": {"at": "2026-12-20T09:00:00", "day": "2026-12-20", "state": "expédiée", "t": [1, 2]}, "status": 200}'),
    (Line("Sac", 1, None), 200, '{"json": {"name": "Sac", "price": null, "quantity": 1}, "status": 200}'),
]


def _written(wire) -> str:
    return json.dumps(wire, ensure_ascii=False, sort_keys=True)


@pytest.mark.parametrize("content, wire", OLD_TOOL_RESULTS)
def test_an_old_tool_result_gives_exactly_the_same_answer(content, wire):
    result = ToolResult(content)
    assert result.content is content                 # kept as it is, untouched
    assert _written(result.to_wire()) == wire and _written(ToolResult.of(content).to_wire()) == wire


def test_an_old_tool_result_with_links_gives_exactly_the_same_answer():
    result = ToolResult({"etat": "expédiée"}, links=[Link("Suivre", button="Ouvrir", url="https://example.com/c/42")])
    assert _written(result.to_wire()) == ('{"contenu": {"etat": "expédiée"}, "liens": [{"bouton": "Ouvrir", "texte": "Suivre", '
                                          '"url": "https://example.com/c/42"}]}')


@pytest.mark.parametrize("value, status, wire", OLD_JSONS)
def test_an_old_json_gives_exactly_the_same_answer(value, status, wire):
    assert _written(Json(value, status).to_wire()) == wire


def test_an_old_error_json_gives_exactly_the_same_answer():
    assert _written(Json.error(Status.NOT_FOUND, "unknown service", fields=["code"]).to_wire()) == (
        '{"json": {"error": "not_found", "fields": ["code"], "message": "unknown service"}, "status": 404}')


# ── What cannot be converted is refused when the object is built ──────────────────────────────

class Loose:
    def __init__(self) -> None:
        self.number = "42"


@dataclass
class Holder:
    inside: object


def _itself() -> dict:
    value: dict = {"date": date(2026, 1, 1)}
    value["me"] = value
    return value


CANNOT = "cannot carry the type {}: return a dataclass, a dict, a list, a text, a number, True, False or None."


@pytest.mark.parametrize("value, said", [
    (Loose(), CANNOT.format("Loose")), (Holder(Loose()), CANNOT.format("Loose")), ([Holder({1, 2})], CANNOT.format("set")),
    ({"v": b"octets"}, CANNOT.format("bytes")), (Order, CANNOT.format("type")),
    (Holder(float("nan")), "carries nan, which JSON cannot write: send a number, or None."),
    (Holder(Decimal("Infinity")), "carries Decimal('Infinity'), which JSON cannot write: send a number, or None."),
    (Holder({1: "a"}), ": the keys of a JSON object are texts (got a int: 1). Write str(key)."),
    (_itself(), "holds a value that holds itself, or is nested too deep to be written as JSON: return a smaller value."),
])
def test_what_cannot_be_written_is_refused_when_built_with_the_same_sentence(value, said):
    with pytest.raises(ToolError) as tool:
        ToolResult(value)
    with pytest.raises(WebError) as web:
        Json(value)
    assert str(tool.value) == "ToolResult(…)" + (" " if said[0] != ":" else "") + said
    assert str(web.value) == "Json(…)" + (" " if said[0] != ":" else "") + said


@pytest.mark.parametrize("value, hint", [
    (None, 'return a dict, e.g. {"found": False}.'), (12, 'wrap it, e.g. {"value": …} (got int).'),
    (True, 'wrap it, e.g. {"value": …} (got bool).'), (State.SHIPPED, 'wrap it, e.g. {"value": …} (got State).'),
    (date(2026, 1, 1), 'wrap it, e.g. {"value": …} (got date).'), (Decimal("1"), 'wrap it, e.g. {"value": …} (got Decimal).'),
    ((1, 2), 'wrap it, e.g. {"value": …} (got tuple).'),
])
def test_a_tool_result_is_still_an_object_a_list_or_a_text_at_the_top(value, hint):
    with pytest.raises(ToolError) as caught:
        ToolResult(value)
    assert str(caught.value) == "A tool returns a dataclass, a dict, a list or a str for the AI to read: " + hint


def test_a_tool_that_returns_what_cannot_be_written_fails_in_the_test_not_at_the_sending():
    bot = Bot("essai_bot")

    @bot.tool
    def commande(numero: str) -> Loose:
        """La commande, par son numéro, telle que la boutique la connaît."""
        return Loose()

    with pytest.raises(ToolError) as caught:
        bot.test_tool("commande", numero="42")
    assert "cannot carry the type Loose" in str(caught.value)


def test_the_light_module_converts_without_the_payment_module(monkeypatch):
    # In a hosted function without sdk=True there is no technas.pay: nothing is imported to convert.
    import sys
    monkeypatch.delitem(sys.modules, "technas.pay")
    assert ToolResult(Line("Sac", 1, None)).content == {"name": "Sac", "quantity": 1, "price": None}
    assert "technas.pay" not in sys.modules
    with pytest.raises(ToolError):
        ToolResult(Holder(Money(5000, Currency.XOF)))      # a Money of a module that is no longer the loaded one


# ── The models and the docs ───────────────────────────────────────────────────────────────────

def test_the_models_show_the_object_form(tmp_path):
    from technas import _templates
    assert "def frais_livraison(ville: str, express: Optional[bool] = None, colis: int = 1) -> Fees:" in _templates.PYTHON_MORE
    assert "class Fees:" in _templates.PYTHON_SHOP and "return Fees(ville=city" in _templates.PYTHON_SHOP
    assert "class Booked:" in _templates.PYTHON_WEB
    assert "return Json(Booked(number=request.id, service=booking.service, day=booking.day), status=Status.CREATED)" in _templates.PYTHON_WEB


@pytest.mark.parametrize("name, said", [
    ("README.md", ("Objects instead of dicts", "What travels stays JSON", "nothing you can measure")),
    ("README.fr.md", ("Des objets plutôt que des dictionnaires", "Ce qui voyage reste du JSON", "rien de mesurable")),
    ("AGENTS.md", ("Des objets plutôt que des dictionnaires", "Ce qui voyage reste du JSON", "rien de mesurable")),
    ("llms.txt", ("prennent une dataclass", "ce qui voyage reste du JSON", "sans coût mesurable")),
])
def test_the_docs_say_the_wire_stays_json_and_write_no_figure(name, said):
    from pathlib import Path
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for words in said:
        assert words in text, f"{name}: {words} is missing"
    assert "microsecond" not in text and "µs" not in text
    assert f"@v{technas.__version__}" in text and technas.__version__ == "0.101.0"


def test_the_guide_says_objects():
    from technas import _guide
    said = _guide.WRITING["objects"]
    for words in ("a dataclass of yours", "ToolResult(order)", "Json(booking)", "a Decimal (a number)", "What travels stays JSON"):
        assert words in said
    assert "microsecond" not in said and "—" not in said
