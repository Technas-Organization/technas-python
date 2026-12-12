"""``t.llm``: the AI of Technas with your Technas secret, paid in prepaid AI credits.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    model = t.llm.models()[0]
    answer = t.llm.chat(model=model, messages=[{"role": "user", "content": "Bonjour"}])
    print(answer.content, answer.credits_charged)
    for chunk in t.llm.stream(model=model, messages=[{"role": "user", "content": "Bonjour"}]):
        print(chunk.content, end="")

Server side only: the secret never goes to a browser or a mobile app. Too few credits: ``AIError``
``insufficient_credits`` (402), nothing is called nor charged. A request is checked here before any
call (``invalid_request``, status 0): a wrong request costs neither network nor credits.

The Technas gateway is the default and needs no setting. To answer with your own provider instead,
give ``Technas(llm=provider)`` an object with ``chat(request)`` and ``stream(request)`` (see
``LlmProvider``): requests are checked the same way, then handed to it.

This module needs neither ``technas-pay`` nor ``technas-accounts``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Iterator, List, Literal, Mapping, Optional, Protocol, Sequence, TypedDict, Union, runtime_checkable

import httpx

from ._ai import DEFAULT_BASE_URL, AIError, Transport, number, refuse

__all__ = ["Llm", "AIError", "LlmProvider", "TechnasLlm", "Message", "ChatRequest", "ChatResult", "ChatChunk",
           "Usage", "Balance"]

_ROLES = ("system", "user", "assistant")
_RESPONSE_FORMATS = ("text", "json_object")
MAX_MESSAGES = 100
MAX_TOKENS = 4096


class Message(TypedDict):
    role: Literal["system", "user", "assistant"]
    content: str


class _ChatRequestBase(TypedDict):
    model: str
    messages: List[Message]


class ChatRequest(_ChatRequestBase, total=False):
    """What a provider receives, already checked. Keys are the ones of the Technas API."""

    max_tokens: int
    temperature: float
    response_format: Dict[str, str]


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    @staticmethod
    def parse(raw: Any) -> "Usage":
        raw = raw if isinstance(raw, Mapping) else {}
        return Usage(int(number(raw.get("prompt_tokens"))), int(number(raw.get("completion_tokens"))),
                     int(number(raw.get("total_tokens"))))


@dataclass(frozen=True)
class ChatResult:
    content: str
    model: str
    id: Optional[str] = None
    finish_reason: Optional[str] = None
    usage: Usage = field(default_factory=Usage)
    #: AI credits charged for this answer. Credits are not money: there is no price here.
    credits_charged: int = 0
    raw: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class ChatChunk:
    """A piece of a streamed answer. The LAST chunk has ``usage`` and ``credits_charged`` and no content."""

    content: str = ""
    finish_reason: Optional[str] = None
    usage: Optional[Usage] = None
    credits_charged: Optional[int] = None


@dataclass(frozen=True)
class Balance:
    """Your app's AI credits for this mode. ``balance`` can be negative."""

    balance: float
    unit: str = "ai_tokens"


@runtime_checkable
class LlmProvider(Protocol):
    """The adapter: what answers ``t.llm.chat`` and ``t.llm.stream``. The default is ``TechnasLlm``."""

    def chat(self, request: ChatRequest) -> ChatResult: ...

    def stream(self, request: ChatRequest) -> Iterator[ChatChunk]: ...


def chat_request(model: Any, messages: Any, max_tokens: Any = None, temperature: Any = None,
                 response_format: Any = None) -> ChatRequest:
    """The checked request. Everything is verified here, before any call."""
    if not isinstance(model, str) or not model.strip():
        raise refuse("model", "is a model id from llm.models()")
    if isinstance(messages, (str, bytes, Mapping)) or not isinstance(messages, Sequence) \
            or not 1 <= len(messages) <= MAX_MESSAGES:
        raise refuse("messages", f"is a list of 1 to {MAX_MESSAGES} messages")
    sent: List[Message] = []
    for i, message in enumerate(messages):
        if not isinstance(message, Mapping):
            raise refuse(f"messages[{i}]", "is an object: {role, content}")
        if message.get("role") not in _ROLES:
            raise refuse(f"messages[{i}].role", "is system, user or assistant")
        if not isinstance(message.get("content"), str):
            raise refuse(f"messages[{i}].content", "is a string")
        sent.append({"role": message["role"], "content": message["content"]})
    request: ChatRequest = {"model": model, "messages": sent}
    if max_tokens is not None:
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or not 1 <= max_tokens <= MAX_TOKENS:
            raise refuse("max_tokens", f"is an integer from 1 to {MAX_TOKENS}")
        request["max_tokens"] = max_tokens
    if temperature is not None:
        if isinstance(temperature, bool) or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 2:
            raise refuse("temperature", "is a number from 0 to 2")
        request["temperature"] = temperature
    if response_format is not None:
        kind = response_format if isinstance(response_format, str) else \
            response_format.get("type") if isinstance(response_format, Mapping) else None
        if kind not in _RESPONSE_FORMATS:
            raise refuse("response_format", 'is "text" or "json_object"')
        request["response_format"] = {"type": kind}
    return request


class TechnasLlm:
    """The default provider: the Technas gateway (``/v1/llm``), paid in AI credits."""

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def chat(self, request: ChatRequest) -> ChatResult:
        data = self._transport.json("POST", "/v1/llm/chat/completions", json=dict(request))
        choices = data.get("choices") if isinstance(data.get("choices"), list) else []
        choice = choices[0] if choices and isinstance(choices[0], Mapping) else {}
        message = choice.get("message") if isinstance(choice.get("message"), Mapping) else {}
        content = message.get("content")
        return ChatResult(content=content if isinstance(content, str) else "",
                          model=str(data.get("model") or request["model"]), id=data.get("id"),
                          finish_reason=choice.get("finish_reason"), usage=Usage.parse(data.get("usage")),
                          credits_charged=int(number(data.get("credits_charged"))), raw=data)

    def stream(self, request: ChatRequest) -> Iterator[ChatChunk]:
        for event in self._transport.events("/v1/llm/chat/completions", {**request, "stream": True}):
            error = event.get("error")
            if isinstance(error, Mapping):
                raise AIError(str(error.get("code") or "unavailable"), str(error.get("message") or ""), 503)
            if "credits_charged" in event:
                yield ChatChunk(usage=Usage.parse(event.get("usage")),
                                credits_charged=int(number(event.get("credits_charged"))))
                continue
            for choice in event.get("choices") or []:
                if not isinstance(choice, Mapping):
                    continue
                delta = choice.get("delta") if isinstance(choice.get("delta"), Mapping) else {}
                content = delta.get("content")
                yield ChatChunk(content=content if isinstance(content, str) else "",
                                finish_reason=choice.get("finish_reason"))


class Llm:
    """``models``, ``balance``, ``chat`` and ``stream``. Created by ``Technas().llm``, or on its own."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 120.0,
                 http_client: Optional[httpx.Client] = None, provider: Optional[LlmProvider] = None) -> None:
        self._transport = Transport(secret, base_url, timeout, http_client)
        if provider is not None and not (callable(getattr(provider, "chat", None)) and callable(getattr(provider, "stream", None))):
            raise refuse("provider", "is an object with chat(request) and stream(request)")
        self._provider: LlmProvider = provider or TechnasLlm(self._transport)
        self._custom = provider is not None

    def __repr__(self) -> str:
        return f"Llm(base_url={self._transport.base_url!r})"

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret: the test-mode AI credits are used."""
        self._transport.key()
        return self._transport.mode == "test"

    def models(self) -> List[str]:
        """The model ids your key may use on the Technas gateway. Pass one to ``chat``."""
        data = self._transport.json("GET", "/v1/llm/models")
        return [str(m["id"]) for m in data.get("models") or [] if isinstance(m, Mapping) and "id" in m]

    def balance(self) -> Balance:
        """Your app's AI credits (shared by ``llm``, ``speech`` and the AI of WhatsApp flows)."""
        data = self._transport.json("GET", "/v1/llm/balance")
        return Balance(balance=number(data.get("balance")), unit=str(data.get("unit") or "ai_tokens"))

    def chat(self, *, model: str, messages: Sequence[Union[Message, Mapping[str, Any]]], max_tokens: Optional[int] = None,
             temperature: Optional[float] = None, response_format: Union[str, Mapping[str, str], None] = None) -> ChatResult:
        """One answer from the model."""
        return self._provider.chat(chat_request(model, messages, max_tokens, temperature, response_format))

    def stream(self, *, model: str, messages: Sequence[Union[Message, Mapping[str, Any]]], max_tokens: Optional[int] = None,
               temperature: Optional[float] = None,
               response_format: Union[str, Mapping[str, str], None] = None) -> Iterator[ChatChunk]:
        """The answer piece by piece. Credits are charged at the end; the last chunk says how many.

        Checked now, called when you start iterating.
        """
        return self._provider.stream(chat_request(model, messages, max_tokens, temperature, response_format))

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "Llm":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
