"""``t.functions``: host the code of your WhatsApp bot at Technas, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    fn = t.functions.deploy("./suivi_commande")     # loads the bot, installs its packages, zips, puts it in service
    t.functions.secrets.put(fn.name, {"CLE_API": "…"})
    run = t.functions.invoke(fn.name, message_event("42"))
    t.functions.logs(fn.name)                       # the last runs
    t.functions.rollback(fn.name)                   # back to the previous version
    for handoff in t.functions.handoffs():          # who the bot handed over to your team
        if handoff.waiting:
            t.functions.hand_back(handoff.number)   # the bot answers this person again

A function is a folder: ``technas.json`` (the runtime and the entry file) and your code, written with
``technas.bot`` (``Bot``, ``Reply``…). Before deploying: ``check("./suivi_commande")`` verifies everything
and sends nothing; ``run_local("./suivi_commande", message_event("42"))`` plays the bot on your machine.
The same things from a terminal: the ``technas`` command (``technas guide`` tells everything).

Hosted functions are open to every account. ``unavailable`` means hosting is stopped for the moment
at Technas.

This module needs neither ``technas-pay`` nor ``technas-accounts``.
"""

from __future__ import annotations

import ast
import base64
import contextlib
import fnmatch
import dataclasses
import hashlib
import importlib.metadata
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable, ClassVar, Dict, Generic, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple, TypeVar, Union


import httpx

from ._version import __version__
from .login import resolve_secret as _resolve_secret
from . import limits as _limits
from .limits import LimitReached

__all__ = [
    "FunctionOutcome", "Runtime", "SettingType", "StarSaleStatus", "StarSaleHolder", "ListingSource", "AlertSource", "EventType",
    "Functions", "FunctionsError", "Function", "FunctionVersion", "FunctionTracks", "Tracks", "TestTrack", "TrackStats", "Tester",
    "Feedback", "MAX_TESTERS_PER_CALL", "FunctionSetting", "ListingSummary", "ListingState", "ListingStatus", "qr_text", "Log", "Invocation",
    "ChannelLink", "ChannelLinkResult", "ConnectedAccount", "parse_channel_return", "channel_connected_event", "sale_event",
    "BotSales", "StarSale", "StarSales",
    "CHANNEL_CONNECTED_EVENT", "LINK_CHANNELS", "MIN_LINK_SECONDS", "MAX_LINK_SECONDS",
    "Handoffs", "Handoff", "HandoffBy", "HandoffMessage", "Envelope", "EnvelopePeriod", "Zone", "MessageCategory",
    "MessagePrice", "RateCard", "OwnNumber", "EnvelopeAlertSent", "CountryRules",
    "Check", "read_manifest", "pack", "check", "install_packages", "run_local", "message_event", "tool_event",
    "call_start_event", "call_speech_event", "call_keys_event", "call_video_event", "call_camera_event", "call_microphone_event", "call_interrupted_event", "call_stream_event", "STREAM_EVENT", "SHOW_EVENT", "MIN_STREAM_FPS", "MAX_STREAM_FPS", "MIN_STREAM_ANNOUNCE", "MAX_STREAM_ANNOUNCE", "call_end_event", "before_reply_event", "tool_call_event",
    "after_reply_event", "unknown_event", "due_event", "callback_event", "status_event", "web_event", "FunctionWeb", "CALL_EVENTS",
    "AI_EVENTS", "DUE_EVENT", "CALLBACK_EVENT", "STATUS_EVENT", "LIMIT_EVENT", "LIMIT_NEAR_EVENT", "SALE_PAID_EVENT", "SALE_REFUNDED_EVENT", "ACCOUNT_CHANGED_EVENT", "ENVELOPE_EVENT", "STATUSES", "WEB_EVENT",
    "WEB_METHODS", "MAX_INSTRUCTIONS",
    "MANIFEST", "REQUIREMENTS", "MAX_ARCHIVE_BYTES", "MAX_UNPACKED_BYTES", "MAX_FILES", "EVENTS", "RUNTIMES",
]

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
_RETRYABLE = {"rate_limited", "unavailable"}
_USER_AGENT = f"technas-python/{__version__}"

#: The manifest file, at the root of the folder you deploy.
MANIFEST = "technas.json"
#: The limits of the archive, checked before any call.
MAX_ARCHIVE_BYTES = 10 * 1024 * 1024
MAX_UNPACKED_BYTES = 50 * 1024 * 1024
MAX_FILES = 5000
RUNTIMES = ("python", "node")
#: Voice calls: what a bot with ``@bot.on_call_start``, ``@bot.on_call_speech``, ``@bot.on_call_keys``,
#: ``@bot.on_call_video`` (an image of the camera, in a video call), ``@bot.on_call_camera`` (the camera turned off
#: or back on), ``@bot.on_call_microphone`` (the microphone muted or opened again, in any call),
#: ``@bot.on_call_interrupted`` (the caller cut the assistant off), ``@bot.on_call_stream`` (your server connected to
#: the live stream, left it, another was refused, or a person stopped it) and ``@bot.on_call_end`` receives.
CALL_EVENTS = ("call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone", "call.interrupted",
               "call.stream_state", "call.end")
#: The live stream of a call (``bot.call_stream(…)``): listed in ``evenements`` to ask for it, never received as
#: an event. Technas then offers ``stream`` in ``call.start``.
STREAM_EVENT = "call.stream"
#: An image shown in the video of a call by the bot (``bot.call_show()``, ``Say(…).show(url)``): listed in
#: ``evenements`` to ask for it, never received as an event. Technas then says ``can_show`` in each event of a call.
SHOW_EVENT = "call.show"
#: The groups of Technas Chat (``bot.group_chats()``): listed in ``evenements`` to ask for them, never received as
#: an event. Technas then hands over the messages written to the bot in a group, with ``group`` in the event.
GROUPS_EVENT = "technas_chat.groups"
#: The calls of a group of Technas Chat (``bot.group_calls()``): listed in ``evenements`` to ask for them, never
#: received as an event. Technas then says ``call_group``, ``participants`` and ``speaker`` in the events of a call.
GROUP_CALLS_EVENT = "technas_chat.group_calls"
#: Images a second of the stream of a call (``flux.images_par_s``), and the characters of its announcement
#: (``flux.annonce``, once stripped).
MIN_STREAM_FPS, MAX_STREAM_FPS = 1, 15
MIN_STREAM_ANNOUNCE, MAX_STREAM_ANNOUNCE = 10, 300
#: Seconds between two images of the camera (``camera.intervalle_s``, ``@bot.on_call_video(every=…)``).
MIN_VIDEO_EVERY, MAX_VIDEO_EVERY = 1, 60
#: How an entry on the keypad ends (``call.keys``): ``#``, 3 seconds without a key, 32 keys.
_KEYS_ENDS = ("terminator", "timeout", "max")
#: Where a call takes place (``channel`` of the four call events). An older Technas says nothing: ``whatsapp``.
_CALL_CHANNELS = ("whatsapp", "phone", "technas_chat")
#: The Technas AI: ``@bot.before_reply``, ``@bot.on_tool_call``, ``@bot.after_reply``, ``@bot.on_unknown``.
AI_EVENTS = ("ai.before_reply", "ai.tool_call", "ai.after_reply", "ai.unknown")
#: A web app (``technas.web``): the one event it receives. A function is either a bot or a web app.
WEB_EVENT = "web.request"
#: A reminder asked with ``ctx.later(…)``: what a bot with ``@bot.on_due`` receives.
DUE_EVENT = "task.due"
#: A return address asked with ``ctx.callback(…)`` was called, or expired: what a bot with ``@bot.on_callback``
#: receives.
CALLBACK_EVENT = "task.callback"
#: Meta tells how a tracked message went (``Reply.track(key)``): what a bot with ``@bot.on_status`` receives.
STATUS_EVENT = "whatsapp.status"
#: The statuses Meta sends. ``read`` never comes when the person turned read receipts off: never wait for it.
STATUSES = ("sent", "delivered", "read", "failed")
#: A person went past a limit of ``bot.limits(PerUser(…))``: what a bot with ``@bot.on_limit`` receives.
LIMIT_EVENT = "limit.reached"
#: A scheduled task is due (``@bot.on_schedule``): what a bot with ``planifiees`` receives.
SCHEDULE_EVENT = "schedule.run"
#: The envelope of the account crossed a threshold of ``@bot.on_envelope``.
ENVELOPE_EVENT = "envelope.threshold"
#: A limit of calls is nearly reached (``bot.limits(…, call_alerts=[LimitAlert.percent(80)])``): what a bot with
#: ``@bot.on_limit_near`` receives.
LIMIT_NEAR_EVENT = "limit.near"
#: A WhatsApp number, an Instagram account or a Facebook page was just connected with a link (``t.functions.channels.link``): what a
#: bot with ``@bot.on_channel_connected`` receives.
CHANNEL_CONNECTED_EVENT = "channel.connected"
#: A payment in Telegram Stars is received, or given back: what a bot with ``@bot.on_paid`` or ``@bot.on_refunded``
#: receives (``technas.sales``).
SALE_PAID_EVENT, SALE_REFUNDED_EVENT = "sale.paid", "sale.refunded"
#: A conversation joined or left an account: what a bot with ``@bot.on_account_change`` receives.
ACCOUNT_CHANGED_EVENT = "account.changed"
#: The channels whose account is connected with a link.
LINK_CHANNELS = ("instagram", "messenger", "whatsapp")
#: How long a link of ``t.functions.channels.link`` may stay valid, in seconds: 5 minutes to 24 hours.
MIN_LINK_SECONDS, MAX_LINK_SECONDS = 300, 86400
MESSAGE_EVENTS = ("whatsapp.message", "instagram.message", "messenger.message", "telegram.message",
                  "technas_chat.message")
EVENTS = MESSAGE_EVENTS + ("connector.tool",) + CALL_EVENTS + AI_EVENTS + (DUE_EVENT, CALLBACK_EVENT, STATUS_EVENT,
                                                                             CHANNEL_CONNECTED_EVENT,
                                                                             LIMIT_EVENT, SCHEDULE_EVENT, ENVELOPE_EVENT,
                                                                             LIMIT_NEAR_EVENT, SALE_PAID_EVENT,
                                                                             SALE_REFUNDED_EVENT, ACCOUNT_CHANGED_EVENT)
#: The methods a route of a web app answers.
WEB_METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
#: Routes and origins of one web app, characters of a path, bytes of the body of a request (the rules of ``technas.web``).
MAX_WEB_ROUTES, MAX_WEB_ORIGINS, MAX_WEB_PATH, MAX_WEB_BODY_BYTES = 20, 5, 200, 16 * 1024
MIN_TIMEOUT_S, MAX_TIMEOUT_S = 1, 30
#: With tools (``outils``), calls (``call.*``) or steps into the AI (``ai.*``), a run has 6 seconds at most.
MAX_TOOL_TIMEOUT_S = 6
#: Who answers a voice call (``"appels": {"mode": …}``): our AI with the tools of the bot, or its code.
CALL_MODES = ("code", "ia")
#: In mode ``ia``: the tools the voice carries during a call, the same as in writing (plus the hand-off of Technas).
MAX_CALL_TOOLS = 8
#: Characters of ``consignes`` (``bot.instructions(…)``).
MAX_INSTRUCTIONS = 2000
#: Characters of the id of a message quoted (`reply_to`, and what `Reply.quote` sends).
MAX_QUOTE = 200
MAX_MEMORY_MB = 128
MAX_TOOLS = 8
MAX_FALLBACK = 300
#: The packages a python bot needs, installed INTO the archive by ``deploy``.
REQUIREMENTS = "requirements.txt"
#: Where the command keeps what it may rebuild (installed packages, the memory of local runs). Never in the archive.
CACHE_DIR = ".technas"
#: What ``ctx.db`` keeps between two runs on this machine, in ``CACHE_DIR``.
DB_FILE = "db.json"
#: The server: Linux x86_64, Python 3.13. Ready-made wheels only: nothing is compiled on your machine.
_PIP_TARGET = ("--platform", "manylinux2014_x86_64", "--python-version", "3.13", "--implementation", "cp",
               "--only-binary=:all:", "--upgrade")
PIP_TIMEOUT = 120.0
#: The secret of a bot created with ``Bot(…, sdk=True)``: what ``ctx.technas`` connects with. ``deploy`` stores it.
KEY_SECRET = "TECHNAS_SECRET"
_COMPLETE = ".technas-complete"
#: Putting a version in service can take a while: the deploy call waits this long (seconds).
DEPLOY_TIMEOUT = 60.0

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
#: The number of a person, once its spaces are removed: its digits, with or without the "+".
_NUMBER_RE = re.compile(r"\+?([0-9]{6,15})")
#: A person who writes on another channel has no number there: Technas gives them an id (``instagram-1784…``), and
#: on Technas Chat their account (``tc-`` then a UUID).
_CHANNEL_PERSON = re.compile(r"(?:instagram|messenger|telegram)-[0-9]{5,30}"
                             r"|tc-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
#: The address of a team: one address, nothing around it (the same rule as ``technas.bot.Team``).
#: A person of Technas Chat alone: who may be a tester without a phone number.
_CHAT_PERSON = re.compile(r"tc-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_EMAIL_RE = re.compile(r"[^@\s,;<>\"()]+@[^@\s,;<>\"()]+\.[^@\s,;<>\"().]+")
MAX_TEAM_EMAIL = 254
#: Never in the archive. ``node_modules`` is NOT here: your dependencies leave with your code.
_EXCLUDED_DIRS = {".git", "__pycache__", ".venv", "venv", CACHE_DIR, ".pytest_cache"}
_EXCLUDED_FILES = (".env*", "*.pyc", ".DS_Store")

T = TypeVar("T")


# ── What the API returns. Unknown fields are ignored: a newer server never breaks you. ───────

#: The longest note of a version.
NOTE_MAX = 500


def _version_note(note: Any) -> str:
    if note is None:
        return ""
    if not isinstance(note, str) or len(note) > NOTE_MAX or any(ord(c) < 32 and c not in "\n\t" for c in note):
        raise FunctionsError("invalid_request", f"note is a text of {NOTE_MAX} characters at most: what this version changes")
    return note.strip()


#: The tracks, and the French words read too (`technas deploy --track interne`).
_TRACKS = {"internal": "internal", "external": "external", "production": "production",
           "interne": "internal", "externe": "external"}
#: The numbers one call adds to the internal test, at most.
MAX_TESTERS_PER_CALL = 100


def _track(value: Any, *allowed: str) -> str:
    named = _TRACKS.get(str(getattr(value, "value", value)))
    if named is None or (allowed and named not in allowed):
        raise FunctionsError("invalid_request", "track is " + " or ".join(allowed or ("internal", "external", "production")))
    return named


@dataclass(frozen=True)
class FunctionTracks:
    """The version each track serves. ``None``: no version there."""

    internal: Optional[int] = None
    external: Optional[int] = None
    production: Optional[int] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "FunctionTracks":
        return FunctionTracks(**{t: raw.get(t) if isinstance(raw.get(t), int) else None
                                 for t in ("internal", "external", "production")})


@dataclass(frozen=True)
class Tester:
    """A person of a test. ``number``: only for the internal test, whose numbers you wrote. A person who came by the
    link shows the last two digits (``ends_with``)."""

    id: str
    number: Optional[str] = None
    ends_with: Optional[str] = None
    #: Epoch seconds.
    since: Optional[int] = None


@dataclass(frozen=True)
class TrackStats:
    """The last 30 days of a test."""

    messages: int = 0
    replies: int = 0
    failures: int = 0
    credits: int = 0
    active_testers: int = 0


@dataclass(frozen=True)
class TestTrack:
    """A test, internal or external: its version, its testers and its limits."""

    __test__ = False                                    # not a test class for pytest

    version: Optional[int] = None
    testers: List[Tester] = field(default_factory=list)
    max_testers: Optional[int] = None
    credits_per_day: Optional[int] = None
    stats: TrackStats = field(default_factory=TrackStats)
    #: External only: whether the link still takes new people, and when the test ends (epoch seconds).
    open: Optional[bool] = None
    ends_at: Optional[int] = None
    ended: bool = False
    #: External only: the link to share, or ``None`` when the bot has none; a person may also write ``test <code>``.
    link: Optional[str] = None
    code: Optional[str] = None

    @staticmethod
    def parse(raw: Any) -> "TestTrack":
        raw = raw if isinstance(raw, Mapping) else {}
        stats = raw.get("stats") if isinstance(raw.get("stats"), Mapping) else {}
        return TestTrack(version=raw.get("version"), max_testers=raw.get("max_testers"),
                         testers=[Tester(id=str(x.get("id")), number=x.get("number"), ends_with=x.get("ends_with"),
                                         since=x.get("since")) for x in raw.get("testers") or [] if isinstance(x, Mapping)],
                         credits_per_day=raw.get("credits_per_day"),
                         stats=TrackStats(**{f.name: _natural(stats.get(f.name)) for f in dataclasses.fields(TrackStats)}),
                         open=raw.get("open"), ends_at=raw.get("ends_at"), ended=raw.get("ended") is True,
                         link=raw.get("link"), code=raw.get("code"))


@dataclass(frozen=True)
class Feedback:
    """What a tester wrote to you with « feedback: … ». Never says who."""

    text: str
    #: ``Track.INTERNAL`` or ``Track.EXTERNAL``.
    track: Any = None
    version: Optional[int] = None
    #: Epoch seconds.
    at: Optional[int] = None


@dataclass(frozen=True)
class Tracks:
    """The tests of a bot and its production (``t.functions.tracks(name)``)."""

    internal: TestTrack = field(default_factory=TestTrack)
    external: TestTrack = field(default_factory=TestTrack)
    #: The version everyone else gets. ``None``: only testers can use the bot.
    production: Optional[int] = None
    feedback: List[Feedback] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Tracks":
        from .bot import Track
        known = {t.value: t for t in Track}
        production = raw.get("production")
        return Tracks(internal=TestTrack.parse(raw.get("internal")), external=TestTrack.parse(raw.get("external")),
                      production=production.get("version") if isinstance(production, Mapping) else None,
                      feedback=[Feedback(text=str(x.get("text") or ""), track=known.get(str(x.get("track"))),
                                         version=x.get("version"), at=x.get("at"))
                                for x in raw.get("feedback") or [] if isinstance(x, Mapping)])


@dataclass(frozen=True)
class FunctionVersion:
    version: int
    digest: Optional[str] = None
    #: Epoch seconds.
    created_at: Optional[int] = None
    #: The one in service.
    active: bool = False
    #: What this version changes, as written with ``deploy(note=…)`` or in the Console. Never sent to a person.
    note: Optional[str] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "FunctionVersion":
        return FunctionVersion(version=int(raw["version"]), digest=raw.get("digest"), created_at=raw.get("created_at"),
                               active=bool(raw.get("active")),
                               note=raw.get("note") if isinstance(raw.get("note"), str) and raw.get("note") else None)


@dataclass(frozen=True)
class FunctionWeb:
    """The public side of a web app (``technas.web``): where visitors reach it."""

    #: The public address: add the path of a route to it. It carries a random id, never your name; it is not a secret.
    url: Optional[str] = None
    #: How many routes the version in service declares.
    routes: int = 0
    #: How many origins it allows (the sites whose pages may read the answers).
    origins: int = 0

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "FunctionWeb":
        def count(*keys: str) -> int:
            found = next((raw[key] for key in keys if key in raw), 0)
            return len(found) if isinstance(found, list) else _natural(found)
        url = raw.get("url")
        return FunctionWeb(url=url if isinstance(url, str) and url else None, routes=count("routes"),
                           origins=count("origins", "origines"))


@dataclass(frozen=True)
class Function:
    name: str
    runtime: Optional[str] = None
    #: The version in service.
    version: Optional[int] = None
    events: List[str] = field(default_factory=list)
    #: The names of the tools the AI of a flow may call.
    tools: List[str] = field(default_factory=list)
    timeout_s: Optional[float] = None
    memory_mb: Optional[int] = None
    #: The sentence sent when the code crashes, is too slow or answers wrong.
    fallback: Optional[str] = None
    #: Epoch seconds.
    updated_at: Optional[int] = None
    #: The versions kept (10 at most), for ``rollback``.
    versions: List[FunctionVersion] = field(default_factory=list)
    #: The NAMES of the secrets set. Their values never come back.
    secrets: List[str] = field(default_factory=list)
    #: True when the bot adds its own instructions to the Technas AI (``bot.instructions(…)``). The text never comes back.
    instructions: bool = False
    #: For a web app (``technas.web``): its public address and what it declares. ``None`` for a bot.
    web: Optional[FunctionWeb] = None
    #: ``"ia"`` only when our AI leads the voice calls of this bot (``Bot(…, calls=Calls.AI)``). ``None`` otherwise.
    calls: Optional[str] = None
    #: The settings the bot declares and the value of each now (``technas settings list``). ``None`` when Technas
    #: did not say (an older server).
    settings: Optional[List["FunctionSetting"]] = None
    #: The listing of the bot in short (``technas list``): its public name, its status, its link and the QR code of
    #: the link. ``None`` without a listing.
    listing: Optional["ListingSummary"] = None
    #: The version of each track (``FunctionTracks``), or ``None`` while the tests are not open for this bot.
    tracks: Optional[FunctionTracks] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Function":
        return Function(name=str(raw["name"]), runtime=raw.get("runtime"), version=raw.get("version"),
                        events=[str(x) for x in raw.get("events") or []], tools=[str(x) for x in raw.get("tools") or []],
                        timeout_s=raw.get("timeout_s"), memory_mb=raw.get("memory_mb"), fallback=raw.get("fallback"),
                        updated_at=raw.get("updated_at"),
                        versions=[FunctionVersion.parse(x) for x in raw.get("versions") or []],
                        secrets=[str(x) for x in raw.get("secrets") or []],
                        instructions=raw.get("instructions") is True,
                        web=FunctionWeb.parse(raw["web"]) if isinstance(raw.get("web"), Mapping) else None,
                        calls="ia" if (raw.get("calls") or raw.get("appels")) == "ia" else None,
                        settings=[FunctionSetting.parse(x) for x in raw["settings"] if isinstance(x, Mapping)]
                        if isinstance(raw.get("settings"), list) else None,
                        listing=ListingSummary.parse(raw["listing"]) if isinstance(raw.get("listing"), Mapping) else None,
                        tracks=FunctionTracks.parse(raw["tracks"]) if isinstance(raw.get("tracks"), Mapping) else None)


class _Constant(str, Enum):
    """A value written once, here. It IS its text."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class FunctionOutcome(_Constant):
    """How one run of your code ended (``log.outcome``)."""

    OK = "ok"
    CRASH = "crash"
    #: Slower than its ``timeout``.
    TIMEOUT = "timeout"
    MEMORY = "memory"
    INVALID_RESPONSE = "invalid_response"
    SUSPENDED = "suspended"
    UNAVAILABLE = "unavailable"


class Runtime(_Constant):
    """The language of a hosted code (``runtime``)."""

    PYTHON = "python"
    NODE = "node"


class SettingType(_Constant):
    """The type of a setting (``setting.type``)."""

    STRING = "string"
    NUMBER = "number"
    BOOLEAN = "boolean"


class StarSaleStatus(_Constant):
    """Where a sale in Telegram Stars stands (``sale.status``)."""

    PAID = "paid"
    DELIVERED = "delivered"
    COMPLETED = "completed"
    REFUNDED = "refunded"


class StarSaleHolder(_Constant):
    """On whose Telegram bot the Stars are (``sale.held_by``)."""

    #: Yours.
    CLIENT = "client"
    #: The shared bot.
    TECHNAS = "technas"


class ListingSource(_Constant):
    """Who wrote the listing last (``state.source``)."""

    #: A deploy, or ``listing.put``.
    SDK = "sdk"
    CONSOLE = "console"


class AlertSource(_Constant):
    """Where an alert of the envelope was asked (``alert.source``)."""

    CONSOLE = "console"
    BOT = "bot"
    TOP_UP = "top_up"


class EventType(_Constant):
    """What a hosted code receives (``function.events``, ``log.event``)."""

    WHATSAPP_MESSAGE = "whatsapp.message"
    INSTAGRAM_MESSAGE = "instagram.message"
    MESSENGER_MESSAGE = "messenger.message"
    TELEGRAM_MESSAGE = "telegram.message"
    TECHNAS_CHAT_MESSAGE = "technas_chat.message"
    TECHNAS_CHAT_GROUPS = "technas_chat.groups"
    TECHNAS_CHAT_GROUP_CALLS = "technas_chat.group_calls"
    CONNECTOR_TOOL = "connector.tool"
    CALL_START = "call.start"
    CALL_SPEECH = "call.speech"
    CALL_KEYS = "call.keys"
    CALL_VIDEO = "call.video"
    CALL_CAMERA = "call.camera"
    CALL_MICROPHONE = "call.microphone"
    CALL_STREAM_STATE = "call.stream_state"
    CALL_INTERRUPTED = "call.interrupted"
    CALL_STREAM = "call.stream"
    CALL_SHOW = "call.show"
    CALL_END = "call.end"
    AI_BEFORE_REPLY = "ai.before_reply"
    AI_TOOL_CALL = "ai.tool_call"
    AI_AFTER_REPLY = "ai.after_reply"
    AI_UNKNOWN = "ai.unknown"
    TASK_DUE = "task.due"
    TASK_CALLBACK = "task.callback"
    WHATSAPP_STATUS = "whatsapp.status"
    CHANNEL_CONNECTED = "channel.connected"
    LIMIT_REACHED = "limit.reached"
    SCHEDULE_RUN = "schedule.run"
    ENVELOPE_THRESHOLD = "envelope.threshold"
    LIMIT_NEAR = "limit.near"
    SALE_PAID = "sale.paid"
    SALE_REFUNDED = "sale.refunded"
    ACCOUNT_CHANGED = "account.changed"
    WEB_REQUEST = "web.request"


class ListingStatus(str, Enum):
    """Where a listing stands. A listing is born a ``DRAFT``; ``PREVIEW``: Technas lets its page be seen by its
    link, unlisted. Nothing in the SDK changes a status."""

    DRAFT = "draft"
    PREVIEW = "preview"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


def _status(raw: Any) -> Optional[ListingStatus]:
    return ListingStatus(raw) if raw in (s.value for s in ListingStatus) else None


def _qr(raw: Any) -> List[str]:
    return [str(x) for x in raw] if isinstance(raw, list) else []


@dataclass(frozen=True)
class ListingSummary:
    """The listing of a bot in short, as ``t.functions.list()`` gives it."""

    slug: Optional[str] = None
    name: Optional[str] = None
    status: Optional[ListingStatus] = None
    #: The wa.me link that opens the bot, or ``None`` when it has none yet.
    link: Optional[str] = None
    #: The QR code of ``link``: one string of ``0`` and ``1`` per row (``qr_text`` draws it). Empty without a link.
    qr: List[str] = field(default_factory=list)
    #: The address of its page, only when Technas shows it. ``None`` for a draft.
    page: Optional[str] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "ListingSummary":
        text = lambda key: raw.get(key) if isinstance(raw.get(key), str) and raw.get(key) else None  # noqa: E731
        return ListingSummary(slug=text("slug"), name=text("name"), status=_status(raw.get("status")),
                              link=text("link"), qr=_qr(raw.get("qr")), page=text("page"))


@dataclass(frozen=True)
class ListingState:
    """The listing Technas keeps for a bot (``t.functions.listing.get``), and what Technas knows of it."""

    #: The listing, or ``None`` when the bot has none.
    listing: Optional[Any] = None
    status: Optional[ListingStatus] = None
    #: ``"sdk"`` (a deploy, or ``listing.put``) or ``"console"``: who wrote it last.
    source: Optional[str] = None
    #: Epoch seconds.
    updated_at: Optional[int] = None
    link: Optional[str] = None
    qr: List[str] = field(default_factory=list)
    page: Optional[str] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "ListingState":
        from .listing import Listing
        text = lambda key: raw.get(key) if isinstance(raw.get(key), str) and raw.get(key) else None  # noqa: E731
        kept = raw.get("listing")
        return ListingState(listing=Listing.from_wire(kept) if isinstance(kept, Mapping) else None,
                            status=_status(raw.get("status")), source=text("source"),
                            updated_at=raw.get("updated_at") if isinstance(raw.get("updated_at"), int) else None,
                            link=text("link"), qr=_qr(raw.get("qr")), page=text("page"))


def qr_text(rows: Sequence[str], *, color: bool = False) -> str:
    """The QR code of a link (``ListingSummary.qr``) drawn for a terminal, two rows per line of text.

    ``color=True`` paints it black on white with ANSI colours (any terminal theme). Without colours the blocks are
    the LIGHT squares: right on a dark terminal, the usual case."""
    if not rows:
        return ""
    rows = list(rows) + (["0" * len(rows[0])] if len(rows) % 2 else [])
    lines = []
    for top, bottom in zip(rows[0::2], rows[1::2]):
        if color:
            signs = {("1", "1"): "\u2588", ("1", "0"): "\u2580", ("0", "1"): "\u2584", ("0", "0"): " "}
            lines.append("\x1b[30;47m" + "".join(signs[pair] for pair in zip(top, bottom)) + "\x1b[0m")
        else:
            signs = {("0", "0"): "\u2588", ("0", "1"): "\u2580", ("1", "0"): "\u2584", ("1", "1"): " "}
            lines.append("".join(signs[pair] for pair in zip(top, bottom)))
    return "\n".join(lines)


@dataclass(frozen=True)
class FunctionSetting:
    """One setting of a hosted bot, as Technas keeps it: what the bot declares, and the value now in force."""

    name: str
    #: ``"string"``, ``"number"`` or ``"boolean"``.
    type: str
    default: Any
    #: The value the next event carries: the one set, else the default.
    value: Any
    #: The values allowed, or ``None`` for any value of its type.
    choices: Optional[List[Any]] = None
    description: Optional[str] = None
    #: True when someone set it (``technas settings set``); False when it is the default.
    is_set: bool = False

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "FunctionSetting":
        choices = raw.get("choices")
        return FunctionSetting(name=str(raw.get("name")), type=str(raw.get("type")), default=raw.get("default"),
                               value=raw.get("value"), choices=list(choices) if isinstance(choices, list) else None,
                               description=raw.get("description") if isinstance(raw.get("description"), str) else None,
                               is_set=raw.get("set") is True)


class ChannelLinkResult(str, Enum):
    """How a connection with a link ended: what your return page reads in ``?result=…``. It IS its text."""

    #: The account is connected: the bot answers its messages.
    CONNECTED = "connected"
    #: The person said no on the page of Meta: nothing changed.
    REFUSED = "refused"
    #: The person left out a permission the bot needs: they open a new link and leave every permission on.
    MISSING_PERMISSION = "missing_permission"
    #: The person ticked several Facebook pages: they start again with a new link and tick only one.
    CHOOSE_ONE_PAGE = "choose_one_page"
    #: WhatsApp: the person has several numbers and none was chosen: they open a new link and choose one.
    CHOOSE_ONE_NUMBER = "choose_one_number"
    #: WhatsApp: this app already has a number of its own. Disconnect it before you connect another one.
    ALREADY_HAS_NUMBER = "already_has_number"
    #: WhatsApp: the number has a two-step verification code. The person turns it off in WhatsApp Manager, then opens a
    #: new link.
    TWO_STEP_PIN = "two_step_pin"
    #: This account already answers for another customer: it cannot be connected here.
    TAKEN = "taken"
    #: The connection failed on the way: the person opens a new link.
    ERROR = "error"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


def _link_channel(channel: Any) -> Any:
    """``Channel.WHATSAPP``, ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``, refused with a sentence otherwise."""
    from .bot import Channel  # here: the constants of the channels live with the bot

    where = getattr(channel, "value", channel)
    if where == "call":
        raise FunctionsError("invalid_request", "a voice call has no account to connect: calls come with the WhatsApp "
                                                "number. channel is Channel.WHATSAPP, Channel.INSTAGRAM or Channel.MESSENGER")
    if where not in LINK_CHANNELS:
        raise FunctionsError("invalid_request", "channel is Channel.WHATSAPP, Channel.INSTAGRAM or Channel.MESSENGER "
                                                f"(got {str(where)[:40]!r})")
    return Channel(where)


_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
_RETURN_URL = ("return_url is the https:// address of a page of yours (http:// for localhost only), with no ? and "
               "no #: Technas adds ?channel=…&result=… to it, e.g. https://example.com/connected")


def _return_url(url: Any) -> str:
    """The page the person comes back to, refused with a sentence before any call when Technas would refuse it."""
    if not isinstance(url, str) or not url or len(url) > 2000 or url != url.strip() or re.search(r"\s", url):
        raise FunctionsError("invalid_request", _RETURN_URL)
    try:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise FunctionsError("invalid_request", _RETURN_URL) from None
    if not host or parts.username is not None or parts.password is not None:
        raise FunctionsError("invalid_request", _RETURN_URL)
    if parts.scheme != "https" and not (parts.scheme == "http" and (host in _LOCAL_HOSTS or host.endswith(".localhost"))):
        raise FunctionsError("invalid_request", _RETURN_URL)
    if "?" in url or "#" in url:
        raise FunctionsError("invalid_request", _RETURN_URL)
    return url


@dataclass(frozen=True)
class ChannelLink:
    """A link that connects a WhatsApp number, an Instagram account or a Facebook page to a bot (``t.functions.channels.link``).
    The owner of the account opens ``url`` and accepts on the page of Meta; they then land on your return page."""

    #: The address to open. It works once, and until ``expires_in`` is over.
    url: str
    #: Seconds the link stays valid.
    expires_in: int = 0
    #: ``Channel.WHATSAPP``, ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``.
    channel: Any = None
    #: The name of the bot that will answer.
    function: str = ""

    @staticmethod
    def parse(raw: Any) -> "ChannelLink":
        from .bot import Channel, _constant

        raw = raw if isinstance(raw, Mapping) else {}
        return ChannelLink(url=str(raw.get("url") or ""), expires_in=_natural(raw.get("expires_in")),
                           channel=_constant(str(raw.get("channel") or ""), Channel), function=str(raw.get("function") or ""))


@dataclass(frozen=True)
class ConnectedAccount:
    """One WhatsApp number, Instagram account or Facebook page connected to a bot (``t.functions.channels.list``)."""

    #: ``Channel.WHATSAPP``, ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``.
    channel: Any
    #: The id Meta gives the number, the account or the page.
    account: str
    #: Its name there (``salon.awa``), or ``None``.
    name: Optional[str] = None
    #: The name of the bot that answers.
    function: str = ""
    #: True when the account is open: the bot answers its messages. False: nothing is answered there yet.
    open: bool = False
    #: When it was connected, in seconds since 1970, or ``None``.
    connected_at: Optional[int] = None
    #: Minutes the bot stays silent in a conversation after someone of the team answered there, or ``None``.
    quiet_after_team_reply_min: Optional[int] = None
    #: Yours: the ``reference=`` of the link that connected it (whose account it is on your side), or ``None``.
    reference: Optional[str] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "ConnectedAccount":
        from .bot import Channel, _constant

        at, quiet = raw.get("connected_at"), raw.get("quiet_after_team_reply_min")
        whole = lambda value: int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        return ConnectedAccount(channel=_constant(str(raw.get("channel") or ""), Channel),
                                account=str(raw.get("account") or ""),
                                name=raw.get("name") if isinstance(raw.get("name"), str) and raw.get("name") else None,
                                function=str(raw.get("function") or ""), open=raw.get("open") is True,
                                connected_at=whole(at), quiet_after_team_reply_min=whole(quiet),
                                reference=raw.get("reference") if isinstance(raw.get("reference"), str) and raw.get("reference") else None)


def parse_channel_return(url_or_query: Any) -> Tuple[Any, ChannelLinkResult]:
    """What your return page received, as constants: ``(Channel.INSTAGRAM, ChannelLinkResult.CONNECTED)``.

        channel, result = parse_channel_return(request.url)      # …/connected?channel=instagram&result=connected
        if result is ChannelLinkResult.CHOOSE_ONE_PAGE: …        # ask the person to start again, with one page

    Give the address of the page, its query (``"channel=instagram&result=connected"``) or the query as a dict.
    A value this version does not know raises ``FunctionsError`` (``invalid_request``): never guess a result.
    Nothing here proves who opened the page: ``t.functions.channels.list(name)`` says what is really connected.
    """
    from .bot import Channel

    if isinstance(url_or_query, Mapping):
        first = lambda value: value[0] if isinstance(value, (list, tuple)) and value else value
        given = {str(key): first(value) for key, value in url_or_query.items()}
    elif isinstance(url_or_query, str):
        query = url_or_query.split("#", 1)[0]
        query = query.split("?", 1)[1] if "?" in query else ("" if "://" in query else query)
        given = {key: values[0] for key, values in urllib.parse.parse_qs(query, keep_blank_values=True).items()}
    else:
        raise FunctionsError("invalid_request", "parse_channel_return takes the address of your return page, its "
                                                "query (\"channel=instagram&result=connected\") or the query as a dict")
    shown = lambda value: "nothing" if value in (None, "") else repr(str(value)[:40])
    channel, result = given.get("channel"), given.get("result")
    if channel not in LINK_CHANNELS:
        raise FunctionsError("invalid_request", f"the return page received channel={shown(channel)}: Technas sends "
                                                f"{' or '.join(LINK_CHANNELS)}. Read the address Technas opened, with its query")
    known = [member.value for member in ChannelLinkResult]
    if result not in known:
        raise FunctionsError("invalid_request", f"the return page received result={shown(result)}: Technas sends "
                                                f"{', '.join(known)}. Update the technas package if Technas added one")
    return Channel(channel), ChannelLinkResult(result)


@dataclass(frozen=True)
class Log:
    """One run of the function."""

    #: Epoch seconds.
    at: Optional[int] = None
    version: Optional[int] = None
    #: ``whatsapp.message``, ``connector.tool``, a ``call.*`` or an ``ai.*`` event.
    event: Optional[str] = None
    #: ``ok``, ``crash``, ``timeout``, ``memory``, ``invalid_response``, ``suspended`` or ``unavailable``.
    outcome: Optional[str] = None
    ms: Optional[int] = None
    #: What the code wrote with ``ctx.log`` (text).
    lines: str = ""
    #: For a web request: its method, the route as DECLARED (``/api/tarifs/{code}``, never the value asked for) and
    #: the status answered. ``None`` for a bot.
    method: Optional[str] = None
    path: Optional[str] = None
    status: Optional[int] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Log":
        status = raw.get("status")
        return Log(at=raw.get("at"), version=raw.get("version"), event=raw.get("event"), outcome=raw.get("outcome"),
                   ms=raw.get("ms"), lines=str(raw.get("lines") or ""),
                   method=raw.get("method") if isinstance(raw.get("method"), str) else None,
                   path=raw.get("path") if isinstance(raw.get("path"), str) else None,
                   status=status if isinstance(status, int) and not isinstance(status, bool) else None)


@dataclass(frozen=True)
class Invocation:
    """What ``invoke`` returns: the answer of the code to one event, and what it logged."""

    ok: bool
    #: Same values as ``Log.outcome``.
    outcome: Optional[str] = None
    version: Optional[int] = None
    ms: Optional[int] = None
    #: What ``handle`` returned, in the wire format (``{"actions": […]}``, ``{"contenu": …}``, ``{"dire": …}``…;
    #: for a web app ``{"status": 200, "json": …}``).
    response: Any = None
    logs: str = ""
    #: For the command only, after a run on this machine: ``"ia"`` when our AI leads the calls of the bot. Not a
    #: field: never compared, never written as JSON.
    calls: ClassVar[Optional[str]] = None

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Invocation":
        return Invocation(ok=bool(raw.get("ok")), outcome=raw.get("outcome"), version=raw.get("version"),
                          ms=raw.get("ms"), response=raw.get("response"), logs=str(raw.get("logs") or ""))


# ── Hand-offs: who the bot handed over to your team ──────────────────────────────────────────

class HandoffBy(str, Enum):
    """What handed a conversation over: ``handoff.by == HandoffBy.BOT``. It IS its text."""

    #: The code of the bot: ``Reply.handoff("…")``.
    BOT = "bot"
    #: The Technas AI, which did not know what to answer.
    AI = "ai"
    #: A voice call: ``Say("…").handoff()``.
    CALL = "call"
    #: A failure of the code. The team is told, and the bot is NOT silent: the next message is played again.
    FAILURE = "failure"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    def __format__(self, spec: str) -> str:
        return format(str(self.value), spec)


def _moment(epoch: Any) -> Optional[datetime]:
    if isinstance(epoch, bool) or not isinstance(epoch, (int, float)):
        return None
    try:
        return datetime.fromtimestamp(epoch, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None


def _natural(value: Any) -> int:
    return max(0, int(value)) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0


@dataclass(frozen=True)
class HandoffMessage:
    """What a person wrote while the bot was silent for them."""

    #: When, in universal time.
    at: Optional[datetime] = None
    said: str = ""

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "HandoffMessage":
        return HandoffMessage(at=_moment(raw.get("at")), said=str(raw.get("said") or ""))


@dataclass(frozen=True)
class Handoff:
    """One person the bot handed over to your team."""

    #: The number of the person, digits only: ``22890000001``.
    number: str
    #: When the conversation was handed over, in universal time.
    at: Optional[datetime] = None
    #: What handed it over: a constant of ``HandoffBy`` (its text when this version does not know it yet).
    by: Union[HandoffBy, str, None] = None
    #: What the person wrote, that led to the hand-off.
    said: str = ""
    #: Seconds the bot stays silent for this person. 0: the bot answers them again.
    silent_for: int = 0
    #: What the person wrote since, while the bot was silent, the oldest first.
    since: List[HandoffMessage] = field(default_factory=list)

    @property
    def waiting(self) -> bool:
        """True while the bot is silent for this person: they are with your team."""
        return self.silent_for > 0

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Handoff":
        by = raw.get("by")
        try:
            by = HandoffBy(by)
        except ValueError:
            by = str(by) if by is not None else None
        return Handoff(number=str(raw.get("number") or ""), at=_moment(raw.get("at")), by=by,
                       said=str(raw.get("said") or ""), silent_for=_natural(raw.get("silent_s")),
                       since=[HandoffMessage.parse(x) for x in raw.get("since") or [] if isinstance(x, Mapping)])


@dataclass(frozen=True)
class EnvelopePeriod:
    """The messages of the account today: ``used``, ``cap``, ``remaining``."""

    used: int = 0
    cap: int = 0
    remaining: int = 0

    @staticmethod
    def parse(raw: Any) -> "EnvelopePeriod":
        raw = raw if isinstance(raw, Mapping) else {}
        return EnvelopePeriod(*(_natural(raw.get(k)) for k in ("used", "cap", "remaining")))


class Zone(str, Enum):
    """Gone since 0.32.0: a message is priced by the country of the person (``message_price``). Kept so that old
    code still imports."""

    AFRICA = "africa"
    NIGERIA = "nigeria"
    EUROPE = "europe"
    OTHER = "other"
    OWN_NUMBER = "own_number"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class MessageCategory(str, Enum):
    """The category of a WhatsApp message, as Meta prices it. A bot answering a person sends ``SERVICE``."""

    SERVICE = "service"
    MARKETING = "marketing"
    UTILITY = "utility"
    AUTHENTICATION = "authentication"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


def _euros_or_none(v: Any) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


@dataclass(frozen=True)
class MessagePrice:
    """The price of ONE message to a country: Meta's rate for that country × 2, by ``MessageCategory``, in euros.
    ``price_eur`` is the price for the category asked (``message_price(…, category=…)``)."""

    country: Optional[str] = None
    name: str = ""
    calling_code: Optional[str] = None
    market: str = ""
    by_category: Mapping[MessageCategory, float] = field(default_factory=dict)
    category: MessageCategory = MessageCategory.SERVICE

    @property
    def price_eur(self) -> float:
        return self.by_category.get(self.category, 0.0)

    @staticmethod
    def parse(raw: Any) -> "MessagePrice":
        raw = raw if isinstance(raw, Mapping) else {}
        prix = raw.get("price_eur") if isinstance(raw.get("price_eur"), Mapping) else {}
        known = {c.value: c for c in MessageCategory}
        return MessagePrice(country=raw.get("country") if isinstance(raw.get("country"), str) else None,
                            name=str(raw.get("name") or ""), calling_code=raw.get("calling_code") or None,
                            market=str(raw.get("market") or ""),
                            by_category={known[k]: float(v) for k, v in prix.items()
                                         if k in known and _euros_or_none(v) is not None},
                            category=known.get(raw.get("category"), MessageCategory.SERVICE))


@dataclass(frozen=True)
class OwnNumber:
    """Your own WhatsApp number (Meta bills you its messages): ``monthly_eur`` a month and ``per_1000_messages_eur``
    for each 1,000 messages. AI and voice are billed apart."""

    monthly_eur: Optional[float] = None
    per_1000_messages_eur: Optional[float] = None

    @staticmethod
    def parse(raw: Any) -> "OwnNumber":
        raw = raw if isinstance(raw, Mapping) else {}
        return OwnNumber(_euros_or_none(raw.get("monthly_eur")), _euros_or_none(raw.get("per_1000_messages_eur")))


@dataclass(frozen=True)
class RateCard:
    """The price of a message for every country (``message_prices()``): ``rate_card`` (the date of Meta's grid in
    force), ``next_rate_card`` (the next one, which takes over by itself), ``multiplier`` (2) and ``countries``."""

    rate_card: Optional[str] = None
    next_rate_card: Optional[str] = None
    multiplier: Optional[float] = None
    countries: Tuple[MessagePrice, ...] = ()
    own_number: OwnNumber = OwnNumber()

    def of(self, country: str) -> Optional[MessagePrice]:
        """The price for a country by its ISO code (``"TG"``), or None (then: ``"Other"``)."""
        return next((c for c in self.countries if c.country == str(country).upper()), None)

    @staticmethod
    def parse(raw: Any) -> "RateCard":
        raw = raw if isinstance(raw, Mapping) else {}
        return RateCard(raw.get("rate_card"), raw.get("next_rate_card"), _euros_or_none(raw.get("multiplier")),
                        tuple(MessagePrice.parse(c) for c in raw.get("countries") or () if isinstance(c, Mapping)),
                        OwnNumber.parse(raw.get("own_number")))


@dataclass(frozen=True)
class EnvelopeAlertSent:
    """A threshold crossed, as the Console lists it: ``source`` (``console``, ``bot`` or ``top_up``), ``threshold``,
    ``remaining``, ``total``, and for a top-up ``top_up`` (``to_confirm``, ``card_charging``,
    ``monthly_cap_reached``)."""

    at: int = 0
    source: str = ""
    threshold: Optional[_limits.Threshold] = None
    remaining: int = 0
    total: int = 0
    top_up: Optional[str] = None


@dataclass(frozen=True)
class Envelope:
    """The messages the hosted bots of the account may still answer (``t.functions.envelope()``).

    Each account includes 20 messages a month. Past them, each message is paid from the credits of the account at
    the price of the country of the person it answers (Meta's rate × 2, ``message_price``). A cap per day (20 by
    default, ``set_daily_cap``) keeps a hacked bot from emptying everything in one night. Alert thresholds
    (``set_alerts``, ``@bot.on_envelope``) and an automatic top-up (``set_auto_top_up``) keep the bots answering.
    When the day is full or the credits are out, the bots are not called: each person gets a short sentence once.
    """

    day: EnvelopePeriod = EnvelopePeriod()
    #: Messages included each month, and how many of them are left.
    included: int = 0
    included_remaining: int = 0
    #: This month: messages answered, messages paid from the credits, and what they cost.
    month_used: int = 0
    month_paid: int = 0
    month_spent_eur: float = 0.0
    #: Messages the envelope still serves (included + what the credits pay at the last price), None if unknown.
    remaining: Optional[int] = None
    credits: Optional[float] = None
    reference_price_eur: Optional[float] = None
    daily_set_by_you: bool = False
    daily_default: int = 0
    alerts: Tuple[_limits.Threshold, ...] = ()
    auto_top_up: Optional[_limits.AutoTopUp] = None
    recent_alerts: Tuple[EnvelopeAlertSent, ...] = ()
    own_number: OwnNumber = OwnNumber()

    @staticmethod
    def parse(raw: Any) -> "Envelope":
        raw = raw if isinstance(raw, Mapping) else {}
        day = raw.get("day") if isinstance(raw.get("day"), Mapping) else {}
        month = raw.get("month") if isinstance(raw.get("month"), Mapping) else {}
        credits = raw.get("credits") if isinstance(raw.get("credits"), Mapping) else {}
        recent = tuple(EnvelopeAlertSent(_natural(a.get("at")), str(a.get("source") or ""),
                                         _limits.Threshold.parse(a.get("threshold")), _natural(a.get("remaining")),
                                         _natural(a.get("total")), a.get("top_up"))
                       for a in raw.get("recent_alerts") or () if isinstance(a, Mapping))
        restants = month.get("remaining")
        return Envelope(day=EnvelopePeriod.parse(day), included=_natural(month.get("included")),
                        included_remaining=_natural(month.get("included_remaining")),
                        month_used=_natural(month.get("used")), month_paid=_natural(month.get("paid")),
                        month_spent_eur=_euros_or_none(month.get("spent_eur")) or 0.0,
                        remaining=_natural(restants) if restants is not None else None,
                        credits=_euros_or_none(credits.get("balance")),
                        reference_price_eur=_euros_or_none(credits.get("reference_price_eur")),
                        daily_set_by_you=day.get("set_by_you") is True, daily_default=_natural(day.get("default_cap")),
                        alerts=tuple(x for x in (_limits.Threshold.parse(a) for a in raw.get("alerts") or ()) if x),
                        auto_top_up=_limits.AutoTopUp.parse(raw.get("auto_top_up")), recent_alerts=recent,
                        own_number=OwnNumber.parse(raw.get("own_number")))


@dataclass(frozen=True)
class Handoffs(Sequence[Handoff]):
    """What ``handoffs()`` returns: the people handed over, most recent first. Read it as a list
    (``for handoff in handoffs``, ``len(handoffs)``, ``handoffs[0]``)."""

    #: One per person, the most recent first.
    people: Tuple[Handoff, ...] = ()
    #: Seconds the bot stays silent for a person after a hand-off, unless your team gives them back sooner.
    pause: int = 0
    #: True when someone is told at a hand-off: the address of a team (``Bot(…, team=Team(email="…"))``), or else
    #: the owner of the account. False: nobody can be told, and the bot does not hand over (it does not go silent).
    team: bool = False

    def __len__(self) -> int:
        return len(self.people)

    def __getitem__(self, index: Any) -> Any:
        return self.people[index]

    @property
    def waiting(self) -> Tuple[Handoff, ...]:
        """Those the bot is still silent for."""
        return tuple(handoff for handoff in self.people if handoff.waiting)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Handoffs":
        return Handoffs(people=tuple(Handoff.parse(x) for x in raw.get("handoffs") or [] if isinstance(x, Mapping)),
                        pause=_natural(raw.get("pause_s")), team=raw.get("team") is True)


def _number(number: Any) -> str:
    """The digits of a number, for a URL. Refused before any call when it is not one."""
    if isinstance(number, str) and _CHANNEL_PERSON.fullmatch(number):
        return number
    found = _NUMBER_RE.fullmatch(re.sub(r"[\s.\-()]", "", number)) if isinstance(number, str) else None
    if found is None:
        raise FunctionsError("invalid_request", "a number is 6 to 15 digits, with its country code, with or without "
                                                "the +: +22890000001 (or the id of a person on another channel: "
                                                "instagram-17841400000000000, tc- then a UUID on Technas Chat)")
    return found.group(1)


# ── Errors ───────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class CountryRules:
    """The countries a bot serves, as they are in force: ``allowed`` or ``blocked`` (``Country`` values, empty when
    unset), ``max_price_eur`` (or ``None``), ``message`` (a ``CountryMessage``, ``CountryMessage.silent()``, or ``None``
    for the apology of Technas) and ``set_by_you`` (True when
    set by ``set_countries``, False when it comes from the code of the bot)."""

    allowed: Tuple["_limits.Country", ...] = ()
    blocked: Tuple["_limits.Country", ...] = ()
    max_price_eur: Optional[float] = None
    message: Optional["_limits.CountryMessage"] = None
    set_by_you: bool = False

    @staticmethod
    def parse(raw: Any) -> "CountryRules":
        raw = raw if isinstance(raw, Mapping) else {}
        force = raw.get("in_force") if isinstance(raw.get("in_force"), Mapping) else {}

        def codes(key: str) -> tuple:
            return tuple(_limits.Country(c) for c in force.get(key) or () if c in _limits.Country.__members__)
        m = force.get("message") if isinstance(force.get("message"), Mapping) else None
        price = force.get("max_price_per_message_eur")
        return CountryRules(allowed=codes("allowed"), blocked=codes("blocked"),
                            max_price_eur=float(price) if isinstance(price, (int, float)) else None,
                            message=(_limits.CountryMessage.silent() if m and m.get("silent") is True else
                                     _limits.CountryMessage(m["text"], times=int(m.get("times", 1))) if m and m.get("text")
                                     else None),
                            set_by_you=isinstance(raw.get("set"), Mapping))


class FunctionsError(Exception):
    """An error returned by Technas, or caught before any call (``status`` is then 0).

    ``code`` is stable: test it, not the message (``invalid_function``, ``not_found``, ``unavailable``,
    ``invalid_request``, ``rate_limited``…). ``invalid_function`` carries ``defects``: what to fix, one
    sentence each. ``invalid_request`` carries ``errors``. ``unavailable``: hosting is stopped for
    the moment at Technas (or Technas could not be reached: ``status`` is then 0).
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
        return f"FunctionsError(code={self.code!r}, status={self.status})"


class FunctionsLimitReached(FunctionsError, LimitReached):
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
            raise _limits.fill(FunctionsLimitReached(code, message, status), data)
        if isinstance(data, dict) and "code" in data:
            errors = data.get("errors") if isinstance(data.get("errors"), list) else None
            defects = [str(d) for d in data["defects"]] if isinstance(data.get("defects"), list) else None
            raise FunctionsError(str(data["code"]), str(data.get("message", "")), status, errors, defects)
        raise FunctionsError("unavailable" if status >= 500 else "request_refused", f"HTTP {status}", status)
    return data


def _path(name: Any, suffix: str = "") -> str:
    # Refused before any call, as the server would (404): the value never reaches a URL.
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise FunctionsError("not_found", "a function name is a lowercase letter, then 1 to 31 lowercase letters, "
                                          "digits or underscores")
    return f"/v1/functions/{name}{suffix}"


# ── The folder you deploy: its manifest, its packages, its archive ───────────────────────────

_KNOWN_KEYS = ("nom", "runtime", "entree", "evenements", "outils", "delai_s", "delai_hors_appel_s", "memoire_mo", "reseau", "repli",
               "fuseau", "langue", "consignes", "medias", "equipe", "appels", "web", "statuts", "reglages", "limites",
               "planifiees", "enveloppe", "mot_de_limite", "clavier", "camera", "flux", "personas", "precharge", "parrainage", "liaison",
               "mot_anti_abus", "pays", "regroupement", "limites_d_appel", "fiche", "ventes")
_EXTENSIONS = {"python": ".py", "node": ".mjs"}


def _for_calls(manifest: Mapping[str, Any]) -> bool:
    """Whether ``limit.reached`` may come from a CALL: limits of calls, and a call event the bot receives."""
    events = manifest.get("evenements") or []
    return "limites_d_appel" in manifest and isinstance(events, list) and any(e in CALL_EVENTS for e in events)


def _camera_defects(manifest: Mapping[str, Any]) -> List[str]:
    """``camera``: how often the bot receives an image of the camera (``@bot.on_call_video(every=…)``)."""
    if "camera" not in manifest:
        return []
    camera, events = manifest["camera"], manifest.get("evenements")
    every = camera.get("intervalle_s") if isinstance(camera, Mapping) else None
    if not isinstance(camera, Mapping) or set(camera) != {"intervalle_s"} or isinstance(every, bool) \
            or not isinstance(every, int) or not MIN_VIDEO_EVERY <= every <= MAX_VIDEO_EVERY:
        return [f"`camera` is {{\"intervalle_s\": n}}, the whole seconds between two images of the camera, from "
                f"{MIN_VIDEO_EVERY} to {MAX_VIDEO_EVERY}: write @bot.on_call_video(every=5)"]
    if not isinstance(events, list) or "call.video" not in events:
        return ["`camera` goes with \"call.video\" in `evenements`: add @bot.on_call_video above a function"]
    return []


def _stream_defects(manifest: Mapping[str, Any]) -> List[str]:
    """``flux``: the live stream of each call, read by the server of the bot's owner (``bot.call_stream(…)``)."""
    events = manifest.get("evenements")
    listed = isinstance(events, list) and STREAM_EVENT in events
    if isinstance(events, list) and "call.stream_state" in events and not listed:
        return ["`evenements` lists \"call.stream_state\" without \"call.stream\": there is no live stream to follow. "
                "Add bot.call_stream(…), or remove @bot.on_call_stream"]
    if "flux" not in manifest:
        return (["`evenements` lists \"call.stream\" without `flux`: say what the stream carries, "
                 "bot.call_stream(audio=True, video=True, fps=5)"] if listed else [])
    stream = manifest["flux"]
    shape = ("`flux` is {\"audio\": true or false, \"video\": true or false, \"images_par_s\": n, \"annonce\": "
             "\"…\", \"entrant\": {\"audio\": true or false, \"video\": true or false, \"coupure\": true or "
             "false}}: write bot.call_stream(audio=True, video=True, fps=5)")
    if not isinstance(stream, Mapping) or not set(stream) <= {"audio", "video", "images_par_s", "annonce", "entrant"} \
            or not isinstance(stream.get("audio", False), bool) or not isinstance(stream.get("video", False), bool):
        return [shape]
    incoming = stream.get("entrant", {})
    if not isinstance(incoming, Mapping) or not set(incoming) <= {"audio", "video", "coupure"} \
            or not all(isinstance(value, bool) for value in incoming.values()):
        return ["`flux.entrant` is {\"audio\": true or false, \"video\": true or false, \"coupure\": true or "
                "false}, what your server may send into the call, and whether the caller cuts it off: write "
                "bot.call_stream(send_audio=True, send_video=True)"]
    defects: List[str] = []
    if incoming.get("coupure") is False and incoming.get("audio") is not True:
        defects.append("`flux.entrant.coupure` is false without \"audio\": true in `flux.entrant`: it keeps the "
                       "sound your server sends playing when the caller cuts in, and this bot sends none. Write "
                       "bot.call_stream(send_audio=True, interruptible=False)")
    sends = incoming.get("audio") is True or incoming.get("video") is True
    if stream.get("audio", True) is False and not stream.get("video") and not sends:     # the sound is carried when nothing says no
        defects.append("`flux` carries neither the sound nor the images: \"audio\" or \"video\" is true "
                       "(bot.call_stream(audio=True))")
    rate = stream.get("images_par_s", MIN_STREAM_FPS)
    if isinstance(rate, bool) or not isinstance(rate, int) or not MIN_STREAM_FPS <= rate <= MAX_STREAM_FPS:
        defects.append(f"`flux.images_par_s` is the images a second, a whole number from {MIN_STREAM_FPS} to "
                       f"{MAX_STREAM_FPS}: write bot.call_stream(fps=5)")
    if "annonce" in stream:
        words = stream["annonce"]
        if not isinstance(words, str) or not MIN_STREAM_ANNOUNCE <= len(" ".join(words.split())) <= MAX_STREAM_ANNOUNCE:
            defects.append(f"`flux.annonce` has {MIN_STREAM_ANNOUNCE} to {MAX_STREAM_ANNOUNCE} characters: the caller "
                           "is always told that the call is listened to, only the words are yours. Leave it out for "
                           "the words of Technas")
    if not listed:
        defects.append("`flux` goes with \"call.stream\" in `evenements`: write bot.call_stream(…) and let the "
                       "manifest be built from the code")
    return defects


def _limits_defects(manifest: Mapping[str, Any]) -> List[str]:
    """``limites``: the limits per person of ``bot.limits(PerUser(…))``, one per period."""
    events = manifest.get("evenements") or []
    if "limites" not in manifest:
        return ["`evenements` lists \"limit.reached\" without `limites`: declare them with "
                "bot.limits(PerUser(messages=50, per=Period.DAY))"] \
            if isinstance(events, list) and LIMIT_EVENT in events and not _for_calls(manifest) else []
    given = manifest["limites"]
    good = isinstance(given, list) and 1 <= len(given) <= 2 and all(
        isinstance(x, Mapping) and set(x) <= {"messages", "periode", "reglage"}
        and isinstance(x.get("messages"), int) and not isinstance(x.get("messages"), bool) and 1 <= x["messages"] <= 1_000_000
        and x.get("periode") in ("jour", "mois") and isinstance(x.get("reglage", ""), str) for x in given)
    if not good or len({x["periode"] for x in given}) != len(given):
        return ["`limites` is a list of {\"messages\": 1 to 1000000, \"periode\": \"jour\" | \"mois\", \"reglage\"?: \"…\"}, "
                "one per period: bot.limits(PerUser(messages=50, per=Period.DAY))"]
    if not isinstance(events, list) or not _hears(events):
        return ["`limites` without \"whatsapp.message\" in `evenements`: a limit counts the messages of a conversation. "
                "Add @bot.on_message above a function"]
    return []


def _word_per_language(word: Any) -> bool:
    """A text at a limit that may be written per language: ``texte``, ``textes`` or both, as Technas reads it."""
    def good(text: Any) -> bool:
        return isinstance(text, str) and 1 <= len(text.strip()) <= _limits.MAX_LIMIT_MESSAGE

    if not isinstance(word, Mapping) or set(word) - {"texte", "textes", "fois"}:
        return False
    text, texts, times = word.get("texte"), word.get("textes"), word.get("fois", 1)
    if isinstance(times, bool) or not isinstance(times, int) or not 1 <= times <= _limits.MAX_LIMIT_MESSAGE_TIMES:
        return False
    if texts is not None and (not isinstance(texts, Mapping) or not texts or any(
            language not in _limits.LIMIT_MESSAGE_LANGUAGES or not good(one) for language, one in texts.items())):
        return False
    return good(text) if text is not None else texts is not None


def _call_limits_defects(manifest: Mapping[str, Any]) -> List[str]:
    """``limites_d_appel``: the limits of calls of ``bot.limits(PerUser(calls=…), PerBot(…), MaxCallDuration(…))``,
    read as Technas reads them (the same caps)."""
    events = manifest.get("evenements") or []
    events = events if isinstance(events, list) else []
    block = manifest.get("limites_d_appel")
    without_alert = ([f"`evenements` lists \"{LIMIT_NEAR_EVENT}\" without `limites_d_appel.alertes`: it would never be "
                      "called. Declare at least one alert, bot.limits(PerUser(calls=3, per=Period.DAY), "
                      "call_alerts=[LimitAlert.percent(80)])"] if LIMIT_NEAR_EVENT in events else [])
    if block is None:
        return without_alert
    shape = ("`limites_d_appel` is {\"limites\": [{\"appels\" | \"minutes\": n, \"periode\": \"jour\" | \"mois\", "
             "\"portee\"?: \"personne\" | \"bot\"}], \"duree_max_min\"?: 1 to 30, \"alertes\"?: [1 to 99], "
             "\"mot\"?: {\"texte\"?, \"textes\"?, \"fois\"}}: bot.limits(PerUser(calls=3, per=Period.DAY), MaxCallDuration(minutes=10))")
    if not isinstance(block, Mapping) or not block or set(block) - {"limites", "duree_max_min", "alertes", "mot"}:
        return [shape]
    defects: List[str] = []
    periods = {"jour": _limits.Period.DAY, "mois": _limits.Period.MONTH}
    scopes = {"personne": _limits.LimitScope.USER, "bot": _limits.LimitScope.BOT}
    seen = set()
    limits = block.get("limites") or []
    if not isinstance(limits, list):
        return [shape]
    for one in limits:
        if (not isinstance(one, Mapping) or set(one) - {"appels", "minutes", "periode", "portee"}
                or ("appels" in one) == ("minutes" in one) or one.get("periode") not in periods
                or one.get("portee", "personne") not in scopes):
            return [shape]
        measure, key = ("calls", "appels") if "appels" in one else ("call_minutes", "minutes")
        where = (measure, scopes[one.get("portee", "personne")], periods[one["periode"]])
        cap, value = _limits.MAX_CALLS[where], one[key]
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= cap:
            defects.append(f"`limites_d_appel`: {key} per {one['periode']} ({one.get('portee', 'personne')}) is a whole "
                           f"number from 1 to {cap}")
        elif where in seen:
            defects.append(f"`limites_d_appel`: one limit of {key} per {one['periode']} ({one.get('portee', 'personne')})")
        seen.add(where)
    duration = block.get("duree_max_min")
    if duration is not None and (isinstance(duration, bool) or not isinstance(duration, int)
                                 or not 1 <= duration <= _limits.MAX_CALL_DURATION_MIN):
        defects.append(f"`limites_d_appel.duree_max_min` is a whole number from 1 to {_limits.MAX_CALL_DURATION_MIN}")
    alerts = block.get("alertes") or []
    if (not isinstance(alerts, list) or len(alerts) > _limits.MAX_LIMIT_ALERTS
            or any(isinstance(a, bool) or not isinstance(a, int) or not 1 <= a <= 99 for a in alerts)):
        defects.append(f"`limites_d_appel.alertes` is a list of {_limits.MAX_LIMIT_ALERTS} whole numbers at most, each "
                       "from 1 to 99 (per cent)")
        alerts = []
    word = block.get("mot")
    if word is not None and not _word_per_language(word):
        defects.append(f"`limites_d_appel.mot` is {{\"texte\": 1 to {_limits.MAX_LIMIT_MESSAGE} characters, \"fois\": 1 to "
                       f"{_limits.MAX_LIMIT_MESSAGE_TIMES}}}, or \"textes\": one text per language among "
                       f"{', '.join(_limits.LIMIT_MESSAGE_LANGUAGES)} (LimitMessage.per_language)")
    if not alerts and not defects:
        defects += without_alert
    return defects


def _schedules_defects(manifest: Mapping[str, Any]) -> List[str]:
    """``planifiees``: the scheduled tasks of ``@bot.on_schedule``, read as Technas reads them."""
    from .bot import _SCHEDULE_NAME, MAX_SCHEDULES, Schedule, ScheduleError

    events = manifest.get("evenements") or []
    events = events if isinstance(events, list) else []
    if "planifiees" not in manifest:
        return ([f"`evenements` lists \"{SCHEDULE_EVENT}\" without `planifiees`: declare a task with "
                 "@bot.on_schedule(Schedule.daily(at=time(8)))"] if SCHEDULE_EVENT in events else [])
    given, defects = manifest["planifiees"], []
    if not isinstance(given, list) or not 1 <= len(given) <= MAX_SCHEDULES:
        return [f"`planifiees` is a list of 1 to {MAX_SCHEDULES} tasks, each {{\"nom\", \"cron\", \"fuseau\"}}: "
                "@bot.on_schedule(Schedule.daily(at=time(8)))"]
    names = []
    for i, task in enumerate(given):
        if not isinstance(task, Mapping) or set(task) - {"nom", "cron", "fuseau"}:
            defects.append(f"`planifiees[{i}]` is {{\"nom\", \"cron\", \"fuseau\"}}")
            continue
        name = task.get("nom")
        names.append(name)
        if not isinstance(name, str) or not _SCHEDULE_NAME.fullmatch(name):
            defects.append(f"`planifiees[{i}].nom` is 1 to 32 lowercase letters, digits or underscores, a letter first")
            continue
        try:
            Schedule.cron(task.get("cron"), task.get("fuseau") or manifest.get("fuseau"))._check(
                str(name), manifest.get("fuseau"))
        except ScheduleError as exc:
            defects.append(f"`planifiees[{i}]`: {exc}")
    if len(set(map(str, names))) != len(names):
        defects.append("`planifiees`: two tasks have the same name")
    if SCHEDULE_EVENT not in events:
        defects.append(f"`planifiees` without \"{SCHEDULE_EVENT}\" in `evenements`: add @bot.on_schedule above a function")
    return defects


def _hears(events: Any) -> bool:
    """True when the bot answers a written message, on any channel."""
    return any(event in events for event in MESSAGE_EVENTS)


def _manifest_defects(manifest: Any) -> List[str]:
    if not isinstance(manifest, dict):
        return [f"{MANIFEST} is a JSON object: {{\"runtime\": …, \"entree\": …}}"]
    defects: List[str] = []
    nom = manifest.get("nom")
    if not isinstance(nom, str) or not _NAME_RE.fullmatch(nom):
        defects.append("`nom` is required: a lowercase letter, then 1 to 31 lowercase letters, digits or underscores")
    defects += _file_defects(manifest)
    by_ai = False
    if "appels" in manifest:
        calls = manifest["appels"]
        if not isinstance(calls, dict) or set(calls) != {"mode"} or calls.get("mode") not in CALL_MODES:
            defects.append("`appels` is {\"mode\": \"ia\"} (our AI answers the phone with your tools and your "
                           "instructions: Bot(…, calls=Calls.AI)) or {\"mode\": \"code\"} (your code answers each turn, "
                           "by call.speech)")
            wrong_calls = True
        else:
            wrong_calls = False
            by_ai = calls["mode"] == "ia"
    else:
        wrong_calls = False
    if by_ai:
        declared = manifest.get("evenements")
        if isinstance(declared, list) and "call.speech" in declared:
            defects.append("`appels` is in mode \"ia\" and `evenements` lists \"call.speech\": our AI answers the "
                           "caller. Remove @bot.on_call_speech, or write calls=Calls.CODE")
        tools = manifest.get("outils")
        instructions = manifest.get("consignes")
        if not tools and not (isinstance(instructions, str) and instructions.strip()):
            defects.append("`appels` is in mode \"ia\" with neither a tool nor instructions: our AI would have nothing "
                           "to say on the phone. Add @bot.tool above a function, or bot.instructions(\"…\")")
    if "evenements" in manifest:
        events = manifest["evenements"]
        if events == [WEB_EVENT]:
            pass                                   # a web app: its one event, checked with `web` below
        elif not isinstance(events, list) or not events or any(e not in EVENTS + (STREAM_EVENT, SHOW_EVENT, GROUPS_EVENT, GROUP_CALLS_EVENT) for e in events):
            if not (isinstance(events, list) and WEB_EVENT in events and "web" in manifest):     # said once, below
                defects.append("`evenements` is a list among " + ", ".join(f"\"{e}\"" for e in EVENTS))
        elif GROUPS_EVENT in events and "technas_chat.message" not in events:
            defects.append("`evenements` lists \"technas_chat.groups\" without \"technas_chat.message\": in a group "
                           "the bot answers the messages written to it. Declare Channel.TECHNAS_CHAT and add "
                           "@bot.on_message above a function")
        elif GROUP_CALLS_EVENT in events and not (GROUPS_EVENT in events and "call.speech" in events):
            defects.append("`evenements` lists \"technas_chat.group_calls\" without \"technas_chat.groups\" and "
                           "\"call.speech\": the bot is first a member of the group, and its own code leads the "
                           "call. Add bot.group_chats() and @bot.on_call_speech above a function")
        elif SHOW_EVENT in events and not any(e in CALL_EVENTS and e != "call.end" for e in events):
            defects.append("`evenements` lists \"call.show\" and no event of a call: an image is shown with what a "
                           "call handler returns. Add @bot.on_call_speech above a function that returns a Say, "
                           "e.g. Say(\"Voici le plan.\").show(url)")
        elif DUE_EVENT in events and not _hears(events):
            defects.append("`evenements` lists \"task.due\" without \"whatsapp.message\": a reminder follows a "
                           "conversation, asked with ctx.later(…) in @bot.on_message. Add @bot.on_message above a function")
        elif CALLBACK_EVENT in events and not _hears(events):
            defects.append("`evenements` lists \"task.callback\" without \"whatsapp.message\": a return address follows a "
                           "conversation, asked with ctx.callback(…) in @bot.on_message. Add @bot.on_message above a function")
        elif LIMIT_EVENT in events and not _hears(events) and not _for_calls(manifest):
            defects.append("`evenements` lists \"limit.reached\" without \"whatsapp.message\": a limit counts the messages "
                           "of a conversation. Add @bot.on_message above a function")
        elif STATUS_EVENT in events and "whatsapp.message" not in events:
            defects.append("`evenements` lists \"whatsapp.status\" without \"whatsapp.message\": a status follows a "
                           "message your bot sent with .track(key) in @bot.on_message. Add @bot.on_message above a function")
        elif CHANNEL_CONNECTED_EVENT in events and not any(f"{channel}.message" in events for channel in LINK_CHANNELS):
            defects.append(f"`evenements` lists \"{CHANNEL_CONNECTED_EVENT}\" without \"whatsapp.message\", "
                           "\"instagram.message\" nor \"messenger.message\": only a WhatsApp number, an Instagram "
                           "account or a Facebook page is connected with a link. Add one of these channels to "
                           "Bot(…, channels=[…])")
        elif not by_ai and not wrong_calls and "call.speech" not in events and "call.keys" in events:
            defects.append("`evenements` lists \"call.keys\" without \"call.speech\": nobody would answer what the "
                           "caller says. Add @bot.on_call_speech above a function that returns a Say, or write "
                           "calls=Calls.AI (our AI answers, your code answers the keys)")
        elif not by_ai and not wrong_calls and "call.speech" not in events and "call.video" in events:
            defects.append("`evenements` lists \"call.video\" without \"call.speech\": nobody would answer what the "
                           "caller says. Add @bot.on_call_speech above a function that returns a Say, or write "
                           "calls=Calls.AI (our AI answers, your code watches the camera)")
        elif not by_ai and not wrong_calls and "call.speech" not in events and "call.camera" in events:
            defects.append("`evenements` lists \"call.camera\" without \"call.speech\": nobody would answer what the "
                           "caller says. Add @bot.on_call_speech above a function that returns a Say, or write "
                           "calls=Calls.AI (our AI answers, your code is told when the camera goes off or back on)")
        elif not by_ai and not wrong_calls and "call.speech" not in events and "call.microphone" in events:
            defects.append("`evenements` lists \"call.microphone\" without \"call.speech\": nobody would answer what the "
                           "caller says. Add @bot.on_call_speech above a function that returns a Say, or write "
                           "calls=Calls.AI (our AI answers, your code is told when the microphone is muted or opened again)")
        elif not by_ai and not wrong_calls and "call.speech" not in events and "call.interrupted" in events:
            defects.append("`evenements` lists \"call.interrupted\" without \"call.speech\": nobody would answer what the "
                           "caller says. Add @bot.on_call_speech above a function that returns a Say, or write "
                           "calls=Calls.AI (our AI answers, your code is told when the caller cuts the assistant off)")
        elif not by_ai and not wrong_calls and "call.speech" not in events and ("call.start" in events or "call.end" in events):
            defects.append("`evenements` lists \"call.start\" or \"call.end\" without \"call.speech\": nobody would "
                           "answer the caller. Add @bot.on_call_speech above a function that returns a Say")
    defects += _camera_defects(manifest)
    defects += _stream_defects(manifest)
    defects += _limits_defects(manifest)
    defects += _call_limits_defects(manifest)
    defects += _schedules_defects(manifest)
    if "statuts" in manifest:
        statuses = manifest["statuts"]
        if STATUS_EVENT not in (manifest.get("evenements") or []):
            defects.append("`statuts` without \"whatsapp.status\" in `evenements`: add @bot.on_status above a function")
        elif (not isinstance(statuses, list) or not statuses or len(set(map(str, statuses))) != len(statuses)
              or any(status not in STATUSES for status in statuses)):
            defects.append("`statuts` is a list among " + ", ".join(f"\"{s}\"" for s in STATUSES)
                           + ", each once (none: the four)")
    defects += _web_defects(manifest)
    if "outils" in manifest:
        tools = manifest["outils"]
        if not isinstance(tools, list):
            defects.append("`outils` is a list of {\"nom\", \"description\", \"parametres\"}")
        else:
            if len(tools) > MAX_TOOLS:
                defects.append(f"`outils` has {len(tools)} tools, {MAX_TOOLS} at most")
            for i, tool in enumerate(tools):
                if (not isinstance(tool, dict) or not isinstance(tool.get("nom"), str)
                        or not _NAME_RE.fullmatch(tool["nom"])):
                    defects.append(f"`outils[{i}].nom` is a lowercase letter, then 1 to 31 lowercase letters, digits "
                                   "or underscores")
                    continue
                description = tool.get("description")
                if not isinstance(description, str) or not 10 <= len(description.strip()) <= 600:
                    defects.append(f"`outils[{i}].description` is required, 10 to 600 characters: the AI reads it to "
                                   "know when to call the tool")
                if "parametres" in tool and (not isinstance(tool["parametres"], dict)
                                             or tool["parametres"].get("type") != "object"):
                    defects.append(f"`outils[{i}].parametres` is a JSON Schema object: {{\"type\": \"object\", "
                                   "\"properties\": {…}}")
            if tools and isinstance(manifest.get("evenements", ["whatsapp.message"]), list) \
                    and "connector.tool" not in manifest.get("evenements", ["whatsapp.message"]):
                defects.append("`evenements` must list \"connector.tool\": that is how a tool of `outils` is called")
    if "delai_hors_appel_s" in manifest:
        off = manifest["delai_hors_appel_s"]
        if isinstance(off, bool) or not isinstance(off, (int, float)) or not MIN_TIMEOUT_S <= off <= MAX_TIMEOUT_S:
            defects.append(f"`delai_hors_appel_s` is a number of seconds, from {MIN_TIMEOUT_S} to {MAX_TIMEOUT_S}: the time "
                           "of a turn where nobody waits on the line (a reminder, a callback, a message)")
    if "delai_s" in manifest:
        delay = manifest["delai_s"]
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not MIN_TIMEOUT_S <= delay <= MAX_TIMEOUT_S:
            defects.append(f"`delai_s` is a number of seconds, from {MIN_TIMEOUT_S} to {MAX_TIMEOUT_S}")
        elif delay > MAX_TOOL_TIMEOUT_S and manifest.get("outils"):
            defects.append(f"`delai_s` is {MAX_TOOL_TIMEOUT_S} at most for a bot with tools (it is {delay:g}): the AI waits "
                           f"for the tool. Write Bot(…, timeout={MAX_TOOL_TIMEOUT_S}) or less, or put the tools in a second bot")
        elif delay > MAX_TOOL_TIMEOUT_S and isinstance(manifest.get("evenements"), list) \
                and any(e in CALL_EVENTS + AI_EVENTS for e in manifest["evenements"]):
            defects.append(f"`delai_s` is {MAX_TOOL_TIMEOUT_S} at most for a bot that answers calls or steps into the AI "
                           f"(it is {delay:g}): a person waits on the line or for the AI. Write Bot(…, "
                           f"timeout={MAX_TOOL_TIMEOUT_S}) or less")
    if "memoire_mo" in manifest:
        memory = manifest["memoire_mo"]
        if isinstance(memory, bool) or not isinstance(memory, int) or not 0 < memory <= MAX_MEMORY_MB:
            defects.append(f"`memoire_mo` is a whole number, {MAX_MEMORY_MB} at most (the memory is fixed: leave it out)")
    if "reseau" in manifest:
        hosts = manifest["reseau"]
        if not isinstance(hosts, list) or any(not isinstance(h, str) or not h.strip() or "/" in h for h in hosts):
            defects.append("`reseau` is a list of host names, e.g. [\"api.example.com\"]")
    if "repli" in manifest and (not isinstance(manifest["repli"], str) or len(manifest["repli"]) > MAX_FALLBACK):
        defects.append(f"`repli` is a sentence of {MAX_FALLBACK} characters at most: what the person receives when "
                       "the code fails")
    if "consignes" in manifest and (not isinstance(manifest["consignes"], str)
                                    or not 1 <= len(manifest["consignes"].strip()) <= MAX_INSTRUCTIONS
                                    or len(manifest["consignes"]) > MAX_INSTRUCTIONS):
        defects.append(f"`consignes` is a text of 1 to {MAX_INSTRUCTIONS:,} characters: what bot.instructions(…) adds "
                       "to the Technas AI, after its own rules")
    if "medias" in manifest and not isinstance(manifest["medias"], bool):
        defects.append("`medias` is true or false: true when the bot reads the files people send (@bot.on_media, or "
                       "Bot(…, media=True))")
    if "equipe" in manifest:
        team = manifest["equipe"]
        email = team.get("email") if isinstance(team, dict) else None
        number = team.get("whatsapp") if isinstance(team, dict) else None
        silence = team.get("silence_min") if isinstance(team, dict) else None
        if (not isinstance(team, dict) or not team or not set(team) <= {"email", "whatsapp", "avis", "silence_min"}
                or ("email" not in team and "whatsapp" not in team)
                or ("email" in team and (not isinstance(email, str) or len(email) > MAX_TEAM_EMAIL
                                         or not _EMAIL_RE.fullmatch(email)))
                or ("whatsapp" in team and (not isinstance(number, str) or not re.fullmatch(r"[0-9]{8,15}", number)))
                or ("avis" in team and team["avis"] not in ("les_deux", "le_premier"))
                or ("silence_min" in team and (not isinstance(silence, int) or isinstance(silence, bool)
                                               or not 0 <= silence <= 1440))):
            defects.append(f"`equipe` is {{\"email\"?: \"team@example.com\", \"whatsapp\"?: \"22890000000\", "
                           f"\"avis\"?: \"les_deux\" | \"le_premier\", \"silence_min\"?: 0 to 1440}}, with an e-mail or a number at least: one "
                           f"address of {MAX_TEAM_EMAIL} characters at most, a number of 8 to 15 digits without + "
                           f"(Bot(…, team=Team(email=\"…\", whatsapp=\"…\")))")
    if manifest.get("fuseau") is not None and (not isinstance(manifest["fuseau"], str)
                                                or not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}", manifest["fuseau"])):
        defects.append("`fuseau` is an IANA time zone, e.g. \"Africa/Lome\" or \"Europe/Paris\"")
    elif manifest.get("fuseau") is not None:
        from . import bot as _bot  # here: only a manifest that names a zone needs the list

        unknown = _bot.unknown_timezone(manifest["fuseau"])
        if unknown:
            defects.append(f"`fuseau`: {unknown}")
    if manifest.get("langue") is not None and (not isinstance(manifest["langue"], str)
                                                or not re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", manifest["langue"])):
        defects.append("`langue` is two letters (\"fr\", \"en\", \"pt\") or \"fr-FR\"")
    elif manifest.get("langue") is not None:
        from . import bot as _bot

        unknown = _bot.unknown_language(manifest["langue"])
        if unknown:
            defects.append(f"`langue`: {unknown}")
    defects += [f"`{key}` is not a key of {MANIFEST}: remove it (the keys: {', '.join(_KNOWN_KEYS)})"
                for key in sorted(str(k) for k in manifest if k not in _KNOWN_KEYS)]
    return defects


_WEB_SEGMENT_RE = re.compile(r"[a-z0-9._-]+|\{[a-z][a-z0-9_]*\}")
_WEB_ORIGIN_RE = re.compile(r"https://[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+|http://localhost:[1-9][0-9]{0,4}")


def _web_shape(path: str) -> Tuple[str, ...]:
    """The path, parameters without their names."""
    return tuple("{}" if part.startswith("{") else part for part in path.split("/")[1:])


def _web_defects(manifest: Mapping[str, Any]) -> List[str]:
    """What a web app must declare (``technas.web`` writes it from the code): its routes, its origins, and no
    event of a bot next to ``web.request``."""
    events = manifest.get("evenements")
    asked = isinstance(events, list) and WEB_EVENT in events
    if "web" not in manifest:
        return ([f"`evenements` lists \"{WEB_EVENT}\" and `web` is missing: a web app declares its routes. Write it "
                 "with technas.web (App, @app.get(…)), which fills `web` from the code"] if asked else [])
    defects: List[str] = []
    if not asked:
        defects.append(f"`web` goes with \"{WEB_EVENT}\" in `evenements`, and only with it")
    elif len(events) > 1 or manifest.get("outils"):
        defects.append(f"a function is either a bot or a web app: \"{WEB_EVENT}\" does not mix with messages, tools, calls "
                       "or steps into the AI. Put the bot and the web app in two folders, deployed under two names")
    web = manifest["web"]
    if not isinstance(web, dict) or set(web) - {"routes", "origines"}:
        return defects + ["`web` is {\"routes\": [{\"method\": \"GET\", \"path\": \"/api/…\"}], \"origines\": [\"https://example.com\"]}"]
    routes = web.get("routes")
    if not isinstance(routes, list) or not 1 <= len(routes) <= MAX_WEB_ROUTES:
        defects.append(f"`web.routes` is a list of 1 to {MAX_WEB_ROUTES} routes: {{\"method\": \"GET\", \"path\": \"/api/…\"}}")
    else:
        seen = set()
        for i, route in enumerate(routes):
            method = route.get("method") if isinstance(route, dict) else None
            path = route.get("path") if isinstance(route, dict) else None
            if not isinstance(route, dict) or set(route) != {"method", "path"} or method not in WEB_METHODS:
                defects.append(f"`web.routes[{i}]` is {{\"method\", \"path\"}}, with a method among {', '.join(WEB_METHODS)}")
            elif (not isinstance(path, str) or not path.startswith("/") or len(path) > MAX_WEB_PATH
                    or any(not _WEB_SEGMENT_RE.fullmatch(part) or part in (".", "..") for part in path.split("/")[1:])
                    or len(set(re.findall(r"\{[^}]+\}", path))) != len(re.findall(r"\{[^}]+\}", path))):
                defects.append(f"`web.routes[{i}].path` starts with /, has {MAX_WEB_PATH} characters at most, and between "
                               "two / lowercase letters, digits, dots, hyphens and underscores, or one parameter "
                               "between braces, e.g. \"/api/tarifs/{code}\"")
            elif (method, _web_shape(path)) in seen:
                # As Technas reads it: /a/{x} and /a/{y} answer the same addresses.
                defects.append(f"`web.routes`: {method} {path} is declared twice")
            else:
                seen.add((method, _web_shape(path)))
    origins = web.get("origines", [])
    if (not isinstance(origins, list) or len(origins) > MAX_WEB_ORIGINS or len(set(map(str, origins))) != len(origins)
            or (origins != ["*"] and any(not isinstance(o, str) or not _WEB_ORIGIN_RE.fullmatch(o) for o in origins))):
        defects.append(f"`web.origines` is a list of {MAX_WEB_ORIGINS} origins at most, each written once: "
                       "\"https://example.com\" (https, the host, nothing after it), \"http://localhost:5173\" for a "
                       "try, or the single value \"*\" for a public API")
    return defects


def _file_defects(manifest: Mapping[str, Any]) -> List[str]:
    """What ``technas.json`` itself must say, whoever writes the rest: the runtime and the entry file."""
    defects: List[str] = []
    runtime = manifest.get("runtime")
    if runtime not in RUNTIMES:
        defects.append("`runtime` is required: \"python\" or \"node\"")
    entree = manifest.get("entree")
    if not isinstance(entree, str) or not entree.strip():
        defects.append("`entree` is required: the file of the bot, e.g. \"bot.py\" or \"bot.mjs\"")
    elif entree.startswith((".", "/", "\\")) or "/" in entree or "\\" in entree:
        defects.append("`entree` is a file at the root of the folder, e.g. \"bot.py\"")
    elif runtime in RUNTIMES and not entree.endswith(_EXTENSIONS[runtime]):
        defects.append(f"`entree` ends with {_EXTENSIONS[runtime]} for the {runtime} runtime")
    return defects


def _invalid(defects: List[str]) -> FunctionsError:
    return FunctionsError("invalid_function", "Function refused before any call: " + defects[0], 0, None, defects)


#: The other light modules: they travel with the bot (see ``_contents``), an import of them works once deployed.
_TRAVELS = ("canvas", "credits", "limits", "listing", "menus", "names", "referral", "sales")


def _technas_imports(root: Path) -> Tuple[bool, List[str]]:
    """(whether the python code of the folder imports ``technas.bot``, what else it imports from ``technas``)."""
    uses_bot, others = False, []
    for relative, path in _files(root):
        if not relative.endswith(".py") or relative.startswith("node_modules/"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, SyntaxError):
            continue
        for node in ast.walk(tree):
            names: List[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [f"{node.module}.{alias.name}" for alias in node.names] if node.module == "technas" else [node.module]
            for name in names:
                if (name == "technas" or name in ("technas.bot", "technas.web", "technas.db", "technas.files")
                        or name.startswith(("technas.bot.", "technas.web.", "technas.db.", "technas.files."))):
                    uses_bot = True      # technas.web travels with technas.bot, which it imports
                elif name.startswith("technas.") and name.split(".")[1] in _TRAVELS:
                    pass                 # travels when imported (see _contents), standard library only
                elif name.startswith("technas."):
                    others.append(f"{relative} imports {name}")
    return uses_bot, others


def _uses_web_module(root: Path) -> bool:
    """Whether the python code of the folder imports ``technas.web``."""
    return _uses_module(root, "web")


def _uses_module(root: Path, module: str) -> bool:
    """Whether the python code of the folder imports ``technas.<module>``."""
    full = f"technas.{module}"
    for relative, path in _files(root):
        if not relative.endswith(".py") or relative.startswith("node_modules/"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import) and any(a.name == full or a.name.startswith(full + ".") for a in node.names):
                return True
            if isinstance(node, ast.ImportFrom) and node.level == 0 and (
                    node.module == full or (node.module or "").startswith(full + ".")
                    or (node.module == "technas" and any(a.name == module for a in node.names))):
                return True
    return False


def _uses_bot_module(root: Path, runtime: Any) -> bool:
    if runtime == "node":
        return any(re.search(r"""["']technas/(bot|web)["']""", path.read_text(encoding="utf-8", errors="replace"))
                   for relative, path in _files(root)
                   if "/" not in relative and relative.endswith((".mjs", ".js", ".cjs")))
    return _technas_imports(root)[0]


def _own_technas(root: Path, runtime: Any) -> None:
    if runtime == "python" and ((root / "technas").exists() or (root / "technas.py").exists()) and _technas_imports(root)[0]:
        raise _invalid(["the folder has its own `technas` (folder or technas.py), and the archive needs that name "
                        "for the module your code imports (technas.bot): rename yours"])


@dataclass(frozen=True)
class _Folder:
    """What a folder holds: the manifest to send, and whether its bot asks for the whole SDK (``sdk=True``)."""

    manifest: Dict[str, Any]
    sdk: bool = False


def read_manifest(directory: Union[str, "os.PathLike[str]"]) -> Dict[str, Any]:
    """The manifest ``deploy`` sends for this folder. Nothing here calls the network.

    ``technas.json`` says the runtime and the entry file. When the entry file creates a ``Bot``
    (``technas.bot``), everything else comes from it: the file is loaded in a process of its
    runtime, and what the code declares wins over what ``technas.json`` says. A folder written for
    0.5.0 (a bare ``handle`` and a complete ``technas.json``) is read as before, without running it.

    A missing or wrong manifest raises ``FunctionsError`` ``invalid_function`` with its ``defects``.
    """
    return _inspect(directory).manifest


def _inspect(directory: Union[str, "os.PathLike[str]"]) -> _Folder:
    root = Path(directory)
    if not root.is_dir():
        raise _invalid([f"{root} is not a folder"])
    path = root / MANIFEST
    if not path.is_file():
        raise _invalid([f"{MANIFEST} is missing in {root}: run `technas init` to create it"])
    try:
        written = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _invalid([f"{MANIFEST} is not valid JSON"]) from None
    if not isinstance(written, dict):
        raise _invalid(_manifest_defects(written))
    defects = _file_defects(written)
    if not defects and not (root / written["entree"]).is_file():
        defects.append(f"`entree`: {written['entree']} is not in the folder")
    if not defects and _excluded(written["entree"]):
        defects.append(f"`entree`: {written['entree']} is in a place the archive leaves out")
    if defects:
        # A file written in full for 0.5.0 gets all its defects at once.
        raise _invalid((_manifest_defects(written) or defects) if "nom" in written else defects)
    manifest, sdk = dict(written), False
    _own_technas(root, written["runtime"])
    if "nom" not in written or _uses_bot_module(root, written["runtime"]):
        from . import _local  # imported here: only a folder with a Bot starts a process

        try:
            declared, sdk = _local.manifest(root, written["runtime"], written["entree"])
        except _local.LocalError as error:
            raise FunctionsError(error.code, error.message) from None
        except ValueError as error:
            raise _invalid([str(error)]) from None
        if declared is None and "nom" not in written:
            raise _invalid([f"{written['entree']} has a bare handle(event, ctx) and {MANIFEST} has no `nom`: create a Bot "
                            "in the entry file (see `technas guide`), or write the full manifest in "
                            f"{MANIFEST} (\"nom\", \"evenements\", \"outils\"…)"])
        manifest.update(declared or {})
    defects = _manifest_defects(manifest)
    if defects:
        raise _invalid(defects)
    return _Folder({key: manifest[key] for key in _KNOWN_KEYS if key in manifest}, sdk)


def _excluded(relative: str) -> bool:
    parts = relative.split("/")
    if any(p in _EXCLUDED_DIRS or fnmatch.fnmatchcase(p, ".env*") for p in parts[:-1]):
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pattern) for pattern in _EXCLUDED_FILES)


def _files(root: Path) -> List[Tuple[str, Path]]:
    found: List[Tuple[str, Path]] = []
    for current, dirs, files in os.walk(root):
        here = Path(current)
        # Pruned in place: an excluded folder is never walked. Links are left out (they may point outside).
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDED_DIRS and not fnmatch.fnmatchcase(d, ".env*")
                         and not (here / d).is_symlink())
        for name in sorted(files):
            path = here / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file() or _excluded(relative):
                continue
            found.append((relative, path))
    return sorted(found)


def _wants_packages(text: str) -> bool:
    """True when a requirements file names at least one package (comments and options alone install nothing)."""
    lines = (line.split(" #")[0].strip() for line in text.splitlines())
    return any(line and not line.startswith(("#", "-")) for line in lines)


class _Watch:
    """Told what ``check`` and ``deploy`` are doing, step after step. This one says nothing: the
    ``technas`` command gives one that draws each step in the terminal."""

    #: The manifest read from the folder, once the bot is loaded.
    manifest: Optional[Dict[str, Any]] = None

    @contextlib.contextmanager
    def step(self, key: str) -> Iterator[None]:
        """One step: ``read``, ``install``, ``pack``, ``send``, ``serve`` or ``key``."""
        yield

    def note(self, text: str) -> None:
        """Something passing by during the step (the name of a package being installed)."""

    def detail(self, *parts: str) -> None:
        """What the step found, kept once it is done."""

    def untimed(self) -> None:
        """This step took no time worth saying."""

    def weigh(self, size: int, files: int) -> None:
        """The archive is packed: its bytes and its files."""


def _size(count: int) -> str:
    return f"{count / 1024:.1f} KB" if count < 1024 * 1024 else f"{count / (1024 * 1024):.1f} MB"


def _megabytes(size: int) -> str:
    # Rounded up, so that a size just over a limit never reads as the limit itself.
    hundredths = -(-size * 100 // (1024 * 1024))
    return (f"{hundredths // 100}" if hundredths % 100 == 0 else f"{hundredths / 100:.2f}") + " MB"


def _follow_pip(log: Path, done: threading.Event, tell: Callable[[str], None]) -> None:
    """Say the name of each package as pip gets to it, read from the log pip writes while it works."""
    seen = 0
    while True:
        last = done.is_set()
        try:
            text = log.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = ""
        end = len(text) if last else text.rfind("\n") + 1
        for kind, what in re.findall(r"(Collecting|Processing) (\S+)", text[seen:end]):
            name = Path(what).name.split("-")[0] if kind == "Processing" else re.split(r"[<>=!~;\[ ]", what)[0]
            if name:
                tell(name)
        seen = max(seen, end)
        if last:
            return
        done.wait(0.1)


def install_packages(directory: Union[str, "os.PathLike[str]"], *, cache: bool = True,
                     extra: Sequence[str] = (), _watch: Optional[_Watch] = None) -> Optional[Path]:
    """Install what ``requirements.txt`` lists (and ``extra`` requirements), built for the server (Linux
    x86_64, Python 3.13), and return the folder that holds the result. ``None`` when there is nothing to install.

    The server installs nothing: ``deploy`` puts the packages IN the archive. Only ready-made wheels
    are taken (nothing is compiled on your machine), so a Mac or a Windows PC gives the same archive
    as Linux. The result is kept in ``.technas/deps/<digest>`` and reused until the list changes;
    ``cache=False`` installs again. Your own files are never touched.
    """
    root = Path(directory)
    path = root / REQUIREMENTS
    content = path.read_bytes() if path.is_file() else b""
    listed = _wants_packages(content.decode("utf-8", "replace"))
    if not listed and not extra:
        return None
    what = REQUIREMENTS if listed else "the packages the SDK needs"
    digest = hashlib.sha256((content if listed else b"") + b"\0" + "\n".join(extra).encode("utf-8") + b"\0"
                            + " ".join(_PIP_TARGET).encode("ascii")).hexdigest()[:16]
    target = root / CACHE_DIR / "deps" / digest
    if cache and (target / _COMPLETE).is_file():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="installing-", dir=str(target.parent)))
    try:
        command = [sys.executable, "-m", "pip", "install", *(["-r", REQUIREMENTS] if listed else []), *extra,
                   "--target", str(work), *_PIP_TARGET, "--retries", "1", "--timeout", "10",
                   "--disable-pip-version-check", "--no-input", "--quiet"]
        finished, follower, log = threading.Event(), None, work.parent / f"{work.name}.log"
        if _watch is not None:
            # pip stays quiet on the terminal and tells its story in a file: the names are read from it as they come.
            command += ["--log", str(log)]
            follower = threading.Thread(target=_follow_pip, args=(log, finished, _watch.note), daemon=True)
            follower.start()
        try:
            done = subprocess.run(command, cwd=str(root), capture_output=True, text=True, timeout=PIP_TIMEOUT,
                                  env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
        except subprocess.TimeoutExpired:
            raise _invalid([f"{what}: pip did not finish within {PIP_TIMEOUT:g} seconds. Check your connection "
                            "and run the same command again" + _PRIVATE_INDEX]) from None
        if done.returncode != 0:
            raise _invalid([_pip_failure(done.stderr or done.stdout, what)])
        for found in sorted(work.rglob("__pycache__"), reverse=True):
            shutil.rmtree(found, ignore_errors=True)
        shutil.rmtree(work / "bin", ignore_errors=True)
        for record in work.glob("*.dist-info/RECORD"):
            record.unlink()
        (work / _COMPLETE).write_text(digest, encoding="ascii")
        shutil.rmtree(target, ignore_errors=True)
        os.replace(work, target)
    finally:
        finished.set()
        if follower is not None:
            follower.join(timeout=2)
        with contextlib.suppress(OSError):
            log.unlink()
        shutil.rmtree(work, ignore_errors=True)
    return target


def _installed(packages: Optional[Path]) -> List[str]:
    """The names of the packages a folder of ``install_packages`` holds."""
    if packages is None:
        return []
    return sorted({path.name[:-len(".dist-info")].rsplit("-", 1)[0] for path in packages.glob("*.dist-info")})


def _build(directory: Union[str, "os.PathLike[str]"], cache: bool, watch: _Watch) -> Tuple["_Folder", bytes]:
    """Read the bot, install its packages, pack the archive: what ``check`` and ``deploy`` share, step by step."""
    root = Path(directory)
    with watch.step("read"):
        folder = _inspect(root)
        manifest = folder.manifest
        watch.manifest = manifest
        watch.detail(str(manifest["nom"]), f"{manifest['runtime']} ({manifest['entree']})")
    with watch.step("install"):
        kept = {path.parent for path in (root / CACHE_DIR / "deps").glob(f"*/{_COMPLETE}")} if cache else set()
        packages = install_packages(root, cache=cache, extra=_sdk_parts()[0] if folder.sdk else (), _watch=watch)
        names = _installed(packages)
        if names:
            watch.detail(", ".join(names) + (" (kept from the last time)" if packages in kept else ""))
        else:
            watch.detail("none to install")
            watch.untimed()
    with watch.step("pack"):
        # The packages are in the cache now, whatever `cache` said: they are not installed twice.
        archive = pack(root, cache=True, sdk=folder.sdk)
        watch.weigh(len(archive), len(zipfile.ZipFile(io.BytesIO(archive)).namelist()))
    return folder, archive


#: The pip configuration of a machine may name a private index that does not answer from here.
_PRIVATE_INDEX = (f". If a private index of this machine does not answer, try without the pip configuration: "
                  f"PIP_CONFIG_FILE={os.devnull} technas deploy …")


def _pip_failure(output: str, what: str) -> str:
    if "No module named pip" in output:
        return (f"{what}: pip is missing from this Python. Run `{Path(sys.executable).name} -m ensurepip --upgrade`, "
                "then the same command again")
    missing = re.findall(r"No matching distribution found for (\S+)", output)
    if missing:
        return (f"{what}: `{missing[0]}` has no ready-made wheel for the server (Linux x86_64, Python 3.13), "
                "or does not exist under that name and version. Pin a version that publishes one, or copy a "
                "pure Python module into the folder")
    lines = [line.strip() for line in output.splitlines() if line.strip() and not line.startswith(("WARNING", "[notice]"))]
    return f"{what}: pip could not install the packages: {lines[-1] if lines else 'no reason given'}" + _PRIVATE_INDEX


#: The thin packages `technas` depends on: pure python, they travel in the archive as they are on this machine.
_OUR_PACKAGES = ("technas-pay", "technas-accounts")


def _sdk_parts() -> Tuple[List[str], List[Path]]:
    """What ``Bot(…, sdk=True)`` adds to the archive besides ``technas`` itself: (the requirements to install as
    wheels for the server, the folders of our own pure packages, copied from this machine)."""
    lines: List[str] = []
    folders: List[Path] = []
    seen = set()

    def visit(distribution: str) -> None:
        for requirement in importlib.metadata.requires(distribution) or []:
            if "extra ==" in requirement:
                continue
            name = re.match(r"[A-Za-z0-9_.\-]+", requirement)
            if name is None:
                continue
            if name.group(0).lower().replace("_", "-") in _OUR_PACKAGES or "@" in requirement.split(";")[0]:
                # A package of ours (or one installed from a repository): pure python, copied as it is here.
                if name.group(0) in seen:
                    continue
                seen.add(name.group(0))
                spec = importlib.util.find_spec(name.group(0).replace("-", "_"))
                if spec is None or not spec.submodule_search_locations:
                    raise _invalid([f"sdk=True: the package {name.group(0)} is not installed on this machine. "
                                    "Reinstall technas (pip install --force-reinstall technas…), then run the same command again"])
                folders.append(Path(list(spec.submodule_search_locations)[0]))
                visit(name.group(0))
            elif requirement not in lines:
                lines.append(requirement)

    try:
        visit("technas")
    except importlib.metadata.PackageNotFoundError:
        raise _invalid(["sdk=True: technas is not installed as a package on this machine (pip install technas…), "
                        "so its dependencies cannot be listed"]) from None
    return lines, folders


def _heaviest(packages: Optional[Path]) -> str:
    if packages is None:
        return ""
    sizes: Dict[str, int] = {}
    for relative, path in _files(packages):
        top = relative.split("/")[0]
        if not top.endswith(".dist-info") and top != _COMPLETE:
            sizes[top] = sizes.get(top, 0) + path.stat().st_size
    ranked = sorted(sizes.items(), key=lambda item: (-item[1], item[0]))[:5]
    return ". The heaviest packages: " + ", ".join(f"{name} {_megabytes(size)}" for name, size in ranked) if ranked else ""


def _contents(root: Path, cache: bool, sdk: bool) -> Tuple[Dict[str, bytes], Optional[Path]]:
    uses_bot = _technas_imports(root)[0]
    _own_technas(root, "python")
    extra, ours = _sdk_parts() if sdk else ([], [])
    packages = install_packages(root, cache=cache, extra=extra)
    contents: Dict[str, bytes] = {}
    if packages is not None:
        contents.update((relative, path.read_bytes()) for relative, path in _files(packages) if relative != _COMPLETE)
    for folder in ours:
        contents.update((f"{folder.name}/{relative}", path.read_bytes()) for relative, path in _files(folder))
    # Your own files come after the packages: yours win on a path that both have.
    contents.update((relative, path.read_bytes()) for relative, path in _files(root))
    if uses_bot or sdk:
        # The hosted function has no SDK installed: what the code imports travels with it. Written last:
        # a package named `technas` in requirements.txt cannot take its place.
        for name in [n for n in contents if n == "technas.py" or n.startswith("technas/")]:
            del contents[name]
        here = Path(__file__).resolve().parent
        if sdk:
            # Bot(…, sdk=True): the whole SDK, so that ctx.technas is the same client as on this machine.
            contents.update((f"technas/{relative}", path.read_bytes()) for relative, path in _files(here))
        else:
            # The one light module, standard library only.
            contents["technas/__init__.py"] = b""
            contents["technas/bot.py"] = (here / "bot.py").read_bytes()
            contents["technas/db.py"] = (here / "db.py").read_bytes()      # ctx.db, standard library only
            contents["technas/files.py"] = (here / "files.py").read_bytes()  # ctx.media, standard library only
            contents["technas/limits.py"] = (here / "limits.py").read_bytes()  # PerUser, standard library only
            contents["technas/referral.py"] = (here / "referral.py").read_bytes()  # Referral, standard library only
            if _uses_web_module(root):
                contents["technas/web.py"] = (here / "web.py").read_bytes()
            if _uses_module(root, "credits"):                           # Credits, standard library only
                contents["technas/credits.py"] = (here / "credits.py").read_bytes()
            if _uses_module(root, "credits") or _uses_module(root, "sales"):    # Product; a pack in Stars is one
                contents["technas/sales.py"] = (here / "sales.py").read_bytes()
            if _uses_module(root, "menus"):                             # MenuTree, standard library only
                contents["technas/menus.py"] = (here / "menus.py").read_bytes()
            if _uses_module(root, "listing"):                           # Listing, standard library only
                contents["technas/listing.py"] = (here / "listing.py").read_bytes()
            if _uses_module(root, "canvas"):                            # Canvas, ExamQuestion: standard library only
                contents["technas/canvas.py"] = (here / "canvas.py").read_bytes()
    return contents, packages


def pack(directory: Union[str, "os.PathLike[str]"], *, cache: bool = True, sdk: Optional[bool] = None) -> bytes:
    """The zip archive ``deploy`` sends.

    In it: the folder without ``.git``, ``__pycache__``, ``.venv``, ``venv``, ``.technas``,
    ``.pytest_cache``, ``.env*``, ``*.pyc`` and ``.DS_Store`` (``node_modules`` is kept); the packages
    of ``requirements.txt``, installed for the server (see ``install_packages``); and, when the code
    imports ``technas.bot``, that one module (``technas/bot.py``), because the hosted function has no
    SDK installed. With ``Bot(…, sdk=True)`` the whole ``technas`` package and what it needs go in
    instead (``sdk``: leave ``None`` to read it from the bot).

    The same folder always gives the same bytes. More than 5,000 files, more than 10 MB zipped or
    50 MB unzipped raises ``FunctionsError`` ``invalid_function`` before any call.
    """
    root = Path(directory)
    if sdk is None:
        sdk = False
        if _technas_imports(root)[0] and (root / MANIFEST).is_file():
            sdk = _inspect(root).sdk
    contents, packages = _contents(root, cache, sdk)
    if len(contents) > MAX_FILES:
        raise _invalid([f"the archive has {len(contents)} files, {MAX_FILES} at most (packages and node_modules included)"
                        + _heaviest(packages)])
    unpacked = sum(len(data) for data in contents.values())
    if unpacked > MAX_UNPACKED_BYTES:
        raise _invalid([f"the archive weighs {_megabytes(unpacked)} once unzipped, {_megabytes(MAX_UNPACKED_BYTES)} at most"
                        + _heaviest(packages)])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative in sorted(contents):
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, contents[relative])
    data = buffer.getvalue()
    if len(data) > MAX_ARCHIVE_BYTES:
        raise _invalid([f"the archive weighs {_megabytes(len(data))}, {_megabytes(MAX_ARCHIVE_BYTES)} at most: remove what "
                        "the code does not need" + _heaviest(packages)])
    return data


@dataclass(frozen=True)
class Check:
    """What ``check`` found: the folder is ready to deploy. Nothing was sent."""

    #: The manifest ``deploy`` would send.
    manifest: Dict[str, Any]
    #: The archive ``deploy`` would send (zip).
    archive: bytes = field(repr=False, default=b"")
    #: Files in the archive.
    files: int = 0
    #: What is worth a look without blocking the deploy, one sentence each.
    warnings: List[str] = field(default_factory=list)
    #: True for ``Bot(…, sdk=True)``: the whole SDK is in the archive, and ``deploy`` stores ``TECHNAS_SECRET``.
    sdk: bool = False

    @property
    def size(self) -> int:
        """Bytes of the archive."""
        return len(self.archive)


def check(directory: Union[str, "os.PathLike[str]"] = ".", *, cache: bool = True) -> Check:
    """Everything ``deploy`` verifies, without sending anything: the bot loads, its manifest and every
    limit hold, the packages install, the archive fits. Raises ``FunctionsError`` like ``deploy``."""
    return _check(directory, cache, _Watch())


def _check(directory: Union[str, "os.PathLike[str]"], cache: bool, watch: _Watch) -> Check:
    root = Path(directory)
    folder, archive = _build(root, cache, watch)
    manifest = folder.manifest
    warnings: List[str] = []
    if not manifest.get("repli") and "web" not in manifest:      # a web app has no fallback sentence: it answers 502
        warnings.append("no fallback sentence: when the code fails, the person receives the default one of Technas. "
                        "Choose yours: Bot(…, fallback=\"…\")")
    if manifest["runtime"] == "python" and not folder.sdk:
        warnings += [f"{found}: the hosted code only has technas.bot, so this import fails once deployed. Create the bot "
                     "with Bot(…, sdk=True) and use ctx.technas" for found in _technas_imports(root)[1]]
    return Check(manifest, archive, len(zipfile.ZipFile(io.BytesIO(archive)).namelist()), warnings, folder.sdk)


def message_event(text: str = "", sender: str = "22890000000", name: str = "Test", *, choice: Optional[str] = None,
                  state: Optional[Mapping[str, Any]] = None, media: Any = None, reply_to: Optional[str] = None,
                  location: Any = None, choice_typed: Optional[str] = None,
                  channel: str = "whatsapp", receiver: Any = None) -> Dict[str, Any]:
    """A ``whatsapp.message`` event to give to ``invoke``, as your code receives it from a real person.

    ``choice``: the id of the button the person picked. ``state``: the memory of the conversation to
    start from (without it, the server uses the one it keeps for ``sender``).
    ``media``: a file the person sends, ``text`` being its caption. For ``run_local``, the path of a
    file of this machine (``"photo.jpg"``): the bot reads the file itself. For ``invoke``, an
    ``https://`` address the hosted bot can read. ``reply_to``: the id of the message the person
    answers to. ``location``: a ``(latitude, longitude)`` pair the person shares. ``choice_typed``: with
    ``choice``, what the person wrote when Technas read it as that pick (``text`` is then the title).
    ``channel``: ``Channel.INSTAGRAM``, ``Channel.MESSENGER``, ``Channel.TELEGRAM`` or ``Channel.TECHNAS_CHAT`` for a
    bot that declares it (``Bot(…, channels=[…])``). ``receiver``: on Instagram and Messenger, the account the person
    wrote to: ``Receiver("17841400000000001", reference="pro-42")`` (``technas.bot``).
    """
    where = str(getattr(channel, "value", channel))
    if f"{where}.message" not in MESSAGE_EVENTS:
        raise FunctionsError("invalid_request", "channel is one of " + ", ".join(e.split(".")[0] for e in MESSAGE_EVENTS))
    if where != "whatsapp" and sender == "22890000000":
        from . import bot as _names  # here: the names of the people of a test live with the bot
        sender = _names._test_person(where)            # as Technas names a person who has no phone number there
    event: Dict[str, Any] = {"type": f"{where}.message", "text": text, "from": sender, "name": name}
    if choice is not None:
        event["choice"] = choice
        if choice_typed:
            event["choice_typed"] = choice_typed
    if state is not None:
        event["state"] = dict(state)
    if media is not None:
        event.update(_media(media))
    if reply_to is not None:
        if not isinstance(reply_to, str) or not reply_to.strip() or len(reply_to) > MAX_QUOTE:
            raise FunctionsError("invalid_request", f"reply_to is the id of the message the person answers to, a text of "
                                                    f"{MAX_QUOTE} characters at most, e.g. reply_to=\"wamid.1\"")
        event["reply_to"] = {"id": reply_to}
    if receiver is not None:
        from . import bot as _bot
        if not isinstance(receiver, _bot.Receiver) or where not in ("instagram", "messenger"):
            raise FunctionsError("invalid_request", "receiver is a Receiver of technas.bot, on Instagram or Messenger: "
                                                    "receiver=Receiver(\"17841400000000001\", reference=\"pro-42\")")
        event["receiver"] = receiver.to_wire()
    if location is not None:
        from . import bot as _bot

        try:
            event["location"] = _bot.Location.of(location).to_wire()
        except _bot.BotError as error:
            raise FunctionsError("invalid_request", str(error).rstrip(".")) from None
    return event


def _media(given: Any) -> Dict[str, Any]:
    """What a message event carries for a file: ``media``, or ``media_refused`` for one that is too heavy."""
    from . import bot as _bot  # here: only a message with a file needs it

    if isinstance(given, Mapping):
        return {"media": dict(given)}
    if isinstance(given, _bot.Media):
        return {"media": given.to_wire()}
    if isinstance(given, str) and re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", given):
        if not given.startswith("https://") or len(given) > _bot.MAX_MEDIA_URL or " " in given:
            raise FunctionsError("invalid_request", "media is the path of a file of this machine, or an address that "
                                                    "starts with https:// (2,000 characters at most, no space)")
        name = _bot._file_name(given)
        kind, mime = _bot._file_type(name)
        return {"media": {"kind": str(kind), "mime": mime, "size": 0, "name": name or None, "url": given,
                          "expires": int(time.time()) + _bot.MEDIA_LINK_MINUTES * 60}}
    try:
        found = _bot.Media.from_file(given)
    except _bot.MediaError:
        raise FunctionsError("invalid_request", f"{given} is not a file of this machine: give the path of a photo, a "
                                                "voice note or a document, e.g. ./photo.jpg") from None
    if found.size > _bot.MAX_MEDIA_BYTES:       # as on the platform: the message arrives, without the file
        return {"media": None, "media_refused": str(_bot.MediaRefused.TOO_LARGE)}
    return {"media": found.to_wire()}


def tool_event(tool: str, arguments: Optional[Mapping[str, Any]] = None, sender: str = "22890000000") -> Dict[str, Any]:
    """A ``connector.tool`` event to give to ``invoke``: the AI of a flow calls one of your tools."""
    return {"type": "connector.tool", "outil": tool, "arguments": dict(arguments or {}), "from": sender}


def _with_state(event: Dict[str, Any], state: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    if state is not None:
        event["state"] = dict(state)
    return event


def _with_show(event: Dict[str, Any], can_show: Any) -> Dict[str, Any]:
    """``can_show`` of an event of a call: written only when true, as an older Technas says nothing."""
    if not isinstance(can_show, bool):
        raise FunctionsError("invalid_request", "can_show is True for a call that can show an image (a video call "
                                                f"on Technas Chat), False otherwise (got {can_show!r})")
    if can_show:
        event["can_show"] = True
    return event


def _call_channel(channel: Any) -> str:
    """Where a call event takes place: ``whatsapp`` (the default), ``phone`` or ``technas_chat``, or a ``Channel``."""
    channel = getattr(channel, "value", channel)
    if channel not in _CALL_CHANNELS:
        raise FunctionsError("invalid_request", f"channel is one of {', '.join(_CALL_CHANNELS)} (got {channel!r})")
    return channel


def call_start_event(sender: str = "22890000000", *, state: Optional[Mapping[str, Any]] = None,
                     channel: Any = "whatsapp", stream: Any = None, can_show: bool = False) -> Dict[str, Any]:
    """A ``call.start`` event to give to ``invoke``: a person calls the number (``@bot.on_call_start``).

    ``channel``: where the call takes place, ``whatsapp`` (the default), ``phone`` (a real phone number) or
    ``technas_chat``, or a ``Channel``. The same on the three other call events.

    ``stream``: the live stream the event offers (``call.stream``), for a bot with ``bot.call_stream(…)``: a
    ``CallStream``, or what ``technas.stream.replay(…)`` gives (``played.to_event()``). Left out, ``run_local``
    offers one on example.com that nothing serves. The event then holds a secret: never log it.

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    event = {"type": "call.start", "from": sender, "channel": _call_channel(channel)}
    if stream is not None:
        offered = stream.to_event() if callable(getattr(stream, "to_event", None)) else stream
        if not isinstance(offered, Mapping) or not all(isinstance(offered.get(key), str) and offered.get(key)
                                                       for key in ("url", "secret")):
            raise FunctionsError("invalid_request", "stream is a CallStream, e.g. CallStream(played.url, "
                                                    "played.secret, audio=True) with what technas.stream.replay(…) gives")
        event["stream"] = dict(offered)
    return _with_state(_with_show(event, can_show), state)


def call_speech_event(text: str, sender: str = "22890000000", *, turn: int = 1, elapsed: int = 0,
                      state: Optional[Mapping[str, Any]] = None, channel: Any = "whatsapp", can_show: bool = False) -> Dict[str, Any]:
    """A ``call.speech`` event to give to ``invoke``: the caller just said ``text`` (``@bot.on_call_speech``).

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    return _with_state(_with_show({"type": "call.speech", "text": text, "from": sender, "turn": turn, "elapsed": elapsed,
                        "channel": _call_channel(channel)}, can_show), state)


def call_keys_event(keys: str, sender: str = "22890000000", *, end: Any = "terminator", turn: int = 1, elapsed: int = 0,
                    state: Optional[Mapping[str, Any]] = None, channel: Any = "whatsapp", can_show: bool = False) -> Dict[str, Any]:
    """A ``call.keys`` event to give to ``invoke``: the caller typed ``keys`` on the keypad (``@bot.on_call_keys``).

    ``keys``: among ``0-9`` and ``*``, without the ``#`` that ends the entry. ``end``: ``terminator`` (the
    default: the caller typed ``#``), ``timeout`` or ``max``, or a ``KeysEnd``.

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    if not isinstance(keys, str) or len(keys) > 32 or any(key not in "0123456789*" for key in keys):
        raise FunctionsError("invalid_request", "keys are among 0-9 and *, 32 at most, without the # that ends the "
                                                "entry, e.g. \"1234\" (a # alone: \"\")")
    end = getattr(end, "value", end)
    if end not in _KEYS_ENDS:
        raise FunctionsError("invalid_request", f"end is one of {', '.join(_KEYS_ENDS)} (got {end!r})")
    return _with_state(_with_show({"type": "call.keys", "keys": keys, "end": end, "from": sender, "turn": turn,
                        "elapsed": elapsed, "channel": _call_channel(channel)}, can_show), state)


def call_video_event(image: Any, sender: str = "22890000000", *, at: float = 0.0, turn: int = 1,
                     elapsed: Optional[int] = None, width: Optional[int] = None, height: Optional[int] = None,
                     state: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Dict[str, Any]:
    """A ``call.video`` event to give to ``invoke``: an image of the camera of the caller (``@bot.on_call_video``).

    ``image``: the bytes of a JPEG, or the path of one on this machine. ``at``: seconds since the call started.
    ``width`` and ``height``: read in the file unless you give them.

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    from . import bot as _bot  # here: only an image needs it

    frame = _bot._frame(image, at=at, width=width, height=height, turn=turn, elapsed=elapsed,
                        refuse=lambda said: FunctionsError("invalid_request", said.rstrip(".")),
                        example="call_video_event(Path(\"face.jpg\").read_bytes())")
    return _with_state(_with_show({"type": "call.video", "image": frame.to_event(), "at": frame.at, "from": sender, "turn": frame.turn,
                        "elapsed": frame.elapsed}, can_show), state)


def call_camera_event(on: bool, sender: str = "22890000000", *, at: float = 0.0, turn: int = 1,
                      elapsed: Optional[int] = None, state: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Dict[str, Any]:
    """A ``call.camera`` event to give to ``invoke``: the caller turned the camera off, or back on (``@bot.on_call_camera``).

    ``on``: ``True`` for a camera turned back on, ``False`` for one turned off. ``at``: seconds since the call started.

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    from . import bot as _bot  # here: only a call needs it

    change = _bot._camera_change(on, at=at, turn=turn, elapsed=elapsed,
                                 refuse=lambda said: FunctionsError("invalid_request", said.rstrip(".")),
                                 example="call_camera_event(False)")
    return _with_state(_with_show({"type": "call.camera", "camera": change.to_event(), "at": change.at, "from": sender,
                        "turn": change.turn, "elapsed": change.elapsed}, can_show), state)


def call_microphone_event(on: bool, sender: str = "22890000000", *, at: float = 0.0, turn: int = 1,
                      elapsed: Optional[int] = None, state: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Dict[str, Any]:
    """A ``call.microphone`` event to give to ``invoke``: the caller muted the microphone, or opened it again (``@bot.on_call_microphone``).

    ``on``: ``True`` for a microphone opened again, ``False`` for one muted. ``at``: seconds since the call started.

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    from . import bot as _bot  # here: only a call needs it

    change = _bot._microphone_change(on, at=at, turn=turn, elapsed=elapsed,
                                 refuse=lambda said: FunctionsError("invalid_request", said.rstrip(".")),
                                 example="call_microphone_event(False)")
    return _with_state(_with_show({"type": "call.microphone", "microphone": change.to_event(), "at": change.at, "from": sender,
                        "turn": change.turn, "elapsed": change.elapsed}, can_show), state)


def call_interrupted_event(sender: str = "22890000000", *, at: float = 0.0, turn: int = 1,
                           elapsed: Optional[int] = None, state: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Dict[str, Any]:
    """A ``call.interrupted`` event to give to ``invoke``: the caller cut the assistant off (``@bot.on_call_interrupted``).

    ``at``: seconds since the call started.

    ``can_show=True``: the call can show an image (``Say(…).show(url)``), as Technas says it in a video call on
    Technas Chat to a bot with ``bot.call_show()``.
    """
    from . import bot as _bot  # here: only a call needs it

    moment = _bot._interruption(at=at, turn=turn, elapsed=elapsed,
                                refuse=lambda said: FunctionsError("invalid_request", said.rstrip(".")))
    return _with_state(_with_show({"type": "call.interrupted", "at": moment.at, "from": sender, "turn": moment.turn,
                        "elapsed": moment.elapsed}, can_show), state)


def call_stream_event(state: str = "connected", sender: str = "22890000000", *, reason: Optional[str] = None,
                      duration: Optional[int] = None, resumed: bool = False, turn: int = 1, elapsed: int = 0,
                      memory: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """A ``call.stream_state`` event to give to ``invoke``: what becomes of the live stream (``@bot.on_call_stream``).

    ``state``: ``connected``, ``disconnected``, ``refused`` or ``stopped`` (``CallStreamState``). ``reason`` and
    ``duration`` (seconds) go with the second and the last. ``memory``: the memory of the conversation.
    """
    from . import bot as _bot  # here: only a call needs it

    change = _bot._stream_change(state, reason=reason, duration=duration, resumed=resumed, turn=turn, elapsed=elapsed,
                                 refuse=lambda said: FunctionsError("invalid_request", said.rstrip(".")))
    return _with_state({"type": "call.stream_state", "stream": change.to_event(), "from": sender,
                        "turn": change.turn, "elapsed": change.elapsed}, memory)


def due_event(data: Any = None, sender: str = "22890000000", *, attempt: int = 1, name: str = "Test",
              state: Optional[Mapping[str, Any]] = None, channel: str = "whatsapp",
              key: Optional[str] = None) -> Dict[str, Any]:
    """A ``task.due`` event to give to ``invoke``: a reminder asked with ``ctx.later(…, data=data)`` is due (``@bot.on_due``).

    ``data``: what ``ctx.later`` gave, plain JSON, 4,096 bytes at most. ``attempt``: its place in the chain, 1 to
    100. ``key``: what ``ctx.later(key=…)`` gave (``due.key``).
    Technas plays it as a try (``task: "essai"``, ``can_reply: true``): nothing is sent and a reminder it asks
    again is not kept. To play ``can_reply`` false, write ``bot.test_due(…, can_reply=False)``.
    ``channel="call"``: the person is still on the call that asked it (``run_local`` only: a try at Technas is
    always written).
    """
    try:
        size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise FunctionsError("invalid_request", "data is plain JSON: an object, a list, a text, a number, true, false "
                                                "or null") from None
    if size > 4096:
        raise FunctionsError("invalid_request", f"data weighs {size:,} bytes as JSON, 4,096 at most")
    _attempt_and_key(attempt, key)
    return _with_state({"type": DUE_EVENT, "data": data, "attempt": attempt, "from": sender, "name": name,
                        **({"key": key} if key is not None else {}), **_on_channel(channel)}, state)


def sale_event(product: str, *, title: str = "Test", stars: int = 1, data: Optional[Mapping[str, Any]] = None,
               sender: str = "telegram-7000000001", id: str = "0" * 32, refunded: bool = False,
               state: Optional[Mapping[str, Any]] = None, amount: Optional[str] = None,
               currency: str = "XOF") -> Dict[str, Any]:
    """A ``sale.paid`` event to give to ``run_local``: a payment in Telegram Stars is received (``@bot.on_paid``), or
    given back (``refunded=True``, ``@bot.on_refunded``). No money moves. ``amount="500"`` (and ``currency``): paid in
    money in Technas Chat, by a ``sender`` such as ``"tc-…"``."""
    moment = int(time.time())
    money = amount is not None
    return _with_state({"type": SALE_REFUNDED_EVENT if refunded else SALE_PAID_EVENT, "from": sender,
                        "channel": "technas_chat" if money else "telegram",
                        "payment": {"id": id, "charge_id": "" if money else "test", "product": product, "title": title,
                                    "amount": amount if money else stars, "currency": currency if money else "XTR",
                                    "method": "technas_pay" if money else "telegram_stars", "data": dict(data or {}), "test": True,
                                    "paid_at": moment, "refunded_at": moment if refunded else None}}, state)


def status_event(status: Any = "read", sender: str = "22890000000", *, key: Optional[str] = None,
                 message_id: str = "wamid.essai", at: Optional[int] = None, error: Optional[Mapping[str, Any]] = None,
                 state: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """A ``whatsapp.status`` event to give to ``invoke``: Meta says how a message sent with ``.track(key)`` went
    (``@bot.on_status``).

    ``status``: ``sent``, ``delivered``, ``read`` or ``failed`` (or a ``StatusKind``). ``at``: when Meta saw it,
    in seconds since 1970 (now if None). ``error``: ``{"code": 131047, "title": "…"}``, for ``failed`` only.
    ``read`` may never come (the person turned read receipts off): a bot never waits for it.
    """
    status = getattr(status, "value", status)
    if status not in STATUSES:
        raise FunctionsError("invalid_request", f"status is one of {', '.join(STATUSES)} (got {status!r})")
    _attempt_and_key(1, key)
    if at is not None and (isinstance(at, bool) or not isinstance(at, int) or at <= 0):
        raise FunctionsError("invalid_request", f"at is a time in seconds since 1970 (got {at!r})")
    if error is not None and (status != "failed" or not isinstance(error, Mapping)):
        raise FunctionsError("invalid_request", "error goes with status \"failed\" only: {\"code\": 131047, \"title\": \"…\"}")
    if not isinstance(message_id, str) or not message_id or len(message_id) > 200:
        raise FunctionsError("invalid_request", "message_id is the id of the message Meta gave, 1 to 200 characters")
    event: Dict[str, Any] = {"type": STATUS_EVENT, "status": status, "from": sender, "id": message_id}
    if key is not None:
        event["key"] = key
    if at is not None:
        event["at"] = at
    if error is not None:
        event["error"] = {"code": error.get("code"), "title": error.get("title")}
    return _with_state(event, state)


def channel_connected_event(channel: Any = "instagram", account_id: str = "17841400000000001",
                            account_name: str = "salon.awa", *, reference: Optional[str] = None) -> Dict[str, Any]:
    """A ``channel.connected`` event to give to ``run_local``: an Instagram account or a Facebook page was just
    connected to the bot with a link (``@bot.on_channel_connected``).

    ``channel``: ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``. ``account_id``: the id Meta gives the account or the
    page. ``account_name``: its name there. ``reference``: the one given to the link. Nobody wrote: the bot sends nothing back.
    """
    where = _link_channel(channel).value
    if not isinstance(account_id, str) or not account_id.strip() or len(account_id) > 200:
        raise FunctionsError("invalid_request", "account_id is the id Meta gives the account or the page, 1 to 200 "
                                                "characters")
    if not isinstance(account_name, str) or len(account_name) > 200:
        raise FunctionsError("invalid_request", "account_name is the name of the account or the page, 200 characters "
                                                "at most")
    return {"type": CHANNEL_CONNECTED_EVENT, "channel": where, "account": {
        "id": account_id, "name": account_name, **({} if reference is None else {"reference": _reference(reference)})}}


def _attempt_and_key(attempt: Any, key: Any) -> None:
    """The place in a chain (1 to 100) and the key (1 to 64 characters among A-Z a-z 0-9 _ . : -, or None)."""
    if isinstance(attempt, bool) or not isinstance(attempt, int) or not 1 <= attempt <= 100:
        raise FunctionsError("invalid_request", f"attempt is a whole number from 1 to 100 (got {attempt!r})")
    if key is not None and (not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", key)):
        raise FunctionsError("invalid_request", f"key is 1 to 64 characters among A-Z a-z 0-9 _ . : - (got {key!r})")


def _on_channel(channel: str) -> Dict[str, Any]:
    """Where a reminder or a return address is played: written (``whatsapp``), or said during the call (``call``)."""
    channel = str(getattr(channel, "value", channel))
    if channel not in ("whatsapp", "instagram", "messenger", "telegram", "technas_chat", "call"):
        raise FunctionsError("invalid_request", "channel is \"whatsapp\", \"instagram\", \"messenger\", \"telegram\", "
                                                f"\"technas_chat\" or \"call\" (got {channel!r})")
    return {"channel": "call", "call": "essai"} if channel == "call" else {"channel": channel} if channel != "whatsapp" else {}


def callback_event(body: Any = None, data: Any = None, sender: str = "22890000000", *, expired: bool = False,
                   attempt: int = 1, name: str = "Test", state: Optional[Mapping[str, Any]] = None,
                   channel: str = "whatsapp", key: Optional[str] = None) -> Dict[str, Any]:
    """A ``task.callback`` event to give to ``invoke``: a return address asked with ``ctx.callback(…, data=data)``
    was called with ``body`` (``@bot.on_callback``), or ``expired=True``: nobody called it in time.

    ``body``: what the server sent, plain JSON, 16 KB at most. ``data``: what ``ctx.callback`` gave, 4,096 bytes at
    most. ``key``: what ``ctx.callback(key=…)`` gave (``result.key``). Technas plays it as a try (``task: "essai"``):
    nothing is sent and a return address it asks again is not kept.
    """
    if not isinstance(expired, bool):
        raise FunctionsError("invalid_request", f"expired is true or false (got {expired!r})")
    if expired and body is not None:
        raise FunctionsError("invalid_request", "an expired return address has no body: give body=None")
    for value, what, most in ((data, "data", 4096), (body, "body", 16 * 1024)):
        try:
            size = len(json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
        except (TypeError, ValueError):
            raise FunctionsError("invalid_request", f"{what} is plain JSON: an object, a list, a text, a number, true, "
                                                    "false or null") from None
        if size > most:
            raise FunctionsError("invalid_request", f"{what} weighs {size:,} bytes as JSON, {most:,} at most")
    _attempt_and_key(attempt, key)
    return _with_state({"type": CALLBACK_EVENT, "data": data, "body": body, "expired": expired, "attempt": attempt,
                        "from": sender, "name": name, **({"key": key} if key is not None else {}),
                        **_on_channel(channel)}, state)


def call_end_event(sender: str = "22890000000", *, reason: str = "hangup", duration: int = 0, turns: int = 0,
                   transcript: Sequence[Mapping[str, str]] = (), state: Optional[Mapping[str, Any]] = None,
                   channel: Any = "whatsapp") -> Dict[str, Any]:
    """A ``call.end`` event to give to ``invoke``: the call is over (``@bot.on_call_end``).

    ``reason``: ``hangup``, ``silence``, ``bot``, ``handoff``, ``limit`` or ``error``.
    ``transcript``: ``[{"who": "caller", "text": "…"}, {"who": "bot", "text": "…"}]``.
    """
    return _with_state({"type": "call.end", "from": sender, "reason": reason, "duration": duration, "turns": turns,
                        "transcript": [dict(line) for line in transcript], "channel": _call_channel(channel)}, state)


def before_reply_event(text: str, sender: str = "22890000000", name: str = "Test", *,
                       state: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """An ``ai.before_reply`` event to give to ``invoke``: a message is about to reach the Technas AI (``@bot.before_reply``)."""
    return _with_state({"type": "ai.before_reply", "text": text, "from": sender, "name": name}, state)


def tool_call_event(tool: str, arguments: Optional[Mapping[str, Any]] = None, sender: str = "22890000000", *,
                    text: str = "", state: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """An ``ai.tool_call`` event to give to ``invoke``: the Technas AI is about to call ``tool`` (``@bot.on_tool_call``).

    ``text``: what the person asked. The tool itself is not run.
    """
    return _with_state({"type": "ai.tool_call", "tool": tool, "arguments": dict(arguments or {}), "text": text,
                        "from": sender}, state)


def after_reply_event(reply: str, sender: str = "22890000000", *, text: str = "", tools: Sequence[str] = (),
                      state: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """An ``ai.after_reply`` event to give to ``invoke``: the Technas AI wrote ``reply`` (``@bot.after_reply``).

    ``text``: what the person asked. ``tools``: the tools the AI called to answer.
    """
    return _with_state({"type": "ai.after_reply", "text": text, "reply": reply, "tools": [str(tool) for tool in tools],
                        "from": sender}, state)


def unknown_event(text: str, sender: str = "22890000000", name: str = "Test", *, reason: str = "unknown",
                  state: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """An ``ai.unknown`` event to give to ``invoke``: the Technas AI does not answer ``text`` (``@bot.on_unknown``).

    ``reason``: ``unknown``, ``unavailable``, ``no_credits`` or ``off``.
    """
    return _with_state({"type": "ai.unknown", "text": text, "reason": reason, "from": sender, "name": name}, state)


def web_event(method: str, path: str, *, query: Optional[Mapping[str, str]] = None, body: Any = None,
              headers: Optional[Mapping[str, str]] = None, origin: Optional[str] = None,
              visitor: Optional[str] = None) -> Dict[str, Any]:
    """A ``web.request`` event to give to ``invoke`` or ``run_local``: a visitor asks this path of a web app.

        web_event(Method.GET, "/api/tarifs/vidange", query={"jour": "2026-12-20"})       # from technas.web import Method
        web_event(Method.POST, "/api/rendez-vous", body={"service": "vidange", "day": "2026-12-20"})

    The query may follow the path (``"/api/tarifs?jour=2026-12-20"``) or be given as ``query``.
    ``body``: what the request carries as JSON, a dict or a list (POST, PUT and PATCH only).
    ``origin``: the address of a site, as a browser sends it when a page of that site calls the app.
    """
    method = str(getattr(method, "value", method)).upper() if isinstance(getattr(method, "value", method), str) else ""
    if method not in WEB_METHODS:
        raise FunctionsError("invalid_request", f"the method of a request is one of {', '.join(WEB_METHODS)}")
    if not isinstance(path, str) or not path.startswith("/") or re.search(r"[\s#]", path) or len(path) > 2000:
        raise FunctionsError("invalid_request", "the path of a request starts with \"/\", e.g. /api/tarifs "
                                                "(a query may follow: \"/api/tarifs?jour=2026-12-20\")")
    from urllib.parse import parse_qsl

    path, _, written = path.partition("?")
    # One value per key: the last one, as Technas reads it.
    asked = {key: value for key, value in parse_qsl(written, keep_blank_values=True)}
    if query is not None and (not isinstance(query, Mapping) or any(not isinstance(value, str) for value in query.values())):
        raise FunctionsError("invalid_request", "query is a dict of texts, e.g. {\"jour\": \"2026-12-20\"}")
    asked.update({str(key): value for key, value in (query or {}).items()})
    with_body = ("POST", "PUT", "PATCH")
    if body is not None and method not in with_body:
        raise FunctionsError("invalid_request", f"a {method} request carries no body: only {', '.join(with_body)} do")
    if body is not None and not isinstance(body, (dict, list)):
        raise FunctionsError("invalid_request", "body is what the request carries as JSON: an object or a list")
    if body is not None:
        try:
            weight = len(json.dumps(body, ensure_ascii=False).encode("utf-8"))
        except (TypeError, ValueError):
            raise FunctionsError("invalid_request", "body is what the request carries as JSON: an object or a list") from None
        if weight > MAX_WEB_BODY_BYTES:
            raise FunctionsError("invalid_request", f"the body weighs more than {MAX_WEB_BODY_BYTES // 1024} KB: Technas "
                                                    "refuses it (413) before the code")
    if origin is not None and (not isinstance(origin, str) or not _WEB_ORIGIN_RE.fullmatch(origin)):
        raise FunctionsError("invalid_request", "origin is the address of a site, e.g. https://example.com: what a browser "
                                                "sends when a page of that site calls the app")
    event: Dict[str, Any] = {"type": WEB_EVENT, "method": method, "path": path, "query": asked,
                             "headers": dict(headers or {}), "body": body}
    if origin is not None:
        event["origin"] = origin
    if visitor is not None:
        event["visitor"] = visitor
    return event


#: What to add to the bot so that it receives an event.
_DECORATORS = {"whatsapp.message": "@bot.on_message",
               "instagram.message": "Channel.INSTAGRAM to Bot(…, channels=[…]) and @bot.on_message",
               "messenger.message": "Channel.MESSENGER to Bot(…, channels=[…]) and @bot.on_message",
               "telegram.message": "Channel.TELEGRAM to Bot(…, channels=[…]) and @bot.on_message",
               "technas_chat.message": "Channel.TECHNAS_CHAT to Bot(…, channels=[…]) and @bot.on_message", "connector.tool": "@bot.tool", "call.start": "@bot.on_call_start",
               "call.speech": "@bot.on_call_speech", "call.keys": "@bot.on_call_keys", "call.video": "@bot.on_call_video", "call.camera": "@bot.on_call_camera", "call.microphone": "@bot.on_call_microphone", "call.interrupted": "@bot.on_call_interrupted", "call.stream_state": "@bot.on_call_stream and bot.call_stream(…)", "call.end": "@bot.on_call_end", "ai.before_reply": "@bot.before_reply",
               "ai.tool_call": "@bot.on_tool_call", "ai.after_reply": "@bot.after_reply", "ai.unknown": "@bot.on_unknown",
               DUE_EVENT: "@bot.on_due", CALLBACK_EVENT: "@bot.on_callback", STATUS_EVENT: "@bot.on_status", CHANNEL_CONNECTED_EVENT: "@bot.on_channel_connected", ACCOUNT_CHANGED_EVENT: "@bot.on_account_change", LIMIT_EVENT: "@bot.on_limit", LIMIT_NEAR_EVENT: "@bot.on_limit_near", ENVELOPE_EVENT: "@bot.on_envelope(Threshold.percent(20))", SCHEDULE_EVENT: "@bot.on_schedule(…)", SALE_PAID_EVENT: "bot.sell(…) and @bot.on_paid", SALE_REFUNDED_EVENT: "bot.sell(…) and @bot.on_refunded", WEB_EVENT: "@app.get(\"/api/…\"), with an App of technas.web,"}
#: What the server fills in when an event given to ``invoke`` leaves it out. ``run_local`` does the same.
_EVENT_DEFAULTS: Dict[str, Tuple[Tuple[str, Any], ...]] = {
    **{event: (("id", "local"), ("choice", None), ("channel", event.split(".")[0]), ("media", None), ("reply_to", None),
               ("location", None)) for event in MESSAGE_EVENTS},
    "call.start": (("call", "essai"),),
    "call.speech": (("call", "essai"), ("text", ""), ("turn", 1), ("elapsed", 0)),
    "call.keys": (("call", "essai"), ("keys", ""), ("end", "terminator"), ("turn", 1), ("elapsed", 0)),
    "call.video": (("call", "essai"), ("image", None), ("at", 0), ("turn", 1), ("elapsed", 0)),
    "call.camera": (("call", "essai"), ("camera", {"on": False}), ("at", 0), ("turn", 1), ("elapsed", 0)),
    "call.microphone": (("call", "essai"), ("microphone", {"on": False}), ("at", 0), ("turn", 1), ("elapsed", 0)),
    "call.interrupted": (("call", "essai"), ("at", 0), ("turn", 1), ("elapsed", 0)),
    "call.stream_state": (("call", "essai"), ("stream", {"state": "connected", "resumed": False}), ("turn", 1),
                          ("elapsed", 0)),
    "call.end": (("call", "essai"), ("reason", "hangup"), ("duration", 0), ("turns", 0), ("transcript", [])),
    "ai.before_reply": (("text", ""),),
    LIMIT_EVENT: (("choice", None), ("limit", {"messages": 3, "period": "day"}), ("count", 3), ("resets_at", 0),
                  ("first", True)),
    LIMIT_NEAR_EVENT: (("call", "essai"), ("limit", {"calls": 3, "period": "day", "scope": "user"}), ("percent", 80),
                       ("used", 3), ("remaining", 0), ("resets_at", 0), ("channel", "call")),
    "ai.tool_call": (("arguments", {}), ("text", "")),
    "ai.after_reply": (("text", ""), ("reply", ""), ("tools", [])),
    "ai.unknown": (("text", ""), ("reason", "unknown")),
    # As Technas plays a try: a reminder that can reply, 24 hours less 15 minutes of window, never late.
    DUE_EVENT: (("task", "essai"), ("channel", "whatsapp"), ("data", None), ("attempt", 1), ("scheduled", 0), ("due", 0),
                ("late", 0), ("can_reply", True), ("reply_window_s", 85500), ("blocked", None), ("origin_id", None),
                ("key", None), ("retry", 0), ("name", "Test")),
    # The same, for a return address: called now, or expired now.
    CALLBACK_EVENT: (("task", "essai"), ("channel", "whatsapp"), ("data", None), ("body", None), ("expired", False),
                     ("attempt", 1), ("scheduled", 0), ("expires", 0), ("received", None), ("can_reply", True),
                     ("reply_window_s", 85500), ("blocked", None), ("origin_id", None), ("key", None), ("retry", 0), ("name", "Test")),
    # As Technas plays a try: the last message of a tracked reply, a moment ago, the window open.
    STATUS_EVENT: (("channel", "whatsapp"), ("id", "wamid.essai"), ("key", None), ("status", "read"), ("at", 0),
                   ("sent_at", 0), ("error", None), ("name", "Test")),
    **{event: (("channel", "telegram"), ("payment", {})) for event in (SALE_PAID_EVENT, SALE_REFUNDED_EVENT)},
    ACCOUNT_CHANGED_EVENT: (("change", "linked"), ("channel", "whatsapp"), ("account_id", "acc_" + "0" * 24)),
    # As Technas tells it: which account was just connected, and on which channel. Nobody wrote.
    CHANNEL_CONNECTED_EVENT: (("channel", "instagram"), ("account", {"id": "17841400000000001", "name": "salon.awa"})),
    # As Technas plays a task on time: the first try, not late (the time and the run id follow `now` below).
    SCHEDULE_EVENT: (("schedule", None), ("run", None), ("scheduled", 0), ("cron", ""), ("late", 0), ("retry", 0)),
    WEB_EVENT: (("id", "local"), ("query", {}), ("headers", {}), ("body", None), ("visitor", "v_local"), ("origin", None)),
}
#: What every event of a conversation also carries. A web request has no conversation: the language and the clock only.
_CONVERSATION_DEFAULTS = ("country", "state")


def _led(manifest: Mapping[str, Any], run: "Invocation") -> "Invocation":
    """The run of this machine, which also says, to the command only, whether our AI leads the calls of the bot."""
    calls = manifest.get("appels")
    if isinstance(calls, Mapping) and calls.get("mode") == "ia":
        object.__setattr__(run, "calls", "ia")
    return run


#: The type of a setting as the manifest says it, and the Python types that fit it.
_SETTING_TYPES = {"texte": (str,), "nombre": (int, float), "booleen": (bool,)}


def _fits(declared: Mapping[str, Any], value: Any) -> bool:
    kind = declared.get("type")
    if kind != "booleen" and isinstance(value, bool):
        return False
    if not isinstance(value, _SETTING_TYPES.get(kind, ())):
        return False
    return declared.get("choix") is None or value in declared["choix"]


def local_settings(manifest: Mapping[str, Any], given: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """What ``ctx.settings`` holds in a run on this machine: the default of each setting of the manifest, replaced by
    ``given``. A setting the bot does not declare, or a value it does not allow, raises ``FunctionsError`` (as
    Technas refuses it)."""
    declared = {str(x.get("nom")): x for x in manifest.get("reglages") or [] if isinstance(x, Mapping)}
    values = {name: x.get("defaut") for name, x in declared.items()}
    for name, value in (given or {}).items():
        if name not in declared:
            raise FunctionsError("invalid_request", f"this bot declares no setting {name!r} (declared: "
                                                    f"{', '.join(declared) or 'none'})")
        if not _fits(declared[name], value):
            allowed = declared[name].get("choix")
            raise FunctionsError("invalid_request", f"the setting {name!r} does not allow {value!r}: "
                                 + (f"one of {', '.join(map(repr, allowed))}" if allowed else
                                    f"a {({'texte': 'string', 'nombre': 'number', 'booleen': 'boolean'}).get(declared[name].get('type'))}"))
        values[name] = value
    return values


def run_local(directory: Union[str, "os.PathLike[str]"], event: Mapping[str, Any], *,
              secrets: Optional[Mapping[str, str]] = None, settings: Optional[Mapping[str, Any]] = None,
              profile: Optional[Mapping[str, Any]] = None) -> Invocation:
    """Play one event on THIS machine, in a process of the bot's runtime: no key, no deploy, no network of ours.

    The event is completed as the server does (language and time zone of the bot, the time it is, an
    empty memory unless ``state`` is given, an empty profile unless ``profile`` is given). The code runs with the packages of your own
    environment. A code that crashes does not raise: read ``ok``, ``outcome`` and ``logs``.
    No call is placed and no model is called: a call or AI event only runs YOUR handler.
    """
    root = Path(directory)
    folder = _inspect(root)
    manifest = folder.manifest
    if not isinstance(event, Mapping) or event.get("type") not in EVENTS + (WEB_EVENT,):
        raise FunctionsError("invalid_request", "event is a JSON object with a `type` among " + ", ".join(EVENTS + (WEB_EVENT,))
                             + ": build it with message_event(…), tool_event(…), call_speech_event(…), "
                               "before_reply_event(…), web_event(…) and the like")
    if (event["type"] == WEB_EVENT) != ("web" in manifest):
        raise FunctionsError("invalid_request",
                             "this folder holds a web app, not a bot: play a request, e.g. web_event(\"GET\", "
                             "\"/api/tarifs\") (technas run . --get /api/tarifs, or technas run . --web)"
                             if "web" in manifest else
                             "this folder holds a bot, not a web app: play it with a message, e.g. message_event(\"42\") "
                             "(technas run . --message \"42\")")
    if event["type"] == "call.speech" and (manifest.get("appels") or {}).get("mode") == "ia":
        raise FunctionsError("invalid_request", "this bot has calls=Calls.AI: our AI answers the caller, so there is no "
                                                "turn of a call to play in this code. Play a tool instead: technas run . "
                                                "--tool NAME --arg key=value (the voice itself is not simulated)")
    if event["type"] not in manifest.get("evenements", ["whatsapp.message"]):
        raise FunctionsError("invalid_request", f"this bot does not receive {event['type']}: "
                                                f"add {_DECORATORS[event['type']]} above a function")
    if event.get("media") is not None and not manifest.get("medias"):
        # As on the platform: a bot that does not ask for files never receives one.
        raise FunctionsError("invalid_request", "this bot does not receive files: add @bot.on_media above a function, "
                                                "or create it with Bot(…, media=True) to read message.media in "
                                                "@bot.on_message")
    played = dict(event)
    # As Technas sends them with EVERY event: each setting the bot declares, its default unless `settings` says otherwise.
    played["settings"] = local_settings(manifest, settings)
    if played["type"] not in (WEB_EVENT, SCHEDULE_EVENT, CHANNEL_CONNECTED_EVENT):
        # As Technas sends it with every event that has a person: what the bot keeps of them (``ctx.profile``).
        if profile is not None and not isinstance(profile, Mapping):
            raise FunctionsError("invalid_request", "profile is an object, e.g. {\"level\": \"B1\"}")
        played["profile"] = json.loads(json.dumps(dict(profile or {})))
    if played["type"] != "connector.tool":
        for key, value in _EVENT_DEFAULTS[played["type"]] + (
                ("country", None), ("language", manifest.get("langue")), ("timezone", manifest.get("fuseau") or "UTC"),
                ("now", int(time.time())), ("state", {})):
            if played["type"] not in (WEB_EVENT, SCHEDULE_EVENT) or key not in _CONVERSATION_DEFAULTS:
                played.setdefault(key, value)
    if played["type"] == SCHEDULE_EVENT:
        # A run has nobody behind it: no conversation, no person. Its time is now unless the event says otherwise.
        task = next((t for t in manifest.get("planifiees") or [] if t.get("nom") == played["schedule"]), None)
        if task is None:
            raise FunctionsError("invalid_request", "this bot has no scheduled task "
                                 f"{played['schedule']!r}: its tasks are "
                                 f"{[t.get('nom') for t in manifest.get('planifiees') or []] or 'none'}")
        played["scheduled"] = played["scheduled"] or played["now"]
        played["cron"] = played["cron"] or task.get("cron", "")
        played["timezone"] = task.get("fuseau") or played["timezone"]
        played["run"] = played["run"] or f"{played['schedule']}-{played['scheduled']}"
    if played["type"] == STATUS_EVENT:
        played["at"] = played["at"] or played["now"]
        played["sent_at"] = played["sent_at"] or played["at"]
        if played["status"] == "failed" and played["error"] is None:
            played["error"] = {"code": 131047, "title": "Re-engagement message"}
    if played["type"] in MESSAGE_EVENTS + (DUE_EVENT, CALLBACK_EVENT, STATUS_EVENT) and "reply_window_until" not in played:
        # As Technas tells it: until when a free reply can still go (24 hours less 15 minutes), None once closed.
        remains = played.get("reply_window_s", 85500) if played["type"] in (DUE_EVENT, CALLBACK_EVENT) else 85500
        remains = remains if isinstance(remains, int) and not isinstance(remains, bool) else 0
        played["reply_window_until"] = played["now"] + remains if remains > 0 else None
    if played["type"] == CALLBACK_EVENT:
        played["expires"] = played["expires"] or played["now"]
        if not played["expired"] and played["received"] is None:
            played["received"] = played["now"]
    if (CALLBACK_EVENT in manifest.get("evenements", [])
            and played["type"] in MESSAGE_EVENTS + ("call.start", "call.speech", "call.keys", DUE_EVENT, CALLBACK_EVENT)
            and "callbacks" not in played):
        # As Technas prepares them for a bot with @bot.on_callback: two return addresses, here on example.com.
        from .bot import _local_callbacks

        played["callbacks"] = _local_callbacks()
    if played["type"] == "call.start":
        declared = manifest.get("flux") if STREAM_EVENT in manifest.get("evenements", []) else None
        if "stream" in played and not isinstance(declared, Mapping):
            raise FunctionsError("invalid_request", "this bot declares no stream: Technas would offer none. Add "
                                                    "bot.call_stream(audio=True)")
        if isinstance(declared, Mapping) and "stream" not in played:
            # As Technas offers it to a bot with bot.call_stream(…): here on example.com, served by nobody.
            from .bot import _local_stream

            played["stream"] = _local_stream(declared)
    if played["type"] == WEB_EVENT:
        # As Technas hands it over: three headers and no more, every value of the query a text.
        given_headers = played.get("headers") if isinstance(played.get("headers"), Mapping) else {}
        lowered = {str(name).lower(): value for name, value in given_headers.items()}
        played["headers"] = {name: lowered[name] for name in ("accept-language", "content-type", "user-agent")
                             if isinstance(lowered.get(name), str)}
        played["method"] = str(played.get("method") or "GET").upper()
        played["query"] = {str(k): str(v) for k, v in (played.get("query") or {}).items()} if isinstance(played.get("query"), Mapping) else {}
    if isinstance(manifest.get("ventes"), Mapping) and played["type"] in MESSAGE_EVENTS:
        played.setdefault("sales", {"stars": "open"})     # a local trial moves no money: the Stars are open here
    timeout = float(manifest.get("delai_s", 3))
    given = dict(secrets or {})
    if folder.sdk and not given.get(KEY_SECRET):
        # ctx.technas connects with the key of this environment (a tps_test_… key is the safe one here).
        key = _resolve_secret()
        if key:
            given[KEY_SECRET] = key
    from . import _local

    try:
        answer = _local.spawn(root, manifest["runtime"], manifest["entree"],
                              {"mode": "run", "event": played, "secrets": given, "timeout": timeout,
                               "function": manifest["nom"], "db": str(root.resolve() / CACHE_DIR / DB_FILE)},
                              timeout + _local.LOAD_TIMEOUT)
    except _local.LocalError as error:
        if error.code != "timeout":
            raise FunctionsError(error.code, error.message) from None
        return _led(manifest, Invocation(False, "timeout", None, None, None, error.message))
    logs = str(answer.get("logs") or "")
    if not answer.get("ok"):
        error = answer.get("error") or {}
        trace = str(error.get("trace") or "").strip() or f"{error.get('type')}: {error.get('message')}"
        return _led(manifest, Invocation(False, "crash", None, None, None, (logs + "\n" if logs and not logs.endswith("\n") else logs) + trace))
    ms = answer.get("ms")
    if isinstance(ms, int) and ms > timeout * 1000:
        return _led(manifest, Invocation(False, "timeout", None, ms, None,
                          logs + f"[technas] the run took {ms} ms, more than the {timeout:g} s of the bot: once deployed "
                                 "it is cut and the fallback is sent"))
    return _led(manifest, Invocation(True, "ok", None, ms, answer.get("response"), logs))


@dataclass(frozen=True)
class _Call(Generic[T]):
    method: str
    path: str
    parse: Callable[[Any], T]
    body: Optional[Dict[str, Any]] = None
    timeout: Optional[float] = None


# ── The resources ────────────────────────────────────────────────────────────────────────────

class _Secrets:
    """What your code reads in ``ctx.secrets``. Values go in, never out: only the names are listed."""

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def put(self, name: str, values: Mapping[str, Optional[str]]) -> List[str]:
        """Set secrets (``{"CLE_API": "…"}``) or remove them (``{"ANCIENNE": None}``). Returns the names now set.

        20 secrets of 4 KB at most. Read the values from your environment: never write them in code.
        """
        path = _path(name, "/secrets")
        if not isinstance(values, Mapping) or not values:
            raise FunctionsError("invalid_request", "values is an object, e.g. {\"CLE_API\": \"…\"} (None removes one)")
        for key, value in values.items():
            # Never quote a value: it would end up in logs.
            if not isinstance(key, str) or not key.strip():
                raise FunctionsError("invalid_request", "a secret name is a string, e.g. CLE_API")
            if value is not None and not isinstance(value, str):
                raise FunctionsError("invalid_request", f"the value of {key} is a string, or None to remove it")
        return self._send(_Call("PUT", path, lambda raw: [str(x) for x in raw.get("secrets") or []],
                                {"values": dict(values)}))


class _Settings:
    """What your code reads in ``ctx.settings``: values changed WITHOUT deploying again. The next event carries them."""

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    @staticmethod
    def _parse(raw: Any) -> List[FunctionSetting]:
        return [FunctionSetting.parse(x) for x in raw.get("settings") or [] if isinstance(x, Mapping)]

    def list(self, name: str) -> List[FunctionSetting]:
        """Each setting the bot declares: its type, its choices, its default, and the value in force now."""
        return self._send(_Call("GET", _path(name, "/settings"), self._parse))

    def put(self, name: str, values: Mapping[str, Any]) -> List[FunctionSetting]:
        """Set several at once (``{"images": "couleur"}``); ``None`` gives a setting back its default. Technas checks
        each value against what the bot in service declares: an unknown setting or a value not allowed is refused
        (``FunctionsError`` ``invalid_function``, and nothing changes)."""
        if not isinstance(values, Mapping) or not values:
            raise FunctionsError("invalid_request", "values is an object, e.g. {\"images\": \"couleur\"} "
                                                    "(None gives the default back)")
        for key, value in values.items():
            if not isinstance(key, str) or not key.strip():
                raise FunctionsError("invalid_request", "a setting name is a string, e.g. images")
            if value is not None and not isinstance(value, (str, int, float, bool)):
                raise FunctionsError("invalid_request", f"the value of {key} is a text, a number, True or False "
                                                        "(None gives the default back)")
        return self._send(_Call("PUT", _path(name, "/settings"), self._parse, {"values": dict(values)}))

    def set(self, name: str, setting: str, value: Any) -> List[FunctionSetting]:
        """``t.functions.settings.set("anglais", "images", "couleur")``: the next event of the bot carries it."""
        if value is None:
            raise FunctionsError("invalid_request", "a value to set: use settings.unset(…) to go back to the default")
        return self.put(name, {setting: value})

    def unset(self, name: str, setting: str) -> List[FunctionSetting]:
        """Go back to the default the bot declares."""
        return self.put(name, {setting: None})


#: What Technas refuses about a link, said so that the next step is clear.
_LINK_ERRORS = {
    "return_url_not_allowed": "this return URL is not on the list of your app: add this return URL in the Technas "
                              "Console: app › API access › return URLs",
    "channel_link_unavailable": "connecting an account with a link is not open yet for this channel: Technas opens it "
                                "account by account",
}


def _reference(value: Any) -> str:
    """The ``reference`` of a connected account, or a sentence that says what it is."""
    from . import bot as _bot
    if not _bot._is_reference(value):
        raise FunctionsError("invalid_request", f"reference is {_bot.REFERENCE_RULE} (got {value!r})")
    return str(value)


def _account_id(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{5,25}", value):
        raise FunctionsError("invalid_request", "account is the id Meta gives the account, digits only, as "
                                                f"channels.list(name) gives it (got {value!r})")
    return value


def _quiet_minutes(value: Any, channel: Any) -> int:
    """The minutes of ``quiet_after_team_reply``, or a sentence that says what it is."""
    from . import bot as _bot
    if not isinstance(value, timedelta) or not timedelta(0) <= value <= _bot.MAX_SILENCE or value % timedelta(minutes=1):
        raise FunctionsError("invalid_request", "quiet_after_team_reply is a datetime.timedelta from 0 to 24 hours, counted "
                                                f"to the minute: timedelta(minutes=60) (got {value!r})")
    if _link_channel(channel).value == "whatsapp":
        raise FunctionsError("invalid_request", "quiet_after_team_reply is for Instagram and Messenger")
    return value // timedelta(minutes=1)


class _Channels:
    """Connect an Instagram account or a Facebook page to a bot with a link, and list the accounts connected.

    Technas opens this account by account. Until Meta has approved it, only the accounts that have a role on the
    app can accept the link.
    """

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def _ask(self, call: _Call[Any]) -> Any:
        try:
            return self._send(call)
        except FunctionsError as error:
            said = _LINK_ERRORS.get(error.code)
            if said is None:
                raise
            raise FunctionsError(error.code, said, error.status, error.errors, error.defects) from None

    def link(self, name: str, channel: Any, *, return_url: str, expires_in: Optional[int] = None,
             reference: Optional[str] = None, quiet_after_team_reply: Optional[timedelta] = None) -> ChannelLink:
        """A link the owner of a WhatsApp number, of an Instagram account or of a Facebook page opens to connect it to
        the bot ``name``.

            link = t.functions.channels.link("accueil", Channel.INSTAGRAM, return_url="https://example.com/connected")
            link.url                                         # send it to the owner of the account: they open it

        ``channel``: ``Channel.WHATSAPP`` (a number of theirs, which they pay to Meta themselves: one number per app),
        ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``. ``return_url``: the page of yours the person lands on afterwards, in ``https://`` (``http://`` for
        localhost only), with no query and no fragment; Technas adds ``?channel=…&result=…`` to it
        (``parse_channel_return`` reads them). It must be on the list of your app in the Technas Console
        (``return_url_not_allowed`` otherwise). ``expires_in``: seconds the link stays valid, 300 to 86,400.
        ``channel_link_unavailable``: connecting with a link is not open yet for this channel.

        ``reference`` (Instagram and Messenger): whose account it is on your side, when one bot answers for many
        customers of yours: ``reference="pro-42"``, 1 to 64 characters among A-Z a-z 0-9 _ -. It comes back in
        ``message.receiver.reference``, in ``@bot.on_channel_connected`` and in ``list(name)``, never in an address.
        An account already connected with another reference is refused (``ChannelLinkResult.TAKEN``) and nothing
        changes: ``disconnect`` it first. Give an id of yours, never a name or a phone number.

        ``quiet_after_team_reply`` (Instagram and Messenger): when the owner answers a person themselves, in the inbox of
        Instagram or Facebook, the bot stays silent for THIS person that long: ``timedelta(minutes=60)``, 0 to 24 hours.
        Left out: a new account has 0 (the bot is never silent), an account connected again keeps its own.
        """
        path = _path(name, f"/channels/{_link_channel(channel).value}/link")
        body: Dict[str, Any] = {"return_url": _return_url(return_url)}
        if expires_in is not None:
            if isinstance(expires_in, bool) or not isinstance(expires_in, int) \
                    or not MIN_LINK_SECONDS <= expires_in <= MAX_LINK_SECONDS:
                raise FunctionsError("invalid_request", f"expires_in is a whole number of seconds from {MIN_LINK_SECONDS} "
                                                        f"to {MAX_LINK_SECONDS:,} (got {expires_in!r})")
            body["expires_in"] = expires_in
        if reference is not None:
            body["reference"] = _reference(reference)
            if _link_channel(channel).value == "whatsapp":
                raise FunctionsError("invalid_request", "reference is for Instagram and Messenger: an app has one WhatsApp "
                                                        "number, it needs none")
        if quiet_after_team_reply is not None:
            body["quiet_after_team_reply_min"] = _quiet_minutes(quiet_after_team_reply, channel)
        return self._ask(_Call("POST", path, ChannelLink.parse, body))

    def set_quiet_after_team_reply(self, name: str, channel: Any, account: str, quiet: timedelta) -> ConnectedAccount:
        """How long the bot ``name`` stays silent for a person after the owner of this connected account answered them:
        ``timedelta(0)`` to 24 hours. Instagram and Messenger.

            t.functions.channels.set_quiet_after_team_reply("accueil", Channel.INSTAGRAM, "17841400000000001",
                                                            timedelta(minutes=60))

        Returns the account as it is now. ``FunctionsError`` ``not_found``: it is not connected to this bot.
        """
        path = _path(name, f"/channels/{_link_channel(channel).value}/{_account_id(account)}")
        return self._ask(_Call("PUT", path, ConnectedAccount.parse,
                               {"quiet_after_team_reply_min": _quiet_minutes(quiet, channel)}))

    def list(self, name: str) -> List[ConnectedAccount]:
        """The WhatsApp numbers, Instagram accounts and Facebook pages connected to the bot ``name`` with a link."""
        return self._ask(_Call("GET", _path(name, "/channels"),
                               lambda raw: [ConnectedAccount.parse(x) for x in raw.get("accounts") or []
                                            if isinstance(x, Mapping)]))

    def disconnect(self, name: str, channel: Any, account: str) -> bool:
        """Disconnect one account from the bot ``name``: it answers nothing there any more, and Technas forgets the
        access its owner gave. ``account``: the ``account`` of ``list(name)``, or ``message.receiver.id``.

            t.functions.channels.disconnect("accueil", Channel.INSTAGRAM, "17841400000000001")

        True when it was connected to THIS bot, False otherwise (nothing changes). The owner connects it again with a
        new link; with another ``reference``, nothing the bot kept of its conversations follows.
        """
        where = _link_channel(channel).value
        account = _account_id(account)
        try:
            return self._ask(_Call("DELETE", _path(name, f"/channels/{where}/{account}"),
                                   lambda raw: raw.get("disconnected") is True))
        except FunctionsError as error:
            if error.status == 404:
                return False
            raise


class _Listings:
    """The listing of a bot (``technas.listing``): what a store shows of it. Written here without deploying."""

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def get(self, name: str) -> ListingState:
        """The listing Technas keeps for the bot ``name`` (``.listing`` is ``None`` when it has none), its status, its
        wa.me link, the QR code of the link, and its page when Technas shows it."""
        return self._send(_Call("GET", _path(name, "/listing"), ListingState.parse))

    def put(self, name: str, listing: Any) -> ListingState:
        """Write the listing of the bot ``name``: ``t.functions.listing.put("anglais", Listing(…))``. It replaces the
        one kept; its status does not change (a new listing is a draft). A slug another bot holds is refused
        (``FunctionsError`` ``invalid_function``, and nothing changes)."""
        from .listing import Listing
        if not isinstance(listing, Listing):
            raise FunctionsError("invalid_request", "listing is a Listing: from technas.listing import Listing, then "
                                                    "t.functions.listing.put(name, Listing(slug=…, name=…, …))")
        return self._send(_Call("PUT", _path(name, "/listing"), ListingState.parse, {"listing": listing.to_wire()}))

    def remove(self, name: str) -> bool:
        """Remove the listing of the bot ``name``: its slug is free again. True when there was one."""
        return self._send(_Call("DELETE", _path(name, "/listing"), lambda raw: bool(raw.get("removed"))))


@dataclass(frozen=True)
class BotSales:
    """What a hosted bot sells, and whether selling in Telegram Stars is on for it."""

    #: The switch of this bot. Off until you call ``t.functions.sales.open(name)``.
    stars: bool
    #: False: Technas has not opened Telegram Stars yet, ``open`` is refused.
    can_enable: bool
    #: ``{"id", "name", "description", "kind", "stars", "photo"}``, as the version in service declares them.
    products: List[Dict[str, Any]]
    support: Optional[str] = None
    terms: Optional[str] = None

    @staticmethod
    def parse(raw: Any) -> "BotSales":
        return BotSales(raw.get("stars") is True, raw.get("can_enable") is True,
                        [dict(p) for p in raw.get("products") or [] if isinstance(p, Mapping)],
                        raw.get("support"), raw.get("terms"))


@dataclass(frozen=True)
class StarSale:
    """A payment in Telegram Stars. ``amount`` is a number of Stars, never euros: they are on the balance of the
    Telegram bot (``held_by``: ``"client"``, yours; ``"technas"``, the shared bot)."""

    id: str
    product: str
    title: str
    amount: int
    status: str
    currency: str = "XTR"
    bot: Optional[str] = None
    #: The id ``@bot.on_paid`` received (``sale.id``): what ``refund`` takes.
    reference: Optional[str] = None
    charge_id: Optional[str] = None
    held_by: Optional[str] = None
    test: bool = False
    paid_at: Any = None
    refunded_at: Any = None

    @staticmethod
    def parse(raw: Any) -> "StarSale":
        return StarSale(**{name: raw.get(name) for name in StarSale.__dataclass_fields__ if name in raw})


@dataclass(frozen=True)
class StarSales:
    """One page of the history. ``next_cursor``: give it to ``history(cursor=…)``; ``None`` on the last page."""

    items: List[StarSale]
    next_cursor: Optional[str] = None


class _Sales:
    """Payments taken in your bots (``technas.sales``): the switch of the Stars, the history, the receipts, refunds."""

    def __init__(self, send: Callable[[_Call[Any]], Any], file: Callable[[str], bytes]) -> None:
        self._send, self._file = send, file

    def _switch(self, name: str, on: bool) -> BotSales:
        return self._send(_Call("PUT", _path(name, "/sales"), BotSales.parse, {"stars": on}))

    def get(self, name: str) -> BotSales:
        """What the bot ``name`` sells, and whether its Stars are on."""
        return self._send(_Call("GET", _path(name, "/sales"), BotSales.parse))

    def open(self, name: str) -> BotSales:
        """Start selling in Telegram Stars in the bot ``name``. ``stars_not_available``: Technas has not opened it yet."""
        return self._switch(name, True)

    def close(self, name: str) -> BotSales:
        """Stop: no new invoice, open ones are refused. What is already paid is still delivered."""
        return self._switch(name, False)

    def refund(self, name: str, sale: str) -> StarSale:
        """Give the Stars of one sale back to the person: ``sale.id`` in ``@bot.on_paid``, ``reference`` in the history.
        Asked twice, the person is refunded once. The bot receives ``@bot.on_refunded``."""
        if not isinstance(sale, str) or not re.fullmatch(r"[0-9a-f]{32}", sale):
            raise FunctionsError("sale_not_found", "a sale is named by the 32 characters of sale.id")
        return self._send(_Call("POST", _path(name, f"/sales/{sale}/refund"), StarSale.parse, {}, 30.0))

    def history(self, *, bot: Optional[str] = None, status: Optional[str] = None, limit: int = 50,
                cursor: Optional[str] = None) -> StarSales:
        """The sales in Stars of this account, the latest first. ``status``: ``"completed"`` or ``"refunded"``."""
        given = {"bot": bot, "status": status, "limit": limit, "cursor": cursor}
        query = urllib.parse.urlencode({key: value for key, value in given.items() if value is not None})
        return self._send(_Call("GET", f"/v1/star-sales?{query}", lambda raw: StarSales(
            [StarSale.parse(x) for x in raw.get("items") or [] if isinstance(x, Mapping)], raw.get("next_cursor"))))

    def receipt(self, sale: str, *, language: str = "fr") -> bytes:
        """The receipt of one sale (its ``id`` in the history), a PDF. It says Stars, never euros."""
        if not isinstance(sale, str) or not re.fullmatch(r"[0-9a-f-]{36}", sale):
            raise FunctionsError("star_sale_not_found", "a receipt is asked with the id of a sale of the history")
        return self._file(f"/v1/star-sales/{sale}/receipt.pdf?{urllib.parse.urlencode({'lang': language})}")


_PROFILE_NUMBER = re.compile(r"^\+?[0-9]{6,15}$")


def _profile_number(number: Any) -> str:
    if isinstance(number, str) and _CHANNEL_PERSON.fullmatch(number):
        return number
    written = re.sub(r"[\s().-]", "", str(number or ""))
    if not _PROFILE_NUMBER.match(written):
        raise FunctionsError("invalid_request", "number is a phone number with its country code, e.g. +22890000000, or "
                                                "the id of a person on another channel, e.g. instagram-17841400000000000 "
                                                "(tc- then a UUID on Technas Chat)")
    return written.lstrip("+")


class _Profiles:
    """What your bots keep of ONE person (``ctx.profile``), by phone number. Never a list of everyone: a person asks
    what you keep of them (``export``), or to forget it (``erase``)."""

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def get(self, name: str, number: str) -> Dict[str, Any]:
        """What the bot ``name`` keeps of this person: ``{}`` when it keeps nothing."""
        return self._send(_Call("GET", _path(name, f"/profiles/{_profile_number(number)}"),
                                lambda raw: dict(raw.get("profile") or {})))

    def delete(self, name: str, number: str) -> bool:
        """Forget what the bot ``name`` keeps of this person. True when there was something."""
        return self._send(_Call("DELETE", _path(name, f"/profiles/{_profile_number(number)}"),
                                lambda raw: bool(raw.get("deleted"))))

    def export(self, number: str) -> Dict[str, Dict[str, Any]]:
        """What EACH bot of the app keeps of this person, ``{bot: profile}``: the answer to « what do you keep of me »."""
        return self._send(_Call("GET", f"/v1/profiles/{_profile_number(number)}",
                                lambda raw: {str(k): dict(v) for k, v in (raw.get("profiles") or {}).items()
                                             if isinstance(v, Mapping)}))

    def erase(self, number: str) -> List[str]:
        """Forget this person in every bot of the app. Returns the bots that kept something."""
        return self._send(_Call("DELETE", f"/v1/profiles/{_profile_number(number)}",
                                lambda raw: [str(x) for x in raw.get("deleted") or []]))


class Functions:
    """Your hosted functions. Created by ``Technas().functions``, or on its own with the same options."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        # The secret is read at the first call: importing without environment variables breaks nothing.
        self.__raw = secret
        self.__api_key: Optional[str] = None
        self.__value: Optional[str] = None
        self.__mode: Optional[str] = None
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.Client(timeout=timeout)
        self._owns_http = http_client is None
        self.secrets = _Secrets(self._send)
        self.settings = _Settings(self._send)
        self.channels = _Channels(self._send)
        self.listing = _Listings(self._send)
        self.sales = _Sales(self._send, self._file)
        self.profiles = _Profiles(self._send)

    def __repr__(self) -> str:
        return f"Functions(base_url={self._base_url!r})"

    def _key(self) -> str:
        if self.__api_key is None:
            raw = self.__raw
            if raw is None:
                raw = _resolve_secret()
            match = _SECRET_RE.match(raw or "")
            if not match:
                # Never quote the value received: it would end up in logs.
                raise FunctionsError("invalid_secret", f"Technas secret missing or malformed. Run `technas login <code>` (the line is in the Console), or check the {SECRET_ENVS[0]} variable.")
            self.__mode, self.__api_key, self.__value = match.group(1), match.group(2), raw
        return self.__api_key

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret."""
        self._key()
        return self.__mode == "test"

    def _send(self, call: _Call[T]) -> T:
        headers = {"Authorization": f"Bearer {self._key()}", "User-Agent": _USER_AGENT}
        options: Dict[str, Any] = {}
        if call.body is not None:
            headers["Content-Type"] = "application/json"
        if call.timeout is not None:
            options["timeout"] = call.timeout
        try:
            response = self._http.request(call.method, self._base_url + call.path, json=call.body, headers=headers,
                                          **options)
        except httpx.HTTPError as exc:
            raise FunctionsError("unavailable", "Technas could not be reached") from exc
        return call.parse(_result(response.status_code, response.text, response.json))

    def _file(self, path: str) -> bytes:
        try:
            response = self._http.request("GET", self._base_url + path, headers={
                "Authorization": f"Bearer {self._key()}", "User-Agent": _USER_AGENT})
        except httpx.HTTPError as exc:
            raise FunctionsError("unavailable", "Technas could not be reached") from exc
        if response.status_code != 200:
            _result(response.status_code, response.text, response.json)       # raises, with the code of Technas
        return response.content

    def deploy(self, directory: Union[str, "os.PathLike[str]"] = ".", *, cache: bool = True,
               store_key: bool = True, note: Optional[str] = None, track: Any = None) -> Function:
        """Put the code of this folder in service, as a new version of the bot it holds.

        The bot is loaded, its manifest and the limits (10 MB, 5,000 files) are checked, and the
        packages of ``requirements.txt`` are installed into the archive (``cache=False`` installs them
        again): a wrong folder raises ``FunctionsError`` ``invalid_function`` with ``defects`` and
        nothing is sent. The call can take up to a minute. The previous versions stay (10 kept):
        ``rollback`` brings one back.

        For a bot created with ``Bot(…, sdk=True)``, the secret used for this deploy is then stored as
        the secret ``TECHNAS_SECRET`` of the bot, so that ``ctx.technas`` connects (``store_key=False``
        leaves it to you).

        ``note`` says what this version changes (500 characters at most), for you and your team:
        ``FunctionVersion.note`` gives it back, and the Console shows it.

        ``track=Track.INTERNAL`` or ``Track.EXTERNAL`` gives the version to the people of that test only: production
        does not move. ``promote`` then moves the same version up. Without ``track``: production.
        """
        return self._deploy(directory, cache, store_key, note=note, track=track)[0]

    def _deploy(self, directory: Union[str, "os.PathLike[str]"], cache: bool, store_key: bool,
                watch: Optional[_Watch] = None, note: Optional[str] = None,
                track: Any = None) -> Tuple[Function, bool]:
        """(the function in service, whether the bot asks for the SDK key)."""
        note = _version_note(note)                      # before the packages are installed: a long note costs nothing
        track = None if track is None else _track(track)
        watch = watch or _Watch()
        folder, packed = _build(directory, cache, watch)
        archive = base64.b64encode(packed).decode("ascii")
        with watch.step("send"):
            function = self._send(_Call("PUT", _path(folder.manifest["nom"]), Function.parse,
                                        {"manifest": folder.manifest, "archive": archive,
                                         **({"note": note} if note else {}),
                                         **({"track": track} if track else {})}, DEPLOY_TIMEOUT))
            watch.detail(_size(len(packed)))
        with watch.step("serve"):
            watch.detail(f"v{function.version}" if function.version is not None else "")
            watch.untimed()
        if folder.sdk and store_key:
            with watch.step("key"):
                self._key()
                names = self.secrets.put(function.name, {KEY_SECRET: self.__value or ""})
                function = dataclasses.replace(function, secrets=names)
                watch.detail(f"{KEY_SECRET}, for ctx.technas")        # the name, never the value
        return function, folder.sdk

    def list(self) -> List[Function]:
        """Your functions (5 at most per account)."""
        return self._send(_Call("GET", "/v1/functions",
                                lambda raw: [Function.parse(x) for x in raw.get("functions") or []]))

    def get(self, name: str) -> Function:
        """One function: the version in service, the versions kept, the names of its secrets."""
        return self._send(_Call("GET", _path(name), Function.parse))

    def rollback(self, name: str, version: Optional[int] = None) -> Function:
        """Put an earlier version back in service. Without ``version``: the previous one."""
        path = _path(name, "/rollback")
        body: Dict[str, Any] = {}
        if version is not None:
            if isinstance(version, bool) or not isinstance(version, int) or version < 1:
                raise FunctionsError("invalid_request", "version is a whole number, as listed in Function.versions")
            body["version"] = version
        return self._send(_Call("POST", path, Function.parse, body))

    def tracks(self, name: str) -> Tracks:
        """The tests of a bot (``Tracks``): the version, the testers and the last 30 days of each, the link to share,
        and what the testers wrote. ``FunctionsError`` ``tracks_closed`` while Technas has not opened them for it."""
        return self._send(_Call("GET", _path(name, "/tracks"), Tracks.parse))

    def promote(self, name: str, source: Any, target: Any) -> Tracks:
        """Move the version of a test up, as it was tested: ``promote("my_bot", Track.INTERNAL, Track.EXTERNAL)``,
        then ``promote("my_bot", Track.EXTERNAL, Track.PRODUCTION)``. No new deploy; ``rollback`` still goes back."""
        path = _path(name, "/promote")
        start, end = _track(source, "internal", "external"), _track(target, "external", "production")
        if start == end:
            raise FunctionsError("invalid_request", "a version moves up: internal, external, production")
        return self._send(_Call("POST", path, Tracks.parse, {"from": start, "to": end}, DEPLOY_TIMEOUT))

    def add_testers(self, name: str, numbers: Iterable[str]) -> Tracks:
        """Give the internal test to these people (100 per call): each by phone number with the country code, or,
        for a person of Technas Chat, by their id there (``tc-`` then a UUID, as ``message.sender`` gives it)."""
        path = _path(name, "/tracks/internal/testers")
        given = [numbers] if isinstance(numbers, str) else list(numbers)
        if not 1 <= len(given) <= MAX_TESTERS_PER_CALL or not all(
                isinstance(n, str) and (re.fullmatch(r"\+?[0-9][0-9 ().-]{5,24}", n) or _CHAT_PERSON.fullmatch(n))
                for n in given):
            # The numbers are not echoed: they are people's.
            raise FunctionsError("invalid_request", f"numbers is a list of 1 to {MAX_TESTERS_PER_CALL} phone numbers with their "
                                                    "country code, e.g. [\"22890000000\"] (or the id of a person of "
                                                    "Technas Chat: tc- then a UUID)")
        return self._send(_Call("POST", path, Tracks.parse, {"numbers": given}))

    def remove(self, name: str) -> bool:
        """Delete the function, its versions and its secrets. A flow that still names it sends its fallback."""
        return self._send(_Call("DELETE", _path(name), lambda raw: bool((raw or {}).get("removed"))))

    def logs(self, name: str, limit: int = 20) -> List[Log]:
        """The last runs, most recent first: outcome, duration, and what the code logged."""
        path = _path(name, "/logs")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise FunctionsError("invalid_request", "limit is a whole number, 1 or more")
        return self._send(_Call("GET", f"{path}?limit={limit}", lambda raw: [Log.parse(x) for x in raw.get("logs") or []]))

    def invoke(self, name: str, event: Mapping[str, Any], *, track: Any = None) -> Invocation:
        """Run the function once with this event, as WhatsApp would, and read its answer. Sends nothing to anyone.

        ``event``: build it with ``message_event("42")`` or ``tool_event("etat_commande", {"numero": "42"})``;
        for a call, ``call_start_event()``, ``call_speech_event("…")``, ``call_keys_event("12")``, ``call_video_event(jpeg)``, ``call_camera_event(False)``, ``call_microphone_event(False)``, ``call_interrupted_event()``, ``call_end_event(reason="silence")``;
        for the Technas AI, ``before_reply_event("…")``, ``tool_call_event("rembourser", {"montant": 150})``,
        ``after_reply_event("…")``, ``unknown_event("…")``; for a reminder, ``due_event({"job": "a1"})``; for a return address,
        ``callback_event({"ok": True}, data={"job": "a1"})``. The server completes the country, the time
        zone, the language and the memory of the conversation as for a real person, and keeps the memory
        the code returns. No call is placed and no model is called. A code that crashes does not raise:
        read ``ok`` and ``outcome``. ``track``: run the version of a test (``Track.INTERNAL``), not production.
        """
        path = _path(name, "/invoke")
        track = None if track is None else _track(track)
        if not isinstance(event, Mapping) or not isinstance(event.get("type"), str):
            raise FunctionsError("invalid_request", "event is a JSON object with a `type`: build it with "
                                                    "message_event(\"42\") or tool_event(\"my_tool\", {…})")
        return self._send(_Call("POST", path, Invocation.parse,
                                {"event": dict(event), **({"track": track} if track else {})}))

    def handoffs(self) -> Handoffs:
        """Who the bots of this account handed over to your team: one per person, the most recent first.

        After a hand-off (``Reply.handoff``, ``Say(…).handoff()``, or the Technas AI that does not know),
        the bot stays silent for that person for ``handoffs().pause`` seconds, or until ``hand_back``.
        Each ``Handoff`` says who (``number``), when (``at``), what handed over (``by``, a ``HandoffBy``),
        what the person wrote (``said``, then ``since``), and whether the bot is still silent
        (``waiting``, ``silent_for``). ``handoffs().team`` is True when someone is told: the address of
        ``Bot(…, team=Team(email="…"))``, or else the owner of the account. False: nobody can be told.
        """
        return self._handoffs()[0]

    def envelope(self) -> Envelope:
        """The messages your hosted bots may still answer, and your credits (an ``Envelope``)::

            left = t.functions.envelope()
            if left.remaining is not None and left.remaining < 100:
                ...                                  # top up in the Console, or set_auto_top_up(…)
        """
        return self._send(_Call("GET", "/v1/envelope", Envelope.parse))

    def countries(self, name: str) -> CountryRules:
        """The countries the bot ``name`` serves, as they are in force (``CountryRules``)."""
        return self._send(_Call("GET", _path(name, "/countries"), CountryRules.parse))

    def set_countries(self, name: str, *rules: Union["_limits.Allowed", "_limits.Blocked", "_limits.MaxPricePerMessage"],
                      refusal_message: Optional["_limits.CountryMessage"] = None,
                      message: Optional["_limits.LimitMessage"] = None) -> CountryRules:
        """The countries the bot ``name`` serves, without deploying::

            t.functions.set_countries("shop", Allowed(Country.TG, Country.BJ), MaxPricePerMessage(eur=0.01))

        No rule: back to what the code of the bot says (``bot.countries``). A message from a country refused never
        reaches the bot and is logged (``pays.refuse``); the person gets the apology of Technas, or
        ``refusal_message=CountryMessage("…{country}…")``, or nothing with ``CountryMessage.silent()``."""
        if refusal_message is not None:
            message = refusal_message
        if not rules:
            if message is not None:
                raise ValueError("set_countries(name, message=…) needs at least one rule.")
            return self._send(_Call("PUT", _path(name, "/countries"), CountryRules.parse, {"countries": None}))
        if any(isinstance(rule, _limits.MaxPricePerMinute) for rule in rules):
            raise ValueError("set_countries: MaxPricePerMinute is declared in the code of the bot for now "
                             "(bot.countries(MaxPricePerMinute(eur=…)), then technas deploy).")
        wire = _limits.countries_to_wire(rules, message)
        body = {**({"allowed": wire["autorises"]} if "autorises" in wire else {}),
                **({"blocked": wire["interdits"]} if "interdits" in wire else {}),
                **({"max_price_per_message_eur": wire["prix_max_ueur"] / 1_000_000} if "prix_max_ueur" in wire else {}),
                **({"message": ({"silent": True} if wire["mot"].get("silence") else
                                {"text": wire["mot"]["texte"], "times": wire["mot"]["fois"]})} if "mot" in wire else {})}
        return self._send(_Call("PUT", _path(name, "/countries"), CountryRules.parse, {"countries": body}))

    def set_daily_cap(self, messages: Optional[int]) -> Envelope:
        """The most messages your bots answer in one day (1 to 1,000,000). ``None``: back to the default, 20.
        Returns the ``Envelope`` as it now is."""
        if messages is not None and (isinstance(messages, bool) or not isinstance(messages, int)
                                     or not 1 <= messages <= 1_000_000):
            raise ValueError(f"set_daily_cap(messages) is a whole number from 1 to 1,000,000, or None (got {messages!r}).")
        return self._send(_Call("PUT", "/v1/envelope", Envelope.parse, body={"daily_cap": messages}))

    def set_alerts(self, *thresholds: _limits.Threshold) -> Envelope:
        """The thresholds where the Console, the e-mail and the WhatsApp of your team tell you (at most 5)::

            t.functions.set_alerts(Threshold.percent(20), Threshold.messages(100))

        No threshold: none from the Console (those of ``@bot.on_envelope`` stay)."""
        if len(thresholds) > 5 or not all(isinstance(x, _limits.Threshold) for x in thresholds):
            raise ValueError("set_alerts(Threshold.percent(20), …): up to five Threshold objects, never a number or a dict.")
        return self._send(_Call("PUT", "/v1/envelope", Envelope.parse,
                                body={"alerts": [x.to_api() for x in thresholds] or None}))

    def set_auto_top_up(self, top_up: Optional[_limits.AutoTopUp]) -> Envelope:
        """The automatic top-up of your credits, or ``None`` to stop it::

            t.functions.set_auto_top_up(AutoTopUp(threshold=Threshold.percent(30), amount_eur=20, monthly_cap_eur=60))

        By card: the card kept by Stripe (Technas Pay), a receipt each time. By mobile money: never by itself, you
        get a request to confirm at the threshold."""
        if top_up is not None and not isinstance(top_up, _limits.AutoTopUp):
            raise ValueError("set_auto_top_up(AutoTopUp(threshold=…, amount_eur=…, monthly_cap_eur=…)) or None.")
        return self._send(_Call("PUT", "/v1/envelope", Envelope.parse,
                                body={"auto_top_up": top_up.to_api() if top_up is not None else None}))

    def message_price(self, *, country: Optional[str] = None, number: Optional[str] = None,
                      category: Union[MessageCategory, str] = MessageCategory.SERVICE) -> MessagePrice:
        """What ONE message beyond the included ones costs, by the country of the person (``country="TG"``) or their
        number (``number="+228…"``)::

            t.functions.message_price(country="FR").price_eur        # 0.049602
        """
        if (country is None) == (number is None):
            raise ValueError("message_price(country=\"TG\") or message_price(number=\"+228…\"): one of the two.")
        if str(category) not in [one.value for one in MessageCategory]:
            raise ValueError("message_price(category=…) is a MessageCategory, e.g. MessageCategory.SERVICE.")
        query = {"category": str(category), **({"country": str(country)} if country else {"number": number})}
        return self._send(_Call("GET", "/v1/envelope/prices?" + urllib.parse.urlencode(query), MessagePrice.parse))

    def message_prices(self) -> RateCard:
        """The price of one message for every country, Meta's rate × 2 (a ``RateCard``)."""
        return self._send(_Call("GET", "/v1/envelope/prices", RateCard.parse))

    def buy_pack(self, zone: Zone, reference: str) -> Envelope:
        """Gone since 0.32.0: packs by zone no longer exist. Each message past the 20 included a month is paid from
        your credits at the price of its country (``message_price``)."""
        raise FunctionsError("gone", "Packs are gone: each message past the 20 included a month is paid from your credits at "
                             "the price of its country (t.functions.message_price(country=…)).")

    def _handoffs(self) -> Tuple[Handoffs, Any]:
        """(the hand-offs, the answer of the API as it came: what ``technas handoffs --json`` prints)."""
        return self._send(_Call("GET", "/v1/handoffs", lambda raw: (Handoffs.parse(raw or {}), raw)))

    def hand_back(self, number: str) -> bool:
        """Give the conversation of this person back to the bot: it answers them again, now.

        ``number``: with or without the ``+``. False: the bot was already answering this person.
        """
        return self._send(_Call("DELETE", f"/v1/handoffs/{_number(number)}",
                                lambda raw: (raw or {}).get("returned") is True))

    def hand_back_all(self) -> int:
        """Give every conversation back to the bot. Returns how many people were with your team."""
        return self._send(_Call("DELETE", "/v1/handoffs", lambda raw: _natural((raw or {}).get("returned"))))

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "Functions":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
