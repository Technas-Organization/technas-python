"""A choice TYPED is read as a choice PICKED, without AI: the rule Technas applies on WhatsApp, played here too.

The bot offered buttons or a list (« Changer de langue »). The person writes « changer de langue », « changer
langue » or « Changer de lange » instead of tapping it. On WhatsApp, Technas compares that text with the titles it
just sent, by plain string comparison, and when one option is clearly meant the bot receives the TAP on it: the
same ``message.choice``, the title as ``message.text``, and what was written in ``message.choice_typed``. Otherwise
the text arrives as it is. ``technas chat`` and ``bot.test_message(…, after=turn)`` play the same rule, so what you
see here is what the person gets.

Never matched: a question asked with ``Reply.choices(…, free_text=True)`` (a conversation, a dictation); a long
text (a sentence is not a pick); a negation that is not in the title; two options as close as each other (no guess);
and a choice about a payment or a purchase (its id or title says so) unless its title is written exactly.

The rule is a copy of the one in the Technas hub: same steps, same thresholds, same table of cases
(``tests/typed_choice_cases.json``, copied as it is).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import List, Optional, Sequence, Tuple

#: Beyond this many words the text is a sentence, not a pick: nothing is matched.
MAX_WORDS = 10
#: Words MORE than the title, when the title is inside the text (« je veux changer de langue »).
MAX_EXTRA_WORDS = 4
#: For a short one-word title (« Oui », « OK »): one word more at most (« oui merci »).
MAX_EXTRA_WORDS_SHORT = 1
#: A "short" title: one word of 4 letters at most. Never matched by likeness (« ou », « nom »).
SHORT_TITLE = 4
#: Likeness (``difflib.SequenceMatcher.ratio``, 0 to 1) from which a text is taken for a title.
THRESHOLD = 0.87
#: The same when the person QUOTES the message of the options (swipe to reply): one typo more.
THRESHOLD_QUOTED = 0.8
#: The lead the best option needs over the second one. Closer than that: no guess.
GAP = 0.08

_SMALL_WORDS = frozenset(
    "de du des d la le les l un une a au aux en et ou the to of an my mon ma mes ton ta tes son sa ses".split())
_NEGATIONS = frozenset("ne n pas non jamais aucun aucune not no dont never nicht kein keine".split())
_PAYMENT = re.compile(r"\b(?:pay(?!s\b)|paie|achat|achet|buy|purchase|checkout|commande|recharg|abonn|subscri|"
                      r"credit|pack|paquet|caisse|tarif|prix|kauf|zahl|bezahl)")
#: « 2 · Sobre noir », « 2) … », « 2 - … », « 3️⃣ … »: a NUMBERED title, read on its own (a list may end with an
#: option without a number, « Autres styles »).
_NUMBER = re.compile(r"^\s*(\d{1,2})(?:\ufe0f?\u20e3|\s*[.):·•\-–—])\s*")
#: « A) went »: a LETTERED list, only when all its titles are, in order (otherwise « A » is a word).
_LETTER = re.compile(r"^\s*([A-Za-z])\s*[.):\-–—]\s*")
_MARK_TYPED = re.compile(
    r"^(?:(?:option|choix|numero|num|no|n|le|la|style|reponse|answer|nummer)\s+)?(\d{1,2}|[a-z])$")


def normalize(text: str) -> str:
    """Lowercase, no accents, no punctuation nor emoji, spaces squeezed."""
    flat = unicodedata.normalize("NFKD", text or "")
    flat = "".join(c for c in flat if not unicodedata.combining(c) and unicodedata.category(c) not in ("Mn", "Me"))
    flat = flat.lower().replace("œ", "oe").replace("æ", "ae").replace("ß", "ss")
    return " ".join(re.sub(r"[^0-9a-z]+", " ", flat).split())


def _core(words: Sequence[str]) -> Tuple[str, ...]:
    rest = tuple(w for w in words if w not in _SMALL_WORDS)
    return rest or tuple(words)


def _contains(words: Sequence[str], run: Sequence[str]) -> bool:
    n = len(run)
    return n > 0 and any(tuple(words[i:i + n]) == tuple(run) for i in range(len(words) - n + 1))


@dataclass(frozen=True)
class Option:
    id: str
    title: str


@dataclass(frozen=True)
class Matched:
    option: Option
    #: ``equal``, ``mark``, ``inside``, ``start`` or ``close``: how the text was matched.
    how: str


def _payment(option: Option) -> bool:
    return bool(_PAYMENT.search(normalize(option.id)) or _PAYMENT.search(normalize(option.title)))


def _number(option: Option) -> Optional[int]:
    m = _NUMBER.match(option.title)
    return int(m.group(1)) if m else None


def _letters(options: Sequence[Option]) -> Optional[List[str]]:
    seen = []
    for o in options:
        m = _LETTER.match(o.title)
        if not m:
            return None
        seen.append(m.group(1).lower())
    return seen if seen == [chr(ord("a") + i) for i in range(len(seen))] else None


def match(text: str, options: Sequence[Option], *, quoted: bool = False) -> Optional[Matched]:
    """The option ``text`` designates, or ``None`` (nothing, or two possible options)."""
    words = tuple(normalize(text).split())
    if not words or not options or len(words) > MAX_WORDS:
        return None
    letters = _letters(options)
    cards = []
    for o in options:
        title = _NUMBER.sub("", o.title, count=1)          # « sobre noir » is « 2 · Sobre noir »
        if letters is not None:
            title = _LETTER.sub("", title, count=1)
        t = tuple(normalize(title).split())
        if t:
            cards.append((o, t, _payment(o)))
    if not cards:
        return None
    phrase = " ".join(words)

    equal = {o.id: o for o, t, pay in cards if phrase == " ".join(t) or (not pay and _core(words) == _core(t))}
    if len(equal) == 1:
        return Matched(next(iter(equal.values())), "equal")
    if len(equal) > 1:
        return None

    # A number alone is the ONE title that opens with that exact number (« 1 » is neither « 10 » nor « 12 »); two
    # titles with it, or a payment: nothing. A letter only in a lettered list.
    m = _MARK_TYPED.match(phrase)
    if m:
        mark = m.group(1)
        if mark.isdigit():
            numbered = [o for o in options if _number(o) is not None]
            if numbered:
                carriers = [o for o in numbered if _number(o) == int(mark)]
                return Matched(carriers[0], "mark") if len(carriers) == 1 and not _payment(carriers[0]) else None
        elif letters is not None and mark in letters:
            picked = options[letters.index(mark)]
            return None if _payment(picked) else Matched(picked, "mark")

    def denies(t) -> bool:
        return any(w in _NEGATIONS and w not in t for w in words)

    inside = []
    for o, t, pay in cards:
        if pay:
            continue
        short = len(t) == 1 and len(t[0]) <= SHORT_TITLE
        if (_contains(words, t) or _contains(_core(words), _core(t))) and \
                len(words) - len(t) <= (MAX_EXTRA_WORDS_SHORT if short else MAX_EXTRA_WORDS):
            inside.append((o, t))
    inside = [(o, t) for o, t in inside if not any(len(t2) > len(t) and _contains(t2, t) for _, t2 in inside)]
    if len(inside) == 1 and not denies(inside[0][1]):
        return Matched(inside[0][0], "inside")
    if inside:
        return None

    starts = []
    for o, t, pay in cards:
        c, ct = _core(words), _core(t)
        if not pay and not denies(t) and len(c) < len(ct) and c[0] == ct[0] and set(c) <= set(ct):
            starts.append(o)
    if len(starts) == 1:
        return Matched(starts[0], "start")
    if len(starts) > 1:
        return None

    scores = []
    for o, t, pay in cards:
        if pay or denies(t) or (len(t) == 1 and len(t[0]) <= SHORT_TITLE):
            scores.append((0.0, o))
            continue
        title = " ".join(t)
        score = max(SequenceMatcher(None, phrase, title).ratio(),
                    SequenceMatcher(None, " ".join(_core(words)), " ".join(_core(t))).ratio())
        for n in {len(t) - 1, len(t), len(t) + 1}:
            if 0 < n < len(words) and len(words) - n <= MAX_EXTRA_WORDS:
                for i in range(len(words) - n + 1):
                    score = max(score, SequenceMatcher(None, " ".join(words[i:i + n]), title).ratio())
        scores.append((score, o))
    scores.sort(key=lambda x: x[0], reverse=True)
    best, option = scores[0]
    second = scores[1][0] if len(scores) > 1 else 0.0
    if best >= (THRESHOLD_QUOTED if quoted else THRESHOLD) and best - second >= GAP:
        return Matched(option, "close")
    return None
