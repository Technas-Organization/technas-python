"""``technas.bot``: write the code of your WhatsApp bot with objects, not with JSON.

    from technas.bot import Bot, Context, Message, Reply

    bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if not message.text.isdigit():
            return Reply.text("Bonjour ! Écrivez votre numéro de commande.")
        return (Reply.text(f"Commande {message.text} : en préparation.")
                .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{message.text}"))

    @bot.tool
    def etat_commande(numero: str, ctx: Context) -> dict:
        \"\"\"L'état d'une commande, par son numéro.

        numero: Le numéro de la commande
        \"\"\"
        return {"numero": numero, "etat": "en préparation"}

    handle = bot.handle      # Technas calls handle(event, ctx): keep this line

Every limit of the platform is checked when the object is built: a mistake raises here, on your
machine, with a sentence that says what to change. Try the bot without network or key:
``bot.test_message("42")`` and ``bot.test_tool("etat_commande", numero="42")``.

This file travels with your code: ``technas deploy`` copies it into the archive, because the hosted
function does not have the SDK. It therefore imports the standard library only.
"""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import re
import time
import types
import typing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone as _utc_holder, tzinfo
from enum import Enum
from typing import (Any, Callable, Dict, Generic, Iterable, List, Mapping, Optional, Tuple, Type, TypeVar, Union,
                    cast)

__all__ = [
    "Bot", "Message", "Reply", "Link", "Choice", "ToolResult", "Context", "Turn", "Tool", "Parameter",
    "Timezone", "Language",
    "BotError", "ReplyError", "ToolError", "StateError", "MissingSecret",
    "MAX_ACTIONS", "MAX_TEXT", "MAX_LINKS", "MAX_BUTTON", "MAX_CHOICES", "MAX_CHOICE_TEXT", "MAX_CHOICE_TITLE",
    "MAX_TOOLS", "MIN_DESCRIPTION", "MAX_DESCRIPTION", "MAX_SCHEMA", "MIN_TIMEOUT", "MAX_TIMEOUT", "MAX_TOOL_TIMEOUT", "MAX_FALLBACK",
    "MAX_HOSTS", "MAX_RESPONSE_BYTES", "MAX_STATE_BYTES", "MIN_OFFSET", "MAX_OFFSET",
]

# ── The limits of the platform, checked here before anything is sent ─────────────────────────

#: Actions in one reply: texts, links, the choices and the hand-off together.
MAX_ACTIONS = 5
#: Characters of one text.
MAX_TEXT = 3500
#: Links in one reply, or in one tool result.
MAX_LINKS = 2
#: Characters on the button of a link.
MAX_BUTTON = 20
#: Buttons of a question with choices.
MAX_CHOICES = 3
#: Characters of the question above the buttons.
MAX_CHOICE_TEXT = 1000
#: Characters on a choice button.
MAX_CHOICE_TITLE = 20
#: Tools of one bot.
MAX_TOOLS = 8
#: Characters of a tool description.
MIN_DESCRIPTION, MAX_DESCRIPTION = 10, 600
#: Characters of the parameters of one tool, as JSON.
MAX_SCHEMA = 4000
#: Seconds a run may take.
MIN_TIMEOUT, MAX_TIMEOUT = 1, 30
#: With tools: the AI waits for the tool, and the person for the AI.
MAX_TOOL_TIMEOUT = 6
#: Characters of the fallback sentence.
MAX_FALLBACK = 300
#: Hosts in ``network``.
MAX_HOSTS = 20
#: Bytes of one answer, as JSON.
MAX_RESPONSE_BYTES = 64 * 1024
#: Bytes of the memory of one conversation, as JSON. It is kept one day after the last message.
MAX_STATE_BYTES = 4096
#: Whole hours from universal time that ``Timezone.offset`` takes.
MIN_OFFSET, MAX_OFFSET = -12, 14

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
_SECRET_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_HOST_RE = re.compile(r"[a-z0-9.-]+\.[a-z]{2,}")
_HTTPS_RE = re.compile(r"https://[^\s/]+\.[^\s/]+(/\S*)?")
_CHOICE_RE = re.compile(r"[a-z0-9_]{1,40}")
_EVENT_MESSAGE, _EVENT_TOOL = "whatsapp.message", "connector.tool"

F = TypeVar("F", bound=Callable[..., Any])

_TOOL_TIMEOUT = ("The bot {name!r} has timeout={timeout:g} and a tool (`{tool}`): a bot with tools has "
                 + f"{MAX_TOOL_TIMEOUT} seconds at most, because the AI waits for the tool. Write timeout={MAX_TOOL_TIMEOUT} "
                 "or less, or put the tools in a second bot.")
C = TypeVar("C")


# ── Errors: each one says what is wrong and what to do ───────────────────────────────────────

class BotError(Exception):
    """The bot is written wrong, or received something it cannot answer."""


class ReplyError(BotError):
    """A reply breaks a limit of WhatsApp or of Technas. Raised where the reply is built."""


class ToolError(BotError):
    """A tool is declared wrong (raised at import), or called with wrong arguments."""


class StateError(BotError):
    """``ctx.state`` cannot be kept: not JSON, or more than 4,096 bytes."""


class MissingSecret(BotError):
    """The code read a secret that is not set. ``command`` is what to run to set it."""

    def __init__(self, name: str, function: str, why: str = "") -> None:
        self.name = name
        self.function = function
        self.command = f"technas secrets set {function} {name}"
        super().__init__(f"The secret {name} is not set on {function}. Set it: {self.command} "
                         f"(the value is read on standard input). " + (why or f"For a local try: "
                         f"technas run --secret {name}=test-value, or bot.test_message(…, secrets={{\"{name}\": \"…\"}})."))


def _kind(value: Any) -> str:
    return type(value).__name__


def _plain(value: Any) -> Any:
    """The text behind a constant of the developer (a member of their own ``Enum``), or the value itself."""
    return value.value if isinstance(value, Enum) else value


def _text(value: Any, what: str, limit: int, error: Type[BotError] = ReplyError) -> str:
    if not isinstance(value, str):
        raise error(f"{what} is a str, not {_kind(value)}: write str(value) or an f-string.")
    if not value.strip():
        raise error(f"{what} is empty: WhatsApp refuses an empty message. Write at least one word.")
    if len(value) > limit:
        raise error(f"{what} has {len(value):,} characters, {limit:,} at most: shorten it"
                    + (", or split it in two .text(…)." if limit == MAX_TEXT else "."))
    return value


# ── What the bot receives ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Message:
    """What a person sent to the bot."""

    #: What the person wrote (or the title of the button they chose).
    text: str = ""
    #: The number of the person, digits only: ``"22890000000"``.
    sender: str = ""
    #: Their first name, as WhatsApp gives it.
    name: str = ""
    #: The ``id`` of the choice they picked (see ``Reply.choices``), or ``None`` when they typed.
    choice: Optional[str] = None
    #: The id of the WhatsApp message, when there is one.
    id: Optional[str] = None
    #: The country of the number, two letters (``"TG"``), when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "Message":
        """The message carried by a ``whatsapp.message`` event."""
        def optional(key: str) -> Optional[str]:
            value = event.get(key)
            return str(value) if value not in (None, "") else None
        return Message(text=str(event.get("text") or ""), sender=str(event.get("from") or ""),
                       name=str(event.get("name") or ""), choice=optional("choice"), id=optional("id"),
                       country=optional("country"), language=optional("language"))


class Context:
    """What Technas gives to each run: secrets, memory of the conversation, clock, logs."""

    __slots__ = ("_raw", "_secrets", "_lines", "_deadline", "_now", "_timezone", "state", "_state_before", "_sdk",
                 "_technas")

    def __init__(self, raw: Any = None, event: Optional[Mapping[str, Any]] = None, *,
                 timezone: Optional[str] = None, sdk: bool = False, technas: Any = None) -> None:
        event = event or {}
        self._raw = raw
        self._sdk = sdk
        self._technas = technas
        self._secrets: Mapping[str, str] = types.MappingProxyType(dict(getattr(raw, "secrets", None) or {}))
        self._lines: List[str] = []
        deadline = getattr(raw, "deadline", None)
        self._deadline = float(deadline) if isinstance(deadline, (int, float)) else time.time() + 3.0
        now = event.get("now")
        self._now: Optional[float] = float(now) if isinstance(now, (int, float)) and not isinstance(now, bool) else None
        self._timezone = str(event.get("timezone") or timezone or "UTC")
        before = event.get("state")
        #: The memory of this conversation: a dict you change in place. What it holds when your
        #: handler returns is kept for the next message of the same person (one day, 4,096 bytes
        #: of JSON at most). ``ctx.state.clear()`` forgets everything. Empty in a tool.
        self.state: Dict[str, Any] = json.loads(json.dumps(before)) if isinstance(before, dict) else {}
        self._state_before = bool(self.state)

    @classmethod
    def local(cls, function: str = "local", *, secrets: Optional[Mapping[str, str]] = None, timeout: float = 3.0,
              state: Optional[Mapping[str, Any]] = None, timezone: Optional[str] = None,
              now: Optional[float] = None, sdk: bool = False, technas: Any = None) -> "Context":
        """A context for a test on your machine: no key, no network."""
        raw = types.SimpleNamespace(function=function, version=0, secrets=dict(secrets or {}),
                                    deadline=time.time() + timeout, log=lambda *parts: None)
        event: Dict[str, Any] = {"state": dict(state or {}), "timezone": timezone}
        if now is not None:
            event["now"] = now
        return cls(raw, event, sdk=sdk, technas=technas)

    @property
    def function(self) -> str:
        """The name of the function that runs."""
        return str(getattr(self._raw, "function", "") or "")

    @property
    def version(self) -> Any:
        """The version in service."""
        return getattr(self._raw, "version", None)

    @property
    def secrets(self) -> Mapping[str, str]:
        """Every secret set with ``technas secrets set``, read-only. Prefer ``secret(name)``."""
        return self._secrets

    def secret(self, name: str) -> str:
        """The value of one secret. Not set: ``MissingSecret``, with the command that sets it."""
        name = _plain(name)
        if not isinstance(name, str) or not _SECRET_RE.fullmatch(name):
            raise BotError(f"A secret name is capital letters, digits and underscores, e.g. CLE_API (got {name!r}).")
        value = self._secrets.get(name)
        if not value:
            raise MissingSecret(name, self.function or "<name>")
        return value

    @property
    def technas(self) -> Any:
        """The Technas SDK, already connected: ``ctx.technas.pay``, ``ctx.technas.llm``, ``ctx.technas.whatsapp``…

        The same ``Technas`` client as on your machine, created the first time you read it. It needs
        ``Bot(…, sdk=True)`` (the whole SDK then travels in the archive) and the secret
        ``TECHNAS_SECRET`` of the bot, which ``technas deploy`` stores by itself. Its network timeout is
        what is left of the run. Each call counts as a call of your account: same quotas, same credits.
        """
        if self._technas is None:
            if not self._sdk:
                raise BotError("ctx.technas needs the whole SDK next to your code: create the bot with "
                               "Bot(…, sdk=True), then run `technas deploy` again.")
            try:
                secret = self.secret("TECHNAS_SECRET")
            except MissingSecret as missing:
                raise MissingSecret("TECHNAS_SECRET", missing.function, "ctx.technas connects with it. `technas deploy` "
                                    "stores it by itself (unless --no-key); for a local run, export TECHNAS_SECRET "
                                    "(a tps_test_… key).") from None
            try:
                from technas import Technas  # here, not at the top: this file must import without the SDK
            except ImportError:
                raise BotError("ctx.technas needs the whole SDK next to your code, and only technas.bot is here: "
                               "deploy with the `technas` command, which packs it for Bot(…, sdk=True).") from None
            self._technas = Technas(secret, timeout=max(0.1, self.remaining()))
        return self._technas

    def log(self, *parts: Any) -> None:
        """Write a line that ``technas logs`` shows. Never log a secret or a full message."""
        self._lines.append(" ".join(str(part) for part in parts))
        log = getattr(self._raw, "log", None)
        if callable(log):
            log(*parts)

    @property
    def lines(self) -> Tuple[str, ...]:
        """What this run logged so far."""
        return tuple(self._lines)

    @property
    def deadline(self) -> float:
        """When the run is cut, in epoch seconds."""
        return self._deadline

    def remaining(self) -> float:
        """Seconds left before the run is cut. Give it to the timeout of an outbound call."""
        return max(0.0, self._deadline - time.time())

    @property
    def timezone(self) -> str:
        """The time zone of the conversation: the one of the bot, else the one of the number, else ``UTC``."""
        return self._timezone

    def now(self) -> datetime:
        """The time it is for the person, as an aware ``datetime``. Everything else on the server is UTC."""
        moment = self._now if self._now is not None else time.time()
        return datetime.fromtimestamp(moment, _zone(self._timezone))

    def _state_to_wire(self) -> Tuple[bool, Optional[Dict[str, Any]]]:
        """(whether to send ``etat``, its value): a dict replaces the memory, ``None`` erases it."""
        if not isinstance(self.state, dict):
            raise StateError(f"ctx.state is a dict, not {_kind(self.state)}: change it in place, "
                             "e.g. ctx.state[\"step\"] = \"waiting\".")
        if not self.state:
            return self._state_before, None
        try:
            encoded = json.dumps(self.state, ensure_ascii=False)
        except (TypeError, ValueError) as error:
            raise StateError(f"ctx.state must be JSON (str, int, float, bool, None, list, dict): {error}. "
                             "Store an id or a text, not an object.") from None
        size = len(encoded.encode("utf-8"))
        if size > MAX_STATE_BYTES:
            raise StateError(f"ctx.state weighs {size:,} bytes as JSON, {MAX_STATE_BYTES:,} at most: keep ids and "
                             "short values, and read the rest from your own API.")
        return True, json.loads(encoded)

    def __repr__(self) -> str:  # never the secrets
        return f"Context(function={self.function!r}, version={self.version!r}, secrets=<{len(self._secrets)} hidden>)"


def _zone(name: str) -> tzinfo:
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:   # no time zone data on this machine
        fixed = re.fullmatch(r"Etc/GMT([+-])(\d{1,2})", name)
        if fixed:       # a fixed distance needs no data. The sign of the standard is the other way round.
            return _utc_holder(timedelta(hours=int(fixed.group(2)) * (1 if fixed.group(1) == "-" else -1)))
        return _utc_holder.utc   # UTC rather than a crash


# ── What the bot answers ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Link:
    """A button that opens a page: ``Link("Suivre ma commande", button="Ouvrir", url="https://…")``."""

    #: The sentence above the button.
    text: str
    #: What the button says, 20 characters at most.
    button: str
    #: Where it leads: ``https://`` only.
    url: str

    def __post_init__(self) -> None:
        _text(self.text, "The text of a link", MAX_TEXT)
        _text(self.button, "The button of a link", MAX_BUTTON)
        if not isinstance(self.url, str) or not _HTTPS_RE.fullmatch(self.url):
            raise ReplyError(f"The url of a link starts with https:// and has no space (got {self.url!r}): "
                             "WhatsApp opens secure pages only.")

    def to_wire(self) -> Dict[str, str]:
        return {"texte": self.text, "bouton": self.button, "url": self.url}


@dataclass(frozen=True)
class Choice:
    """One button of a question: ``Choice("oui", "Oui")``. The person's pick comes back as ``message.choice``."""

    #: What your code receives: lowercase letters, digits and underscores, 40 at most.
    id: str
    #: What the button says, 20 characters at most.
    title: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _plain(self.id))
        if not isinstance(self.id, str) or not _CHOICE_RE.fullmatch(self.id):
            raise ReplyError(f"The id of a choice is 1 to 40 lowercase letters, digits or underscores (got {self.id!r}): "
                             "write e.g. Choice(\"oui\", \"Oui\").")
        _text(self.title, f"The title of the choice {self.id!r}", MAX_CHOICE_TITLE)

    def to_wire(self) -> Dict[str, str]:
        return {"id": self.id, "titre": self.title}


@dataclass(frozen=True)
class _Say:
    text: str

    def __post_init__(self) -> None:
        _text(self.text, "A text", MAX_TEXT)

    def to_wire(self) -> Dict[str, Any]:
        return {"type": "texte", "texte": self.text}


@dataclass(frozen=True)
class _Handoff:
    text: str

    def __post_init__(self) -> None:
        _text(self.text, "The sentence of a hand-off", MAX_TEXT)

    def to_wire(self) -> Dict[str, Any]:
        return {"type": "humain", "texte": self.text}


@dataclass(frozen=True)
class _Ask:
    text: str
    choices: Tuple[Choice, ...]

    def __post_init__(self) -> None:
        _text(self.text, "The question above the choices", MAX_CHOICE_TEXT)
        if any(not isinstance(choice, Choice) for choice in self.choices):
            raise ReplyError("Each choice is a Choice(id, title), or a keyword: .choices(\"…\", oui=\"Oui\", non=\"Non\").")
        if not 1 <= len(self.choices) <= MAX_CHOICES:
            raise ReplyError(f"A question has 1 to {MAX_CHOICES} choices (WhatsApp shows {MAX_CHOICES} buttons at most); "
                             f"this one has {len(self.choices)}. For more, list them in a text and read the answer typed.")
        ids = [choice.id for choice in self.choices]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            raise ReplyError(f"Two choices have the id {twice[0]!r}: give each button its own id.")

    def to_wire(self) -> Dict[str, Any]:
        return {"type": "choix", "texte": self.text, "options": [choice.to_wire() for choice in self.choices]}


_Action = Union[_Say, Link, _Handoff, _Ask]


class _TextCall(typing.Protocol):
    def __call__(self, text: str) -> "Reply": ...


class _ChoicesCall(typing.Protocol):
    def __call__(self, text: str, *choices: Choice, **titles: str) -> "Reply": ...


class _Starts(Generic[C]):
    """A method that also STARTS a reply when called on the class: ``Reply.text("…")`` and ``reply.text("…")``."""

    def __init__(self, method: Callable[..., "Reply"]) -> None:
        self._method = method
        self.__doc__ = method.__doc__

    def __get__(self, instance: Optional["Reply"], owner: Type["Reply"]) -> C:
        return cast(C, functools.partial(self._method, instance if instance is not None else owner()))


@dataclass(frozen=True)
class Reply:
    """What the person receives. Start with ``Reply.text(…)``, then chain: each call returns a new reply.

        Reply.text("Commande 42 : en préparation.").link("Suivre", button="Ouvrir", url="https://…")
        Reply.text("On vous livre ?").choices("Choisissez :", oui="Oui", non="Non")
        Reply.handoff("Je vous mets en relation avec un conseiller.")

    5 actions at most, 2 links at most. ``choices`` and ``handoff`` end the reply.
    """

    actions: Tuple[_Action, ...] = ()

    def __post_init__(self) -> None:
        actions = tuple(self.actions)
        object.__setattr__(self, "actions", actions)
        if any(not isinstance(action, (_Say, Link, _Handoff, _Ask)) for action in actions):
            raise ReplyError("Build a reply with Reply.text(…), .link(…), .choices(…) and .handoff(…).")
        for action in actions[:-1]:
            if isinstance(action, _Handoff):
                raise ReplyError("Nothing can follow a hand-off: it ends the reply. Put texts and links BEFORE .handoff(…).")
            if isinstance(action, _Ask):
                raise ReplyError("Nothing can follow choices: the buttons are the last thing the person sees. "
                                 "Put texts and links BEFORE .choices(…).")
        if len(actions) > MAX_ACTIONS:
            raise ReplyError(f"A reply has {MAX_ACTIONS} actions at most (texts, links, choices and hand-off together); "
                             f"this is the {len(actions)}th. Put several sentences in one text.")
        if sum(1 for action in actions if isinstance(action, Link)) > MAX_LINKS:
            raise ReplyError(f"A reply has {MAX_LINKS} links at most; this is the {MAX_LINKS + 1}rd. "
                             "Keep the two that matter, or write the address in a text.")

    def _then(self, action: _Action) -> "Reply":
        return Reply(self.actions + (action,))

    def _add_text(self, text: str) -> "Reply":
        """Add one message. ``Reply.text("…")`` starts a reply, ``.text("…")`` adds a second message."""
        return self._then(_Say(text))

    def _add_handoff(self, text: str) -> "Reply":
        """Hand the conversation over to a person of your team, with this sentence. Ends the reply."""
        return self._then(_Handoff(text))

    def _add_choices(self, text: str, *choices: Choice, **titles: str) -> "Reply":
        """Ask a question with 1 to 3 buttons. Ends the reply.

        ``.choices("On vous livre ?", Choice("oui", "Oui"), Choice("non", "Non"))`` or, shorter,
        ``.choices("On vous livre ?", oui="Oui", non="Non")``. The pick arrives as ``message.choice``,
        or straight in the handler of ``@bot.on_choice("oui")``.
        """
        return self._then(_Ask(text, tuple(choices) + tuple(Choice(key, title) for key, title in titles.items())))

    text = _Starts[_TextCall](_add_text)
    handoff = _Starts[_TextCall](_add_handoff)
    choices = _Starts[_ChoicesCall](_add_choices)

    def link(self, text: str, *, button: str, url: str) -> "Reply":
        """Add a button that opens a page (``https://`` only). 2 links at most, after at least one text."""
        return self._then(Link(text, button, url))

    @staticmethod
    def of(value: Any) -> "Reply":
        """What a handler may return: a ``Reply``, or a ``str`` (the same as ``Reply.text(str)``)."""
        if isinstance(value, Reply):
            return value
        if isinstance(value, str):
            return Reply((_Say(value),))
        if value is None:
            raise ReplyError("The handler returned nothing: return a Reply, e.g. return Reply.text(\"Bonjour !\").")
        raise ReplyError(f"The handler returned a {_kind(value)}: return a Reply (Reply.text(…)) or a str. "
                         "Raw dicts are not needed any more.")

    @property
    def texts(self) -> Tuple[str, ...]:
        """Every sentence the person reads, in order (texts, question, hand-off sentence)."""
        return tuple(action.text for action in self.actions if not isinstance(action, Link))

    @property
    def links(self) -> Tuple[Link, ...]:
        return tuple(action for action in self.actions if isinstance(action, Link))

    @property
    def offered(self) -> Tuple[Choice, ...]:
        """The choices offered, when the reply ends with a question."""
        last = self.actions[-1] if self.actions else None
        return last.choices if isinstance(last, _Ask) else ()

    @property
    def hands_off(self) -> bool:
        """True when the reply hands the conversation over to a person."""
        return bool(self.actions) and isinstance(self.actions[-1], _Handoff)

    def to_wire(self) -> Dict[str, Any]:
        """The answer in the format Technas reads: ``{"actions": […]}``."""
        if not self.actions:
            raise ReplyError("An empty reply cannot be sent: start with Reply.text(\"…\").")
        if all(isinstance(action, Link) for action in self.actions):
            raise ReplyError("A reply needs at least one text, question or hand-off: a link alone says nothing. "
                             "Write Reply.text(\"…\").link(…).")
        return {"actions": [{"type": "lien", **action.to_wire()} if isinstance(action, Link) else action.to_wire()
                            for action in self.actions]}


@dataclass(frozen=True)
class ToolResult:
    """What a tool gives back to the AI, with links to send as buttons.

        return ToolResult({"etat": "expédiée"}, links=[Link("Suivre", button="Ouvrir", url="https://…")])

    A tool may also return the ``dict``, ``list`` or ``str`` directly.
    """

    #: What the AI reads: a ``dict``, a ``list`` or a ``str``.
    content: Any
    #: 2 links at most.
    links: Tuple[Link, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.links, Link):
            raise ToolError("links is a list: write links=[Link(…)].")
        links = tuple(self.links)
        object.__setattr__(self, "links", links)
        if not isinstance(self.content, (str, dict, list)):
            hint = ("return a dict, e.g. {\"found\": False}" if self.content is None
                    else f"wrap it, e.g. {{\"value\": …}} (got {_kind(self.content)})")
            raise ToolError(f"A tool returns a dict, a list or a str for the AI to read: {hint}.")
        try:
            json.dumps(self.content)
        except (TypeError, ValueError) as error:
            raise ToolError(f"What a tool returns must be JSON (str, int, float, bool, None, list, dict): {error}. "
                            "Convert dates and objects to text.") from None
        if any(not isinstance(link, Link) for link in links):
            raise ToolError("Each link of a ToolResult is a Link(text, button=…, url=…).")
        if len(links) > MAX_LINKS:
            raise ToolError(f"A tool result has {MAX_LINKS} links at most; this one has {len(links)}.")

    def link(self, text: str, *, button: str, url: str) -> "ToolResult":
        """Add a button sent to the person under the AI's answer (``https://`` only, 2 at most). Returns a new result."""
        return ToolResult(self.content, self.links + (Link(text, button=button, url=url),))

    @staticmethod
    def of(value: Any) -> "ToolResult":
        return value if isinstance(value, ToolResult) else ToolResult(value)

    def to_wire(self) -> Dict[str, Any]:
        """The answer in the format Technas reads: ``{"contenu": …, "liens": […]}``."""
        wire: Dict[str, Any] = {"contenu": self.content}
        if self.links:
            wire["liens"] = [link.to_wire() for link in self.links]
        return wire


@dataclass(frozen=True)
class Turn:
    """What ``bot.test_message`` returns: one exchange, as the person would live it."""

    #: What the bot answers.
    reply: Reply
    #: The memory of the conversation after this message: give it to the next ``test_message(state=…)``.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)


# ── Tools: the signature of the function IS the declaration ──────────────────────────────────

_JSON_TYPES: Dict[Any, str] = {str: "string", int: "integer", float: "number", bool: "boolean"}
_WORDS = {"string": "a text", "integer": "a whole number", "number": "a number", "boolean": "true or false"}
_NO_DEFAULT: Any = object()


@dataclass(frozen=True)
class Parameter:
    """One parameter of a tool, read from the signature of the function."""

    name: str
    #: ``string``, ``integer``, ``number`` or ``boolean``.
    type: str
    description: str = ""
    required: bool = True
    #: The values allowed (from ``Literal[…]``), or empty.
    choices: Tuple[Any, ...] = ()
    default: Any = None

    def schema(self) -> Dict[str, Any]:
        schema: Dict[str, Any] = {"type": self.type}
        if self.description:
            schema["description"] = self.description
        if self.choices:
            schema["enum"] = list(self.choices)
        if self.default is not None:
            schema["default"] = self.default
        return schema

    def convert(self, value: Any, tool: str) -> Any:
        """The value as the function expects it. A text is read as the declared type: ``"42"`` gives 42."""
        converted = self._convert(value)
        if converted is _NO_DEFAULT:
            raise ToolError(f"Tool `{tool}`: `{self.name}` must be {_WORDS[self.type]}, got {value!r}.")
        if self.choices and converted not in self.choices:
            raise ToolError(f"Tool `{tool}`: `{self.name}` must be one of {', '.join(repr(c) for c in self.choices)}, "
                            f"got {value!r}.")
        return converted

    def _convert(self, value: Any) -> Any:
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        text = value.strip() if isinstance(value, str) else None
        if self.type == "string":
            return value if text is not None else str(value) if isinstance(value, int) and is_number else _NO_DEFAULT
        if self.type == "boolean":
            if isinstance(value, bool):
                return value
            return {"true": True, "false": False}.get((text or "").lower(), _NO_DEFAULT)
        if self.type == "integer":
            if is_number:
                return int(value) if float(value).is_integer() else _NO_DEFAULT
            try:
                return int(text) if text is not None else _NO_DEFAULT
            except ValueError:
                return _NO_DEFAULT
        if is_number:
            return float(value)
        try:
            return float(text) if text is not None else _NO_DEFAULT
        except ValueError:
            return _NO_DEFAULT


def _annotation(hint: Any, where: str) -> Tuple[str, Tuple[Any, ...], bool]:
    """(JSON type, allowed values, optional) for one annotation."""
    optional = False
    origin = typing.get_origin(hint)
    if origin is Union or origin is getattr(types, "UnionType", Union):
        inner = [arg for arg in typing.get_args(hint) if arg is not type(None)]
        if len(inner) != 1:
            raise ToolError(f"{where} mixes several types: a parameter has ONE type among str, int, float, bool, "
                            "Optional[…] or Literal[…].")
        hint, optional = inner[0], True
        origin = typing.get_origin(hint)
    if origin is typing.Literal:
        values = typing.get_args(hint)
        kinds = {type(value) for value in values}
        if len(kinds) != 1 or next(iter(kinds)) not in (str, int):
            raise ToolError(f"{where}: the values of a Literal are all texts or all whole numbers, "
                            "e.g. Literal[\"robes\", \"sacs\"].")
        return _JSON_TYPES[next(iter(kinds))], tuple(values), optional
    if hint in _JSON_TYPES:
        return _JSON_TYPES[hint], (), optional
    shown = getattr(hint, "__name__", None) or str(hint)
    raise ToolError(f"{where} is annotated {shown}: use str, int, float, bool, Optional[…] or Literal[…]. "
                    "For a list or an object, take a str and split it, or declare several parameters.")


def _docstring(function: Callable[..., Any], names: List[str]) -> Tuple[str, Dict[str, str]]:
    """(the first paragraph, the ``name: text`` lines) of a docstring."""
    lines = (inspect.getdoc(function) or "").splitlines()
    pattern = re.compile(r"^\s*(?:[-*]\s+)?`?(%s)`?\s*(?:\([^)]*\))?\s*:\s*(\S.*)$" % "|".join(map(re.escape, names))) \
        if names else None
    summary: List[str] = []
    for line in lines:
        if not line.strip() or (pattern and pattern.match(line)):
            break
        summary.append(line.strip())
    described: Dict[str, str] = {}
    for line in lines:
        match = pattern.match(line) if pattern else None
        if match:
            described.setdefault(match.group(1), match.group(2).strip())
    return " ".join(summary), described


def _takes_context(function: Callable[..., Any], what: str) -> Tuple[List[inspect.Parameter], Optional[str], Dict[str, Any]]:
    """(the parameters without the context, the name of the context parameter if any, the resolved annotations)."""
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        raise BotError(f"{what} must be a function (def …).") from None
    try:
        hints = typing.get_type_hints(function)
    except Exception as error:
        raise BotError(f"{what}: an annotation cannot be read ({error}). Import the names it uses at the top of the "
                       "file, e.g. from technas.bot import Context.") from None
    parameters = list(signature.parameters.values())
    for parameter in parameters:
        if parameter.kind in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD, parameter.POSITIONAL_ONLY):
            raise BotError(f"{what}: `{parameter.name}` must be a plain named parameter (no *args, **kwargs or /).")
    contexts = [p for p in parameters if hints.get(p.name) is Context or (p.name == "ctx" and p.name not in hints)]
    if len(contexts) > 1 or (contexts and contexts[0] is not parameters[-1]):
        raise BotError(f"{what}: the context is ONE parameter, written last: def {function.__name__}(…, ctx: Context).")
    return [p for p in parameters if p not in contexts], (contexts[0].name if contexts else None), hints


@dataclass(frozen=True)
class Tool:
    """A function the AI of a flow may call. Created by ``@bot.tool`` from the function itself."""

    name: str
    description: str
    parameters: Tuple[Parameter, ...]
    function: Callable[..., Any] = field(compare=False, repr=False)
    #: The name of the parameter that receives the ``Context``, when the function takes one.
    context: Optional[str] = None

    @staticmethod
    def from_function(function: Callable[..., Any]) -> "Tool":
        if not callable(function) or not hasattr(function, "__name__"):
            raise ToolError("Write @bot.tool (without parentheses) right above a function: def my_tool(…).")
        name = function.__name__
        if not _NAME_RE.fullmatch(name):
            raise ToolError(f"Tool `{name}`: the name of the function is the name of the tool, so it is a lowercase "
                            "letter, then 1 to 31 lowercase letters, digits or underscores. Rename the function.")
        try:
            own, context, hints = _takes_context(function, f"Tool `{name}`")
        except ToolError:
            raise
        except BotError as error:
            raise ToolError(str(error)) from None
        summary, described = _docstring(function, [p.name for p in own])
        if not MIN_DESCRIPTION <= len(summary) <= MAX_DESCRIPTION:
            raise ToolError(f"Tool `{name}`: its description is the first line of its docstring, {MIN_DESCRIPTION} to "
                            f"{MAX_DESCRIPTION} characters (the AI reads it to decide when to call the tool); this one "
                            f"has {len(summary)}. Write e.g. \"\"\"The state of an order, by its number.\"\"\"")
        parameters: List[Parameter] = []
        for parameter in own:
            where = f"Tool `{name}`: the parameter `{parameter.name}`"
            if parameter.name not in hints:
                raise ToolError(f"{where} has no type: write {parameter.name}: str (or int, float, bool, Optional[…], "
                                "Literal[…]). The AI needs it to fill the value.")
            kind, choices, optional = _annotation(hints[parameter.name], where)
            has_default = parameter.default is not inspect.Parameter.empty
            built = Parameter(parameter.name, kind, described.get(parameter.name, ""), not (optional or has_default), choices)
            if has_default and parameter.default is not None:
                try:
                    default = built.convert(parameter.default, name)
                except ToolError:
                    raise ToolError(f"{where} has a default ({parameter.default!r}) that does not fit its type.") from None
                built = Parameter(built.name, built.type, built.description, False, built.choices, default)
            parameters.append(built)
        tool = Tool(name, summary, tuple(parameters), function, context)
        size = len(json.dumps(tool.schema()))
        if size > MAX_SCHEMA:
            raise ToolError(f"Tool `{name}`: its parameters weigh {size:,} characters as JSON, {MAX_SCHEMA:,} at most. "
                            "Shorten the descriptions, or split the tool in two.")
        return tool

    def schema(self) -> Dict[str, Any]:
        """The parameters as a JSON Schema object, as the AI receives them."""
        schema: Dict[str, Any] = {"type": "object",
                                  "properties": {parameter.name: parameter.schema() for parameter in self.parameters}}
        required = [parameter.name for parameter in self.parameters if parameter.required]
        if required:
            schema["required"] = required
        return schema

    def to_wire(self) -> Dict[str, Any]:
        return {"nom": self.name, "description": self.description, "parametres": self.schema()}

    def bind(self, arguments: Mapping[str, Any], *, strict: bool = True) -> Dict[str, Any]:
        """The keyword arguments to call the function with. ``strict`` refuses a name the tool does not have."""
        if not isinstance(arguments, Mapping):
            raise ToolError(f"Tool `{self.name}`: the arguments are an object, e.g. {{\"numero\": \"42\"}}.")
        known = {parameter.name for parameter in self.parameters}
        unknown = sorted(str(key) for key in arguments if key not in known)
        if unknown and strict:
            raise ToolError(f"Tool `{self.name}` has no parameter `{unknown[0]}`. Its parameters: "
                            f"{', '.join(sorted(known)) or 'none'}.")
        bound: Dict[str, Any] = {}
        for parameter in self.parameters:
            value = arguments.get(parameter.name)
            if value is None:
                if parameter.required:
                    raise ToolError(f"Tool `{self.name}`: `{parameter.name}` is required and was not given.")
                bound[parameter.name] = parameter.default
            else:
                bound[parameter.name] = parameter.convert(value, self.name)
        return bound

    def call(self, arguments: Mapping[str, Any], ctx: Context, *, strict: bool = True) -> ToolResult:
        bound = self.bind(arguments, strict=strict)
        if self.context:
            bound[self.context] = ctx
        result = _settle(self.function(**bound))
        return ToolResult.of(result)


def _settle(value: Any) -> Any:
    """An ``async def`` handler is awaited here: write whichever you prefer."""
    if inspect.isawaitable(value):
        async def wait() -> Any:
            return await value
        return asyncio.run(wait())
    return value


def _weigh(wire: Dict[str, Any], error: Type[BotError]) -> Dict[str, Any]:
    size = len(json.dumps(wire, ensure_ascii=False).encode("utf-8"))
    if size > MAX_RESPONSE_BYTES:
        raise error(f"This answer weighs {size:,} bytes as JSON, {MAX_RESPONSE_BYTES:,} at most (64 KB): "
                    "return less (a page of results, shorter texts).")
    return wire


# ── Constants instead of strings: the editor completes them, and a typo never reaches the server ─────

class _Constant(str, Enum):
    """A value written once, here. It IS its text: ``Timezone.AFRICA_LOME == "Africa/Lome"``."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    def __format__(self, spec: str) -> str:
        return format(str(self.value), spec)


class Language(_Constant):
    """The language of a bot: ``Bot(language=Language.FR)``, handed back in ``message.language``.

    Two letters (ISO 639-1), or a language and a country: ``Language.FR_FR``, ``Language.EN_GB``,
    ``Language.PT_BR``. For a country that has no constant here, the text is accepted: ``"fr-LU"``.
    """

    AA = "aa"
    AB = "ab"
    AE = "ae"
    AF = "af"
    AK = "ak"
    AM = "am"
    AN = "an"
    AR = "ar"
    AS = "as"
    AV = "av"
    AY = "ay"
    AZ = "az"
    BA = "ba"
    BE = "be"
    BG = "bg"
    BI = "bi"
    BM = "bm"
    BN = "bn"
    BO = "bo"
    BR = "br"
    BS = "bs"
    CA = "ca"
    CE = "ce"
    CH = "ch"
    CO = "co"
    CR = "cr"
    CS = "cs"
    CU = "cu"
    CV = "cv"
    CY = "cy"
    DA = "da"
    DE = "de"
    DV = "dv"
    DZ = "dz"
    EE = "ee"
    EL = "el"
    EN = "en"
    EO = "eo"
    ES = "es"
    ET = "et"
    EU = "eu"
    FA = "fa"
    FF = "ff"
    FI = "fi"
    FJ = "fj"
    FO = "fo"
    FR = "fr"
    FY = "fy"
    GA = "ga"
    GD = "gd"
    GL = "gl"
    GN = "gn"
    GU = "gu"
    GV = "gv"
    HA = "ha"
    HE = "he"
    HI = "hi"
    HO = "ho"
    HR = "hr"
    HT = "ht"
    HU = "hu"
    HY = "hy"
    HZ = "hz"
    IA = "ia"
    ID = "id"
    IE = "ie"
    IG = "ig"
    II = "ii"
    IK = "ik"
    IO = "io"
    IS = "is"
    IT = "it"
    IU = "iu"
    JA = "ja"
    JV = "jv"
    KA = "ka"
    KG = "kg"
    KI = "ki"
    KJ = "kj"
    KK = "kk"
    KL = "kl"
    KM = "km"
    KN = "kn"
    KO = "ko"
    KR = "kr"
    KS = "ks"
    KU = "ku"
    KV = "kv"
    KW = "kw"
    KY = "ky"
    LA = "la"
    LB = "lb"
    LG = "lg"
    LI = "li"
    LN = "ln"
    LO = "lo"
    LT = "lt"
    LU = "lu"
    LV = "lv"
    MG = "mg"
    MH = "mh"
    MI = "mi"
    MK = "mk"
    ML = "ml"
    MN = "mn"
    MR = "mr"
    MS = "ms"
    MT = "mt"
    MY = "my"
    NA = "na"
    NB = "nb"
    ND = "nd"
    NE = "ne"
    NG = "ng"
    NL = "nl"
    NN = "nn"
    NO = "no"
    NR = "nr"
    NV = "nv"
    NY = "ny"
    OC = "oc"
    OJ = "oj"
    OM = "om"
    OR = "or"
    OS = "os"
    PA = "pa"
    PI = "pi"
    PL = "pl"
    PS = "ps"
    PT = "pt"
    QU = "qu"
    RM = "rm"
    RN = "rn"
    RO = "ro"
    RU = "ru"
    RW = "rw"
    SA = "sa"
    SC = "sc"
    SD = "sd"
    SE = "se"
    SG = "sg"
    SI = "si"
    SK = "sk"
    SL = "sl"
    SM = "sm"
    SN = "sn"
    SO = "so"
    SQ = "sq"
    SR = "sr"
    SS = "ss"
    ST = "st"
    SU = "su"
    SV = "sv"
    SW = "sw"
    TA = "ta"
    TE = "te"
    TG = "tg"
    TH = "th"
    TI = "ti"
    TK = "tk"
    TL = "tl"
    TN = "tn"
    TO = "to"
    TR = "tr"
    TS = "ts"
    TT = "tt"
    TW = "tw"
    TY = "ty"
    UG = "ug"
    UK = "uk"
    UR = "ur"
    UZ = "uz"
    VE = "ve"
    VI = "vi"
    VO = "vo"
    WA = "wa"
    WO = "wo"
    XH = "xh"
    YI = "yi"
    YO = "yo"
    ZA = "za"
    ZH = "zh"
    ZU = "zu"
    # A language and a country.
    FR_FR = "fr-FR"
    FR_TG = "fr-TG"
    FR_BJ = "fr-BJ"
    FR_CI = "fr-CI"
    FR_SN = "fr-SN"
    FR_CM = "fr-CM"
    FR_BF = "fr-BF"
    FR_ML = "fr-ML"
    FR_NE = "fr-NE"
    FR_GA = "fr-GA"
    FR_CD = "fr-CD"
    FR_CG = "fr-CG"
    FR_GN = "fr-GN"
    FR_MG = "fr-MG"
    FR_BE = "fr-BE"
    FR_CH = "fr-CH"
    FR_CA = "fr-CA"
    EN_US = "en-US"
    EN_GB = "en-GB"
    EN_GH = "en-GH"
    EN_NG = "en-NG"
    EN_KE = "en-KE"
    EN_ZA = "en-ZA"
    EN_CA = "en-CA"
    EN_AU = "en-AU"
    EN_IN = "en-IN"
    PT_PT = "pt-PT"
    PT_BR = "pt-BR"
    PT_AO = "pt-AO"
    PT_MZ = "pt-MZ"
    ES_ES = "es-ES"
    ES_MX = "es-MX"
    ES_AR = "es-AR"
    ES_CO = "es-CO"
    DE_DE = "de-DE"
    DE_AT = "de-AT"
    DE_CH = "de-CH"
    IT_IT = "it-IT"
    NL_NL = "nl-NL"
    NL_BE = "nl-BE"
    AR_MA = "ar-MA"
    AR_DZ = "ar-DZ"
    AR_TN = "ar-TN"
    AR_EG = "ar-EG"
    AR_SA = "ar-SA"
    SW_KE = "sw-KE"
    SW_TZ = "sw-TZ"
    ZH_CN = "zh-CN"
    ZH_TW = "zh-TW"


class Timezone(_Constant):
    """The time zone of a bot: ``Bot(timezone=Timezone.AFRICA_LOME)``. It is the clock ``ctx.now()`` reads.

    Prefer a city: ``Timezone.EUROPE_PARIS`` follows summer time by itself. ``Timezone.offset(hours=1)``
    is a fixed distance from universal time, and never moves. ``Timezone.UTC`` is universal time.
    The list is the one of IANA, written here once: this file travels alone, without any data.
    """

    UTC = "UTC"
    AFRICA_ABIDJAN = "Africa/Abidjan"
    AFRICA_ACCRA = "Africa/Accra"
    AFRICA_ADDIS_ABABA = "Africa/Addis_Ababa"
    AFRICA_ALGIERS = "Africa/Algiers"
    AFRICA_ASMARA = "Africa/Asmara"
    AFRICA_ASMERA = "Africa/Asmera"
    AFRICA_BAMAKO = "Africa/Bamako"
    AFRICA_BANGUI = "Africa/Bangui"
    AFRICA_BANJUL = "Africa/Banjul"
    AFRICA_BISSAU = "Africa/Bissau"
    AFRICA_BLANTYRE = "Africa/Blantyre"
    AFRICA_BRAZZAVILLE = "Africa/Brazzaville"
    AFRICA_BUJUMBURA = "Africa/Bujumbura"
    AFRICA_CAIRO = "Africa/Cairo"
    AFRICA_CASABLANCA = "Africa/Casablanca"
    AFRICA_CEUTA = "Africa/Ceuta"
    AFRICA_CONAKRY = "Africa/Conakry"
    AFRICA_DAKAR = "Africa/Dakar"
    AFRICA_DAR_ES_SALAAM = "Africa/Dar_es_Salaam"
    AFRICA_DJIBOUTI = "Africa/Djibouti"
    AFRICA_DOUALA = "Africa/Douala"
    AFRICA_EL_AAIUN = "Africa/El_Aaiun"
    AFRICA_FREETOWN = "Africa/Freetown"
    AFRICA_GABORONE = "Africa/Gaborone"
    AFRICA_HARARE = "Africa/Harare"
    AFRICA_JOHANNESBURG = "Africa/Johannesburg"
    AFRICA_JUBA = "Africa/Juba"
    AFRICA_KAMPALA = "Africa/Kampala"
    AFRICA_KHARTOUM = "Africa/Khartoum"
    AFRICA_KIGALI = "Africa/Kigali"
    AFRICA_KINSHASA = "Africa/Kinshasa"
    AFRICA_LAGOS = "Africa/Lagos"
    AFRICA_LIBREVILLE = "Africa/Libreville"
    AFRICA_LOME = "Africa/Lome"
    AFRICA_LUANDA = "Africa/Luanda"
    AFRICA_LUBUMBASHI = "Africa/Lubumbashi"
    AFRICA_LUSAKA = "Africa/Lusaka"
    AFRICA_MALABO = "Africa/Malabo"
    AFRICA_MAPUTO = "Africa/Maputo"
    AFRICA_MASERU = "Africa/Maseru"
    AFRICA_MBABANE = "Africa/Mbabane"
    AFRICA_MOGADISHU = "Africa/Mogadishu"
    AFRICA_MONROVIA = "Africa/Monrovia"
    AFRICA_NAIROBI = "Africa/Nairobi"
    AFRICA_NDJAMENA = "Africa/Ndjamena"
    AFRICA_NIAMEY = "Africa/Niamey"
    AFRICA_NOUAKCHOTT = "Africa/Nouakchott"
    AFRICA_OUAGADOUGOU = "Africa/Ouagadougou"
    AFRICA_PORTO_NOVO = "Africa/Porto-Novo"
    AFRICA_SAO_TOME = "Africa/Sao_Tome"
    AFRICA_TIMBUKTU = "Africa/Timbuktu"
    AFRICA_TRIPOLI = "Africa/Tripoli"
    AFRICA_TUNIS = "Africa/Tunis"
    AFRICA_WINDHOEK = "Africa/Windhoek"
    AMERICA_ADAK = "America/Adak"
    AMERICA_ANCHORAGE = "America/Anchorage"
    AMERICA_ANGUILLA = "America/Anguilla"
    AMERICA_ANTIGUA = "America/Antigua"
    AMERICA_ARAGUAINA = "America/Araguaina"
    AMERICA_ARGENTINA_BUENOS_AIRES = "America/Argentina/Buenos_Aires"
    AMERICA_ARGENTINA_CATAMARCA = "America/Argentina/Catamarca"
    AMERICA_ARGENTINA_COMODRIVADAVIA = "America/Argentina/ComodRivadavia"
    AMERICA_ARGENTINA_CORDOBA = "America/Argentina/Cordoba"
    AMERICA_ARGENTINA_JUJUY = "America/Argentina/Jujuy"
    AMERICA_ARGENTINA_LA_RIOJA = "America/Argentina/La_Rioja"
    AMERICA_ARGENTINA_MENDOZA = "America/Argentina/Mendoza"
    AMERICA_ARGENTINA_RIO_GALLEGOS = "America/Argentina/Rio_Gallegos"
    AMERICA_ARGENTINA_SALTA = "America/Argentina/Salta"
    AMERICA_ARGENTINA_SAN_JUAN = "America/Argentina/San_Juan"
    AMERICA_ARGENTINA_SAN_LUIS = "America/Argentina/San_Luis"
    AMERICA_ARGENTINA_TUCUMAN = "America/Argentina/Tucuman"
    AMERICA_ARGENTINA_USHUAIA = "America/Argentina/Ushuaia"
    AMERICA_ARUBA = "America/Aruba"
    AMERICA_ASUNCION = "America/Asuncion"
    AMERICA_ATIKOKAN = "America/Atikokan"
    AMERICA_ATKA = "America/Atka"
    AMERICA_BAHIA = "America/Bahia"
    AMERICA_BAHIA_BANDERAS = "America/Bahia_Banderas"
    AMERICA_BARBADOS = "America/Barbados"
    AMERICA_BELEM = "America/Belem"
    AMERICA_BELIZE = "America/Belize"
    AMERICA_BLANC_SABLON = "America/Blanc-Sablon"
    AMERICA_BOA_VISTA = "America/Boa_Vista"
    AMERICA_BOGOTA = "America/Bogota"
    AMERICA_BOISE = "America/Boise"
    AMERICA_BUENOS_AIRES = "America/Buenos_Aires"
    AMERICA_CAMBRIDGE_BAY = "America/Cambridge_Bay"
    AMERICA_CAMPO_GRANDE = "America/Campo_Grande"
    AMERICA_CANCUN = "America/Cancun"
    AMERICA_CARACAS = "America/Caracas"
    AMERICA_CATAMARCA = "America/Catamarca"
    AMERICA_CAYENNE = "America/Cayenne"
    AMERICA_CAYMAN = "America/Cayman"
    AMERICA_CHICAGO = "America/Chicago"
    AMERICA_CHIHUAHUA = "America/Chihuahua"
    AMERICA_CIUDAD_JUAREZ = "America/Ciudad_Juarez"
    AMERICA_CORAL_HARBOUR = "America/Coral_Harbour"
    AMERICA_CORDOBA = "America/Cordoba"
    AMERICA_COSTA_RICA = "America/Costa_Rica"
    AMERICA_COYHAIQUE = "America/Coyhaique"
    AMERICA_CRESTON = "America/Creston"
    AMERICA_CUIABA = "America/Cuiaba"
    AMERICA_CURACAO = "America/Curacao"
    AMERICA_DANMARKSHAVN = "America/Danmarkshavn"
    AMERICA_DAWSON = "America/Dawson"
    AMERICA_DAWSON_CREEK = "America/Dawson_Creek"
    AMERICA_DENVER = "America/Denver"
    AMERICA_DETROIT = "America/Detroit"
    AMERICA_DOMINICA = "America/Dominica"
    AMERICA_EDMONTON = "America/Edmonton"
    AMERICA_EIRUNEPE = "America/Eirunepe"
    AMERICA_EL_SALVADOR = "America/El_Salvador"
    AMERICA_ENSENADA = "America/Ensenada"
    AMERICA_FORT_NELSON = "America/Fort_Nelson"
    AMERICA_FORT_WAYNE = "America/Fort_Wayne"
    AMERICA_FORTALEZA = "America/Fortaleza"
    AMERICA_GLACE_BAY = "America/Glace_Bay"
    AMERICA_GODTHAB = "America/Godthab"
    AMERICA_GOOSE_BAY = "America/Goose_Bay"
    AMERICA_GRAND_TURK = "America/Grand_Turk"
    AMERICA_GRENADA = "America/Grenada"
    AMERICA_GUADELOUPE = "America/Guadeloupe"
    AMERICA_GUATEMALA = "America/Guatemala"
    AMERICA_GUAYAQUIL = "America/Guayaquil"
    AMERICA_GUYANA = "America/Guyana"
    AMERICA_HALIFAX = "America/Halifax"
    AMERICA_HAVANA = "America/Havana"
    AMERICA_HERMOSILLO = "America/Hermosillo"
    AMERICA_INDIANA_INDIANAPOLIS = "America/Indiana/Indianapolis"
    AMERICA_INDIANA_KNOX = "America/Indiana/Knox"
    AMERICA_INDIANA_MARENGO = "America/Indiana/Marengo"
    AMERICA_INDIANA_PETERSBURG = "America/Indiana/Petersburg"
    AMERICA_INDIANA_TELL_CITY = "America/Indiana/Tell_City"
    AMERICA_INDIANA_VEVAY = "America/Indiana/Vevay"
    AMERICA_INDIANA_VINCENNES = "America/Indiana/Vincennes"
    AMERICA_INDIANA_WINAMAC = "America/Indiana/Winamac"
    AMERICA_INDIANAPOLIS = "America/Indianapolis"
    AMERICA_INUVIK = "America/Inuvik"
    AMERICA_IQALUIT = "America/Iqaluit"
    AMERICA_JAMAICA = "America/Jamaica"
    AMERICA_JUJUY = "America/Jujuy"
    AMERICA_JUNEAU = "America/Juneau"
    AMERICA_KENTUCKY_LOUISVILLE = "America/Kentucky/Louisville"
    AMERICA_KENTUCKY_MONTICELLO = "America/Kentucky/Monticello"
    AMERICA_KNOX_IN = "America/Knox_IN"
    AMERICA_KRALENDIJK = "America/Kralendijk"
    AMERICA_LA_PAZ = "America/La_Paz"
    AMERICA_LIMA = "America/Lima"
    AMERICA_LOS_ANGELES = "America/Los_Angeles"
    AMERICA_LOUISVILLE = "America/Louisville"
    AMERICA_LOWER_PRINCES = "America/Lower_Princes"
    AMERICA_MACEIO = "America/Maceio"
    AMERICA_MANAGUA = "America/Managua"
    AMERICA_MANAUS = "America/Manaus"
    AMERICA_MARIGOT = "America/Marigot"
    AMERICA_MARTINIQUE = "America/Martinique"
    AMERICA_MATAMOROS = "America/Matamoros"
    AMERICA_MAZATLAN = "America/Mazatlan"
    AMERICA_MENDOZA = "America/Mendoza"
    AMERICA_MENOMINEE = "America/Menominee"
    AMERICA_MERIDA = "America/Merida"
    AMERICA_METLAKATLA = "America/Metlakatla"
    AMERICA_MEXICO_CITY = "America/Mexico_City"
    AMERICA_MIQUELON = "America/Miquelon"
    AMERICA_MONCTON = "America/Moncton"
    AMERICA_MONTERREY = "America/Monterrey"
    AMERICA_MONTEVIDEO = "America/Montevideo"
    AMERICA_MONTREAL = "America/Montreal"
    AMERICA_MONTSERRAT = "America/Montserrat"
    AMERICA_NASSAU = "America/Nassau"
    AMERICA_NEW_YORK = "America/New_York"
    AMERICA_NIPIGON = "America/Nipigon"
    AMERICA_NOME = "America/Nome"
    AMERICA_NORONHA = "America/Noronha"
    AMERICA_NORTH_DAKOTA_BEULAH = "America/North_Dakota/Beulah"
    AMERICA_NORTH_DAKOTA_CENTER = "America/North_Dakota/Center"
    AMERICA_NORTH_DAKOTA_NEW_SALEM = "America/North_Dakota/New_Salem"
    AMERICA_NUUK = "America/Nuuk"
    AMERICA_OJINAGA = "America/Ojinaga"
    AMERICA_PANAMA = "America/Panama"
    AMERICA_PANGNIRTUNG = "America/Pangnirtung"
    AMERICA_PARAMARIBO = "America/Paramaribo"
    AMERICA_PHOENIX = "America/Phoenix"
    AMERICA_PORT_AU_PRINCE = "America/Port-au-Prince"
    AMERICA_PORT_OF_SPAIN = "America/Port_of_Spain"
    AMERICA_PORTO_ACRE = "America/Porto_Acre"
    AMERICA_PORTO_VELHO = "America/Porto_Velho"
    AMERICA_PUERTO_RICO = "America/Puerto_Rico"
    AMERICA_PUNTA_ARENAS = "America/Punta_Arenas"
    AMERICA_RAINY_RIVER = "America/Rainy_River"
    AMERICA_RANKIN_INLET = "America/Rankin_Inlet"
    AMERICA_RECIFE = "America/Recife"
    AMERICA_REGINA = "America/Regina"
    AMERICA_RESOLUTE = "America/Resolute"
    AMERICA_RIO_BRANCO = "America/Rio_Branco"
    AMERICA_ROSARIO = "America/Rosario"
    AMERICA_SANTA_ISABEL = "America/Santa_Isabel"
    AMERICA_SANTAREM = "America/Santarem"
    AMERICA_SANTIAGO = "America/Santiago"
    AMERICA_SANTO_DOMINGO = "America/Santo_Domingo"
    AMERICA_SAO_PAULO = "America/Sao_Paulo"
    AMERICA_SCORESBYSUND = "America/Scoresbysund"
    AMERICA_SHIPROCK = "America/Shiprock"
    AMERICA_SITKA = "America/Sitka"
    AMERICA_ST_BARTHELEMY = "America/St_Barthelemy"
    AMERICA_ST_JOHNS = "America/St_Johns"
    AMERICA_ST_KITTS = "America/St_Kitts"
    AMERICA_ST_LUCIA = "America/St_Lucia"
    AMERICA_ST_THOMAS = "America/St_Thomas"
    AMERICA_ST_VINCENT = "America/St_Vincent"
    AMERICA_SWIFT_CURRENT = "America/Swift_Current"
    AMERICA_TEGUCIGALPA = "America/Tegucigalpa"
    AMERICA_THULE = "America/Thule"
    AMERICA_THUNDER_BAY = "America/Thunder_Bay"
    AMERICA_TIJUANA = "America/Tijuana"
    AMERICA_TORONTO = "America/Toronto"
    AMERICA_TORTOLA = "America/Tortola"
    AMERICA_VANCOUVER = "America/Vancouver"
    AMERICA_VIRGIN = "America/Virgin"
    AMERICA_WHITEHORSE = "America/Whitehorse"
    AMERICA_WINNIPEG = "America/Winnipeg"
    AMERICA_YAKUTAT = "America/Yakutat"
    AMERICA_YELLOWKNIFE = "America/Yellowknife"
    ANTARCTICA_CASEY = "Antarctica/Casey"
    ANTARCTICA_DAVIS = "Antarctica/Davis"
    ANTARCTICA_DUMONTDURVILLE = "Antarctica/DumontDUrville"
    ANTARCTICA_MACQUARIE = "Antarctica/Macquarie"
    ANTARCTICA_MAWSON = "Antarctica/Mawson"
    ANTARCTICA_MCMURDO = "Antarctica/McMurdo"
    ANTARCTICA_PALMER = "Antarctica/Palmer"
    ANTARCTICA_ROTHERA = "Antarctica/Rothera"
    ANTARCTICA_SOUTH_POLE = "Antarctica/South_Pole"
    ANTARCTICA_SYOWA = "Antarctica/Syowa"
    ANTARCTICA_TROLL = "Antarctica/Troll"
    ANTARCTICA_VOSTOK = "Antarctica/Vostok"
    ARCTIC_LONGYEARBYEN = "Arctic/Longyearbyen"
    ASIA_ADEN = "Asia/Aden"
    ASIA_ALMATY = "Asia/Almaty"
    ASIA_AMMAN = "Asia/Amman"
    ASIA_ANADYR = "Asia/Anadyr"
    ASIA_AQTAU = "Asia/Aqtau"
    ASIA_AQTOBE = "Asia/Aqtobe"
    ASIA_ASHGABAT = "Asia/Ashgabat"
    ASIA_ASHKHABAD = "Asia/Ashkhabad"
    ASIA_ATYRAU = "Asia/Atyrau"
    ASIA_BAGHDAD = "Asia/Baghdad"
    ASIA_BAHRAIN = "Asia/Bahrain"
    ASIA_BAKU = "Asia/Baku"
    ASIA_BANGKOK = "Asia/Bangkok"
    ASIA_BARNAUL = "Asia/Barnaul"
    ASIA_BEIRUT = "Asia/Beirut"
    ASIA_BISHKEK = "Asia/Bishkek"
    ASIA_BRUNEI = "Asia/Brunei"
    ASIA_CALCUTTA = "Asia/Calcutta"
    ASIA_CHITA = "Asia/Chita"
    ASIA_CHOIBALSAN = "Asia/Choibalsan"
    ASIA_CHONGQING = "Asia/Chongqing"
    ASIA_CHUNGKING = "Asia/Chungking"
    ASIA_COLOMBO = "Asia/Colombo"
    ASIA_DACCA = "Asia/Dacca"
    ASIA_DAMASCUS = "Asia/Damascus"
    ASIA_DHAKA = "Asia/Dhaka"
    ASIA_DILI = "Asia/Dili"
    ASIA_DUBAI = "Asia/Dubai"
    ASIA_DUSHANBE = "Asia/Dushanbe"
    ASIA_FAMAGUSTA = "Asia/Famagusta"
    ASIA_GAZA = "Asia/Gaza"
    ASIA_HARBIN = "Asia/Harbin"
    ASIA_HEBRON = "Asia/Hebron"
    ASIA_HO_CHI_MINH = "Asia/Ho_Chi_Minh"
    ASIA_HONG_KONG = "Asia/Hong_Kong"
    ASIA_HOVD = "Asia/Hovd"
    ASIA_IRKUTSK = "Asia/Irkutsk"
    ASIA_ISTANBUL = "Asia/Istanbul"
    ASIA_JAKARTA = "Asia/Jakarta"
    ASIA_JAYAPURA = "Asia/Jayapura"
    ASIA_JERUSALEM = "Asia/Jerusalem"
    ASIA_KABUL = "Asia/Kabul"
    ASIA_KAMCHATKA = "Asia/Kamchatka"
    ASIA_KARACHI = "Asia/Karachi"
    ASIA_KASHGAR = "Asia/Kashgar"
    ASIA_KATHMANDU = "Asia/Kathmandu"
    ASIA_KATMANDU = "Asia/Katmandu"
    ASIA_KHANDYGA = "Asia/Khandyga"
    ASIA_KOLKATA = "Asia/Kolkata"
    ASIA_KRASNOYARSK = "Asia/Krasnoyarsk"
    ASIA_KUALA_LUMPUR = "Asia/Kuala_Lumpur"
    ASIA_KUCHING = "Asia/Kuching"
    ASIA_KUWAIT = "Asia/Kuwait"
    ASIA_MACAO = "Asia/Macao"
    ASIA_MACAU = "Asia/Macau"
    ASIA_MAGADAN = "Asia/Magadan"
    ASIA_MAKASSAR = "Asia/Makassar"
    ASIA_MANILA = "Asia/Manila"
    ASIA_MUSCAT = "Asia/Muscat"
    ASIA_NICOSIA = "Asia/Nicosia"
    ASIA_NOVOKUZNETSK = "Asia/Novokuznetsk"
    ASIA_NOVOSIBIRSK = "Asia/Novosibirsk"
    ASIA_OMSK = "Asia/Omsk"
    ASIA_ORAL = "Asia/Oral"
    ASIA_PHNOM_PENH = "Asia/Phnom_Penh"
    ASIA_PONTIANAK = "Asia/Pontianak"
    ASIA_PYONGYANG = "Asia/Pyongyang"
    ASIA_QATAR = "Asia/Qatar"
    ASIA_QOSTANAY = "Asia/Qostanay"
    ASIA_QYZYLORDA = "Asia/Qyzylorda"
    ASIA_RANGOON = "Asia/Rangoon"
    ASIA_RIYADH = "Asia/Riyadh"
    ASIA_SAIGON = "Asia/Saigon"
    ASIA_SAKHALIN = "Asia/Sakhalin"
    ASIA_SAMARKAND = "Asia/Samarkand"
    ASIA_SEOUL = "Asia/Seoul"
    ASIA_SHANGHAI = "Asia/Shanghai"
    ASIA_SINGAPORE = "Asia/Singapore"
    ASIA_SREDNEKOLYMSK = "Asia/Srednekolymsk"
    ASIA_TAIPEI = "Asia/Taipei"
    ASIA_TASHKENT = "Asia/Tashkent"
    ASIA_TBILISI = "Asia/Tbilisi"
    ASIA_TEHRAN = "Asia/Tehran"
    ASIA_TEL_AVIV = "Asia/Tel_Aviv"
    ASIA_THIMBU = "Asia/Thimbu"
    ASIA_THIMPHU = "Asia/Thimphu"
    ASIA_TOKYO = "Asia/Tokyo"
    ASIA_TOMSK = "Asia/Tomsk"
    ASIA_UJUNG_PANDANG = "Asia/Ujung_Pandang"
    ASIA_ULAANBAATAR = "Asia/Ulaanbaatar"
    ASIA_ULAN_BATOR = "Asia/Ulan_Bator"
    ASIA_URUMQI = "Asia/Urumqi"
    ASIA_UST_NERA = "Asia/Ust-Nera"
    ASIA_VIENTIANE = "Asia/Vientiane"
    ASIA_VLADIVOSTOK = "Asia/Vladivostok"
    ASIA_YAKUTSK = "Asia/Yakutsk"
    ASIA_YANGON = "Asia/Yangon"
    ASIA_YEKATERINBURG = "Asia/Yekaterinburg"
    ASIA_YEREVAN = "Asia/Yerevan"
    ATLANTIC_AZORES = "Atlantic/Azores"
    ATLANTIC_BERMUDA = "Atlantic/Bermuda"
    ATLANTIC_CANARY = "Atlantic/Canary"
    ATLANTIC_CAPE_VERDE = "Atlantic/Cape_Verde"
    ATLANTIC_FAEROE = "Atlantic/Faeroe"
    ATLANTIC_FAROE = "Atlantic/Faroe"
    ATLANTIC_JAN_MAYEN = "Atlantic/Jan_Mayen"
    ATLANTIC_MADEIRA = "Atlantic/Madeira"
    ATLANTIC_REYKJAVIK = "Atlantic/Reykjavik"
    ATLANTIC_SOUTH_GEORGIA = "Atlantic/South_Georgia"
    ATLANTIC_ST_HELENA = "Atlantic/St_Helena"
    ATLANTIC_STANLEY = "Atlantic/Stanley"
    AUSTRALIA_ACT = "Australia/ACT"
    AUSTRALIA_ADELAIDE = "Australia/Adelaide"
    AUSTRALIA_BRISBANE = "Australia/Brisbane"
    AUSTRALIA_BROKEN_HILL = "Australia/Broken_Hill"
    AUSTRALIA_CANBERRA = "Australia/Canberra"
    AUSTRALIA_CURRIE = "Australia/Currie"
    AUSTRALIA_DARWIN = "Australia/Darwin"
    AUSTRALIA_EUCLA = "Australia/Eucla"
    AUSTRALIA_HOBART = "Australia/Hobart"
    AUSTRALIA_LHI = "Australia/LHI"
    AUSTRALIA_LINDEMAN = "Australia/Lindeman"
    AUSTRALIA_LORD_HOWE = "Australia/Lord_Howe"
    AUSTRALIA_MELBOURNE = "Australia/Melbourne"
    AUSTRALIA_NSW = "Australia/NSW"
    AUSTRALIA_NORTH = "Australia/North"
    AUSTRALIA_PERTH = "Australia/Perth"
    AUSTRALIA_QUEENSLAND = "Australia/Queensland"
    AUSTRALIA_SOUTH = "Australia/South"
    AUSTRALIA_SYDNEY = "Australia/Sydney"
    AUSTRALIA_TASMANIA = "Australia/Tasmania"
    AUSTRALIA_VICTORIA = "Australia/Victoria"
    AUSTRALIA_WEST = "Australia/West"
    AUSTRALIA_YANCOWINNA = "Australia/Yancowinna"
    EUROPE_AMSTERDAM = "Europe/Amsterdam"
    EUROPE_ANDORRA = "Europe/Andorra"
    EUROPE_ASTRAKHAN = "Europe/Astrakhan"
    EUROPE_ATHENS = "Europe/Athens"
    EUROPE_BELFAST = "Europe/Belfast"
    EUROPE_BELGRADE = "Europe/Belgrade"
    EUROPE_BERLIN = "Europe/Berlin"
    EUROPE_BRATISLAVA = "Europe/Bratislava"
    EUROPE_BRUSSELS = "Europe/Brussels"
    EUROPE_BUCHAREST = "Europe/Bucharest"
    EUROPE_BUDAPEST = "Europe/Budapest"
    EUROPE_BUSINGEN = "Europe/Busingen"
    EUROPE_CHISINAU = "Europe/Chisinau"
    EUROPE_COPENHAGEN = "Europe/Copenhagen"
    EUROPE_DUBLIN = "Europe/Dublin"
    EUROPE_GIBRALTAR = "Europe/Gibraltar"
    EUROPE_GUERNSEY = "Europe/Guernsey"
    EUROPE_HELSINKI = "Europe/Helsinki"
    EUROPE_ISLE_OF_MAN = "Europe/Isle_of_Man"
    EUROPE_ISTANBUL = "Europe/Istanbul"
    EUROPE_JERSEY = "Europe/Jersey"
    EUROPE_KALININGRAD = "Europe/Kaliningrad"
    EUROPE_KIEV = "Europe/Kiev"
    EUROPE_KIROV = "Europe/Kirov"
    EUROPE_KYIV = "Europe/Kyiv"
    EUROPE_LISBON = "Europe/Lisbon"
    EUROPE_LJUBLJANA = "Europe/Ljubljana"
    EUROPE_LONDON = "Europe/London"
    EUROPE_LUXEMBOURG = "Europe/Luxembourg"
    EUROPE_MADRID = "Europe/Madrid"
    EUROPE_MALTA = "Europe/Malta"
    EUROPE_MARIEHAMN = "Europe/Mariehamn"
    EUROPE_MINSK = "Europe/Minsk"
    EUROPE_MONACO = "Europe/Monaco"
    EUROPE_MOSCOW = "Europe/Moscow"
    EUROPE_NICOSIA = "Europe/Nicosia"
    EUROPE_OSLO = "Europe/Oslo"
    EUROPE_PARIS = "Europe/Paris"
    EUROPE_PODGORICA = "Europe/Podgorica"
    EUROPE_PRAGUE = "Europe/Prague"
    EUROPE_RIGA = "Europe/Riga"
    EUROPE_ROME = "Europe/Rome"
    EUROPE_SAMARA = "Europe/Samara"
    EUROPE_SAN_MARINO = "Europe/San_Marino"
    EUROPE_SARAJEVO = "Europe/Sarajevo"
    EUROPE_SARATOV = "Europe/Saratov"
    EUROPE_SIMFEROPOL = "Europe/Simferopol"
    EUROPE_SKOPJE = "Europe/Skopje"
    EUROPE_SOFIA = "Europe/Sofia"
    EUROPE_STOCKHOLM = "Europe/Stockholm"
    EUROPE_TALLINN = "Europe/Tallinn"
    EUROPE_TIRANE = "Europe/Tirane"
    EUROPE_TIRASPOL = "Europe/Tiraspol"
    EUROPE_ULYANOVSK = "Europe/Ulyanovsk"
    EUROPE_UZHGOROD = "Europe/Uzhgorod"
    EUROPE_VADUZ = "Europe/Vaduz"
    EUROPE_VATICAN = "Europe/Vatican"
    EUROPE_VIENNA = "Europe/Vienna"
    EUROPE_VILNIUS = "Europe/Vilnius"
    EUROPE_VOLGOGRAD = "Europe/Volgograd"
    EUROPE_WARSAW = "Europe/Warsaw"
    EUROPE_ZAGREB = "Europe/Zagreb"
    EUROPE_ZAPOROZHYE = "Europe/Zaporozhye"
    EUROPE_ZURICH = "Europe/Zurich"
    INDIAN_ANTANANARIVO = "Indian/Antananarivo"
    INDIAN_CHAGOS = "Indian/Chagos"
    INDIAN_CHRISTMAS = "Indian/Christmas"
    INDIAN_COCOS = "Indian/Cocos"
    INDIAN_COMORO = "Indian/Comoro"
    INDIAN_KERGUELEN = "Indian/Kerguelen"
    INDIAN_MAHE = "Indian/Mahe"
    INDIAN_MALDIVES = "Indian/Maldives"
    INDIAN_MAURITIUS = "Indian/Mauritius"
    INDIAN_MAYOTTE = "Indian/Mayotte"
    INDIAN_REUNION = "Indian/Reunion"
    PACIFIC_APIA = "Pacific/Apia"
    PACIFIC_AUCKLAND = "Pacific/Auckland"
    PACIFIC_BOUGAINVILLE = "Pacific/Bougainville"
    PACIFIC_CHATHAM = "Pacific/Chatham"
    PACIFIC_CHUUK = "Pacific/Chuuk"
    PACIFIC_EASTER = "Pacific/Easter"
    PACIFIC_EFATE = "Pacific/Efate"
    PACIFIC_ENDERBURY = "Pacific/Enderbury"
    PACIFIC_FAKAOFO = "Pacific/Fakaofo"
    PACIFIC_FIJI = "Pacific/Fiji"
    PACIFIC_FUNAFUTI = "Pacific/Funafuti"
    PACIFIC_GALAPAGOS = "Pacific/Galapagos"
    PACIFIC_GAMBIER = "Pacific/Gambier"
    PACIFIC_GUADALCANAL = "Pacific/Guadalcanal"
    PACIFIC_GUAM = "Pacific/Guam"
    PACIFIC_HONOLULU = "Pacific/Honolulu"
    PACIFIC_JOHNSTON = "Pacific/Johnston"
    PACIFIC_KANTON = "Pacific/Kanton"
    PACIFIC_KIRITIMATI = "Pacific/Kiritimati"
    PACIFIC_KOSRAE = "Pacific/Kosrae"
    PACIFIC_KWAJALEIN = "Pacific/Kwajalein"
    PACIFIC_MAJURO = "Pacific/Majuro"
    PACIFIC_MARQUESAS = "Pacific/Marquesas"
    PACIFIC_MIDWAY = "Pacific/Midway"
    PACIFIC_NAURU = "Pacific/Nauru"
    PACIFIC_NIUE = "Pacific/Niue"
    PACIFIC_NORFOLK = "Pacific/Norfolk"
    PACIFIC_NOUMEA = "Pacific/Noumea"
    PACIFIC_PAGO_PAGO = "Pacific/Pago_Pago"
    PACIFIC_PALAU = "Pacific/Palau"
    PACIFIC_PITCAIRN = "Pacific/Pitcairn"
    PACIFIC_POHNPEI = "Pacific/Pohnpei"
    PACIFIC_PONAPE = "Pacific/Ponape"
    PACIFIC_PORT_MORESBY = "Pacific/Port_Moresby"
    PACIFIC_RAROTONGA = "Pacific/Rarotonga"
    PACIFIC_SAIPAN = "Pacific/Saipan"
    PACIFIC_SAMOA = "Pacific/Samoa"
    PACIFIC_TAHITI = "Pacific/Tahiti"
    PACIFIC_TARAWA = "Pacific/Tarawa"
    PACIFIC_TONGATAPU = "Pacific/Tongatapu"
    PACIFIC_TRUK = "Pacific/Truk"
    PACIFIC_WAKE = "Pacific/Wake"
    PACIFIC_WALLIS = "Pacific/Wallis"
    PACIFIC_YAP = "Pacific/Yap"
    # A fixed distance from universal time: ask for one with Timezone.offset(hours=…).
    # The names of the standard count backwards (Etc/GMT-1 is one hour AHEAD): offset() hides it.
    UTC_MINUS_12 = "Etc/GMT+12"
    UTC_MINUS_11 = "Etc/GMT+11"
    UTC_MINUS_10 = "Etc/GMT+10"
    UTC_MINUS_9 = "Etc/GMT+9"
    UTC_MINUS_8 = "Etc/GMT+8"
    UTC_MINUS_7 = "Etc/GMT+7"
    UTC_MINUS_6 = "Etc/GMT+6"
    UTC_MINUS_5 = "Etc/GMT+5"
    UTC_MINUS_4 = "Etc/GMT+4"
    UTC_MINUS_3 = "Etc/GMT+3"
    UTC_MINUS_2 = "Etc/GMT+2"
    UTC_MINUS_1 = "Etc/GMT+1"
    UTC_PLUS_1 = "Etc/GMT-1"
    UTC_PLUS_2 = "Etc/GMT-2"
    UTC_PLUS_3 = "Etc/GMT-3"
    UTC_PLUS_4 = "Etc/GMT-4"
    UTC_PLUS_5 = "Etc/GMT-5"
    UTC_PLUS_6 = "Etc/GMT-6"
    UTC_PLUS_7 = "Etc/GMT-7"
    UTC_PLUS_8 = "Etc/GMT-8"
    UTC_PLUS_9 = "Etc/GMT-9"
    UTC_PLUS_10 = "Etc/GMT-10"
    UTC_PLUS_11 = "Etc/GMT-11"
    UTC_PLUS_12 = "Etc/GMT-12"
    UTC_PLUS_13 = "Etc/GMT-13"
    UTC_PLUS_14 = "Etc/GMT-14"

    @classmethod
    def offset(cls, hours: int) -> "Timezone":
        """A fixed distance from universal time, in whole hours, from -12 to +14: ``Timezone.offset(hours=1)``
        is one hour ahead of UTC all year. It does not follow summer time: for that, name a city."""
        if isinstance(hours, bool) or not isinstance(hours, int) or not MIN_OFFSET <= hours <= MAX_OFFSET:
            raise BotError(f"Timezone.offset(hours={hours!r}): a whole number of hours from {MIN_OFFSET} to +{MAX_OFFSET}. "
                           "For a half hour (India, Newfoundland), name the city: Timezone.ASIA_KOLKATA.")
        if hours == 0:
            return cls.UTC
        # In the standard the sign is the other way round: one hour ahead of UTC is written Etc/GMT-1.
        return cls(f"Etc/GMT{'-' if hours > 0 else '+'}{abs(hours)}")


#: The older names IANA keeps for the code that still uses them. Accepted as text; no constant offers them.
_OLD_TIMEZONES = frozenset("""
Brazil/Acre Brazil/DeNoronha Brazil/East Brazil/West CET CST6CDT Canada/Atlantic Canada/Central Canada/Eastern
Canada/Mountain Canada/Newfoundland Canada/Pacific Canada/Saskatchewan Canada/Yukon Chile/Continental
Chile/EasterIsland Cuba EET EST EST5EDT Egypt Eire Etc/Greenwich Etc/UCT Etc/UTC Etc/Universal Etc/Zulu GB GB-
Eire GMT GMT+0 GMT-0 GMT0 Greenwich HST Hongkong Iceland Iran Israel Jamaica Japan Kwajalein Libya MET MST
MST7MDT Mexico/BajaNorte Mexico/BajaSur Mexico/General NZ NZ-CHAT Navajo PRC PST8PDT Poland Portugal ROC ROK
Singapore Turkey UCT US/Alaska US/Aleutian US/Arizona US/Central US/East-Indiana US/Eastern US/Hawaii
US/Indiana-Starke US/Michigan US/Mountain US/Pacific US/Samoa Universal W-SU WET Zulu Etc/GMT Etc/GMT+0
Etc/GMT+1 Etc/GMT+10 Etc/GMT+11 Etc/GMT+12 Etc/GMT+2 Etc/GMT+3 Etc/GMT+4 Etc/GMT+5 Etc/GMT+6 Etc/GMT+7
Etc/GMT+8 Etc/GMT+9 Etc/GMT-0 Etc/GMT-1 Etc/GMT-10 Etc/GMT-11 Etc/GMT-12 Etc/GMT-13 Etc/GMT-14 Etc/GMT-2
Etc/GMT-3 Etc/GMT-4 Etc/GMT-5 Etc/GMT-6 Etc/GMT-7 Etc/GMT-8 Etc/GMT-9 Etc/GMT0
""".split())
_TIMEZONES = {zone.value: zone for zone in Timezone}
_LANGUAGES = {language.value: language for language in Language}


def _closest(wanted: str, known: Mapping[str, _Constant], *, last_part: bool = False,
             near: float = 0.7) -> Optional[_Constant]:
    """The constant whose text is the nearest to what was written, when one is near enough."""
    import difflib

    wanted = wanted.strip().lower().replace(" ", "_")
    lowered = {text.lower(): constant for text, constant in known.items()}
    found = difflib.get_close_matches(wanted, list(lowered), 1, near)
    if not found and last_part:
        # "Lome", "paris", "Europe/Pari": the city alone is enough to find it.
        cities = {text.rsplit("/", 1)[-1]: constant for text, constant in lowered.items()}
        found = difflib.get_close_matches(wanted.rsplit("/", 1)[-1], list(cities), 1, 0.75)
        return cities[found[0]] if found else None
    return lowered[found[0]] if found else None


def unknown_timezone(name: Any) -> Optional[str]:
    """``None`` when ``name`` is an IANA time zone; else one sentence that names the closest constant."""
    if isinstance(name, str) and (name in _TIMEZONES or name in _OLD_TIMEZONES):
        return None
    near = _closest(name, _TIMEZONES, last_part=True) if isinstance(name, str) else None
    if near is not None:
        return (f"{name!r} is not a time zone. The closest is {near!r} (\"{near}\"): write timezone={near!r} "
                "(from technas.bot import Timezone).")
    return (f"{name!r} is not a time zone. Write a constant, e.g. timezone=Timezone.AFRICA_LOME (from technas.bot import "
            "Timezone), Timezone.offset(hours=1) for a fixed distance from UTC, or None to follow the number of the person.")


def unknown_language(name: Any) -> Optional[str]:
    """``None`` when ``name`` is a language (``"fr"``, ``"fr-FR"``); else one sentence that names the closest constant."""
    if isinstance(name, str):
        country = re.fullmatch(r"([a-z]{2})-[A-Z]{2}", name)
        if name in _LANGUAGES or (country and country.group(1) in _LANGUAGES):
            return None
    near = _closest(name.replace("_", "-"), _LANGUAGES, near=0.8) if isinstance(name, str) else None
    if near is not None:
        return (f"{name!r} is not a language. The closest is {near!r} (\"{near}\"): write language={near!r} "
                "(from technas.bot import Language).")
    return (f"{name!r} is not a language. Write a constant, e.g. language=Language.FR or Language.FR_FR "
            "(from technas.bot import Language), or None.")


def _timezone_text(value: Any) -> Optional[str]:
    """What ``Bot(timezone=…)`` received, as the IANA name that travels."""
    if value is None:
        return None
    if isinstance(value, Timezone):
        return str(value.value)
    key = getattr(value, "key", None)          # a zoneinfo.ZoneInfo names its zone in .key
    if not isinstance(value, str) and isinstance(key, str):
        value = key
    if not isinstance(value, str):
        raise BotError(f"timezone is a Timezone constant (Timezone.AFRICA_LOME), a zoneinfo.ZoneInfo, or None to follow "
                       f"the number of the person; got {_kind(value)}. For a fixed distance from UTC: Timezone.offset(hours=1).")
    problem = unknown_timezone(value)
    if problem:
        raise BotError(f"timezone: {problem}")
    return value


def _language_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, Language):
        return str(value.value)
    problem = unknown_language(value)
    if problem:
        raise BotError(f"language: {problem}")
    return str(value)


# ── The bot ──────────────────────────────────────────────────────────────────────────────────

_Handler = Callable[..., Any]


class Bot:
    """The code of a WhatsApp bot, hosted by Technas.

    ``name``: how the bot is called on your account: a lowercase letter, then 1 to 31 lowercase
    letters, digits or underscores. It is the name you give to ``technas deploy``, ``invoke``, ``logs``
    and ``remove``, and the one a flow names. The people who write to the bot never see it. Change it
    and deploy: that creates ANOTHER bot, and the old one stays in service with its secrets and its memory.
    ``fallback``: the sentence the person receives when the code crashes, is too slow or answers
    wrong (300 characters at most; Technas has a default one).
    ``timeout``: how long one answer may take, in seconds: you choose, from 1 to 30 (3 by default).
    Past it, the person gets the fallback. If this bot has at least one tool called by our AI
    (``@bot.tool``), the most you can choose is 6, for the whole bot (messages included): the AI is
    waiting for the tool during a live conversation.
    ``timezone``: the clock ``ctx.now()`` reads, a constant: ``Timezone.AFRICA_LOME``,
    ``Timezone.EUROPE_PARIS`` (a city follows summer time), ``Timezone.offset(hours=1)`` (a fixed
    distance from UTC), a ``zoneinfo.ZoneInfo``, or ``None``: the zone of the person's number.
    ``language``: a constant, ``Language.FR`` or ``Language.FR_FR``, handed back in ``message.language``.
    ``network``: the hosts your code calls, e.g. ``["api.example.com"]``.
    ``sdk=True``: the whole Technas SDK travels with the code, and ``ctx.technas`` is a connected client
    (payments, AI, WhatsApp…). Without it, only this light module is packed.

    End the file with ``handle = bot.handle``: that is what Technas calls.
    """

    #: How the ``technas`` command recognises a bot in the entry file.
    __technas_bot__ = True

    def __init__(self, name: str, *, fallback: Optional[str] = None, timeout: float = 3,
                 timezone: Union[Timezone, tzinfo, str, None] = Timezone.AFRICA_LOME,
                 language: Union[Language, str, None] = Language.FR,
                 network: Iterable[str] = (), sdk: bool = False) -> None:
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            raise BotError(f"Bot name {name!r}: a lowercase letter, then 1 to 31 lowercase letters, digits or "
                           "underscores, e.g. Bot(\"suivi_commande\").")
        if fallback is not None:
            _text(fallback, "fallback (the sentence sent when the code fails)", MAX_FALLBACK, BotError)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not MIN_TIMEOUT <= timeout <= MAX_TIMEOUT:
            raise BotError(f"timeout is a number of seconds from {MIN_TIMEOUT} to {MAX_TIMEOUT} (got {timeout!r}): "
                           "a person waits for the answer.")
        timezone = _timezone_text(timezone)
        language = _language_text(language)
        if isinstance(network, str):
            raise BotError(f"network is a list of hosts: write network=[\"{network}\"].")
        hosts = tuple(network)
        for host in hosts:
            if not isinstance(host, str) or not _HOST_RE.fullmatch(host):
                raise BotError(f"network: {host!r} is not a host name. Write the host only, in lowercase, "
                               "e.g. \"api.example.com\" (no https://, no path).")
        if len(hosts) > MAX_HOSTS:
            raise BotError(f"network has {len(hosts)} hosts, {MAX_HOSTS} at most.")
        self._name = name
        self._fallback = fallback.strip() if fallback else None
        self._timeout = timeout
        self._timezone = timezone
        self._language = language
        self._network = hosts
        if not isinstance(sdk, bool):
            raise BotError(f"sdk is True or False (got {sdk!r}).")
        self._sdk = sdk
        self._on_message: Optional[Tuple[_Handler, bool]] = None
        self._on_choice: Dict[str, Tuple[_Handler, bool]] = {}
        self._tools: Dict[str, Tool] = {}

    def __repr__(self) -> str:
        return f"Bot({self._name!r}, tools={list(self._tools)})"

    @property
    def name(self) -> str:
        return self._name

    @property
    def fallback(self) -> Optional[str]:
        return self._fallback

    @property
    def timeout(self) -> float:
        return self._timeout

    @property
    def timezone(self) -> Optional[str]:
        return self._timezone

    @property
    def language(self) -> Optional[str]:
        return self._language

    @property
    def network(self) -> Tuple[str, ...]:
        return self._network

    @property
    def sdk(self) -> bool:
        """True when the whole SDK travels with the code (``ctx.technas``)."""
        return self._sdk

    @property
    def tools(self) -> Tuple[Tool, ...]:
        """The tools declared with ``@bot.tool``, in order."""
        return tuple(self._tools.values())

    # ── Declaring ────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _handler(function: Any, decorator: str) -> Tuple[_Handler, bool]:
        if not callable(function):
            raise BotError(f"Write {decorator} right above a function: def answer(message, ctx): …")
        own, context, _ = _takes_context(function, f"The handler `{getattr(function, '__name__', '?')}`")
        if len(own) != 1:
            raise BotError(f"The handler `{function.__name__}` takes the message, then optionally the context: "
                           f"def {function.__name__}(message: Message, ctx: Context) -> Reply.")
        return function, context is not None

    def on_message(self, function: F) -> F:
        """Decorator: this function answers what a person writes. It returns a ``Reply`` (or a ``str``).

            @bot.on_message
            def answer(message: Message, ctx: Context) -> Reply: …
        """
        if self._on_message is not None:
            raise BotError(f"A bot has ONE @bot.on_message (already `{self._on_message[0].__name__}`): "
                           "branch inside it, or route buttons with @bot.on_choice(\"id\").")
        self._on_message = self._handler(function, "@bot.on_message (without parentheses)")
        return function

    def on_choice(self, *ids: str) -> Callable[[F], F]:
        """Decorator: this function answers when the person picks one of these choices.

            @bot.on_choice("oui")
            def confirmed(message: Message, ctx: Context) -> Reply: …

        A choice without its own handler goes to ``@bot.on_message``, with ``message.choice`` set.
        """
        if not ids or any(callable(i) and not isinstance(i, Enum) for i in ids):
            raise BotError("Name the choice: @bot.on_choice(\"oui\"), with the id given to Reply.choices(…).")
        ids = tuple(_plain(i) for i in ids)
        for choice in ids:
            if not isinstance(choice, str) or not _CHOICE_RE.fullmatch(choice):
                raise BotError(f"@bot.on_choice({choice!r}): the id of a choice is 1 to 40 lowercase letters, digits "
                               "or underscores, the same as in Reply.choices(…).")
            if choice in self._on_choice:
                raise BotError(f"The choice {choice!r} already has a handler (`{self._on_choice[choice][0].__name__}`).")

        def register(function: F) -> F:
            handler = self._handler(function, f"@bot.on_choice({', '.join(map(repr, ids))})")
            for choice in ids:
                self._on_choice[choice] = handler
            return function
        return register

    def tool(self, function: F) -> F:
        """Decorator: the AI of a flow may call this function. Its signature is its declaration.

        The name of the function is the name of the tool; the first line of the docstring is its
        description (10 to 600 characters); each parameter is typed (``str``, ``int``, ``float``,
        ``bool``, ``Optional[…]``, ``Literal[…]``; a default makes it optional) and described by a
        ``name: text`` line of the docstring. ``ctx`` is optional, last. A mistake raises at import.
        """
        tool = Tool.from_function(function)
        if tool.name in self._tools:
            raise ToolError(f"Two tools are named `{tool.name}`: rename one of the functions.")
        if self._timeout > MAX_TOOL_TIMEOUT:
            raise ToolError(_TOOL_TIMEOUT.format(name=self._name, timeout=self._timeout, tool=tool.name))
        if len(self._tools) >= MAX_TOOLS:
            raise ToolError(f"A bot has {MAX_TOOLS} tools at most; `{tool.name}` is the {MAX_TOOLS + 1}th. "
                            "Merge two tools, or host a second bot.")
        self._tools[tool.name] = tool
        return function

    def manifest(self) -> Dict[str, Any]:
        """What ``technas deploy`` sends for this bot, in the format Technas reads. Nothing to write by hand."""
        events = ([_EVENT_MESSAGE] if self._on_message or self._on_choice else []) + ([_EVENT_TOOL] if self._tools else [])
        if not events:
            raise BotError(f"The bot {self._name!r} does nothing yet: add @bot.on_message (it answers messages) "
                           "or @bot.tool (the AI calls it).")
        manifest: Dict[str, Any] = {"nom": self._name, "runtime": "python", "evenements": events,
                                    "outils": [tool.to_wire() for tool in self._tools.values()],
                                    "delai_s": self._timeout, "reseau": list(self._network)}
        if self._fallback:
            manifest["repli"] = self._fallback
        if self._timezone:
            manifest["fuseau"] = self._timezone
        if self._language:
            manifest["langue"] = self._language
        return manifest

    # ── Running ──────────────────────────────────────────────────────────────────────────────

    def handle(self, event: Mapping[str, Any], ctx: Any = None) -> Dict[str, Any]:
        """What Technas calls for each event. Returns the answer in the format Technas reads."""
        if not isinstance(event, Mapping):
            raise BotError("handle(event, ctx) receives the event as a dict.")
        context = ctx if isinstance(ctx, Context) else Context(ctx, event, timezone=self._timezone, sdk=self._sdk)
        kind = event.get("type")
        if kind == _EVENT_MESSAGE:
            return self._answer(Message.from_event(event), context).wire
        if kind == _EVENT_TOOL:
            return _weigh(self._call(event.get("outil"), event.get("arguments") or {}, context, strict=False).to_wire(),
                          ToolError)
        raise BotError(f"Unknown event type {kind!r}: this bot answers {_EVENT_MESSAGE} and {_EVENT_TOOL}. "
                       "Update the technas package if Technas added an event.")

    def _answer(self, message: Message, context: Context) -> Turn:
        chosen = self._on_choice.get(message.choice) if message.choice else None
        handler = chosen or self._on_message
        if handler is None:
            if message.choice:
                raise BotError(f"The choice {message.choice!r} has no handler: add @bot.on_choice(\"{message.choice}\"), "
                               "or @bot.on_message to receive every message.")
            raise BotError(f"The bot {self._name!r} received a message and has no @bot.on_message: add one.")
        function, takes_context = handler
        reply = Reply.of(_settle(function(message, context) if takes_context else function(message)))
        wire = reply.to_wire()
        send, state = context._state_to_wire()
        if send:
            wire["etat"] = state
        return Turn(reply, state or {}, context.lines, _weigh(wire, ReplyError))

    def _call(self, name: Any, arguments: Any, context: Context, *, strict: bool) -> ToolResult:
        tool = self._tools.get(name) if isinstance(name, str) else None
        if tool is None:
            raise ToolError(f"The bot {self._name!r} has no tool `{name}`. Its tools: "
                            f"{', '.join(self._tools) or 'none (add @bot.tool above a function)'}.")
        return tool.call(arguments, context, strict=strict)

    # ── Trying on your machine: no key, no network ───────────────────────────────────────────

    def test_message(self, text: str = "", *, choice: Optional[str] = None, state: Optional[Mapping[str, Any]] = None,
                     sender: str = "22890000000", name: str = "Test", country: Optional[str] = None,
                     secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                     technas: Any = None) -> Turn:
        """Play one message as WhatsApp would, here. Returns a ``Turn``: ``.reply``, ``.state``, ``.logs``.

            turn = bot.test_message("42")
            assert "en préparation" in turn.reply.texts[0]
            turn = bot.test_message(choice="oui", state=turn.state)     # the next message of the same person

        ``technas``: a stand-in for ``ctx.technas``, so that a test calls no real service.
        """
        context = Context.local(self._name, secrets=secrets, timeout=float(self._timeout), state=state,
                                timezone=self._timezone, now=now, sdk=self._sdk, technas=technas)
        message = Message(text=text, sender=sender, name=name, choice=_plain(choice), country=country, language=self._language)
        return self._answer(message, context)

    def test_tool(self, name: str, arguments: Optional[Mapping[str, Any]] = None, /, *,
                  secrets: Optional[Mapping[str, str]] = None, technas: Any = None, **named: Any) -> ToolResult:
        """Call one tool as the AI would, here: ``bot.test_tool("etat_commande", numero="42")``.

        A wrong or missing argument raises ``ToolError``. For a parameter named ``secrets`` or
        ``technas``, give the arguments as a dict: ``bot.test_tool("my_tool", {"secrets": "…"})``.
        """
        context = Context.local(self._name, secrets=secrets, timeout=float(self._timeout), timezone=self._timezone,
                                sdk=self._sdk, technas=technas)
        result = self._call(name, {**dict(arguments or {}), **named}, context, strict=True)
        _weigh(result.to_wire(), ToolError)
        return result
