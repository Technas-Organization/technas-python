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
from datetime import datetime, timezone as _utc_holder, tzinfo
from typing import (Any, Callable, Dict, Generic, Iterable, List, Mapping, Optional, Tuple, Type, TypeVar, Union,
                    cast)

__all__ = [
    "Bot", "Message", "Reply", "Link", "Choice", "ToolResult", "Context", "Turn", "Tool", "Parameter",
    "BotError", "ReplyError", "ToolError", "StateError", "MissingSecret",
    "MAX_ACTIONS", "MAX_TEXT", "MAX_LINKS", "MAX_BUTTON", "MAX_CHOICES", "MAX_CHOICE_TEXT", "MAX_CHOICE_TITLE",
    "MAX_TOOLS", "MIN_DESCRIPTION", "MAX_DESCRIPTION", "MAX_SCHEMA", "MIN_TIMEOUT", "MAX_TIMEOUT", "MAX_TOOL_TIMEOUT", "MAX_FALLBACK",
    "MAX_HOSTS", "MAX_RESPONSE_BYTES", "MAX_STATE_BYTES",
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

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
_SECRET_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_HOST_RE = re.compile(r"[a-z0-9.-]+\.[a-z]{2,}")
_HTTPS_RE = re.compile(r"https://[^\s/]+\.[^\s/]+(/\S*)?")
_CHOICE_RE = re.compile(r"[a-z0-9_]{1,40}")
_TIMEZONE_RE = re.compile(r"[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}")
_LANGUAGE_RE = re.compile(r"[a-z]{2}(-[A-Z]{2})?")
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
    except Exception:   # no time zone data on this machine: UTC rather than a crash
        return _utc_holder.utc


def _check_timezone(name: str) -> None:
    advice = "Write an IANA time zone, e.g. \"Africa/Lome\" or \"Europe/Paris\", or None to follow the number of the person."
    if not isinstance(name, str) or not _TIMEZONE_RE.fullmatch(name):
        raise BotError(f"timezone: {name!r} is not a time zone. {advice}")
    try:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    except ImportError:
        return
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError:
        try:
            ZoneInfo("Europe/Paris")
        except Exception:
            return   # this machine has no time zone data at all: the server checks
        raise BotError(f"timezone: {name!r} is not a known time zone. {advice}") from None
    except Exception:
        raise BotError(f"timezone: {name!r} is not a time zone. {advice}") from None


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


# ── The bot ──────────────────────────────────────────────────────────────────────────────────

_Handler = Callable[..., Any]


class Bot:
    """The code of a WhatsApp bot, hosted by Technas.

    ``name``: a lowercase letter, then 1 to 31 lowercase letters, digits or underscores.
    ``fallback``: the sentence the person receives when the code crashes, is too slow or answers
    wrong (300 characters at most; Technas has a default one). ``timeout``: 1 to 30 seconds per run (3 by default), 6 at most
    when the bot has tools (``@bot.tool``).
    ``timezone``: the IANA time zone of ``ctx.now()`` (``None``: the one of the person's number).
    ``language``: ``"fr"`` or ``"fr-FR"``, handed back in ``message.language``.
    ``network``: the hosts your code calls, e.g. ``["api.example.com"]``.
    ``sdk=True``: the whole Technas SDK travels with the code, and ``ctx.technas`` is a connected client
    (payments, AI, WhatsApp…). Without it, only this light module is packed.

    End the file with ``handle = bot.handle``: that is what Technas calls.
    """

    #: How the ``technas`` command recognises a bot in the entry file.
    __technas_bot__ = True

    def __init__(self, name: str, *, fallback: Optional[str] = None, timeout: float = 3,
                 timezone: Optional[str] = "Africa/Lome", language: Optional[str] = "fr",
                 network: Iterable[str] = (), sdk: bool = False) -> None:
        if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
            raise BotError(f"Bot name {name!r}: a lowercase letter, then 1 to 31 lowercase letters, digits or "
                           "underscores, e.g. Bot(\"suivi_commande\").")
        if fallback is not None:
            _text(fallback, "fallback (the sentence sent when the code fails)", MAX_FALLBACK, BotError)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not MIN_TIMEOUT <= timeout <= MAX_TIMEOUT:
            raise BotError(f"timeout is a number of seconds from {MIN_TIMEOUT} to {MAX_TIMEOUT} (got {timeout!r}): "
                           "a person waits for the answer.")
        if timezone is not None:
            _check_timezone(timezone)
        if language is not None and (not isinstance(language, str) or not _LANGUAGE_RE.fullmatch(language)):
            raise BotError(f"language: {language!r} is not a language. Write two letters (\"fr\", \"en\", \"pt\") "
                           "or \"fr-FR\", or None.")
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
        if not ids or any(callable(i) for i in ids):
            raise BotError("Name the choice: @bot.on_choice(\"oui\"), with the id given to Reply.choices(…).")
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
        message = Message(text=text, sender=sender, name=name, choice=choice, country=country, language=self._language)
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
