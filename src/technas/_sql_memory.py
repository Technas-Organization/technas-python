"""``ctx.db.sql`` and ``ctx.db.cache`` in memory, for ``bot.test_message(…)``. SQL: SQLite, close to PostgreSQL for plain SQL (types,
``RETURNING``, ``ON CONFLICT``), with the limits of Technas (one statement, parameters, 1,000 rows, 50 per
transaction). PostgreSQL-only syntax (``= any(:list)``, ``::int``, ``serial``) is to be tried on Technas.
Not in the archive of a deployed bot (it never runs there)."""
import copy
import json
import sqlite3
from typing import Any, Dict

from technas.db import (CACHE_KEYS_PER_BOT, CACHE_TTL_DEFAULT_S, CACHE_VALUE_MAX_BYTES, SQL_BATCH_MAX, SQL_ROWS_MAX,
                        DocumentTooLarge, LimitReached, QueryError)


def serve(cx: Any, demand: Dict[str, Any]) -> Dict[str, Any]:
    if demand["op"] == "tables":
        return {"tables": [t for (t,) in cx.execute(
            "select name from sqlite_master where type = 'table' and name not like 'sqlite_%' order by 1")]}
    statements = demand["statements"] if demand["op"] == "batch" else [demand]
    if not 1 <= len(statements) <= SQL_BATCH_MAX:
        raise QueryError(f"A transaction holds 1 to {SQL_BATCH_MAX} statements.", "invalid_request")
    limit = int(demand.get("limit") or SQL_ROWS_MAX)
    results = []
    cx.execute("begin")
    try:
        for one in statements:
            text = one.get("sql")
            if not isinstance(text, str) or ";" in text.strip().rstrip(";") or "--" in text or "/*" in text:
                raise QueryError("One statement per call, without ; or comments.", "invalid_request")
            cur = cx.execute(text, {k: (json.dumps(v) if isinstance(v, list) else v)
                                    for k, v in (one.get("params") or {}).items()})
            if cur.description is not None:
                rows = cur.fetchmany(limit + 1)
                results.append({"columns": [d[0] for d in cur.description], "rows": [list(r) for r in rows[:limit]],
                                "truncated": len(rows) > limit, "rowcount": min(len(rows), limit)})
            else:
                results.append({"columns": [], "rows": [], "truncated": False, "rowcount": max(cur.rowcount, 0)})
        cx.execute("commit")
    except sqlite3.IntegrityError as error:
        cx.execute("rollback")
        raise QueryError(str(error), "conflict") from None
    except sqlite3.Error as error:
        cx.execute("rollback")
        raise QueryError(str(error), "sql_error") from None
    except Exception:
        cx.execute("rollback")
        raise
    return {"results": results} if demand["op"] == "batch" else results[0]

def serve_cache(keys: Dict[str, Any], now: float, demand: Dict[str, Any]) -> Dict[str, Any]:
    """``ctx.db.cache`` in memory, with the same limits as Technas."""
    op, key = demand["op"], demand["key"]
    for k in [k for k, (_, end) in keys.items() if end <= now]:
        del keys[k]
    ttl = demand.get("ttl_s") or CACHE_TTL_DEFAULT_S
    if op in ("set", "incr", "lock") and key not in keys and len(keys) >= CACHE_KEYS_PER_BOT:
        raise LimitReached(f"cache: {CACHE_KEYS_PER_BOT} live keys per bot at most", "limit_reached")
    if op == "get":
        return {"found": key in keys, "value": copy.deepcopy(keys[key][0]) if key in keys else None}
    if op == "ttl":
        return {"found": key in keys, "ttl_s": int(keys[key][1] - now) if key in keys else None}
    if op in ("delete", "unlock"):
        return {"deleted": keys.pop(key, None) is not None}
    if op == "set":
        if len(json.dumps(demand.get("value"), ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > CACHE_VALUE_MAX_BYTES:
            raise DocumentTooLarge(f"value: {CACHE_VALUE_MAX_BYTES} bytes at most in JSON", "too_large")
        if demand.get("only_if_absent") and key in keys:
            return {"stored": False}
        keys[key] = (copy.deepcopy(demand.get("value")), now + ttl)
        return {"stored": True}
    if op == "lock":
        if key in keys:
            return {"acquired": False}
        keys[key] = (True, now + ttl)
        return {"acquired": True}
    value, end = keys.get(key, (0, now + ttl))
    if isinstance(value, bool) or not isinstance(value, int):
        raise QueryError("incr: the value of this key is not a whole number", "conflict")
    keys[key] = (value + int(demand.get("by", 1)), end)
    return {"value": keys[key][0]}
