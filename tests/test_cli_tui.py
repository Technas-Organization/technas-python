"""What each command shows since 0.6.1: a conversation, live steps, a tree, a chat, questions."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

import httpx
import pytest

from technas import _tui
from technas.cli import main
from technas.functions import Functions

SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "suivi_commande"
FUNCTION = {"name": NAME, "runtime": "python", "version": 3, "events": ["whatsapp.message", "connector.tool"],
            "tools": ["etat_commande"], "timeout_s": 3, "memory_mb": 128, "updated_at": 1797000000, "versions": [],
            "secrets": ["CLE_API"]}


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def a_plain_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("NO_COLOR", "FORCE_COLOR", "CI", "TECHNAS_PLAIN", "TECHNAS_SECRET", "TECHNAS_PAY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")


def _run(argv: List[str], answer: Optional[Callable[[httpx.Request], httpx.Response]] = None, *, terminal: bool = False,
         typed: str = "", **options: Any) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (answer or (lambda _r: httpx.Response(200, json=FUNCTION)))(request)

    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    stdout, stderr = (Terminal(), Terminal()) if terminal else (Piped(), Piped())
    code = main(argv, functions=functions, stdin=(Terminal if terminal else Piped)(typed), stdout=stdout, stderr=stderr, **options)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _bot(tmp_path: Path, *options: str) -> Path:
    root = tmp_path / NAME
    assert _run(["init", str(root), *options])[0] == 0
    return root


# ── run and invoke: a conversation ───────────────────────────────────────────────────────────

def test_run_shows_the_person_the_messages_a_link_then_the_status_line(tmp_path):
    root = _bot(tmp_path)
    code, out, err, _ = _run(["run", str(root), "--message", "42", "--sender-name", "Awa"])
    lines = out.splitlines()
    assert (code, err) == (0, "") and lines[:4] == ["Awa › 42", "Bot › Commande 42 : en préparation.", "Bot › Suivre ma commande",
                                                    "      [Ouvrir] https://example.com/c/42"]
    assert lines[4].startswith("ok · local · ") and lines[4].endswith(" ms") and "{" not in out
    assert lines[5:] == []                                         # this bot logs nothing: no title either


def test_run_shows_the_choices_as_buttons_and_the_memory_in_one_line(tmp_path):
    root = _bot(tmp_path, "--more")
    kept = f"memory kept in {root / '.technas' / 'state.json'} for the next run (start over: --state '{{}}')"
    code, out, _, _ = _run(["run", str(root), "--message", "livraison"])
    lines = out.splitlines()
    assert code == 0 and lines[:3] == ["Test › livraison", "Bot › Quel est le numéro de la commande à livrer ?", "memory · step=waiting_number"]
    assert lines[3].startswith("ok · local · ") and lines[4:] == ["logs:", "  message from 22890000000 livraison", kept]
    code, out, _, _ = _run(["run", str(root), "--message", "42"])
    assert out.splitlines()[:4] == ["Test › 42", "Bot › On vous livre la commande 42 ?", "      [ Oui, livrez-moi ]  [ Non merci ]",
                                    "memory · step=waiting_confirmation, order=42"]
    code, out, _, _ = _run(["run", str(root), "--choice", "oui"])
    lines = out.splitlines()
    assert lines[:3] == ["Test › [ oui ]", "Bot › C'est noté : la commande 42 part en livraison.", "memory · forgotten"]
    assert lines[-1] == "memory of the conversation: forgotten" and "logs:" not in lines      # this handler logs nothing
    code, out, _, _ = _run(["run", str(root), "--message", "conseiller"])
    assert "      handed over to a person of your team" in out.splitlines()


def test_run_shows_the_result_of_a_tool_as_key_and_value(tmp_path):
    root = _bot(tmp_path)
    code, out, _, _ = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42"])
    assert code == 0 and out.splitlines()[:3] == ["AI › etat_commande(numero=42)", "  numero: 42", "  etat: en préparation"]


def test_run_raw_prints_the_answer_of_the_code_alone_whatever_json_says(tmp_path):
    root = _bot(tmp_path)
    code, out, err, _ = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42", "--raw"])
    assert (code, err) == (0, "") and json.loads(out) == {"contenu": {"numero": "42", "etat": "en préparation"}}
    assert out == json.dumps(json.loads(out), ensure_ascii=False, indent=2) + "\n"
    # What travels to Technas, and nothing else: already data, with or without --json.
    assert _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42", "--raw", "--json"])[1] == out
    code, out, _, _ = _run(["run", str(root), "--message", "42", "--json"])
    assert list(json.loads(out)) == ["ok", "outcome", "version", "ms", "response", "logs"]


def test_run_in_a_terminal_is_coloured_and_reads_the_same_without_colours(tmp_path):
    root = _bot(tmp_path)
    code, plain, _, _ = _run(["run", str(root), "--message", "42"])
    code, coloured, _, _ = _run(["run", str(root), "--message", "42"], terminal=True)
    assert "\x1b[1mTest\x1b[0m \x1b[2m›\x1b[0m 42" in coloured and "\x1b[32mok\x1b[0m" in coloured and "\x1b[1m[Ouvrir]\x1b[0m" in coloured

    def steady(text: str) -> List[str]:
        return [line for line in _tui.strip(text).splitlines() if not line.startswith("ok · local")]

    assert steady(coloured) == steady(plain)


def test_invoke_reads_as_a_conversation_and_a_failed_run_says_so(tmp_path):
    answer = {"ok": True, "outcome": "ok", "version": 3, "ms": 470, "logs": "",
              "response": {"actions": [{"type": "choix", "texte": "On vous livre ?", "options": [{"id": "oui", "titre": "Oui"}]}],
                           "etat": {"order": "42"}}}
    code, out, _, _ = _run(["invoke", NAME, "--message", "livraison"], lambda _r: httpx.Response(200, json=answer))
    assert code == 0 and out.splitlines() == ["Test › livraison", "Bot › On vous livre ?", "      [ Oui ]", "memory · order=42",
                                              "ok · v3 · 470 ms"]
    code, out, _, _ = _run(["invoke", NAME, "--message", "x", "--raw"], lambda _r: httpx.Response(200, json=answer))
    assert code == 0 and json.loads(out) == answer["response"]
    crash = {"ok": False, "outcome": "crash", "version": 3, "ms": 9, "response": None, "logs": "KeyError: 'numero'"}
    code, out, _, _ = _run(["invoke", NAME, "--message", "42"], lambda _r: httpx.Response(200, json=crash), terminal=True)
    assert code == 1 and "\x1b[31mcrash\x1b[0m" in out
    assert _tui.strip(out).splitlines() == ["Test › 42", "crash · v3 · 9 ms", "logs:", "  KeyError: 'numero'"]
    code, out, err, _ = _run(["invoke", NAME, "--message", "42", "--raw"], lambda _r: httpx.Response(200, json=crash))
    assert (code, out, err) == (1, "null\n", "")


# ── check and deploy: live steps, a table, a closing sentence ────────────────────────────────

def test_check_shows_each_step_then_the_table_and_what_to_run_next(tmp_path):
    root = _bot(tmp_path)
    code, out, err, seen = _run(["check", str(root)])
    lines = out.splitlines()
    assert (code, err, seen) == (0, "", [])
    assert lines[0].startswith(f"✓ Read the bot · {NAME} · python (bot.py) · ") and lines[0].endswith(" ms")
    assert lines[1] == "✓ Install the packages · none to install"
    assert lines[2].startswith("✓ Pack · █░░░░░░░ ") and " KB of 10.0 MB · 9 files · " in lines[2] and lines[2].endswith(" ms")
    assert lines[3:5] == ["", f"✓ {NAME} is ready to deploy. Nothing was sent."]
    assert [line.split()[0] for line in lines[5:15]] == ["runtime", "events", "tools", "timeout", "network", "clock", "fallback", "team", "sdk", "archive"]
    assert "  runtime   python (bot.py)" in lines and lines[-1] == f"Next: technas deploy {root}"
    code, coloured, _, _ = _run(["check", str(root)], terminal=True)
    assert f"\x1b[32m✓\x1b[0m \x1b[1m{NAME}\x1b[0m is ready to deploy." in coloured and "⠋ Read the bot" in coloured


def test_check_names_the_packages_it_installs(tmp_path):
    root = _bot(tmp_path)
    (root / "requirements.txt").write_text("petitpaquet==1.0\n", encoding="utf-8")
    code, out, _, _ = _run(["check", str(root)])
    assert code == 0 and [l for l in out.splitlines() if l.startswith("✓ Install the packages · petitpaquet · ")]
    code, out, _, _ = _run(["check", str(root)])
    assert [l for l in out.splitlines() if l.startswith("✓ Install the packages · petitpaquet (kept from the last time) · ")]
    # In a terminal the name passes by while pip works, then the same line stays.
    code, out, _, _ = _run(["check", str(root), "--no-cache"], terminal=True)
    assert code == 0 and "⠋" in out and "\r\x1b[2K" in out
    assert [l for l in _tui.strip(out).replace("\r", "\n").splitlines() if l.startswith("✓ Install the packages · petitpaquet · ")]


def test_pip_says_the_names_as_they_come(tmp_path):
    from technas.functions import _Watch, install_packages

    class Listening(_Watch):
        names: List[str] = []

        def note(self, text: str) -> None:
            self.names.append(text)

    root = _bot(tmp_path)
    (root / "requirements.txt").write_text("petitpaquet==1.0\ngrospaquet\n", encoding="utf-8")
    target = install_packages(root, _watch=Listening())
    assert target is not None and sorted(set(Listening.names)) == ["grospaquet", "petitpaquet"]
    assert not list((root / ".technas" / "deps").glob("*.log"))


def test_a_step_that_fails_stays_in_red_in_a_terminal_and_writes_nothing_elsewhere(tmp_path):
    root = _bot(tmp_path)
    (root / "requirements.txt").write_text("nexistepas==1.0\n", encoding="utf-8")
    code, out, err, _ = _run(["check", str(root)], terminal=True)
    plain = _tui.strip(err).splitlines()
    assert code == 1 and plain[0].startswith("error: invalid_function:") and plain[-1].startswith("fix: ")
    drawn = _tui.strip(out).replace("\r", "\n").splitlines()
    assert [l for l in drawn if l.startswith("✓ Read the bot · ")] and [l for l in drawn if l.startswith("✗ Install the packages · ")]
    assert "\x1b[31m✗\x1b[0m Install the packages" in out and "ready to deploy" not in out
    # Out of a terminal a command that fails writes its error and nothing else, as in 0.6.0.
    code, out, err, _ = _run(["check", str(root)])
    assert (code, out) == (1, "") and err.startswith("error: invalid_function:") and "✗" not in err
    code, out, err, _ = _run(["deploy", str(root)])
    assert (code, out) == (1, "") and err.startswith("error: invalid_function:")


def test_check_and_deploy_with_json_draw_no_step(tmp_path):
    root = _bot(tmp_path)
    for argv in (["check", str(root), "--json"], ["deploy", str(root), "--json"]):
        code, out, err, _ = _run(argv, terminal=True)
        assert (code, err) == (0, "") and out.startswith("{") and "✓" not in out and "\x1b" not in out and json.loads(out)


def test_deploy_shows_its_steps_a_table_and_ends_with_a_sentence_that_changes(tmp_path, monkeypatch):
    root = _bot(tmp_path)
    monkeypatch.setattr(_tui, "closing", lambda style, sentences, pick=None: sentences[2] if style.humour else None)
    code, out, err, seen = _run(["deploy", str(root)])
    lines = out.splitlines()
    assert (code, err, len(seen)) == (0, "", 1)
    assert [line.split(" · ")[0] for line in lines[:5]] == ["✓ Read the bot", "✓ Install the packages", "✓ Pack", "✓ Send", "✓ Put in service"]
    assert " KB · " in lines[3] and lines[3].endswith(" ms") and lines[4] == "✓ Put in service · v3"
    assert lines[5:7] == ["", f"✓ Deployed {NAME} · v3 · python"]
    assert lines[7:10] == ["  events    whatsapp.message, connector.tool", "  tools     etat_commande", "  timeout   3 s"]
    assert lines[10] == "  team      none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads"
    assert lines[11:] == [f'Try it: technas invoke {NAME} --message "42"', "Shipped. The bot says thanks, in under three seconds."]
    monkeypatch.setenv("TECHNAS_PLAIN", "1")
    code, out, _, _ = _run(["deploy", str(root)])
    assert out.splitlines()[-1] == f'Try it: technas invoke {NAME} --message "42"'


def test_the_closing_sentence_varies_and_never_comes_with_json(tmp_path):
    from technas.cli import _CLOSING

    style = _tui.Style(humour=True)
    assert len(set(_CLOSING)) >= 5 and {_tui.closing(style, _CLOSING, pick=lambda s: s[i]) for i in range(len(_CLOSING))} == set(_CLOSING)
    assert _tui.closing(style, _CLOSING) in _CLOSING
    root = _bot(tmp_path)
    code, out, _, _ = _run(["deploy", str(root), "--json"])
    assert code == 0 and not [sentence for sentence in _CLOSING if sentence in out]


def test_deploy_draws_the_step_of_the_key_and_never_its_value(tmp_path):
    root = _bot(tmp_path, "--more")
    code, out, _, seen = _run(["deploy", str(root)])
    assert code == 0 and len(seen) == 2 and [l for l in out.splitlines() if l.startswith("✓ Store the key · TECHNAS_SECRET, for ctx.technas · ")]
    assert SECRET not in out and "whsec" not in out


# ── the help ─────────────────────────────────────────────────────────────────────────────────

def test_help_prints_the_commands_by_group_and_technas_alone_is_a_usage_error_followed_by_it():
    from technas.cli import GROUPS, _parser
    import argparse

    import technas

    code, out, err, _ = _run(["--help"])
    assert (code, err) == (0, "") and _run(["-h"])[1] == out
    lines = out.splitlines()
    assert lines[0] == f"Technas {technas.__version__} · host the code of your bot · New here? Run: technas guide"
    assert lines[1] == "usage: technas [--json] [--no-color] <command>"
    assert [line.split("  ")[0] for line in lines if line[:1].isupper() and "  " in line] == ["Write", "Try", "Connect", "Ship", "Watch"]
    assert "Write  on this machine, no secret" in lines and "Ship  at Technas, once connected" in lines
    assert "Connect  this machine to your app, once" in lines
    assert "  guide                           the whole guide: steps, classes, commands, limits, errors" in lines
    assert "  init [directory] [--runtime node|python] [--name NAME] [--more|--menu]" in lines
    assert "                                  Without argument, on a terminal: it asks" in lines
    assert "  logs <name> [-n 20] [--follow]  the last runs of a bot; --follow keeps watching" in lines
    assert lines[lines.index("Examples") + 1:lines.index("Examples") + 10] == [
        "  technas init my_bot --more", "  technas chat my_bot", "  technas login 4821-7391-0264", '  technas run my_bot --message "42"',
        '  technas run my_bot --media ./photo.jpg --message "Ma facture"',
        '  technas run my_bot --call-speech "Où est ma commande ?"', "  technas run my_bot --tool-call rembourser --arg montant=150",
        "  technas deploy my_bot", "  technas logs my_bot --follow"]
    # 0.7.0: the voice call and the steps around the AI are named under Try, with what to write.
    assert '                                  a voice call: --call-start, --call-speech "TEXT", --call-keys 1234 [--keys-end timeout],' in lines
    assert '                                  --call-end [--reason silence]' in lines
    assert '                                  around the AI: --before-reply "TEXT", --tool-call NAME --arg KEY=VALUE,' in lines
    assert "                                  --media https://… for a file, and the same --reply-to, --location, --call-*, --due, --callback and AI" in lines
    # 0.8.0: a file, a quote and a place, with what to write.
    assert '                                  a file, a quote, a place: --media FILE [--message "CAPTION"], --reply-to ID, --location LAT,LON' in lines
    assert "  chat [directory]                talk to the bot here, live: write, pick a button, send a file (/media FILE)," in lines
    assert lines.index("Examples") < lines.index("Options") and lines[-1].startswith("  -h, --help   print this help") and "\x1b" not in out
    # Every command of the command line is in one group.
    known = next(a for a in _parser()._actions if isinstance(a, argparse._SubParsersAction)).choices
    grouped = {usage.split(" ")[0] for _, _, commands in GROUPS for usage, _ in commands}
    assert grouped == set(known)
    code, coloured, _, _ = _run(["--help"], terminal=True)
    assert "\x1b[1mWrite\x1b[0m" in coloured and _tui.strip(coloured) == out
    # `technas` alone: a wrong command line (2), then the help, where the error went.
    code, alone, err, _ = _run([])
    assert (code, alone) == (2, "") and err.startswith("error: usage: a command is missing. Try: technas --help (or: technas guide)\n")
    assert err.endswith("\n" + out)
    code, alone, err, _ = _run(["--json"])
    assert code == 2 and json.loads(err)["error"]["code"] == "usage"


# ── init ─────────────────────────────────────────────────────────────────────────────────────

def test_init_shows_a_header_the_tree_of_the_files_and_the_next_commands_in_a_light_frame(tmp_path):
    root = tmp_path / "essai"
    code, out, err, _ = _run(["init", str(root)])
    lines = out.splitlines()
    assert (code, err) == (0, "") and lines[:2] == ["Technas · bot essai · python", ""]
    assert lines[2:6] == [f"{root}/", "├─ technas.json", "├─ bot.py", "└─ .gitignore"]
    assert lines[6:] == ["", "Next", f'│ Try it here: technas run {root} --message "42"', f"│ Talk to it:  technas chat {root}",
                         f"│ Check it:    technas check {root}", f"│ Deploy it:   technas deploy {root}", "│ Everything:  technas guide"]
    code, out, _, _ = _run(["init", str(root)])
    assert code == 0 and "├─ bot.py   kept (already there)" in out.splitlines() and "Next" not in out
    code, out, _, _ = _run(["init", str(tmp_path / "tout"), "--more"])
    lines = out.splitlines()
    assert lines[0] == "Technas · bot tout · python, the complete model"
    assert f'│ Try it here: technas run {tmp_path / "tout"} --message "livraison"' in lines
    assert "│ Its tests:   python test_bot.py   (in the folder)" in lines
    code, out, _, _ = _run(["init", str(tmp_path / "nn"), "--runtime", "node", "--more"])
    assert out.splitlines()[0] == "Technas · bot nn · node, the complete model" and "│ Its tests:   node --test   (in the folder, with technas installed in the project)" in out


def test_init_alone_in_a_terminal_asks_the_name_the_language_and_the_model(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, out, err, _ = _run(["init"], terminal=True, typed="Pas Un Nom\nstock\n", keys=["right", "enter", "right", "enter"])
    plain = _tui.strip(out)
    assert (code, err) == (0, "") and plain.startswith("Technas · a new bot\n? Name of the bot (my_bot) ") and "! a lowercase letter" in plain
    assert "✓ Name of the bot · stock" in plain and "✓ Language · node" in plain and "✓ Model · complete" in plain
    assert "? Language  [▸python ]  [ node ]  (arrows, then enter)" in plain and "? Model  [ simple ]  [▸complete ]  [ menu ]" in plain
    root = tmp_path / "stock"
    assert json.loads((root / "technas.json").read_text(encoding="utf-8")) == {"runtime": "node", "entree": "bot.mjs"}
    assert (root / "bot.test.mjs").is_file() and 'new Bot("stock"' in (root / "bot.mjs").read_text(encoding="utf-8")
    assert "technas run stock" in plain and "Technas · bot" not in plain          # the header of the questions stands for it
    # Enter three times: every default.
    code, out, _, _ = _run(["init"], terminal=True, typed="\n", keys=["enter", "enter"])
    assert code == 0 and sorted(p.name for p in (tmp_path / "my_bot").iterdir()) == [".gitignore", "bot.py", "technas.json"]


@pytest.mark.parametrize("runtime, files", [("python", ["bot.py", "test_bot.py"]), ("node", ["bot.mjs", "bot.test.mjs", "package.json"])])
def test_init_menu_writes_a_menu_that_passes_its_tests_and_check(tmp_path, runtime, files):
    root = tmp_path / "salon"
    code, out, _, _ = _run(["init", str(root), "--menu", "--runtime", runtime])
    assert code == 0 and out.startswith(f"Technas · bot salon · {runtime}, a menu\n") and '--message "bonjour"' in out and "Its tests:" in out
    assert sorted(p.name for p in root.iterdir()) == sorted([".gitignore", "technas.json", *files])
    source = (root / files[0]).read_text(encoding="utf-8")
    assert "salon" in source and "__NAME__" not in source and "—" not in source
    if runtime == "python":
        played = subprocess.run([sys.executable, "test_bot.py"], cwd=root, capture_output=True, text=True)
        assert played.returncode == 0 and played.stdout.count("ok ") == 4, played.stderr
        assert _run(["check", str(root)])[0] == 0
        assert "Que souhaitez-vous ?" in _run(["run", str(root), "--message", "bonjour"])[1]


def test_init_menu_goes_with_no_other_model_and_is_offered_in_the_terminal(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for other in ("--more", "--web"):
        code, _, err, _ = _run(["init", "x", "--menu", other])
        assert code == 2 and "three models" in err and not (tmp_path / "x").exists()
    code, out, _, _ = _run(["init"], terminal=True, typed="\n", keys=["enter", "right", "right", "enter"])
    assert code == 0 and "✓ Model · menu" in _tui.strip(out)
    assert "MenuTree(" in (tmp_path / "my_bot" / "bot.py").read_text(encoding="utf-8")


def test_init_asks_nothing_with_an_argument_out_of_a_terminal_or_with_json(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    def never(*_: Any) -> Any:
        raise AssertionError("a question was asked")

    monkeypatch.setattr(_tui, "ask", never)
    monkeypatch.setattr(_tui, "select", never)
    assert _run(["init", "a"], terminal=True)[0] == 0 and (tmp_path / "a" / "bot.py").is_file()
    assert _run(["init", "--runtime", "node", "--name", "b_bot"], terminal=True)[0] == 0 and (tmp_path / "bot.mjs").is_file()
    (tmp_path / "piped").mkdir()
    monkeypatch.chdir(tmp_path / "piped")
    assert _run(["init"])[0] == 0 and (tmp_path / "piped" / "bot.py").is_file()             # out of a terminal: here, as before
    (tmp_path / "json").mkdir()
    monkeypatch.chdir(tmp_path / "json")
    code, out, _, _ = _run(["init", "--json"], terminal=True)
    assert code == 0 and json.loads(out)["directory"] == "." and (tmp_path / "json" / "bot.py").is_file()


def test_init_more_without_a_name_writes_mon_bot_exhaustif(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    code, out, _, _ = _run(["init", "--more", "--json"], terminal=True)
    created = json.loads(out)
    assert code == 0 and (created["directory"], created["name"]) == ("mon_bot_exhaustif", "mon_bot_exhaustif")
    source = (tmp_path / "mon_bot_exhaustif" / "bot.py").read_text(encoding="utf-8")
    assert '\n    "mon_bot_exhaustif",\n' in source and '"fonction": "mon_bot_exhaustif"' in source
    assert list(json.loads(out)) == ["directory", "name", "runtime", "entry", "created", "kept"]     # the shape of 0.6.0


# ── logs ─────────────────────────────────────────────────────────────────────────────────────

def _logs(*runs: Any) -> Callable[[httpx.Request], httpx.Response]:
    batches = iter(runs)
    last: List[Any] = [[]]

    def answer(_request: httpx.Request) -> httpx.Response:
        last[0] = next(batches, last[0])
        return httpx.Response(200, json={"logs": last[0]})
    return answer


def _log(at: int, outcome: str, lines: str = "") -> dict:
    return {"at": at, "version": 3, "event": "whatsapp.message", "outcome": outcome, "ms": 12, "lines": lines}


def test_logs_colour_the_outcome_and_set_the_lines_back():
    runs = [_log(1797000100, "ok", "message 42"), _log(1797000090, "crash", "KeyError"), _log(1797000080, "timeout"),
            _log(1797000070, "unavailable")]
    code, plain, _, _ = _run(["logs", NAME], _logs(runs))
    assert plain.splitlines()[:2] == ["2026-12-11 14:41:40Z  v3  whatsapp.message  ok  12 ms", "  message 42"]
    code, out, _, _ = _run(["logs", NAME], _logs(runs), terminal=True)
    assert "\x1b[32mok\x1b[0m" in out and "\x1b[31mcrash\x1b[0m" in out and "\x1b[31mtimeout\x1b[0m" in out
    assert "\x1b[33munavailable\x1b[0m" in out and "\x1b[2m  message 42\x1b[0m" in out and _tui.strip(out) == plain


def test_logs_follow_looks_every_two_seconds_and_prints_each_new_run_once_until_ctrl_c():
    waits: List[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) == 3:
            raise KeyboardInterrupt

    first, second = _log(1797000100, "ok", "un"), _log(1797000110, "crash", "deux")
    code, out, err, seen = _run(["logs", NAME, "--follow"], _logs([first], [second, first], [second, first]), sleep=sleep)
    assert (code, waits, len(seen)) == (0, [2.0, 2.0, 2.0], 3)
    assert err == f"Watching {NAME}: read again every 2 s. Ctrl-C stops.\n"
    assert out.splitlines() == ["2026-12-11 14:41:40Z  v3  whatsapp.message  ok  12 ms", "  un",
                                "2026-12-11 14:41:50Z  v3  whatsapp.message  crash  12 ms", "  deux"]
    waits.clear()
    code, out, err, _ = _run(["logs", NAME, "-f", "--json"], _logs([first], [second, first]), sleep=sleep)
    assert (code, err) == (0, "") and [json.loads(line)["lines"] for line in out.splitlines()] == ["un", "deux"]


# ── upgrade and guide ────────────────────────────────────────────────────────────────────────

def test_upgrade_shows_its_steps_in_a_terminal_and_the_same_sentence_everywhere(tmp_path, monkeypatch):
    import subprocess
    import time

    import technas
    from technas import _update

    def slow(timeout: float) -> List[str]:
        time.sleep(_tui.FRAME * 2)
        return ["v99.1.0"]

    monkeypatch.setattr(_update, "fetch_tags", slow)
    monkeypatch.setattr(_update.subprocess, "run", lambda command, **options: subprocess.CompletedProcess(command, 0, "", ""))
    code, plain, err, _ = _run(["upgrade"])
    assert (code, err) == (0, "") and plain == f"technas 99.1.0 is installed (you had {technas.__version__}).\n"
    code, out, _, _ = _run(["upgrade"], terminal=True)
    drawn = _tui.strip(out).replace("\r", "\n").splitlines()
    assert "⠋ Read the latest version" in drawn and [l for l in drawn if l.startswith("✓ Read the latest version · 99.1.0 · ")]
    assert [l for l in drawn if l.startswith("✓ Install with pip · technas 99.1.0 · ")] and drawn[-1] == plain.strip()


def test_guide_in_a_terminal_has_bold_titles_and_dim_code_and_the_same_text():
    code, plain, _, _ = _run(["guide"])
    code, out, _, _ = _run(["guide"], terminal=True)
    assert "\x1b[1mTECHNAS HOSTED BOTS" in out and "\x1b[2m    from technas.bot import" in out and _tui.strip(out) == plain


# ── chat ─────────────────────────────────────────────────────────────────────────────────────

def test_chat_is_a_conversation_typed_with_buttons_picked_at_the_keyboard_and_a_margin(tmp_path):
    root = _bot(tmp_path, "--more")
    # livraison, the number, then the first button with Enter; a second round where the arrow picks « Non merci ».
    code, out, err, seen = _run(["chat", str(root), "--sender-name", "Awa"], terminal=True, typed="livraison\n42\nlivraison\n7\n",
                                keys=["enter", "right", "enter"])
    plain = _tui.strip(out).replace("\r", "\n")
    assert (code, err, seen) == (0, "", [])
    assert plain.startswith(f"Technas chat · {NAME} · on this machine, nothing is sent\n"
                            "Write a message and press enter. /media FILE sends a file, /reset forgets the memory, Ctrl-C leaves.\n"
                            "A reminder (ctx.later) plays after its delay; /due plays it now.\n"
                            "A return address (ctx.callback) is on example.com: /callback BODY_JSON plays the call of your "
                            "server, /callback alone its expiry.\n\n")
    for said in ("Bot › Quel est le numéro de la commande à livrer ?", "  │ memory · step=waiting_number",
                 "Bot › On vous livre la commande 42 ?", "      [ Oui, livrez-moi ]  [ Non merci ]",
                 "Awa › [▸Oui, livrez-moi ]  [ Non merci ]  (arrows, enter; or write)", "Awa › [ Oui, livrez-moi ]",
                 "Bot › C'est noté : la commande 42 part en livraison.", "  │ memory · forgotten",
                 "Awa › [ Oui, livrez-moi ]  [▸Non merci ]  (arrows, enter; or write)", "Awa › [ Non merci ]",
                 "Bot › Très bien, la commande vous attend en boutique.", "  │ log · message from 22890000000 livraison", "⠋ Bot is writing"):
        assert said in plain, said
    assert [line for line in plain.splitlines() if line.startswith("  │ ok · ") and line.endswith(" ms")]
    assert plain.splitlines()[-1] == f"Conversation over · 6 messages · next: technas check {root}"
    assert json.loads((root / ".technas" / "state.json").read_text(encoding="utf-8")) == {}


def test_chat_lets_the_person_write_instead_of_picking_and_reset_forgets(tmp_path):
    root = _bot(tmp_path, "--more")
    # Buttons are offered twice: Escape the first time, the first letter of a message the second.
    code, out, _, _ = _run(["chat", str(root)], terminal=True, typed="livraison\n42\nbonjour\n/reset\nlivraison\n42\nonjour\n/reset\nlivraison\n/quit\njamais lu\n",
                           keys=["escape", "b"])
    plain = _tui.strip(out)
    assert code == 0 and "  │ memory · forgotten" in plain and "jamais lu" not in plain
    assert plain.count("  │ log · message from 22890000000 bonjour") == 2            # « b », then « onjour »: one message
    assert json.loads((root / ".technas" / "state.json").read_text(encoding="utf-8")) == {"22890000000": {"step": "waiting_number"}}


def test_chat_without_keys_to_read_one_by_one_takes_the_number_of_the_button(tmp_path, monkeypatch):
    monkeypatch.setenv("TERM", "dumb")                     # a terminal where nothing may move: questions in lines
    root = _bot(tmp_path, "--more")
    code, out, _, _ = _run(["chat", str(root)], terminal=True, typed="livraison\n42\n2\n")
    assert code == 0 and "\x1b" not in out and "\r" not in out
    assert "  │ to pick a button, write its number (1 to 2)" in out and "Bot › Très bien, la commande vous attend en boutique." in out


def test_chat_out_of_a_terminal_is_refused_with_what_to_do_instead(tmp_path):
    root = _bot(tmp_path)
    code, out, err, _ = _run(["chat", str(root)], typed="42\n")
    assert (code, out) == (1, "") and err.startswith("error: not_a_terminal:") and f"technas run {root} --message" in err
    code, out, err, _ = _run(["chat", str(root), "--json"], terminal=True, typed="42\n")
    assert code == 1 and json.loads(err)["error"]["code"] == "not_a_terminal"


def test_chat_never_shows_a_test_secret_and_a_crash_does_not_end_the_conversation(tmp_path):
    root = _bot(tmp_path)
    (root / "bot.py").write_text('''from technas.bot import Bot, Reply
bot = Bot("fragile")

@bot.on_message
def answer(message, ctx):
    ctx.log("the key is", ctx.secret("CLE_API"))
    return Reply.text(str(1 // int(message.text)))

handle = bot.handle
''', encoding="utf-8")
    code, out, _, _ = _run(["chat", str(root), "--secret", "CLE_API=valeur-de-test"], terminal=True, typed="0\n1\n")
    plain = _tui.strip(out)
    assert code == 0 and "valeur-de-test" not in out and "the key is ***" in plain
    assert "  │ crash" in plain.splitlines() and "ZeroDivisionError" in plain and "Bot › 1" in plain
    assert "  │ ! the person would receive the fallback: the default sentence of Technas" in plain


# ── the complete model, read by a beginner ───────────────────────────────────────────────────

def test_the_complete_model_has_no_magic_string_and_explains_every_parameter(tmp_path):
    import re

    root = _bot(tmp_path, "--more")
    source = (root / "bot.py").read_text(encoding="utf-8")
    assert "timezone=Timezone.AFRICA_LOME" in source and "language=Language.FR" in source and "model=Model.FAST" in source
    assert "from technas.bot import" in source and "Timezone" in source and "from technas import Model" in source
    for magic in ('timezone="', 'language="', '@bot.on_choice("', 'oui="', 'ctx.secret("', 'ctx.state["', 'ctx.state.get("',
                  '== "livraison"', '== "waiting'):
        assert magic not in source, magic
    # Each word of the developer is written once, in a constant (the text at the top only shows commands).
    source = source[source.index('"""', 3) + 3:]
    for once in ('"waiting_number"', '"waiting_confirmation"', '"oui"', '"non"', '"CLE_API"', '"livraison"', '"step"', '"order"'):
        assert source.count(once) == 1, once
    assert "@bot.on_choice(Pick.YES)" in source and "Choice(Pick.YES," in source and "ctx.secret(Secret.API_KEY)" in source
    # 0.7.0, same rule: why a call ended, why the AI did not answer, the tools guarded and their arguments are constants.
    for magic in ('call.reason == "', 'message.reason == "', 'call.tool == "', 'call.arguments.get("', '" in reply.tools',
                  '"conseiller" in', '"au revoir" in', 'detail="', 'ctx.state.pop("'):
        assert magic not in source, magic
    for once in ('"etat_commande"', '"frais_livraison"', '"called_about"',
                 '"au revoir"', '"conseiller"', '"horaires"', '"colis"', '"detail"'):
        assert source.count(once) == 1, once
    assert "call.reason == CallEndReason.SILENCE" in source and "message.reason == UnknownReason.UNKNOWN" in source
    assert "call.tool == Tools.DELIVERY_FEES" in source and "call.replace({Argument.DETAIL: SHORT})" in source
    # Each of the seven functions of a call and of the AI opens on a sentence that says when it runs and what to give back.
    for opening in ("# The call begins: give back the first sentence the caller hears",
                    "# The caller just said something: give back the sentence the voice answers",
                    "# The call is over: give back the WhatsApp messages to send to the caller",
                    "# A message is about to go to the AI: give back a Reply to answer it yourself",
                    "# The AI is about to call a tool: let it, stop it, or change what it sends",
                    "# The AI wrote its answer: give back a str or a Reply to send something else in its place",
                    "# The AI has no answer: give back a Reply to take over"):
        assert opening in source, opening
    # In Bot(…) every parameter has its comment, the name first.
    call = source[source.index("bot = Bot("):source.index("\n)\n", source.index("bot = Bot("))]
    commented = re.findall(r"    # (\w+): ", call)
    assert commented == ["name", "fallback", "timeout", "timezone", "language", "network", "sdk", "media", "calls", "team"]
    assert "you create ANOTHER bot: the old one stays online, with its\n    # secrets and its memory." in call
    assert "The people who write to the bot never see" in call and f'"fonction": "{NAME}"' in call
    for sentence in ("how long one answer may take, in seconds: you choose, from 1 to 30. Past it, the person",
                     "gets the fallback. If this bot has at least one tool called by our AI (@bot.tool), the most you",
                     "can choose is 6, for the whole bot (messages included): the AI is waiting for the tool during a",
                     "Prefer a city (Timezone.EUROPE_PARIS): it follows summer"):
        assert sentence in call, sentence
    # Several messages: said in plain words where the model does it.
    assert "The texts of a reply reach the person in ONE WhatsApp message" in source
    assert ".with_bubbles(Bubbles.PER_TEXT))" in source and "each .text(…) is a separate message" not in source
    assert "Each call gives back a new Reply" in source and 'Reply.text("first line\\nsecond line")' in source


def test_the_node_model_written_by_this_command_is_the_one_of_the_node_package(tmp_path):
    root = tmp_path / "noeud"
    code, out, err, _ = _run(["init", str(root), "--runtime", "node", "--more"])
    assert (code, err) == (0, "")
    assert out.splitlines()[2:9] == [f"{root}/", "├─ technas.json", "├─ bot.mjs", "├─ boutique/", "│  └─ livraison.mjs",
                                     "├─ bot.test.mjs", "├─ package.json"]
    assert f'│ Try it here: technas run {root} --message "livraison"' in out.splitlines()
    source = (root / "bot.mjs").read_text(encoding="utf-8")
    for shown in ('new Bot("noeud"', 'from "./boutique/livraison.mjs"', "Timezone.AFRICA_LOME", "Language.FR", "bot.onCallStart(",
                  "bot.onCallSpeech(", "bot.onCallEnd(", "bot.beforeReply(", "bot.onToolCall(", "bot.afterReply(", "bot.onUnknown(",
                  "bot.instructions(", "bot.onMedia(", "CallEndReason.SILENCE", "UnknownReason.UNKNOWN", "call.replace({ detail: Detail.Short })",
                  "export const handle = bot.handle;"):
        assert shown in source, shown
    assert "__NAME__" not in source and "export function deliveryFees" in (root / "boutique" / "livraison.mjs").read_text(encoding="utf-8")
    tests = (root / "bot.test.mjs").read_text(encoding="utf-8")
    assert "bot.testCallSpeech(" in tests and "bot.testToolCall(" in tests and 'from "./bot.mjs"' in tests
    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    assert package["dependencies"] == {} and package["scripts"] == {"test": "node --test"}


def test_the_complete_model_is_several_files_and_they_travel_in_the_archive(tmp_path):
    import io as _io
    import zipfile

    from technas.functions import pack

    root = _bot(tmp_path, "--more")
    assert (root / "boutique" / "__init__.py").is_file() and "def delivery_fees(" in (root / "boutique" / "livraison.py").read_text(encoding="utf-8")
    assert "from boutique.livraison import" in (root / "bot.py").read_text(encoding="utf-8")
    code, out, _, _ = _run(["init", str(tmp_path / "autre"), "--more"])
    assert out.splitlines()[2:10] == [f"{tmp_path / 'autre'}/", "├─ technas.json", "├─ bot.py", "├─ boutique/",
                                      "│  ├─ __init__.py", "│  └─ livraison.py", "├─ test_bot.py", "├─ requirements.txt"]
    names = zipfile.ZipFile(_io.BytesIO(pack(root))).namelist()
    assert "boutique/__init__.py" in names and "boutique/livraison.py" in names
    code, out, _, _ = _run(["run", str(root), "--tool", "frais_livraison", "--arg", "ville=Lomé", "--arg", "colis=3"])
    assert code == 0 and "  frais: 3000" in out.splitlines()          # computed in the second file


def test_a_reply_is_never_changed_each_text_is_one_more_message():
    from technas.bot import Reply

    first = Reply.text("A")
    second = first.text("B")
    assert first is not second and first.texts == ("A",) and second.texts == ("A", "B")
    assert second.to_wire() == {"actions": [{"type": "texte", "texte": "A"}, {"type": "texte", "texte": "B"}]}
    assert Reply.text("A\nB").to_wire() == {"actions": [{"type": "texte", "texte": "A\nB"}]}
    with pytest.raises(Exception):
        first.actions = ()          # type: ignore[misc]


def test_the_guide_says_the_name_the_timeout_the_constants_the_messages_and_the_files():
    code, out, _, _ = _run(["guide"])
    for said in ("you create ANOTHER bot", "never see it", "how long one answer may take, in seconds: you choose, from 1 to 30",
                 "the most you can choose is 6, for the whole bot (messages included)", "Timezone.AFRICA_LOME", "Language.FR",
                 "Timezone.offset(hours=1)", "follows summer time", "The texts of a reply reach the person in ONE message",
                 "with_bubbles(Bubbles.PER_TEXT) sends two, each one billed",
                 "gives back a NEW Reply", "from boutique.livraison import", "relative path", "mon_bot_exhaustif", "technas chat",
                 "--follow", "--raw", "NO_COLOR", "TECHNAS_PLAIN", "FORCE_COLOR"):
        assert said in out, said
    assert 'timezone="' not in out and 'language="' not in out and "mon_bot_more" not in out
    data = json.loads(_run(["guide", "--json"])[1])
    assert list(data["writing"]) == ["name", "timeout", "constants", "objects", "messages", "media", "quote", "handoff", "limits", "later", "schedule", "callback", "channel", "sales", "account", "files", "terminal"]


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_follow_0_6_1(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("Timezone.AFRICA_LOME", "Timezone.EUROPE_PARIS", "Timezone.offset(hours=1)", "Language.FR", "mon_bot_exhaustif",
                 "technas chat", "--follow", "--raw", "NO_COLOR", "TECHNAS_PLAIN", "FORCE_COLOR", "--no-color",
                 "from boutique.livraison import" if name != "llms.txt" else "plusieurs fichiers", 'Reply.text("A\\nB")'):
        assert said in text, f"{name}: {said}"
    for gone in ('timezone="Africa/Lome"', 'language="fr", network', "mon_bot_more"):
        assert gone not in text, f"{name}: {gone}"
