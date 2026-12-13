"""``t.whatsapp.calls``: the voice that answers the WhatsApp calls of a number, and its keypad.

    from technas import Technas, Key, Voice
    from technas.whatsapp import Keypad

    t = Technas()
    t.whatsapp.calls.put(
        "1234567890",
        instructions="You answer for Salon Awa. Opening hours: Monday to Saturday, 8 am to 7 pm.",
        greeting="Salon Awa, bonjour !",
        voice=Voice.NINA,
        keypad=Keypad.to_voice(accept=[Key.ONE, Key.TWO]),
    )

During a call the caller can open the keypad of the phone and press keys. A number chooses what
happens to them, one of three:

- ``Keypad.to_voice()``: the voice learns each key and answers it, following ``instructions``;
- ``Keypad.to_voice_and_app(url)``: the keys are also handed to your server, and what your server
  answers is given to the voice;
- ``Keypad.to_app(url)``: the keys go to your server only. The voice never sees them: the choice
  for a code (an order number, a PIN).

Without ``keypad``, keys are ignored. Keys typed in one go (a code, then ``#``) arrive together.
Keys can be a secret: this module never logs them, and ``repr()`` of an event hides them.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple, Type, Union

from .names import Key

__all__ = ["ALL_KEYS", "Keypad", "CallAnswering", "KeysPressed", "SIGNATURE_HEADER"]

#: The twelve keys, in the order of a keypad.
ALL_KEYS: Tuple[Key, ...] = tuple(Key)
#: The header that signs what Technas sends to ``deliver_to``.
SIGNATURE_HEADER = "X-Technas-Signature"
DEFAULT_TOLERANCE_S = 300
INSTRUCTIONS_MAX = 8000
GREETING_MAX = 300
NOTE_MAX = 2000
_KEYS_EVENT = "whatsapp.call.keys_pressed"


@dataclass(frozen=True)
class Keypad:
    """What happens to the keys a caller presses. Build it with one of the three constructors."""

    #: The voice learns the keys and answers them.
    tell_voice: bool = True
    #: Your HTTPS address that receives the keys (``calls.keys_pressed`` reads what arrives). None: not handed over.
    deliver_to: Optional[str] = None
    #: The keys you keep. The others are ignored.
    accept: Tuple[Key, ...] = ALL_KEYS

    @staticmethod
    def to_voice(accept: Iterable[Union[Key, str]] = ALL_KEYS) -> "Keypad":
        """Say the keys to the voice."""
        return Keypad(True, None, tuple(accept))  # type: ignore[arg-type]

    @staticmethod
    def to_voice_and_app(deliver_to: str, accept: Iterable[Union[Key, str]] = ALL_KEYS) -> "Keypad":
        """Hand the keys to your server, and say them to the voice with what your server answered."""
        return Keypad(True, deliver_to, tuple(accept))  # type: ignore[arg-type]

    @staticmethod
    def to_app(deliver_to: str, accept: Iterable[Union[Key, str]] = ALL_KEYS) -> "Keypad":
        """Hand the keys to your server and hide them from the voice (a code, a PIN)."""
        return Keypad(False, deliver_to, tuple(accept))  # type: ignore[arg-type]


@dataclass(frozen=True)
class CallAnswering:
    """What a number does with its calls. ``configured`` False: nobody answers."""

    phone_number_id: str
    configured: bool
    instructions: Optional[str] = None
    greeting: Optional[str] = None
    voice: Optional[str] = None
    keypad: Optional[Keypad] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "CallAnswering":
        pad = raw.get("keypad")
        keypad = None
        if isinstance(pad, Mapping):
            # A key this version does not know is left out: a newer server never breaks you.
            keys = tuple(k for k in (_key_or_none(x) for x in pad.get("accept") or ALL_KEYS) if k is not None)
            keypad = Keypad(bool(pad.get("tell_voice", True)), pad.get("deliver_to") or None, keys)
        return CallAnswering(phone_number_id=str(raw["phone_number_id"]), configured=bool(raw.get("configured")),
                             instructions=raw.get("instructions"), greeting=raw.get("greeting"),
                             voice=raw.get("voice"), keypad=keypad)


@dataclass(frozen=True)
class KeysPressed:
    """The keys a caller pressed in one go, in the order pressed. Delivered to ``Keypad.deliver_to``."""

    call_id: str
    phone_number_id: str
    keys: Tuple[Key, ...] = field(repr=False)
    #: Your own reference for this call, when you gave one.
    reference: Optional[str] = None

    @property
    def digits(self) -> str:
        """The keys as one string: ``"42#"``. Do not log it: it can be a code."""
        return "".join(k.value for k in self.keys)

    def __repr__(self) -> str:  # never the keys
        return f"KeysPressed(call_id={self.call_id!r}, keys=<{len(self.keys)} hidden>)"

    @staticmethod
    def reply(note: Optional[str] = None) -> Dict[str, Any]:
        """The JSON body your route answers with (status 200). ``note``: what the voice should know
        about these keys ("order 42 is ready"). It is used only when the keypad tells the voice."""
        return {} if not note else {"note": str(note)[:NOTE_MAX]}


def _key_or_none(value: Any) -> Optional[Key]:
    try:
        return Key(value.value if isinstance(value, Key) else value)
    except ValueError:
        return None


def sign(body: Union[str, bytes], webhook_secret: str, timestamp: Optional[int] = None) -> str:
    """The value of ``X-Technas-Signature`` for this body (for your tests)."""
    raw = body.encode("utf-8") if isinstance(body, str) else bytes(body)
    ts = int(time.time()) if timestamp is None else int(timestamp)
    digest = hmac.new(webhook_secret.encode("utf-8"), f"{ts}.".encode("utf-8") + raw, hashlib.sha256).hexdigest()
    return f"t={ts},s={digest}"


class _Calls:
    """Created by ``WhatsApp``. ``error`` is ``WhatsAppError``; ``call`` builds a request."""

    def __init__(self, send: Callable[[Any], Any], call: Callable[..., Any], line_id: Callable[[Any], str],
                 webhook_secret: Callable[[], str], error: Type[Exception]) -> None:
        self._send = send
        self._call = call
        self._line_id = line_id
        self._webhook_secret = webhook_secret
        self._error = error

    def _path(self, phone_number_id: Any) -> str:
        return f"/v1/whatsapp/lines/{self._line_id(phone_number_id)}/calls"

    def _refuse(self, message: str) -> Exception:
        return self._error("invalid_request", message)  # type: ignore[call-arg]

    def _keypad(self, keypad: Any) -> Dict[str, Any]:
        if not isinstance(keypad, Keypad):
            raise self._refuse("keypad is a Keypad: Keypad.to_voice(), Keypad.to_voice_and_app(url) or Keypad.to_app(url)")
        accept: List[str] = []
        for value in keypad.accept if isinstance(keypad.accept, (list, tuple)) else ():
            key = _key_or_none(value)
            if key is None:
                # The value is not quoted: nothing typed on a keypad ends up in a message.
                raise self._refuse("keypad.accept holds keys only: Key.ZERO to Key.NINE, Key.STAR, Key.HASH")
            if key.value not in accept:
                accept.append(key.value)
        if not accept:
            raise self._refuse("keypad.accept is empty: leave it out to keep the twelve keys")
        url = keypad.deliver_to
        if url is not None and not (isinstance(url, str) and url.startswith("https://") and len(url) <= 500
                                    and "?" not in url and "#" not in url and not any(c.isspace() for c in url)):
            raise self._refuse("keypad.deliver_to is an https:// address, without query string")
        if not keypad.tell_voice and url is None:
            raise self._refuse("a keypad hidden from the voice and handed to nobody does nothing: give deliver_to")
        out: Dict[str, Any] = {"tell_voice": bool(keypad.tell_voice), "accept": accept}
        if url is not None:
            out["deliver_to"] = url
        return out

    def get(self, phone_number_id: str) -> CallAnswering:
        """What this number does with its calls, or ``configured=False``."""
        return self._send(self._call("GET", self._path(phone_number_id), CallAnswering.parse))

    def put(self, phone_number_id: str, *, instructions: str, greeting: Optional[str] = None,
            voice: Optional[str] = None, keypad: Optional[Keypad] = None) -> CallAnswering:
        """Make a voice answer the calls of this number.

        ``instructions``: who the voice is and what it knows (8,000 characters at most).
        ``greeting``: its first sentence. ``voice``: a ``Voice`` (the default one if left out).
        ``keypad``: what happens to the keys the caller presses (ignored if left out).
        """
        path = self._path(phone_number_id)
        if not isinstance(instructions, str) or not instructions.strip() or len(instructions) > INSTRUCTIONS_MAX:
            raise self._refuse(f"instructions is a text of 1 to {INSTRUCTIONS_MAX} characters")
        body: Dict[str, Any] = {"instructions": instructions}
        if greeting is not None:
            if not isinstance(greeting, str) or not greeting.strip() or len(greeting) > GREETING_MAX:
                raise self._refuse(f"greeting is a text of 1 to {GREETING_MAX} characters")
            body["greeting"] = greeting
        if voice is not None:
            body["voice"] = str(voice)
        if keypad is not None:
            body["keypad"] = self._keypad(keypad)
        return self._send(self._call("PUT", path, CallAnswering.parse, body))

    def remove(self, phone_number_id: str) -> CallAnswering:
        """Stop answering the calls of this number (``not_found`` if nothing was set)."""
        return self._send(self._call("DELETE", self._path(phone_number_id), CallAnswering.parse))

    def keys_pressed(self, body: Union[str, bytes], signature: Optional[str], *,
                     tolerance_seconds: int = DEFAULT_TOLERANCE_S, now: Optional[int] = None) -> KeysPressed:
        """Read what Technas sent to ``deliver_to``: checks the signature on the RAW body, then
        returns the keys. Answer with ``KeysPressed.reply(...)`` as JSON, status 200.

        ``signature`` is the ``X-Technas-Signature`` header. A wrong, missing or old signature
        raises ``WhatsAppError`` with ``code == "invalid_signature"``: answer 400 and do nothing.
        """
        raw = body.encode("utf-8") if isinstance(body, str) else bytes(body)
        parts = dict(p.split("=", 1) for p in (signature or "").strip().split(",") if "=" in p)
        stamp, digest = parts.get("t", ""), parts.get("s", "")
        if not stamp.isdigit() or not digest:
            raise self._error("invalid_signature", "Signature missing or malformed")  # type: ignore[call-arg]
        current = int(time.time()) if now is None else int(now)
        if abs(current - int(stamp)) > tolerance_seconds:
            raise self._error("invalid_signature", "Signature too old")  # type: ignore[call-arg]
        expected = hmac.new(self._webhook_secret().encode("utf-8"), f"{stamp}.".encode("utf-8") + raw,
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, digest.lower()):
            raise self._error("invalid_signature", "Signature does not match")  # type: ignore[call-arg]
        try:
            data = json.loads(raw)
        except ValueError:
            data = None
        if not isinstance(data, dict) or data.get("type") != _KEYS_EVENT or not isinstance(data.get("keys"), list):
            raise self._refuse("this body is not a whatsapp.call.keys_pressed event")
        keys = tuple(k for k in (_key_or_none(x) for x in data["keys"]) if k is not None)
        reference = data.get("reference")
        return KeysPressed(call_id=str(data.get("call_id", "")), phone_number_id=str(data.get("phone_number_id", "")),
                           keys=keys, reference=str(reference) if reference is not None else None)
