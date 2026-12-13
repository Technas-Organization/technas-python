"""``t.whatsapp``: the conversation flows your WhatsApp numbers play, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    t.whatsapp.lines.list()                         # your numbers (and the pilot one in test mode)
    t.whatsapp.flows.validate(flow)                 # what would stop this flow, without storing it
    t.whatsapp.flows.put("1234567890", flow, not_understood="Sorry, type menu.")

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
from typing import Any, Callable, Dict, Generic, List, Literal, Mapping, Optional, TypedDict, TypeVar, Union

import httpx

from ._calls import ALL_KEYS, CallAnswering, Keypad, KeysPressed, _Calls
from ._version import __version__
from .names import Key

__all__ = [
    "WhatsApp", "WhatsAppError",
    "Line", "Lines", "Validation", "FlowState",
    "Flow", "Step", "Action", "TextAction", "ChoiceAction", "Choice", "MediaAction", "LinkAction",
    "PaymentAction", "HumanAction", "AIAction",
    "Key", "ALL_KEYS", "Keypad", "CallAnswering", "KeysPressed",
]

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
#: What the server accepts as a line id: 5 to 30 digits. Anything else is refused before any call.
_PHONE_NUMBER_ID_RE = re.compile(r"[0-9]{5,30}")
_RETRYABLE = {"rate_limited", "unavailable"}
_USER_AGENT = f"technas-python/{__version__}"

T = TypeVar("T")


# ── The flow you write (plain dicts; these types only help your editor) ──────────────────────

class TextAction(TypedDict):
    type: Literal["texte"]
    texte: str


class _ChoiceBase(TypedDict):
    id: str
    titre: str


class Choice(_ChoiceBase, total=False):
    description: str


class _ChoiceActionBase(TypedDict):
    type: Literal["choix"]
    texte: str
    choix: List[Choice]


class ChoiceAction(_ChoiceActionBase, total=False):
    #: The label of the list button, when there are more choices than buttons.
    bouton: str


class _MediaActionBase(TypedDict):
    type: Literal["media"]
    genre: Literal["image", "document", "video", "audio"]
    url: str


class MediaAction(_MediaActionBase, total=False):
    legende: str


class LinkAction(TypedDict):
    type: Literal["lien"]
    texte: str
    bouton: str
    url: str


class PaymentAction(TypedDict):
    """Technas creates the payment link: no ``url`` here. ``montant`` in the smallest unit."""

    type: Literal["paiement"]
    texte: str
    bouton: str
    montant: int
    devise: str


class _HumanActionBase(TypedDict):
    type: Literal["humain"]


class HumanAction(_HumanActionBase, total=False):
    texte: str


class _AIActionBase(TypedDict):
    type: Literal["ia"]


class AIAction(_AIActionBase, total=False):
    """The AI answers the person's LAST text message, from the information set in the console.

    ``consigne``: an optional instruction (500 characters at most), e.g. "Réponds en deux phrases.".
    Only in a step that waits for free text (never the starting step). When it does not know, or
    when AI is off or out of credits, the hand-off message is sent: never silence.
    """

    consigne: str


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


# ── Errors ───────────────────────────────────────────────────────────────────────────────────

class WhatsAppError(Exception):
    """An error returned by Technas, or caught before any call (``status`` is then 0).

    ``code`` is stable: test it, not the message (``not_found``, ``line_taken``, ``too_large``,
    ``invalid_flow``, ``invalid_request``, ``rate_limited``…). ``invalid_flow`` carries
    ``defects``: what to fix, one sentence each. ``invalid_request`` carries ``errors``.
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


def _result(status: int, text: str, parse_json: Callable[[], Any]) -> Any:
    try:
        data = parse_json() if text else None
    except ValueError:
        data = None
    if status >= 400:
        if isinstance(data, dict) and "code" in data:
            errors = data.get("errors") if isinstance(data.get("errors"), list) else None
            defects = [str(d) for d in data["defects"]] if isinstance(data.get("defects"), list) else None
            raise WhatsAppError(str(data["code"]), str(data.get("message", "")), status, errors, defects)
        raise WhatsAppError("unavailable" if status >= 500 else "request_refused", f"HTTP {status}", status)
    return data


def _line_id(phone_number_id: Any) -> str:
    # Refused before any call, as the server would (404): the value never reaches a URL.
    if not isinstance(phone_number_id, str) or not _PHONE_NUMBER_ID_RE.fullmatch(phone_number_id):
        raise WhatsAppError("not_found", "phone_number_id is 5 to 30 digits")
    return phone_number_id


def _line_path(phone_number_id: Any) -> str:
    return f"/v1/whatsapp/lines/{_line_id(phone_number_id)}/flow"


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

    def validate(self, flow: Flow) -> Validation:
        """What would stop this flow, without storing anything. Always answers: read ``valid``."""
        return self._send(_Call("POST", "/v1/whatsapp/flows/validate", Validation.parse, {"flow": _flow(flow)}))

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


class WhatsApp:
    """``lines``, ``flows`` and ``calls``. Created by ``Technas().whatsapp``, or on its own with the same options."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        # The secret is read at the first call: importing without environment variables breaks nothing.
        self.__raw = secret
        self.__api_key: Optional[str] = None
        self.__mode: Optional[str] = None
        self.__webhook: Optional[str] = None
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.Client(timeout=timeout)
        self._owns_http = http_client is None
        self.lines = _Lines(self._send)
        self.flows = _Flows(self._send)
        self.calls = _Calls(self._send, _Call, _line_id, self._webhook_secret, WhatsAppError)

    def __repr__(self) -> str:
        return f"WhatsApp(base_url={self._base_url!r})"

    def _key(self) -> str:
        if self.__api_key is None:
            raw = self.__raw
            if raw is None:
                raw = next((os.environ[name] for name in SECRET_ENVS if os.environ.get(name)), None)
            match = _SECRET_RE.match(raw or "")
            if not match:
                # Never quote the value received: it would end up in logs.
                raise WhatsAppError("invalid_secret", f"Technas secret missing or malformed. Check the {SECRET_ENVS[0]} variable.")
            self.__mode, self.__api_key, self.__webhook = match.group(1), match.group(2), match.group(3)
        return self.__api_key

    def _webhook_secret(self) -> str:
        self._key()
        return self.__webhook or ""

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

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "WhatsApp":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
