"""``t.phone``: the real phone numbers your bot answers, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    for number in t.phone.numbers.list().numbers:
        print(number.number, number.mode)           # +33189310788 shared

A person dials the number, the bot picks up: the call reaches the same ``@bot.on_call_start``,
``@bot.on_call_speech``, ``@bot.on_call_keys`` and ``@bot.on_call_end`` as a WhatsApp call, and
``call.channel is Channel.PHONE`` says where it came from. Nothing is declared in the bot.

Technas gives a number to an account for now: there is no call here to ask for one. An account
without a number reads an empty list.

This module needs neither ``technas-pay`` nor ``technas-accounts``: ``t.phone`` alone loads no
other product.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, Generic, List, Mapping, Optional, TypeVar, Union

import httpx

from ._version import __version__
from .login import resolve_secret as _resolve_secret
from . import limits as _limits
from .limits import LimitReached

__all__ = ["Phone", "PhoneError", "PhoneLimitReached", "Number", "Numbers", "NumberMode"]

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
_RETRYABLE = {"rate_limited", "unavailable"}
_USER_AGENT = f"technas-python/{__version__}"

T = TypeVar("T")


class _Constant(str, Enum):
    """A value written once, here. It IS its text."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class NumberMode(_Constant):
    """Whose number it is: ``number.mode is NumberMode.SHARED``."""

    #: A number Technas lends to your account: it stays with Technas.
    SHARED = "shared"
    #: Your own number, brought to Technas.
    OWN = "own"


def _mode(value: Any) -> Union[NumberMode, str]:
    """The constant that has this text, or the text itself when this version does not know it yet."""
    try:
        return NumberMode(value)
    except ValueError:
        return str(value)


# ── What the API returns. Unknown fields are ignored: a newer server never breaks you. ───────

@dataclass(frozen=True)
class Number:
    #: The number people dial, international, with its ``+``: ``"+33189310788"``.
    number: str
    #: ``NumberMode.SHARED`` (lent by Technas) or ``NumberMode.OWN`` (yours).
    mode: Union[NumberMode, str] = NumberMode.SHARED

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Number":
        return Number(number=str(raw["number"]), mode=_mode(raw.get("mode") or NumberMode.SHARED.value))


@dataclass(frozen=True)
class Numbers:
    numbers: List[Number] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Numbers":
        return Numbers(numbers=[Number.parse(x) for x in raw.get("numbers") or []])


# ── Errors ───────────────────────────────────────────────────────────────────────────────────

class PhoneError(Exception):
    """An error returned by Technas, or caught before any call (``status`` is then 0).

    ``code`` is stable: test it, not the message (``not_found``, ``invalid_secret``, ``rate_limited``,
    ``unavailable``…). ``not_found`` (404): phone numbers are not open on this Technas yet.
    ``invalid_request`` carries ``errors``.
    """

    def __init__(self, code: str, message: str, status: int = 0, errors: Optional[List[Dict[str, Any]]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.errors = errors or []

    @property
    def retryable(self) -> bool:
        return self.code in _RETRYABLE or self.status >= 500

    def __repr__(self) -> str:
        return f"PhoneError(code={self.code!r}, status={self.status})"


class PhoneLimitReached(PhoneError, LimitReached):
    """A limit reached (``technas.limits``): ``limit``, ``value``, ``period``, ``retry_after``."""


def _result(status: int, text: str, parse_json: Callable[[], Any]) -> Any:
    try:
        data = parse_json() if text else None
    except ValueError:
        data = None
    if status >= 400:
        if _limits.is_limit(status, data):
            code = str(data.get("code") or "rate_limited") if isinstance(data, dict) else "rate_limited"
            message = str(data.get("message", "")) if isinstance(data, dict) else f"HTTP {status}"
            raise _limits.fill(PhoneLimitReached(code, message, status), data)
        if isinstance(data, dict) and "code" in data:
            errors = data.get("errors") if isinstance(data.get("errors"), list) else None
            raise PhoneError(str(data["code"]), str(data.get("message", "")), status, errors)
        if status == 404:
            # A Technas that does not serve phone numbers yet answers a bare 404.
            raise PhoneError("not_found", "phone numbers are not open on this Technas yet", status)
        raise PhoneError("unavailable" if status >= 500 else "request_refused", f"HTTP {status}", status)
    return data if isinstance(data, dict) else {}


@dataclass(frozen=True)
class _Call(Generic[T]):
    method: str
    path: str
    parse: Callable[[Any], T]
    body: Optional[Dict[str, Any]] = None


# ── The resources ────────────────────────────────────────────────────────────────────────────

class _Numbers:
    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def list(self) -> Numbers:
        """The phone numbers your bot answers. Empty when Technas has given none to this account."""
        return self._send(_Call("GET", "/v1/phone/numbers", Numbers.parse))


class Phone:
    """``numbers``. Created by ``Technas().phone``, or on its own with the same options."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        # The secret is read at the first call: importing without environment variables breaks nothing.
        self.__raw = secret
        self.__api_key: Optional[str] = None
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.Client(timeout=timeout)
        self._owns_http = http_client is None
        self.numbers = _Numbers(self._send)

    def __repr__(self) -> str:
        return f"Phone(base_url={self._base_url!r})"

    def _key(self) -> str:
        if self.__api_key is None:
            raw = self.__raw
            if raw is None:
                raw = _resolve_secret()
            match = _SECRET_RE.match(raw or "")
            if not match:
                # Never quote the value received: it would end up in logs.
                raise PhoneError("invalid_secret", f"Technas secret missing or malformed. Run `technas login <code>` (the line is in the Console), or check the {SECRET_ENVS[0]} variable.")
            self.__api_key = match.group(2)
        return self.__api_key

    def _send(self, call: _Call[T]) -> T:
        headers = {"Authorization": f"Bearer {self._key()}", "User-Agent": _USER_AGENT}
        if call.body is not None:
            headers["Content-Type"] = "application/json"
        try:
            response = self._http.request(call.method, self._base_url + call.path, json=call.body, headers=headers)
        except httpx.HTTPError as exc:
            raise PhoneError("unavailable", "Technas could not be reached") from exc
        return call.parse(_result(response.status_code, response.text, response.json))

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "Phone":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
