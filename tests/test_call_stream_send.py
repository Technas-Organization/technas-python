"""0.87.0: what a server SENDS into a call, on the stream it reads. ``bot.call_stream(send_audio=True,
send_video=True)`` declares it, ``call.stream.send`` and ``stream.format.send`` say what Technas grants, and
``stream.send_audio(pcm)``, ``stream.send_video(jpeg)``, ``stream.flush()`` send. And the certificates of a Python
that has none. No test here places a call or reaches a real network: the streams are served on this machine."""

from __future__ import annotations

import asyncio
import json
import shutil
import ssl
import struct
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pytest

import technas
from technas import _guide, stream
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, CallStream, CallStreamSend, Say
from technas.stream import (Audio, AudioTrack, Flush, Format, SendFormat, SendVideoTrack, StreamError, Unknown,
                            connect, decode, encode, replay)
from tests.test_call_stream import (IDENT, JPEG, OFFER, SECRET, STREAM_BOT, URL, Hub, _bot, _folder, _frame, _manifest,
                                    _wav)
from tests.test_cli_calls import _run

websockets_server = pytest.importorskip("websockets.asyncio.server")

ROOT = Path(__file__).resolve().parent.parent
TRACK = {"format": "s16le", "rate": 16000, "channels": 1, "frame_ms": 20}
SENDS = {"audio": TRACK, "video": {"format": "jpeg", "max_fps": 15}}


def _header(send: Any = SENDS, **more: Any) -> str:
    return json.dumps({"v": 1, "audio": TRACK, "video": None, **({} if send is ... else {"send": send}), **more})


class Taking(Hub):
    """A hub that says ``header`` then keeps every message the reader sends, until the reader leaves."""

    def __init__(self, header: str) -> None:
        self.got: List[Any] = []

        async def play(connection: Any) -> None:
            await connection.send(header)
            async for message in connection:
                self.got.append(message)

        super().__init__(play)


async def _sending(header: str, act: Any) -> List[Any]:
    """What a hub received from a reader that runs ``act(stream)``."""
    async with Taking(header) as hub:
        async with connect(hub.url, SECRET) as reading:
            await act(reading)
        for _ in range(100):                    # the hub reads what was sent before the reader left
            await asyncio.sleep(0.01)
            if not hub._server.connections:
                break
        return hub.got


def _refused(header: str, act: Any) -> Tuple[StreamError, List[Any]]:
    told: List[StreamError] = []

    async def trying(reading: stream.Stream) -> None:
        with pytest.raises(StreamError) as refused:
            await act(reading)
        told.append(refused.value)

    got = asyncio.run(_sending(header, trying))
    return told[0], got


# ── The names ────────────────────────────────────────────────────────────────────────────────

def test_the_new_names():
    assert tuple(map(int, technas.__version__.split("."))) >= (0, 87, 0)
    assert "CallStreamSend" in bot_module.__all__
    assert (stream.FRAME_FLUSH, stream.SEND_AUDIO_MIN_BYTES, stream.SEND_AUDIO_MAX_BYTES) == (4, 640, 3200)
    assert (stream.SEND_IMAGE_MAX_BYTES, stream.SEND_MAX_FPS, stream.SEND_AUDIO_AHEAD) == (300_000, 15, 1.0)
    for name in stream.__all__:
        assert hasattr(stream, name), name
    for name in ("Flush", "SendFormat", "SendVideoTrack", "FRAME_FLUSH", "SEND_AUDIO_MIN_BYTES", "SEND_AUDIO_MAX_BYTES",
                 "SEND_IMAGE_MAX_BYTES", "SEND_MAX_FPS", "SEND_AUDIO_AHEAD"):
        assert name in stream.__all__, name


# ── The declaration ──────────────────────────────────────────────────────────────────────────

def test_the_manifest_carries_entrant_only_when_the_server_sends():
    plain = _bot()
    plain.call_stream(audio=True, video=True)
    assert plain.manifest()["flux"] == {"audio": True, "video": True, "images_par_s": 5}        # as before 0.87.0
    off = _bot()
    off.call_stream(send_audio=False, send_video=False)
    assert "entrant" not in off.manifest()["flux"]
    talks = _bot()
    talks.call_stream(send_audio=True)
    assert talks.manifest()["flux"] == {"audio": True, "video": False, "images_par_s": 5,
                                        "entrant": {"audio": True, "video": False}}
    shows = _bot()
    shows.call_stream(video=True, fps=10, send_video=True, announce="Cet appel est écouté par notre assistant.")
    assert shows.manifest()["flux"] == {"audio": True, "video": True, "images_par_s": 10,
                                        "annonce": "Cet appel est écouté par notre assistant.",
                                        "entrant": {"audio": False, "video": True}}
    both = _bot()
    both.call_stream(send_audio=True, send_video=True)
    assert both.manifest()["flux"]["entrant"] == {"audio": True, "video": True}
    for bot in (talks, shows, both):
        assert bot.manifest()["evenements"][-1] == "call.stream"
        assert module._manifest_defects({**bot.manifest(), "entree": "bot.py"}) == []


def test_audio_is_true_when_left_out_and_a_server_that_only_talks_writes_false_in_full():
    listens = _bot()
    listens.call_stream(send_audio=True)                    # audio left out: the bot LISTENS, the caller is told
    assert listens.manifest()["flux"]["audio"] is True
    only = _bot()
    only.call_stream(audio=False, send_audio=True)          # nothing listened to, nothing announced
    assert only.manifest()["flux"] == {"audio": False, "video": False, "images_par_s": 5,
                                       "entrant": {"audio": True, "video": False}}
    assert module._manifest_defects({**only.manifest(), "entree": "bot.py"}) == []
    images = _bot()
    images.call_stream(audio=False, send_video=True)
    assert images.manifest()["flux"]["audio"] is False and images.manifest()["flux"]["entrant"]["video"] is True
    with pytest.raises(BotError) as nothing:                 # neither way: still refused
        _bot().call_stream(audio=False)
    assert "carries the sound, the images, or both" in str(nothing.value) and "send_audio=True" in str(nothing.value)
    with pytest.raises(BotError):
        _bot().call_stream(audio=False, video=False, send_audio=False, send_video=False)
    told = Bot.call_stream.__doc__ or ""
    for said in ("``audio`` is ``True`` when you leave it out, with ``send_audio`` too", "writes ``audio=False`` in full",
                 "bot.call_stream(audio=False, send_audio=True)"):
        assert said in told, said


@pytest.mark.parametrize("asked", [{"send_audio": 1}, {"send_audio": "yes"}, {"send_video": None}, {"send_video": 0}])
def test_what_is_sent_is_true_or_false(asked):
    with pytest.raises(BotError) as refused:
        _bot().call_stream(**asked)
    name = next(iter(asked))
    assert f"bot.call_stream({name}=…): True or False" in str(refused.value)


def test_the_addresses_allowed_are_not_declared_technas_would_refuse_them():
    with pytest.raises(TypeError):
        _bot().call_stream(allow=["203.0.113.4"])                            # not delivered by Technas: not in the SDK
    bot = _bot()
    bot.call_stream(send_audio=True, send_video=True)
    assert "adresses" not in bot.manifest()["flux"]
    defects = module._manifest_defects(_manifest(flux={"audio": True, "adresses": ["203.0.113.4"]}))
    assert len(defects) == 1 and "`flux` is {" in defects[0]


@pytest.mark.parametrize("flux, said", [
    ({"audio": True, "entrant": []}, "`flux.entrant` is {"),
    ({"audio": True, "entrant": True}, "`flux.entrant` is {"),
    ({"audio": True, "entrant": {"audio": 1}}, "`flux.entrant` is {"),
    ({"audio": True, "entrant": {"audio": True, "video": "non"}}, "`flux.entrant` is {"),
    ({"audio": True, "entrant": {"audio": True, "son": True}}, "`flux.entrant` is {"),
    ({"audio": False, "entrant": {"audio": False, "video": False}}, "carries neither the sound nor the images"),
    ({"audio": False, "entrant": {}}, "carries neither the sound nor the images"),
])
def test_a_manifest_that_sends_is_checked_like_the_hub_checks_it(flux, said):
    defects = module._manifest_defects(_manifest(flux=flux))
    assert len(defects) == 1 and said in defects[0], defects


def test_a_manifest_that_sends_and_the_hub_accepts_is_accepted():
    for flux in ({"entrant": {}}, {"entrant": {"audio": True}}, {"entrant": {"video": True}},
                 {"audio": False, "video": False, "entrant": {"audio": True}},
                 {"audio": False, "entrant": {"audio": False, "video": True}},
                 {"audio": True, "video": True, "images_par_s": 15, "annonce": "x" * 10, "entrant": {"audio": True, "video": True}}):
        assert module._manifest_defects(_manifest(flux=flux)) == [], flux


# ── The offer ────────────────────────────────────────────────────────────────────────────────

def test_the_offer_says_what_may_be_sent_and_nothing_when_it_says_nothing():
    plain = CallStream.from_event(OFFER)
    assert plain.send == CallStreamSend(False, False) and plain.send.audio is False and plain.send.video is False
    assert "send" not in plain.to_event() and "send" not in repr(plain)
    for send in (None, "oui", [], {}, {"audio": "true", "video": 1}, {"audio": False, "video": False}):
        offered = CallStream.from_event({**OFFER, "send": send})
        assert offered.send == CallStreamSend(False, False), send
    talks = CallStream.from_event({**OFFER, "send": {"audio": True, "video": False}})
    assert (talks.send.audio, talks.send.video) == (True, False)
    assert talks.to_event() == {**OFFER, "send": {"audio": True, "video": False}}
    assert CallStream.from_event(talks.to_event()) == talks and talks != plain
    assert SECRET not in repr(talks) and "send_audio=True, send_video=False" in repr(talks)
    built = CallStream(URL, SECRET, audio=False, send_audio=True, send_video=True)
    assert (built.audio, built.send.audio, built.send.video) == (False, True, True)
    loose = CallStream(URL, SECRET, send_audio=1, send_video="yes")        # type: ignore[arg-type]
    assert loose.send == CallStreamSend(False, False)       # only True grants
    with pytest.raises(AttributeError):
        built.send = CallStreamSend(False, False)           # type: ignore[misc]
    with pytest.raises(Exception):
        built.send.audio = False                            # type: ignore[misc]


def test_the_local_try_offers_to_send_what_the_bot_declares():
    from technas.bot import _local_stream

    assert "send" not in _local_stream({"audio": True})
    assert _local_stream({"audio": False, "entrant": {"audio": True}})["send"] == {"audio": True, "video": False}
    assert _local_stream({"entrant": {"audio": True, "video": True}})["send"] == {"audio": True, "video": True}
    seen: List[Any] = []
    bot = Bot("parle")

    @bot.on_call_start
    def greet(call: Any) -> Say:
        seen.append(call.stream)
        return Say("Bonjour.")

    bot.on_call_speech(lambda turn: "Je note.")
    bot.call_stream(audio=False, send_audio=True)
    bot.test_call_start()
    assert seen[0].audio is False and (seen[0].send.audio, seen[0].send.video) == (True, False)


# ── The first message ────────────────────────────────────────────────────────────────────────

def test_the_first_message_says_what_may_be_sent():
    assert Format.parse(_header(...)).send == SendFormat(None, None)                 # absent: nothing
    assert Format.parse(_header(None)).send == SendFormat(None, None)                # null: nothing
    assert Format.parse(_header({"audio": None, "video": None})).send == SendFormat(None, None)   # declared, switched off
    assert Format.parse(_header("oui")).send == SendFormat(None, None)
    both = Format.parse(_header())
    assert both.send == SendFormat(AudioTrack("s16le", 16000, 1, 20), SendVideoTrack("jpeg", 15))
    assert Format.parse(_header({"audio": TRACK})).send == SendFormat(AudioTrack(), None)
    assert Format.parse(_header({"video": {"format": "jpeg", "max_fps": 10}})).send.video == SendVideoTrack("jpeg", 10)
    only = Format.parse(json.dumps({"v": 1, "audio": None, "video": None, "send": SENDS}))
    assert only.audio is None and only.video is None and only.send.audio is not None      # a server that only talks
    assert both.to_wire()["send"] == SENDS and Format.parse(json.dumps(both.to_wire())) == both
    assert "send" not in Format(1, AudioTrack(), None).to_wire()                          # as before 0.87.0


def test_a_flush_is_a_frame_of_type_4_with_no_payload():
    assert encode(Flush(7)) == b"\x04\x00\x00\x00\x07" and decode(b"\x04\x00\x00\x00\x07") == Flush(7)
    assert decode(_frame(4, 7, b"x")) == Unknown(4, b"x", 7)


# ── Sending ──────────────────────────────────────────────────────────────────────────────────

def test_a_sound_of_20_ms_leaves_as_one_frame_of_type_1():
    pcm = bytes(range(256)) * 2 + bytes(128)
    got = asyncio.run(_sending(_header(), lambda reading: reading.send_audio(pcm)))
    assert len(got) == 1 and got[0][0] == 1 and got[0][5:] == pcm
    kind, at_ms = struct.unpack(">BI", got[0][:5])
    assert kind == 1 and 0 <= at_ms < 5000                                   # the instant since the stream opened
    for given in (bytearray(pcm), memoryview(pcm)):
        assert asyncio.run(_sending(_header(), lambda reading: reading.send_audio(given)))[0][5:] == pcm


@pytest.mark.parametrize("size, sizes", [
    (640, [640]), (642, [642]), (1278, [1278]), (1280, [640, 640]), (2000, [640, 640, 720]),
    (3200, [640] * 5), (3202, [640, 640, 640, 640, 642]), (6400, [640] * 10),
])
def test_a_longer_sound_is_cut_in_frames_of_20_ms_and_the_last_carries_what_is_left(size, sizes):
    pcm = bytes(index % 251 for index in range(size))
    got = asyncio.run(_sending(_header(), lambda reading: reading.send_audio(pcm)))
    assert [len(frame) - 5 for frame in got] == sizes and all(frame[0] == 1 for frame in got)
    assert b"".join(frame[5:] for frame in got) == pcm                       # nothing lost, nothing added, in order


def test_no_frame_cut_is_outside_what_technas_takes():
    for size in range(640, 9000, 2):
        cut = stream._cut(bytes(size))
        assert sum(map(len, cut)) == size
        assert all(640 <= len(chunk) <= 3200 and len(chunk) % 2 == 0 for chunk in cut), size
        assert all(len(chunk) == 640 for chunk in cut[:-1]) and len(cut[-1]) < 1280


@pytest.mark.parametrize("pcm, said", [
    (bytes(641), "641 bytes is half a sample"),
    (bytes(1), "1 bytes is half a sample"),
    (bytes(638), "638 bytes is less than 20 ms of sound (640 bytes at 16,000 Hz)"),
    (b"", "0 bytes is less than 20 ms"),
    ("son", "pcm is bytes"),
    (None, "pcm is bytes"),
])
def test_a_sound_technas_would_not_take_is_refused_and_nothing_is_sent(pcm, said):
    told, got = _refused(_header(), lambda reading: reading.send_audio(pcm))
    assert told.code == "invalid_frame" and said in told.message and got == []


@pytest.mark.parametrize("jpeg, said", [
    (b"\x89PNG\r\n\x1a\n" + bytes(100), "these 108 bytes are not a JPEG (a JPEG starts with FF D8)"),
    (b"", "these 0 bytes are not a JPEG"),
    (b"\xff", "not a JPEG"),
    (b"\xff\xd8" + bytes(300_000 - 1), "this image has 300,001 bytes, Technas takes 300,000 at most"),
    ("image", "jpeg is the bytes of one whole JPEG"),
])
def test_an_image_technas_would_not_take_is_refused_and_nothing_is_sent(jpeg, said):
    told, got = _refused(_header(), lambda reading: reading.send_video(jpeg))
    assert told.code == "invalid_frame" and said in told.message and got == []


def test_an_image_leaves_as_one_frame_of_type_2_up_to_300_000_bytes():
    largest = b"\xff\xd8" + bytes(300_000 - 2)

    async def act(reading: stream.Stream) -> None:
        await reading.send_video(JPEG)
        await reading.send_video(largest)
        await reading.send_video(b"\xff\xd8")               # what starts as a JPEG is sent: Technas judges the rest

    got = asyncio.run(_sending(_header(), act))
    assert [(frame[0], len(frame) - 5) for frame in got] == [(2, len(JPEG)), (2, 300_000), (2, 2)]
    assert got[0][5:] == JPEG and got[1][5:] == largest


@pytest.mark.parametrize("header, call, what", [
    (_header(...), "send_audio", "audio"), (_header(None), "send_audio", "audio"),
    (_header({"audio": None, "video": SENDS["video"]}), "send_audio", "audio"),
    (_header({"audio": None, "video": SENDS["video"]}), "flush", "audio"),
    (_header(...), "flush", "audio"),
    (_header(...), "send_video", "video"), (_header({"audio": TRACK, "video": None}), "send_video", "video"),
    (_header({"audio": TRACK}), "send_video", "video"),
])
def test_what_technas_did_not_grant_is_refused_before_anything_is_sent(header, call, what):
    given = {"send_audio": (bytes(640),), "send_video": (JPEG,), "flush": ()}[call]
    told, got = _refused(header, lambda reading: getattr(reading, call)(*given))
    assert told.code == "not_granted" and got == []
    assert f"stream.format.send.{what} is None" in told.message and f"call.stream.send.{what}" in told.message
    assert ("bot.call_stream(send_audio=True)" if what == "audio" else "bot.call_stream(send_video=True)") in told.message
    assert ("video call on Technas Chat" in told.message) is (what == "video")
    assert "Nothing was sent" in told.message


def test_flush_sends_a_frame_of_type_4_and_nothing_else():
    got = asyncio.run(_sending(_header({"audio": TRACK, "video": None}), lambda reading: reading.flush()))
    assert len(got) == 1 and got[0][0] == 4 and len(got[0]) == 5


def test_nothing_is_sent_before_the_stream_is_open_nor_after_it_closed():
    async def play() -> Tuple[StreamError, StreamError, StreamError]:
        async with Taking(_header()) as hub:
            reading = connect(hub.url, SECRET)
            with pytest.raises(StreamError) as early:
                await reading.send_audio(bytes(640))
            async with reading:
                pass
            with pytest.raises(StreamError) as late:
                await reading.send_audio(bytes(640))
            with pytest.raises(StreamError) as flushed:
                await reading.flush()
            assert hub.got == []
            return early.value, late.value, flushed.value

    early, late, flushed = asyncio.run(play())
    assert early.code == "invalid_request" and "not open yet" in early.message
    assert late.code == "closed" and flushed.code == "closed" and "nothing can be sent any more" in late.message


def test_a_connection_that_broke_says_closed_when_the_server_sends():
    async def play() -> StreamError:
        async def hub(connection: Any) -> None:
            await connection.send(_header())
            await connection.close(4000, "replaced")

        async with Hub(hub) as served:
            async with connect(served.url, SECRET) as reading:
                await asyncio.sleep(0.2)
                with pytest.raises(StreamError) as told:
                    for _ in range(50):
                        await reading.send_audio(bytes(640))
                return told.value

    told = asyncio.run(play())
    assert (told.code, told.close_code) == ("closed", 4000)


def test_a_long_sound_is_sent_at_the_pace_of_a_call_one_second_ahead():
    async def play(seconds: float) -> Tuple[float, int]:
        async with Taking(_header()) as hub:
            async with connect(hub.url, SECRET) as reading:
                started = time.monotonic()
                await reading.send_audio(bytes(int(seconds * 32000)))
                took = time.monotonic() - started
            await asyncio.sleep(0.1)
            return took, sum(len(frame) - 5 for frame in hub.got)

    took, sent = asyncio.run(play(1.0))
    assert took < 0.4 and sent == 32000                      # a second or less: at once
    took, sent = asyncio.run(play(1.6))
    assert 0.5 <= took < 1.5 and sent == 51200               # 0.6 s past the second ahead: it waited for them


def test_the_pace_counts_what_earlier_calls_already_sent():
    async def play() -> float:
        async with Taking(_header()) as hub:
            async with connect(hub.url, SECRET) as reading:
                started = time.monotonic()
                for _ in range(4):
                    await reading.send_audio(bytes(12800))   # 4 × 0.4 s, back to back
                return time.monotonic() - started

    assert 0.5 <= asyncio.run(play()) < 1.5                  # 1.6 s of sound, one second ahead


def test_flush_stops_a_sound_being_sent_and_the_next_one_starts_at_once():
    async def play() -> Tuple[List[Any], float]:
        async with Taking(_header()) as hub:
            async with connect(hub.url, SECRET) as reading:
                long = asyncio.ensure_future(reading.send_audio(bytes(32000 * 5)))      # 5 s
                await asyncio.sleep(0.3)
                await reading.flush()
                await asyncio.wait_for(long, 1)             # it returns: the rest is not sent
                started = time.monotonic()
                await reading.send_audio(bytes([7]) * 16000)        # 0.5 s: the clock of the pace starts again
                took = time.monotonic() - started
            await asyncio.sleep(0.1)
            return hub.got, took

    got, took = asyncio.run(play())
    kinds = [frame[0] for frame in got]
    assert kinds.count(4) == 1
    assert b"".join(frame[5:] for frame in got[kinds.index(4) + 1:]) == bytes([7]) * 16000
    before = kinds[:kinds.index(4)]
    assert all(kind == 1 for kind in before) and 50 <= len(before) < 100       # about 1.3 s of the 5, never all
    assert kinds[kinds.index(4) + 1:] == [1] * 25 and took < 0.3


# ── The replay takes what is sent ────────────────────────────────────────────────────────────

def test_replay_takes_and_counts_what_the_server_sends():
    async def play() -> stream.Replay:
        async with replay(seconds=0.6, send_audio=True, send_video=True) as played:
            assert played.send_audio and played.send_video
            assert played.to_event()["send"] == {"audio": True, "video": True}
            async with connect(played.url, played.secret) as reading:
                assert reading.format.send == SendFormat(AudioTrack(), SendVideoTrack())
                await reading.send_audio(bytes(2000))        # 640, 640, 720
                await reading.send_video(JPEG)
                await reading.send_video(JPEG)
                await reading.flush()
                await reading.send_audio(bytes(640))
                frames = [frame async for frame in reading]
                assert len(frames) == 30 and all(isinstance(frame, Audio) for frame in frames) and reading.ended
            return played

    played = asyncio.run(play())
    assert (played.received_audio_frames, played.received_images, played.received_flushes) == (4, 2, 1)
    assert played.received_audio_seconds == pytest.approx(2640 / 32000)
    assert (played.received_ignored, played.received_dropped) == (0, 0)
    assert "received_audio_frames=4, received_images=2, received_flushes=1" in repr(played)
    assert played.secret not in repr(played)


def test_replay_says_nothing_of_sending_when_nothing_is_taken():
    async def play() -> Tuple[stream.Replay, Format]:
        async with replay(seconds=0.1, speed=0) as played:
            async with connect(played.url, played.secret) as reading:
                return played, reading.format

    played, told = asyncio.run(play())
    assert "send" not in played.to_event() and "send" not in told.to_wire() and "received" not in repr(played)
    assert not played.send_audio and not played.send_video and told.send == SendFormat(None, None)


def test_a_stream_the_server_only_talks_on_stays_open_for_its_length():
    async def play() -> Tuple[float, stream.Replay, List[Any], bool, Format]:
        async with replay(audio=False, send_audio=True, seconds=0.5) as played:
            assert played.to_event()["audio"] is False and played.to_event()["send"] == {"audio": True, "video": False}
            started = time.monotonic()
            async with connect(played.url, played.secret) as reading:
                await reading.send_audio(bytes(6400))
                frames = [frame async for frame in reading]
                return time.monotonic() - started, played, frames, reading.ended, reading.format

    took, played, frames, ended, told = asyncio.run(play())
    assert 0.4 <= took < 3 and frames == [] and ended and told.audio is None and told.video is None
    assert played.received_audio_frames == 10 and played.audio_frames == 0 and played.finished.is_set()


@pytest.mark.parametrize("asked, said", [
    ({"audio": None}, "a stream carries the sound, the images, or both"),
    ({"audio": False, "video": False, "send_audio": False}, "a stream carries the sound, the images, or both"),
    ({"send_audio": 1}, "replay(send_audio=…): True or False"),
    ({"send_video": "yes"}, "replay(send_video=…): True or False"),
])
def test_replay_refuses_what_it_cannot_take(asked, said):
    async def play() -> None:
        async with replay(**asked):
            pass

    with pytest.raises(StreamError) as refused:
        asyncio.run(play())
    assert refused.value.code == "invalid_request" and said in refused.value.message


def test_replay_ignores_and_counts_what_technas_would_ignore():
    async def play(**asked: Any) -> stream.Replay:
        async with replay(seconds=0.4, **asked) as played:
            async with connect(played.url, played.secret) as reading:
                raw = reading._socket
                for message in (_frame(1, 0, bytes(641)),            # half a sample
                                _frame(1, 0, bytes(638)),            # less than 20 ms
                                _frame(1, 0, bytes(3200)),           # taken when the sound is: 100 ms
                                _frame(2, 0, b"\x89PNG" + bytes(60)),  # not a JPEG
                                _frame(2, 0, JPEG),                  # taken when the images are
                                _frame(4, 0),                        # taken when the sound is
                                _frame(4, 0, b"x"),                  # a flush carries nothing
                                _frame(9, 0, b"later"),              # a type nobody knows
                                _frame(3, 0, b"\x01"),               # the camera is not the server's to say
                                b"\x01\x00",                         # not even a header
                                "hello"):                            # a text
                    await raw.send(message)
                async for _ in reading:
                    pass
            return played

    both = asyncio.run(play(send_audio=True, send_video=True))
    assert (both.received_audio_frames, both.received_images, both.received_flushes, both.received_ignored) == (1, 1, 1, 8)
    assert both.received_audio_seconds == pytest.approx(0.1)
    sound = asyncio.run(play(send_audio=True))
    assert (sound.received_audio_frames, sound.received_images, sound.received_flushes, sound.received_ignored) == (1, 0, 1, 9)
    images = asyncio.run(play(send_video=True))               # a flush goes with the sound
    assert (images.received_audio_frames, images.received_images, images.received_flushes, images.received_ignored) == (0, 1, 0, 10)


def test_a_sound_of_more_than_100_ms_is_ignored_even_when_images_raise_the_bound():
    async def play() -> stream.Replay:
        async with replay(seconds=0.3, send_audio=True, send_video=True) as played:
            async with connect(played.url, played.secret) as reading:
                await reading._socket.send(_frame(1, 0, bytes(3202)))
                await reading._socket.send(_frame(1, 0, bytes(3200)))
                async for _ in reading:
                    pass
            return played

    played = asyncio.run(play())
    assert (played.received_audio_frames, played.received_ignored, played.received_dropped) == (1, 1, 0)


@pytest.mark.parametrize("asked, size, closes", [
    ({}, 1024, None), ({}, 1025, 1009),
    ({"send_audio": True}, 5 + 3200, None), ({"send_audio": True}, 5 + 3201, 1009),
    ({"send_video": True}, 5 + 300_000, None), ({"send_video": True}, 5 + 300_001, 1009),
    ({"send_audio": True, "send_video": True}, 5 + 300_000, None),
    ({"send_audio": True, "send_video": True}, 5 + 300_001, 1009),
])
def test_a_message_past_the_bound_of_what_is_taken_closes_the_connection(asked, size, closes):
    async def play() -> Tuple[Optional[int], bool]:
        async with replay(seconds=0.3, **asked) as played:
            async with connect(played.url, played.secret) as reading:
                await reading._socket.send(b"\x09" + bytes(size - 1))        # a type nobody knows, of this size
                try:
                    async for _ in reading:
                        pass
                except StreamError as closed:
                    return closed.close_code, reading.ended
                return None, reading.ended

    assert asyncio.run(play()) == (closes, closes is None)


def test_a_text_stays_bounded_to_1_kb_even_when_the_server_may_send():
    async def play(text: str) -> Tuple[Optional[int], int]:
        async with replay(seconds=0.3, send_audio=True, send_video=True) as played:
            async with connect(played.url, played.secret) as reading:
                await reading._socket.send(text)
                try:
                    async for _ in reading:
                        pass
                except StreamError as closed:
                    return closed.close_code, played.received_ignored
                return None, played.received_ignored

    assert asyncio.run(play("x" * 1024)) == (None, 1)
    assert asyncio.run(play("x" * 1025)) == (1009, 0)
    assert asyncio.run(play("é" * 513)) == (1009, 0)         # bytes, not characters


def test_replay_counts_as_dropped_what_is_sent_faster_than_technas_takes():
    async def play() -> stream.Replay:
        async with replay(seconds=0.4, send_audio=True, send_video=True) as played:
            async with connect(played.url, played.secret) as reading:
                raw = reading._socket
                for _ in range(50):                          # 5 s of sound at once, past the pace of send_audio
                    await raw.send(_frame(1, 0, bytes(3200)))
                for _ in range(10):                          # 10 images at once
                    await raw.send(_frame(2, 0, JPEG))
                async for _ in reading:
                    pass
            return played

    played = asyncio.run(play())
    assert 30 <= played.received_audio_frames <= 36          # 3 s ahead, and what the clock gave meanwhile
    assert 3 <= played.received_images <= 8                  # a burst of 3, then 15 a second
    assert played.received_dropped == 60 - played.received_audio_frames - played.received_images
    assert played.received_dropped >= 16 and played.received_ignored == 0


def test_send_audio_never_sends_faster_than_the_replay_takes():
    async def play() -> stream.Replay:
        async with replay(audio=False, send_audio=True, seconds=1.2) as played:
            async with connect(played.url, played.secret) as reading:
                await reading.send_audio(bytes(int(32000 * 1.8)))
            return played

    played = asyncio.run(play())
    assert played.received_dropped == 0 and played.received_audio_frames == 90


# ── technas run . --call-stream ──────────────────────────────────────────────────────────────

TALKING_BOT = STREAM_BOT.replace(
    'bot.call_stream(audio=True, video=True, fps=5, announce="  Cet appel est écouté par notre assistant.  ")',
    "bot.call_stream(audio=False, send_audio=True, send_video=True)")


def test_run_takes_and_counts_what_the_server_sends(tmp_path):
    assert "send_audio=True" in TALKING_BOT
    root, kept, got = _folder(tmp_path, TALKING_BOT), tmp_path / "handed.json", {}

    def serve() -> None:
        deadline = time.monotonic() + 20
        while not kept.exists() or not kept.read_text(encoding="utf-8").endswith("}"):
            if time.monotonic() > deadline:
                return
            time.sleep(0.02)
        handed = json.loads(kept.read_text(encoding="utf-8"))

        async def talk() -> None:
            async with connect(handed["url"], handed["secret"]) as reading:
                got["format"] = reading.format
                await reading.send_audio(bytes(6400))
                await reading.send_video(JPEG)
                await reading.flush()
                async for _ in reading:
                    pass
                got["ended"] = reading.ended

        try:
            asyncio.run(talk())
        except Exception as error:      # said by the assertion below
            got["error"] = error

    reader = threading.Thread(target=serve, daemon=True)
    reader.start()
    code, out, err, _ = _run(["run", str(root), "--call-stream", "--stream-seconds", "0.5", "--secret", f"OUT={kept}"])
    reader.join(20)
    assert code == 0 and "error" not in got, (err, got.get("error"))
    assert got["ended"] and got["format"].audio is None and got["format"].send == SendFormat(AudioTrack(), SendVideoTrack())
    assert "It carries nothing, your server only sends, for 0.5 s once your reader connects" in err
    assert ("It takes the sound (stream.send_audio, stream.flush) and images (stream.send_video) your server sends, "
            "with the bounds of Technas, and counts them; it plays none.") in " ".join(err.split())
    assert "received · 0.20 s of sound in 10 frames, 1 image, 1 flush · 0 ignored, 0 sent too fast" in err


def test_run_says_nothing_of_sending_for_a_bot_that_only_listens(tmp_path):
    code, out, err, _ = _run(["run", str(_folder(tmp_path)), "--call-stream", "--stream-seconds", "0.1", "--secret",
                              f"OUT={tmp_path / 'handed.json'}"], )
    assert "received ·" not in err and "It takes the" not in err


def test_check_says_what_your_server_may_send(tmp_path, tmp_path_factory):
    code, out, err, _ = _run(["check", str(_folder(tmp_path, TALKING_BOT))])
    said = " ".join((out + err).split())
    assert code == 0 and "your server may send sound and images into each call (call_stream)" in said
    assert "is told first that the call is listened to" not in said        # nothing is listened to: no announcement
    code, out, err, _ = _run(["check", str(_folder(tmp_path_factory.mktemp("listens"), STREAM_BOT.replace("fps=5,", "fps=5, send_audio=True,")))])
    said = " ".join((out + err).split())
    assert "the caller is told first that the call is listened to; your server may send sound into each call" in said


# ── The certificates of a Python that has none ───────────────────────────────────────────────

@pytest.fixture(scope="module")
def certificate(tmp_path_factory: pytest.TempPathFactory) -> Tuple[Path, Path]:
    """A certificate nobody knows, for 127.0.0.1 and localhost: (certificate, key)."""
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("openssl is not on this machine")
    folder = tmp_path_factory.mktemp("tls")
    made = subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj",
                           "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1", "-keyout",
                           str(folder / "key.pem"), "-out", str(folder / "cert.pem")], capture_output=True, text=True)
    if made.returncode != 0:
        pytest.skip(f"openssl could not write a certificate: {made.stderr[-200:]}")
    return folder / "cert.pem", folder / "key.pem"


async def _over_tls(certificate: Tuple[Path, Path]) -> Tuple[Any, List[Any]]:
    """Reads a stream served over TLS on this machine with that certificate."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(str(certificate[0]), str(certificate[1]))

    async def play(connection: Any) -> None:
        await connection.send(_header(...))
        await connection.send(_frame(1, 20, bytes(640)))
        await connection.send(_frame(0, 40))
        await connection.close(1000)

    server = await websockets_server.serve(play, "127.0.0.1", 0, ssl=context)
    try:
        port = next(iter(server.sockets)).getsockname()[1]
        async with connect(f"wss://127.0.0.1:{port}/fonctions/flux/{IDENT}", SECRET) as reading:
            return reading, [frame async for frame in reading]
    finally:
        server.close()
        await server.wait_closed()


def test_a_certificate_this_python_cannot_check_is_not_technas_being_down(certificate, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.setitem(sys.modules, "certifi", None)                        # certifi is not installed
    with pytest.raises(StreamError) as without:
        asyncio.run(_over_tls(certificate))
    told = without.value
    assert told.code == "certificates" and told.code != "unavailable"
    for said in ("This Python could not check the certificate of 127.0.0.1", "Nothing is wrong at Technas",
                 'pip install "technas[stream]"', "pip install certifi", "Install Certificates.command",
                 "then connect again"):
        assert said in told.message, said
    assert "SSLCertVerificationError" not in told.message and SECRET not in told.message


def test_with_certifi_installed_and_the_check_still_failing_the_message_says_what_else(certificate, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    real = pytest.importorskip("certifi").where()          # the true certifi: it does not know this server
    monkeypatch.setitem(sys.modules, "certifi", types.SimpleNamespace(where=lambda: real))
    with pytest.raises(StreamError) as still:
        asyncio.run(_over_tls(certificate))
    told = still.value
    assert told.code == "certificates" and "certifi is installed and the check still fails" in told.message
    assert "SSL_CERT_FILE" in told.message and "pip install" not in told.message


def test_the_certificates_of_certifi_are_used_when_it_is_installed(certificate, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    # A certifi whose certificates know this server: the stream opens, where it did not without.
    monkeypatch.setitem(sys.modules, "certifi", types.SimpleNamespace(where=lambda: str(certificate[0])))
    reading, frames = asyncio.run(_over_tls(certificate))
    assert frames == [Audio(bytes(640), 20)] and reading.ended


def test_a_certifi_that_cannot_be_read_changes_nothing(monkeypatch):
    def broken() -> str:
        raise RuntimeError("no file")

    monkeypatch.setitem(sys.modules, "certifi", types.SimpleNamespace(where=broken))
    assert stream._certifi_file() is None and isinstance(stream._tls(), ssl.SSLContext)
    monkeypatch.setitem(sys.modules, "certifi", types.SimpleNamespace(where=lambda: "/nowhere/cacert.pem"))
    context = stream._tls()                                                  # a path that is not there: no error
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_the_address_is_still_checked_with_certifi(monkeypatch):
    context = stream._tls()
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname is True


def test_another_failure_of_the_network_is_still_unavailable():
    async def play() -> None:
        async with connect("wss://127.0.0.1:1/fonctions/flux/" + IDENT, SECRET, open_timeout=3):
            pass

    with pytest.raises(StreamError) as refused:
        asyncio.run(play())
    assert refused.value.code == "unavailable"


def test_the_extra_installs_certifi():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("stream = "))
    assert '"websockets>=13"' in line and '"certifi"' in line


# ── The guide, the docs ──────────────────────────────────────────────────────────────────────

def test_the_guide_tells_what_a_server_sends_and_its_example_runs():
    told = _guide.CALLS["stream"]
    rules = " ".join(told["rules"])
    for said in ("send_audio=False, send_video=False", "audio=False in full", "call.stream.send",
                 "stream.format.send", "await stream.send_audio(pcm)", "await stream.send_video(jpeg)",
                 "await stream.flush()", "640 bytes", "300,000 bytes", "FF D8", "not_granted", "one second ahead",
                 "may never be played", "The very first frames can be lost", "the caller cuts in",
                 "certificates", "certifi", "received_audio_frames"):
        assert said in rules, said
    assert "allow" not in rules and "adresses" not in rules
    scope: dict = {}
    exec(compile(_guide.EXAMPLE_STREAM_SENDER, "guide", "exec"), scope)
    assert told["sender"] == _guide.EXAMPLE_STREAM_SENDER

    async def play() -> stream.Replay:
        async with replay(audio=False, send_audio=True, seconds=0.5) as played:
            await scope["talk"](played.url, played.secret, bytes(6400))
            return played

    played = asyncio.run(play())
    assert (played.received_audio_frames, played.received_flushes, played.received_ignored) == (10, 0, 0)
    code, text, _, _ = _run(["guide"])
    assert code == 0 and "await stream.send_audio(pcm)" in text
    assert "CallStreamSend" in [cls["name"] for cls in json.loads(_run(["guide", "--json"])[1])["classes"]]


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_what_a_server_sends(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("send_audio=True", "send_video=True", "audio=False", "call.stream.send", "stream.send_audio(",
                 "stream.send_video(", "stream.flush()", "not_granted", "certificates", "certifi", "0.87.0",
                 "received_audio_frames", "FF D8", "300"):
        assert said in text, f"{name}: {said}"
    assert "allow=" not in text and "flux.adresses" not in text and "—" not in text.split("0.87.0", 1)[1][:3000]


def test_the_changelog_tells_the_version():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    top = next(part for part in text.split("## ") if part.startswith("0.87.0\n"))
    for said in ("send_audio", "send_video", "flush", "certifi", "certificates", "audio=False"):
        assert said in top, said
