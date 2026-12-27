"""The live stream of a call (``call.stream``), read on YOUR server: the sound of the caller, the images of the
camera, as bytes.

    from technas.stream import connect, Audio, Video, Camera

    async with connect(url, secret) as stream:          # what your bot received in call.stream, and handed to you
        print(stream.format.audio.rate)                 # 16000
        async for frame in stream:
            if isinstance(frame, Audio):
                recogniser.feed(frame.pcm)              # 20 ms of sound: 16-bit signed little-endian PCM, mono, 16 kHz
            elif isinstance(frame, Video):
                images += 1                             # frame.jpeg: one whole JPEG
            elif isinstance(frame, Camera):
                print("camera on" if frame.on else "camera off", frame.at_ms)
    # here the call is over

How it works. The bot declares the stream (``bot.call_stream(audio=True, video=True, fps=5)``); when a call is
answered, ``@bot.on_call_start`` receives ``call.stream`` (``url``, ``secret``, ``audio``, ``video``, ``fps``) and
gives the two to your server by its own means. Your server opens a WebSocket to ``url`` and proves who it is with
``Authorization: Bearer <secret>``: the secret goes in that header, never in the address. Technas then sends one
text message (the format, ``stream.format``) and binary frames until the call ends.

One frame is 5 bytes then the payload: the type (1 the sound of the caller, 2 an image of the caller, 3 the camera
turned off or back on, 0 the end), the instant in milliseconds since the call started (unsigned, big-endian), then
the bytes. ``decode(frame)`` reads one, with no network.

A caller hears, as the first words of the call, that the call is listened to: Technas says it itself, your bot
only chooses the words (``announce=``).

The sound and the images show a person: never log them. ``repr`` of a frame shows sizes, never bytes.

``connect`` needs the ``websockets`` package: ``pip install "technas[stream]"``. ``decode`` and ``encode`` need
nothing. To write a reader without a real call, ``replay(…)`` serves the same stream on this machine
(``technas run . --call-stream`` does it from the command line).
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import io
import json
import secrets as _random
import struct
import wave

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Mapping, Optional, Tuple, Union
from urllib.parse import urlsplit

from ._version import __version__

__all__ = [
    "connect", "decode", "encode", "replay", "Stream", "Audio", "Video", "Camera", "End", "Unknown", "Frame",
    "Format", "AudioTrack", "VideoTrack", "Replay", "StreamError", "StreamRefused",
    "FRAME_END", "FRAME_AUDIO", "FRAME_VIDEO", "FRAME_CAMERA", "HEADER_BYTES", "AUDIO_RATE", "AUDIO_FRAME_MS",
    "AUDIO_FRAME_BYTES", "MIN_FPS", "MAX_FPS", "DEFAULT_FPS", "MIN_ANNOUNCE", "MAX_ANNOUNCE", "STREAM_PATH",
    "REPLACED_CLOSE",
]

#: The first byte of a frame: what it carries.
FRAME_END, FRAME_AUDIO, FRAME_VIDEO, FRAME_CAMERA = 0, 1, 2, 3
#: A frame starts with its type (1 byte) and its instant (4 bytes, unsigned, big-endian).
HEADER_BYTES = 5
#: The sound: 16-bit signed little-endian PCM, mono, 16,000 Hz, 20 ms a frame (640 bytes).
AUDIO_RATE, AUDIO_CHANNELS, AUDIO_FRAME_MS, AUDIO_FORMAT = 16000, 1, 20, "s16le"
AUDIO_FRAME_BYTES = AUDIO_RATE * AUDIO_FRAME_MS // 1000 * 2
#: Images a second a bot may ask for (``bot.call_stream(fps=…)``), and what it gets when it sets nothing.
MIN_FPS, MAX_FPS, DEFAULT_FPS = 1, 15, 5
#: Characters of the announcement a bot writes (``bot.call_stream(announce=…)``), once stripped.
MIN_ANNOUNCE, MAX_ANNOUNCE = 10, 300
#: Where a stream lives at Technas: ``wss://bot.technas.fr/fonctions/flux/<id>``.
STREAM_PATH = "/fonctions/flux/"
#: The close code a reader receives when another connection to the same stream takes its place.
REPLACED_CLOSE = 4000
#: The largest instant a frame can carry (4 bytes).
_MAX_AT_MS = 0xFFFFFFFF
_JPEG_START = b"\xff\xd8"
#: Sent with the handshake: the edge of Technas refuses a call without one.
_USER_AGENT = f"technas-python/{__version__}"
#: The hosts a stream may be read from without TLS: this machine only (``replay``).
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_INSTALL = 'Reading the stream of a call needs the websockets package: pip install "technas[stream]"'


class StreamError(Exception):
    """What went wrong with a stream. ``code`` is stable: test it, not the message.

    ``invalid_request`` (a wrong address or secret, caught before any network), ``not_installed`` (the
    ``websockets`` package is missing), ``refused`` (``StreamRefused``), ``unavailable`` (Technas could not be
    reached), ``closed`` (the connection broke before the end of the call: ``close_code`` says how),
    ``invalid_frame`` (bytes that are not a frame).
    """

    def __init__(self, code: str, message: str, close_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        #: The WebSocket close code, when the connection was closed (1006: it broke without one).
        self.close_code = close_code


class StreamRefused(StreamError):
    """Technas refused the connection: the stream is unknown or over, the secret is wrong, or streams are not open
    on this Technas. The answer is the same for all four, on purpose. Do not retry with the same address."""

    def __init__(self, message: Optional[str] = None, close_code: Optional[int] = None) -> None:
        super().__init__("refused", message or (
            "Technas refused this stream: it is unknown or already over (a stream lives as long as its call), the "
            "secret is not the one of this stream, or streams are not open on this Technas. Use the url and the "
            "secret of call.stream as @bot.on_call_start received them, while the call is on."), close_code)


def _size(data: bytes) -> str:
    return f"<{len(data):,} bytes>"


@dataclass(frozen=True)
class Audio:
    """The sound of the caller: 20 ms of 16-bit signed little-endian PCM, mono, 16,000 Hz (640 bytes)."""

    #: The samples, as bytes. Never shown by ``repr``.
    pcm: bytes = field(default=b"", repr=False)
    #: Milliseconds since the call started.
    at_ms: int = 0

    def __repr__(self) -> str:
        return f"Audio(pcm={_size(self.pcm)}, at_ms={self.at_ms})"


@dataclass(frozen=True)
class Video:
    """An image of the camera of the caller: one whole JPEG (640 pixels at most on its long side)."""

    #: The bytes of the JPEG. Never shown by ``repr``.
    jpeg: bytes = field(default=b"", repr=False)
    #: Milliseconds since the call started.
    at_ms: int = 0

    def __repr__(self) -> str:
        return f"Video(jpeg={_size(self.jpeg)}, at_ms={self.at_ms})"


@dataclass(frozen=True)
class Camera:
    """The caller turned the camera off (``on`` is ``False``), or back on (``True``)."""

    on: bool = False
    #: Milliseconds since the call started.
    at_ms: int = 0


@dataclass(frozen=True)
class End:
    """The call is over: the last frame of a stream. ``connect`` stops on it and never yields it."""

    #: Milliseconds since the call started.
    at_ms: int = 0


@dataclass(frozen=True)
class Unknown:
    """A frame of a type this version does not know: a newer Technas. ``connect`` skips it."""

    #: The first byte of the frame.
    type: int = 0
    data: bytes = field(default=b"", repr=False)
    at_ms: int = 0

    def __repr__(self) -> str:
        return f"Unknown(type={self.type}, data={_size(self.data)}, at_ms={self.at_ms})"


Frame = Union[Audio, Video, Camera, End, Unknown]


def decode(frame: Union[bytes, bytearray, memoryview]) -> Frame:
    """One binary message of the stream, as an object: ``Audio``, ``Video``, ``Camera`` or ``End``. No network.

        decode(b"\\x01\\x00\\x00\\x00\\x14" + pcm)        # Audio(pcm=<640 bytes>, at_ms=20)

    A type this version does not know gives an ``Unknown`` (a newer Technas). Bytes that are not a frame raise
    ``StreamError`` (``invalid_frame``): fewer than 5 bytes, a sound with half a sample, an image that is not a
    JPEG, a camera state that is neither 0 nor 1.
    """
    if not isinstance(frame, (bytes, bytearray, memoryview)):
        raise StreamError("invalid_frame", f"A frame is bytes (a binary message of the stream), received "
                                           f"{type(frame).__name__}.")
    data = bytes(frame)
    if len(data) < HEADER_BYTES:
        raise StreamError("invalid_frame", f"A frame has at least {HEADER_BYTES} bytes (its type, then its instant "
                                           f"on 4 bytes); this one has {len(data)}.")
    kind, at_ms = struct.unpack(">BI", data[:HEADER_BYTES])
    payload = data[HEADER_BYTES:]
    if kind == FRAME_AUDIO:
        if not payload or len(payload) % 2:
            raise StreamError("invalid_frame", f"A frame of sound carries 16-bit samples, 2 bytes each; this one "
                                               f"carries {len(payload)} bytes.")
        return Audio(payload, at_ms)
    if kind == FRAME_VIDEO:
        if not payload.startswith(_JPEG_START):
            raise StreamError("invalid_frame", f"A frame of video carries one whole JPEG; these {len(payload)} bytes "
                                               "are not one.")
        return Video(payload, at_ms)
    if kind == FRAME_CAMERA:
        if payload not in (b"\x00", b"\x01"):
            raise StreamError("invalid_frame", "A frame of camera carries one byte, 1 (on) or 0 (off); this one "
                                               f"carries {len(payload)} byte{'' if len(payload) == 1 else 's'}.")
        return Camera(payload == b"\x01", at_ms)
    if kind == FRAME_END:
        return End(at_ms)
    return Unknown(kind, payload, at_ms)


def encode(frame: Frame) -> bytes:
    """A frame as the bytes Technas sends: what ``decode`` reads. For a test, or a server that replays a stream."""
    if isinstance(frame, Audio):
        kind, payload = FRAME_AUDIO, bytes(frame.pcm)
    elif isinstance(frame, Video):
        kind, payload = FRAME_VIDEO, bytes(frame.jpeg)
    elif isinstance(frame, Camera):
        kind, payload = FRAME_CAMERA, b"\x01" if frame.on else b"\x00"
    elif isinstance(frame, End):
        kind, payload = FRAME_END, b""
    elif isinstance(frame, Unknown):
        kind, payload = frame.type, bytes(frame.data)
    else:
        raise StreamError("invalid_frame", f"encode takes an Audio, a Video, a Camera or an End, received "
                                           f"{type(frame).__name__}.")
    at_ms = frame.at_ms
    if isinstance(at_ms, bool) or not isinstance(at_ms, int) or not 0 <= at_ms <= _MAX_AT_MS \
            or isinstance(kind, bool) or not isinstance(kind, int) or not 0 <= kind <= 255:
        raise StreamError("invalid_frame", f"at_ms is the milliseconds since the call started, a whole number from 0 "
                                           f"to {_MAX_AT_MS:,}, received {at_ms!r}.")
    return struct.pack(">BI", kind, at_ms) + payload


@dataclass(frozen=True)
class AudioTrack:
    """The sound of a stream, as its first message says it."""

    format: str = AUDIO_FORMAT
    rate: int = AUDIO_RATE
    channels: int = AUDIO_CHANNELS
    frame_ms: int = AUDIO_FRAME_MS


@dataclass(frozen=True)
class VideoTrack:
    """The images of a stream, as its first message says it."""

    format: str = "jpeg"
    fps: int = DEFAULT_FPS


@dataclass(frozen=True)
class Format:
    """The first message of a stream, the only one that is text: what the frames carry (``stream.format``).

        stream.format.audio.rate        # 16000
        stream.format.video             # None when no image is sent (an audio call, or no agreement for the camera)
    """

    #: The version of the format: 1.
    version: int = 1
    audio: Optional[AudioTrack] = None
    video: Optional[VideoTrack] = None

    @staticmethod
    def parse(text: Union[str, bytes]) -> "Format":
        """What the first message says. Raises ``StreamError`` (``invalid_frame``) when it is not the header."""
        try:
            raw = json.loads(text)
        except (TypeError, ValueError):
            raw = None
        if not isinstance(raw, Mapping) or isinstance(raw.get("v"), bool) or not isinstance(raw.get("v"), int):
            raise StreamError("invalid_frame", "A stream opens with one text message, its format: {\"v\": 1, "
                                               "\"audio\": {…}, \"video\": {…} or null}. This one is something else.")

        def number(found: Mapping[str, Any], key: str, default: int) -> int:
            value = found.get(key)
            return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else default

        audio, video = raw.get("audio"), raw.get("video")
        return Format(
            version=raw["v"],
            audio=AudioTrack(format=str(audio.get("format") or AUDIO_FORMAT), rate=number(audio, "rate", AUDIO_RATE),
                             channels=number(audio, "channels", AUDIO_CHANNELS),
                             frame_ms=number(audio, "frame_ms", AUDIO_FRAME_MS)) if isinstance(audio, Mapping) else None,
            video=VideoTrack(format=str(video.get("format") or "jpeg"),
                             fps=number(video, "fps", DEFAULT_FPS)) if isinstance(video, Mapping) else None)

    def to_wire(self) -> Dict[str, Any]:
        """The header as Technas sends it."""
        return {"v": self.version,
                "audio": None if self.audio is None else {"format": self.audio.format, "rate": self.audio.rate,
                                                          "channels": self.audio.channels,
                                                          "frame_ms": self.audio.frame_ms},
                "video": None if self.video is None else {"format": self.video.format, "fps": self.video.fps}}


def _checked(url: Any, secret: Any) -> Tuple[str, str]:
    """(url, secret) once they can be used, or a ``StreamError`` that says what to change."""
    if not isinstance(secret, str) or not secret.strip() or any(sign.isspace() for sign in secret):
        raise StreamError("invalid_request", "connect(url, secret): secret is the secret of call.stream, as "
                                             "@bot.on_call_start received it (stream.secret).")
    if not isinstance(url, str) or not url:
        raise StreamError("invalid_request", "connect(url, secret): url is the address of call.stream, as "
                                             "@bot.on_call_start received it (stream.url).")
    if secret in url:
        raise StreamError("invalid_request", "The secret is in the address: it goes in the Authorization header "
                                             "only, which connect(url, secret) sends for you. Give stream.url as it "
                                             "is.")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        parts, host = None, ""
    if parts is None or parts.scheme not in ("wss", "ws") or not host or parts.username or parts.password \
            or parts.query or parts.fragment:
        raise StreamError("invalid_request", "connect(url, secret): url is a wss:// address with nothing after its "
                                             "path, e.g. wss://bot.technas.fr/fonctions/flux/…, as call.stream gives "
                                             "it (stream.url).")
    if parts.scheme == "ws" and host not in _LOCAL_HOSTS:
        raise StreamError("invalid_request", "A stream is read over wss:// (the secret would travel in clear over "
                                             "ws://). ws:// is for this machine only: the stream of "
                                             "technas run . --call-stream, or of replay(…).")
    return url, secret


class Stream:
    """A stream being read: what ``connect(url, secret)`` gives. Use it with ``async with`` and ``async for``.

        async with connect(url, secret) as stream:
            async for frame in stream:          # Audio, Video or Camera, until the call ends
                ...
        stream.ended                            # True: Technas said the call is over

    ``stream.format`` is the first message of the stream (``Format``), known once the stream is open.
    """

    def __init__(self, url: str, secret: str, *, open_timeout: float = 10.0) -> None:
        self._url, self._secret = _checked(url, secret)
        self._open_timeout = open_timeout
        self._socket: Any = None
        self._format: Optional[Format] = None
        self._done = False
        #: True once Technas sent the frame that ends the stream: the call is over.
        self.ended = False
        #: The WebSocket close code once the connection is closed (1000 after the end of a call), else ``None``.
        self.close_code: Optional[int] = None

    def __repr__(self) -> str:
        state = "ended" if self.ended else "closed" if self._done else "open" if self._socket is not None else "not open"
        return f"Stream({self._url!r}, secret='***', {state})"

    @property
    def format(self) -> Format:
        """What the frames carry (``Format``): the first message of the stream. Known once the stream is open."""
        if self._format is None:
            raise StreamError("invalid_request", "stream.format is known once the stream is open: read it inside "
                                                 "`async with connect(url, secret) as stream:`.")
        return self._format

    async def open(self) -> "Stream":
        """Open the connection and read the format. ``async with`` does it for you."""
        if self._socket is not None or self._done:
            return self
        try:
            from websockets.asyncio.client import connect as _connect
            from websockets.exceptions import ConnectionClosed, InvalidStatus
        except ImportError as error:
            raise StreamError("not_installed", _INSTALL) from error

        class _Direct(_connect):  # type: ignore[misc,valid-type]
            # A redirection is never followed: the secret goes to the address the bot received, and nowhere else.
            def process_redirect(self, exc: Exception) -> Any:
                return exc

        try:
            socket = await _Direct(self._url, additional_headers={"Authorization": f"Bearer {self._secret}"},
                                   user_agent_header=_USER_AGENT, open_timeout=self._open_timeout,
                                   max_size=4 * 1024 * 1024)
        except InvalidStatus as error:
            status = getattr(getattr(error, "response", None), "status_code", 0)
            if status in (401, 403, 404):
                raise StreamRefused() from None
            raise StreamError("unavailable", f"Technas did not open the stream (HTTP {status}).") from None
        except (OSError, asyncio.TimeoutError, TimeoutError) as error:
            raise StreamError("unavailable", f"The stream could not be reached ({type(error).__name__}).") from None
        except Exception as error:      # the handshake itself failed
            if type(error).__module__.startswith("websockets"):
                raise StreamError("unavailable", f"The stream could not be opened ({type(error).__name__}).") from None
            raise
        self._socket = socket
        try:
            first = await asyncio.wait_for(socket.recv(), self._open_timeout)
        except ConnectionClosed:
            code = self._closed()
            await self.close()
            if code == 1008:
                raise StreamRefused(close_code=code) from None
            raise StreamError("closed", f"The stream closed before it said its format (code {code}).", code) from None
        except (asyncio.TimeoutError, TimeoutError):
            await self.close()
            raise StreamError("unavailable", "The stream opened and said nothing: its format never came.") from None
        try:
            if not isinstance(first, str):
                raise StreamError("invalid_frame", "A stream opens with one text message, its format; this one "
                                                   "opened with bytes.")
            self._format = Format.parse(first)
        except StreamError:
            await self.close()
            raise
        return self

    def _closed(self) -> int:
        """The close code of the connection (1006 when it broke without one), kept in ``close_code``."""
        code = getattr(self._socket, "close_code", None)
        self.close_code = code if isinstance(code, int) else 1006
        return self.close_code

    async def close(self) -> None:
        """Leave the stream. The call goes on; ``async with`` does it for you."""
        self._done = True
        socket, self._socket = self._socket, None
        if socket is not None:
            try:
                await socket.close()
            except Exception:      # leaving never fails: the connection is gone either way
                pass
            if self.close_code is None:
                code = getattr(socket, "close_code", None)
                self.close_code = code if isinstance(code, int) else None

    async def __aenter__(self) -> "Stream":
        return await self.open()

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    def __aiter__(self) -> "Stream":
        return self

    async def __anext__(self) -> Union[Audio, Video, Camera]:
        if self._done:
            raise StopAsyncIteration
        if self._socket is None:
            await self.open()
        from websockets.exceptions import ConnectionClosed, ConnectionClosedOK

        while True:
            try:
                message = await self._socket.recv()
            except ConnectionClosedOK:
                # A close 1000 with no end frame is the end of the call too (the end frame can be lost).
                self.ended = self._closed() == 1000 or self.ended
                await self.close()
                raise StopAsyncIteration from None
            except ConnectionClosed:
                code = self._closed()
                await self.close()
                raise StreamError("closed", f"The stream closed before the end of the call (code {code}). One reader "
                                            "at a time: a second connection to the same stream replaces the first.",
                                  code) from None
            if isinstance(message, str):
                continue                    # the format came first; nothing else is text today
            try:
                frame = decode(message)
            except StreamError:
                await self.close()
                raise
            if isinstance(frame, End):
                self.ended = True
                await self.close()
                raise StopAsyncIteration
            if isinstance(frame, Unknown):
                continue                    # a newer Technas: nothing this version can hand over
            return frame


def connect(url: str, secret: str, *, open_timeout: float = 10.0) -> Stream:
    """Read the stream of a call: ``url`` and ``secret`` are those of ``call.stream`` (``@bot.on_call_start``).

        async with connect(url, secret) as stream:
            async for frame in stream:          # Audio(pcm, at_ms), Video(jpeg, at_ms), Camera(on, at_ms)
                ...

    The loop ends when the call does. The secret is sent as ``Authorization: Bearer <secret>``; an address that
    holds it is refused before any network. One reader at a time: a second connection replaces the first.

    Raises ``StreamRefused`` when Technas refuses the connection (unknown or finished stream, wrong secret),
    ``StreamError`` otherwise (``code``: ``unavailable``, ``closed``, ``invalid_frame``, ``not_installed``).
    A reader too slow loses frames, the images first: Technas never holds the call for it.
    """
    return Stream(url, secret, open_timeout=open_timeout)


# ── A stream replayed on this machine: write a reader without a real call ─────────────────────

#: A small grey JPEG (64 × 48), what ``replay(video=True)`` sends when no image is given.
_TEST_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABQODxIPDRQSEBIXFRQYHjIhHhwcHj0sLiQySUBMS0dARkVQWnNiUFVtVkVGZIhlbXd7gYKBTmCNl4x9"
    "lnN+gXz/wAALCAAwAEABAREA/8QAGQABAQEBAQEAAAAAAAAAAAAAAAUCBAEG/8QAKBAAAwABAgMHBQAAAAAAAAAAAAECAwQRBSExEhMzQXFysUJR"
    "YYHR/9oACAEBAAA/AOIAAAAHqTppJNt8kl5lfS8KxzCrUJ1b+lPkjefhWG4fcp47XTm2n6kbJFY7cXLml1TMgA6uGpPXYk0n1fP0Z9ACJxhJauWk"
    "lvCb/PNnAAD2KcXNS9ql7plzS8Rw5oXeVOPIuqb2X6ZvPr8GGG1c3XlMvff+ELNlrPlrJe3ar7GAAWgASM3jZPc/kwAWgASM3jZPc/kwf//Z")
#: How long ``replay`` plays when nothing says it, in seconds.
REPLAY_SECONDS = 10.0
_Source = Union[bool, bytes, bytearray, str, Path, None]


def _wav_pcm(source: Union[bytes, bytearray, str, Path]) -> bytes:
    """The samples of a WAV file (16-bit PCM, mono, 16,000 Hz), or a ``StreamError`` that says what to convert."""
    name = "these bytes" if isinstance(source, (bytes, bytearray)) else str(source)
    try:
        if isinstance(source, (bytes, bytearray)):
            data = bytes(source)
        else:
            data = Path(source).read_bytes()
        with wave.open(io.BytesIO(data), "rb") as sound:
            shape = (sound.getnchannels(), sound.getsampwidth(), sound.getframerate(), sound.getcomptype())
            pcm = sound.readframes(sound.getnframes())
    except OSError:
        raise StreamError("invalid_request", f"{name} is not a file of this machine: give the path of a WAV file.") from None
    except (wave.Error, EOFError):
        raise StreamError("invalid_request", f"{name} is not a WAV file. The sound of a stream is 16-bit PCM, mono, "
                                             "16,000 Hz: ffmpeg -i in.mp3 -ac 1 -ar 16000 -sample_fmt s16 out.wav") from None
    if shape != (AUDIO_CHANNELS, 2, AUDIO_RATE, "NONE"):
        raise StreamError("invalid_request", f"{name} has {shape[0]} channel{'' if shape[0] == 1 else 's'}, "
                                             f"{shape[1] * 8} bits and {shape[2]:,} Hz. The sound of a stream is "
                                             "16-bit PCM, mono, 16,000 Hz: ffmpeg -i in.wav -ac 1 -ar 16000 "
                                             "-sample_fmt s16 out.wav")
    return pcm


def _jpeg(source: Union[bytes, bytearray, str, Path]) -> bytes:
    name = "these bytes" if isinstance(source, (bytes, bytearray)) else str(source)
    try:
        data = bytes(source) if isinstance(source, (bytes, bytearray)) else Path(source).read_bytes()
    except OSError:
        raise StreamError("invalid_request", f"{name} is not a file of this machine: give the path of a JPEG.") from None
    if not data.startswith(_JPEG_START):
        raise StreamError("invalid_request", f"{name} is not a JPEG: an image of a stream is one whole JPEG.")
    return data


class Replay:
    """A stream served on this machine by ``replay(…)``: what a call would offer, and what was sent so far.

        played.url, played.secret                   # give them to your reader, as your bot would
        played.connections, played.audio_frames, played.images

    ``repr`` never shows the secret.
    """

    def __init__(self, url: str, secret: str, format: Format, seconds: float) -> None:
        #: Where the reader opens its WebSocket: ``ws://127.0.0.1:<port>/fonctions/flux/<id>``.
        self.url = url
        #: What the reader sends as ``Authorization: Bearer <secret>``.
        self.secret = secret
        #: The first message every reader receives.
        self.format = format
        #: How long the stream plays once a reader is there.
        self.seconds = seconds
        #: Readers accepted so far, and refused (wrong address or secret).
        self.connections = 0
        self.refused = 0
        #: Readers connected now: 0 or 1.
        self.reading = 0
        #: Frames of sound and images sent so far, to every reader.
        self.audio_frames = 0
        self.images = 0
        #: Set once a reader received the whole stream, to its end.
        self.finished = asyncio.Event()

    @property
    def id(self) -> str:
        """The public name of the stream, the last part of ``url``."""
        return self.url.rsplit("/", 1)[-1]

    @property
    def audio(self) -> bool:
        return self.format.audio is not None

    @property
    def video(self) -> bool:
        return self.format.video is not None

    @property
    def fps(self) -> int:
        return self.format.video.fps if self.format.video is not None else DEFAULT_FPS

    def to_event(self) -> Dict[str, Any]:
        """The ``stream`` of a ``call.start`` event that offers this replay, as Technas writes it. It holds the
        secret: for an event you play (``call_start_event(stream=played.to_event())``), never for a log."""
        return {"id": self.id, "url": self.url, "secret": self.secret, "audio": self.audio, "video": self.video,
                "images_par_s": self.fps}

    def __repr__(self) -> str:
        return (f"Replay(url={self.url!r}, secret='***', seconds={self.seconds:g}, connections={self.connections}, "
                f"audio_frames={self.audio_frames}, images={self.images})")


def _frames(pcm: Optional[bytes], jpeg: Optional[bytes], fps: int, seconds: float,
            camera_off: Optional[Tuple[float, float]]) -> List[Tuple[int, bytes]]:
    """(instant in ms, frame) of a whole replay, in the order they are sent."""
    planned: List[Tuple[int, int, bytes]] = []
    total_ms = int(seconds * 1000)
    if pcm is not None:
        silence = bytes(AUDIO_FRAME_BYTES)
        for index in range(total_ms // AUDIO_FRAME_MS):
            chunk = silence
            if pcm:
                start = index * AUDIO_FRAME_BYTES % len(pcm)                  # a short file starts again
                chunk = (pcm[start:start + AUDIO_FRAME_BYTES] + silence)[:AUDIO_FRAME_BYTES]
            at = (index + 1) * AUDIO_FRAME_MS
            planned.append((at, 1, encode(Audio(chunk, at))))
    if jpeg is not None:
        off = (int(camera_off[0] * 1000), int(camera_off[1] * 1000)) if camera_off else None
        if off:
            planned.append((off[0], 0, encode(Camera(False, off[0]))))
            if off[1] < total_ms:
                planned.append((off[1], 0, encode(Camera(True, off[1]))))
        for index in range(int(seconds * fps)):
            at = int(index * 1000 / fps)
            if off is None or not off[0] <= at < off[1]:
                planned.append((at, 2, encode(Video(jpeg, at))))
    planned.sort(key=lambda one: (one[0], one[1]))
    return [(at, frame) for at, _, frame in planned]


@asynccontextmanager
async def replay(*, audio: _Source = True, video: _Source = None, fps: int = DEFAULT_FPS,
                 seconds: Optional[float] = None, camera_off: Optional[Tuple[float, float]] = None,
                 host: str = "127.0.0.1", port: int = 0, speed: float = 1.0) -> AsyncIterator[Replay]:
    """Serve a stream on this machine, in the very format of Technas: write and test a reader without a real call.

        async with replay(audio="hello.wav", video="face.jpg", seconds=5) as played:
            async with connect(played.url, played.secret) as stream:
                async for frame in stream:
                    ...

    ``audio``: ``True`` for silence, the path (or the bytes) of a WAV file (16-bit PCM, mono, 16,000 Hz; a short
    file starts again), ``False`` or ``None`` for no sound. ``video``: ``True`` for a small grey image, the path
    (or the bytes) of a JPEG, repeated ``fps`` times a second; ``None`` for no image. ``seconds``: how long the
    stream plays for each reader (the length of the WAV file when one is given, else 10). ``camera_off=(2, 3)``:
    the caller turns the camera off at 2 s and back on at 3 s. ``speed=0`` sends everything at once (a test).

    As at Technas: the address is ``…/fonctions/flux/<id>``, the secret goes in ``Authorization: Bearer``, a wrong
    one is answered 404, one reader at a time (a new one replaces the old), one text message then frames, the
    end frame then a close 1000. It listens on this machine only. Needs ``websockets`` (``technas[stream]``).
    """
    try:
        from websockets.asyncio.server import serve
        from websockets.exceptions import ConnectionClosed
    except ImportError as error:
        raise StreamError("not_installed", _INSTALL.replace("Reading", "Replaying")) from error
    if audio in (False, None) and video in (False, None):
        raise StreamError("invalid_request", "replay(…): a stream carries the sound, the images, or both: "
                                             "audio=True, or video=True.")
    if isinstance(fps, bool) or not isinstance(fps, int) or not MIN_FPS <= fps <= MAX_FPS:
        raise StreamError("invalid_request", f"replay(fps=…): images a second, a whole number from {MIN_FPS} to "
                                             f"{MAX_FPS}, received {fps!r}.")
    pcm = None if audio in (False, None) else b"" if audio is True else _wav_pcm(audio)       # type: ignore[arg-type]
    jpeg = None if video in (False, None) else _TEST_JPEG if video is True else _jpeg(video)  # type: ignore[arg-type]
    if seconds is None:
        seconds = len(pcm) / (AUDIO_RATE * 2) if pcm else REPLAY_SECONDS
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 < seconds <= 3600:
        raise StreamError("invalid_request", f"replay(seconds=…): how long the stream plays, more than 0 and an hour "
                                             f"at most, received {seconds!r}.")
    if camera_off is not None and (jpeg is None or len(camera_off) != 2 or not 0 <= camera_off[0] < camera_off[1]):
        raise StreamError("invalid_request", "replay(camera_off=(2, 3)): the seconds the camera goes off and back on, "
                                             "with video=….")
    ident, secret = _random.token_urlsafe(32), _random.token_urlsafe(32)
    path = STREAM_PATH + ident
    shape = Format(1, AudioTrack() if pcm is not None else None, VideoTrack(fps=fps) if jpeg is not None else None)
    frames = _frames(pcm, jpeg, fps, float(seconds), camera_off)
    current: List[Any] = []
    played: Replay

    def gate(connection: Any, request: Any) -> Any:
        given = request.headers.get("Authorization") or ""
        right = hmac.compare_digest(given.encode(), f"Bearer {secret}".encode())
        if request.path != path or not right:
            played.refused += 1
            return connection.respond(404, "Not Found\n")       # the same for a wrong address and a wrong secret
        return None

    async def play(connection: Any) -> None:
        for former in current:                                   # one reader at a time: the new one replaces the old
            await former.close(REPLACED_CLOSE, "replaced")
        current[:] = [connection]
        played.connections += 1
        played.reading += 1
        loop = asyncio.get_running_loop()
        started = loop.time()
        try:
            await connection.send(json.dumps(shape.to_wire()))
            for at_ms, frame in frames:
                if speed > 0:
                    wait = started + at_ms / 1000 / speed - loop.time()
                    if wait > 0:
                        await asyncio.sleep(wait)
                await connection.send(frame)
                if frame[0] == FRAME_AUDIO:
                    played.audio_frames += 1
                elif frame[0] == FRAME_VIDEO:
                    played.images += 1
            await connection.send(encode(End(int(float(seconds) * 1000))))
            played.finished.set()
            await connection.close(1000)
        except ConnectionClosed:
            pass                                                 # the reader left, or was replaced
        finally:
            played.reading -= 1
            if connection in current:
                current.remove(connection)

    # A reader sends nothing: a message of more than 1 KB closes its connection, as at Technas.
    server = await serve(play, host, port, process_request=gate, max_size=1024)
    try:
        bound = next(iter(server.sockets)).getsockname()[1]
        where = f"[{host}]" if ":" in host else host
        played = Replay(f"ws://{where}:{bound}{path}", secret, shape, float(seconds))
        yield played
    finally:
        server.close()
        await server.wait_closed()
