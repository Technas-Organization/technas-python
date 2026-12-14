"""``technas run . --web``: the web app of a folder, served on THIS machine. Standard library only.

It answers as Technas does in production, without calling the code when it can answer alone: an
unknown address (404), a known one under another method (405), a body that is too heavy (413) or is
not JSON (400), a preflight (204, with the CORS headers when the origin is allowed). Everything else
is played by the code of the folder, read again at each request. Not part of the public API.
"""

from __future__ import annotations

import json
import secrets as _random
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple
from urllib.parse import parse_qsl, unquote, urlsplit

from . import functions as _functions

#: Where the app is served: this machine only, never the network around it.
HOST = "127.0.0.1"
DEFAULT_PORT = 8787
#: Seconds a browser may keep the answer to a preflight.
PREFLIGHT_MAX_AGE = 600
#: The visitor every local request carries (in production: one opaque text per visitor and per day).
LOCAL_VISITOR = "v_local"
MAX_BODY_BYTES = _functions.MAX_WEB_BODY_BYTES
MAX_RESPONSE_BYTES = 64 * 1024
_PASSED_HEADERS = ("accept-language", "content-type", "user-agent")
_WITH_BODY = ("POST", "PUT", "PATCH")
_HEADERS = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff"}

#: What the server answers by itself: (status, error, message for the visitor).
NOT_FOUND = (404, "not_found", "This address does not exist.")
NOT_ALLOWED = (405, "method_not_allowed", "This address does not answer this method.")
TOO_LARGE = (413, "payload_too_large", "The body is too large: 16 KB at most.")
NOT_JSON = (400, "bad_request", "The body is not valid JSON: send an object or a list.")
UNAVAILABLE = (502, "unavailable", "The app could not answer.")


@dataclass(frozen=True)
class Answer:
    """What one request receives, and what the terminal says about it."""

    status: int
    #: The JSON sent (``None`` with 204: nothing is sent).
    json: Any = None
    headers: Dict[str, str] = field(default_factory=dict)
    #: ``ok`` (the code answered), ``refused`` (answered without the code), ``preflight``, or why the code failed:
    #: ``crash``, ``timeout``, ``invalid_response``.
    outcome: str = "ok"
    #: One short sentence for the developer, when the server answered alone or the code failed.
    note: str = ""
    ms: Optional[int] = None
    logs: str = ""


def _matches(declared: str, path: str) -> bool:
    wanted, asked = declared.split("/")[1:], path.split("/")[1:]
    return path.startswith("/") and len(wanted) == len(asked) and all(
        (bool(given) if part.startswith("{") else given == part) for part, given in zip(wanted, asked))


def _invalid(response: Any) -> Optional[str]:
    """Why Technas would refuse this answer of the code, or ``None``."""
    if not isinstance(response, dict):
        return "the code did not return {\"status\": …, \"json\": …}: return a Json from the route"
    status = response.get("status")
    if isinstance(status, bool) or not isinstance(status, int) or not 200 <= status <= 599 or status in (204, 304):
        return f"status is a whole number from 200 to 599, except 204 and 304 (got {status!r})"
    if "json" not in response:
        return "the answer has no `json` (null is allowed)"
    extra = sorted(key for key in response if key not in ("status", "json"))
    if extra:
        return f"the answer carries `{extra[0]}`: a web answer is a status and JSON, nothing else"
    try:
        size = len(json.dumps(response["json"], ensure_ascii=False).encode("utf-8"))
    except (TypeError, ValueError):
        return "`json` is not JSON"
    if size > MAX_RESPONSE_BYTES:
        return f"the answer weighs {size:,} bytes as JSON, {MAX_RESPONSE_BYTES:,} at most"
    return None


class LocalWeb:
    """The web app of a folder, answered as Technas answers it."""

    def __init__(self, root: Path, manifest: Mapping[str, Any], *, secrets: Optional[Mapping[str, str]] = None,
                 play: Optional[Callable[..., Any]] = None) -> None:
        web = manifest.get("web") or {}
        self.root = root
        self.name = str(manifest.get("nom") or "")
        self.routes: List[Tuple[str, str]] = [(str(r["method"]), str(r["path"])) for r in web.get("routes") or []]
        self.origins: List[str] = [str(origin) for origin in web.get("origines") or []]
        self._secrets = dict(secrets or {})
        self._play = play or _functions.run_local

    def allowed(self, origin: Optional[str]) -> Optional[str]:
        """What ``Access-Control-Allow-Origin`` says for this origin, or ``None`` when it says nothing."""
        if self.origins == ["*"]:
            return "*"
        return origin if origin and origin in self.origins else None

    def _cors(self, origin: Optional[str], preflight: bool = False) -> Dict[str, str]:
        headers = {"Vary": "Origin"}
        allowed = self.allowed(origin)
        if allowed is not None:
            headers["Access-Control-Allow-Origin"] = allowed
            if preflight:
                declared = {method for method, _ in self.routes}
                headers["Access-Control-Allow-Methods"] = ", ".join(m for m in _functions.WEB_METHODS if m in declared)
                headers["Access-Control-Allow-Headers"] = "content-type"
                headers["Access-Control-Max-Age"] = str(PREFLIGHT_MAX_AGE)
        return headers

    def _refuse(self, refusal: Tuple[int, str, str], origin: Optional[str], note: str, outcome: str = "refused",
                logs: str = "", ms: Optional[int] = None) -> Answer:
        status, error, message = refusal
        return Answer(status, {"error": error, "message": message}, {**_HEADERS, **self._cors(origin)}, outcome, note, ms, logs)

    def answer(self, method: str, target: str, headers: Optional[Mapping[str, str]] = None, body: bytes = b"",
               length: Optional[int] = None) -> Answer:
        """One request, from its first line to its answer. ``length``: what Content-Length announced."""
        given = {str(key).lower(): str(value) for key, value in (headers or {}).items()}
        origin = given.get("origin") or None
        parts = urlsplit(target)
        path = unquote(parts.path) or "/"
        if method == "OPTIONS":
            # A preflight never reaches the code. Without the CORS headers, the browser stops there.
            allowed = self.allowed(origin) is not None
            cors = self._cors(origin, preflight=True)
            return Answer(204, None, {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", **cors}, "preflight",
                          "preflight, origin allowed" if allowed else
                          f"preflight refused: {origin or 'no origin'} is not in origins, the browser will block the request")
        there = [declared_method for declared_method, declared in self.routes if _matches(declared, path)]
        if method not in there:
            if there:
                return self._refuse(NOT_ALLOWED, origin, f"this address answers {', '.join(there)}, not {method}")
            return self._refuse(NOT_FOUND, origin, "no route for this address")
        if max(len(body), length or 0) > MAX_BODY_BYTES:
            return self._refuse(TOO_LARGE, origin, f"the body weighs more than {MAX_BODY_BYTES // 1024} KB")
        read: Any = None
        if method in _WITH_BODY and body.strip():
            try:
                read = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, ValueError):
                return self._refuse(NOT_JSON, origin, "the body is not JSON")
            if read is not None and not isinstance(read, (dict, list)):
                return self._refuse(NOT_JSON, origin, "the body is JSON, but neither an object nor a list")
        event = {"type": _functions.WEB_EVENT, "id": _random.token_hex(8), "method": method, "path": path,
                 "query": dict(parse_qsl(parts.query, keep_blank_values=True)),
                 "headers": {name: given[name] for name in _PASSED_HEADERS if name in given},
                 "body": read, "visitor": LOCAL_VISITOR, "origin": origin if self.allowed(origin) is not None else None}
        try:
            run = self._play(self.root, event, secrets=self._secrets)
        except _functions.FunctionsError as error:      # the folder does not load any more: said, and the server stays up
            return self._refuse(UNAVAILABLE, origin, error.message, "crash",
                                "\n".join(error.defects) if error.defects else "")
        if not run.ok:
            return self._refuse(UNAVAILABLE, origin, "the code failed: in production the visitor receives this 502",
                                run.outcome or "crash", run.logs, run.ms)
        wrong = _invalid(run.response)
        if wrong:
            return self._refuse(UNAVAILABLE, origin, wrong, "invalid_response", run.logs, run.ms)
        return Answer(run.response["status"], run.response["json"], {**_HEADERS, **self._cors(origin)}, "ok", "", run.ms, run.logs)


def server(web: LocalWeb, port: int, tell: Callable[[str, str, Answer], None]) -> HTTPServer:
    """An HTTP server bound to this machine only. ``tell(method, target, answer)`` is called after each request."""

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "technas-local", ""

        def log_message(self, *_: Any) -> None:         # one line per request, written by the command itself
            pass

        def _one(self) -> None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            # Never more than the limit, plus the one byte that says it is passed.
            body = self.rfile.read(min(max(length, 0), MAX_BODY_BYTES + 1)) if length > 0 else b""
            found = web.answer(self.command, self.path, dict(self.headers.items()), body, length)
            sent = b"" if found.json is None and found.status == 204 else json.dumps(found.json, ensure_ascii=False).encode("utf-8")
            self.send_response(found.status)
            for name, value in found.headers.items():
                self.send_header(name, value)
            self.send_header("Content-Length", str(len(sent)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(sent)
            self.close_connection = True
            tell(self.command, self.path, found)

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_HEAD = _one

    return HTTPServer((HOST, port), Handler)
