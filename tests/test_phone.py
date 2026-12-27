"""Phone calls (0.80.0): ``Channel.PHONE``, ``call.channel`` on the four call events, ``t.phone.numbers.list()`` and
``technas phone``. No network: a false transport answers."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import Technas
from technas.bot import Bot, BotError, CallEnd, CallKeys, CallStart, CallTurn, Channel, KeysEnd, Say
from technas.cli import main
from technas.functions import (FunctionsError, call_end_event, call_keys_event, call_speech_event, call_start_event,
                               run_local)
from technas.phone import Number, NumberMode, Numbers, Phone, PhoneError, PhoneLimitReached

SECRET = "tps_test_pk_demo12345678.whsec_demo"
CALL_OBJECTS = (CallStart, CallTurn, CallKeys, CallEnd)

PHONE_BOT = '''from technas.bot import Bot, CallEnd, CallKeys, CallStart, CallTurn, Channel, Context, Reply, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")


def where(call) -> str:
    return "téléphone" if call.channel is Channel.PHONE else f"autre ({call.channel})"


@bot.on_call_start
def greet(call: CallStart, ctx: Context) -> Say:
    return Say(f"Bonjour, {where(call)}, {call.sender}.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say(f"Entendu, {where(turn)}.")


@bot.on_call_keys
def typed(entry: CallKeys, ctx: Context) -> Say:
    return Say(f"Touches, {where(entry)}.")


@bot.on_call_end
def over(call: CallEnd, ctx: Context) -> Reply:
    return Reply.text(f"Fini, {where(call)}.")


handle = bot.handle
'''


def _folder(tmp_path: Path) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(PHONE_BOT, encoding="utf-8")
    return root


def _bot() -> Bot:
    bot = Bot("accueil")
    bot.on_call_start(lambda call: Say(f"Bonjour {call.channel.value}."))
    bot.on_call_speech(lambda turn: Say(f"Entendu {turn.channel.value}."))
    bot.on_call_keys(lambda entry: Say(f"Touches {entry.channel.value}."))
    bot.on_call_end(lambda call: f"Fini {call.channel.value}.")
    return bot


# ── The constant, and what a call event says ─────────────────────────────────────────────────

def test_phone_is_a_channel_and_never_one_people_write_on():
    assert Channel.PHONE == "phone" and Channel("phone") is Channel.PHONE and Channel.PHONE.value == "phone"
    assert Channel.PHONE not in Bot("accueil").channels
    with pytest.raises(BotError) as caught:
        Bot("accueil", channels=[Channel.PHONE])
    said = str(caught.value)
    assert "'phone' is not a channel people write on" in said
    assert "phone calls are answered with the call handlers" in said and "nothing to declare" in said
    # The hint of a call still going on is still the one of Channel.CALL, and a written channel gets none.
    with pytest.raises(BotError) as caught:
        Bot("accueil", channels=[Channel.CALL])
    assert "phone calls" not in str(caught.value) and "calls are answered with @bot.on_call_speech" in str(caught.value)
    with pytest.raises(BotError) as caught:
        Bot("accueil", channels=["sms"])
    assert str(caught.value).endswith("Channel.TECHNAS_CHAT.")
    with pytest.raises(BotError):
        Bot("accueil", channels=[Channel.WHATSAPP, "phone"])


@pytest.mark.parametrize("kind", CALL_OBJECTS)
def test_each_call_event_says_where_the_call_takes_place(kind):
    assert kind.from_event({"channel": "phone", "from": "33612345678"}).channel is Channel.PHONE
    assert kind.from_event({"channel": "technas_chat"}).channel is Channel.TECHNAS_CHAT
    assert kind.from_event({"channel": "whatsapp"}).channel is Channel.WHATSAPP
    # A Technas of before says nothing: a WhatsApp call, as it always was.
    for silent in ({}, {"channel": None}, {"channel": ""}):
        assert kind.from_event(silent).channel is Channel.WHATSAPP, silent
    # A channel this version does not know yet is kept as its text, as Message.channel does.
    later = kind.from_event({"channel": "radio"}).channel
    assert later == "radio" and not isinstance(later, Channel)
    assert kind().channel is Channel.WHATSAPP


def test_a_hidden_number_is_read_as_technas_names_it():
    call = CallStart.from_event({"type": "call.start", "call": "k3J9xQ2mLp", "channel": "phone", "from": "tel-anonyme-9f2c1a"})
    assert (call.sender, call.channel, call.id) == ("tel-anonyme-9f2c1a", Channel.PHONE, "k3J9xQ2mLp")


def test_the_channel_reaches_the_four_handlers_of_a_hosted_bot(tmp_path):
    root = _folder(tmp_path)
    assert run_local(root, {"type": "call.start", "channel": "phone", "from": "33612345678"}).response["dire"] == \
        "Bonjour, téléphone, 33612345678."
    assert run_local(root, {"type": "call.start", "from": "22890000000"}).response["dire"] == \
        "Bonjour, autre (whatsapp), 22890000000."
    assert run_local(root, {"type": "call.speech", "text": "Allô", "channel": "phone"}).response["dire"] == "Entendu, téléphone."
    assert run_local(root, {"type": "call.speech", "text": "Allô", "channel": "technas_chat"}).response["dire"] == \
        "Entendu, autre (technas_chat)."
    assert run_local(root, {"type": "call.keys", "keys": "1", "channel": "phone"}).response["dire"] == "Touches, téléphone."
    assert run_local(root, {"type": "call.keys", "keys": "1"}).response["dire"] == "Touches, autre (whatsapp)."
    assert run_local(root, {"type": "call.end", "channel": "phone"}).response["actions"][0]["texte"] == "Fini, téléphone."
    assert run_local(root, {"type": "call.end"}).response["actions"][0]["texte"] == "Fini, autre (whatsapp)."
    # The builders write the same wire.
    assert run_local(root, call_start_event("33612345678", channel=Channel.PHONE)).response["dire"] == \
        "Bonjour, téléphone, 33612345678."
    assert run_local(root, call_end_event(channel="phone")).response["actions"][0]["texte"] == "Fini, téléphone."


# ── Played here ──────────────────────────────────────────────────────────────────────────────

def test_the_four_tests_of_a_call_play_a_phone_call():
    bot = _bot()
    assert bot.test_call_start(channel=Channel.PHONE).say.sentence == "Bonjour phone."
    assert bot.test_call_speech("Allô", channel=Channel.PHONE).say.sentence == "Entendu phone."
    assert bot.test_call_keys("1", channel=Channel.PHONE).say.sentence == "Touches phone."
    assert bot.test_call_end(channel=Channel.PHONE).reply.texts == ("Fini phone.",)
    # The text of the constant is taken too, and Technas Chat is a place where calls happen.
    assert bot.test_call_start(channel="phone").say.sentence == "Bonjour phone."
    assert bot.test_call_speech("Allô", channel=Channel.TECHNAS_CHAT).say.sentence == "Entendu technas_chat."


def test_without_a_channel_a_test_plays_a_whatsapp_call_as_before():
    bot = _bot()
    assert bot.test_call_start().say.sentence == "Bonjour whatsapp."
    assert bot.test_call_speech("Allô").say.sentence == "Entendu whatsapp."
    assert bot.test_call_keys("1", end=KeysEnd.TIMEOUT).say.sentence == "Touches whatsapp."
    assert bot.test_call_end(reason="silence").reply.texts == ("Fini whatsapp.",)


@pytest.mark.parametrize("method, arguments", [("test_call_start", ()), ("test_call_speech", ("Allô",)),
                                                ("test_call_keys", ("1",)), ("test_call_end", ())])
def test_a_test_refuses_a_channel_where_nobody_calls(method, arguments):
    for wrong in (Channel.INSTAGRAM, Channel.CALL, "sms", None):
        with pytest.raises(BotError) as caught:
            getattr(_bot(), method)(*arguments, channel=wrong)
        assert f"{method}(channel=" in str(caught.value) and "Channel.PHONE" in str(caught.value), wrong


def test_the_event_builders_write_the_channel():
    assert call_start_event() == {"type": "call.start", "from": "22890000000", "channel": "whatsapp"}
    assert call_start_event("33612345678", channel=Channel.PHONE) == {"type": "call.start", "from": "33612345678", "channel": "phone"}
    assert call_speech_event("Allô", channel="phone")["channel"] == "phone" and call_speech_event("Allô")["channel"] == "whatsapp"
    assert call_keys_event("12", channel=Channel.TECHNAS_CHAT)["channel"] == "technas_chat" and call_keys_event("12")["channel"] == "whatsapp"
    assert call_end_event(channel=Channel.PHONE)["channel"] == "phone" and call_end_event()["channel"] == "whatsapp"
    for build in (call_start_event, lambda **k: call_speech_event("Allô", **k), lambda **k: call_keys_event("1", **k), call_end_event):
        for wrong in ("instagram", Channel.CALL, "sms", None):
            with pytest.raises(FunctionsError) as caught:
                build(channel=wrong)
            assert caught.value.code == "invalid_request" and "whatsapp, phone, technas_chat" in caught.value.message


# ── t.phone ──────────────────────────────────────────────────────────────────────────────────

def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_numbers_list_reads_the_numbers_of_the_account():
    seen: List[httpx.Request] = []
    t = _client(lambda _r: httpx.Response(200, json={"numbers": [{"number": "+33189310788", "mode": "shared", "new": 1},
                                                                  {"number": "+22890000000", "mode": "own"},
                                                                  {"number": "+4420", "mode": "rented"},
                                                                  {"number": "+4930"}]}), seen)
    numbers = t.phone.numbers.list()
    assert isinstance(numbers, Numbers) and all(isinstance(one, Number) for one in numbers.numbers)
    assert [(one.number, one.mode) for one in numbers.numbers] == [("+33189310788", "shared"), ("+22890000000", "own"),
                                                                    ("+4420", "rented"), ("+4930", "shared")]
    assert numbers.numbers[0].mode is NumberMode.SHARED and numbers.numbers[1].mode is NumberMode.OWN
    assert not isinstance(numbers.numbers[2].mode, NumberMode)       # a mode of later is kept as its text
    (request,) = seen
    assert (request.method, str(request.url)) == ("GET", "https://pay-api.technas.fr/v1/phone/numbers")
    # The key part of the secret only, as the other products send it; nothing in the body.
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert request.headers["user-agent"] == f"technas-python/{technas.__version__}"
    assert request.content == b"" and "content-type" not in request.headers
    assert t.phone is t.phone


def test_an_account_without_a_number_reads_an_empty_list():
    for payload in ({"numbers": []}, {}, {"numbers": None}):
        assert _client(lambda _r, p=payload: httpx.Response(200, json=p), []).phone.numbers.list() == Numbers(numbers=[])


def test_a_technas_that_does_not_serve_the_numbers_yet_raises_the_error_of_the_product():
    for answer in (httpx.Response(404), httpx.Response(404, text="Not Found"), httpx.Response(404, json={"detail": "Not Found"})):
        with pytest.raises(PhoneError) as caught:
            _client(lambda _r, a=answer: a, []).phone.numbers.list()
        assert (caught.value.code, caught.value.status, caught.value.retryable) == ("not_found", 404, False)
    with pytest.raises(PhoneError) as caught:
        _client(lambda _r: httpx.Response(404, json={"code": "not_found", "message": "No phone here."}), []).phone.numbers.list()
    assert (caught.value.code, caught.value.message, caught.value.status) == ("not_found", "No phone here.", 404)


def test_the_other_errors_are_those_of_the_other_products():
    with pytest.raises(PhoneError) as caught:
        _client(lambda _r: httpx.Response(401, json={"code": "invalid_secret", "message": "Unknown key."}), []).phone.numbers.list()
    assert (caught.value.code, caught.value.status) == ("invalid_secret", 401)
    with pytest.raises(PhoneError) as caught:
        _client(lambda _r: httpx.Response(503), []).phone.numbers.list()
    assert (caught.value.code, caught.value.retryable) == ("unavailable", True)
    with pytest.raises(PhoneLimitReached) as caught:
        _client(lambda _r: httpx.Response(429, json={"code": "rate_limited", "message": "Slow down."}), []).phone.numbers.list()
    assert isinstance(caught.value, PhoneError) and isinstance(caught.value, technas.LimitReached) and caught.value.status == 429

    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")
    with pytest.raises(PhoneError) as caught:
        _client(down, []).phone.numbers.list()
    assert (caught.value.code, caught.value.status) == ("unavailable", 0)


def test_a_wrong_secret_is_refused_before_any_call_and_never_quoted(monkeypatch):
    for name in ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    seen: List[httpx.Request] = []
    http = httpx.Client(transport=httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200, json={})))
    for secret in ("sk_nothing_like_it", None):
        with pytest.raises(PhoneError) as caught:
            Phone(secret, http_client=http).numbers.list()
        assert caught.value.code == "invalid_secret" and "sk_nothing_like_it" not in str(caught.value)
    assert seen == []
    monkeypatch.setenv("TECHNAS_SECRET", SECRET)
    assert Phone(http_client=http).numbers.list() == Numbers() and seen[0].headers["authorization"] == "Bearer pk_demo12345678"


def test_importing_the_phone_loads_no_other_product():
    import subprocess
    import sys
    loaded = subprocess.run([sys.executable, "-c", "import sys, technas.phone; print(sorted(m for m in sys.modules "
                             "if m.startswith(('technas_pay', 'technas_accounts', 'technas.pay', 'technas.functions', 'technas.bot'))))"],
                            capture_output=True, text=True)
    assert loaded.returncode == 0 and loaded.stdout.strip() == "[]", loaded.stderr


# ── technas phone ────────────────────────────────────────────────────────────────────────────

def _run(argv: List[str], answer: Callable[[httpx.Request], httpx.Response]) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    stdout, stderr = io.StringIO(), io.StringIO()
    phone = Phone(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    code = main(argv, phone=phone, stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def test_the_command_lists_one_number_per_line():
    code, out, err, seen = _run(["phone"], lambda _r: httpx.Response(200, json={
        "numbers": [{"number": "+33189310788", "mode": "shared"}, {"number": "+22890000000", "mode": "own"},
                    {"number": "+4420", "mode": "rented"}]}))
    assert code == 0 and err == ""
    assert out.splitlines()[:3] == ["+33189310788  shared (lent by Technas)", "+22890000000  own (your number)", "+4420  rented"]
    assert "Channel.PHONE" in out.splitlines()[3] and len(out.splitlines()) == 4
    assert [(r.method, r.url.path) for r in seen] == [("GET", "/v1/phone/numbers")]


def test_the_command_says_so_when_the_account_has_no_number():
    code, out, err, _ = _run(["phone"], lambda _r: httpx.Response(200, json={"numbers": []}))
    assert (code, err) == (0, "")
    assert out == "No phone number on this account. Technas gives a number to an account for now: ask Technas for one.\n"


def test_the_command_gives_the_answer_of_technas_as_json():
    payload = {"numbers": [{"number": "+33189310788", "mode": "shared"}]}
    code, out, err, _ = _run(["phone", "--json"], lambda _r: httpx.Response(200, json=payload))
    assert (code, err) == (0, "") and json.loads(out) == payload
    code, out, _, _ = _run(["phone", "--json"], lambda _r: httpx.Response(200, json={"numbers": []}))
    assert code == 0 and json.loads(out) == {"numbers": []}


def test_the_command_fails_as_the_others_do():
    code, out, err, _ = _run(["phone"], lambda _r: httpx.Response(404))
    assert (code, out) == (1, "") and err.startswith("error: not_found: ") and "\nfix: Ask Technas to open phone numbers" in err
    code, out, err, _ = _run(["phone", "--json"], lambda _r: httpx.Response(401, json={"code": "invalid_secret", "message": "Unknown key."}))
    failed = json.loads(err)["error"]
    assert (code, out) == (1, "") and (failed["code"], failed["message"], failed["defects"]) == ("invalid_secret", "Unknown key.", [])
    code, _, err, _ = _run(["phone"], lambda _r: httpx.Response(503))
    assert code == 1 and "error: unavailable:" in err and "hosted bots" not in err.lower()
    # An argument too many is a usage error, with the help of the command.
    code, _, err, seen = _run(["phone", "list"], lambda _r: httpx.Response(200, json={}))
    assert code == 2 and seen == [] and "technas phone --help" in err


def test_the_command_reads_the_secret_of_the_environment_and_needs_no_hosted_bot(monkeypatch):
    for name in ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    stdout, stderr = io.StringIO(), io.StringIO()
    assert main(["phone"], stdout=stdout, stderr=stderr) == 1
    assert "error: invalid_secret:" in stderr.getvalue() and stdout.getvalue() == ""


def test_the_help_and_the_guide_know_the_command():
    stdout = io.StringIO()
    assert main(["--help"], stdout=stdout, stderr=io.StringIO()) == 0
    assert "\n  phone " in stdout.getvalue()
    stdout = io.StringIO()
    assert main(["guide", "--json"], stdout=stdout, stderr=io.StringIO()) == 0
    guide = json.loads(stdout.getvalue())
    phone = next(command for command in guide["commands"] if command["name"] == "phone")
    assert phone["needs_secret"] is True and "technas phone --json" in phone["examples"]
    start = next(one for one in guide["wire"]["events"] if one["event"]["type"] == "call.start")
    assert start["event"]["channel"] == "whatsapp | phone | technas_chat" and "tel-anonyme" in start["rules"]
    assert any("Channel.PHONE" in rule and "t.phone.numbers.list()" in rule for rule in guide["calls"]["honest"])
