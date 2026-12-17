"""Next version: what a bot keeps of one person for a long time, ``ctx.records`` (17/12/2026).

A history (one entry per test taken), kept by Technas in its database: ``add``, ``list`` (newest first, without
data), ``get``, ``keep`` (every record ends in ``ttl`` seconds, or never), ``delete``, ``clear``. In
``test_message`` the records live in memory and follow the clock of the test. No test reaches a real network."""
from __future__ import annotations

import json
from typing import Any, List

import httpx
import pytest

from technas.bot import Bot, BotError, Context, Message, Reply
from technas.functions import Functions
from technas.records import MemoryRecords, Record, Records, RecordsError

SECRET = "tps_test_pk_x.whsec_y"
DAY = 86400
NOW = 1_766_000_000.0

bot = Bot("anglais")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    words = message.text.split()
    if words[:1] == ["garde"]:
        rec = ctx.records.add("test", {"q": words[1:]}, summary={"n": len(words) - 1}, ttl=7 * DAY)
        return Reply.text(rec.id)
    if words[:1] == ["liste"]:
        return Reply.text(" ".join(f"{r.type}:{r.summary.get('n')}" for r in ctx.records.list()) or "vide")
    if words[:1] == ["relis"]:
        r = ctx.records.get(words[1])
        return Reply.text(json.dumps(r.data) if r else "absent")
    if words[:1] == ["paye"]:
        return Reply.text(str(ctx.records.keep()))
    if words[:1] == ["efface"]:
        return Reply.text(str(ctx.records.clear()))
    return Reply.text("?")


def test_a_record_is_kept_listed_read_and_follows_the_clock_of_the_test():
    t = bot.test_message("garde a1 b2 c3", now=NOW)
    ident = t.reply.texts[0]
    t = bot.test_message("liste", records=t.records, now=NOW + DAY)
    assert t.reply.texts == ("test:3",)
    t = bot.test_message(f"relis {ident}", records=t.records, now=NOW + DAY)
    assert json.loads(t.reply.texts[0]) == {"q": ["a1", "b2", "c3"]}             # same ids, same order
    gone = bot.test_message("liste", records=t.records, now=NOW + 8 * DAY)
    assert gone.reply.texts == ("vide",)                                          # 7 days: gone after 8


def test_keep_lifts_the_end_of_every_record():
    t = bot.test_message("garde a1", now=NOW)
    t = bot.test_message("garde b2", records=t.records, now=NOW + DAY)
    assert bot.test_message("paye", records=t.records, now=NOW + 2 * DAY).reply.texts == ("2",)
    late = bot.test_message("liste", records=t.records, now=NOW + 400 * DAY)
    assert late.reply.texts == ("test:1 test:1",)


def test_each_person_has_their_own_records_and_clear_forgets_them():
    t = bot.test_message("garde a1", now=NOW)
    other = bot.test_message("liste", sender="22890000009", records=t.records, now=NOW)
    assert other.reply.texts == ("vide",)
    assert bot.test_message("efface", records=t.records, now=NOW).reply.texts == ("1",)
    assert bot.test_message("liste", records=t.records, now=NOW).reply.texts == ("vide",)


def test_list_is_newest_first_without_data():
    store = MemoryRecords(clock=lambda: NOW)
    r = Records(store, "anglais", "22890000000")
    first, second = r.add("test", {"a": 1}), r.add("examen", {"b": 2})
    listed = r.list()
    assert [x.id for x in listed] == [second.id, first.id] and all(x.data is None for x in listed)
    assert [x.type for x in r.list(type="test")] == ["test"]
    assert r.get(first.id).data == {"a": 1} and r.get("pas-un-id") is None
    assert r.delete(first.id) and not r.delete(first.id)
    assert repr(r) == "Records()"                                                 # never the number


@pytest.mark.parametrize("args, kw, said", [
    (("Test", {}), {}, "type"),
    (("test", "x"), {}, "data"),
    (("test", {"x": "é" * 9000}), {}, "data"),
    (("test", {}), {"summary": {"x": "a" * 600}}, "summary"),
    (("test", {}), {"ttl": 5}, "ttl"),
    (("test", {}), {"ttl": True}, "ttl"),
])
def test_what_technas_would_refuse_is_refused_here_first(args, kw, said):
    store = MemoryRecords()
    with pytest.raises(RecordsError, match=said):
        Records(store, "anglais", "22890000000").add(*args, **kw)
    assert store.list("anglais", "22890000000") == []


def test_no_person_no_records():
    with pytest.raises(BotError, match="one person"):
        Context.local("anglais").records


def _functions(seen: List[httpx.Request], payload: Any) -> Functions:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=payload)
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer)))


def test_the_client_speaks_the_public_route():
    seen: List[httpx.Request] = []
    entry = {"id": "a" * 24, "type": "test", "created": "2026-12-17T10:00:00Z", "expires": None, "summary": {}, "data": {"q": [1]}}
    f = _functions(seen, {"record": entry, "records": [entry], "changed": 3, "deleted": 2})
    assert f.records.add("anglais", "+228 90 00 00 00", {"type": "test", "data": {"q": [1]}, "ttl": 604800})["id"] == "a" * 24
    assert seen[-1].method == "POST" and seen[-1].url.path == "/v1/functions/anglais/records/22890000000"
    assert json.loads(seen[-1].content) == {"type": "test", "data": {"q": [1]}, "ttl": 604800}
    f.records.list("anglais", "22890000000", type="test", limit=10)
    assert seen[-1].url.params["type"] == "test" and seen[-1].url.params["limit"] == "10"
    assert f.records.get("anglais", "22890000000", "a" * 24)["data"] == {"q": [1]}
    assert seen[-1].url.path.endswith("/records/22890000000/" + "a" * 24)
    n = len(seen)
    assert f.records.get("anglais", "22890000000", "../x") is None and len(seen) == n   # never sent
    assert f.records.keep("anglais", "22890000000") == 3
    assert seen[-1].method == "PATCH" and json.loads(seen[-1].content) == {"ttl": None}
    assert f.records.clear("anglais", "22890000000") == 2 and seen[-1].method == "DELETE"


def test_a_missing_record_reads_as_none():
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"code": "not_found", "message": "No such function"})
    f = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer)))
    assert f.records.get("anglais", "22890000000", "b" * 24) is None
    assert Record._from({"id": "x", "type": "t", "created": "c", "expires": None}).data is None
