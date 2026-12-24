"""``t.speech``: speech-to-text, text-to-speech and voice-to-voice, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    heard = t.speech.transcribe(open("note.ogg", "rb"), language="fr")
    print(heard.text, heard.duration_seconds, heard.credits_charged)
    said = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)        # left out: Voice.ALBA
    open("bonjour.mp3", "wb").write(said.audio)

Voice to voice (live calls) speaks the OpenAI Realtime events, unchanged:

    with t.speech.realtime() as session:            # pip install "technas[realtime]"
        session.send({"type": "session.update", "session": {"instructions": "Sois bref."}})
        for event in session:
            ...

A tool that already speaks OpenAI Realtime (LiveKit, Pipecat…) connects with
``t.speech.realtime_endpoint()``: its ``base_url`` and ``api_key``.

Everything is paid in the same prepaid AI credits as ``t.llm``: per minute of audio heard, per 1,000
characters said, per 1,000 tokens of a voice-to-voice turn. Too few credits: ``AIError``
``insufficient_credits``. Server side only: the secret never goes to a browser or a mobile app.
"""

from __future__ import annotations

import base64
import io
import json
import os
import wave
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, BinaryIO, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Union

import httpx

from ._ai import DEFAULT_BASE_URL, USER_AGENT, AIError, Transport, number, refuse
from .names import AudioFormat, Voice

__all__ = ["Speech", "AIError", "AudioFormat", "Voice", "Transcription", "SpokenAudio", "SpokenPart", "RecordedPart", "Voices",
           "RealtimeSession", "RealtimeEndpoint", "Audio"]

MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_TEXT = 4000
MAX_PARTS = 40
FORMATS = ("mp3", "wav", "opus", "pcm")
#: Audio to transcribe: bytes, a path, or a binary file object.
Audio = Union[bytes, bytearray, str, "os.PathLike[str]", BinaryIO]


@dataclass(frozen=True)
class Transcription:
    text: str
    language: Optional[str] = None
    duration_seconds: float = 0.0
    #: AI credits charged. Credits are not money: there is no price here.
    credits_charged: int = 0


@dataclass(frozen=True)
class SpokenAudio:
    audio: bytes
    content_type: str = "audio/mpeg"
    credits_charged: int = 0
    request_id: Optional[str] = None


@dataclass(frozen=True)
class SpokenPart:
    """A piece of text and the language it is said in (``fr``, ``en``…). Give ``synthesize`` a list of them: the same
    voice says each piece with that language's accent, and the pieces come back as ONE audio."""
    text: str
    language: str

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not self.text.strip() or len(self.text) > MAX_TEXT:
            raise refuse("text", f"of a SpokenPart is a string of 1 to {MAX_TEXT} characters")
        if not _is_language(self.language):
            raise refuse("language", "of a SpokenPart is a two- or three-letter lowercase code, e.g. fr")


@dataclass(frozen=True)
class RecordedPart:
    """A fixed recording put in the note as it is, between ``SpokenPart`` pieces: a proper name the voice cannot say.
    ``wav`` is WAV bytes, mono, 16-bit, 24 kHz, 6 seconds at most. The service brings it to the loudness of the voice
    around it, with a short pause on each side, and does not charge for it. ``RecordedPart.from_file(path)``."""
    wav: bytes = field(repr=False)

    def __post_init__(self) -> None:
        try:
            with wave.open(io.BytesIO(self.wav), "rb") as w:
                if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 24000):
                    raise refuse("wav", "of a RecordedPart is mono, 16-bit, 24 kHz")
                if not 0 < w.getnframes() <= 24000 * 6:
                    raise refuse("wav", "of a RecordedPart lasts 6 seconds at most")
        except (wave.Error, EOFError, TypeError) as e:
            raise refuse("wav", "of a RecordedPart is the bytes of a WAV file") from e

    @classmethod
    def from_file(cls, path: str) -> "RecordedPart":
        with open(path, "rb") as f:
            return cls(f.read())


def _is_language(code: Any) -> bool:
    return isinstance(code, str) and 2 <= len(code) <= 3 and code.isascii() and code.isalpha() and code.islower()


@dataclass(frozen=True)
class Voices:
    voices: List[str] = field(default_factory=list)
    default: Optional[str] = None


@dataclass(frozen=True)
class RealtimeEndpoint:
    """Where a tool that speaks OpenAI Realtime connects. ``api_key`` is a secret: server side only."""

    url: str
    base_url: str
    api_key: str = field(repr=False)
    headers: Dict[str, str] = field(repr=False, default_factory=dict)


class RealtimeSession:
    """An open voice-to-voice session: ``send`` an event, read events by iterating. Closes with ``with``."""

    def __init__(self, socket: Any) -> None:
        self._socket = socket

    def send(self, event: Mapping[str, Any]) -> None:
        if not isinstance(event, Mapping) or not isinstance(event.get("type"), str):
            raise refuse("event", 'is an object with a "type", e.g. {"type": "response.create"}')
        self._socket.send(json.dumps(dict(event)))

    def recv(self, timeout: Optional[float] = None) -> Dict[str, Any]:
        """The next event. A refusal by Technas (credits, limits, outage) raises ``AIError``."""
        raw = self._socket.recv(timeout) if timeout is not None else self._socket.recv()
        try:
            event = json.loads(raw)
        except (TypeError, ValueError):
            event = None
        if not isinstance(event, dict):
            return {"type": "unknown", "raw": raw}
        error = event.get("error") if event.get("type") == "error" else None
        if isinstance(error, Mapping) and error.get("type") == "technas_error":
            raise AIError(str(error.get("code") or "unavailable"), str(error.get("message") or ""),
                          402 if error.get("code") == "insufficient_credits" else 0)
        return event

    def __iter__(self) -> Iterator[Dict[str, Any]]:
        while True:
            try:
                yield self.recv()
            except AIError:
                raise
            except Exception:  # the socket is closed: the session is over
                return

    def close(self) -> None:
        try:
            self._socket.close()
        except Exception:  # already closed
            pass

    def __enter__(self) -> "RealtimeSession":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


def _connect(url: str, headers: Dict[str, str]) -> Any:
    try:
        from websockets.sync.client import connect
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise AIError("realtime_not_installed", 'Voice to voice needs the websockets package: pip install "technas[realtime]"') from exc
    return connect(url, additional_headers=headers, open_timeout=15, max_size=4 * 1024 * 1024)


class _Gateway:
    """The Technas gateway (``/v1/speech``), paid in AI credits."""

    def __init__(self, transport: Transport, connect: Optional[Callable[[str, Dict[str, str]], Any]] = None) -> None:
        self._transport = transport
        self._connect = connect or _connect

    def transcribe(self, audio: bytes, *, filename: str, content_type: str, language: Optional[str],
                   prompt: Optional[str]) -> Transcription:
        fields = {name: value for name, value in (("language", language), ("prompt", prompt)) if value is not None}
        data = self._transport.json("POST", "/v1/speech/transcriptions", data=fields,
                                    files={"file": (filename, audio, content_type)})
        text = data.get("text")
        return Transcription(text=text if isinstance(text, str) else "",
                             language=data.get("language") if isinstance(data.get("language"), str) else None,
                             duration_seconds=number(data.get("duration_seconds")),
                             credits_charged=int(number(data.get("credits_charged"))))

    def synthesize(self, text: Union[str, Sequence[Union[SpokenPart, RecordedPart]]], *, voice: Optional[str],
                   format: str, instructions: Optional[str], language: Optional[str] = None) -> SpokenAudio:
        body: Dict[str, Any] = ({"text": text} if isinstance(text, str)
                                else {"parts": [{"audio": base64.b64encode(p.wav).decode("ascii")}
                                                if isinstance(p, RecordedPart)
                                                else {"text": p.text, "language": p.language} for p in text]})
        body["format"] = format
        if language is not None:
            body["language"] = language
        if voice is not None:
            body["voice"] = voice
        if instructions is not None:
            body["instructions"] = instructions
        response = self._transport.request("POST", "/v1/speech/synthesis", json=body)
        charged = response.headers.get("x-credits-charged", "")
        return SpokenAudio(audio=response.content, content_type=response.headers.get("content-type", "audio/mpeg"),
                           credits_charged=int(charged) if charged.isdigit() else 0,
                           request_id=response.headers.get("x-request-id"))

    def endpoint(self) -> RealtimeEndpoint:
        base = "ws" + self._transport.base_url[4:] + "/v1/speech"      # https → wss, http → ws
        key = self._transport.key()
        return RealtimeEndpoint(url=base + "/realtime", base_url=base, api_key=key,
                                headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT})

    def realtime(self) -> RealtimeSession:
        where = self.endpoint()
        try:
            socket = self._connect(where.url, where.headers)
        except AIError:
            raise
        except Exception as exc:
            raise AIError("unavailable", "Technas could not be reached") from exc
        return RealtimeSession(socket)


def _audio(audio: Any, filename: Optional[str]) -> "tuple[bytes, str]":
    if isinstance(audio, (bytes, bytearray)):
        data, name = bytes(audio), filename or "audio"
    elif isinstance(audio, (str, os.PathLike)):
        try:
            with open(audio, "rb") as handle:
                data = handle.read(MAX_AUDIO_BYTES + 1)
        except OSError as exc:
            raise refuse("audio", "is bytes, a readable file path or a binary file object") from exc
        name = filename or os.path.basename(os.fspath(audio))
    elif callable(getattr(audio, "read", None)):
        data = audio.read(MAX_AUDIO_BYTES + 1)
        name = filename or os.path.basename(str(getattr(audio, "name", "") or "audio"))
        if not isinstance(data, (bytes, bytearray)):
            raise refuse("audio", "is opened in binary mode")
        data = bytes(data)
    else:
        raise refuse("audio", "is bytes, a readable file path or a binary file object")
    if not data:
        raise refuse("audio", "is empty")
    if len(data) > MAX_AUDIO_BYTES:
        raise AIError("audio_too_large", "The audio file is larger than 25 MB", 0)
    return data, name or "audio"


class Speech:
    """``transcribe``, ``synthesize``, ``voices`` and ``realtime``. Created by ``Technas().speech``, or on its own."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 120.0,
                 http_client: Optional[httpx.Client] = None,
                 realtime_connect: Optional[Callable[[str, Dict[str, str]], Any]] = None) -> None:
        self._transport = Transport(secret, base_url, timeout, http_client)
        self._gateway = _Gateway(self._transport, realtime_connect)

    def __repr__(self) -> str:
        return f"Speech(base_url={self._transport.base_url!r})"

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret: the test-mode AI credits are used."""
        self._transport.key()
        return self._transport.mode == "test"

    def voices(self) -> Voices:
        """The voice names your key may use. They are the values of ``Voice``: prefer the constants."""
        data = self._transport.json("GET", "/v1/speech/voices")
        return Voices(voices=[str(v["id"]) for v in data.get("voices") or [] if isinstance(v, Mapping) and "id" in v],
                      default=data.get("default") if isinstance(data.get("default"), str) else None)

    def transcribe(self, audio: Audio, *, filename: Optional[str] = None, content_type: Optional[str] = None,
                   language: Optional[str] = None, prompt: Optional[str] = None) -> Transcription:
        """The text of an audio file (25 MB and 10 minutes at most). ``language``: two letters, e.g. ``fr``."""
        if language is not None and not (isinstance(language, str) and len(language) == 2
                                         and language.isalpha() and language.islower()):
            raise refuse("language", "is a two-letter code, e.g. fr")
        if prompt is not None and not (isinstance(prompt, str) and len(prompt) <= 500):
            raise refuse("prompt", "is a string of at most 500 characters")
        data, name = _audio(audio, filename)
        return self._gateway.transcribe(data, filename=name, content_type=content_type or "application/octet-stream",
                                         language=language, prompt=prompt)

    def synthesize(self, text: Union[str, Sequence[Union[SpokenPart, RecordedPart]]], *,
                   voice: Union[Voice, str, None] = None,
                   format: str = "mp3", instructions: Optional[str] = None,
                   language: Optional[str] = None) -> SpokenAudio:
        """The audio of a text (4,000 characters at most). ``voice``: a ``Voice``; left out, ``Voice.ALBA``.

        ``format``: mp3, wav, opus or pcm. ``language`` (``fr``, ``en``…): the text is said with that language's
        accent, and a CEFR level such as « B1 » is read as a letter and a number.

        A text that mixes languages is a list of ``SpokenPart`` instead: the same voice says each part in its own
        language, and the parts come back as one audio (mp3, wav or pcm; 40 parts at most, 4,000 characters in all).
        Charged once, per thousand characters, like a single text. A ``RecordedPart`` among them is a fixed recording
        put in as it is (a proper name the voice cannot say), brought to the loudness of the voice, not charged.
        """
        if isinstance(voice, Enum):
            voice = voice.value
        if isinstance(text, (list, tuple)):
            if not 1 <= len(text) <= MAX_PARTS or not all(isinstance(p, (SpokenPart, RecordedPart)) for p in text):
                raise refuse("text", f"is a string, or a list of 1 to {MAX_PARTS} SpokenPart or RecordedPart")
            if not any(isinstance(p, SpokenPart) for p in text):
                raise refuse("text", "holds at least one SpokenPart")
            if sum(len(p.text) for p in text if isinstance(p, SpokenPart)) > MAX_TEXT:
                raise refuse("text", f"holds {MAX_TEXT} characters at most, all parts together")
            if language is not None:
                raise refuse("language", "goes in each SpokenPart when the text is a list of parts")
            if format == "opus":
                raise refuse("format", "is mp3, wav or pcm for a list of parts")
            text = list(text)
        elif not isinstance(text, str) or not 1 <= len(text) <= MAX_TEXT:
            raise refuse("text", f"is a string of 1 to {MAX_TEXT} characters")
        if language is not None and not _is_language(language):
            raise refuse("language", "is a two- or three-letter lowercase code, e.g. fr")
        if format not in FORMATS:
            raise refuse("format", "is mp3, wav, opus or pcm")
        if voice is not None and not (isinstance(voice, str) and voice):
            raise refuse("voice", "is a Voice (Voice.ALBA, Voice.NINA, …) or an id from speech.voices()")
        if instructions is not None and not (isinstance(instructions, str) and len(instructions) <= 500):
            raise refuse("instructions", "is a string of at most 500 characters")
        return self._gateway.synthesize(text, voice=voice, format=format, instructions=instructions, language=language)

    def realtime(self) -> RealtimeSession:
        """Open a voice-to-voice session (OpenAI Realtime events). Charged at each turn."""
        return self._gateway.realtime()

    def realtime_endpoint(self) -> RealtimeEndpoint:
        """The Technas address for a tool that already speaks OpenAI Realtime: ``base_url`` and ``api_key``."""
        return self._gateway.endpoint()

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "Speech":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
