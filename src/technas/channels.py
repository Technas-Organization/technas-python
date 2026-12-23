"""What changes when the same reply leaves on Instagram or Messenger instead of WhatsApp.

The bot is written once. Technas renders each reply for the channel of the person; what the channel does not have
is replaced, never dropped in silence. ``turn.fallbacks`` (after ``bot.test_message(…, channel=Channel.INSTAGRAM)``)
and ``technas run . --message "…" --channel instagram`` list these replacements before anyone sees them.

This module is read on your machine only: it does not travel with the bot.
"""

import re
from typing import Any, List, Mapping, Tuple

__all__ = ["fallbacks", "MAX_BUTTON_BODY", "MAX_INSTAGRAM_BYTES", "MAX_MESSENGER_TEXT"]

#: The text above the buttons, on Instagram and Messenger (a title of 20 characters at most fits everywhere).
MAX_BUTTON_BODY = 640
#: One message: Instagram counts bytes (an accented letter is two), Messenger characters. Longer: several messages.
MAX_INSTAGRAM_BYTES, MAX_MESSENGER_TEXT = 1000, 2000
_BUTTONS = 3
_MARK = re.compile(r"(?<!\w)([*_~])(?=\S)([^\n]+?)(?<=\S)\1(?!\w)")
_ADDRESS = re.compile(r"https?://\S+")
_NAMES = {"instagram": "Instagram", "messenger": "Messenger"}


def _text(action: Mapping[str, Any], key: str = "texte") -> str:
    return str(action.get(key) or "")


def fallbacks(wire: Mapping[str, Any], channel: Any) -> Tuple[str, ...]:
    """What Technas replaces when it sends the answer ``wire`` (``turn.wire``) on ``channel``, one sentence each.
    Empty on WhatsApp, and when the reply leaves as written."""
    where = str(getattr(channel, "value", channel))
    name = _NAMES.get(where)
    if name is None:
        return ()
    said: List[str] = []

    def say(sentence: str) -> None:
        if sentence not in said:
            said.append(sentence)

    actions = [a for a in (wire.get("actions") or []) if isinstance(a, Mapping)]
    for action in actions:
        kind = action.get("type")
        written = [_text(action), _text(action, "legende")]
        if any(_MARK.search(_ADDRESS.sub(" ", text)) for text in written):
            say(f"{name} has no bold or italic: the marks *, _ and ~ are removed.")
        for text in written:
            size = len(text.encode("utf-8")) if where == "instagram" else len(text)
            if size > (MAX_INSTAGRAM_BYTES if where == "instagram" else MAX_MESSENGER_TEXT):
                limit = f"{MAX_INSTAGRAM_BYTES:,} bytes" if where == "instagram" else f"{MAX_MESSENGER_TEXT:,} characters"
                say(f"{name} takes {limit} a message: the text leaves in several messages, cut between paragraphs.")
        if kind == "choix":
            options = [o for o in (action.get("options") or []) if isinstance(o, Mapping)]
            if len(options) > _BUTTONS:
                say(f"{name} has no list: the {len(options)} choices are quick replies"
                    + (", also written in the text (Instagram on a computer does not show quick replies)."
                       if where == "instagram" else "."))
            elif len(_text(action)) > MAX_BUTTON_BODY:
                say(f"{name} takes {MAX_BUTTON_BODY} characters above buttons: the choices are quick replies.")
        elif kind == "lien" and len(_text(action)) > MAX_BUTTON_BODY:
            say(f"{name} takes {MAX_BUTTON_BODY} characters above a link button: the start of the text leaves before, "
                "in a message of its own.")
        elif kind in ("media", "carte"):
            if _text(action, "legende"):
                say(f"{name} has no caption: it is a message of its own, right after the file.")
            address = _text(action, "url").split("?", 1)[0].lower()
            if kind == "media" and action.get("genre") == "document" and where == "instagram" and not address.endswith(".pdf"):
                say("Instagram only takes PDF documents: the address of the file is written in a text.")
    if wire.get("citer") and where == "messenger":
        say("Messenger cannot quote a message: the reply leaves without the quote.")
    if wire.get("suivre"):
        say(f"{name} sends no status: @bot.on_status is not called for this reply.")
    return tuple(said)
