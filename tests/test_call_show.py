"""0.90.0: a hosted bot shows an image in the video of a call, without a server. ``bot.call_show()`` declares it,
each event of a call then says ``can_show``, and ``Say("…").show(url, seconds=…)`` shows the image in place of the
face of the assistant; ``.show(None)`` takes it away. No test here places a call, fetches an image or reaches a
real network."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import pytest

import technas
from technas import _guide, _templates, _tui
from technas import bot as bot_module
from technas import functions as module
from technas.bot import (Bot, BotError, CallbackResult, CallCamera, CallInterrupted, CallKeys, CallMicrophone, CallStart,
                         CallTurn, CallVideo, Calls, Channel, Context, Due, Reply, ReplyError, Say, Show)
from technas.functions import (EventType, FunctionsError, call_camera_event, call_interrupted_event, call_keys_event,
                               call_microphone_event, call_speech_event, call_start_event, call_video_event, run_local)
from tests.test_cli_calls import _run

ROOT = Path(__file__).resolve().parent.parent
URL = "https://example.com/quiz/question-3.png"
#: The very shape of a link ``ctx.media.put`` returns: a signed link on the public host of Technas.
SIGNED = ("https://media.technas.fr/technas-bot-fabriques/compte/accueil/2027-01-05-Zk3vQ1x8mN0pL7sR2tY5uW9aB4c"
          "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Expires=604800&X-Amz-SignedHeaders=host&X-Amz-Signature=0123abcd")
JPEG = b"\xff\xd8\xff\xd9"

SHOW_BOT = '''from typing import Optional

from technas.bot import Bot, CallStart, CallTurn, CallVideo, Context, Say

bot = Bot("quiz", fallback="Un instant, je vous passe quelqu'un.")
bot.call_show()


@bot.on_call_start
def greet(call: CallStart, ctx: Context) -> Say:
    ctx.log("can show", call.can_show)
    if call.can_show:
        return Say("Bonjour, voici le programme du jour.").show("https://example.com/programme.png")
    return Say("Bonjour, je vous écoute.")


@bot.on_call_speech
def answer(turn: CallTurn, ctx: Context) -> Say:
    if "stop" in turn.text:
        return Say("Très bien.").show(None)
    if "chut" in turn.text:
        return Say.show("https://example.com/quiz/question-4.png", seconds=20)
    return Say("Regardez la question 3.").show("https://example.com/quiz/question-3.png", seconds=60)


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = SHOW_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _bot(shows: bool = True, **options: Any) -> Bot:
    bot = Bot("quiz", **options)
    if shows:
        bot.call_show()
    return bot


# ── The names ─────────────────────────────────────────────────────────────────────────────

def test_the_new_names():
    assert technas.__version__ == "0.90.0"
    assert module.SHOW_EVENT == "call.show" == EventType.CALL_SHOW and "SHOW_EVENT" in module.__all__
    assert "call.show" not in module.CALL_EVENTS and "call.show" not in module.EVENTS      # never received as an event
    assert (bot_module.MIN_SHOW_SECONDS, bot_module.MAX_SHOW_SECONDS, bot_module.MAX_SHOW_URL) == (1, 600, 2000)
    for name in ("Show", "MIN_SHOW_SECONDS", "MAX_SHOW_SECONDS", "MAX_SHOW_URL"):
        assert name in bot_module.__all__, name
    assert "CALL_SHOW" not in bot_module.__all__ and callable(Bot.call_show)


# ── Say.show ──────────────────────────────────────────────────────────────────────────────

def test_show_adds_the_image_to_what_the_voice_says():
    say = Say("Regardez la question 3.").show(URL)
    assert say.shown == Show(URL) and say.shown.seconds is None and say.sentence == "Regardez la question 3."
    assert say.to_wire() == {"dire": "Regardez la question 3.", "montrer": {"url": URL}}
    timed = Say("Regardez.").show(URL, seconds=20)
    assert timed.shown == Show(URL, 20) and timed.to_wire()["montrer"] == {"url": URL, "secondes": 20}
    assert Say("Voici.").show(SIGNED).to_wire()["montrer"] == {"url": SIGNED}       # a signed link, whole
    assert Say("Rien.").shown is None and "montrer" not in Say("Rien.").to_wire()


def test_show_none_takes_the_image_away():
    say = Say("Merci.").show(None)
    assert say.shown is False and say.to_wire() == {"dire": "Merci.", "montrer": False}
    with pytest.raises(ReplyError, match="seconds goes with an address"):
        Say("Merci.").show(None, seconds=5)


def test_a_new_show_replaces_the_one_before_and_each_call_returns_a_new_say():
    first = Say("Un.").show(URL, seconds=30)
    second = first.show(URL + "?2")
    assert first.shown == Show(URL, 30) and second.shown == Show(URL + "?2") and second.shown.seconds is None
    assert first.show(None).shown is False and first.shown == Show(URL, 30)


def test_show_alone_says_nothing():
    say = Say.show(URL, seconds=20)
    assert say.silent and say.sentence == "" and say.shown == Show(URL, 20)
    assert say.to_wire() == {"dire": "", "silence": True, "montrer": {"url": URL, "secondes": 20}}
    assert Say.show(None).to_wire() == {"dire": "", "silence": True, "montrer": False}
    assert Say.silence().show(URL) == Say.show(URL)


def test_show_goes_with_the_rest_of_a_say():
    say = Say("Voici le plan.").show(URL).text("Le plan arrive aussi par message.").hangup()
    assert say.to_wire() == {"dire": "Voici le plan.", "fin": "raccrocher",
                             "actions": [{"type": "texte", "texte": "Le plan arrive aussi par message."}],
                             "montrer": {"url": URL}}
    assert Say("Question 3.").play("https://example.com/q3.mp3").show(URL).to_wire()["montrer"] == {"url": URL}
    assert Say("Bonjour, examen blanc.").without_voice_line().show(URL).shown == Show(URL)
    with pytest.raises(ReplyError, match="Nothing can follow .hangup"):
        Say("Au revoir.").hangup().show(URL)


@pytest.mark.parametrize("url, said", [
    (12, "the url is a str, not int"), (b"https://example.com/a.png", "the url is a str"),
    ("http://example.com/a.png", "https:// address"), ("example.com/a.png", "https:// address"),
    ("https://example.com/a b.png", "without spaces"), ("", "https:// address"),
    ("https://example.com/" + "a" * 2000, "2,000 at most"),
])
def test_an_address_that_cannot_be_shown_is_refused_with_what_to_write(url, said):
    with pytest.raises(ReplyError, match=said):
        Say("Regardez.").show(url)
    with pytest.raises(ReplyError, match=said):
        Show(url)


@pytest.mark.parametrize("seconds", [0, 601, -1, 2.5, True, "30"])
def test_seconds_out_of_bounds_are_refused(seconds):
    with pytest.raises(ReplyError, match="a whole number of seconds, from 1 to 600"):
        Say("Regardez.").show(URL, seconds=seconds)
    assert Say("Regardez.").show(URL, seconds=1).shown.seconds == 1
    assert Say("Regardez.").show(URL, seconds=600).shown.seconds == 600


def test_a_say_built_by_hand_carries_only_a_show():
    with pytest.raises(ReplyError, match=r"shows an image with \.show\(url\)"):
        Say("Regardez.", shown=URL)
    with pytest.raises(ReplyError, match=r"shows an image with \.show\(url\)"):
        Say("Regardez.", shown=True)
    assert Say("Regardez.", shown=Show(URL)).to_wire()["montrer"] == {"url": URL}


# ── bot.call_show() and the manifest ──────────────────────────────────────────────────────

def test_call_show_is_declared_in_the_manifest():
    bot = _bot()
    bot.on_call_speech(lambda turn: "Je vous écoute.")
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.show"] and "flux" not in manifest
    assert module._manifest_defects({"nom": "quiz", "runtime": "python", "entree": "bot.py", **manifest}) == []
    silent = _bot(shows=False)
    silent.on_call_speech(lambda turn: "Je vous écoute.")
    assert "call.show" not in silent.manifest()["evenements"]


def test_call_show_needs_something_that_answers_a_call():
    bot = _bot()
    bot.on_message(lambda message: Reply.text("Bonjour"))
    with pytest.raises(BotError, match=r"bot.call_show\(\) and nothing that answers a call"):
        bot.manifest()
    ended = _bot()
    ended.on_call_end(lambda call: None)
    with pytest.raises(BotError):
        ended.manifest()


def test_call_show_goes_with_the_stream_and_with_the_ai():
    bot = _bot()
    bot.call_stream(send_video=True)
    bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    bot.on_call_speech(lambda turn: "Oui.")
    assert bot.manifest()["evenements"][-2:] == ["call.stream", "call.show"]
    led = _bot(calls=Calls.AI)
    led.instructions("Tu réponds aux questions sur le quiz.")
    led.on_call_start(lambda call: Say("Bonjour, voici le quiz.").show(URL))
    assert "call.show" in led.manifest()["evenements"]


def test_a_manifest_written_by_hand_is_checked_too():
    base = {"nom": "quiz", "runtime": "python", "entree": "bot.py"}
    for alone in (["whatsapp.message", "call.show"], ["whatsapp.message", "call.end", "call.show"]):
        defects = module._manifest_defects({**base, "evenements": alone})
        assert any("call.show" in one and "no event of a call" in one for one in defects), defects
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.show"]}) == []


# ── can_show, on every event of a call ────────────────────────────────────────────────────

@pytest.mark.parametrize("kind, cls, more", [
    ("call.start", CallStart, {}), ("call.speech", CallTurn, {"text": "bonjour"}), ("call.keys", CallKeys, {"keys": "1"}),
    ("call.video", CallVideo, {"image": {}}), ("call.camera", CallCamera, {"camera": {"on": False}}),
    ("call.microphone", CallMicrophone, {"microphone": {"on": False}}), ("call.interrupted", CallInterrupted, {}),
    ("task.due", Due, {"channel": "call", "call": "k3J9xQ2mLp"}),
    ("task.callback", CallbackResult, {"channel": "call", "call": "k3J9xQ2mLp"}),
])
def test_each_event_of_a_call_says_whether_it_can_show(kind, cls, more):
    event = {"type": kind, "call": "k3J9xQ2mLp", "from": "tc-6f1c", **more}
    assert cls.from_event({**event, "can_show": True}).can_show is True
    assert cls.from_event({**event, "can_show": False}).can_show is False
    assert cls.from_event(event).can_show is False                  # an older Technas says nothing
    for odd in (1, "true", "yes", None, [True]):
        assert cls.from_event({**event, "can_show": odd}).can_show is False


def test_the_handler_reads_can_show_and_shows_only_there():
    bot = _bot()

    @bot.on_call_speech
    def answer(turn: CallTurn, ctx: Context) -> Say:
        if turn.can_show:
            return Say("Regardez la question 3.").show(URL, seconds=60)
        return Say("Question 3 : quelle est la capitale du Togo ?")

    event = {"type": "call.speech", "call": "k3J9xQ2mLp", "text": "la suite", "from": "tc-6f1c", "turn": 2}
    assert bot.handle({**event, "can_show": True}) == {"dire": "Regardez la question 3.",
                                                       "montrer": {"url": URL, "secondes": 60}}
    assert bot.handle({**event, "can_show": False}) == {"dire": "Question 3 : quelle est la capitale du Togo ?"}
    assert bot.handle(event) == {"dire": "Question 3 : quelle est la capitale du Togo ?"}


def test_show_without_call_show_is_refused_and_says_what_to_write():
    bot = _bot(shows=False)
    bot.on_call_speech(lambda turn: Say("Regardez.").show(URL))
    with pytest.raises(ReplyError, match=r"write bot.call_show\(\) once"):
        bot.test_call_speech("la suite")
    bot.on_call_microphone(lambda microphone: Say.show(None))
    with pytest.raises(ReplyError, match=r"@bot.on_call_microphone returned .show"):
        bot.test_call_microphone(on=False)


# ── Played here: what was shown ───────────────────────────────────────────────────────────

def test_the_tries_return_what_was_shown():
    bot = _bot()
    bot.on_call_start(lambda call: Say("Bonjour, voici le programme.").show(URL) if call.can_show else "Bonjour, je vous écoute.")
    bot.on_call_speech(lambda turn: Say("Très bien.").show(None) if "stop" in turn.text else Say.show(URL, seconds=20))
    bot.on_call_keys(lambda entry: Say("Choix noté.").show(URL + "?k") if entry.can_show else "Choix noté.")
    started = bot.test_call_start(can_show=True, channel=Channel.TECHNAS_CHAT)
    assert started.say.shown == Show(URL) and started.wire["montrer"] == {"url": URL}
    assert bot.test_call_start().say.shown is None and "montrer" not in bot.test_call_start().wire
    spoken = bot.test_call_speech("la suite", can_show=True)
    assert spoken.say.shown == Show(URL, 20) and spoken.say.silent
    assert spoken.wire == {"dire": "", "silence": True, "montrer": {"url": URL, "secondes": 20}}
    assert bot.test_call_speech("stop", can_show=True).say.shown is False
    assert bot.test_call_keys("1", can_show=True).say.shown == Show(URL + "?k")
    assert bot.test_call_keys("1").say.shown is None
    with pytest.raises(BotError, match=r"bot.test_call_speech\(can_show=…\)"):
        bot.test_call_speech("la suite", can_show="oui")


def test_an_image_the_camera_the_microphone_and_an_interruption_may_show_too():
    bot = _bot()
    bot.on_call_speech(lambda turn: "Je vous écoute.")
    bot.on_call_video(lambda image: Say.show(URL) if image.can_show else None)
    bot.on_call_camera(lambda camera: Say("Je ne vous vois plus.").show(None) if camera.can_show else None)
    bot.on_call_microphone(lambda microphone: Say.show(URL, seconds=5) if microphone.can_show else None)
    bot.on_call_interrupted(lambda interrupted: Say.show(None) if interrupted.can_show else None)
    watched = bot.test_call_video(JPEG, can_show=True)
    assert watched.say.shown == Show(URL) and watched.wire == {"montrer": {"url": URL}}     # nothing said: no `dire`
    assert bot.test_call_video(JPEG).say is None and bot.test_call_video(JPEG).wire == {}
    assert bot.test_call_camera(on=False, can_show=True).wire == {"dire": "Je ne vous vois plus.", "montrer": False}
    assert bot.test_call_microphone(on=False, can_show=True).wire == {"montrer": {"url": URL, "secondes": 5}}
    assert bot.test_call_interrupted(can_show=True).wire == {"montrer": False}
    assert bot.handle({"type": "call.video", "image": {}, "from": "tc-6f1c", "can_show": True}) == {"montrer": {"url": URL}}
    quiet = _bot()
    quiet.on_call_speech(lambda turn: "Je vous écoute.")
    quiet.on_call_microphone(lambda microphone: Say.silence())
    with pytest.raises(ReplyError, match=r"returned Say.silence\(\)"):      # still refused when it shows nothing
        quiet.test_call_microphone(on=False)


def test_a_reminder_played_in_the_call_may_show():
    bot = _bot()
    bot.on_message(lambda message: Reply.text("Bonjour"))
    bot.on_call_speech(lambda turn: "Je lance la vérification.")

    @bot.on_due
    def ready(due: Due, ctx: Context) -> Any:
        if due.on_call and due.can_show:
            return Say("C'est prêt, regardez.").show(URL, seconds=30) if due.data else Say.show(None)
        return Reply.text("C'est prêt.")

    turn = bot.test_due({"job": 1}, channel=Channel.CALL, can_show=True)
    assert turn.say.shown == Show(URL, 30)
    assert turn.wire == {"dire": "C'est prêt, regardez.", "montrer": {"url": URL, "secondes": 30}}
    alone = bot.test_due(None, channel=Channel.CALL, can_show=True)
    assert alone.wire == {"montrer": False} and alone.say.shown is False            # nothing said, nothing written
    assert "montrer" not in bot.test_due({"job": 1}, channel=Channel.CALL).wire     # can_show is False: said in words
    event = {"type": "task.due", "data": {"job": 1}, "from": "tc-6f1c", "channel": "call", "call": "k3J9xQ2mLp",
             "can_show": True}
    assert bot.handle(event)["montrer"] == {"url": URL, "secondes": 30}


def test_the_events_to_give_to_invoke_carry_can_show_only_when_true():
    for build in (lambda **k: call_start_event(**k), lambda **k: call_speech_event("bonjour", **k),
                  lambda **k: call_keys_event("1", **k), lambda **k: call_video_event(JPEG, **k),
                  lambda **k: call_camera_event(False, **k), lambda **k: call_microphone_event(False, **k),
                  lambda **k: call_interrupted_event(**k)):
        assert build(can_show=True)["can_show"] is True
        assert "can_show" not in build() and "can_show" not in build(can_show=False)
        with pytest.raises(FunctionsError, match="can_show is True for a call that can show an image"):
            build(can_show="oui")


def test_run_local_plays_the_bot_of_a_folder_and_returns_what_it_shows(tmp_path):
    root = _folder(tmp_path)
    played = run_local(str(root), call_start_event(sender="tc-6f1c", channel="technas_chat", can_show=True))
    assert played.response == {"dire": "Bonjour, voici le programme du jour.",
                               "montrer": {"url": "https://example.com/programme.png"}}
    assert run_local(str(root), call_start_event()).response == {"dire": "Bonjour, je vous écoute."}
    shown = run_local(str(root), call_speech_event("chut", can_show=True)).response
    assert shown == {"dire": "", "silence": True,
                     "montrer": {"url": "https://example.com/quiz/question-4.png", "secondes": 20}}
    assert run_local(str(root), call_speech_event("stop", can_show=True)).response["montrer"] is False


def test_the_command_shows_the_image_of_a_try_and_never_the_signature_of_a_link(tmp_path):
    root = _folder(tmp_path, SHOW_BOT.replace("https://example.com/quiz/question-3.png", SIGNED))
    code, out, err, _ = _run(["run", str(root), "--call-speech", "la suite", "--can-show"])
    assert code == 0, err
    assert "shows https://media.technas.fr/technas-bot-fabriques/" in out and "for 60 s" in out
    assert "X-Amz" not in out and "Signature" not in out
    assert "takes the image away" in _run(["run", str(root), "--call-speech", "stop", "--can-show"])[1]
    started = _run(["run", str(root), "--call-start", "--can-show"])[1]
    assert "shows https://example.com/programme.png" in started and "can show True" in started
    assert "shows" not in _run(["run", str(root), "--call-start"])[1]
    code, _, err, _ = _run(["run", str(root), "--message", "bonjour", "--can-show"])
    assert code == 2 and "--can-show goes with a turn of a call" in err


def test_the_terminal_says_what_a_reminder_shows_even_when_it_says_nothing():
    lines = [line.strip() for line in _tui.answer(_tui.Style(), {"montrer": {"url": SIGNED, "secondes": 30}}, {"type": "task.callback"})]
    assert lines[0] == "nothing sent" and lines[1].startswith("shows https://media.technas.fr/") and lines[1].endswith(" for 30 s")
    assert "X-Amz" not in "".join(lines)
    # A short signed link: nothing but its query could hide the signature, and the query is never printed.
    short = "https://media.technas.fr/q3.png?X-Amz-Signature=0123abcd"
    for response, kind in (({"dire": "Voici.", "montrer": {"url": short}}, "call.speech"), ({"montrer": {"url": short}}, "call.microphone"),
                           ({"montrer": {"url": short}}, "task.due")):
        shown = [line.strip() for line in _tui.answer(_tui.Style(), response, {"type": kind})]
        assert shown[-1] == "shows https://media.technas.fr/q3.png", (kind, shown)
    said = [line.strip() for line in _tui.answer(_tui.Style(), {"dire": "Fini.", "montrer": False}, {"type": "task.due"})]
    assert said[-1] == "takes the image away"


def test_the_check_of_a_folder_accepts_call_show(tmp_path):
    root = _folder(tmp_path)
    code, out, err, _ = _run(["check", str(root)])
    assert code == 0, out + err


# ── The guide, the models, the docs ───────────────────────────────────────────────────────

def test_the_guide_tells_how_to_show_an_image():
    show = _guide.CALLS["show"]
    assert show["example"] == _guide.EXAMPLE_CALL_SHOW and show["manifest"] == {"evenements": ["call.speech", "call.show"]}
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_SHOW, "guide", "exec"), scope)
    bot = scope["bot"]
    assert {"evenements": bot.manifest()["evenements"]} == show["manifest"]
    assert bot.test_call_speech("la suite").say.shown is None
    assert bot.test_call_speech("la suite", can_show=True).say.shown == Show(URL, 60)
    assert bot.test_call_speech("Lomé", can_show=True).say.shown is False
    for said in ("bot.call_show(), once", "can_show", "STAYS until", ".show(None)", "seconds=n", "from 1 to 600",
                 "ctx.media.put", "no redirect is followed", "ignored, without an error", "never written in a log",
                 "bot.call_stream(send_video=True)", "There is no pile"):
        assert any(said in rule for rule in show["rules"]), said
    assert "call.show" in _guide.WIRE["manifest"]["evenements"]
    speech = next(e for e in _guide.WIRE["events"] if e["event"]["type"] == "call.speech")
    assert "can_show" in speech["rules"] and "montrer: false" in speech["rules"]
    assert 'bot.test_call_speech("la question", can_show=True).say.shown' in _guide.CALLS["try"]
    guide = json.loads(_run(["guide", "--json"])[1])
    assert "Show" in [cls["name"] for cls in guide["classes"]]
    assert guide["calls"]["show"]["manifest"] == {"evenements": ["call.speech", "call.show"]}
    text = _run(["guide"])[1]
    assert "An image in the video of a call, shown by the bot itself" in text and "bot.call_show()" in text
    assert "—" not in text


def test_the_models_of_init_do_not_ask_every_new_bot_for_it():
    for model in (_templates.PYTHON_MORE, _templates.PYTHON_TEST):
        assert "call_show" not in model and "call.show" not in model and ".show(" not in model


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_how_to_show_an_image(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("bot.call_show()", "can_show", ".show(url", ".show(None)", "seconds=", "ctx.media.put", "(0.90.0",
                 "can_show=True", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    assert "—" not in text


def test_the_changelog_tells_the_version():
    top = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## ", 2)[1]
    assert top.startswith("0.90.0\n")
    for said in ("bot.call_show()", "can_show", "Say(\"…\").show(url)", ".show(url, seconds=20)", ".show(None)",
                 "Say.show(url)", "call.show", "montrer", "MAX_SHOW_SECONDS", "bot.test_call_speech(\"…\", can_show=True)",
                 "call_speech_event(\"…\", can_show=True)", "technas-node 0.72.0", "ctx.media.put"):
        assert said in top, said
    assert "—" not in top
