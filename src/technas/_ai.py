"""What ``technas.llm`` and ``technas.speech`` share: the secret, the HTTP calls, the error. Private."""

from __future__ import annotations

import contextlib
import contextvars
import dataclasses
import json
import os
import re
from typing import Any, Dict, Iterator, List, Mapping, Optional
from urllib.parse import quote


import httpx

from ._version import __version__
from .login import resolve_secret as _resolve_secret
from . import limits as _limits
from .limits import LimitReached

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
_RETRYABLE = {"rate_limited", "unavailable"}
USER_AGENT = f"technas-python/{__version__}"


class AIError(Exception):
    """An error returned by Technas, or caught before any call (``status`` is then 0).

    ``code`` is stable: test it, not the message (``insufficient_credits``, ``invalid_request``,
    ``unknown_model``, ``unknown_voice``, ``audio_too_large``, ``audio_too_long``, ``rate_limited``,
    ``too_many_sessions``, ``unavailable``…). ``invalid_request`` carries ``errors``.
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
        return f"AIError(code={self.code!r}, status={self.status})"


class AILimitReached(AIError, LimitReached):
    """A limit reached (``technas.limits``): ``limit``, ``value``, ``period``, ``retry_after``."""


#: Characters kept of each part of a ``CallLabel`` (the Console shows 80 at most).
LABEL_MAX = 80


@dataclasses.dataclass(frozen=True)
class CallLabel:
    """What a paid call (AI, speech, images) was for: the Console shows it on each movement of your AI credits.

    ``label``: what it did (``"oral review"``, ``"answer correction"``); ``source``: the bot or the function that
    called; ``person``: who it was for, a name or a number (Technas masks any number before writing it down);
    ``exchange``: one value for the calls of the same exchange, so the Console groups their debits. All optional;
    nothing of it reaches the model. In a bot, Technas fills ``source``, ``person`` and ``exchange`` by itself."""

    label: Optional[str] = None
    source: Optional[str] = None
    person: Optional[str] = None
    exchange: Optional[str] = None

    def over(self, base: Optional["CallLabel"]) -> "CallLabel":
        """This label, its missing parts taken from ``base``."""
        if base is None:
            return self
        return CallLabel(**{f.name: getattr(self, f.name) or getattr(base, f.name) for f in dataclasses.fields(self)})

    def headers(self) -> Dict[str, str]:
        found: Dict[str, str] = {}
        for f in dataclasses.fields(self):
            value = getattr(self, f.name)
            if value is None:
                continue
            text = " ".join(str(value).split())[:LABEL_MAX]
            if text:
                found[f"X-Technas-{f.name.capitalize()}"] = quote(text, safe="")
        return found


_CALL_LABEL: "contextvars.ContextVar[Optional[CallLabel]]" = contextvars.ContextVar("technas_call_label", default=None)


@contextlib.contextmanager
def labelled(label: Optional[str] = None, *, source: Optional[str] = None, person: Optional[str] = None,
             exchange: Optional[str] = None) -> Iterator[CallLabel]:
    """Every paid call made inside the block says what it was for (``CallLabel``)::

        with technas.labelled("oral review", person=student.name):
            text = t.speech.transcribe(audio).text
            review = t.llm.chat(messages=[...])

    Blocks nest: the inner one completes the outer one."""
    current = CallLabel(label, source, person, exchange).over(_CALL_LABEL.get())
    token = _CALL_LABEL.set(current)
    try:
        yield current
    finally:
        _CALL_LABEL.reset(token)


def current_label(label: Optional[str] = None) -> CallLabel:
    """The label in force now, ``label`` over it: captured when a stream is created, sent when it starts."""
    return CallLabel(label).over(_CALL_LABEL.get())


def refuse(field: str, message: str) -> AIError:
    return AIError("invalid_request", f"{field}: {message}", 0, [{"field": field, "message": message}])


def number(value: Any) -> float:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


class Transport:
    """The calls to Technas with the key of the secret. One per product, the HTTP client may be shared."""

    def __init__(self, secret: Optional[str], base_url: str, timeout: float, http_client: Optional[httpx.Client]) -> None:
        # The secret is read at the first call: importing without environment variables breaks nothing.
        self.__raw = secret
        self.__api_key: Optional[str] = None
        self.mode: Optional[str] = None
        self.base_url = base_url.rstrip("/")
        self.http = http_client or httpx.Client(timeout=timeout)
        self._owns_http = http_client is None

    def key(self) -> str:
        if self.__api_key is None:
            raw = self.__raw
            if raw is None:
                raw = _resolve_secret()
            match = _SECRET_RE.match(raw or "")
            if not match:
                # Never quote the value received: it would end up in logs.
                raise AIError("invalid_secret", f"Technas secret missing or malformed. Run `technas login <code>` (the line is in the Console), or check the {SECRET_ENVS[0]} variable.")
            self.mode, self.__api_key = match.group(1), match.group(2)
        return self.__api_key

    def headers(self, call_label: Optional[CallLabel] = None) -> Dict[str, str]:
        found = {"Authorization": f"Bearer {self.key()}", "User-Agent": USER_AGENT}
        found.update((call_label or current_label()).headers())
        return found

    @staticmethod
    def error(response: httpx.Response) -> AIError:
        try:
            data = response.json()
        except ValueError:
            data = None
        status = response.status_code
        if _limits.is_limit(status, data):
            code = str(data.get("code") or "rate_limited") if isinstance(data, dict) else "rate_limited"
            message = str(data.get("message", "")) if isinstance(data, dict) else f"HTTP {status}"
            return _limits.fill(AILimitReached(code, message, status), data, response.headers.get("retry-after"))
        if isinstance(data, dict) and "code" in data:
            errors = data.get("errors") if isinstance(data.get("errors"), list) else None
            return AIError(str(data["code"]), str(data.get("message", "")), status, errors)
        return AIError("unavailable" if status >= 500 else "request_refused", f"HTTP {status}", status)

    def request(self, method: str, path: str, *, call_label: Optional[CallLabel] = None, **options: Any) -> httpx.Response:
        """The response of a successful call; an ``AIError`` otherwise."""
        headers = self.headers(call_label)
        try:
            response = self.http.request(method, self.base_url + path, headers=headers, **options)
        except httpx.HTTPError as exc:
            raise AIError("unavailable", "Technas could not be reached") from exc
        if response.status_code >= 400:
            raise self.error(response)
        return response

    def json(self, method: str, path: str, *, call_label: Optional[CallLabel] = None, **options: Any) -> Dict[str, Any]:
        response = self.request(method, path, call_label=call_label, **options)
        try:
            data = response.json()
        except ValueError:
            data = None
        return data if isinstance(data, dict) else {}

    def events(self, path: str, body: Mapping[str, Any], call_label: Optional[CallLabel] = None) -> Iterator[Dict[str, Any]]:
        """The JSON events of a server-sent stream, until ``[DONE]``."""
        headers = self.headers(call_label)
        try:
            with self.http.stream("POST", self.base_url + path, json=dict(body), headers=headers) as response:
                if response.status_code >= 400:
                    response.read()
                    raise self.error(response)
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if raw == "[DONE]":
                        return
                    try:
                        event = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(event, dict):
                        yield event
        except httpx.HTTPError as exc:
            raise AIError("unavailable", "Technas could not be reached") from exc

    def close(self) -> None:
        if self._owns_http:
            self.http.close()
