"""BeautyGo behind your own screens: a client of Technas' partner door.

Every call goes to Technas (``https://pay-api.technas.fr``) with your Console
secret and, for a signed-in person, her Technas Accounts access token. Nothing
reaches BeautyGo directly, and nothing is decided here: prices, quotas, pauses
and deposits stay on the server. All journeys are in PREVIEW: the routes are
specified, not open yet (a call answers ``not_found``).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, Mapping, Optional, Union
from urllib.parse import quote

import httpx

from ._beautygo_routes import BEAUTYGO_ROUTES

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SIGNATURE_HEADER = "x-technas-beautygo-signature"
_VERSION = "0.2.0"
_SECRET_RE = re.compile(r"tps_(live|test)_([^.\s]+)\.([^.\s]+)")
_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,128}")
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
_CODE_RE = re.compile(r"\d{6}")
_UNSAFE_PATH_RE = re.compile(r"\.\.|//|%2[fe]|%5c|\\|[\x00-\x1f\x7f]|[?#]", re.I)
_PARAM_RE = re.compile(r"\{[^{}]+\}")
_TOLERANCE_S = 300
_VENUES = ("home", "salon", "provider_home")
_RAILS = ("card", "mobile_money")


class TechnasError(Exception):
    """``code`` is stable; ``status`` is the HTTP status when the server answered."""

    def __init__(self, code: str, message: str, status: Optional[int] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _invalid(message: str) -> TechnasError:
    return TechnasError("invalid_request", message)


def _id(value: Any, name: str = "id") -> str:
    if not isinstance(value, str) or not _ID_RE.fullmatch(value):
        raise _invalid(f"{name}: invalid identifier")
    return value


def _instant(value: Any, name: str) -> str:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise _invalid(f"{name}: a datetime with its time zone")
        return value.isoformat()
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            parsed = None
        if parsed is not None and parsed.tzinfo is not None:
            return value
    raise _invalid(f"{name}: an ISO 8601 instant with its offset")


def _https(value: Any, name: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"https://[^\s/]+(/\S*)?", value):
        raise _invalid(f"{name}: an https URL")
    return value


def _pattern(template: str) -> "re.Pattern[str]":
    parts = []
    for segment in template.split("/")[1:]:
        if re.fullmatch(r"\{[^{}]+\+\}", segment):
            parts.append(".+")
        else:
            parts.append("[^/]+".join(re.escape(x) for x in _PARAM_RE.split(segment)))
    return re.compile("/" + "/".join(parts))


_ROUTES = tuple(
    (template, frozenset(methods.split(" ")), "{" not in template, _pattern(template))
    for template, methods in BEAUTYGO_ROUTES
)


def route_for(method: Any, path: Any) -> Optional[str]:
    """The catalogue route a call would use, or ``None``. A literal route wins
    over a route with parameters. The server holds the same closed list."""
    verb = str(method or "").upper()
    if not isinstance(path, str) or _UNSAFE_PATH_RE.search(path):
        return None
    clean = path[:-1] if len(path) > 1 and path.endswith("/") else path
    candidates = [r for r in _ROUTES if verb in r[1]]
    for template, _, literal, _p in candidates:
        if literal and template == clean:
            return template
    for template, _, literal, pattern in candidates:
        if not literal and pattern.fullmatch(clean):
            return template
    return None


class _Api:
    """The account's own BeautyGo API: the routes the BeautyGo apps call,
    bodies and answers as they are. Needs ``scope == "account"``."""

    def __init__(self, mine: Callable[..., Any]) -> None:
        self._mine = mine

    def request(self, method: str, path: str, *, query: Optional[Mapping[str, Any]] = None, body: Any = None) -> Any:
        verb = str(method or "").upper()
        if route_for(verb, path) is None:
            raise _invalid(f"{verb} {path}: not in the BeautyGo route catalogue (see BEAUTYGO_ROUTES)")
        if body is not None and (verb == "GET" or not isinstance(body, (dict, list))):
            raise _invalid("body: a JSON object or array, never with GET")
        clean = path[:-1] if len(path) > 1 and path.endswith("/") else path
        return self._mine(verb, f"/api{clean}", query=query, body=body)

    def get(self, path: str, query: Optional[Mapping[str, Any]] = None) -> Any:
        return self.request("GET", path, query=query)

    def post(self, path: str, body: Any = None, query: Optional[Mapping[str, Any]] = None) -> Any:
        return self.request("POST", path, query=query, body={} if body is None else body)

    def put(self, path: str, body: Any = None, query: Optional[Mapping[str, Any]] = None) -> Any:
        return self.request("PUT", path, query=query, body={} if body is None else body)

    def patch(self, path: str, body: Any = None, query: Optional[Mapping[str, Any]] = None) -> Any:
        return self.request("PATCH", path, query=query, body={} if body is None else body)

    def delete(self, path: str, query: Optional[Mapping[str, Any]] = None) -> Any:
        return self.request("DELETE", path, query=query)


def _profile(raw: Mapping[str, Any]) -> Dict[str, Any]:
    return {
        "id": raw.get("id"), "name": raw.get("name"), "email": raw.get("email"),
        "phone": raw.get("phone"), "locale": raw.get("locale"), "created": bool(raw.get("created")),
        "role": "provider" if raw.get("role") == "provider" else "client",
        "scope": "account" if raw.get("scope") == "account" else "app",
    }


class _Me:
    def __init__(self, mine: Callable[..., Any]) -> None:
        self._mine = mine

    def get(self) -> Dict[str, Any]:
        return _profile(self._mine("GET", "/me"))

    def update(self, *, name: Optional[str] = None, locale: Optional[str] = None) -> Dict[str, Any]:
        body = {k: str(v) for k, v in (("name", name), ("locale", locale)) if v is not None}
        if not body:
            raise _invalid("update: give name or locale")
        return _profile(self._mine("PATCH", "/me", body=body))

    def unlink(self) -> bool:
        """Removes the link between your app and the account. The account stays."""
        self._mine("DELETE", "/me")
        return True


class _Link:
    """Consent for an account that existed before your app: BeautyGo e-mails a
    one-time code; the person types it in YOUR interface."""

    def __init__(self, mine: Callable[..., Any]) -> None:
        self._mine = mine

    def request(self) -> Dict[str, Any]:
        raw = self._mine("POST", "/link", body={}) or {}
        return {"sent": bool(raw.get("sent")), "channel": raw.get("channel") or "email"}

    def confirm(self, code: str) -> Dict[str, Any]:
        if not isinstance(code, str) or not _CODE_RE.fullmatch(code):
            raise _invalid("code: the 6 digits received by e-mail")
        return _profile(self._mine("POST", "/link/confirm", body={"code": code}))


class _Bookings:
    def __init__(self, mine: Callable[..., Any]) -> None:
        self._mine = mine

    def create(self, *, provider_id: str, service_id: str, start_at: Union[str, datetime],
               venue: Optional[str] = None, address_id: Optional[str] = None, notes: Optional[str] = None,
               promo_code: Optional[str] = None, idempotency_key: Optional[str] = None) -> Any:
        if venue is not None and venue not in _VENUES:
            raise _invalid(f"venue: one of {', '.join(_VENUES)}")
        if notes is not None and len(str(notes)) > 1000:
            raise _invalid("notes: 1000 characters at most")
        body: Dict[str, Any] = {"provider_id": _id(provider_id, "provider_id"),
                                "service_id": _id(service_id, "service_id"),
                                "start_at": _instant(start_at, "start_at")}
        if venue is not None:
            body["venue"] = venue
        if address_id is not None:
            body["address_id"] = _id(address_id, "address_id")
        if notes is not None:
            body["notes"] = str(notes)
        if promo_code is not None:
            body["promo_code"] = str(promo_code)
        # One key per attempt: sending the same call again never books twice.
        key = str(uuid.uuid4()) if idempotency_key is None else _id(idempotency_key, "idempotency_key")
        return self._mine("POST", "/bookings", body=body, idempotency_key=key)

    def list(self, *, status: Optional[str] = None, limit: Optional[int] = None, cursor: Optional[str] = None) -> Any:
        if status is not None and status not in ("upcoming", "past", "cancelled"):
            raise _invalid("status: upcoming, past or cancelled")
        if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 50):
            raise _invalid("limit: between 1 and 50")
        return self._mine("GET", "/bookings", query={"status": status, "limit": limit, "cursor": cursor})

    def get(self, booking_id: str) -> Any:
        return self._mine("GET", f"/bookings/{_id(booking_id, 'booking_id')}")

    def cancel(self, booking_id: str, *, reason: Optional[str] = None) -> Any:
        return self._mine("POST", f"/bookings/{_id(booking_id, 'booking_id')}/cancel",
                          body={"reason": str(reason)} if reason else {})

    def reschedule(self, booking_id: str, *, start_at: Union[str, datetime]) -> Any:
        return self._mine("POST", f"/bookings/{_id(booking_id, 'booking_id')}/reschedule",
                          body={"start_at": _instant(start_at, "start_at")})

    def pay_deposit(self, booking_id: str, *, return_url: str, cancel_url: Optional[str] = None,
                    rail: Optional[str] = None) -> Any:
        """The page where she pays the deposit, then comes back to YOUR site.
        The deposit is paid once BeautyGo says so, never on the return alone."""
        if rail is not None and rail not in _RAILS:
            raise _invalid(f"rail: one of {', '.join(_RAILS)}")
        body = {"return_url": _https(return_url, "return_url")}
        if cancel_url is not None:
            body["cancel_url"] = _https(cancel_url, "cancel_url")
        if rail is not None:
            body["rail"] = rail
        return self._mine("POST", f"/bookings/{_id(booking_id, 'booking_id')}/deposit", body=body)


class BeautygoSession:
    """Everything one signed-in person does: a client, a professional or a salon."""

    def __init__(self, mine: Callable[..., Any]) -> None:
        self.me = _Me(mine)
        self.link = _Link(mine)
        self.bookings = _Bookings(mine)
        self.api = _Api(mine)


class Beautygo:
    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL,
                 client: Optional[httpx.Client] = None, now: Callable[[], float] = time.time) -> None:
        self._secret = secret
        self._base_url = base_url.rstrip("/")
        self._client = client
        self._now = now
        self._parsed: Optional[Dict[str, str]] = None

    def _keys(self) -> Dict[str, str]:
        # Read at the first call: importing without environment variables breaks nothing.
        if self._parsed is None:
            match = _SECRET_RE.fullmatch(self._secret or os.getenv("TECHNAS_SECRET", ""))
            if not match:
                raise TechnasError("missing_secret", "TECHNAS_SECRET: the secret from the Technas Console (tps_live_… or tps_test_…)")
            self._parsed = {"mode": match.group(1), "api_key": match.group(2), "webhook_secret": match.group(3)}
        return self._parsed

    @property
    def test_mode(self) -> bool:
        return self._keys()["mode"] == "test"

    def _call(self, method: str, path: str, *, query: Optional[Mapping[str, Any]] = None, body: Any = None,
              user_token: Optional[str] = None, idempotency_key: Optional[str] = None) -> Any:
        headers = {"Authorization": f"Bearer {self._keys()['api_key']}",
                   "User-Agent": f"technas-python/{_VERSION} beautygo"}
        if user_token:
            headers["X-Technas-User-Token"] = user_token
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        params = {k: str(v) for k, v in (query or {}).items() if v is not None and v != ""}
        client = self._client or httpx.Client(timeout=15.0)
        try:
            response = client.request(method, f"{self._base_url}/v1/beautygo{quote(path, safe='/:@!$&()*+,;=-._~')}",
                                      params=params or None, headers=headers,
                                      json=body if body is not None else None)
        except httpx.HTTPError:
            raise TechnasError("unavailable", "Technas could not be reached") from None
        finally:
            if self._client is None:
                client.close()
        try:
            data = response.json() if response.content else None
        except ValueError:
            data = None
        if response.status_code >= 400:
            answer = data if isinstance(data, dict) else {}
            raise TechnasError(str(answer.get("code") or ("unavailable" if response.status_code >= 500 else "request_refused")),
                               str(answer.get("message") or f"HTTP {response.status_code}"), response.status_code)
        return data

    def as_user(self, user_token: str) -> BeautygoSession:
        """``user_token``: the access token YOUR app received from Technas Accounts."""
        if not isinstance(user_token, str) or not _TOKEN_RE.fullmatch(user_token):
            raise _invalid("as_user(user_token): the access token your app received from Technas Accounts")
        return BeautygoSession(lambda method, path, **kw: self._call(method, path, user_token=user_token, **kw))

    def verify_webhook(self, raw_body: Union[str, bytes], signature_header: Optional[str]) -> Dict[str, Any]:
        """Checks the signature on the RAW body and gives the event back.
        Never trust a body you did not verify."""
        def refused(message: str) -> TechnasError:
            return TechnasError("invalid_signature", message)

        if isinstance(raw_body, bytes):
            try:
                raw_body = raw_body.decode("utf-8")
            except UnicodeDecodeError:
                raise refused("Body is not UTF-8") from None
        if not isinstance(raw_body, str):
            raise refused("Pass the raw body: a parsed body cannot be verified")
        match = re.fullmatch(r"t=(\d+),s=([0-9a-fA-F]+)", signature_header or "")
        if not match:
            raise refused("Signature missing or malformed")
        if abs(self._now() - int(match.group(1))) > _TOLERANCE_S:
            raise refused("Signature too old")
        expected = hmac.new(self._keys()["webhook_secret"].encode(), f"{match.group(1)}.{raw_body}".encode(),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, match.group(2).lower()):
            raise refused("Signature does not match")
        try:
            event = json.loads(raw_body)
        except ValueError:
            raise refused("Body is not JSON") from None
        return {"id": event.get("id"), "type": event.get("type"), "created_at": event.get("created_at"),
                "data": event.get("data") or {}}
