"""``t.llm``: exact routes, the key, the bodies, the stream, the adapter, and the errors."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any, Callable, Iterator, List

import httpx
import pytest

from technas import Technas
from technas.llm import AIError, Balance, ChatChunk, ChatResult, Llm, Usage

SECRET = "tps_test_pk_demo12345678.whsec_demo"
MESSAGES = [{"role": "user", "content": "Bonjour"}]


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request], **options: Any) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)), **options)


def _sse(*events: Any) -> bytes:
    return b"".join(b"data: " + (e if isinstance(e, bytes) else json.dumps(e).encode()) + b"\n\n" for e in events)


def test_chat_posts_the_checked_request_with_the_key_and_reads_the_answer():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={
        "id": "chatcmpl-1", "model": "claude-haiku-4-5",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "Bonjour !"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7}, "credits_charged": 1}), seen)
    out = t.llm.chat(model="claude-haiku-4-5", messages=MESSAGES + [{"role": "assistant", "content": "x", "extra": 1}],
                     max_tokens=50, temperature=0.2, response_format="json_object")
    assert isinstance(out, ChatResult)
    assert (out.content, out.finish_reason, out.id, out.credits_charged) == ("Bonjour !", "stop", "chatcmpl-1", 1)
    assert out.usage == Usage(3, 4, 7)
    (request,) = seen
    assert (request.method, str(request.url)) == ("POST", "https://pay-api.technas.fr/v1/llm/chat/completions")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert json.loads(request.content) == {
        "model": "claude-haiku-4-5", "messages": MESSAGES + [{"role": "assistant", "content": "x"}],
        "max_tokens": 50, "temperature": 0.2, "response_format": {"type": "json_object"}}


def test_a_null_content_is_an_empty_answer_not_a_crash():
    t = _client(lambda _r: httpx.Response(200, json={"choices": [{"message": {"content": None}}]}), [])
    out = t.llm.chat(model="m", messages=MESSAGES)
    assert out.content == "" and out.model == "m" and out.credits_charged == 0


@pytest.mark.parametrize("change, field", [
    ({"model": ""}, "model"), ({"messages": []}, "messages"), ({"messages": "Bonjour"}, "messages"),
    ({"messages": [{"role": "tool", "content": "x"}]}, "messages[0].role"),
    ({"messages": [{"role": "user", "content": 3}]}, "messages[0].content"),
    ({"max_tokens": 0}, "max_tokens"), ({"max_tokens": 4097}, "max_tokens"), ({"max_tokens": True}, "max_tokens"),
    ({"temperature": 2.5}, "temperature"), ({"response_format": "xml"}, "response_format"),
])
def test_a_wrong_request_is_refused_before_any_call(change, field):
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={}), seen)
    request = {"model": "m", "messages": MESSAGES, **change}
    for call in (t.llm.chat, t.llm.stream):
        with pytest.raises(AIError) as refused:
            call(**request)
        assert refused.value.code == "invalid_request" and refused.value.status == 0
        assert refused.value.errors[0]["field"] == field
    assert seen == []


def test_stream_yields_the_pieces_then_the_count():
    seen: List[httpx.Request] = []
    body = _sse({"id": "c1", "model": "m", "choices": [{"index": 0, "delta": {"content": "Bon"}, "finish_reason": None}]},
                {"id": "c1", "model": "m", "choices": [{"index": 0, "delta": {"content": "jour"}, "finish_reason": "stop"}]},
                {"id": "c1", "model": "m", "choices": [], "credits_charged": 4,
                 "usage": {"prompt_tokens": 300, "completion_tokens": 700, "total_tokens": 1000}}, b"[DONE]")
    t = _client(lambda _r: httpx.Response(200, content=body, headers={"content-type": "text/event-stream"}), seen)
    chunks = list(t.llm.stream(model="m", messages=MESSAGES, max_tokens=10))
    assert chunks == [ChatChunk("Bon"), ChatChunk("jour", "stop"),
                      ChatChunk(usage=Usage(300, 700, 1000), credits_charged=4)]
    (request,) = seen
    assert request.url.path == "/v1/llm/chat/completions"
    assert json.loads(request.content) == {"model": "m", "messages": MESSAGES, "max_tokens": 10, "stream": True}
    assert request.headers["authorization"] == "Bearer pk_demo12345678"


def test_stream_raises_the_refusal_and_the_error_sent_mid_stream():
    t = _client(lambda _r: httpx.Response(402, json={"code": "insufficient_credits", "message": "Not enough AI credits"}), [])
    with pytest.raises(AIError) as refused:
        list(t.llm.stream(model="m", messages=MESSAGES))
    assert (refused.value.code, refused.value.status) == ("insufficient_credits", 402)
    body = _sse({"choices": [{"delta": {"content": "Bo"}}]}, {"error": {"code": "unavailable", "message": "AI temporarily unavailable"}})
    t = _client(lambda _r: httpx.Response(200, content=body), [])
    stream = t.llm.stream(model="m", messages=MESSAGES)
    assert next(stream).content == "Bo"
    with pytest.raises(AIError) as broken:
        next(stream)
    assert broken.value.code == "unavailable" and broken.value.retryable


def test_models_and_balance():
    seen: List[httpx.Request] = []
    answers = {"/v1/llm/models": {"models": [{"id": "claude-haiku-4-5"}, {"id": "auto-cheap"}]},
               "/v1/llm/balance": {"balance": -3.5, "unit": "ai_tokens"}}
    t = _client(lambda r: httpx.Response(200, json=answers[r.url.path]), seen)
    assert t.llm.models() == ["claude-haiku-4-5", "auto-cheap"]
    assert t.llm.balance() == Balance(-3.5, "ai_tokens")
    assert [(r.method, r.url.path) for r in seen] == [("GET", "/v1/llm/models"), ("GET", "/v1/llm/balance")]
    assert not any(hasattr(Balance, name) for name in ("eur", "price", "amount"))


def test_errors_keep_the_code_and_never_the_secret():
    t = _client(lambda _r: httpx.Response(422, json={"code": "unknown_model", "message": "Unknown model"}), [])
    with pytest.raises(AIError) as refused:
        t.llm.chat(model="gpt", messages=MESSAGES)
    assert (refused.value.code, refused.value.status, refused.value.retryable) == ("unknown_model", 422, False)
    t = _client(lambda _r: httpx.Response(503, text="<html>"), [])
    with pytest.raises(AIError) as down:
        t.llm.balance()
    assert down.value.code == "unavailable" and down.value.retryable

    def broken(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")
    t = _client(broken, [])
    with pytest.raises(AIError) as unreachable:
        t.llm.models()
    assert unreachable.value.code == "unavailable"
    with pytest.raises(AIError) as bad:
        Llm("tps_live_wrong").models()
    assert bad.value.code == "invalid_secret" and "tps_live_wrong" not in str(bad.value)
    assert Llm(SECRET).test_mode is True and Llm("tps_live_pk_x.whsec_y").test_mode is False


class _Mine:
    def __init__(self) -> None:
        self.requests: List[Any] = []

    def chat(self, request: Any) -> ChatResult:
        self.requests.append(("chat", request))
        return ChatResult(content="de mon fournisseur", model=request["model"])

    def stream(self, request: Any) -> Iterator[ChatChunk]:
        self.requests.append(("stream", request))
        yield ChatChunk("de mon ")
        yield ChatChunk("fournisseur", "stop")


def test_your_own_provider_answers_and_technas_is_not_called():
    seen: List[httpx.Request] = []
    mine = _Mine()
    t = _client(lambda _r: httpx.Response(500), seen, llm=mine)
    assert t.llm.chat(model="mon-modele", messages=MESSAGES, response_format="text").content == "de mon fournisseur"
    assert "".join(c.content for c in t.llm.stream(model="mon-modele", messages=MESSAGES)) == "de mon fournisseur"
    assert mine.requests == [("chat", {"model": "mon-modele", "messages": MESSAGES, "response_format": {"type": "text"}}),
                             ("stream", {"model": "mon-modele", "messages": MESSAGES})]
    assert seen == []
    # The same checks apply in front of your provider.
    with pytest.raises(AIError):
        t.llm.chat(model="mon-modele", messages=[])
    assert len(mine.requests) == 2
    with pytest.raises(AIError) as refused:
        Llm(SECRET, provider=object())  # type: ignore[arg-type]
    assert refused.value.code == "invalid_request"


def test_llm_alone_loads_no_other_product():
    code = ("import sys\nfrom technas import Technas\nt = Technas('tps_test_pk_x.whsec_y')\nt.llm\n"
            "loaded = [m for m in ('technas_pay', 'technas_accounts', 'technas.whatsapp', 'technas.speech', 'websockets') if m in sys.modules]\n"
            "print('ok' if not loaded else loaded)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr
