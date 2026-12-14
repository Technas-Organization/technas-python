"""What each command shows since 0.6.1: a conversation, live steps, a tree, a chat, questions."""

from __future__ import annotations

import io
import json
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


def test_run_shows_the_choices_as_buttons_and_the_memory_in_one_line(tmp_path):
    root = _bot(tmp_path, "--more")
    code, out, _, _ = _run(["run", str(root), "--message", "livraison"])
    assert code == 0 and "Bot › Quel est le numéro de la commande à livrer ?" in out.splitlines()
    assert f"memory kept in {root / '.technas' / 'state.json'}: step=waiting_number (start over: --state '{{}}')" in out.splitlines()
    code, out, _, _ = _run(["run", str(root), "--message", "42"])
    assert out.splitlines()[:3] == ["Test › 42", "Bot › On vous livre la commande 42 ?", "      [ Oui, livrez-moi ]  [ Non merci ]"]
    assert "step=waiting_confirmation, order=42" in out
    code, out, _, _ = _run(["run", str(root), "--choice", "oui"])
    assert out.splitlines()[:2] == ["Test › [ oui ]", "Bot › C'est noté : la commande 42 part en livraison."]
    assert "memory of the conversation: forgotten" in out.splitlines()
    code, out, _, _ = _run(["run", str(root), "--message", "conseiller"])
    assert "      ! handed over to a person of your team" in out.splitlines()
    # The logs of the code come last, set back.
    assert out.splitlines()[-1].startswith("  message from 22890000000")


def test_run_shows_the_result_of_a_tool_as_key_and_value(tmp_path):
    root = _bot(tmp_path)
    code, out, _, _ = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42"])
    assert code == 0 and out.splitlines()[:3] == ["AI › etat_commande(numero=42)", "  numero: 42", "  etat: en préparation"]


def test_run_raw_prints_the_answer_of_the_code_alone_and_json_the_whole_run(tmp_path):
    root = _bot(tmp_path)
    code, out, err, _ = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42", "--raw"])
    assert (code, err) == (0, "") and json.loads(out) == {"contenu": {"numero": "42", "etat": "en préparation"}}
    assert out == json.dumps(json.loads(out), ensure_ascii=False, indent=2) + "\n"
    code, out, _, _ = _run(["run", str(root), "--message", "42", "--raw", "--json"])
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
    assert code == 0 and out.splitlines() == ["Test › livraison", "Bot › On vous livre ?", "      [ Oui ]", "memory kept: order=42",
                                              "ok · v3 · 470 ms"]
    code, out, _, _ = _run(["invoke", NAME, "--message", "x", "--raw"], lambda _r: httpx.Response(200, json=answer))
    assert code == 0 and json.loads(out) == answer["response"]
    crash = {"ok": False, "outcome": "crash", "version": 3, "ms": 9, "response": None, "logs": "KeyError: 'numero'"}
    code, out, _, _ = _run(["invoke", NAME, "--message", "42"], lambda _r: httpx.Response(200, json=crash), terminal=True)
    assert code == 1 and "\x1b[31mcrash\x1b[0m" in out and "KeyError" in out and "fix:" in _tui.strip(out)
    code, out, err, _ = _run(["invoke", NAME, "--message", "42", "--raw"], lambda _r: httpx.Response(200, json=crash))
    assert (code, out) == (1, "") and "crash · v3 · 9 ms" in err and "KeyError" in err


# ── check and deploy: live steps, a table, a closing sentence ────────────────────────────────

def test_check_shows_each_step_then_the_table_and_what_to_run_next(tmp_path):
    root = _bot(tmp_path)
    code, out, err, seen = _run(["check", str(root)])
    lines = out.splitlines()
    assert (code, err, seen) == (0, "", [])
    assert lines[0].startswith(f"✓ Read the bot  {NAME} (python, bot.py)  ") and lines[0].endswith(" ms")
    assert lines[1].startswith("✓ Install the packages  nothing to install  ")
    assert lines[2].startswith("✓ Pack  █░░░░░░░ ") and " KB of 10.0 MB · 5 files  " in lines[2]
    assert lines[3:5] == ["", f"{NAME} is ready to deploy. Nothing was sent."]
    assert "  runtime   python (bot.py)" in lines and lines[-1] == f"Next: technas deploy {root}"


def test_check_names_the_packages_it_installs(tmp_path):
    root = _bot(tmp_path)
    (root / "requirements.txt").write_text("petitpaquet==1.0\n", encoding="utf-8")
    code, out, _, _ = _run(["check", str(root)])
    assert code == 0 and [l for l in out.splitlines() if l.startswith("✓ Install the packages  petitpaquet  ")]
    # In a terminal the name passes by while pip works, then the same line stays.
    code, out, _, _ = _run(["check", str(root), "--no-cache"], terminal=True)
    assert code == 0 and "⠋" in out and "\r\x1b[2K" in out
    assert [l for l in _tui.strip(out).replace("\r", "\n").splitlines() if l.startswith("✓ Install the packages  petitpaquet  ")]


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


def test_a_step_that_fails_stays_in_red_with_what_to_do_just_below(tmp_path):
    root = _bot(tmp_path)
    (root / "requirements.txt").write_text("nexistepas==1.0\n", encoding="utf-8")
    code, out, err, _ = _run(["check", str(root)], terminal=True)
    plain = _tui.strip(err).splitlines()
    assert code == 1 and "\x1b[31mInstall the packages\x1b[0m" in err
    assert plain[0] == "✗ Install the packages" and plain[1].startswith("error: invalid_function:") and plain[-1].startswith("fix: ")
    assert "✓ Read the bot" in _tui.strip(out) and "ready to deploy" not in out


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
    assert [line.split("  ")[0] for line in lines[:4]] == ["✓ Read the bot", "✓ Install the packages", "✓ Pack", "✓ Send and put in service"]
    assert "  v3  " in lines[3] and lines[4:6] == ["", f"{NAME} is in service."]
    assert lines[6:11] == ["  version   v3", "  runtime   python", "  events    whatsapp.message, connector.tool",
                           "  tools     etat_commande", "  secrets   CLE_API"]
    assert lines[11:] == [f'Try it: technas invoke {NAME} --message "42"', "Shipped. Your bot never sleeps, you may."]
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
    assert code == 0 and len(seen) == 2 and [l for l in out.splitlines() if l.startswith("✓ Store the key  TECHNAS_SECRET  ")]
    assert SECRET not in out and "whsec" not in out
