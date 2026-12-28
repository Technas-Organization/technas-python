"""``t.whatsapp``: the conversation flows your WhatsApp numbers play, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    t.whatsapp.lines.list()                         # your numbers (and the pilot one in test mode)
    t.whatsapp.flows.validate(flow)                 # what would stop this flow, without storing it
    t.whatsapp.flows.put("1234567890", flow, not_understood="Sorry, type menu.")
    t.whatsapp.connectors.put("1234567890", "beautygo", {"cle": "bgo_pk_…"})   # the AI reads a salon's BeautyGo
    flow = t.whatsapp.salon_bot("1234567890", "bgo_pk_…")                      # a ready-made salon bot, yours to edit

A flow is plain JSON whose keys are in French (``depart``, ``etapes``, ``actions``, ``suite``…):
the same document the console edits. A ``tps_test_`` secret only sees your test numbers plus the
shared Technas pilot number; a ``tps_live_`` secret only sees your live numbers.

This module needs neither ``technas-pay`` nor ``technas-accounts``: ``t.whatsapp`` alone loads
no other product.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, Generic, List, Literal, Mapping, Optional, TypedDict, TypeVar, Union


import httpx

from ._version import __version__
from .login import resolve_secret as _resolve_secret
from . import limits as _limits
from .limits import LimitReached

__all__ = [
    "ActionType",
    "WhatsApp", "WhatsAppError",
    "Line", "Lines", "Validation", "FlowState",
    "Flow", "Step", "Action", "TextAction", "ChoiceAction", "Choice", "MediaAction", "LinkAction",
    "PaymentAction", "HumanAction", "AIAction",
    "Connector", "LineConnector", "LineConnectors", "ReplyWindow", "LineWindow", "salon_flow", "reply_with_function", "ai_with_functions",
]

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
#: What the server accepts as a line id: 5 to 30 digits. Anything else is refused before any call.
_PHONE_NUMBER_ID_RE = re.compile(r"[0-9]{5,30}")
#: A person's number, international, with or without its ``+``: 5 to 30 digits.
_WA_NUMBER_RE = re.compile(r"\+?[0-9]{5,30}")
_RETRYABLE = {"rate_limited", "unavailable"}
_USER_AGENT = f"technas-python/{__version__}"

T = TypeVar("T")


class _Constant(str, Enum):
    """A value written once, here. It IS its text."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class ActionType(_Constant):
    """What a step of a WhatsApp flow does (``type``)."""

    TEXT = "texte"
    #: Buttons or a list.
    CHOICE = "choix"
    MEDIA = "media"
    LINK = "lien"
    PAYMENT = "paiement"
    #: A person of your team takes over.
    HUMAN = "humain"
    #: The Technas AI answers.
    AI = "ia"


# ── The flow you write (plain dicts; these types only help your editor) ──────────────────────

class TextAction(TypedDict):
    type: Literal["texte", ActionType.TEXT]
    texte: str


class _ChoiceBase(TypedDict):
    id: str
    titre: str


class Choice(_ChoiceBase, total=False):
    description: str


class _ChoiceActionBase(TypedDict):
    type: Literal["choix", ActionType.CHOICE]
    texte: str
    choix: List[Choice]


class ChoiceAction(_ChoiceActionBase, total=False):
    #: The label of the list button, when there are more choices than buttons.
    bouton: str


class _MediaActionBase(TypedDict):
    type: Literal["media", ActionType.MEDIA]
    genre: Literal["image", "document", "video", "audio", "sticker"]
    url: str


class MediaAction(_MediaActionBase, total=False):
    legende: str


class LinkAction(TypedDict):
    type: Literal["lien", ActionType.LINK]
    texte: str
    bouton: str
    url: str


class PaymentAction(TypedDict):
    """Technas creates the payment link: no ``url`` here. ``montant`` in the smallest unit."""

    type: Literal["paiement", ActionType.PAYMENT]
    texte: str
    bouton: str
    montant: int
    devise: str


class _HumanActionBase(TypedDict):
    type: Literal["humain", ActionType.HUMAN]


class HumanAction(_HumanActionBase, total=False):
    texte: str


class _AIActionBase(TypedDict):
    type: Literal["ia", ActionType.AI]


class AIAction(_AIActionBase, total=False):
    """The AI answers the person's LAST text message, from the information set in the console.

    ``consigne``: an optional instruction (500 characters at most), e.g. "Réponds en deux phrases.".
    Only in a step that waits for free text (never the starting step). When it does not know, or
    when AI is off or out of credits, the hand-off message is sent: never silence.
    """

    consigne: str
    #: Connectors the AI may use here, e.g. ``["beautygo"]``: each must be linked to the number first
    #: (``t.whatsapp.connectors.put``). The AI then reads live data (services, prices, free slots) and
    #: any link a connector prepares is sent as a button right after the answer.
    connecteurs: List[str]
    #: The question answered when the person reached this step by a button (nothing typed),
    #: 300 characters at most. What the person types always comes first.
    question: str
    #: YOUR code answers instead of the AI: the name of a hosted function (``t.functions.deploy``) that
    #: receives the message and returns the actions to send. No model, no AI credit. See ``reply_with_function``.
    fonction: str
    #: Hosted functions whose tools the AI may call here (seen by the model as ``fn__<tool>``).
    #: See ``ai_with_functions``.
    fonctions: List[str]


def _function_name(function: Any) -> str:
    """The name of a hosted function, given as a name or as its ``Bot`` (``technas.bot``)."""
    name = function if isinstance(function, str) else getattr(function, "name", None)
    if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,31}", name):
        raise ValueError("Give the Bot itself or its name (a lowercase letter, then 1 to 31 lowercase letters, digits "
                         "or underscores), e.g. reply_with_function(bot) or reply_with_function(\"suivi_commande\").")
    return name


def reply_with_function(function: Any) -> AIAction:
    """The action to put in a step so that YOUR hosted code answers the person's message.

    ``reply_with_function(bot)`` (the ``Bot`` of ``technas.bot``, or its name) gives
    ``{"type": "ia", "fonction": name}``: your ``@bot.on_message`` receives the message and returns the
    reply. No model is called and no AI credit is spent. Like any ``ia`` action, it goes in a step that
    waits for free text. If the code fails, the fallback of the bot is sent: never silence.
    """
    return {"type": "ia", "fonction": _function_name(function)}


def ai_with_functions(*functions: Any) -> AIAction:
    """The action to put in a step so that the AI answers and may call the tools of your hosted bots.

    ``ai_with_functions(bot)`` (bots or names) gives ``{"type": "ia", "fonctions": [names]}``: each
    ``@bot.tool`` is a tool the AI may call. Add ``consigne`` to the returned dict if you wish.
    """
    if not functions:
        raise ValueError("Name at least one bot: ai_with_functions(bot).")
    return {"type": "ia", "fonctions": [_function_name(function) for function in functions]}


#: ``modele`` (a WhatsApp template billed by Meta) is refused to API keys, hence absent here.
Action = Union[TextAction, ChoiceAction, MediaAction, LinkAction, PaymentAction, HumanAction, AIAction]


class Step(TypedDict, total=False):
    actions: List[Action]
    #: Where an answer leads: a choice ``id``, or ``"*"`` for any text.
    suite: Dict[str, str]
    #: The step that follows right away, without waiting for an answer.
    puis: str
    #: Remember the answer under this name, then use it as ``{name}`` in a text.
    retenir: str


class _FlowBase(TypedDict):
    depart: str
    etapes: Dict[str, Step]


class Flow(_FlowBase, total=False):
    #: Words that jump to a step from anywhere, e.g. ``{"menu": "accueil"}``.
    mots: Dict[str, str]


# ── What the API returns. Unknown fields are ignored: a newer server never breaks you. ───────

@dataclass(frozen=True)
class Line:
    phone_number_id: str
    display_number: Optional[str] = None
    #: The shared Technas pilot number (test mode only): join it with ``test <pilot_join_code>``.
    pilot: bool = False

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Line":
        return Line(phone_number_id=str(raw["phone_number_id"]), display_number=raw.get("display_number"),
                    pilot=bool(raw.get("pilot")))


@dataclass(frozen=True)
class Lines:
    lines: List[Line] = field(default_factory=list)
    #: Test mode: a tester writes ``test <pilot_join_code>`` to the pilot number (valid 24 h).
    pilot_join_code: Optional[str] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Lines":
        return Lines(lines=[Line.parse(x) for x in raw.get("lines") or []], pilot_join_code=raw.get("pilot_join_code"))


@dataclass(frozen=True)
class Validation:
    valid: bool
    defects: List[str] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Validation":
        return Validation(valid=bool(raw.get("valid")), defects=[str(d) for d in raw.get("defects") or []])


@dataclass(frozen=True)
class FlowState:
    phone_number_id: str
    configured: bool
    #: Only on ``flows.get`` when ``configured``.
    flow: Optional[Dict[str, Any]] = None
    not_understood: Optional[str] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "FlowState":
        return FlowState(phone_number_id=str(raw["phone_number_id"]), configured=bool(raw.get("configured")),
                         flow=raw.get("flow"), not_understood=raw.get("not_understood"))


@dataclass(frozen=True)
class Connector:
    """A connector you can link to a number: what it does and the configuration it expects."""

    name: str
    title: Optional[str] = None
    summary: Optional[str] = None
    #: ``{key: what it is}``: the configuration to pass to ``connectors.put``.
    fields: Dict[str, str] = field(default_factory=dict)
    #: The configuration keys that are never read back.
    secret_fields: List[str] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Connector":
        return Connector(name=str(raw["name"]), title=raw.get("title"), summary=raw.get("summary"),
                         fields={str(k): str(v) for k, v in (raw.get("fields") or {}).items()},
                         secret_fields=[str(x) for x in raw.get("secret_fields") or []])


@dataclass(frozen=True)
class LineConnector:
    """A connector linked to one number. Its secrets are never returned: ``secret_fields`` names those set."""

    name: str
    title: Optional[str] = None
    config: Dict[str, Any] = field(default_factory=dict)
    secret_fields: List[str] = field(default_factory=list)
    #: What the connector found when it was linked (for BeautyGo: ``nom``, ``type``, ``prestations``,
    #: ``reservation_ouverte``).
    preview: Dict[str, Any] = field(default_factory=dict)
    connected_at: Optional[int] = None
    #: False only on the answer of ``connectors.remove``.
    connected: bool = True

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "LineConnector":
        return LineConnector(name=str(raw["name"]), title=raw.get("title"), config=dict(raw.get("config") or {}),
                             secret_fields=[str(x) for x in raw.get("secret_fields") or []],
                             preview=dict(raw.get("preview") or {}), connected_at=raw.get("connected_at"),
                             connected=raw.get("connected") is not False)


@dataclass(frozen=True)
class LineConnectors:
    phone_number_id: str
    connectors: List[LineConnector] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "LineConnectors":
        return LineConnectors(phone_number_id=str(raw["phone_number_id"]),
                              connectors=[LineConnector.parse(x) for x in raw.get("connectors") or []])


def _when(epoch: Any) -> Optional[datetime]:
    if isinstance(epoch, bool) or not isinstance(epoch, (int, float)) or epoch <= 0:
        return None
    return datetime.fromtimestamp(epoch, tz=timezone.utc)


@dataclass(frozen=True)
class LineWindow:
    """One of your numbers this person wrote to, and until when it may still write freely."""

    phone_number_id: str
    until: datetime


@dataclass(frozen=True)
class ReplyWindow:
    """Until when a free message may still go to this person (WhatsApp: 24 hours after their last message, less 15
    minutes that Technas keeps as a margin). Outside it, only an approved template goes.

    Only a person who wrote to a number of THIS app has a window: any other number reads as closed, the same
    answer, so a key never learns whether a number exists.
    """

    open: bool
    #: When the window closes (UTC, aware), ``None`` when it is closed. The latest of ``lines``.
    until: Optional[datetime] = None
    #: Each of your numbers this person wrote to in the last 24 hours, the latest first.
    lines: List[LineWindow] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "ReplyWindow":
        until = _when(raw.get("until_ts"))
        lines = []
        for line in raw.get("lines") or []:
            when = _when(_epoch_of(line.get("until"))) if isinstance(line, Mapping) else None
            if when is not None:
                lines.append(LineWindow(phone_number_id=str(line.get("phone_number_id") or ""), until=when))
        return ReplyWindow(open=bool(raw.get("open")) and until is not None, until=until, lines=lines)


def _epoch_of(value: Any) -> Optional[float]:
    """``2026-12-16T10:00:00Z`` (as the server writes it), or already an epoch."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str):
        try:
            return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            return None
    return None


# ── Errors ───────────────────────────────────────────────────────────────────────────────────

class WhatsAppError(Exception):
    """An error returned by Technas, or caught before any call (``status`` is then 0).

    ``code`` is stable: test it, not the message (``not_found``, ``line_taken``, ``too_large``,
    ``invalid_flow``, ``invalid_connector``, ``invalid_request``, ``rate_limited``…). ``invalid_flow``
    and ``invalid_connector`` carry ``defects``: what to fix, one sentence each. ``invalid_request``
    carries ``errors``.
    """

    def __init__(self, code: str, message: str, status: int = 0, errors: Optional[List[Dict[str, Any]]] = None,
                 defects: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.errors = errors or []
        self.defects = defects or []

    @property
    def retryable(self) -> bool:
        return self.code in _RETRYABLE or self.status >= 500

    def __repr__(self) -> str:
        return f"WhatsAppError(code={self.code!r}, status={self.status})"


class WhatsAppLimitReached(WhatsAppError, LimitReached):
    """A limit reached (``technas.limits``): ``limit``, ``value``, ``period``, ``retry_after``."""


def _result(status: int, text: str, parse_json: Callable[[], Any]) -> Any:
    try:
        data = parse_json() if text else None
    except ValueError:
        data = None
    if status >= 400:
        if _limits.is_limit(status, data):
            code = str(data.get("code") or "rate_limited") if isinstance(data, dict) else "rate_limited"
            message = str(data.get("message", "")) if isinstance(data, dict) else f"HTTP {status}"
            raise _limits.fill(WhatsAppLimitReached(code, message, status), data)
        if isinstance(data, dict) and "code" in data:
            errors = data.get("errors") if isinstance(data.get("errors"), list) else None
            defects = [str(d) for d in data["defects"]] if isinstance(data.get("defects"), list) else None
            raise WhatsAppError(str(data["code"]), str(data.get("message", "")), status, errors, defects)
        raise WhatsAppError("unavailable" if status >= 500 else "request_refused", f"HTTP {status}", status)
    return data


def _line_path(phone_number_id: Any) -> str:
    # Refused before any call, as the server would (404): the value never reaches a URL.
    if not isinstance(phone_number_id, str) or not _PHONE_NUMBER_ID_RE.fullmatch(phone_number_id):
        raise WhatsAppError("not_found", "phone_number_id is 5 to 30 digits")
    return f"/v1/whatsapp/lines/{phone_number_id}/flow"


_CONNECTOR_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")


def _connectors_path(phone_number_id: Any, name: Any = None) -> str:
    path = _line_path(phone_number_id)[: -len("/flow")] + "/connectors"
    if name is None:
        return path
    if not isinstance(name, str) or not _CONNECTOR_RE.fullmatch(name):
        raise WhatsAppError("not_found", "a connector name is lowercase letters, digits and underscores")
    return f"{path}/{name}"


def _flow(flow: Any) -> Dict[str, Any]:
    if not isinstance(flow, Mapping):
        raise WhatsAppError("invalid_request", "flow is a JSON object: {\"depart\": …, \"etapes\": {…}}")
    return dict(flow)


@dataclass(frozen=True)
class _Call(Generic[T]):
    method: str
    path: str
    parse: Callable[[Any], T]
    body: Optional[Dict[str, Any]] = None


# ── The resources ────────────────────────────────────────────────────────────────────────────

class _Lines:
    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def list(self) -> Lines:
        """Your WhatsApp numbers for this secret's mode (plus the pilot number in test mode)."""
        return self._send(_Call("GET", "/v1/whatsapp/lines", Lines.parse))


class _Flows:
    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def validate(self, flow: Flow, phone_number_id: Optional[str] = None) -> Validation:
        """What would stop this flow, without storing anything. Always answers: read ``valid``.

        With ``phone_number_id``, the flow is also checked against the connectors linked to that number
        (a flow that uses ``"connecteurs": ["beautygo"]`` is refused on a number where it is not linked).
        """
        body: Dict[str, Any] = {"flow": _flow(flow)}
        if phone_number_id is not None:
            _line_path(phone_number_id)
            body["phone_number_id"] = phone_number_id
        return self._send(_Call("POST", "/v1/whatsapp/flows/validate", Validation.parse, body))

    def get(self, phone_number_id: str) -> FlowState:
        """The flow stored on this number, or ``configured=False``."""
        return self._send(_Call("GET", _line_path(phone_number_id), FlowState.parse))

    def put(self, phone_number_id: str, flow: Flow, not_understood: Optional[str] = None) -> FlowState:
        """Store the flow this number plays. ``not_understood``: the answer to a message no step expects.

        A refused flow raises ``WhatsAppError`` with ``code == "invalid_flow"`` and its ``defects``.
        """
        path = _line_path(phone_number_id)
        body: Dict[str, Any] = {"flow": _flow(flow)}
        if not_understood is not None:
            body["not_understood"] = not_understood
        return self._send(_Call("PUT", path, FlowState.parse, body))

    def remove(self, phone_number_id: str) -> FlowState:
        """Remove the flow of this number (``not_found`` if none was stored)."""
        return self._send(_Call("DELETE", _line_path(phone_number_id), FlowState.parse))


class _Connectors:
    """What lets the ``ia`` action of a flow read elsewhere (a salon's services and free slots in BeautyGo…)."""

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def catalog(self) -> List[Connector]:
        """The connectors you can link, and the configuration each one expects."""
        return self._send(_Call("GET", "/v1/whatsapp/connectors",
                                lambda raw: [Connector.parse(x) for x in raw.get("connectors") or []]))

    def list(self, phone_number_id: str) -> LineConnectors:
        """The connectors linked to this number. Secrets are never returned."""
        return self._send(_Call("GET", _connectors_path(phone_number_id), LineConnectors.parse))

    def put(self, phone_number_id: str, name: str, config: Mapping[str, Any]) -> LineConnector:
        """Link (or replace) a connector on this number. The configuration is checked for real before it is stored.

        A refused configuration raises ``WhatsAppError`` with ``code == "invalid_connector"`` and its ``defects``.
        """
        path = _connectors_path(phone_number_id, name)
        if not isinstance(config, Mapping):
            raise WhatsAppError("invalid_request", "config is a JSON object, e.g. {\"cle\": \"bgo_pk_…\"}")
        return self._send(_Call("PUT", path, LineConnector.parse, {"config": dict(config)}))

    def remove(self, phone_number_id: str, name: str) -> LineConnector:
        """Unlink a connector from this number (``not_found`` if it was not linked)."""
        return self._send(_Call("DELETE", _connectors_path(phone_number_id, name), LineConnector.parse))


# ── The ready-made salon bot ─────────────────────────────────────────────────────────────────

def salon_flow(salon_name: Optional[str] = None, *, welcome: Optional[str] = None, instruction: Optional[str] = None,
               handoff: Optional[str] = None, home_word: str = "debut") -> Flow:
    """A complete flow for a beauty salon whose number has the ``beautygo`` connector linked.

    Welcome menu, services and prices, free slots, the booking link (it opens the booking in
    BeautyGo, deposit included when the salon asks for one), and a hand-off to a person. It is a
    plain dict: change the texts, add steps, then ``flows.put`` it. Nothing here calls the network.

    The first message goes straight to the AI (a real question gets a real answer); a greeting or
    ``home_word`` shows the menu. On the shared pilot number ``menu`` belongs to Technas, hence
    ``debut`` by default.
    """
    name = (salon_name or "").strip()
    chez = f" chez {name}" if name else ""
    consigne = instruction or (
        "Tu accueilles les clientes d'un salon de beauté. Présente les soins et leurs prix, propose des créneaux "
        "libres, puis envoie le lien de réservation. Ne dis jamais qu'un rendez-vous est pris : il l'est une fois "
        "confirmé dans BeautyGo. Reste chaleureuse et brève.")
    assistant: AIAction = {"type": "ia", "connecteurs": ["beautygo"], "consigne": consigne}
    return {
        "depart": "assistant",
        "mots": {home_word: "accueil", "bonjour": "accueil", "bonsoir": "accueil", "salut": "accueil",
                 "hello": "accueil", "conseiller": "humain"},
        "etapes": {
            "accueil": {
                "actions": [{"type": "choix",
                             "texte": welcome or (f"Bonjour {{prenom}} 👋 Bienvenue{chez}. Je vous présente nos soins et "
                                                  "leurs prix, je vous propose un créneau et je vous envoie le lien pour "
                                                  "réserver. Écrivez votre question, ou choisissez :"),
                             "choix": [{"id": "soins", "titre": "Soins et prix"},
                                       {"id": "rdv", "titre": "Prendre rendez-vous"},
                                       {"id": "humain", "titre": "Parler à quelqu'un"}]}],
                "suite": {"soins": "soins", "rdv": "rdv", "humain": "humain", "*": "assistant"},
            },
            "soins": {"actions": [{**assistant, "question": "Quels sont vos soins et vos prix ?"}],
                      "suite": {"*": "assistant"}},
            "rdv": {"actions": [{"type": "texte", "texte": "Avec plaisir. Pour quel soin, et quel jour vous "
                                                           "arrangerait ? Je regarde les créneaux libres."}],
                    "suite": {"*": "assistant"}},
            "assistant": {"actions": [assistant], "suite": {"*": "assistant"}},
            "humain": {"actions": [{"type": "humain",
                                    "texte": handoff or "Je préviens l'équipe : quelqu'un vous répond ici dès que "
                                                        "possible."}]},
        },
    }


class WhatsApp:
    """``lines``, ``flows`` and ``connectors``. Created by ``Technas().whatsapp``, or on its own with the same options."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        # The secret is read at the first call: importing without environment variables breaks nothing.
        self.__raw = secret
        self.__api_key: Optional[str] = None
        self.__mode: Optional[str] = None
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.Client(timeout=timeout)
        self._owns_http = http_client is None
        self.lines = _Lines(self._send)
        self.flows = _Flows(self._send)
        self.connectors = _Connectors(self._send)

    def __repr__(self) -> str:
        return f"WhatsApp(base_url={self._base_url!r})"

    def _key(self) -> str:
        if self.__api_key is None:
            raw = self.__raw
            if raw is None:
                raw = _resolve_secret()
            match = _SECRET_RE.match(raw or "")
            if not match:
                # Never quote the value received: it would end up in logs.
                raise WhatsAppError("invalid_secret", f"Technas secret missing or malformed. Run `technas login <code>` (the line is in the Console), or check the {SECRET_ENVS[0]} variable.")
            self.__mode, self.__api_key = match.group(1), match.group(2)
        return self.__api_key

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret: test numbers and the shared pilot number only."""
        self._key()
        return self.__mode == "test"

    def _send(self, call: _Call[T]) -> T:
        headers = {"Authorization": f"Bearer {self._key()}", "User-Agent": _USER_AGENT}
        if call.body is not None:
            headers["Content-Type"] = "application/json"
        try:
            response = self._http.request(call.method, self._base_url + call.path, json=call.body, headers=headers)
        except httpx.HTTPError as exc:
            raise WhatsAppError("unavailable", "Technas could not be reached") from exc
        return call.parse(_result(response.status_code, response.text, response.json))

    def salon_bot(self, phone_number_id: str, beautygo_key: str, *, salon_name: Optional[str] = None,
                  welcome: Optional[str] = None, instruction: Optional[str] = None,
                  handoff: Optional[str] = None, home_word: str = "debut") -> Flow:
        """A ready-made salon bot from a BeautyGo public key (``bgo_pk_…``).

        Links the ``beautygo`` connector to the number (the key is checked for real: a wrong one raises
        ``invalid_connector``), then returns ``salon_flow`` with the salon's name as BeautyGo gives it.
        Nothing is stored on the number yet: edit the flow if you wish, then ``flows.put`` it.
        """
        linked = self.connectors.put(phone_number_id, "beautygo", {"cle": beautygo_key})
        name = salon_name or linked.preview.get("nom")
        return salon_flow(name if isinstance(name, str) else None, welcome=welcome, instruction=instruction,
                          handoff=handoff, home_word=home_word)

    def reply_window(self, number: str) -> ReplyWindow:
        """Until when a free message may still go to ``number`` (``"+22890123456"`` or ``"22890123456"``).

        ``window.open``, ``window.until`` (UTC). Only a person who wrote to a number of this app has one: any
        other number reads as closed. The number travels in the body, never in the address.
        """
        if not isinstance(number, str) or not _WA_NUMBER_RE.fullmatch(number.replace(" ", "")):
            raise WhatsAppError("invalid_request", "number is an international number of 5 to 30 digits, with or "
                                                   "without its +, e.g. \"+22890123456\"")
        return self._send(_Call("POST", "/v1/whatsapp/reply-window", ReplyWindow.parse, {"to": number.replace(" ", "")}))

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "WhatsApp":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
