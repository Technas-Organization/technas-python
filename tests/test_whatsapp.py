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
