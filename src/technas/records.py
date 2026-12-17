"""``ctx.records``: what your bot keeps of ONE person for a long time — a history, not a profile.

``ctx.profile`` holds 4,096 bytes; ``ctx.state`` forgets after a day. A record is one entry of a history (one test
taken, one session done), kept by Technas in its database for this bot and this person::

    rec = ctx.records.add("test", {"q": ids, "r": answers}, summary={"score": 14}, ttl=7 * 86400)
    for entry in ctx.records.list(type="test"):       # newest first, without their data
        print(entry.id, entry.created, entry.summary)
    full = ctx.records.get(rec.id)                      # with its data; None when gone
    ctx.records.keep()                                  # every record of this person: no end any more
    ctx.records.keep(ttl=7 * 86400)                     # every record ends in 7 days
    ctx.records.delete(rec.id); ctx.records.clear()

``ttl``: seconds (60 at least), or ``None`` for no end. ``data`` is a JSON object of 16 KB at most, ``summary`` of
512 bytes (what ``list`` shows), ``type`` 1 to 32 characters among ``a-z 0-9 _ . -``. Each call is a request to
Technas (a few hundred milliseconds) and counts in the run's time. In ``bot.test_message`` the records live in
memory (``MemoryRecords``): give ``turn.records`` to the next ``test_message(records=…)``.
"""
from __future__ import annotations

import datetime as _dt
import json
import re
import secrets as _secrets
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional

__all__ = ["Record", "Records", "MemoryRecords", "RecordsError"]

DATA_MAX = 16_384
SUMMARY_MAX = 512
PER_PERSON_MAX = 2_000
_TYPE = re.compile(r"^[a-z0-9_.-]{1,32}$")
_ID = re.compile(r"^[a-f0-9]{24}$")


class RecordsError(ValueError):
    """A record refused before it is kept: what is wrong is in the message."""


@dataclass(frozen=True)
class Record:
    id: str
    type: str
    created: str
    expires: Optional[str]
    summary: Dict[str, Any] = field(default_factory=dict)
    #: The data; ``None`` in a ``list`` (read it with ``get``).
    data: Optional[Dict[str, Any]] = None

    @classmethod
    def _from(cls, raw: Mapping[str, Any]) -> "Record":
        data = raw.get("data")
        return cls(id=str(raw.get("id") or ""), type=str(raw.get("type") or ""), created=str(raw.get("created") or ""),
                   expires=raw.get("expires") if isinstance(raw.get("expires"), str) else None,
                   summary=dict(raw.get("summary") or {}), data=dict(data) if isinstance(data, Mapping) else None)


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _check(type_: Any, data: Any, summary: Any, ttl: Any) -> None:
    """The rules of the server, checked here first: a mistake shows in your tests, not only once deployed."""
    if not isinstance(type_, str) or not _TYPE.match(type_):
        raise RecordsError("type: 1 to 32 characters among a-z 0-9 _ . -")
    if not isinstance(data, Mapping):
        raise RecordsError("data: a dict (JSON object)")
    if _size(data) > DATA_MAX:
        raise RecordsError(f"data: {_size(data)} bytes, {DATA_MAX} at most")
    if summary is not None and not isinstance(summary, Mapping):
        raise RecordsError("summary: a dict (JSON object)")
    if summary and _size(summary) > SUMMARY_MAX:
        raise RecordsError(f"summary: {_size(summary)} bytes, {SUMMARY_MAX} at most")
    _check_ttl(ttl)


def _check_ttl(ttl: Any) -> None:
    if ttl is not None and (isinstance(ttl, bool) or not isinstance(ttl, int) or ttl < 60):
        raise RecordsError("ttl: whole seconds, 60 at least, or None (no end)")


class Records:
    """The records of ONE person for this bot. ``ctx.records``; ``store`` does the keeping."""

    def __init__(self, store: Any, function: str, number: str) -> None:
        self._store, self._function, self._number = store, function, number

    def __repr__(self) -> str:
        return "Records()"                                  # never the number

    def add(self, type: str, data: Mapping[str, Any], *, summary: Optional[Mapping[str, Any]] = None,
            ttl: Optional[int] = None) -> Record:
        _check(type, data, summary, ttl)
        body: Dict[str, Any] = {"type": type, "data": dict(data)}
        if summary:
            body["summary"] = dict(summary)
        if ttl is not None:
            body["ttl"] = ttl
        return Record._from(self._store.add(self._function, self._number, body))

    def list(self, *, type: Optional[str] = None, limit: int = 50) -> List[Record]:
        return [Record._from(x) for x in self._store.list(self._function, self._number, type=type, limit=limit)]

    def get(self, id: str) -> Optional[Record]:
        if not isinstance(id, str) or not _ID.match(id):
            return None
        raw = self._store.get(self._function, self._number, id)
        return Record._from(raw) if raw else None

    def keep(self, *, ttl: Optional[int] = None) -> int:
        """Every record of this person ends in ``ttl`` seconds, or never (``None``). Returns how many."""
        _check_ttl(ttl)
        return int(self._store.keep(self._function, self._number, ttl))

    def delete(self, id: str) -> bool:
        if not isinstance(id, str) or not _ID.match(id):
            return False
        return bool(self._store.delete(self._function, self._number, id))

    def clear(self) -> int:
        """Forget every record of this person in this bot. Returns how many."""
        return int(self._store.clear(self._function, self._number))


def _iso(epoch: Optional[float]) -> Optional[str]:
    if epoch is None:
        return None
    return _dt.datetime.fromtimestamp(epoch, _dt.timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


class MemoryRecords:
    """Records kept in memory, for tests: the same rules as Technas (sizes, ttl, newest first, ended = gone).

    ``clock``: a function that gives the time (epoch seconds), e.g. to see a 7-day record go after 8 days.
    """

    def __init__(self, clock: Optional[Callable[[], float]] = None) -> None:
        self.clock: Callable[[], float] = clock or time.time
        self._kept: Dict[tuple, List[Dict[str, Any]]] = {}
        self._tick = 0

    def __repr__(self) -> str:
        return f"MemoryRecords({sum(len(v) for v in self._kept.values())} records)"

    def _alive(self, function: str, number: str) -> List[Dict[str, Any]]:
        now = self.clock()
        kept = [e for e in self._kept.get((function, number), []) if e["_end"] is None or e["_end"] > now]
        self._kept[(function, number)] = kept
        return kept

    @staticmethod
    def _out(e: Dict[str, Any], data: bool) -> Dict[str, Any]:
        out = {"id": e["id"], "type": e["type"], "created": _iso(e["_at"]), "expires": _iso(e["_end"]),
               "summary": json.loads(json.dumps(e["summary"]))}
        if data:
            out["data"] = json.loads(json.dumps(e["data"]))
        return out

    def add(self, function: str, number: str, body: Mapping[str, Any]) -> Dict[str, Any]:
        kept = self._alive(function, number)
        if len(kept) >= PER_PERSON_MAX:
            raise RecordsError(f"full: {PER_PERSON_MAX} records at most for one person, delete some first")
        now, self._tick = self.clock(), self._tick + 1
        ttl = body.get("ttl")
        e = {"id": _secrets.token_hex(12), "type": body["type"], "_at": now, "_n": self._tick,
             "_end": None if ttl is None else now + ttl, "summary": dict(body.get("summary") or {}),
             "data": json.loads(json.dumps(body["data"]))}
        kept.append(e)
        return self._out(e, True)

    def list(self, function: str, number: str, *, type: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        kept = sorted(self._alive(function, number), key=lambda e: (e["_at"], e["_n"]), reverse=True)
        return [self._out(e, False) for e in kept if type in (None, e["type"])][:max(1, min(int(limit), 200))]

    def get(self, function: str, number: str, id: str) -> Optional[Dict[str, Any]]:
        return next((self._out(e, True) for e in self._alive(function, number) if e["id"] == id), None)

    def keep(self, function: str, number: str, ttl: Optional[int]) -> int:
        kept = self._alive(function, number)
        for e in kept:
            e["_end"] = None if ttl is None else self.clock() + ttl
        return len(kept)

    def delete(self, function: str, number: str, id: str) -> bool:
        kept = self._alive(function, number)
        self._kept[(function, number)] = [e for e in kept if e["id"] != id]
        return len(kept) != len(self._kept[(function, number)])

    def clear(self, function: str, number: str) -> int:
        n = len(self._alive(function, number))
        self._kept.pop((function, number), None)
        return n


class _LiveRecords:
    """The records kept by Technas, through ``Technas().functions.records``."""

    def __init__(self, functions: Any) -> None:
        self._api = functions.records

    def add(self, function: str, number: str, body: Mapping[str, Any]) -> Dict[str, Any]:
        return self._api.add(function, number, body)

    def list(self, function: str, number: str, *, type: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        return self._api.list(function, number, type=type, limit=limit)

    def get(self, function: str, number: str, id: str) -> Optional[Dict[str, Any]]:
        return self._api.get(function, number, id)

    def keep(self, function: str, number: str, ttl: Optional[int]) -> int:
        return self._api.keep(function, number, ttl)

    def delete(self, function: str, number: str, id: str) -> bool:
        return self._api.delete(function, number, id)

    def clear(self, function: str, number: str) -> int:
        return self._api.clear(function, number)
