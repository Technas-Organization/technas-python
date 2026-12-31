"""0.82.0: the caller turns the camera off, or back on, during a video call. ``@bot.on_call_camera`` receives a
``CallCamera`` (``.on``, ``.at``) and returns ``None``, a sentence, or a sentence then ``.hangup()``. No test here
places a call, opens a camera, calls a model or reaches a real network."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Optional

import pytest

import technas
from technas import _guide, _templates, mcp
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, CallCamera, Calls, Menu, MenuChoice, Reply, ReplyError, Say, Watched
from technas.functions import EventType, FunctionsError, call_camera_event, run_local
from tests.test_cli_calls import NAME, _call, _run

CAMERA_BOT = '''from typing import Optional

from technas.bot import Bot, CallCamera, CallTurn, Context, Say

bot = Bot("surveillant", fallback="Un instant, je vous passe quelqu'un.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Le test continue.")


@bot.on_call_camera
def camera_changed(camera: CallCamera, ctx: Context) -> Optional[Say]:
    ctx.log("camera", camera.on, camera.at)
    if camera.on:
        return None
    if camera.at > 60:
        return Say("Le test s'arrête ici.").hangup()
    return Say("Merci de rallumer votre caméra.")


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = CAMERA_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _speaking_bot(**options: Any) -> Bot:
    bot = Bot("surveillant", **options)
    if options.get("calls") is not Calls.AI:
        bot.on_call_speech(lambda turn: "Je vous écoute.")
    return bot


def _event(on: Any = False, **more: Any) -> dict:
    return {"type": "call.camera", "call": "3f9a1c0b7e", "camera": {"on": on}, "at": 12.4, "turn": 3, "elapsed": 12,
            "from": "tc-6f1c", "country": None, "language": "fr", **more}


# ── The names and the object ─────────────────────────────────────────────────────────────────

def test_the_new_names():
    assert module.CALL_EVENTS == ("call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone", "call.interrupted", "call.stream_state", "call.end")
    assert "call.camera" in module.EVENTS and EventType.CALL_CAMERA.value == "call.camera"
    assert "CallCamera" in bot_module.__all__ and "call_camera_event" in module.__all__
    assert tuple(map(int, technas.__version__.split("."))) >= (0, 81, 0)


def test_a_call_camera_event_becomes_an_object_that_says_on_or_off():
    off, on = CallCamera.from_event(_event(False)), CallCamera.from_event(_event(True))
    assert (off.on, on.on) == (False, True) and off.at == 12.4 and isinstance(off.at, float)
    assert (off.id, off.turn, off.elapsed, off.sender, off.country, off.language) == (
        "3f9a1c0b7e", 3, 12, "tc-6f1c", None, "fr")
    assert CallCamera.from_event({"type": "call.camera", "camera": {"on": True}, "at": 3}).at == 3.0
    # Only a true `on` is a camera that is on: what cannot be read is a camera that is off, nothing breaks.
    for unread in ({}, {"camera": None}, {"camera": {}}, {"camera": {"on": 1}}, {"camera": {"on": "true"}}, {"camera": "on"},
                   {"camera": True}):
        assert CallCamera.from_event(unread).on is False, unread
    assert CallCamera.from_event({"at": -1}).at == 0.0 == CallCamera.from_event({"at": True}).at
    assert CallCamera(on=True).to_event() == {"on": True} and CallCamera().to_event() == {"on": False}


# ── The decorator and the manifest ───────────────────────────────────────────────────────────

def test_the_decorator_registers_the_event_and_the_manifest_declares_it():
    bot = _speaking_bot()

    @bot.on_call_camera
    def camera_changed(camera: CallCamera) -> None:
        return None

    assert camera_changed.__name__ == "camera_changed"                         # the function stays yours
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.camera"]
    assert "camera" not in manifest                                            # `camera` is the interval of the images
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert "call.camera" not in _speaking_bot().manifest()["evenements"]       # no handler, no event
    with pytest.raises(BotError) as caught:
        bot.on_call_camera(lambda camera: None)
    assert "A bot has ONE @bot.on_call_camera (already `camera_changed`)" in str(caught.value)


def test_the_camera_and_its_images_are_two_handlers_of_the_same_bot():
    bot = _speaking_bot()
    bot.on_call_video(every=10)(lambda image: None)
    bot.on_call_camera(lambda camera: None)
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.video", "call.camera"]
    assert manifest["camera"] == {"intervalle_s": 10}
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []


def test_in_code_mode_the_camera_needs_the_speech_handler():
    bot = Bot("surveillant")
    bot.on_call_camera(lambda camera: None)
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'surveillant' has @bot.on_call_camera and no @bot.on_call_speech: nobody would "
                                 "answer the caller. Add @bot.on_call_speech above a function that returns a Say.")


def test_with_our_ai_the_camera_stays_with_your_code():
    bot = Bot("surveillant", calls=Calls.AI, timeout=5)
    bot.instructions("Vouvoie toujours.")
    bot.on_call_camera(lambda camera: None if camera.on else Say("Rallumez la caméra."))
    manifest = bot.manifest()
    assert manifest["appels"] == {"mode": "ia"} and manifest["evenements"] == ["call.camera"]
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert bot.test_call_camera(on=False).say.sentence == "Rallumez la caméra." and bot.test_call_camera(on=True).say is None


def test_a_slow_bot_cannot_follow_the_camera_and_a_bot_without_the_handler_says_what_to_add():
    with pytest.raises(BotError) as caught:
        Bot("surveillant", timeout=10).on_call_camera(lambda camera: None)
    assert "timeout=10 and @bot.on_call_camera" in str(caught.value)
    with pytest.raises(BotError) as caught:
        _speaking_bot().handle(_event())
    assert str(caught.value) == "The bot 'surveillant' received call.camera and has no @bot.on_call_camera: add one."


# ── What the handler returns ─────────────────────────────────────────────────────────────────

def test_a_handler_that_returns_nothing_says_nothing():
    seen: List[CallCamera] = []
    bot = _speaking_bot()
    bot.on_call_camera(lambda camera: seen.append(camera))
    assert bot.handle(_event(True)) == {}                                      # nothing to say: the call goes on
    assert seen[0].on is True and seen[0].at == 12.4
    watched = bot.test_call_camera(on=True)
    assert isinstance(watched, Watched) and watched.say is None and watched.wire == {} and watched.state == {}


def test_a_handler_that_says_a_sentence_and_one_that_hangs_up():
    bot = _speaking_bot()

    @bot.on_call_camera
    def camera_changed(camera: CallCamera, ctx) -> Optional[Say]:
        if camera.on:
            return None
        ctx.state["off"] = ctx.state.get("off", 0) + 1
        if ctx.state["off"] >= 2:
            return Say("Le test s'arrête ici.").hangup()
        return "Merci de rallumer votre caméra."

    assert bot.handle(_event(False)) == {"dire": "Merci de rallumer votre caméra.", "etat": {"off": 1}}
    assert bot.handle(_event(False, state={"off": 1})) == {"dire": "Le test s'arrête ici.", "fin": "raccrocher",
                                                           "etat": {"off": 2}}
    said = bot.test_call_camera(on=False, at=30)
    assert said.say.sentence == "Merci de rallumer votre caméra." and not said.say.hangs_up and said.state == {"off": 1}
    back = bot.test_call_camera(on=True, at=35, state=said.state)
    assert back.say is None and back.wire == {"etat": {"off": 1}}              # the memory still travels
    ended = bot.test_call_camera(on=False, at=61.5, state=back.state)
    assert ended.say.hangs_up and ended.wire == {"dire": "Le test s'arrête ici.", "fin": "raccrocher", "etat": {"off": 2}}


MENU = Menu("Bienvenue.", MenuChoice("1", "le test"), MenuChoice("2", "le bilan"))


@pytest.mark.parametrize("returned, named", [
    (lambda: Say("Je préviens l'équipe.").handoff(), ".handoff()"),
    (lambda: MENU.say(), "a Menu"),
    (lambda: Say("Parlons.").live("Mène l'entretien."), ".live(…) or .end_live()"),
    (lambda: Say("À vous.").end_live(), ".live(…) or .end_live()"),
    (lambda: Say.silence(), "Say.silence()"),
    (lambda: Say.play("https://example.com/bip.mp3"), ".play(…)"),
    (lambda: Say("Voici.").text("Le règlement du test"), "a written message or a file"),
    (lambda: Say("Voici.").image("https://example.com/regles.jpg"), "a written message or a file"),
    (lambda: Say("Bonjour.").without_voice_line(), ".without_voice_line()"),
    (lambda: Say("Bonjour.").without_sounds(), ".without_sounds()"),
])
def test_what_makes_no_sense_after_a_change_of_camera_is_refused(returned, named):
    bot = _speaking_bot()
    bot.on_call_keys(lambda entry: "Oui.")                                     # so that a Menu is not refused for that
    bot.on_call_camera(lambda camera: returned())
    for play in (lambda: bot.test_call_camera(on=False), lambda: bot.handle(_event())):
        with pytest.raises(ReplyError) as caught:
            play()
        assert str(caught.value).startswith(
            f"@bot.on_call_camera returned {named}: after the camera goes off or back on, the voice says a sentence")
        assert "or the bot returns None and the call goes on" in str(caught.value)


def test_a_reply_or_anything_else_is_refused_as_in_the_other_call_handlers():
    bot = _speaking_bot()
    bot.on_call_camera(lambda camera: Reply.text("écrit") if camera.on else 12)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_camera(on=True)
    assert "The handler returned a Reply, and the person is on a call" in str(caught.value)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_camera(on=False)
    assert "The handler returned a" in str(caught.value) and "return a Say" in str(caught.value)


# ── The local try ────────────────────────────────────────────────────────────────────────────

def test_the_local_try_gives_the_state_and_its_fields_to_the_handler():
    seen: List[CallCamera] = []
    bot = _speaking_bot(language="en")
    bot.on_call_camera(lambda camera: seen.append(camera))
    bot.test_call_camera(False)
    bot.test_call_camera(on=True, at=42.5, turn=4, call="c1", sender="tc-9", country="TG")
    bot.test_call_camera(on=False, at=7, elapsed=9)
    assert [(c.on, c.at, c.elapsed, c.turn, c.id, c.sender, c.country, c.language) for c in seen] == [
        (False, 0.0, 0, 1, "essai", "22890000000", None, "en"),
        (True, 42.5, 42, 4, "c1", "tc-9", "TG", "en"),
        (False, 7.0, 9, 1, "essai", "22890000000", None, "en")]
    assert all(isinstance(camera.at, float) for camera in seen)


def test_the_local_try_refuses_what_is_not_a_change_of_camera():
    bot = _speaking_bot()
    bot.on_call_camera(lambda camera: None)
    for wrong, options, said in (
            ("off", {}, "on='off': True when the caller turns the camera back on, False when they turn it off, e.g. "
                        "bot.test_call_camera(on=False)."),
            (None, {}, "on=None: True when"), (0, {}, "on=0: True when"), (1, {}, "on=1: True when"),
            (False, {"at": -1}, "at=-1: the seconds since the call started when the camera changed"),
            (True, {"at": "12"}, "at='12': the seconds since the call started"),
            (True, {"at": True}, "at=True: the seconds since the call started")):
        with pytest.raises(BotError) as caught:
            bot.test_call_camera(wrong, **options)
        assert said in str(caught.value), str(caught.value)
    with pytest.raises(TypeError):
        bot.test_call_camera()                                                 # on or off: there is no default


# ── The wire, run_local, the manifest written by hand ─────────────────────────────────────────

def test_the_event_builder_writes_the_wire_of_the_hub():
    assert call_camera_event(False) == {"type": "call.camera", "camera": {"on": False}, "at": 0.0,
                                        "from": "22890000000", "turn": 1, "elapsed": 0}
    event = call_camera_event(True, "tc-9", at=12.5, turn=3, state={"a": 1})
    assert event == {"type": "call.camera", "camera": {"on": True}, "at": 12.5, "from": "tc-9", "turn": 3, "elapsed": 12,
                     "state": {"a": 1}}
    assert json.loads(json.dumps(event)) == event and CallCamera.from_event(event).on is True
    for wrong, options in (("on", {}), (None, {}), (1, {}), (False, {"at": -2}), (True, {"at": "3"})):
        with pytest.raises(FunctionsError) as caught:
            call_camera_event(wrong, **options)
        assert caught.value.code == "invalid_request"


def test_run_local_plays_the_change_as_the_server_sends_it(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, call_camera_event(False, at=12.5))
    assert run.ok and run.response == {"dire": "Merci de rallumer votre caméra."}
    assert run.logs.strip() == "camera False 12.5"
    assert run_local(root, call_camera_event(True, at=20)).response == {}
    assert run_local(root, call_camera_event(False, at=61)).response == {"dire": "Le test s'arrête ici.", "fin": "raccrocher"}
    bare = run_local(root, {"type": "call.camera"})                            # the server always says on or off; here not
    assert bare.ok and bare.response == {"dire": "Merci de rallumer votre caméra."}


def test_a_manifest_with_the_camera_event_is_checked_like_the_hub_checks_it():
    base = {"nom": "surveillant", "runtime": "python", "entree": "bot.py", "outils": []}
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.camera"]}) == []
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.video", "call.camera"],
                                     "camera": {"intervalle_s": 5}}) == []
    assert module._manifest_defects({**base, "evenements": ["call.camera"]}) == [
        "`evenements` lists \"call.camera\" without \"call.speech\": nobody would answer what the caller says. Add "
        "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI (our AI answers, your code "
        "is told when the camera goes off or back on)"]
    assert module._manifest_defects({**base, "evenements": ["call.camera"], "consignes": "Vouvoie.",
                                     "appels": {"mode": "ia"}}) == []
    # `camera` is the interval of the images: it goes with call.video, never with call.camera alone.
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.camera"], "camera": {"intervalle_s": 5}}) == [
        "`camera` goes with \"call.video\" in `evenements`: add @bot.on_call_video above a function"]


# ── The command ──────────────────────────────────────────────────────────────────────────────

def _lines(out: str) -> List[str]:
    return [line.rstrip() for line in out.splitlines()]


def test_run_plays_the_camera_turned_off_and_back_on(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--call-camera", "off"])
    assert (code, err, seen) == (0, "", [])
    assert _lines(out)[:2] == ["Caller › camera off at 0 s", "Bot (voice) › Merci de rallumer votre caméra."]
    code, out, _, _ = _run(["run", str(root), "--call-camera", "on", "--camera-at", "12.5"])
    assert code == 0 and _lines(out)[:2] == ["Caller › camera on at 12.5 s", "      nothing said: the call goes on"]
    code, out, _, _ = _run(["run", str(root), "--call-camera", "off", "--camera-at", "61.5"])
    assert code == 0 and _lines(out)[1] == "Bot (voice) › Le test s'arrête ici." and "hangs up" in _lines(out)[2]
    played = json.loads(_run(["run", str(root), "--call-camera", "on", "--json"])[1])
    assert played["response"] == {} and played["logs"].strip() == "camera True 0.0"


@pytest.mark.parametrize("argv, said", [
    (["--call-camera", "peut-être"], "invalid choice"),
    (["--call-camera"], "expected one argument"),
    (["--message", "42", "--camera-at", "3"], "--camera-at goes with --call-camera"),
    (["--call-video", "face.jpg", "--camera-at", "3"], "--camera-at goes with --call-camera"),
    (["--call-camera", "off", "--video-at", "3"], "--video-at goes with --call-video"),
    (["--call-camera", "off", "--camera-at", "-3"], "--call-camera: at=-3.0: the seconds since the call started"),
    (["--call-camera", "off", "--camera-at", "bientôt"], "invalid float value"),
    (["--call-camera", "off", "--call-speech", "Allô"], "say what to play"),
])
def test_run_refuses_a_wrong_change_of_camera(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_check_says_that_the_code_follows_the_camera(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0
    assert ("your code answers each turn (on_call_speech); your code is told when the caller turns the camera off or "
            "back on (on_call_camera)") in out
    (tmp_path / "y").mkdir()
    without = _folder(tmp_path / "y", CAMERA_BOT.split("@bot.on_call_camera")[0] + "handle = bot.handle\n")
    out = _run(["check", str(without)])[1]
    assert "your code answers each turn (on_call_speech)\n" in out and "on_call_camera" not in out


def test_invoke_sends_the_change_to_the_version_in_service():
    code, out, _, seen = _run(["invoke", NAME, "--call-camera", "off", "--camera-at", "12.5", "--sender", "22891111111"])
    assert code == 0 and seen[0].url.path == f"/v1/functions/{NAME}/invoke"
    assert json.loads(seen[0].content)["event"] == {
        "type": "call.camera", "camera": {"on": False}, "at": 12.5, "from": "22891111111", "turn": 1, "elapsed": 12}
    assert _lines(out)[0] == "Caller › camera off at 12.5 s"


def test_the_help_and_the_mcp_server_know_the_change_of_camera(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--call-camera {on,off}" in helped and "--camera-at SECONDS" in helped, command
        assert f"technas {command} my_bot --call-camera off" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"call_camera", "camera_at"} <= set(tools[name].properties) and "`call_camera`" in tools[name].description
        assert tools[name].properties["call_camera"]["enum"] == ["on", "off"]
    arguments = {"directory": str(_folder(tmp_path)), "call_camera": "off", "camera_at": 61}
    text, failed = _call("technas_run", arguments)
    assert not failed and json.loads(text)["response"] == {"dire": "Le test s'arrête ici.", "fin": "raccrocher"}
    text, failed = _call("technas_run", {**arguments, "call_camera": "on"})
    assert not failed and json.loads(text)["response"] == {}
    text, failed = _call("technas_run", {**arguments, "camera_at": "61"})
    assert failed and "`camera_at` is a number of seconds." in text


# ── The guide, the models, the docs ──────────────────────────────────────────────────────────

def test_the_guide_tells_the_change_of_camera():
    handlers = {handler["decorator"]: handler for handler in _guide.CALLS["handlers"]}
    camera = handlers["@bot.on_call_camera"]
    assert camera["receives"] == "a CallCamera" and camera["returns"] == "None, a Say or a str"
    for said in ("VIDEO call", "camera.on", "camera.at", "not a turn of the conversation", "Say(…).hangup()",
                 "does not need @bot.on_call_video"):
        assert said in camera["note"], said
    assert "technas run my_bot --call-camera off --camera-at 12.5" in _guide.CALLS["try"]
    assert "bot.test_call_camera(on=False, at=12.5)" in _guide.CALLS["try"]
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_CAMERA, "guide", "exec"), scope)
    assert _guide.CALLS["camera"]["example"] == _guide.EXAMPLE_CALL_CAMERA
    assert {"evenements": scope["bot"].manifest()["evenements"]} == _guide.CALLS["camera"]["manifest"]
    assert scope["bot"].test_call_camera(on=True).say is None
    assert scope["bot"].test_call_camera(on=False).say.sentence.startswith("Merci de rallumer")
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert events["call.camera"]["event"]["camera"] == {"on": False} and events["call.camera"]["event"]["at"] == 12.4
    assert "raccrocher only" in events["call.camera"]["rules"] and "call.camera" in _guide.WIRE["manifest"]["evenements"]
    assert "CallCamera" in [cls["name"] for cls in json.loads(_run(["guide", "--json"])[1])["classes"]]


def test_the_models_of_init_do_not_ask_every_new_bot_for_the_camera():
    for model in (_templates.PYTHON_MORE, _templates.PYTHON_TEST):
        assert "on_call_camera" not in model and "call.camera" not in model


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_change_of_camera(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("@bot.on_call_camera", "CallCamera", "camera.on", "camera.at", "bot.test_call_camera(on=False",
                 "--call-camera off", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    assert "—" not in text
