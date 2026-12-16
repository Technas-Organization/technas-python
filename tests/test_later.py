"""0.13.0: a bot answers now and comes back later. ``ctx.later(after=…, data=…)`` in a handler of messages asks
Technas to call ``@bot.on_due`` back with a ``Due``; it answers like a message, may say nothing and may ask again.
Technas keeps the feature switched off for now. No test here reaches a real network: the service is a stand-in."""

from __future__ import annotations

import json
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
from technas.bot import Blocked, Bot, BotError, Due, DueTurn, Later, Reply
from technas.functions import FunctionsError, due_event, run_local
from tests.test_cli_calls import NAME, _call, _run
from tests.test_cli_tui import _run as _run_in_a_terminal

LATER_BOT = '''from datetime import timedelta
from typing import Optional

from technas.bot import Bot, Context, Due, Message, Reply

bot = Bot("analyse", fallback="Un instant, je reviens.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.text == "trois":
        for job in ("a", "b", "c", "d"):
            ctx.later(after=5, data={"job": job})
    ctx.later(after=timedelta(seconds=30), data={"job": "a1", "turns": 0})
    return Reply.text("Je lance l'analyse.")


@bot.on_due
def back(due: Due, ctx: Context) -> Optional[Reply]:
    ctx.state["seen"] = due.attempt
    if due.attempt < 2:
        ctx.later(after=10, data=due.data)
        return None
    return Reply.text(f"Analyse {due.data['job']} prête.")


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = LATER_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _bot(**options: object) -> Bot:
    bot = Bot("analyse", **options)  # type: ignore[arg-type]
    bot.on_message(lambda message, ctx: (ctx.later(after=30, data={"job": "a1"}), "Je m'en occupe.")[1])
    return bot


# ── The names, the limits, the objects ───────────────────────────────────────────────────────

def test_the_new_names_and_the_limits():
    for name in ("Due", "Blocked", "Later", "DueTurn", "MIN_LATER", "MAX_LATER", "MAX_LATER_DATA", "MAX_LATER_PER_REPLY",
                 "MAX_LATER_CHAIN", "MAX_LATER_CHAIN_TIME", "LATER_INTERVALS", "MAX_LATER_PER_PERSON",
                 "MAX_LATER_PER_ACCOUNT", "MAX_KEY", "MAX_CANCEL_KEYS", "MAX_RETRIES", "RETRY_DELAYS"):
        assert name in bot_module.__all__, name
    assert (bot_module.MIN_LATER, bot_module.MAX_LATER, bot_module.MAX_LATER_DATA) == (5, 86400, 4096)
    assert (bot_module.MAX_LATER_PER_REPLY, bot_module.MAX_LATER_CHAIN, bot_module.MAX_LATER_CHAIN_TIME) == (3, 100, 86400)
    assert bot_module.LATER_INTERVALS == ((10, 5), (30, 30), (100, 60))
    assert (bot_module.MAX_KEY, bot_module.MAX_CANCEL_KEYS, bot_module.MAX_RETRIES, bot_module.RETRY_DELAYS) == (64, 20, 2, (30, 120))
    assert (bot_module.MAX_LATER_PER_PERSON, bot_module.MAX_LATER_PER_ACCOUNT) == (3, 20)
    assert (Blocked.WINDOW_CLOSED, Blocked.HANDED_OVER) == ("window_closed", "handed_over")
    assert module.DUE_EVENT == "task.due" and "task.due" in module.EVENTS and "due_event" in module.__all__


def test_a_task_due_event_becomes_an_object():
    due = Due.from_event({"type": "task.due", "channel": "whatsapp", "task": "tsk_1", "data": {"job": "a1"}, "attempt": 2,
                          "late": 3, "can_reply": False, "reply_window_s": 0, "blocked": "handed_over",
                          "origin_id": "wamid.9", "from": "22890000000", "name": "Awa", "country": "TG"})
    assert (due.data, due.attempt, due.task, due.can_reply, due.blocked) == ({"job": "a1"}, 2, "tsk_1", False, Blocked.HANDED_OVER)
    assert (due.late, due.reply_window, due.origin.id, due.name, due.country) == (timedelta(seconds=3), timedelta(0), "wamid.9", "Awa", "TG")
    open_one = Due.from_event({"type": "task.due", "can_reply": True, "reply_window_s": 85500, "blocked": None})
    assert open_one.can_reply and open_one.blocked is None and open_one.reply_window == timedelta(seconds=85500)
    assert open_one.origin is None and open_one.attempt == 1


# ── ctx.later: refused at the call ───────────────────────────────────────────────────────────

@dataclass
class Job:
    id: str
    tries: int = 0


def test_later_takes_a_timedelta_or_seconds_and_a_dataclass_is_unfolded():
    bot = Bot("analyse")
    bot.on_message(lambda message, ctx: (ctx.later(after=timedelta(minutes=5), data=Job("a1")), ctx.later(after=30), "ok")[2])
    bot.on_due(lambda due: None)
    turn = bot.test_message("x")
    assert turn.later == (Later(timedelta(minutes=5), {"id": "a1", "tries": 0}), Later(timedelta(seconds=30), None))
    assert turn.wire["plus_tard"] == [{"dans_s": 300, "data": {"id": "a1", "tries": 0}}, {"dans_s": 30, "data": None}]


@pytest.mark.parametrize("asked, said", [
    (lambda ctx: ctx.later(after=4), "from 5 seconds to 24 hours"),
    (lambda ctx: ctx.later(after=86401), "from 5 seconds to 24 hours"),
    (lambda ctx: ctx.later(after=1.5), "whole number of seconds"),
    (lambda ctx: ctx.later(after=True), "a timedelta or a number of seconds"),
    (lambda ctx: ctx.later(after="30"), "a timedelta or a number of seconds"),
    (lambda ctx: ctx.later(after=30, data="x" * 4095), "4,097 bytes as JSON, 4,096 at most"),
    (lambda ctx: ctx.later(after=30, data={1, 2}), "cannot carry the type set"),
    (lambda ctx: ctx.later(after=30, data=float("nan")), "which JSON cannot write"),
    (lambda ctx: [ctx.later(after=5) for _ in range(4)], "3 times at most in one answer"),
])
def test_later_refuses_at_the_call_what_technas_would_refuse(asked, said):
    bot = Bot("analyse")
    bot.on_message(lambda message, ctx: (asked(ctx), "ok")[1])
    bot.on_due(lambda due: None)
    with pytest.raises(BotError, match=said.replace("(", r"\(").replace(".", r"\.")):
        bot.test_message("x")


def test_later_without_on_due_says_what_to_add():
    with pytest.raises(BotError, match="has none: add @bot.on_due"):
        _bot().test_message("x")


def test_later_works_in_a_message_a_turn_of_a_call_and_on_due_only():
    bot = _bot()
    bot.on_due(lambda due: None)
    bot.on_call_speech(lambda turn, ctx: (ctx.later(after=30), "Oui")[1])
    bot.before_reply(lambda message, ctx: ctx.later(after=30))
    assert [one.after for one in bot.test_call_speech("bonjour").later] == [timedelta(seconds=30)]   # a turn of a call may ask one
    with pytest.raises(BotError, match="not in a tool, at the end of a call or in a step into the Technas AI"):
        bot.test_before_reply("bonjour")


def test_a_data_of_4096_bytes_exactly_is_taken():
    bot = Bot("analyse")
    bot.on_message(lambda message, ctx: (ctx.later(after=5, data="é" * 2047), "ok")[1])   # 2 + 2047 * 2 bytes
    bot.on_due(lambda due: None)
    assert len(json.dumps(bot.test_message("x").later[0].data, ensure_ascii=False).encode()) == 4096


# ── on_due ───────────────────────────────────────────────────────────────────────────────────

def test_on_due_answers_like_a_message_says_nothing_or_asks_again():
    bot = _bot()

    @bot.on_due
    def back(due, ctx):
        ctx.state["job"] = due.data["job"]
        if due.attempt == 1:
            ctx.later(after=10, data=due.data)
            return None
        return Reply.text("Prêt.").quote(due.origin)

    first = bot.test_due({"job": "a1"})
    assert isinstance(first, DueTurn) and first.reply is None and not first.sent
    assert first.wire == {"actions": [], "plus_tard": [{"dans_s": 10, "data": {"job": "a1"}}], "etat": {"job": "a1"}}
    second = bot.test_due(first.later[0].data, attempt=2, origin="wamid.1")
    assert second.sent and second.wire == {"actions": [{"type": "texte", "texte": "Prêt."}], "citer": "wamid.1",
                                           "etat": {"job": "a1"}}


def test_when_it_cannot_reply_nothing_is_sent_and_the_memory_is_kept():
    bot = _bot()
    seen = []

    @bot.on_due
    def back(due, ctx):
        seen.append((due.can_reply, due.blocked, due.reply_window))
        ctx.state["result"] = "prêt"
        return "Prêt."

    closed = bot.test_due({"job": "a1"}, can_reply=False)
    handed = bot.test_due({"job": "a1"}, blocked=Blocked.HANDED_OVER)
    assert not closed.sent and not handed.sent and closed.state == {"result": "prêt"} and closed.reply.texts == ("Prêt.",)
    assert seen == [(False, Blocked.WINDOW_CLOSED, timedelta(0)), (False, Blocked.HANDED_OVER, timedelta(0))]
    assert bot.test_due({"job": "a1"}).sent and seen[-1] == (True, None, timedelta(seconds=85500))


def test_test_due_refuses_what_technas_never_sends():
    bot = _bot()
    bot.on_due(lambda due: None)
    for kwargs, said in (({"attempt": 0}, "1st to the 100th"), ({"attempt": 101}, "1st to the 100th"),
                         ({"blocked": "later"}, "Blocked.WINDOW_CLOSED"), ({"can_reply": "yes"}, "True or False"),
                         ({"key": "a b"}, "a key is a short text"), ({"key": "x" * 65}, "a key is a short text"),
                         ({"retry": 3}, "0 the first time"), ({"retry": True}, "0 the first time")):
        with pytest.raises(BotError, match=said):
            bot.test_due({"job": "a1"}, **kwargs)
    with pytest.raises(BotError, match="4,096 at most"):
        bot.test_due("x" * 5000)


def test_the_manifest_declares_task_due_and_on_due_needs_a_handler_of_messages():
    bot = _bot()
    assert "task.due" not in bot.manifest()["evenements"]
    bot.on_due(lambda due: None)
    assert bot.manifest()["evenements"] == ["whatsapp.message", "task.due"]
    alone = Bot("analyse")
    alone.on_due(lambda due: None)
    with pytest.raises(BotError, match="has @bot.on_due and nothing that answers a written message"):
        alone.manifest()
    with pytest.raises(BotError, match="ONE @bot.on_due"):
        bot.on_due(lambda due: None)


def test_handle_plays_task_due_as_technas_sends_it():
    bot = _bot()
    bot.on_due(lambda due, ctx: f"Prêt {due.data['job']} ({due.attempt})")
    wire = bot.handle({"type": "task.due", "data": {"job": "a1"}, "attempt": 3, "can_reply": True, "blocked": None,
                       "reply_window_s": 80000, "from": "22890000000"}, None)
    assert wire == {"actions": [{"type": "texte", "texte": "Prêt a1 (3)"}]}


# ── The manifest, the event, run, check, invoke, chat ────────────────────────────────────────

def test_a_manifest_with_task_due_is_checked_like_the_hub_checks_it():
    base = {"nom": "analyse", "runtime": "python", "entree": "bot.py"}
    assert module._manifest_defects({**base, "evenements": ["whatsapp.message", "task.due"]}) == []
    assert any("\"task.due\" without \"whatsapp.message\"" in defect
               for defect in module._manifest_defects({**base, "evenements": ["connector.tool", "task.due"]}))


def test_the_event_builder_writes_the_wire_and_refuses_what_technas_refuses():
    assert due_event({"job": "a1"}, attempt=2, state={"a": 1}) == {"type": "task.due", "data": {"job": "a1"}, "attempt": 2,
                                                                  "from": "22890000000", "name": "Test", "state": {"a": 1}}
    assert due_event(None, key="report")["key"] == "report"
    for kwargs in ({"data": "x" * 4095}, {"data": float("nan")}, {"attempt": 0}, {"attempt": 101}, {"attempt": True},
                   {"key": "a b"}):
        with pytest.raises(FunctionsError):
            due_event(**kwargs)


def test_run_local_completes_the_event_as_the_server_does(tmp_path):
    run = run_local(_folder(tmp_path), due_event({"job": "a1"}))
    assert run.ok and run.response == {"actions": [], "plus_tard": [{"dans_s": 10, "data": {"job": "a1"}}], "etat": {"seen": 1}}


def test_run_plays_a_reminder_and_says_how_to_play_the_next_one(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--message", "go"])
    assert (code, err, seen) == (0, "", []) and "Bot › Je lance l'analyse." in out
    assert f"reminder in 30 s · {{\"job\":\"a1\",\"turns\":0}} (play it: technas run {root} --due '{{\"job\":\"a1\",\"turns\":0}}')" in out
    code, out, _, _ = _run(["run", str(root), "--due", '{"job": "a1"}'])
    assert code == 0 and out.startswith("Reminder · attempt 1 · {\"job\":\"a1\"}\n      nothing sent\n")
    assert f"--due '{{\"job\":\"a1\"}}' --attempt 2)" in out
    code, out, _, _ = _run(["run", str(root), "--due", '{"job": "a1"}', "--attempt", "2"])
    assert code == 0 and "Bot › Analyse a1 prête." in out


@pytest.mark.parametrize("argv, said", [
    (["--due", "{nope"], "--due is the data of the reminder as JSON"),
    (["--due", "{}", "--attempt", "101"], "--due: attempt is a whole number from 1 to 100"),
    (["--due", "{}", "--key", "a b"], "--due: key is 1 to 64 characters"),
    (["--message", "x", "--key", "report"], "--key goes with --due, --callback or --status"),
    (["--message", "x", "--attempt", "2"], "--attempt goes with --due"),
])
def test_run_refuses_a_wrong_reminder(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_a_bot_without_on_due_cannot_play_a_reminder(tmp_path):
    root = _folder(tmp_path, LATER_BOT.replace("@bot.on_due\n", ""))
    with pytest.raises(FunctionsError, match="add @bot.on_due above a function"):
        run_local(root, due_event({"job": "a1"}))


def test_check_says_the_bot_is_called_back_and_that_technas_has_opened_it(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0 and "task.due" in out
    assert "your code is called back after ctx.later (on_due); played again 2 times at most if it fails" in out and "switched off" not in out


def test_invoke_sends_the_reminder_to_the_version_in_service():
    code, out, _, seen = _run(["invoke", NAME, "--due", '{"job": "a1"}', "--attempt", "2"])
    assert code == 0 and json.loads(seen[0].content)["event"] == {"type": "task.due", "data": {"job": "a1"}, "attempt": 2,
                                                                  "from": "22890000000", "name": "Test"}


def test_chat_plays_a_reminder_with_slash_due_and_after_a_hand_off_nothing_is_sent(tmp_path):
    root = _folder(tmp_path)
    code, out, err, _ = _run_in_a_terminal(["chat", str(root)], terminal=True, typed="go\n/due\n/due\n/due\n")
    plain = _tui.strip(out).replace("\r", "\n")
    assert (code, err) == (0, "")
    assert "A reminder (ctx.later) plays after its delay; /due plays it now." in plain
    assert "reminder in 30 s  (/due plays it now)" in plain and "reminder in 10 s  (/due plays it now)" in plain
    assert "Reminder · attempt 1 · {\"job\":\"a1\",\"turns\":0}" in plain and "nothing sent" in plain
    assert "Reminder · attempt 2 · " in plain and "Bot › Analyse a1 prête." in plain
    assert "no reminder is waiting: ctx.later(…) asks one" in plain


def test_read_line_wakes_up_when_a_reminder_is_due_on_a_real_input():
    import os

    reading, writing = os.pipe()
    with os.fdopen(reading, "r") as stdin, os.fdopen(writing, "w"):
        assert _tui.read_line(stdin, 0.01) == _tui.WOKEN


def test_the_help_and_the_mcp_server_know_the_reminder(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--due DATA_JSON" in helped and "--attempt N" in helped, command
        assert f"technas {command} my_bot --due" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"due", "attempt"} <= set(tools[name].properties) and "`due`" in tools[name].description
    text, failed = _call("technas_run", {"directory": str(_folder(tmp_path)), "due": {"job": "a1"}, "attempt": 2})
    assert not failed and json.loads(text)["response"]["actions"] == [{"type": "texte", "texte": "Analyse a1 prête."}]


# ── The guide, the model, the docs ───────────────────────────────────────────────────────────

def test_the_guide_tells_the_reminder_as_it_is():
    said = _guide.WRITING["later"]
    for part in ("ctx.later(after=timedelta(minutes=5)", "@bot.on_due", "plays it again 2 times", "does no harm", "can_reply",
                 "100 at most", "ctx.cancel(", "due.key", "ctx.state is kept",
                 "During a voice call too", "say it yourself", "Prefer ctx.callback", "bot.test_due("):
        assert part in said, part
    assert "switched off" not in said
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert events["task.due"]["answer"]["plus_tard"] == [{"dans_s": 60, "data": {"job": "a1"}, "cle": "report"}]
    assert events["task.due"]["answer"]["annuler"] == {"rappels": ["report"], "retours": True}
    assert events["task.due"]["event"]["retry"] == 0
    assert "task.due" in _guide.WIRE["manifest"]["evenements"]
    limits = {limit["name"]: limit["value"] for limit in _guide.limits()}
    assert (limits["later_delay"], limits["later_data"], limits["later_per_reply"], limits["later_chain"]) == ([5, 86400], 4096, 3, 100)
    assert (limits["later_chain_time"], limits["key"], limits["cancel_keys"]) == (24, 64, 20)
    assert (limits["later_per_person"], limits["later_per_account"]) == (3, 20)


def test_the_complete_model_shows_a_long_job_without_sleeping():
    model = _templates.PYTHON_MORE
    for shown in ("@bot.on_due", "def report_due(due: Due, ctx: Context) -> Optional[Reply]:", "ctx.later(after=LOOK_AGAIN, data=report, key=Job.REPORT)", "ctx.cancel(Job.REPORT)",
                  "C'est annulé.", "GIVE_UP",
                  "if not due.can_reply:", "ctx.state[Kept.REPORT] = result", "Never wait with time.sleep: a run has 30 seconds at most",
                  "technas run . --message \"bilan\"", "restez en ligne", "due.on_call"):
        assert shown in model, shown
    assert "sleep(" not in model
    tests = _templates.PYTHON_TEST
    for shown in ("bot.test_due(", "can_reply=False", "started.later[0]"):
        assert shown in tests, shown


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_reminder(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("ctx.later(", "@bot.on_due", "bot.test_due(", "--due", "can_reply", "Blocked.WINDOW_CLOSED",
                 f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    for gone in ("\u2014", "AWS", "Lambda", "Amazon"):
        assert gone not in text, f"{name}: {gone}"
