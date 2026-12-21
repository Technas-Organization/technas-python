"""Technas Identity: is this name the one on the person's identity document? Asked once per person.

Two doors, the same objects:

``t.identity`` (your server, your secret):

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET

    v = t.identity.start(person="wa:22890000000", declared_name="Kossi Agbeko")
    send_to_the_person(v.url)                       # a Technas link: document photo and live selfie, in the browser

    s = t.identity.status(person="wa:22890000000")
    if s.verified:
        print(s.name, s.since)                      # the name AS WRITTEN ON THE DOCUMENT, and since when

``ctx.identity`` (a hosted WhatsApp bot): the person is the one who wrote, Technas knows them. No ``person``:
the code cannot verify somebody else.

    v = ctx.identity.start(declared_name="Kossi Agbeko", country="TG")
    if v.url:
        return Reply.text("Vérifie ton identité ici :").link("Vérifier", button="Ouvrir", url=v.url)
    s = ctx.identity.status()                       # IdentityStatus: verified, state, name, since

One verification per person and per app: once verified, ``start`` returns it again without a new link. The
answer never carries an image, a document number or a birth date: Technas does not keep them.

States (``IdentityState``): ``OPEN`` (link sent, not opened), ``IN_PROGRESS``, ``VERIFIED``, ``TO_REVIEW`` (the
name is almost the one on the document: a person of your team decides in the Console), ``REJECTED`` (another
name: ``start`` again with the right one), ``EXPIRED``, ``CANCELED``, ``WITHDRAWN`` (erased on request: remove
what carries the name). ``IdentityStatus.state`` is ``None`` when nothing was ever asked.

Paid in Technas credits, at the verdict the provider charges (an abandoned session costs nothing). The
``identity`` service is OFF by default: the Technas Console opens it per environment; for a hosted bot, Technas
opens it account by account. Closed: ``IdentityNotAvailable``.

A share card or a level report can say it: ``Reply.card(…, verifiable=True)`` prints a QR code to a public page
that confirms what the card says and, only when the person is verified, the name read on the document next to an
« Identité vérifiée » seal (see ``Reply.card`` and ``Reply.report``).

The objects and ``ctx.identity`` use the standard library only: they travel with a hosted bot.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

__all__ = ["Identity", "PersonIdentity", "MemoryIdentity", "IdentityStatus", "IdentityVerification",
           "IdentityDocument", "IdentityState", "IdentityError", "IdentityNotAvailable", "IdentityUnavailable",
           "NoCreditsForIdentity", "MAX_DECLARED_NAME"]

MAX_DECLARED_NAME = 200
_PERSON = re.compile(r"^[\w.:@+-]{1,128}$")
_COUNTRY = re.compile(r"^[A-Za-z]{2}$")
_TIMEOUT_S = 20
_USER_AGENT = "technas-python"


class IdentityState(str, Enum):
    """Where a verification stands. It IS its text: ``IdentityState.VERIFIED == "verifiee"``."""

    OPEN = "ouverte"
    IN_PROGRESS = "en_cours"
    VERIFIED = "verifiee"
    TO_REVIEW = "a_revoir"
    REJECTED = "refusee"
    EXPIRED = "expiree"
    CANCELED = "annulee"
    WITHDRAWN = "retiree"

    def __str__(self) -> str:
        return str(self.value)

    @property
    def pending(self) -> bool:
        """The person has a link to open, or is on the provider's page: wait, do not start again."""
        return self in (IdentityState.OPEN, IdentityState.IN_PROGRESS, IdentityState.TO_REVIEW)


# ── Errors (ctx.identity; t.identity raises the AIError of every product) ──────

class IdentityError(Exception):
    """Something Technas refused or could not do. ``code`` is stable, the message says why."""

    code = "identity_error"

    def __init__(self, message: str, code: Optional[str] = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class IdentityNotAvailable(IdentityError):
    """``ctx.identity`` is not offered here: outside a turn of a hosted bot, or not opened for this account."""

    code = "not_available"


class IdentityUnavailable(IdentityError):
    """Technas could not answer for now: try again. Nothing was charged."""

    code = "unavailable"


class NoCreditsForIdentity(IdentityError):
    """The account has too few Technas credits for a verification: nothing was opened."""

    code = "insufficient_credits"


_ERRORS = {"identity_not_available": IdentityNotAvailable, "not_available": IdentityNotAvailable,
           "identity_disabled": IdentityNotAvailable, "live_not_open": IdentityNotAvailable,
           "service_disabled": IdentityNotAvailable, "unauthorized": IdentityNotAvailable,
           "identity_unavailable": IdentityUnavailable, "unavailable": IdentityUnavailable,
           "insufficient_credits": NoCreditsForIdentity}


# ── What Technas answers ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class IdentityDocument:
    #: ``passport``, ``id_card`` or ``driving_license``.
    type: Optional[str]
    #: The issuing country, two letters (``TG``).
    country: Optional[str]


@dataclass(frozen=True)
class IdentityStatus:
    """``verified``, and when it is: ``name`` (as on the document), ``since``, ``document``."""

    verified: bool
    #: ``None``: nothing was ever asked for this person.
    state: Optional[IdentityState]
    verification_id: Optional[str] = None
    #: The name READ on the document (not the one declared). Only when ``verified``.
    name: Optional[str] = None
    since: Optional[datetime] = None
    document: Optional[IdentityDocument] = None
    assurance: Optional[str] = None

    @property
    def pending(self) -> bool:
        """A verification is under way: do not start another one."""
        return self.state is not None and self.state.pending

    @staticmethod
    def parse(raw: Dict[str, Any]) -> "IdentityStatus":
        return IdentityStatus(**_fields(raw))


@dataclass(frozen=True)
class IdentityVerification(IdentityStatus):
    """What ``start`` returns: the status, plus the link to send when there is one."""

    #: The Technas link to send to the person; ``None`` when already verified or being reviewed.
    url: Optional[str] = field(default=None, repr=False)
    expires_at: Optional[datetime] = None

    @staticmethod
    def parse(raw: Dict[str, Any]) -> "IdentityVerification":
        url = raw.get("url") if isinstance(raw.get("url"), str) and raw["url"].startswith("https://") else None
        return IdentityVerification(**_fields(raw), url=url, expires_at=_date(raw.get("expires_at")))


def _date(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _state(value: Any) -> Optional[IdentityState]:
    try:
        return IdentityState(value) if value else None
    except ValueError:
        return None


def _fields(raw: Dict[str, Any]) -> Dict[str, Any]:
    document = raw.get("document") if isinstance(raw.get("document"), dict) else None
    state = _state(raw.get("state"))
    verified = raw.get("verified") is True and state in (None, IdentityState.VERIFIED)
    return {
        "verified": verified,
        "state": state,
        "verification_id": raw.get("verification_id") if isinstance(raw.get("verification_id"), str) else None,
        "name": raw.get("name") if verified and isinstance(raw.get("name"), str) else None,
        "since": _date(raw.get("since")) if verified else None,
        "document": IdentityDocument(document.get("type"), document.get("country")) if document and verified else None,
        "assurance": raw.get("assurance") if verified and isinstance(raw.get("assurance"), str) else None,
    }


# ── The same checks as Technas, before the network ───────────────────────────

def _person(person: Any) -> str:
    if not isinstance(person, str) or not _PERSON.match(person):
        raise IdentityError("person: letters, digits and . : @ + - _ only, 1 to 128 characters", "invalid_request")
    return person


def _start_body(declared_name: Any, return_url: Any, country: Any) -> Dict[str, Any]:
    if not isinstance(declared_name, str) or not 2 <= len(declared_name.strip()) <= MAX_DECLARED_NAME:
        raise IdentityError(f"declared_name: the full name on the document, 2 to {MAX_DECLARED_NAME} characters",
                            "invalid_request")
    body: Dict[str, Any] = {"declared_name": " ".join(declared_name.split())}
    if return_url is not None:
        if not isinstance(return_url, str) or not return_url.startswith("https://") or len(return_url) > 500:
            raise IdentityError("return_url: an https:// address, 500 characters at most", "invalid_request")
        body["return_url"] = return_url
    if country is not None:
        if not isinstance(country, str) or not _COUNTRY.match(country):
            raise IdentityError("country: two letters, for example TG", "invalid_request")
        body["country"] = country.upper()
    return body


# ── t.identity: your server, your secret ─────────────────────────────────────

class Identity:
    """``t.identity``: ``start()`` and ``status()``, one verified name per person. Errors: ``AIError``
    (``identity_not_available``, ``service_disabled``, ``insufficient_credits``…), like every product."""

    def __init__(self, secret: Optional[str] = None, *, base_url: Optional[str] = None, timeout: float = 30.0,
                 http_client: Any = None) -> None:
        from ._ai import DEFAULT_BASE_URL, Transport      # httpx: only on a server, never in a hosted bot
        self._transport = Transport(secret, base_url or DEFAULT_BASE_URL, timeout, http_client)

    def __repr__(self) -> str:
        return f"Identity(base_url={self._transport.base_url!r})"

    def start(self, *, person: str, declared_name: str, return_url: Optional[str] = None,
              country: Optional[str] = None) -> IdentityVerification:
        """Open the verification of ``person`` (or return the one that exists). Send ``url`` to the person.

        ``person``: YOUR identifier for the person (letters, digits and ``. : @ + - _``, 128 at most).
        ``declared_name``: the full name the person says is on the document; the name kept is the one READ on
        the document. ``return_url``: where to send the person afterwards (``https://`` only). ``country``: the
        issuing country, two letters, when you know it (it chooses the provider).
        """
        body = {"person": _person(person), **_start_body(declared_name, return_url, country)}
        return IdentityVerification.parse(self._transport.json("POST", "/v1/identity/verifications", json=body))

    def status(self, *, person: str) -> IdentityStatus:
        """Is the name of ``person`` verified, and since when. ``verified`` is False until then."""
        return IdentityStatus.parse(self._transport.json("GET", "/v1/identity/status",
                                                         params={"person": _person(person)}))

    def close(self) -> None:
        if self._transport._owns_http:
            self._transport.http.close()

    def __enter__(self) -> "Identity":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()


# ── ctx.identity: a hosted bot, the person who wrote ─────────────────────────

_Ask = Callable[[str, Optional[Dict[str, Any]]], Dict[str, Any]]


class PersonIdentity:
    """``ctx.identity``: the identity of the person who wrote. ``start(declared_name)`` and ``status()``.
    Synchronous: no ``await``. In your tests: ``bot.test_identity`` (a ``MemoryIdentity``)."""

    def __init__(self, ask: _Ask) -> None:
        self._ask = ask

    def start(self, declared_name: str, *, country: Optional[str] = None,
              return_url: Optional[str] = None) -> IdentityVerification:
        """Open the verification of this person (or return the one under way, or the verified one).

        ``declared_name``: the full name the person TYPED, as on their document. ``country``: two letters, when
        you know it. Send ``.url`` when there is one; ``None`` means verified already, or being reviewed.
        Charged in the account's Technas credits at the verdict the provider charges.
        """
        return IdentityVerification.parse(self._ask("start", _start_body(declared_name, return_url, country)))

    def status(self) -> IdentityStatus:
        """Is this person's name verified, and since when."""
        return IdentityStatus.parse(self._ask("status", None))

    def __repr__(self) -> str:
        return "PersonIdentity()"


def _over_http(url: str, token: str) -> _Ask:
    """Each call goes to Technas, the token in a header (never in the address)."""

    def ask(action: str, body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        data = json.dumps(body or {}).encode("utf-8")
        request = urllib.request.Request(f"{url.rstrip('/')}/{action}", data=data, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json",
            "User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as answer:
                said = json.loads(answer.read() or b"{}")
                return said if isinstance(said, dict) else {}
        except urllib.error.HTTPError as error:
            try:
                said = json.loads(error.read() or b"{}")
            except ValueError:
                said = {}
            code = str(said.get("code") or said.get("error") or "") if isinstance(said, dict) else ""
            kind = _ERRORS.get(code, IdentityUnavailable if error.code >= 500 else IdentityError)
            message = str(said.get("message") or f"Technas answered {error.code}") if isinstance(said, dict) \
                else f"Technas answered {error.code}"
            raise kind(message, code or None) from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise IdentityUnavailable(f"Technas could not be reached ({type(error).__name__}): try again.") from None

    return ask


def _not_available(action: str, body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    raise IdentityNotAvailable("ctx.identity is not offered here: it exists during a turn of a hosted bot, on an "
                               "account Technas opened to identity verification. In a test, use bot.test_identity.")


def _from_context(access: Any) -> PersonIdentity:
    """What the launcher put on the context: an address and a token for THIS person and THIS turn."""
    if isinstance(access, dict) and isinstance(access.get("url"), str) and isinstance(access.get("jeton"), str):
        return PersonIdentity(_over_http(access["url"], access["jeton"]))
    return PersonIdentity(_not_available)


class MemoryIdentity(PersonIdentity):
    """The same ``ctx.identity``, in memory, for your tests: same refusals, no network, no credits.

    ``started``: the names declared, in order. Move the person along as the provider would:
    ``verify("KPODAR Akossiwa")``, ``review()``, ``reject()``, ``withdraw()``. ``closed = True``: every call
    raises ``IdentityNotAvailable``, as on an account Technas has not opened.
    """

    LINK = "https://pay-api.example.com/identity/v/test-link"

    def __init__(self) -> None:
        super().__init__(self._answer)
        self.started: List[str] = []
        self.closed = False
        self._state: Optional[IdentityState] = None
        self._name: Optional[str] = None
        self._since: Optional[datetime] = None

    def _view(self) -> Dict[str, Any]:
        view: Dict[str, Any] = {"verified": self._state == IdentityState.VERIFIED,
                                "state": self._state.value if self._state else None}
        if self._state is not None:
            view["verification_id"] = "00000000-0000-0000-0000-000000000001"
        if self._state == IdentityState.VERIFIED:
            view.update({"name": self._name, "since": self._since.isoformat() if self._since else None,
                         "document": {"type": "id_card", "country": "TG"}, "assurance": "substantial"})
        return view

    def _answer(self, action: str, body: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        if self.closed:
            _not_available(action, body)
        if action == "start":
            self.started.append(str((body or {}).get("declared_name")))
            if self._state not in (IdentityState.VERIFIED, IdentityState.TO_REVIEW, IdentityState.IN_PROGRESS):
                self._state = IdentityState.OPEN
            link = self.LINK if self._state in (IdentityState.OPEN, IdentityState.IN_PROGRESS) else None
            return {**self._view(), "url": link}
        return self._view()

    def verify(self, name: str, since: Optional[datetime] = None) -> None:
        self._state, self._name = IdentityState.VERIFIED, name
        self._since = since or datetime.now(timezone.utc)

    def review(self) -> None:
        self._state = IdentityState.TO_REVIEW

    def reject(self) -> None:
        self._state, self._name, self._since = IdentityState.REJECTED, None, None

    def withdraw(self) -> None:
        self._state, self._name, self._since = IdentityState.WITHDRAWN, None, None

    def clear(self) -> None:
        self.started.clear()
        self._state = self._name = self._since = None
        self.closed = False

    def __repr__(self) -> str:
        return f"MemoryIdentity({self._state.value if self._state else 'none'})"
