"""0.93.0: the canvas of a video call (``technas.canvas``). The bot describes the screen in typed objects, Technas
draws it. What each object writes on the wire is fixed by ``canvas_cases.json``, the same file in technas-node: the
two SDKs cannot drift apart. No test here places a call, draws an image or reaches a network."""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import re
import textwrap
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import pytest

import technas
from technas import _guide, _tui
from technas import canvas as module
from technas.bot import MAX_SHOW_SECONDS, Bot, Channel, ReplyError, Say, Show
from technas.canvas import (Align, Bar, Box, Canvas, Circle, Clock, ClockFormat, ExamLabels, ExamPanel, ExamQuestion,
                            ExamStyle, Fit, Image, Shown, Text, Weight)
from technas.functions import pack
from tests.test_cli_calls import _run

ROOT = Path(__file__).resolve().parent.parent
RAW = Path(__file__).with_name("canvas_cases.json").read_bytes()
TABLE: Dict[str, Any] = json.loads(RAW)
#: The same value is written in technas-node (test/canvas.test.mjs): change the file there too, then both values.
CONTRACT_SHA256 = "80bd7fcf12583005f70326ed92ec97f1b3cb98fde9e07c02dd1071e4648b4e66"
URL = "https://example.com/quiz/question-3.png"


def build(node: Any) -> Any:
    """What a case describes in neutral words, built with this SDK."""
    if isinstance(node, list):
        made: List[Any] = []
        for one in node:
            made.extend(build(one)) if isinstance(one, dict) and "repeat" in one else made.append(build(one))
        return made
    if not isinstance(node, dict):
        return node
    if "constant" in node:
        kind, name = node["constant"].split(".")
        return getattr(getattr(module, kind), name)
    if "raw" in node:
        return node["raw"]
    if "repeat" in node:
        return [build(node["of"]) for _ in range(node["repeat"])]
    if "times" in node:
        return node["text"] * node["times"]
    target: Any = module
    for part in node["object"].split("."):
        target = getattr(target, part)
    return target(**{name: build(value) for name, value in node["args"].items()})


def compact(wire: Any) -> str:
    return json.dumps(wire, ensure_ascii=False, separators=(",", ":"))


def _ids(cases: List[Dict[str, Any]]) -> List[str]:
    return [case["name"] for case in cases]


def _question(**more: Any) -> ExamQuestion:
    fields: Dict[str, Any] = {"number": 3, "total": 10, "text": "Quelle est la capitale du Togo ?",
                              "choices": ["Lomé", "Accra", "Cotonou"], **more}
    return ExamQuestion(**fields)


def _bot() -> Bot:
    bot = Bot("examen", channels=[Channel.TECHNAS_CHAT])
    bot.call_show()
    return bot


# ── The shared cases: the same wire as technas-node ───────────────────────────────────────

def test_the_cases_are_those_of_technas_node() -> None:
    assert hashlib.sha256(RAW).hexdigest() == CONTRACT_SHA256, \
        "canvas_cases.json changed: copy it to technas-node/test and write the new hash in both tests."


def test_the_bounds_are_those_of_the_cases_and_all_of_them() -> None:
    assert {name: getattr(module, name) for name in TABLE["limits"]} == TABLE["limits"]
    named = {name for name in module.__all__ if name.isupper()}
    assert named == set(TABLE["limits"])


@pytest.mark.parametrize("case", TABLE["cases"], ids=_ids(TABLE["cases"]))
def test_what_an_object_writes_on_the_wire(case: Dict[str, Any]) -> None:
    made = build(case["build"])
    wire = made.canvas().to_wire() if hasattr(made, "canvas") else made.to_wire()
    assert compact(wire) == compact(case["wire"])
    if hasattr(made, "canvas"):
        assert len(compact(wire).encode("utf-8")) <= module.MAX_CANVAS_BYTES


@pytest.mark.parametrize("case", TABLE["shows"], ids=_ids(TABLE["shows"]))
def test_what_say_show_writes_on_the_wire(case: Dict[str, Any]) -> None:
    say = Say("Regardez.").show(build(case["show"]), seconds=case.get("seconds"))
    assert compact(say.to_wire()["montrer"]) == compact(case["wire"])
    alone = Say.show(build(case["show"]), seconds=case.get("seconds"))
    assert alone.silent and compact(alone.to_wire()["montrer"]) == compact(case["wire"])


@pytest.mark.parametrize("case", TABLE["refused"], ids=_ids(TABLE["refused"]))
def test_what_is_refused_with_what_to_write(case: Dict[str, Any]) -> None:
    with pytest.raises(ReplyError) as refused:
        build(case["build"])
    for words in case["says"]:
        assert words in str(refused.value), str(refused.value)
    assert "—" not in str(refused.value)


@pytest.mark.parametrize("case", TABLE["shows_refused"], ids=_ids(TABLE["shows_refused"]))
def test_what_say_show_refuses(case: Dict[str, Any]) -> None:
    with pytest.raises(ReplyError) as refused:
        Say("Regardez.").show(build(case["show"]), seconds=case.get("seconds"))
    for words in case["says"]:
        assert words in str(refused.value), str(refused.value)


def test_the_wire_holds_only_the_fields_of_the_contract() -> None:
    always = {"texte": ["type", "texte", "x", "y", "taille", "couleur", "poids", "ancre", "lignes"],
              "boite": ["type", "x", "y", "largeur", "hauteur", "couleur", "rayon"],
              "cercle": ["type", "x", "y", "rayon", "couleur"],
              "image": ["type", "url", "x", "y", "largeur", "hauteur", "ajustement", "rayon"],
              "horloge": ["type", "sens", "secondes", "x", "y", "taille", "couleur", "poids", "ancre", "forme"],
              "barre": ["type", "sens", "secondes", "ecoule", "x", "y", "largeur", "hauteur", "couleur", "fond", "rayon"]}
    sometimes = {"texte": {"largeur", "taille_min"}, "horloge": {"alerte"}, "barre": {"alerte"}}
    seen = set()
    for case in TABLE["cases"]:
        wire = case["wire"]
        if "elements" in wire:
            assert list(wire) == ["largeur", "hauteur", "fond", "elements"]
        for item in wire.get("elements", [wire]):
            kind = item["type"]
            seen.add(kind)
            assert [key for key in item if key not in sometimes.get(kind, ())] == always[kind], item
            if "alerte" in item:
                assert list(item["alerte"]) == ["sous", "couleur"]
            for key, value in item.items():
                if key in ("couleur", "fond"):
                    assert value == value.upper() and len(value) == 7
    assert seen == set(always)


# ── The objects ───────────────────────────────────────────────────────────────────────────

def test_the_defaults_are_those_of_the_contract() -> None:
    text = Text("Lomé", x=1, y=2)
    assert (text.size, text.color, text.weight, text.align, text.width, text.max_lines, text.min_size) == \
        (32, "#FFFFFF", Weight.SEMIBOLD, Align.LEFT, None, 1, None)
    one = Text("a", x=1, y=1)
    canvas = Canvas(items=[one])
    assert (canvas.width, canvas.height, canvas.background, canvas.items) == (720, 720, "#000000", (one,))
    for empty in (lambda: Canvas(), lambda: Canvas(720, 720), lambda: Canvas(items=[])):
        with pytest.raises(ReplyError, match="at least one object"):
            empty()
    assert Circle(x=1, y=1, radius=module.MIN_CIRCLE_RADIUS, color="#000000").radius == 1 and module.MIN_CANVAS_ITEMS == 1
    with pytest.raises(ReplyError, match="from 1 to 360"):
        Circle(x=1, y=1, radius=0, color="#000000")
    clock = Clock.remaining(20, x=1, y=2)
    assert (clock.size, clock.color, clock.weight, clock.align, clock.format, clock.rising) == \
        (32, "#FFFFFF", Weight.SEMIBOLD, Align.LEFT, ClockFormat.MINUTES, False)
    assert Clock.elapsed(x=1, y=2).seconds == 0 and Clock.elapsed(x=1, y=2).rising
    image = Image(URL, x=0, y=0, width=10, height=10)
    assert (image.fit, image.radius) == (Fit.CONTAIN, 0)
    assert Box(x=0, y=0, width=1, height=1, color="#000000").radius == 0
    bar = Bar.remaining(20, x=0, y=0, width=10, height=10, color="#000000", track="#ffffff")
    assert (bar.radius, bar.spent, bar.filling, bar.track) == (0, 0, False, "#FFFFFF")
    assert Bar.elapsed(20, x=0, y=0, width=10, height=10, color="#000000", track="#ffffff", elapsed=7).spent == 7


def test_the_objects_cannot_be_changed_and_a_color_is_kept_in_capitals() -> None:
    text = Text("Lomé", x=1, y=2, color="#f2b441")
    assert text.color == "#F2B441"
    with pytest.raises(dataclasses.FrozenInstanceError):
        text.x = 3                                                    # type: ignore[misc]
    canvas = Canvas(items=[text])
    assert canvas.items == (text,) and canvas.canvas() is canvas
    assert Text("Lomé", x=1, y=2, color="#F2B441") == text


@pytest.mark.parametrize("value", ["gras", "BOLD", 2, None])
def test_a_constant_is_never_a_free_string(value: Any) -> None:
    with pytest.raises(ReplyError, match="Weight.REGULAR, Weight.SEMIBOLD or Weight.BOLD"):
        Text("Lomé", x=1, y=2, weight=value)


def test_a_position_is_checked_by_the_canvas_that_holds_the_object() -> None:
    far = Text("Lomé", x=700, y=700)                                  # an object does not know its canvas
    assert Canvas(items=[far]).items == (far,)
    with pytest.raises(ReplyError, match="outside the canvas"):
        Canvas(240, 240, items=[far])


def test_the_weight_of_the_description_is_counted_in_bytes_of_compact_json() -> None:
    long = Text("é" * 300, x=1, y=1)
    one = len(compact(long.to_wire()).encode("utf-8")) + 1            # and its comma
    fits = (module.MAX_CANVAS_BYTES - len('{"largeur":720,"hauteur":720,"fond":"#000000","elements":[]}')) // one
    assert len(Canvas(items=[long] * fits).items) == fits
    with pytest.raises(ReplyError, match="16,000 at most"):
        Canvas(items=[long] * (fits + 1))


# ── The templates ─────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("choices", [["Kpalimé", "Sokodé"], ["Kpalimé", "Sokodé", "Aného"], ["Kpalimé", "Sokodé", "Aného", "Dapaong"]])
@pytest.mark.parametrize("labels", [ExamLabels.FRENCH, ExamLabels.ENGLISH])
def test_a_question_to_listen_to_writes_nothing_of_what_is_said(choices: List[str], labels: ExamLabels) -> None:
    question = ExamQuestion(number=3, total=10, text="Quelle ville togolaise produit surtout du café ?", choices=choices,
                            shown=Shown.LISTEN, seconds=20, elapsed=34, labels=labels)
    written = compact(Say("Question 3.").show(question).to_wire()["montrer"])
    for said in ["Quelle", "ville", "togolaise", "produit", "surtout", "café", *choices]:
        assert said not in written, said
    canvas = question.canvas()
    texts = [item.text for item in canvas.items if isinstance(item, Text)]
    assert texts == [labels.numbered(3, 10), labels.since, labels.listen, labels.once,
                     *[str(key) for key in range(1, len(choices) + 1)], labels.answer, labels.remaining]
    assert sum(isinstance(item, Circle) for item in canvas.items) == len(choices)
    assert not any(isinstance(item, (Box, Image)) for item in canvas.items)
    with pytest.raises(ReplyError, match="nothing of what is said"):
        ExamQuestion(number=3, total=10, text="Quelle ville ?", choices=choices, shown=Shown.LISTEN, write_choices=True)


def test_a_question_shown_as_text_writes_the_question_and_each_answer_with_its_key() -> None:
    canvas = _question(seconds=20, elapsed=34).canvas()
    texts = [item.text for item in canvas.items if isinstance(item, Text)]
    assert texts == ["Question 3 sur 10", "Depuis le début", "Quelle est la capitale du Togo ?", "1", "Lomé", "2", "Accra",
                     "3", "Cotonou", "Réponds par une touche", "Il reste"]
    question = next(item for item in canvas.items if isinstance(item, Text) and item.text.startswith("Quelle"))
    assert (question.width, question.max_lines) == (648, 3) and question.min_size is not None
    assert (canvas.width, canvas.height) == (720, 720)


def test_the_times_of_a_question_are_clocks_and_a_bar_that_technas_moves() -> None:
    moving = [item for item in _question(seconds=20, elapsed=34).canvas().items if isinstance(item, (Clock, Bar))]
    since, left, bar = moving
    assert isinstance(since, Clock) and since.rising and since.seconds == 34 and since.format is ClockFormat.MINUTES
    assert isinstance(left, Clock) and not left.rising and left.seconds == 20 and left.format is ClockFormat.SECONDS
    assert isinstance(bar, Bar) and not bar.filling and (bar.seconds, bar.spent) == (20, 0)
    for one in (left, bar):
        assert (one.alert_below, one.alert_color) == (module.EXAM_ALERT_BELOW, ExamStyle().alert) and module.EXAM_ALERT_BELOW == 7
    assert since.alert_below is None
    # seconds=None: neither the clock of the time left nor the bar; elapsed=None: no clock since the start.
    only_since = [item for item in _question(elapsed=34).canvas().items if isinstance(item, (Clock, Bar))]
    assert len(only_since) == 1 and only_since[0].rising
    assert not any(isinstance(item, (Clock, Bar)) for item in _question().canvas().items)
    texts = [item.text for item in _question().canvas().items if isinstance(item, Text)]
    assert "Il reste" not in texts and "Depuis le début" not in texts and "Réponds par une touche" in texts
    only_left = [item for item in _question(seconds=20).canvas().items if isinstance(item, (Clock, Bar))]
    assert [type(item) for item in only_left] == [Clock, Bar]


def test_a_picture_is_needed_where_a_picture_is_shown_and_its_answers_are_written_on_demand() -> None:
    picture = Image("https://example.com/horloge.png", x=110, y=100, width=500, height=340)
    alone = _question(shown=Shown.PICTURE, picture=picture)
    assert alone.picture is picture and picture in alone.canvas().items
    texts = [item.text for item in alone.canvas().items if isinstance(item, Text)]
    assert "Lomé" not in texts and "Quelle est la capitale du Togo ?" not in texts and texts[1:4] == ["1", "2", "3"]
    written = _question(shown=Shown.PICTURE, picture="https://example.com/horloge.png", write_choices=True)
    assert isinstance(written.picture, Image) and written.picture.url == "https://example.com/horloge.png"
    texts = [item.text for item in written.canvas().items if isinstance(item, Text)]
    assert texts[1:7] == ["1", "Lomé", "2", "Accra", "3", "Cotonou"] and "Quelle est la capitale du Togo ?" not in texts
    # Placed for the bot, the picture ends above the first answer.
    first = next(item for item in written.canvas().items if isinstance(item, Box))
    assert written.picture.y + written.picture.height <= first.y
    for wrong in (None, 12, {"url": "https://example.com/a.png"}, Text("a", x=1, y=1)):
        with pytest.raises(ReplyError, match="needs its picture"):
            _question(shown=Shown.PICTURE, picture=wrong)


@pytest.mark.parametrize("count", [0, 1, 5, 9])
def test_a_question_has_two_to_four_answers(count: int) -> None:
    with pytest.raises(ReplyError, match="2 to 4 answers"):
        _question(choices=[f"Réponse {place}" for place in range(count)])


def test_the_labels_french_english_or_ones_own() -> None:
    assert ExamLabels() == ExamLabels.FRENCH and ExamLabels.FRENCH.numbered(3, 10) == "Question 3 sur 10"
    assert ExamLabels.ENGLISH.numbered(3, 10) == "Question 3 of 10"
    mine = ExamLabels(number="{number} / {total}", answer="Tape ta réponse")
    assert mine.numbered(3, 10) == "3 / 10" and mine.since == "Depuis le début"
    for labels in (ExamLabels.FRENCH, ExamLabels.ENGLISH):
        for field in dataclasses.fields(labels):
            assert "—" not in getattr(labels, field.name)
    assert len(dataclasses.fields(ExamLabels)) == 6 and len(dataclasses.fields(ExamStyle)) == 6


def test_no_two_texts_of_a_template_share_a_line_by_a_guessed_width() -> None:
    """A text that may be long has a width; two texts on one line start from opposite edges and cannot meet."""
    built = [build(case["build"]) for case in TABLE["cases"] if case["build"].get("object", "").startswith("Exam")]
    assert len(built) >= 12
    for made in built:
        texts = [item for item in made.canvas().items if isinstance(item, (Text, Clock))]
        for item in texts:
            if isinstance(item, Text) and not item.text.isdigit():
                assert item.width is not None, item
        for one in texts:
            for other in texts:
                if one is other or one.y >= other.y + other.size or other.y >= one.y + one.size:
                    continue
                # The same line: one from the left edge, the other from the right edge, their rooms apart.
                left, right = sorted((one, other), key=lambda item: item.x)
                if isinstance(left, Text) and left.text.isdigit() or isinstance(right, Text) and right.text.isdigit():
                    continue                                # a key in its disc, next to its answer
                assert left.align is Align.LEFT and right.align is Align.RIGHT, (left, right)
                room = left.width if isinstance(left, Text) and left.width else 200
                reach = right.width if isinstance(right, Text) and right.width else 200
                assert left.x + room <= right.x - reach, (left, right)


def test_a_template_is_written_with_the_canvas_and_can_be_copied() -> None:
    drawn = _question(seconds=20).canvas()
    mine = Canvas(drawn.width, drawn.height, background="#101010",
                  items=[*drawn.items, Image("https://example.com/logo.png", x=600, y=80, width=84, height=84)])
    assert len(mine.items) == len(drawn.items) + 1 and mine.background == "#101010"
    assert Say("Question 3.").show(mine).shown.canvas is mine
    panel = ExamPanel("Examen fini", ["8 sur 10", "Durée 03:12"])
    assert [item.text for item in panel.canvas().items] == ["Examen fini", "8 sur 10", "Durée 03:12"]
    assert all(item.align is Align.CENTER and item.width for item in panel.canvas().items)


# ── Say.show ──────────────────────────────────────────────────────────────────────────────

def test_show_keeps_the_canvas_of_what_it_received() -> None:
    canvas = Canvas(items=[Text("Bonjour", x=36, y=30)])
    shown = Say("Regardez.").show(canvas, seconds=20).shown
    assert isinstance(shown, Show) and shown.canvas is canvas and shown.url is None and shown.seconds == 20
    question = _question(seconds=20)
    assert Say("Question 3.").show(question).shown.canvas == question.canvas()
    assert Say("Fini.").show(ExamPanel("Examen fini")).shown.canvas == ExamPanel("Examen fini").canvas()
    image = Say("Regardez.").show(URL).shown
    assert image == Show(URL) and image.canvas is None and image.url == URL


def test_an_image_and_a_canvas_never_travel_together() -> None:
    canvas = Canvas(items=[Text("Bonjour", x=36, y=30)])
    with pytest.raises(ReplyError, match="never both"):
        Show(URL, None, canvas)
    with pytest.raises(ReplyError, match="never both"):
        Show(url=URL, seconds=20, canvas=canvas)
    drawn = Say("Regardez.").show(canvas, seconds=MAX_SHOW_SECONDS).to_wire()["montrer"]
    assert list(drawn) == ["canevas", "secondes"] and "url" not in drawn
    image = Say("Regardez.").show(URL, seconds=20).to_wire()["montrer"]
    assert image == {"url": URL, "secondes": 20} and "canevas" not in image
    for case in TABLE["shows"]:
        if isinstance(case["wire"], dict):
            assert ("url" in case["wire"]) != ("canevas" in case["wire"]), case["name"]
    with pytest.raises(ReplyError, match="a Canvas of technas.canvas"):
        Show(canvas={"largeur": 720})
    with pytest.raises(ReplyError, match="a Canvas of technas.canvas"):
        Show(canvas=_question())                                      # Say.show unfolds a template; a Show holds a Canvas


def test_the_wire_of_an_address_did_not_change_by_one_byte() -> None:
    assert compact(Say("Regardez.").show(URL).to_wire()) == '{"dire":"Regardez.","montrer":{"url":"' + URL + '"}}'
    assert compact(Say.show(URL, seconds=20).to_wire()) == '{"dire":"","silence":true,"montrer":{"url":"' + URL + '","secondes":20}}'
    assert compact(Say("Merci.").show(None).to_wire()) == '{"dire":"Merci.","montrer":false}'
    assert Show(URL, 20) == Show(url=URL, seconds=20) and Show(URL).to_wire() == {"url": URL}


def test_the_tries_return_the_canvas_that_was_shown() -> None:
    bot = _bot()
    bot.on_call_speech(lambda turn: Say("Question 3.").show(_question(seconds=20)) if turn.can_show else "Question 3.")
    bot.on_call_keys(lambda entry: Say.show(ExamPanel("Examen fini", ["8 sur 10"]), seconds=30))
    spoken = bot.test_call_speech("la suite", can_show=True)
    assert spoken.say.shown.canvas == _question(seconds=20).canvas()
    assert spoken.wire["montrer"] == {"canevas": _question(seconds=20).canvas().to_wire()}
    assert "montrer" not in bot.test_call_speech("la suite").wire
    keyed = bot.test_call_keys("1", can_show=True)
    assert keyed.say.silent and keyed.wire == {"dire": "", "silence": True, "montrer": {
        "canevas": ExamPanel("Examen fini", ["8 sur 10"]).canvas().to_wire(), "secondes": 30}}


def test_a_canvas_without_call_show_is_refused_and_says_what_to_write() -> None:
    bot = Bot("examen", channels=[Channel.TECHNAS_CHAT])
    bot.on_call_speech(lambda turn: Say("Question 3.").show(_question()))
    with pytest.raises(ReplyError, match=r"write bot.call_show\(\) once"):
        bot.test_call_speech("la suite")


# ── Around the module ─────────────────────────────────────────────────────────────────────

def test_the_terminal_says_the_size_of_a_canvas_and_never_what_it_writes() -> None:
    wire = Say("Question 3.").show(_question(shown=Shown.PICTURE, picture="https://example.com/secret.png?X-Amz-Signature=0123abcd",
                                             seconds=20), seconds=30).to_wire()
    lines = [line.strip() for line in _tui.answer(_tui.Style(), wire, {"type": "call.speech"})]
    assert lines[-1] == "shows a canvas 720 × 720, 12 objects, 2 moving for 30 s"
    assert "X-Amz" not in "".join(lines) and "secret" not in "".join(lines) and "capitale" not in "".join(lines)
    one = [line.strip() for line in _tui.answer(_tui.Style(), {"montrer": {"canevas": Canvas(items=[Text("a", x=1, y=1)]).to_wire()}},
                                               {"type": "task.due"})]
    assert one[-1] == "shows a canvas 720 × 720, 1 object"


def test_canvas_py_travels_only_when_the_bot_imports_it(tmp_path: Path) -> None:
    def archive(code: str) -> List[str]:
        (tmp_path / "bot.py").write_text(code)
        return zipfile.ZipFile(io.BytesIO(pack(tmp_path, cache=False))).namelist()

    assert "technas/canvas.py" not in archive("from technas.bot import Bot\nbot = Bot('essai')\n")
    assert "technas/canvas.py" in archive("from technas.bot import Bot\nfrom technas.canvas import ExamQuestion\n"
                                          "bot = Bot('essai')\n")


def test_technas_check_and_run_accept_a_bot_that_draws_its_screen(tmp_path: Path) -> None:
    from technas.functions import check

    (tmp_path / "bot.py").write_text(_guide.EXAMPLE_CALL_CANVAS, encoding="utf-8")
    (tmp_path / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}')
    checked = check(tmp_path, cache=False)
    assert "call.show" in checked.manifest["evenements"]
    assert [warning for warning in checked.warnings if "technas.canvas" in warning] == []
    code, out, err, _ = _run(["run", str(tmp_path), "--call-speech", "la suite", "--can-show"])
    assert code == 0 and "shows a canvas 720 × 720, 20 objects, 3 moving" in out and "capitale" not in out, (out, err)


def test_the_module_reads_the_standard_library_and_the_bot_module_only() -> None:
    source = (ROOT / "src" / "technas" / "canvas.py").read_text(encoding="utf-8")
    imported = sorted(line.split()[1] for line in source.splitlines() if line.startswith(("import ", "from ")))
    assert imported == [".", ".bot", "__future__", "dataclasses", "json", "re", "typing"]
    assert "—" not in source


def test_the_names_of_the_module() -> None:
    for name in ("Canvas", "Text", "Box", "Circle", "Image", "Clock", "Bar", "Align", "Weight", "Fit", "ClockFormat", "Shown",
                 "ExamQuestion", "ExamPanel", "ExamStyle", "ExamLabels", "MAX_CANVAS_SIDE", "ReplyError"):
        assert name in module.__all__ and hasattr(module, name), name
    assert module.ReplyError is ReplyError
    assert [one.value for one in ClockFormat] == ["mm:ss", "s", "n"]
    assert [one.value for one in Align] == ["gauche", "centre", "droite"]
    assert [one.value for one in Weight] == ["normal", "demi", "gras"]
    assert [one.value for one in Fit] == ["contenir", "couvrir"]
    assert [one.name for one in Shown] == ["TEXT", "LISTEN", "PICTURE"]


def test_the_guide_tells_how_to_draw_the_screen_and_its_examples_run() -> None:
    canvas = _guide.CALLS["canvas"]
    assert canvas["example"] == _guide.EXAMPLE_CALL_CANVAS and canvas["own"] == _guide.EXAMPLE_CANVAS
    scope: Dict[str, Any] = {}
    exec(compile(_guide.EXAMPLE_CALL_CANVAS, "guide", "exec"), scope)
    bot = scope["bot"]
    shown = bot.test_call_speech("la suite", can_show=True).say.shown
    assert shown.canvas == ExamQuestion(number=3, total=10, text="Quelle est la capitale du Togo ?", choices=["Lomé", "Accra", "Cotonou"],
                                        seconds=20, elapsed=95).canvas()
    assert bot.test_call_speech("la suite").say.shown is None
    assert bot.test_call_speech("c'est fini", can_show=True).say.shown.canvas == ExamPanel("Examen fini", ["8 bonnes réponses sur 10"]).canvas()
    own: Dict[str, Any] = {}
    exec(compile(_guide.EXAMPLE_CANVAS, "guide", "exec"), own)
    assert isinstance(own["screen"], Canvas) and own["answer"].shown.seconds == 90
    assert own["answer"].to_wire()["montrer"]["canevas"]["elements"][3]["forme"] == "mm:ss"
    said = " ".join(canvas["rules"])
    for words in ("ClockFormat.MINUTES writes 00:05", "ClockFormat.SECONDS writes 5 s", "ClockFormat.NUMBER writes 5 alone", "« Il reste »",
                  "Shown.LISTEN writes NOTHING", "a dict or a free string is refused", "never with url", "80 objects at most, 4 images, 6 clocks and bars",
                  "16000 bytes", "ExamLabels.ENGLISH", "write_choices=True", "alert_below=7"):
        assert words in said, words
    data = json.loads(_run(["guide", "--json"])[1])
    assert [cls["name"] for cls in data["calls"]["canvas"]["classes"]] == list(_guide._CANVAS_CLASSES)
    constants = {cls["name"]: cls["constructor"] for cls in data["calls"]["canvas"]["classes"]}
    assert constants["ClockFormat"] == "ClockFormat.MINUTES, ClockFormat.SECONDS, ClockFormat.NUMBER"
    text = _run(["guide"])[1]
    assert "The canvas: the screen of a call, drawn from your code" in text and "Clock.remaining(seconds" in text
    assert "ExamQuestion(number=3, total=10" in text and "The objects of technas.canvas:" in text
    speech = next(event for event in _guide.WIRE["events"] if event["event"]["type"] == "call.speech")
    assert "never url and canevas together" in speech["rules"]
    for part in (said, _guide.EXAMPLE_CALL_CANVAS, _guide.EXAMPLE_CANVAS, text, canvas["summary"]):
        assert "—" not in part


@pytest.mark.parametrize("name", ["README.md", "README.fr.md"])
def test_the_readme_shows_the_examples_of_the_guide_typed(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    blocks = [textwrap.dedent(block) for block in re.findall(r"^ *```python\n(.*?)^ *```", text, flags=re.S | re.M)]
    assert _guide.EXAMPLE_CALL_CANVAS in blocks and _guide.EXAMPLE_CANVAS in blocks
    for said in ("(0.93.0)", "from technas.canvas import", "ExamQuestion", "ExamPanel", "Shown.LISTEN", "Shown.PICTURE", "write_choices=True",
                 "ExamLabels.FRENCH", "ExamLabels.ENGLISH", "ClockFormat.MINUTES", "ClockFormat.SECONDS", "ClockFormat.NUMBER", "`5 s`", "« Il reste »",
                 "Clock.remaining(seconds, …)", "Bar.remaining(seconds, …)", "say.shown.canvas", "ReplyError"):
        assert said in text, said


@pytest.mark.parametrize("name", ["AGENTS.md", "llms.txt", "CHANGELOG.md"])
def test_the_other_documents_say_the_canvas_with_objects_and_constants(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("0.93.0", "technas.canvas", "ExamQuestion(number=", "ExamPanel(", "Shown.LISTEN", "ClockFormat.MINUTES", "ClockFormat.SECONDS",
                 "ClockFormat.NUMBER", "`5 s`", "Clock.remaining(", "Bar.remaining(", "say.shown.canvas", "ExamLabels.FRENCH"):
        assert said in text, said
    top = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## ", 2)[1]
    assert top.startswith("0.93.0\n") and "—" not in top and "technas-node 0.75.0" in top


def test_the_version() -> None:
    assert technas.__version__ == "0.93.0"
