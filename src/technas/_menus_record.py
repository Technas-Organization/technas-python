"""``technas menus record``: the menus of ``bot.menu(…)`` said once by a voice, checked, and kept as files.

Each recording is listened to again (transcribed) and compared with the words: the same digits in the same order, the
same end, nearly the same letters. An unfaithful one is made again, three times at most, then everything stops: a caller
must never hear a wrong key. What is done is kept, so the command can be run again.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Sequence, Tuple

from .bot import _STAR
from .functions import FunctionsError
from .menus import Recordings

MANNER = "A calm and warm voice, never in a hurry, breathing between the sentences."
TRIES = 3
_CLOSE, _END = 0.93, 0.8
_DIGITS = {word: str(n) for n, words in enumerate((
    "zero cero null", "un une one ein eine eins uno una", "deux two zwei dos", "trois three drei tres",
    "quatre four vier cuatro", "cinq five funf cinco", "six sechs seis", "sept seven sieben siete",
    "huit eight acht ocho", "neuf nine neun nueve")) for word in words.split()}


def _flat(text: str, language: str) -> str:
    text = text.replace("*", f" {_STAR.get(language, 'star')} ")
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(letter for letter in plain if not unicodedata.combining(letter))
    return "".join(_DIGITS.get(word, word) for word in re.findall(r"\d+|[^\W\d_]+", plain))


def faithful(words: str, heard: str, language: str) -> bool:
    """Whether ``heard`` says ``words``: close enough, the same digits in order, and the same end."""
    one, other = _flat(words, language), _flat(heard, language)
    return (difflib.SequenceMatcher(None, one, other, autojunk=False).ratio() >= _CLOSE
            and re.findall(r"\d", one) == re.findall(r"\d", other)
            and difflib.SequenceMatcher(None, one[-20:], other[-20:], autojunk=False).ratio() >= _END)


def _write(path: Path, data: bytes) -> None:
    waiting = path.with_name(path.name + ".part")
    waiting.write_bytes(data)
    os.replace(waiting, path)


def record(sentences: Sequence[Tuple[str, str]], speech: Any, *, registry: Path, out: Path, base_url: str, voice: str,
           max_credits: int, tell: Callable[[str], None]) -> Dict[str, Any]:
    """Record what is missing of ``sentences`` ((language, words)), and write ``registry`` after each file."""
    known: Mapping[str, Any] = {}
    if registry.is_file():
        try:
            known = json.loads(registry.read_text(encoding="utf-8"))
        except ValueError:
            raise FunctionsError("invalid_request", f"{registry} is not valid JSON: remove it to record again") from None
    same_voice = known.get("voice") == voice
    kept = dict(known.get("files") or {}) if same_voice else {}
    wanted = {Recordings.name_of(words): (language, words) for language, words in sentences}
    files = {name: file for name, file in kept.items() if name in wanted and (out / file).is_file()}
    missing = [name for name in wanted if name not in files]
    spent, made = 0, []
    out.mkdir(parents=True, exist_ok=True)

    def save() -> None:
        _write(registry, (json.dumps({"base_url": base_url, "voice": voice, "files": dict(sorted(files.items()))},
                                     indent=1) + "\n").encode("utf-8"))

    save()
    for name in missing:
        language, words = wanted[name]
        for attempt in range(1, TRIES + 1):
            if spent >= max_credits:
                raise FunctionsError("invalid_request", f"{spent} AI credits spent, --max-credits {max_credits}: "
                                                        f"{len(made)} menu(s) recorded and kept. Run it again to go on")
            said = speech.synthesize(words, voice=voice, format="mp3", language=language, instructions=MANNER)
            heard = speech.transcribe(said.audio, filename="menu.mp3", content_type="audio/mpeg", language=language)
            spent += int(said.credits_charged or 0) + int(heard.credits_charged or 0)
            if faithful(words, heard.text, language):
                break
            tell(f"not faithful, try {attempt} of {TRIES}\n  wanted: {words}\n  heard:  {heard.text}")
        else:
            raise FunctionsError("invalid_request", f"the voice does not say this menu faithfully after {TRIES} tries: "
                                                    f"« {words[:80]} ». Change a word, or the voice (--voice)")
        file = f"menu-{language}-{name}-{re.sub(r'[^a-z0-9]+', '', voice.lower())}.mp3"
        _write(out / file, said.audio)
        files[name] = file
        made.append(file)
        save()
        tell(f"recorded {file}")
    return {"recorded": made, "already": len(wanted) - len(made), "credits": spent, "files": len(files)}


def missing(sentences: Sequence[Tuple[str, str]], registry: Path, out: Path, voice: str) -> List[Tuple[str, str]]:
    """What ``record`` would record."""
    try:
        known = json.loads(registry.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        known = {}
    files = known.get("files") or {} if known.get("voice") == voice else {}
    return [(language, words) for language, words in sentences
            if not (Recordings.name_of(words) in files and (out / files[Recordings.name_of(words)]).is_file())]
