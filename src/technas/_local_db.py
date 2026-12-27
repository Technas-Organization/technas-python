"""``ctx.db`` of a run on THIS machine (``technas run``, ``technas chat``): the database of the tests, kept
between two runs in ``.technas/db.json`` (documents, cache, graph) and ``.technas/db.sqlite`` (``ctx.db.sql``).
technas-node reads and writes the same files. Never in the archive of a deployed bot."""

import itertools
import json
import os
import sqlite3
from typing import Any, Dict

from technas._sql_memory import serve
from technas.db import MemoryDatabase, Sql


class LocalDatabase:
    """``view`` is what the code reads as ``ctx.db``; ``keep()`` writes what changed."""

    def __init__(self, path: str, person: str) -> None:
        self._path = path
        self._memory = MemoryDatabase()
        self._load()
        self._before = self._dump()
        self._sqlite: Any = None
        self.view = self._memory._for(person)
        self.view._sql = Sql(self._serve_sql)

    def _folder(self) -> str:
        folder = os.path.dirname(self._path)
        os.makedirs(folder, exist_ok=True)
        ignore = os.path.join(folder, ".gitignore")
        if not os.path.exists(ignore):
            with open(ignore, "w", encoding="utf-8") as file:
                file.write("*\n")
        return folder

    def _serve_sql(self, demand: Dict[str, Any]) -> Dict[str, Any]:
        if self._sqlite is None:            # a bot without ctx.db.sql leaves no file
            self._sqlite = sqlite3.connect(os.path.join(self._folder(), "db.sqlite"), isolation_level=None)
        return serve(self._sqlite, demand)

    def _load(self) -> None:
        try:
            with open(self._path, encoding="utf-8") as file:
                kept = json.load(file)
            rows = {name: list(found) for name, found in kept["documents"].items()}
            keys = {key: (one["value"], one["end"]) for key, one in kept["cache"].items()}
            turns = dict(kept.get("history") or {})
            nodes = {(label, key): props for label, key, props in kept["nodes"]}
            edges = {(tuple(s), kind, tuple(t)): props for s, kind, t, props in kept["edges"]}
            last = max((int(row["id"][8:], 16) for found in rows.values() for row in found), default=0)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return                          # nothing kept yet, or a file nobody can read: start empty
        memory = self._memory
        memory._rows.update(rows)
        memory._keys.update(keys)
        memory._turns.update(turns)
        memory._graph_store = {"nodes": nodes, "edges": edges}
        memory._ids = itertools.count(last + 1)     # the ids keep growing from one run to the next

    def _dump(self) -> str:
        memory = self._memory
        return json.dumps({
            "documents": {name: rows for name, rows in memory._rows.items() if rows},
            "cache": {key: {"value": value, "end": end} for key, (value, end) in memory._keys.items()},
            "history": memory._turns,
            "nodes": [[label, key, props] for (label, key), props in memory._graph_store["nodes"].items()],
            "edges": [[list(s), kind, list(t), props] for (s, kind, t), props in memory._graph_store["edges"].items()],
        }, ensure_ascii=False, indent=2)

    def keep(self) -> None:
        """Write what the run changed, all at once: a crash after an ``insert`` keeps it, as on Technas."""
        if self._sqlite is not None:
            self._sqlite.close()
        after = self._dump()
        if after == self._before:
            return
        self._folder()
        draft = f"{self._path}.{os.getpid()}"
        with open(draft, "w", encoding="utf-8") as file:
            file.write(after + "\n")
        os.replace(draft, self._path)
