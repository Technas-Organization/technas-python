"""The commands that need no key (init --more, run, check, guide), the new options of deploy and invoke,
and ``technas mcp``."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import _guide
from technas import bot as bot_module
from technas import mcp
from technas.bot import Bot
from technas.cli import main
from technas.functions import Functions, pack
from technas.whatsapp import ai_with_functions, reply_with_function

SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "suivi_commande"
FUNCTION = {"name": NAME, "runtime": "python", "version": 3, "events": ["whatsapp.message", "connector.tool"],
            "tools": ["etat_commande"], "timeout_s": 3, "memory_mb": 128, "fallback": "Un instant.", "updated_at": 1797000000,
            "versions": [], "secrets": []}
INVOKED = {"ok": True, "outcome": "ok", "version": 3, "ms": 12, "response": {"actions": [{"type": "texte", "texte": "ok"}]}, "logs": ""}


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


def _functions(seen: List[httpx.Request], answer: Optional[Callable[[httpx.Request], httpx.Response]] = None) -> Functions:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/secrets") and request.method == "PUT":
            return httpx.Response(200, json={"secrets": sorted(json.loads(request.content)["values"])})
        if request.url.path.endswith("/invoke"):
            return httpx.Response(200, json=INVOKED)
        return (answer or (lambda _r: httpx.Response(200, json=FUNCTION)))(request)
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _run(argv: List[str], answer: Optional[Callable[[httpx.Request], httpx.Response]] = None) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(argv, functions=_functions(seen, answer), stdin=Piped(""), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _init(tmp_path: Path, *options: str) -> Path:
    root = tmp_path / NAME
    assert _run(["init", str(root), *options])[0] == 0
    return root


# ── init --more ──────────────────────────────────────────────────────────────────────────────

def test_init_writes_a_bot_that_passes_check_and_its_own_run(tmp_path):
    root = _init(tmp_path)
    assert sorted(p.name for p in root.iterdir()) == [".gitignore", "bot.py", "technas.json"]
    assert ".technas/" in (root / ".gitignore").read_text(encoding="utf-8")
    code, out, err, seen = _run(["check", str(root)])
    assert (code, err, seen) == (0, "", []) and out.startswith(f"{NAME} is ready to deploy. Nothing was sent.")
    code, out, _, _ = _run(["run", str(root), "--message", "42"])
    assert code == 0 and "Commande 42 : en préparation." in out


def test_init_more_writes_every_case_and_the_model_passes_check_and_its_own_tests(tmp_path):
    root = _init(tmp_path, "--more")
    assert sorted(p.name for p in root.iterdir()) == [".gitignore", "bot.py", "requirements.txt", "technas.json", "test_bot.py"]
    source = (root / "bot.py").read_text(encoding="utf-8")
    for shown in ("Reply.text(", ".link(", ".choices(", "Reply.handoff(", "@bot.on_choice(", "@bot.tool", "ctx.state[", "ctx.now()",
                  "ctx.secret(", "ctx.log(", "ctx.remaining()", "ToolResult(", "Literal[", "Optional[", "network=[", "sdk=True",
                  "ctx.technas.pay.payments.create(", "payment.checkout_url", "ctx.technas.llm.chat(", "Model.FAST",
                  "handle = bot.handle"):
        assert shown in source, shown
    # The real names of the SDK, not invented ones.
    from technas.llm import Llm
    from technas.pay import Pay
    assert callable(Llm.chat) and "payments" in vars(Pay(SECRET)) and hasattr(technas.Model, "FAST")
    requirements = (root / "requirements.txt").read_text(encoding="utf-8")
    assert requirements.strip() and all(line.startswith("#") or not line.strip() for line in requirements.splitlines())
    # Its own tests pass, with no key and no network.
    done = subprocess.run([sys.executable, "test_bot.py"], cwd=str(root), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "tests passed" in done.stdout, done.stdout + done.stderr
    # And it passes check: the whole SDK is packed because of sdk=True.
    code, out, err, seen = _run(["check", str(root), "--json"])
    assert (code, err, seen) == (0, "", [])
    checked = json.loads(out)
    assert checked["ok"] is True and checked["sdk"] is True and checked["warnings"] == []
    assert checked["manifest"]["nom"] == NAME and len(checked["manifest"]["outils"]) >= 2
    assert checked["archive"]["files"] > 50 and checked["archive"]["bytes"] < 10 * 1024 * 1024
    assert not list(root.rglob("__pycache__")) or all(".technas" in str(p) for p in root.rglob("__pycache__"))


def test_the_complete_model_plays_a_conversation_in_two_steps(tmp_path):
    root = _init(tmp_path, "--more")
    code, out, _, _ = _run(["run", str(root), "--message", "Bonjour"])
    assert code == 0 and "Bonjour Test" in out
    source = (root / "test_bot.py").read_text(encoding="utf-8")
    assert "state=turn.state" in source and "technas=FAKE_TECHNAS" in source and "choice=" in source


# ── run ──────────────────────────────────────────────────────────────────────────────────────

def test_run_plays_a_message_a_choice_and_a_tool_without_a_key(tmp_path, monkeypatch):
    monkeypatch.delenv("TECHNAS_SECRET", raising=False)
    monkeypatch.delenv("TECHNAS_PAY_SECRET", raising=False)
    root = _init(tmp_path)
    seen: List[httpx.Request] = []
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(["run", str(root), "--message", "42"], stdin=Piped(""), stdout=stdout, stderr=stderr)     # no client given, no key set
    assert (code, stderr.getvalue()) == (0, "") and stdout.getvalue().startswith("ok  local  ")
    code, out, _, seen = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42", "--json"])
    assert code == 0 and seen == []
    assert json.loads(out) == {"ok": True, "outcome": "ok", "version": None, "ms": json.loads(out)["ms"],
                               "response": {"contenu": {"numero": "42", "etat": "en préparation"}}, "logs": ""}


def test_run_keeps_the_memory_of_the_conversation_between_two_runs(tmp_path):
    root = _init(tmp_path, "--more")
    kept = root / ".technas" / "state.json"
    code, out, _, _ = _run(["run", str(root), "--message", "42", "--secret", "CLE_API=valeur-de-test"])
    assert "valeur-de-test" not in out
    code, out, _, _ = _run(["run", str(root), "--message", "payer"])
    assert code == 0, out
    state = json.loads(kept.read_text(encoding="utf-8"))
    assert state == {"22890000000": {"step": "email"}} and f"memory kept in {kept}" in out
    # Another person has their own memory; --state replaces it; an emptied state forgets.
    code, out, _, _ = _run(["run", str(root), "--message", "x", "--sender", "22811111111", "--state", '{"step": "address"}'])
    assert code == 0 and "Livraison prévue à l'adresse : x" in out and "forgotten" in out
    assert list(json.loads(kept.read_text(encoding="utf-8"))) == ["22890000000"]
    assert not [n for n in zipfile.ZipFile(io.BytesIO(pack(root))).namelist() if n.startswith(".technas")]


def test_run_takes_a_choice(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text('''from technas.bot import Bot, Reply
bot = Bot("choix_bot")

@bot.on_choice("oui", "non")
def picked(message, ctx):
    return Reply.text(f"choisi {message.choice} après {ctx.state.get('avant', 'rien')}")

handle = bot.handle
''', encoding="utf-8")
    code, out, _, _ = _run(["run", str(root), "--choice", "oui", "--state", '{"avant": "42"}'])
    assert code == 0 and "choisi oui après 42" in out


def test_run_exits_1_on_a_crash_and_says_what_to_do(tmp_path):
    root = _init(tmp_path)
    (root / "bot.py").write_text((root / "bot.py").read_text(encoding="utf-8").replace("handle = bot.handle", "handle = bot.handle\n1 / 0"),
                                 encoding="utf-8")
    code, out, err, _ = _run(["run", str(root), "--message", "42"])
    assert code == 1 and out == "" and "ZeroDivisionError" in err and "fix:" in err


@pytest.mark.parametrize("argv, said", [
    ([], "say what to play"),
    (["--message", "x", "--tool", "t"], "say what to play"),
    (["--arg", "numero=42", "--message", "x"], "--arg goes with --tool"),
    (["--tool", "t", "--arg", "numero"], "key=value"),
    (["--tool", "t", "--state", "{}"], "--state goes with"),
    (["--message", "x", "--state", "[1]"], "JSON object"),
    (["--message", "x", "--secret", "cle=valeur-secrete"], "capital letters"),
    (["--message", "x", "--secret", "valeur-secrete"], "key=value"),
])
def test_a_wrong_run_line_exits_2_and_never_echoes_a_secret(tmp_path, argv, said):
    root = _init(tmp_path)
    code, out, err, _ = _run(["run", str(root), *argv])
    assert code == 2 and out == "" and said in err and "valeur-secrete" not in err


# ── check ────────────────────────────────────────────────────────────────────────────────────

def test_check_prints_what_deploy_would_send_and_lists_the_defects(tmp_path):
    root = _init(tmp_path)
    code, out, _, _ = _run(["check", str(root)])
    for row in ("runtime   python (bot.py)", "events    whatsapp.message, connector.tool", "tools     etat_commande(numero)",
                "timeout   3 s", "clock     Africa/Lome, language fr", "sdk       technas.bot only", f"Next: technas deploy {root}"):
        assert row in out, row
    (root / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('Mauvais')\nhandle = bot.handle\n", encoding="utf-8")
    code, out, err, seen = _run(["check", str(root)])
    assert (code, out, seen) == (1, "", []) and err.startswith("error: invalid_function:") and "fix:" in err
    code, _, err, _ = _run(["check", str(root), "--json"])
    error = json.loads(err)["error"]
    assert code == 1 and error["code"] == "invalid_function" and error["defects"] and error["fix"]


# ── deploy and the key of ctx.technas ────────────────────────────────────────────────────────

def test_deploy_stores_the_key_says_it_in_one_line_and_never_prints_it(tmp_path):
    root = _init(tmp_path, "--more")
    code, out, err, seen = _run(["deploy", str(root)])
    assert (code, err) == (0, "") and [r.url.path for r in seen] == [f"/v1/functions/{NAME}", f"/v1/functions/{NAME}/secrets"]
    assert "TECHNAS_SECRET stored as a secret of this bot, so ctx.technas works" in out.splitlines()
    assert SECRET not in out and "whsec" not in out
    code, out, _, _ = _run(["deploy", str(root), "--json"])
    assert code == 0 and json.loads(out)["secrets"] == ["TECHNAS_SECRET"] and SECRET not in out


def test_deploy_no_key_leaves_the_secret_to_the_developer(tmp_path):
    root = _init(tmp_path, "--more")
    code, out, _, seen = _run(["deploy", str(root), "--no-key"])
    assert code == 0 and len(seen) == 1 and "stored" not in out
    assert f"technas secrets set {NAME} TECHNAS_SECRET" in out


def test_deploy_of_a_light_bot_says_nothing_about_the_key(tmp_path):
    code, out, _, seen = _run(["deploy", str(_init(tmp_path))])
    assert code == 0 and len(seen) == 1 and "TECHNAS_SECRET" not in out


# ── invoke ───────────────────────────────────────────────────────────────────────────────────

def test_invoke_takes_a_tool_with_arguments_a_choice_and_a_state():
    code, out, _, seen = _run(["invoke", NAME, "--tool", "etat_commande", "--arg", "numero=42", "--arg", "note=a=b"])
    assert code == 0 and json.loads(seen[0].content) == {"event": {"type": "connector.tool", "outil": "etat_commande",
                                                                   "arguments": {"numero": "42", "note": "a=b"}, "from": "22890000000"}}
    code, _, _, seen = _run(["invoke", NAME, "--choice", "oui", "--state", '{"order": "42"}'])
    event = json.loads(seen[0].content)["event"]
    assert (event["type"], event["choice"], event["state"], event["text"]) == ("whatsapp.message", "oui", {"order": "42"}, "")
    code, _, err, seen = _run(["invoke", NAME, "--message", "x", "--arg", "numero=42"])
    assert code == 2 and seen == [] and "--arg goes with --tool" in err


# ── guide ────────────────────────────────────────────────────────────────────────────────────

def test_guide_needs_no_key_and_tells_the_whole_path(monkeypatch):
    monkeypatch.delenv("TECHNAS_SECRET", raising=False)
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(["guide"], stdin=Piped(""), stdout=stdout, stderr=stderr)
    text = stdout.getvalue()
    assert (code, stderr.getvalue()) == (0, "")
    for said in ("technas init", "technas run", "technas check", "technas deploy", "technas secrets set", "technas invoke",
                 "technas logs", "technas rollback", "technas mcp", "from technas.bot import", "Python 3.13", "Node 22", "128 MB",
                 "UTC", "requirements.txt", "10 MB", "50 MB", "5,000 files", "1 to 30 seconds", "6 at most", "sdk=True",
                 "ctx.technas", "same quotas, same credits", "TECHNAS_SECRET", "--no-key", "invalid_function", "unavailable"):
        assert said in text, said
    assert "—" not in text
    for banned in ("AWS", "Lambda", "Amazon", "click", "tap "):
        assert banned not in text, banned


def test_guide_json_is_the_same_knowledge_as_data():
    code, out, _, seen = _run(["guide", "--json"])
    data = json.loads(out)
    assert code == 0 and seen == []
    assert list(data) == ["version", "summary", "steps", "example", "commands", "exit_codes", "classes", "exceptions",
                          "tool_parameters", "flow", "server", "limits", "errors", "outcomes", "wire", "mcp"]
    assert data["version"] == technas.__version__
    assert [c["name"] for c in data["commands"]] == ["guide", "init", "run", "check", "deploy", "list", "versions", "rollback",
                                                     "secrets set", "secrets unset", "secrets list", "logs", "invoke", "remove", "mcp"]
    deploy = next(c for c in data["commands"] if c["name"] == "deploy")
    assert {"usage", "summary", "arguments", "options", "examples", "needs_secret"} <= set(deploy) and deploy["needs_secret"] is True
    assert {flag for o in deploy["options"] for flag in o["flags"]} >= {"--no-cache", "--no-key", "--json"}
    assert {"flags", "help", "takes_value", "repeatable"} <= set(deploy["options"][0])
    assert next(c for c in data["commands"] if c["name"] == "run")["needs_secret"] is False
    limits = {limit["name"]: limit["value"] for limit in data["limits"]}
    assert (limits["archive"], limits["archive_unzipped"], limits["archive_files"]) == (10, 50, 5000)
    assert (limits["timeout"], limits["timeout_with_tools"], limits["memory"], limits["state"]) == ([1, 30], 6, 128, 4096)
    assert (limits["actions"], limits["text"], limits["links"], limits["button"], limits["choices"], limits["tools"]) == (5, 3500, 2, 20, 3, 8)
    assert [c["name"] for c in data["classes"]] == ["Bot", "Message", "Context", "Reply", "Choice", "Link", "ToolResult", "Turn", "Tool", "Parameter"]
    members = {c["name"]: [m["name"] for m in c["members"]] for c in data["classes"]}
    assert {"on_message", "on_choice", "tool", "manifest", "handle", "test_message", "test_tool", "sdk"} <= set(members["Bot"])
    assert {"secret", "state", "now", "timezone", "log", "remaining", "technas"} <= set(members["Context"])
    assert {"text", "link", "choices", "handoff"} <= set(members["Reply"])
    assert [e["name"] for e in data["exceptions"]] == ["BotError", "ReplyError", "ToolError", "StateError", "MissingSecret"]
    assert (data["server"]["python"], data["server"]["node"], data["server"]["memory_mb"]) == ("3.13", "22", 128)
    assert "same quotas, same credits" in data["server"]["sdk"]
    assert data["mcp"]["config"] == {"mcpServers": {"technas": {"command": "technas", "args": ["mcp"], "env": {"TECHNAS_SECRET": "tps_test_…"}}}}
    assert all({"code", "meaning", "fix"} <= set(error) for error in data["errors"])
    assert data["exit_codes"] == {"0": data["exit_codes"]["0"], "1": data["exit_codes"]["1"], "2": data["exit_codes"]["2"]}


def test_the_help_says_where_the_guide_is():
    done = subprocess.run([sys.executable, "-m", "technas", "--help"], capture_output=True, text=True)
    assert done.returncode == 0 and "technas guide" in done.stdout.splitlines()[1] + done.stdout.splitlines()[0] + done.stdout[:400]
    for command in ("init", "run", "check", "deploy", "invoke", "mcp"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "example" in helped.lower(), command


# ── A flow names a bot by its object ─────────────────────────────────────────────────────────

def test_the_flow_actions_take_the_bot_itself_or_its_name():
    bot, stock = Bot(NAME), Bot("stock")
    assert reply_with_function(bot) == reply_with_function(NAME) == {"type": "ia", "fonction": NAME}
    assert ai_with_functions(bot, "stock") == ai_with_functions(bot, stock) == {"type": "ia", "fonctions": [NAME, "stock"]}
    for wrong in (None, 42, "Pas Un Nom", object()):
        with pytest.raises(ValueError) as caught:
            reply_with_function(wrong)
        assert "reply_with_function(bot)" in str(caught.value)
    with pytest.raises(ValueError):
        ai_with_functions()


# ── technas mcp ──────────────────────────────────────────────────────────────────────────────

def _mcp(messages: List[Any], functions: Any = None) -> List[Dict[str, Any]]:
    stdin = io.StringIO("".join((m if isinstance(m, str) else json.dumps(m)) + "\n" for m in messages))
    stdout = io.StringIO()
    assert mcp.serve(stdin, stdout, functions=functions) == 0
    return [json.loads(line) for line in stdout.getvalue().splitlines()]


def _call(name: str, arguments: Dict[str, Any], functions: Any = None) -> Tuple[str, bool]:
    answer = _mcp([{"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": name, "arguments": arguments}}], functions)[0]
    assert answer["id"] == 7 and answer["jsonrpc"] == "2.0"
    return answer["result"]["content"][0]["text"], answer["result"]["isError"]


def test_mcp_initialize_ping_and_notifications():
    answers = _mcp([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
        "not json",
        {"id": 4},
    ])
    assert [a.get("id") for a in answers] == [1, 2, 3, None, 4]            # the notification gets no answer
    first = answers[0]["result"]
    assert first["protocolVersion"] == "2025-03-26" and first["capabilities"] == {"tools": {"listChanged": False}}
    assert first["serverInfo"]["name"] == "technas" and first["serverInfo"]["version"] == technas.__version__
    assert "technas_guide" in first["instructions"] and "secret" in first["instructions"]
    assert answers[1]["result"] == {} and answers[2]["error"]["code"] == -32601
    assert answers[3]["error"]["code"] == -32700 and answers[4]["error"]["code"] == -32600
    unknown = _mcp([{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}}])[0]
    assert unknown["result"]["protocolVersion"] == mcp.PROTOCOLS[0]


def test_mcp_lists_twelve_tools_and_none_sets_a_secret():
    tools = _mcp([{"jsonrpc": "2.0", "id": 1, "method": "tools/list"}])[0]["result"]["tools"]
    assert [t["name"] for t in tools] == ["technas_guide", "technas_init", "technas_check", "technas_run", "technas_deploy",
                                          "technas_list", "technas_versions", "technas_rollback", "technas_logs", "technas_invoke",
                                          "technas_remove", "technas_secrets_list"]
    for tool in tools:
        schema = tool["inputSchema"]
        assert schema["type"] == "object" and schema["additionalProperties"] is False and len(tool["description"]) > 30
        assert not [p for p in schema["properties"] if "secret" in p.lower() or p in ("value", "values")], tool["name"]
    assert not [t for t in tools if "set" in t["name"].split("_")]


def test_mcp_guide_check_and_run(tmp_path):
    text, failed = _call("technas_guide", {})
    assert not failed and text.startswith("TECHNAS HOSTED BOTS, THE GUIDE")
    text, failed = _call("technas_guide", {"format": "json"})
    assert not failed and json.loads(text)["version"] == technas.__version__
    root = tmp_path / NAME
    text, failed = _call("technas_init", {"directory": str(root), "name": NAME})
    assert not failed and json.loads(text)["created"] == ["technas.json", "bot.py", ".gitignore"]
    text, failed = _call("technas_check", {"directory": str(root)})
    assert not failed and json.loads(text)["manifest"]["nom"] == NAME
    text, failed = _call("technas_run", {"directory": str(root), "message": "42"})
    assert not failed and json.loads(text)["response"]["actions"][0]["texte"] == "Commande 42 : en préparation."
    text, failed = _call("technas_run", {"directory": str(root), "tool": "etat_commande", "arguments": {"numero": 42}})
    assert not failed and json.loads(text)["response"] == {"contenu": {"numero": "42", "etat": "en préparation"}}
    (root / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('Mauvais')\nhandle = bot.handle\n", encoding="utf-8")
    text, failed = _call("technas_check", {"directory": str(root)})
    assert failed and json.loads(text)["error"]["code"] == "invalid_function"


def test_mcp_calls_technas_with_the_client_of_the_server(tmp_path):
    seen: List[httpx.Request] = []
    functions = _functions(seen, lambda _r: httpx.Response(200, json={"functions": [FUNCTION]}))
    text, failed = _call("technas_list", {}, functions)
    assert not failed and json.loads(text)[0]["name"] == NAME and seen[0].url.path == "/v1/functions"
    text, failed = _call("technas_invoke", {"name": NAME, "message": "42"}, functions)
    assert not failed and json.loads(text)["outcome"] == "ok" and json.loads(seen[-1].content)["event"]["text"] == "42"
    text, failed = _call("technas_secrets_list", {"name": NAME}, _functions([], lambda _r: httpx.Response(200, json={**FUNCTION, "secrets": ["CLE_API"]})))
    assert not failed and "CLE_API" in text


def test_mcp_refuses_to_set_a_secret_and_gives_the_command_for_the_person():
    seen: List[httpx.Request] = []
    for name in ("technas_secrets_set", "technas_secret_set", "technas_secrets_put", "technas_secrets_unset"):
        text, failed = _call(name, {"name": NAME, "key": "CLE_API", "value": "sk_live_tres_secret"}, _functions(seen))
        assert failed and f"technas secrets set {NAME} CLE_API" in text and "never pass through an agent" in text
        assert "sk_live_tres_secret" not in text
    assert seen == []
    text, failed = _call("technas_run", {"directory": ".", "message": "x", "secrets": {"CLE_API": "sk_live_tres_secret"}})
    assert failed and "does not take `secrets`" in text and "A secret never goes through a tool" in text and "sk_live" not in text
    text, failed = _call("technas_deploy", {"directory": ".", "secret": "x"})
    assert failed and "does not take `secret`" in text


def test_mcp_wrong_calls_are_said_plainly():
    unknown = _mcp([{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "technas_fly", "arguments": {}}}])[0]
    assert unknown["error"]["code"] == -32602 and "technas_guide" in unknown["error"]["message"]
    text, failed = _call("technas_check", {})
    assert failed and "`directory` is required" in text
    text, failed = _call("technas_versions", {"name": "--json"})
    assert failed and "cannot start with a dash" in text
    text, failed = _call("technas_rollback", {"name": NAME, "version": "2"})
    assert failed and "whole number" in text


def test_mcp_runs_as_a_process_on_standard_input_and_output():
    lines = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}) + "\n" + \
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "technas_guide", "arguments": {}}}) + "\n"
    done = subprocess.run([sys.executable, "-m", "technas", "mcp"], input=lines, capture_output=True, text=True, timeout=60)
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    assert done.returncode == 0 and [a["id"] for a in answers] == [1, 2] and answers[1]["result"]["isError"] is False


def test_the_guide_and_the_module_agree_on_the_limits():
    limits = {limit["name"]: limit["value"] for limit in _guide.limits()}
    assert limits["text"] == bot_module.MAX_TEXT and limits["fallback"] == bot_module.MAX_FALLBACK
