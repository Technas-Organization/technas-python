"""The README follows the code: a product or a method added to the package and left out of the
README (English and French) fails here. Jonas, 13/12/2026: the README still showed payments and
accounts only, two versions after WhatsApp, AI and voice had shipped."""

from __future__ import annotations

from pathlib import Path

import pytest

import technas
from technas import Technas
from technas.functions import Functions
from technas.llm import Llm
from technas.speech import Speech

ROOT = Path(__file__).resolve().parent.parent
READMES = ["README.md", "README.fr.md"]
PRODUCTS = sorted(name for name, value in vars(Technas).items() if isinstance(value, property))


def _public(cls: type) -> list:
    return sorted(n for n, v in vars(cls).items() if not n.startswith("_") and callable(v) and n != "close")


def _parts(name: str) -> "tuple[str, str, str]":
    text = (ROOT / name).read_text(encoding="utf-8")
    start = text.index("```python")
    intro = text[:start]
    first_example = text[start:text.index("```", start + 3)]
    return text, intro, first_example


def test_the_guard_sees_the_ten_products():
    assert PRODUCTS == ["accounts", "functions", "identity", "images", "llm", "pay", "phone", "social", "speech", "whatsapp"]
    assert "chat" in _public(Llm) and "synthesize" in _public(Speech) and "deploy" in _public(Functions)


@pytest.mark.parametrize("readme", READMES)
def test_every_product_is_in_the_first_example_and_in_the_table(readme):
    text, _, first_example = _parts(readme)
    table = [line for line in text.splitlines() if line.startswith("| `")]
    missing = [p for p in PRODUCTS if f"t.{p}." not in first_example]
    assert not missing, f"{readme}: the first example does not use {missing}"
    missing = [p for p in PRODUCTS if not any(line.startswith(f"| `t.{p}") for line in table)]
    assert not missing, f"{readme}: no row of the contents table for {missing}"


@pytest.mark.parametrize("readme", READMES)
def test_every_method_of_functions_llm_and_speech_and_every_exported_name_is_documented(readme):
    text, _, _ = _parts(readme)
    table = "\n".join(line for line in text.splitlines() if line.startswith("| `t."))
    rows = {p: next(line for line in table.splitlines() if line.startswith(f"| `t.{p}`")) for p in ("functions", "llm", "speech")}
    missing = [f"llm.{m}" for m in _public(Llm) if f"`{m}`" not in rows["llm"]]
    missing += [f"functions.{m}" for m in _public(Functions) + ["secrets.put"] if f"`{m}`" not in rows["functions"]]
    missing += [f"speech.{m}" for m in _public(Speech) if f"`{m}`" not in rows["speech"]]
    missing += [n for n in technas.__all__ if not n.startswith("_") and f"`{n}" not in text and f" {n}" not in text]
    assert not missing, f"{readme}: not documented: {missing}"


@pytest.mark.parametrize("readme", READMES)
def test_the_opening_line_names_every_family_and_the_install_line_is_this_version(readme):
    text, intro, _ = _parts(readme)
    words = {"README.md": ["Payments", "accounts", "WhatsApp", "AI", "voice"],
             "README.fr.md": ["paiements", "comptes", "WhatsApp", "IA", "voix"]}[readme]
    missing = [w for w in words if w not in intro]
    assert not missing, f"{readme}: the opening does not name {missing}"
    assert "https://technas.fr/sdk" in intro
    assert f"technas-python@v{technas.__version__}" in text


COMMANDS = ["technas init", "technas deploy", "technas list", "technas versions", "technas rollback", "technas secrets set",
            "technas secrets unset", "technas secrets list", "technas logs", "technas invoke", "technas remove", "technas upgrade"]


@pytest.mark.parametrize("name", READMES + ["AGENTS.md", "llms.txt"])
def test_hosted_functions_are_documented_from_the_empty_folder_to_the_rollback(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert [c for c in COMMANDS if c not in text] == []
    for word in ("technas.json", "handle(event, ctx)", "whatsapp.message", "connector.tool", '"fonction"', '"fonctions"',
                 "fn__", "repli", "reseau", "node_modules", "unavailable", "invalid_function", "--json"):
        assert word in text, f"{name}: {word} is missing"
    assert "outbound network is open" in text.lower() and "network=[" in text
    # 0.6.0: the bot is written with objects, played and checked on the machine, and explained by the command itself.
    for word in ("technas.bot", "technas guide", "technas run", "technas check", "technas mcp", "--more", "Reply.text(",
                 "@bot.on_message", "@bot.on_choice", "@bot.tool", "handle = bot.handle", "ctx.state", "ctx.now()",
                 "bot.test_message(", "requirements.txt", "sdk=True", "ctx.technas", "TECHNAS_SECRET", "--no-key",
                 "technas_secrets_list", "reply_with_function(bot)", "3.13",
                 "TECHNAS_NO_UPDATE_CHECK", "PIP_CONFIG_FILE=/dev/null technas deploy"):
        assert word in text, f"{name}: {word} is missing"
    for limit in ("5 000", "5,000"), ("10 Mo", "10 MB"), ("50 Mo", "50 MB"), ("1 à 30", "1 to 30"):
        assert any(written in text for written in limit), f"{name}: the limit {limit} is missing"
    # Hosted bots are open to every account: nothing says a pilot one must ask to join.
    assert "not in the pilot" not in text and "pas encore dans le pilote" not in text
    # A public repository: no em dash, and the infrastructure behind is nobody's business.
    assert "\u2014" not in text
    assert [w for w in ("AWS", "Lambda", "Amazon") if w in text] == []
