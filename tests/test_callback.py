"""0.13.0: a server that knows how to call back. ``ctx.callback(expires=…, data=…)`` gives a ``Callback`` (``.url``)
to hand to that server; it sends ``POST url`` with a JSON body and nothing else (``signed=True``: a signature too),
and Technas calls ``@bot.on_callback`` with a ``CallbackResult``. Keys replace and ``ctx.cancel`` cancels. Open at Technas, during a call too. No test
here reaches a real network: the service is a stand-in."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest

import technas
from technas import _guide, _templates, _tui, mcp
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Blocked, Bot, BotError, Callback, CallbackResult, CallbackTurn, Reply, callback_signature
from technas.functions import FunctionsError, callback_event, run_local
from tests.test_cli_calls import NAME, _call, _run
from tests.test_cli_tui import _run as _run_in_a_terminal

CALLBACK_BOT = '''from datetime import timedelta
from typing import Optional

from technas.bot import Bot, CallbackResult, Context, Message, Reply

bot = Bot("document", fallback="Un instant, je reviens.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    job = ctx.callback(expires=timedelta(minutes=10), data={"doc": "a1"})
    ctx.log("asked", job.url)
    return Reply.text("Je lance le document.")


@bot.on_callback
def back(result: CallbackResult, ctx: Context) -> Optional[Reply]:
    ctx.state["seen"] = result.attempt
    if result.expired:
        return Reply.text("Cela n'a pas abouti.")
    return Reply.text(f"Document {result.data['doc']} : {result.body['lien']}")


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = CALLBACK_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _bot() -> Bot:
    bot = Bot("document")
    bot.on_message(lambda message, ctx: (ctx.callback(expires=60, data={"doc": "a1"}), "Je m'en occupe.")[1])
    return bot


# ── The names, the limits, the objects ───────────────────────────────────────────────────────

def test_the_new_names_and_the_limits():
    for name in ("Callback", "CallbackResult", "CallbackTurn", "MIN_CALLBACK", "MAX_CALLBACK", "MAX_CALLBACK_DATA",
                 "MAX_CALLBACK_BODY", "MAX_CALLBACK_PER_REPLY", "MAX_CALLBACK_PER_PERSON", "MAX_CALLBACK_PER_ACCOUNT",
                 "CALLBACK_SIGNATURE_HEADER", "callback_signature"):
        assert name in bot_module.__all__, name
    assert (bot_module.MIN_CALLBACK, bot_module.MAX_CALLBACK, bot_module.MAX_CALLBACK_DATA) == (30, 86400, 4096)
    assert (bot_module.MAX_CALLBACK_BODY, bot_module.MAX_CALLBACK_PER_REPLY) == (16384, 2)
    assert (bot_module.MAX_CALLBACK_PER_PERSON, bot_module.MAX_CALLBACK_PER_ACCOUNT) == (3, 20)
    assert module.CALLBACK_EVENT == "task.callback" and "task.callback" in module.EVENTS
    assert "callback_event" in module.__all__


def test_a_task_callback_event_becomes_an_object():
    result = CallbackResult.from_event({
        "type": "task.callback", "channel": "whatsapp", "task": "3f9c", "data": {"doc": "a1"}, "body": {"lien": "L"},
        "expired": False, "expires": 1797003600, "received": 1797001234, "attempt": 2, "can_reply": False,
        "reply_window_s": 0, "blocked": "handed_over", "origin_id": "wamid.9", "from": "22890000000", "name": "Awa",
        "key": "doc", "retry": 1})
    assert (result.data, result.body, result.expired, result.attempt, result.task) == ({"doc": "a1"}, {"lien": "L"}, False, 2, "3f9c")
    assert (result.key, result.retry) == ("doc", 1)
    assert (result.can_reply, result.blocked, result.origin.id, result.name) == (False, Blocked.HANDED_OVER, "wamid.9", "Awa")
    assert result.received.timestamp() == 1797001234 and result.expires.timestamp() == 1797003600
    expired = CallbackResult.from_event({"type": "task.callback", "body": {"x": 1}, "expired": True, "received": 5})
    assert expired.expired and expired.body is None and expired.received is None and expired.can_reply
    assert (expired.key, expired.retry) == (None, 0)


# ── ctx.callback: an address alone, a secret on demand, refused at the call ──────────────────

def test_callback_gives_an_address_on_example_com_here_and_claims_it_in_the_answer():
    bot = _bot()
    bot.on_callback(lambda result: None)
    turn = bot.test_message("x")
    job = turn.callbacks[0]
    assert isinstance(job, Callback) and job.url == f"https://example.com/technas/callbacks/{job.id}"
    assert len(job.id) == 43 and not hasattr(job, "token")
    assert (job.secret, job.signed, job.key) == (None, False, None)
    assert job.expires == timedelta(seconds=60) and job.data == {"doc": "a1"}
    assert turn.wire["retours"] == [{"id": job.id, "expire_s": 60, "data": {"doc": "a1"}}]


def test_the_address_and_the_secret_are_never_shown_by_repr_nor_by_ctx_log():
    bot = Bot("document")

    @bot.on_message
    def answer(message, ctx):
        job = ctx.callback(expires=timedelta(hours=1), signed=True)
        ctx.log("job", job, "url", job.url, "secret", job.secret)
        return "ok"

    bot.on_callback(lambda result: None)
    turn = bot.test_message("x")
    job = turn.callbacks[0]
    assert job.signed and len(job.secret) == 43
    for hidden in (job.id, job.secret, job.url):
        assert hidden not in repr(job) and hidden not in str(job) and hidden not in turn.logs[0]
    assert "https://example.com/technas/callbacks/***" in repr(job)
    assert turn.logs[0].count("***") == 3
    assert turn.wire["retours"] == [{"id": job.id, "expire_s": 3600, "data": None, "signe": True}]


def test_callback_signature_is_the_hmac_sha256_of_the_body_the_hub_checks():
    import hashlib
    import hmac

    body = json.dumps({"lien": "https://example.com/d.pdf"}).encode()
    expected = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert callback_signature("s3cret", body) == expected == callback_signature("s3cret", body.decode())
    assert bot_module.CALLBACK_SIGNATURE_HEADER == "X-Technas-Signature"
    for secret, sent in (("", body), ("s3cret", {"lien": "x"})):
        with pytest.raises(BotError):
            callback_signature(secret, sent)


def test_a_key_replaces_and_cancel_names_what_to_forget():
    from enum import Enum

    class Job(Enum):
        DOC = "doc"

    bot = Bot("document")

    @bot.on_message
    def answer(message, ctx):
        if message.text == "stop":
            ctx.cancel(Job.DOC, "other")
            ctx.cancel("other")
            return "C'est annulé."
        if message.text == "tout":
            ctx.cancel()
            return "Tout est annulé."
        ctx.later(after=30, data=None, key=Job.DOC)
        ctx.callback(expires=60, key="doc")
        return "ok"

    bot.on_due(lambda due: None)
    bot.on_callback(lambda result: None)
    asked = bot.test_message("x")
    assert asked.later[0].key == "doc" and asked.callbacks[0].key == "doc"
    assert asked.wire["plus_tard"][0]["cle"] == "doc" and asked.wire["retours"][0]["cle"] == "doc"
    stop = bot.test_message("stop")
    assert stop.cancelled == ("doc", "other") and not stop.cancelled_all
    assert stop.wire["annuler"] == {"rappels": ["doc", "other"], "retours": ["doc", "other"]}
    everything = bot.test_message("tout")
    assert everything.cancelled_all and everything.wire["annuler"] == {"rappels": True, "retours": True}
    assert bot.test_due(None, key="doc").state == {} and bot.test_callback(None, key=Job.DOC).sent is False


def test_cancel_sends_only_the_kinds_the_bot_has_and_is_refused_where_it_cannot_work():
    bot = Bot("document")
    bot.on_message(lambda message, ctx: (ctx.cancel(), "ok")[1])
    bot.on_callback(lambda result: None)
    assert bot.test_message("x").wire["annuler"] == {"retours": True}
    alone = Bot("document")
    alone.on_message(lambda message, ctx: (ctx.cancel(), "ok")[1])
    with pytest.raises(BotError, match="neither @bot.on_due nor @bot.on_callback"):
        alone.test_message("x")
    many = Bot("document")
    many.on_message(lambda message, ctx: (ctx.cancel(*[f"k{n}" for n in range(21)]), "ok")[1])
    many.on_callback(lambda result: None)
    with pytest.raises(BotError, match="20 keys at most"):
        many.test_message("x")
    twice = Bot("document")
    twice.on_message(lambda message, ctx: (ctx.callback(expires=60, key="a"), ctx.callback(expires=60, key="a"), "ok")[2])
    twice.on_callback(lambda result: None)
    with pytest.raises(BotError, match="one return address per key"):
        twice.test_message("x")
    for wrong in ("a b", "x" * 65, "", 3):
        bad = Bot("document")
        bad.on_message(lambda message, ctx: (ctx.cancel(message.text if message.text != "3" else 3), "ok")[1])
        bad.on_callback(lambda result: None)
        with pytest.raises(BotError, match="a key is a short text"):
            bad.test_message(str(wrong) if wrong != "" else " ")


def test_the_offers_of_technas_are_used_in_order_and_an_empty_list_says_so():
    bot = Bot("document")
    bot.on_message(lambda message, ctx: (ctx.callback(expires=30), ctx.callback(expires=86400), "ok")[2])
    bot.on_callback(lambda result: None)
    offers = [{"id": "a" * 43, "url": "https://bot.technas.fr/fonctions/retours/" + "a" * 43, "secret": "t" * 43},
              {"id": "b" * 43, "url": "https://bot.technas.fr/fonctions/retours/" + "b" * 43, "secret": "u" * 43}]
    wire = bot.handle({"type": "whatsapp.message", "text": "x", "from": "22890000000", "callbacks": offers}, None)
    assert wire["retours"] == [{"id": "a" * 43, "expire_s": 30, "data": None}, {"id": "b" * 43, "expire_s": 86400, "data": None}]
    with pytest.raises(BotError, match="could not prepare a return address"):
        bot.handle({"type": "whatsapp.message", "text": "x", "from": "22890000000", "callbacks": []}, None)
    with pytest.raises(BotError, match="carries no return address"):
        bot.handle({"type": "whatsapp.message", "text": "x", "from": "22890000000"}, None)


@dataclass
class Doc:
    id: str


@pytest.mark.parametrize("asked, said", [
    (lambda ctx: ctx.callback(expires=29), "from 30 seconds to 24 hours"),
    (lambda ctx: ctx.callback(expires=86401), "from 30 seconds to 24 hours"),
    (lambda ctx: ctx.callback(expires=60.5), "whole number of seconds"),
    (lambda ctx: ctx.callback(expires=True), "a timedelta or a number of seconds"),
    (lambda ctx: ctx.callback(expires="60"), "a timedelta or a number of seconds"),
    (lambda ctx: ctx.callback(data="x" * 4095), "4,097 bytes as JSON, 4,096 at most"),
    (lambda ctx: ctx.callback(data={1, 2}), "cannot carry the type set"),
    (lambda ctx: [ctx.callback() for _ in range(3)], "2 times at most in one answer"),
])
def test_callback_refuses_at_the_call_what_technas_would_refuse(asked, said):
    bot = Bot("document")
    bot.on_message(lambda message, ctx: (asked(ctx), "ok")[1])
    bot.on_callback(lambda result: None)
    with pytest.raises(BotError, match=said.replace("(", r"\(").replace(".", r"\.")):
        bot.test_message("x")


def test_a_dataclass_is_unfolded_and_a_timedelta_is_taken():
    bot = Bot("document")
    bot.on_message(lambda message, ctx: (ctx.callback(expires=timedelta(hours=24), data=Doc("a1")), "ok")[1])
    bot.on_callback(lambda result: None)
    assert bot.test_message("x").wire["retours"][0]["expire_s"] == 86400
    assert bot.test_message("x").callbacks[0].data == {"id": "a1"}


def test_callback_without_on_callback_and_where_it_does_not_belong():
    with pytest.raises(BotError, match="has none: add @bot.on_callback"):
        _bot().test_message("x")
    bot = _bot()
    bot.on_callback(lambda result: None)
    bot.on_call_speech(lambda turn, ctx: (ctx.callback(), "Oui")[1])
    bot.before_reply(lambda message, ctx: ctx.callback())
    assert len(bot.test_call_speech("bonjour").callbacks) == 1       # a turn of a call may ask one
    with pytest.raises(BotError, match="not in a tool, at the end of a call or in a step into the Technas AI"):
        bot.test_before_reply("bonjour")


def test_on_due_may_ask_a_callback_and_on_callback_may_ask_later_and_another_callback():
    bot = Bot("document")
    bot.on_message(lambda message, ctx: (ctx.later(after=5), "ok")[1])
    bot.on_due(lambda due, ctx: (ctx.callback(expires=60), None)[1])
    bot.on_callback(lambda result, ctx: (ctx.later(after=5), ctx.callback(expires=60), None)[2])
    assert bot.test_due().wire["retours"][0]["expire_s"] == 60
    again = bot.test_callback({"ok": True})
    assert again.wire["plus_tard"] == [{"dans_s": 5, "data": None}] and len(again.callbacks) == 1
    alone = Bot("document")
    alone.on_message(lambda message: "ok")
    alone.on_callback(lambda result, ctx: (ctx.later(after=5), None)[1])
    with pytest.raises(BotError, match="add @bot.on_due"):
        alone.test_callback({"ok": True})


# ── on_callback, test_callback ───────────────────────────────────────────────────────────────

def test_on_callback_answers_says_nothing_or_keeps_the_result():
    bot = _bot()

    @bot.on_callback
    def back(result, ctx):
        if result.expired:
            return None
        ctx.state["lien"] = result.body["lien"]
        return Reply.text("Prêt.").quote(result.origin)

    done = bot.test_callback({"lien": "L"}, data={"doc": "a1"}, origin="wamid.1")
    assert isinstance(done, CallbackTurn) and done.sent
    assert done.wire == {"actions": [{"type": "texte", "texte": "Prêt."}], "citer": "wamid.1", "etat": {"lien": "L"}}
    expired = bot.test_callback(expired=True)
    assert expired.reply is None and not expired.sent and expired.wire == {"actions": []}
    kept = bot.test_callback({"lien": "L"}, can_reply=False)
    assert not kept.sent and kept.state == {"lien": "L"} and kept.reply.texts == ("Prêt.",)
    handed = bot.test_callback({"lien": "L"}, blocked=Blocked.HANDED_OVER)
    assert not handed.sent


def test_test_callback_refuses_what_technas_never_sends():
    bot = _bot()
    bot.on_callback(lambda result: None)
    for kwargs, said in (({"body": {"a": 1}, "expired": True}, "no body"), ({"expired": "yes"}, "True or False"),
                         ({"attempt": 0}, "1st to the 100th"), ({"blocked": "later"}, "Blocked.WINDOW_CLOSED"),
                         ({"key": "a b"}, "a key is a short text"), ({"retry": 3}, "0 the first time"),
                         ({"can_reply": "yes"}, "True or False"), ({"body": "x" * 17000}, "16,384 at most"),
                         ({"data": "x" * 5000}, "4,096 at most"), ({"body": float("nan")}, "plain JSON")):
        with pytest.raises(BotError, match=said):
            bot.test_callback(**kwargs)


def test_the_manifest_declares_task_callback_alone_and_on_callback_needs_a_handler_of_messages():
    bot = _bot()
    assert "task.callback" not in bot.manifest()["evenements"]
    bot.on_callback(lambda result: None)
    assert bot.manifest()["evenements"] == ["whatsapp.message", "task.callback"]
    alone = Bot("document")
    alone.on_callback(lambda result: None)
    with pytest.raises(BotError, match="has @bot.on_callback and nothing that answers a written message"):
        alone.manifest()
    with pytest.raises(BotError, match="ONE @bot.on_callback"):
        bot.on_callback(lambda result: None)


def test_handle_plays_task_callback_as_technas_sends_it():
    bot = _bot()
    bot.on_callback(lambda result, ctx: f"{result.data['doc']} {result.body['lien']} ({result.attempt})")
    wire = bot.handle({"type": "task.callback", "data": {"doc": "a1"}, "body": {"lien": "L"}, "expired": False,
                       "attempt": 3, "can_reply": True, "blocked": None, "reply_window_s": 80000, "from": "22890000000",
                       "callbacks": []}, None)
    assert wire == {"actions": [{"type": "texte", "texte": "a1 L (3)"}]}


# ── The manifest, the event, run, check, invoke, chat ────────────────────────────────────────

def test_a_manifest_with_task_callback_is_checked_like_the_hub_checks_it():
    base = {"nom": "document", "runtime": "python", "entree": "bot.py"}
    assert module._manifest_defects({**base, "evenements": ["whatsapp.message", "task.callback"]}) == []
    assert any("\"task.callback\" without \"whatsapp.message\"" in defect
               for defect in module._manifest_defects({**base, "evenements": ["connector.tool", "task.callback"]}))


def test_the_event_builder_writes_the_wire_and_refuses_what_technas_refuses():
    assert callback_event({"lien": "L"}, {"doc": "a1"}, attempt=2, state={"a": 1}) == {
        "type": "task.callback", "data": {"doc": "a1"}, "body": {"lien": "L"}, "expired": False, "attempt": 2,
        "from": "22890000000", "name": "Test", "state": {"a": 1}}
    for kwargs in ({"body": "x" * 17000}, {"data": "x" * 4095}, {"body": {"a": 1}, "expired": True},
                   {"expired": "yes"}, {"attempt": 0}, {"attempt": 101}, {"data": float("nan")}, {"key": "a b"}):
        with pytest.raises(FunctionsError):
            callback_event(**kwargs)


def test_run_local_gives_two_addresses_on_example_com_and_masks_the_address(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, module.message_event("doc"))
    assert run.ok and run.response["retours"][0]["expire_s"] == 600 and run.response["retours"][0]["data"] == {"doc": "a1"}
    assert "asked https://example.com/technas/callbacks/***" in run.logs
    played = run_local(root, callback_event({"lien": "L"}, {"doc": "a1"}))
    assert played.ok and played.response["actions"] == [{"type": "texte", "texte": "Document a1 : L"}]


def test_run_plays_a_callback_and_says_how_to_play_it(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--message", "doc"])
    assert (code, err, seen) == (0, "", []) and "Bot › Je lance le document." in out
    assert (f"callback waits 10 min · {{\"doc\":\"a1\"}} (play it: technas run {root} --callback '{{\"ok\":true}}' "
            f"--data '{{\"doc\":\"a1\"}}', or --callback --expired --data '{{\"doc\":\"a1\"}}')") in out
    code, out, _, _ = _run(["run", str(root), "--callback", '{"lien": "L"}', "--data", '{"doc": "a1"}'])
    assert code == 0 and out.startswith("Callback · {\"lien\":\"L\"} · data {\"doc\":\"a1\"}\nBot › Document a1 : L\n")
    code, out, _, _ = _run(["run", str(root), "--callback", "--expired", "--data", '{"doc": "a1"}', "--attempt", "2"])
    assert code == 0 and "Callback · expired: nobody called · data {\"doc\":\"a1\"} · attempt 2" in out
    assert "Bot › Cela n'a pas abouti." in out


@pytest.mark.parametrize("argv, said", [
    (["--callback", "{nope"], "--callback is the body your server sends as JSON"),
    (["--callback", "{}", "--data", "{nope"], "--callback is the body your server sends as JSON"),
    (["--callback", '{"a": 1}', "--expired"], "an expired return address has no body"),
    (["--message", "x", "--expired"], "--expired goes with --callback"),
    (["--callback", "{}", "--attempt", "101"], "--callback: attempt is a whole number from 1 to 100"),
    (["--callback", "{}", "--key", "a b"], "--callback: key is 1 to 64 characters"),
    (["--message", "x", "--data", "{}"], "--data and --origin go with a request"),
])
def test_run_refuses_a_wrong_callback(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_a_bot_without_on_callback_cannot_play_one(tmp_path):
    root = _folder(tmp_path, CALLBACK_BOT.replace("@bot.on_callback\n", "").replace(
        "    job = ctx.callback(expires=timedelta(minutes=10), data={\"doc\": \"a1\"})\n    ctx.log(\"asked\", job.url)\n", ""))
    with pytest.raises(FunctionsError, match="add @bot.on_callback above a function"):
        run_local(root, callback_event({"ok": True}))


def test_check_says_the_server_calls_back_with_nothing_switched_off(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0 and "task.callback" in out
    assert "a server of yours calls the address of ctx.callback once, or it expires (on_callback)\n" in out
    assert "switched off" not in out


def test_invoke_sends_the_callback_to_the_version_in_service():
    code, out, _, seen = _run(["invoke", NAME, "--callback", '{"lien": "L"}', "--data", '{"doc": "a1"}'])
    assert code == 0 and json.loads(seen[0].content)["event"] == {
        "type": "task.callback", "data": {"doc": "a1"}, "body": {"lien": "L"}, "expired": False, "attempt": 1,
        "from": "22890000000", "name": "Test"}


def test_chat_plays_the_call_of_the_server_and_the_expiry(tmp_path):
    root = _folder(tmp_path)
    typed = 'doc\n/callback {"lien": "L"}\n/callback\ndoc\n/callback\n/callback {nope\n'
    code, out, err, _ = _run_in_a_terminal(["chat", str(root)], terminal=True, typed=typed)
    plain = _tui.strip(out).replace("\r", "\n")
    assert (code, err) == (0, "")
    assert "A return address (ctx.callback) is on example.com: /callback BODY_JSON plays the call" in plain
    assert ("callback waits 10 min at https://example.com/technas/callbacks/***  (/callback BODY_JSON plays the call, "
            "/callback its expiry)") in plain
    assert "Callback · {\"lien\":\"L\"} · data {\"doc\":\"a1\"}" in plain and "Bot › Document a1 : L" in plain
    assert "no return address is waiting: ctx.callback(…) asks one" in plain
    assert "Callback · expired: nobody called" in plain and "Bot › Cela n'a pas abouti." in plain
    assert "/callback is followed by the body your server sends, as JSON" in plain
    assert not re.search(r"callbacks/[A-Za-z0-9_-]{43}", plain)     # the address is never shown


def test_the_help_and_the_mcp_server_know_the_callback(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--callback [BODY_JSON]" in helped and "--expired" in helped, command
        assert f"technas {command} my_bot --callback" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"callback", "expired"} <= set(tools[name].properties) and "`callback`" in tools[name].description
    root = _folder(tmp_path)
    text, failed = _call("technas_run", {"directory": str(root), "callback": {"lien": "L"}, "data": {"doc": "a1"}})
    assert not failed and json.loads(text)["response"]["actions"] == [{"type": "texte", "texte": "Document a1 : L"}]
    text, failed = _call("technas_run", {"directory": str(root), "callback": None, "expired": True, "data": {"doc": "a1"}})
    assert not failed and json.loads(text)["response"]["actions"] == [{"type": "texte", "texte": "Cela n'a pas abouti."}]


# ── The guide, the model, the docs ───────────────────────────────────────────────────────────

def test_the_guide_tells_the_callback_as_it_is():
    said = _guide.WRITING["callback"]
    for part in ("ctx.callback(expires=timedelta(hours=1)", "@bot.on_callback", "no other header", "16 KB",
                 "Keep job.url like a secret", "signed=True", "X-Technas-Signature", "callback_signature(",
                 "202", "401", "404", "413", "429", "ONE call", "result.expired", "never show the secret",
                 "Choose ctx.later when your server cannot call back", "result.on_call", "bot.test_callback("):
        assert part in said, part
    assert "switched off" not in said and "witched off" not in json.dumps(_guide.WIRE)
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert events["task.callback"]["answer"]["retours"] == [{"id": "hUE_…", "expire_s": 3600, "data": {"job": "a1"},
                                                             "cle": "document", "signe": False}]
    assert "token" not in json.dumps(_guide.WIRE) and "Bearer" not in json.dumps(_guide.WIRE)
    assert "task.callback" in _guide.WIRE["manifest"]["evenements"]
    limits = {limit["name"]: limit["value"] for limit in _guide.limits()}
    assert (limits["callback_expires"], limits["callback_data"], limits["callback_body"]) == ([30, 86400], 4096, 16)
    assert (limits["callback_per_reply"], limits["callback_per_person"], limits["callback_per_account"]) == (2, 3, 20)


def test_the_complete_model_shows_a_partner_that_calls_back():
    model = _templates.PYTHON_MORE
    for shown in ("@bot.on_callback", "def document_ready(result: CallbackResult, ctx: Context) -> Optional[Reply]:",
                  "job = ctx.callback(expires=timedelta(hours=1)", "if result.expired or not link:",
                  "if not result.can_reply:", "ctx.state[Kept.DOCUMENT] = link", "Choose ctx.later (above)",
                  "Choose ctx.callback", "\"callback_url\": job.url}", "https://api.example.com/documents", "key=Job.DOCUMENT",
                  "technas run . --message \"document\"", "result.on_call", "DOCUMENT_NAME"):
        assert shown in model, shown
    assert "switched off for now" not in model and "remove document_ready" not in model and "token" not in model
    assert "remove report_due" not in model
    tests = _templates.PYTHON_TEST
    for shown in ("bot.test_callback(", "expired=True", "can_reply=False", "started.callbacks[0]"):
        assert shown in tests, shown


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_callback(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("ctx.callback(", "@bot.on_callback", "bot.test_callback(", "--callback", "X-Technas-Signature",
                 "signed=True", "callback_signature(", "ctx.cancel(", ".retry", "202", "401", "404", "413", "429",
                 "CallbackResult"):
        assert said in text, f"{name}: {said}"
    for gone in ("job.token", "Bearer <", "callback_token"):
        assert gone not in text, f"{name}: {gone}"
    for gone in ("—", "AWS", "Lambda", "Amazon", "Claude", "Anthropic"):
        assert gone not in text, f"{name}: {gone}"
    assert technas.__version__ == "0.102.0"
