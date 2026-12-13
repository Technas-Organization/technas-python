"""The names Technas gives to its models, its voices and the keys of a phone keypad. Write these,
never a provider's identifier.

    from technas import Model, Voice
    t.llm.chat(model=Model.BALANCED, messages=[...])
    t.speech.synthesize("Bonjour", voice=Voice.NINA)

A name is resolved by Technas: the model behind it can change without a change in your code, and the
price in AI credits belongs to the name (``t.llm.catalog()`` gives it). Leave ``model`` or ``voice``
out and Technas uses its default (``Model.FAST``, ``Voice.ALBA``). The plain string works too:
``model="technas-fast"``.
"""

from __future__ import annotations

from enum import Enum

__all__ = ["Model", "Voice", "Key"]


class _Name(str, Enum):
    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class Model(_Name):
    """A text model of ``t.llm``."""

    #: Short answers, classification, extraction: the quickest and the cheapest. The default.
    FAST = "technas-fast"
    #: Writing, summaries, conversations that need judgement.
    BALANCED = "technas-balanced"
    #: Hard reasoning and long, careful work. The most credits.
    EXPERT = "technas-expert"


class Voice(_Name):
    """A voice of ``t.speech`` (``synthesize`` and voice to voice)."""

    ALBA = "alba"  # the default
    ELIOTT = "eliott"
    FLORE = "flore"
    NINA = "nina"
    OSCAR = "oscar"
    SOPHIE = "sophie"


class Key(_Name):
    """A key of the phone keypad a caller can press during a WhatsApp call (``t.whatsapp.calls``).

    The value is the sign itself: ``Key.ONE == "1"``, ``Key.STAR == "*"``, ``Key.HASH == "#"``.
    There are twelve, and no other (``A`` to ``D`` exist on no phone keypad).
    """

    ZERO = "0"
    ONE = "1"
    TWO = "2"
    THREE = "3"
    FOUR = "4"
    FIVE = "5"
    SIX = "6"
    SEVEN = "7"
    EIGHT = "8"
    NINE = "9"
    STAR = "*"
    HASH = "#"
