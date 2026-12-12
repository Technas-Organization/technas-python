"""``t.speech``: speech-to-text, text-to-speech and voice-to-voice, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    heard = t.speech.transcribe(open("note.ogg", "rb"), language="fr")
    print(heard.text, heard.duration_seconds, heard.credits_charged)
    said = t.speech.synthesize("Bonjour et bienvenue.", voice=t.speech.voices().default)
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

The Technas gateway is the default. ``Technas(speech=provider)`` hands ``transcribe``, ``synthesize``
and ``realtime`` to your own provider instead (see ``SpeechProvider``).
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Callable, Dict, Iterator, List, Mapping, Optional, Protocol, Union, runtime_checkable

import httpx

from ._ai import DEFAULT_BASE_URL, USER_AGENT, AIError, Transport, number, refuse

__all__ = ["Speech", "AIError", "SpeechProvider", "TechnasSpeech", "Transcription", "SpokenAudio", "Voices",
           "RealtimeSession", "RealtimeEndpoint", "Audio"]

MAX_AUDIO_BYTES = 25 * 1024 * 1024
MAX_TEXT = 4000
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


@runtime_checkable
class SpeechProvider(Protocol):
    """The adapter: what answers ``t.speech``. The default is ``TechnasSpeech``."""

    def transcribe(self, audio: bytes, *, filename: str, content_type: str, language: Optional[str],
                   prompt: Optional[str]) -> Transcription: ...

    def synthesize(self, text: str, *, voice: Optional[str], format: str, instructions: Optional[str]) -> SpokenAudio: ...

    def realtime(self) -> RealtimeSession: ...


def _connect(url: str, headers: Dict[str, str]) -> Any:
    try:
        from websockets.sync.client import connect
    except ImportError as exc:  # pragma: no cover - depends on the install
        raise AIError("realtime_not_installed", 'Voice to voice needs the websockets package: pip install "technas[realtime]"') from exc
    return connect(url, additional_headers=headers, open_timeout=15, max_size=4 * 1024 * 1024)


class TechnasSpeech:
    """The default provider: the Technas gateway (``/v1/speech``), paid in AI credits."""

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

    def synthesize(self, text: str, *, voice: Optional[str], format: str, instructions: Optional[str]) -> SpokenAudio:
        body: Dict[str, Any] = {"text": text, "format": format}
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
                 http_client: Optional[httpx.Client] = None, provider: Optional[SpeechProvider] = None,
                 realtime_connect: Optional[Callable[[str, Dict[str, str]], Any]] = None) -> None:
        self._transport = Transport(secret, base_url, timeout, http_client)
        self._technas = TechnasSpeech(self._transport, realtime_connect)
        if provider is not None and not all(callable(getattr(provider, name, None))
                                            for name in ("transcribe", "synthesize", "realtime")):
            raise refuse("provider", "is an object with transcribe, synthesize and realtime")
        self._provider: SpeechProvider = provider or self._technas

    def __repr__(self) -> str:
        return f"Speech(base_url={self._transport.base_url!r})"

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret: the test-mode AI credits are used."""
        self._transport.key()
        return self._transport.mode == "test"

    def voices(self) -> Voices:
        """The voices of the Technas gateway. Pass one to ``synthesize``."""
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
        return self._provider.transcribe(data, filename=name, content_type=content_type or "application/octet-stream",
                                         language=language, prompt=prompt)

    def synthesize(self, text: str, *, voice: Optional[str] = None, format: str = "mp3",
                   instructions: Optional[str] = None) -> SpokenAudio:
        """The audio of a text (4,000 characters at most). ``format``: mp3, wav, opus or pcm."""
        if not isinstance(text, str) or not 1 <= len(text) <= MAX_TEXT:
            raise refuse("text", f"is a string of 1 to {MAX_TEXT} characters")
        if format not in FORMATS:
            raise refuse("format", "is mp3, wav, opus or pcm")
        if voice is not None and not (isinstance(voice, str) and voice):
            raise refuse("voice", "is a voice id from speech.voices()")
        if instructions is not None and not (isinstance(instructions, str) and len(instructions) <= 500):
            raise refuse("instructions", "is a string of at most 500 characters")
        return self._provider.synthesize(text, voice=voice, format=format, instructions=instructions)

    def realtime(self) -> RealtimeSession:
        """Open a voice-to-voice session (OpenAI Realtime events). Charged at each turn."""
        return self._provider.realtime()

    def realtime_endpoint(self) -> RealtimeEndpoint:
        """The Technas address for a tool that already speaks OpenAI Realtime: ``base_url`` and ``api_key``."""
        return self._technas.endpoint()

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "Speech":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
