"""0.89.0: the caller cuts the assistant off during a call. ``@bot.on_call_interrupted`` receives a ``CallInterrupted``
(``.at``) and returns ``None``, a sentence, or a sentence then ``.hangup()``; the live stream of the call says the
same moment with a frame of type 6 (``Interrupted``), and ``bot.call_stream(interruptible=False)`` keeps the sound
of the server playing. No test here places a call, calls a model or reaches a real network."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Optional

import pytest

import technas
from technas import _guide, _templates, mcp, stream
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, CallInterrupted, Calls, Menu, MenuChoice, Reply, ReplyError, Say, Watched
from technas.functions import EventType, FunctionsError, call_interrupted_event, run_local
from technas.stream import Audio, Camera, Interrupted, Microphone, StreamError, Unknown, Video, connect, decode, encode, replay
from tests.test_call_stream import HEADER, PCM, SECRET, Hub, _frame, _read, _sends
from tests.test_cli_calls import NAME, _call, _run

ROOT = Path(__file__).resolve().parent.parent

INTERRUPTED_BOT = '''from typing import Optional

from technas.bot import Bot, CallInterrupted, CallTurn, Context, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Je note.")


@bot.on_call_interrupted
def cut_off(interrupted: CallInterrupted, ctx: Context) -> Optional[Say]:
    ctx.log("interrupted", interrupted.at)
    if interrupted.at > 60:
        return Say("Je vous laisse, rappelez quand vous voulez.").hangup()
    if interrupted.at > 30:
        return Say("Je vous écoute.")
    return None


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = INTERRUPTED_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _speaking_bot(**options: Any) -> Bot:
    bot = Bot("accueil", **options)
    if options.get("calls") is not Calls.AI:
        bot.on_call_speech(lambda turn: "Je vous écoute.")
    return bot


def _event(**more: Any) -> dict:
    return {"type": "call.interrupted", "call": "3f9a1c0b7e", "at": 12.4, "turn": 3, "elapsed": 12,
            "from": "tc-6f1c", "country": None, "language": "fr", **more}


# ── The names and the object ─────────────────────────────────────────────────────────────────

def test_the_new_names():
    assert technas.__version__ == "0.102.0"
    assert module.CALL_EVENTS == ("call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone",
                                  "call.interrupted", "call.stream_state", "call.end")
    assert "call.interrupted" in module.EVENTS and EventType.CALL_INTERRUPTED.value == "call.interrupted"
    assert "CallInterrupted" in bot_module.__all__ and "call_interrupted_event" in module.__all__
    assert stream.FRAME_INTERRUPTED == 6 and "Interrupted" in stream.__all__ and "FRAME_INTERRUPTED" in stream.__all__


def test_a_call_interrupted_event_becomes_an_object_that_says_when():
    interrupted = CallInterrupted.from_event(_event())
    assert interrupted.at == 12.4 and isinstance(interrupted.at, float)
    assert (interrupted.id, interrupted.turn, interrupted.elapsed, interrupted.sender, interrupted.country,
            interrupted.language) == ("3f9a1c0b7e", 3, 12, "tc-6f1c", None, "fr")
    assert CallInterrupted.from_event({"type": "call.interrupted", "at": 3}).at == 3.0
    assert CallInterrupted.from_event({"at": -1}).at == 0.0 == CallInterrupted.from_event({"at": True}).at
    bare = CallInterrupted.from_event({})                                       # what cannot be read breaks nothing
    assert (bare.at, bare.id, bare.turn, bare.elapsed, bare.sender, bare.usage) == (0.0, "", 1, 0, "", None)
    assert not hasattr(interrupted, "on")                                       # a moment, not a state


# ── The decorator and the manifest ───────────────────────────────────────────────────────────

def test_the_decorator_registers_the_event_and_the_manifest_declares_it():
    bot = _speaking_bot()

    @bot.on_call_interrupted
    def cut_off(interrupted: CallInterrupted) -> None:
        return None

    assert cut_off.__name__ == "cut_off"                                        # the function stays yours
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.interrupted"]
    assert "flux" not in manifest and "interrupted" not in manifest             # nothing else is carried for it
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert "call.interrupted" not in _speaking_bot().manifest()["evenements"]   # no handler, no event
    with pytest.raises(BotError) as caught:
        bot.on_call_interrupted(lambda interrupted: None)
    assert "A bot has ONE @bot.on_call_interrupted (already `cut_off`)" in str(caught.value)


def test_it_needs_neither_the_stream_nor_the_camera_and_goes_with_them_too():
    bot = _speaking_bot()
    bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    bot.on_call_video(every=10)(lambda image: None)
    bot.on_call_camera(lambda camera: None)
    bot.on_call_microphone(lambda microphone: None)
    bot.on_call_interrupted(lambda interrupted: None)
    bot.call_stream(send_audio=True)
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.start", "call.speech", "call.video", "call.camera", "call.microphone",
                                      "call.interrupted", "call.stream"]
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []


def test_in_code_mode_it_needs_the_speech_handler():
    bot = Bot("accueil")
    bot.on_call_interrupted(lambda interrupted: None)
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'accueil' has @bot.on_call_interrupted and no @bot.on_call_speech: nobody would "
                                 "answer the caller. Add @bot.on_call_speech above a function that returns a Say.")


def test_with_our_ai_the_moment_stays_with_your_code():
    bot = Bot("accueil", calls=Calls.AI, timeout=5)
    bot.instructions("Vouvoie toujours.")
    bot.on_call_interrupted(lambda interrupted: Say("Je vous écoute.") if interrupted.at > 5 else None)
    manifest = bot.manifest()
    assert manifest["appels"] == {"mode": "ia"} and manifest["evenements"] == ["call.interrupted"]
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert bot.test_call_interrupted(at=9).say.sentence == "Je vous écoute." and bot.test_call_interrupted().say is None


def test_a_slow_bot_cannot_follow_it_and_a_bot_without_the_handler_says_what_to_add():
    with pytest.raises(BotError) as caught:
        Bot("accueil", timeout=10).on_call_interrupted(lambda interrupted: None)
    assert "timeout=10 and @bot.on_call_interrupted" in str(caught.value)
    with pytest.raises(BotError) as caught:
        _speaking_bot().handle(_event())
    assert str(caught.value) == "The bot 'accueil' received call.interrupted and has no @bot.on_call_interrupted: add one."


# ── What the handler returns ─────────────────────────────────────────────────────────────────

def test_a_handler_that_returns_nothing_says_nothing():
    seen: List[CallInterrupted] = []
    bot = _speaking_bot()
    bot.on_call_interrupted(lambda interrupted: seen.append(interrupted))
    assert bot.handle(_event()) == {}                                           # nothing to say: the call goes on
    assert seen[0].at == 12.4 and seen[0].turn == 3
    watched = bot.test_call_interrupted()
    assert isinstance(watched, Watched) and watched.say is None and watched.wire == {} and watched.state == {}


def test_a_handler_that_counts_says_a_sentence_and_hangs_up():
    bot = _speaking_bot()

    @bot.on_call_interrupted
    def cut_off(interrupted: CallInterrupted, ctx) -> Optional[Say]:
        ctx.state["cut_off"] = ctx.state.get("cut_off", 0) + 1
        if ctx.state["cut_off"] >= 3:
            return Say("Je vous laisse.").hangup()
        if ctx.state["cut_off"] == 2:
            return "Je vous écoute."
        return None

    assert bot.handle(_event()) == {"etat": {"cut_off": 1}}                     # nothing said, the memory travels
    assert bot.handle(_event(state={"cut_off": 1})) == {"dire": "Je vous écoute.", "etat": {"cut_off": 2}}
    assert bot.handle(_event(state={"cut_off": 2})) == {"dire": "Je vous laisse.", "fin": "raccrocher",
                                                        "etat": {"cut_off": 3}}
    first = bot.test_call_interrupted(at=30)
    assert first.say is None and first.state == {"cut_off": 1}
    second = bot.test_call_interrupted(at=35, state=first.state)
    assert second.say.sentence == "Je vous écoute." and not second.say.hangs_up
    third = bot.test_call_interrupted(at=40, state=second.state)
    assert third.say.hangs_up and third.wire == {"dire": "Je vous laisse.", "fin": "raccrocher", "etat": {"cut_off": 3}}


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
def test_what_makes_no_sense_after_the_caller_cuts_in_is_refused(returned, named):
    bot = _speaking_bot()
    bot.on_call_keys(lambda entry: "Oui.")                                      # so that a Menu is not refused for that
    bot.on_call_interrupted(lambda interrupted: returned())
    for play in (lambda: bot.test_call_interrupted(), lambda: bot.handle(_event())):
        with pytest.raises(ReplyError) as caught:
            play()
        assert str(caught.value).startswith(
            f"@bot.on_call_interrupted returned {named}: after the caller cuts the assistant off, the voice says a sentence")
        assert "or the bot returns None and the call goes on" in str(caught.value)


def test_the_other_handlers_keep_their_own_words():
    bot = _speaking_bot()
    bot.on_call_microphone(lambda microphone: Say.silence())
    bot.on_call_camera(lambda camera: Say.silence())
    with pytest.raises(ReplyError) as caught:
        bot.test_call_microphone(on=False)
    assert "after the microphone is muted or opened again" in str(caught.value)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_camera(on=False)
    assert "after the camera goes off or back on" in str(caught.value)


def test_a_reply_or_anything_else_is_refused_as_in_the_other_call_handlers():
    bot = _speaking_bot()
    bot.on_call_interrupted(lambda interrupted: Reply.text("écrit") if interrupted.at else 12)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_interrupted(at=1)
    assert "The handler returned a Reply, and the person is on a call" in str(caught.value)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_interrupted()
    assert "The handler returned a" in str(caught.value) and "return a Say" in str(caught.value)


# ── The local try ────────────────────────────────────────────────────────────────────────────

def test_the_local_try_gives_the_moment_and_its_fields_to_the_handler():
    seen: List[CallInterrupted] = []
    bot = _speaking_bot(language="en")
    bot.on_call_interrupted(lambda interrupted: seen.append(interrupted))
    bot.test_call_interrupted()
    bot.test_call_interrupted(at=42.5, turn=4, call="c1", sender="tc-9", country="TG")
    bot.test_call_interrupted(at=7, elapsed=9)
    assert [(c.at, c.elapsed, c.turn, c.id, c.sender, c.country, c.language) for c in seen] == [
        (0.0, 0, 1, "essai", "22890000000", None, "en"),
        (42.5, 42, 4, "c1", "tc-9", "TG", "en"),
        (7.0, 9, 1, "essai", "22890000000", None, "en")]
    assert all(isinstance(interrupted.at, float) for interrupted in seen)


def test_the_local_try_refuses_what_is_not_a_moment():
    bot = _speaking_bot()
    bot.on_call_interrupted(lambda interrupted: None)
    for wrong, said in ((-1, "at=-1: the seconds since the call started when the caller cut the assistant off, 0 or "
                             "more, e.g. at=12.5."),
                        ("12", "at='12': the seconds since the call started"),
                        (True, "at=True: the seconds since the call started"),
                        (None, "at=None: the seconds since the call started")):
        with pytest.raises(BotError) as caught:
            bot.test_call_interrupted(at=wrong)
        assert said in str(caught.value), str(caught.value)
    with pytest.raises(TypeError):
        bot.test_call_interrupted(12.5)                                         # at=…, by its name


# ── The wire, run_local, the manifest written by hand ─────────────────────────────────────────

def test_the_event_builder_writes_the_wire_of_the_hub():
    assert call_interrupted_event() == {"type": "call.interrupted", "at": 0.0, "from": "22890000000", "turn": 1,
                                        "elapsed": 0}
    event = call_interrupted_event("tc-9", at=12.5, turn=3, state={"a": 1})
    assert event == {"type": "call.interrupted", "at": 12.5, "from": "tc-9", "turn": 3, "elapsed": 12, "state": {"a": 1}}
    assert json.loads(json.dumps(event)) == event and CallInterrupted.from_event(event).at == 12.5
    assert "microphone" not in event and "interrupted" not in event             # no block: the type says it all
    for wrong in (-2, "3", True, None):
        with pytest.raises(FunctionsError) as caught:
            call_interrupted_event(at=wrong)
        assert caught.value.code == "invalid_request"


def test_run_local_plays_the_moment_as_the_server_sends_it(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, call_interrupted_event(at=12.5))
    assert run.ok and run.response == {} and run.logs.strip() == "interrupted 12.5"
    assert run_local(root, call_interrupted_event(at=31)).response == {"dire": "Je vous écoute."}
    assert run_local(root, call_interrupted_event(at=61)).response == {
        "dire": "Je vous laisse, rappelez quand vous voulez.", "fin": "raccrocher"}
    bare = run_local(root, {"type": "call.interrupted", "at": 0.0})             # the try of the developer, as the hub plays it
    assert bare.ok and bare.response == {} and bare.logs.strip() == "interrupted 0.0"
    assert run_local(root, {"type": "call.interrupted"}).ok


def test_a_manifest_with_the_event_is_checked_like_the_hub_checks_it():
    base = {"nom": "accueil", "runtime": "python", "entree": "bot.py", "outils": []}
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.interrupted"]}) == []
    assert module._manifest_defects({**base, "evenements": ["call.interrupted"]}) == [
        "`evenements` lists \"call.interrupted\" without \"call.speech\": nobody would answer what the caller says. Add "
        "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI (our AI answers, your code "
        "is told when the caller cuts the assistant off)"]
    assert module._manifest_defects({**base, "evenements": ["call.interrupted"], "consignes": "Vouvoie.",
                                     "appels": {"mode": "ia"}}) == []
    told = module._manifest_defects({**base, "evenements": ["call.speech", "call.interrupted"], "interrupted": {}})
    assert len(told) == 1 and told[0].startswith("`interrupted` is not a key of technas.json")


# ── bot.call_stream(interruptible=…) ─────────────────────────────────────────────────────────

def _stream_bot(**asked: Any) -> Bot:
    bot = _speaking_bot()
    bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    bot.call_stream(**asked)
    return bot


def test_interruptible_false_writes_coupure_false_in_the_manifest():
    manifest = _stream_bot(send_audio=True, interruptible=False).manifest()
    assert manifest["flux"] == {"audio": True, "video": False, "images_par_s": 5,
                                "entrant": {"audio": True, "video": False, "coupure": False}}
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    both = _stream_bot(audio=False, send_audio=True, send_video=True, interruptible=False).manifest()
    assert both["flux"]["entrant"] == {"audio": True, "video": True, "coupure": False}
    assert module._manifest_defects({**both, "entree": "bot.py"}) == []


@pytest.mark.parametrize("asked", [
    {}, {"video": True, "fps": 10}, {"send_audio": True}, {"audio": False, "send_audio": True},
    {"send_audio": True, "send_video": True}, {"send_video": True},
    {"announce": "Cet appel est écouté par notre assistant."},
])
def test_interruptible_true_or_left_out_changes_no_byte_of_the_manifest(asked):
    left_out = json.dumps(_stream_bot(**asked).manifest(), ensure_ascii=False)
    written = json.dumps(_stream_bot(**asked, interruptible=True).manifest(), ensure_ascii=False)
    assert written == left_out and "coupure" not in left_out


def test_the_manifest_of_before_is_still_the_same():
    # What 0.88.0 wrote for these two bots, key for key and in this order.
    assert _stream_bot(send_audio=True).manifest()["flux"] == {
        "audio": True, "video": False, "images_par_s": 5, "entrant": {"audio": True, "video": False}}
    assert list(_stream_bot(send_audio=True).manifest()["flux"]["entrant"]) == ["audio", "video"]
    assert _stream_bot().manifest()["flux"] == {"audio": True, "video": False, "images_par_s": 5}


@pytest.mark.parametrize("asked", [
    {"interruptible": False}, {"interruptible": False, "send_video": True}, {"interruptible": False, "video": True},
    {"interruptible": False, "audio": False, "send_video": True},
])
def test_interruptible_false_without_send_audio_is_refused(asked):
    with pytest.raises(BotError) as caught:
        _speaking_bot().call_stream(**asked)
    assert str(caught.value) == (
        "bot.call_stream(interruptible=False) without send_audio=True: it keeps the sound YOUR server sends playing "
        "when the caller cuts in, and this bot sends none. Write bot.call_stream(send_audio=True, "
        "interruptible=False), or leave interruptible out.")


@pytest.mark.parametrize("wrong", [0, 1, None, "non", "False"])
def test_interruptible_is_true_or_false(wrong):
    with pytest.raises(BotError) as caught:
        _speaking_bot().call_stream(send_audio=True, interruptible=wrong)
    assert str(caught.value).startswith(f"bot.call_stream(interruptible=…): True or False, received {wrong!r}.")


def test_a_manifest_written_by_hand_is_checked_for_coupure():
    base = {"nom": "accueil", "runtime": "python", "entree": "bot.py", "outils": [],
            "evenements": ["call.start", "call.speech", "call.stream"]}

    def flux(**incoming: Any) -> List[str]:
        return module._manifest_defects({**base, "flux": {"audio": True, "video": False, "images_par_s": 5,
                                                          "entrant": incoming}})

    assert flux(audio=True, video=False, coupure=False) == []
    assert flux(audio=True, video=False, coupure=True) == []                    # the hub takes it; the SDK never writes it
    for wrong in ("non", 0, None):
        told = flux(audio=True, video=False, coupure=wrong)
        assert len(told) == 1 and told[0].startswith(
            "`flux.entrant` is {\"audio\": true or false, \"video\": true or false, \"coupure\": true or false}")
    told = flux(audio=True, couper=False)                                       # a key the hub does not know
    assert len(told) == 1 and told[0].startswith("`flux.entrant` is {")
    told = flux(audio=False, video=True, coupure=False)
    assert told == ["`flux.entrant.coupure` is false without \"audio\": true in `flux.entrant`: it keeps the sound "
                    "your server sends playing when the caller cuts in, and this bot sends none. Write "
                    "bot.call_stream(send_audio=True, interruptible=False)"]
    assert flux(coupure=False) == told


def test_check_says_that_the_sound_of_the_server_keeps_playing(tmp_path):
    source = INTERRUPTED_BOT.replace("handle = bot.handle", '''@bot.on_call_start
def greet(call, ctx: Context) -> Say:
    return Say("Bonjour, je vous écoute.")


bot.call_stream(send_audio=True, interruptible=False)
handle = bot.handle''')
    code, out, _, _ = _run(["check", str(_folder(tmp_path, source))])
    assert code == 0
    assert "your server may send sound into each call (call_stream), and its sound keeps playing when the caller " \
           "cuts in (interruptible=False)" in " ".join(out.split())
    (tmp_path / "y").mkdir()
    code, out, _, _ = _run(["check", str(_folder(tmp_path / "y", source.replace(", interruptible=False", "")))])
    assert code == 0 and "your server may send sound into each call (call_stream)" in " ".join(out.split())
    assert "interruptible" not in out


# ── The command ──────────────────────────────────────────────────────────────────────────────

def _lines(out: str) -> List[str]:
    return [line.rstrip() for line in out.splitlines()]


def test_run_plays_the_caller_cutting_the_assistant_off(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--call-interrupted"])
    assert (code, err, seen) == (0, "", [])
    assert _lines(out)[:2] == ["Caller › cuts the assistant off at 0 s", "      nothing said: the call goes on"]
    code, out, _, _ = _run(["run", str(root), "--call-interrupted", "--interrupted-at", "31.5"])
    assert code == 0 and _lines(out)[:2] == ["Caller › cuts the assistant off at 31.5 s", "Bot (voice) › Je vous écoute."]
    code, out, _, _ = _run(["run", str(root), "--call-interrupted", "--interrupted-at", "61.5"])
    assert code == 0 and _lines(out)[1] == "Bot (voice) › Je vous laisse, rappelez quand vous voulez."
    assert "hangs up" in _lines(out)[2]
    played = json.loads(_run(["run", str(root), "--call-interrupted", "--json"])[1])
    assert played["response"] == {} and played["logs"].strip() == "interrupted 0.0"


@pytest.mark.parametrize("argv, said", [
    (["--call-interrupted", "on"], "too many arguments"),
    (["--message", "42", "--interrupted-at", "3"], "--interrupted-at goes with --call-interrupted"),
    (["--call-microphone", "off", "--interrupted-at", "3"], "--interrupted-at goes with --call-interrupted"),
    (["--call-interrupted", "--microphone-at", "3"], "--microphone-at goes with --call-microphone"),
    (["--call-interrupted", "--interrupted-at", "-3"], "--call-interrupted: at=-3.0: the seconds since the call started"),
    (["--call-interrupted", "--interrupted-at", "bientôt"], "invalid float value"),
    (["--call-interrupted", "--interrupted-at"], "expected one argument"),
    (["--call-interrupted", "--call-speech", "Allô"], "say what to play"),
])
def test_run_refuses_a_wrong_moment(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_check_says_that_the_code_is_told(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0
    assert ("your code answers each turn (on_call_speech); your code is told when the caller cuts the assistant off "
            "(on_call_interrupted)") in " ".join(out.split())
    (tmp_path / "y").mkdir()
    without = _folder(tmp_path / "y", INTERRUPTED_BOT.split("@bot.on_call_interrupted")[0] + "handle = bot.handle\n")
    out = _run(["check", str(without)])[1]
    assert "your code answers each turn (on_call_speech)\n" in out and "on_call_interrupted" not in out


def test_invoke_sends_the_moment_to_the_version_in_service():
    code, out, _, seen = _run(["invoke", NAME, "--call-interrupted", "--interrupted-at", "12.5", "--sender", "22891111111"])
    assert code == 0 and seen[0].url.path == f"/v1/functions/{NAME}/invoke"
    assert json.loads(seen[0].content)["event"] == {
        "type": "call.interrupted", "at": 12.5, "from": "22891111111", "turn": 1, "elapsed": 12}
    assert _lines(out)[0] == "Caller › cuts the assistant off at 12.5 s"
    _, _, _, seen = _run(["invoke", NAME, "--call-interrupted"])
    assert json.loads(seen[0].content)["event"] == {
        "type": "call.interrupted", "at": 0.0, "from": "22890000000", "turn": 1, "elapsed": 0}


def test_the_help_and_the_mcp_server_know_the_moment(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--call-interrupted" in helped and "--interrupted-at SECONDS" in helped, command
        assert f"technas {command} my_bot --call-interrupted" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"call_interrupted", "interrupted_at"} <= set(tools[name].properties)
        assert "`call_interrupted`" in tools[name].description
        assert tools[name].properties["call_interrupted"]["type"] == "boolean"
    arguments = {"directory": str(_folder(tmp_path)), "call_interrupted": True, "interrupted_at": 61}
    text, failed = _call("technas_run", arguments)
    assert not failed and json.loads(text)["response"] == {"dire": "Je vous laisse, rappelez quand vous voulez.",
                                                           "fin": "raccrocher"}
    text, failed = _call("technas_run", {"directory": arguments["directory"], "call_interrupted": True})
    assert not failed and json.loads(text)["response"] == {}
    text, failed = _call("technas_run", {**arguments, "interrupted_at": "61"})
    assert failed and "`interrupted_at` is a number of seconds." in text
    text, failed = _call("technas_run", {**arguments, "call_interrupted": "yes"})
    assert failed and "`call_interrupted` is true or false." in text
    text, failed = _call("technas_run", {"directory": arguments["directory"], "call_interrupted": False,
                                         "message": "42", "interrupted_at": 3})
    assert failed and "--interrupted-at goes with --call-interrupted" in text


# ── The moment in the live stream of a call (technas.stream) ─────────────────────────────────

def test_a_frame_of_type_6_says_that_the_caller_cut_the_assistant_off():
    assert decode(b"\x06\x00\x00\x30\x39") == Interrupted(12345)                # 5 bytes: the header alone
    assert decode(b"\x06\xff\xff\xff\xff") == Interrupted(4294967295)
    assert decode(bytearray(b"\x06\x00\x00\x00\x07")) == Interrupted(7) == decode(memoryview(b"\x06\x00\x00\x00\x07"))
    assert encode(Interrupted(8)) == b"\x06\x00\x00\x00\x08" and len(encode(Interrupted(8))) == stream.HEADER_BYTES
    assert decode(encode(Interrupted(7))) == Interrupted(7)
    assert repr(Interrupted(3)) == "Interrupted(at_ms=3)" and Interrupted() == Interrupted(0)
    assert decode(b"\x05\x00\x00\x00\x07\x01") != decode(b"\x06\x00\x00\x00\x07")      # the microphone is not this


def test_a_payload_a_newer_technas_would_add_is_ignored():
    for payload in (b"\x01", b"\x00", b"later", bytes(640)):
        assert decode(b"\x06\x00\x00\x00\x09" + payload) == Interrupted(9)
    assert encode(decode(b"\x06\x00\x00\x00\x09later")) == b"\x06\x00\x00\x00\x09"      # and never written back


def test_a_type_not_known_yet_is_still_unknown_and_skipped_without_closing():
    assert decode(b"\x07\x00\x00\x00\x09") == Unknown(7, b"", 9)
    assert decode(b"\x08\x00\x00\x00\x09xyz") == Unknown(8, b"xyz", 9)

    async def play():
        sent = [HEADER, _frame(7, 5), _frame(1, 20, PCM), _frame(9, 30, b"later"), _frame(6, 40), _frame(1, 60, PCM),
                _frame(0, 80)]
        async with Hub(_sends(*sent)) as hub:
            return await _read(hub.url, SECRET)

    frames, reading = asyncio.run(play())
    assert frames == [Audio(PCM, 20), Interrupted(40), Audio(PCM, 60)] and reading.ended is True


def test_encode_refuses_an_instant_that_is_not_one():
    for wrong in (-1, 1.5, True, 4294967296):
        with pytest.raises(StreamError) as refused:
            encode(Interrupted(wrong))                                          # type: ignore[arg-type]
        assert refused.value.code == "invalid_frame"


def test_the_reader_yields_each_moment_and_goes_on():
    async def play():
        # As Technas sends it: a moment each time, with a payload one day, among the sound and the states.
        sent = [HEADER, _frame(5, 0, b"\x01"), _frame(1, 20, PCM), _frame(6, 300), _frame(1, 320, PCM),
                _frame(6, 900, b"\x01"), _frame(6, 900), _frame(0, 940)]
        async with Hub(_sends(*sent)) as hub:
            return await _read(hub.url, SECRET)

    frames, reading = asyncio.run(play())
    assert frames == [Microphone(True, 0), Audio(PCM, 20), Interrupted(300), Audio(PCM, 320), Interrupted(900),
                      Interrupted(900)]
    assert reading.ended is True


async def _replayed(**asked: Any):
    asked.setdefault("seconds", 0.5)
    async with replay(speed=0, **asked) as played:
        frames = []
        async with connect(played.url, played.secret) as reading:
            async for frame in reading:
                frames.append(frame)
        return frames, played


def test_replay_sends_the_moment_among_the_sound():
    frames, played = asyncio.run(_replayed(interrupted_at=0.2))
    assert [frame for frame in frames if isinstance(frame, Interrupted)] == [Interrupted(200)]
    order = [type(frame).__name__ for frame in frames]
    assert order.index("Interrupted") == 10 and order[9] == order[11] == "Audio"       # after the sound of 200 ms
    assert played.audio_frames == 25                                            # the sound of the caller goes on
    # Several, in any order, a whole number or not, the very start and the very end.
    frames, _ = asyncio.run(_replayed(interrupted_at=[0.4, 0, 0.25, 0.5]))
    assert [frame.at_ms for frame in frames if isinstance(frame, Interrupted)] == [0, 250, 400, 500]
    assert frames[0] == Interrupted(0) and frames[-1] == Interrupted(500)
    frames, _ = asyncio.run(_replayed(interrupted_at=(0.1, 0.1)))
    assert [frame for frame in frames if isinstance(frame, Interrupted)] == [Interrupted(100), Interrupted(100)]
    # Without it, nothing changes: no frame of that type at all.
    frames, played = asyncio.run(_replayed())
    assert not any(isinstance(frame, Interrupted) for frame in frames) and played.audio_frames == 25


def test_replay_sends_the_moment_without_the_sound_of_the_caller_too():
    frames, _ = asyncio.run(_replayed(audio=False, send_audio=True, interrupted_at=0.3))
    assert frames == [Interrupted(300)]                                         # a server that only talks is told
    frames, _ = asyncio.run(_replayed(audio=False, video=True, fps=10, interrupted_at=0.2, camera_off=(0.1, 0.2)))
    assert [frame for frame in frames if isinstance(frame, (Camera, Interrupted))] == [
        Camera(False, 100), Camera(True, 200), Interrupted(200)]
    assert [frame.at_ms for frame in frames if isinstance(frame, Video)] == [0, 200, 300, 400]
    # With the microphone: muted from 200 to 400 ms, cut off at 300 ms; no sound in between, the moment still comes.
    frames, _ = asyncio.run(_replayed(microphone_off=(0.2, 0.4), interrupted_at=0.3))
    kept = [frame for frame in frames if not isinstance(frame, Audio)]
    assert kept == [Microphone(False, 200), Interrupted(300), Microphone(True, 400)]


def test_each_reader_of_a_replay_is_told_once_at_the_instant_asked():
    async def play():
        async with replay(seconds=0.2, speed=0, interrupted_at=0.1) as played:
            seen = []
            for _ in range(2):
                async with connect(played.url, played.secret) as reading:
                    seen.append([frame async for frame in reading if isinstance(frame, Interrupted)])
            return seen

    # A replay starts again for each reader; nothing is said at the connection, as for a moment (not a state).
    assert asyncio.run(play()) == [[Interrupted(100)], [Interrupted(100)]]


@pytest.mark.parametrize("asked", [
    {"interrupted_at": -1}, {"interrupted_at": 3}, {"interrupted_at": (0.1, 3)}, {"interrupted_at": ()},
    {"interrupted_at": []}, {"interrupted_at": "0.2"}, {"interrupted_at": True}, {"interrupted_at": (0.1, None)},
    {"interrupted_at": (0.1, "0.2")}, {"interrupted_at": {"at": 0.2}},
])
def test_replay_refuses_a_wrong_interrupted_at(asked):
    async def play():
        async with replay(seconds=0.5, **asked):
            pass

    with pytest.raises(StreamError) as refused:
        asyncio.run(play())
    assert refused.value.code == "invalid_request"
    assert refused.value.message == ("replay(interrupted_at=2.5): the seconds the caller cuts the assistant off, one "
                                     "number or several (interrupted_at=(1, 2.5)), each from 0 to the length of the "
                                     "stream (0.5 s).")


def test_a_server_cannot_send_the_moment_it_only_reads_it():
    public = [name for name in dir(stream.Stream) if not name.startswith("_")]
    assert not any("interrupt" in name for name in public)
    assert sorted(name for name in public if name.startswith("send") or name == "flush") == [
        "flush", "send_audio", "send_video"]

    async def play():
        async with replay(audio=False, send_audio=True, seconds=0.3) as played:
            async with connect(played.url, played.secret) as reading:
                await reading.open()
                await reading._send(stream.FRAME_INTERRUPTED, b"")              # forced past the SDK: Technas ignores it
                await reading.flush()
                async for _ in reading:
                    pass
            return played

    played = asyncio.run(play())
    assert (played.received_ignored, played.received_flushes, played.received_audio_frames) == (1, 1, 0)


def test_the_reader_and_the_sender_of_the_guide_tell_the_moment():
    assert "isinstance(frame, Interrupted)" in _guide.EXAMPLE_STREAM_READER
    assert "from technas.stream import Audio, Camera, Interrupted, Microphone, Video, connect" in _guide.EXAMPLE_STREAM_READER
    compile(_guide.EXAMPLE_STREAM_READER, "guide", "exec")
    compile(_guide.EXAMPLE_STREAM_SENDER, "guide", "exec")
    assert "Interrupted frame" in _guide.EXAMPLE_STREAM_SENDER and "interruptible=False" in _guide.EXAMPLE_STREAM_SENDER
    rules = " ".join(_guide.CALLS["stream"]["rules"])
    for said in ("Interrupted(at_ms)", "interruptible=True", "It is a moment, not a state", "never during the announcement",
                 "has already dropped the sound your server sent", "stop sending the rest of your sentence",
                 "bot.call_stream(send_audio=True, interruptible=False)", "The Interrupted frame still comes",
                 "stream.flush() still drops it", "interruptible=False without send_audio=True is refused",
                 "flux.entrant.coupure: false"):
        assert said in rules, said
    assert "Technas tells your server none of this" not in rules                # it now tells one of the three
    assert "6 the caller cut the assistant off (no payload)" in _guide.CALLS["stream"]["frame"]
    assert "1 the sound, 2 an image, 4 a flush (no payload)" in _guide.CALLS["stream"]["frame"]     # what a server sends


# ── The guide, the models, the docs ──────────────────────────────────────────────────────────

def test_the_guide_tells_the_moment():
    handlers = {handler["decorator"]: handler for handler in _guide.CALLS["handlers"]}
    interrupted = handlers["@bot.on_call_interrupted"]
    assert interrupted["receives"] == "a CallInterrupted" and interrupted["returns"] == "None, a Say or a str"
    for said in ("by speaking over it or with a key", "interrupted.at", "not a turn of the conversation",
                 "a moment, not a state", "Say(…).hangup()", "neither the camera nor bot.call_stream"):
        assert said in interrupted["note"], said
    assert "technas run my_bot --call-interrupted --interrupted-at 12.5" in _guide.CALLS["try"]
    assert "bot.test_call_interrupted(at=12.5)" in _guide.CALLS["try"]
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_INTERRUPTED, "guide", "exec"), scope)
    assert _guide.CALLS["interrupted"]["example"] == _guide.EXAMPLE_CALL_INTERRUPTED
    assert {"evenements": scope["bot"].manifest()["evenements"]} == _guide.CALLS["interrupted"]["manifest"]
    watched = scope["bot"].test_call_interrupted(at=12.5)
    assert watched.say is None and watched.state == {"cut_off": 1} and watched.logs == ("call essai cut off at 12.5",)
    assert scope["bot"].test_call_speech("Bonjour", state={"cut_off": 3}).say.sentence == "Je note."
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    wire = events["call.interrupted"]
    assert wire["event"]["at"] == 12.4 and "microphone" not in wire["event"] and wire["event"]["turn"] == 4
    assert "needs neither call.stream nor call.video" in wire["rules"] and "raccrocher only" in wire["rules"]
    assert CallInterrupted.from_event(wire["event"]).at == 12.4
    assert any("Never during the announcement" in rule for rule in _guide.CALLS["interrupted"]["rules"])
    assert "call.interrupted" in _guide.WIRE["manifest"]["evenements"]
    assert any("@bot.on_call_interrupted too" in rule for rule in _guide.CALLS["modes"]["rules"])
    guide = json.loads(_run(["guide", "--json"])[1])
    assert "CallInterrupted" in [cls["name"] for cls in guide["classes"]]
    assert guide["calls"]["interrupted"]["manifest"] == {"evenements": ["call.speech", "call.interrupted"]}
    text = _run(["guide"])[1]
    assert "@bot.on_call_interrupted receives a CallInterrupted, returns None, a Say or a str." in text
    assert "—" not in text


def test_the_models_of_init_do_not_ask_every_new_bot_for_it():
    for model in (_templates.PYTHON_MORE, _templates.PYTHON_TEST):
        assert "on_call_interrupted" not in model and "call.interrupted" not in model and "interruptible" not in model


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_moment(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("@bot.on_call_interrupted", "CallInterrupted", "interrupted.at", "bot.test_call_interrupted(at=12.5)",
                 "--call-interrupted --interrupted-at 12.5", "Interrupted(at_ms)", "interruptible=False",
                 "replay(interrupted_at=2.5)", "(0.89.0", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    assert "—" not in text


def test_the_changelog_tells_the_version():
    top = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## 0.89.0\n", 1)[1].split("\n## ", 1)[0]
    for said in ("Interrupted(at_ms)", "FRAME_INTERRUPTED", "interruptible=True", "flux.entrant.coupure: false",
                 "@bot.on_call_interrupted", "CallInterrupted", "bot.test_call_interrupted(at=12.5)",
                 "call_interrupted_event(at=12.5)", "--call-interrupted [--interrupted-at 12.5]",
                 "replay(..., interrupted_at=2.5)", "A reader of 0.88.0 or before skips a frame of type 6"):
        assert said in top, said
