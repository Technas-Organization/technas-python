"""``technas.web``: a small JSON API hosted by Technas, written with objects.

    from dataclasses import dataclass
    from technas.bot import Context
    from technas.web import App, Json, Origin, Request, Status

    class Path:
        PRICES = "/api/tarifs"
        PRICE = "/api/tarifs/{code}"
        BOOKINGS = "/api/rendez-vous"

    @dataclass(frozen=True)
    class Booking:               # the body this route expects: refused (422) before your code when it does not fit
        service: str
        day: str
        phone: str

    app = App("garage_api", origins=[Origin("https://example.com")])

    @app.get(Path.PRICES)
    def prices(request: Request, ctx: Context) -> Json:
        return Json([{"code": "vidange", "price": 15000}])

    @app.post(Path.BOOKINGS, body=Booking)
    def book(request: Request, ctx: Context) -> Json:
        booking = request.body                      # a Booking
        return Json({"number": request.id}, status=Status.CREATED)

    handle = app.handle      # Technas calls handle(event, ctx): keep this line

A web request comes in, JSON goes out, and nothing else: no page, no HTML, no cookie, no session, no
cache, no domain of your own. Every limit is checked when the object is built: a mistake raises here,
on your machine, with a sentence that says what to change. Try the app without network or key:
``app.test_get(Path.PRICES)`` and ``app.test_post(Path.BOOKINGS, {"service": "vidange", …})``, or
serve it on this machine with ``technas run . --web``.

A function is EITHER a bot OR a web app: a ``Bot`` and an ``App`` live in two folders, deployed under
two names. The web has its own counters: a busy API never slows a bot down.

This file travels with your code, next to ``technas/bot.py``: ``technas deploy`` copies both into the
archive, because the hosted function does not have the SDK. It therefore imports the standard
library only.
"""

from __future__ import annotations

import dataclasses
import json
import math
import re
import sys
import time
import traceback
import types
import typing
from dataclasses import dataclass, field
from datetime import date, datetime, tzinfo
from enum import Enum
from typing import Any, Callable, ClassVar, Dict, Iterable, List, Mapping, Optional, Tuple, Type, TypeVar, Union

from .bot import (MAX_HOSTS, MAX_TIMEOUT, MIN_TIMEOUT, BotError, Context, Language, Timezone, _Constant, _constant, _HOST_RE, _kind,
                  _language_text, _NAME_RE, _plain, _settle, _takes_context, _timezone_text)

__all__ = [
    "App", "Route", "Request", "Json", "Origin", "Status", "Method", "Served",
    "WebError", "Unprocessable",
    "EVENT", "HEADERS", "MAX_ROUTES", "MAX_ORIGINS", "MAX_PATH", "MAX_BODY_BYTES", "MAX_RESPONSE_BYTES",
    "TEST_REQUEST_ID", "TEST_VISITOR",
]

# ── The limits of the platform, checked here before anything is sent ─────────────────────────

#: The event a web app receives, and the only one: a function is either a bot or a web app.
EVENT = "web.request"
#: The headers of the request that reach the code, and no other: never a cookie, never an authorization.
HEADERS = ("accept-language", "content-type", "user-agent")
#: Routes of one app.
MAX_ROUTES = 20
#: Origins of one app (the sites whose pages may read the answers from a browser).
MAX_ORIGINS = 5
#: Characters of the path of a route.
MAX_PATH = 200
#: Bytes of the body of a request: a heavier one is refused (413) before the code.
MAX_BODY_BYTES = 16 * 1024
#: Bytes of one answer, as JSON.
MAX_RESPONSE_BYTES = 64 * 1024
#: The id of the request ``app.test_get`` and the like play, unless you give another one.
TEST_REQUEST_ID = "test"
#: The visitor of the request ``app.test_get`` and the like play, unless you give another one.
TEST_VISITOR = "v_test"

_SEGMENT_RE = re.compile(r"[a-z0-9._-]+")
_PARAM_RE = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_HTTPS_ORIGIN_RE = re.compile(r"https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
_LOCAL_ORIGIN_RE = re.compile(r"http://localhost:([1-9][0-9]{0,4})")
_ANY_ORIGIN = "*"

F = TypeVar("F", bound=Callable[..., Any])
T = TypeVar("T")


# ── Errors: each one says what is wrong and what to do ───────────────────────────────────────

class WebError(BotError):
    """The app is written wrong (raised where the object is built), or received something it cannot answer."""


class Unprocessable(WebError):
    """What the visitor sent does not fit the type the route expects. ``fields``: the names that do not fit.

    Raised by ``request.query_as(Type)``; the app answers 422 with the same message, your code does not
    have to catch it.
    """

    def __init__(self, message: str, fields: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.message = message
        self.fields: Tuple[str, ...] = tuple(fields)


# ── Constants instead of strings ─────────────────────────────────────────────────────────────

class Method(_Constant):
    """The method of a request: ``request.method == Method.POST``."""

    GET = "GET"
    POST = "POST"
    PUT = "PUT"
    PATCH = "PATCH"
    DELETE = "DELETE"


class Status(int, Enum):
    """The status of an answer: ``Json(value, status=Status.CREATED)``. It IS its number: ``Status.OK == 200``.

    ``Json.error(Status.NOT_FOUND, "…")`` names the error after the constant, in lowercase: ``"not_found"``.
    """

    OK = 200
    CREATED = 201
    ACCEPTED = 202
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    CONFLICT = 409
    GONE = 410
    UNPROCESSABLE = 422
    TOO_MANY_REQUESTS = 429
    SERVER_ERROR = 500
    UNAVAILABLE = 503

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)

    def __repr__(self) -> str:
        return f"Status.{self.name}"

    def __format__(self, spec: str) -> str:
        return format(self.value, spec)

    @property
    def error(self) -> str:
        """The name an error answer carries: ``Status.NOT_FOUND.error == "not_found"``."""
        return self.name.lower()


class Origin:
    """A site whose pages may read the answers of the app from a browser: ``App(…, origins=[Origin("https://example.com")])``.

    ``Origin("https://example.com")``: ``https://``, then the host, and nothing after it (no path, no
    port, no final slash). ``Origin.local(5173)``: ``http://localhost:5173``, for a site you are
    writing on your machine. ``Origin.ANY``: every site (a public API); it is then the only origin.
    Without any origin, no page of another site can read the answers; a call from a server always passes.
    """

    __slots__ = ("_value",)

    #: Every site: a public API. Alone in ``origins``.
    ANY: ClassVar["Origin"]

    def __init__(self, address: str) -> None:
        if isinstance(address, Origin):
            address = address.value
        if not isinstance(address, str):
            raise WebError(f"An origin is a text (got a {_kind(address)}): write Origin(\"https://example.com\").")
        if address == _ANY_ORIGIN:
            raise WebError("For every site, write Origin.ANY (a public API), alone in origins.")
        if not _HTTPS_ORIGIN_RE.fullmatch(address):
            port = _LOCAL_ORIGIN_RE.fullmatch(address)
            if port is None or int(port.group(1)) > 65535:
                raise WebError(f"Origin({address!r}): an origin is https://, then the host in lowercase, and nothing "
                               "after it (no path, no port, no final slash), e.g. Origin(\"https://example.com\"). "
                               "For a site on your machine: Origin.local(5173).")
        self._value = address

    @classmethod
    def local(cls, port: int) -> "Origin":
        """A site served on your machine: ``Origin.local(5173)`` is ``http://localhost:5173``."""
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise WebError(f"Origin.local(port): the port is a whole number from 1 to 65535 (got {port!r}), "
                           "e.g. Origin.local(5173).")
        return cls(f"http://localhost:{port}")

    @property
    def value(self) -> str:
        """The origin as a browser sends it: ``https://example.com``, or ``*`` for ``Origin.ANY``."""
        return self._value

    def __str__(self) -> str:
        return self._value

    def __repr__(self) -> str:
        return "Origin.ANY" if self._value == _ANY_ORIGIN else f"Origin({self._value!r})"

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Origin) and other._value == self._value

    def __hash__(self) -> int:
        return hash(("Origin", self._value))


def _any_origin() -> Origin:
    origin = object.__new__(Origin)
    origin._value = _ANY_ORIGIN
    return origin


Origin.ANY = _any_origin()


# ── A typed body, a typed query: the value is checked against a dataclass before your code ───

_NO_VALUE: Any = object()
_TEXT, _WHOLE, _NUMBER, _BOOLEAN = "a text", "a whole number", "a number", "true or false"


def _hints(kind: Any, namespace: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The annotations of a dataclass, resolved. ``namespace``: the globals of the file that declares the
    route, for a file the command loads without registering it as a module."""
    module = sys.modules.get(getattr(kind, "__module__", "") or "")
    scope = dict(namespace or {})
    scope.update(getattr(module, "__dict__", {}))
    return typing.get_type_hints(kind, globalns=scope)


def _union(hint: Any) -> Optional[Tuple[Any, ...]]:
    origin = typing.get_origin(hint)
    if origin is Union or origin is getattr(types, "UnionType", Union):
        return typing.get_args(hint)
    return None


def _shape(kind: Any, what: str, namespace: Optional[Mapping[str, Any]], seen: Tuple[Any, ...] = ()) -> None:
    """Refuse, where the route is declared, a type the request cannot be read into."""
    if not (isinstance(kind, type) and dataclasses.is_dataclass(kind)):
        shown = getattr(kind, "__name__", None) or str(kind)
        raise WebError(f"{what} is a dataclass that lists the fields expected (got {shown}): write @dataclass(frozen=True) "
                       "above a class with typed fields, e.g. service: str.")
    if kind in seen:
        raise WebError(f"{what}: {kind.__name__} contains itself. A body is a tree: no type inside itself.")
    try:
        hints = _hints(kind, namespace)
    except Exception as error:
        raise WebError(f"{what}: an annotation of {kind.__name__} cannot be read ({error}). Import the names it uses "
                       "at the top of the file, e.g. from typing import Optional.") from None
    for item in dataclasses.fields(kind):
        _hint(hints.get(item.name, Any), f"{what}: the field `{item.name}` of {kind.__name__}", namespace, seen + (kind,))


def _hint(hint: Any, where: str, namespace: Optional[Mapping[str, Any]], seen: Tuple[Any, ...]) -> None:
    if hint is Any or hint in (str, int, float, bool, type(None), list, dict):
        return
    options = _union(hint)
    if options is not None:
        for option in options:
            _hint(option, where, namespace, seen)
        return
    origin = typing.get_origin(hint)
    if origin is typing.Literal:
        if any(not isinstance(value, (str, int, bool)) for value in typing.get_args(hint)):
            raise WebError(f"{where}: the values of a Literal are texts, whole numbers, True or False.")
        return
    if origin in (list, tuple):
        arguments = [a for a in typing.get_args(hint) if a is not Ellipsis]
        if origin is tuple and len(arguments) != 1:
            raise WebError(f"{where}: write List[…] (or Tuple[…, ...]) for a list whose items share one type.")
        for argument in arguments:
            _hint(argument, where, namespace, seen)
        return
    if origin is dict:
        arguments = typing.get_args(hint)
        if arguments and arguments[0] is not str:
            raise WebError(f"{where}: the keys of a JSON object are texts, write Dict[str, …].")
        if arguments:
            _hint(arguments[1], where, namespace, seen)
        return
    if isinstance(hint, type) and issubclass(hint, Enum):
        return
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        _shape(hint, where, namespace, seen)
        return
    shown = getattr(hint, "__name__", None) or str(hint)
    raise WebError(f"{where} is annotated {shown}: use str, int, float, bool, Optional[…], Literal[…], List[…], "
                   "Dict[str, …], an Enum of yours or another dataclass.")


def _show(value: Any) -> str:
    """A value received, as JSON on one line, cut short: what the visitor sent, said back in the sentence."""
    try:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    except (TypeError, ValueError):
        text = repr(value)
    return text if len(text) <= 60 else text[:57] + "..."


def _read(value: Any, hint: Any, name: str, problems: List[Tuple[str, str]], namespace: Optional[Mapping[str, Any]],
          loose: bool) -> Any:
    """The value as the type says, or ``_NO_VALUE`` once a problem is noted. ``loose``: a text is read as the
    declared type (``"12"`` gives 12), because every value of a query is a text."""
    def wrong(expected: str) -> Any:
        problems.append((name, f"`{name}` is {expected}, received {_show(value)}"))
        return _NO_VALUE

    if hint is Any:
        return value
    options = _union(hint)
    if options is not None:
        for option in options:
            tried: List[Tuple[str, str]] = []
            found = _read(value, option, name, tried, namespace, loose)
            if found is not _NO_VALUE and not tried:
                return found
        named = [_named(option) for option in options]
        return wrong(" or ".join(dict.fromkeys(named)))
    if hint is type(None):
        return None if value is None else wrong("null")
    text = value.strip() if loose and isinstance(value, str) else None
    if hint is str:
        return value if isinstance(value, str) else wrong(_TEXT)
    if hint is bool:
        if isinstance(value, bool):
            return value
        found = {"true": True, "false": False}.get((text or "").lower(), _NO_VALUE) if text is not None else _NO_VALUE
        return found if found is not _NO_VALUE else wrong(_BOOLEAN)
    if hint is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if text is not None and re.fullmatch(r"[+-]?[0-9]+", text):
            return int(text)
        return wrong(_WHOLE)
    if hint is float:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        if text is not None:
            try:
                number = float(text)
            except ValueError:
                return wrong(_NUMBER)
            return number if math.isfinite(number) else wrong(_NUMBER)
        return wrong(_NUMBER)
    origin = typing.get_origin(hint)
    if origin is typing.Literal:
        allowed = typing.get_args(hint)
        for candidate in allowed:
            if type(candidate) is type(value) and candidate == value:
                return candidate
            if text is not None and not isinstance(candidate, str) and str(candidate).lower() == text.lower():
                return candidate
        return wrong("one of " + ", ".join(json.dumps(a, ensure_ascii=False) for a in allowed))
    if isinstance(hint, type) and issubclass(hint, Enum):
        for member in hint:
            if type(member.value) is type(value) and member.value == value:
                return member
            if text is not None and not isinstance(member.value, str) and str(member.value) == text:
                return member
        return wrong("one of " + ", ".join(json.dumps(m.value, ensure_ascii=False, default=str) for m in hint))
    if hint is list or origin in (list, tuple):
        if not isinstance(value, list):
            return wrong("a list")
        arguments = [a for a in typing.get_args(hint) if a is not Ellipsis]
        inner = arguments[0] if arguments else Any
        items = [_read(item, inner, f"{name}[{index}]", problems, namespace, False) for index, item in enumerate(value)]
        if any(item is _NO_VALUE for item in items):
            return _NO_VALUE
        return tuple(items) if origin is tuple else items
    if hint is dict or origin is dict:
        if not isinstance(value, dict):
            return wrong("an object")
        arguments = typing.get_args(hint)
        inner = arguments[1] if arguments else Any
        read = {key: _read(item, inner, f"{name}.{key}", problems, namespace, False) for key, item in value.items()}
        return _NO_VALUE if any(item is _NO_VALUE for item in read.values()) else read
    if isinstance(hint, type) and dataclasses.is_dataclass(hint):
        if not isinstance(value, dict):
            return wrong("an object")
        return _fill(hint, value, f"{name}.", problems, namespace, False)
    return wrong("another value")     # a type refused where the route is declared never comes here


def _named(hint: Any) -> str:
    if hint is type(None):
        return "null"
    if typing.get_origin(hint) is typing.Literal:
        return "one of " + ", ".join(json.dumps(a, ensure_ascii=False) for a in typing.get_args(hint))
    if hint is list or typing.get_origin(hint) in (list, tuple):
        return "a list"
    return {str: _TEXT, bool: _BOOLEAN, int: _WHOLE, float: _NUMBER}.get(hint, "an object")


def _fill(kind: Any, given: Mapping[str, Any], prefix: str, problems: List[Tuple[str, str]],
          namespace: Optional[Mapping[str, Any]], loose: bool) -> Any:
    """An instance of the dataclass, from the object received. Missing, unexpected and wrong fields are noted
    (``loose``, a query: a key the type does not name is left aside, since other sites add their own)."""
    hints = _hints(kind, namespace)
    values: Dict[str, Any] = {}
    known = []
    for item in dataclasses.fields(kind):
        if not item.init:
            continue
        known.append(item.name)
        name = prefix + item.name
        optional = item.default is not dataclasses.MISSING or item.default_factory is not dataclasses.MISSING
        if item.name not in given:
            if not optional:
                problems.append((name, f"`{name}` is missing"))
            continue
        found = _read(given[item.name], hints.get(item.name, Any), name, problems, namespace, loose)
        if found is not _NO_VALUE:
            values[item.name] = found
    for key in [str(key) for key in given if key not in known and not loose]:
        problems.append((prefix + key, f"`{prefix + key}` is not expected"))
    if problems:
        return _NO_VALUE
    return kind(**values)


def _typed(kind: Type[T], given: Any, what: str, namespace: Optional[Mapping[str, Any]], loose: bool) -> T:
    """``given`` as an instance of ``kind``, or ``Unprocessable`` with one sentence and the fields that do not fit."""
    if not isinstance(given, Mapping):
        names = ", ".join(f"`{item.name}`" for item in dataclasses.fields(kind) if item.init)        # type: ignore[arg-type]
        raise Unprocessable(f"The {what} is missing: send a JSON object with {names}." if given is None
                            else f"The {what} is a JSON object with {names}, received {_show(given)}.")
    problems: List[Tuple[str, str]] = []
    try:
        found = _fill(kind, given, "", problems, namespace, loose)
    except (TypeError, ValueError) as error:
        if problems:
            found = _NO_VALUE
        else:               # the __post_init__ of the dataclass refused the values
            raise Unprocessable(f"The {what} does not fit: {error}.") from None
    if problems or found is _NO_VALUE:
        raise Unprocessable(f"The {what} does not fit: " + "; ".join(text for _, text in problems) + ".",
                            list(dict.fromkeys(name for name, _ in problems)))
    return typing.cast(T, found)


# ── What the app receives ────────────────────────────────────────────────────────────────────

def _texts(value: Any) -> Mapping[str, str]:
    found = {str(key): str(item) for key, item in value.items()} if isinstance(value, Mapping) else {}
    return types.MappingProxyType(found)


@dataclass(frozen=True)
class Request:
    """One web request, as Technas hands it to your route."""

    #: The id Technas gives to this request: random, new each time.
    id: str = ""
    #: A constant of ``Method``: ``Method.GET``, ``Method.POST``…
    method: Union[Method, str] = Method.GET
    #: The path asked for, as written by the visitor: ``/api/tarifs/vidange``.
    path: str = "/"
    #: The parameters of the path: for the route ``/api/tarifs/{code}``, ``request.params["code"]``.
    params: Mapping[str, str] = field(default_factory=dict)
    #: What follows the ``?``, read-only, every value a text (the last one when a key comes twice).
    query: Mapping[str, str] = field(default_factory=dict)
    #: ``accept-language``, ``content-type`` and ``user-agent`` when sent, in lowercase, and nothing else.
    headers: Mapping[str, str] = field(default_factory=dict)
    #: The body: an instance of the type given to ``body=``; without it, the JSON read (a dict, a list) or ``None``.
    body: Any = None
    #: Who asks, without saying who: the same text for one visitor of your app during one day. Never an address.
    visitor: str = ""
    #: The site the page that asks comes from, when it is one of ``origins``; otherwise ``None``.
    origin: Optional[str] = None
    _namespace: Optional[Mapping[str, Any]] = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "method", _constant(str(_plain(self.method)).upper(), Method))
        object.__setattr__(self, "params", _texts(self.params))
        object.__setattr__(self, "query", _texts(self.query))
        headers = self.headers if isinstance(self.headers, Mapping) else {}
        object.__setattr__(self, "headers", _texts({str(key).lower(): value for key, value in headers.items()
                                                    if str(key).lower() in HEADERS}))

    @staticmethod
    def from_event(event: Mapping[str, Any], params: Optional[Mapping[str, str]] = None) -> "Request":
        """The request a ``web.request`` event carries. Fields this version does not know are ignored."""
        origin = event.get("origin")
        return Request(id=str(event.get("id") or ""), method=str(event.get("method") or Method.GET),
                       path=str(event.get("path") or "/"), params=params or {}, query=event.get("query") or {},
                       headers=event.get("headers") or {}, body=event.get("body"), visitor=str(event.get("visitor") or ""),
                       origin=origin if isinstance(origin, str) and origin else None)

    def query_as(self, kind: Type[T]) -> T:
        """The query as an instance of your dataclass: ``request.query_as(Search).day``.

        Every value of a query is a text: it is read as the type of the field (``"12"`` gives 12 for an
        ``int``, ``"true"`` gives True for a ``bool``). A field with a default is optional; a key the type does
        not name is left aside. A missing or wrong field raises ``Unprocessable``: the visitor receives
        422, with the fields.
        """
        _shape(kind, "request.query_as(…)", self._namespace)
        return _typed(kind, self.query, "query", self._namespace, True)


# ── What the app answers ─────────────────────────────────────────────────────────────────────

def _unfold(value: Any, where: str = "Json(…)") -> Any:
    """The value as plain JSON: dataclasses become objects, constants their value, dates their ISO text."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, Enum):
        return _unfold(value.value, where)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise WebError(f"{where} carries {value!r}, which JSON cannot write: send a number, or None.")
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {item.name: _unfold(getattr(value, item.name), where) for item in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        found: Dict[str, Any] = {}
        for key, item in value.items():
            key = _plain(key)
            if not isinstance(key, str):
                raise WebError(f"{where}: the keys of a JSON object are texts (got a {_kind(key)}: {key!r}). "
                               "Write str(key).")
            found[key] = _unfold(item, where)
        return found
    if isinstance(value, (list, tuple)):
        return [_unfold(item, where) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    raise WebError(f"{where} cannot carry the type {_kind(value)}: return a dataclass, a dict, a list, a text, a number, "
                   "True, False or None.")


def _status(status: Any) -> int:
    code = status.value if isinstance(status, Status) else status
    if isinstance(code, bool) or not isinstance(code, int) or not 200 <= code <= 599 or code in (204, 304):
        raise WebError(f"status is a constant of Status (Status.OK, Status.CREATED, Status.NOT_FOUND…), or a whole "
                       f"number from 200 to 599 except 204 and 304, because an answer always carries JSON (got {status!r}).")
    return code


class Json:
    """What a route answers: a value written as JSON, and a status.

        Json({"price": 15000})                                   # 200
        Json(booking, status=Status.CREATED)                     # a dataclass is unfolded into an object
        Json.error(Status.NOT_FOUND, "unknown service")          # {"error": "not_found", "message": "unknown service"}

    ``value``: a dataclass, a list, a dict, a text, a number, True, False or None (and any of them inside
    the others); a constant gives its value, a date its ISO text. 64 KB of JSON at most. Nothing else
    leaves: no header of yours, no cookie.
    """

    __slots__ = ("_value", "_status")

    def __init__(self, value: Any = None, status: Union[Status, int] = Status.OK) -> None:
        self._status = _status(status)
        self._value = _unfold(value)

    @staticmethod
    def error(status: Union[Status, int], message: str, *, fields: Iterable[str] = ()) -> "Json":
        """An error answer: ``{"error": "<the constant, in lowercase>", "message": "…"}``.

        ``status``: a constant of ``Status`` from ``BAD_REQUEST`` on. ``message``: one sentence for the
        visitor, never a trace. ``fields``: the names that do not fit, added as ``"fields": […]``.
        """
        if not isinstance(status, Status) or status < 400:
            raise WebError(f"Json.error(status, message): status is an error constant of Status (Status.BAD_REQUEST, "
                           f"Status.NOT_FOUND, Status.CONFLICT…), got {status!r}.")
        if not isinstance(message, str) or not message.strip():
            raise WebError("Json.error(status, message): message is one sentence for the visitor, "
                           "e.g. Json.error(Status.NOT_FOUND, \"unknown service\").")
        if isinstance(fields, str):
            raise WebError(f"fields is a list of names: write fields=[\"{fields}\"].")
        body: Dict[str, Any] = {"error": status.error, "message": message}
        named = [str(_plain(name)) for name in fields]
        if named:
            body["fields"] = named
        return Json(body, status)

    @staticmethod
    def of(value: Any) -> "Json":
        """What a route returned, as a ``Json``: a ``Json`` stays itself, anything else is the value of a 200."""
        return value if isinstance(value, Json) else Json(value)

    @property
    def value(self) -> Any:
        """The value as plain JSON (dataclasses unfolded)."""
        return self._value

    @property
    def status(self) -> int:
        """The status, as a number: compare it with a constant, ``json.status == Status.CREATED``."""
        return self._status

    def to_wire(self) -> Dict[str, Any]:
        """The answer in the format Technas reads."""
        wire = {"status": self._status, "json": self._value}
        size = len(json.dumps(self._value, ensure_ascii=False).encode("utf-8"))
        if size > MAX_RESPONSE_BYTES:
            raise WebError(f"This answer weighs {size:,} bytes as JSON, {MAX_RESPONSE_BYTES:,} at most (64 KB): "
                           "return less (a page of results, shorter texts).")
        return wire

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Json) and (other._status, other._value) == (self._status, self._value)

    def __repr__(self) -> str:
        return f"Json({self._value!r}, status={self._status})"


@dataclass(frozen=True)
class Served:
    """What ``app.test_get`` and the like return: one request, as the visitor would live it."""

    #: What the app answers.
    answer: Json
    #: What the route logged (the trace of a crash is here, never in the answer).
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> int:
        """The status of the answer: ``served.status == Status.OK``."""
        return self.answer.status

    @property
    def json(self) -> Any:
        """The JSON of the answer."""
        return self.answer.value

    @property
    def ok(self) -> bool:
        """True when the status is below 400."""
        return self.answer.status < 400


# ── The context of a web request: the one of a bot, without the memory of a conversation ─────

_NO_STATE = ("ctx.state does not exist in a web app: a request belongs to no conversation, so nothing is kept between "
             "two requests. Keep what must last in your own database, behind your own API.")


class _WebContext(Context):
    __slots__ = ()

    @property                                         # type: ignore[override]
    def state(self) -> Dict[str, Any]:
        if not hasattr(self, "_state_before"):        # read once by Context itself, while it is built
            return {}
        raise WebError(_NO_STATE)

    @state.setter
    def state(self, value: Any) -> None:
        if hasattr(self, "_state_before"):            # set once by Context itself, then closed
            raise WebError(_NO_STATE)


# ── The app ──────────────────────────────────────────────────────────────────────────────────

_SERVER_ERROR = {"error": Status.SERVER_ERROR.error}


def _segments(path: str) -> List[str]:
    return path.split("/")[1:]


@dataclass(frozen=True)
class Route:
    """One route of an app: a method, a path, and the function that answers. Created by ``@app.get`` and the like."""

    method: Method
    #: The path as declared, with its parameters between braces: ``/api/tarifs/{code}``.
    path: str
    function: Callable[..., Any] = field(compare=False, repr=False)
    #: The dataclass the body is read into, or ``None``.
    body: Optional[type] = field(default=None, compare=False)
    #: True when the function takes the ``Context``.
    context: bool = field(default=True, compare=False, repr=False)

    @property
    def params(self) -> Tuple[str, ...]:
        """The names of the parameters of the path, in order."""
        return tuple(_PARAM_RE.findall(self.path))

    @property
    def shape(self) -> Tuple[Optional[str], ...]:
        """The path, segment by segment: the text of a fixed segment, ``None`` for a parameter."""
        return tuple(None if _PARAM_RE.fullmatch(part) else part for part in _segments(self.path))

    def match(self, path: str) -> Optional[Dict[str, str]]:
        """The parameters read from ``path`` when it is this route, ``None`` when it is not."""
        asked, declared = _segments(path), _segments(self.path)
        if not path.startswith("/") or len(asked) != len(declared):
            return None
        found: Dict[str, str] = {}
        for given, part in zip(asked, declared):
            name = _PARAM_RE.fullmatch(part)
            if name is None:
                if given != part:
                    return None
            elif not given:
                return None
            else:
                found[name.group(1)] = given
        return found

    def to_wire(self) -> Dict[str, str]:
        return {"method": str(self.method), "path": self.path}


def _path(path: Any, decorator: str) -> str:
    path = _plain(path)
    example = f"{decorator}(\"/api/tarifs\") or {decorator}(\"/api/tarifs/{{code}}\")"
    if not isinstance(path, str):
        raise WebError(f"{decorator}(path): the path is a text (got a {_kind(path)}), e.g. {example}.")
    if not path.startswith("/"):
        raise WebError(f"{decorator}({path!r}): a path starts with /, e.g. {example}.")
    if len(path) > MAX_PATH:
        raise WebError(f"{decorator}(…): this path has {len(path)} characters, {MAX_PATH} at most.")
    names: List[str] = []
    for part in _segments(path):
        name = _PARAM_RE.fullmatch(part)
        if name is not None:
            if name.group(1) in names:
                raise WebError(f"{decorator}({path!r}): the parameter {{{name.group(1)}}} is written twice. "
                               "Give each parameter its own name.")
            names.append(name.group(1))
        elif not _SEGMENT_RE.fullmatch(part) or part in (".", ".."):
            raise WebError(f"{decorator}({path!r}): between two /, a path has lowercase letters, digits, dots, hyphens "
                           "and underscores, or ONE parameter between braces (a lowercase letter, then lowercase "
                           f"letters, digits or underscores); no empty part, no final /. E.g. {example}.")
    return path


class App:
    """A small JSON API, hosted by Technas.

    ``name``: how the app is called on your account: a lowercase letter, then 1 to 31 lowercase
    letters, digits or underscores. It is the name you give to ``technas deploy``, ``invoke``, ``logs``
    and ``remove``. Visitors never see it: the public address carries a random id, given at the first
    deploy and kept afterwards.
    ``origins``: the sites whose pages may read the answers from a browser, 5 at most:
    ``[Origin("https://example.com")]``, ``[Origin.local(5173)]`` while you write the site, or
    ``[Origin.ANY]`` for a public API. Empty: no page of another site reads the answers (a call from a
    server always passes).
    ``timeout``: how long one answer may take, in seconds, from 1 to 30 (3 by default). Past it, the
    visitor receives 502.
    ``timezone``: the clock ``ctx.now()`` reads, a constant (``Timezone.AFRICA_LOME``).
    ``language``: the language of the app, a constant (``Language.FR``).
    ``network``: the hosts your code calls, e.g. ``["api.example.com"]``.
    ``sdk=True``: the whole Technas SDK travels with the code, and ``ctx.technas`` is a connected client.

    Declare each route with ``@app.get(path)``, ``@app.post(path, body=Type)``, ``@app.put``,
    ``@app.patch`` or ``@app.delete``, 20 at most, then end the file with ``handle = app.handle``.
    """

    #: How the ``technas`` command recognises, in the entry file, what is handed to Technas.
    __technas_bot__ = True
    #: How it tells a web app from a bot.
    __technas_web__ = True

    def __init__(self, name: str, *, origins: Iterable[Origin] = (), timeout: float = 3,
                 timezone: Union[Timezone, tzinfo, str, None] = Timezone.AFRICA_LOME,
                 language: Union[Language, str, None] = Language.FR, network: Iterable[str] = (),
                 sdk: bool = False) -> None:
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            raise WebError(f"App name {name!r}: a lowercase letter, then 1 to 31 lowercase letters, digits or "
                           "underscores, e.g. App(\"garage_api\").")
        if isinstance(origins, (str, Origin)):
            raise WebError("origins is a list: write origins=[Origin(\"https://example.com\")].")
        allowed = tuple(origins)
        for origin in allowed:
            if not isinstance(origin, Origin):
                raise WebError(f"origins holds Origin objects (got a {_kind(origin)}: {origin!r}): write "
                               "Origin(\"https://example.com\"), Origin.local(5173) or Origin.ANY.")
        if Origin.ANY in allowed and len(allowed) > 1:
            raise WebError("Origin.ANY opens the app to every site: it is alone in origins. Write origins=[Origin.ANY], "
                           "or list the sites without it.")
        if len(set(allowed)) != len(allowed):
            raise WebError("origins names the same site twice: write each origin once.")
        if len(allowed) > MAX_ORIGINS:
            raise WebError(f"origins has {len(allowed)} sites, {MAX_ORIGINS} at most. For a public API: origins=[Origin.ANY].")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not MIN_TIMEOUT <= timeout <= MAX_TIMEOUT:
            raise WebError(f"timeout is a number of seconds from {MIN_TIMEOUT} to {MAX_TIMEOUT} (got {timeout!r}): "
                           "a visitor waits for the answer.")
        try:
            zone = _timezone_text(timezone)
            spoken = _language_text(language)
        except BotError as error:
            raise WebError(str(error)) from None
        if isinstance(network, str):
            raise WebError(f"network is a list of hosts: write network=[\"{network}\"].")
        hosts = tuple(network)
        for host in hosts:
            if not isinstance(host, str) or not _HOST_RE.fullmatch(host):
                raise WebError(f"network: {host!r} is not a host name. Write the host only, in lowercase, "
                               "e.g. \"api.example.com\" (no https://, no path).")
        if len(hosts) > MAX_HOSTS:
            raise WebError(f"network has {len(hosts)} hosts, {MAX_HOSTS} at most.")
        if not isinstance(sdk, bool):
            raise WebError(f"sdk is True or False (got {sdk!r}).")
        self._name = name
        self._origins = allowed
        self._timeout = timeout
        self._timezone = zone
        self._language = spoken
        self._network = hosts
        self._sdk = sdk
        self._routes: List[Route] = []

    def __repr__(self) -> str:
        return f"App({self._name!r}, routes={[f'{route.method} {route.path}' for route in self._routes]})"

    @property
    def name(self) -> str:
        return self._name

    @property
    def origins(self) -> Tuple[Origin, ...]:
        """The sites whose pages may read the answers from a browser."""
        return self._origins

    @property
    def timeout(self) -> float:
        return self._timeout

    @property
    def timezone(self) -> Optional[str]:
        return self._timezone

    @property
    def language(self) -> Optional[str]:
        return self._language

    @property
    def network(self) -> Tuple[str, ...]:
        return self._network

    @property
    def sdk(self) -> bool:
        """True when the whole SDK travels with the code (``ctx.technas``)."""
        return self._sdk

    @property
    def routes(self) -> Tuple[Route, ...]:
        """The routes declared, in order."""
        return tuple(self._routes)

    # ── Declaring ────────────────────────────────────────────────────────────────────────────

    def route(self, method: Union[Method, str], path: str, *, body: Optional[type] = None) -> Callable[[F], F]:
        """Decorator: this function answers ``method`` on ``path``. Prefer ``@app.get``, ``@app.post`` and the like."""
        method = _constant(_plain(method), Method)
        if not isinstance(method, Method):
            raise WebError(f"@app.route(method, path): the method is a constant of Method (Method.GET, Method.POST, "
                           f"Method.PUT, Method.PATCH, Method.DELETE), got {method!r}.")
        decorator = f"@app.{method.value.lower()}"
        if callable(path) and not isinstance(path, (str, Enum)):
            raise WebError(f"Name the path: {decorator}(\"/api/tarifs\"), right above the function.")
        path = _path(path, decorator)

        def register(function: F) -> F:
            if not callable(function):
                raise WebError(f"Write {decorator}({path!r}) right above a function: def answer(request, ctx): …")
            what = f"The route `{getattr(function, '__name__', '?')}`"
            try:
                own, context, _ = _takes_context(function, what)
            except BotError as error:
                raise WebError(str(error)) from None
            if len(own) != 1:
                raise WebError(f"{what} takes the request, then optionally the context: "
                               f"def {function.__name__}(request: Request, ctx: Context) -> Json.")
            if body is not None:
                if method in (Method.GET, Method.DELETE):
                    raise WebError(f"{decorator}({path!r}, body=…): a {method} request carries no body. Read "
                                   "request.query (or request.query_as(Type)), or declare the route with @app.post.")
                _shape(body, f"{decorator}({path!r}, body=…)", getattr(function, "__globals__", None))
            declared = Route(method, path, function, body, context is not None)
            for other in self._routes:
                if other.method == method and other.shape == declared.shape:
                    raise WebError(f"Two routes answer {method} {path} (`{other.function.__name__}` on {other.path} and "
                                   f"`{function.__name__}`): keep one, or branch inside it.")
            if len(self._routes) >= MAX_ROUTES:
                raise WebError(f"An app has {MAX_ROUTES} routes at most; {method} {path} is the {MAX_ROUTES + 1}st. "
                               "Read a parameter of the path ({name}) or of the query in one route, or host a second app.")
            self._routes.append(declared)
            return function
        return register

    def get(self, path: str) -> Callable[[F], F]:
        """Decorator: this function answers a GET on ``path``. It returns a ``Json`` (or a value: a 200).

            @app.get(Path.PRICE)                                  # "/api/tarifs/{code}"
            def price(request: Request, ctx: Context) -> Json:
                return Json({"code": request.params["code"], "price": 15000})
        """
        return self.route(Method.GET, path)

    def post(self, path: str, *, body: Optional[type] = None) -> Callable[[F], F]:
        """Decorator: this function answers a POST on ``path``.

            @app.post(Path.BOOKINGS, body=Booking)
            def book(request: Request, ctx: Context) -> Json:
                return Json({"number": request.id}, status=Status.CREATED)

        ``body``: a dataclass. The JSON received is read into it before your code: a missing field, an
        unexpected one or a wrong type answers 422 with the fields, and the function is not called.
        ``request.body`` is then an instance of it. Without ``body``, ``request.body`` is the JSON read.
        """
        return self.route(Method.POST, path, body=body)

    def put(self, path: str, *, body: Optional[type] = None) -> Callable[[F], F]:
        """Decorator: this function answers a PUT on ``path`` (``body``: as ``@app.post``)."""
        return self.route(Method.PUT, path, body=body)

    def patch(self, path: str, *, body: Optional[type] = None) -> Callable[[F], F]:
        """Decorator: this function answers a PATCH on ``path`` (``body``: as ``@app.post``)."""
        return self.route(Method.PATCH, path, body=body)

    def delete(self, path: str) -> Callable[[F], F]:
        """Decorator: this function answers a DELETE on ``path``."""
        return self.route(Method.DELETE, path)

    def manifest(self) -> Dict[str, Any]:
        """What ``technas deploy`` sends for this app, in the format Technas reads. Nothing to write by hand."""
        if not self._routes:
            raise WebError(f"The app {self._name!r} has no route yet: add @app.get(\"/api/…\") above a function "
                           "that returns a Json.")
        manifest: Dict[str, Any] = {"nom": self._name, "runtime": "python", "evenements": [EVENT],
                                    "delai_s": self._timeout, "reseau": list(self._network)}
        if self._timezone:
            manifest["fuseau"] = self._timezone
        if self._language:
            manifest["langue"] = self._language
        manifest["web"] = {"routes": [route.to_wire() for route in self._routes],
                           "origines": [origin.value for origin in self._origins]}
        return manifest

    # ── Running ──────────────────────────────────────────────────────────────────────────────

    def handle(self, event: Mapping[str, Any], ctx: Any = None) -> Dict[str, Any]:
        """What Technas calls for each request. Returns the answer in the format Technas reads."""
        if not isinstance(event, Mapping):
            raise WebError("handle(event, ctx) receives the event as a dict.")
        if event.get("type") != EVENT:
            raise WebError(f"Unknown event type {event.get('type')!r}: a web app answers {EVENT} only. A bot and a "
                           "web app are two functions: write the bot with technas.bot, in its own folder.")
        context = ctx if isinstance(ctx, Context) else _WebContext(ctx, event, timezone=self._timezone, sdk=self._sdk)
        return self._serve(event, context).wire

    def find(self, method: Union[Method, str], path: str) -> Tuple[Optional[Route], Dict[str, str], bool]:
        """(the route that answers, the parameters of the path, whether the path exists under another method).

        A fixed part wins over a parameter: ``/api/tarifs/tous`` goes to the route written that way
        before ``/api/tarifs/{code}``.
        """
        wanted = str(_plain(method)).upper()
        found = [(route, params) for route in self._routes for params in [route.match(path)] if params is not None]
        same = sorted(((route, params) for route, params in found if route.method == wanted),
                      key=lambda pair: [part is None for part in pair[0].shape])
        if same:
            return same[0][0], same[0][1], False
        return None, {}, bool(found)

    def _serve(self, event: Mapping[str, Any], context: Context) -> Served:
        method, path = str(event.get("method") or "").upper(), str(event.get("path") or "")
        route, params, _ = self.find(method, path)
        if route is None:
            # Technas answers 404 and 405 itself, before the code: this one is for a run on your machine.
            known = method in [member.value for member in Method]
            answer = Json.error(Status.NOT_FOUND, f"No route answers {method if known else 'this method on'} "
                                                  f"{'this path' if len(path) > 100 else path}.")
        else:
            try:
                request = Request.from_event(event, params)
                namespace = getattr(route.function, "__globals__", None)
                object.__setattr__(request, "_namespace", namespace)
                if route.body is not None:
                    object.__setattr__(request, "body", _typed(route.body, request.body, "body", namespace, False))
                answer = Json.of(_settle(route.function(request, context) if route.context else route.function(request)))
                answer.to_wire()
            except Unprocessable as refused:
                answer = Json({"error": Status.UNPROCESSABLE.error, "message": refused.message,
                               "fields": list(refused.fields)}, Status.UNPROCESSABLE)
            except Exception:
                # The trace goes to the journal of the function, never to the visitor.
                context.log(f"The handler of {route.method} {route.path} failed: {traceback.format_exc().rstrip()}")
                answer = Json(_SERVER_ERROR, Status.SERVER_ERROR)
        return Served(answer, context.lines, answer.to_wire())

    # ── Trying on your machine: no key, no network ───────────────────────────────────────────

    def test_request(self, method: Union[Method, str], path: str, body: Any = None, *,
                     query: Optional[Mapping[str, Any]] = None, headers: Optional[Mapping[str, str]] = None,
                     origin: Union[Origin, str, None] = None, visitor: str = TEST_VISITOR, id: str = TEST_REQUEST_ID,
                     secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                     technas: Any = None) -> Served:
        """Play one request as a visitor would send it, here. Returns a ``Served``: ``.status``, ``.json``, ``.logs``.

        ``path``: the path asked for, parameters filled in (``"/api/tarifs/vidange"``), without the query:
        give that with ``query={"jour": "2026-12-20"}``. ``body``: a dict, a list or a dataclass.
        ``origin``: one of the origins of the app, as the browser of a page of that site sends it.
        ``technas``: a stand-in for ``ctx.technas``, so that a test calls no real service.
        """
        method = _constant(str(_plain(method)).upper(), Method)
        if not isinstance(method, Method):
            raise WebError(f"The method is a constant of Method (Method.GET, Method.POST, Method.PUT, Method.PATCH, "
                           f"Method.DELETE), got {method!r}.")
        path = _plain(path)
        if not isinstance(path, str) or not path.startswith("/") or "?" in path or "{" in path:
            raise WebError(f"The path played starts with /, has its parameters filled in and no query (got {path!r}): "
                           "e.g. app.test_get(\"/api/tarifs/vidange\", query={\"jour\": \"2026-12-20\"}).")
        if isinstance(origin, str):
            origin = Origin(origin)
        allowed = origin is not None and (origin in self._origins or Origin.ANY in self._origins)
        event: Dict[str, Any] = {
            "type": EVENT, "id": id, "method": method.value, "path": path,
            "query": {str(key): str(_plain(value)) for key, value in (query or {}).items()},
            "headers": {str(key).lower(): str(value) for key, value in (headers or {}).items() if str(key).lower() in HEADERS},
            "body": None if body is None or method in (Method.GET, Method.DELETE) else _unfold(body, "The body played"),
            "visitor": visitor, "origin": origin.value if origin is not None and allowed else None}
        if now is not None:
            event["now"] = now
        raw = types.SimpleNamespace(function=self._name, version=0, secrets=dict(secrets or {}),
                                    deadline=time.time() + float(self._timeout),
                                    log=lambda *parts: None)
        return self._serve(event, _WebContext(raw, event, timezone=self._timezone, sdk=self._sdk, technas=technas))

    def test_get(self, path: str, **options: Any) -> Served:
        """Play a GET, here: ``app.test_get("/api/tarifs").json``. Options: as ``test_request``."""
        return self.test_request(Method.GET, path, **options)

    def test_post(self, path: str, body: Any = None, **options: Any) -> Served:
        """Play a POST, here: ``app.test_post("/api/rendez-vous", {"service": "vidange"}).status``."""
        return self.test_request(Method.POST, path, body, **options)

    def test_put(self, path: str, body: Any = None, **options: Any) -> Served:
        """Play a PUT, here. Options: as ``test_request``."""
        return self.test_request(Method.PUT, path, body, **options)

    def test_patch(self, path: str, body: Any = None, **options: Any) -> Served:
        """Play a PATCH, here. Options: as ``test_request``."""
        return self.test_request(Method.PATCH, path, body, **options)

    def test_delete(self, path: str, **options: Any) -> Served:
        """Play a DELETE, here. Options: as ``test_request``."""
        return self.test_request(Method.DELETE, path, **options)
