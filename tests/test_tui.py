"""What the command draws: when colours are cut, what a step, a conversation and a question look like."""

from __future__ import annotations

import io
import json
import re
from typing import Any, Dict, List

import pytest

from technas import _tui
from technas._tui import Style
from technas.cli import main


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Latin(Piped):
    encoding = "cp1252"


def _style(stream: Any = None, env: Dict[str, str] = {}, **options: Any) -> Style:
    return Style.of(Terminal() if stream is None else stream, env=dict(env), **options)


# ── One test per rule that cuts the colours ──────────────────────────────────────────────────

def test_a_terminal_gets_colours_movement_and_the_joke():
    style = _style()
    assert (style.color, style.animate, style.humour) == (True, True, True)
    assert style.green("ok") == "\x1b[32mok\x1b[0m" and style.red("x") == "\x1b[31mx\x1b[0m"
    assert style.yellow("!") == "\x1b[33m!\x1b[0m" and style.dim("d") == "\x1b[2md\x1b[0m" and style.bold("b") == "\x1b[1mb\x1b[0m"


def test_out_of_a_terminal_nothing_is_coloured_and_nothing_moves():
    style = _style(Piped())
    assert (style.color, style.animate) == (False, False) and style.green("ok") == "ok"


def test_json_cuts_everything_even_when_colours_are_forced():
    style = _style(env={"FORCE_COLOR": "1"}, as_json=True)
    assert (style.color, style.animate, style.humour) == (False, False, False)


def test_no_color_in_the_environment_cuts_the_colours_not_the_movement():
    style = _style(env={"NO_COLOR": "1"})
    assert (style.color, style.animate) == (False, True)
    assert _style(env={"NO_COLOR": ""}).color is True          # set but empty: not asked for


def test_the_no_color_flag_cuts_the_colours():
    assert _style(no_color=True).color is False


def test_a_dumb_terminal_gets_no_colour_and_no_movement():
    style = _style(env={"TERM": "dumb"})
    assert (style.color, style.animate) == (False, False)


def test_ci_gets_no_colour_and_no_movement():
    style = _style(env={"CI": "true"})
    assert (style.color, style.animate) == (False, False)


def test_force_color_gives_colours_out_of_a_terminal_and_never_movement():
    style = _style(Piped(), env={"FORCE_COLOR": "1"})
    assert (style.color, style.animate) == (True, False)
    assert _style(Piped(), env={"FORCE_COLOR": "1", "CI": "1", "TERM": "dumb"}).color is True
    assert _style(Piped(), env={"FORCE_COLOR": "0"}).color is False


def test_no_color_wins_over_force_color():
    assert _style(env={"FORCE_COLOR": "1", "NO_COLOR": "1"}).color is False
    assert _style(env={"FORCE_COLOR": "1"}, no_color=True).color is False


def test_technas_plain_cuts_colours_movement_and_the_joke():
    style = _style(env={"TECHNAS_PLAIN": "1", "FORCE_COLOR": "1"})
    assert (style.color, style.animate, style.humour) == (False, False, False)
    assert _tui.closing(style, ["a joke"]) is None and _tui.closing(_style(Piped()), ["a joke"]) == "a joke"


def test_the_caller_can_ask_for_plain_whatever_the_environment_says():
    style = _style(env={"FORCE_COLOR": "1"}, plain=True)
    assert (style.color, style.animate, style.humour) == (False, False, False)


def test_a_console_that_cannot_draw_the_signs_gets_plain_ones():
    style = _style(Latin())
    assert style.sign("done") == "ok" and style.sign("says") == ">" and style.spinner == "|/-\\"
    assert _style(Piped()).sign("done") == "✓" and _style(Piped()).spinner == "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


# ── Through the command ──────────────────────────────────────────────────────────────────────

def _command(argv: List[str], monkeypatch: pytest.MonkeyPatch, env: Dict[str, str] = {}, terminal: bool = False, **options: Any):
    for name in ("NO_COLOR", "FORCE_COLOR", "CI", "TECHNAS_PLAIN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    stdout, stderr = (Terminal(), Terminal()) if terminal else (Piped(), Piped())
    code = main(argv, stdin=Piped(""), stdout=stdout, stderr=stderr, **options)
    return code, stdout.getvalue(), stderr.getvalue()


def test_an_error_is_red_in_a_terminal_and_the_same_words_elsewhere(tmp_path, monkeypatch):
    code, out, plain = _command(["check", str(tmp_path / "nowhere")], monkeypatch)
    assert code == 1 and "\x1b" not in plain and "error: invalid_function:" in plain and "fix: " in plain
    code, out, red = _command(["check", str(tmp_path / "nowhere")], monkeypatch, terminal=True)
    assert "\x1b[31merror:\x1b[0m" in red and _tui.strip(red) == plain


@pytest.mark.parametrize("env, argv", [({"NO_COLOR": "1"}, []), ({"TERM": "dumb"}, []), ({"CI": "1"}, []),
                                       ({"TECHNAS_PLAIN": "1"}, []), ({}, ["--no-color"]), ({"FORCE_COLOR": "1"}, ["--json"])])
def test_each_rule_cuts_the_colours_of_the_command_in_a_terminal(tmp_path, monkeypatch, env, argv):
    code, out, err = _command(["check", str(tmp_path / "nowhere"), *argv], monkeypatch, env=env, terminal=True)
    assert code == 1 and not re.search(r"\x1b\[[0-9;]*m", out + err)          # no colour; a terminal may still move
    if env.get("TERM") == "dumb" or env.get("CI") or env.get("TECHNAS_PLAIN") or "--json" in argv:
        assert "\x1b" not in out + err and "\r" not in out + err               # and here nothing moves either


def test_force_color_colours_a_piped_command(tmp_path, monkeypatch):
    code, out, err = _command(["check", str(tmp_path / "nowhere")], monkeypatch, env={"FORCE_COLOR": "1"})
    assert code == 1 and "\x1b[31m" in err


def test_json_does_not_change_by_one_byte_whatever_the_terminal(tmp_path, monkeypatch):
    assert _command(["init", str(tmp_path / "bot")], monkeypatch)[0] == 0
    argv = ["run", str(tmp_path / "bot"), "--tool", "etat_commande", "--arg", "numero=42", "--json"]
    code, piped, _ = _command(argv, monkeypatch)
    code, forced, _ = _command(argv, monkeypatch, env={"FORCE_COLOR": "1"}, terminal=True)

    def without_ms(text: str) -> Dict[str, Any]:
        return {**json.loads(text), "ms": 0}

    assert without_ms(piped) == without_ms(forced) and "\x1b" not in forced
    assert json.dumps(without_ms(forced), ensure_ascii=False, indent=2) + "\n" == forced.replace(
        f'"ms": {json.loads(forced)["ms"]}', '"ms": 0')
    # The shape of 0.6.0, key for key, in the same order.
    assert list(json.loads(forced)) == ["ok", "outcome", "version", "ms", "response", "logs"]


def test_the_mcp_server_never_writes_a_control_character(tmp_path, monkeypatch):
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.delenv("NO_COLOR", raising=False)
    calls = [{"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "technas_guide", "arguments": {}}},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "technas_init", "arguments": {"directory": str(tmp_path / "b")}}},
             {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "technas_check", "arguments": {"directory": str(tmp_path / "b")}}},
             {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "technas_run", "arguments": {"directory": str(tmp_path / "b"), "message": "42"}}},
             {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "technas_check", "arguments": {"directory": str(tmp_path / "none")}}}]
    stdout = Terminal()
    assert main(["mcp"], stdin=Piped("".join(json.dumps(call) + "\n" for call in calls)), stdout=stdout, stderr=Terminal()) == 0
    written = stdout.getvalue()
    assert len(written.splitlines()) == 5 and "\x1b" not in written and "\\u001b" not in written and "\r" not in written
    for line in written.splitlines():
        text = json.loads(line)["result"]["content"][0]["text"]
        assert not [c for c in text if ord(c) < 32 and c not in "\n\t"]


# ── The pieces ───────────────────────────────────────────────────────────────────────────────

def test_the_signs_of_the_conventions():
    style = _style(Piped())
    assert (style.done(), style.failed(), style.warning()) == ("✓", "✗", "!")
    assert style.status("ok", "v3", "41 ms") == "ok · v3 · 41 ms"
    assert _tui.person(style, "Test", "livraison") == "Test › livraison"
    assert _tui.buttons(style, ["Oui, livrez-moi", "Non merci"]) == "[ Oui, livrez-moi ]  [ Non merci ]"
    assert _tui.bar(style, 5, 10) == "████░░░░" and _tui.bar(style, 0, 10) == "░░░░░░░░" and _tui.bar(style, 1, 10_000) == "█░░░░░░░"
    assert _tui.SPINNER == "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
    coloured = _style()
    assert coloured.status("crash", "v3") == "\x1b[31mcrash\x1b[0m\x1b[2m · v3\x1b[0m"
    assert coloured.outcome("unavailable") == "\x1b[33munavailable\x1b[0m" and coloured.outcome("ok") == "\x1b[32mok\x1b[0m"


def test_a_step_is_one_line_with_a_check_and_its_duration_out_of_a_terminal():
    written: List[str] = []
    failed: List[str] = []
    ticks = iter([0.0, 0.25, 1.0, 1.0])
    live = _tui.Live(_style(Piped()), written.append, failed.append, clock=lambda: next(ticks))
    with live.step("Read the bot") as step:
        step.note("passing by")
        step.detail("suivi_commande")
    assert written == ["✓ Read the bot  suivi_commande  250 ms\n"] and failed == []
    with pytest.raises(ValueError):
        with live.step("Pack"):
            raise ValueError("too big")
    assert failed == ["✗ Pack\n"] and len(written) == 1


def test_a_step_moves_in_a_terminal_then_leaves_the_same_line():
    written: List[str] = []
    live = _tui.Live(_style(), written.append, written.append)
    with live.step("Send") as step:
        step.note("soon")
        import time
        time.sleep(_tui.FRAME * 3)
    drawn = "".join(written)
    assert "⠋" in drawn and "\r\x1b[2K" in drawn
    assert _tui.strip(written[-1]).startswith("✓ Send  ") and written[-1].endswith("\n")


def test_a_tree_a_table_and_a_box():
    style = _style(Piped())
    assert _tui.tree(style, "essai", [("technas.json", ""), ("boutique/__init__.py", ""), ("boutique/commandes.py", ""),
                                      (".gitignore", "kept (already there)")]) == [
        "essai/", "├── technas.json", "├── boutique/", "│   ├── __init__.py", "│   └── commandes.py",
        "└── .gitignore  kept (already there)"]
    assert _tui.table(style, [("runtime", "python (bot.py)"), ("fallback", "…")]) == ["  runtime   python (bot.py)", "  fallback  …"]
    assert _tui.box(style, "Next", [("Try it", "technas run essai"), ("Check it", "technas check essai")]) == [
        "╭─ Next", "│  Try it    technas run essai", "│  Check it  technas check essai", "╰─"]


def test_a_reply_reads_as_a_conversation():
    style = _style(Piped())
    event = {"type": "whatsapp.message", "text": "42", "name": "Awa"}
    response = {"actions": [{"type": "texte", "texte": "Commande 42 : expédiée."},
                            {"type": "lien", "texte": "Suivre ma commande", "bouton": "Ouvrir", "url": "https://example.com/c/42"},
                            {"type": "choix", "texte": "On vous la livre ?", "options": [{"id": "oui", "titre": "Oui"}, {"id": "non", "titre": "Non"}]}]}
    assert _tui.said(style, event) + _tui.answer(style, response) == [
        "Awa › 42", "Bot › Commande 42 : expédiée.", "Bot › Suivre ma commande", "      [Ouvrir] https://example.com/c/42",
        "Bot › On vous la livre ?", "      [ Oui ]  [ Non ]"]
    assert _tui.offered(response) == [("oui", "Oui"), ("non", "Non")]
    assert _tui.said(style, {"type": "whatsapp.message", "text": "", "choice": "oui", "name": "Awa"}) == ["Awa › [ oui ]"]
    assert _tui.answer(style, {"actions": [{"type": "humain", "texte": "Un conseiller arrive."}]}) == [
        "Bot › Un conseiller arrive.", "      ! handed over to a person of your team"]
    tool = {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}}
    assert _tui.said(style, tool) == ["AI › etat_commande(numero=42)"]
    assert _tui.answer(style, {"contenu": {"numero": "42", "etat": "expédiée"},
                               "liens": [{"texte": "Suivre", "bouton": "Ouvrir", "url": "https://example.com/c/42"}]}) == [
        "  numero: 42", "  etat: expédiée", "  Suivre", "  [Ouvrir] https://example.com/c/42"]
    assert _tui.summary({"step": "waiting_number", "order": "42"}) == "step=waiting_number, order=42"


def test_a_choice_with_the_arrows_and_without_a_keyboard():
    style = _style(Piped())
    written: List[str] = []
    picked = _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["down", "enter"]), "Language", ["python", "node"])
    assert picked == 1 and written == ["✓ Language  node\n"]
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["down", "down"]), "Language", ["python", "node"]) == 0
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["escape"]), "", ["Oui", "Non"], inline=True, escape=True) is None
    # No keyboard to read key by key (an old console): the question is asked in a line.
    written.clear()
    assert _tui.select(style, written.append, Piped("2\n"), None, "Language", ["python", "node"]) == 1
    assert written == ["Language (1 python, 2 node) [1] "]
    assert _tui.select(style, written.append, Piped("node\n"), None, "Language", ["python", "node"]) == 1
    assert _tui.select(style, written.append, Piped("\n"), None, "Language", ["python", "node"]) == 0
    assert _tui.ask(style, written.append, Piped("\n"), "Name of the bot", "my_bot") == "my_bot"
    assert _tui.ask(style, written.append, Piped("stock\n"), "Name of the bot", "my_bot") == "stock"


def test_the_arrows_redraw_the_choices_in_a_terminal():
    written: List[str] = []
    assert _tui.select(_style(), written.append, Piped(""), _tui.ScriptedKeys(["down", "enter"]), "Language", ["python", "node"]) == 1
    drawn = "".join(written)
    assert "\x1b[3A" in drawn and _tui.strip(written[-1]) == "✓ Language  node\n"


def test_the_keyboard_is_none_when_keys_cannot_be_read_one_by_one():
    assert _tui.keyboard(Piped("")) is None and _tui.keyboard(Terminal("")) is None      # no file descriptor behind


def test_the_guide_gets_bold_titles_and_dim_code_only_with_colours():
    text = "THE GUIDE\n\nintro\n\nTITLE\n=====\ntext\n    code\n"
    assert _tui.guide(_style(Piped()), text) == text
    coloured = _tui.guide(_style(), text)
    assert "\x1b[1mTHE GUIDE\x1b[0m" in coloured and "\x1b[1mTITLE\x1b[0m" in coloured and "\x1b[2m    code\x1b[0m" in coloured
    assert _tui.strip(coloured) == text
