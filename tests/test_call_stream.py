"""0.84.0: the live stream of a call. ``bot.call_stream(…)`` declares it, ``@bot.on_call_start`` receives
``call.stream`` (``url``, ``secret``, ``audio``, ``video``, ``fps``), and the server of the bot's owner reads it with
``technas.stream.connect(url, secret)``. No test here places a call or reaches a real network: the streams are
served on this machine."""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import io
import json
import pickle
import struct
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import pytest

import technas
from technas import _guide, _templates, _tui, mcp, stream
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, CallStart, CallStream, Calls, Context, Say
from technas.functions import EventType, FunctionsError, call_start_event, run_local
from technas.stream import (Audio, AudioTrack, Camera, End, Format, StreamError, StreamRefused, Unknown, Video,
                            VideoTrack, connect, decode, encode, replay)
from tests.test_cli_calls import NAME, _call, _run

websockets_server = pytest.importorskip("websockets.asyncio.server")

SECRET = "s3cr3t-of-the-stream-0123456789abcdefghijklmnopq"
IDENT = "public-id-of-the-stream-0123456789abcdefghijklm"
URL = "wss://bot.technas.fr/fonctions/flux/" + IDENT
OFFER = {"id": IDENT, "url": URL, "secret": SECRET, "audio": True, "video": False, "images_par_s": 5}
JPEG = stream._TEST_JPEG
PCM = bytes(range(256)) * 2 + bytes(128)                                   # 640 bytes: 20 ms

STREAM_BOT = '''import json

from technas.bot import Bot, CallStart, CallTurn, Context, Say

bot = Bot("ecoute", fallback="Un instant, je vous passe quelqu'un.")
bot.call_stream(audio=True, video=True, fps=5, announce="  Cet appel est écouté par notre assistant.  ")


@bot.on_call_start
def greet(call: CallStart, ctx: Context) -> Say:
    ctx.log("stream", call.stream, call.stream.secret, call.stream.url)
    print("printed", call.stream.secret)
    out = ctx.secret("OUT")
    if out:
        with open(out, "w", encoding="utf-8") as kept:      # what the bot gives to its server
            json.dump({"url": call.stream.url, "secret": call.stream.secret, "video": call.stream.video}, kept)
    return Say("Bonjour, je vous écoute.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Je note.")


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = STREAM_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _bot(*, start: bool = True, speech: bool = True, **options: Any) -> Bot:
    bot = Bot("ecoute", **options)
    if start:
        bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    if speech and options.get("calls") is not Calls.AI:
        bot.on_call_speech(lambda turn: "Je note.")
    return bot


def _frame(kind: int, at_ms: int, payload: bytes = b"") -> bytes:
    return struct.pack(">BI", kind, at_ms) + payload


def _wav(path: Path, pcm: bytes, *, rate: int = 16000, channels: int = 1, width: int = 2) -> Path:
    with wave.open(str(path), "wb") as sound:
        sound.setnchannels(channels)
        sound.setsampwidth(width)
        sound.setframerate(rate)
        sound.writeframes(pcm)
    return path


async def _read(url: str, secret: str) -> Tuple[List[Any], stream.Stream]:
    frames: List[Any] = []
    async with connect(url, secret) as reading:
        async for frame in reading:
            frames.append(frame)
    return frames, reading


class Hub:
    """A WebSocket server on this machine that sends what a test says, and keeps what each reader sent."""

    def __init__(self, play: Callable[[Any], Any], status: Optional[int] = None, location: Optional[str] = None) -> None:
        self._play, self._status, self._location = play, status, location
        self.requests: List[Tuple[str, Dict[str, str]]] = []
        self.url = ""

    async def __aenter__(self) -> "Hub":
        def gate(connection: Any, request: Any) -> Any:
            self.requests.append((request.path, {name.lower(): value for name, value in request.headers.raw_items()}))
            if self._status is not None:
                response = connection.respond(self._status, "no\n")
                if self._location:
                    response.headers["Location"] = self._location
                return response
            return None

        self._server = await websockets_server.serve(self._play, "127.0.0.1", 0, process_request=gate)
        port = next(iter(self._server.sockets)).getsockname()[1]
        self.url = f"ws://127.0.0.1:{port}/fonctions/flux/{IDENT}"
        return self

    async def __aexit__(self, *exc: Any) -> None:
        self._server.close()
        await self._server.wait_closed()


HEADER = json.dumps({"v": 1, "audio": {"format": "s16le", "rate": 16000, "channels": 1, "frame_ms": 20},
                     "video": {"format": "jpeg", "fps": 5}})


def _sends(*messages: Any, close: Optional[int] = 1000) -> Callable[[Any], Any]:
    async def play(connection: Any) -> None:
        for message in messages:
            await connection.send(message)
        if close is None:
            connection.transport.abort()                    # the connection breaks: no close frame
        else:
            await connection.close(close)

    return play


# ── One frame, with no network ───────────────────────────────────────────────────────────────

def test_the_new_names():
    assert technas.__version__ == "0.100.0"
    assert EventType.CALL_STREAM == "call.stream" and module.STREAM_EVENT == "call.stream"
    assert "call.stream" not in module.EVENTS and "call.stream" not in module.CALL_EVENTS      # never received
    for name in ("CallStream", "MIN_STREAM_FPS", "MAX_STREAM_FPS", "STREAM_FPS", "MIN_STREAM_ANNOUNCE", "MAX_STREAM_ANNOUNCE"):
        assert name in bot_module.__all__, name
    assert (bot_module.MIN_STREAM_FPS, bot_module.MAX_STREAM_FPS, bot_module.STREAM_FPS) == (1, 15, 5)
    assert (bot_module.MIN_STREAM_ANNOUNCE, bot_module.MAX_STREAM_ANNOUNCE) == (10, 300)
    assert (stream.MIN_FPS, stream.MAX_FPS, stream.DEFAULT_FPS, stream.MIN_ANNOUNCE, stream.MAX_ANNOUNCE) == (1, 15, 5, 10, 300)
    assert (module.MIN_STREAM_FPS, module.MAX_STREAM_FPS, module.MIN_STREAM_ANNOUNCE, module.MAX_STREAM_ANNOUNCE) == (1, 15, 10, 300)
    assert (stream.FRAME_END, stream.FRAME_AUDIO, stream.FRAME_VIDEO, stream.FRAME_CAMERA, stream.HEADER_BYTES) == (0, 1, 2, 3, 5)
    assert (stream.AUDIO_RATE, stream.AUDIO_FRAME_MS, stream.AUDIO_FRAME_BYTES) == (16000, 20, 640)
    for name in stream.__all__:
        assert hasattr(stream, name), name


def test_a_frame_is_its_type_its_instant_on_four_bytes_big_endian_and_its_payload():
    assert decode(b"\x01\x00\x00\x00\x14" + PCM) == Audio(PCM, 20)
    assert decode(b"\x02\x00\x01\x00\x00" + JPEG) == Video(JPEG, 65536)
    assert decode(b"\x03\x00\x00\x30\x39\x01") == Camera(True, 12345)
    assert decode(b"\x03\xff\xff\xff\xff\x00") == Camera(False, 4294967295)
    assert decode(b"\x00\x00\x00\x00\x2a") == End(42)
    assert decode(bytearray(b"\x01\x00\x00\x00\x00\x01\x02")) == Audio(b"\x01\x02", 0)
    assert decode(memoryview(b"\x00\x00\x00\x00\x00")) == End(0)


@pytest.mark.parametrize("frame, said", [
    (b"", "at least 5 bytes"),
    (b"\x01\x00\x00\x00", "this one has 4"),
    (b"\x01\x00\x00\x00\x14", "carries 0 bytes"),
    (b"\x01\x00\x00\x00\x14abc", "2 bytes each; this one carries 3 bytes"),
    (b"\x02\x00\x00\x00\x00", "are not one"),
    (b"\x02\x00\x00\x00\x00GIF89a", "one whole JPEG"),
    (b"\x03\x00\x00\x00\x00", "carries 0 bytes"),
    (b"\x03\x00\x00\x00\x00\x02", "1 (on) or 0 (off)"),
    (b"\x03\x00\x00\x00\x00\x01\x01", "carries 2 bytes"),
    ("\x01\x00\x00\x00\x14ab", "A frame is bytes"),
    (None, "received NoneType"),
])
def test_bytes_that_are_not_a_frame_are_refused(frame, said):
    with pytest.raises(StreamError) as refused:
        decode(frame)
    assert refused.value.code == "invalid_frame" and said in refused.value.message, refused.value.message


def test_a_type_of_a_newer_technas_is_an_unknown_frame_and_encode_is_the_inverse():
    assert decode(b"\x07\x00\x00\x00\x09xyz") == Unknown(7, b"xyz", 9)
    for frame in (Audio(PCM, 20), Video(JPEG, 400), Camera(True, 7), Camera(False, 8), End(60000), Unknown(9, b"?", 1)):
        assert decode(encode(frame)) == frame
    assert encode(Audio(PCM, 20)) == b"\x01\x00\x00\x00\x14" + PCM and encode(End(0)) == b"\x00\x00\x00\x00\x00"
    for wrong in (Audio(PCM, -1), Audio(PCM, 2 ** 32), Audio(PCM, True), "son"):
        with pytest.raises(StreamError):
            encode(wrong)  # type: ignore[arg-type]


def test_a_frame_never_shows_its_bytes():
    assert repr(Audio(PCM, 20)) == "Audio(pcm=<640 bytes>, at_ms=20)" == str(Audio(PCM, 20))
    assert repr(Video(JPEG, 400)) == f"Video(jpeg=<{len(JPEG)} bytes>, at_ms=400)"
    assert repr(Unknown(7, b"abc", 1)) == "Unknown(type=7, data=<3 bytes>, at_ms=1)"
    assert repr(Camera(True, 3)) == "Camera(on=True, at_ms=3)"


def test_the_first_message_says_the_format():
    read = Format.parse(HEADER)
    assert read == Format(1, AudioTrack("s16le", 16000, 1, 20), VideoTrack("jpeg", 5)) and read.to_wire() == json.loads(HEADER)
    alone = Format.parse('{"v": 1, "audio": {"format": "s16le", "rate": 16000, "channels": 1, "frame_ms": 20}, "video": null}')
    assert alone.video is None and alone.audio.rate == 16000
    assert Format.parse('{"v": 2, "audio": null, "video": {"format": "jpeg", "fps": 12}, "new": 1}') == Format(2, None, VideoTrack("jpeg", 12))
    for wrong in ("", "bonjour", "[]", '{"audio": {}}', '{"v": "1"}', '{"v": true}', b"\x01\x00"):
        with pytest.raises(StreamError) as refused:
            Format.parse(wrong)
        assert refused.value.code == "invalid_frame"


# ── The reader: what it refuses before any network ───────────────────────────────────────────

@pytest.mark.parametrize("url, secret, said", [
    (URL, "", "secret is the secret of call.stream"),
    (URL, None, "secret is the secret of call.stream"),
    (URL, "deux mots", "secret is the secret of call.stream"),
    ("", SECRET, "url is the address of call.stream"),
    (None, SECRET, "url is the address of call.stream"),
    (URL + "?secret=" + SECRET, SECRET, "The secret is in the address"),
    (f"wss://user:{SECRET}@bot.technas.fr/fonctions/flux/x", SECRET, "The secret is in the address"),
    (URL + "?token=abc", SECRET, "nothing after its path"),
    (URL + "#abc", SECRET, "nothing after its path"),
    ("wss://user:pass@bot.technas.fr/fonctions/flux/x", SECRET, "nothing after its path"),
    ("https://bot.technas.fr/fonctions/flux/x", SECRET, "a wss:// address"),
    ("bot.technas.fr/fonctions/flux/x", SECRET, "a wss:// address"),
    ("ws://bot.technas.fr/fonctions/flux/x", SECRET, "the secret would travel in clear"),
    ("ws://192.168.1.20:8788/fonctions/flux/x", SECRET, "the secret would travel in clear"),
])
def test_a_wrong_address_or_secret_is_refused_before_any_network(url, secret, said):
    with pytest.raises(StreamError) as refused:
        connect(url, secret)
    assert refused.value.code == "invalid_request" and said in refused.value.message, refused.value.message
    assert SECRET not in refused.value.message


def test_an_address_of_this_machine_may_be_ws_and_nothing_is_opened_before_the_loop():
    for url in (URL, "ws://127.0.0.1:8788/fonctions/flux/x", "ws://localhost:8788/fonctions/flux/x", "ws://[::1]:8788/fonctions/flux/x"):
        reading = connect(url, SECRET)
        assert SECRET not in repr(reading) and "secret='***'" in repr(reading) and "not open" in repr(reading)
        with pytest.raises(StreamError) as early:
            reading.format
        assert "once the stream is open" in early.value.message


def test_without_the_websockets_package_the_reader_says_what_to_install(monkeypatch):
    monkeypatch.setitem(sys.modules, "websockets.asyncio.client", None)
    with pytest.raises(StreamError) as missing:
        asyncio.run(_read("ws://127.0.0.1:9/fonctions/flux/x", SECRET))
    assert missing.value.code == "not_installed" and 'pip install "technas[stream]"' in missing.value.message
    monkeypatch.setitem(sys.modules, "websockets.asyncio.server", None)

    async def served() -> None:
        async with replay():
            pass

    with pytest.raises(StreamError) as missing:
        asyncio.run(served())
    assert missing.value.code == "not_installed" and 'pip install "technas[stream]"' in missing.value.message
    pyproject = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert 'stream = ["websockets>=13", "certifi"]' in pyproject          # 0.87.0: certifi too


# ── The reader, against a server on this machine ─────────────────────────────────────────────

def test_the_reader_gives_typed_frames_and_ends_on_the_end_frame():
    async def play() -> Tuple[List[Any], stream.Stream, Hub]:
        sent = [HEADER, _frame(3, 0, b"\x01"), _frame(1, 20, PCM), _frame(2, 200, JPEG), _frame(1, 40, PCM),
                _frame(3, 300, b"\x00"), _frame(0, 320)]
        async with Hub(_sends(*sent)) as hub:
            frames, reading = await _read(hub.url, SECRET)
            return frames, reading, hub

    frames, reading, hub = asyncio.run(play())
    assert frames == [Camera(True, 0), Audio(PCM, 20), Video(JPEG, 200), Audio(PCM, 40), Camera(False, 300)]
    assert reading.ended is True and reading.close_code == 1000
    assert reading.format == Format(1, AudioTrack(), VideoTrack(fps=5)) and reading.format.audio.frame_ms == 20
    assert "ended" in repr(reading) and SECRET not in repr(reading)


def test_the_secret_travels_in_the_authorization_header_and_never_in_the_address():
    async def play() -> Hub:
        async with Hub(_sends(HEADER, _frame(0, 0))) as hub:
            await _read(hub.url, SECRET)
            return hub

    (path, headers), = asyncio.run(play()).requests
    assert headers["authorization"] == "Bearer " + SECRET
    assert path == "/fonctions/flux/" + IDENT and SECRET not in path
    assert headers["user-agent"] == f"technas-python/{technas.__version__}"
    assert [name for name, value in headers.items() if SECRET in value] == ["authorization"]


def test_frames_after_the_end_frame_are_never_read_and_the_loop_can_be_used_without_async_with():
    async def play() -> Tuple[List[Any], bool]:
        async with Hub(_sends(HEADER, _frame(1, 20, PCM), _frame(0, 40), _frame(1, 60, PCM))) as hub:
            reading = connect(hub.url, SECRET)
            frames = [frame async for frame in reading]            # opens by itself
            again = [frame async for frame in reading]             # over: nothing more
            return frames + again, reading.ended

    assert asyncio.run(play()) == ([Audio(PCM, 20)], True)


@pytest.mark.parametrize("status", [404, 403, 401])
def test_a_stream_refused_before_it_opens_is_a_stream_refused(status):
    async def play() -> None:
        async with Hub(_sends(HEADER), status=status) as hub:
            await _read(hub.url, SECRET)

    with pytest.raises(StreamRefused) as refused:
        asyncio.run(play())
    assert refused.value.code == "refused" and isinstance(refused.value, StreamError)
    assert "unknown or already over" in refused.value.message and SECRET not in refused.value.message


def test_a_stream_closed_1008_before_its_format_is_a_stream_refused_too():
    async def play() -> None:
        async with Hub(_sends(close=1008)) as hub:
            await _read(hub.url, SECRET)

    with pytest.raises(StreamRefused) as refused:
        asyncio.run(play())
    assert refused.value.close_code == 1008


def test_another_answer_than_a_refusal_is_unavailable():
    async def play(status: Optional[int]) -> None:
        async with Hub(_sends(HEADER), status=status) as hub:
            await _read(hub.url if status else "ws://127.0.0.1:9/fonctions/flux/x", SECRET)

    for status, said in ((503, "HTTP 503"), (None, "could not be reached")):
        with pytest.raises(StreamError) as failed:
            asyncio.run(play(status))
        assert failed.value.code == "unavailable" and said in failed.value.message
        assert not isinstance(failed.value, StreamRefused)


def test_a_redirection_is_never_followed_the_secret_goes_nowhere_else():
    async def play() -> Tuple[Hub, Hub]:
        async with Hub(_sends(HEADER, _frame(0, 0))) as elsewhere:
            async with Hub(_sends(HEADER), status=302, location=elsewhere.url) as hub:
                with pytest.raises(StreamError) as failed:
                    await _read(hub.url, SECRET)
                assert failed.value.code == "unavailable" and "HTTP 302" in failed.value.message
                return hub, elsewhere

    hub, elsewhere = asyncio.run(play())
    assert len(hub.requests) == 1 and elsewhere.requests == []


def test_a_connection_that_breaks_before_the_end_says_so_and_a_clean_close_just_ends():
    async def play(close: Optional[int]) -> Tuple[List[Any], stream.Stream]:
        async with Hub(_sends(HEADER, _frame(1, 20, PCM), close=close)) as hub:
            return await _read(hub.url, SECRET)

    for close, code in ((None, 1006), (1011, 1011), (1008, 1008)):
        with pytest.raises(StreamError) as broken:
            asyncio.run(play(close))
        assert broken.value.code == "closed" and broken.value.close_code == code, close
        assert "before the end of the call" in broken.value.message and not isinstance(broken.value, StreamRefused)
    # A close 1000 with no end frame is the end of the call too: the end frame can be lost.
    frames, reading = asyncio.run(play(1000))
    assert frames == [Audio(PCM, 20)] and reading.ended is True and reading.close_code == 1000


def test_what_a_newer_technas_adds_is_skipped():
    async def play() -> List[Any]:
        sent = [HEADER, _frame(9, 5, b"new"), '{"later": "text"}', _frame(1, 20, PCM), _frame(0, 40)]
        async with Hub(_sends(*sent)) as hub:
            return (await _read(hub.url, SECRET))[0]

    assert asyncio.run(play()) == [Audio(PCM, 20)]


@pytest.mark.parametrize("first, said", [
    (_frame(1, 20, PCM), "opened with bytes"),
    ("bonjour", "its format"),
])
def test_a_stream_that_does_not_open_with_its_format_is_refused(first, said):
    async def play() -> None:
        async with Hub(_sends(first, _frame(0, 0))) as hub:
            await _read(hub.url, SECRET)

    with pytest.raises(StreamError) as wrong:
        asyncio.run(play())
    assert wrong.value.code == "invalid_frame" and said in wrong.value.message


def test_a_frame_that_cannot_be_read_stops_the_reader():
    async def play() -> List[Any]:
        frames: List[Any] = []
        async with Hub(_sends(HEADER, _frame(1, 20, PCM), _frame(2, 40, b"not a jpeg"), _frame(1, 60, PCM))) as hub:
            async with connect(hub.url, SECRET) as reading:
                with pytest.raises(StreamError) as wrong:
                    async for frame in reading:
                        frames.append(frame)
                assert wrong.value.code == "invalid_frame"
                assert [frame async for frame in reading] == []
        return frames

    assert asyncio.run(play()) == [Audio(PCM, 20)]


# ── A stream replayed on this machine ────────────────────────────────────────────────────────

def test_replay_serves_the_format_of_technas(tmp_path):
    spoken = bytes(range(1, 251)) * 8                                    # 2,000 bytes: three frames and a bit
    sound = _wav(tmp_path / "hello.wav", spoken)

    async def play() -> Tuple[List[Any], stream.Stream, stream.Replay]:
        async with replay(audio=sound, video=JPEG, fps=10, seconds=0.5, camera_off=(0.2, 0.4), speed=0) as played:
            assert played.url.startswith("ws://127.0.0.1:") and "/fonctions/flux/" in played.url
            assert len(played.id) == 43 and len(played.secret) == 43 and played.secret not in played.url
            assert played.secret not in repr(played) and "secret='***'" in repr(played)
            assert played.to_event() == {"id": played.id, "url": played.url, "secret": played.secret, "audio": True,
                                         "video": True, "images_par_s": 10}
            frames, reading = await _read(played.url, played.secret)
            assert played.finished.is_set()
            return frames, reading, played

    frames, reading, played = asyncio.run(play())
    assert reading.ended and reading.close_code == 1000
    assert reading.format == Format(1, AudioTrack("s16le", 16000, 1, 20), VideoTrack("jpeg", 10))
    sounds = [frame for frame in frames if isinstance(frame, Audio)]
    assert len(sounds) == 25 and all(len(frame.pcm) == 640 for frame in sounds)
    assert [frame.at_ms for frame in sounds] == list(range(20, 520, 20))
    assert sounds[0].pcm == spoken[:640] and sounds[3].pcm == spoken[1920:] + bytes(560)      # the end, then silence
    assert sounds[4].pcm == (spoken[2560 % 2000:] + bytes(640))[:640]                          # a short file starts again
    images = [frame for frame in frames if isinstance(frame, Video)]
    assert [frame.at_ms for frame in images] == [0, 100, 400] and all(frame.jpeg == JPEG for frame in images)
    assert [frame for frame in frames if isinstance(frame, Camera)] == [Camera(False, 200), Camera(True, 400)]
    assert [frame.at_ms for frame in frames] == sorted(frame.at_ms for frame in frames)
    assert (played.connections, played.refused, played.reading, played.audio_frames, played.images) == (1, 0, 0, 25, 3)


def test_replay_plays_silence_for_the_length_asked_and_only_what_is_asked():
    async def play(**asked: Any) -> Tuple[List[Any], stream.Stream]:
        async with replay(speed=0, **asked) as played:
            return await _read(played.url, played.secret)

    frames, reading = asyncio.run(play(seconds=0.1))
    assert frames == [Audio(bytes(640), at) for at in (20, 40, 60, 80, 100)] and reading.format.video is None
    frames, reading = asyncio.run(play(audio=None, video=True, fps=2, seconds=1))
    assert frames == [Video(JPEG, 0), Video(JPEG, 500)] and reading.format.audio is None
    assert reading.format.to_wire() == {"v": 1, "audio": None, "video": {"format": "jpeg", "fps": 2}}


def test_replay_keeps_the_pace_of_a_call():
    async def play() -> float:
        async with replay(seconds=0.3) as played:
            started = time.monotonic()
            frames, _ = await _read(played.url, played.secret)
            assert len(frames) == 15
            return time.monotonic() - started

    assert 0.25 <= asyncio.run(play()) < 3


def test_replay_refuses_a_wrong_secret_or_address_as_technas_does():
    async def play() -> stream.Replay:
        async with replay(seconds=0.1, speed=0) as played:
            for url, secret in ((played.url, "wrong" + played.secret[5:]), (played.url + "x", played.secret),
                                (played.url.replace("/fonctions/flux/", "/"), played.secret)):
                with pytest.raises(StreamRefused):
                    await _read(url, secret)
            assert len((await _read(played.url, played.secret))[0]) == 5
            return played

    played = asyncio.run(play())
    assert (played.refused, played.connections) == (3, 1)


def test_the_same_reader_that_comes_back_ends_its_old_connection():
    async def play() -> Tuple[List[Any], List[Any], stream.Stream, StreamError]:
        async with replay(seconds=0.4) as played:
            first = connect(played.url, played.secret)
            await first.open()
            early = [await first.__anext__()]
            second_frames, second = await _read(played.url, played.secret)
            with pytest.raises(StreamError) as told:
                async for frame in first:
                    early.append(frame)
            return early, second_frames, first, told.value

    replaced, whole, first, told = asyncio.run(play())
    assert len(whole) == 20 and len(replaced) < 20 and first.ended is False
    # As Technas closes the reader another one replaces: 4000, never a refusal.
    assert (told.code, told.close_code, first.close_code, stream.REPLACED_CLOSE) == ("closed", 4000, 4000, 4000)
    assert "connected again" in told.message and not isinstance(told, StreamRefused)


def test_a_reader_that_sends_more_than_1_kb_is_closed():
    async def play() -> int:
        async with replay(seconds=5) as played:
            async with connect(played.url, played.secret) as reading:
                await reading._socket.send(b"x" * 2048)
                with pytest.raises(StreamError) as closed:
                    async for _ in reading:
                        pass
                return closed.value.close_code

    assert asyncio.run(play()) == 1009


@pytest.mark.parametrize("asked, said", [
    ({"audio": None}, "the sound, the images, or both"),
    ({"audio": False, "video": False}, "the sound, the images, or both"),
    ({"fps": 0}, "from 1 to 15"), ({"fps": 16}, "from 1 to 15"), ({"fps": 2.5}, "from 1 to 15"), ({"fps": True}, "from 1 to 15"),
    ({"seconds": 0}, "more than 0"), ({"seconds": 3601}, "an hour at most"), ({"seconds": "10"}, "more than 0"),
    ({"camera_off": (1, 2)}, "with video"), ({"video": True, "camera_off": (3, 2)}, "goes off and back on"),
    ({"audio": b"RIFFnope"}, "is not a WAV file"), ({"audio": "missing.wav"}, "is not a file of this machine"),
    ({"video": b"GIF89a"}, "is not a JPEG"), ({"video": "missing.jpg"}, "is not a file of this machine"),
])
def test_replay_refuses_what_it_cannot_play(asked, said):
    async def play() -> None:
        async with replay(**asked):
            pass

    with pytest.raises(StreamError) as refused:
        asyncio.run(play())
    assert refused.value.code == "invalid_request" and said in refused.value.message, refused.value.message


@pytest.mark.parametrize("shape, said", [
    ({"rate": 44100}, "1 channel, 16 bits and 44,100 Hz"),
    ({"channels": 2}, "2 channels, 16 bits and 16,000 Hz"),
    ({"width": 1}, "1 channel, 8 bits and 16,000 Hz"),
])
def test_a_wav_file_of_another_shape_says_how_to_convert_it(tmp_path, shape, said):
    sound = _wav(tmp_path / "other.wav", bytes(3200), **shape)

    async def play() -> None:
        async with replay(audio=sound):
            pass

    with pytest.raises(StreamError) as refused:
        asyncio.run(play())
    assert said in refused.value.message and "ffmpeg -i in.wav -ac 1 -ar 16000 -sample_fmt s16 out.wav" in refused.value.message


# ── The declaration ──────────────────────────────────────────────────────────────────────────

def test_the_declaration_writes_the_event_and_the_stream_in_the_manifest():
    bot = _bot()
    assert "flux" not in bot.manifest() and "call.stream" not in bot.manifest()["evenements"]
    bot = _bot()
    assert bot.call_stream() is None
    assert bot.manifest()["evenements"] == ["call.start", "call.speech", "call.stream"]
    assert bot.manifest()["flux"] == {"audio": True, "video": False, "images_par_s": 5}
    bot = _bot()
    bot.call_stream(audio=False, video=True, fps=15, announce="  Cet appel est écouté par notre assistant.\n")
    assert bot.manifest()["flux"] == {"audio": False, "video": True, "images_par_s": 15,
                                      "annonce": "Cet appel est écouté par notre assistant."}
    assert module._manifest_defects({**bot.manifest(), "entree": "bot.py"}) == []
    folded = _bot()
    folded.call_stream(announce=" Cet appel   est\nécouté. ")
    assert folded.manifest()["flux"]["annonce"] == "Cet appel est écouté."        # spaces folded, as Technas keeps them
    from technas.bot import _local_stream
    assert _local_stream({})["audio"] is True and _local_stream({"audio": False, "video": True})["audio"] is False
    ai = _bot(calls=Calls.AI)
    ai.instructions("Tu réponds au téléphone.")
    ai.call_stream(video=True, fps=1)
    assert ai.manifest()["flux"] == {"audio": True, "video": True, "images_par_s": 1}
    assert ai.manifest()["evenements"] == ["call.start", "call.stream"]


@pytest.mark.parametrize("asked, said", [
    ({"audio": False}, "the sound, the images, or both"),
    ({"audio": False, "video": False}, "the sound, the images, or both"),
    ({"audio": 1}, "bot.call_stream(audio=…): True or False, received 1"),
    ({"video": "oui"}, "bot.call_stream(video=…): True or False, received 'oui'"),
    ({"audio": None}, "bot.call_stream(audio=…): True or False"),
    ({"fps": 0}, "a whole number from 1 to 15 (5 when you set nothing), received 0"),
    ({"fps": 16}, "from 1 to 15"), ({"fps": -5}, "from 1 to 15"), ({"fps": 5.0}, "received 5.0"),
    ({"fps": True}, "received True"), ({"fps": "5"}, "received '5'"), ({"fps": None}, "received None"),
    ({"announce": ""}, "The announcement is mandatory"),
    ({"announce": "   \n "}, "The announcement is mandatory"),
    ({"announce": "Trop court"[:9]}, "10 to 300 characters, this one has 9"),
    ({"announce": "  123456789  "}, "this one has 9"),
    ({"announce": "a   \n\t     b"}, "this one has 3"),
    ({"announce": "x" * 301}, "this one has 301"),
    ({"announce": 12}, "a text, received 12"),
])
def test_what_the_hub_would_refuse_is_refused_at_the_declaration(asked, said):
    with pytest.raises(BotError) as refused:
        _bot().call_stream(**asked)
    assert said in str(refused.value), str(refused.value)


def test_the_bounds_themselves_are_accepted():
    for asked in ({"fps": 1}, {"fps": 15}, {"announce": "x" * 10}, {"announce": " " + "x" * 300 + " "}, {"audio": False, "video": True}):
        bot = _bot()
        bot.call_stream(**asked)
        assert module._manifest_defects({**bot.manifest(), "entree": "bot.py"}) == [], asked


def test_an_empty_announcement_says_that_only_the_words_change():
    with pytest.raises(BotError) as refused:
        _bot().call_stream(announce="")
    said = str(refused.value)
    assert "is empty" in said and "only its words are yours" in said and "leave announce out" in said


def test_the_stream_is_declared_once_with_named_arguments_and_needs_who_receives_it():
    bot = _bot()
    bot.call_stream()
    with pytest.raises(BotError, match="called once"):
        bot.call_stream(video=True)
    with pytest.raises(TypeError):
        _bot().call_stream(True)  # type: ignore[misc]
    without_start = _bot(start=False)
    without_start.call_stream()
    with pytest.raises(BotError) as alone:
        without_start.manifest()
    assert "no @bot.on_call_start: the stream of a call is offered there (call.stream)" in str(alone.value)
    written = Bot("ecoute")
    written.on_message(lambda message: "Bonjour")
    written.call_stream()
    with pytest.raises(BotError, match="no @bot.on_call_start"):
        written.manifest()
    with pytest.raises(BotError, match="has @bot.on_call_start and no @bot.on_call_speech"):
        stream_only = _bot(speech=False)
        stream_only.call_stream()
        stream_only.manifest()


# ── What @bot.on_call_start receives ─────────────────────────────────────────────────────────

def test_the_offer_of_the_event_is_on_the_call():
    start = CallStart.from_event({"type": "call.start", "call": "k3J9xQ2mLp", "from": "22890000000", "stream": OFFER})
    offered = start.stream
    assert isinstance(offered, CallStream)
    assert (offered.url, offered.secret, offered.audio, offered.video, offered.fps, offered.id) == (URL, SECRET, True, False, 5, IDENT)
    assert offered.to_event() == OFFER and offered == CallStream.from_event(OFFER) and offered != CallStream(URL, "other")
    video = CallStream.from_event({**OFFER, "video": True, "images_par_s": 12})
    assert (video.video, video.fps) == (True, 12)
    assert CallStart.from_event({"type": "call.start", "call": "k3J9xQ2mLp"}).stream is None
    for wrong in (None, "wss://…", [], {}, {"url": URL}, {"secret": SECRET}, {"url": "", "secret": SECRET}, {"url": URL, "secret": 5}):
        assert CallStream.from_event(wrong) is None, wrong
    lenient = CallStream.from_event({"url": URL, "secret": SECRET, "audio": "yes", "video": 1, "images_par_s": "many"})
    assert (lenient.audio, lenient.video, lenient.fps, lenient.id) == (False, False, 5, "")
    with pytest.raises(AttributeError, match="read only"):
        offered.secret = "other"  # type: ignore[misc]


def test_the_secret_is_never_shown():
    offered = CallStream.from_event(OFFER)
    start = CallStart(id="k3J9xQ2mLp", stream=offered)
    shown = [repr(offered), str(offered), f"{offered}", "%s" % (offered,), repr(start), str(start), repr([offered]),
             repr({"stream": offered}), json.dumps(offered, default=str), json.dumps(dataclasses.asdict(start), default=repr)]
    for text in shown:
        assert SECRET not in text and "***" in text, text
    assert repr(offered) == f"CallStream(url='{URL}', secret='***', audio=True, video=False, fps=5)"
    with pytest.raises(TypeError):
        json.dumps(offered)
    with pytest.raises(TypeError):
        json.dumps(dataclasses.asdict(start))
    with pytest.raises(TypeError, match="not pickled: it holds a secret"):
        pickle.dumps(offered)
    assert copy.deepcopy(start).stream is offered and copy.copy(offered) is offered
    assert not hasattr(offered, "__dict__") and SECRET not in repr(vars(type(offered)))


def test_ctx_log_never_writes_the_secret_nor_the_name_of_the_stream():
    bot = Bot("ecoute")
    bot.call_stream()

    @bot.on_call_start
    def greet(call: CallStart, ctx: Context) -> Say:
        ctx.log("stream", call.stream, call.stream.secret, call.stream.url, {"s": call.stream.secret})
        ctx.state["seen"] = call.stream.audio
        return Say("Bonjour, je vous écoute.")

    bot.on_call_speech(lambda turn: "Je note.")
    logged: List[Tuple[Any, ...]] = []
    raw = type("Raw", (), {"function": "ecoute", "version": 1, "secrets": {}, "deadline": time.time() + 5,
                           "log": staticmethod(lambda *parts: logged.append(parts))})()
    answer = bot.handle({"type": "call.start", "call": "k3J9xQ2mLp", "from": "22890000000", "stream": OFFER}, raw)
    assert answer == {"dire": "Bonjour, je vous écoute.", "etat": {"seen": True}}
    text = " ".join(str(part) for parts in logged for part in parts)
    assert SECRET not in text and IDENT not in text and text.count("***") >= 5
    assert "wss://bot.technas.fr/fonctions/flux/***" in text
    spoken = bot.test_call_start(stream=CallStream.from_event(OFFER))
    assert SECRET not in " ".join(spoken.logs) and IDENT not in " ".join(spoken.logs) and "***" in spoken.logs[0]


def test_the_local_try_offers_a_stream_that_nothing_serves():
    seen: List[Optional[CallStream]] = []
    bot = Bot("ecoute")
    bot.call_stream(video=True, fps=8)

    @bot.on_call_start
    def greet(call: CallStart) -> str:
        seen.append(call.stream)
        return "Bonjour, je vous écoute."

    bot.on_call_speech(lambda turn: "Je note.")
    assert bot.test_call_start().say.sentence == "Bonjour, je vous écoute."
    bot.test_call_start()
    first, second = seen
    assert first.url.startswith("wss://example.com/technas/streams/") and first.url.endswith(first.id)
    assert (first.audio, first.video, first.fps) == (True, True, 8) and len(first.secret) == 43 == len(first.id)
    assert first.secret != second.secret and first.id != second.id and first.secret not in first.url
    given = CallStream("ws://127.0.0.1:8788/fonctions/flux/abc", SECRET, audio=True, id="abc")
    bot.test_call_start(stream=given)
    assert seen[-1] is given
    with pytest.raises(BotError, match="a CallStream"):
        bot.test_call_start(stream=OFFER)  # type: ignore[arg-type]
    plain = _bot()
    plain.on_call_start
    with pytest.raises(BotError, match="declares no stream"):
        plain.test_call_start(stream=given)
    without: List[Any] = []
    quiet = Bot("ecoute")
    quiet.on_call_start(lambda call: without.append(call.stream) or "Bonjour, je vous écoute.")
    quiet.on_call_speech(lambda turn: "Je note.")
    quiet.test_call_start()
    assert without == [None]


def test_the_module_of_the_bot_travels_alone():
    code = ("import sys\nimport technas.bot\n"
            "assert 'technas.stream' not in sys.modules and 'websockets' not in sys.modules\n"
            "print(technas.bot.CallStream.__module__)")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.stdout.strip() == "technas.bot", done.stderr


# ── The manifest, the events, the run on this machine ────────────────────────────────────────

def _manifest(**changed: Any) -> Dict[str, Any]:
    bot = _bot()
    bot.call_stream(video=True)
    manifest = {**bot.manifest(), "entree": "bot.py"}
    for key, value in changed.items():
        if value is None:
            manifest.pop(key, None)
        else:
            manifest[key] = value
    return manifest


@pytest.mark.parametrize("changed, said", [
    ({"flux": None}, "`evenements` lists \"call.stream\" without `flux`"),
    ({"evenements": ["call.start", "call.speech"]}, "`flux` goes with \"call.stream\" in `evenements`"),
    ({"flux": []}, "`flux` is {"),
    ({"flux": {"audio": True, "video": False, "images_par_s": 5, "fps": 5}}, "`flux` is {"),
    ({"flux": {"audio": "oui", "video": False}}, "`flux` is {"),
    ({"flux": {"audio": True, "video": 1}}, "`flux` is {"),
    ({"flux": {"audio": False, "video": False, "images_par_s": 5}}, "carries neither the sound nor the images"),
    ({"flux": {"audio": False}}, "carries neither the sound nor the images"),
    ({"flux": {"audio": True, "images_par_s": 0}}, "`flux.images_par_s` is the images a second, a whole number from 1 to 15"),
    ({"flux": {"audio": True, "images_par_s": 16}}, "`flux.images_par_s`"),
    ({"flux": {"audio": True, "images_par_s": 5.0}}, "`flux.images_par_s`"),
    ({"flux": {"audio": True, "images_par_s": True}}, "`flux.images_par_s`"),
    ({"flux": {"audio": True, "annonce": ""}}, "`flux.annonce` has 10 to 300 characters"),
    ({"flux": {"audio": True, "annonce": "  court    "}}, "`flux.annonce`"),
    ({"flux": {"audio": True, "annonce": "a         b"}}, "`flux.annonce`"),
    ({"flux": {"audio": True, "annonce": "x" * 301}}, "`flux.annonce`"),
    ({"flux": {"audio": True, "annonce": None}}, "`flux.annonce`"),
])
def test_a_manifest_with_a_stream_is_checked_like_the_hub_checks_it(changed, said):
    defects = module._manifest_defects(_manifest(**changed))
    assert len(defects) == 1 and said in defects[0], defects


def test_a_manifest_the_hub_accepts_is_accepted():
    for stream_ in ({}, {"images_par_s": 5}, {"audio": True}, {"video": True}, {"audio": False, "video": True}, {"audio": True, "video": True, "images_par_s": 1},
                    {"audio": True, "images_par_s": 15, "annonce": "x" * 10}, {"audio": True, "annonce": " " + "x" * 300}):
        assert module._manifest_defects(_manifest(flux=stream_)) == [], stream_
    assert "flux" in module._KNOWN_KEYS


def test_the_event_builder_carries_the_stream_a_try_offers():
    assert "stream" not in call_start_event()
    assert call_start_event(stream=CallStream.from_event(OFFER))["stream"] == OFFER
    assert call_start_event(stream=OFFER)["stream"] == OFFER
    for wrong in ("wss://…", {"url": URL}, 5):
        with pytest.raises(FunctionsError) as refused:
            call_start_event(stream=wrong)
        assert refused.value.code == "invalid_request" and "CallStream" in refused.value.message


def test_run_local_offers_the_stream_as_the_server_does(tmp_path):
    root = _folder(tmp_path)
    kept = tmp_path / "handed.json"
    run = run_local(root, call_start_event(), secrets={"OUT": str(kept)})
    assert run.ok and run.response["dire"] == "Bonjour, je vous écoute."
    handed = json.loads(kept.read_text(encoding="utf-8"))
    assert handed["url"].startswith("wss://example.com/technas/streams/") and len(handed["secret"]) == 43 and handed["video"] is True
    assert handed["secret"] not in run.logs.split("printed")[0] and "secret='***'" in run.logs       # ctx.log
    run = run_local(root, call_start_event(stream={**OFFER, "video": True}), secrets={"OUT": str(kept)})
    assert json.loads(kept.read_text(encoding="utf-8")) == {"url": URL, "secret": SECRET, "video": True}
    with pytest.raises(FunctionsError) as never:
        run_local(root, {"type": "call.stream", "from": "22890000000"})
    assert never.value.code == "invalid_request" and "event is a JSON object with a `type` among" in never.value.message


def test_run_local_refuses_a_stream_for_a_bot_that_declares_none(tmp_path):
    root = _folder(tmp_path, STREAM_BOT.replace(
        'bot.call_stream(audio=True, video=True, fps=5, announce="  Cet appel est écouté par notre assistant.  ")\n', "")
        .replace('ctx.log("stream", call.stream, call.stream.secret, call.stream.url)', 'ctx.log("stream", call.stream)')
        .replace('print("printed", call.stream.secret)', "").replace("if out:", "if False:"))
    run = run_local(root, call_start_event(), secrets={"OUT": "nowhere"})
    assert run.ok and "stream None" in run.logs
    with pytest.raises(FunctionsError) as refused:
        run_local(root, call_start_event(stream=OFFER))
    assert refused.value.code == "invalid_request" and "declares no stream" in refused.value.message


# ── The command ──────────────────────────────────────────────────────────────────────────────

def test_run_never_shows_the_secret_even_when_the_code_prints_it(tmp_path):
    root, kept = _folder(tmp_path), tmp_path / "handed.json"
    for more in ([], ["--json"], ["--raw"]):
        code, out, err, seen = _run(["run", str(root), "--call-start", "--secret", f"OUT={kept}", *more])
        handed = json.loads(kept.read_text(encoding="utf-8"))
        assert code == 0 and seen == [] and len(handed["secret"]) == 43, err
        assert handed["secret"] not in out + err and handed["url"].rsplit("/", 1)[1] not in out + err, more
    code, out, err, _ = _run(["run", str(root), "--call-start", "--secret", f"OUT={kept}"])
    assert "Bot (voice) › Bonjour, je vous écoute." in out and "printed ***" in out
    assert "CallStream(url='wss://example.com/technas/streams/***', secret='***', audio=True, video=True, fps=5)" in out


def _reads_when_handed(kept: Path, got: Dict[str, Any]) -> threading.Thread:
    """The server of the bot's owner, here a thread: it waits for what the bot hands over, then reads the stream."""
    def serve() -> None:
        deadline = time.monotonic() + 20
        while not kept.exists() or not kept.read_text(encoding="utf-8").endswith("}"):
            if time.monotonic() > deadline:
                return
            time.sleep(0.02)
        handed = json.loads(kept.read_text(encoding="utf-8"))
        got["handed"] = handed
        try:
            got["frames"], got["reading"] = asyncio.run(_read(handed["url"], handed["secret"]))
        except Exception as error:      # said by the test that reads `got`
            got["error"] = error

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return thread


def test_run_serves_the_stream_of_a_call_for_the_reader_of_your_server(tmp_path):
    root, kept, got = _folder(tmp_path), tmp_path / "handed.json", {}
    sound = _wav(tmp_path / "hello.wav", bytes(range(1, 201)) * 32)                # 6,400 bytes: 0.2 s
    (tmp_path / "face.jpg").write_bytes(JPEG + b"\x00own")
    reader = _reads_when_handed(kept, got)
    code, out, err, seen = _run(["run", str(root), "--call-stream", "--stream-audio", str(sound), "--stream-video",
                                 str(tmp_path / "face.jpg"), "--secret", f"OUT={kept}"])
    reader.join(20)
    assert code == 0 and seen == [] and "error" not in got, (err, got.get("error"))
    handed, frames, reading = got["handed"], got["frames"], got["reading"]
    assert handed["url"].startswith("ws://127.0.0.1:") and "/fonctions/flux/" in handed["url"] and handed["video"] is True
    assert reading.ended and reading.format == Format(1, AudioTrack(), VideoTrack(fps=5))
    sounds = [frame for frame in frames if isinstance(frame, Audio)]
    assert len(sounds) == 10 and b"".join(frame.pcm for frame in sounds) == bytes(range(1, 201)) * 32
    assert [frame.jpeg for frame in frames if isinstance(frame, Video)] == [JPEG + b"\x00own"]
    assert "Bot (voice) › Bonjour, je vous écoute." in out
    assert "served at ws://127.0.0.1:" in err and "/fonctions/flux/***" in err and "on this machine only" in err
    assert "It carries the sound and 5 images a second, for 0.2 s once your reader connects" in err
    assert "stream ended · 1 reader, 10 frames of sound, 1 image" in err
    assert handed["secret"] not in out + err and handed["url"].rsplit("/", 1)[1] not in out + err


def test_run_says_when_no_reader_came(tmp_path, monkeypatch):
    from technas import cli

    monkeypatch.setattr(cli, "_STREAM_WAIT", 0.2)
    code, out, err, _ = _run(["run", str(_folder(tmp_path)), "--call-stream", "--stream-seconds", "0.1", "--secret",
                              f"OUT={tmp_path / 'handed.json'}"])
    assert code == 1 and "Bot (voice) › Bonjour, je vous écoute." in out
    assert "no reader came: in @bot.on_call_start, give call.stream.url and call.stream.secret to your server" in err


def test_run_with_json_keeps_standard_output_for_the_run(tmp_path):
    root, kept, got = _folder(tmp_path), tmp_path / "handed.json", {}
    reader = _reads_when_handed(kept, got)
    code, out, err, _ = _run(["run", str(root), "--call-stream", "--stream-seconds", "0.1", "--secret", f"OUT={kept}", "--json"])
    reader.join(20)
    assert code == 0 and err == "" and json.loads(out)["response"]["dire"] == "Bonjour, je vous écoute."
    assert len(got["frames"]) == 5 and got["handed"]["secret"] not in out


@pytest.mark.parametrize("argv, said", [
    (["--call-start", "--stream-audio", "hello.wav"], "--stream-audio goes with --call-stream"),
    (["--message", "42", "--stream-video", "face.jpg"], "--stream-video goes with --call-stream"),
    (["--call-speech", "Allô", "--stream-seconds", "3"], "--stream-seconds goes with --call-stream"),
    (["--call-start", "--stream-port", "8788"], "--stream-port goes with --call-stream"),
    (["--call-stream", "--call-start"], "say what to play"),
    (["--call-stream", "--stream-audio", "missing.wav"], "--stream-audio: missing.wav is not a file of this machine"),
    (["--call-stream", "--stream-video", "missing.jpg"], "--stream-video: missing.jpg is not a file of this machine"),
    (["--call-stream", "--stream-seconds", "0"], "--stream-seconds is how long the stream plays"),
    (["--call-stream", "--stream-seconds", "bientôt"], "invalid float value"),
    (["--call-stream", "--stream-port", "70000"], "--stream-port is a port of this machine"),
])
def test_run_refuses_a_wrong_stream(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_run_refuses_a_stream_the_bot_does_not_ask_for(tmp_path):
    sound = _wav(tmp_path / "hello.wav", bytes(640))
    plain = _folder(tmp_path, STREAM_BOT.split("bot.call_stream(")[0] + "bot.on_call_speech(lambda turn: 'Je note.')\nhandle = bot.handle\n")
    code, _, err, _ = _run(["run", str(plain), "--call-stream"])
    assert code == 2 and "this bot declares no stream: add bot.call_stream(audio=True)" in err
    (tmp_path / "v").mkdir()
    images_only = _folder(tmp_path / "v", STREAM_BOT.replace("audio=True, video=True", "audio=False, video=True"))
    code, _, err, _ = _run(["run", str(images_only), "--call-stream", "--stream-audio", str(sound)])
    assert code == 2 and "--stream-audio: this bot asks for no sound" in err
    (tmp_path / "a").mkdir()
    sound_only = _folder(tmp_path / "a", STREAM_BOT.replace("audio=True, video=True", "audio=True, video=False"))
    (tmp_path / "face.jpg").write_bytes(JPEG)
    code, _, err, _ = _run(["run", str(sound_only), "--call-stream", "--stream-video", str(tmp_path / "face.jpg")])
    assert code == 2 and "--stream-video: this bot asks for no image" in err


def test_invoke_has_no_stream_to_serve():
    code, _, err, seen = _run(["invoke", NAME, "--call-stream"])
    assert code == 2 and seen == [] and "--call-stream serves the stream of a call on THIS machine" in err
    assert "technas run . --call-stream" in err


def test_check_says_that_your_server_reads_the_stream(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0 and "call.start, call.speech, call.stream" in out
    assert ("your code answers each turn (on_call_speech); your server reads the sound and 5 images a second of each "
            "call live (call_stream), and the caller is told first that the call is listened to") in out
    (tmp_path / "y").mkdir()
    sound_only = _folder(tmp_path / "y", STREAM_BOT.replace("audio=True, video=True", "audio=True, video=False"))
    assert "your server reads the sound of each call live (call_stream)" in _run(["check", str(sound_only)])[1]


def test_the_help_and_the_mcp_server_know_the_stream(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        for option in ("--call-stream", "--stream-audio FILE.wav", "--stream-video FILE.jpg", "--stream-seconds SECONDS",
                       "--stream-port PORT"):
            assert option in helped, (command, option)
    helped = subprocess.run([sys.executable, "-m", "technas", "run", "--help"], capture_output=True, text=True).stdout
    assert "technas run my_bot --call-stream --stream-audio hello.wav" in helped
    tools = {tool.name: tool for tool in mcp.TOOLS}
    assert {"call_stream", "stream_audio", "stream_video", "stream_seconds"} <= set(tools["technas_run"].properties)
    assert "`call_stream`" in tools["technas_run"].description and "technas_run only" in tools["technas_run"].properties["call_stream"]["description"]
    kept, got = tmp_path / "handed.json", {}
    root = _folder(tmp_path, STREAM_BOT.replace('ctx.secret("OUT")', repr(str(kept))))
    reader = _reads_when_handed(kept, got)
    text, failed = _call("technas_run", {"directory": str(root), "call_stream": True, "stream_seconds": 0.1})
    reader.join(20)
    assert not failed and json.loads(text)["response"]["dire"] == "Bonjour, je vous écoute.", text
    assert len(got["frames"]) == 5 and got["handed"]["secret"] not in text
    text, failed = _call("technas_run", {"directory": str(root), "call_stream": "yes"})
    assert failed and "`call_stream` is true or false." in text
    text, failed = _call("technas_run", {"directory": str(root), "call_stream": True, "stream_seconds": "3"})
    assert failed and "`stream_seconds` is a number of seconds." in text


def test_the_terminal_shows_nothing_of_the_offer():
    style = _tui.Style()
    event = {"type": "call.start", "call": "k3J9xQ2mLp", "from": "22890000000", "stream": OFFER}
    drawn = "\n".join(_tui.said(style, event) + _tui.answer(style, {"dire": "Bonjour, je vous écoute."}, event))
    assert SECRET not in drawn and IDENT not in drawn and "Bonjour, je vous écoute." in drawn


# ── The guide, the models, the docs ──────────────────────────────────────────────────────────

def test_the_guide_tells_the_stream_and_its_examples_run():
    told = _guide.CALLS["stream"]
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_STREAM, "guide", "exec"), scope)
    assert told["example"] == _guide.EXAMPLE_CALL_STREAM and told["reader"] == _guide.EXAMPLE_STREAM_READER
    manifest = scope["bot"].manifest()
    assert {"evenements": manifest["evenements"], "flux": manifest["flux"]} == told["manifest"]
    rules = " ".join(told["rules"])
    for said in ("bot.call_stream(audio=True, video=False, fps=5, announce=None, send_audio=False, send_video=False, interruptible=True)", "1 to 15", "10 to 300 characters",
                 "The caller is always told", "the announcement is not optional", "call.stream (None for a bot without",
                 "Authorization: Bearer <secret>", "never in an address", "technas.stream.connect(url, secret)",
                 'pip install "technas[stream]"', "One client per call", "technas run my_bot --call-stream",
                 "16,000 Hz", "never log them", "On a real call: call.stream can be None",
                 "its first instant is above 0", "says the current state", "Nothing is kept for a reader that connects late"):
        assert said in rules, said
    assert "4 bytes, unsigned, big-endian" in told["frame"]
    assert "technas run my_bot --call-stream --stream-audio hello.wav --stream-video face.jpg" in _guide.CALLS["try"]
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert "call.stream" not in events and "stream: {id, url" in events["call.start"]["rules"]
    assert "call.stream" in _guide.WIRE["manifest"]["evenements"]
    assert _guide.WIRE["manifest"]["flux"] == {"audio": True, "video": True, "images_par_s": 5, "annonce": "…"}
    code, text, _, _ = _run(["guide"])
    assert code == 0 and "The live stream of a call, read by your server" in text and "Your server (not the hosted bot):" in text
    assert "    async with connect(url, secret) as stream:" in text and "    bot.call_stream(audio=True, video=True, fps=5)" in text
    assert "CallStream" in [cls["name"] for cls in json.loads(_run(["guide", "--json"])[1])["classes"]]


def test_the_reader_of_the_guide_reads_a_stream(capsys):
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_STREAM_READER, "guide", "exec"), scope)

    async def play() -> None:
        async with replay(video=True, fps=5, seconds=1, camera_off=(0.2, 0.6), speed=0) as played:
            await scope["follow"](played.url, played.secret)

    asyncio.run(play())
    assert capsys.readouterr().out.splitlines() == ["camera off at 200 ms", "camera on at 600 ms",
                                                    "call over: 1.0 s of sound, 3 images"]


def test_the_bot_of_the_guide_hands_the_stream_to_its_server(monkeypatch):
    import urllib.request

    scope: dict = {}
    exec(compile(_guide.EXAMPLE_CALL_STREAM, "guide", "exec"), scope)
    sent: List[Any] = []

    class Answer:
        def close(self) -> None:
            pass

    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout=None: sent.append(request) or Answer())
    spoken = scope["bot"].test_call_start(secrets={"API_KEY": "cle"}, stream=CallStream.from_event({**OFFER, "video": True}))
    assert spoken.say.sentence == "Bonjour, je vous écoute."
    request, = sent
    assert request.full_url == "https://api.example.com/calls" and SECRET not in request.full_url
    assert json.loads(request.data) == {"call": "essai", "url": URL, "secret": SECRET}


def test_the_models_of_init_do_not_ask_every_new_bot_for_a_stream():
    for model in (_templates.PYTHON_MORE, _templates.PYTHON_TEST):
        assert "call_stream" not in model and "call.stream" not in model


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_stream(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("bot.call_stream(", "call.stream", "technas.stream", "connect(url, secret)", "Audio", "Video", "Camera",
                 "Authorization: Bearer", "technas[stream]", "technas run . --call-stream", "0.84.0", "replay("):
        assert said in text, f"{name}: {said}"
    assert SECRET not in text


@pytest.mark.parametrize("name, said", [
    ("README.md", "the announcement is mandatory"),
    ("README.fr.md", "l'annonce est obligatoire"),
    ("AGENTS.md", "l'annonce est obligatoire"),
    ("llms.txt", "l'annonce est obligatoire"),
])
def test_the_docs_say_that_the_caller_is_always_told(name, said):
    assert said in (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")


def test_the_changelog_tells_the_version():
    text = (Path(__file__).resolve().parent.parent / "CHANGELOG.md").read_text(encoding="utf-8")
    section = next(part for part in text.split("## ") if part.startswith("0.84.0\n"))
    assert "bot.call_stream" in section
