"""The README follows the code: a product or a method added to the package and left out of the
README (English and French) fails here. Jonas, 13/12/2026: the README still showed payments and
accounts only, two versions after WhatsApp, AI and voice had shipped."""

from __future__ import annotations

from pathlib import Path

import pytest

import technas
from technas import Technas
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


def test_the_guard_sees_the_five_products():
    assert PRODUCTS == ["accounts", "llm", "pay", "speech", "whatsapp"]
    assert "chat" in _public(Llm) and "synthesize" in _public(Speech)


@pytest.mark.parametrize("readme", READMES)
def test_every_product_is_in_the_first_example_and_in_the_table(readme):
    text, _, first_example = _parts(readme)
    table = [line for line in text.splitlines() if line.startswith("| `")]
    missing = [p for p in PRODUCTS if f"t.{p}." not in first_example]
    assert not missing, f"{readme}: the first example does not use {missing}"
    missing = [p for p in PRODUCTS if not any(line.startswith(f"| `t.{p}") for line in table)]
    assert not missing, f"{readme}: no row of the contents table for {missing}"


@pytest.mark.parametrize("readme", READMES)
def test_every_method_of_llm_and_speech_and_every_exported_name_is_documented(readme):
    text, _, _ = _parts(readme)
    table = "\n".join(line for line in text.splitlines() if line.startswith("| `t."))
    rows = {p: next(line for line in table.splitlines() if line.startswith(f"| `t.{p}`")) for p in ("llm", "speech")}
    missing = [f"llm.{m}" for m in _public(Llm) if f"`{m}`" not in rows["llm"]]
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
