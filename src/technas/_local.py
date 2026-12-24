"""Load and play a bot on the developer's machine, in a process of its own runtime. No key, no network."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

#: Seconds given to the runtime to load the entry file and print the manifest.
LOAD_TIMEOUT = 15.0
_MARK = "@@technas-runner@@"
_RUNNER = Path(__file__).with_name("_runner.py")

_NODE = r"""
import { pathToFileURL } from "node:url";
const MARK = "@@technas-runner@@";
let input = "";
for await (const chunk of process.stdin) input += chunk;
const request = JSON.parse(input);
const lines = [];
const keep = (...parts) => { lines.push(parts.map((p) => (typeof p === "string" ? p : JSON.stringify(p))).join(" ")); };
for (const level of ["log", "info", "warn", "error", "debug"]) console[level] = keep;
const isBot = (v) => v !== null && typeof v === "object" && typeof v.manifest === "function" && typeof v.handle === "function";
let answer;
try {
  const mod = await import(pathToFileURL(request.entry).href);
  const handle = mod.handle ?? mod.default;
  const bot = isBot(handle?.bot) ? handle.bot : Object.values(mod).find(isBot);
  if (typeof handle !== "function") {
    throw new Error(bot ? "the entry file creates a Bot but does not hand it to Technas: end the file with `export const handle = bot.handle;`"
                        : "the entry file exports neither a Bot nor handle(event, ctx): start from `technas init --runtime node`");
  }
  if (request.mode === "manifest") {
    answer = { ok: true, manifest: bot ? bot.manifest() : null, sdk: bot?.sdk === true };
  } else if (request.mode === "menus") {
    answer = { ok: true, sentences: bot?._tree?.sentences?.() ?? null };
  } else {
    const ctx = { function: request.function, version: "local", deadline: Date.now() / 1000 + request.timeout, log: keep };
    Object.defineProperty(ctx, "secrets", { value: request.secrets ?? {}, enumerable: false });
    // `ctx.db` of this machine, when the technas of the folder has it (technas-node 0.54.0 and later).
    let localDatabase;
    try {
      ({ localDatabase } = await import(new URL("./local_db.mjs", import.meta.resolve("technas/db")).href));
    } catch { /* no technas in the folder, or an older one: the bot runs without it */ }
    const database = localDatabase?.(request.db, String(request.event.from ?? request.event.schedule ?? ""));
    if (database) ctx.db = database.view;
    const start = Date.now();
    let response;
    try {
      response = (await handle(request.event, ctx)) ?? {};
    } finally {
      database?.keep();
    }
    answer = { ok: true, response, ms: Date.now() - start };
  }
} catch (error) {
  answer = { ok: false, error: { type: error?.name ?? "Error", message: String(error?.message ?? error), where: "", trace: String(error?.stack ?? "") } };
}
answer.logs = lines.join("\n");
process.stdout.write(MARK + JSON.stringify(answer) + "\n");
"""


class LocalError(Exception):
    """The runtime could not be started, or did not answer. ``code``: ``runtime_missing`` or ``timeout``."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _command(runtime: str) -> List[str]:
    if runtime == "python":
        return [sys.executable, str(_RUNNER)]
    node = shutil.which("node")
    if node is None:
        raise LocalError("runtime_missing", "Node.js is not installed on this machine, and the command needs it to read "
                                            "a node bot. Install Node.js 22 (https://nodejs.org), then run the same command again.")
    return [node, "--input-type=module", "-e", _NODE]


def spawn(root: Path, runtime: str, entry: str, request: Mapping[str, Any], wait: float) -> Dict[str, Any]:
    """Run one request in the runtime of the bot and return its answer (``ok``, ``logs``, then ``manifest``,
    ``response`` or ``error``)."""
    root = root.resolve()
    body = {**request, "directory": str(root), "entry": str(root / entry) if runtime == "node" else entry,
            "sdk": str(Path(__file__).resolve().parent.parent)}
    # The developer's folder is never written to: no __pycache__ appears because of the command.
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        done = subprocess.run(_command(runtime), input=json.dumps(body), capture_output=True, text=True, cwd=str(root),
                              env=env, timeout=wait, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        raise LocalError("timeout", f"{entry} did not answer within {wait:g} seconds: something waits at import or in "
                                    "the handler (a network call without timeout, an input()).") from None
    except OSError as error:
        raise LocalError("runtime_missing", f"The {runtime} runtime could not be started: {error.strerror or error}.") from None
    line = next((l for l in reversed(done.stdout.splitlines()) if l.startswith(_MARK)), None)
    if line is None:
        tail = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["no output"]
        return {"ok": False, "logs": done.stdout, "error": {"type": "RuntimeError", "where": "", "trace": done.stderr,
                                                           "message": f"the {runtime} process stopped: {tail[0]}"}}
    return json.loads(line[len(_MARK):])


def describe(entry: str, error: Mapping[str, Any], runtime: str) -> str:
    """One sentence for a failure of the developer's code: what, where, and what to do when we know."""
    message = f"{error.get('type')}: {error.get('message')}"
    if error.get("where"):
        message += f" ({error['where']})"
    text = str(error.get("message") or "")
    if runtime == "node" and "technas" in text and ("Cannot find package" in text or "Cannot find module" in text):
        message += ". The bot module is not in the folder: run `npm install technas` there."
    if runtime == "python" and error.get("type") == "ModuleNotFoundError":
        message += ". Install it for local runs (pip install …) and list it in requirements.txt: `technas deploy` then puts it in the archive."
    return f"{entry} could not be loaded: {message}"


def menus(root: Path, runtime: str, entry: str) -> Optional[List[Tuple[str, str]]]:
    """(language, words) of each menu of ``bot.menu(…, calls=…)``, or ``None`` when the bot has no such menu."""
    answer = spawn(root, runtime, entry, {"mode": "menus"}, LOAD_TIMEOUT)
    if not answer.get("ok"):
        raise ValueError(describe(entry, answer.get("error") or {}, runtime))
    found = answer.get("sentences")
    return None if found is None else [(str(language), str(words)) for language, words in found]


def manifest(root: Path, runtime: str, entry: str) -> Tuple[Optional[Dict[str, Any]], bool]:
    """(the manifest the ``Bot`` of the entry file gives, or ``None`` when the file has a bare ``handle``;
    whether the bot asks for the whole SDK)."""
    answer = spawn(root, runtime, entry, {"mode": "manifest"}, LOAD_TIMEOUT)
    if not answer.get("ok"):
        raise ValueError(describe(entry, answer.get("error") or {}, runtime))
    found = answer.get("manifest")
    return (dict(found) if isinstance(found, dict) else None), bool(answer.get("sdk"))
