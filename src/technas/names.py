"""The names Technas gives to its models and voices. Write these, never a provider's identifier.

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

__all__ = ["Model", "Voice"]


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
    #: The voice of the calls: record a call menu (``Menu(audio=…)``) that sounds like the rest of the call.
    MARIN = "marin"
    CEDAR = "cedar"
    CALL = "marin"


class ImageProvider(str, Enum):
    """The image providers of ``t.images``. Only FLUX today (on Technas' own graphics card, open by default);
    the others will be added here, off by default until your environment opens them in the Technas Console."""

    FLUX = "flux"
