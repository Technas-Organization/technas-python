"""``t.llm``: the AI of Technas with your Technas secret, paid in prepaid AI credits.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    answer = t.llm.chat(messages=[{"role": "user", "content": "Bonjour"}])          # Model.FAST
    print(answer.content, answer.credits_charged)
    for chunk in t.llm.stream(model=Model.BALANCED, messages=[{"role": "user", "content": "Bonjour"}]):
        print(chunk.content, end="")

``Model.FAST``, ``Model.BALANCED`` and ``Model.EXPERT`` say what you need: the model behind one can change, your
code does not. ``Model.CLAUDE_SONNET_4_6`` names one exact model: it answers, or ``AIError`` ``model_unavailable``
(503, nothing charged), never another one in its place. The price in credits belongs to the name: ``t.llm.catalog()``.

Server side only: the secret never goes to a browser or a mobile app. Too few credits: ``AIError``
``insufficient_credits`` (402), nothing is called nor charged. A request is checked here before any
call (``invalid_request``, status 0): a wrong request costs neither network nor credits.

This module needs neither ``technas-pay`` nor ``technas-accounts``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Iterator, List, Literal, Mapping, Optional, Sequence, TypedDict, Union

import httpx

from ._ai import DEFAULT_BASE_URL, AIError, CallLabel, Transport, current_label, number, refuse
from .names import ErrorCode, FinishReason, Model, ResponseFormat, Role

__all__ = ["Llm", "AIError", "ErrorCode", "FinishReason", "Model", "ResponseFormat", "Role", "ModelPrice", "Message", "ChatRequest", "ChatResult", "ChatChunk",
           "Usage", "Balance"]

_ROLES = ("system", "user", "assistant")
_RESPONSE_FORMATS = ("text", "json_object")
MAX_MESSAGES = 100
MAX_TOKENS = 4096


class Message(TypedDict):
    role: Union[Role, Literal["system", "user", "assistant"]]
    content: str


class _ChatRequestBase(TypedDict):
    messages: List[Message]


class ChatRequest(_ChatRequestBase, total=False):
    """The checked request, as sent to the Technas API. No ``model``: Technas uses its default."""

    model: str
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
class ModelPrice:
    """A model your key may use and what it costs, in AI credits per 1,000 tokens. Credits are not money."""

    id: str
    credits_per_1k_input: float = 0.0
    credits_per_1k_output: float = 0.0
    #: True for the model Technas uses when you leave ``model`` out.
    default: bool = False


@dataclass(frozen=True)
class Balance:
    """Your app's AI credits for this mode. ``balance`` can be negative."""

    balance: float
    unit: str = "ai_tokens"


def chat_request(model: Any, messages: Any, max_tokens: Any = None, temperature: Any = None,
                 response_format: Any = None) -> ChatRequest:
    """The checked request. Everything is verified here, before any call."""
    model = model_name(model)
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
    request: ChatRequest = {"messages": sent}
    if model is not None:
        request["model"] = model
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


def model_name(model: Any, field_name: str = "model") -> Optional[str]:
    """The checked name of a model, as sent: a ``Model``, its text, or ``None`` (Technas chooses)."""
    if isinstance(model, Enum):
        model = model.value
    if model is not None and (not isinstance(model, str) or not model.strip()):
        raise refuse(field_name, "is a Model (Model.FAST, Model.CLAUDE_SONNET_4_6…) or an id from llm.models()")
    return model


class _Gateway:
    """The Technas gateway (``/v1/llm``), paid in AI credits."""

    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    def chat(self, request: ChatRequest, call_label: Optional[CallLabel] = None) -> ChatResult:
        data = self._transport.json("POST", "/v1/llm/chat/completions", json=dict(request), call_label=call_label)
        choices = data.get("choices") if isinstance(data.get("choices"), list) else []
        choice = choices[0] if choices and isinstance(choices[0], Mapping) else {}
        message = choice.get("message") if isinstance(choice.get("message"), Mapping) else {}
        content = message.get("content")
        return ChatResult(content=content if isinstance(content, str) else "",
                          model=str(data.get("model") or request.get("model") or ""), id=data.get("id"),
                          finish_reason=choice.get("finish_reason"), usage=Usage.parse(data.get("usage")),
                          credits_charged=int(number(data.get("credits_charged"))), raw=data)

    def stream(self, request: ChatRequest, call_label: Optional[CallLabel] = None) -> Iterator[ChatChunk]:
        for event in self._transport.events("/v1/llm/chat/completions", {**request, "stream": True}, call_label):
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
                 http_client: Optional[httpx.Client] = None, model: Union[Model, str, None] = None) -> None:
        """``model``: the model of every ``chat`` and ``stream`` that names none. Left out: ``Model.FAST``."""
        self._model = model_name(model)
        self._transport = Transport(secret, base_url, timeout, http_client)
        self._gateway = _Gateway(self._transport)

    def __repr__(self) -> str:
        return f"Llm(base_url={self._transport.base_url!r})"

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret: the test-mode AI credits are used."""
        self._transport.key()
        return self._transport.mode == "test"

    def models(self) -> List[str]:
        """The model ids your key may use. They are the values of ``Model``: prefer the constants."""
        return [m.id for m in self.catalog()]

    def catalog(self) -> List[ModelPrice]:
        """The models your key may use, with the price of each in AI credits per 1,000 tokens."""
        data = self._transport.json("GET", "/v1/llm/models")
        default = data.get("default")
        return [ModelPrice(id=str(m["id"]), credits_per_1k_input=number(m.get("credits_per_1k_input")),
                           credits_per_1k_output=number(m.get("credits_per_1k_output")), default=m["id"] == default)
                for m in data.get("models") or [] if isinstance(m, Mapping) and "id" in m]

    def balance(self) -> Balance:
        """Your app's AI credits (shared by ``llm``, ``speech`` and the AI of WhatsApp flows)."""
        data = self._transport.json("GET", "/v1/llm/balance")
        return Balance(balance=number(data.get("balance")), unit=str(data.get("unit") or "ai_tokens"))

    def chat(self, *, messages: Sequence[Union[Message, Mapping[str, Any]]], model: Union[Model, str, None] = None,
             max_tokens: Optional[int] = None, temperature: Optional[float] = None,
             response_format: Union[str, Mapping[str, str], None] = None, label: Optional[str] = None) -> ChatResult:
        """One answer from the model. ``model``: a ``Model``; left out, the one of ``Bot(…, model=…)`` or
        ``Technas(model=…)``, else ``Model.FAST``.

        ``label``: what this call is for (``"answer correction"``), shown on the movement of your AI credits in the
        Console; without it, the Console says "AI by the API". ``technas.labelled(…)`` labels a whole block."""
        return self._gateway.chat(chat_request(self._model if model is None else model, messages, max_tokens, temperature, response_format),
                                  current_label(label))

    def stream(self, *, messages: Sequence[Union[Message, Mapping[str, Any]]], model: Union[Model, str, None] = None,
               max_tokens: Optional[int] = None, temperature: Optional[float] = None,
               response_format: Union[str, Mapping[str, str], None] = None,
               label: Optional[str] = None) -> Iterator[ChatChunk]:
        """The answer piece by piece. Credits are charged at the end; the last chunk says how many.

        Checked now, called when you start iterating. ``label``: as for ``chat``.
        """
        return self._gateway.stream(chat_request(self._model if model is None else model, messages, max_tokens, temperature, response_format),
                                    current_label(label))

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "Llm":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
