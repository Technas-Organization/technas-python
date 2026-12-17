"""0.20.0: the documents of a bot, ``ctx.db`` (``technas.db``).

Technas puts in the envelope of each run an address and a token for THIS bot and THIS turn; ``ctx.db`` calls it, the
token in a header, never in the address. The developer writes objects (``Where``, ``Gte``, ``Desc``, ``Set``…), never
operator strings. On this machine, ``bot.test_db`` is a database in memory with the same rules. No test reaches a real
network: the hosted path talks to a server on 127.0.0.1."""
from __future__ import annotations

import dataclasses
import json
import threading
import types
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Dict, List

import pytest

from technas.bot import Bot, Context, Message, Reply
from technas.db import (Asc, DatabaseNotAvailable, DatabaseUnavailable, Desc, Document, DocumentTooLarge, Exists, Gt,
                        Gte, In, Inc, LimitReached, Lt, MemoryDatabase, Ne, NotIn, Or, Push, QueryError,
                        QuotaExceeded, Set, Unset, Where, MAX_DOCUMENT_BYTES)


@dataclasses.dataclass
class Session:
    student: str
    kind: str
    score: int
    questions: List[str] = dataclasses.field(default_factory=list)


def _bot() -> Bot:
    bot = Bot("dodokpo")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        sessions = ctx.db.collection("sessions")
        if message.text == "oublie":
            return Reply.text(f"{ctx.db.forget_person()} effacée(s)")
        if message.text.isdigit():
            sessions.insert(Session(message.sender, "test", int(message.text), ["q1", "q2"]), ttl_days=7)
        mine = sessions.find(Where(student=message.sender), sort=Desc("created_at"))
        return Reply.text(", ".join(str(d["score"]) for d in mine) or "aucune")

    return bot


# ── on this machine ──────────────────────────────────────────────────────────

def test_the_turns_played_here_share_one_database_in_memory():
    bot = _bot()
    assert list(bot.test_message("12").reply.texts) == ["12"]
    assert list(bot.test_message("15").reply.texts) == ["15, 12"]
    assert list(bot.test_message("9", sender="22890000002").reply.texts) == ["9"]
    assert bot.test_db.collection("sessions").count() == 3
    assert list(bot.test_message("oublie").reply.texts) == ["2 effacée(s)"]           # this person only
    assert bot.test_db.collection("sessions").count() == 1
    bot.test_db.clear()
    assert bot.test_db.collections() == {}


def test_a_bot_that_does_not_use_the_database_answers_the_same_wire():
    bot = Bot("echo")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text("ok")

    event = {"type": "whatsapp.message", "text": "x", "from": "22890000001", "state": {}}
    raw = types.SimpleNamespace(function="echo", version=1, secrets={}, deadline=9e9,
                                documents={"url": "https://bot.technas.fr/fonctions/documents", "jeton": "a.b"})
    plain = types.SimpleNamespace(function="echo", version=1, secrets={}, deadline=9e9)
    assert bot.handle(event, raw) == bot.handle(event, plain)


def test_insert_find_get_count_update_delete():
    db = MemoryDatabase()
    sessions = db.collection("sessions")
    first = sessions.insert({"student": "a", "score": 12, "level": {"name": "A2"}})
    assert isinstance(first, Document) and first.id and first["score"] == 12 and first.expires_at is None
    sessions.insert(Session("a", "exam", 15), ttl_days=7)
    sessions.insert({"student": "b", "score": 9})
    assert [d["score"] for d in sessions.find(Where(score=Gte(10)), sort=Desc("score"))] == [15, 12]
    assert [d["score"] for d in sessions.find(sort=Asc("score"), limit=2, skip=1)] == [12, 15]
    assert sessions.get(first.id) == first and sessions.get("nope") is None
    assert sessions.find(Where(level__name="A2"))[0].id == first.id
    assert sessions.count(Or(Where(score=Lt(10)), Where(kind="exam"))) == 2
    assert sessions.count(Where(kind=Exists(False))) == 2 and sessions.count(Where(kind=In("exam", "x"))) == 1
    assert sessions.count(Where(student=Ne("a"))) == 1 and sessions.count(Where(student=NotIn(["a"]))) == 1
    assert sessions.count(Where(score=Gt(100))) == 0
    assert sessions.update(Where(id=first.id), Set(reviewed=True), Inc(score=1), Push(notes="revu"), Unset("level")) == 1
    assert sessions.get(first.id).data == {"student": "a", "score": 13, "reviewed": True, "notes": ["revu"]}
    assert sessions.first(Where(student="a"), sort=Desc("score")).to(Session) == Session("a", "exam", 15)
    assert db.collections() == {"sessions": 3}
    assert sessions.delete(Where(student="b")) == 1 and sessions.delete(Where()) == 2


def test_a_document_past_its_lifetime_is_gone():
    db = MemoryDatabase()
    db.now = 1_000_000.0
    sessions = db.collection("sessions")
    sessions.insert({"a": 1}, ttl_days=7)
    sessions.insert({"a": 2})
    db.now += 8 * 86400
    assert [d["a"] for d in sessions.find()] == [2]


@pytest.mark.parametrize("bad", [
    lambda c: c.insert({"id": "x"}),
    lambda c: c.insert({"$set": 1}),
    lambda c: c.insert({"a.b": 1}),
    lambda c: c.insert("text"),
    lambda c: c.insert({"a": object()}),
    lambda c: c.insert({"a": 1}, ttl_days=0),
    lambda c: c.insert({"a": 1}, ttl_days=True),
    lambda c: c.find({"score": {"$gt": 1}}),            # a dict of operators: objects only
    lambda c: c.find(limit=101),
    lambda c: c.update(Where(), {"$set": {"a": 1}}),
    lambda c: c.update(Where()),
    lambda c: c.update(None, Set(a=1)),
    lambda c: c.delete(None),
    lambda c: c.find(sort="score"),
    lambda c: Set(id=1),
    lambda c: Inc(a="1"),
    lambda c: Where(**{"a b": 1}),
    lambda c: In(*range(101)),
])
def test_a_mistake_raises_here_before_any_call(bad):
    calls: List[Any] = []
    db = MemoryDatabase()
    db._transport = lambda demand: calls.append(demand) or {}
    with pytest.raises(QueryError):
        bad(db.collection("x"))
    assert calls == []


@pytest.mark.parametrize("name", ["Sessions", "1x", "a" * 41, "", "a-b", None])
def test_a_collection_name_is_checked(name):
    with pytest.raises(QueryError):
        MemoryDatabase().collection(name)


def test_the_limits_of_technas_hold_in_memory(monkeypatch):
    db = MemoryDatabase()
    with pytest.raises(DocumentTooLarge):
        db.collection("x").insert({"t": "a" * MAX_DOCUMENT_BYTES})
    import technas.db as module
    monkeypatch.setattr(module, "MAX_COLLECTIONS", 1)
    db.collection("x").insert({})
    with pytest.raises(LimitReached):
        db.collection("y").insert({})
    big = db.collection("x").insert({"t": "a" * (MAX_DOCUMENT_BYTES - 50)})
    with pytest.raises(DocumentTooLarge):
        db.collection("x").update(Where(id=big.id), Push(more="b" * 100))
    assert "more" not in db.collection("x").get(big.id)


# ── hosted: the call to Technas ──────────────────────────────────────────────

class _Hub(BaseHTTPRequestHandler):
    seen: List[Dict[str, Any]] = []
    answer: Any = (200, {"documents": []})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Hub.seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
        status, payload = _Hub.answer
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture
def hub():
    server = HTTPServer(("127.0.0.1", 0), _Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    _Hub.seen = []
    yield f"http://127.0.0.1:{server.server_address[1]}/fonctions/documents"
    server.shutdown()


def _ctx(url: str) -> Context:
    raw = types.SimpleNamespace(function="dodokpo", version=1, secrets={}, deadline=9e9,
                                documents={"url": url, "jeton": "charge.signature"})
    return Context(raw, {"from": "22890000001"})


def test_hosted_each_call_goes_to_technas_with_the_token_in_a_header(hub):
    _Hub.answer = (200, {"documents": [{"id": "65a", "created": "2026-12-17T10:00:00Z", "expires": None,
                                         "document": {"score": 15}}]})
    found = _ctx(hub).db.collection("sessions").find(Where(student="22890000001", score=Gte(10)),
                                                     sort=Desc("created_at"), limit=5)
    assert found[0]["score"] == 15 and found[0].created_at.year == 2026
    seen = _Hub.seen[-1]
    assert seen["path"] == "/fonctions/documents" and "signature" not in seen["path"]
    assert seen["auth"] == "Bearer charge.signature"
    assert seen["body"] == {"op": "find", "collection": "sessions", "limit": 5, "skip": 0,
                            "filter": {"student": "22890000001", "score": {"$gte": 10}}, "sort": [["id", -1]]}


@pytest.mark.parametrize("status, code, kind", [
    (413, "document_too_large", DocumentTooLarge), (409, "limit_reached", LimitReached),
    (429, "quota_exceeded", QuotaExceeded), (422, "invalid_request", QueryError),
    (503, "unavailable", DatabaseUnavailable), (401, "unauthorized", DatabaseNotAvailable),
    (502, "", DatabaseUnavailable),
])
def test_hosted_a_refusal_becomes_a_clear_exception(hub, status, code, kind):
    _Hub.answer = (status, {"error": code, "message": "la phrase de Technas"} if code else {})
    with pytest.raises(kind) as raised:
        _ctx(hub).db.collection("sessions").count()
    if code:
        assert str(raised.value) == "la phrase de Technas"


def test_hosted_technas_out_of_reach_is_unavailable():
    with pytest.raises(DatabaseUnavailable):
        _ctx("http://127.0.0.1:9/fonctions/documents").db.collection("x").count()


def test_a_run_without_access_says_why_on_first_use_only():
    ctx = Context(types.SimpleNamespace(function="x", version=1, secrets={}, deadline=9e9), {})
    sessions = ctx.db.collection("sessions")               # nothing is called yet
    with pytest.raises(DatabaseNotAvailable, match="deploy the bot again"):
        sessions.count()
    assert "jeton" not in repr(ctx) and "charge" not in repr(ctx.db)


def test_the_database_travels_with_the_bot(tmp_path):
    from technas.functions import pack
    import io, zipfile
    (tmp_path / "bot.py").write_text(("from technas.bot import Bot, Reply\nfrom technas.db import Where\nbot = Bot('essai')\n\n"
                                     "@bot.on_message\ndef answer(message, ctx):\n"
                                     "    return Reply.text(str(ctx.db.collection('x').count(Where())))\n\n"
                                     "handle = bot.handle\n"))
    (tmp_path / "technas.json").write_text(json.dumps({"nom": "essai", "runtime": "python", "entree": "bot.py"}))
    names = zipfile.ZipFile(io.BytesIO(pack(tmp_path, cache=False))).namelist()
    assert "technas/db.py" in names and "technas/bot.py" in names
    import technas.db
    import ast, sys
    tree = ast.parse(open(technas.db.__file__).read())
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level}
    import importlib.util
    def stdlib(name):  # sys.stdlib_module_names only exists from Python 3.10
        origin = getattr(importlib.util.find_spec(name), "origin", None) or ""
        return "site-packages" not in origin and "technas" not in origin
    assert all(stdlib(n) for n in imported), imported     # standard library only
