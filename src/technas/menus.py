"""``technas.menus``: a menu with sub-menus, declared ONCE, for writing and for calls. You write what each choice does.

    from technas.bot import Bot
    from technas.menus import MenuTree, Option

    bot = Bot("boutique", language="fr")

    def opening_hours(pick, ctx):
        return "Nous ouvrons de 8 h à 18 h."

    def order(pick, ctx):
        return f"Votre commande {pick.option.value} part demain."

    bot.menu(MenuTree("Que voulez-vous faire ?",
        Option("Nos horaires", opening_hours),
        Option("Mes commandes", MenuTree("Quelle commande ?",
            Option("La dernière", order, value="42", after_silence=5),
            Option("La précédente", order, value="41"))),
        welcome="Bienvenue à la boutique."), calls=True)

In writing, each menu is a question with buttons, or a list beyond 3 choices, on every channel of the bot; a
sub-menu has a "Menu précédent" button. On a call, the voice reads « Pour nos horaires, faites le 1. », announces the
choice as soon as the key is pressed, reads the menu again on ``*``, goes back on ``0``, stops reading as soon as a key
is pressed, and says goodbye when nobody answers. Every one of these is a setting: ``CallSettings``.

A function receives the ``Pick`` (and the ``Context`` if it wants it) and returns:

- a ``str``: said on a call, sent in writing, with the way back to the menu after it;
- ``None``: the same menu again;
- a ``MenuTree`` of this menu: that menu, now (``TREE.after("Test fini : 8 sur 10.")`` says a sentence first);
- a ``Reply`` (in writing) or a ``Say`` (on a call, ``pick.on_call``): exactly that, and the menu lets go.

This module uses the standard library only: it travels with the bot.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import (TYPE_CHECKING, Any, Callable, Dict, Iterable, Iterator, List, Mapping, NamedTuple, Optional, Tuple,
                    Union)

from . import bot as _bot
from .bot import (BotError, CallKeys, Choice, Context, Language, Menu, MenuChoice, MenuPhrases, Message, Reply, ReplyError,
                  Say)

if TYPE_CHECKING:
    from .bot import Bot

__all__ = ["MenuTree", "Option", "Pick", "CallSettings", "Recordings", "MAX_OPTIONS", "MAX_DEPTH"]

#: A menu holds this many options: the keys 1 to 9 of a call. In writing, the way back is the tenth line of the list.
MAX_OPTIONS = 9
#: Menus inside menus, the first one included.
MAX_DEPTH = 6

#: A text, or one text per language: ``{Language.FR: "Nos horaires", Language.EN: "Opening hours"}``.
Words = Union[str, Mapping[Any, str]]

_STATE = "_menu"
_ID = re.compile(r"menu_[0-9a-f]{12}")


def _code(language: Any) -> str:
    return str(getattr(language, "value", language) or "")[:2].lower()


def _words(value: Any, what: str) -> Any:
    """A text checked once: a ``str``, or a dict ``{"fr": "…"}``."""
    if isinstance(value, str) and value.strip():
        return value
    if isinstance(value, Mapping) and value and all(isinstance(text, str) and text.strip() for text in value.values()):
        return {_code(language): text for language, text in value.items()}
    raise BotError(f"{what} is a text, or one text per language: {{Language.FR: \"…\", Language.EN: \"…\"}} "
                   f"(got {value!r}).")


def _in(value: Any, language: str, default: str) -> str:
    """The text in this language, else in the language of the bot, else the first one written."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value.get(language) or value.get(default) or next(iter(value.values())))


def _slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "_", plain).strip("_")[:40]
    return slug or "o" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


@dataclass(frozen=True)
class Option:
    """One choice of a ``MenuTree``: what it is called, and where it leads.

        Option("Nos horaires", opening_hours)                       # your function
        Option("Mes commandes", MenuTree("Laquelle ?", …))          # a sub-menu
        Option("Facile", play, value=Level.EASY, after_silence=4)   # chosen by itself after 4 s of silence, on a call
    """

    #: Its title, on the button: 20 characters at most. One text, or one per language.
    title: Words
    #: Your function, ``def opening_hours(pick, ctx)`` (``ctx`` if you want it), or a ``MenuTree``: a sub-menu.
    leads_to: Any
    #: How the voice reads it, when the title is too short for that: ``"le test de niveau"``. One text, or one per language.
    said: Optional[Words] = None
    #: More words the caller may SAY for it, with ``CallSettings(spoken=True)``: a tuple, or one tuple per language.
    words: Any = ()
    #: Anything of yours, back in ``pick.option.value``: one function then serves several options.
    value: Any = None
    #: Its key on a call, ``"1"`` to ``"9"``. ``None``: its place in the menu.
    key: Optional[str] = None
    #: On a call, chosen by itself after this many seconds without an answer (3 to 120). One option per menu.
    after_silence: Optional[int] = None
    #: Its name, stable from one version to the next: the old buttons of a chat keep working when you change the title.
    #: ``None``: made from the title.
    id: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "title", _words(self.title, "Option(title)"))
        first = self.title if isinstance(self.title, str) else next(iter(self.title.values()))
        if not isinstance(self.leads_to, MenuTree) and not callable(self.leads_to):
            raise BotError(f"Option({first!r}, …) leads to a function of yours, or to a MenuTree (a sub-menu): "
                           f"Option({first!r}, my_function), without parentheses after its name.")
        if self.said is not None:
            object.__setattr__(self, "said", _words(self.said, f"Option({first!r}, said=…)"))
        if isinstance(self.words, str):
            raise BotError(f"Option({first!r}, words=…) is a tuple of words: words=({self.words!r},).")
        object.__setattr__(self, "words", {_code(k): tuple(v) for k, v in self.words.items()}
                           if isinstance(self.words, Mapping) else tuple(self.words or ()))
        if self.key is not None and str(self.key) not in tuple("123456789"):
            raise BotError(f"Option({first!r}, key={self.key!r}): a key from \"1\" to \"9\". 0 and * go back and read again.")
        object.__setattr__(self, "key", None if self.key is None else str(self.key))
        wait = self.after_silence
        if wait is not None and (isinstance(wait, bool) or not isinstance(wait, int)
                                 or not _bot.MIN_MENU_SILENCE <= wait <= _bot.MAX_MENU_SILENCE):
            raise BotError(f"Option({first!r}, after_silence={wait!r}): whole seconds, from {_bot.MIN_MENU_SILENCE} to "
                           f"{_bot.MAX_MENU_SILENCE}.")
        if self.id is not None and not (isinstance(self.id, str) and re.fullmatch(r"[a-z0-9_]{1,40}", self.id)):
            raise BotError(f"Option({first!r}, id={self.id!r}): 1 to 40 lowercase letters, digits or underscores.")
        if self.id is None:
            object.__setattr__(self, "id", _slug(first))


Options = Callable[..., Iterable[Option]]


class MenuTree:
    """A menu: a question and its options, each leading to a function of yours or to another ``MenuTree``.

        MenuTree("Que voulez-vous faire ?", Option("Nos horaires", opening_hours), Option("Mes commandes", ORDERS),
                 welcome="Bienvenue à la boutique.")

    ``text``: the question, read before the options. ``welcome``: said or written before it when the person arrives,
    not when they come back; first menu only. ``options=themes``, instead of the options: a function
    ``themes(ctx)`` that returns the list for THIS person. It is called again to understand the answer, so it only
    reads, and gives the same list to the same person.

    Declare it with ``bot.menu(TREE)``. ``return TREE`` from any handler opens it.
    """

    __slots__ = ("text", "options", "build", "welcome")

    def __init__(self, text: Words, *options: Option, welcome: Optional[Words] = None,
                 build: Optional[Options] = None, **given: Any) -> None:
        build = given.pop("options", build)
        if given:
            raise BotError(f"MenuTree(…) does not know {next(iter(given))!r}: text, the options, welcome and options=.")
        self.text: Any = _words(text, "MenuTree(text)")
        self.welcome: Any = None if welcome is None else _words(welcome, "MenuTree(welcome=…)")
        if (build is None) == (not options):
            raise BotError("A MenuTree has its options one after the other, MenuTree(\"…\", Option(…), Option(…)), or "
                           "options=a_function that returns them: one of the two.")
        if build is not None and not callable(build):
            raise BotError("MenuTree(options=…) is a function: def themes(ctx): return [Option(…), …].")
        self.build = build
        self.options: Tuple[Option, ...] = _checked(options) if build is None else ()

    def after(self, sentence: str) -> "_Opening":
        """This menu, after a sentence: ``return TREE.after("Test fini : 8 sur 10.")``."""
        return _Opening(self, _words(sentence, "MenuTree.after(sentence)"))

    def __repr__(self) -> str:
        inside = "options=…" if self.build else ", ".join(repr(option.id) for option in self.options)
        return f"MenuTree({self.text!r}, {inside})"


def _checked(options: Iterable[Any]) -> Tuple[Option, ...]:
    options = tuple(options)
    if any(not isinstance(option, Option) for option in options):
        raise BotError("The options of a MenuTree are Option objects: MenuTree(\"…\", Option(\"Nos horaires\", "
                       "opening_hours)).")
    if not options:
        raise BotError("A MenuTree needs at least one option, and this one has none. When options=… finds nothing to offer, "
                       "return one Option that says so, e.g. [Option(\"Tell me when\", notify)].")
    if len(options) > MAX_OPTIONS:
        raise BotError(f"A MenuTree has 1 to {MAX_OPTIONS} options (the keys of a phone); this one has {len(options)}. "
                       "Put some of them in a sub-menu.")
    for name in ("id", "key"):
        given = [getattr(option, name) for option in options if getattr(option, name) is not None]
        twice = next((one for one in given if given.count(one) > 1), None)
        if twice is not None:
            raise BotError(f"Two options of a MenuTree have the {name} {twice!r}: give each its own.")
    if sum(option.after_silence is not None for option in options) > 1:
        raise BotError("One option at most is chosen by itself: keep one after_silence in this MenuTree.")
    return options


class _Opening(NamedTuple):
    tree: MenuTree
    before: Any


@dataclass(frozen=True)
class Pick:
    """What the person chose: what your function receives."""

    #: The option chosen: ``.value``, ``.id``.
    option: Option
    #: The options that led there, from the first menu to this one (included).
    path: Tuple[Option, ...] = ()
    #: The language the menu speaks to this person: ``"fr"``.
    language: str = "fr"
    #: The person: a phone number, or an id on Instagram, Messenger and Telegram.
    sender: str = ""
    #: The message, in writing. ``None`` on a call.
    message: Optional[Message] = None
    #: The key pressed, on a call. ``None`` in writing.
    entry: Optional[CallKeys] = None

    @property
    def on_call(self) -> bool:
        """True on a call: return a ``Say`` there for more than a sentence, a ``Reply`` in writing."""
        return self.entry is not None

    @property
    def spoken(self) -> bool:
        """True when the caller SAID the choice."""
        return self.entry is not None and self.entry.spoken

    @property
    def silent(self) -> bool:
        """True when nobody answered and ``after_silence`` made the choice."""
        return self.entry is not None and self.entry.silent


class Recordings:
    """The menus recorded once, played as they are on a call: no AI is spent to read them.

        bot.menu(TREE, calls=CallSettings(recordings=Recordings.load(Path(__file__).with_name("menus.json"))))

    ``technas menus record`` makes the files and ``menus.json``. A recording is found by the exact words of the menu:
    change a word, and the voice reads that menu itself until you record again. Never the old words by mistake.
    """

    __slots__ = ("base_url", "voice", "files")

    def __init__(self, base_url: str = "", files: Optional[Mapping[str, str]] = None, voice: str = "") -> None:
        self.base_url = str(base_url or "").rstrip("/")
        self.voice = str(voice or "")
        self.files: Dict[str, str] = dict(files or {})
        if self.files and not self.base_url.startswith("https://"):
            raise BotError("Recordings(base_url=…) is the public https address of the folder that holds the files.")

    @classmethod
    def load(cls, path: Union[str, "os.PathLike[str]"]) -> "Recordings":
        """Read the file ``technas menus record`` wrote. No file yet: no recording, the voice reads the menus."""
        try:
            written = json.loads(Path(path).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError):
            raise BotError(f"{path} cannot be read: make it again with `technas menus record`.") from None
        if not isinstance(written, dict) or not isinstance(written.get("files", {}), dict):
            raise BotError(f"{path} is not a file of `technas menus record`: make it again.")
        return cls(written.get("base_url") or "", written.get("files"), written.get("voice") or "")

    @staticmethod
    def name_of(sentence: str) -> str:
        """The name of the recording of these words."""
        return hashlib.sha256(" ".join(sentence.split()).encode("utf-8")).hexdigest()[:20]

    def url(self, sentence: str) -> Optional[str]:
        """The address of the recording of exactly these words, or ``None``."""
        name = self.files.get(self.name_of(sentence))
        return f"{self.base_url}/{name}" if name else None


@dataclass(frozen=True)
class CallSettings:
    """How the menu behaves on a call: ``bot.menu(TREE, calls=CallSettings(spoken=True, silence=15))``.

    Every field has a value that suits most bots: ``calls=True`` is ``CallSettings()``."""

    #: True: the caller may also SAY the choice ("trois", "mes commandes"). False: the keys only.
    spoken: bool = False
    #: With ``spoken``: a short word that is no choice is heard a second time, in the language of the menu.
    second_listen: bool = False
    #: With ``spoken``: the menu invites the caller to say the NAME of an option (« Dites « mes commandes », ou faites
    #: le 2. »), better heard on the phone than "deux". The keys and the numbers are accepted as before.
    say_labels: bool = False
    #: Seconds without an answer, after the end of the reading, before a goodbye and the end of the call (3 to 120).
    #: ``None``: the menu never ends the call. An option with ``after_silence`` replaces it in its menu.
    silence: Optional[int] = 20
    #: A menu is read this many times at most, then goodbye (1 to 10). ``None``: no limit.
    readings: Optional[int] = 3
    #: The key that reads the menu again, or ``None``.
    repeat: Optional[str] = "*"
    #: The key that goes back to the menu before, or ``None``.
    back: Optional[str] = "0"
    #: Your sentences instead of the ready ones: a ``MenuPhrases``, or one per language.
    phrases: Any = None
    #: The menus recorded with ``technas menus record``: played instead of read.
    recordings: Recordings = field(default_factory=Recordings)
    #: False: no jingle when the call starts, no waiting music.
    sounds: bool = True
    #: False: no voice model during the call; the sentences are read by speech synthesis. For a bot of keys only.
    voice_line: bool = True

    def __post_init__(self) -> None:
        for name in ("spoken", "second_listen", "say_labels", "sounds", "voice_line"):
            if not isinstance(getattr(self, name), bool):
                raise BotError(f"CallSettings({name}=…) is True or False.")
        if self.second_listen and not self.spoken:
            raise BotError("CallSettings(second_listen=True) listens again to a choice SAID: add spoken=True.")
        if self.say_labels and not self.spoken:
            raise BotError("CallSettings(say_labels=True) invites the caller to SAY an option: add spoken=True.")
        for name, allowed in (("repeat", "0*"), ("back", "0*")):
            if getattr(self, name) is not None and getattr(self, name) not in tuple(allowed):
                raise BotError(f"CallSettings({name}=…) is \"0\", \"*\" or None: 1 to 9 are the options.")
        if self.repeat is not None and self.repeat == self.back:
            raise BotError("CallSettings(repeat=…, back=…): two different keys.")
        if self.phrases is not None and not isinstance(self.phrases, MenuPhrases):
            if not isinstance(self.phrases, Mapping) or any(not isinstance(p, MenuPhrases) for p in self.phrases.values()):
                raise BotError("CallSettings(phrases=…) is a MenuPhrases, or one per language: "
                               "{Language.FR: MenuPhrases(option=\"Pour {label}, fais le {key}.\")}.")
            object.__setattr__(self, "phrases", {_code(k): p for k, p in self.phrases.items()})
        if not isinstance(self.recordings, Recordings):
            raise BotError("CallSettings(recordings=…) is Recordings.load(\"menus.json\").")

    def phrases_in(self, language: str) -> Optional[MenuPhrases]:
        """Your sentences for this language, or ``None``: the ready ones."""
        return self.phrases.get(language) if isinstance(self.phrases, Mapping) else self.phrases


class _Place(NamedTuple):
    """A menu of the tree, and the options that lead to it."""

    path: Tuple[Option, ...]
    tree: MenuTree


class Navigation:
    """What ``bot.menu(…)`` builds: it opens the menus and calls your functions. Nothing to use here directly."""

    def __init__(self, bot: "Bot", tree: Any, *, written: Any, calls: Any, words: Any) -> None:
        if not isinstance(tree, MenuTree):
            raise BotError("bot.menu(…) takes a MenuTree: bot.menu(MenuTree(\"Que voulez-vous faire ?\", Option(…), …)).")
        if not isinstance(written, bool):
            raise BotError("bot.menu(written=…) is True or False.")
        if not isinstance(calls, (bool, CallSettings)):
            raise BotError("bot.menu(calls=…) is True, False or CallSettings(…).")
        if not written and calls is False:
            raise BotError("bot.menu(written=False) needs calls=True: a menu is for writing, for calls, or for both.")
        if isinstance(words, str):
            raise BotError(f"bot.menu(words=…) is a tuple of words: words=({words!r},).")
        self.bot, self.tree, self.written = bot, tree, written
        self.calls: Optional[CallSettings] = (CallSettings() if calls is True else calls) or None
        self.words = {" ".join(str(word).split()).casefold() for word in words}
        self.default = _code(bot.language) or "fr"
        self._functions: Dict[int, Tuple[Any, bool]] = {}
        self.places = tuple(self._walk((), tree))
        self._check()

    # ── The tree ─────────────────────────────────────────────────────────────────────────────

    def _walk(self, path: Tuple[Option, ...], tree: MenuTree) -> Iterator[_Place]:
        if len(path) >= MAX_DEPTH:
            raise BotError(f"A MenuTree goes {MAX_DEPTH} menus deep at most: nobody follows further.")
        if path and tree.welcome is not None:
            raise BotError("welcome is said by the first menu only: put this sentence in the text of the sub-menu.")
        yield _Place(path, tree)
        for option in tree.options:
            if isinstance(option.leads_to, MenuTree):
                yield from self._walk(path + (option,), option.leads_to)
            else:
                self._function(option)

    def _function(self, option: Option) -> Tuple[Any, bool]:
        known = self._functions.get(id(option.leads_to))
        if known is None:
            known = self.bot._handler(option.leads_to, f"the option {option.id!r}", "pick: Pick, ctx: Context) -> str")
            self._functions[id(option.leads_to)] = known
        return known

    def languages(self) -> Tuple[str, ...]:
        """The languages the texts are written in; the one of the bot when they are plain texts."""
        found: List[str] = [self.default]
        for _, tree in self.places:
            for words in (tree.text, tree.welcome, *(x for option in tree.options for x in (option.title, option.said))):
                found += [language for language in words if language not in found] if isinstance(words, Mapping) else []
        return tuple(found)

    def _check(self) -> None:
        """Every menu, in every language, built here: a mistake is told when the file loads, never to a caller."""
        for language in self.languages():
            for place in self.places:
                if place.tree.build is not None:
                    continue
                if self.written:
                    self._question(place, place.tree.options, language, welcome=not place.path)
                if self.calls is not None:
                    menu = self._menu(place, place.tree.options, language, welcome=not place.path)
                    limit = _bot.MAX_SAY if place.path else _bot.MAX_GREETING
                    if menu.audio is None and len(menu.sentence) > limit:
                        raise BotError(f"The menu {_in(place.tree.text, language, self.default)!r} takes "
                                       f"{len(menu.sentence)} characters to read, {limit} at most "
                                       + ("(it is the greeting of the call)" if not place.path else "on a call")
                                       + ": fewer options, shorter titles, or a sub-menu.")

    def sentences(self) -> List[Tuple[str, str]]:
        """(language, words) of every menu the voice reads: what ``technas menus record`` records."""
        found: List[Tuple[str, str]] = []
        for language in self.languages() if self.calls is not None else ():
            for place in self.places:
                if place.tree.build is not None:
                    continue
                for welcome in ((True, False) if place.tree.welcome is not None else (False,)):
                    said = (language, self._menu(place, place.tree.options, language, welcome).sentence)
                    found += [said] if said not in found else []
        return found

    def _options(self, tree: MenuTree, ctx: Context) -> Tuple[Option, ...]:
        if tree.build is None:
            return tree.options
        _, takes_context, _ = _bot._takes_context(tree.build, "MenuTree(options=…)")
        options = _checked(_bot._settle(tree.build(ctx) if takes_context is not None else tree.build()))
        for option in options:
            if not isinstance(option.leads_to, MenuTree):
                self._function(option)
        return options

    def _place(self, ids: Iterable[str], ctx: Context) -> Optional[_Place]:
        """The menu these options lead to, or None when the tree changed since."""
        place = _Place((), self.tree)
        for one in ids:
            option = next((o for o in self._options(place.tree, ctx) if o.id == one), None)
            if option is None or not isinstance(option.leads_to, MenuTree):
                return None
            place = _Place(place.path + (option,), option.leads_to)
        return place

    def _place_of(self, tree: MenuTree) -> _Place:
        place = next((place for place in self.places if place.tree is tree), None)
        if place is None:
            raise BotError("The handler returned a MenuTree that is not in the menu of this bot: return the one given to "
                           "bot.menu(…), or one of its sub-menus.")
        return place

    def language_of(self, ctx: Context) -> str:
        """The language of this person: the one of their profile (``langue`` or ``language``) when the menu is written
        in it, else the one of the bot."""
        profile = ctx.profile
        for key in ("langue", "language"):
            language = _code(profile.get(key)) if isinstance(profile.get(key), str) else ""
            if language and language in self.languages():
                return language
        return self.default

    # ── In writing ───────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _id(path: Tuple[Option, ...]) -> str:
        return "menu_" + hashlib.sha256("/".join(str(option.id) for option in path).encode("utf-8")).hexdigest()[:12]

    def _phrases(self, language: str) -> MenuPhrases:
        return (self.calls.phrases_in(language) if self.calls is not None else None) or MenuPhrases()

    def _back(self, language: str, name: str) -> str:
        ready = _bot._MENU_PHRASES.get(language) or _bot._MENU_PHRASES["en"]
        return str(getattr(self._phrases(language), name) or getattr(ready, name))

    def _question(self, place: _Place, options: Tuple[Option, ...], language: str, welcome: bool = False,
                  before: str = "") -> Reply:
        text = " ".join(_in(place.tree.text, language, self.default).split())
        if welcome and place.tree.welcome is not None:
            text = _in(place.tree.welcome, language, self.default) + "\n\n" + text
        choices = [Choice(self._id(place.path + (option,)), _in(option.title, language, self.default)) for option in options]
        if place.path:
            choices.append(Choice(self._id(place.path[:-1]), self._back(language, "back_title")))
        return (Reply.text(before).choices(text, *choices) if before else Reply.choices(text, *choices))

    def reads(self, message: Message) -> Optional[str]:
        """Why this message is for the menu: ``"choice"``, ``"open"``, or ``None`` when it is not."""
        if not self.written:
            return None
        if message.choice:
            if _ID.fullmatch(message.choice):
                return "choice"
        elif " ".join((message.text or "").split()).casefold() in self.words:
            return "open"
        return "open" if self.bot._on_message is None else None

    def answer(self, why: str, message: Message, ctx: Context) -> Any:
        """What the menu answers to this message: a value a handler may return."""
        language = self.language_of(ctx)
        place = _Place((), self.tree)
        if why == "choice":
            path = self._path_of(str(message.choice), ctx)
            if path is not None and path and not isinstance(path[-1].leads_to, MenuTree):
                value = self._call(Pick(path[-1], path, language, message.sender, message=message), ctx)
                here = _Place(path[:-1], path[-2].leads_to if len(path) > 1 else self.tree)
                if value is None:
                    return self._question(here, self._options(here.tree, ctx), language)
                if isinstance(value, str):
                    back = Choice(self._id(here.path), self._back(language, "back_title"))
                    return (Reply.choices(value, back) if len(value) <= _bot.MAX_CHOICE_TEXT
                            else Reply.text(value))
                return value
            if path is not None:
                place = _Place(path, path[-1].leads_to if path else self.tree)
        return self._question(place, self._options(place.tree, ctx), language, welcome=why == "open")

    def _path_of(self, chosen: str, ctx: Context) -> Optional[Tuple[Option, ...]]:
        """The options behind the id of a button: the fixed menus first, then those a function gives."""
        def look(path: Tuple[Option, ...], tree: MenuTree, functions: bool) -> Optional[Tuple[Option, ...]]:
            if self._id(path) == chosen:
                return path
            for option in self._options(tree, ctx) if functions or tree.build is None else ():
                here = path + (option,)
                found = (look(here, option.leads_to, functions) if isinstance(option.leads_to, MenuTree)
                         else here if self._id(here) == chosen else None)
                if found is not None:
                    return found
            return None
        found = look((), self.tree, False)
        return found if found is not None else look((), self.tree, True)

    def written_reply(self, value: Any, message: Message, ctx: Context) -> Any:
        """A ``MenuTree`` returned by a handler becomes its question; anything else stays as it is."""
        if not isinstance(value, (MenuTree, _Opening)):
            return value
        if not self.written:
            raise BotError("The handler returned a MenuTree in writing, and bot.menu(…, written=False) keeps it for calls.")
        tree, before = (value, None) if isinstance(value, MenuTree) else value
        language, place = self.language_of(ctx), self._place_of(tree)
        return self._question(place, self._options(tree, ctx), language, before=_in(before, language, self.default))

    def _call(self, pick: Pick, ctx: Context) -> Any:
        function, takes_context = self._function(pick.option)
        return _bot._settle(function(pick, ctx) if takes_context else function(pick))

    # ── On a call ────────────────────────────────────────────────────────────────────────────

    def _keys(self, options: Tuple[Option, ...]) -> Dict[str, Option]:
        taken = {option.key for option in options}
        free = iter(key for key in "123456789" if key not in taken)
        return {option.key or next(free): option for option in options}

    def _ending(self, language: str, silence: Optional[int], default: Optional[str]) -> Dict[str, Any]:
        settings = self.calls or CallSettings()
        return {"silence": silence, "default": default, "max_readings": settings.readings, "repeat": settings.repeat,
                "language": language, "phrases": settings.phrases_in(language), "voice": settings.spoken,
                "second_listen": settings.second_listen, "say_labels": settings.say_labels}

    def _menu(self, place: _Place, options: Tuple[Option, ...], language: str, welcome: bool = False) -> Menu:
        """The ``Menu`` of a call for this place: its options on 1 to 9, the way back on 0."""
        settings = self.calls or CallSettings()
        keys = self._keys(options)
        choices = [self._spoken_choice(key, option, language) for key, option in keys.items()]
        choices.sort(key=lambda choice: choice.key)
        if place.path and settings.back is not None:
            choices.append(MenuChoice(settings.back, self._back(language, "back")))
        default = next((key for key, option in keys.items() if option.after_silence is not None), None)
        silence = keys[default].after_silence if default is not None else settings.silence
        intro = " ".join(part for part in (_in(place.tree.welcome, language, self.default) if welcome else "",
                                           _in(place.tree.text, language, self.default)) if part)
        ending = self._ending(language, silence, default)
        menu = Menu(intro, *choices, **ending)
        recorded = settings.recordings.url(menu.sentence)
        return menu if recorded is None else Menu(intro, *choices, audio=recorded, **ending)

    def _spoken_choice(self, key: str, option: Option, language: str) -> MenuChoice:
        title = _in(option.title, language, self.default)
        label = _in(option.said, language, self.default) or title
        words = option.words.get(language, ()) if isinstance(option.words, Mapping) else option.words
        return MenuChoice(key, label, tuple(dict.fromkeys(([title] if title != label else []) + list(words))))

    def _open(self, place: _Place, ctx: Context, before: str = "", welcome: bool = False, read: int = 1) -> Say:
        ctx.state[_STATE] = {"at": [option.id for option in place.path], "read": read}
        return self._menu(place, self._options(place.tree, ctx), self.language_of(ctx), welcome).say(before)

    def _answered(self, place: _Place, ctx: Context, sentence: str) -> Say:
        """A sentence of yours, then the way back to the menu it was chosen in."""
        settings, language = self.calls or CallSettings(), self.language_of(ctx)
        ctx.state[_STATE] = {"at": [option.id for option in place.path], "read": 1, "said": True}
        key = settings.back or "0"
        return Menu("", MenuChoice(key, self._back(language, "back")),
                    **{**self._ending(language, settings.silence, None),
                       "repeat": settings.repeat if settings.repeat != key else None}).say(sentence)

    def speak(self, event: str, subject: Any, ctx: Context) -> Any:
        """What this turn of a call says: the menu, your function, or the handler you declared."""
        at = ctx.state.get(_STATE) if self.calls is not None else None
        at = at if isinstance(at, Mapping) else None
        if event == _bot._CALL_KEYS and at is not None:
            place = self._place(at.get("at") or (), ctx)
            if place is not None:
                value, known = self._chosen(place, bool(at.get("said")), subject, ctx)
                if known:
                    return self._said(value, place, ctx)
        if event in self.bot._hooks:
            return self._said(self.bot._play(event, subject, ctx), _Place((), self.tree), ctx, own=True)
        if self.calls is None:
            return self.bot._play(event, subject, ctx)                  # its message says what is missing
        if event == _bot._CALL_START:
            say = self._open(_Place((), self.tree), ctx, welcome=True)
            say = say if self.calls.sounds else say.without_sounds()
            return say if self.calls.voice_line else say.without_voice_line()
        return self._again(at, ctx)

    def _chosen(self, place: _Place, said: bool, entry: CallKeys, ctx: Context) -> Tuple[Any, bool]:
        """(what the choice of this key gives, whether it is a choice of the menu being read)."""
        settings = self.calls or CallSettings()
        if said:                                                        # after an answer: the only choice is the way back
            return (self._open(place, ctx), True) if entry.keys == (settings.back or "0") else (None, False)
        if place.path and entry.keys == settings.back:
            parent = place.path[:-1]
            return self._open(_Place(parent, parent[-1].leads_to if parent else self.tree), ctx), True
        option = self._keys(self._options(place.tree, ctx)).get(entry.keys)
        if option is None:
            return None, False
        path = place.path + (option,)
        if isinstance(option.leads_to, MenuTree):
            return self._open(_Place(path, option.leads_to), ctx), True
        return self._call(Pick(option, path, self.language_of(ctx), entry.sender, entry=entry), ctx), True

    def _said(self, value: Any, place: _Place, ctx: Context, own: bool = False) -> Any:
        if isinstance(value, (MenuTree, _Opening)):
            if self.calls is None:
                raise BotError("The handler returned a MenuTree on a call: write bot.menu(TREE, calls=True).")
            tree, before = (value, None) if isinstance(value, MenuTree) else value
            return self._open(self._place_of(tree), ctx, before=_in(before, self.language_of(ctx), self.default))
        if own:                                                         # a handler of yours leads: the menu lets go
            if not (isinstance(value, Say) and value.silent):
                ctx.state.pop(_STATE, None)
            return value
        if value is None:
            return self._open(place, ctx)
        if isinstance(value, str):
            return self._answered(place, ctx, value)
        if isinstance(value, Say) and value.menu is None:
            ctx.state.pop(_STATE, None)
        return value

    def _again(self, at: Optional[Mapping[str, Any]], ctx: Context) -> Say:
        """Something that is no choice reached the bot: the menu again, a limited number of times, then goodbye."""
        settings, language = self.calls or CallSettings(), self.language_of(ctx)
        place = self._place((at or {}).get("at") or (), ctx) or _Place((), self.tree)
        read = int((at or {}).get("read") or 0) + 1
        ready = _bot._MENU_PHRASES.get(language) or _bot._MENU_PHRASES["en"]
        own = settings.phrases_in(language) or MenuPhrases()
        if settings.readings is not None and read > settings.readings:
            ctx.state.pop(_STATE, None)
            return Say(str(own.goodbye or ready.goodbye)).hangup()
        return self._open(place, ctx, before=str(own.unknown or ready.unknown) if at is not None else "", read=read)
