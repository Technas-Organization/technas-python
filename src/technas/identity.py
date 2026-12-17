"""``t.identity``: is this name the one on the person's identity document? Asked once per person.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET

    v = t.identity.start(person="wa:22890000000", declared_name="Kossi Agbeko")
    send_to_the_person(v.url)                       # a Technas link: document photo and live selfie, in the browser

    s = t.identity.status(person="wa:22890000000")
    if s.verified:
        print(s.name, s.since)                      # the name AS WRITTEN ON THE DOCUMENT, and since when

One verification per person and per app: once verified, ``start`` returns it again without a new
link, and every later certificate or card reuses ``status``. The answer never carries an image, a
document number or a birth date: Technas does not keep them.

``person`` is your own identifier for the person (letters, digits and ``. : @ + - _``, 128 at most).
States: ``State.OPEN`` (link sent, not opened), ``State.IN_PROGRESS``, ``State.VERIFIED``,
``State.TO_REVIEW`` (the name is almost the one on the document: a person of your team decides in the
console), ``State.REJECTED`` (another name: ``start`` again with the right one), ``State.EXPIRED``,
``State.CANCELED``, ``State.WITHDRAWN`` (erased on request: remove what carries the name).

Server side only. Test keys only for now: a live key gets ``live_not_open``. This module needs
neither ``technas-pay`` nor ``technas-accounts``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional

import httpx

from ._ai import DEFAULT_BASE_URL, AIError, Transport, refuse

__all__ = ["Identity", "IdentityStatus", "IdentityVerification", "IdentityDocument", "State", "AIError"]

_PERSON = re.compile(r"^[\w.:@+-]{1,128}$")


class State(str, Enum):
    """Where a verification stands. It IS its text: ``State.VERIFIED == "verifiee"``."""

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
    state: Optional[State]
    verification_id: Optional[str] = None
    name: Optional[str] = None
    since: Optional[datetime] = None
    document: Optional[IdentityDocument] = None
    assurance: Optional[str] = None

    @staticmethod
    def parse(raw: Dict[str, Any]) -> "IdentityStatus":
        return IdentityStatus(**_fields(raw))


@dataclass(frozen=True)
class IdentityVerification(IdentityStatus):
    """What ``start`` returns: the status, plus the link to send when there is one."""

    #: The Technas link to send to the person; ``None`` when already verified or being reviewed.
    url: Optional[str] = None
    expires_at: Optional[datetime] = None

    @staticmethod
    def parse(raw: Dict[str, Any]) -> "IdentityVerification":
        return IdentityVerification(**_fields(raw), url=raw.get("url") or None, expires_at=_date(raw.get("expires_at")))


def _date(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _state(value: Any) -> Optional[State]:
    try:
        return State(value) if value else None
    except ValueError:
        return None


def _fields(raw: Dict[str, Any]) -> Dict[str, Any]:
    document = raw.get("document") if isinstance(raw.get("document"), dict) else None
    return {
        "verified": raw.get("verified") is True,
        "state": _state(raw.get("state")),
        "verification_id": raw.get("verification_id"),
        "name": raw.get("name"),
        "since": _date(raw.get("since")),
        "document": IdentityDocument(document.get("type"), document.get("country")) if document else None,
        "assurance": raw.get("assurance"),
    }


def _person(person: Any) -> str:
    if not isinstance(person, str) or not _PERSON.match(person):
        raise refuse("person", "letters, digits and . : @ + - _ only, 1 to 128 characters")
    return person


class Identity:
    """``start()`` and ``status()``: one verified name per person."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        self._transport = Transport(secret, base_url, timeout, http_client)

    def __repr__(self) -> str:
        return f"Identity(base_url={self._transport.base_url!r})"

    def start(self, *, person: str, declared_name: str, return_url: Optional[str] = None,
              country: Optional[str] = None) -> IdentityVerification:
        """Open the verification of ``person`` (or return the one that exists). Send ``url`` to the person.

        ``declared_name``: the full name the person says is on the document; the name kept is the one
        READ on the document. ``return_url``: where to send the person afterwards (``https://`` only,
        for example ``https://wa.me/<your number>``). ``country``: the expected issuing country, two
        letters, when you know it.
        """
        body: Dict[str, Any] = {"person": _person(person)}
        if not isinstance(declared_name, str) or not 2 <= len(declared_name.strip()) <= 200:
            raise refuse("declared_name", "2 to 200 characters")
        body["declared_name"] = declared_name.strip()
        if return_url is not None:
            if not isinstance(return_url, str) or not return_url.startswith("https://") or len(return_url) > 500:
                raise refuse("return_url", "an https:// address, 500 characters at most")
            body["return_url"] = return_url
        if country is not None:
            if not isinstance(country, str) or not re.fullmatch(r"[A-Za-z]{2}", country):
                raise refuse("country", "two letters, for example TG")
            body["country"] = country.upper()
        return IdentityVerification.parse(self._transport.json("POST", "/v1/identity/verifications", json=body))

    def status(self, *, person: str) -> IdentityStatus:
        """Is the name of ``person`` verified, and since when. ``verified`` is False until then."""
        data = self._transport.json("GET", "/v1/identity/status", params={"person": _person(person)})
        return IdentityStatus.parse(data)

    def close(self) -> None:
        self._transport.close()

    def __enter__(self) -> "Identity":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
