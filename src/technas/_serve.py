"""``technas run . --web``: the web app of a folder, served on THIS machine. Standard library only.

It answers word for word as Technas does in production, without calling the code when it can answer
alone, and in the same order: a preflight (204, with the CORS headers when the origin is one of the
app), a path outside the routes (404; 405 with `Allow` when the path answers another method), a body
over 16 KB (413), a body that is not JSON or a query too heavy (400), a code that fails (502).
Everything else is played by the code of the folder, read again at each request. The limits per
visitor and per account are not played here. Not part of the public API.
"""

from __future__ import annotations

import json
import hashlib
import secrets as _random
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from email.utils import formatdate
from urllib.parse import parse_qsl, unquote, urlsplit

from . import functions as _functions

#: Where the app is served: this machine only, never the network around it.
HOST = "127.0.0.1"
DEFAULT_PORT = 8787
#: Seconds a browser may keep the answer to a preflight.
PREFLIGHT_MAX_AGE = 600
MAX_BODY_BYTES = _functions.MAX_WEB_BODY_BYTES
MAX_RESPONSE_BYTES = 64 * 1024
#: What Technas reads of a request: a longer path is not found, a heavier query is not valid.
MAX_RECEIVED_PATH = 2000
MAX_QUERY_KEYS = 50
MAX_QUERY_KEY = 100
MAX_QUERY_VALUE = 2000
MAX_HEADER = 300
_PASSED_HEADERS = ("accept-language", "content-type", "user-agent")
_WITH_BODY = ("POST", "PUT", "PATCH")
_ANY = "*"

#: What Technas answers by itself, before the code of the app: (status, error, message), word for word.
NOT_FOUND = (404, "not_found", "Not found")
NOT_ALLOWED = (405, "method_not_allowed", "Method not allowed")
TOO_LARGE = (413, "payload_too_large", f"The body is too large ({MAX_BODY_BYTES // 1024} KB at most)")
BAD_REQUEST = (400, "bad_request", "The request is not valid")
UNAVAILABLE = (502, "unavailable", "The service is temporarily unavailable")


def local_visitor(when: Optional[float] = None) -> str:
    """The visitor every request of this machine carries: opaque, the same for one day, never the address."""
    day = time.strftime("%Y-%m-%d", time.gmtime(when))
    return "v_" + hashlib.sha256(f"{HOST}\0{day}".encode("utf-8")).hexdigest()[:24]


@dataclass(frozen=True)
class Answer:
    """What one request receives, and what the terminal says about it."""

    status: int
    #: The JSON sent (nothing is sent with 204).
    json: Any = None
    headers: Dict[str, str] = field(default_factory=dict)
    #: ``ok`` when the code answered, why it failed otherwise (``crash``, ``timeout``, ``invalid_response``),
    #: ``None`` when the server answered alone.
    outcome: Optional[str] = None
    #: A few words for the developer about a preflight, ``None`` otherwise.
    note: Optional[str] = None
    #: How long the code ran, when it ran.
    ms: Optional[int] = None
    logs: str = ""
    #: The path asked, decoded, without its query.
    path: str = ""
    #: The route that answered, as declared (``/api/tarifs/{code}``), or ``None``.
    route: Optional[str] = None


def _is_param(part: str) -> bool:
    return part.startswith("{") and part.endswith("}")


def route_of(routes: List[Tuple[str, str]], method: str, path: str) -> Tuple[Optional[str], List[str]]:
    """(the DECLARED path that answers this method and this path, the methods declared for this path, sorted).
    A path written in full passes before a path with parameters."""
    asked = path.split("/")[1:]
    found: Optional[Tuple[int, str]] = None
    methods: List[str] = []
    for declared_method, declared in routes:
        wanted = declared.split("/")[1:]
        if len(wanted) != len(asked) or not all(
                (bool(given) if _is_param(part) else given == part) for part, given in zip(wanted, asked)):
            continue
        methods.append(declared_method)
        if declared_method == method:
            weight = sum(1 for part in wanted if _is_param(part))
            if found is None or weight < found[0]:
                found = (weight, declared)
    return (found[1] if found else None), sorted(set(methods))


def _invalid(response: Any) -> Optional[str]:
    """Why Technas would refuse this answer of the code, or ``None``."""
    if not isinstance(response, dict):
        return "the code did not return {\"status\": …, \"json\": …}: return a Json from the route"
    status = response.get("status")
    if isinstance(status, bool) or not isinstance(status, int) or not 200 <= status <= 599 or status in (204, 304):
        return f"`status` is a whole number from 200 to 599, except 204 and 304: an answer always carries JSON (got {status!r})"
    if "json" not in response:
        return "`json` is required: what the visitor receives (null is allowed)"
    extra = sorted(key for key in response if key not in ("status", "json"))
    if extra:
        return f"a web app answers {{status, json}} and nothing else: `{extra[0]}` is not sent"
    try:
        size = len(json.dumps(response["json"], ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        return "`json` is not JSON"
    if size > MAX_RESPONSE_BYTES:
        return "the answer weighs more than 64 KB"
    return None


class LocalWeb:
    """The web app of a folder, answered as Technas answers it."""

    def __init__(self, root: Path, manifest: Mapping[str, Any], *, secrets: Optional[Mapping[str, str]] = None,
                 play: Optional[Callable[..., Any]] = None, read: Optional[Callable[[Path], Mapping[str, Any]]] = None) -> None:
        self.root = root
        self.name = str(manifest.get("nom") or "")
        self.routes: List[Tuple[str, str]] = []
        self.origins: List[str] = []
        self._declare(manifest)
        self._secrets = dict(secrets or {})
        self._play = play or _functions.run_local
        #: Reads the manifest of the folder again before each request, when given: a route added is served at once.
        self._read = read

    def _declare(self, manifest: Mapping[str, Any]) -> None:
        web = manifest.get("web") if isinstance(manifest.get("web"), Mapping) else {}
        self.routes = [(str(r["method"]), str(r["path"])) for r in web.get("routes") or []]
        self.origins = [str(origin) for origin in web.get("origines") or []]

    @staticmethod
    def named(origin: Any) -> Optional[str]:
        """The origin a request names, as Technas compares it: trimmed, in lowercase. ``None`` when it names none."""
        return origin.strip().lower() if isinstance(origin, str) and origin.strip() else None

    def allowed(self, origin: Any) -> Optional[str]:
        """What ``Access-Control-Allow-Origin`` says for this origin (``*`` or the origin), or ``None``: this
        browser reads nothing. A request that names no origin gets none, even from a public API."""
        named = self.named(origin)
        if named is None:
            return None
        if self.origins == [_ANY]:
            return _ANY
        return named if named in self.origins else None

    def _headers(self, status: int, origin: Any, more: Optional[Mapping[str, str]] = None, preflight: bool = False) -> Dict[str, str]:
        headers: Dict[str, str] = {}
        if status != 204:
            headers["Content-Type"] = "application/json; charset=utf-8"
        headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})
        if self.origins != [_ANY]:
            headers["Vary"] = "Origin"
        allowed = self.allowed(origin)
        if allowed is not None:
            headers["Access-Control-Allow-Origin"] = allowed        # never Access-Control-Allow-Credentials
            if preflight:
                headers["Access-Control-Allow-Methods"] = ", ".join(sorted({method for method, _ in self.routes}))
                headers["Access-Control-Allow-Headers"] = "content-type"
                headers["Access-Control-Max-Age"] = str(PREFLIGHT_MAX_AGE)
        headers.update(more or {})
        return headers

    def _refuse(self, refusal: Tuple[int, str, str], origin: Any, path: str, *, route: Optional[str] = None,
                outcome: Optional[str] = None, logs: str = "", ms: Optional[int] = None,
                more: Optional[Mapping[str, str]] = None) -> Answer:
        status, error, message = refusal
        return Answer(status, {"error": error, "message": message}, self._headers(status, origin, more), outcome, None,
                      ms, logs, path, route)

    def answer(self, method: str, target: str, headers: Optional[Mapping[str, str]] = None, body: bytes = b"",
               length: Optional[int] = None) -> Answer:
        """One request, from its first line to its answer. ``length``: what Content-Length announced."""
        method = str(method or "").upper()
        given = {str(key).lower(): str(value) for key, value in (headers or {}).items()}
        origin = given.get("origin")
        parts = urlsplit(target)
        path = unquote(parts.path) or "/"
        if self._read is not None:
            try:
                self._declare(self._read(self.root))
            except _functions.FunctionsError as error:      # the folder does not load any more: said, and the server stays up
                return self._refuse(UNAVAILABLE, None, path, outcome="crash",
                                    logs="\n".join(error.defects) if error.defects else error.message)
        # The order of Technas: the preflight, the path, the route (405 before 404), the body, the query.
        if method == "OPTIONS":
            named = self.named(origin)
            note = ("preflight" if self.allowed(origin) is not None else "preflight without an origin" if named is None
                    else "preflight refused: this origin is not one of the app")
            return Answer(204, None, self._headers(204, origin, preflight=True), None, note, None, "", path, None)
        if not path.startswith("/") or len(path) > MAX_RECEIVED_PATH:
            return self._refuse(NOT_FOUND, origin, path)
        declared, methods = route_of(self.routes, method, path)
        if declared is None:
            if methods:
                return self._refuse(NOT_ALLOWED, origin, path, more={"Allow": ", ".join(methods)})
            return self._refuse(NOT_FOUND, origin, path)
        # A body too heavy is refused on every method; on GET and DELETE a lighter one is not read.
        if max(len(body), length or 0) > MAX_BODY_BYTES:
            return self._refuse(TOO_LARGE, origin, path, route=declared)
        read: Any = None
        if method in _WITH_BODY and body.strip():
            try:
                read = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return self._refuse(BAD_REQUEST, origin, path, route=declared)
            if not isinstance(read, (dict, list)):
                return self._refuse(BAD_REQUEST, origin, path, route=declared)
        query = dict(parse_qsl(parts.query, keep_blank_values=True))        # one value per key: the last one
        if len(query) > MAX_QUERY_KEYS or any(len(key) > MAX_QUERY_KEY or len(value) > MAX_QUERY_VALUE
                                              for key, value in query.items()):
            return self._refuse(BAD_REQUEST, origin, path, route=declared)
        event = {"type": _functions.WEB_EVENT, "id": _random.token_hex(12), "method": method, "path": path, "query": query,
                 "headers": {name: given[name].strip()[:MAX_HEADER] for name in _PASSED_HEADERS if given.get(name, "").strip()},
                 "body": read, "visitor": local_visitor(),
                 "origin": self.named(origin) if self.allowed(origin) is not None else None}
        try:
            run = self._play(self.root, event, secrets=self._secrets)
        except _functions.FunctionsError as error:
            return self._refuse(UNAVAILABLE, origin, path, route=declared, outcome="crash",
                                logs="\n".join(error.defects) if error.defects else error.message)
        if not run.ok:
            return self._refuse(UNAVAILABLE, origin, path, route=declared, outcome=run.outcome or "crash", logs=run.logs, ms=run.ms)
        wrong = _invalid(run.response)
        if wrong:
            return self._refuse(UNAVAILABLE, origin, path, route=declared, outcome="invalid_response",
                                logs="\n".join(line for line in (run.logs, wrong) if line), ms=run.ms)
        status = run.response["status"]
        return Answer(status, run.response["json"], self._headers(status, origin), run.outcome or "ok", None, run.ms, run.logs,
                      path, declared)


def server(web: LocalWeb, port: int, tell: Callable[[str, Answer, int], None]) -> HTTPServer:
    """An HTTP server bound to this machine only. ``tell(method, answer, ms)`` is called after each request, with
    how long the whole answer took."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_: Any) -> None:         # one line per request, written by the command itself
            pass

        def _one(self) -> None:
            start = time.perf_counter()
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            # Never more than the limit, plus the one byte that says it is passed.
            body = self.rfile.read(min(max(length, 0), MAX_BODY_BYTES + 1)) if length > 0 else b""
            found = web.answer(self.command, self.path, dict(self.headers.items()), body, length)
            sent = b"" if found.status == 204 else json.dumps(found.json, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response_only(found.status)
            names = list(found.headers)
            for name in names[:1] if found.status != 204 else []:
                self.send_header(name, found.headers[name])
            if found.status != 204:
                self.send_header("Content-Length", str(len(sent)))
            for name in names[1:] if found.status != 204 else names:
                self.send_header(name, found.headers[name])
            self.send_header("Date", formatdate(usegmt=True))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(sent)
            self.close_connection = True
            tell(self.command, found, int(round((time.perf_counter() - start) * 1000)))

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _one

    return HTTPServer((HOST, port), Handler)
