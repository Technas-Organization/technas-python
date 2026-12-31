"""0.79.0: the images of the camera during a video call. ``@bot.on_call_video`` receives a ``CallVideo`` (``.data``
the bytes of a JPEG, ``.width``, ``.height``, ``.at``) every ``every`` seconds and returns ``None``, a sentence, or a
sentence then ``.hangup()``. No test here places a call, opens a camera, calls a model or reaches a real network:
the images are a few bytes written by hand."""

from __future__ import annotations

import base64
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
from technas.bot import Bot, BotError, Calls, CallVideo, Menu, MenuChoice, Reply, ReplyError, Say, Watched
from technas.functions import EventType, FunctionsError, call_video_event, run_local
from tests.test_cli_calls import NAME, _call, _run


def _jpeg(width: int = 640, height: int = 480, body: bytes = b"\x11" * 24) -> bytes:
    """The smallest file that says it is a JPEG of this size: a header, a start of frame, ``body``, an end."""
    frame = b"\xff\xc0" + (17).to_bytes(2, "big") + b"\x08" + height.to_bytes(2, "big") + width.to_bytes(2, "big") \
        + b"\x03\x01\x11\x00\x02\x11\x01\x03\x11\x01"
    return b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00" + frame + body + b"\xff\xd9"


FACE = _jpeg()
ENCODED = base64.b64encode(FACE).decode("ascii")

VIDEO_BOT = '''from typing import Optional

from technas.bot import Bot, CallTurn, CallVideo, Context, Say

bot = Bot("surveillant", fallback="Un instant, je vous passe quelqu'un.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Le test continue.")


@bot.on_call_video(every=10)
def watch(image: CallVideo, ctx: Context) -> Optional[Say]:
    ctx.log("image", len(image.data), image.width, image.height, image.at)
    if image.width < 100:
        return Say("Le test s'arrête ici.").hangup()
    if image.at > 60:
        return Say("Merci de regarder votre écran.")
    return None


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = VIDEO_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _picture(tmp_path: Path, data: bytes = FACE, name: str = "face.jpg") -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def _speaking_bot(**options: Any) -> Bot:
    bot = Bot("surveillant", **options)
    if options.get("calls") is not Calls.AI:
        bot.on_call_speech(lambda turn: "Je vous écoute.")
    return bot


def _event(**more: Any) -> dict:
    return {"type": "call.video", "call": "3f9a1c0b7e", "image": {"data": ENCODED, "mime": "image/jpeg", "width": 640,
                                                                   "height": 480},
            "at": 12.4, "turn": 3, "elapsed": 12, "from": "tc-6f1c", "country": None, "language": "fr", **more}


# ── The names and the object ─────────────────────────────────────────────────────────────────

def test_the_new_names_and_the_limits():
    assert module.CALL_EVENTS == ("call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone", "call.interrupted", "call.stream_state", "call.end")
    assert "call.video" in module.EVENTS and EventType.CALL_VIDEO.value == "call.video"
    assert (bot_module.MIN_VIDEO_EVERY, bot_module.MAX_VIDEO_EVERY, bot_module.VIDEO_EVERY) == (1, 60, 5)
    assert (module.MIN_VIDEO_EVERY, module.MAX_VIDEO_EVERY) == (bot_module.MIN_VIDEO_EVERY, bot_module.MAX_VIDEO_EVERY)
    assert {"CallVideo", "Watched", "MIN_VIDEO_EVERY", "MAX_VIDEO_EVERY", "VIDEO_EVERY"} <= set(bot_module.__all__)
    assert "call_video_event" in module.__all__ and tuple(map(int, technas.__version__.split("."))) >= (0, 79, 0)


def test_a_call_video_event_becomes_an_object_with_the_bytes_of_the_image():
    image = CallVideo.from_event(_event())
    assert image.data == FACE and isinstance(image.data, bytes)
    assert (image.mime, image.width, image.height, image.at) == ("image/jpeg", 640, 480, 12.4)
    assert (image.id, image.turn, image.elapsed, image.sender, image.country, image.language) == (
        "3f9a1c0b7e", 3, 12, "tc-6f1c", None, "fr")
    assert CallVideo.from_event({"type": "call.video", "image": {"data": ENCODED}, "at": 3}).at == 3.0
    # An image that cannot be read is no image: the handler sees b"", nothing breaks.
    for unread in ({}, {"image": None}, {"image": {"data": "pas du base64 !"}}, {"image": {"data": 12}}, {"image": "x"}):
        empty = CallVideo.from_event(unread)
        assert (empty.data, empty.width, empty.height, empty.at, empty.mime) == (b"", 0, 0, 0.0, "image/jpeg")
    assert CallVideo.from_event({"at": -1}).at == 0.0 == CallVideo.from_event({"at": True}).at


def test_the_image_is_never_in_a_repr_nor_in_a_log():
    image = CallVideo.from_event(_event())
    for shown in (repr(image), str(image), f"{image}", repr([image]), repr({"image": image})):
        assert ENCODED not in shown and ENCODED[:24] not in shown and "\\xff\\xd8" not in shown and "JFIF" not in shown
        assert f"data=<{len(FACE):,} bytes hidden>" in shown and "width=640" in shown and "at=12.4" in shown
    bot = _speaking_bot()
    bot.on_call_video(lambda image, ctx: ctx.log("seen", image) or None)
    watched = bot.test_call_video(FACE, at=12.4)
    assert len(watched.logs) == 1 and watched.logs[0].startswith("seen CallVideo(data=<")
    for shown in (watched.logs[0], repr(watched), json.dumps(watched.wire), json.dumps(watched.state)):
        assert ENCODED[:24] not in shown and "JFIF" not in shown
    quiet = _speaking_bot()
    quiet.on_call_video(lambda image: None)
    assert quiet.test_call_video(FACE).logs == ()                              # the SDK logs nothing by itself


# ── The decorator and the manifest ───────────────────────────────────────────────────────────

def test_the_decorator_registers_the_event_and_the_manifest_declares_it():
    bot = _speaking_bot()

    @bot.on_call_video
    def watch(image: CallVideo) -> None:
        return None

    assert watch.__name__ == "watch"                                           # the function stays yours
    manifest = bot.manifest()
    assert manifest["evenements"] == ["call.speech", "call.video"]
    assert "camera" not in manifest                                            # nothing set: an image every 5 seconds
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert "call.video" not in _speaking_bot().manifest()["evenements"]        # no handler, no event
    with pytest.raises(BotError) as caught:
        bot.on_call_video(lambda image: None)
    assert "A bot has ONE @bot.on_call_video (already `watch`)" in str(caught.value)


@pytest.mark.parametrize("every", [1, 5, 10, 60])
def test_every_is_written_in_the_manifest_when_the_bot_sets_it(every):
    bot = _speaking_bot()

    @bot.on_call_video(every=every)
    def watch(image: CallVideo) -> Optional[Say]:
        return None

    manifest = bot.manifest()
    assert manifest["camera"] == {"intervalle_s": every} and manifest["evenements"] == ["call.speech", "call.video"]
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert bot.test_call_video(FACE).say is None                               # the handler is the one declared


def test_empty_parentheses_are_the_default():
    bot = _speaking_bot()
    bot.on_call_video()(lambda image: None)
    assert "camera" not in bot.manifest() and "call.video" in bot.manifest()["evenements"]


@pytest.mark.parametrize("every", [0, 61, -5, 600, True, 2.5, "5"])
def test_every_out_of_bounds_is_refused_when_declared(every):
    bot = _speaking_bot()
    with pytest.raises(BotError) as caught:
        bot.on_call_video(every=every)
    assert str(caught.value) == (f"@bot.on_call_video(every={every!r}): every is a whole number of seconds between two "
                                 "images, from 1 to 60 (5 when you set nothing), e.g. @bot.on_call_video(every=5).")
    assert "call.video" not in bot.manifest()["evenements"] and "camera" not in bot.manifest()     # nothing was declared
    with pytest.raises(BotError) as caught:
        bot.on_call_video(5)
    assert "@bot.on_call_video(every=5)" in str(caught.value)


def test_in_code_mode_the_images_need_the_speech_handler():
    bot = Bot("surveillant")
    bot.on_call_video(lambda image: None)
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'surveillant' has @bot.on_call_video and no @bot.on_call_speech: nobody would "
                                 "answer the caller. Add @bot.on_call_speech above a function that returns a Say.")


def test_with_our_ai_the_images_stay_with_your_code():
    bot = Bot("surveillant", calls=Calls.AI, timeout=5)
    bot.instructions("Vouvoie toujours.")
    bot.on_call_video(every=3)(lambda image: Say("Regardez l'écran.") if image.at > 10 else None)
    manifest = bot.manifest()
    assert manifest["appels"] == {"mode": "ia"} and manifest["evenements"] == ["call.video"]
    assert manifest["camera"] == {"intervalle_s": 3}
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert bot.test_call_video(FACE, at=11).say.sentence == "Regardez l'écran." and bot.test_call_video(FACE).say is None


def test_a_slow_bot_cannot_watch_and_a_bot_without_the_handler_says_what_to_add():
    with pytest.raises(BotError) as caught:
        Bot("surveillant", timeout=10).on_call_video(lambda image: None)
    assert "timeout=10 and @bot.on_call_video" in str(caught.value)
    with pytest.raises(BotError) as caught:
        _speaking_bot().handle(_event())
    assert str(caught.value) == "The bot 'surveillant' received call.video and has no @bot.on_call_video: add one."


# ── What the handler returns ─────────────────────────────────────────────────────────────────

def test_a_handler_that_returns_nothing_says_nothing():
    seen: List[CallVideo] = []
    bot = _speaking_bot()
    bot.on_call_video(lambda image: seen.append(image))
    assert bot.handle(_event()) == {}                                          # nothing to say: the call goes on
    assert seen[0].data == FACE and seen[0].at == 12.4
    watched = bot.test_call_video(FACE)
    assert isinstance(watched, Watched) and watched.say is None and watched.wire == {} and watched.state == {}


def test_a_handler_that_says_a_sentence_and_one_that_hangs_up():
    bot = _speaking_bot()

    @bot.on_call_video
    def watch(image: CallVideo, ctx) -> Optional[Say]:
        ctx.state["images"] = ctx.state.get("images", 0) + 1
        if image.at >= 60:
            return Say("Le test s'arrête ici.").hangup()
        return "Merci de regarder votre écran." if image.at >= 30 else None

    assert bot.handle(_event(at=30)) == {"dire": "Merci de regarder votre écran.", "etat": {"images": 1}}
    assert bot.handle(_event(at=61.5)) == {"dire": "Le test s'arrête ici.", "fin": "raccrocher", "etat": {"images": 1}}
    said = bot.test_call_video(FACE, at=30)
    assert said.say.sentence == "Merci de regarder votre écran." and not said.say.hangs_up and said.state == {"images": 1}
    ended = bot.test_call_video(FACE, at=61.5, state=said.state)
    assert ended.say.hangs_up and ended.wire == {"dire": "Le test s'arrête ici.", "fin": "raccrocher", "etat": {"images": 2}}
    quiet = bot.test_call_video(FACE, at=1, state=ended.state)
    assert quiet.say is None and quiet.wire == {"etat": {"images": 3}}         # the memory still travels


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
def test_what_makes_no_sense_after_an_image_is_refused(returned, named):
    bot = _speaking_bot()
    bot.on_call_keys(lambda entry: "Oui.")                                     # so that a Menu is not refused for that
    bot.on_call_video(lambda image: returned())
    for play in (lambda: bot.test_call_video(FACE), lambda: bot.handle(_event())):
        with pytest.raises(ReplyError) as caught:
            play()
        assert str(caught.value).startswith(f"@bot.on_call_video returned {named}: after an image, the voice says a sentence")
        assert "or the bot returns None and the call goes on" in str(caught.value)


def test_a_reply_or_anything_else_is_refused_as_in_the_other_call_handlers():
    bot = _speaking_bot()
    bot.on_call_video(lambda image: Reply.text("écrit") if image.at else 12)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_video(FACE, at=1)
    assert "The handler returned a Reply, and the person is on a call" in str(caught.value)
    with pytest.raises(ReplyError) as caught:
        bot.test_call_video(FACE)
    assert "The handler returned a" in str(caught.value) and "return a Say" in str(caught.value)


# ── The local try ────────────────────────────────────────────────────────────────────────────

def test_the_local_try_gives_the_image_and_its_fields_to_the_handler(tmp_path):
    seen: List[CallVideo] = []
    bot = _speaking_bot(language="en")
    bot.on_call_video(lambda image: seen.append(image))
    bot.test_call_video(FACE)
    bot.test_call_video(_picture(tmp_path, _jpeg(1280, 720)), at=42.5, turn=4, call="c1", sender="tc-9", country="TG")
    bot.test_call_video(str(_picture(tmp_path, name="other.jpg")), at=7, elapsed=9, width=320, height=240)
    bot.test_call_video(bytearray(b"\xff\xd8\xff\xd9"))                        # a JPEG that does not say its size
    assert [(i.data, i.mime, i.width, i.height, i.at, i.elapsed, i.turn, i.id, i.sender, i.country, i.language)
            for i in seen] == [
        (FACE, "image/jpeg", 640, 480, 0.0, 0, 1, "essai", "22890000000", None, "en"),
        (_jpeg(1280, 720), "image/jpeg", 1280, 720, 42.5, 42, 4, "c1", "tc-9", "TG", "en"),
        (FACE, "image/jpeg", 320, 240, 7.0, 9, 1, "essai", "22890000000", None, "en"),
        (b"\xff\xd8\xff\xd9", "image/jpeg", 0, 0, 0.0, 0, 1, "essai", "22890000000", None, "en")]
    assert all(isinstance(image.data, bytes) and isinstance(image.at, float) for image in seen)


def test_the_local_try_refuses_what_is_not_an_image_of_a_camera(tmp_path):
    bot = _speaking_bot()
    bot.on_call_video(lambda image: None)
    for wrong, options, said in (
            (b"GIF89a", {}, "An image of the camera is a JPEG"), (ENCODED.encode(), {}, "An image of the camera is a JPEG"),
            (None, {}, "An image of the camera is a JPEG"), (12, {}, "An image of the camera is a JPEG"),
            (tmp_path / "absent.jpg", {}, "absent.jpg is not a file of this machine"),
            (_picture(tmp_path, b"du texte", "note.txt"), {}, "An image of the camera is a JPEG"),
            (FACE, {"at": -1}, "at=-1: the seconds since the call started"),
            (FACE, {"at": "12"}, "at='12': the seconds since the call started"),
            (FACE, {"width": 0}, "width=0: the width of the image in pixels"),
            (FACE, {"height": 2.5}, "height=2.5: the height of the image in pixels")):
        with pytest.raises(BotError) as caught:
            bot.test_call_video(wrong, **options)
        assert said in str(caught.value), str(caught.value)


# ── The wire, run_local, the manifest written by hand ─────────────────────────────────────────

def test_the_event_builder_writes_the_wire_of_the_hub():
    assert call_video_event(FACE) == {"type": "call.video", "image": {"data": ENCODED, "mime": "image/jpeg", "width": 640,
                                                                     "height": 480},
                                      "at": 0.0, "from": "22890000000", "turn": 1, "elapsed": 0}
    event = call_video_event(FACE, "tc-9", at=12.5, turn=3, state={"a": 1})
    assert (event["at"], event["from"], event["turn"], event["elapsed"], event["state"]) == (12.5, "tc-9", 3, 12, {"a": 1})
    assert base64.b64decode(event["image"]["data"]) == FACE and json.loads(json.dumps(event)) == event
    assert CallVideo.from_event(event).data == FACE                            # what leaves is what arrives
    for wrong, options in ((b"PNG", {}), ("absent.jpg", {}), (FACE, {"at": -2}), (FACE, {"width": -1})):
        with pytest.raises(FunctionsError) as caught:
            call_video_event(wrong, **options)
        assert caught.value.code == "invalid_request"


def test_run_local_plays_the_image_as_the_server_sends_it(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, call_video_event(FACE, at=12.5))
    assert run.ok and run.response == {} and run.logs.strip() == f"image {len(FACE)} 640 480 12.5"
    assert run_local(root, call_video_event(FACE, at=61)).response == {"dire": "Merci de regarder votre écran."}
    assert run_local(root, call_video_event(_jpeg(64, 48))).response == {"dire": "Le test s'arrête ici.", "fin": "raccrocher"}
    assert ENCODED[:24] not in run.logs
    bare = run_local(root, {"type": "call.video"})                             # the server always sends an image; here none
    assert bare.ok and bare.response == {"dire": "Le test s'arrête ici.", "fin": "raccrocher"}


def test_a_manifest_with_the_camera_is_checked_like_the_hub_checks_it():
    base = {"nom": "surveillant", "runtime": "python", "entree": "bot.py", "outils": []}
    events = ["call.speech", "call.video"]
    assert module._manifest_defects({**base, "evenements": events}) == []
    for every in (1, 5, 60):
        assert module._manifest_defects({**base, "evenements": events, "camera": {"intervalle_s": every}}) == []
    for camera in ({"intervalle_s": 0}, {"intervalle_s": 61}, {"intervalle_s": True}, {"intervalle_s": 2.5}, {},
                   {"intervalle_s": 5, "qualite": "haute"}, 5, None, {"every": 5}):
        assert module._manifest_defects({**base, "evenements": events, "camera": camera}) == [
            "`camera` is {\"intervalle_s\": n}, the whole seconds between two images of the camera, from 1 to 60: write "
            "@bot.on_call_video(every=5)"], camera
    assert module._manifest_defects({**base, "evenements": ["call.speech"], "camera": {"intervalle_s": 5}}) == [
        "`camera` goes with \"call.video\" in `evenements`: add @bot.on_call_video above a function"]
    assert module._manifest_defects({**base, "evenements": ["call.video"]}) == [
        "`evenements` lists \"call.video\" without \"call.speech\": nobody would answer what the caller says. Add "
        "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI (our AI answers, your code "
        "watches the camera)"]
    assert module._manifest_defects({**base, "evenements": ["call.video"], "consignes": "Vouvoie.",
                                     "appels": {"mode": "ia"}}) == []


# ── The command ──────────────────────────────────────────────────────────────────────────────

def _lines(out: str) -> List[str]:
    return [line.rstrip() for line in out.splitlines()]


def test_run_plays_an_image_and_never_prints_it(tmp_path):
    root, face = _folder(tmp_path), _picture(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--call-video", str(face)])
    assert (code, err, seen) == (0, "", [])
    assert _lines(out)[:2] == ["Caller › camera image 640×480 at 0 s", "      nothing said: the call goes on"]
    code, out, _, _ = _run(["run", str(root), "--call-video", str(face), "--video-at", "61.5"])
    assert code == 0 and _lines(out)[:2] == ["Caller › camera image 640×480 at 61.5 s",
                                             "Bot (voice) › Merci de regarder votre écran."]
    code, out, _, _ = _run(["run", str(root), "--call-video", str(_picture(tmp_path, _jpeg(64, 48), "small.jpg"))])
    assert code == 0 and _lines(out)[1] == "Bot (voice) › Le test s'arrête ici." and "hangs up" in _lines(out)[2]
    played = _run(["run", str(root), "--call-video", str(face), "--json"])[1]
    assert json.loads(played)["response"] == {} and json.loads(played)["logs"].strip() == f"image {len(FACE)} 640 480 0.0"
    for shown in (out, played, _run(["run", str(root), "--call-video", str(face), "--raw"])[1]):
        assert ENCODED[:24] not in shown and "JFIF" not in shown


@pytest.mark.parametrize("argv, said", [
    (["--call-video", "absent.jpg"], "--call-video: absent.jpg is not a file of this machine"),
    (["--message", "42", "--video-at", "3"], "--video-at goes with --call-video"),
    (["--call-video", "FACE", "--video-at", "-3"], "--call-video: at=-3.0: the seconds since the call started"),
    (["--call-video", "FACE", "--video-at", "bientôt"], "invalid float value"),
    (["--call-video", "FACE", "--call-speech", "Allô"], "say what to play"),
    (["--call-video", "NOTE"], "--call-video: An image of the camera is a JPEG"),
])
def test_run_refuses_a_wrong_image(tmp_path, argv, said):
    names = {"FACE": str(_picture(tmp_path)), "NOTE": str(_picture(tmp_path, b"du texte", "note.txt"))}
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *[names.get(word, word) for word in argv]])
    assert code == 2 and seen == [] and said in err, err


def test_check_says_that_the_code_sees_the_camera(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0
    assert ("your code answers each turn (on_call_speech); in a video call your code sees an image of the camera "
            "every 10 s (on_call_video)") in out
    (tmp_path / "x").mkdir()
    default = _folder(tmp_path / "x", VIDEO_BOT.replace("(every=10)", ""))
    assert "an image of the camera every 5 s (on_call_video)" in _run(["check", str(default)])[1]
    (tmp_path / "y").mkdir()
    without = _folder(tmp_path / "y", VIDEO_BOT.split("@bot.on_call_video")[0] + "handle = bot.handle\n")
    out = _run(["check", str(without)])[1]
    assert "your code answers each turn (on_call_speech)\n" in out and "on_call_video" not in out


def test_invoke_sends_the_image_to_the_version_in_service(tmp_path):
    code, out, _, seen = _run(["invoke", NAME, "--call-video", str(_picture(tmp_path)), "--video-at", "12.5",
                               "--sender", "22891111111"])
    assert code == 0 and seen[0].url.path == f"/v1/functions/{NAME}/invoke"
    assert json.loads(seen[0].content)["event"] == {
        "type": "call.video", "image": {"data": ENCODED, "mime": "image/jpeg", "width": 640, "height": 480}, "at": 12.5,
        "from": "22891111111", "turn": 1, "elapsed": 12}
    assert _lines(out)[0] == "Caller › camera image 640×480 at 12.5 s" and ENCODED[:24] not in out


def test_the_help_and_the_mcp_server_know_the_camera(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--call-video FILE" in helped and "--video-at SECONDS" in helped, command
        assert f"technas {command} my_bot --call-video face.jpg" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"call_video", "video_at"} <= set(tools[name].properties) and "`call_video`" in tools[name].description
    arguments = {"directory": str(_folder(tmp_path)), "call_video": str(_picture(tmp_path)), "video_at": 61}
    text, failed = _call("technas_run", arguments)
    assert not failed and json.loads(text)["response"] == {"dire": "Merci de regarder votre écran."}
    assert ENCODED[:24] not in text
    text, failed = _call("technas_run", {**arguments, "video_at": "61"})
    assert failed and "`video_at` is a number of seconds." in text


# ── The guide, the models, the docs ──────────────────────────────────────────────────────────

def test_the_guide_tells_the_camera():
    handlers = {handler["decorator"]: handler for handler in _guide.CALLS["handlers"]}
    video = handlers["@bot.on_call_video"]
    assert video["receives"] == "a CallVideo" and video["returns"] == "None, a Say or a str"
    for said in ("VIDEO call only", "Technas Chat today", "agreed before the call", "the next image is skipped",
                 "never log it", "1 to 60", "@bot.on_call_video(every=5)"):
        assert said in video["note"], said
    assert list(handlers) == ["@bot.on_call_start", "@bot.on_call_speech", "@bot.on_call_keys", "@bot.on_call_video",
                              "@bot.on_call_camera", "@bot.on_call_microphone", "@bot.on_call_interrupted", "@bot.on_call_stream",
                              "@bot.on_call_end"]
    assert "technas run my_bot --call-video face.jpg --video-at 12.5" in _guide.CALLS["try"]
    assert any(tried.startswith("bot.test_call_video(") for tried in _guide.CALLS["try"])
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_VIDEO, "guide", "exec"), scope)
    assert _guide.CALLS["video"]["example"] == _guide.EXAMPLE_CALL_VIDEO
    assert {key: scope["bot"].manifest()[key] for key in ("evenements", "camera")} == _guide.CALLS["video"]["manifest"]
    assert scope["bot"].test_call_video(FACE).say is None
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert events["call.video"]["event"]["image"]["mime"] == "image/jpeg" and events["call.video"]["event"]["at"] == 12.4
    assert "call.video" in _guide.WIRE["manifest"]["evenements"] and _guide.WIRE["manifest"]["camera"] == {"intervalle_s": 5}
    limits = {limit["name"]: limit for limit in _guide.limits()}
    assert limits["call_video_every"]["value"] == [1, 60]


def test_the_models_of_init_do_not_ask_every_new_bot_for_the_camera():
    for model in (_templates.PYTHON_MORE, _templates.PYTHON_TEST):
        assert "on_call_video" not in model and "call.video" not in model


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_camera(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("@bot.on_call_video", "CallVideo", "every=5", "bot.test_call_video(", "--call-video", "image.data",
                 "Technas Chat", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
