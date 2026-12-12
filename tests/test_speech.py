"""``t.speech``: transcription, synthesis, voices, voice to voice, the adapter, and the errors."""

from __future__ import annotations

import io
import json
from typing import Any, Callable, Dict, List

import httpx
import pytest

from technas import Technas
from technas.speech import AIError, RealtimeSession, Speech, SpokenAudio, Transcription, Voices

SECRET = "tps_test_pk_demo12345678.whsec_demo"


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request], **options: Any) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)), **options)


def test_transcribe_sends_the_file_and_reads_the_text():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={"text": "Bonjour.", "language": "fr", "duration_seconds": 4.15,
                                                    "credits_charged": 1}), seen)
    out = t.speech.transcribe(b"OggS-audio", filename="note.ogg", content_type="audio/ogg", language="fr", prompt="Technas")
    assert out == Transcription("Bonjour.", "fr", 4.15, 1)
    (request,) = seen
    assert (request.method, str(request.url)) == ("POST", "https://pay-api.technas.fr/v1/speech/transcriptions")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert request.headers["content-type"].startswith("multipart/form-data; boundary=")
    body = request.content
    assert b'name="file"; filename="note.ogg"\r\nContent-Type: audio/ogg\r\n\r\nOggS-audio' in body
    assert b'name="language"\r\n\r\nfr' in body and b'name="prompt"\r\n\r\nTechnas' in body
    assert b'name="model"' not in body


def test_transcribe_reads_a_path_and_a_file_object(tmp_path):
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={"text": "a"}), seen)
    path = tmp_path / "appel.wav"
    path.write_bytes(b"RIFF-son")
    assert t.speech.transcribe(path).text == "a"
    assert t.speech.transcribe(str(path)).language is None
    with open(path, "rb") as handle:
        t.speech.transcribe(handle)
    t.speech.transcribe(io.BytesIO(b"RIFF-son"))
    names = [b'filename="appel.wav"' in r.content for r in seen]
    assert names == [True, True, True, False] and all(b"RIFF-son" in r.content for r in seen)
    assert b'name="language"' not in seen[0].content


@pytest.mark.parametrize("audio, options, code", [
    (b"", {}, "invalid_request"), (3, {}, "invalid_request"), ("/nulle/part.wav", {}, "invalid_request"),
    (io.StringIO("texte"), {}, "invalid_request"),
    (b"x", {"language": "french"}, "invalid_request"), (b"x", {"prompt": "p" * 501}, "invalid_request"),
])
def test_a_wrong_audio_is_refused_before_any_call(audio, options, code):
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={}), seen)
    with pytest.raises(AIError) as refused:
        t.speech.transcribe(audio, **options)
    assert refused.value.code == code and refused.value.status == 0 and seen == []


def test_an_audio_over_25_mb_is_refused_before_any_call(monkeypatch):
    import technas.speech as speech
    monkeypatch.setattr(speech, "MAX_AUDIO_BYTES", 10)
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={}), seen)
    for audio in (b"x" * 11, io.BytesIO(b"x" * 11)):
        with pytest.raises(AIError) as refused:
            t.speech.transcribe(audio)
        assert refused.value.code == "audio_too_large"
    assert seen == []


def test_synthesize_posts_the_text_and_returns_the_audio():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, content=b"ID3-audio", headers={
        "content-type": "audio/ogg", "x-credits-charged": "51", "x-request-id": "appel-1"}), seen)
    out = t.speech.synthesize("Bonjour", voice="nova", format="opus", instructions="Ton calme.")
    assert out == SpokenAudio(b"ID3-audio", "audio/ogg", 51, "appel-1")
    (request,) = seen
    assert (request.method, request.url.path) == ("POST", "/v1/speech/synthesis")
    assert json.loads(request.content) == {"text": "Bonjour", "format": "opus", "voice": "nova", "instructions": "Ton calme."}
    t.speech.synthesize("Bonjour")
    assert json.loads(seen[1].content) == {"text": "Bonjour", "format": "mp3"}


@pytest.mark.parametrize("text, options", [("", {}), ("a" * 4001, {}), (None, {}), ("a", {"format": "flac"}),
                                           ("a", {"voice": ""}), ("a", {"instructions": "i" * 501})])
def test_a_wrong_synthesis_is_refused_before_any_call(text, options):
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, content=b"x"), seen)
    with pytest.raises(AIError) as refused:
        t.speech.synthesize(text, **options)
    assert refused.value.code == "invalid_request" and seen == []


def test_voices_and_the_errors_of_the_server():
    t = _client(lambda _r: httpx.Response(200, json={"voices": [{"id": "alloy"}, {"id": "nova"}], "default": "alloy"}), [])
    assert t.speech.voices() == Voices(["alloy", "nova"], "alloy")
    t = _client(lambda _r: httpx.Response(402, json={"code": "insufficient_credits", "message": "Not enough AI credits"}), [])
    for call in (lambda: t.speech.synthesize("Bonjour"), lambda: t.speech.transcribe(b"x")):
        with pytest.raises(AIError) as refused:
            call()
        assert (refused.value.code, refused.value.status) == ("insufficient_credits", 402)


class _Socket:
    def __init__(self, events: List[Any]) -> None:
        self.sent: List[str] = []
        self.events = list(events)
        self.closed = False

    def send(self, text: str) -> None:
        self.sent.append(text)

    def recv(self, timeout: Any = None) -> str:
        if not self.events:
            raise ConnectionError("closed")
        event = self.events.pop(0)
        return event if isinstance(event, str) else json.dumps(event)

    def close(self) -> None:
        self.closed = True


def test_realtime_opens_the_technas_socket_with_the_key_and_relays_events():
    opened: List[Any] = []
    socket = _Socket([{"type": "session.created"}, "pas du json", {"type": "response.done", "response": {"id": "r1"}}])

    def connect(url: str, headers: Dict[str, str]) -> _Socket:
        opened.append((url, headers))
        return socket
    speech = Speech(SECRET, realtime_connect=connect)
    with speech.realtime() as session:
        assert isinstance(session, RealtimeSession)
        session.send({"type": "session.update", "session": {"instructions": "Sois bref."}})
        events = list(session)
    assert [e["type"] for e in events] == ["session.created", "unknown", "response.done"]
    assert json.loads(socket.sent[0]) == {"type": "session.update", "session": {"instructions": "Sois bref."}}
    assert socket.closed
    ((url, headers),) = opened
    assert url == "wss://pay-api.technas.fr/v1/speech/realtime"
    assert headers["Authorization"] == "Bearer pk_demo12345678"
    with pytest.raises(AIError):
        session.send({"sans": "type"})  # type: ignore[arg-type]


def test_realtime_raises_a_refusal_by_technas_and_passes_an_error_of_the_model():
    refusal = {"type": "error", "error": {"type": "technas_error", "code": "insufficient_credits", "message": "Not enough AI credits"}}
    mistake = {"type": "error", "error": {"type": "invalid_request_error", "code": "invalid_value", "message": "x"}}
    session = Speech(SECRET, realtime_connect=lambda _u, _h: _Socket([mistake, refusal])).realtime()
    assert session.recv() == mistake
    with pytest.raises(AIError) as refused:
        session.recv()
    assert (refused.value.code, refused.value.status) == ("insufficient_credits", 402)
    session = Speech(SECRET, realtime_connect=lambda _u, _h: _Socket([refusal])).realtime()
    with pytest.raises(AIError):
        list(session)

    def down(_url: str, _headers: Dict[str, str]) -> Any:
        raise OSError("refused")
    with pytest.raises(AIError) as unreachable:
        Speech(SECRET, realtime_connect=down).realtime()
    assert unreachable.value.code == "unavailable"


def test_the_realtime_endpoint_is_what_an_openai_realtime_tool_needs():
    where = Speech(SECRET).realtime_endpoint()
    assert (where.url, where.base_url, where.api_key) == (
        "wss://pay-api.technas.fr/v1/speech/realtime", "wss://pay-api.technas.fr/v1/speech", "pk_demo12345678")
    assert "pk_demo" not in repr(where)
    assert Speech(SECRET, base_url="http://localhost:8080/").realtime_endpoint().url == "ws://localhost:8080/v1/speech/realtime"


class _Mine:
    def __init__(self) -> None:
        self.calls: List[Any] = []

    def transcribe(self, audio: bytes, **options: Any) -> Transcription:
        self.calls.append(("transcribe", audio, options))
        return Transcription("entendu chez moi")

    def synthesize(self, text: str, **options: Any) -> SpokenAudio:
        self.calls.append(("synthesize", text, options))
        return SpokenAudio(b"dit chez moi")

    def realtime(self) -> RealtimeSession:
        self.calls.append(("realtime",))
        return RealtimeSession(_Socket([]))


def test_your_own_provider_answers_and_technas_is_not_called():
    seen: List[httpx.Request] = []
    mine = _Mine()
    t = _client(lambda _r: httpx.Response(500), seen, speech=mine)
    assert t.speech.transcribe(b"son", language="fr").text == "entendu chez moi"
    assert t.speech.synthesize("Bonjour").audio == b"dit chez moi"
    t.speech.realtime().close()
    assert mine.calls == [
        ("transcribe", b"son", {"filename": "audio", "content_type": "application/octet-stream", "language": "fr", "prompt": None}),
        ("synthesize", "Bonjour", {"voice": None, "format": "mp3", "instructions": None}), ("realtime",)]
    assert seen == []
    with pytest.raises(AIError):
        t.speech.synthesize("")
    assert len(mine.calls) == 3
    with pytest.raises(AIError):
        Speech(SECRET, provider=object())  # type: ignore[arg-type]
