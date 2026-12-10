"""technas.beautygo: every journey speaks to its own route with the right
identity, and refuses a malformed call before anything leaves."""
import hashlib
import hmac
import json

import httpx
import pytest

from technas import Technas
from technas.beautygo import BEAUTYGO_ROUTES, Beautygo, TechnasError, route_for

SECRET = "tps_test_pk_demo12345678.whsec_demo"
USER = "aaa.bbb.ccc"


def client(routes=None):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = (routes or {}).get(f"{request.method} {request.url.path}", (404, {"code": "not_found", "message": "Not found"}))
        status, body = answer if isinstance(answer, tuple) else (200, answer)
        return httpx.Response(status, json=body) if body is not None else httpx.Response(status)

    beautygo = Beautygo(SECRET, client=httpx.Client(transport=httpx.MockTransport(handler)))
    return beautygo, seen


def refused(run, code="invalid_request"):
    with pytest.raises(TechnasError) as error:
        run()
    assert error.value.code == code


def body(request):
    return json.loads(request.content) if request.content else None


def test_the_secret_is_parsed_and_wanted():
    assert Beautygo(SECRET).test_mode is True
    assert Beautygo("tps_live_a.b").test_mode is False
    refused(lambda: Beautygo("nope").test_mode, "missing_secret")


def test_as_user_wants_a_token_and_every_call_carries_it():
    beautygo, seen = client({"GET /v1/beautygo/me": {"id": "u1", "email": "awa@example.com", "created": True, "role": "admin", "scope": "all"}})
    for bad in ("", "not a token", None, 3):
        refused(lambda bad=bad: beautygo.as_user(bad))
    me = beautygo.as_user(USER).me.get()
    assert me == {"id": "u1", "name": None, "email": "awa@example.com", "phone": None, "locale": None,
                  "created": True, "role": "client", "scope": "app"}
    assert seen[0].headers["X-Technas-User-Token"] == USER
    assert seen[0].headers["Authorization"] == "Bearer pk_demo12345678"


def test_update_and_unlink():
    beautygo, seen = client({"PATCH /v1/beautygo/me": {"id": "u1", "name": "Awa"}, "DELETE /v1/beautygo/me": (204, None)})
    session = beautygo.as_user(USER)
    refused(lambda: session.me.update())
    assert session.me.update(name="Awa")["name"] == "Awa"
    assert body(seen[0]) == {"name": "Awa"}
    assert session.me.unlink() is True
    assert seen[1].method == "DELETE" and body(seen[1]) is None


def test_link_by_code():
    beautygo, seen = client({"POST /v1/beautygo/link": (202, {"sent": True, "channel": "email"}),
                             "POST /v1/beautygo/link/confirm": {"id": "u9", "role": "provider", "scope": "account"}})
    session = beautygo.as_user(USER)
    assert session.link.request() == {"sent": True, "channel": "email"}
    for bad in (None, "", "12345", "1234567", "12a456", 123456, "123456\n"):
        refused(lambda bad=bad: session.link.confirm(bad))
    assert len(seen) == 1
    me = session.link.confirm("123456")
    assert (me["role"], me["scope"]) == ("provider", "account")
    assert body(seen[1]) == {"code": "123456"}


def test_booking_create_sends_the_contract_with_one_key_per_attempt():
    beautygo, seen = client({"POST /v1/beautygo/bookings": (201, {"id": "bk_1"})})
    bookings = beautygo.as_user(USER).bookings
    refused(lambda: bookings.create(provider_id="a/b", service_id="s1", start_at="2027-01-12T10:00:00+01:00"))
    refused(lambda: bookings.create(provider_id="p1", service_id="s1", start_at="2027-01-12T10:00:00"))
    refused(lambda: bookings.create(provider_id="p1", service_id="s1", start_at="demain"))
    refused(lambda: bookings.create(provider_id="p1", service_id="s1", start_at="2027-01-12T10:00:00Z", venue="moon"))
    refused(lambda: bookings.create(provider_id="p1", service_id="s1", start_at="2027-01-12T10:00:00Z", notes="x" * 1001))
    assert seen == []
    bookings.create(provider_id="p1", service_id="s1", start_at="2027-01-12T10:00:00+01:00", venue="home")
    bookings.create(provider_id="p1", service_id="s1", start_at="2027-01-12T10:00:00+01:00", idempotency_key="fixe-1")
    assert body(seen[0]) == {"provider_id": "p1", "service_id": "s1", "start_at": "2027-01-12T10:00:00+01:00", "venue": "home"}
    assert len(seen[0].headers["Idempotency-Key"]) == 36
    assert seen[1].headers["Idempotency-Key"] == "fixe-1"


def test_booking_routes_and_deposit():
    beautygo, seen = client({
        "GET /v1/beautygo/bookings": {"bookings": []}, "GET /v1/beautygo/bookings/b1": {"id": "b1"},
        "POST /v1/beautygo/bookings/b1/cancel": {"id": "b1"}, "POST /v1/beautygo/bookings/b1/reschedule": {"id": "b1"},
        "POST /v1/beautygo/bookings/b1/deposit": {"checkout_url": "https://pay.example/x"},
    })
    bookings = beautygo.as_user(USER).bookings
    refused(lambda: bookings.list(status="soon"))
    refused(lambda: bookings.list(limit=51))
    refused(lambda: bookings.get("../x"))
    refused(lambda: bookings.pay_deposit("b1", return_url="http://site.example"))
    refused(lambda: bookings.pay_deposit("b1", return_url="https://site.example", cancel_url="javascript:x"))
    refused(lambda: bookings.pay_deposit("b1", return_url="https://site.example", rail="cash"))
    refused(lambda: bookings.reschedule("b1", start_at="2027-01-12"))
    assert seen == []
    bookings.list(status="upcoming", limit=10)
    bookings.get("b1")
    bookings.cancel("b1", reason="malade")
    bookings.reschedule("b1", start_at="2027-01-13T09:00:00Z")
    bookings.pay_deposit("b1", return_url="https://site.example/merci", rail="card")
    assert dict(seen[0].url.params) == {"status": "upcoming", "limit": "10"}
    assert body(seen[2]) == {"reason": "malade"}
    assert body(seen[3]) == {"start_at": "2027-01-13T09:00:00Z"}
    assert body(seen[4]) == {"return_url": "https://site.example/merci", "rail": "card"}
    assert [r.url.path for r in seen[1:]] == ["/v1/beautygo/bookings/b1", "/v1/beautygo/bookings/b1/cancel",
                                              "/v1/beautygo/bookings/b1/reschedule", "/v1/beautygo/bookings/b1/deposit"]


def test_api_goes_out_under_api_with_token_query_and_body():
    beautygo, seen = client({"GET /v1/beautygo/api/bookings/stylist/me": {"bookings": []},
                             "PUT /v1/beautygo/api/users/profile": {"ok": True}})
    api = beautygo.as_user(USER).api
    assert api.get("/bookings/stylist/me", {"status": "confirmed"}) == {"bookings": []}
    assert dict(seen[0].url.params) == {"status": "confirmed"}
    assert seen[0].headers["X-Technas-User-Token"] == USER
    api.request("put", "/users/profile/", body={"bio": "Bonjour"})
    assert seen[1].url.path == "/v1/beautygo/api/users/profile"
    assert body(seen[1]) == {"bio": "Bonjour"}


@pytest.mark.parametrize("method,path", [
    ("GET", "/admin/users"), ("POST", "/users/fcm-token"), ("POST", "/payments/checkout-boost"),
    ("POST", "/subscriptions/checkout-stripe"), ("GET", "/internal/users/u1/authz"), ("POST", "/ai-chat"),
    ("GET", "/bookings/../admin/users"), ("GET", "/bookings//stylist/me"), ("GET", "/bookings/%2e%2e/admin"),
    ("GET", "/users/a%2Fb/addresses"), ("GET", "bookings"), ("GET", "/bookings?x=1"), ("GET", "/bookings#x"),
    ("TRACE", "/bookings"), ("GET", None),
])
def test_api_nothing_leaves_outside_the_catalogue(method, path):
    beautygo, seen = client()
    refused(lambda: beautygo.as_user(USER).api.request(method, path))
    assert seen == []


def test_api_refuses_a_wrong_body():
    beautygo, seen = client()
    api = beautygo.as_user(USER).api
    refused(lambda: api.request("GET", "/bookings", body={"a": 1}))
    refused(lambda: api.request("POST", "/bookings", body="text"))
    assert seen == []


def test_route_for():
    assert route_for("GET", "/bookings/stylist/me") == "/bookings/stylist/me"
    assert route_for("get", "/bookings/stylist/me/") == "/bookings/stylist/me"
    assert route_for("GET", "/bookings/search") == "/bookings/search"
    assert route_for("POST", "/users/u1/block") == "/users/{user_id}/block"
    assert route_for("POST", "/users/u1/u2/block") is None
    assert route_for("GET", "/media/public-url/a/b/c.jpg") == "/media/public-url/{object_key+}"
    assert route_for("DELETE", "/bookings/stylist/me") is None


def test_the_catalogue_is_the_one_of_the_javascript_module():
    import re
    closed = re.compile(r"(^|/)(admin|internal)(/|$)|webhook|callback|fcm-token|^/auth(/|$)|connexion-web|verify-apple"
                        r"|verify-google|linked-accounts|entitlements|^/ai(/|$)|ecran")
    assert [p for p, _ in BEAUTYGO_ROUTES if closed.search(p)] == []
    money = re.compile(r"^/(payments|subscriptions|stripe-connect|wallet|gifts|gift-cards|gift-pots|shop|streak|boosts"
                       r"|referrals|campaigns|delegations|config)(/|$)")
    assert [p for p, m in BEAUTYGO_ROUTES if money.search(p) and m != "GET"] == []
    assert len(BEAUTYGO_ROUTES) == 618
    assert sum(len(m.split(" ")) for _, m in BEAUTYGO_ROUTES) == 711


def test_server_refusals_keep_their_code_and_a_dead_network_says_unavailable():
    beautygo, _ = client({"GET /v1/beautygo/me": (403, {"code": "consent_required", "message": "Ask for the code"})})
    with pytest.raises(TechnasError) as error:
        beautygo.as_user(USER).me.get()
    assert (error.value.code, error.value.status) == ("consent_required", 403)

    def dead(request):
        raise httpx.ConnectError("down")

    down = Beautygo(SECRET, client=httpx.Client(transport=httpx.MockTransport(dead)))
    refused(lambda: down.as_user(USER).me.get(), "unavailable")
    silent = Beautygo(SECRET, client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(502, text="<html>"))))
    refused(lambda: silent.as_user(USER).me.get(), "unavailable")


def sign(raw, t, secret="whsec_demo"):
    return f"t={t},s=" + hmac.new(secret.encode(), f"{t}.{raw}".encode(), hashlib.sha256).hexdigest()


def test_webhook_verify():
    beautygo = Beautygo(SECRET, now=lambda: 1_800_000_000)
    raw = json.dumps({"id": "evt_1", "type": "booking.created", "created_at": "2027-01-01T00:00:00Z", "data": {"booking_id": "b1"}})
    event = beautygo.verify_webhook(raw, sign(raw, 1_800_000_000))
    assert event == {"id": "evt_1", "type": "booking.created", "created_at": "2027-01-01T00:00:00Z", "data": {"booking_id": "b1"}}
    assert beautygo.verify_webhook(raw.encode(), sign(raw, 1_800_000_000))["id"] == "evt_1"
    for header in (None, "", "s=abc", sign(raw, 1_800_000_000 - 301), sign(raw, 1_800_000_000 + 301),
                   sign(raw + " ", 1_800_000_000), sign(raw, 1_800_000_000, "autre"), sign(raw, 1_800_000_000) + "0"):
        refused(lambda header=header: beautygo.verify_webhook(raw, header), "invalid_signature")
    refused(lambda: beautygo.verify_webhook({"id": 1}, sign(raw, 1_800_000_000)), "invalid_signature")
    refused(lambda: beautygo.verify_webhook("pas du json", sign("pas du json", 1_800_000_000)), "invalid_signature")


def test_the_module_hangs_on_the_one_client_and_shares_its_secret_and_http_client():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "u1"})

    t = Technas(SECRET, base_url="https://technas.test", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert t.beautygo is t.beautygo
    assert t.beautygo.as_user(USER).me.get()["id"] == "u1"
    assert str(seen[0].url) == "https://technas.test/v1/beautygo/me"
    assert seen[0].headers["Authorization"] == "Bearer pk_demo12345678"
