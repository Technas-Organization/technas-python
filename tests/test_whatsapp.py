"""``t.whatsapp``: exact routes and verbs, the key, the bodies, and the errors the server returns."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any, Callable, List

import httpx
import pytest

from technas import Technas
from technas.whatsapp import Flow, FlowState, Lines, Validation, WhatsAppError

SECRET = "tps_test_pk_demo12345678.whsec_demo"
LINE = "1234567890"

FLOW: Flow = {
    "depart": "accueil",
    "mots": {"menu": "accueil"},
    "etapes": {
        "accueil": {
            "actions": [{"type": "choix", "texte": "Bonjour {prenom} ! Que voulez-vous ?",
                         "choix": [{"id": "horaires", "titre": "Nos horaires"},
                                   {"id": "question", "titre": "Une autre question"}]}],
            "suite": {"horaires": "horaires", "question": "poser", "*": "reponse_ia"},
        },
        "horaires": {"actions": [{"type": "texte", "texte": "Lun-sam, 8 h - 19 h."}], "puis": "accueil"},
        "poser": {"actions": [{"type": "texte", "texte": "Posez votre question."}], "suite": {"*": "reponse_ia"}},
        "reponse_ia": {"actions": [{"type": "ia", "consigne": "Réponds en deux phrases."}], "suite": {"*": "reponse_ia"}},
    },
}


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _ok(payload: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _request: httpx.Response(200, json=payload)


def _body(request: httpx.Request) -> Any:
    return json.loads(request.content)


def test_lines_list_reads_the_numbers_and_the_pilot_join_code():
    seen: List[httpx.Request] = []
    t = _client(_ok({"lines": [{"phone_number_id": "1234", "display_number": "+228 90 00 00 00", "pilot": False},
                               {"phone_number_id": "99999", "display_number": "+33 7 58", "pilot": True, "new": 1}],
                     "pilot_join_code": "AB12CD"}), seen)
    lines = t.whatsapp.lines.list()
    assert isinstance(lines, Lines) and lines.pilot_join_code == "AB12CD"
    assert [(x.phone_number_id, x.pilot) for x in lines.lines] == [("1234", False), ("99999", True)]
    (request,) = seen
    assert (request.method, request.url.path) == ("GET", "/v1/whatsapp/lines")
    assert str(request.url).startswith("https://pay-api.technas.fr/")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert request.content == b""


def test_validate_posts_the_flow_and_returns_the_defects():
    seen: List[httpx.Request] = []
    t = _client(_ok({"valid": False, "defects": ["étape `accueil` : une `ia` attend un texte libre"]}), seen)
    result = t.whatsapp.flows.validate(FLOW)
    assert isinstance(result, Validation)
    assert result.valid is False and result.defects == ["étape `accueil` : une `ia` attend un texte libre"]
    (request,) = seen
    assert (request.method, request.url.path) == ("POST", "/v1/whatsapp/flows/validate")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert request.headers["content-type"] == "application/json"
    assert _body(request) == {"flow": FLOW}


def test_get_reads_the_stored_flow():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": True, "flow": FLOW, "not_understood": None}), seen)
    state = t.whatsapp.flows.get(LINE)
    assert state == FlowState(phone_number_id=LINE, configured=True, flow=FLOW, not_understood=None)
    (request,) = seen
    assert (request.method, request.url.path) == ("GET", f"/v1/whatsapp/lines/{LINE}/flow")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"


def test_get_of_a_number_without_flow():
    t = _client(_ok({"phone_number_id": LINE, "configured": False}), [])
    assert t.whatsapp.flows.get(LINE) == FlowState(phone_number_id=LINE, configured=False)


def test_put_sends_the_flow_and_not_understood():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": True}), seen)
    state = t.whatsapp.flows.put(LINE, FLOW, not_understood="Tapez menu pour revenir au début.")
    assert state.configured is True and state.phone_number_id == LINE
    (request,) = seen
    assert (request.method, request.url.path) == ("PUT", f"/v1/whatsapp/lines/{LINE}/flow")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert _body(request) == {"flow": FLOW, "not_understood": "Tapez menu pour revenir au début."}


def test_put_without_not_understood_leaves_the_key_out():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": True}), seen)
    t.whatsapp.flows.put(LINE, FLOW)
    assert _body(seen[0]) == {"flow": FLOW}


def test_remove_deletes_the_flow():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": False}), seen)
    assert t.whatsapp.flows.remove(LINE).configured is False
    (request,) = seen
    assert (request.method, request.url.path) == ("DELETE", f"/v1/whatsapp/lines/{LINE}/flow")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert request.content == b""


def test_invalid_flow_exposes_its_defects():
    defects = ["`depart` : étape inconnue", "étape `poser` : `texte` manque"]
    t = _client(lambda _r: httpx.Response(422, json={"code": "invalid_flow", "message": "Flow refused", "defects": defects}), [])
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.flows.put(LINE, FLOW)
    error = caught.value
    assert (error.code, error.status, error.defects, error.retryable) == ("invalid_flow", 422, defects, False)


def test_invalid_request_exposes_its_errors():
    errors = [{"field": "flow", "message": "required"}]
    t = _client(lambda _r: httpx.Response(422, json={"code": "invalid_request", "message": "Bad body", "errors": errors}), [])
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.flows.put(LINE, FLOW)
    assert (caught.value.code, caught.value.errors, caught.value.defects) == ("invalid_request", errors, [])


@pytest.mark.parametrize("status, code, retryable", [
    (404, "not_found", False), (409, "line_taken", False), (413, "too_large", False),
    (401, "invalid_api_key", False), (429, "rate_limited", True), (503, "unavailable", True),
])
def test_server_errors_keep_their_code_and_status(status: int, code: str, retryable: bool):
    t = _client(lambda _r: httpx.Response(status, json={"code": code, "message": "nope"}), [])
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.flows.remove(LINE)
    assert (caught.value.code, caught.value.status, caught.value.message, caught.value.retryable) == (code, status, "nope", retryable)


def test_an_error_without_json_still_has_a_code():
    t = _client(lambda _r: httpx.Response(502, text="Bad gateway"), [])
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.lines.list()
    assert (caught.value.code, caught.value.status, caught.value.retryable) == ("unavailable", 502, True)


@pytest.mark.parametrize("bad", ["1234", "1" * 31, "12345a", "../lines", "123456/flow", " 123456", "", None, 1234567890])
@pytest.mark.parametrize("method", ["get", "put", "remove"])
def test_an_invalid_number_is_refused_without_any_call(bad: Any, method: str):
    seen: List[httpx.Request] = []
    t = _client(_ok({}), seen)
    call = getattr(t.whatsapp.flows, method)
    with pytest.raises(WhatsAppError) as caught:
        call(bad, FLOW) if method == "put" else call(bad)
    assert (caught.value.code, caught.value.status) == ("not_found", 0)
    assert seen == []


@pytest.mark.parametrize("good", ["12345", "1" * 30])
def test_the_number_bounds_are_accepted(good: str):
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": good, "configured": False}), seen)
    t.whatsapp.flows.get(good)
    assert seen[0].url.path == f"/v1/whatsapp/lines/{good}/flow"


def test_a_flow_that_is_not_an_object_is_refused_without_any_call():
    seen: List[httpx.Request] = []
    t = _client(_ok({}), seen)
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.flows.validate("not a flow")  # type: ignore[arg-type]
    assert caught.value.code == "invalid_request" and seen == []


def test_a_missing_secret_is_refused_without_quoting_it(monkeypatch: pytest.MonkeyPatch):
    for name in ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    seen: List[httpx.Request] = []
    t = Technas("tps_test_oops", http_client=httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200))))
    with pytest.raises(WhatsAppError) as caught:
        t.whatsapp.lines.list()
    assert caught.value.code == "invalid_secret" and "oops" not in str(caught.value) and seen == []


def test_whatsapp_loads_neither_payments_nor_accounts():
    code = (
        "import sys; from technas import Technas; t = Technas('%s'); t.whatsapp;"
        "assert 'technas.whatsapp' in sys.modules;"
        "assert 'technas_pay' not in sys.modules and 'technas_accounts' not in sys.modules;"
        "assert t.whatsapp.test_mode; print('ok')" % SECRET
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr


# ── Connectors ───────────────────────────────────────────────────────────────────────────────

BG_KEY = "bgo_pk_test_abcdefghijklmnop"
LINKED = {"phone_number_id": LINE, "name": "beautygo", "title": "BeautyGo", "config": {}, "secret_fields": ["cle"],
          "preview": {"nom": "Studio Azur", "type": "salon", "prestations": 5}, "connected_at": 1765000000, "new": 1}


def test_connectors_catalog_lists_what_can_be_linked():
    from technas.whatsapp import Connector
    seen: List[httpx.Request] = []
    t = _client(_ok({"connectors": [{"name": "beautygo", "title": "BeautyGo", "summary": "…",
                                     "fields": {"cle": "bgo_pk_…"}, "secret_fields": ["cle"], "new": 1}]}), seen)
    (connector,) = t.whatsapp.connectors.catalog()
    assert isinstance(connector, Connector) and connector.name == "beautygo"
    assert connector.fields == {"cle": "bgo_pk_…"} and connector.secret_fields == ["cle"]
    assert (seen[0].method, seen[0].url.path) == ("GET", "/v1/whatsapp/connectors")


def test_connectors_put_list_and_remove():
    from technas.whatsapp import LineConnector, LineConnectors
    seen: List[httpx.Request] = []
    answers = iter([LINKED, {"phone_number_id": LINE, "connectors": [LINKED]},
                    {"phone_number_id": LINE, "name": "beautygo", "connected": False}])
    t = _client(lambda _request: httpx.Response(200, json=next(answers)), seen)
    linked = t.whatsapp.connectors.put(LINE, "beautygo", {"cle": BG_KEY})
    assert isinstance(linked, LineConnector) and linked.connected and linked.preview["nom"] == "Studio Azur"
    assert linked.secret_fields == ["cle"] and linked.config == {}
    listed = t.whatsapp.connectors.list(LINE)
    assert isinstance(listed, LineConnectors) and [c.name for c in listed.connectors] == ["beautygo"]
    assert t.whatsapp.connectors.remove(LINE, "beautygo").connected is False
    assert [(r.method, r.url.path) for r in seen] == [
        ("PUT", f"/v1/whatsapp/lines/{LINE}/connectors/beautygo"),
        ("GET", f"/v1/whatsapp/lines/{LINE}/connectors"),
        ("DELETE", f"/v1/whatsapp/lines/{LINE}/connectors/beautygo")]
    assert _body(seen[0]) == {"config": {"cle": BG_KEY}}
    assert BG_KEY not in str(seen[0].url)                   # a key never travels in a URL


def test_a_refused_connector_exposes_its_defects():
    t = _client(lambda _r: httpx.Response(422, json={"code": "invalid_connector", "message": "…",
                                                     "defects": ["BeautyGo ne reconnaît pas cette clé"]}), [])
    with pytest.raises(WhatsAppError) as error:
        t.whatsapp.connectors.put(LINE, "beautygo", {"cle": BG_KEY})
    assert error.value.code == "invalid_connector" and error.value.defects == ["BeautyGo ne reconnaît pas cette clé"]


@pytest.mark.parametrize("call", [
    lambda t: t.whatsapp.connectors.put(LINE, "Beauty Go", {}), lambda t: t.whatsapp.connectors.remove(LINE, "../x"),
    lambda t: t.whatsapp.connectors.put("12", "beautygo", {}), lambda t: t.whatsapp.connectors.list("abc"),
    lambda t: t.whatsapp.connectors.put(LINE, "beautygo", "bgo_pk_x"),          # type: ignore[arg-type]
    lambda t: t.whatsapp.flows.validate(FLOW, phone_number_id="12"),
])
def test_bad_connector_arguments_are_refused_without_any_call(call: Callable[[Technas], Any]):
    seen: List[httpx.Request] = []
    with pytest.raises(WhatsAppError) as error:
        call(_client(_ok({}), seen))
    assert error.value.status == 0 and seen == []


def test_validate_against_the_connectors_of_a_number():
    seen: List[httpx.Request] = []
    t = _client(_ok({"valid": False, "defects": ["le connecteur 'beautygo' n'est pas relié sur cette ligne"]}), seen)
    assert t.whatsapp.flows.validate(FLOW, phone_number_id=LINE).valid is False
    assert _body(seen[0]) == {"flow": FLOW, "phone_number_id": LINE}


def test_salon_flow_is_a_complete_flow_you_can_edit():
    from technas.whatsapp import salon_flow
    flow = salon_flow("Studio Azur")
    assert flow["depart"] == "assistant" and set(flow["etapes"]) == {"accueil", "soins", "rdv", "assistant", "humain"}
    welcome = flow["etapes"]["accueil"]["actions"][0]
    assert "Studio Azur" in welcome["texte"] and [c["id"] for c in welcome["choix"]] == ["soins", "rdv", "humain"]
    assert all(len(c["titre"]) <= 20 for c in welcome["choix"])                 # WhatsApp button titles
    for step in ("soins", "assistant"):
        (action,) = flow["etapes"][step]["actions"]
        assert action["type"] == "ia" and action["connecteurs"] == ["beautygo"] and len(action["consigne"]) <= 500
    assert flow["etapes"]["soins"]["actions"][0]["question"]
    assert flow["etapes"]["humain"]["actions"][0]["type"] == "humain"
    assert "debut" in flow["mots"] and "menu" not in flow["mots"]               # `menu` is Technas's on the pilot
    # Every target exists, and every choice has its next step.
    steps = set(flow["etapes"])
    assert set(flow["mots"].values()) <= steps
    assert all(set((s.get("suite") or {}).values()) <= steps for s in flow["etapes"].values())
    custom = salon_flow(welcome="Bienvenue !", handoff="On vous rappelle.", home_word="menu", instruction="Sois bref.")
    assert custom["etapes"]["accueil"]["actions"][0]["texte"] == "Bienvenue !" and "menu" in custom["mots"]
    assert custom["etapes"]["humain"]["actions"][0]["texte"] == "On vous rappelle."
    assert custom["etapes"]["assistant"]["actions"][0]["consigne"] == "Sois bref."
    assert "chez" not in salon_flow()["etapes"]["accueil"]["actions"][0]["texte"]


def test_salon_bot_links_beautygo_then_returns_the_flow_without_storing_it():
    seen: List[httpx.Request] = []
    t = _client(_ok(LINKED), seen)
    flow = t.whatsapp.salon_bot(LINE, BG_KEY)
    assert "Studio Azur" in flow["etapes"]["accueil"]["actions"][0]["texte"]
    (request,) = seen                                        # one call: the link. The flow is yours to put.
    assert (request.method, request.url.path) == ("PUT", f"/v1/whatsapp/lines/{LINE}/connectors/beautygo")
    assert _body(request) == {"config": {"cle": BG_KEY}}
    assert "Chez Awa" in _client(_ok(LINKED), []).whatsapp.salon_bot(LINE, BG_KEY, salon_name="Chez Awa")[
        "etapes"]["accueil"]["actions"][0]["texte"]
