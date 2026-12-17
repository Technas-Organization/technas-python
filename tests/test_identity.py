"""``t.identity``: exact routes, the key, the bodies checked before any call, and the answers read."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, List

import httpx
import pytest

from technas import Technas
from technas.identity import AIError, Identity, IdentityDocument, IdentityStatus, IdentityVerification, State

SECRET = "tps_test_pk_demo12345678.whsec_demo"


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_start_posts_the_body_with_the_key_and_reads_the_link():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(201, json={
        "verified": False, "state": "ouverte", "verification_id": "v1",
        "url": "https://pay-api.technas.fr/identity/v/abc", "expires_at": "2026-12-18T10:00:00Z"}), seen)
    v = t.identity.start(person="wa:22890000000", declared_name="  Kossi Agbeko ", return_url="https://wa.me/228",
                         country="tg")
    assert isinstance(v, IdentityVerification)
    assert (v.verified, v.state, v.url) == (False, State.OPEN, "https://pay-api.technas.fr/identity/v/abc")
    assert v.expires_at == datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)
    r = seen[0]
    assert (r.method, r.url.path) == ("POST", "/v1/identity/verifications")
    assert r.url.host == "pay-api.technas.fr"
    assert r.headers["authorization"] == "Bearer pk_demo12345678"
    assert json.loads(r.content) == {"person": "wa:22890000000", "declared_name": "Kossi Agbeko",
                                     "return_url": "https://wa.me/228", "country": "TG"}


def test_start_when_already_verified_gives_no_link():
    t = _client(lambda _r: httpx.Response(201, json={
        "verified": True, "state": "verifiee", "name": "AGBEKO KOSSI", "since": "2026-12-18T10:02:00Z",
        "document": {"type": "passport", "country": "TG"}, "url": None, "expires_at": None}), [])
    v = t.identity.start(person="p1", declared_name="Kossi Agbeko")
    assert v.verified and v.url is None and v.name == "AGBEKO KOSSI"


def test_status_reads_name_since_and_document():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={
        "verified": True, "state": "verifiee", "verification_id": "v1", "name": "AGBEKO KOSSI MAWULI",
        "since": "2026-12-18T10:02:00Z", "document": {"type": "passport", "country": "TG"},
        "assurance": "substantial"}), seen)
    s = t.identity.status(person="wa:22890000000")
    assert isinstance(s, IdentityStatus)
    assert s == IdentityStatus(verified=True, state=State.VERIFIED, verification_id="v1", name="AGBEKO KOSSI MAWULI",
                               since=datetime(2026, 12, 18, 10, 2, tzinfo=timezone.utc),
                               document=IdentityDocument("passport", "TG"), assurance="substantial")
    assert (seen[0].method, seen[0].url.path, dict(seen[0].url.params)) == (
        "GET", "/v1/identity/status", {"person": "wa:22890000000"})


def test_status_never_verified():
    t = _client(lambda _r: httpx.Response(200, json={"verified": False, "state": None}), [])
    s = t.identity.status(person="p1")
    assert (s.verified, s.state, s.name, s.since) == (False, None, None, None)


def test_an_unknown_state_is_read_as_none_not_a_crash():
    t = _client(lambda _r: httpx.Response(200, json={"verified": False, "state": "nouvel_etat"}), [])
    assert t.identity.status(person="p1").state is None


@pytest.mark.parametrize("kwargs, field", [
    ({"person": "", "declared_name": "Kossi Agbeko"}, "person"),
    ({"person": "a b", "declared_name": "Kossi Agbeko"}, "person"),
    ({"person": "x" * 129, "declared_name": "Kossi Agbeko"}, "person"),
    ({"person": "p", "declared_name": "K"}, "declared_name"),
    ({"person": "p", "declared_name": "K" * 201}, "declared_name"),
    ({"person": "p", "declared_name": "Kossi Agbeko", "return_url": "http://x"}, "return_url"),
    ({"person": "p", "declared_name": "Kossi Agbeko", "country": "TGO"}, "country"),
])
def test_a_wrong_request_is_refused_before_any_call(kwargs, field):
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(500), seen)
    with pytest.raises(AIError) as e:
        t.identity.start(**kwargs)
    assert e.value.code == "invalid_request" and field in str(e.value.errors)
    assert seen == []


@pytest.mark.parametrize("status, code", [(503, "identity_disabled"), (403, "live_not_open"), (401, "invalid_api_key")])
def test_server_refusals_keep_their_code(status, code):
    t = _client(lambda _r: httpx.Response(status, json={"code": code, "message": "x"}), [])
    with pytest.raises(AIError) as e:
        t.identity.status(person="p1")
    assert (e.value.code, e.value.status) == (code, status)


def test_a_malformed_secret_is_refused_without_quoting_it():
    with pytest.raises(AIError) as e:
        Identity("pas-un-secret", http_client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))).status(person="p")
    assert e.value.code == "invalid_secret" and "pas-un-secret" not in str(e.value)


def test_state_is_its_text():
    assert State.VERIFIED == "verifiee" and str(State.TO_REVIEW) == "a_revoir"
