"""``t.whatsapp.calls``: the voice that answers a number, the keypad and its three choices, the twelve keys."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, List

import httpx
import pytest

from technas import Key, Technas, Voice
from technas._calls import SIGNATURE_HEADER, sign
from technas.whatsapp import ALL_KEYS, CallAnswering, Keypad, KeysPressed, WhatsAppError

SECRET = "tps_test_pk_demo12345678.whsec_demo"
LINE = "1234567890"
URL = "https://shop.example/technas/keys"


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _ok(payload: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _request: httpx.Response(200, json=payload)


def _event(keys: List[str], **more: Any) -> str:
    return json.dumps({"type": "whatsapp.call.keys_pressed", "call_id": "call_9f2", "phone_number_id": LINE,
                       "keys": keys, **more})


# ── The twelve keys ──────────────────────────────────────────────────────────────────────────

def test_the_twelve_keys_and_their_signs():
    assert [k.value for k in ALL_KEYS] == ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "#"]
    assert [k.name for k in Key] == ["ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT",
                                     "NINE", "STAR", "HASH"]
    assert Key.STAR == "*" and Key.HASH == "#" and str(Key.SEVEN) == "7"


# ── The three choices of the keypad, as the server reads them ────────────────────────────────

@pytest.mark.parametrize("keypad, sent", [
    (Keypad.to_voice(), {"tell_voice": True, "accept": [k.value for k in ALL_KEYS]}),
    (Keypad.to_voice_and_app(URL, accept=[Key.ONE, Key.TWO]),
     {"tell_voice": True, "deliver_to": URL, "accept": ["1", "2"]}),
    (Keypad.to_app(URL, accept=[Key.HASH, "4", Key.HASH]), {"tell_voice": False, "deliver_to": URL, "accept": ["#", "4"]}),
])
def test_put_sends_each_choice_of_the_keypad(keypad, sent):
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": True}), seen)
    t.whatsapp.calls.put(LINE, instructions="You answer for Salon Awa.", keypad=keypad)
    assert json.loads(seen[0].content)["keypad"] == sent


def test_put_route_verb_key_and_body():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": True, "instructions": "You answer for Salon Awa.",
                     "greeting": "Salon Awa, bonjour !", "voice": "nina",
                     "keypad": {"tell_voice": False, "deliver_to": URL, "accept": ["1", "#", "A"]}}), seen)
    out = t.whatsapp.calls.put(LINE, instructions="You answer for Salon Awa.", greeting="Salon Awa, bonjour !",
                               voice=Voice.NINA, keypad=Keypad.to_app(URL, accept=[Key.ONE, Key.HASH]))
    request = seen[0]
    assert (request.method, str(request.url)) == ("PUT", f"https://pay-api.technas.fr/v1/whatsapp/lines/{LINE}/calls")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert json.loads(request.content) == {
        "instructions": "You answer for Salon Awa.", "greeting": "Salon Awa, bonjour !", "voice": "nina",
        "keypad": {"tell_voice": False, "deliver_to": URL, "accept": ["1", "#"]}}
    # A key a newer server would add is left out, never an error.
    assert out == CallAnswering(LINE, True, "You answer for Salon Awa.", "Salon Awa, bonjour !", "nina",
                                Keypad(False, URL, (Key.ONE, Key.HASH)))


def test_without_keypad_nothing_about_keys_is_sent():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": True}), seen)
    t.whatsapp.calls.put(LINE, instructions="You answer for Salon Awa.")
    assert json.loads(seen[0].content) == {"instructions": "You answer for Salon Awa."}


def test_get_and_remove():
    seen: List[httpx.Request] = []
    t = _client(_ok({"phone_number_id": LINE, "configured": False}), seen)
    assert t.whatsapp.calls.get(LINE) == CallAnswering(LINE, False)
    assert t.whatsapp.calls.remove(LINE).configured is False
    assert [(r.method, r.url.path) for r in seen] == [("GET", f"/v1/whatsapp/lines/{LINE}/calls"),
                                                      ("DELETE", f"/v1/whatsapp/lines/{LINE}/calls")]
    assert all(not r.content for r in seen)


@pytest.mark.parametrize("arguments", [
    {"instructions": ""},
    {"instructions": "x" * 8001},
    {"instructions": "ok", "greeting": " "},
    {"instructions": "ok", "keypad": {"tell_voice": True}},
    {"instructions": "ok", "keypad": Keypad(False, None)},                 # hidden from the voice, handed to nobody
    {"instructions": "ok", "keypad": Keypad(True, None, ())},
    {"instructions": "ok", "keypad": Keypad.to_voice(accept=["A"])},
    {"instructions": "ok", "keypad": Keypad.to_voice(accept=["12"])},
    {"instructions": "ok", "keypad": Keypad.to_app("http://shop.example/keys")},
    {"instructions": "ok", "keypad": Keypad.to_app(URL + "?token=abc")},
])
def test_what_is_refused_before_any_call(arguments):
    seen: List[httpx.Request] = []
    t = _client(_ok({}), seen)
    with pytest.raises(WhatsAppError) as refused:
        t.whatsapp.calls.put(LINE, **arguments)
    assert refused.value.code == "invalid_request" and refused.value.status == 0
    assert seen == []


def test_a_refused_key_is_never_quoted():
    t = _client(_ok({}), [])
    with pytest.raises(WhatsAppError) as refused:
        t.whatsapp.calls.put(LINE, instructions="ok", keypad=Keypad.to_voice(accept=["4821"]))
    assert "4821" not in str(refused.value)


def test_a_line_that_is_not_digits_never_reaches_a_url():
    seen: List[httpx.Request] = []
    t = _client(_ok({}), seen)
    for call in (t.whatsapp.calls.get, t.whatsapp.calls.remove):
        with pytest.raises(WhatsAppError) as refused:
            call("../admin")
        assert refused.value.code == "not_found"
    assert seen == []


def test_the_errors_of_the_server_come_back_as_they_are():
    t = _client(lambda _r: httpx.Response(404, json={"code": "calls_not_available",
                                                     "message": "Calls are not open on this number"}), [])
    with pytest.raises(WhatsAppError) as refused:
        t.whatsapp.calls.get(LINE)
    assert (refused.value.code, refused.value.status) == ("calls_not_available", 404)


# ── The keys handed to the app ───────────────────────────────────────────────────────────────

def test_keys_pressed_reads_a_signed_delivery_in_the_order_pressed():
    t = Technas(SECRET)
    body = _event(["4", "2", "#"], reference="order-42")
    event = t.whatsapp.calls.keys_pressed(body, sign(body, "whsec_demo"))
    assert event == KeysPressed("call_9f2", LINE, (Key.FOUR, Key.TWO, Key.HASH), "order-42")
    assert event.digits == "42#"
    assert SIGNATURE_HEADER == "X-Technas-Signature"


def test_keys_pressed_accepts_the_raw_bytes():
    t = Technas(SECRET)
    body = _event(["*"]).encode("utf-8")
    assert t.whatsapp.calls.keys_pressed(body, sign(body, "whsec_demo")).keys == (Key.STAR,)


@pytest.mark.parametrize("signature", [
    None, "", "t=abc,s=00", "s=00",
    sign(_event(["1"]), "another_secret"),
    sign(_event(["1"]) + " ", "whsec_demo"),          # signed over another body
    sign(_event(["1"]), "whsec_demo", timestamp=1),   # too old
])
def test_a_wrong_missing_or_old_signature_is_refused(signature):
    t = Technas(SECRET)
    with pytest.raises(WhatsAppError) as refused:
        t.whatsapp.calls.keys_pressed(_event(["1"]), signature)
    assert refused.value.code == "invalid_signature"


def test_a_signed_body_that_is_not_keys_is_refused():
    t = Technas(SECRET)
    body = json.dumps({"type": "payment.succeeded"})
    with pytest.raises(WhatsAppError) as refused:
        t.whatsapp.calls.keys_pressed(body, sign(body, "whsec_demo"))
    assert refused.value.code == "invalid_request"


def test_keys_never_show_in_repr_nor_in_logs(caplog):
    t = Technas(SECRET)
    body = _event(["4", "8", "2", "1"])
    with caplog.at_level(logging.DEBUG):
        event = t.whatsapp.calls.keys_pressed(body, sign(body, "whsec_demo"))
    assert "4821" not in repr(event) and "FOUR" not in repr(event) and "4 hidden" in repr(event)
    # Whatever this module logged (nothing), a code is not in it. httpx made no call here.
    assert not [r for r in caplog.records if r.name.startswith("technas")]


def test_reply_is_the_body_the_route_answers_with():
    assert KeysPressed.reply() == {}
    assert KeysPressed.reply("Order 42 is ready.") == {"note": "Order 42 is ready."}
    assert len(KeysPressed.reply("x" * 5000)["note"]) == 2000
