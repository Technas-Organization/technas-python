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
    if op == "unlock" and demand.get("token") is not None:
        mine = key in keys and keys[key][0] == {"lock": demand["token"]}
        if mine:
            del keys[key]
        return {"deleted": mine, "released": mine}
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
        keys[key] = ({"lock": demand["token"]} if demand.get("token") else True, now + ttl)
        return {"acquired": True}
    value, end = keys.get(key, (0, now + ttl))
    if isinstance(value, bool) or not isinstance(value, int):
        raise QueryError("incr: the value of this key is not a whole number", "conflict")
    keys[key] = (value + int(demand.get("by", 1)), now + ttl if demand.get("renew") else end)
    return {"value": keys[key][0]}


def serve_history(kept: Dict[str, Any], person: str, now: float, demand: Dict[str, Any]) -> Dict[str, Any]:
    """``ctx.history`` in memory, with the same limits as Technas. ``kept``: person → {"turns": […], "end": …}."""
    from .db import (HISTORY_KEEP_DEFAULT, HISTORY_KEEP_MAX, HISTORY_TTL_DEFAULT_S, NoConversation)

    if not person or person == "schedule":
        raise NoConversation("this turn has no person (a scheduled task, a web request): no history", "no_conversation")
    if person in kept and kept[person]["end"] <= now:
        del kept[person]
    op = demand["op"]
    if op == "read":
        turns = kept.get(person, {"turns": []})["turns"]
        return {"turns": copy.deepcopy(turns[-int(demand.get("limit") or HISTORY_KEEP_MAX):])}
    if op == "clear":
        return {"deleted": kept.pop(person, None) is not None}
    if op == "replace":
        kept.pop(person, None)
    new = [{"role": t["role"], "text": t["text"], "at": int(now)} for t in demand.get("turns") or []]
    if new:
        turns = kept.get(person, {"turns": []})["turns"] + new
        kept[person] = {"turns": turns[-int(demand.get("keep") or HISTORY_KEEP_DEFAULT):],
                        "end": now + int(demand.get("ttl_s") or HISTORY_TTL_DEFAULT_S)}
    return {"count": len(kept.get(person, {"turns": []})["turns"])}


GRAPH_NODES_PER_BOT = 100_000
GRAPH_VISITS_MAX = 10_000


def _graph_name(v: Any, what: str) -> str:
    import re
    if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,39}", v):
        raise QueryError(f"{what}: letters, digits and _, 40 at most, not starting with a digit (got {v!r}).",
                         "invalid_request")
    return v


def _graph_props(old: Dict[str, Any], props: Any, inc: Any) -> Dict[str, Any]:
    new = {**old, **(props or {})}
    for k, n in (inc or {}).items():
        new[k] = (new.get(k) if isinstance(new.get(k), (int, float)) else 0) + n
    if len(json.dumps(new)) > 64 * 1024:
        raise QueryError("props: 64 KB at most.", "invalid_request")
    return new


def serve_graph(store: Dict[str, Any], demand: Dict[str, Any]) -> Dict[str, Any]:
    """``ctx.db.graph`` in memory: the same operations and bounds as Technas (depth 6, 1,000 nodes returned)."""
    nodes, edges = store["nodes"], store["edges"]           # (label, key) → props ; (src, type, dst) → props
    op = demand["op"]

    def ref(v: Any, what: str) -> tuple:
        return (_graph_name(v[0], what), str(v[1]))

    def out(n: tuple, depth: int = 0) -> Dict[str, Any]:
        return {"label": n[0], "key": n[1], "props": copy.deepcopy(nodes.get(n, {})), "depth": depth}

    def ensure(n: tuple) -> None:
        if n not in nodes:
            if len(nodes) >= GRAPH_NODES_PER_BOT:
                raise LimitReached(f"{GRAPH_NODES_PER_BOT} nodes at most per bot.", "limit_reached")
            nodes[n] = {}

    def steps(frontier: list, types: Any, direction: str) -> list:
        found = []
        for (s, t, d) in edges:
            if types and t not in types:
                continue
            if direction in ("out", "both") and s in frontier:
                found.append((s, t, d))
            if direction in ("in", "both") and d in frontier:
                found.append((d, t, s))
        return found

    def bound(name: str, default: int, top: int) -> int:
        v = demand.get(name, default)
        if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= top:
            raise QueryError(f"{name} is from 1 to {top} (got {v!r}).", "invalid_request")
        return v

    types = demand.get("type")
    types = [types] if isinstance(types, str) else types
    direction = demand.get("direction") or "out"
    if direction not in ("out", "in", "both"):
        raise QueryError("direction: out, in or both.", "invalid_request")
    if op == "merge_node":
        n = (_graph_name(demand["label"], "label"), str(demand["key"]))
        ensure(n)
        nodes[n] = _graph_props(nodes[n], demand.get("props"), demand.get("inc"))
        return {"node": out(n)}
    if op == "merge_edge":
        s, d = ref(demand["from"], "from"), ref(demand["to"], "to")
        e = (s, _graph_name(demand["type"], "type"), d)
        ensure(s)
        ensure(d)
        edges[e] = _graph_props(edges.get(e, {}), demand.get("props"), demand.get("inc"))
        return {"edge": {"from": list(s), "type": e[1], "to": list(d), "props": copy.deepcopy(edges[e])}}
    if op == "delete_node":
        n = (demand["label"], str(demand["key"]))
        for e in [e for e in edges if n in (e[0], e[2])]:
            del edges[e]
        return {"deleted": 1 if nodes.pop(n, None) is not None else 0}
    if op == "delete_edge":
        e = (ref(demand["from"], "from"), demand["type"], ref(demand["to"], "to"))
        return {"deleted": 1 if edges.pop(e, None) is not None else 0}
    if op == "node":
        n = (demand["label"], str(demand["key"]))
        return {"node": out(n) if n in nodes else None}
    if op == "nodes":
        limit = bound("limit", SQL_ROWS_MAX, SQL_ROWS_MAX)
        where = demand.get("where") or {}
        found = sorted(n for n, p in nodes.items() if n[0] == demand["label"]
                       and all(p.get(k) == v for k, v in where.items()))
        return {"nodes": [out(n) for n in found[:limit]], "truncated": len(found) > limit}
    if op == "neighbors":
        start, depth = ref(demand["node"], "node"), bound("depth", 1, 6)
        limit = bound("limit", SQL_ROWS_MAX, SQL_ROWS_MAX)
        seen, frontier = {start: 0}, [start]
        for level in range(1, depth + 1):
            nxt = []
            for _s, _t, d in steps(frontier, types, direction):
                if d not in seen and len(seen) < GRAPH_VISITS_MAX:
                    seen[d] = level
                    nxt.append(d)
            frontier = nxt
        found = sorted(((n, l) for n, l in seen.items() if l and demand.get("label") in (None, n[0])),
                       key=lambda x: (x[1], x[0]))
        return {"nodes": [out(n, l) for n, l in found[:limit]], "truncated": len(found) > limit}
    if op == "shortest_path":
        start, end, hops = ref(demand["from"], "from"), ref(demand["to"], "to"), bound("max_hops", 6, 6)
        parents: Dict[tuple, Any] = {start: None}
        frontier = [start]
        for _ in range(hops):
            if end in parents or not frontier:
                break
            nxt = []
            for s, t, d in steps(frontier, types, direction):
                if d not in parents:
                    parents[d] = (s, t)
                    nxt.append(d)
            frontier = nxt
        if end not in parents or start not in nodes:
            return {"path": None, "edges": []}
        path, kinds = [end], []
        while parents[path[-1]] is not None:
            before, t = parents[path[-1]]
            kinds.append(t)
            path.append(before)
        return {"path": [out(n) for n in reversed(path)], "edges": list(reversed(kinds))}
    return {"nodes": len(nodes), "edges": len(edges), "nodes_max": GRAPH_NODES_PER_BOT, "edges_max": 500_000}
