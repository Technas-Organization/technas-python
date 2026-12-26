"""What changes when the same reply leaves on Instagram, Messenger, Telegram or Technas Chat instead of WhatsApp.

The bot is written once. Technas renders each reply for the channel of the person; what the channel does not have
is replaced, never dropped in silence. ``turn.fallbacks`` (after ``bot.test_message(…, channel=Channel.INSTAGRAM)``)
and ``technas run . --message "…" --channel instagram`` list these replacements before anyone sees them.

One sheet per channel (``channel_sheets.json``, the very file Technas reads when it sends) says what the channel
takes: the size of a text, buttons, lists, captions, quotes, documents. ``SHEETS`` is that file; nothing about a
channel is written anywhere else in this module.

This module is read on your machine only: it does not travel with the bot.
"""

import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Tuple

__all__ = ["fallbacks", "SHEETS", "MAX_BUTTON_BODY", "MAX_INSTAGRAM_BYTES", "MAX_MESSENGER_TEXT"]

#: What each written channel takes, by its name (``"whatsapp"``, ``"instagram"``, ``"messenger"``, ``"telegram"``,
#: ``"technas_chat"``).
SHEETS: Dict[str, Dict[str, Any]] = json.loads(
    Path(__file__).with_name("channel_sheets.json").read_text(encoding="utf-8"))["canaux"]

#: The text above the buttons, on Instagram and Messenger (a title of 20 characters at most fits everywhere).
MAX_BUTTON_BODY: int = SHEETS["instagram"]["boutons"]["corps"]
#: One message: Instagram counts bytes (an accented letter is two), Messenger characters. Longer: several messages.
MAX_INSTAGRAM_BYTES: int = SHEETS["instagram"]["texte"]["max"]
MAX_MESSENGER_TEXT: int = SHEETS["messenger"]["texte"]["max"]
_MARK = re.compile(r"(?<!\w)([*_~])(?=\S)([^\n]+?)(?<=\S)\1(?!\w)")
_ADDRESS = re.compile(r"https?://\S+")
#: How a sheet counts a text (``texte.unite``), and the word for it. Telegram counts an emoji as two.
_MEASURES: Dict[str, Tuple[Callable[[str], int], str]] = {
    "octets": (lambda text: len(text.encode("utf-8")), "bytes"),
    "signes": (len, "characters"),
    "utf16": (lambda text: len(text.encode("utf-16-le")) // 2, "characters"),
}


def _text(action: Mapping[str, Any], key: str = "texte") -> str:
    return str(action.get(key) or "")


def fallbacks(wire: Mapping[str, Any], channel: Any) -> Tuple[str, ...]:
    """What Technas replaces when it sends the answer ``wire`` (``turn.wire``) on ``channel``, one sentence each.
    Empty on WhatsApp, and when the reply leaves as written."""
    where = str(getattr(channel, "value", channel))
    sheet = SHEETS.get(where)
    if sheet is None or where == "whatsapp":
        return ()
    name = sheet["nom"]
    measure, unit = _MEASURES[sheet["texte"]["unite"]]
    said: List[str] = []

    def say(sentence: str) -> None:
        if sentence not in said:
            said.append(sentence)

    actions = [a for a in (wire.get("actions") or []) if isinstance(a, Mapping)]
    for action in actions:
        kind = action.get("type")
        written = [_text(action), _text(action, "legende")]
        if sheet["marques"] == "retirees" and any(_MARK.search(_ADDRESS.sub(" ", text)) for text in written):
            say(f"{name} has no bold or italic: the marks *, _ and ~ are removed.")
        for text in written:
            if measure(text) > sheet["texte"]["max"]:
                say(f"{name} takes {sheet['texte']['max']:,} {unit} a message: the text leaves in several messages, "
                    "cut between paragraphs.")
        if kind == "choix":
            options = [o for o in (action.get("options") or []) if isinstance(o, Mapping)]
            if len(options) > sheet["boutons"]["max"]:
                if sheet["liste"]["mode"] == "reponses_rapides":
                    say(f"{name} has no list: the {len(options)} choices are quick replies"
                        + (f", also written in the text ({name} on a computer does not show quick replies)."
                           if sheet["liste"]["ecrire_les_choix"] else "."))
                elif sheet["liste"]["mode"] == "boutons":
                    say(f"{name} has no list: the {len(options)} choices are buttons under the message, one a line.")
            elif sheet["liste"]["mode"] == "reponses_rapides" and len(_text(action)) > sheet["boutons"]["corps"]:
                say(f"{name} takes {sheet['boutons']['corps']} characters above buttons: the choices are quick replies.")
        elif kind == "lien" and len(_text(action)) > sheet["lien"]["corps"]:
            say(f"{name} takes {sheet['lien']['corps']:,} characters above a link button: the start of the text leaves "
                "before, in a message of its own.")
        elif kind in ("media", "carte"):
            caption = _text(action, "legende")
            if caption and sheet["legende"]["mode"] == "a_part":
                say(f"{name} has no caption: it is a message of its own, right after the file.")
            elif caption and measure(caption) > sheet["legende"]["max"]:
                say(f"{name} takes {sheet['legende']['max']:,} {unit} in a caption: a longer one is a message of its "
                    "own, right after the file.")
            address = _text(action, "url").split("?", 1)[0].lower()
            if (kind == "media" and action.get("genre") == "document" and sheet["documents"] == "pdf"
                    and not address.endswith(".pdf")):
                say(f"{name} only takes PDF documents: the address of the file is written in a text.")
            if kind == "media" and action.get("genre") == "sticker" and sheet["stickers"] == "image":
                say(f"{name} has no sticker of your own: the file leaves as an image, or as its address when {name} "
                    "does not take it.")
    if wire.get("citer") and not sheet["citation"]:
        say(f"{name} cannot quote a message: the reply leaves without the quote.")
    if wire.get("suivre") and not sheet["accuses"]:
        say(f"{name} sends no status: @bot.on_status is not called for this reply.")
    return tuple(said)
