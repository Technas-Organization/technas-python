"""``technas.db``: the documents of your bot, kept by Technas, read and written from ``ctx.db``.

    from technas.bot import Bot, Context, Message, Reply
    from technas.db import Where, Desc, Gte, Set, Push

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        sessions = ctx.db.collection("sessions")
        sessions.insert({"student": message.sender, "kind": "test", "score": 15}, ttl_days=7)
        last = sessions.find(Where(student=message.sender), sort=Desc("created_at"), limit=20)
        good = sessions.count(Where(student=message.sender, score=Gte(10)))
        sessions.update(Where(id=last[0].id), Set(reviewed=True), Push(notes="revu"))
        sessions.delete(Where(student=message.sender))
        ...

A bot never sees the address nor the password of a database: each call goes to Technas, for THIS bot and THIS
turn only, and Technas talks to the database. Another bot, even yours, cannot read these documents.

What it holds:

- **collections** named in lower case (``"sessions"``, 1 to 40 letters, digits and ``_``), 20 per bot;
- **documents** of plain JSON (a dict, or a dataclass of yours), 32 KB each, 10,000 per collection. ``id`` is the
  one key you cannot use: it is the id Technas gives (``doc.id``);
- a **lifetime** per document: ``ttl_days=7`` and the document is gone after 7 days; without it, it stays until
  your code (or the owner of the bot) deletes it;
- a **safe subset** of queries: equality, ``Gt``, ``Gte``, ``Lt``, ``Lte``, ``Ne``, ``In``, ``NotIn``, ``Exists``,
  ``Or``; sort, limit (100 at most), skip; ``Set``, ``Unset``, ``Inc``, ``Push`` to change documents in place;
- it counts in the **quota of your account** (bytes kept and operations of the day): ``technas`` shows both.

Every document written while a person talks to the bot is tied to that person: ``ctx.db.forget_person()`` deletes
everything this person left in the bot, in one call (a person who asks to be forgotten).

Each call is synchronous and quick (one round trip to Technas): no ``await``. A mistake raises before any call,
on your machine, with a sentence that says what to change (``QueryError``); a limit raises ``LimitReached``,
``QuotaExceeded`` or ``DocumentTooLarge``; Technas out of reach raises ``DatabaseUnavailable``.

On your machine, ``bot.test_message(…)`` gives the bot a database in memory, the same rules included:
``bot.test_db.collection("sessions").count()`` reads what a turn wrote, ``bot.test_db.clear()`` empties it.

This file travels with your code (with ``technas/bot.py``): it imports the standard library only.
"""

from __future__ import annotations

import copy
import dataclasses
import itertools
import json
import math
import re
import time
import urllib.error
import urllib.request

from datetime import date, datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple, Type, TypeVar, Union

__all__ = [
    "Database", "Collection", "Document", "Where", "Or", "Asc", "Desc",
    "Gt", "Gte", "Lt", "Lte", "Ne", "In", "NotIn", "Exists",
    "Set", "Unset", "Inc", "Push", "Sql", "Rows", "Transaction", "Graph", "Node", "Path", "Direction",
    "DatabaseError", "QueryError", "DocumentTooLarge", "LimitReached", "QuotaExceeded", "DatabaseUnavailable",
    "DatabaseNotAvailable", "MemoryDatabase", "Cache", "Lock", "History", "Entry", "Author", "NoConversation",
    "HISTORY_KEEP_DEFAULT", "HISTORY_KEEP_MAX", "HISTORY_TURNS_PER_CALL", "HISTORY_TEXT_MAX",
    "HISTORY_TTL_DEFAULT_S", "HISTORY_TTL_MAX_S",
    "MAX_DOCUMENT_BYTES", "MAX_RESULTS", "MAX_COLLECTIONS", "MAX_DOCUMENTS_PER_COLLECTION", "MAX_TTL_DAYS",
]

#: The limits Technas holds (the same in the database in memory of your tests).
MAX_DOCUMENT_BYTES = 32 * 1024
MAX_RESULTS = 100
DEFAULT_LIMIT = 20
MAX_SKIP = 10_000
MAX_COLLECTIONS = 20
MAX_DOCUMENTS_PER_COLLECTION = 10_000
MAX_UPDATED = 100
MAX_TTL_DAYS = 3650
MAX_LIST = 100
_COLLECTION_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]{0,63}$")
_RESERVED = "id"
_TIMEOUT_S = 5.0

#: Sent with every call: the edge of Technas (Cloudflare) refuses a call without one ("error code: 1010").
_USER_AGENT = "technas-python"


# ── Errors ───────────────────────────────────────────────────────────────────

class _Constant(str, Enum):
    """A value written once, here. It IS its text."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class Direction(_Constant):
    """Which links to follow in a graph (``direction``)."""

    #: From the node. The default.
    OUT = "out"
    #: To the node.
    IN = "in"
    BOTH = "both"


class DatabaseError(Exception):
    """Something the database of the bot refused or could not do. ``code`` is stable, the message says why."""

    code = "database_error"

    def __init__(self, message: str, code: Optional[str] = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class QueryError(DatabaseError):
    """A query, a document or a change that the database does not take: the message says what to change."""

    code = "invalid_request"


class DocumentTooLarge(DatabaseError):
    """A document weighs more than 32 KB as JSON: keep ids rather than texts."""

    code = "document_too_large"


class LimitReached(DatabaseError):
    """20 collections per bot, or 10,000 documents per collection: delete old ones, or give them ``ttl_days``."""

    code = "limit_reached"


class QuotaExceeded(DatabaseError):
    """The quota of the account is used up (bytes kept, or operations of the day)."""

    code = "quota_exceeded"


class DatabaseUnavailable(DatabaseError):
    """Technas could not answer in time: try again in a moment."""

    code = "unavailable"


class DatabaseNotAvailable(DatabaseError):
    """This run has no database: the bot was deployed before ``ctx.db`` existed (deploy again), or the platform
    has not opened it yet."""

    code = "not_available"


class NoConversation(DatabaseError):
    """This turn has no person (a scheduled task, a web request): there is no conversation to read or write."""

    code = "no_conversation"


_ERRORS: Dict[str, Type[DatabaseError]] = {
    "no_conversation": NoConversation,
    "invalid_request": QueryError, "document_too_large": DocumentTooLarge, "limit_reached": LimitReached,
    "quota_exceeded": QuotaExceeded, "unavailable": DatabaseUnavailable, "timeout": DatabaseUnavailable,
    "unauthorized": DatabaseNotAvailable, "not_found": DatabaseNotAvailable, "request_too_large": DocumentTooLarge,
    "too_large": DocumentTooLarge, "conflict": QueryError, "sql_error": QueryError, "forbidden": QueryError,
    "rate_limited": LimitReached,
}


# ── Conditions, sort, changes: objects, never operator strings ───────────────

class _Condition:
    _op = ""

    def __init__(self, value: Any) -> None:
        self.value = value

    def _wire(self) -> Dict[str, Any]:
        return {self._op: _json(self.value, f"{type(self).__name__}(…)")}

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.value!r})"

    def __eq__(self, other: Any) -> bool:
        return type(other) is type(self) and other.value == self.value

    __hash__ = None  # type: ignore[assignment]


class Gt(_Condition):
    """Greater than: ``Where(score=Gt(10))``."""
    _op = "$gt"


class Gte(_Condition):
    """Greater than or equal: ``Where(score=Gte(10))``."""
    _op = "$gte"


class Lt(_Condition):
    """Less than: ``Where(score=Lt(10))``."""
    _op = "$lt"


class Lte(_Condition):
    """Less than or equal: ``Where(score=Lte(10))``."""
    _op = "$lte"


class Ne(_Condition):
    """Not equal: ``Where(kind=Ne("test"))``."""
    _op = "$ne"


class In(_Condition):
    """One of these values: ``Where(kind=In("test", "exam"))``."""
    _op = "$in"

    def __init__(self, *values: Any) -> None:
        if len(values) == 1 and isinstance(values[0], (list, tuple, set, frozenset)):
            values = tuple(values[0])
        if len(values) > MAX_LIST:
            raise QueryError(f"{type(self).__name__}(…) takes {MAX_LIST} values at most (got {len(values)}).")
        super().__init__(list(values))


class NotIn(In):
    """None of these values: ``Where(kind=NotIn("draft"))``."""
    _op = "$nin"


class Exists(_Condition):
    """The field is there (``Exists()``) or not (``Exists(False)``)."""
    _op = "$exists"

    def __init__(self, present: bool = True) -> None:
        if not isinstance(present, bool):
            raise QueryError("Exists(…) takes True or False.")
        super().__init__(present)


def _path(name: str) -> str:
    """A keyword names a field: ``level__name`` is the field ``name`` inside ``level`` (``level.name``)."""
    return name.replace("__", ".")


def _check_path(path: Any, what: str) -> str:
    if path == _RESERVED:
        return path
    if not isinstance(path, str) or not path:
        raise QueryError(f"{what}: a field name is a text.")
    parts = path.split(".")
    if len(parts) > 8 or not all(_SEGMENT_RE.match(p) for p in parts):
        raise QueryError(f"{what}: {path!r} is not a field name (letters, digits, _ and -; a__b for b inside a).")
    return path


class Where:
    """Which documents: every field given must match. ``Where()`` matches every document of the collection.

        Where(student="22890000000")                      equal
        Where(student="22890000000", score=Gte(10))       and
        Where(level__name="B1")                           a field inside a field (level.name)
        Where(id=doc.id)                                  one document, by its id
    """

    def __init__(self, **fields: Any) -> None:
        self.fields: Dict[str, Any] = {}
        for name, value in fields.items():
            self.fields[_check_path(_path(name), "Where(…)")] = value

    @classmethod
    def field(cls, path: str, value: Any) -> "Where":
        """A field named with dots, or a name Python does not take as a keyword: ``Where.field("a-b", 1)``."""
        where = cls()
        where.fields[_check_path(path, "Where.field(…)")] = value
        return where

    def _wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {}
        for path, value in self.fields.items():
            if isinstance(value, _Condition):
                wire[path] = value._wire()
            elif isinstance(value, (Where, Or)):
                raise QueryError("Where(…): a field takes a value or a condition (Gte(10), In(…)), not a Where.")
            else:
                wire[path] = _json(value, "Where(…)")
        return wire

    def __repr__(self) -> str:
        return "Where(" + ", ".join(f"{k}={v!r}" for k, v in self.fields.items()) + ")"


class Or:
    """Any of these: ``Or(Where(kind="test"), Where(kind="exam", score=Gte(10)))``."""

    def __init__(self, *choices: Union[Where, "Or"]) -> None:
        if not choices or len(choices) > MAX_LIST:
            raise QueryError(f"Or(…) takes 1 to {MAX_LIST} Where(…).")
        for choice in choices:
            if not isinstance(choice, (Where, Or)):
                raise QueryError(f"Or(…) takes Where(…) objects, not {type(choice).__name__}.")
        self.choices = list(choices)

    def _wire(self) -> Dict[str, Any]:
        return {"$or": [c._wire() for c in self.choices]}


Filter = Union[Where, Or]


class _Sort:
    _way = 1

    def __init__(self, field: str) -> None:
        self.field = _check_path(_path(field), f"{type(self).__name__}(…)")

    def _wire(self) -> List[Any]:
        return [self.field, self._way]


class Asc(_Sort):
    """Smallest first: ``sort=Asc("score")``. ``Asc("created_at")``: oldest first (the default)."""
    _way = 1


class Desc(_Sort):
    """Largest first: ``sort=Desc("score")``. ``Desc("created_at")``: newest first."""
    _way = -1


class _Change:
    _op = ""

    def __init__(self, **fields: Any) -> None:
        if not fields:
            raise QueryError(f"{type(self).__name__}(…) takes at least one field.")
        self.fields = {}
        for name, value in fields.items():
            path = _check_path(_path(name), f"{type(self).__name__}(…)")
            if path.split(".")[0] == _RESERVED:
                raise QueryError("The id of a document does not change.")
            self.fields[path] = value

    def _wire(self) -> Dict[str, Any]:
        return {self._op: {k: _json(v, f"{type(self).__name__}(…)") for k, v in self.fields.items()}}


class Set(_Change):
    """Give fields a value: ``Set(score=16, level__name="B2")``."""
    _op = "$set"


class Inc(_Change):
    """Add to a number: ``Inc(tries=1)``, ``Inc(credits=-2)``."""
    _op = "$inc"

    def __init__(self, **fields: Union[int, float]) -> None:
        for name, value in fields.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise QueryError(f"Inc({name}=…) takes a number.")
        super().__init__(**fields)


class Push(_Change):
    """Add one value at the end of a list (the list is created): ``Push(answers={"q": "q3", "given": "b"})``."""
    _op = "$push"


class Unset(_Change):
    """Remove fields: ``Unset("draft", "level__name")``."""
    _op = "$unset"

    def __init__(self, *names: str) -> None:
        super().__init__(**{n: "" for n in names})


Change = Union[Set, Inc, Push, Unset]


# ── JSON, as the database keeps it ───────────────────────────────────────────

def _json(value: Any, where: str, depth: int = 0) -> Any:
    """Plain JSON: a dataclass becomes an object, a constant its value, a date its ISO text, a Decimal a number."""
    if depth > 30:
        raise QueryError(f"{where}: nested too deep.")
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, Enum):
        return _json(value.value, where, depth + 1)
    if isinstance(value, int):
        if abs(value) > 2 ** 63 - 1:
            raise QueryError(f"{where}: an integer fits in 64 bits.")
        return int(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise QueryError(f"{where}: {value!r} is not a number JSON can write.")
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _json(getattr(value, f.name), where, depth + 1) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        found = {}
        for key, item in value.items():
            key = key.value if isinstance(key, Enum) else key
            if not isinstance(key, str) or not key or key.startswith("$") or "." in key or len(key) > 200:
                raise QueryError(f"{where}: {key!r} is not a key the database takes (a text, without a leading $ "
                                 "nor a dot, 200 characters at most).")
            found[key] = _json(item, where, depth + 1)
        return found
    if isinstance(value, (list, tuple)):
        return [_json(item, where, depth + 1) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if type(value).__name__ == "Decimal":
        if not value.is_finite():
            raise QueryError(f"{where}: {value!r} is not a number JSON can write.")
        return int(value) if value == value.to_integral_value() else float(value)
    raise QueryError(f"{where}: {type(value).__name__} is not a value the database keeps: give a dataclass, a dict, "
                     "a list, a text, a number, True, False or None.")


def _size(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _document_of(value: Any) -> Dict[str, Any]:
    plain = _json(value, "insert(…)")
    if not isinstance(plain, dict):
        raise QueryError(f"insert(…) takes a dict or a dataclass, not {type(value).__name__}.")
    if _RESERVED in plain:
        raise QueryError("insert(…): \"id\" is the id the database gives (doc.id): name your field otherwise.")
    size = _size(plain)
    if size > MAX_DOCUMENT_BYTES:
        raise DocumentTooLarge(f"The document weighs {size:,} bytes as JSON, {MAX_DOCUMENT_BYTES:,} at most: keep ids "
                               "rather than texts.")
    return plain


def _date(text: Any) -> Optional[datetime]:
    if not isinstance(text, str):
        return None
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


# ── A document ───────────────────────────────────────────────────────────────

T = TypeVar("T")


class Document(Mapping[str, Any]):
    """One document, read-only: ``doc["score"]``, ``doc.get("level")``, ``doc.id``, ``doc.created_at``,
    ``doc.expires_at`` (``None``: no end), ``doc.data`` (a copy as a dict), ``doc.to(Session)`` (your dataclass)."""

    __slots__ = ("id", "created_at", "expires_at", "_data")

    def __init__(self, id: str, data: Mapping[str, Any], created_at: Optional[datetime] = None,
                 expires_at: Optional[datetime] = None) -> None:
        self.id = id
        self.created_at = created_at
        self.expires_at = expires_at
        self._data = dict(data)

    @classmethod
    def _from_wire(cls, wire: Mapping[str, Any]) -> "Document":
        return cls(str(wire["id"]), wire.get("document") or {}, _date(wire.get("created")), _date(wire.get("expires")))

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    @property
    def data(self) -> Dict[str, Any]:
        return copy.deepcopy(self._data)

    def to(self, kind: Type[T]) -> T:
        """The document as your dataclass: the fields it declares, nothing else."""
        if not (dataclasses.is_dataclass(kind) and isinstance(kind, type)):
            raise QueryError(f"Document.to(…) takes a dataclass, not {kind!r}.")
        names = {f.name for f in dataclasses.fields(kind) if f.init}
        return kind(**{k: v for k, v in self._data.items() if k in names})

    def __repr__(self) -> str:
        return f"Document(id={self.id!r}, data={self._data!r})"

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, Document):
            return other.id == self.id and other._data == self._data
        return isinstance(other, Mapping) and dict(other) == self._data

    __hash__ = None  # type: ignore[assignment]


# ── A collection ─────────────────────────────────────────────────────────────

def _filter(where: Optional[Filter], what: str) -> Optional[Dict[str, Any]]:
    if where is None:
        return None
    if not isinstance(where, (Where, Or)):
        raise QueryError(f"{what} takes Where(…) or Or(…), not {type(where).__name__}: e.g. Where(student=…).")
    return where._wire()


def _ttl(ttl_days: Optional[Union[int, float, timedelta]]) -> Optional[float]:
    if ttl_days is None:
        return None
    if isinstance(ttl_days, timedelta):
        ttl_days = ttl_days.total_seconds() / 86400
    if isinstance(ttl_days, bool) or not isinstance(ttl_days, (int, float)) or not 0 < ttl_days <= MAX_TTL_DAYS:
        raise QueryError(f"ttl_days is a number of days, more than 0 and {MAX_TTL_DAYS} at most (or None: no end).")
    return ttl_days


class Collection:
    """The documents of one collection of the bot. Get it with ``ctx.db.collection("sessions")``."""

    def __init__(self, database: "Database", name: str) -> None:
        self._db = database
        self.name = name

    def _call(self, op: str, **fields: Any) -> Dict[str, Any]:
        return self._db._call({"op": op, "collection": self.name, **fields})

    def insert(self, document: Any, *, ttl_days: Optional[Union[int, float, timedelta]] = None) -> Document:
        """Keep a document (a dict or a dataclass). ``ttl_days``: gone after that many days (None: no end).
        Returns the ``Document``, with its ``id``."""
        fields: Dict[str, Any] = {"document": _document_of(document)}
        ttl = _ttl(ttl_days)
        if ttl is not None:
            fields["ttl_days"] = ttl
        return Document._from_wire(self._call("insert", **fields))

    def get(self, id: str) -> Optional[Document]:
        """The document with this id, or ``None``."""
        if not isinstance(id, str):
            raise QueryError(f"get(…) takes the id of a document (doc.id), not {type(id).__name__}.")
        found = self._call("get", id=id).get("document")
        return Document._from_wire(found) if found else None

    def find(self, where: Optional[Filter] = None, *, sort: Union[Asc, Desc, Sequence[Union[Asc, Desc]], None] = None,
             limit: int = DEFAULT_LIMIT, skip: int = 0) -> List[Document]:
        """The documents that match, ``limit`` at most (100). ``sort=Desc("created_at")``: newest first (default:
        oldest first). ``skip``: for the next page."""
        fields: Dict[str, Any] = {"limit": _whole(limit, 1, MAX_RESULTS, "limit"), "skip": _whole(skip, 0, MAX_SKIP, "skip")}
        wire = _filter(where, "find(…)")
        if wire is not None:
            fields["filter"] = wire
        if sort is not None:
            fields["sort"] = _sort(sort)
        return [Document._from_wire(d) for d in self._call("find", **fields)["documents"]]

    def first(self, where: Optional[Filter] = None, *, sort: Union[Asc, Desc, Sequence[Union[Asc, Desc]], None] = None
              ) -> Optional[Document]:
        """The first document that matches, or ``None``: ``first(Where(student=…), sort=Desc("created_at"))``."""
        found = self.find(where, sort=sort, limit=1)
        return found[0] if found else None

    def count(self, where: Optional[Filter] = None) -> int:
        """How many documents match (all of them without ``where``)."""
        return int(self._call("count", filter=_filter(where, "count(…)") or {})["count"])

    def update(self, where: Filter, *changes: Change) -> int:
        """Change the documents that match, 100 at most: ``update(Where(id=doc.id), Set(score=16), Inc(tries=1))``.
        Returns how many changed. Every change is checked before any is written."""
        wire = _filter(where, "update(…)")
        if wire is None:
            raise QueryError("update(…) takes which documents first: Where(…), or Where() for all of them.")
        if not changes:
            raise QueryError("update(…) takes at least one change: Set(…), Unset(…), Inc(…) or Push(…).")
        merged: Dict[str, Dict[str, Any]] = {}
        for change in changes:
            if not isinstance(change, (Set, Unset, Inc, Push)):
                raise QueryError(f"update(…) takes Set(…), Unset(…), Inc(…) or Push(…), not {type(change).__name__}.")
            for op, fields in change._wire().items():
                merged.setdefault(op, {}).update(fields)
        return int(self._call("update", filter=wire, update=merged)["modified"])

    def delete(self, where: Filter) -> int:
        """Delete the documents that match. ``Where()`` deletes them all. Returns how many."""
        wire = _filter(where, "delete(…)")
        if wire is None:
            raise QueryError("delete(…) takes which documents: Where(…), or Where() for all of them.")
        return int(self._call("delete", filter=wire)["deleted"])

    def drop(self) -> int:
        """Delete the whole collection. Returns how many documents went."""
        return int(self._call("drop")["deleted"])

    def __repr__(self) -> str:
        return f"Collection({self.name!r})"


def _whole(value: Any, low: int, high: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise QueryError(f"{name} is a whole number from {low} to {high}.")
    return value


def _sort(sort: Any) -> List[List[Any]]:
    keys = [sort] if isinstance(sort, (Asc, Desc)) else list(sort)
    if not keys or len(keys) > 3 or not all(isinstance(k, (Asc, Desc)) for k in keys):
        raise QueryError("sort takes Asc(\"field\") or Desc(\"field\"), or a list of 3 of them at most.")
    return [[_SORT_ALIASES.get(k.field, k.field), k._way] for k in keys]


#: ``created_at`` sorts by the order documents were kept (their id grows with time).
_SORT_ALIASES = {"created_at": _RESERVED}


# ── The cache of the bot: key → value, fast, everything expires ──────────────

#: The limits of ``ctx.db.cache``, the same as Technas keeps them.
CACHE_TTL_DEFAULT_S = 86_400
CACHE_TTL_MAX_S = 30 * 86_400
CACHE_VALUE_MAX_BYTES = 65_536
CACHE_KEY_MAX = 200
CACHE_KEYS_PER_BOT = 10_000


def _ttl_s(ttl: Union[int, float, timedelta, None]) -> Optional[int]:
    if ttl is None:
        return None
    seconds = ttl.total_seconds() if isinstance(ttl, timedelta) else ttl
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 1 <= seconds <= CACHE_TTL_MAX_S:
        raise QueryError(f"ttl is from 1 second to 30 days (got {ttl!r}).")
    return int(seconds)


class Lock:
    """A named lock, as ``ctx.db.cache.acquire("report")`` returns it. True when THIS turn holds it::

        with ctx.db.cache.acquire(f"file:{message.sender}", ttl=15) as lock:
            if not lock:
                return Reply.text("One moment, I am already on it.")
            build_the_file()                       # released at the end of the block

    Only its owner releases it: a turn that ran past ``ttl`` does not free the lock another turn took since.
    ``keep()`` leaves it held until ``ttl`` (a message sent: nobody sends it again before then)."""

    def __init__(self, cache: "Cache", key: str, token: str, acquired: bool) -> None:
        self._cache = cache
        #: Whether ``keep()`` was asked.
        self.kept = False
        #: The name of the lock.
        self.key = key
        #: What proves this turn owns it. Never shown to the person.
        self.token = token
        #: Whether this turn holds the lock.
        self.acquired = acquired

    def __bool__(self) -> bool:
        return self.acquired

    def release(self) -> bool:
        """Give the lock back. True when it was still held by this turn."""
        if not self.acquired:
            return False
        self.acquired = False
        return bool(self._cache._call({"op": "unlock", "key": self.key, "token": self.token})["deleted"])

    def keep(self) -> "Lock":
        """Leave the lock held until its ``ttl``, even at the end of a ``with`` block."""
        self.kept = True
        return self

    def __enter__(self) -> "Lock":
        return self

    def __exit__(self, kind: Any, error: Any, trace: Any) -> bool:
        if not self.kept:
            self.release()
        return False

    def __repr__(self) -> str:
        return f"Lock({self.key!r}, acquired={self.acquired})"


class Cache:
    """``ctx.db.cache``: fast key → value of the bot. Expires (1 day by default, 30 at most); 64 KB a value,
    10,000 live keys."""

    def __init__(self, transport: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]], prefix: str = "") -> None:
        self._transport = transport
        self._prefix = prefix

    def scoped(self, prefix: str) -> "Cache":
        """The same cache, every key under ``prefix``: ``mine = ctx.db.cache.scoped(f"person:{message.sender}:")``,
        then ``mine.get("step")`` reads ``person:…:step``. Scopes nest."""
        if not isinstance(prefix, str) or not prefix:
            raise QueryError(f"A scope is a text that is not empty (got {prefix!r}).")
        return Cache(self._transport, self._prefix + prefix)

    def get(self, key: str, default: Any = None) -> Any:
        """The value, or ``default`` when the key is missing or expired."""
        said = self._call({"op": "get", "key": key})
        return said["value"] if said.get("found") else default

    def set(self, key: str, value: Any, *, ttl: Union[int, float, timedelta, None] = None,
            only_if_absent: bool = False) -> bool:
        """Keep ``value`` (JSON) for ``ttl``; ``only_if_absent``: only a free key. Returns whether kept."""
        return bool(self._call({"op": "set", "key": key, "value": value, "ttl_s": _ttl_s(ttl),
                                "only_if_absent": bool(only_if_absent)})["stored"])

    def delete(self, key: str) -> bool:
        return bool(self._call({"op": "delete", "key": key})["deleted"])

    def incr(self, key: str, by: int = 1, *, ttl: Union[int, float, timedelta, None] = None,
             renew: bool = False) -> int:
        """Add ``by`` atomically, return the new value; a new key starts at 0 with ``ttl``. ``renew``: ``ttl``
        starts again at each call (a counter that lives as long as it is used), not only at the first."""
        return int(self._call({"op": "incr", "key": key, "by": by, "ttl_s": _ttl_s(ttl),
                               "renew": True if renew else None})["value"])

    def lock(self, key: str, *, ttl: Union[int, float, timedelta] = 30) -> bool:
        """Take a short lock: True for the one turn that gets it, until ``unlock`` or ``ttl``. Anyone can
        ``unlock`` it: for a lock only its owner gives back, ``acquire``."""
        return bool(self._call({"op": "lock", "key": key, "ttl_s": _ttl_s(ttl)})["acquired"])

    def acquire(self, key: str, *, ttl: Union[int, float, timedelta] = 30) -> Lock:
        """Take a named lock and get it as an object: ``lock.acquired`` says whether THIS turn holds it,
        ``lock.release()`` gives it back, ``with ctx.db.cache.acquire("k") as lock:`` releases it at the end."""
        import secrets
        token = secrets.token_hex(8)
        said = self._call({"op": "lock", "key": key, "ttl_s": _ttl_s(ttl), "token": token})
        return Lock(self, key, token, bool(said["acquired"]))

    def unlock(self, key: str) -> bool:
        """Free a lock whoever holds it. Prefer ``acquire`` and ``lock.release()``: only the owner frees its lock."""
        return bool(self._call({"op": "unlock", "key": key})["deleted"])

    def ttl(self, key: str) -> Optional[int]:
        """Seconds left before the key expires; ``None`` when it is missing."""
        said = self._call({"op": "ttl", "key": key})
        return said.get("ttl_s") if said.get("found") else None

    def _call(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        key = demand.get("key")
        if not isinstance(key, str) or not key or not len(self._prefix) + len(key) <= CACHE_KEY_MAX:
            raise QueryError(f"A cache key is a text of 1 to {CACHE_KEY_MAX} characters, its scope included "
                             f"(got {key!r}).")
        if self._transport is None:
            raise DatabaseNotAvailable("This run has no cache: deploy the bot again, or ask Technas to open it.")
        return self._transport({k: v for k, v in dict(demand, key=self._prefix + key).items() if v is not None})

    def __repr__(self) -> str:
        return f"Cache({self._prefix!r})" if self._prefix else "Cache()"


# ── The history of the conversation (``ctx.history``) ────────────────────────

#: The limits of ``ctx.history``, the same as Technas keeps them.
HISTORY_KEEP_DEFAULT = 50
HISTORY_KEEP_MAX = 200
HISTORY_TURNS_PER_CALL = 50
HISTORY_TEXT_MAX = 16_000
HISTORY_TTL_DEFAULT_S = 7 * 86_400
HISTORY_TTL_MAX_S = 30 * 86_400


class Author(_Constant):
    """Who said a turn of the conversation."""

    #: The person who writes to the bot.
    USER = "user"
    #: The bot.
    ASSISTANT = "assistant"


class Entry:
    """One thing said in the conversation: ``Entry.user("Bonjour")``, ``Entry.assistant("Bonjour Awa")``.
    ``at`` is when Technas kept it (an aware ``datetime``; ``None`` on a turn you have just built)."""

    __slots__ = ("author", "text", "at")

    def __init__(self, author: Union[Author, str], text: str, at: Optional[datetime] = None) -> None:
        try:
            self.author = Author(author)
        except ValueError:
            raise QueryError(f"An entry is said by Author.USER or Author.ASSISTANT (got {author!r}).") from None
        if not isinstance(text, str):
            raise QueryError(f"The text of a turn is a str (got {type(text).__name__}).")
        if len(text) > HISTORY_TEXT_MAX:
            raise DocumentTooLarge(f"The text of a turn is {HISTORY_TEXT_MAX} characters at most (got {len(text)}): "
                                   "keep a summary, or put the long text in ctx.db.", "too_large")
        self.text, self.at = text, at

    @classmethod
    def user(cls, text: str) -> "Entry":
        """What the person said."""
        return cls(Author.USER, text)

    @classmethod
    def assistant(cls, text: str) -> "Entry":
        """What the bot said."""
        return cls(Author.ASSISTANT, text)

    @classmethod
    def _from_wire(cls, wire: Mapping[str, Any]) -> "Entry":
        at = wire.get("at")
        return cls(wire["role"], wire["text"],
                   datetime.fromtimestamp(at, timezone.utc) if isinstance(at, (int, float)) else None)

    def _wire(self) -> Dict[str, str]:
        return {"role": self.author.value, "text": self.text}

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Entry) and (self.author, self.text) == (other.author, other.text)

    def __hash__(self) -> int:
        return hash((self.author, self.text))

    def __repr__(self) -> str:
        return f"Entry.{self.author.value}({self.text!r})"


def _keep(keep: Any) -> Optional[int]:
    if keep is None:
        return None
    if isinstance(keep, bool) or not isinstance(keep, int) or not 1 <= keep <= HISTORY_KEEP_MAX:
        raise QueryError(f"keep is from 1 to {HISTORY_KEEP_MAX} turns (got {keep!r}).")
    return keep


class History:
    """``ctx.history``: what the person and the bot said, turn after turn, kept by Technas for THIS person and
    THIS bot. Another bot cannot read it, and this bot cannot read the conversation of another person::

        ctx.history.add(Entry.user(message.text), Entry.assistant(answer))
        for turn in ctx.history.read(limit=20):            # the 20 last, the oldest first
            ...
        if not ctx.history:                                # nothing kept: a person the bot has not met

    A sliding window, not an archive: the ``keep`` last turns stay (50 by default, 200 at most), 7 days after
    the last write (``ttl``: 30 days at most). A turn is 16,000 characters at most, a call 50 turns at most:
    past that the call is refused, nothing is cut. Each call is synchronous: no ``await``. A turn nobody wrote
    (``@bot.on_schedule``, a web request) has no history: ``NoConversation``. In your tests:
    ``bot.test_db.history_of("22890000000")``."""

    def __init__(self, transport: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]]) -> None:
        self._transport = transport

    def read(self, limit: Optional[int] = None) -> List[Entry]:
        """The last turns kept, the oldest first (all of them, or the ``limit`` last)."""
        if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int)
                                  or not 1 <= limit <= HISTORY_KEEP_MAX):
            raise QueryError(f"limit is from 1 to {HISTORY_KEEP_MAX} turns (got {limit!r}).")
        return [Entry._from_wire(t) for t in self._call({"op": "read", "limit": limit})["turns"]]

    def last(self, author: Union[Author, str, None] = None) -> Optional[Entry]:
        """The last turn kept, or the last one said by ``author``; ``None`` when there is none."""
        wanted = None if author is None else Entry(author, "").author
        for turn in reversed(self.read()):
            if wanted is None or turn.author is wanted:
                return turn
        return None

    def add(self, *turns: Entry, keep: Optional[int] = None,
            ttl: Union[int, float, timedelta, None] = None) -> int:
        """Add turns at the end, in one go (two turns written by two messages at once are both kept). Returns
        how many turns the history holds."""
        return self._write("append", turns, keep, ttl)

    def replace(self, turns: Sequence[Entry], *, keep: Optional[int] = None,
                ttl: Union[int, float, timedelta, None] = None) -> int:
        """Put these turns in place of the whole history (a summary in place of a long exchange)."""
        return self._write("replace", tuple(turns), keep, ttl)

    def clear(self) -> bool:
        """Forget the conversation. True when there was one."""
        return bool(self._call({"op": "clear"})["deleted"])

    def _write(self, op: str, turns: Sequence[Entry], keep: Any, ttl: Any) -> int:
        if any(not isinstance(turn, Entry) for turn in turns):
            raise QueryError("The history takes Entry objects: Entry.user(\"…\"), Entry.assistant(\"…\").")
        if len(turns) > HISTORY_TURNS_PER_CALL:
            raise QueryError(f"{HISTORY_TURNS_PER_CALL} turns at most in one call (got {len(turns)}).")
        seconds = _ttl_s(ttl)
        if seconds is not None and seconds > HISTORY_TTL_MAX_S:
            raise QueryError(f"ttl is from 1 second to 30 days (got {ttl!r}).")
        return int(self._call({"op": op, "turns": [turn._wire() for turn in turns], "keep": _keep(keep),
                               "ttl_s": seconds})["count"])

    def __iter__(self) -> Iterator[Entry]:
        return iter(self.read())

    def __len__(self) -> int:
        return len(self.read())

    def __bool__(self) -> bool:
        return bool(self.read(limit=1))

    def _call(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        if self._transport is None:
            raise DatabaseNotAvailable("This run has no history: the turn has no person, or the bot was deployed "
                                       "before ctx.history existed (deploy it again), or Technas has not opened it.")
        return self._transport({k: v for k, v in demand.items() if v is not None})

    def __repr__(self) -> str:
        return "History()"


# ── SQL: a relational database of the bot (``ctx.db.sql``) ───────────────────

SQL_ROWS_MAX = 1000
SQL_BATCH_MAX = 50
SQL_TIMEOUT_MS = 2000


class Rows(List[Dict[str, Any]]):
    """Rows as dicts; ``columns`` in order; ``truncated``: more matched than ``limit``."""

    def __init__(self, columns: Sequence[str], rows: Sequence[Sequence[Any]], truncated: bool = False) -> None:
        super().__init__(dict(zip(columns, row)) for row in rows)
        self.columns: List[str] = list(columns)
        self.truncated = bool(truncated)

    def first(self) -> Optional[Dict[str, Any]]:
        return self[0] if self else None

    def scalar(self) -> Any:
        """First column of the first row, or ``None``."""
        return self[0][self.columns[0]] if self and self.columns else None


def _named(params: Optional[Mapping[str, Any]], named: Mapping[str, Any]) -> Dict[str, Any]:
    both = {**(params or {}), **named}
    return {k: v.value if isinstance(v, Enum) else v.isoformat() if isinstance(v, datetime) else v
            for k, v in both.items()}


class Transaction:
    """Statements sent together when the ``with`` block ends: all or none. Results: ``results``, after the block."""

    def __init__(self, sql: "Sql") -> None:
        self._sql = sql
        self._statements: List[Dict[str, Any]] = []
        self.results: List[Rows] = []

    def execute(self, sql: str, params: Optional[Mapping[str, Any]] = None, **named: Any) -> None:
        if len(self._statements) >= SQL_BATCH_MAX:
            raise QueryError(f"A transaction holds {SQL_BATCH_MAX} statements at most.")
        self._statements.append({"sql": sql, "params": _named(params, named)})

    def __enter__(self) -> "Transaction":
        return self

    def __exit__(self, kind: Any, error: Any, trace: Any) -> bool:
        if kind is None and self._statements:
            said = self._sql._call({"op": "batch", "statements": self._statements})
            self.results = [Rows(r["columns"], r["rows"], r.get("truncated", False)) for r in said["results"]]
        return False


class Sql:
    """``ctx.db.sql``: PostgreSQL of the bot. Values in parameters (``:name``); one statement per call, 2 s and
    1,000 rows at most. ``ctx.db.sql.execute("insert into t (a) values (:a)", a=1)``"""

    def __init__(self, transport: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]]) -> None:
        self._transport = transport

    def query(self, sql: str, params: Optional[Mapping[str, Any]] = None, *, limit: Optional[int] = None,
              **named: Any) -> Rows:
        """The rows of a ``SELECT`` (or of ``INSERT … RETURNING``)."""
        demand: Dict[str, Any] = {"op": "query", "sql": sql, "params": _named(params, named)}
        if limit is not None:
            if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= SQL_ROWS_MAX:
                raise QueryError(f"limit is from 1 to {SQL_ROWS_MAX} (got {limit!r}).")
            demand["limit"] = limit
        said = self._call(demand)
        return Rows(said["columns"], said["rows"], said.get("truncated", False))

    def execute(self, sql: str, params: Optional[Mapping[str, Any]] = None, **named: Any) -> int:
        """Run one statement (``INSERT``, ``UPDATE``, ``DELETE``, ``CREATE TABLE``…). Returns the rows changed."""
        return int(self._call({"op": "execute", "sql": sql, "params": _named(params, named)}).get("rowcount", 0))

    def transaction(self) -> Transaction:
        """``with ctx.db.sql.transaction() as tx: tx.execute(…)``: all or nothing."""
        return Transaction(self)

    def tables(self) -> List[str]:
        """The tables of the bot."""
        return list(self._call({"op": "tables"})["tables"])

    def _call(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        if self._transport is None:
            raise DatabaseNotAvailable("This run has no SQL database: ask Technas to open it to your account.")
        return self._transport(demand)

    def __repr__(self) -> str:
        return "Sql()"


GRAPH_DEPTH_MAX = 6


class Node:
    """A node of ``ctx.db.graph``: ``label``, ``key``, ``props`` (and ``depth`` when found by ``neighbors``)."""

    __slots__ = ("label", "key", "props", "depth")

    def __init__(self, label: str, key: str, props: Optional[Dict[str, Any]] = None, depth: int = 0) -> None:
        self.label, self.key, self.props, self.depth = label, key, dict(props or {}), depth

    def __getitem__(self, name: str) -> Any:
        return self.props[name]

    def get(self, name: str, default: Any = None) -> Any:
        return self.props.get(name, default)

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Node) and (self.label, self.key) == (other.label, other.key)

    def __hash__(self) -> int:
        return hash((self.label, self.key))

    def __repr__(self) -> str:
        return f"Node({self.label!r}, {self.key!r}, {self.props!r})"


class Path(list):
    """The nodes of a shortest path, in order; ``edges`` holds the type of each link between them."""

    edges: List[str] = []


def _node(said: Any) -> Optional[Node]:
    return Node(said["label"], said["key"], said.get("props"), int(said.get("depth", 0))) if said else None


def _ref(node: Any) -> List[str]:
    if isinstance(node, Node):
        return [node.label, node.key]
    if isinstance(node, (tuple, list)) and len(node) == 2:
        return [node[0], str(node[1])]
    raise QueryError(f"A node is (label, key) or a Node (got {node!r}).")


class Graph:
    """``ctx.db.graph``: the graph of the bot. ``merge_node("Student", key, level="B1")``,
    ``merge_edge(("Student", a), "KNOWS", ("Student", b))``, ``neighbors(("Student", a), "KNOWS", depth=2)``,
    ``shortest_path(a, b)``. Depth 6 at most, 1,000 nodes returned, 2 s."""

    def __init__(self, transport: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]]) -> None:
        self._transport = transport

    def merge_node(self, label: str, key: Any, props: Optional[Mapping[str, Any]] = None, *,
                   inc: Optional[Mapping[str, float]] = None, **named: Any) -> Node:
        """Create the node or merge ``props`` into it; ``inc={"seen": 1}`` adds to counters."""
        return _node(self._call({"op": "merge_node", "label": label, "key": str(key), "props": _named(props, named),
                                 "inc": dict(inc) if inc else None})["node"])

    def merge_edge(self, source: Any, type: str, target: Any, props: Optional[Mapping[str, Any]] = None, *,
                   inc: Optional[Mapping[str, float]] = None, **named: Any) -> Dict[str, Any]:
        """Link two nodes (created if missing); one link per (source, type, target), its ``props`` merged."""
        return self._call({"op": "merge_edge", "from": _ref(source), "type": type, "to": _ref(target),
                           "props": _named(props, named), "inc": dict(inc) if inc else None})["edge"]

    def delete_node(self, label: str, key: Any) -> int:
        """Delete the node and its links. Returns 1, or 0 if it was not there."""
        return int(self._call({"op": "delete_node", "label": label, "key": str(key)})["deleted"])

    def delete_edge(self, source: Any, type: str, target: Any) -> int:
        return int(self._call({"op": "delete_edge", "from": _ref(source), "type": type, "to": _ref(target)})["deleted"])

    def node(self, label: str, key: Any) -> Optional[Node]:
        return _node(self._call({"op": "node", "label": label, "key": str(key)})["node"])

    def nodes(self, label: str, where: Optional[Mapping[str, Any]] = None, *, limit: Optional[int] = None) -> List[Node]:
        """The nodes of a label, ``where`` their props equal the values given."""
        demand: Dict[str, Any] = {"op": "nodes", "label": label, "where": dict(where or {})}
        if limit is not None:
            demand["limit"] = limit
        return [_node(n) for n in self._call(demand)["nodes"]]

    def neighbors(self, node: Any, type: Any = None, *, direction: str = "out", depth: int = 1,
                  label: Optional[str] = None, limit: Optional[int] = None) -> List[Node]:
        """The nodes reached from ``node`` in ``depth`` hops at most (``direction``: out, in or both), nearest
        first; each carries its ``depth``."""
        demand: Dict[str, Any] = {"op": "neighbors", "node": _ref(node), "type": type, "direction": direction,
                                  "depth": depth, "label": label}
        if limit is not None:
            demand["limit"] = limit
        return [_node(n) for n in self._call(demand)["nodes"]]

    def shortest_path(self, source: Any, target: Any, type: Any = None, *, direction: str = "out",
                      max_hops: int = GRAPH_DEPTH_MAX) -> Optional[Path]:
        """The nodes of a shortest path, or ``None`` if none within ``max_hops``."""
        said = self._call({"op": "shortest_path", "from": _ref(source), "to": _ref(target), "type": type,
                           "direction": direction, "max_hops": max_hops})
        if said.get("path") is None:
            return None
        path = Path(_node(n) for n in said["path"])
        path.edges = list(said.get("edges") or [])
        return path

    def count(self) -> Dict[str, int]:
        """``{"nodes": …, "edges": …, "nodes_max": …, "edges_max": …}``."""
        return {k: int(v) for k, v in self._call({"op": "count"}).items() if k != "ms"}

    def _call(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        if self._transport is None:
            raise DatabaseNotAvailable("This run has no graph: ask Technas to open it to your account.")
        return self._transport({k: v for k, v in demand.items() if v is not None})

    def __repr__(self) -> str:
        return "Graph()"


# ── The database of the bot ──────────────────────────────────────────────────

class Database:
    """The databases of your bot: ``ctx.db.document`` (documents: ``ctx.db.collection("sessions")`` is the
    same), ``ctx.db.cache`` (key → value, fast), ``ctx.db.sql`` (tables, PostgreSQL). Nothing else can read them."""

    def __init__(self, transport: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]],
                 cache: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
                 sql: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
                 graph: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None,
                 history: Optional[Callable[[Dict[str, Any]], Dict[str, Any]]] = None) -> None:
        self._transport = transport
        self._history = History(history)
        self._cache = Cache(cache)
        self._sql = Sql(sql)
        self._graph = Graph(graph)

    @property
    def document(self) -> "Database":
        """The documents of the bot (MongoDB at Technas): ``ctx.db.document.collection("sessions")``."""
        return self

    @property
    def cache(self) -> Cache:
        """The fast key → value store of the bot (Redis at Technas)."""
        return self._cache

    @property
    def history(self) -> History:
        """The conversation with the person of this turn (``ctx.history`` is the same)."""
        return self._history

    @property
    def sql(self) -> Sql:
        """The relational database of the bot (PostgreSQL at Technas)."""
        return self._sql

    @property
    def graph(self) -> Graph:
        """The graph of the bot: nodes, links, neighbours, shortest paths."""
        return self._graph

    def collection(self, name: str) -> Collection:
        """One collection, by its name (lower case, digits and _, 1 to 40, starting with a letter)."""
        name = name.value if isinstance(name, Enum) else name
        if not isinstance(name, str) or not _COLLECTION_RE.match(name):
            raise QueryError(f"A collection is named in lower case, digits and _, 1 to 40 characters, starting with "
                             f"a letter, e.g. \"sessions\" (got {name!r}).")
        return Collection(self, name)

    def collections(self) -> Dict[str, int]:
        """Every collection of the bot and how many documents it holds: ``{"sessions": 12}``."""
        return {c["name"]: int(c["count"]) for c in self._call({"op": "collections"})["collections"]}

    def forget_person(self) -> int:
        """Delete everything the person of this turn left in the bot, in every collection. Returns how many."""
        return int(self._call({"op": "forget_person"})["deleted"])

    def _call(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        if self._transport is None:
            raise DatabaseNotAvailable("This run has no database: deploy the bot again (it was deployed before "
                                       "ctx.db existed), or ask Technas to open it to your account.")
        return self._transport(demand)

    def __repr__(self) -> str:
        return "Database()"


def _over_http(url: str, token: str) -> Callable[[Dict[str, Any]], Dict[str, Any]]:
    """Each call goes to Technas, the token in a header (never in the address)."""

    def call(demand: Dict[str, Any]) -> Dict[str, Any]:
        body = json.dumps(demand, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(url, data=body, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": "application/json", "Accept": "application/json", "User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as answer:
                return json.loads(answer.read() or b"{}")
        except urllib.error.HTTPError as error:
            try:
                said = json.loads(error.read() or b"{}")
            except ValueError:
                said = {}
            code = str(said.get("error") or "")
            kind = _ERRORS.get(code, DatabaseUnavailable if error.code >= 500 else DatabaseError)
            raise kind(str(said.get("message") or f"the database answered {error.code}"), code or None) from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise DatabaseUnavailable(f"Technas could not be reached ({type(error).__name__}): try again.") from None

    return call


def _from_context(access: Any) -> Database:
    """The database of a run, from what the hosted function received (``ctx.documents``), or one that says why not.
    ``technas run`` and ``technas chat`` give the database of this machine as it is."""
    if isinstance(access, Database):
        return access
    if isinstance(access, Mapping) and isinstance(access.get("url"), str) and isinstance(access.get("jeton"), str):
        j = access["jeton"]
        more = [_over_http(access.get(k), j) if isinstance(access.get(k), str) else None
                for k in ("cache", "sql", "graph", "historique")]
        return Database(_over_http(access["url"], j), *more)
    return Database(None)


# ── The database in memory, for your tests ───────────────────────────────────

def _get(document: Any, path: str) -> Tuple[bool, Any]:
    here = document
    for part in path.split("."):
        if isinstance(here, dict) and part in here:
            here = here[part]
        elif isinstance(here, list) and part.isdigit() and int(part) < len(here):
            here = here[int(part)]
        else:
            return False, None
    return True, here


def _comparable(a: Any, b: Any) -> bool:
    numbers = (int, float)
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    return (isinstance(a, numbers) and isinstance(b, numbers)) or (isinstance(a, str) and isinstance(b, str))


def _matches_value(present: bool, value: Any, condition: Any) -> bool:
    candidates = [value] + (value if isinstance(value, list) else []) if present else [None]
    if isinstance(condition, dict) and condition and all(k.startswith("$") for k in condition):
        for op, wanted in condition.items():
            if op == "$exists":
                if present != wanted:
                    return False
            elif op == "$eq":
                if not any(c == wanted for c in candidates):
                    return False
            elif op == "$ne":
                if any(c == wanted for c in candidates):
                    return False
            elif op == "$in":
                if not any(c == w for c in candidates for w in wanted):
                    return False
            elif op == "$nin":
                if any(c == w for c in candidates for w in wanted):
                    return False
            else:
                compare = {"$gt": lambda x, y: x > y, "$gte": lambda x, y: x >= y,
                           "$lt": lambda x, y: x < y, "$lte": lambda x, y: x <= y}[op]
                if not (present and any(_comparable(c, wanted) and compare(c, wanted) for c in candidates)):
                    return False
        return True
    return any(c == condition for c in candidates)


def _matches(row: Dict[str, Any], wire: Mapping[str, Any]) -> bool:
    for key, condition in wire.items():
        if key == "$or":
            if not any(_matches(row, c) for c in condition):
                return False
        elif key == "$and":
            if not all(_matches(row, c) for c in condition):
                return False
        elif key == _RESERVED:
            if not _matches_value(True, row["id"], condition):
                return False
        else:
            present, value = _get(row["document"], key)
            if not _matches_value(present, value, condition):
                return False
    return True


def _apply(document: Dict[str, Any], update: Mapping[str, Mapping[str, Any]]) -> Dict[str, Any]:
    document = copy.deepcopy(document)
    for op, fields in update.items():
        for path, value in fields.items():
            parts, parent = path.split("."), document
            for part in parts[:-1]:
                nxt = parent.get(part)
                if nxt is None:
                    if op == "$unset":
                        parent = None
                        break
                    nxt = parent[part] = {}
                if not isinstance(nxt, dict):
                    raise QueryError(f"update(…): {path!r} goes through a value that is not an object.")
                parent = nxt
            if parent is None:
                continue
            leaf = parts[-1]
            if op == "$set":
                parent[leaf] = copy.deepcopy(value)
            elif op == "$unset":
                parent.pop(leaf, None)
            elif op == "$inc":
                before = parent.get(leaf, 0)
                if isinstance(before, bool) or not isinstance(before, (int, float)):
                    raise QueryError(f"update(…): Inc on {path!r}, which is not a number.")
                parent[leaf] = before + value
            elif op == "$push":
                found = parent.setdefault(leaf, [])
                if not isinstance(found, list):
                    raise QueryError(f"update(…): Push on {path!r}, which is not a list.")
                found.append(copy.deepcopy(value))
    return document


def _sort_key(value: Tuple[bool, Any]) -> Tuple[int, Any]:
    present, v = value
    if not present or v is None:
        return (0, 0)
    if isinstance(v, bool):
        return (2, v)
    if isinstance(v, (int, float)):
        return (1, v)
    if isinstance(v, str):
        return (3, v)
    return (4, json.dumps(v, sort_keys=True))


class MemoryDatabase(Database):
    """The database of your tests: in memory, the same limits as Technas, nothing leaves your machine.

    ``bot.test_db`` is one, shared by the turns you play with ``bot.test_message(…)``. ``clear()`` empties it,
    ``now`` moves the clock (a document past its ``ttl_days`` is gone)."""

    def __init__(self) -> None:
        super().__init__(self._serve, self._serve_cache, self._serve_sql, self._serve_graph, self._serve_history)
        self._turns: Dict[str, Dict[str, Any]] = {}             # the histories: person → {"turns": […], "end": …}
        self._graph_store: Dict[str, Any] = {"nodes": {}, "edges": {}}
        self._keys: Dict[str, Tuple[Any, float]] = {}          # the cache: key → (value, expires at)
        self._sqlite: Any = self._new_sqlite()                  # ``ctx.db.sql``: SQLite in memory, shared by the views
        self._rows: Dict[str, List[Dict[str, Any]]] = {}
        self._person: str = ""
        self._ids = itertools.count(1)          # shared by the views of each turn: ids keep growing
        #: The clock of the database, in seconds since the epoch; ``None`` follows the real time.
        self.now: Optional[float] = None

    def clear(self) -> None:
        """Forget every document and every cache key."""
        self._rows.clear()
        self._keys.clear()
        self._turns.clear()
        self._sqlite.close()
        self._sqlite = self._new_sqlite()
        self._graph_store = {"nodes": {}, "edges": {}}

    @staticmethod
    def _new_sqlite() -> Any:
        import sqlite3

        return sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)

    def _serve_sql(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        """``ctx.db.sql`` in memory (SQLite), for tests only: kept out of the deployed archive."""
        from ._sql_memory import serve  # test-only module, never needed on Technas

        return serve(self._sqlite, demand)

    def _serve_graph(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        from ._sql_memory import serve_graph  # test-only module, never needed on Technas

        return serve_graph(self._graph_store, demand)

    def _serve_cache(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        """``ctx.db.cache`` in memory, for tests only: kept out of the deployed archive."""
        from ._sql_memory import serve_cache  # test-only module, never needed on Technas

        return serve_cache(self._keys, self._time(), demand)

    def _serve_history(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        """``ctx.history`` in memory, for tests only: kept out of the deployed archive."""
        from ._sql_memory import serve_history  # test-only module, never needed on Technas

        return serve_history(self._turns, self._person, self._time(), demand)

    def history_of(self, person: str) -> History:
        """The history a person has with the bot in your tests: ``bot.test_db.history_of("22890000000").read()``."""
        return self._for(str(person)).history

    def _for(self, person: str) -> "MemoryDatabase":
        """The same documents, seen by the turn of one person (``forget_person`` forgets hers)."""
        view = copy.copy(self)
        view._person = person
        view._transport = view._serve
        view._cache = Cache(view._serve_cache)
        view._history = History(view._serve_history)
        view._sql = Sql(view._serve_sql)
        view._graph = Graph(view._serve_graph)
        return view

    def _time(self) -> float:
        return self.now if self.now is not None else time.time()

    def _alive(self, collection: str) -> List[Dict[str, Any]]:
        moment = self._time()
        rows = [r for r in self._rows.get(collection, []) if r["expires"] is None or r["expires"] > moment]
        self._rows[collection] = rows
        return rows

    def _wire(self, row: Dict[str, Any]) -> Dict[str, Any]:
        iso = lambda t: None if t is None else datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")
        return {"id": row["id"], "created": iso(row["created"]), "expires": iso(row["expires"]),
                "document": copy.deepcopy(row["document"])}

    def _serve(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        demand = json.loads(json.dumps(demand))          # what crosses the wire, exactly
        op, name = demand["op"], demand.get("collection")
        if op == "collections":
            return {"collections": [{"name": n, "count": len(self._alive(n))} for n in sorted(self._rows)
                                    if self._alive(n)]}
        if op == "forget_person":
            if not self._person:
                raise QueryError("forget_person: this turn has no person.")
            gone = 0
            for n in list(self._rows):
                before = len(self._rows[n])
                self._rows[n] = [r for r in self._rows[n] if r["person"] != self._person]
                gone += before - len(self._rows[n])
            return {"deleted": gone}
        rows = self._alive(name)
        wanted = demand.get("filter") or {}
        if op == "insert":
            if not rows and len([n for n in list(self._rows) if n != name and self._alive(n)]) >= MAX_COLLECTIONS:
                raise LimitReached(f"{MAX_COLLECTIONS} collections at most per bot.")
            if len(rows) >= MAX_DOCUMENTS_PER_COLLECTION:
                raise LimitReached(f"{MAX_DOCUMENTS_PER_COLLECTION} documents at most per collection: delete old ones, "
                                   "or give them a lifetime (ttl_days).")
            moment = self._time()
            ttl = demand.get("ttl_days")
            row = {"id": f"{int(moment):08x}{next(self._ids):016x}", "created": float(int(moment)),
                   "expires": None if ttl is None else moment + ttl * 86400, "person": self._person,
                   "document": demand["document"]}
            self._rows.setdefault(name, []).append(row)
            return self._wire(row)
        if op == "get":
            found = [r for r in rows if r["id"] == demand.get("id")]
            return {"document": self._wire(found[0]) if found else None}
        chosen = [r for r in rows if _matches(r, wanted)]
        if op == "find":
            for key, way in reversed(demand.get("sort") or [[_RESERVED, 1]]):
                chosen.sort(key=(lambda r: (r["created"], r["id"])) if key == _RESERVED
                            else (lambda r, k=key: _sort_key(_get(r["document"], k))), reverse=way == -1)
            skip, limit = demand.get("skip", 0), demand.get("limit", DEFAULT_LIMIT)
            return {"documents": [self._wire(r) for r in chosen[skip:skip + limit]]}
        if op == "count":
            return {"count": len(chosen)}
        if op == "update":
            if len(chosen) > MAX_UPDATED:
                raise QueryError(f"update: more than {MAX_UPDATED} documents match: narrow the filter.")
            changed = [(r, _apply(r["document"], demand["update"])) for r in chosen]
            for _, after in changed:
                if _size(after) > MAX_DOCUMENT_BYTES:
                    raise DocumentTooLarge(f"A document would weigh {_size(after):,} bytes as JSON, "
                                           f"{MAX_DOCUMENT_BYTES:,} at most: nothing was changed.")
            for row, after in changed:
                row["document"] = after
            return {"modified": len(changed)}
        if op == "delete":
            self._rows[name] = [r for r in rows if r not in chosen]
            return {"deleted": len(chosen)}
        if op == "drop":
            return {"deleted": len(self._rows.pop(name, []))}
        raise QueryError(f"unknown operation {op!r}")

    def __repr__(self) -> str:
        return f"MemoryDatabase({sum(len(v) for v in self._rows.values())} documents)"
