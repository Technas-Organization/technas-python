"""The live stream of a call (``call.stream``), read on YOUR server: the sound of the caller, the images of the
camera, as bytes.

    from technas.stream import connect, Audio, Video, Camera, Microphone, Interrupted

    async with connect(url, secret) as stream:          # what your bot received in call.stream, and handed to you
        print(stream.format.audio.rate)                 # 16000
        async for frame in stream:
            if isinstance(frame, Audio):
                recogniser.feed(frame.pcm)              # 20 ms of sound: 16-bit signed little-endian PCM, mono, 16 kHz
            elif isinstance(frame, Video):
                images += 1                             # frame.jpeg: one whole JPEG
            elif isinstance(frame, Camera):
                print("camera on" if frame.on else "camera off", frame.at_ms)
            elif isinstance(frame, Microphone):
                print("microphone open" if frame.on else "microphone muted", frame.at_ms)
            elif isinstance(frame, Interrupted):
                speaking.cancel()                       # the caller cut the assistant off: stop sending your sentence
    # here the call is over

How it works. The bot declares the stream (``bot.call_stream(audio=True, video=True, fps=5)``); when a call is
answered, ``@bot.on_call_start`` receives ``call.stream`` (``url``, ``secret``, ``audio``, ``video``, ``fps``) and
gives the two to your server by its own means. Your server opens a WebSocket to ``url`` and proves who it is with
``Authorization: Bearer <secret>``: the secret goes in that header, never in the address. Technas then sends one
text message (the format, ``stream.format``) and binary frames until the call ends.

One frame is 5 bytes then the payload: the type (1 the sound of the caller, 2 an image of the caller, 3 the camera
turned off or back on, 5 the microphone of the caller muted or open again, 6 the caller cut the assistant off (no
payload), 0 the end), the instant in milliseconds since the call started (unsigned, big-endian), then
the bytes. ``decode(frame)`` reads one, with no network.

When your server connects, the caller hears that the call is sent live to an outside service: Technas says it itself,
always, and your bot cannot change or complete these words.

The sound and the images show a person: never log them. ``repr`` of a frame shows sizes, never bytes.

Your server may also SEND, on the same connection, when the bot declared it
(``bot.call_stream(send_audio=True, send_video=True)``) and Technas granted it for this call
(``call.stream.send``, ``stream.format.send``): the sound is played in the call as the voice of the assistant, the
images are shown as its video.

    async with connect(url, secret) as stream:
        await stream.send_audio(pcm)                    # 16-bit signed little-endian PCM, mono, 16 kHz, any length
        await stream.send_video(jpeg)                   # one whole JPEG, 300,000 bytes at most
        await stream.flush()                            # drop the sound sent and not played yet

When the caller cuts the assistant off, Technas tells your server with an ``Interrupted`` frame, and has already
dropped the sound you sent that was not played yet: stop sending the rest of your sentence.
``bot.call_stream(send_audio=True, interruptible=False)`` keeps your sound playing instead; the frame still comes.

``connect`` needs the ``websockets`` package: ``pip install "technas[stream]"`` (it also installs ``certifi``, the
certificates a Python without a certificate store needs to reach Technas). ``decode`` and ``encode`` need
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
import ssl
import struct
import wave

from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Mapping, Optional, Sequence, Tuple, Union
from urllib.parse import urlsplit

from ._version import __version__

__all__ = [
    "connect", "decode", "encode", "replay", "Stream", "Audio", "Video", "Camera", "Microphone", "Interrupted", "End", "Unknown", "Frame",
    "Flush", "Format", "AudioTrack", "VideoTrack", "SendFormat", "SendVideoTrack", "Replay", "StreamError",
    "StreamRefused", "StreamTaken", "StreamStopped", "STOPPED_CLOSE", "CLOSED_BY_BOT_CLOSE",
    "FRAME_END", "FRAME_AUDIO", "FRAME_VIDEO", "FRAME_CAMERA", "FRAME_FLUSH", "FRAME_MICROPHONE", "FRAME_INTERRUPTED", "HEADER_BYTES", "AUDIO_RATE",
    "AUDIO_FRAME_MS", "AUDIO_FRAME_BYTES", "MIN_FPS", "MAX_FPS", "DEFAULT_FPS", "MIN_ANNOUNCE", "MAX_ANNOUNCE",
    "STREAM_PATH", "REPLACED_CLOSE", "SEND_AUDIO_MIN_BYTES", "SEND_AUDIO_MAX_BYTES", "SEND_IMAGE_MAX_BYTES",
    "SEND_MAX_FPS", "SEND_AUDIO_AHEAD",
]

#: The first byte of a frame: what it carries.
FRAME_END, FRAME_AUDIO, FRAME_VIDEO, FRAME_CAMERA = 0, 1, 2, 3
#: The microphone of the caller, muted or open again. (4 is ``FRAME_FLUSH``, what your server sends.)
FRAME_MICROPHONE = 5
#: The caller cut the assistant off, by speaking over it or with a key. No payload. Technas sends it, never your
#: server.
FRAME_INTERRUPTED = 6
#: A frame your server sends, and only it: drop the sound sent and not played yet (``stream.flush()``).
FRAME_FLUSH = 4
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
#: The close code of a stream a person of the call stopped.
STOPPED_CLOSE = 4003
#: The close code of a stream the bot ended (``call.stream.close()``).
CLOSED_BY_BOT_CLOSE = 4004
#: What your server may send. One frame of sound: 20 to 100 ms (640 to 3,200 bytes, whole samples);
#: ``stream.send_audio`` cuts a longer buffer for you. One image: a JPEG of 300,000 bytes at most, 15 a second
#: at most.
SEND_AUDIO_MIN_BYTES, SEND_AUDIO_MAX_BYTES = AUDIO_FRAME_BYTES, AUDIO_FRAME_BYTES * 5
SEND_IMAGE_MAX_BYTES = 300_000
SEND_MAX_FPS = 15
#: Seconds of sound ``stream.send_audio`` lets you be ahead of the clock: past it, it waits. Technas takes the
#: sound at 1.5 times the pace of a call with 3 seconds ahead at most, and drops the rest without a word.
SEND_AUDIO_AHEAD = 1.0
#: What Technas takes of the sound and the images sent to it (``replay`` counts the rest as dropped).
_TAKEN_AUDIO_PACE, _TAKEN_AUDIO_AHEAD, _TAKEN_IMAGES_BURST = 1.5, 3.0, 3
#: A text message of more than this closes the connection (1009), whatever the stream takes.
_MAX_TEXT_BYTES = 1024
#: The largest instant a frame can carry (4 bytes).
_MAX_AT_MS = 0xFFFFFFFF
_JPEG_START = b"\xff\xd8"
#: Sent with the handshake: the edge of Technas refuses a call without one.
#: What each stream read by this process gave to come back after a cut: (address, secret) -> token.
_RESUME: Dict[Tuple[str, str], str] = {}
_RESUME_MAX = 1000
_USER_AGENT = f"technas-python/{__version__}"
#: The hosts a stream may be read from without TLS: this machine only (``replay``).
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_INSTALL = 'Reading the stream of a call needs the websockets package: pip install "technas[stream]"'


class StreamError(Exception):
    """What went wrong with a stream. ``code`` is stable: test it, not the message.

    ``invalid_request`` (a wrong address or secret, caught before any network), ``not_installed`` (the
    ``websockets`` package is missing), ``refused`` (``StreamRefused``), ``unavailable`` (Technas could not be
    reached), ``closed`` (the connection broke before the end of the call: ``close_code`` says how),
    ``invalid_frame`` (bytes that are not a frame, or a sound or an image Technas would not take),
    ``not_granted`` (``send_audio``, ``send_video`` or ``flush`` on a stream that does not take it for this call),
    ``certificates`` (this Python could not check the certificate of the address: nothing is wrong at Technas, the
    message says what to install).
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
class Microphone:
    """The caller muted the microphone (``on`` is ``False``), or opened it again (``True``).

    Technas says the current state to each reader that connects, then sends one frame for each change. While the
    microphone is muted, Technas sends no sound at all: no ``Audio`` frame arrives until ``Microphone(on=True)``.
    That silence is the caller's choice, not a stream that broke. An older Technas never sends this frame."""

    on: bool = False
    #: Milliseconds since the call started.
    at_ms: int = 0


@dataclass(frozen=True)
class Interrupted:
    """The caller cut the assistant off, by speaking over it or with a key: its voice, a sentence of the bot, or the
    sound your server sends.

    It is a moment, not a state: one frame each time it happens, never said again to a reader that connects later.
    It comes whether the stream carries the sound of the caller or not, and never during the announcement. When
    it arrives, Technas has already dropped the sound your server sent that was not played yet: stop sending the
    rest of your sentence. With ``bot.call_stream(send_audio=True, interruptible=False)`` that sound keeps playing
    and the frame still comes: your server decides, and ``stream.flush()`` still drops it. An older Technas never
    sends this frame."""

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


@dataclass(frozen=True)
class Flush:
    """What ``stream.flush()`` sends: drop the sound sent and not played yet. Your server sends it, Technas never
    does (``replay`` reads it)."""

    #: Milliseconds since the stream opened, for information.
    at_ms: int = 0


Frame = Union[Audio, Video, Camera, Microphone, Interrupted, End, Flush, Unknown]


def decode(frame: Union[bytes, bytearray, memoryview]) -> Frame:
    """One binary message of the stream, as an object: ``Audio``, ``Video``, ``Camera``, ``Microphone``,
    ``Interrupted`` or ``End``. No network.

        decode(b"\\x01\\x00\\x00\\x00\\x14" + pcm)        # Audio(pcm=<640 bytes>, at_ms=20)

    A type this version does not know gives an ``Unknown`` (a newer Technas). Bytes that are not a frame raise
    ``StreamError`` (``invalid_frame``): fewer than 5 bytes, a sound with half a sample, an image that is not a
    JPEG, a camera or microphone state that is neither 0 nor 1.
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
    if kind == FRAME_MICROPHONE:
        if payload not in (b"\x00", b"\x01"):
            raise StreamError("invalid_frame", "A frame of microphone carries one byte, 1 (open) or 0 (muted); this "
                                               f"one carries {len(payload)} byte{'' if len(payload) == 1 else 's'}.")
        return Microphone(payload == b"\x01", at_ms)
    if kind == FRAME_INTERRUPTED:
        return Interrupted(at_ms)           # no payload today; one a newer Technas adds is not this version's to read
    if kind == FRAME_END:
        return End(at_ms)
    if kind == FRAME_FLUSH and not payload:
        return Flush(at_ms)
    return Unknown(kind, payload, at_ms)


def encode(frame: Frame) -> bytes:
    """A frame as the bytes Technas sends: what ``decode`` reads. For a test, or a server that replays a stream."""
    if isinstance(frame, Audio):
        kind, payload = FRAME_AUDIO, bytes(frame.pcm)
    elif isinstance(frame, Video):
        kind, payload = FRAME_VIDEO, bytes(frame.jpeg)
    elif isinstance(frame, Camera):
        kind, payload = FRAME_CAMERA, b"\x01" if frame.on else b"\x00"
    elif isinstance(frame, Microphone):
        kind, payload = FRAME_MICROPHONE, b"\x01" if frame.on else b"\x00"
    elif isinstance(frame, Interrupted):
        kind, payload = FRAME_INTERRUPTED, b""
    elif isinstance(frame, End):
        kind, payload = FRAME_END, b""
    elif isinstance(frame, Flush):
        kind, payload = FRAME_FLUSH, b""
    elif isinstance(frame, Unknown):
        kind, payload = frame.type, bytes(frame.data)
    else:
        raise StreamError("invalid_frame", f"encode takes an Audio, a Video, a Camera, a Microphone, an Interrupted or an End, received "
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
class SendVideoTrack:
    """The images your server may send, as the first message of a stream says it."""

    format: str = "jpeg"
    #: Images a second Technas takes, at most: the rest is dropped.
    max_fps: int = SEND_MAX_FPS


@dataclass(frozen=True)
class SendFormat:
    """What your server may send on this stream (``stream.format.send``): ``None`` for what it may not."""

    #: The sound Technas takes (16-bit PCM, mono, 16,000 Hz), or ``None``: ``stream.send_audio`` is refused.
    audio: Optional[AudioTrack] = None
    #: The images Technas takes (JPEG), or ``None``: ``stream.send_video`` is refused.
    video: Optional[SendVideoTrack] = None


class StreamTaken(StreamRefused):
    """Another client reads this stream, or already read it: the secret of ``call.stream`` opens it once. ``code`` is
    ``taken``. The same reader comes back with its resume token, which this package keeps for you in the process that
    was reading; in another process, give it: ``connect(url, secret, resume=token)`` (``stream.resume_token``)."""

    def __init__(self) -> None:
        super().__init__("This stream has a reader already, and it keeps the place: the secret of call.stream opens a "
                         "stream once. If the reader is yours, come back from the process that was reading, or with "
                         "connect(url, secret, resume=stream.resume_token). If it is not, the secret leaked: end the "
                         "stream from the bot, change.stream.close() in @bot.on_call_stream.")
        self.code = "taken"


class StreamStopped(StreamRefused):
    """This stream was stopped, by a person of the call or by your bot, and stays so until the call ends. ``code`` is
    ``stopped``. The call goes on without your server: do not try again."""

    def __init__(self) -> None:
        super().__init__("This stream was stopped, by a person of the call or by your bot: it stays closed until the "
                         "call ends. Do not connect again.")
        self.code = "stopped"


@dataclass(frozen=True)
class Format:
    """The first message of a stream, the only one that is text: what the frames carry (``stream.format``).

        stream.format.audio.rate        # 16000
        stream.format.video             # None when no image is sent (an audio call, or no agreement for the camera)
        stream.format.send.audio        # None when your server may not send sound on this stream
    """

    #: The version of the format: 1.
    version: int = 1
    audio: Optional[AudioTrack] = None
    video: Optional[VideoTrack] = None
    #: What your server may send. Nothing (``SendFormat(None, None)``) when the first message says nothing of it.
    send: SendFormat = SendFormat()
    #: What lets the same reader come back after a cut (``stream.resume_token``). A secret: never log it.
    resume: Optional[str] = field(default=None, repr=False, compare=False)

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
        send = raw.get("send") if isinstance(raw.get("send"), Mapping) else {}      # absent, or null: nothing
        taken, shown = send.get("audio"), send.get("video")
        granted = SendFormat(
            audio=AudioTrack(format=str(taken.get("format") or AUDIO_FORMAT), rate=number(taken, "rate", AUDIO_RATE),
                             channels=number(taken, "channels", AUDIO_CHANNELS),
                             frame_ms=number(taken, "frame_ms", AUDIO_FRAME_MS)) if isinstance(taken, Mapping) else None,
            video=SendVideoTrack(format=str(shown.get("format") or "jpeg"),
                                 max_fps=number(shown, "max_fps", SEND_MAX_FPS)) if isinstance(shown, Mapping) else None)
        token = raw.get("resume")
        return Format(
            resume=token if isinstance(token, str) and token else None,
            send=granted,
            version=raw["v"],
            audio=AudioTrack(format=str(audio.get("format") or AUDIO_FORMAT), rate=number(audio, "rate", AUDIO_RATE),
                             channels=number(audio, "channels", AUDIO_CHANNELS),
                             frame_ms=number(audio, "frame_ms", AUDIO_FRAME_MS)) if isinstance(audio, Mapping) else None,
            video=VideoTrack(format=str(video.get("format") or "jpeg"),
                             fps=number(video, "fps", DEFAULT_FPS)) if isinstance(video, Mapping) else None)

    def to_wire(self) -> Dict[str, Any]:
        """The header as Technas sends it. ``send`` is there only when your server may send something."""
        def track(audio: Optional[AudioTrack]) -> Optional[Dict[str, Any]]:
            return None if audio is None else {"format": audio.format, "rate": audio.rate,
                                               "channels": audio.channels, "frame_ms": audio.frame_ms}

        wire: Dict[str, Any] = {
            "v": self.version, "audio": track(self.audio),
            "video": None if self.video is None else {"format": self.video.format, "fps": self.video.fps}}
        if self.send.audio is not None or self.send.video is not None:
            wire["send"] = {"audio": track(self.send.audio),
                            "video": None if self.send.video is None else {"format": self.send.video.format,
                                                                          "max_fps": self.send.video.max_fps}}
        return wire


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


def _certifi_file() -> Optional[str]:
    """Where the certificates of the ``certifi`` package are, or ``None`` when it is not installed."""
    try:
        import certifi

        found = certifi.where()
    except Exception:           # not installed, or broken: this machine's own certificates are all there is
        return None
    return found if isinstance(found, str) and found else None


def _tls() -> ssl.SSLContext:
    """What ``connect`` checks a ``wss://`` address with: the certificates of this machine (and ``SSL_CERT_FILE``),
    and those of ``certifi`` when it is installed. A Python with no certificate store of its own (the one of
    python.org on macOS) reaches Technas with the second."""
    context = ssl.create_default_context()
    extra = _certifi_file()
    if extra is not None:
        try:
            context.load_verify_locations(extra)
        except (OSError, ssl.SSLError):
            pass
    return context


def _certificates(host: str, error: BaseException) -> "StreamError":
    """The error of a certificate this Python could not check: what happened, and what to do about it."""
    reason = getattr(error, "verify_message", None) or "the check failed"
    said = (f"This Python could not check the certificate of {host} ({reason}). Nothing is wrong at Technas: the "
            "stream is there, this machine did not open it. ")
    if _certifi_file() is None:
        said += ("This Python has no certificates of its own (the Python of python.org on macOS comes without): "
                 "pip install \"technas[stream]\", which brings certifi (or pip install certifi; or run "
                 "\"Install Certificates.command\" in the Python folder of Applications), then connect again.")
    else:
        said += ("certifi is installed and the check still fails: something on this network answers in the place of "
                 "the address (a proxy or an antivirus that opens TLS), or the clock of this machine is wrong. Set "
                 "SSL_CERT_FILE to the certificates of your network, then connect again.")
    return StreamError("certificates", said)


class Stream:
    """A stream being read: what ``connect(url, secret)`` gives. Use it with ``async with`` and ``async for``.

        async with connect(url, secret) as stream:
            async for frame in stream:          # Audio, Video, Camera, Microphone or Interrupted, until the call ends
                ...
        stream.ended                            # True: Technas said the call is over

    ``stream.format`` is the first message of the stream (``Format``), known once the stream is open.

    When the bot declared it and Technas granted it for this call (``stream.format.send``), the same connection
    sends: ``await stream.send_audio(pcm)``, ``await stream.send_video(jpeg)``, ``await stream.flush()``, from
    another task than the one that reads.
    """

    def __init__(self, url: str, secret: str, *, open_timeout: float = 10.0, resume: Optional[str] = None) -> None:
        self._url, self._secret = _checked(url, secret)
        self._resume: Optional[str] = None if resume is None else _checked(url, resume)[1]
        self._open_timeout = open_timeout
        self._socket: Any = None
        self._format: Optional[Format] = None
        self._done = False
        #: When the stream opened, and until when the sound already sent lasts (the clock of the loop).
        self._opened_at = 0.0
        self._audio_until = 0.0
        #: How many times flush() was called: a send_audio in progress stops when it changes.
        self._flushes = 0
        #: True once Technas sent the frame that ends the stream: the call is over.
        self.ended = False
        #: True once the stream was stopped, by a person of the call or by your bot: the loop ends, the call goes on
        #: without your server, and connecting again raises ``StreamStopped``.
        self.stopped = False
        #: Who stopped it: ``"person"``, ``"bot"``, or ``None``.
        self.stopped_by: Optional[str] = None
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

    @property
    def resume_token(self) -> Optional[str]:
        """What opens this stream again after a cut, for a reader in ANOTHER process: ``connect(url, secret,
        resume=token)``. In the same process there is nothing to do. A secret, for the time of the call: never log
        it. ``None`` before the stream is open, and with an older Technas."""
        return self._format.resume if self._format is not None else self._resume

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

        secure = {"ssl": _tls()} if self._url.startswith("wss:") else {}
        try:
            shown = self._resume or _RESUME.get((self._url, self._secret)) or self._secret
            socket = await _Direct(self._url, additional_headers={"Authorization": f"Bearer {shown}"},
                                   user_agent_header=_USER_AGENT, open_timeout=self._open_timeout,
                                   max_size=4 * 1024 * 1024, **secure)
        except ssl.SSLCertVerificationError as error:
            # Not "unavailable": Technas answers, it is this Python that cannot check who answers.
            raise _certificates(urlsplit(self._url).hostname or "the address", error) from None
        except InvalidStatus as error:
            status = getattr(getattr(error, "response", None), "status_code", 0)
            if status == 409:
                raise StreamTaken() from None
            if status == 410:
                self.stopped = True                  # by whom is not said here
                raise StreamStopped() from None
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
            if self._stopped_by(code):
                raise StreamStopped() from None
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
        if self._format.resume is not None:
            _RESUME.pop((self._url, self._secret), None)
            while len(_RESUME) >= _RESUME_MAX:                       # the oldest goes: its call is over
                _RESUME.pop(next(iter(_RESUME)))
            _RESUME[(self._url, self._secret)] = self._format.resume
        self._opened_at = asyncio.get_running_loop().time()
        return self

    def _stopped_by(self, code: Optional[int]) -> bool:
        """True when this close code says the stream was stopped: noted."""
        if code not in (STOPPED_CLOSE, CLOSED_BY_BOT_CLOSE):
            return False
        self.stopped, self.stopped_by = True, "person" if code == STOPPED_CLOSE else "bot"
        return True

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

    def _granted(self, what: str, call: str) -> Any:
        """The open connection, when this stream takes ``what`` (``audio``, ``video``) from your server; else a
        ``StreamError`` that says why not."""
        if self._socket is None or self._format is None:
            if self._done:
                raise StreamError("closed", f"stream.{call}: the stream is closed, nothing can be sent any more.",
                                  self.close_code)
            raise StreamError("invalid_request", f"stream.{call}: the stream is not open yet. Send inside "
                                                 "`async with connect(url, secret) as stream:`.")
        if getattr(self._format.send, what) is None:
            asked = "send_audio=True" if what == "audio" else "send_video=True"
            why = ("Technas takes the images only in a video call on Technas Chat. " if what == "video" else "")
            raise StreamError("not_granted", (
                f"stream.{call}: this stream does not take {'sound' if what == 'audio' else 'images'} from your "
                f"server (stream.format.send.{what} is None). The bot declares it with bot.call_stream({asked}), and "
                f"call.stream.send.{what} says, for each call, whether Technas grants it. {why}Nothing was sent."))
        return self._socket

    async def _send(self, kind: int, payload: bytes) -> None:
        socket = self._socket
        if socket is None:
            raise StreamError("closed", "The stream closed: nothing can be sent any more.", self.close_code)
        from websockets.exceptions import ConnectionClosed

        at_ms = min(_MAX_AT_MS, max(0, int((asyncio.get_running_loop().time() - self._opened_at) * 1000)))
        try:
            await socket.send(struct.pack(">BI", kind, at_ms) + payload)
        except ConnectionClosed:
            code = getattr(socket, "close_code", None)
            raise StreamError("closed", "The stream closed: nothing can be sent any more "
                                        f"(code {code if isinstance(code, int) else 1006}).",
                              code if isinstance(code, int) else 1006) from None

    async def send_audio(self, pcm: Union[bytes, bytearray, memoryview]) -> None:
        """Send sound into the call: it is played as the voice of the assistant, in the order sent.

            await stream.send_audio(pcm)        # 16-bit signed little-endian PCM, mono, 16,000 Hz

        ``pcm``: 20 ms at least (640 bytes), whole samples (an even number of bytes), as long as you like. A buffer
        longer than 20 ms is cut for you in frames of 20 ms (the last one carries what is left, less than 40 ms),
        and sent at the pace of a call: the call returns once the last frame left, about one second
        (``SEND_AUDIO_AHEAD``) before the sound ends in the call. Sent faster, Technas would drop the excess
        without a word. One ``send_audio`` at a time.

        ``stream.flush()``, from another task, stops it: what was not sent yet is not sent.

        What you cannot count on: the very first frames can be lost (nothing is kept before the voice of the call
        is there, nor while another connection replaces this one); what is sent while the assistant says something
        else waits for the end of its sentence, 3 seconds at most; the sound stops when the caller cuts in (an
        ``Interrupted`` frame tells you; ``bot.call_stream(interruptible=False)`` keeps it playing).

        Raises ``StreamError``: ``not_granted`` (this stream takes no sound from you), ``invalid_frame`` (half a
        sample, or less than 20 ms), ``closed``. Nothing is sent when it raises ``not_granted`` or
        ``invalid_frame``.
        """
        self._granted("audio", "send_audio(pcm)")
        if not isinstance(pcm, (bytes, bytearray, memoryview)):
            raise StreamError("invalid_frame", "stream.send_audio(pcm): pcm is bytes, 16-bit signed little-endian "
                                               f"PCM, mono, {AUDIO_RATE:,} Hz, received {type(pcm).__name__}.")
        data = bytes(pcm)
        if len(data) % 2:
            raise StreamError("invalid_frame", f"stream.send_audio(pcm): {len(data):,} bytes is half a sample. The "
                                               "sound is 16-bit PCM, 2 bytes a sample: send an even number of bytes. "
                                               "Nothing was sent.")
        if len(data) < SEND_AUDIO_MIN_BYTES:
            raise StreamError("invalid_frame", (
                f"stream.send_audio(pcm): {len(data):,} bytes is less than {AUDIO_FRAME_MS} ms of sound "
                f"({SEND_AUDIO_MIN_BYTES} bytes at {AUDIO_RATE:,} Hz), the least Technas takes. Gather "
                f"{AUDIO_FRAME_MS} ms or more, then send. Nothing was sent."))
        loop = asyncio.get_running_loop()
        flushes = self._flushes
        for chunk in _cut(data):
            now = loop.time()
            self._audio_until = max(self._audio_until, now)
            ahead = self._audio_until - now
            if ahead > SEND_AUDIO_AHEAD:
                await asyncio.sleep(ahead - SEND_AUDIO_AHEAD)
            if self._flushes != flushes:
                return                              # flush() was called meanwhile: the rest is not sent
            await self._send(FRAME_AUDIO, chunk)
            self._audio_until += len(chunk) / (AUDIO_RATE * 2)

    async def send_video(self, jpeg: Union[bytes, bytearray, memoryview]) -> None:
        """Send one image into the call: it is shown as the video of the assistant.

            await stream.send_video(jpeg)       # one whole JPEG, 300,000 bytes at most

        Technas takes 15 images a second at most and drops the excess, the oldest first; it brings the image down
        to 640 pixels. Two seconds without an image, and the face of the assistant comes back. Granted only in
        a video call on Technas Chat (``call.stream.send.video``).

        Raises ``StreamError``: ``not_granted``, ``invalid_frame`` (not a JPEG, or more than 300,000 bytes),
        ``closed``. Nothing is sent when it raises ``not_granted`` or ``invalid_frame``.
        """
        self._granted("video", "send_video(jpeg)")
        if not isinstance(jpeg, (bytes, bytearray, memoryview)):
            raise StreamError("invalid_frame", "stream.send_video(jpeg): jpeg is the bytes of one whole JPEG, "
                                               f"received {type(jpeg).__name__}.")
        data = bytes(jpeg)
        if not data.startswith(_JPEG_START):
            raise StreamError("invalid_frame", f"stream.send_video(jpeg): these {len(data):,} bytes are not a JPEG "
                                               "(a JPEG starts with FF D8). Encode the image as JPEG, then send. "
                                               "Nothing was sent.")
        if len(data) > SEND_IMAGE_MAX_BYTES:
            raise StreamError("invalid_frame", (
                f"stream.send_video(jpeg): this image has {len(data):,} bytes, Technas takes "
                f"{SEND_IMAGE_MAX_BYTES:,} at most. Make it smaller (640 pixels wide is all the call shows) or "
                "lower its quality. Nothing was sent."))
        await self._send(FRAME_VIDEO, data)

    async def flush(self) -> None:
        """Drop the sound sent and not played yet: the assistant stops talking.

        When the caller cuts in, Technas drops that sound itself and sends an ``Interrupted`` frame: no flush is
        needed then. With ``bot.call_stream(interruptible=False)`` it does not, and this is how your server
        stops its own sound when it reads ``Interrupted``.

        It also stops a ``send_audio`` in progress, and drops the sound that waits at Technas: sound sent right
        before a flush may never be played. Never count on "what came before a flush was heard".

        Raises ``StreamError`` (``not_granted``) on a stream that takes no sound from you.
        """
        self._granted("audio", "flush()")
        self._flushes += 1
        self._audio_until = 0.0
        await self._send(FRAME_FLUSH, b"")

    async def __aenter__(self) -> "Stream":
        return await self.open()

    async def __aexit__(self, *exc: Any) -> None:
        await self.close()

    def __aiter__(self) -> "Stream":
        return self

    async def __anext__(self) -> Union[Audio, Video, Camera, Microphone, Interrupted]:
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
                if self._stopped_by(code):
                    raise StopAsyncIteration from None      # not an error: a person, or the bot, chose it
                raise StreamError("closed", f"The stream closed before the end of the call (code {code})."
                                  + (" This reader connected again, and its new connection goes on." if
                                     code == REPLACED_CLOSE else " Connect again from this process to go on: "
                                     "connect(url, secret)."), code) from None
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


def _cut(pcm: bytes) -> List[bytes]:
    """A buffer of sound (640 bytes or more, whole samples) in frames of 20 ms; the last one carries what is left,
    so that none is shorter than 20 ms nor longer than 100 ms."""
    count = len(pcm) // AUDIO_FRAME_BYTES
    return [pcm[index * AUDIO_FRAME_BYTES:(index + 1) * AUDIO_FRAME_BYTES if index < count - 1 else len(pcm)]
            for index in range(count)]


def connect(url: str, secret: str, *, open_timeout: float = 10.0, resume: Optional[str] = None) -> Stream:
    """Read the stream of a call: ``url`` and ``secret`` are those of ``call.stream`` (``@bot.on_call_start``).

        async with connect(url, secret) as stream:
            async for frame in stream:          # Audio(pcm, at_ms), Video(jpeg, at_ms), Camera(on, at_ms), Microphone(on, at_ms), Interrupted(at_ms)
                ...

    The loop ends when the call does. The secret is sent as ``Authorization: Bearer <secret>``; an address that
    holds it is refused before any network.

    One client per call. When it connects, Technas tells the caller that the call is sent out (a short sound, then a
    sentence), and the first frame leaves after that sentence. The FIRST client keeps the place: another one that
    shows the secret is refused (``StreamTaken``), even after the first left. After a cut, call ``connect(url,
    secret)`` again from the same process: this package shows the resume token it received, and the caller is not told
    twice. From another process, give ``resume=stream.resume_token``.

    A person of the call can stop the stream: the loop ends, ``stream.stopped`` is true (``stream.stopped_by`` says
    ``"person"`` or ``"bot"``), and connecting again raises ``StreamStopped``.

    Raises ``StreamRefused`` when Technas refuses the connection (unknown or finished stream, wrong secret),
    ``StreamError`` otherwise (``code``: ``unavailable``, ``closed``, ``invalid_frame``, ``not_installed``,
    ``certificates`` when this Python cannot check the certificate of the address: install ``certifi``).
    A reader too slow loses frames, the images first: Technas never holds the call for it.
    """
    return Stream(url, secret, open_timeout=open_timeout, resume=resume)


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
        played.received_audio_frames, played.received_images, played.received_flushes     # what your server sent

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
        #: True once ``stop()`` was called: nobody reads this stream any more.
        self.stopped = False
        self._current: List[Any] = []
        #: Readers connected now: 0 or 1.
        self.reading = 0
        #: Frames of sound and images sent so far, to every reader.
        self.audio_frames = 0
        self.images = 0
        #: What readers SENT and Technas would take (``replay(send_audio=True, send_video=True)``): frames of
        #: sound, their length in seconds, images, and flushes.
        self.received_audio_frames = 0
        self.received_audio_seconds = 0.0
        self.received_images = 0
        self.received_flushes = 0
        #: Messages Technas would ignore: a sound or an image this stream does not take, a sound outside 20 to
        #: 100 ms or with half a sample, an image that is not a JPEG, a text, a type it does not know.
        self.received_ignored = 0
        #: Sound and images sent too fast, that Technas would drop: sound past 1.5 times the pace of a call with
        #: 3 seconds ahead, images past 15 a second.
        self.received_dropped = 0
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

    @property
    def send_audio(self) -> bool:
        """True when this replay takes the sound a reader sends."""
        return self.format.send.audio is not None

    @property
    def send_video(self) -> bool:
        """True when this replay takes the images a reader sends."""
        return self.format.send.video is not None

    def to_event(self) -> Dict[str, Any]:
        """The ``stream`` of a ``call.start`` event that offers this replay, as Technas writes it. It holds the
        secret: for an event you play (``call_start_event(stream=played.to_event())``), never for a log."""
        offered: Dict[str, Any] = {"id": self.id, "url": self.url, "secret": self.secret, "audio": self.audio,
                                   "video": self.video, "images_par_s": self.fps}
        if self.send_audio or self.send_video:
            offered["send"] = {"audio": self.send_audio, "video": self.send_video}
        return offered

    async def stop(self, *, by_bot: bool = False) -> None:
        """A person of the call stops the stream (``by_bot=True``: your bot does): the reader leaves, nobody returns."""
        self.stopped = True
        for reader in list(self._current):
            await reader.close(CLOSED_BY_BOT_CLOSE if by_bot else STOPPED_CLOSE, "stopped")

    def __repr__(self) -> str:
        sent = (f", received_audio_frames={self.received_audio_frames}, received_images={self.received_images}, "
                f"received_flushes={self.received_flushes}" if self.send_audio or self.send_video else "")
        return (f"Replay(url={self.url!r}, secret='***', seconds={self.seconds:g}, connections={self.connections}, "
                f"audio_frames={self.audio_frames}, images={self.images}{sent})")


def _frames(pcm: Optional[bytes], jpeg: Optional[bytes], fps: int, seconds: float,
            camera_off: Optional[Tuple[float, float]],
            microphone_off: Optional[Tuple[float, float]] = None,
            interrupted_at: Tuple[float, ...] = ()) -> List[Tuple[int, bytes]]:
    """(instant in ms, frame) of a whole replay, in the order they are sent."""
    planned: List[Tuple[int, int, bytes]] = []
    total_ms = int(seconds * 1000)
    for instant in interrupted_at:                      # with or without sound: after the sound of that instant
        planned.append((int(instant * 1000), 4, encode(Interrupted(int(instant * 1000)))))
    if pcm is not None:
        silence = bytes(AUDIO_FRAME_BYTES)
        muted = (int(microphone_off[0] * 1000), int(microphone_off[1] * 1000)) if microphone_off else None
        if muted:
            planned.append((muted[0], 3, encode(Microphone(False, muted[0]))))     # after the sound of that instant
            if muted[1] < total_ms:
                planned.append((muted[1], 0, encode(Microphone(True, muted[1]))))
        for index in range(total_ms // AUDIO_FRAME_MS):
            chunk = silence
            if pcm:
                start = index * AUDIO_FRAME_BYTES % len(pcm)                  # a short file starts again
                chunk = (pcm[start:start + AUDIO_FRAME_BYTES] + silence)[:AUDIO_FRAME_BYTES]
            at = (index + 1) * AUDIO_FRAME_MS
            if muted is not None and muted[0] < at <= muted[1]:       # muted: no sound is sent, as at Technas
                continue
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


def _instants(interrupted_at: Any, seconds: float) -> Tuple[float, ...]:
    """The seconds of ``replay(interrupted_at=…)``, in order: one number, or several."""
    if interrupted_at is None:
        return ()
    given = interrupted_at if isinstance(interrupted_at, (list, tuple)) else (interrupted_at,)
    if not given or any(isinstance(one, bool) or not isinstance(one, (int, float)) or not 0 <= one <= seconds
                        for one in given):
        raise StreamError("invalid_request", "replay(interrupted_at=2.5): the seconds the caller cuts the assistant "
                                             "off, one number or several (interrupted_at=(1, 2.5)), each from 0 to "
                                             f"the length of the stream ({seconds:g} s).")
    return tuple(sorted(float(one) for one in given))


@asynccontextmanager
async def replay(*, audio: _Source = True, video: _Source = None, fps: int = DEFAULT_FPS,
                 seconds: Optional[float] = None, camera_off: Optional[Tuple[float, float]] = None,
                 microphone_off: Optional[Tuple[float, float]] = None,
                 interrupted_at: Union[None, float, Sequence[float]] = None,
                 host: str = "127.0.0.1", port: int = 0, speed: float = 1.0,
                 send_audio: bool = False, send_video: bool = False) -> AsyncIterator[Replay]:
    """Serve a stream on this machine, in the very format of Technas: write and test a reader without a real call.

        async with replay(audio="hello.wav", video="face.jpg", seconds=5) as played:
            async with connect(played.url, played.secret) as stream:
                async for frame in stream:
                    ...

    ``audio``: ``True`` for silence, the path (or the bytes) of a WAV file (16-bit PCM, mono, 16,000 Hz; a short
    file starts again), ``False`` or ``None`` for no sound. ``video``: ``True`` for a small grey image, the path
    (or the bytes) of a JPEG, repeated ``fps`` times a second; ``None`` for no image. ``seconds``: how long the
    stream plays for each reader (the length of the WAV file when one is given, else 10). ``camera_off=(2, 3)``:
    the caller turns the camera off at 2 s and back on at 3 s. ``microphone_off=(2, 3)``: the caller mutes the
    microphone at 2 s and opens it again at 3 s; no sound is sent in between, as at Technas.
    ``interrupted_at=2.5`` (or several: ``interrupted_at=(1, 2.5)``): the caller cuts the assistant off at 2.5 s, an
    ``Interrupted`` frame is sent at that instant, with or without sound. ``speed=0`` sends everything at once
    (a test).

    ``send_audio=True``, ``send_video=True``: the replay takes what the reader SENDS (``stream.send_audio``,
    ``stream.send_video``, ``stream.flush``), with the bounds of Technas, and counts it: ``played.received_audio_frames``,
    ``played.received_audio_seconds``, ``played.received_images``, ``played.received_flushes``,
    ``played.received_ignored`` (what Technas would ignore) and ``played.received_dropped`` (sent too fast). It
    plays none of it. ``audio=False`` with ``send_audio=True`` is a stream your server only talks on: it stays
    open for ``seconds``.

    As at Technas: the address is ``…/fonctions/flux/<id>``, the secret goes in ``Authorization: Bearer``, a wrong
    one is answered 404; the first reader keeps the place, another that shows the secret is answered 409, and the
    same one comes back with its resume token; after ``played.stop()`` (a person stops it) the reader is closed with
    4003 and the address answers 410. One text message then frames, the
    end frame then a close 1000; a message too big closes the connection (1009): more than 1 KB for a reader that
    may send nothing and for any text, 5 + 3,200 bytes when only the sound is taken, 5 + 300,000 with the images.
    It listens on this machine only. Needs ``websockets`` (``technas[stream]``).
    """
    try:
        from websockets.asyncio.server import serve
        from websockets.exceptions import ConnectionClosed
    except ImportError as error:
        raise StreamError("not_installed", _INSTALL.replace("Reading", "Replaying")) from error
    for name, value in (("send_audio", send_audio), ("send_video", send_video)):
        if not isinstance(value, bool):
            raise StreamError("invalid_request", f"replay({name}=…): True or False, received {value!r}.")
    if audio in (False, None) and video in (False, None) and not send_audio and not send_video:
        raise StreamError("invalid_request", "replay(…): a stream carries the sound, the images, or both: "
                                             "audio=True, or video=True (or send_audio=True for a stream your "
                                             "server only talks on).")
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
    if microphone_off is not None and (pcm is None or len(microphone_off) != 2
                                       or not 0 <= microphone_off[0] < microphone_off[1]):
        raise StreamError("invalid_request", "replay(microphone_off=(2, 3)): the seconds the microphone is muted "
                                             "and opened again, with audio=….")
    cuts = _instants(interrupted_at, float(seconds))
    ident, secret, token = (_random.token_urlsafe(32) for _ in range(3))
    taken: List[bool] = []
    path = STREAM_PATH + ident
    shape = Format(1, AudioTrack() if pcm is not None else None, VideoTrack(fps=fps) if jpeg is not None else None,
                   SendFormat(AudioTrack() if send_audio else None, SendVideoTrack() if send_video else None))
    # One message, at most, as at Technas: 1 KB for a reader that sends nothing, else a frame of what is taken.
    limit = (HEADER_BYTES + SEND_IMAGE_MAX_BYTES if send_video else HEADER_BYTES + SEND_AUDIO_MAX_BYTES
             if send_audio else _MAX_TEXT_BYTES)
    frames = _frames(pcm, jpeg, fps, float(seconds), camera_off, microphone_off, cuts)
    current: List[Any] = []
    played: Replay

    def gate(connection: Any, request: Any) -> Any:
        given = request.headers.get("Authorization") or ""
        right = hmac.compare_digest(given.encode(), f"Bearer {secret}".encode())
        back = hmac.compare_digest(given.encode(), f"Bearer {token}".encode())
        if request.path != path or not (right or back):
            played.refused += 1
            return connection.respond(404, "Not Found\n")       # the same for a wrong address and a wrong secret
        if played.stopped:
            played.refused += 1
            return connection.respond(410, "Gone\n")
        if right and taken:
            played.refused += 1
            return connection.respond(409, "Conflict\n")        # the first reader keeps the place
        taken.append(True)
        return None

    async def listen(connection: Any) -> None:
        """What the reader sends: counted as Technas would take it, never played."""
        loop = asyncio.get_running_loop()
        seen = loop.time()
        sound, pictures = _TAKEN_AUDIO_AHEAD, float(_TAKEN_IMAGES_BURST)     # what may still be taken right now
        try:
            async for message in connection:
                now = loop.time()
                sound = min(_TAKEN_AUDIO_AHEAD, sound + (now - seen) * _TAKEN_AUDIO_PACE)
                pictures = min(float(_TAKEN_IMAGES_BURST), pictures + (now - seen) * SEND_MAX_FPS)
                seen = now
                if isinstance(message, str):
                    if len(message.encode("utf-8")) > _MAX_TEXT_BYTES:
                        await connection.close(1009, "too big")      # a text stays bounded to 1 KB
                        return
                    played.received_ignored += 1
                    continue
                kind, payload = (message[0], message[HEADER_BYTES:]) if len(message) >= HEADER_BYTES else (-1, b"")
                if kind == FRAME_AUDIO and send_audio and len(payload) % 2 == 0 \
                        and SEND_AUDIO_MIN_BYTES <= len(payload) <= SEND_AUDIO_MAX_BYTES:
                    lasts = len(payload) / (AUDIO_RATE * 2)
                    if lasts > sound + 1e-9:
                        played.received_dropped += 1
                        continue
                    sound -= lasts
                    played.received_audio_frames += 1
                    played.received_audio_seconds += lasts
                elif kind == FRAME_VIDEO and send_video and payload.startswith(_JPEG_START) \
                        and len(payload) <= SEND_IMAGE_MAX_BYTES:
                    if pictures < 1:
                        played.received_dropped += 1
                        continue
                    pictures -= 1
                    played.received_images += 1
                elif kind == FRAME_FLUSH and send_audio and not payload:
                    played.received_flushes += 1
                else:
                    played.received_ignored += 1
        except ConnectionClosed:
            pass

    async def play(connection: Any) -> None:
        for former in current:                                   # the same reader came back: its old connection ends
            await former.close(REPLACED_CLOSE, "replaced")
        current[:] = [connection]
        played.connections += 1
        played.reading += 1
        loop = asyncio.get_running_loop()
        started = loop.time()
        heard = asyncio.ensure_future(listen(connection))
        try:
            await connection.send(json.dumps({**shape.to_wire(), "resume": token}))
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
            if speed > 0:                                        # a stream that carries nothing lasts as long
                wait = started + float(seconds) / speed - loop.time()
                if wait > 0:
                    await asyncio.sleep(wait)
            await connection.send(encode(End(int(float(seconds) * 1000))))
            played.finished.set()
            await connection.close(1000)
        except ConnectionClosed:
            pass                                                 # the reader left, or was replaced
        finally:
            heard.cancel()
            played.reading -= 1
            if connection in current:
                current.remove(connection)

    # A message too big closes the connection (1009), as at Technas: 1 KB for a reader that may send nothing.
    server = await serve(play, host, port, process_request=gate, max_size=limit)
    try:
        bound = next(iter(server.sockets)).getsockname()[1]
        where = f"[{host}]" if ":" in host else host
        played = Replay(f"ws://{where}:{bound}{path}", secret, shape, float(seconds))
        played._current = current
        yield played
    finally:
        server.close()
        await server.wait_closed()
