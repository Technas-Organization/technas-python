"""0.11.0: ``technas.web``, a small JSON API hosted by Technas. A web request comes in, JSON goes out: the app is
written with objects, its manifest comes from the code, ``technas run . --web`` serves it on this machine as
Technas answers it, and ``invoke --get`` plays one request on the version in service. No test leaves this machine."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import _serve, cli
from technas.bot import BotError, Context, Timezone
from technas.cli import main
from technas.functions import (EVENTS, WEB_EVENT, Function, Functions, FunctionsError, FunctionWeb, Invocation, Log, check,
                               message_event, pack, read_manifest, run_local, web_event)
from technas.web import (EVENT, HEADERS, MAX_BODY_BYTES, MAX_ORIGINS, MAX_PATH, MAX_RESPONSE_BYTES, MAX_ROUTES,
                         TEST_REQUEST_ID, TEST_VISITOR, App, Json, Method, Origin, Request, Route, Served, Status,
                         Unprocessable, WebError)

ROOT = Path(__file__).resolve().parent.parent
SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "garage_api"
PUBLIC = "https://pay-api.example.com/v1/web/3f9a1c2b4d5e6f70"
FUNCTION = {"name": NAME, "runtime": "python", "version": 1, "events": ["web.request"], "tools": [], "timeout_s": 3,
            "memory_mb": 128, "updated_at": 1797000000, "versions": [], "secrets": [],
            "web": {"url": PUBLIC, "routes": 3, "origins": 1}}
BOT_FUNCTION = {"name": "suivi_commande", "runtime": "python", "version": 3, "events": ["whatsapp.message"], "tools": [],
                "timeout_s": 3, "memory_mb": 128, "updated_at": 1797000000, "versions": [], "secrets": []}


class Path_:
    PRICES = "/api/tarifs"
    PRICE = "/api/tarifs/{code}"
    BOOKINGS = "/api/rendez-vous"


@dataclass(frozen=True)
class Booking:
    service: str
    day: str
    phone: str


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


@dataclass(frozen=True)
class Wheel:
    size: int


@dataclass(frozen=True)
class Car:
    plate: str
    seats: int
    colour: Colour
    wheels: List[Wheel]
    price: float = 0.0
    note: Optional[str] = None


@dataclass(frozen=True)
class Search:
    day: str
    seats: int = 1
    open_only: bool = False


def _garage() -> App:
    """The app of the contract, word for word."""
    app = App("garage_api", origins=[Origin("https://example.com")])

    @app.get(Path_.PRICES)
    def prices(request: Request, ctx: Context) -> Json:
        return Json([{"code": "vidange", "price": 15000}])

    @app.get(Path_.PRICE)
    def price(request: Request, ctx: Context) -> Json:
        return Json.error(Status.NOT_FOUND, "unknown service") if request.params["code"] != "vidange" else Json({"price": 15000})

    @app.post(Path_.BOOKINGS, body=Booking)
    def book(request: Request, ctx: Context) -> Json:
        booking = request.body
        ctx.log("booking", booking.service, booking.day)
        return Json({"number": request.id}, status=Status.CREATED)

    return app


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


def _run(argv: List[str], answer: Optional[Callable[[httpx.Request], httpx.Response]] = None) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (answer or (lambda _r: httpx.Response(200, json=FUNCTION)))(request)

    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(argv, functions=functions, stdin=Piped(""), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _init(tmp_path: Path, *options: str) -> Path:
    root = tmp_path / NAME
    assert _run(["init", str(root), "--web", *options])[0] == 0
    return root


# ── The objects ──────────────────────────────────────────────────────────────────────────────

def test_the_manifest_comes_from_the_code_routes_origins_and_the_one_event():
    assert _garage().manifest() == {
        "nom": "garage_api", "runtime": "python", "evenements": ["web.request"], "delai_s": 3, "reseau": [],
        "fuseau": "Africa/Lome",
        "web": {"routes": [{"method": "GET", "path": "/api/tarifs"}, {"method": "GET", "path": "/api/tarifs/{code}"},
                           {"method": "POST", "path": "/api/rendez-vous"}],
                "origines": ["https://example.com"]}}
    public = App("public_api", origins=[Origin.ANY], timeout=5, timezone=None, network=["api.example.com"])
    public.get("/v1/ping")(lambda request: Json("pong"))
    assert public.manifest() == {"nom": "public_api", "runtime": "python", "evenements": [EVENT], "delai_s": 5,
                                 "reseau": ["api.example.com"],
                                 "web": {"routes": [{"method": "GET", "path": "/v1/ping"}], "origines": ["*"]}}
    with pytest.raises(WebError, match="has no route yet: add @app.get"):
        App("empty_api").manifest()


def test_handle_reads_the_event_of_the_contract_and_answers_a_status_and_json():
    app = _garage()
    event = {"type": "web.request", "id": "r_1", "method": "GET", "path": "/api/tarifs", "query": {"jour": "2026-12-20"},
             "headers": {"accept-language": "fr", "content-type": "application/json", "user-agent": "curl/8"},
             "body": None, "visitor": "v_3f9a", "origin": "https://example.com", "account": "acme", "function": NAME}
    assert app.handle(event) == {"status": 200, "json": [{"code": "vidange", "price": 15000}]}
    assert app.handle({**event, "path": "/api/tarifs/vidange"}) == {"status": 200, "json": {"price": 15000}}
    assert app.handle({**event, "path": "/api/tarifs/pneus"}) == {
        "status": 404, "json": {"error": "not_found", "message": "unknown service"}}
    created = app.handle({**event, "method": "POST", "path": "/api/rendez-vous",
                          "body": {"service": "vidange", "day": "2026-12-20", "phone": "+22890000000"}})
    assert created == {"status": 201, "json": {"number": "r_1"}}
    # What the app answers by itself: the same shape as Technas.
    assert app.handle({**event, "path": "/api/nothing"}) == {
        "status": 404, "json": {"error": "not_found", "message": "This address does not exist."}}
    assert app.handle({**event, "method": "DELETE"}) == {
        "status": 405, "json": {"error": "method_not_allowed", "message": "This address does not answer this method."}}
    with pytest.raises(WebError, match="a web app answers web.request only"):
        app.handle(message_event("42"))


def test_the_request_is_an_object_with_constants_and_read_only_mappings():
    seen: List[Request] = []
    app = App("echo_api", origins=[Origin.local(5173)])

    @app.put("/api/{kind}/{id}")
    def keep(request: Request) -> Json:        # the context is optional
        seen.append(request)
        return Json(None)

    served = app.test_put("/api/cars/42", [1, 2], query={"page": 2}, origin=Origin.local(5173),
                          headers={"Accept-Language": "fr", "Cookie": "a=b", "Authorization": "x", "User-Agent": "t"})
    assert (served.status, served.json, served.wire, served.ok) == (200, None, {"status": 200, "json": None}, True)
    request = seen[0]
    assert request.method is Method.PUT and request.method == "PUT" and request.path == "/api/cars/42"
    assert dict(request.params) == {"kind": "cars", "id": "42"} and dict(request.query) == {"page": "2"}
    assert dict(request.headers) == {"accept-language": "fr", "user-agent": "t"} and set(request.headers) <= set(HEADERS)
    assert (request.id, request.visitor, request.origin, request.body) == (TEST_REQUEST_ID, TEST_VISITOR, "http://localhost:5173", [1, 2])
    with pytest.raises(TypeError):
        request.query["page"] = "3"            # type: ignore[index]
    # An origin the app does not name never reaches the code.
    app.test_put("/api/cars/42", origin="https://example.org")
    assert seen[1].origin is None
    assert "_namespace" not in repr(request)


def test_a_typed_body_is_refused_with_422_before_the_code_and_the_fields_named():
    app, called = App("typed_api"), []

    @app.post("/cars", body=Car)
    def add(request: Request, ctx: Context) -> Json:
        called.append(request.body)
        return Json(request.body, status=Status.CREATED)

    good = {"plate": "TG-1", "seats": 5, "colour": "red", "wheels": [{"size": 15}], "price": 2}
    served = app.test_post("/cars", good)
    assert served.status == Status.CREATED and called == [Car("TG-1", 5, Colour.RED, [Wheel(15)], 2.0, None)]
    # A dataclass answered is unfolded, a constant gives its value.
    assert served.json == {"plate": "TG-1", "seats": 5, "colour": "red", "wheels": [{"size": 15}], "price": 2.0, "note": None}
    bad = app.test_post("/cars", {"plate": 7, "seats": "5", "colour": "green", "wheels": [{"size": "x"}], "extra": 1})
    assert bad.wire == {"status": 422, "json": {
        "error": "unprocessable",
        "message": "The body does not fit: `plate` must be a text; `seats` must be a whole number; `colour` must be one "
                   "of \"red\", \"blue\"; `wheels[0].size` must be a whole number; `extra` is not expected.",
        "fields": ["plate", "seats", "colour", "wheels[0].size", "extra"]}}
    assert app.test_post("/cars", {"seats": 5}).json["fields"] == ["plate", "colour", "wheels"]
    for nothing in (None, [1], ):
        assert app.test_post("/cars", nothing).json == {"error": "unprocessable", "message": "The body must be a JSON object."}
    assert len(called) == 1                    # the route ran once: for the body that fits


def test_a_typed_query_reads_texts_as_the_declared_types():
    app = App("search_api")

    @app.get("/search")
    def search(request: Request, ctx: Context) -> Json:
        return Json(request.query_as(Search))

    assert app.test_get("/search", query={"day": "2026-12-20", "seats": "4", "open_only": "true", "utm_source": "x"}).json == {
        "day": "2026-12-20", "seats": 4, "open_only": True}
    refused = app.test_get("/search", query={"seats": "many"})
    assert (refused.status, refused.json["fields"]) == (422, ["day", "seats"])
    assert refused.json["message"] == "The query does not fit: `day` is missing; `seats` must be a whole number."
    with pytest.raises(Unprocessable) as caught:
        Request(query={}).query_as(Search)
    assert caught.value.fields == ("day",)


def test_a_route_that_raises_answers_500_and_the_trace_stays_in_the_logs():
    app = App("broken_api")

    @app.get("/boom")
    def boom(request: Request, ctx: Context) -> Json:
        raise RuntimeError("the secret reason")

    @app.get("/heavy")
    def heavy(request: Request, ctx: Context) -> Json:
        return Json("x" * (MAX_RESPONSE_BYTES + 1))

    @app.get("/memory")
    def memory(request: Request, ctx: Context) -> Json:
        return Json(ctx.state)

    @app.get("/clock")
    def clock(request: Request, ctx: Context) -> Json:
        return Json({"now": ctx.now(), "zone": ctx.timezone, "key": ctx.secret("CLE_API"), "name": ctx.function})

    served = app.test_get("/boom")
    assert served.wire == {"status": 500, "json": {"error": "server_error"}} and not served.ok
    assert "the secret reason" in served.logs[0] and "RuntimeError" in served.logs[0]
    assert "64 KB" in app.test_get("/heavy").logs[0] and app.test_get("/heavy").status == 500
    # No memory of a conversation in a web request: a clear error, in the logs.
    assert app.test_get("/memory").status == 500 and "ctx.state is the memory of a WhatsApp conversation" in app.test_get("/memory").logs[0]
    told = app.test_get("/clock", secrets={"CLE_API": "k"}, now=1797249600).json
    assert told == {"now": "2026-12-14T12:00:00+00:00", "zone": "Africa/Lome", "key": "k", "name": "broken_api"}
    assert app.test_get("/clock").status == 500          # the secret is not set: MissingSecret, logged


def test_json_carries_json_and_nothing_else():
    assert Json({"a": (1, 2), "day": date(2026, 12, 20), Status.OK.name: Status.OK}).value == {"a": [1, 2], "day": "2026-12-20", "OK": 200}
    assert Json("ok").to_wire() == {"status": 200, "json": "ok"} and Json(status=202).status == Status.ACCEPTED
    assert Json.of(Json(1)) == Json(1) and Json.of([1]).value == [1] and repr(Json(1, Status.CREATED)) == "Json(1, status=201)"
    assert Json.error(Status.CONFLICT, "already booked", fields=["day"]).value == {
        "error": "conflict", "message": "already booked", "fields": ["day"]}
    assert [s.error for s in Status if s >= 400] == ["bad_request", "unauthorized", "forbidden", "not_found", "conflict", "gone",
                                                    "unprocessable", "too_many_requests", "server_error", "unavailable"]
    assert (repr(Status.NOT_FOUND), str(Status.NOT_FOUND), f"{Status.NOT_FOUND}", Status.NOT_FOUND == 404) == ("Status.NOT_FOUND", "404", "404", True)
    for wrong, said in ((lambda: Json(object()), "cannot carry the type object"), (lambda: Json(float("nan")), "JSON cannot write"),
                        (lambda: Json({1: "a"}), "the keys of a JSON object are texts"), (lambda: Json(1, 204), "except 204 and 304"),
                        (lambda: Json(1, 99), "from 200 to 599"), (lambda: Json(1, True), "from 200 to 599"),
                        (lambda: Json.error(Status.OK, "x"), "an error constant of Status"),
                        (lambda: Json.error(404, "x"), "an error constant of Status"),      # type: ignore[arg-type]
                        (lambda: Json.error(Status.GONE, " "), "one sentence for the visitor"),
                        (lambda: Json("x" * (MAX_RESPONSE_BYTES + 1)).to_wire(), "65,536 at most")):
        with pytest.raises(WebError, match=said):
            wrong()


def test_origins_and_paths_are_checked_where_they_are_written():
    assert (Origin("https://example.com").value, str(Origin.local(5173)), Origin.ANY.value) == (
        "https://example.com", "http://localhost:5173", "*")
    assert Origin("https://example.com") == Origin("https://example.com") and repr(Origin.ANY) == "Origin.ANY"
    assert len({Origin("https://example.com"), Origin("https://example.com"), Origin.ANY}) == 2
    for wrong in ("http://example.com", "https://example.com/", "https://example.com/app", "https://EXAMPLE.com",
                  "https://example.com:8443", "example.com", "http://localhost", "*", 7):
        with pytest.raises(WebError):
            Origin(wrong)                       # type: ignore[arg-type]
    with pytest.raises(WebError, match="from 1 to 65535"):
        Origin.local(0)
    five = [Origin(f"https://s{i}.example.com") for i in range(MAX_ORIGINS)]
    assert len(App("many_api", origins=five).origins) == MAX_ORIGINS
    for wrong, said in ((lambda: App("many_api", origins=five + [Origin.local(1)]), "6 sites, 5 at most"),
                        (lambda: App("any_api", origins=[Origin.ANY, Origin.local(1)]), "alone in origins"),
                        (lambda: App("text_api", origins=["https://example.com"]), "origins holds Origin objects"),   # type: ignore[list-item]
                        (lambda: App("one_api", origins=Origin.ANY), "origins is a list"),                            # type: ignore[arg-type]
                        (lambda: App("twice_api", origins=[Origin.local(1), Origin.local(1)]), "the same site twice"),
                        (lambda: App("Bad"), "App name"), (lambda: App("slow_api", timeout=31), "from 1 to 30"),
                        (lambda: App("zone_api", timezone="Mars/Olympus"), "timezone"),
                        (lambda: App("net_api", network="api.example.com"), "network is a list")):
        with pytest.raises(WebError, match=said):
            wrong()
    app = App("paths_api")
    handler = lambda request: Json(None)        # noqa: E731
    for wrong, said in (("api", "a path starts with /"), ("/", "no empty part"), ("/api/", "no final /"), ("/Api", "lowercase"),
                        ("/a b", "lowercase"), ("/a/{Id}", "lowercase"), ("/a/{id}x", "ONE parameter"),
                        ("/a/{id}/b/{id}", "written twice"), ("/" + "a" * MAX_PATH, "200 at most"), (7, "the path is a text")):
        with pytest.raises(WebError, match=said):
            app.get(wrong)(handler)             # type: ignore[arg-type]
    with pytest.raises(WebError, match="Name the path"):
        app.get(handler)                        # type: ignore[arg-type]
    with pytest.raises(WebError, match="takes the request, then optionally the context"):
        app.get("/two")(lambda a, b, ctx: Json(None))
    with pytest.raises(WebError, match="a GET request carries no body"):
        app.route(Method.GET, "/body", body=Booking)(handler)
    with pytest.raises(WebError, match="is a dataclass that lists the fields expected"):
        app.post("/dict", body=dict)(handler)
    with pytest.raises(WebError, match="is annotated bytes"):
        app.post("/bytes", body=dataclass(type("Raw", (), {"__annotations__": {"data": bytes}})))(handler)
    with pytest.raises(WebError, match="a constant of Method"):
        app.route("HEAD", "/head")(handler)
    app.get("/cars/{id}")(handler)
    with pytest.raises(WebError, match="Two routes answer GET /cars/\\{plate\\}"):
        app.get("/cars/{plate}")(handler)
    app.delete("/cars/{id}")(handler)           # the same path under another method is another route
    for index in range(MAX_ROUTES - 2):
        app.patch(f"/r{index}")(handler)
    with pytest.raises(WebError, match="20 routes at most"):
        app.get("/one-too-many")(handler)
    assert isinstance(WebError("x"), BotError) and all(isinstance(route, Route) for route in app.routes)


def test_a_fixed_part_wins_over_a_parameter_whatever_the_order():
    app = App("order_api")
    app.get("/cars/{id}")(lambda request: Json(request.params))
    app.get("/cars/all")(lambda request: Json("all"))
    assert app.test_get("/cars/all").json == "all" and app.test_get("/cars/7").json == {"id": "7"}
    assert app.find(Method.POST, "/cars/7") == (None, {}, True) and app.find("GET", "/trucks") == (None, {}, False)
    assert app.test_get("/cars/").status == 404 and app.test_get("/cars/7/wheels").status == 404
    with pytest.raises(WebError, match="has its parameters filled in and no query"):
        app.test_get("/cars/7?x=1")


def test_the_served_result_and_the_async_route():
    app = App("async_api", timezone=Timezone.EUROPE_PARIS, sdk=True)

    @app.get("/later")
    async def later(request: Request, ctx: Context) -> Dict[str, Any]:
        return {"sdk": ctx.technas.name}       # a plain value is the JSON of a 200

    served = app.test_get("/later", technas=type("Fake", (), {"name": "stand-in"})())
    assert isinstance(served, Served) and (served.status, served.json, served.logs) == (200, {"sdk": "stand-in"}, ())
    assert app.sdk and app.timezone == "Europe/Paris" and app.timeout == 3 and app.network == () and app.name == "async_api"
    assert repr(app) == "App('async_api', routes=['GET /later'])"


# ── The manifest, the archive, the local runs ────────────────────────────────────────────────

def _manifest(**changes: Any) -> Dict[str, Any]:
    manifest = {"nom": NAME, "runtime": "python", "entree": "web.py", **_garage().manifest()}
    manifest.update(changes)
    return {key: value for key, value in manifest.items() if value is not None}


def test_a_handwritten_manifest_is_checked_like_the_hub_checks_it(tmp_path):
    from technas.functions import _manifest_defects

    assert _manifest_defects(_manifest()) == []
    assert WEB_EVENT == EVENT and WEB_EVENT not in EVENTS         # the events of a bot stay what they were
    web = _manifest()["web"]
    for changes, said in (
            ({"web": None}, "`web` is missing: a web app declares its routes"),
            ({"evenements": ["whatsapp.message"]}, "`web` goes with \"web.request\" in `evenements`"),
            ({"evenements": ["web.request", "whatsapp.message"]}, "a function is either a bot or a web app"),
            ({"outils": [{"nom": "etat", "description": "L'état d'une commande.", "parametres": {"type": "object"}}]},
             "a function is either a bot or a web app"),
            ({"web": {**web, "routes": []}}, "`web.routes` is a list of 1 to 20 routes"),
            ({"web": {**web, "routes": [{"method": "HEAD", "path": "/a"}]}}, "`web.routes[0]` is"),
            ({"web": {**web, "routes": [{"method": "GET", "path": "/A"}]}}, "`web.routes[0].path` starts with /"),
            ({"web": {**web, "routes": web["routes"][:1] * 2}}, "lists GET /api/tarifs twice"),
            ({"web": {**web, "origines": ["http://example.com"]}}, "`web.origines` is a list of 5 origins at most"),
            ({"web": {**web, "origines": ["*", "https://example.com"]}}, "`web.origines` is"),
            ({"web": {**web, "pages": []}}, "`web` is {\"routes\"")):
        assert any(said in defect for defect in _manifest_defects(_manifest(**changes))), said


def test_init_web_writes_a_model_that_passes_its_own_tests_and_check(tmp_path):
    root = tmp_path / NAME
    code, out, err, seen = _run(["init", str(root), "--web"])
    assert (code, err, seen) == (0, "", [])
    assert out.splitlines() == [
        "Technas · web app garage_api · python", "", f"{root}/", "├─ technas.json", "├─ web.py", "├─ test_web.py", "└─ .gitignore",
        "", "Next", f"│ Serve it here: technas run {root} --web",
        "│ Ask it:        curl http://127.0.0.1:8787/api/tarifs   (in another terminal)",
        f"│ One request:   technas run {root} --get /api/tarifs", f"│ Check it:      technas check {root}",
        f"│ Deploy it:     technas deploy {root}", "│ Its tests:     python test_web.py   (in the folder)",
        "│ Everything:    technas guide"]
    assert json.loads((root / "technas.json").read_text(encoding="utf-8")) == {"runtime": "python", "entree": "web.py"}
    source = (root / "web.py").read_text(encoding="utf-8")
    assert 'app = App("garage_api", origins=[Origin("https://example.com")], timeout=3)' in source
    assert "handle = app.handle" in source and "—" not in source and "request.params[Param.CODE]" in source
    done = subprocess.run([sys.executable, "-B", "test_web.py"], cwd=root, capture_output=True, text=True,
                          env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""})
    assert done.returncode == 0 and done.stdout.splitlines()[-1] == "7 tests passed", done.stderr
    assert read_manifest(root) == {
        "nom": "garage_api", "runtime": "python", "entree": "web.py", "evenements": ["web.request"], "delai_s": 3,
        "reseau": [], "fuseau": "Africa/Lome",
        "web": {"routes": [{"method": "GET", "path": "/api/tarifs"}, {"method": "GET", "path": "/api/tarifs/{code}"},
                           {"method": "POST", "path": "/api/rendez-vous"}], "origines": ["https://example.com"]}}
    found = check(root)
    assert found.warnings == [] and not found.sdk
    # technas.web travels with technas.bot, which it imports: the hosted function has no SDK.
    names = zipfile.ZipFile(io.BytesIO(found.archive)).namelist()
    assert sorted(n for n in names if n.startswith("technas/")) == ["technas/__init__.py", "technas/bot.py", "technas/web.py"]
    # A second init replaces nothing; --more has no web model.
    assert "kept (already there)" in _run(["init", str(root), "--web"])[1]
    code, _, err, _ = _run(["init", str(tmp_path / "x"), "--web", "--more"])
    assert code == 2 and "--web writes one model" in err and not (tmp_path / "x").exists()


def test_init_web_for_node_writes_web_mjs_and_its_test(tmp_path):
    root = tmp_path / "api_node"
    code, out, _, _ = _run(["init", str(root), "--web", "--runtime", "node", "--json"])
    data = json.loads(out)
    assert code == 0 and data["entry"] == "web.mjs" and data["created"] == ["technas.json", "web.mjs", "web.test.mjs", "package.json", ".gitignore"]
    source = (root / "web.mjs").read_text(encoding="utf-8")
    assert 'from "technas/web"' in source and 'new App("api_node"' in source and "export const handle = app.handle;" in source
    assert json.loads((root / "package.json").read_text(encoding="utf-8"))["dependencies"] == {}


def test_a_bot_is_packed_and_printed_exactly_as_before(tmp_path):
    root = tmp_path / "suivi_commande"
    assert _run(["init", str(root)])[0] == 0
    names = zipfile.ZipFile(io.BytesIO(pack(root))).namelist()
    assert "technas/bot.py" in names and "technas/web.py" not in names
    code, out, _, _ = _run(["list", "--json"], lambda r: httpx.Response(200, json={"functions": [BOT_FUNCTION]}))
    assert code == 0 and "web" not in json.loads(out)[0] and set(json.loads(out)[0]) == {
        "name", "runtime", "version", "events", "tools", "timeout_s", "memory_mb", "fallback", "updated_at", "versions",
        "secrets", "instructions"}
    logged = {"logs": [{"at": 1797000000, "version": 3, "event": "whatsapp.message", "outcome": "ok", "ms": 12, "lines": ""}]}
    code, out, _, _ = _run(["logs", "suivi_commande", "--json"], lambda r: httpx.Response(200, json=logged))
    assert json.loads(out) == [{"at": 1797000000, "version": 3, "event": "whatsapp.message", "outcome": "ok", "ms": 12, "lines": ""}]
    assert _run(["logs", "suivi_commande"], lambda r: httpx.Response(200, json=logged))[1] == (
        "2026-12-11 14:40:00Z  v3  whatsapp.message  ok  12 ms\n")


def test_run_plays_one_request_here_and_says_what_cannot_be_played(tmp_path):
    root = _init(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--get", "/api/tarifs/pneus?jour=2026-12-20"])
    lines = out.splitlines()
    assert (code, err, seen) == (0, "", []) and lines[:6] == [
        "GET /api/tarifs/pneus?jour=2026-12-20", "200", "{", '  "code": "pneus",', '  "price": 40000', "}"]
    assert lines[6].startswith("ok · local · ")
    code, out, _, _ = _run(["run", str(root), "--post", "/api/rendez-vous", "--data",
                            '{"service": "vidange", "day": "2026-12-20", "phone": "+22890000000"}'])
    assert code == 0 and "201" in out.splitlines() and out.rstrip().endswith("logs:\n  booking vidange 2026-12-20")
    assert not (root / ".technas" / "state.json").exists()        # a web app keeps no memory of a conversation
    code, out, _, _ = _run(["run", str(root), "--post", "/api/rendez-vous", "--data", '{"service": "vidange"}', "--raw"])
    assert json.loads(out) == {"status": 422, "json": {"error": "unprocessable", "fields": ["day", "phone"],
                                                       "message": "The body does not fit: `day` is missing; `phone` is missing."}}
    code, out, _, _ = _run(["run", str(root), "--delete", "/api/tarifs", "--json"])
    assert json.loads(out)["response"] == {"status": 405, "json": {"error": "method_not_allowed",
                                                                   "message": "This address does not answer this method."}}
    for argv, said in ((["--get", "api/tarifs"], "which starts with /"), (["--get", "/a", "--post", "/b"], "one request at a time"),
                       (["--get", "/a", "--data", "{}"], "a GET request carries no body"), (["--data", "{}"], "--data goes with"),
                       (["--post", "/a", "--data", "3"], "--data is a JSON object or a list"),
                       (["--get", "/a", "--state", "{}"], "a web app keeps no memory"),
                       (["--get", "/a", "--message", "x"], "say what to play"), (["--port", "9000", "--get", "/a"], "--port goes with --web"),
                       (["--web", "--get", "/a"], "leave --get out"), (["--web", "--message", "x"], "leave --message out")):
        code, _, err, _ = _run(["run", str(root), *argv])
        assert code == 2 and said in err, (argv, err)
    code, _, err, _ = _run(["run", str(root), "--message", "42"])
    assert code == 1 and "garage_api is a web app: it receives web requests only" in err
    code, _, err, _ = _run(["chat", str(root)])
    assert code == 1 and "not_a_terminal" in err
    bot = tmp_path / "bot"
    assert _run(["init", str(bot)])[0] == 0
    code, _, err, _ = _run(["run", str(bot), "--get", "/api/tarifs"])
    assert code == 1 and "bot is a bot, not a web app" in err
    code, _, err, _ = _run(["run", str(bot), "--web"])
    assert code == 1 and "error: not_a_web_app: bot is a bot, and --web serves a web app (technas.web)." in err and "technas init --web" in err


def test_web_event_builds_what_a_visitor_sends():
    assert web_event(Method.GET, "/api/tarifs/a%20b?jour=1&jour=2&x=", query={"page": 3}, headers={"Cookie": "a", "User-Agent": "t"}) == {
        "type": "web.request", "method": "GET", "path": "/api/tarifs/a b", "query": {"jour": "2", "x": "", "page": "3"},
        "headers": {"user-agent": "t"}, "body": None}
    assert web_event("post", "/a", body=[1], origin="https://example.com", visitor="v_1") == {
        "type": "web.request", "method": "POST", "path": "/a", "query": {}, "headers": {}, "body": [1],
        "origin": "https://example.com", "visitor": "v_1"}
    for wrong, said in ((lambda: web_event("HEAD", "/a"), "method is one of GET"), (lambda: web_event("GET", "a"), "path starts with /"),
                        (lambda: web_event("POST", "/a", body="x"), "body is a JSON object or a list"),
                        (lambda: web_event("POST", "/a", body={"k": "x" * MAX_BODY_BYTES}), "16,384 at most")):
        with pytest.raises(FunctionsError, match=said):
            wrong()


def test_run_local_completes_a_web_event_without_a_conversation(tmp_path):
    root = tmp_path / "echo"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "web.py"}', encoding="utf-8")
    (root / "web.py").write_text(
        "from technas.web import App, Json\napp = App('echo_api')\n"
        "@app.get('/echo')\ndef echo(request, ctx):\n    return Json({'visitor': request.visitor, 'id': request.id, 'zone': ctx.timezone})\n"
        "handle = app.handle\n", encoding="utf-8")
    run = run_local(root, web_event(Method.GET, "/echo"))
    assert isinstance(run, Invocation) and run.ok and run.response == {"status": 200, "json": {"visitor": "v_local", "id": "local", "zone": "Africa/Lome"}}
    (root / "web.py").write_text("from technas.web import App\napp = App('echo_api')\n", encoding="utf-8")
    with pytest.raises(FunctionsError, match="creates an App but does not hand it to Technas: end the file with `handle = app.handle`"):
        read_manifest(root)


# ── The local server: as Technas answers, on 127.0.0.1 ───────────────────────────────────────

def _local(origins: List[str], play: Optional[Callable[..., Any]] = None) -> Tuple[_serve.LocalWeb, List[Dict[str, Any]]]:
    seen: List[Dict[str, Any]] = []

    def played(root: Any, event: Dict[str, Any], *, secrets: Any = None) -> Invocation:
        seen.append(event)
        return Invocation(True, "ok", None, 7, {"status": 200, "json": {"ok": True}}, "")

    manifest = {"nom": NAME, "web": {"routes": [{"method": "GET", "path": "/api/tarifs"}, {"method": "GET", "path": "/api/tarifs/{code}"},
                                                {"method": "POST", "path": "/api/rendez-vous"}], "origines": origins}}
    return _serve.LocalWeb(Path("."), manifest, play=play or played), seen


def test_the_local_server_answers_alone_what_technas_answers_alone():
    web, seen = _local(["https://example.com"])
    base = {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Vary": "Origin"}
    missing = web.answer("GET", "/api/nothing")
    assert (missing.status, missing.json, missing.headers, missing.outcome) == (
        404, {"error": "not_found", "message": "This address does not exist."}, base, "refused")
    other = web.answer("DELETE", "/api/tarifs/vidange")
    assert (other.status, other.json["error"], other.note) == (405, "method_not_allowed", "this address answers GET, not DELETE")
    heavy = web.answer("POST", "/api/rendez-vous", {}, b"x" * (MAX_BODY_BYTES + 1))
    assert (heavy.status, heavy.json) == (413, {"error": "payload_too_large", "message": "The body is too large: 16 KB at most."})
    assert web.answer("POST", "/api/rendez-vous", {}, b"{}", length=10 ** 9).status == 413          # announced, not even read
    for body in (b"{not json", b"\xff\xfe", b"42", b'"text"'):
        wrong = web.answer("POST", "/api/rendez-vous", {}, body)
        assert (wrong.status, wrong.json["error"]) == (400, "bad_request"), body
    assert web.answer("HEAD", "/api/tarifs").status == 405 and web.answer("POST", "/api/tarifs/").status == 404
    assert seen == []                           # none of these reached the code
    # 404 comes before 413 and 400: an unknown address says nothing about its body.
    assert web.answer("POST", "/api/nothing", {}, b"{not json").status == 404


def test_the_local_server_hands_the_event_of_the_contract_to_the_code():
    web, seen = _local(["https://example.com"])
    served = web.answer("POST", "/api/rendez-vous?jour=1&jour=2", {
        "Origin": "https://example.com", "Content-Type": "application/json", "User-Agent": "curl/8", "Accept-Language": "fr",
        "Cookie": "session=1", "Authorization": "Bearer x", "X-Forwarded-For": "203.0.113.7"}, b'{"service": "vidange"}')
    assert (served.status, served.json, served.outcome, served.ms) == (200, {"ok": True}, "ok", 7)
    assert served.headers["Access-Control-Allow-Origin"] == "https://example.com" and "Access-Control-Allow-Credentials" not in served.headers
    event = seen[0]
    assert len(event.pop("id")) == 16 and event == {
        "type": "web.request", "method": "POST", "path": "/api/rendez-vous", "query": {"jour": "2"},
        "headers": {"accept-language": "fr", "content-type": "application/json", "user-agent": "curl/8"},
        "body": {"service": "vidange"}, "visitor": "v_local", "origin": "https://example.com"}
    # Another site: the request is served (a server may call), but no header lets its page read the answer.
    elsewhere = web.answer("GET", "/api/tarifs/a%20b", {"Origin": "https://example.org"})
    assert "Access-Control-Allow-Origin" not in elsewhere.headers and seen[1]["origin"] is None and seen[1]["path"] == "/api/tarifs/a b"
    assert seen[1]["body"] is None and web.answer("POST", "/api/rendez-vous", {}, b"").status == 200 and seen[2]["body"] is None


def test_a_preflight_never_reaches_the_code_and_is_refused_without_cors_headers():
    web, seen = _local(["https://example.com"])
    allowed = web.answer("OPTIONS", "/api/rendez-vous", {"Origin": "https://example.com", "Access-Control-Request-Method": "POST"})
    assert (allowed.status, allowed.json, allowed.outcome, allowed.note) == (204, None, "preflight", "preflight, origin allowed")
    assert allowed.headers == {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Vary": "Origin",
                               "Access-Control-Allow-Origin": "https://example.com", "Access-Control-Allow-Methods": "GET, POST",
                               "Access-Control-Allow-Headers": "content-type", "Access-Control-Max-Age": "600"}
    refused = web.answer("OPTIONS", "/api/rendez-vous", {"Origin": "https://example.org"})
    assert refused.status == 204 and refused.headers == {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Vary": "Origin"}
    assert refused.note == "preflight refused: https://example.org is not in origins, the browser will block the request"
    assert seen == []
    public, _ = _local(["*"])
    assert public.answer("GET", "/api/tarifs").headers["Access-Control-Allow-Origin"] == "*"
    assert public.answer("OPTIONS", "/x", {"Origin": "https://example.org"}).headers["Access-Control-Allow-Origin"] == "*"
    closed, _ = _local([])
    assert "Access-Control-Allow-Origin" not in closed.answer("GET", "/api/tarifs", {"Origin": "https://example.com"}).headers


def test_a_code_that_fails_or_answers_wrong_is_a_502_and_the_reason_stays_in_the_terminal():
    def crash(root: Any, event: Any, *, secrets: Any = None) -> Invocation:
        return Invocation(False, "crash", None, None, None, "Traceback\nRuntimeError: boom")

    web, _ = _local([], crash)
    failed = web.answer("GET", "/api/tarifs")
    assert (failed.status, failed.json, failed.outcome) == (502, {"error": "unavailable", "message": "The app could not answer."}, "crash")
    assert "boom" in failed.logs and "boom" not in json.dumps(failed.json)
    for response, said in (("text", "did not return"), ({"status": 204, "json": None}, "except 204 and 304"),
                           ({"status": 200}, "has no `json`"), ({"status": 200, "json": 1, "etat": {}}, "carries `etat`"),
                           ({"status": 200, "json": "x" * (MAX_RESPONSE_BYTES + 1)}, "65,536 at most")):
        web, _ = _local([], lambda root, event, secrets=None, r=response: Invocation(True, "ok", None, 3, r, ""))
        wrong = web.answer("GET", "/api/tarifs")
        assert (wrong.status, wrong.outcome) == (502, "invalid_response") and said in wrong.note, response

    def gone(root: Any, event: Any, *, secrets: Any = None) -> Invocation:
        raise FunctionsError("invalid_function", "Function refused before any call: web.py could not be loaded", 0, None, ["a defect"])

    web, _ = _local([], gone)
    assert (web.answer("GET", "/api/tarifs").status, web.answer("GET", "/api/tarifs").logs) == (502, "a defect")


def _ask(port: int, method: str, path: str, body: Optional[bytes] = None, headers: Optional[Dict[str, str]] = None) -> Tuple[int, Dict[str, str], bytes]:
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body, method=method, headers=headers or {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # this machine only, whatever the environment says
    try:
        with opener.open(request, timeout=30) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers.items()), error.read()


def test_run_web_serves_the_model_on_this_machine_one_line_per_request(tmp_path, monkeypatch):
    root = _init(tmp_path)
    answers: List[Tuple[int, Dict[str, str], bytes]] = []

    def a_few_requests(server: Any) -> None:
        port = server.server_address[1]
        assert server.server_address[0] == "127.0.0.1"

        def visitor() -> None:
            try:
                answers.append(_ask(port, "GET", "/api/tarifs/pneus", headers={"Origin": "https://example.com"}))
                answers.append(_ask(port, "OPTIONS", "/api/rendez-vous", headers={"Origin": "https://example.org"}))
                answers.append(_ask(port, "POST", "/api/rendez-vous", b'{"service": "vidange"}', {"Content-Type": "application/json"}))
                answers.append(_ask(port, "POST", "/api/rendez-vous", b"x" * (MAX_BODY_BYTES + 1)))
                answers.append(_ask(port, "PUT", "/api/tarifs"))
            finally:
                server.shutdown()
        thread = threading.Thread(target=visitor)
        thread.start()
        server.serve_forever()
        thread.join()

    monkeypatch.setattr(cli, "_serve_forever", a_few_requests)
    code, out, err, seen = _run(["run", str(root), "--web", "--port", "0"])
    assert (code, err, seen) == (0, "", [])
    statuses = [status for status, _, _ in answers]
    assert statuses == [200, 204, 422, 413, 405]
    assert json.loads(answers[0][2]) == {"code": "pneus", "price": 40000}
    assert answers[0][1]["Access-Control-Allow-Origin"] == "https://example.com" and answers[0][1]["Cache-Control"] == "no-store"
    assert answers[0][1]["Content-Type"] == "application/json; charset=utf-8" and answers[0][1]["X-Content-Type-Options"] == "nosniff"
    assert answers[1][2] == b"" and "Access-Control-Allow-Origin" not in answers[1][1]
    assert json.loads(answers[2][2])["fields"] == ["day", "phone"]
    lines = out.splitlines()
    assert lines[0] == "Technas web · garage_api · on this machine, nothing is sent"
    assert lines[1:5] == ["  GET       /api/tarifs", "  GET       /api/tarifs/{code}", "  POST      /api/rendez-vous", "  origins   https://example.com"]
    assert lines[5].startswith("Listening on http://127.0.0.1:") and lines[8].startswith("Ask it: curl http://127.0.0.1:")
    played = lines[10:]
    assert played[0].startswith("GET /api/tarifs/pneus  200  ") and played[0].endswith(" ms")
    assert played[1] == ("OPTIONS /api/rendez-vous  204  preflight refused: https://example.org is not in origins, the browser "
                         "will block the request")
    assert played[2].startswith("POST /api/rendez-vous  422  ")
    assert played[3] == "POST /api/rendez-vous  413  the body weighs more than 16 KB"
    assert played[4] == "PUT /api/tarifs  405  this address answers GET, not PUT"
    assert played[5] == f"Stopped · 5 requests · next: technas check {root}"


def test_run_web_json_prints_one_object_per_request_and_a_taken_port_is_said(tmp_path, monkeypatch):
    root = _init(tmp_path)
    ports: List[int] = []

    def one_request(server: Any) -> None:
        ports.append(server.server_address[1])
        thread = threading.Thread(target=lambda: (_ask(ports[0], "GET", "/api/nothing"), server.shutdown()))
        thread.start()
        server.serve_forever()
        thread.join()

    monkeypatch.setattr(cli, "_serve_forever", one_request)
    code, out, _, _ = _run(["run", str(root), "--web", "--port", "0", "--json"])
    first, second = (json.loads(line) for line in out.splitlines())
    assert code == 0 and first == {"listening": f"http://127.0.0.1:{ports[0]}", "name": NAME, "origins": ["https://example.com"],
                                   "routes": [{"method": "GET", "path": "/api/tarifs"}, {"method": "GET", "path": "/api/tarifs/{code}"},
                                              {"method": "POST", "path": "/api/rendez-vous"}]}
    assert second == {"method": "GET", "path": "/api/nothing", "status": 404, "outcome": "refused", "ms": None,
                      "note": "no route for this address", "logs": ""}

    def taken(server: Any) -> None:
        code, _, err, _ = _run(["run", str(root), "--web", "--port", str(server.server_address[1])])
        assert code == 1 and "error: port_busy: The port" in err and "fix: Choose another port: technas run . --web --port 8788." in err

    monkeypatch.setattr(cli, "_serve_forever", taken)
    assert _run(["run", str(root), "--web", "--port", "0"])[0] == 0


# ── The version in service: deploy, invoke, logs, list ───────────────────────────────────────

def test_deploy_sends_the_manifest_of_the_app_and_prints_its_public_address(tmp_path):
    root = _init(tmp_path)
    code, out, err, seen = _run(["deploy", str(root)])
    assert (code, err) == (0, "") and [(r.method, r.url.path) for r in seen] == [("PUT", f"/v1/functions/{NAME}")]
    sent = json.loads(seen[0].content)["manifest"]
    assert sent["evenements"] == ["web.request"] and len(sent["web"]["routes"]) == 3 and sent["web"]["origines"] == ["https://example.com"]
    lines = out.splitlines()
    assert "✓ Deployed garage_api · v1 · python" in lines and "  events    web.request" in lines
    assert "  routes    GET /api/tarifs, GET /api/tarifs/{code}, POST /api/rendez-vous" in lines
    assert "  origins   https://example.com" in lines and f"  address   {PUBLIC}" in lines
    assert "Try it: technas invoke garage_api --get /api/tarifs" in lines and not any(line.lstrip().startswith("team") for line in lines)
    code, out, _, _ = _run(["deploy", str(root), "--json"])
    assert json.loads(out)["web"] == {"url": PUBLIC, "routes": 3, "origins": 1}
    # A server that does not give the address yet: said, never invented.
    code, out, _, _ = _run(["deploy", str(root)], lambda r: httpx.Response(200, json={**FUNCTION, "web": None}))
    assert "  address   not given yet: read it with technas list" in out.splitlines()


def test_invoke_plays_one_request_on_the_version_in_service(tmp_path):
    invoked = {"ok": True, "outcome": "ok", "version": 4, "ms": 31, "response": {"status": 200, "json": [{"code": "vidange", "price": 15000}]},
               "logs": "prices asked"}
    code, out, err, seen = _run(["invoke", NAME, "--get", "/api/tarifs?jour=2026-12-20"], lambda r: httpx.Response(200, json=invoked))
    assert (code, err) == (0, "") and [(r.method, r.url.path) for r in seen] == [("POST", f"/v1/functions/{NAME}/invoke")]
    assert json.loads(seen[0].content) == {"event": {"type": "web.request", "method": "GET", "path": "/api/tarifs",
                                                     "query": {"jour": "2026-12-20"}, "headers": {}, "body": None}}
    assert out.splitlines() == ["GET /api/tarifs?jour=2026-12-20", "200", "[", "  {", '    "code": "vidange",', '    "price": 15000', "  }", "]",
                                "ok · v4 · 31 ms", "logs:", "  prices asked"]
    created = {**invoked, "response": {"status": 201, "json": {"number": "r_9"}}, "logs": ""}
    code, out, _, seen = _run(["invoke", NAME, "--post", "/api/rendez-vous", "--data", '{"service": "vidange"}'],
                              lambda r: httpx.Response(200, json=created))
    assert json.loads(seen[0].content)["event"]["body"] == {"service": "vidange"}
    assert out.splitlines() == ["POST /api/rendez-vous", "  {", '    "service": "vidange"', "  }", "201", "{", '  "number": "r_9"', "}",
                                "ok · v4 · 31 ms"]
    for flag in ("--put", "--patch", "--delete"):
        _, _, _, seen = _run(["invoke", NAME, flag, "/api/tarifs/vidange"], lambda r: httpx.Response(200, json=created))
        assert json.loads(seen[0].content)["event"]["method"] == flag[2:].upper()
    crashed = {"ok": False, "outcome": "crash", "version": 4, "ms": 5, "response": None, "logs": "RuntimeError: boom"}
    code, out, _, _ = _run(["invoke", NAME, "--get", "/api/tarifs"], lambda r: httpx.Response(200, json=crashed))
    assert code == 1 and out.splitlines() == ["GET /api/tarifs", "! no answer: in production the visitor receives 502", "crash · v4 · 5 ms",
                                              "logs:", "  RuntimeError: boom"]
    with Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=invoked)))) as functions:
        assert functions.invoke(NAME, web_event(Method.GET, "/api/tarifs")).response["status"] == 200


def test_logs_and_list_show_the_method_the_declared_path_the_status_and_the_address():
    logged = {"logs": [{"at": 1797000000, "version": 4, "event": "web.request", "outcome": "ok", "ms": 12, "lines": "prices asked",
                        "method": "GET", "path": "/api/tarifs/{code}", "status": 404},
                       {"at": 1797000001, "version": 4, "event": "web.request", "outcome": "crash", "ms": 3, "lines": ""}]}
    code, out, _, _ = _run(["logs", NAME], lambda r: httpx.Response(200, json=logged))
    assert out.splitlines() == ["2026-12-11 14:40:00Z  v4  web.request  GET /api/tarifs/{code}  404  ok  12 ms", "  prices asked",
                                "2026-12-11 14:40:01Z  v4  web.request  - -  -  crash  3 ms"]
    code, out, _, _ = _run(["logs", NAME, "--json"], lambda r: httpx.Response(200, json=logged))
    assert json.loads(out)[0] == {"at": 1797000000, "version": 4, "event": "web.request", "outcome": "ok", "ms": 12,
                                  "lines": "prices asked", "method": "GET", "path": "/api/tarifs/{code}", "status": 404}
    assert Log.parse(logged["logs"][0]).status == 404 and Log.parse({"status": True}).status is None
    code, out, _, _ = _run(["list"], lambda r: httpx.Response(200, json={"functions": [FUNCTION, BOT_FUNCTION]}))
    assert out.splitlines() == [f"garage_api  v1  python  events: web.request  web: {PUBLIC}",
                                "suivi_commande  v3  python  events: whatsapp.message"]
    assert Function.parse(FUNCTION).web == FunctionWeb(PUBLIC, 3, 1) and Function.parse(BOT_FUNCTION).web is None
    # The view of the hub, should it come untranslated: counts under `origines`, no address.
    assert FunctionWeb.parse({"adresse": "3f9a", "routes": 2, "origines": 1}) == FunctionWeb(None, 2, 1)


def test_check_says_routes_origins_and_limits_and_warns_when_no_site_may_read(tmp_path):
    root = _init(tmp_path)
    code, out, err, _ = _run(["check", str(root)])
    assert (code, err) == (0, "")
    assert [line for line in out.splitlines() if line.startswith("  ")][:9] == [
        "  runtime   python (web.py)", "  events    web.request",
        "  routes    GET /api/tarifs, GET /api/tarifs/{code}, POST /api/rendez-vous", "  origins   https://example.com",
        "  timeout   3 s", "  network   no host named", "  clock     Africa/Lome",
        "  limits    JSON only; 16 KB received, 64 KB answered; 20 requests a minute per visitor, for now",
        "  sdk       technas.web and technas.bot only (App(…, sdk=True) adds ctx.technas)"]
    assert "fallback" not in out and "✓ garage_api is ready to deploy. Nothing was sent." in out
    source = (root / "web.py").read_text(encoding="utf-8")
    (root / "web.py").write_text(source.replace('origins=[Origin("https://example.com")], ', ""), encoding="utf-8")
    code, out, _, _ = _run(["check", str(root)])
    assert "  origins   none: no page of another site reads the answers from a browser" in out.splitlines()
    assert "! no origin: no page of another site can read the answers from a browser" in out
    data = json.loads(_run(["check", str(root), "--json"])[1])
    assert data["manifest"]["web"]["origines"] == [] and len(data["warnings"]) == 1


# ── Said everywhere: the guide, the docs, the agent ──────────────────────────────────────────

def test_the_guide_tells_the_web_app_as_text_and_as_data():
    guide = _run(["guide"])[1]
    data = json.loads(_run(["guide", "--json"])[1])
    assert data["version"] == technas.__version__ == "0.11.0" and "—" not in guide
    web = data["web"]
    assert [cls["name"] for cls in web["classes"]] == ["App", "Route", "Request", "Json", "Served", "Origin", "Status", "Method"]
    assert web["manifest"]["web"]["origines"] == ["https://example.com"] and web["event"]["type"] == "web.request"
    assert web["answer"] == {"status": 200, "json": "…"}
    assert {limit["name"] for limit in web["limits"]} == {"web_routes", "web_origins", "web_path", "web_body", "web_answer", "web_visitor",
                                                          "web_calls"}
    compile(web["example"], "guide", "exec")
    for said in ("13. A JSON API (TECHNAS.WEB)", "technas init my_api --web", "technas run my_api --web", "--get /api/tarifs",
                 "Origin.ANY", "Origin.local(5173)", "request.query_as(", "Json.error(Status.NOT_FOUND", "app.test_get(",
                 "16 KB", "64 KB", "20 routes", "5 origins", "for now", "its own counters", "no cookie", "no session",
                 "handle = app.handle", "Unprocessable", "WebError", "port_busy"):
        assert said in guide, said
    run = next(command for command in data["commands"] if command["name"] == "run")
    assert {"--web", "--port", "--get", "--post", "--put", "--patch", "--delete", "--data"} <= {f for o in run["options"] for f in o["flags"]}
    init = next(command for command in data["commands"] if command["name"] == "init")
    assert ["--web"] in [option["flags"] for option in init["options"]]


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_0_11_0(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("@v0.11.0", "technas.web", "App(", "Json(", "Origin(", "Origin.ANY", "Origin.local(", "Status.NOT_FOUND",
                 "Method.", "Request", "@app.get(", "@app.post(", "body=", "request.query_as(", "Json.error(", "handle = app.handle",
                 "app.test_get(", "technas init", "--web", "--port", "--get /api/tarifs", "--post /api/rendez-vous", "--data",
                 "web.request", "web_event(", "422", "16 K", "64 K", "example.com"):
        assert said in text, f"{name}: {said}"
    for gone in ("—", "AWS", "Lambda", "Amazon", "Claude", "Anthropic"):
        assert gone not in text, f"{name}: {gone}"
    lowered = text.lower()
    assert "cookie" in lowered and "session" in lowered and ("for now" in lowered or "pour l'instant" in lowered)


def test_every_public_name_of_technas_web_is_in_the_english_readme_and_in_agents_md():
    import technas.web as web

    for name in ("README.md", "AGENTS.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert [n for n in web.__all__ if n not in text] == [], name


def test_the_agent_plays_a_web_request_and_creates_the_model(tmp_path):
    from technas import mcp

    tools = {tool.name: tool for tool in mcp.TOOLS}
    assert tools["technas_init"].argv({"directory": "x", "web": True}) == ["init", "x", "--web"]
    assert tools["technas_run"].argv({"directory": "x", "post": "/api/rendez-vous", "data": {"service": "vidange"}}) == [
        "run", "x", "--post=/api/rendez-vous", '--data={"service": "vidange"}']
    assert tools["technas_invoke"].argv({"name": NAME, "get": "/api/tarifs"}) == ["invoke", NAME, "--get=/api/tarifs"]
    with pytest.raises(mcp._Refused, match="`data` is an object or a list"):
        tools["technas_run"].argv({"directory": "x", "post": "/a", "data": "text"})
    assert "web" in tools["technas_init"].describe()["inputSchema"]["properties"]
