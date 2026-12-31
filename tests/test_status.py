"""0.15.0: what became of a message, and the 24 hours of WhatsApp.

``Reply.track(key)`` asks Meta's statuses for the LAST message of a reply; ``@bot.on_status`` hears them
(sent, delivered, read, failed) and answers nothing. ``ctx.reply_window_until`` says until when a free
message may still go; ``t.whatsapp.reply_window(number)`` says it outside a bot. ``read`` may never come:
nothing here waits for it. No test reaches a real network."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List

import httpx
import pytest

import technas
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, Context, Reply, ReplyError, Status, StatusKind, StatusTurn
from technas.functions import FunctionsError, check, run_local, status_event
from technas.whatsapp import ReplyWindow, WhatsAppError
from tests.test_cli_calls import _run
from tests.test_whatsapp import _client, _ok

NOON = 1797000000.0          # an epoch, as the hub writes them

STATUS_BOT = '''from technas.bot import Bot, Context, Message, Reply, Status, StatusKind

bot = Bot("quiz", fallback="Un souci.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    ctx.state["window"] = ctx.reply_window_until is not None
    return Reply.text("Question 1 ?").track("q1")


@bot.on_status(StatusKind.READ, StatusKind.FAILED)
def heard(status: Status, ctx: Context) -> None:
    ctx.state["last"] = str(status.kind)
    ctx.state["key"] = status.key
    ctx.state["window"] = ctx.reply_window_until is not None
    return None


handle = bot.handle
'''


def _bot(*kinds: StatusKind) -> Bot:
    bot = Bot("quiz", fallback="Un souci.")
    bot.on_message(lambda message, ctx: Reply.text("Question 1 ?").track("q1"))

    def heard(status: Status, ctx: Context) -> None:
        ctx.state.setdefault("seen", []).append((str(status.kind), status.key))
        return None
    (bot.on_status(*kinds) if kinds else bot.on_status)(heard)
    return bot


def _folder(tmp_path: Path, source: str = STATUS_BOT) -> Path:
    root = tmp_path / "quiz"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


# ── The names ─────────────────────────────────────────────────────────────────────────────────

def test_the_new_names_and_the_version():
    for name in ("Status", "StatusKind", "StatusTurn"):
        assert name in bot_module.__all__
    for name in ("STATUS_EVENT", "STATUSES", "status_event"):
        assert name in module.__all__
    assert module.STATUS_EVENT == "whatsapp.status" and module.STATUS_EVENT in module.EVENTS
    assert module.STATUSES == ("sent", "delivered", "read", "failed") == tuple(k.value for k in StatusKind)
    assert technas.__version__ == "0.101.0"


# ── The reply that asks, the manifest ─────────────────────────────────────────────────────────

def test_track_puts_the_key_on_the_wire_and_survives_the_chain():
    reply = Reply.text("Question 1 ?").track("q1").text("Et la 2 ?").quote("wamid.9")
    assert reply.tracked == "q1"
    assert reply.to_wire()["suivre"] == "q1"
    assert "suivre" not in Reply.text("rien").to_wire()
    for wrong in ("", "a" * 65, "q 1", "é"):
        with pytest.raises(BotError, match="Reply.track"):
            Reply.text("x").track(wrong)


def test_the_manifest_lists_the_event_and_only_the_statuses_asked():
    assert "whatsapp.status" in _bot().manifest()["evenements"] and "statuts" not in _bot().manifest()
    manifest = _bot(StatusKind.READ, StatusKind.FAILED).manifest()
    assert manifest["statuts"] == ["read", "failed"] and "whatsapp.status" in manifest["evenements"]
    alone = Bot("seul")
    alone.on_status(lambda status, ctx: None)
    with pytest.raises(BotError, match="@bot.on_message"):
        alone.manifest()


def test_track_without_on_status_is_refused_before_it_leaves():
    bot = Bot("quiz")
    bot.on_message(lambda message, ctx: Reply.text("Question 1 ?").track("q1"))
    with pytest.raises(ReplyError, match="@bot.on_status"):
        bot.test_message("go")


def test_check_refuses_a_wrong_status_manifest(tmp_path):
    base = {"nom": "quiz", "runtime": "python", "entree": "bot.py"}
    for extra, said in (({"evenements": ["whatsapp.status"]}, "without \"whatsapp.message\""),
                        ({"evenements": ["whatsapp.message"], "statuts": ["read"]}, "`statuts` without"),
                        ({"evenements": ["whatsapp.message", "whatsapp.status"], "statuts": ["lu"]}, "`statuts` is a list"),
                        ({"evenements": ["whatsapp.message", "whatsapp.status"], "statuts": ["read", "read"]}, "each once"),
                        ({"evenements": ["whatsapp.message", "whatsapp.status"], "statuts": []}, "`statuts` is a list")):
        assert any(said in d for d in module._manifest_defects({**base, **extra})), extra
    assert not [d for d in module._manifest_defects({**base, "evenements": ["whatsapp.message", "whatsapp.status"],
                                                     "statuts": ["delivered", "read"]}) if "statut" in d]


# ── Hearing a status ──────────────────────────────────────────────────────────────────────────

def test_test_status_plays_the_handler_and_answers_nothing():
    turn = _bot().test_status(StatusKind.READ, key="q1")
    assert isinstance(turn, StatusTurn) and turn.state == {"seen": [["read", "q1"]]}
    assert turn.wire == {"etat": {"seen": [["read", "q1"]]}} and turn.logs == ()


def test_a_kind_the_bot_does_not_receive_is_refused_in_a_test():
    with pytest.raises(BotError, match="Technas would not call it"):
        _bot(StatusKind.READ).test_status(StatusKind.DELIVERED)
    with pytest.raises(BotError, match="FAILED only"):
        _bot().test_status(StatusKind.READ, error_code=131047)


def test_a_status_handler_that_returns_a_reply_is_refused():
    bot = Bot("quiz")
    bot.on_message(lambda message, ctx: "ok")
    bot.on_status(lambda status, ctx: Reply.text("lu !"))
    with pytest.raises(BotError):
        bot.test_status(StatusKind.READ)


def test_handle_reads_the_wire_of_a_status():
    event = {"type": "whatsapp.status", "channel": "whatsapp", "id": "wamid.abc", "key": "q1", "status": "failed",
             "at": int(NOON) + 60, "sent_at": int(NOON), "error": {"code": 131047, "title": "Re-engagement message"},
             "reply_window_until": None, "from": "22890000000", "now": int(NOON), "state": {}}
    seen: List[Status] = []
    bot = Bot("quiz")
    bot.on_message(lambda message, ctx: "ok")
    bot.on_status(lambda status, ctx: seen.append(status))
    assert bot.handle(event, {}) == {}
    status = seen[0]
    assert (status.kind, status.key, status.message_id, status.error_code) == (StatusKind.FAILED, "q1", "wamid.abc", 131047)
    assert status.failed and not status.read
    assert status.at - status.sent_at == timedelta(seconds=60) and status.at.tzinfo is not None


# ── The 24 hours ──────────────────────────────────────────────────────────────────────────────

def test_reply_window_until_is_aware_in_the_bot_time_zone_and_none_once_closed():
    ctx = Context.local("quiz", now=NOON, reply_window_until=NOON + 3600, timezone="Africa/Lome")
    until = ctx.reply_window_until
    assert until is not None and until.tzinfo is not None and until.timestamp() == NOON + 3600
    assert Context.local("quiz", now=NOON, reply_window_until=NOON - 1).reply_window_until is None
    assert Context.local("quiz", now=NOON).reply_window_until is None


def test_the_tests_give_an_open_window_and_a_closed_one_when_the_24_hours_are_over():
    seen = {}
    bot = Bot("quiz")

    def answer(message, ctx):
        seen["message"] = ctx.reply_window_until
        ctx.later(after=30)
        return "ok"
    bot.on_message(answer)
    bot.on_due(lambda due, ctx: seen.__setitem__("due", ctx.reply_window_until))
    bot.test_message("go", now=NOON)
    assert seen["message"].timestamp() == NOON + 24 * 3600 - 15 * 60
    bot.test_due(can_reply=False, now=NOON)
    assert seen["due"] is None


# ── The event to give to invoke, run_local, the command line ─────────────────────────────────

def test_status_event_checks_what_it_is_given():
    assert status_event("read", key="q1") == {"type": "whatsapp.status", "status": "read", "from": "22890000000",
                                              "id": "wamid.essai", "key": "q1"}
    assert status_event(StatusKind.FAILED, error={"code": 131047, "title": "x"})["error"] == {"code": 131047, "title": "x"}
    for wrong in ({"status": "lu"}, {"key": "q 1"}, {"at": -1}, {"error": {"code": 1}}, {"message_id": ""}):
        with pytest.raises(FunctionsError):
            status_event(**{"status": "read", **wrong})


def test_run_local_completes_a_status_as_technas_does(tmp_path):
    root = _folder(tmp_path)
    assert check(root).manifest["statuts"] == ["read", "failed"]
    run = run_local(root, status_event("read", key="q1"))
    assert run.ok, run.logs
    assert run.response == {"etat": {"last": "read", "key": "q1", "window": True}}
    asked = run_local(root, module.message_event("go"))
    assert asked.ok and asked.response["suivre"] == "q1" and asked.response["etat"] == {"window": True}
    (tmp_path / "x").mkdir()
    deaf = STATUS_BOT.split("@bot.on_status")[0].replace('.track("q1")', "") + "handle = bot.handle\n"
    with pytest.raises(FunctionsError, match="@bot.on_status"):
        run_local(_folder(tmp_path / "x", deaf), status_event("read"))


def test_technas_run_plays_a_status(tmp_path):
    root = _folder(tmp_path)
    code, out, err, _ = _run(["run", str(root), "--status", "failed", "--key", "q1", "--json"])
    assert code == 0, err
    assert json.loads(out)["response"]["etat"]["last"] == "failed"
    code, _, err, _ = _run(["run", str(root), "--message", "x", "--status", "read"])
    assert code == 2 and "say what to play" in err


# ── Outside a bot: t.whatsapp.reply_window ────────────────────────────────────────────────────

def test_reply_window_sends_the_number_in_the_body_and_reads_the_answer():
    seen: List[httpx.Request] = []
    t = _client(_ok({"open": True, "until": "2026-12-17T09:45:00Z", "until_ts": 1797500700,
                     "lines": [{"phone_number_id": "1234567890", "until": "2026-12-17T09:45:00Z"}]}), seen)
    window = t.whatsapp.reply_window("+228 90 12 34 56")
    assert isinstance(window, ReplyWindow) and window.open
    assert window.until == datetime.fromtimestamp(1797500700, tz=timezone.utc)
    assert [(line.phone_number_id, line.until.isoformat()) for line in window.lines] == [("1234567890", "2026-12-17T09:45:00+00:00")]
    request = seen[0]
    assert (request.method, request.url.path) == ("POST", "/v1/whatsapp/reply-window")
    assert json.loads(request.content) == {"to": "+22890123456"}
    assert not request.url.query and str(request.url).endswith("/v1/whatsapp/reply-window")   # never in the address


def test_a_closed_or_unknown_number_reads_closed_and_a_wrong_one_never_leaves():
    seen: List[httpx.Request] = []
    t = _client(_ok({"open": False, "until": None, "until_ts": None, "lines": []}), seen)
    window = t.whatsapp.reply_window("22890123456")
    assert (window.open, window.until, window.lines) == (False, None, [])
    for wrong in ("abc", "+12", "", "228901234567890123456789012345678"):
        with pytest.raises(WhatsAppError) as caught:
            t.whatsapp.reply_window(wrong)
        assert caught.value.code == "invalid_request" and wrong not in caught.value.message or wrong == ""
    assert len(seen) == 1


# ── The docs say it ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_every_doc_names_it_and_says_read_may_never_come(name):
    text = (Path(__file__).parent.parent / name).read_text(encoding="utf-8")
    for said in ("@bot.on_status", ".track(", "StatusKind.READ", "reply_window_until", "t.whatsapp.reply_window("):
        assert said in text, (name, said)
    assert ("never come" in text) or ("jamais venir" in text), name
