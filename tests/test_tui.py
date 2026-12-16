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
    assert style.status("ok", "v3", "41 ms") == "ok · v3 · 41 ms" and style.state("a", "", None, "b") == "a · b"
    assert _tui.person(style, "Test", "livraison") == "Test › livraison"
    assert _tui.says(style, "Bot", "one\ntwo") == ["Bot › one", "      two"]
    assert _tui.buttons(style, ["Oui, livrez-moi", "Non merci"]) == "[ Oui, livrez-moi ]  [ Non merci ]"
    assert _tui.buttons(style, ["Oui", "Non"], 0) == "[▸Oui ]  [ Non ]"                 # the one the keyboard is on
    assert _tui.bar(style, 5, 10) == "████░░░░" and _tui.bar(style, 0, 10) == "░░░░░░░░" and _tui.bar(style, 1, 10_000) == "█░░░░░░░"
    assert _tui.SPINNER == "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏" and _tui.BAR_WIDTH == 8
    assert _tui.memory(style, {"step": "waiting_number", "order": "42"}) == "memory · step=waiting_number, order=42"
    assert _tui.memory(style, {}) == "memory · forgotten" and _tui.memory(style, None) == "memory · forgotten"
    assert (_tui.duration(41.4), _tui.duration(999.4), _tui.duration(3210)) == ("41 ms", "999 ms", "3.2 s")
    coloured = _style()
    assert coloured.status("crash", "v3") == "\x1b[31mcrash\x1b[0m · v3"
    # ok green, crash and timeout red, everything else yellow.
    assert coloured.outcome("unavailable") == "\x1b[33munavailable\x1b[0m" and coloured.outcome("ok") == "\x1b[32mok\x1b[0m"
    assert coloured.outcome("timeout") == "\x1b[31mtimeout\x1b[0m" and coloured.outcome("memory") == "\x1b[33mmemory\x1b[0m"


def test_out_of_a_terminal_the_steps_are_written_only_once_the_command_worked():
    written: List[str] = []
    ticks = iter([0.0, 0.25, 1.0, 1.0, 2.0, 2.0])
    live = _tui.Live(_style(Piped()), written.append, clock=lambda: next(ticks))
    with live.step("Read the bot") as step:
        step.note("passing by")
        step.detail("suivi_commande · python (bot.py)")
    with live.step("Install the packages") as step:
        step.detail("none to install")
        step.timed = False
    assert written == []                                   # held: nothing can be redrawn here
    live.flush()
    assert written == ["✓ Read the bot · suivi_commande · python (bot.py) · 250 ms\n", "✓ Install the packages · none to install\n"]
    with pytest.raises(ValueError):
        with live.step("Pack"):
            raise ValueError("too big")
    live.flush()
    assert len(written) == 2                               # a step that fails writes nothing: the error says it all


def test_a_step_moves_in_a_terminal_then_leaves_the_same_line_and_a_failure_stays_in_red():
    written: List[str] = []
    live = _tui.Live(_style(), written.append)
    with live.step("Send") as step:
        step.note("soon")
        import time
        time.sleep(_tui.FRAME * 3)
    drawn = "".join(written)
    assert "⠋ Send" in _tui.strip(drawn) and " Send · soon" in _tui.strip(drawn) and "\r\x1b[2K" in drawn
    assert _tui.strip(written[-1]).startswith("✓ Send · ") and written[-1].endswith("\n")
    with pytest.raises(ValueError):
        with live.step("Pack"):
            raise ValueError("too big")
    assert written[-1].startswith("\x1b[31m✗\x1b[0m Pack · ")


def test_a_tree_a_table_and_a_frame():
    style = _style(Piped())
    assert _tui.tree(style, "essai", [("technas.json", ""), ("boutique/__init__.py", ""), ("boutique/livraison.py", ""),
                                      ("test_bot.py", ""), (".gitignore", "kept (already there)")]) == [
        "essai/", "├─ technas.json", "├─ boutique/", "│  ├─ __init__.py", "│  └─ livraison.py", "├─ test_bot.py",
        "└─ .gitignore   kept (already there)"]
    assert _tui.tree(style, "essai/", [("bot.py", ""), ("boutique/livraison.py", "")]) == [
        "essai/", "├─ bot.py", "└─ boutique/", "   └─ livraison.py"]
    assert _tui.table(style, [("runtime", "python (bot.py)"), ("fallback", "…")]) == ["  runtime   python (bot.py)", "  fallback  …"]
    assert _tui.box(style, "Next", ["Try it here: technas run essai", "Check it:    technas check essai"]) == [
        "Next", "│ Try it here: technas run essai", "│ Check it:    technas check essai"]
    assert _tui.margin(style, ["memory · forgotten"]) == ["  │ memory · forgotten"]


def test_a_reply_reads_as_a_conversation():
    style = _style(Piped())
    event = {"type": "whatsapp.message", "text": "42", "name": "Awa"}
    response = {"actions": [{"type": "texte", "texte": "Commande 42 : expédiée."},
                            {"type": "lien", "texte": "Suivre ma commande", "bouton": "Ouvrir", "url": "https://example.com/c/42"},
                            {"type": "choix", "texte": "On vous la livre ?", "options": [{"id": "oui", "titre": "Oui"}, {"id": "non", "titre": "Non"}]}],
                "etat": {"order": "42"}}
    assert _tui.said(style, event) + _tui.answer(style, response) == [
        "Awa › 42", "Bot › Commande 42 : expédiée.", "Bot › Suivre ma commande", "      [Ouvrir] https://example.com/c/42",
        "Bot › On vous la livre ?", "      [ Oui ]  [ Non ]", "memory · order=42"]
    assert _tui.offered(response) == [("oui", "Oui"), ("non", "Non")]
    # 0.14.0: beyond 3 choices WhatsApp shows a list, and so does the terminal; the pick is read the same way
    liste = {"actions": [{"type": "choix", "texte": "Laquelle ?",
                          "options": [{"id": f"c{i}", "titre": t} for i, t in enumerate("ABCD")]}]}
    assert _tui.answer(style, liste) == ["Bot › Laquelle ?", "      list:", "        1. A", "        2. B",
                                         "        3. C", "        4. D"]
    assert _tui.offered(liste) == [("c0", "A"), ("c1", "B"), ("c2", "C"), ("c3", "D")]
    assert _tui.said(style, {"type": "whatsapp.message", "text": "", "choice": "oui", "name": "Awa"}) == ["Awa › [ oui ]"]
    assert _tui.said(style, {"type": "whatsapp.message", "text": "Oui", "choice": "oui"}) == ["Test › Oui  [ oui ]"]
    assert _tui.answer(style, {"actions": [{"type": "humain", "texte": "Un conseiller arrive."}], "etat": {}}) == [
        "Bot › Un conseiller arrive.", "      handed over to a person of your team", "memory · forgotten"]
    tool = {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}}
    assert _tui.said(style, tool) == ["AI › etat_commande(numero=42)"]
    assert _tui.answer(style, {"contenu": {"numero": "42", "etat": "expédiée"},
                               "liens": [{"texte": "Suivre", "bouton": "Ouvrir", "url": "https://example.com/c/42"}]}) == [
        "  numero: 42", "  etat: expédiée", "Bot › Suivre", "      [Ouvrir] https://example.com/c/42"]
    assert _tui.answer(style, {"contenu": ["a", {"b": 1}]}) == ["  - a", '  - {"b": 1}'] and _tui.answer(style, {"contenu": "x\ny"}) == ["  x", "  y"]
    # A shape Technas does not know: shown as it is.
    assert _tui.answer(style, {"actions": [{"type": "autre"}]}) == ['{', '  "actions": [', '    {', '      "type": "autre"', '    }', '  ]', '}']
    assert _tui.answer(style, None) == []
    assert _tui.summary({"step": "waiting_number", "order": "42"}) == "step=waiting_number, order=42"


def test_a_choice_with_the_arrows_and_without_a_keyboard():
    style = _style(Piped())
    written: List[str] = []
    picked = _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["right", "enter"]), "Language", ["python", "node"])
    assert picked == (1, "") and written == ["✓ Language · node\n"]
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["down", "\t"]), "Language", ["python", "node"])[0] == 0
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["2"]), "Language", ["python", "node"])[0] == 1
    # The buttons of a conversation: Escape, or the first character typed, lets the person write instead.
    written.clear()
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["escape"]), "", ["Oui", "Non"], who="Test") == (None, "")
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["b"]), "", ["Oui", "Non"], who="Test") == (None, "b")
    assert _tui.select(style, written.append, Piped(""), _tui.ScriptedKeys(["right"]), "", ["Oui", "Non"], who="Test") == (1, "")
    assert written[-1] == "Test › [ Non ]\n"
    # No keyboard to read key by key (an old console): the question is asked in a line.
    written.clear()
    assert _tui.select(style, written.append, Piped("2\n"), None, "Language", ["python", "node"])[0] == 1
    assert written == ["? Language (1 python, 2 node) [1] ", "✓ Language · node\n"]
    assert _tui.select(style, written.append, Piped("node\n"), None, "Language", ["python", "node"])[0] == 1
    assert _tui.select(style, written.append, Piped("\n"), None, "Language", ["python", "node"])[0] == 0
    written.clear()
    assert _tui.ask(style, written.append, Piped("\n"), "Name of the bot", "my_bot") == "my_bot"
    assert written == ["? Name of the bot (my_bot) "]
    assert _tui.ask(style, written.append, Piped("stock\n"), "Name of the bot", "my_bot") == "stock"


def test_the_arrows_redraw_the_choices_on_one_line_in_a_terminal():
    written: List[str] = []
    assert _tui.select(_style(), written.append, Piped(""), _tui.ScriptedKeys(["right", "enter"]), "Language", ["python", "node"])[0] == 1
    assert _tui.strip(written[0]) == "\r? Language  [▸python ]  [ node ]  (arrows, then enter)"
    assert _tui.strip(written[1]) == "\r? Language  [ python ]  [▸node ]  (arrows, then enter)"
    assert _tui.strip(written[-1]) == "\r✓ Language · node\n" and "\x1b[2K" in written[-1]


def test_the_keyboard_is_none_when_keys_cannot_be_read_one_by_one():
    assert _tui.keyboard(Piped("")) is None and _tui.keyboard(Terminal("")) is None      # no file descriptor behind


def test_the_guide_gets_bold_titles_and_dim_code_only_with_colours():
    text = "THE GUIDE\n\nintro\n\nTITLE\n=====\ntext\n    code\n"
    assert _tui.guide(_style(Piped()), text) == text
    coloured = _tui.guide(_style(), text)
    assert "\x1b[1mTHE GUIDE\x1b[0m" in coloured and "\x1b[1mTITLE\x1b[0m" in coloured and "\x1b[2m    code\x1b[0m" in coloured
    assert _tui.strip(coloured) == text
