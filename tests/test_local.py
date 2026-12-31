"""What happens on the developer's machine: the manifest read from the Bot, the archive (module, packages,
whole SDK), ``check``, ``run``, and the key ``deploy`` stores. No test here calls a real network."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, List

import httpx
import pytest

import technas
from technas import functions as module
from technas.functions import (Functions, FunctionsError, check, install_packages, message_event, pack, read_manifest,
                               run_local, tool_event)

SECRET = "tps_test_pk_demo12345678.whsec_demo"
FUNCTION = {"name": "suivi_commande", "runtime": "python", "version": 1, "events": ["whatsapp.message"], "tools": [],
            "timeout_s": 3, "memory_mb": 128, "fallback": "Un instant.", "updated_at": 1797000000, "versions": [], "secrets": []}
MINIMAL = {"runtime": "python", "entree": "bot.py"}
BOT = '''from technas.bot import Bot, Context, Message, Reply

bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant."{options})


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    ctx.log("message from", message.name)
    if message.text == "boom":
        raise RuntimeError("cassé exprès")
    if message.text == "secret":
        return Reply.text("clé " + ctx.secret("CLE_API"))
    if message.text == "sdk":
        return Reply.text(type(ctx.technas).__name__ + " " + str(ctx.technas.functions.test_mode))
    if message.text.isdigit():
        ctx.state["order"] = message.text
        return Reply.text(f"Commande {{message.text}}.").choices("On livre ?", oui="Oui", non="Non")
    return Reply.text(f"Bonjour {{message.name}} ! {{ctx.state.get('order', 'rien')}} {{ctx.now().tzinfo}} {{message.language}}")


@bot.on_choice("oui")
def delivery(message: Message, ctx: Context) -> Reply:
    order = ctx.state.pop("order", "?")
    return Reply.text(f"Livraison de {{order}}.")


@bot.tool
def etat_commande(numero: str, urgent: bool = False) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {{"numero": numero, "urgent": urgent}}


handle = bot.handle
'''
# What the server does with an archive: unzip, put the folder first on the path, load the entry, call handle.
LAUNCHER = '''
import importlib.util, json, sys, time
sys.path.insert(0, sys.argv[1])
spec = importlib.util.spec_from_file_location("bot", sys.argv[1] + "/bot.py")
code = importlib.util.module_from_spec(spec); sys.modules["bot"] = code; spec.loader.exec_module(code)
class Contexte:
    function, version, secrets = "suivi_commande", 1, json.loads(sys.argv[3])
    deadline = time.time() + 3
    @staticmethod
    def log(*parts): pass
print(json.dumps(code.handle(json.loads(sys.argv[2]), Contexte)))
'''


def _folder(tmp_path: Path, options: str = "", manifest: Any = MINIMAL, **files: str) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "bot.py").write_text(BOT.format(options=options), encoding="utf-8")
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def _names(archive: bytes) -> List[str]:
    return zipfile.ZipFile(io.BytesIO(archive)).namelist()


def _read(archive: bytes, name: str) -> bytes:
    return zipfile.ZipFile(io.BytesIO(archive)).read(name)


def _launch(archive: bytes, where: Path, event: Dict[str, Any], secrets: Dict[str, str] = {}) -> Any:
    """Run the archive as the server does, in a clean python with NOTHING installed (-I -S)."""
    shutil.rmtree(where, ignore_errors=True)
    zipfile.ZipFile(io.BytesIO(archive)).extractall(where)
    done = subprocess.run([sys.executable, "-I", "-S", "-c", LAUNCHER, str(where), json.dumps(event), json.dumps(secrets)],
                          capture_output=True, text=True, cwd=str(where.parent), timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def _functions(seen: List[httpx.Request], answer: Callable[[httpx.Request], httpx.Response] = None) -> Functions:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/secrets"):
            return httpx.Response(200, json={"secrets": sorted(json.loads(request.content)["values"])})
        return (answer or (lambda _r: httpx.Response(200, json=FUNCTION)))(request)
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


# ── The manifest comes from the code ─────────────────────────────────────────────────────────

def test_the_manifest_is_read_from_the_bot_and_technas_json_only_says_where_the_code_is(tmp_path):
    root = _folder(tmp_path, ', timeout=4, network=["api.example.com"]')
    manifest = read_manifest(root)
    assert list(manifest) == ["nom", "runtime", "entree", "evenements", "outils", "delai_s", "reseau", "repli", "fuseau", "langue"]
    assert (manifest["nom"], manifest["entree"], manifest["delai_s"], manifest["reseau"]) == ("suivi_commande", "bot.py", 4, ["api.example.com"])
    assert manifest["outils"][0]["parametres"]["required"] == ["numero"]
    assert not list(root.rglob("__pycache__"))                       # loading the bot leaves nothing in the folder


def test_what_the_code_says_wins_over_what_technas_json_says(tmp_path):
    root = _folder(tmp_path, manifest={**MINIMAL, "nom": "ancien_nom", "delai_s": 6, "memoire_mo": 128})
    manifest = read_manifest(root)
    assert (manifest["nom"], manifest["delai_s"], manifest["memoire_mo"]) == ("suivi_commande", 3, 128)


def test_a_bot_that_does_not_load_says_the_line_and_what_to_do(tmp_path):
    root = _folder(tmp_path)
    (root / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('X')\nhandle = bot.handle\n", encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert caught.value.code == "invalid_function" and "bot.py" in caught.value.defects[0] and "lowercase" in caught.value.defects[0]
    (root / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('ok_bot', timeout=30)\n\n@bot.tool\ndef outil(x: str) -> str:\n"
                                 "    'Un outil que l IA appelle.'\n    return x\n\nhandle = bot.handle\n", encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:                    # 30 seconds, but 6 with tools
        check(root)
    assert "6 seconds at most" in caught.value.defects[0]
    (root / "bot.py").write_text("import technas.bot\nx = 1\n", encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert "neither a Bot nor handle(event, ctx)" in caught.value.defects[0] and "technas init" in caught.value.defects[0]


def test_a_written_manifest_with_tools_has_6_seconds_at_most(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    (root / "bot.py").write_text("def handle(event, ctx):\n    return {'contenu': 'ok'}\n", encoding="utf-8")
    tools = [{"nom": "outil", "description": "Un outil que l'IA appelle.", "parametres": {"type": "object", "properties": {}}}]
    written = {"nom": "vieux_bot", "runtime": "python", "entree": "bot.py", "delai_s": 30}
    (root / "technas.json").write_text(json.dumps(written), encoding="utf-8")
    assert read_manifest(root)["delai_s"] == 30
    (root / "technas.json").write_text(json.dumps({**written, "evenements": ["connector.tool"], "outils": tools}), encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert "6 at most for a bot with tools" in caught.value.defects[0]
    (root / "technas.json").write_text(json.dumps({**written, "delai_s": 31}), encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert "from 1 to 30" in caught.value.defects[0]


# ── Compatibility: a 0.5.0 bot still deploys, untouched ──────────────────────────────────────

def test_a_bare_handle_with_a_full_manifest_deploys_as_before_and_is_never_executed(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    written = {"nom": "vieux_bot", "runtime": "python", "entree": "bot.py", "evenements": ["whatsapp.message"],
               "delai_s": 3, "memoire_mo": 128, "reseau": [], "repli": "Un instant."}
    (root / "technas.json").write_text(json.dumps(written), encoding="utf-8")
    # It would fail if it were loaded: the manifest is taken as written.
    (root / "bot.py").write_text("raise SystemExit('never loaded here')\n\ndef handle(event, ctx):\n    return {}\n", encoding="utf-8")
    seen: List[httpx.Request] = []
    _functions(seen).deploy(root)
    body = json.loads(seen[0].content)
    assert body["manifest"] == written and len(seen) == 1
    assert sorted(_names(pack(root))) == ["bot.py", "technas.json"]   # no module added to a bot that does not import it


def test_a_bare_handle_runs_locally_too(tmp_path):
    root = tmp_path / "old"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps({"nom": "vieux_bot", "runtime": "python", "entree": "bot.py"}), encoding="utf-8")
    (root / "bot.py").write_text("def handle(event, ctx):\n    ctx.log('vu')\n    return {'actions': [{'type': 'texte', 'texte': event['text']}]}\n",
                                 encoding="utf-8")
    run = run_local(root, message_event("salut"))
    assert run.ok and run.response == {"actions": [{"type": "texte", "texte": "salut"}]} and "vu" in run.logs


# ── The archive: the module travels with the code ────────────────────────────────────────────

def test_pack_embeds_the_one_module_and_the_archive_really_runs_without_the_sdk(tmp_path):
    root = _folder(tmp_path)
    archive = pack(root)
    assert sorted(_names(archive)) == ["bot.py", "technas.json", "technas/__init__.py", "technas/bot.py", "technas/db.py", "technas/files.py", "technas/limits.py", "technas/referral.py"]
    assert _read(archive, "technas/bot.py") == Path(technas.__file__).with_name("bot.py").read_bytes()
    assert _read(archive, "technas/__init__.py") == b""
    assert pack(root) == archive                                      # the same folder, the same bytes
    answer = _launch(archive, tmp_path / "served", {"type": "whatsapp.message", "text": "42", "from": "228", "name": "Awa", "state": {}})
    assert answer["actions"][0] == {"type": "texte", "texte": "Commande 42."} and answer["etat"] == {"order": "42"}
    tool = _launch(archive, tmp_path / "served", {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "7"}})
    assert tool == {"contenu": {"numero": "7", "urgent": False}}


def test_the_folder_cannot_have_its_own_technas(tmp_path):
    root = _folder(tmp_path, **{"technas/__init__.py": ""})
    with pytest.raises(FunctionsError) as caught:
        pack(root)
    assert "rename yours" in caught.value.defects[0]


def test_what_stays_on_the_machine_stays_out_of_the_archive(tmp_path):
    root = _folder(tmp_path, **{".technas/state.json": "{}", ".technas/deps/x/y.py": "", ".pytest_cache/v": "", ".env": "A=1",
                                "test_bot.py": "import bot\n"})
    assert sorted(_names(pack(root))) == ["bot.py", "technas.json", "technas/__init__.py", "technas/bot.py", "technas/db.py", "technas/files.py", "technas/limits.py", "technas/referral.py", "test_bot.py"]


# ── requirements.txt: the packages go in the archive ─────────────────────────────────────────

def test_the_packages_of_requirements_txt_are_installed_into_the_archive(tmp_path):
    root = _folder(tmp_path, **{"requirements.txt": "# what the bot needs\npetitpaquet==1.0\n"})
    before = sorted(p.name for p in root.iterdir())
    archive = pack(root)
    names = _names(archive)
    assert "petitpaquet/__init__.py" in names and "petitpaquet-1.0.dist-info/METADATA" in names     # at the root of the archive
    assert not [n for n in names if n.startswith("bin/") or "__pycache__" in n or n.endswith("/RECORD") or ".technas" in n]
    assert sorted(p.name for p in root.iterdir()) == before + [".technas"] or sorted(p.name for p in root.iterdir()) == sorted(before + [".technas"])
    assert not (root / "petitpaquet").exists()                        # the developer's folder is never touched
    assert pack(root) == archive


def test_the_install_is_kept_until_the_list_changes(tmp_path, monkeypatch):
    root = _folder(tmp_path, **{"requirements.txt": "petitpaquet==1.0\n"})
    first = install_packages(root)
    assert first is not None and first.parent == root / ".technas" / "deps" and (first / "petitpaquet").is_dir()
    runs: List[List[str]] = []
    real = subprocess.run
    monkeypatch.setattr(module.subprocess, "run", lambda command, **options: runs.append(command) or real(command, **options))
    assert install_packages(root) == first and runs == []             # reused: pip is not called
    assert install_packages(root, cache=False) == first and len(runs) == 1
    command = runs[0]
    assert command[1:4] == ["-m", "pip", "install"] and ["-r", "requirements.txt"] == command[4:6]
    for word in ("--target", "--platform", "manylinux2014_x86_64", "--python-version", "3.13", "--implementation", "cp",
                 "--only-binary=:all:", "--upgrade", "--retries", "--timeout"):
        assert word in command
    assert command[command.index("--retries") + 1] == "1" and command[command.index("--timeout") + 1] == "10"
    assert module.PIP_TIMEOUT == 120
    (root / "requirements.txt").write_text("petitpaquet==1.0\ngrospaquet\n", encoding="utf-8")
    second = install_packages(root)
    assert second != first and (second / "grospaquet").is_dir() and len(runs) == 2


def test_a_file_with_only_comments_installs_nothing(tmp_path, monkeypatch):
    root = _folder(tmp_path, **{"requirements.txt": "# nothing yet\n\n"})
    real = subprocess.run
    monkeypatch.setattr(module.subprocess, "run", lambda command, **k: pytest.fail("pip must not run") if "pip" in command else real(command, **k))
    assert install_packages(root) is None and not (root / ".technas").exists()
    assert "requirements.txt" in _names(pack(root))


def test_a_package_without_a_wheel_for_the_server_is_named(tmp_path):
    root = _folder(tmp_path, **{"requirements.txt": "petitpaquet\nnatif\n"})
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError) as caught:
        _functions(seen).deploy(root)
    defect = caught.value.defects[0]
    assert caught.value.code == "invalid_function" and "`natif`" in defect and "Linux x86_64, Python 3.13" in defect
    assert "Pin a version" in defect and seen == []
    assert not [p for p in (root / ".technas" / "deps").iterdir()]    # nothing half-installed is kept


def test_over_the_limit_the_message_gives_the_size_and_the_heaviest_packages(tmp_path, monkeypatch):
    root = _folder(tmp_path, **{"requirements.txt": "petitpaquet\ngrospaquet\n"})
    monkeypatch.setattr(module, "MAX_UNPACKED_BYTES", 200_000)
    with pytest.raises(FunctionsError) as caught:
        pack(root)
    defect = caught.value.defects[0]
    assert "once unzipped" in defect and "MB at most" in defect
    assert "The heaviest packages: grospaquet 0.29 MB, petitpaquet 0.01 MB" in defect
    monkeypatch.setattr(module, "MAX_UNPACKED_BYTES", 50 * 1024 * 1024)
    monkeypatch.setattr(module, "MAX_ARCHIVE_BYTES", 200_000)
    with pytest.raises(FunctionsError) as caught:
        pack(root)
    assert "at most: remove what the code does not need. The heaviest packages: grospaquet" in caught.value.defects[0]


def test_the_embedded_module_is_written_last_so_no_package_takes_its_name(tmp_path):
    root = _folder(tmp_path, **{"requirements.txt": "technas==9.9\n"})
    archive = pack(root)
    assert b"IMPOSTOR" not in _read(archive, "technas/bot.py") and _read(archive, "technas/__init__.py") == b""
    assert _launch(archive, tmp_path / "served", {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "7"}})


def test_your_own_file_wins_over_a_package_file_of_the_same_path(tmp_path):
    root = _folder(tmp_path, **{"requirements.txt": "petitpaquet\n", "petitpaquet/__init__.py": "VALEUR = 'la mienne'\n"})
    assert _read(pack(root), "petitpaquet/__init__.py") == b"VALEUR = 'la mienne'\n"


def test_pip_missing_or_too_slow_says_what_to_do(tmp_path, monkeypatch):
    root = _folder(tmp_path, **{"requirements.txt": "petitpaquet\n"})
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "/usr/bin/python: No module named pip"))
    with pytest.raises(FunctionsError) as caught:
        install_packages(root)
    assert "ensurepip" in caught.value.defects[0]

    def slow(*a, **k):
        raise subprocess.TimeoutExpired("pip", 300)
    monkeypatch.setattr(module.subprocess, "run", slow)
    with pytest.raises(FunctionsError) as caught:
        install_packages(root)
    assert "did not finish within 120 seconds" in caught.value.defects[0]
    assert f"PIP_CONFIG_FILE={os.devnull} technas deploy" in caught.value.defects[0]
    monkeypatch.setattr(module.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "ERROR: Could not connect to index"))
    with pytest.raises(FunctionsError) as caught:
        install_packages(root)
    assert "Could not connect to index" in caught.value.defects[0] and "PIP_CONFIG_FILE=" in caught.value.defects[0]


# ── check ────────────────────────────────────────────────────────────────────────────────────

def test_check_verifies_everything_and_sends_nothing(tmp_path):
    root = _folder(tmp_path, **{"requirements.txt": "petitpaquet\n"})
    found = check(root)
    assert found.manifest["nom"] == "suivi_commande" and found.files == len(_names(found.archive)) and found.size == len(found.archive)
    assert found.warnings == [] and found.sdk is False
    assert found.archive == pack(root)


def test_check_warns_about_a_missing_fallback_and_an_import_the_server_will_not_have(tmp_path):
    root = _folder(tmp_path)
    source = (root / "bot.py").read_text(encoding="utf-8").replace(', fallback="Un conseiller vous répond dans un instant."', "")
    (root / "bot.py").write_text("from technas.llm import Model\n" + source, encoding="utf-8")
    warnings = check(root).warnings
    assert len(warnings) == 2 and "no fallback sentence" in warnings[0]
    assert "bot.py imports technas.llm" in warnings[1] and "sdk=True" in warnings[1]


# ── run: the bot on this machine ─────────────────────────────────────────────────────────────

def test_run_local_plays_a_message_as_the_server_would(tmp_path, monkeypatch):
    monkeypatch.delenv("TECHNAS_SECRET", raising=False)
    root = _folder(tmp_path)
    run = run_local(root, message_event("bonjour", name="Awa"))
    assert (run.ok, run.outcome, run.version) == (True, "ok", None) and isinstance(run.ms, int)
    assert run.response == {"actions": [{"type": "texte", "texte": "Bonjour Awa ! rien Africa/Lome fr"}]}
    assert run.logs.strip() == "message from Awa"
    run = run_local(root, message_event("42"))
    assert run.response["etat"] == {"order": "42"} and run.response["actions"][-1]["type"] == "choix"
    run = run_local(root, message_event("Oui", choice="oui", state={"order": "42"}))
    assert run.response == {"actions": [{"type": "texte", "texte": "Livraison de 42."}], "etat": None}
    run = run_local(root, tool_event("etat_commande", {"numero": "42", "urgent": "true"}))
    assert run.response == {"contenu": {"numero": "42", "urgent": True}}
    assert not list(root.rglob("__pycache__"))


def test_a_crash_does_not_raise_and_the_logs_say_where(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, message_event("boom"))
    assert (run.ok, run.outcome, run.response) == (False, "crash", None)
    assert "RuntimeError: cassé exprès" in run.logs and "bot.py" in run.logs and "message from Test" in run.logs
    run = run_local(root, message_event("secret"))
    assert run.outcome == "crash" and "technas secrets set suivi_commande CLE_API" in run.logs
    run = run_local(root, message_event("secret"), secrets={"CLE_API": "valeur"})
    assert run.response["actions"][0]["texte"] == "clé valeur"


def test_a_run_longer_than_the_timeout_is_a_timeout(tmp_path):
    root = _folder(tmp_path, ", timeout=1")
    source = (root / "bot.py").read_text(encoding="utf-8").replace('ctx.log("message from", message.name)', "import time; time.sleep(1.2)")
    (root / "bot.py").write_text(source, encoding="utf-8")
    run = run_local(root, message_event("bonjour"))
    assert (run.ok, run.outcome) == (False, "timeout") and "more than the 1 s of the bot" in run.logs


def test_a_wrong_event_is_refused_with_the_helper_to_use(tmp_path):
    root = _folder(tmp_path)
    with pytest.raises(FunctionsError) as caught:
        run_local(root, {"type": "autre"})
    assert caught.value.code == "invalid_request" and "message_event" in str(caught.value)


@pytest.mark.skipif(shutil.which("node") is not None, reason="node is installed here")
def test_without_node_a_node_bot_says_what_is_missing(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps({"runtime": "node", "entree": "bot.mjs"}), encoding="utf-8")
    (root / "bot.mjs").write_text("export const handle = () => ({})\n", encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert "node" in str(caught.value.defects)


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_node_bot_is_loaded_by_node_through_handle_bot(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps({"runtime": "node", "entree": "bot.mjs"}), encoding="utf-8")
    (root / "bot.mjs").write_text('''
const bot = {
  sdk: false,
  manifest: () => ({ nom: "noeud_bot", runtime: "node", evenements: ["whatsapp.message"], outils: [], delai_s: 3, reseau: [] }),
  handle: async (event, ctx) => { ctx.log("vu"); return { actions: [{ type: "texte", texte: "Bonjour " + event.name }] }; },
};
export const handle = (event, ctx) => bot.handle(event, ctx);
handle.bot = bot;
''', encoding="utf-8")
    assert read_manifest(root) == {"nom": "noeud_bot", "runtime": "node", "entree": "bot.mjs", "evenements": ["whatsapp.message"],
                                   "outils": [], "delai_s": 3, "reseau": []}
    run = run_local(root, message_event("x", name="Awa"))
    assert run.ok and run.response == {"actions": [{"type": "texte", "texte": "Bonjour Awa"}]} and "vu" in run.logs
    assert sorted(_names(pack(root))) == ["bot.mjs", "technas.json"]


# ── sdk=True: the whole SDK in the bot ───────────────────────────────────────────────────────

def test_with_sdk_true_the_whole_package_and_what_it_needs_go_in_the_archive(tmp_path):
    root = _folder(tmp_path, ", sdk=True")
    found = check(root)
    names = _names(found.archive)
    assert found.sdk is True and "sdk" not in found.manifest
    here = Path(technas.__file__).parent
    for name in ("__init__.py", "bot.py", "llm.py", "pay.py", "whatsapp.py", "functions.py", "_version.py"):
        assert _read(found.archive, f"technas/{name}") == (here / name).read_bytes()
    for package in ("httpx", "httpcore", "h11", "anyio", "certifi", "idna", "technas_pay", "technas_accounts"):
        assert f"{package}/__init__.py" in names, package
    assert not [n for n in names if "__pycache__" in n or n.endswith(".pyc")]
    assert not [w for w in found.warnings if "imports technas" in w]
    # Served as the server does, with nothing installed: ctx.technas is the real client, connected with the secret.
    served = tmp_path / "served"
    answer = _launch(found.archive, served, {"type": "whatsapp.message", "text": "sdk", "from": "228", "name": "Awa"},
                     {"TECHNAS_SECRET": SECRET})
    assert answer == {"actions": [{"type": "texte", "texte": "Technas True"}]}
    # Without the secret, the run says which one and how it gets there.
    done = subprocess.run([sys.executable, "-I", "-S", "-c", LAUNCHER, str(served),
                           json.dumps({"type": "whatsapp.message", "text": "sdk"}), "{}"], capture_output=True, text=True)
    assert done.returncode != 0 and "MissingSecret" in done.stderr and "TECHNAS_SECRET" in done.stderr


def test_without_sdk_true_the_archive_stays_light(tmp_path):
    root = _folder(tmp_path)
    assert len(pack(root)) < 224_000 and not (root / ".technas").exists()        # the live stream of a call: who receives it; 0.94.0: a private answer in a group, a message replaced ; pip did not run (0.90.0: an image shown in a call, 0.87.0: what a server sends into a call, 0.81.0: ctx.history, the lock with an owner, 0.80.0: the channel of a call, 0.69.0: sales, 0.57.0: personas, preload, 0.54.0: the menu of a call, 0.43.0: ctx.db.graph, the hub takes 10 MB, this budget is ours; 0.38.0: the limits of calls, 0.19.0: the cards, 0.20.0: ctx.db, 0.22.0: the result cards, 0.23.0: the public pages, 0.28.0: technas/limits.py, 0.29.0: the scheduled tasks, 0.36.0: the countries, 0.35.0: the keypad)


def test_deploy_stores_the_key_as_a_secret_of_the_bot_and_never_shows_it(tmp_path):
    root = _folder(tmp_path, ", sdk=True")
    seen: List[httpx.Request] = []
    function = _functions(seen).deploy(root)
    assert [(r.method, r.url.path) for r in seen] == [("PUT", "/v1/functions/suivi_commande"),
                                                      ("PUT", "/v1/functions/suivi_commande/secrets")]
    assert json.loads(seen[1].content) == {"values": {"TECHNAS_SECRET": SECRET}}
    assert function.secrets == ["TECHNAS_SECRET"] and SECRET not in repr(function)
    assert "sdk" not in json.loads(seen[0].content)["manifest"]


def test_store_key_false_and_a_bot_without_sdk_store_nothing(tmp_path):
    seen: List[httpx.Request] = []
    _functions(seen).deploy(_folder(tmp_path, ", sdk=True"), store_key=False)
    assert len(seen) == 1
    other: List[httpx.Request] = []
    (tmp_path / "two").mkdir()
    _functions(other).deploy(_folder(tmp_path / "two"))
    assert len(other) == 1


def test_run_gives_ctx_technas_the_key_of_the_terminal(tmp_path, monkeypatch):
    root = _folder(tmp_path, ", sdk=True")
    monkeypatch.delenv("TECHNAS_SECRET", raising=False)
    monkeypatch.delenv("TECHNAS_PAY_SECRET", raising=False)
    run = run_local(root, message_event("sdk"))
    assert run.outcome == "crash" and "TECHNAS_SECRET" in run.logs and "export TECHNAS_SECRET" in run.logs
    monkeypatch.setenv("TECHNAS_SECRET", SECRET)
    run = run_local(root, message_event("sdk"))
    assert run.ok and run.response["actions"][0]["texte"] == "Technas True" and SECRET not in run.logs



def test_a_longer_timeout_off_the_line_is_accepted():
    """0.44.0: `delai_hors_appel_s`, the time of a turn where nobody waits on the line (reminders, callbacks)."""
    from technas.functions import _manifest_defects

    base = {"runtime": "python", "entree": "bot.py", "evenements": ["whatsapp.message", "call.speech"], "delai_s": 6}
    assert not any("delai_hors_appel_s" in d for d in _manifest_defects({**base, "delai_hors_appel_s": 15}))
    assert any("delai_hors_appel_s" in d for d in _manifest_defects({**base, "delai_hors_appel_s": 31}))
    assert any("delai_hors_appel_s" in d for d in _manifest_defects({**base, "delai_hors_appel_s": True}))


# ── ctx.db on this machine, and the light modules ────────────────────────────

NOTES = '''
from technas.bot import Bot
from technas.db import Where
from technas.menus import MenuTree, Option

bot = Bot("notes", fallback="Un instant.")

@bot.on_message
def keep(message, ctx):
    notes = ctx.db.collection("notes")
    if message.text == "oublie":
        return str(ctx.db.forget_person())
    if message.text == "tout":
        ctx.db.cache.set("vu", {"n": 1})
        ctx.db.graph.merge_edge(("Eleve", "awa"), "SUIT", ("Cours", "b1"), since=2026)
        ctx.db.sql.execute("create table if not exists t (a int)")
        ctx.db.sql.execute("insert into t values (:a)", a=1)
        return "ok"
    if message.text == "relis":
        return f"{ctx.db.cache.get('vu')} {ctx.db.graph.neighbors(('Eleve', 'awa'))} {ctx.db.sql.query('select a from t').scalar()}"
    kept = notes.insert({"text": message.text})
    if message.text == "boum":
        raise RuntimeError("tombé")
    return f"{notes.count(Where())} {kept.id[8:].lstrip('0')}"

handle = bot.handle
'''


def _said(run: Any) -> str:
    assert run.ok, run.logs
    return run.response["actions"][0]["texte"]


def test_ctx_db_works_in_a_local_run_and_is_kept_for_the_next_one(tmp_path):
    root = _folder(tmp_path, **{"bot.py": NOTES})
    assert _said(run_local(root, message_event("un"))) == "1 1"
    assert not run_local(root, message_event("boum")).ok            # what was kept before the crash stays, as on Technas
    assert _said(run_local(root, message_event("trois"))) == "3 3"  # and the ids keep growing
    assert _said(run_local(root, message_event("quatre", sender="33600000000"))) == "4 4"
    assert _said(run_local(root, message_event("oublie"))) == "3"   # only the documents of this person
    assert (root / ".technas" / ".gitignore").read_text() == "*\n" and not (root / ".technas" / "db.sqlite").exists()


def test_the_cache_the_graph_and_the_sql_are_kept_too_and_a_broken_file_starts_empty(tmp_path):
    root = _folder(tmp_path, **{"bot.py": NOTES})
    assert _said(run_local(root, message_event("tout"))) == "ok"
    assert _said(run_local(root, message_event("relis"))) == "{'n': 1} [Node('Cours', 'b1', {})] 1"
    (root / ".technas" / "db.json").write_text("{")
    assert _said(run_local(root, message_event("un"))) == "1 1"


def test_a_light_module_travels_so_check_does_not_warn_and_the_archive_runs(tmp_path):
    root = _folder(tmp_path, **{"bot.py": "from datetime import timedelta\nimport json\n" + NOTES + "\nfrom technas.limits import PerUser\nfrom technas.credits import Credits\n"})
    assert check(root).warnings == []
    names = _names(pack(root))
    assert {"technas/menus.py", "technas/limits.py", "technas/credits.py"} <= set(names)
    assert "technas/_local_db.py" not in names
