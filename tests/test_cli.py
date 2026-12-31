"""The ``technas`` command: what it sends, what it prints, its exit codes, and what it never prints."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

import httpx
import pytest

from technas.cli import main
from technas.functions import Functions, FunctionsError, pack, read_manifest

SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "suivi_commande"
VALUE = "sk_live_tres_secret_9f3a"
FUNCTION = {
    "name": NAME, "runtime": "python", "version": 3, "events": ["whatsapp.message", "connector.tool"],
    "tools": ["etat_commande"], "timeout_s": 3, "memory_mb": 128, "fallback": "Un instant.", "updated_at": 1797000000,
    "versions": [{"version": 3, "digest": "abc123abc123abc123", "created_at": 1797000000, "active": True},
                 {"version": 2, "digest": "def456", "created_at": 1796000000, "active": False}],
    "secrets": ["CLE_API"],
}


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _run(argv: List[str], answer: Optional[Callable[[httpx.Request], httpx.Response]] = None, stdin: Any = None,
         ask: Optional[Callable[[str], str]] = None) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (answer or (lambda _r: httpx.Response(200, json=FUNCTION)))(request)

    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    stdout, stderr = io.StringIO(), io.StringIO()
    options: dict = {"functions": functions, "stdin": stdin or Piped(""), "stdout": stdout, "stderr": stderr}
    if ask is not None:
        options["ask"] = ask
    code = main(argv, **options)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _body(request: httpx.Request) -> Any:
    return json.loads(request.content)


# ── init ─────────────────────────────────────────────────────────────────────────────────────

def test_init_creates_a_folder_that_deploy_accepts(tmp_path):
    root = tmp_path / "Suivi-Commande"
    code, out, err, seen = _run(["init", str(root)])
    assert (code, err, seen) == (0, "", [])
    # technas.json only says where the code is: everything else comes from the Bot object.
    assert json.loads((root / "technas.json").read_text(encoding="utf-8")) == {"runtime": "python", "entree": "bot.py"}
    manifest = read_manifest(root)   # the manifest read from the code passes the checks of deploy
    assert (manifest["nom"], manifest["runtime"], manifest["entree"]) == ("suivi_commande", "python", "bot.py")
    assert manifest["evenements"] == ["whatsapp.message", "connector.tool"] and manifest["outils"][0]["nom"] == "etat_commande"
    assert manifest["repli"] and manifest["delai_s"] == 3 and manifest["reseau"] == []
    assert (manifest["fuseau"], manifest["langue"]) == ("Africa/Lome", "fr") and "memoire_mo" not in manifest
    source = (root / "bot.py").read_text(encoding="utf-8")
    assert "handle = bot.handle" in source and "from technas.bot import" in source
    assert '"type"' not in source and "actions" not in source      # no JSON written by hand
    # 0.6.1: the files as a tree, then the commands to run next.
    assert out.splitlines()[2:6] == [f"{root}/", "├─ technas.json", "├─ bot.py", "└─ .gitignore"]
    assert "technas deploy" in out and "technas run" in out
    assert len(pack(root)) < 225_000         # 0.99.0: the account that received a message, silence ; 0.94.0: a private answer in a group, a message replaced ; 0.93.0: a canvas shown in a call ; 0.90.0: an image shown in a call ; 0.87.0: what a server sends into a call ; 0.81.0: ctx.history, the lock with an owner ; 0.79.0: the camera of a video call ; 0.69.0: sales ; 0.57.0: personas, preload ; 0.54.0: the menu of a call ; 0.43.0: ctx.db.graph (the hub takes 10 MB, this budget is ours) ; 0.38.0: the limits of calls ; 0.36.0: the countries (Country.from_phone) ; 0.35.0: the keypad (Keypad) ; technas/bot.py, technas/db.py, technas/files.py (ctx.media of 0.24.0) and technas/limits.py (the limits per person of 0.28.0): the time zones of 0.6.1, the calls of 0.7.0, the team of 0.9.0, the reminders, callbacks and keys of 0.13.0, the statuses of 0.15.0, the played files of 0.17.0, the profile of 0.18.0, the cards of 0.19.0, ctx.db of 0.20.0, the result cards of 0.22.0, the public pages of 0.23.0, the scheduled tasks of 0.29.0


def test_init_for_node_writes_the_object_model_and_says_what_is_missing_to_load_it(tmp_path):
    root = tmp_path / "bot"
    code, out, err, _ = _run(["init", str(root), "--runtime", "node", "--name", "stock"])
    assert (code, err) == (0, "")
    assert json.loads((root / "technas.json").read_text(encoding="utf-8")) == {"runtime": "node", "entree": "bot.mjs"}
    source = (root / "bot.mjs").read_text(encoding="utf-8")
    assert 'new Bot("stock"' in source and "export const handle = bot.handle" in source
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    with pytest.raises(FunctionsError) as caught:      # the node module of the SDK is not in the folder yet
        read_manifest(root)
    assert "npm install technas" in caught.value.defects[0]


def test_the_python_example_bot_answers_both_events(tmp_path):
    _run(["init", str(tmp_path / "bot")])
    scope: dict = {}
    exec(compile((tmp_path / "bot" / "bot.py").read_text(encoding="utf-8"), "bot.py", "exec"), scope)

    class Ctx:
        secrets: dict = {}
        log = staticmethod(lambda *_: None)

    message = scope["handle"]({"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Awa"}, Ctx())
    assert message["actions"][0] == {"type": "texte", "texte": "Commande 42 : en préparation."}
    tool = scope["handle"]({"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}, "from": "228"}, Ctx())
    assert tool == {"contenu": {"numero": "42", "etat": "en préparation"}}


def test_init_never_replaces_a_file(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    for name in ("technas.json", "bot.py", ".gitignore"):
        (root / name).write_text("mine", encoding="utf-8")
    code, out, _, _ = _run(["init", str(root)])
    assert code == 0 and "kept" in out and "created" not in out
    assert [(root / name).read_text(encoding="utf-8") for name in ("technas.json", "bot.py", ".gitignore")] == ["mine"] * 3
    (root / "bot.py").unlink()
    code, out, _, _ = _run(["init", str(root), "--json"])
    assert json.loads(out)["created"] == ["bot.py"] and json.loads(out)["kept"] == ["technas.json", ".gitignore"]
    assert (root / "technas.json").read_text(encoding="utf-8") == "mine"


def test_init_takes_a_name_and_refuses_a_wrong_one(tmp_path):
    code, _, _, _ = _run(["init", str(tmp_path / "a"), "--name", "stock"])
    assert code == 0 and read_manifest(tmp_path / "a")["nom"] == "stock"
    code, _, err, _ = _run(["init", str(tmp_path / "b"), "--name", "Stock!"])
    assert code == 2 and "--name" in err and not (tmp_path / "b").exists()


# ── deploy ───────────────────────────────────────────────────────────────────────────────────

def test_deploy_sends_the_folder_and_says_what_is_in_service(tmp_path):
    _run(["init", str(tmp_path / NAME)])
    code, out, err, seen = _run(["deploy", str(tmp_path / NAME)])
    assert (code, err) == (0, "")
    assert (seen[0].method, seen[0].url.path) == ("PUT", f"/v1/functions/{NAME}")
    assert set(_body(seen[0])) == {"manifest", "archive"}
    # 0.6.1: the steps first, one line each, then a table.
    assert out.startswith("✓ Read the bot · ") and f"✓ Deployed {NAME} · v3 · python" in out.splitlines()
    assert "✓ Put in service · v3" in out.splitlines() and "  tools     etat_commande" in out.splitlines()


def test_deploy_takes_a_note_and_the_mcp_tool_too(tmp_path):
    from technas import mcp

    _run(["init", str(tmp_path / NAME)])
    code, _, err, seen = _run(["deploy", str(tmp_path / NAME), "--note", "Fixes the price on Mondays"])
    assert (code, err) == (0, "") and _body(seen[0])["note"] == "Fixes the price on Mondays"
    code, _, err, seen = _run(["deploy", str(tmp_path / NAME), "--note", "x" * 501])
    assert code != 0 and "500 characters" in err and not seen
    tool = next(x for x in mcp.TOOLS if x.name == "technas_deploy")
    assert tool.argv({"directory": "bot", "note": "--no-key"}) == ["deploy", "bot", "--note=--no-key"]
    assert tool.argv({"directory": "bot"}) == ["deploy", "bot"]
    with pytest.raises(mcp._Refused):
        tool.argv({"directory": "bot", "note": 5})


def test_deploy_lists_the_defects_one_per_line_and_exits_1(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps({"nom": "X", "runtime": "php", "entree": "bot.py"}), encoding="utf-8")
    code, out, err, seen = _run(["deploy", str(root)])
    assert (code, out, seen) == (1, "", [])
    lines = err.splitlines()
    assert lines[0].startswith("error: invalid_function:") and len(lines) == 4
    assert lines[1].startswith("- `nom`") and lines[2].startswith("- `runtime`") and lines[3].startswith("fix: ")

    defects = ["5 fonctions au plus par compte", "`entree` : `bot.py` n'exporte pas `handle`"]
    refused = lambda _r: httpx.Response(422, json={"code": "invalid_function", "message": "Function refused", "defects": defects})
    _run(["init", str(tmp_path / NAME)])
    code, out, err, _ = _run(["deploy", str(tmp_path / NAME), "--json"], refused)
    assert code == 1 and out == ""
    error = json.loads(err)["error"]
    assert (error["code"], error["message"], error["defects"]) == ("invalid_function", "Function refused", defects)
    assert "technas check" in error["fix"]


def test_unavailable_says_hosting_is_stopped_and_no_longer_speaks_of_a_pilot(tmp_path):
    off = lambda _r: httpx.Response(503, json={"code": "unavailable", "message": "Functions are off"})
    code, out, err, _ = _run(["list"], off)
    assert code == 1 and out == "" and err.startswith("error: unavailable: Functions are off") and "ask Technas" in err and "pilot" not in err


# ── list, versions, rollback, remove, logs ───────────────────────────────────────────────────

def test_list_and_versions_and_rollback_and_remove():
    code, out, _, seen = _run(["list"], lambda _r: httpx.Response(200, json={"functions": [FUNCTION]}))
    assert code == 0 and out.startswith(f"{NAME}  v3  python") and seen[0].url.path == "/v1/functions"
    code, out, _, _ = _run(["list"], lambda _r: httpx.Response(200, json={"functions": []}))
    assert code == 0 and "technas init" in out

    code, out, _, seen = _run(["versions", NAME])
    assert code == 0 and seen[0].url.path == f"/v1/functions/{NAME}"
    assert out.splitlines() == ["v3  2026-12-11 14:40:00Z  abc123abc123  in service", "v2  2026-11-30 00:53:20Z  def456"]

    code, out, _, seen = _run(["rollback", NAME], lambda _r: httpx.Response(200, json={**FUNCTION, "version": 2}))
    assert (code, out.strip(), _body(seen[0])) == (0, f"{NAME} is back on v2", {})
    code, _, _, seen = _run(["rollback", NAME, "2"])
    assert code == 0 and seen[0].url.path.endswith("/rollback") and _body(seen[0]) == {"version": 2}

    code, out, _, seen = _run(["remove", NAME], lambda _r: httpx.Response(200, json={"removed": True}))
    assert (code, out.strip(), seen[0].method) == (0, f"Removed {NAME}", "DELETE")

    code, _, err, _ = _run(["versions", "inconnue"], lambda _r: httpx.Response(404, json={"code": "not_found", "message": "No such function"}))
    assert code == 1 and err.splitlines() == ["error: not_found: No such function", "fix: See the names: technas list."]


def test_logs():
    logs = {"logs": [{"at": 1797000100, "version": 3, "event": "whatsapp.message", "outcome": "crash", "ms": 12,
                      "lines": "message 42\nKeyError: 'numero'"}]}
    code, out, _, seen = _run(["logs", NAME, "-n", "5"], lambda _r: httpx.Response(200, json=logs))
    assert code == 0 and seen[0].url.query == b"limit=5"
    assert out.splitlines() == ["2026-12-11 14:41:40Z  v3  whatsapp.message  crash  12 ms", "  message 42", "  KeyError: 'numero'"]
    code, out, _, seen = _run(["logs", NAME, "--json"], lambda _r: httpx.Response(200, json=logs))
    assert seen[0].url.query == b"limit=20" and json.loads(out)[0]["outcome"] == "crash"


# ── secrets ──────────────────────────────────────────────────────────────────────────────────

def test_secrets_set_reads_the_value_on_standard_input_and_never_prints_it():
    names = lambda _r: httpx.Response(200, json={"secrets": ["CLE_API"]})
    code, out, err, seen = _run(["secrets", "set", NAME, "CLE_API"], names, stdin=Piped(VALUE + "\n"))
    assert (code, err) == (0, "")
    assert (seen[0].method, seen[0].url.path) == ("PUT", f"/v1/functions/{NAME}/secrets")
    assert _body(seen[0]) == {"values": {"CLE_API": VALUE}}
    assert out.strip() == f"CLE_API set on {NAME}. Secrets: CLE_API"
    assert VALUE not in out + err


def test_secrets_set_asks_without_echo_on_a_terminal():
    asked: List[str] = []
    code, out, err, seen = _run(["secrets", "set", NAME, "CLE_API", "--json"],
                                lambda _r: httpx.Response(200, json={"secrets": ["CLE_API"]}),
                                stdin=Terminal(""), ask=lambda prompt: (asked.append(prompt), VALUE)[1])
    assert code == 0 and asked == ["Value of CLE_API (hidden): "]
    assert _body(seen[0]) == {"values": {"CLE_API": VALUE}} and json.loads(out) == {"secrets": ["CLE_API"]}
    assert VALUE not in out + err


def test_the_value_of_a_secret_is_never_an_argument_and_never_empty():
    code, out, err, seen = _run(["secrets", "set", NAME, "CLE_API", VALUE])
    assert (code, seen) == (2, []) and VALUE not in out + err
    code, _, err, seen = _run(["secrets", "set", NAME, "CLE_API"], stdin=Piped(""))
    assert (code, seen) == (2, []) and "standard input" in err


def test_a_server_that_echoes_the_value_or_the_key_does_not_make_the_command_print_it(monkeypatch):
    monkeypatch.setenv("TECHNAS_SECRET", SECRET)
    echo = lambda r: httpx.Response(422, json={"code": "invalid_request", "message": f"bad value {VALUE} for key {SECRET}",
                                               "defects": [f"{VALUE} is too long"]})
    for extra in ([], ["--json"]):
        code, out, err, _ = _run(["secrets", "set", NAME, "CLE_API"] + extra, echo, stdin=Piped(VALUE))
        assert code == 1 and VALUE not in out + err and SECRET not in out + err and "***" in err


def test_secrets_unset_and_list():
    code, out, _, seen = _run(["secrets", "unset", NAME, "ANCIENNE"], lambda _r: httpx.Response(200, json={"secrets": []}))
    assert code == 0 and _body(seen[0]) == {"values": {"ANCIENNE": None}}
    assert out.strip() == f"ANCIENNE unset on {NAME}. Secrets: none"
    code, out, _, seen = _run(["secrets", "list", NAME])
    assert (code, out.strip(), seen[0].method, seen[0].url.path) == (0, "CLE_API", "GET", f"/v1/functions/{NAME}")


# ── invoke ───────────────────────────────────────────────────────────────────────────────────

def test_invoke_with_a_message_or_with_json():
    answer = {"ok": True, "outcome": "ok", "version": 3, "ms": 41,
              "response": {"actions": [{"type": "texte", "texte": "Commande 42 : en préparation."}]}, "logs": "message 42\n"}
    code, out, err, seen = _run(["invoke", NAME, "--message", "42"], lambda _r: httpx.Response(200, json=answer))
    assert (code, err) == (0, "")
    assert (seen[0].method, seen[0].url.path) == ("POST", f"/v1/functions/{NAME}/invoke")
    assert _body(seen[0]) == {"event": {"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Test"}}
    # 0.6.1: the run reads as a conversation, then the status line, then the logs under their title.
    assert out.splitlines()[:2] == ["Test › 42", "Bot › Commande 42 : en préparation."]
    assert "ok · v3 · 41 ms" in out.splitlines() and out.splitlines()[-1] == "  message 42"

    event = {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}, "from": "22890000000"}
    code, out, _, seen = _run(["invoke", NAME, json.dumps(event), "--json"], lambda _r: httpx.Response(200, json=answer))
    assert code == 0 and _body(seen[0]) == {"event": event} and json.loads(out)["response"] == answer["response"]


def test_invoke_exits_1_when_the_code_failed_and_2_on_a_wrong_event():
    crash = {"ok": False, "outcome": "crash", "version": 3, "ms": 9, "response": None, "logs": "KeyError: 'numero'"}
    code, out, _, _ = _run(["invoke", NAME, "--message", "42"], lambda _r: httpx.Response(200, json=crash))
    assert code == 1 and "crash · v3 · 9 ms" in out.splitlines() and "KeyError" in out
    for argv in (["invoke", NAME], ["invoke", NAME, "{not json"], ["invoke", NAME, "[]"], ["invoke", NAME, "{}", "--message", "x"]):
        code, out, err, seen = _run(argv)
        assert (code, out, seen) == (2, "", []) and err.startswith("error: usage:")


# ── The command line itself ──────────────────────────────────────────────────────────────────

def test_a_wrong_command_line_exits_2():
    for argv in ([], ["frobnicate"], ["secrets"], ["secrets", "set", NAME], ["rollback", NAME, "two"], ["logs"]):
        code, out, err, seen = _run(argv)
        assert (code, out, seen) == (2, "", []) and err.startswith("error: usage:"), argv


def test_without_a_secret_the_command_says_which_variable_and_quotes_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("TECHNAS_SECRET", raising=False)
    monkeypatch.setenv("TECHNAS_PAY_SECRET", "a-wrong-value-that-must-not-show")
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(["list"], stdout=stdout, stderr=stderr)
    assert code == 1 and "TECHNAS_SECRET" in stderr.getvalue() and stderr.getvalue().startswith("error: invalid_secret")
    assert "a-wrong-value" not in stdout.getvalue() + stderr.getvalue()


def test_the_command_is_installed_and_runs_as_a_module():
    out = subprocess.run([sys.executable, "-m", "technas", "--version"], capture_output=True, text=True, check=True).stdout
    assert out.startswith("technas 0.")
    pyproject = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert 'technas = "technas.cli:main"' in pyproject
