"""``t.llm``: exact routes, the key, the bodies, the stream, and the errors."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any, Callable, List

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


def test_llm_alone_loads_no_other_product():
    code = ("import sys\nfrom technas import Technas\nt = Technas('tps_test_pk_x.whsec_y')\nt.llm\n"
            "loaded = [m for m in ('technas_pay', 'technas_accounts', 'technas.whatsapp', 'technas.speech', 'websockets') if m in sys.modules]\n"
            "print('ok' if not loaded else loaded)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr


def test_no_provider_of_your_own_in_the_public_package():
    """Everything goes through Technas: the public package takes no other provider (12/12/2026)."""
    import technas.llm as llm_module
    import technas.speech as speech_module

    for refused in ({"llm": object()}, {"speech": object()}):
        with pytest.raises(TypeError):
            Technas(SECRET, **refused)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        Llm(SECRET, provider=object())  # type: ignore[call-arg]
    with pytest.raises(TypeError):
        speech_module.Speech(SECRET, provider=object())  # type: ignore[call-arg]
    for module in (llm_module, speech_module):
        assert not [name for name in dir(module) if "provider" in name.lower()]


# ── The names of Technas: Model ───────────────────────────────────────────────────────────────

def _answer(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"id": "c", "model": "technas-fast", "choices": [], "credits_charged": 1})


def test_the_model_constants_are_the_names_of_technas():
    from technas import Model
    from technas.llm import Model as SameModel
    assert Model is SameModel
    assert {m.name: m.value for m in Model} == {
        "FAST": "technas-fast", "BALANCED": "technas-balanced", "EXPERT": "technas-expert",
        "CLAUDE_HAIKU_4_5": "technas/claude-haiku-4-5", "CLAUDE_SONNET_4_6": "technas/claude-sonnet-4-6",
        "CLAUDE_OPUS_4_7": "technas/claude-opus-4-7", "CLAUDE_HAIKU_5_5": "technas/claude-haiku-5-5",
        "CLAUDE_SONNET_5_6": "technas/claude-sonnet-5-6"}
    assert str(Model.FAST) == "technas-fast" and Model.FAST == "technas-fast" and f"{Model.EXPERT}" == "technas-expert"
    assert json.dumps({"model": Model.BALANCED}) == '{"model": "technas-balanced"}'


def test_a_model_constant_is_sent_as_its_name_and_no_model_sends_none():
    seen: List[httpx.Request] = []
    from technas import Model
    t = _client(_answer, seen)
    t.llm.chat(model=Model.BALANCED, messages=MESSAGES)
    out = t.llm.chat(messages=MESSAGES)
    list(t.llm.stream(messages=MESSAGES))
    list(t.llm.stream(model=Model.EXPERT, messages=MESSAGES))
    bodies = [json.loads(r.content) for r in seen]
    assert bodies[0] == {"model": "technas-balanced", "messages": MESSAGES}
    assert bodies[1] == {"messages": MESSAGES} and out.model == "technas-fast"   # the default is Technas' choice
    assert bodies[2] == {"messages": MESSAGES, "stream": True}
    assert bodies[3] == {"model": "technas-expert", "messages": MESSAGES, "stream": True}


@pytest.mark.parametrize("model", ["", "  ", 3, ["technas-fast"]])
def test_a_wrong_model_is_refused_before_any_call(model):
    seen: List[httpx.Request] = []
    t = _client(_answer, seen)
    with pytest.raises(AIError) as refused:
        t.llm.chat(model=model, messages=MESSAGES)
    assert refused.value.code == "invalid_request" and "Model.FAST" in str(refused.value) and seen == []


def test_the_catalog_gives_the_price_of_each_name_in_credits():
    from technas.llm import ModelPrice
    t = _client(lambda _r: httpx.Response(200, json={"default": "technas-fast", "models": [
        {"id": "technas-fast", "credits_per_1k_input": 2, "credits_per_1k_output": 10},
        {"id": "technas-expert", "credits_per_1k_input": 10.0, "credits_per_1k_output": 50.0}, {"id": "old"}]}), [])
    assert t.llm.catalog() == [ModelPrice("technas-fast", 2.0, 10.0, True), ModelPrice("technas-expert", 10.0, 50.0, False),
                               ModelPrice("old", 0.0, 0.0, False)]
    assert t.llm.models() == ["technas-fast", "technas-expert", "old"]


def test_a_client_has_a_default_model_and_a_call_wins_over_it():
    from technas import Model, Technas
    from technas.llm import Llm
    seen: List[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _answer(request)

    http = httpx.Client(transport=httpx.MockTransport(answer))
    t = Technas("tps_test_pk_x.whsec_y", http_client=http, model=Model.CLAUDE_SONNET_4_6)
    t.llm.chat(messages=MESSAGES)
    list(t.llm.stream(messages=MESSAGES))
    t.llm.chat(model=Model.FAST, messages=MESSAGES)
    assert [json.loads(r.content)["model"] for r in seen] == ["technas/claude-sonnet-4-6"] * 2 + ["technas-fast"]
    with pytest.raises(AIError):
        Llm("tps_test_pk_x.whsec_y", model="")


def test_an_exact_model_that_does_not_answer_is_said_never_replaced():
    from technas import Model
    refusal = {"code": "model_unavailable", "message": "technas/claude-sonnet-4-6 is not answering right now"}
    t = _client(lambda _r: httpx.Response(503, json=refusal), [])
    for call in (lambda: t.llm.chat(model=Model.CLAUDE_SONNET_4_6, messages=MESSAGES),
                 lambda: list(t.llm.stream(model=Model.CLAUDE_SONNET_4_6, messages=MESSAGES))):
        with pytest.raises(AIError) as refused:
            call()
        assert refused.value.code == "model_unavailable" and refused.value.status == 503
