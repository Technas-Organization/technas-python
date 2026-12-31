"""0.88.0: the caller mutes the microphone, or opens it again, during a call. ``@bot.on_call_microphone`` receives a
``CallMicrophone`` (``.on``, ``.at``) and returns ``None``, a sentence, or a sentence then ``.hangup()``. No test here
places a call, opens a microphone, calls a model or reaches a real network."""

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
from technas.bot import Bot, BotError, CallMicrophone, Calls, Menu, MenuChoice, Reply, ReplyError, Say, Watched
from technas.functions import EventType, FunctionsError, call_microphone_event, run_local
from tests.test_cli_calls import NAME, _call, _run

MICROPHONE_BOT = '''from typing import Optional

from technas.bot import Bot, CallMicrophone, CallTurn, Context, Say

bot = Bot("surveillant", fallback="Un instant, je vous passe quelqu'un.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Le test continue.")


@bot.on_call_microphone
def microphone_changed(microphone: CallMicrophone, ctx: Context) -> Optional[Say]:
    ctx.log("microphone", microphone.on, microphone.at)
    if microphone.on:
        return None
    if microphone.at > 60:
        return Say("Le test s'arrête ici.").hangup()
    return Say("Rouvrez votre micro, je ne vous entends plus.")


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = MICROPHONE_BOT) -> Path:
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
    return {"type": "call.microphone", "call": "3f9a1c0b7e", "microphone": {"on": on}, "at": 12.4, "turn": 3, "elapsed": 12,
            "from": "tc-6f1c", "country": None, "language": "fr", **more}


# ── The names and the object ─────────────────────────────────────────────────────────────────

def test_the_new_names():
    assert module.CALL_EVENTS == ("call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone", "call.interrupted", "call.stream_state", "call.end")
    assert "call.microphone" in module.EVENTS and EventType.CALL_MICROPHONE.value == "call.microphone"
    assert "CallMicrophone" in bot_module.__all__ and "call_microphone_event" in module.__all__
    assert tuple(map(int, technas.__version__.split("."))) >= (0, 88, 0)


def test_a_call_microphone_event_becomes_an_object_that_says_on_or_off():
    off, on = CallMicrophone.from_event(_event(False)), CallMicrophone.from_event(_event(True))
    assert (off.on, on.on) == (False, True) and off.at == 12.4 and isinstance(off.at, float)
    assert (off.id, off.turn, off.elapsed, off.sender, off.country, off.language) == (
        "3f9a1c0b7e", 3, 12, "tc-6f1c", None, "fr")
    assert CallMicrophone.from_event({"type": "call.microphone", "microphone": {"on": True}, "at": 3}).at == 3.0
    # Only a true `on` is a microphone that is on: what cannot be read is a microphone that is off, nothing breaks.
    for unread in ({}, {"microphone": None}, {"microphone": {}}, {"microphone": {"on": 1}}, {"microphone": {"on": "true"}}, {"microphone": "on"},
                   {"microphone": True}):
        assert CallMicrophone.from_event(unread).on is False, unread
    assert CallMicrophone.from_event({"at": -1}).at == 0.0 == CallMicrophone.from_event({"at": True}).at
    assert CallMicrophone(on=True).to_event() == {"on": True} and CallMicrophone().to_event() == {"on": False}


# ── The decorator and the manifest ───────────────────────────────────────────────────────────

def test_the_decorator_registers_the_event_and_the_manifest_declares_it():
    bot = _speaking_bot()

    @bot.on_call_microphone
    def microphone_changed(microphone: CallMicrophone) -> None:
        return None

    assert microphone_changed.__name__ == "microphone_changed"                         # the function stays yours
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.microphone"]
    assert "microphone" not in manifest                                            # `microphone` is the interval of the images
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert "call.microphone" not in _speaking_bot().manifest()["evenements"]       # no handler, no event
    with pytest.raises(BotError) as caught:
        bot.on_call_microphone(lambda microphone: None)
    assert "A bot has ONE @bot.on_call_microphone (already `microphone_changed`)" in str(caught.value)


def test_the_microphone_needs_nothing_of_the_camera_and_goes_with_it_too():
    alone = _speaking_bot()
    alone.on_call_microphone(lambda microphone: None)
    manifest = alone.manifest()                                 # an audio call: no call.video, no call.camera
    assert manifest["evenements"] == ["call.speech", "call.microphone"]
    assert "camera" not in manifest and "microphone" not in manifest
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    bot = _speaking_bot()
    bot.on_call_video(every=10)(lambda image: None)
    bot.on_call_camera(lambda camera: None)
    bot.on_call_microphone(lambda microphone: None)
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.video", "call.camera", "call.microphone"]
    assert manifest["camera"] == {"intervalle_s": 10} and "microphone" not in manifest
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []


def test_in_code_mode_the_microphone_needs_the_speech_handler():
    bot = Bot("surveillant")
    bot.on_call_microphone(lambda microphone: None)
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'surveillant' has @bot.on_call_microphone and no @bot.on_call_speech: nobody would "
                                 "answer the caller. Add @bot.on_call_speech above a function that returns a Say.")


def test_with_our_ai_the_microphone_stays_with_your_code():
    bot = Bot("surveillant", calls=Calls.AI, timeout=5)
    bot.instructions("Vouvoie toujours.")
    bot.on_call_microphone(lambda microphone: None if microphone.on else Say("Rallumez la caméra."))
    manifest = bot.manifest()
    assert manifest["appels"] == {"mode": "ia"} and manifest["evenements"] == ["call.microphone"]
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert bot.test_call_microphone(on=False).say.sentence == "Rallumez la caméra." and bot.test_call_microphone(on=True).say is None


def test_a_slow_bot_cannot_follow_the_microphone_and_a_bot_without_the_handler_says_what_to_add():
    with pytest.raises(BotError) as caught:
        Bot("surveillant", timeout=10).on_call_microphone(lambda microphone: None)
    assert "timeout=10 and @bot.on_call_microphone" in str(caught.value)
    with pytest.raises(BotError) as caught:
        _speaking_bot().handle(_event())
    assert str(caught.value) == "The bot 'surveillant' received call.microphone and has no @bot.on_call_microphone: add one."


# ── What the handler returns ─────────────────────────────────────────────────────────────────

def test_a_handler_that_returns_nothing_says_nothing():
    seen: List[CallMicrophone] = []
    bot = _speaking_bot()
    bot.on_call_microphone(lambda microphone: seen.append(microphone))
    assert bot.handle(_event(True)) == {}                                      # nothing to say: the call goes on
    assert seen[0].on is True and seen[0].at == 12.4
    watched = bot.test_call_microphone(on=True)
    assert isinstance(watched, Watched) and watched.say is None and watched.wire == {} and watched.state == {}


def test_a_handler_that_says_a_sentence_and_one_that_hangs_up():
    bot = _speaking_bot()

    @bot.on_call_microphone
    def microphone_changed(microphone: CallMicrophone, ctx) -> Optional[Say]:
        if microphone.on:
            return None
        ctx.state["off"] = ctx.state.get("off", 0) + 1
        if ctx.state["off"] >= 2:
            return Say("Le test s'arrête ici.").hangup()
        return "Rouvrez votre micro, je ne vous entends plus."

    assert bot.handle(_event(False)) == {"dire": "Rouvrez votre micro, je ne vous entends plus.", "etat": {"off": 1}}
    assert bot.handle(_event(False, state={"off": 1})) == {"dire": "Le test s'arrête ici.", "fin": "raccrocher",
                                                           "etat": {"off": 2}}
    said = bot.test_call_microphone(on=False, at=30)
    assert said.say.sentence == "Rouvrez votre micro, je ne vous entends plus." and not said.say.hangs_up and said.state == {"off": 1}
    back = bot.test_call_microphone(on=True, at=35, state=said.state)
    assert back.say is None and back.wire == {"etat": {"off": 1}}              # the memory still travels
    ended = bot.test_call_microphone(on=False, at=61.5, state=back.state)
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
def test_what_makes_no_sense_after_a_change_of_microphone_is_refused(returned, named):
    bot = _speaking_bot()
    bot.on_call_keys(lambda entry: "Oui.")                                     # so that a Menu is not refused for that
    bot.on_call_microphone(lambda microphone: returned())
    for play in (lambda: bot.test_call_microphone(on=False), lambda: bot.handle(_event())):
        with pytest.raises(ReplyError) as caught:
            play()
        assert str(caught.value).startswith(
            f"@bot.on_call_microphone returned {named}: after the microphone is muted or opened again, the voice says a sentence")
        assert "or the bot returns None and the call goes on" in str(caught.value)


def test_a_reply_or_anything_else_is_refused_as_in_the_other_call_handlers():
    bot = _speaking_bot()
    bot.on_call_microphone(lambda microphone: Reply.text("écrit") if microphone.on else 12)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_microphone(on=True)
    assert "The handler returned a Reply, and the person is on a call" in str(caught.value)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_microphone(on=False)
    assert "The handler returned a" in str(caught.value) and "return a Say" in str(caught.value)


# ── The local try ────────────────────────────────────────────────────────────────────────────

def test_the_local_try_gives_the_state_and_its_fields_to_the_handler():
    seen: List[CallMicrophone] = []
    bot = _speaking_bot(language="en")
    bot.on_call_microphone(lambda microphone: seen.append(microphone))
    bot.test_call_microphone(False)
    bot.test_call_microphone(on=True, at=42.5, turn=4, call="c1", sender="tc-9", country="TG")
    bot.test_call_microphone(on=False, at=7, elapsed=9)
    assert [(c.on, c.at, c.elapsed, c.turn, c.id, c.sender, c.country, c.language) for c in seen] == [
        (False, 0.0, 0, 1, "essai", "22890000000", None, "en"),
        (True, 42.5, 42, 4, "c1", "tc-9", "TG", "en"),
        (False, 7.0, 9, 1, "essai", "22890000000", None, "en")]
    assert all(isinstance(microphone.at, float) for microphone in seen)


def test_the_local_try_refuses_what_is_not_a_change_of_microphone():
    bot = _speaking_bot()
    bot.on_call_microphone(lambda microphone: None)
    for wrong, options, said in (
            ("off", {}, "on='off': True when the caller opens the microphone again, False when they mute it, e.g. "
                        "bot.test_call_microphone(on=False)."),
            (None, {}, "on=None: True when"), (0, {}, "on=0: True when"), (1, {}, "on=1: True when"),
            (False, {"at": -1}, "at=-1: the seconds since the call started when the microphone changed"),
            (True, {"at": "12"}, "at='12': the seconds since the call started"),
            (True, {"at": True}, "at=True: the seconds since the call started")):
        with pytest.raises(BotError) as caught:
            bot.test_call_microphone(wrong, **options)
        assert said in str(caught.value), str(caught.value)
    with pytest.raises(TypeError):
        bot.test_call_microphone()                                                 # on or off: there is no default


# ── The wire, run_local, the manifest written by hand ─────────────────────────────────────────

def test_the_event_builder_writes_the_wire_of_the_hub():
    assert call_microphone_event(False) == {"type": "call.microphone", "microphone": {"on": False}, "at": 0.0,
                                        "from": "22890000000", "turn": 1, "elapsed": 0}
    event = call_microphone_event(True, "tc-9", at=12.5, turn=3, state={"a": 1})
    assert event == {"type": "call.microphone", "microphone": {"on": True}, "at": 12.5, "from": "tc-9", "turn": 3, "elapsed": 12,
                     "state": {"a": 1}}
    assert json.loads(json.dumps(event)) == event and CallMicrophone.from_event(event).on is True
    for wrong, options in (("on", {}), (None, {}), (1, {}), (False, {"at": -2}), (True, {"at": "3"})):
        with pytest.raises(FunctionsError) as caught:
            call_microphone_event(wrong, **options)
        assert caught.value.code == "invalid_request"


def test_run_local_plays_the_change_as_the_server_sends_it(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, call_microphone_event(False, at=12.5))
    assert run.ok and run.response == {"dire": "Rouvrez votre micro, je ne vous entends plus."}
    assert run.logs.strip() == "microphone False 12.5"
    assert run_local(root, call_microphone_event(True, at=20)).response == {}
    assert run_local(root, call_microphone_event(False, at=61)).response == {"dire": "Le test s'arrête ici.", "fin": "raccrocher"}
    bare = run_local(root, {"type": "call.microphone"})                            # the server always says on or off; here not
    assert bare.ok and bare.response == {"dire": "Rouvrez votre micro, je ne vous entends plus."}


def test_a_manifest_with_the_microphone_event_is_checked_like_the_hub_checks_it():
    base = {"nom": "surveillant", "runtime": "python", "entree": "bot.py", "outils": []}
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.microphone"]}) == []
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.video", "call.microphone"],
                                     "camera": {"intervalle_s": 5}}) == []
    assert module._manifest_defects({**base, "evenements": ["call.microphone"]}) == [
        "`evenements` lists \"call.microphone\" without \"call.speech\": nobody would answer what the caller says. Add "
        "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI (our AI answers, your code "
        "is told when the microphone is muted or opened again)"]
    assert module._manifest_defects({**base, "evenements": ["call.microphone"], "consignes": "Vouvoie.",
                                     "appels": {"mode": "ia"}}) == []
    # The manifest carries nothing for the microphone: a key of that name is not one of technas.json.
    told = module._manifest_defects({**base, "evenements": ["call.speech", "call.microphone"], "microphone": {"on": True}})
    assert len(told) == 1 and told[0].startswith("`microphone` is not a key of technas.json")


# ── The command ──────────────────────────────────────────────────────────────────────────────

def _lines(out: str) -> List[str]:
    return [line.rstrip() for line in out.splitlines()]


def test_run_plays_the_microphone_turned_off_and_back_on(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--call-microphone", "off"])
    assert (code, err, seen) == (0, "", [])
    assert _lines(out)[:2] == ["Caller › microphone off at 0 s", "Bot (voice) › Rouvrez votre micro, je ne vous entends plus."]
    code, out, _, _ = _run(["run", str(root), "--call-microphone", "on", "--microphone-at", "12.5"])
    assert code == 0 and _lines(out)[:2] == ["Caller › microphone on at 12.5 s", "      nothing said: the call goes on"]
    code, out, _, _ = _run(["run", str(root), "--call-microphone", "off", "--microphone-at", "61.5"])
    assert code == 0 and _lines(out)[1] == "Bot (voice) › Le test s'arrête ici." and "hangs up" in _lines(out)[2]
    played = json.loads(_run(["run", str(root), "--call-microphone", "on", "--json"])[1])
    assert played["response"] == {} and played["logs"].strip() == "microphone True 0.0"


@pytest.mark.parametrize("argv, said", [
    (["--call-microphone", "peut-être"], "invalid choice"),
    (["--call-microphone"], "expected one argument"),
    (["--message", "42", "--microphone-at", "3"], "--microphone-at goes with --call-microphone"),
    (["--call-video", "face.jpg", "--microphone-at", "3"], "--microphone-at goes with --call-microphone"),
    (["--call-microphone", "off", "--video-at", "3"], "--video-at goes with --call-video"),
    (["--call-microphone", "off", "--microphone-at", "-3"], "--call-microphone: at=-3.0: the seconds since the call started"),
    (["--call-microphone", "off", "--microphone-at", "bientôt"], "invalid float value"),
    (["--call-microphone", "off", "--call-speech", "Allô"], "say what to play"),
])
def test_run_refuses_a_wrong_change_of_microphone(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_check_says_that_the_code_follows_the_microphone(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0
    assert ("your code answers each turn (on_call_speech); your code is told when the caller mutes the microphone or "
            "opens it again (on_call_microphone)") in out
    (tmp_path / "y").mkdir()
    without = _folder(tmp_path / "y", MICROPHONE_BOT.split("@bot.on_call_microphone")[0] + "handle = bot.handle\n")
    out = _run(["check", str(without)])[1]
    assert "your code answers each turn (on_call_speech)\n" in out and "on_call_microphone" not in out


def test_invoke_sends_the_change_to_the_version_in_service():
    code, out, _, seen = _run(["invoke", NAME, "--call-microphone", "off", "--microphone-at", "12.5", "--sender", "22891111111"])
    assert code == 0 and seen[0].url.path == f"/v1/functions/{NAME}/invoke"
    assert json.loads(seen[0].content)["event"] == {
        "type": "call.microphone", "microphone": {"on": False}, "at": 12.5, "from": "22891111111", "turn": 1, "elapsed": 12}
    assert _lines(out)[0] == "Caller › microphone off at 12.5 s"


def test_the_help_and_the_mcp_server_know_the_change_of_microphone(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--call-microphone {on,off}" in helped and "--microphone-at SECONDS" in helped, command
        assert f"technas {command} my_bot --call-microphone off" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"call_microphone", "microphone_at"} <= set(tools[name].properties) and "`call_microphone`" in tools[name].description
        assert tools[name].properties["call_microphone"]["enum"] == ["on", "off"]
    arguments = {"directory": str(_folder(tmp_path)), "call_microphone": "off", "microphone_at": 61}
    text, failed = _call("technas_run", arguments)
    assert not failed and json.loads(text)["response"] == {"dire": "Le test s'arrête ici.", "fin": "raccrocher"}
    text, failed = _call("technas_run", {**arguments, "call_microphone": "on"})
    assert not failed and json.loads(text)["response"] == {}
    text, failed = _call("technas_run", {**arguments, "microphone_at": "61"})
    assert failed and "`microphone_at` is a number of seconds." in text


# ── The microphone in the live stream of a call (technas.stream) ─────────────────────────────

def test_a_frame_of_type_5_says_the_microphone_of_the_caller():
    from technas import stream
    from technas.stream import Microphone, Unknown, decode, encode

    assert stream.FRAME_MICROPHONE == 5 and "Microphone" in stream.__all__ and "FRAME_MICROPHONE" in stream.__all__
    assert decode(b"\x05\x00\x00\x30\x39\x01") == Microphone(True, 12345)
    assert decode(b"\x05\xff\xff\xff\xff\x00") == Microphone(False, 4294967295)
    for frame in (Microphone(True, 7), Microphone(False, 8)):
        assert decode(encode(frame)) == frame
    assert encode(Microphone(False, 8)) == b"\x05\x00\x00\x00\x08\x00" and encode(Microphone(True, 8))[-1:] == b"\x01"
    assert repr(Microphone(True, 3)) == "Microphone(on=True, at_ms=3)"
    assert decode(b"\x07\x00\x00\x00\x00\x01") == Unknown(7, b"\x01", 0)         # a type not known yet stays unknown
    assert decode(b"\x03\x00\x00\x00\x00\x01") != decode(b"\x05\x00\x00\x00\x00\x01")     # the camera is not the microphone


@pytest.mark.parametrize("frame, said", [
    (b"\x05\x00\x00\x00\x00", "carries 0 bytes"),
    (b"\x05\x00\x00\x00\x00\x02", "1 (open) or 0 (muted)"),
    (b"\x05\x00\x00\x00\x00\x01\x01", "carries 2 bytes"),
])
def test_a_frame_of_microphone_that_is_not_one_byte_0_or_1_is_refused(frame, said):
    from technas.stream import StreamError, decode

    with pytest.raises(StreamError) as refused:
        decode(frame)
    assert refused.value.code == "invalid_frame" and "A frame of microphone" in refused.value.message
    assert said in refused.value.message


def test_the_reader_yields_the_state_at_the_connection_then_each_change():
    import asyncio

    from technas.stream import Audio, Microphone
    from tests.test_call_stream import HEADER, PCM, SECRET, Hub, _frame, _read, _sends

    async def play():
        # As Technas sends it: the current state first, said to each reader, then one frame for each change.
        sent = [HEADER, _frame(5, 0, b"\x01"), _frame(1, 20, PCM), _frame(5, 300, b"\x00"), _frame(5, 900, b"\x01"),
                _frame(1, 920, PCM), _frame(0, 940)]
        async with Hub(_sends(*sent)) as hub:
            return await _read(hub.url, SECRET)

    frames, reading = asyncio.run(play())
    assert frames == [Microphone(True, 0), Audio(PCM, 20), Microphone(False, 300), Microphone(True, 900), Audio(PCM, 920)]
    assert reading.ended is True


def test_replay_mutes_the_microphone_and_sends_no_sound_meanwhile():
    import asyncio

    from technas.stream import Audio, Camera, Microphone, Video, connect, replay

    async def play(**asked):
        async with replay(seconds=0.5, speed=0, **asked) as played:
            frames = []
            async with connect(played.url, played.secret) as reading:
                async for frame in reading:
                    frames.append(frame)
            return frames, played

    frames, played = asyncio.run(play(microphone_off=(0.2, 0.4)))
    assert [frame for frame in frames if isinstance(frame, Microphone)] == [Microphone(False, 200), Microphone(True, 400)]
    sounds = [frame.at_ms for frame in frames if isinstance(frame, Audio)]
    assert sounds == [20 * n for n in range(1, 11)] + [20 * n for n in range(21, 26)]         # nothing from 200 to 400 ms
    assert played.audio_frames == 15
    order = [type(frame).__name__ for frame in frames]
    assert order.index("Microphone") == 10 and order[11] == "Microphone" and order[12] == "Audio"
    # Muted until the end: the microphone never opens again, and no sound comes after it.
    frames, _ = asyncio.run(play(microphone_off=(0.3, 9)))
    assert [frame for frame in frames if isinstance(frame, Microphone)] == [Microphone(False, 300)]
    assert max(frame.at_ms for frame in frames if isinstance(frame, Audio)) == 300
    # With the camera: the two states are told apart, and the images go on while the microphone is muted.
    frames, _ = asyncio.run(play(video=True, fps=10, microphone_off=(0.2, 0.4), camera_off=(0.1, 0.2)))
    assert [frame for frame in frames if isinstance(frame, (Camera, Microphone))] == [
        Camera(False, 100), Camera(True, 200), Microphone(False, 200), Microphone(True, 400)]
    assert [frame.at_ms for frame in frames if isinstance(frame, Video)] == [0, 200, 300, 400]
    # Without it, nothing changes: no frame of microphone at all.
    frames, played = asyncio.run(play())
    assert not any(isinstance(frame, Microphone) for frame in frames) and played.audio_frames == 25


@pytest.mark.parametrize("asked, said", [
    ({"audio": False, "video": True, "microphone_off": (1, 2)}, "with audio"),
    ({"microphone_off": (3, 2)}, "muted and opened again"),
    ({"microphone_off": (-1, 2)}, "muted and opened again"),
    ({"microphone_off": (1,)}, "muted and opened again"),
])
def test_replay_refuses_a_wrong_microphone_off(asked, said):
    import asyncio

    from technas.stream import StreamError, replay

    async def play():
        async with replay(**asked):
            pass

    with pytest.raises(StreamError) as refused:
        asyncio.run(play())
    assert refused.value.code == "invalid_request" and "replay(microphone_off=(2, 3))" in refused.value.message
    assert said in refused.value.message


def test_the_reader_of_the_guide_tells_the_microphone():
    import asyncio

    from technas.stream import replay

    assert "isinstance(frame, Microphone)" in _guide.EXAMPLE_STREAM_READER
    rules = " ".join(_guide.CALLS["stream"]["rules"])
    for said in ("Microphone(on, at_ms)", "a Microphone frame does the same", "no sound is sent at all",
                 "not a broken stream"):
        assert said in rules, said
    assert "5 the microphone of the caller open (1) or muted (0)" in _guide.CALLS["stream"]["frame"]

# ── The guide, the models, the docs ──────────────────────────────────────────────────────────

def test_the_guide_tells_the_change_of_microphone():
    handlers = {handler["decorator"]: handler for handler in _guide.CALLS["handlers"]}
    microphone = handlers["@bot.on_call_microphone"]
    assert microphone["receives"] == "a CallMicrophone" and microphone["returns"] == "None, a Say or a str"
    for said in ("in any call, audio or video", "microphone.on", "microphone.at", "not a turn of the conversation",
                 "Say(…).hangup()", "needs nothing of the camera"):
        assert said in microphone["note"], said
    assert "technas run my_bot --call-microphone off --microphone-at 12.5" in _guide.CALLS["try"]
    assert "bot.test_call_microphone(on=False, at=12.5)" in _guide.CALLS["try"]
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_MICROPHONE, "guide", "exec"), scope)
    assert _guide.CALLS["microphone"]["example"] == _guide.EXAMPLE_CALL_MICROPHONE
    assert {"evenements": scope["bot"].manifest()["evenements"]} == _guide.CALLS["microphone"]["manifest"]
    assert scope["bot"].test_call_microphone(on=True).say is None
    assert scope["bot"].test_call_microphone(on=False).say.sentence.startswith("Je ne vous entends plus")
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert events["call.microphone"]["event"]["microphone"] == {"on": False} and events["call.microphone"]["event"]["at"] == 12.4
    assert "needs neither call.video nor call.camera" in events["call.microphone"]["rules"]
    assert any("no call.speech comes" in rule for rule in _guide.CALLS["microphone"]["rules"])
    assert "raccrocher only" in events["call.microphone"]["rules"] and "call.microphone" in _guide.WIRE["manifest"]["evenements"]
    assert "CallMicrophone" in [cls["name"] for cls in json.loads(_run(["guide", "--json"])[1])["classes"]]


def test_the_models_of_init_do_not_ask_every_new_bot_for_the_microphone():
    for model in (_templates.PYTHON_MORE, _templates.PYTHON_TEST):
        assert "on_call_microphone" not in model and "call.microphone" not in model


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_change_of_microphone(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("@bot.on_call_microphone", "CallMicrophone", "microphone.on", "microphone.at", "bot.test_call_microphone(on=False",
                 "--call-microphone off", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    assert "—" not in text
