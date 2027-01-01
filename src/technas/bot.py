"""``technas.bot``: write the code of your bot with objects, not with JSON.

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

The same bot answers voice calls (``@bot.on_call_start``, ``@bot.on_call_speech``, ``@bot.on_call_keys``
for the keys the caller types, ``@bot.on_call_video`` for the images of the camera in a video call, ``@bot.on_call_camera`` when the caller
turns the camera off or back on, ``@bot.on_call_microphone`` when the caller mutes the microphone or opens it again,
``@bot.on_call_interrupted`` when the caller cuts the assistant off,
``bot.call_stream(…)`` for the live sound and images of a call, read by your own server,
``@bot.on_call_end``; each returns a ``Say``) and steps into the Technas AI (``@bot.before_reply``, ``@bot.on_tool_call``,
``@bot.after_reply``, ``@bot.on_unknown``, ``bot.instructions("…")``). Each has its local try:
``bot.test_call_speech("…")``, ``bot.test_call_keys("12")``, ``bot.test_tool_call("rembourser", montant=150)``…

The bot also receives what people send other than text (``@bot.on_media``: a photo, a voice note, a
document, a video; ``message.media.download()`` gives its bytes), sends some (``Reply.image(…)``,
``.document(…)``, ``.audio(…)``, ``.video(…)``), answers one message in particular
(``Reply.text("…").quote(message)``) and reads ``message.reply_to``, ``message.location`` and
``message.channel``. Try it: ``bot.test_media("photo.jpg")``.

A hand-off (``Reply.handoff("…")``, ``Say("…").handoff()``) gives the conversation to your team: the
person receives the sentence, your team is told by e-mail at the address the bot declares
(``Bot(…, team=Team(email="…"))``), and the bot stays silent for this person for ``silence``
(2 hours by default; ``timedelta(0)``: never silent), or until your team gives the conversation back
(``technas handback <number>``).

A bot may answer now and come back later: ``ctx.later(after=timedelta(minutes=5), data={"job": "a1"})`` in a
handler of messages asks Technas to call ``@bot.on_due`` back after that delay, with that ``data`` (a ``Due``).
It answers like a handler of messages, may say nothing, and may ask again. Try it: ``bot.test_due({"job": "a1"})``.

A bot may also hand a return address to a server of yours that knows how to call back when its work is done:
``job = ctx.callback(expires=timedelta(hours=1), data={"job": "a1"})`` gives ``job.url``; that server sends
``POST job.url`` with a JSON body, and Technas calls ``@bot.on_callback`` with a ``CallbackResult`` (``.body``,
``.data``, ``.expired``). Keep ``job.url`` like a secret: whoever knows it can hand in a result, once, until it
expires, and only to the code of this bot. ``ctx.callback(…, signed=True)`` also gives ``job.secret``: your server
then signs its body (``callback_signature(job.secret, body)``). Try it:
``bot.test_callback({"ok": True}, data={"job": "a1"})``.

Both take a ``key`` (``ctx.later(…, key="report")``): a new one under the same key replaces the one waiting for
this person, and ``ctx.cancel("report")`` cancels it (``ctx.cancel()``: all of them).

Both work during a voice call too (``ctx.later`` in ``@bot.on_call_speech``…): while the person is still on the
line, ``due.on_call`` is True and the voice says the texts returned, the links and files leave by message. Try
it: ``bot.test_due({"job": "a1"}, channel=Channel.CALL)``.

This file travels with your code: ``technas deploy`` copies it into the archive, because the hosted
function does not have the SDK. It therefore imports the standard library only.
"""

from __future__ import annotations

import asyncio
import base64
import functools
import inspect
import dataclasses
import json
import os
import re
import sys
import time
import types
import typing
import warnings
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time as _dt_time, timedelta, timezone as _utc_holder, tzinfo
from enum import Enum, IntEnum
from typing import (Any, Callable, Dict, FrozenSet, Generic, Iterable, Iterator, List, Mapping, Optional, Tuple, Type, TypeVar, Union,
                    cast)

try:  # technas/limits.py travels with technas/bot.py (standard library only)
    from .limits import Limit, LimitReached, PerUser, Period
    from .limits import (AlerteDeLimite, DureeMaxDAppel, LimitAlert, LimitScope, MaxCallDuration, MaxPricePerMinute,
                         ParBot, ParPersonne, PerBot, Periode, Portee, PrixMaxParMinute, call_limits_to_wire)
    from .limits import EnvelopeAlert, LimitMessage, MessageDeLimite, RechargeAuto, AutoTopUp, Seuil, Threshold, TopUpMethod
    from .limits import (Allowed, Autorises, Blocked, Country, Interdits, MaxPricePerMessage, Pays, PrixMaxParMessage,
                         countries_to_wire, BurstGrouping, CountryMessage, MessageDePays)
except ImportError:  # bot.py copied alone in a folder: it still imports, bot.limits needs the package
    class Period(str, Enum):  # type: ignore[no-redef]
        MINUTE = "minute"
        HOUR = "hour"
        DAY = "day"
        MONTH = "month"

    class LimitScope(str, Enum):  # type: ignore[no-redef]
        USER = "user"
        BOT = "bot"

    class Limit(str, Enum):  # type: ignore[no-redef]
        BOT_MESSAGES_PER_USER_DAY = "bot_messages_per_user_day"
        BOT_MESSAGES_PER_USER_MONTH = "bot_messages_per_user_month"

    class LimitReached(Exception):  # type: ignore[no-redef]
        limit: Any = None
        value: Optional[int] = None
        period: Any = None
        retry_after: Optional[int] = None

    class BurstGrouping:  # type: ignore[no-redef]
        def __init__(self, wait_s: float = 2.5) -> None:
            self.wait_s = float(wait_s)

        def to_wire(self) -> dict:
            return {"attente_s": self.wait_s}

    class PerUser:  # type: ignore[no-redef]
        def __init__(self, **_: Any) -> None:
            raise ImportError("PerUser needs technas/limits.py next to technas/bot.py: pip install technas.")

if typing.TYPE_CHECKING:  # travels with the bot; opened only when ctx.db is used
    from .db import Database, MemoryDatabase
    from .credits import Credits, CreditsView
    from .sales import Product, Sale, Sales, SalesView
    from .listing import Listing
    from .files import Files, MemoryFiles
    from .identity import MemoryIdentity, PersonIdentity
    from .linking import LinkingRehearsal
    from .menus import CallSettings, MenuTree
    from .canvas import Canvas, ExamPanel, ExamQuestion

__all__ = [
    "Schedule", "ScheduledRun", "ScheduleError", "Weekday", "Send", "ScheduleTurn",
    "Bot", "Team", "Notify", "Message", "Reply", "Link", "Choice", "ToolResult", "Context", "AccountLink", "LinkingError", "Turn", "Tool", "Parameter",
    "CallEndReason", "UnknownReason", "Speaker", "DecisionKind", "CardFamily", "CardFormat", "CardStyle", "CardModel",
    "Channel", "Addressed", "GroupChat", "CallGroup", "Participant", "MIN_GROUP_SIZE", "MAX_GROUP_NAME", "Audience", "Handle", "Update", "MAX_NOTICE", "MAX_UPDATES", "MAX_HANDLE", "Track", "Bubbles", "bubbles_sent", "MAX_JOINED_BODY", "Media", "MediaKind", "MediaRefused", "Location", "Quoted", "Receiver", "Attachment", "Card", "card_models", "Proofs", "CARD_STYLES", "CARD_PREMIUM_STYLES", "CARD_UI_LANGUAGES", "Report", "ReportQuestion", "ConversationReport", "ConversationError", "TestMode", "SkillScore", "TestRun",
    "Say", "Play", "Show", "Live", "MAX_LIVE_INSTRUCTIONS", "CallStart", "CallTurn", "CallKeys", "CallVideo", "CallCamera", "CallMicrophone", "CallInterrupted", "CallStream", "CallStreamLink", "CallStreamChange", "CallStreamState", "CallStreamEnd", "CallStreamSend", "Watched", "MIN_VIDEO_EVERY", "MAX_VIDEO_EVERY", "VIDEO_EVERY", "MIN_STREAM_FPS", "MAX_STREAM_FPS", "STREAM_FPS", "MIN_STREAM_ANNOUNCE", "MAX_STREAM_ANNOUNCE", "LOCAL_STREAM_URL", "CallUsage", "KeysEnd", "KeySound", "Persona", "Warmth", "Preload", "MAX_PRELOADS", "MAX_PERSONA_MANNER", "MAX_PERSONAS", "MAX_PERSONA_TONE", "PERSONA_PACE", "PERSONA_CHOICE_PREFIX", "Menu", "MenuChoice", "MenuPhrases", "MAX_MENU_CHOICES", "CallEnd", "Line", "ToolCall", "Decision", "AiReply",
    "Spoken", "AfterCall", "Hooked", "Guarded", "Due", "Blocked", "Later", "DueTurn",
    "Status", "StatusKind", "StatusTurn",
    "ChannelConnected", "ChannelConnectedTurn", "AccountChange", "AccountChangeKind", "AccountChangeTurn",
    "Callback", "CallbackResult", "CallbackTurn", "callback_signature",
    "Timezone", "Language", "Langue",
    "Setting", "Settings",
    "PerUser", "Period", "PersonLimitReached", "Limits", "LimitTurn", "Usage", "MAX_GRANTS",
    "ParPersonne", "Periode", "PerBot", "ParBot", "LimitScope", "Portee", "MaxCallDuration", "DureeMaxDAppel",
    "LimitAlert", "AlerteDeLimite", "LimitNear", "LimitNearTurn", "MaxPricePerMinute", "PrixMaxParMinute",
    "Threshold", "Seuil", "AutoTopUp", "RechargeAuto", "TopUpMethod", "LimitMessage", "MessageDeLimite", "EnvelopeAlert",
    "Country", "Pays", "Allowed", "Autorises", "Blocked", "Interdits", "MaxPricePerMessage", "PrixMaxParMessage",
    "CountryMessage", "MessageDePays", "User",
    "BotError", "ReplyError", "ToolError", "StateError", "ProfileError", "ProofError", "MissingSecret", "MediaError", "SettingError",
    "MAX_SETTINGS", "MAX_SETTING_CHOICES", "MAX_SETTING_TEXT", "MAX_SETTING_DESCRIPTION",
    "MAX_ATTACHMENTS", "MAX_CAPTION", "MAX_MEDIA_URL", "MAX_MEDIA_NAME", "MAX_QUOTE", "MAX_MEDIA_BYTES",
    "MEDIA_LINK_MINUTES", "MEDIA_KEPT_HOURS", "TEST_MESSAGE_ID", "MAX_TEAM_EMAIL", "MAX_SILENCE",
    "MAX_ACTIONS", "MAX_TEXT", "MAX_LINKS", "MAX_BUTTON", "MAX_CHOICES", "MAX_BUTTONS", "MAX_CHOICE_TEXT",
    "MAX_CHOICE_TITLE", "MAX_LIST_ROW", "MAX_LIST_DESCRIPTION", "MAX_LIST_BUTTON",
    "MAX_TOOLS", "MIN_DESCRIPTION", "MAX_DESCRIPTION", "MAX_SCHEMA", "MIN_TIMEOUT", "MAX_TIMEOUT", "MAX_TOOL_TIMEOUT", "MAX_FALLBACK",
    "MAX_HOSTS", "MAX_RESPONSE_BYTES", "MAX_STATE_BYTES", "MAX_PROFILE_BYTES", "MIN_OFFSET", "MAX_OFFSET",
    "MAX_SAY", "MIN_GREETING", "MAX_GREETING", "MAX_CALL_MESSAGES", "MAX_PLAYS", "MAX_PLAY_SECONDS",
    "MAX_PLAY_BYTES", "MAX_PLAY_URL", "MIN_SHOW_SECONDS", "MAX_SHOW_SECONDS", "MAX_SHOW_URL", "MAX_DENY_REASON", "MAX_INSTRUCTIONS",
    "MAX_HOOK_TIMEOUT", "CALL_REASONS", "UNKNOWN_REASONS", "Calls", "MAX_CALL_TOOLS", "MAX_CALL_TOOL_CALLS",
    "MAX_KEYS", "KEYS_TIMEOUT",
    "MIN_LATER", "MAX_LATER", "MAX_LATER_DATA", "MAX_LATER_PER_REPLY", "MAX_LATER_CHAIN", "MAX_LATER_CHAIN_TIME",
    "LATER_INTERVALS", "MAX_LATER_PER_PERSON", "MAX_LATER_PER_ACCOUNT",
    "MIN_CALLBACK", "MAX_CALLBACK", "MAX_CALLBACK_DATA", "MAX_CALLBACK_BODY", "MAX_CALLBACK_PER_REPLY",
    "MAX_CALLBACK_PER_PERSON", "MAX_CALLBACK_PER_ACCOUNT", "CALLBACK_SIGNATURE_HEADER", "MAX_KEY", "MAX_CANCEL_KEYS",
    "MAX_RETRIES", "RETRY_DELAYS",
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
#: Choices of one question: up to ``MAX_BUTTONS`` they are buttons, beyond that a WhatsApp list.
MAX_CHOICES = 10
#: Choices shown as buttons; more are a list (a button that opens them, then one line per choice).
MAX_BUTTONS = 3
#: A choice title in a list, counted as WhatsApp counts it (UTF-16 units: an emoji outside the basic plane is 2).
MAX_LIST_ROW = 24
#: The grey line under a choice of a list, counted the same way.
MAX_LIST_DESCRIPTION = 72
#: The button that opens a list, when the bot names it (counted the same way).
MAX_LIST_BUTTON = 20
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
#: ``ctx.profile``: what the bot keeps of one person, with no end date, in bytes of compact JSON.
MAX_PROFILE_BYTES = 4096
#: Whole hours from universal time that ``Timezone.offset`` takes.
MIN_OFFSET, MAX_OFFSET = -12, 14

#: Characters of what the voice says in one turn of a call.
MAX_SAY = 600
#: Characters of the greeting of a call (what ``@bot.on_call_start`` returns).
MIN_GREETING, MAX_GREETING = 3, 400
#: WhatsApp messages (texts and links) sent during a call turn, or after the call.
MAX_CALL_MESSAGES = 3
#: Audio files one ``Say`` plays as they are (``Say.play``).
MAX_PLAYS = 3
#: ``Say.silence(wait=…)``: the longest wait, in seconds, for an answer written in WhatsApp during a call.
MAX_WAIT = 900
#: The longest instructions of ``Say(…).live(…)``: what the voice follows while it leads a part of a call.
MAX_LIVE_INSTRUCTIONS = 4000
#: Seconds of ``Say(…).live(…, max_seconds=…)``: the shortest and the longest live part.
MIN_LIVE_SECONDS, MAX_LIVE_SECONDS = 15, 3600
#: Seconds of one played file: Technas cuts it there.
MAX_PLAY_SECONDS = 180
#: Bytes of one played file: a bigger one is not played (the call goes on).
MAX_PLAY_BYTES = 10 * 1024 * 1024
#: Characters of the address of a played file (a signed link is about 600).
MAX_PLAY_URL = 2048
#: ``Say(…).show(url, seconds=…)``: the shortest and the longest time an image stays, in seconds, and the longest
#: address of an image.
MIN_SHOW_SECONDS, MAX_SHOW_SECONDS, MAX_SHOW_URL = 1, 600, 2000
#: Characters of the reason given to the AI when a tool call is denied.
MAX_DENY_REASON = 300
#: Characters of ``bot.instructions(…)``.
MAX_INSTRUCTIONS = 2000
#: Seconds a run may take once the bot answers calls or steps into the AI: nobody waits longer.
MAX_HOOK_TIMEOUT = 6
#: With ``Bot(…, calls=Calls.AI)``: the tools the voice carries during a call (the same 8 as in writing, plus the
#: hand-off of Technas), and the tool calls of one call (an entry on the keypad counts as one).
MAX_CALL_TOOLS = MAX_TOOLS
MAX_CALL_TOOL_CALLS = 40
#: Keys one entry on the keypad holds (``CallKeys.keys``): past them, the entry ends with ``KeysEnd.MAX``.
MAX_KEYS = 32
#: The choices of a ``Menu``, at most.
MAX_MENU_CHOICES = 12
#: The label of a ``MenuChoice``, in characters, at most.
MAX_MENU_LABEL = 120
#: The words a caller may SAY for a ``MenuChoice``, at most, and the length of each.
MAX_MENU_WORDS = 7
MAX_MENU_WORD = 60
#: A sentence the voice says around a menu (the announcement of a choice, the wait, the unknown entry), at most.
MAX_MENU_PHRASE = 200
#: ``Menu(silence=…)``: seconds without an answer after the last reading, and ``Menu(max_readings=…)``.
MIN_MENU_SILENCE, MAX_MENU_SILENCE, MAX_MENU_READINGS = 3, 120, 10
#: Seconds without a key that end an entry on the keypad (``KeysEnd.TIMEOUT``).
KEYS_TIMEOUT = 3
#: Seconds between two images of the camera of a video call (``@bot.on_call_video(every=…)``): from 1 to 60, and
#: 5 when the bot sets nothing.
MIN_VIDEO_EVERY, MAX_VIDEO_EVERY, VIDEO_EVERY = 1, 60, 5
#: Seconds ``ctx.later(after=…)`` waits at least, and at most (24 hours).
MIN_LATER, MAX_LATER = 5, 24 * 3600
#: Bytes of the ``data`` of ``ctx.later``, as compact JSON: it comes back as it is, in ``due.data``.
MAX_LATER_DATA = 4096
#: ``ctx.later`` calls in one answer.
MAX_LATER_PER_REPLY = 3
#: Reminders and return addresses in one chain, from one message (``due.attempt`` counts them): 100 at most.
MAX_LATER_CHAIN = 100
#: Seconds a chain lives, from the first one asked (24 hours): past it, a reminder is refused, and so is a return
#: address that would expire later.
MAX_LATER_CHAIN_TIME = 24 * 3600
#: The shortest delay of a reminder, by its place in the chain: (up to the reminder n, seconds). 5 seconds up to
#: the 10th, 30 seconds up to the 30th, 60 seconds after. Technas pushes a shorter one back to it.
LATER_INTERVALS = ((10, 5), (30, 30), (100, 60))
#: Reminders waiting at the same time: 3 for one person, 20 for the whole account (adjustable by Technas for your
#: account). Past them, the new one is refused and the journal of the bot says so; the messages still leave.
MAX_LATER_PER_PERSON, MAX_LATER_PER_ACCOUNT = 3, 20
#: Seconds a return address of ``ctx.callback(expires=…)`` waits at least, and at most (24 hours).
MIN_CALLBACK, MAX_CALLBACK = 30, 24 * 3600
#: Bytes of the ``data`` of ``ctx.callback``, as compact JSON: it comes back as it is, in ``result.data``.
MAX_CALLBACK_DATA = 4096
#: Bytes of the JSON body your server sends to the return address (``result.body``).
MAX_CALLBACK_BODY = 16 * 1024
#: ``ctx.callback`` calls in one answer: Technas prepares two return addresses per run.
MAX_CALLBACK_PER_REPLY = 2
#: Return addresses waiting at the same time: 3 for one person, 20 for the whole account (adjustable by Technas
#: for your account). Past them, the new one is refused and the journal of the bot says so; the messages still leave.
MAX_CALLBACK_PER_PERSON, MAX_CALLBACK_PER_ACCOUNT = 3, 20
#: The header your server sends with a signed body (``ctx.callback(…, signed=True)``): ``sha256=<hex>``.
CALLBACK_SIGNATURE_HEADER = "X-Technas-Signature"
#: Times Technas plays a reminder or a result again when your code failed (an error, too late, an answer refused),
#: after RETRY_DELAYS seconds: only when nothing left, so never the same message twice. After that, it is lost.
MAX_RETRIES = 2
RETRY_DELAYS = (30, 120)
#: Characters of a key (``ctx.later(…, key=…)``, ``ctx.callback(…, key=…)``): 1 to 64 among A-Z a-z 0-9 _ . : -
MAX_KEY = 64
#: Keys ``ctx.cancel`` names in one answer.
MAX_CANCEL_KEYS = 20
#: Images, documents, audios and videos in one reply (they count among its actions).
MAX_ATTACHMENTS = 3
#: Characters of the caption under an image, a video or a document.
MAX_CAPTION = 1000
#: Characters of the address of a file the bot sends.
MAX_MEDIA_URL = 2000
#: Characters of the name of a document the bot sends.
MAX_MEDIA_NAME = 200
#: Characters of the id of the message a reply quotes.
MAX_QUOTE = 200
#: Bytes of a file a person sends: a heavier one does not reach the bot (``message.media_refused``).
MAX_MEDIA_BYTES = 16 * 1024 * 1024
#: Minutes the link of a received file lives (``media.url``, ``media.expires_at``).
MEDIA_LINK_MINUTES = 15
#: Hours a received file is kept by Technas, then erased.
MEDIA_KEPT_HOURS = 24
#: Characters of the address of the team (``Team(email=…)``).
MAX_TEAM_EMAIL = 254
#: The longest silence of a bot after a hand-off (``Team(silence=timedelta(…))``): one day.
MAX_SILENCE = timedelta(hours=24)
# The name download() gives itself: the door of media.technas.fr turns away a client that gives none of its own.
MEDIA_USER_AGENT = "technas-bot"
#: Why a call ended (``CallEnd.reason``): the caller hung up, a long silence, the bot hung up
#: (``Say(…).hangup()``), the bot handed over (``Say(…).handoff()``), the longest call was reached, a failure.
CALL_REASONS = ("hangup", "silence", "bot", "handoff", "limit", "error")
#: Why the AI did not answer (``message.reason`` in ``@bot.on_unknown``): it does not know, it could not be
#: reached, the account has no AI credit left, the AI is switched off for the account.
UNKNOWN_REASONS = ("unknown", "unavailable", "no_credits", "off")

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
_SECRET_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_HOST_RE = re.compile(r"[a-z0-9.-]+\.[a-z]{2,}")
_HTTPS_RE = re.compile(r"https://[^\s/]+\.[^\s/]+(/\S*)?")
_CHOICE_RE = re.compile(r"[a-z0-9_]{1,40}")
_EVENT_MESSAGE, _EVENT_TOOL = "whatsapp.message", "connector.tool"
#: Every channel sends its messages under a type that ends like this: ``whatsapp.message``, and the next ones.
_MESSAGE_SUFFIX = ".message"
_CALL_START, _CALL_SPEECH, _CALL_KEYS, _CALL_END = "call.start", "call.speech", "call.keys", "call.end"
#: An image of the camera of the caller, during a video call: ``@bot.on_call_video`` receives it.
_CALL_VIDEO = "call.video"
#: The caller turned the camera off, or back on, during a video call: ``@bot.on_call_camera`` receives it.
_CALL_CAMERA = "call.camera"
#: The caller muted the microphone, or opened it again, during a call (audio or video): ``@bot.on_call_microphone``
#: receives it.
_CALL_MICROPHONE = "call.microphone"
#: What becomes of the live stream of a call (``bot.call_stream``): ``@bot.on_call_stream``
_CALL_STREAM_STATE = "call.stream_state"
#: What an answer carries to end the live stream of the call: ``call.stream.close()``
_CLOSE_STREAM = {"flux": "fermer"}
#: The caller cut the assistant off, by speaking over it or with a key: ``@bot.on_call_interrupted`` receives it.
_CALL_INTERRUPTED = "call.interrupted"
#: The live stream of a call, read by the server of the bot's owner: declared with ``bot.call_stream(…)``. Not an
#: event the code receives: Technas then offers ``call.stream`` in ``@bot.on_call_start``.
_CALL_STREAM = "call.stream"
#: An image shown in the video of a call by the bot itself (``Say(…).show(url)``): declared with ``bot.call_show()``.
#: Not an event the code receives: Technas then says ``can_show`` in each event of a call.
_CALL_SHOW = "call.show"
#: The groups of Technas Chat (``bot.group_chats()``): listed in ``evenements`` to ask for them, never received as
#: an event. Technas then hands over the messages written TO the bot in a group, with ``message.group``.
_GROUP_CHATS = "technas_chat.groups"
#: The calls of a group of Technas Chat (``bot.group_calls()``): listed in ``evenements`` to ask for them, never
#: received as an event. Technas then says ``call.group``, ``call.participants`` and ``call.speaker``.
_GROUP_CALLS = "technas_chat.group_calls"
_PERSON_PREFIX = "tc-"
#: The prefix of the id of a group on Technas Chat (``message.group.id``): ``tcg-<uuid>``.
_GROUP_PREFIX = "tcg-"
#: A group has two people at least, the bot aside; its name has ``MAX_GROUP_NAME`` characters at most.
MIN_GROUP_SIZE, MAX_GROUP_NAME = 2, 80
#: The sentence left in the group when a part of the answer leaves in private (``reply.privately(notice=…)``).
MAX_NOTICE = 200
#: The messages one turn may replace (``ctx.update``), and the length of the name of a ``Handle``.
MAX_UPDATES, MAX_HANDLE = 5, 40
#: The key of the answer that shows an image, or takes it away.
_SHOW = "montrer"
#: Images a second of the stream of a call (``bot.call_stream(fps=…)``): least, most, and when the bot sets nothing.
MIN_STREAM_FPS, MAX_STREAM_FPS, STREAM_FPS = 1, 15, 5
#: Characters of the announcement a bot writes (``bot.call_stream(announce=…)``), once stripped.
MIN_STREAM_ANNOUNCE, MAX_STREAM_ANNOUNCE = 10, 300
#: What ``bot.call_stream(announce=…)`` answers since Technas alone announces a stream.
STREAM_ANNOUNCE_OBSOLETE = ("bot.call_stream(announce=…) is obsolete and is no longer said: Technas announces the stream itself; your bot can speak in its greeting. Leave it out.")
#: What an image of the camera is: a JPEG.
_JPEG_MIME, _JPEG_START = "image/jpeg", b"\xff\xd8"
#: The keys of a phone keypad, as ``CallKeys.keys`` holds them.
_KEYS_RE = re.compile(r"[0-9*#]*")
_AI_BEFORE, _AI_TOOL, _AI_AFTER, _AI_UNKNOWN = "ai.before_reply", "ai.tool_call", "ai.after_reply", "ai.unknown"
#: A reminder asked with ``ctx.later``: ``@bot.on_due`` receives it.
_EVENT_DUE = "task.due"
#: A payment in Telegram Stars (``technas.sales``), received or given back.
_EVENT_PAID, _EVENT_REFUNDED = "sale.paid", "sale.refunded"
#: A conversation joined or left an account (``@bot.on_account_change``).
_EVENT_ACCOUNT_CHANGED = "account.changed"
#: A return address handed out with ``ctx.callback`` was called, or expired: ``@bot.on_callback`` receives it.
_EVENT_CALLBACK = "task.callback"
#: WhatsApp says what became of a message the bot sent with ``Reply.….track(key)``: ``@bot.on_status`` receives it.
_EVENT_STATUS = "whatsapp.status"
#: A WhatsApp number, an Instagram account or a Facebook page was just connected to the bot with a link: ``@bot.on_channel_connected``
#: receives it.
_EVENT_CHANNEL_CONNECTED = "channel.connected"
#: A person went past a limit of ``bot.limits(PerUser(…))``: ``@bot.on_limit`` receives it.
_EVENT_LIMIT = "limit.reached"
_EVENT_ENVELOPE = "envelope.threshold"
#: A limit of calls is nearly reached (``bot.limits(…, call_alerts=[LimitAlert.percent(80)])``): ``@bot.on_limit_near``.
_EVENT_LIMIT_NEAR = "limit.near"
#: Grants in one answer (``ctx.limits.grant`` / ``revoke``).
MAX_GRANTS = 20
#: What ``ctx.limits.grant(person, name=…)`` writes in the answer, as Technas reads it.
_GRANT_KEYS = {"messages": "messages", "unlimited": "illimite", "calls": "appels", "call_minutes": "minutes_d_appel",
               "unlimited_calls": "appels_illimites", "revoke_calls": "retirer_appels"}
_PERSON_RE = re.compile(r"\+?[0-9]{6,20}")
#: A scheduled task is due (``@bot.on_schedule``).
_EVENT_SCHEDULE = "schedule.run"
_SCHEDULE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,31}$")
_SEND_ELSEWHERE = ("ctx.send(to, reply) writes to people from a scheduled task (@bot.on_schedule), where nobody "
                   "wrote first. Elsewhere, return the Reply: it goes to the person who wrote.")
#: How long WhatsApp lets a bot write after the last message of the person, less the margin Technas keeps.
_WINDOW_SECONDS = 24 * 3600 - 15 * 60
#: event → (the decorator that receives it, how its handler is written)
_HOOKS: Dict[str, Tuple[str, str]] = {
    _CALL_START: ("on_call_start", "call: CallStart, ctx: Context) -> Say"),
    _CALL_SPEECH: ("on_call_speech", "turn: CallTurn, ctx: Context) -> Say"),
    _CALL_KEYS: ("on_call_keys", "entry: CallKeys, ctx: Context) -> Say"),
    _CALL_VIDEO: ("on_call_video", "image: CallVideo, ctx: Context) -> Optional[Say]"),
    _CALL_CAMERA: ("on_call_camera", "camera: CallCamera, ctx: Context) -> Optional[Say]"),
    _CALL_MICROPHONE: ("on_call_microphone", "microphone: CallMicrophone, ctx: Context) -> Optional[Say]"),
    _CALL_INTERRUPTED: ("on_call_interrupted", "interrupted: CallInterrupted, ctx: Context) -> Optional[Say]"),
    _CALL_STREAM_STATE: ("on_call_stream", "change: CallStreamChange, ctx: Context) -> Optional[Say]"),
    _CALL_END: ("on_call_end", "call: CallEnd, ctx: Context) -> Optional[Reply]"),
    _AI_BEFORE: ("before_reply", "message: Message, ctx: Context) -> Optional[Reply]"),
    _AI_TOOL: ("on_tool_call", "call: ToolCall, ctx: Context) -> Optional[Decision]"),
    _AI_AFTER: ("after_reply", "reply: AiReply, ctx: Context) -> Optional[Reply]"),
    _AI_UNKNOWN: ("on_unknown", "message: Message, ctx: Context) -> Optional[Reply]"),
}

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


class ProfileError(BotError):
    """``ctx.profile`` cannot be kept: not a dict of JSON, or more than 4,096 bytes."""


class ProofError(BotError):
    """``ctx.preuves.publier`` refused: no explicit consent, a card that has no public page, or no token left."""


class MissingSecret(BotError):
    """The code read a secret that is not set. ``command`` is what to run to set it."""

    def __init__(self, name: str, function: str, why: str = "") -> None:
        self.name = name
        self.function = function
        self.command = f"technas secrets set {function} {name}"
        super().__init__(f"The secret {name} is not set on {function}. Set it: {self.command} "
                         f"(the value is read on standard input). " + (why or f"For a local try: "
                         f"technas run --secret {name}=test-value, or bot.test_message(…, secrets={{\"{name}\": \"…\"}})."))


class SettingError(BotError):
    """A setting declared wrong, or a value it does not allow (in a test on your machine)."""


class MediaError(BotError):
    """The file a person sent cannot be read: its link expired, or it could not be fetched."""


def _kind(value: Any) -> str:
    return type(value).__name__


def _plain(value: Any) -> Any:
    """The text behind a constant of the developer (a member of their own ``Enum``), or the value itself."""
    return value.value if isinstance(value, Enum) else value



# ── A typed value, as plain JSON ─────────────────────────────────────────────────────────────

_INFINITE = (float("inf"), float("-inf"))


def _is(value: Any, module: str, name: str) -> bool:
    """True for an instance of ``module.name``. The module is never imported from here, which keeps this file
    quick to load: a value can only be of that class when your code imported the module already."""
    kind = getattr(sys.modules.get(module), name, None)
    return isinstance(kind, type) and isinstance(value, kind)


def _decimal(value: Any) -> bool:
    return _is(value, "decimal", "Decimal")


def _money(value: Any) -> bool:
    return _is(value, __name__.rpartition(".")[0] + ".pay", "Money")


def _unfold(value: Any, where: str, error: Type[BotError]) -> Any:
    """The value as plain JSON, the same rule wherever your code gives a value back (``ToolResult``, ``Json``):
    a dataclass becomes an object, a constant its value, a date its ISO text, a ``Decimal`` a number, a
    ``Money`` its amount and its currency. ``where`` names what is being built, ``error`` is what is raised."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, Enum):
        return _unfold(value.value, where, error)
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if value != value or value in _INFINITE:
            raise error(f"{where} carries {value!r}, which JSON cannot write: send a number, or None.")
        return value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {item.name: _unfold(getattr(value, item.name), where, error) for item in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        found: Dict[str, Any] = {}
        for key, item in value.items():
            key = _plain(key)
            if not isinstance(key, str):
                raise error(f"{where}: the keys of a JSON object are texts (got a {_kind(key)}: {key!r}). "
                            "Write str(key).")
            found[key] = _unfold(item, where, error)
        return found
    if isinstance(value, (list, tuple)):
        return [_unfold(item, where, error) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if _decimal(value):
        if not value.is_finite():
            raise error(f"{where} carries {value!r}, which JSON cannot write: send a number, or None.")
        return int(value) if value == value.to_integral_value() else float(value)
    if _money(value):
        return {"amount": value.to_wire(), "currency": None if value.currency is None else str(value.currency.value)}
    raise error(f"{where} cannot carry the type {_kind(value)}: return a dataclass, a dict, a list, a text, a number, "
                "True, False or None.")


def _as_json(value: Any, where: str, error: Type[BotError]) -> Any:
    """``_unfold``, and a value that holds itself is refused with a sentence instead of a crash."""
    try:
        return _unfold(value, where, error)
    except RecursionError:
        raise error(f"{where} holds a value that holds itself, or is nested too deep to be written as JSON: "
                    "return a smaller value.") from None


def _text(value: Any, what: str, limit: int, error: Type[BotError] = ReplyError,
          empty: str = "WhatsApp refuses an empty message. Write at least one word.") -> str:
    if not isinstance(value, str):
        raise error(f"{what} is a str, not {_kind(value)}: write str(value) or an f-string.")
    if not value.strip():
        raise error(f"{what} is empty: {empty}")
    if len(value) > limit:
        raise error(f"{what} has {len(value):,} characters, {limit:,} at most: shorten it"
                    + (", or split it in two .text(…)." if limit == MAX_TEXT else "."))
    return value


# ── Constants instead of strings: the editor completes them, and a typo never reaches the server ─────

class _Constant(str, Enum):
    """A value written once, here. It IS its text: ``Timezone.AFRICA_LOME == "Africa/Lome"``."""

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)

    def __repr__(self) -> str:
        return f"{type(self).__name__}.{self.name}"

    def __format__(self, spec: str) -> str:
        return format(str(self.value), spec)


class CallEndReason(_Constant):
    """Why a call ended (``call.reason``)."""

    #: The caller hung up.
    HANGUP = "hangup"
    #: Nobody spoke for a long time.
    SILENCE = "silence"
    #: Your code hung up.
    BOT = "bot"
    #: Your code handed the call over.
    HANDOFF = "handoff"
    #: The longest call allowed was reached.
    LIMIT = "limit"
    #: A failure.
    ERROR = "error"


class UnknownReason(_Constant):
    """Why the Technas AI did not answer (``message.reason``)."""

    #: It does not know.
    UNKNOWN = "unknown"
    #: It could not be reached.
    UNAVAILABLE = "unavailable"
    #: The account has no AI credit left.
    NO_CREDITS = "no_credits"
    #: The AI is switched off for the account.
    OFF = "off"


class CallStreamState(_Constant):
    """What just happened to the live stream of a call (``change.state``)."""

    #: Your server connected: the caller hears that the call is sent out, then the frames leave.
    CONNECTED = "connected"
    #: Your server left, or was lost (``change.reason``, ``change.duration``).
    DISCONNECTED = "disconnected"
    #: ANOTHER client showed the secret while the place was taken. It received nothing. If it is not one of your
    #: servers, the secret leaked: end the stream (``change.stream.close()``).
    REFUSED = "refused"
    #: A person of the call stopped the stream. The call goes on; nobody can read it any more.
    STOPPED = "stopped"


class CallStreamEnd(_Constant):
    """Why the live stream of a call is no longer read (``change.reason``)."""

    #: Your server closed the connection.
    CLOSED = "closed"
    #: The connection broke.
    LOST = "lost"
    #: Your server sent a message too big.
    TOO_LARGE = "too_large"
    #: A person of the call stopped it.
    STOPPED = "stopped"
    #: Your bot ended it (``call.stream.close()``).
    CLOSED_BY_BOT = "closed_by_bot"


class Speaker(_Constant):
    """Who said a line of a call (``line.who``)."""

    #: The person.
    CALLER = "caller"
    #: Your bot.
    BOT = "bot"


class DecisionKind(_Constant):
    """What your code decided about a tool the AI wants to call (``decision.kind``)."""

    ALLOW = "allow"
    DENY = "deny"
    #: Allowed, with other arguments.
    REPLACE = "replace"


class CardFamily(_Constant):
    """What a share card is about (``family``): its title."""

    #: An estimated level.
    LEVEL = "niveau"
    #: Days in a row.
    STREAK = "serie"
    PROGRESS = "progression"
    EXAM = "examen"
    TOPIC = "theme"
    #: A result, with its own overline, footer and note.
    RESULT = "resultat"


class CardFormat(_Constant):
    """The shape of a share card."""

    #: 1080 x 1920, a WhatsApp status.
    VERTICAL = "vertical"
    #: 1080 x 1080.
    SQUARE = "carre"


class CardStyle(_Constant):
    """The look of a card or a report. The last eight are the premium ones."""

    WHITE = "blanc"
    BLACK = "noir"
    MIDNIGHT_BLUE = "bleu-nuit"
    SAND = "sable"
    PEARL_GREY = "gris-perle"
    LINE = "ligne"
    KENTE = "kente"
    BOGOLAN = "bogolan"
    INDIGO = "indigo"
    WAX = "wax"
    SAVANNA = "savane"
    NIGHT = "nuit"
    EMERALD = "emeraude"
    TERRACOTTA = "terracotta"
    TICKET = "billet"
    SPORT = "sport"
    SAHEL = "sahel"
    LAGOON = "lagune"
    GOLD = "or"
    SILVER = "argent"
    HOLO = "holo"
    NEON = "neon"
    MEDAL = "medaille"
    TROPHY = "trophee"
    ROYAL_KENTE = "kente-royal"
    AURORA = "aurore"


class CardModel(_Constant):
    """What ``Reply.card`` draws: a style, then a format. ``VERTICAL`` is a WhatsApp status, ``SQUARE`` a square."""

    WHITE_VERTICAL = "blanc-vertical"
    WHITE_SQUARE = "blanc-carre"
    BLACK_VERTICAL = "noir-vertical"
    BLACK_SQUARE = "noir-carre"
    MIDNIGHT_BLUE_VERTICAL = "bleu-nuit-vertical"
    MIDNIGHT_BLUE_SQUARE = "bleu-nuit-carre"
    SAND_VERTICAL = "sable-vertical"
    SAND_SQUARE = "sable-carre"
    PEARL_GREY_VERTICAL = "gris-perle-vertical"
    PEARL_GREY_SQUARE = "gris-perle-carre"
    LINE_VERTICAL = "ligne-vertical"
    LINE_SQUARE = "ligne-carre"
    KENTE_VERTICAL = "kente-vertical"
    KENTE_SQUARE = "kente-carre"
    BOGOLAN_VERTICAL = "bogolan-vertical"
    BOGOLAN_SQUARE = "bogolan-carre"
    INDIGO_VERTICAL = "indigo-vertical"
    INDIGO_SQUARE = "indigo-carre"
    WAX_VERTICAL = "wax-vertical"
    WAX_SQUARE = "wax-carre"
    SAVANNA_VERTICAL = "savane-vertical"
    SAVANNA_SQUARE = "savane-carre"
    NIGHT_VERTICAL = "nuit-vertical"
    NIGHT_SQUARE = "nuit-carre"
    EMERALD_VERTICAL = "emeraude-vertical"
    EMERALD_SQUARE = "emeraude-carre"
    TERRACOTTA_VERTICAL = "terracotta-vertical"
    TERRACOTTA_SQUARE = "terracotta-carre"
    TICKET_VERTICAL = "billet-vertical"
    TICKET_SQUARE = "billet-carre"
    SPORT_VERTICAL = "sport-vertical"
    SPORT_SQUARE = "sport-carre"
    SAHEL_VERTICAL = "sahel-vertical"
    SAHEL_SQUARE = "sahel-carre"
    LAGOON_VERTICAL = "lagune-vertical"
    LAGOON_SQUARE = "lagune-carre"
    GOLD_VERTICAL = "or-vertical"
    GOLD_SQUARE = "or-carre"
    SILVER_VERTICAL = "argent-vertical"
    SILVER_SQUARE = "argent-carre"
    HOLO_VERTICAL = "holo-vertical"
    HOLO_SQUARE = "holo-carre"
    NEON_VERTICAL = "neon-vertical"
    NEON_SQUARE = "neon-carre"
    MEDAL_VERTICAL = "medaille-vertical"
    MEDAL_SQUARE = "medaille-carre"
    TROPHY_VERTICAL = "trophee-vertical"
    TROPHY_SQUARE = "trophee-carre"
    ROYAL_KENTE_VERTICAL = "kente-royal-vertical"
    ROYAL_KENTE_SQUARE = "kente-royal-carre"
    AURORA_VERTICAL = "aurore-vertical"
    AURORA_SQUARE = "aurore-carre"


class Channel(_Constant):
    """Where a message comes from: ``message.channel == Channel.WHATSAPP``. Where a reminder is answered:
    ``due.channel is Channel.CALL`` (or ``due.on_call``) while the person is still on the call that asked it.

    A bot answers on WhatsApp. ``Bot(…, channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER])`` adds the
    direct messages of an Instagram account and of a Facebook page: they reach the same ``@bot.on_message``,
    ``@bot.on_media`` and ``@bot.on_choice``, and the same ``Reply`` answers them. Technas opens these two channels
    account by account. ``message.sender`` is then an id (``"instagram-1784…"``), never a phone number, and
    ``message.country`` is ``None``. No calls, no ``@bot.on_status``, no referral link there.

    ``Channel.TELEGRAM``: the private messages of a Telegram bot, same code again. Not open yet on Technas: a deploy
    that declares it is refused until it is. ``technas.channels.SHEETS`` says what each channel takes.

    ``Channel.TECHNAS_CHAT``: the conversations of a bot on Technas Chat (chat.technas.fr), same code again.
    ``message.sender`` is the account of the person there (``"tc-0b6e…"``, ``tc-`` then a UUID) and
    ``message.country`` is ``None``. No 24-hour window, no ``@bot.on_status``, no calls there.

    ``Channel.PHONE``: a call on a real phone number. Nothing to declare: the call handlers answer it
    (``@bot.on_call_start``, ``@bot.on_call_speech``, ``@bot.on_call_keys``, ``@bot.on_call_end``) and
    ``call.channel is Channel.PHONE`` says where the call came from. Never the channel of a written message,
    and nothing can be written to the person during such a call.
    """

    WHATSAPP = "whatsapp"
    #: The direct messages of an Instagram professional account.
    INSTAGRAM = "instagram"
    #: The messages of a Facebook page.
    MESSENGER = "messenger"
    #: The private messages of a Telegram bot (groups and broadcast channels are not read). Not open yet.
    TELEGRAM = "telegram"
    #: The conversations of a bot on Technas Chat (chat.technas.fr). A person is their account there: ``tc-`` and a UUID.
    TECHNAS_CHAT = "technas_chat"
    #: A call on a real phone number: where a call came from (``call.channel``). Never declared in ``channels=[…]``.
    PHONE = "phone"
    #: A voice call still going on: what ``@bot.on_due`` or ``@bot.on_callback`` returns is SAID by the voice.
    #: Never the channel of a written message.
    CALL = "call"


class Track(_Constant):
    """Which version of your bot a person gets: ``ctx.track is Track.PRODUCTION``, ``t.functions.deploy(track=Track.INTERNAL)``.

    ``INTERNAL``: you and your team, by phone number. ``EXTERNAL``: the people you invite with a link. ``PRODUCTION``:
    everyone else. Each track serves its own version. A tester has a memory, a profile and documents apart from
    production, and a live payment key is never given to the code of a test."""

    INTERNAL = "internal"
    EXTERNAL = "external"
    PRODUCTION = "production"


_CHANNEL_NAMES = {"whatsapp": "WhatsApp", "instagram": "Instagram", "messenger": "Messenger", "telegram": "Telegram",
                  "technas_chat": "Technas Chat"}
#: What starts the id of a person, by channel. A person of WhatsApp has none: their number. On Technas Chat a person
#: is the account they have there: ``tc-`` then its UUID, never ``technas_chat-`` and digits.
_PERSON_PREFIXES = {Channel.INSTAGRAM.value: "instagram-", Channel.MESSENGER.value: "messenger-",
                    Channel.TELEGRAM.value: "telegram-", Channel.TECHNAS_CHAT.value: "tc-"}


def _channel_of(person: Any) -> str:
    """The channel a person writes on, read on their id: ``"technas_chat"`` for ``tc-…``, ``"whatsapp"`` for a number."""
    written = person if isinstance(person, str) else ""
    return next((channel for channel, prefix in _PERSON_PREFIXES.items() if written.startswith(prefix)),
                Channel.WHATSAPP.value)


def _test_person(channel: str, digits: str = "17840000000000") -> str:
    """The person of a test on ``channel``, as Technas names them: ``instagram-17840000000000``, and on Technas Chat a
    UUID that ends with the same digits."""
    if channel == Channel.TECHNAS_CHAT.value:
        return "tc-00000000-0000-4000-8000-" + digits[-12:].rjust(12, "0")
    return _PERSON_PREFIXES[channel] + digits
#: The channels a person writes on, in the order a manifest lists them.
_WRITTEN = (Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER, Channel.TELEGRAM, Channel.TECHNAS_CHAT)


def _channels(given: Any) -> Tuple[Channel, ...]:
    """``Bot(…, channels=[…])``, checked: written channels, at least one, each once."""
    example = "channels=[Channel.WHATSAPP, Channel.INSTAGRAM]"
    if isinstance(given, (str, Channel)):
        raise BotError(f"channels is a list: write {example}.")
    named = tuple(_plain(channel) for channel in given)
    written = {channel.value: channel for channel in _WRITTEN}
    for channel in named:
        if channel not in written:
            raise BotError(f"channels: {channel!r} is not a channel people write on. Choose among "
                           + ", ".join(f"Channel.{c.name}" for c in _WRITTEN)
                           + (" (calls are answered with @bot.on_call_speech or calls=Calls.AI)."
                              if channel == Channel.CALL.value else
                              " (phone calls are answered with the call handlers, @bot.on_call_speech or calls=Calls.AI: "
                              "there is nothing to declare)." if channel == Channel.PHONE.value else "."))
    if not named or len(set(named)) != len(named):
        raise BotError(f"channels has at least one channel, each once: write {example}.")
    return tuple(channel for channel in _WRITTEN if channel.value in named)


class Bubbles(_Constant):
    """How the texts of a reply reach the person: together in one bubble of their own, inside the bubble that
    follows, or one bubble per text.

    WhatsApp counts (and Meta bills) every bubble sent. ``Reply.text("Bravo !").choices("Question 2 ?", a="A")``
    is two bubbles with ``SEPARATE``; with ``JOINED`` the texts go at the top of the bubble of the buttons (or
    of the link) that follows: one bubble, the same words.

    Several texts in one reply (``Reply.text("A").text("B")``) reach the person as ONE message, a blank line
    between them, with ``SEPARATE`` and ``JOINED``. ``PER_TEXT`` sends one message per text, in the order written,
    then the links, files and question: for a message the person forwards as it is. Each of these messages is
    billed and counts in your account's envelope.

    Set it once for the whole bot (``Bot(…, bubbles=Bubbles.JOINED)``), for one run (``ctx.bubbles = …``, e.g.
    from a setting, so it changes without redeploying) or for one reply (``reply.with_bubbles(…)``): the reply
    wins over the run, the run over the bot. Nothing set: ``SEPARATE``, as before.

    An image, a video or a document without a caption that comes first takes the texts as its caption (one bubble,
    and the order is kept). Never lost: over 1,000 characters, or before an audio, a card or a file that already
    has a caption, Technas sends separate bubbles and its log says so. Each channel renders it as it
    can; texts alone stay one text.
    """

    SEPARATE = "separees"
    JOINED = "jointes"
    PER_TEXT = "par_texte"


class Calls(_Constant):
    """Who answers a voice call placed to the number: ``Bot("accueil", calls=Calls.AI)``.

    The tools are declared once, with ``@bot.tool``: the same ones answer in writing and on the phone.
    """

    #: Our AI answers the caller, with the tools (``@bot.tool``) and the instructions (``bot.instructions``)
    #: of this bot. ``@bot.on_tool_call`` guards each tool as in writing. No ``@bot.on_call_speech``.
    AI = "ia"
    #: Your code answers each turn, in ``@bot.on_call_speech``. What a bot with that function does anyway.
    CODE = "code"


class KeysEnd(_Constant):
    """How an entry on the keypad ended: ``entry.end is KeysEnd.TERMINATOR``."""

    #: The caller typed ``#``. That ``#`` is not in ``entry.keys``.
    TERMINATOR = "terminator"
    #: 3 seconds without a key (``KEYS_TIMEOUT``).
    TIMEOUT = "timeout"
    #: 32 keys were typed (``MAX_KEYS``).
    MAX = "max"


class KeySound(_Constant):
    """The short sound the caller hears as soon as a key is pressed: ``Keypad(max_keys=1, sound=KeySound.SOFT)``.

    Technas plays it at once, before your code is called: the caller knows the key was taken even when the
    answer takes a second. It costs nothing.
    """

    #: A short, clear click (0.12 s). The default.
    CLICK = "touche"
    #: A softer, rounder note (0.14 s).
    SOFT = "touche_douce"
    #: Two rising notes (0.17 s).
    RISING = "touche_montante"
    #: No sound when a key is pressed.
    NONE = ""


class Keypad:
    """How the keypad of a call behaves, for the whole bot::

        bot.keypad(Keypad(max_keys=1))
        bot.keypad(Keypad(max_keys=1, sound=KeySound.SOFT))

    ``max_keys``: the entry reaches ``@bot.on_call_keys`` as soon as this many keys are typed, without waiting
    3 seconds (``KEYS_TIMEOUT``) or ``#``. ``Keypad(max_keys=1)`` for a menu or a quiz answered with ONE key: the
    answer counts at once. From 1 to ``MAX_KEYS``; without this call, 32.

    ``sound``: the short sound played as soon as a key is pressed, a ``KeySound`` (``CLICK`` by default,
    ``SOFT``, ``RISING``, or ``NONE`` for no sound). ``Clavier(touches_max=1, son=KeySound.SOFT)`` in French.
    """

    __slots__ = ("max_keys", "sound")

    def __init__(self, max_keys: int = MAX_KEYS, sound: Optional[KeySound] = None) -> None:
        if isinstance(max_keys, bool) or not isinstance(max_keys, int) or not 1 <= max_keys <= MAX_KEYS:
            raise ValueError(f"Keypad(max_keys=…) is a whole number of keys from 1 to {MAX_KEYS} (got {max_keys!r}).")
        if sound is not None and not isinstance(sound, KeySound):
            raise ValueError("Keypad(sound=…) is a KeySound: KeySound.CLICK, KeySound.SOFT, KeySound.RISING or "
                             f"KeySound.NONE (got {sound!r}).")
        self.max_keys = max_keys
        self.sound = sound

    def __repr__(self) -> str:
        if self.sound is None:
            return f"Keypad(max_keys={self.max_keys})"
        return f"Keypad(max_keys={self.max_keys}, sound=KeySound.{self.sound.name})"

    def to_wire(self) -> dict:
        wire: Dict[str, Any] = {"saisie_max": self.max_keys}
        if self.sound is not None:
            wire["son"] = self.sound.value
        return wire


class Clavier(Keypad):
    """``Keypad`` in French: ``bot.clavier(Clavier(touches_max=1, son=KeySound.SOFT))``."""

    __slots__ = ()

    def __init__(self, touches_max: int = MAX_KEYS, son: Optional[KeySound] = None) -> None:
        super().__init__(max_keys=touches_max, sound=son)


#: At most this many collections preloaded when a call is answered.
MAX_PRELOADS = 3
_PRELOAD_RE = re.compile(r"[a-z][a-z0-9_]{0,39}")
_PRELOAD_FIELD_RE = re.compile(r"[a-z_][a-z0-9_]{0,39}")


class Preload:
    """A collection of ``ctx.db`` that Technas reads as soon as it answers a call, for the caller::

        bot.preload(Preload("memory", by="student"))

    ``by`` is the field of your documents that holds the phone of the person (what you wrote from
    ``ctx.user.phone``). Technas reads the documents of the caller (5 at most, 8 KB) while the call opens, next to
    the database, and gives them to ``@bot.on_call_speech`` and ``@bot.on_call_keys``: ``ctx.preloaded("memory")``
    is the list of ``Document``, or None when it is not there (not read yet, too big, the database did not
    answer): then read as before. Your code saves a request during the call (up to 550 ms measured).
    """

    __slots__ = ("collection", "by")

    def __init__(self, collection: str, *, by: str) -> None:
        if not isinstance(collection, str) or not _PRELOAD_RE.fullmatch(collection):
            raise ValueError(f"Preload(collection) is the name of a collection of ctx.db (got {collection!r}).")
        if not isinstance(by, str) or not _PRELOAD_FIELD_RE.fullmatch(by):
            raise ValueError("Preload(…, by=…) is the field that holds the phone of the person, e.g. by=\"student\" "
                             f"(got {by!r}).")
        self.collection = collection
        self.by = by

    def __repr__(self) -> str:
        return f"Preload({self.collection!r}, by={self.by!r})"

    def to_wire(self) -> Dict[str, str]:
        return {"collection": self.collection, "champ": self.by}


class Warmth(_Constant):
    """How warm a ``Persona`` sounds on a call: said to the voice as a way of speaking."""

    CALM = "calm"
    WARM = "warm"
    LIVELY = "lively"


#: The key of the profile where the pick of a person is kept (``ctx.persona``).
PROFILE_PERSONA_KEY = "_persona"
#: At most this many personas per bot.
MAX_PERSONAS = 8
#: The ``tone`` of a persona, in characters.
MAX_PERSONA_TONE = 600
#: The ``manner`` of a persona, in characters: how it speaks on a call, in your own words.
MAX_PERSONA_MANNER = 300
#: The ``pace`` of a persona: 0.5 (slow) to 1.5 (fast); 0.9 by default, the pace of the calls.
PERSONA_PACE = (0.5, 1.5)
_PERSONA_ID_RE = re.compile(r"[a-z0-9_]{1,32}")
#: The prefix of the ``message.choice`` a persona question sends back (``persona_<id>``).
PERSONA_CHOICE_PREFIX = "persona_"


class Persona:
    """A personality of the bot that the person picks: a tone, a voice, a way of speaking::

        bot.personas(
            Persona("camille", "Camille", tone="Warm and patient, short sentences.", voice=Voice.CEDAR,
                    pace=0.8, warmth=Warmth.WARM),
            Persona("max", "Max", tone="Direct, a bit of humour.", pace=1.1, warmth=Warmth.LIVELY),
            default="camille")

    ``tone`` is put before the instructions of the AI, in writing and on a call (600 characters at most).
    ``voice`` (a ``Voice``, ``Voice.CALL`` by default) and ``pace`` (0.5 to 1.5) are the voice of the call;
    ``warmth`` (a ``Warmth``) its way of speaking, or ``manner``, your own words for it ("Icy and polite. A
    pause before each punchline.", 300 characters). The voice is chosen when the call is answered: a pick made
    during a call counts from the next one. ``Voice.FLORE``, ``NINA`` and ``OSCAR`` exist for synthesis only:
    on a call they keep the voice of the calls. ``name`` is what the person reads (20 characters, a button).
    """

    __slots__ = ("id", "name", "tone", "voice", "pace", "warmth", "manner")

    def __init__(self, id: str, name: str, *, tone: str = "", voice: Any = None, pace: float = 0.9,
                 warmth: "Warmth" = None, manner: str = "") -> None:  # type: ignore[assignment]
        from .names import Voice
        if not isinstance(id, str) or not _PERSONA_ID_RE.fullmatch(id):
            raise ValueError(f"Persona(id=…) is 1 to 32 lowercase letters, digits or underscores (got {id!r}): "
                             "e.g. Persona(\"camille\", \"Camille\").")
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > MAX_CHOICE_TITLE:
            raise ValueError(f"Persona(name=…) is what the person reads on a button: 1 to {MAX_CHOICE_TITLE} "
                             f"characters (got {name!r}).")
        if not isinstance(tone, str) or len(tone) > MAX_PERSONA_TONE:
            raise ValueError(f"Persona(tone=…) is a text of {MAX_PERSONA_TONE} characters at most.")
        voice = Voice.CALL if voice is None else voice
        if not isinstance(voice, Voice):
            raise ValueError(f"Persona(voice=…) is a Voice: Voice.CEDAR, Voice.MARIN… (got {voice!r}).")
        low, high = PERSONA_PACE
        if isinstance(pace, bool) or not isinstance(pace, (int, float)) or not low <= pace <= high:
            raise ValueError(f"Persona(pace=…) is a number from {low} (slow) to {high} (fast) (got {pace!r}).")
        warmth = Warmth.CALM if warmth is None else warmth
        if not isinstance(warmth, Warmth):
            raise ValueError("Persona(warmth=…) is a Warmth: Warmth.CALM, Warmth.WARM or Warmth.LIVELY "
                             f"(got {warmth!r}).")
        if not isinstance(manner, str) or len(manner) > MAX_PERSONA_MANNER:
            raise ValueError(f"Persona(manner=…) is how it speaks on a call, in your words, {MAX_PERSONA_MANNER} "
                             "characters at most: e.g. \"Icy and polite. A pause before each punchline.\"")
        self.id = id
        self.name = " ".join(name.split())
        self.tone = " ".join(tone.split())
        #: How the voice speaks on a call, in your words, in place of the ready sentence of ``warmth``.
        self.manner = " ".join(manner.split())
        self.voice = voice
        self.pace = float(pace)
        self.warmth = warmth

    def __repr__(self) -> str:
        return f"Persona({self.id!r}, {self.name!r})"

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, Persona) and self.to_wire() == other.to_wire()

    def __hash__(self) -> int:
        return hash(self.id)

    def choice(self) -> "Choice":
        """The button of this persona in a written question: ``Choice("persona_<id>", name)``."""
        return Choice(PERSONA_CHOICE_PREFIX + self.id, self.name)

    def to_wire(self) -> Dict[str, Any]:
        return {"id": self.id, "nom": self.name, "ton": self.tone, "voix": str(self.voice.value),
                "debit": self.pace, "chaleur": str(self.warmth.value),
                **({"maniere": self.manner} if self.manner else {})}


class MediaKind(_Constant):
    """What a file is: ``message.media.kind == MediaKind.IMAGE``."""

    IMAGE = "image"
    AUDIO = "audio"
    VIDEO = "video"
    DOCUMENT = "document"
    #: Received, and sent with ``Reply.sticker(…)``.
    STICKER = "sticker"


class MediaRefused(_Constant):
    """Why a file a person sent did not reach the bot: ``message.media_refused``."""

    #: Heavier than 16 MB.
    TOO_LARGE = "too_large"
    #: It could not be read or stored this time.
    UNAVAILABLE = "unavailable"


class Blocked(_Constant):
    """Why nothing a reminder returns can be sent: ``due.blocked is Blocked.WINDOW_CLOSED``. ``None`` when it can."""

    #: WhatsApp lets a bot write for 24 hours after the last message of the person (Technas keeps 15 minutes
    #: of margin): that time is over. The memory is kept all the same; the person reads the rest next time.
    WINDOW_CLOSED = "window_closed"
    #: Your team has the conversation (a hand-off): the bot stays silent until it gets it back.
    HANDED_OVER = "handed_over"


class StatusKind(_Constant):
    """What WhatsApp says of a message the bot sent: ``status.kind is StatusKind.READ``.

    ``READ`` may NEVER come: a person who turned read receipts off sends none, and WhatsApp does not say they are
    off. Never make it a condition: measure from ``SENT`` (or from the moment you answered) when it is missing.
    """

    #: WhatsApp took the message and sent it.
    SENT = "sent"
    #: It reached the phone of the person.
    DELIVERED = "delivered"
    #: The person opened the conversation and saw it (only when read receipts are on).
    READ = "read"
    #: It could not be delivered: ``status.error_code`` says why (131047: the 24 hours were over; 131026: the
    #: number cannot receive it).
    FAILED = "failed"


def _constant(value: Any, constants: Type[_Constant]) -> Any:
    """The constant that has this text, or the text itself when this version does not know it yet."""
    try:
        return constants(value)
    except ValueError:
        return value


# ── What the bot receives ────────────────────────────────────────────────────────────────────

#: What a file is, read from the end of its name: (kind, MIME type). Written here, so that it is the
#: same on every machine.
_FILE_TYPES: Dict[str, Tuple[MediaKind, str]] = {
    ".jpg": (MediaKind.IMAGE, "image/jpeg"), ".jpeg": (MediaKind.IMAGE, "image/jpeg"),
    ".png": (MediaKind.IMAGE, "image/png"), ".webp": (MediaKind.IMAGE, "image/webp"),
    ".mp3": (MediaKind.AUDIO, "audio/mpeg"), ".ogg": (MediaKind.AUDIO, "audio/ogg"),
    ".opus": (MediaKind.AUDIO, "audio/ogg"), ".m4a": (MediaKind.AUDIO, "audio/mp4"),
    ".aac": (MediaKind.AUDIO, "audio/aac"), ".amr": (MediaKind.AUDIO, "audio/amr"),
    ".mp4": (MediaKind.VIDEO, "video/mp4"), ".3gp": (MediaKind.VIDEO, "video/3gpp"),
    ".pdf": (MediaKind.DOCUMENT, "application/pdf"), ".txt": (MediaKind.DOCUMENT, "text/plain"),
    ".csv": (MediaKind.DOCUMENT, "text/csv"), ".doc": (MediaKind.DOCUMENT, "application/msword"),
    ".docx": (MediaKind.DOCUMENT, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
    ".xls": (MediaKind.DOCUMENT, "application/vnd.ms-excel"),
    ".xlsx": (MediaKind.DOCUMENT, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    ".ppt": (MediaKind.DOCUMENT, "application/vnd.ms-powerpoint"),
    ".pptx": (MediaKind.DOCUMENT, "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
}
_ANY_FILE = (MediaKind.DOCUMENT, "application/octet-stream")


def _file_type(name: str) -> Tuple[MediaKind, str]:
    """(kind, MIME type) of a file, from the end of its name. An unknown ending is a document."""
    dot = name.rfind(".")
    return _FILE_TYPES.get(name[dot:].lower(), _ANY_FILE) if dot >= 0 else _ANY_FILE


def _file_name(address: str) -> str:
    """The last part of a path or of an address, without what follows a ``?``."""
    return address.split("?")[0].split("#")[0].replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


@dataclass(frozen=True)
class Media:
    """A file a person sent: a photo, a voice note, a video, a document, a sticker. ``message.media``.

        data = message.media.download()          # its bytes, as long as the link lives

    Technas keeps the file 24 hours, and its link lives 15 minutes: read it when the message arrives.
    The bot receives files only when it has a ``@bot.on_media``, or was created with ``Bot(…, media=True)``.
    """

    #: ``MediaKind.IMAGE``, ``AUDIO``, ``VIDEO``, ``DOCUMENT`` or ``STICKER``.
    kind: Union[MediaKind, str] = MediaKind.DOCUMENT
    #: Its MIME type: ``"image/jpeg"``.
    mime: str = ""
    #: Its weight, in bytes (16 MB at most).
    size: int = 0
    #: Its name, when the person sent one (a document): ``"facture.pdf"``. Else ``None``.
    name: Optional[str] = None
    #: Where ``download()`` reads it: a private, signed link. Never log it, never send it to anyone.
    url: str = ""
    #: When the link stops working, as an aware ``datetime`` (universal time). ``None``: it does not expire.
    expires_at: Optional[datetime] = None

    @staticmethod
    def from_event(media: Any) -> Optional["Media"]:
        """The file carried by a message event, or ``None``."""
        if not isinstance(media, Mapping) or not media.get("url"):
            return None
        expires = media.get("expires")
        return Media(kind=_constant(str(media.get("kind") or MediaKind.DOCUMENT.value), MediaKind),
                     mime=str(media.get("mime") or ""), size=_count(media, "size"), name=_optional(media, "name"),
                     url=str(media["url"]),
                     expires_at=(datetime.fromtimestamp(expires, _utc_holder.utc)
                                 if isinstance(expires, (int, float)) and not isinstance(expires, bool) else None))

    @staticmethod
    def from_file(path: Any, *, kind: Union[MediaKind, str, None] = None, mime: Optional[str] = None) -> "Media":
        """A file of this machine, as the bot would receive it: for a test. ``download()`` reads the file.

        ``kind`` and ``mime`` are read from the end of the name (``.jpg``, ``.mp3``, ``.pdf``…): give them
        for another ending, e.g. ``kind=MediaKind.STICKER``.
        """
        import os  # here: only a test on your machine reads a file

        try:
            location = os.path.abspath(os.fspath(path))
            size = os.path.getsize(location)
        except (TypeError, OSError):
            raise MediaError(f"{path!r} is not a file of this machine: give the path of a photo, a voice note or a "
                             "document, e.g. bot.test_media(\"photo.jpg\").") from None
        if not os.path.isfile(location):
            raise MediaError(f"{path!r} is a folder: give the path of one file, e.g. bot.test_media(\"photo.jpg\").")
        from urllib.request import pathname2url

        name = os.path.basename(location)
        guessed_kind, guessed_mime = _file_type(name)
        chosen = _constant(_plain(kind), MediaKind) if kind is not None else guessed_kind
        if not isinstance(chosen, MediaKind):
            raise MediaError(f"kind={kind!r}: a file is one of {', '.join('MediaKind.' + k.name for k in MediaKind)}.")
        return Media(kind=chosen, mime=mime or guessed_mime, size=size, name=name,
                     url="file:" + pathname2url(location),
                     expires_at=datetime.fromtimestamp(int(time.time()) + MEDIA_LINK_MINUTES * 60, _utc_holder.utc))

    def to_wire(self) -> Dict[str, Any]:
        """The file as an event carries it: ``{"kind", "mime", "size", "name", "url", "expires"}``."""
        return {"kind": str(self.kind), "mime": self.mime, "size": self.size, "name": self.name, "url": self.url,
                "expires": int(self.expires_at.timestamp()) if self.expires_at is not None else None}

    @property
    def expired(self) -> bool:
        """True once the link stopped working: ``download()`` would raise."""
        return self.expires_at is not None and self.expires_at.timestamp() <= time.time()

    def download(self, *, timeout: float = 10.0) -> bytes:
        """The bytes of the file. ``timeout``: seconds to wait; in a handler, give ``ctx.remaining()``.

        Raises ``MediaError`` when the link expired (it lives 15 minutes) or when the file cannot be
        fetched. Catch it to answer the person with your own sentence.
        """
        if self.expired:
            raise MediaError(f"The link of this file expired at {self.expires_at:%H:%M} UTC: a link lives "
                             f"{MEDIA_LINK_MINUTES} minutes. Call message.media.download() when the message arrives, "
                             "inside @bot.on_media, and keep the bytes or your own copy.")
        import urllib.error      # here: a bot that reads no file never loads them
        import urllib.parse
        import urllib.request

        address = urllib.parse.urlsplit(self.url)
        if address.scheme == "file":     # a test on your machine: bot.test_media(…), technas run --media
            try:
                with open(urllib.request.url2pathname(address.path), "rb") as handle:
                    return handle.read()
            except OSError as error:
                raise MediaError(f"The file of this test could not be read: {error.strerror or error}. Give "
                                 "bot.test_media(…) or --media a file that is still there.") from None
        if address.scheme != "https":
            raise MediaError("This file has no link to read it from: message.media comes from Technas, or from "
                             "bot.test_media(\"photo.jpg\") in a test.")
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url, headers={"User-Agent": MEDIA_USER_AGENT}), timeout=max(0.1, timeout)) as response:
                data = response.read(MAX_MEDIA_BYTES + 1)
        except urllib.error.HTTPError as error:     # never the address: it is signed
            if error.code in (401, 403, 404, 410):
                raise MediaError(f"This file is not there any more (HTTP {error.code}): its link lives "
                                 f"{MEDIA_LINK_MINUTES} minutes and the file is erased after {MEDIA_KEPT_HOURS} hours. "
                                 "Call message.media.download() when the message arrives.") from None
            raise MediaError(f"The file could not be fetched (HTTP {error.code}). Try once more, or tell the person "
                             "to send it again.") from None
        except (OSError, ValueError) as error:
            reason = getattr(error, "reason", None) or getattr(error, "strerror", None) or type(error).__name__
            raise MediaError(f"The file could not be fetched ({reason}). Try once more with the time that is left "
                             "(media.download(timeout=ctx.remaining())), or tell the person to send it again.") from None
        if len(data) > MAX_MEDIA_BYTES:
            raise MediaError(f"This file is heavier than {MAX_MEDIA_BYTES // (1024 * 1024)} MB: it is not read.")
        return bytes(data)

    def __repr__(self) -> str:  # never the link: it is signed
        return (f"Media(kind={self.kind!r}, mime={self.mime!r}, size={self.size!r}, name={self.name!r}, "
                f"url=<hidden>, expires_at={self.expires_at!r})")


@dataclass(frozen=True)
class Location:
    """A place a person shared: ``message.location``."""

    latitude: float = 0.0
    longitude: float = 0.0

    @staticmethod
    def from_event(location: Any) -> Optional["Location"]:
        """The place carried by a message event, or ``None``."""
        if not isinstance(location, Mapping):
            return None
        try:
            return Location.of((location.get("latitude"), location.get("longitude")))
        except BotError:
            return None

    @staticmethod
    def of(value: Any) -> "Location":
        """A ``Location``, from a ``Location`` or a ``(latitude, longitude)`` pair."""
        if isinstance(value, Location):
            return value
        pair = tuple(value) if isinstance(value, (tuple, list)) else ()
        if len(pair) != 2 or any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in pair) \
                or not -90 <= pair[0] <= 90 or not -180 <= pair[1] <= 180:
            raise BotError(f"A location is a latitude (-90 to 90) then a longitude (-180 to 180), e.g. "
                           f"Location(6.13, 1.22) or (6.13, 1.22), not {value!r}.")
        return Location(float(pair[0]), float(pair[1]))

    def to_wire(self) -> Dict[str, float]:
        return {"latitude": self.latitude, "longitude": self.longitude}


@dataclass(frozen=True)
class Quoted:
    """The message a person answers to, when they reply to one message in particular: ``message.reply_to``."""

    #: The id of the message quoted: the ``message.id`` your bot received, or the id of a message it sent.
    id: str = ""

    @staticmethod
    def from_event(quoted: Any) -> Optional["Quoted"]:
        """The quote carried by a message event, or ``None``."""
        if isinstance(quoted, Mapping) and quoted.get("id") not in (None, ""):
            return Quoted(str(quoted["id"]))
        return None


class Addressed(_Constant):
    """How a message of a group was written TO the bot: ``message.group.addressed``.

    A bot in a group never receives the rest of the conversation: only what one of these three gestures hands it.
    ``MENTION``: the person named the bot (``@dodokpo``). ``REPLY``: they answered one of its messages.
    ``CHOICE``: they tapped a button of one of its messages.
    """

    MENTION = "mention"
    REPLY = "reply"
    CHOICE = "choice"


@dataclass(frozen=True)
class GroupChat:
    """The group a message was written in, on Technas Chat: ``message.group``. ``None`` in a private conversation.

        bot.group_chats()                                   # once: this bot also answers in groups

        @bot.on_message
        def answer(message: Message, ctx: Context) -> Reply:
            group: Optional[GroupChat] = message.group
            if group is None:
                return Reply.text("Bonjour !")              # a private conversation, as before
            return Reply.text(f"{message.name}, bienvenue dans « {group.name} ».")

    ``message.sender`` and ``message.name`` are the person who wrote; the answer goes to the group, quoting their
    message. ``ctx.state`` is then the state of the GROUP, shared by its members, one turn at a time; the profile and
    the limits are those of the person who wrote. Technas says who wrote and where: the code never does.
    """

    #: The id of the group, the same at each message: ``"tcg-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"``.
    id: str = "tcg-00000000-0000-4000-8000-000000000001"
    #: The name the group gave itself, ``""`` when it has none.
    name: str = ""
    #: How many people are in the group, the bot aside.
    size: int = MIN_GROUP_SIZE
    #: How this message was written to the bot: ``Addressed.MENTION``, ``Addressed.REPLY`` or ``Addressed.CHOICE``.
    addressed: Union[Addressed, str] = Addressed.MENTION
    #: ``True`` when the person who wrote is an admin of the group (who created it, and those they named). Said by
    #: Technas: the code never guesses it. Only an admin's turn may close the group (``Reply.close_group()``).
    sender_is_admin: bool = False
    #: ``True`` when the person who wrote already has a private conversation with this bot: what
    #: ``reply.privately()`` sends reaches them at once. ``False``: Technas first asks them, in the group.
    can_reach_privately: bool = False
    #: ``True`` when ``reply.only_to_sender()`` shows its message in the group, to the person who wrote and to nobody
    #: else. ``False``: not for this person (an older app, the bot blocked); ``None``: this Technas does not do it yet.
    #: In both cases what ``only_to_sender`` holds leaves in private, as ``reply.privately()`` does: never to the group.
    can_show_to_sender: Optional[bool] = None

    def __post_init__(self) -> None:
        for said, value in (("sender_is_admin", self.sender_is_admin), ("can_reach_privately", self.can_reach_privately),
                            ("can_show_to_sender", self.can_show_to_sender or False)):
            if not isinstance(value, bool):
                raise BotError(f"GroupChat({said}=…): True or False, received {value!r}.")
        if not isinstance(self.id, str) or not self.id.startswith(_GROUP_PREFIX) or len(self.id) <= len(_GROUP_PREFIX):
            raise BotError(f"GroupChat(id=…): the id of a group starts with {_GROUP_PREFIX!r}, e.g. "
                           f"\"tcg-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c\", received {self.id!r}.")
        if not isinstance(self.name, str) or len(self.name) > MAX_GROUP_NAME:
            raise BotError(f"GroupChat(name=…): a str of {MAX_GROUP_NAME} characters at most.")
        if isinstance(self.size, bool) or not isinstance(self.size, int) or self.size < MIN_GROUP_SIZE:
            raise BotError(f"GroupChat(size=…): how many people are in the group, {MIN_GROUP_SIZE} at least, "
                           f"received {self.size!r}.")
        object.__setattr__(self, "addressed", _constant(_plain(self.addressed), Addressed))
        if not isinstance(self.addressed, Addressed):
            raise BotError("GroupChat(addressed=…): Addressed.MENTION, Addressed.REPLY or Addressed.CHOICE, "
                           f"received {self.addressed!r}.")

    @staticmethod
    def from_event(group: Any) -> Optional["GroupChat"]:
        """The group carried by a message event, or ``None`` (a private conversation, an older Technas).

        Only what Technas wrote is read. A way of being addressed this SDK does not know yet stays a ``str``.
        """
        if not isinstance(group, Mapping):
            return None
        found, size = group.get("id"), group.get("size")
        if not isinstance(found, str) or not found.startswith(_GROUP_PREFIX) or len(found) <= len(_GROUP_PREFIX):
            return None
        chat = object.__new__(GroupChat)
        object.__setattr__(chat, "id", found)
        object.__setattr__(chat, "name", str(group.get("name") or "")[:MAX_GROUP_NAME])
        object.__setattr__(chat, "size", size if isinstance(size, int) and not isinstance(size, bool)
                           and size >= MIN_GROUP_SIZE else MIN_GROUP_SIZE)
        object.__setattr__(chat, "addressed", _constant(str(group.get("addressed") or Addressed.MENTION.value), Addressed))
        # Said by Technas, or false: an older Technas says nothing of them.
        object.__setattr__(chat, "sender_is_admin", group.get("sender_is_admin") is True)
        object.__setattr__(chat, "can_reach_privately", group.get("can_reach_privately") is True)
        shown = group.get("can_show_to_sender")
        object.__setattr__(chat, "can_show_to_sender", shown if isinstance(shown, bool) else None)
        return chat

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"id": self.id, "name": self.name, "size": self.size, "addressed": _plain(self.addressed)}
        if self.sender_is_admin:
            wire["sender_is_admin"] = True
        if self.can_reach_privately:
            wire["can_reach_privately"] = True
        if self.can_show_to_sender is not None:
            wire["can_show_to_sender"] = self.can_show_to_sender
        return wire


class Audience(_Constant):
    """Who reads a part of an answer written in a group: ``reply.audiences``, one per part.

    ``GROUP``: everyone in the group (the default). ``PRIVATE``: the person who wrote, in their private conversation
    with the bot (``reply.privately()``). ``SENDER``: the person who wrote, IN the group, where nobody else receives it
    (``reply.only_to_sender()``). Technas knows who that person is: the code never names anyone.
    """

    GROUP = "groupe"
    PRIVATE = "prive"
    SENDER = "auteur"


class _Writing(_Constant):
    """Who writes in a group: everyone (``OPEN``), or the bot alone (``CLOSED``)."""

    CLOSED = "fermee"
    OPEN = "ouverte"


_HANDLE = re.compile(r"[a-z0-9][a-z0-9_-]{0,%d}" % (MAX_HANDLE - 1))


@dataclass(frozen=True)
class Handle:
    """The name YOU give to a message the bot posts, to replace it later: ``reply.keep(Handle("question-3"))``, then
    ``ctx.update(Handle("question-3"), Reply.text("6 sur 8 ont répondu."))``.

    1 to 40 characters among a-z 0-9 _ - (a letter or a digit first). Technas keeps 20 of them per conversation, for
    24 hours. It is a name of yours: the code never sees the id of the message itself.
    """

    name: str

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _HANDLE.fullmatch(self.name):
            raise BotError(f"Handle(…): a name of yours, 1 to {MAX_HANDLE} characters among a-z 0-9 _ - (a letter or "
                           f"a digit first), e.g. Handle(\"question-3\"), received {self.name!r}.")

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class LimitTurn:
    """What ``bot.test_limit`` returns: one message past a limit, played as Technas would play it."""

    #: What the person gets, or ``None`` (the handler returned ``None``).
    reply: Optional[Reply] = None
    #: True when something is sent.
    sent: bool = False
    #: The memory of the conversation after it.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What ``ctx.limits.grant`` / ``revoke`` asked, as Technas receives it.
    granted: Tuple[Dict[str, Any], ...] = ()
    #: What the bot keeps of this person after this event (``ctx.profile``).
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LimitNearTurn:
    """What ``bot.test_limit_near`` returns: one alert before a limit of calls, played as Technas would play it.
    What the handler returns is sent to nobody."""

    #: The memory of the conversation after it.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What ``ctx.limits.grant`` asked, as Technas receives it.
    granted: Tuple[Dict[str, Any], ...] = ()
    #: What the bot keeps of this person after this event (``ctx.profile``).
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Receiver:
    """The Instagram account or the Facebook page that received a message: ``message.receiver``.

        message.receiver.id            # the id Meta gives the account or the page, the ``account`` of channels.list
        message.receiver.reference     # yours: the reference= of the link that connected it, or None

    One bot may answer for many accounts, one per customer of yours: ``reference`` says whose account it is.
    """

    #: The id Meta gives the account or the page.
    id: str
    #: The ``reference`` given to ``t.functions.channels.link(…, reference=…)``, or ``None``.
    reference: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise BotError("Receiver(id): the id Meta gives the account or the page, e.g. "
                           "Receiver(\"17841400000000001\", reference=\"pro-42\").")
        if self.reference is not None and not _is_reference(self.reference):
            raise BotError(f"Receiver(reference=…) is {REFERENCE_RULE} (got {self.reference!r}).")

    @staticmethod
    def from_event(raw: Any) -> Optional["Receiver"]:
        """The account carried by an event, or ``None`` (WhatsApp, Telegram, Technas Chat, a call)."""
        if not isinstance(raw, Mapping) or not raw.get("id"):
            return None
        reference = raw.get("reference")
        return Receiver(str(raw["id"]), reference if _is_reference(reference) else None)

    def to_wire(self) -> Dict[str, Any]:
        return {"id": self.id, "reference": self.reference}


#: What a ``reference`` is, in the words of the errors.
REFERENCE_RULE = "1 to 64 characters among A-Z a-z 0-9 _ -"


def _is_reference(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value) is not None


@dataclass(frozen=True)
class Message:
    """What a person sent to the bot."""

    #: What the person wrote (or the title of the button they chose). With a file: its caption, or ``""``.
    text: str = ""
    #: The number of the person, digits only: ``"22890000000"``.
    sender: str = ""
    #: Their first name, as WhatsApp gives it.
    name: str = ""
    #: The ``id`` of the choice they picked (see ``Reply.choices``), or ``None`` when they typed.
    choice: Optional[str] = None
    #: The id of the message, when there is one. ``Reply.text("…").quote(message)`` answers this very message.
    id: Optional[str] = None
    #: The country of the number, two letters (``"TG"``), when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: In ``@bot.on_unknown`` only, why the AI did not answer: ``"unknown"`` (it does not know),
    #: ``"unavailable"``, ``"no_credits"`` or ``"off"``. ``None`` everywhere else.
    reason: Optional[str] = None
    #: Where the message comes from: ``Channel.WHATSAPP``.
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: The file the person sent (a ``Media``), or ``None``. Only for a bot with ``@bot.on_media`` or
    #: ``Bot(…, media=True)``.
    media: Optional[Media] = None
    #: The message the person answers to (``.id``), when they reply to one message in particular. Else ``None``.
    reply_to: Optional[Quoted] = None
    #: The place the person shared (``.latitude``, ``.longitude``), or ``None``.
    location: Optional[Location] = None
    #: Why the file the person sent is not in ``media``: ``MediaRefused.TOO_LARGE`` (more than 16 MB) or
    #: ``MediaRefused.UNAVAILABLE``. ``None`` when there was no file, or when it is there.
    media_refused: Union[MediaRefused, str, None] = None
    #: What the person WROTE when Technas read it as a pick: they typed « changer langue » instead of tapping
    #: « Changer de langue », and ``choice`` is that option, ``text`` its title, as for a tap. ``None`` for a tap and
    #: for any other message. Never for a question asked with ``Reply.choices(…, free_text=True)``.
    choice_typed: Optional[str] = None
    #: Every text of a burst, in order (see ``bot.group_bursts``): the person wrote three bubbles in a row, or
    #: forwarded photos with captions. One text for a message alone, none for a file without a caption.
    texts: Tuple[str, ...] = ()
    #: Every file of a burst, in order (``media`` is the first). Same rule as ``media``: a bot that reads files.
    medias: Tuple[Media, ...] = ()
    #: The group this message was written in (a ``GroupChat``), for a bot with ``bot.group_chats()``: the person
    #: named the bot, answered one of its messages or tapped one of its buttons. ``None`` in a private conversation,
    #: and everywhere but Technas Chat. ``sender`` and ``name`` are then the person who wrote, in that group.
    group: Optional[GroupChat] = None
    #: The Instagram account or the Facebook page that received this message (a ``Receiver``: ``.id``, ``.reference``),
    #: when one bot answers for several. ``None`` on the other channels.
    receiver: Optional[Receiver] = None

    def __post_init__(self) -> None:
        # A message alone: its text and its file, so that ``texts`` and ``medias`` are always the whole message.
        if not self.texts and self.text:
            object.__setattr__(self, "texts", (self.text,))
        if not self.medias and self.media is not None:
            object.__setattr__(self, "medias", (self.media,))

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "Message":
        """The message carried by a ``whatsapp.message``, ``ai.before_reply`` or ``ai.unknown`` event."""
        kind, refused = str(event.get("type") or ""), _optional(event, "media_refused")
        channel = _optional(event, "channel") or (kind[:-len(_MESSAGE_SUFFIX)] if kind.endswith(_MESSAGE_SUFFIX) else "")
        return Message(text=str(event.get("text") or ""), sender=str(event.get("from") or ""),
                       name=str(event.get("name") or ""), choice=_optional(event, "choice"), id=_optional(event, "id"),
                       country=_optional(event, "country"), language=_optional(event, "language"),
                       reason=_optional(event, "reason"),
                       channel=_constant(channel, Channel) if channel else Channel.WHATSAPP,
                       media=Media.from_event(event.get("media")), reply_to=Quoted.from_event(event.get("reply_to")),
                       location=Location.from_event(event.get("location")),
                       media_refused=_constant(refused, MediaRefused) if refused else None,
                       choice_typed=_optional(event, "choice_typed") if _optional(event, "choice") else None,
                       texts=_texts(event), medias=_medias(event),
                       group=GroupChat.from_event(event.get("group")),
                       receiver=Receiver.from_event(event.get("receiver")))


def _texts(event: Mapping[str, Any]) -> Tuple[str, ...]:
    """The texts of a burst (``texts``), or the text of the message alone."""
    texts = event.get("texts")
    return tuple(t for t in texts if isinstance(t, str) and t) if isinstance(texts, list) else ()


def _medias(event: Mapping[str, Any]) -> Tuple[Media, ...]:
    """The files of a burst (``medias``), or the file of the message alone."""
    found = event.get("medias") if isinstance(event.get("medias"), list) else []
    return tuple(m for m in (Media.from_event(x) for x in found) if m is not None)


def _optional(event: Mapping[str, Any], key: str) -> Optional[str]:
    value = event.get(key)
    return str(value) if value not in (None, "") else None


def _count(event: Mapping[str, Any], key: str, default: int = 0) -> int:
    value = event.get(key)
    return int(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default


def _can_show(event: Mapping[str, Any]) -> bool:
    """``can_show`` of an event of a call: true only when Technas says so (an older Technas says nothing)."""
    return event.get("can_show") is True


def _showing(subject: C, can_show: Any, method: str) -> C:
    """The subject of a try, in a call that can show an image or not (``bot.test_call_…(can_show=True)``)."""
    if not isinstance(can_show, bool):
        raise BotError(f"bot.{method}(can_show=…): True for a call that can show an image (a video call on Technas "
                       f"Chat), False otherwise, received {can_show!r}.")
    return dataclasses.replace(subject, can_show=can_show) if can_show else subject     # type: ignore[type-var]


def _call_channel(event: Mapping[str, Any]) -> Union["Channel", str]:
    """Where a call takes place, read from its event: a Technas of before says nothing, and means WhatsApp."""
    return _constant(str(event.get("channel") or Channel.WHATSAPP.value), Channel)


def _test_call_channel(channel: Any, method: str) -> Channel:
    """The channel a call is played on, in a test: where calls take place."""
    given = _plain(channel)
    if given not in (Channel.WHATSAPP.value, Channel.PHONE.value, Channel.TECHNAS_CHAT.value):
        raise BotError(f"{method}(channel={channel!r}): Channel.WHATSAPP (the default), Channel.PHONE (a call on a real "
                       "phone number) or Channel.TECHNAS_CHAT.")
    return Channel(given)


@dataclass(frozen=True)
class CallStreamSend:
    """What your server may SEND into this call, on the stream: ``call.stream.send``.

        call.stream.send.audio      # True: stream.send_audio(pcm) is played as the voice of the assistant
        call.stream.send.video      # True: stream.send_video(jpeg) is shown as its video

    Both are ``False`` for a bot that did not declare it (``bot.call_stream(send_audio=True, send_video=True)``),
    and where Technas does not grant it: ``video`` is granted only in a video call on Technas Chat.
    """

    audio: bool = False
    video: bool = False


class CallStream:
    """The live stream Technas offers when a call is answered: ``call.stream`` in ``@bot.on_call_start``, for a bot
    that declared ``bot.call_stream(…)``.

        @bot.on_call_start
        def greet(call: CallStart, ctx: Context) -> Say:
            if call.stream is not None:                 # give the two to YOUR server, in the body of a request
                httpx.post(MY_SERVER, json={"url": call.stream.url, "secret": call.stream.secret}, timeout=3)
            return Say("Bonjour, je vous écoute.")

    ``url``: where your server opens a WebSocket (``technas.stream.connect(url, secret)`` reads it). ``secret``:
    what it sends as ``Authorization: Bearer <secret>``, never in an address. ``audio``, ``video``: what the
    stream carries for THIS call (``video`` is ``True`` only in a video call on Technas Chat whose caller agreed
    that the bot sees the camera). ``fps``: images a second. ``send``: what your server may send into THIS call
    (``send.audio``, ``send.video``; both ``False`` unless the bot declared ``send_audio`` or ``send_video``). The
    stream lives as long as the call.

    The secret is never shown: ``repr``, ``str`` and ``ctx.log`` write ``***`` in its place, and the object is
    neither JSON nor pickled (give ``stream.url`` and ``stream.secret`` yourself, where you mean to). Read only.
    """

    __slots__ = ("_url", "_secret", "_audio", "_video", "_fps", "_id", "_send", "_link")

    def __init__(self, url: str, secret: str, *, audio: bool = True, video: bool = False, fps: int = STREAM_FPS,
                 id: str = "", send_audio: bool = False, send_video: bool = False) -> None:
        put = object.__setattr__
        put(self, "_url", str(url))
        put(self, "_secret", str(secret))
        put(self, "_audio", audio is True)
        put(self, "_video", video is True)
        put(self, "_fps", fps if isinstance(fps, int) and not isinstance(fps, bool) and fps > 0 else STREAM_FPS)
        put(self, "_id", str(id or ""))
        put(self, "_send", CallStreamSend(audio=send_audio is True, video=send_video is True))
        put(self, "_link", None)

    def __setattr__(self, name: str, value: Any) -> None:
        raise AttributeError("A CallStream is read only.")

    @property
    def url(self) -> str:
        """Where your server opens the WebSocket: ``wss://bot.technas.fr/fonctions/flux/…``."""
        return self._url

    @property
    def secret(self) -> str:
        """What your server sends as ``Authorization: Bearer <secret>``. Never log it, never put it in an address."""
        return self._secret

    @property
    def audio(self) -> bool:
        """True when the stream carries the sound of the caller."""
        return self._audio

    @property
    def video(self) -> bool:
        """True when the stream carries the images of the camera, for this call."""
        return self._video

    @property
    def fps(self) -> int:
        """Images a second, when ``video`` is true."""
        return self._fps

    @property
    def send(self) -> CallStreamSend:
        """What your server may send into this call: ``send.audio``, ``send.video``. Both ``False`` when the event
        says nothing of it."""
        return self._send

    @property
    def id(self) -> str:
        """The public name of the stream, the last part of ``url``. Not a secret."""
        return self._id

    def close(self) -> None:
        """No stream for this call: nobody will be able to read it, and the caller is not told of one. The call goes
        on. During the call, the same gesture is ``turn.stream.close()``."""
        if self._link is None:
            raise BotError("stream.close() works in a handler of the bot, while it answers the event.")
        self._link.close()

    @staticmethod
    def from_event(raw: Any) -> Optional["CallStream"]:
        """The ``stream`` of a ``call.start`` event, or ``None`` when the event offers none."""
        if not isinstance(raw, Mapping) or not all(isinstance(raw.get(key), str) and raw.get(key)
                                                   for key in ("url", "secret")):
            return None
        send = raw.get("send") if isinstance(raw.get("send"), Mapping) else {}      # absent: nothing may be sent
        return CallStream(raw["url"], raw["secret"], audio=raw.get("audio") is True, video=raw.get("video") is True,
                          fps=cast(int, raw.get("images_par_s")), id=raw["id"] if isinstance(raw.get("id"), str) else "",
                          send_audio=send.get("audio") is True, send_video=send.get("video") is True)

    def to_event(self) -> Dict[str, Any]:
        """The ``stream`` of a ``call.start`` event, as Technas sends it. It holds the secret: for an event you
        build for a try, never for a log."""
        event: Dict[str, Any] = {"id": self._id, "url": self._url, "secret": self._secret, "audio": self._audio,
                                 "video": self._video, "images_par_s": self._fps}
        if self._send.audio or self._send.video:        # as Technas: no "send" for a stream that takes nothing
            event["send"] = {"audio": self._send.audio, "video": self._send.video}
        return event

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, CallStream) and other.to_event() == self.to_event()

    def __hash__(self) -> int:
        return hash((self._url, self._id))

    def __repr__(self) -> str:
        send = (f", send_audio={self._send.audio!r}, send_video={self._send.video!r}"
                if self._send.audio or self._send.video else "")
        return (f"CallStream(url={self._url!r}, secret='***', audio={self._audio!r}, video={self._video!r}, "
                f"fps={self._fps!r}{send})")

    def __copy__(self) -> "CallStream":
        return self

    def __deepcopy__(self, memo: Any) -> "CallStream":
        return self

    def __reduce__(self) -> Any:
        raise TypeError("A CallStream is not pickled: it holds a secret. Give stream.url and stream.secret yourself.")


class CallStreamLink:
    """The live stream of the call an event belongs to: ``turn.stream``, ``change.stream``… in a bot that declared
    ``bot.call_stream(…)``. It holds neither the address nor the secret: those come once, in ``@bot.on_call_start``.

        @bot.on_call_speech
        def answer(turn: CallTurn, ctx: Context) -> Say:
            if turn.stream is not None and "arrête d'écouter" in turn.text:
                turn.stream.close()                     # your server is disconnected; the call goes on
                return Say("C'est fait, votre appel n'est plus transmis.")
    """

    __slots__ = ("_context",)

    def __init__(self, context: "Context") -> None:
        self._context = context

    def close(self) -> None:
        """End the stream, once this handler returns: your server is disconnected (``stream.closed_by_bot``), the
        caller hears that the call is no longer sent out, and nobody can read it again in this call."""
        self._context._stream_closed = True

    def __repr__(self) -> str:
        return "CallStreamLink()"


#: Where the stream of a call played on this machine points: nothing listens there.
LOCAL_STREAM_URL = "wss://example.com/technas/streams/"


def _local_stream(declared: Mapping[str, Any]) -> Dict[str, Any]:
    """The stream Technas would offer for a bot that declares ``declared`` (its ``flux``), for a run on this
    machine: on example.com, never served. ``technas run . --call-stream`` serves a real one here."""
    import secrets as _random      # here: the file imports the same few modules at the top, wherever it runs

    ident = _random.token_urlsafe(32)
    fps = declared.get("images_par_s")
    offered: Dict[str, Any] = {
        "id": ident, "url": LOCAL_STREAM_URL + ident, "secret": _random.token_urlsafe(32),
        "audio": declared.get("audio", True) is True, "video": declared.get("video") is True,
        "images_par_s": fps if isinstance(fps, int) and not isinstance(fps, bool) else STREAM_FPS}
    incoming = declared.get("entrant")
    if isinstance(incoming, Mapping):                   # as Technas: "send" only for a bot that declares it
        offered["send"] = {"audio": incoming.get("audio") is True, "video": incoming.get("video") is True}
    return offered


@dataclass(frozen=True)
class Participant:
    """A person in the call of a group, on Technas Chat: ``call.participants``, ``call.speaker``.

        @bot.on_call_speech
        def answer(turn: CallTurn, ctx: Context) -> Say:
            speaker: Optional[Participant] = turn.speaker
            if speaker is None:
                return Say("Bonjour.")                      # a call with one person, as before
            following: Optional[Participant] = turn.next_participant()
            if following is None:
                return Say(f"Merci {speaker.name}.")
            return Say(f"Merci {speaker.name}. À toi, {following.name}.").listen_to(following)

    Technas says who is there and who spoke: the code never does. The bot hears ONE person at a time, the one it
    listens to; the keys of everyone always reach ``@bot.on_call_keys``.
    """

    #: The id of the person on Technas Chat, the same in every call and every message: ``"tc-3f2a9c1e-…"``.
    id: str = "tc-00000000-0000-4000-8000-000000000001"
    #: The name the person shows, ``""`` when Technas does not say it.
    name: str = ""
    #: ``True`` when the person agreed to show their camera to the bot in this call.
    camera: bool = False
    #: In ``CallEnd`` only: how many turns (speech or keys) were theirs in this call. ``0`` before the end.
    turns: int = 0

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.startswith(_PERSON_PREFIX) or len(self.id) <= len(_PERSON_PREFIX):
            raise BotError(f"Participant(id=…): the id of a person on Technas Chat starts with {_PERSON_PREFIX!r}, "
                           f"e.g. \"tc-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c\", received {self.id!r}.")
        if not isinstance(self.name, str):
            raise BotError(f"Participant(name=…): a str, received {self.name!r}.")
        if not isinstance(self.camera, bool):
            raise BotError(f"Participant(camera=…): True or False, received {self.camera!r}.")
        if isinstance(self.turns, bool) or not isinstance(self.turns, int) or self.turns < 0:
            raise BotError(f"Participant(turns=…): a whole number, 0 at least, received {self.turns!r}.")

    @staticmethod
    def from_event(raw: Any) -> Optional["Participant"]:
        """The person carried by a call event, or ``None``. Only what Technas wrote is read."""
        if not isinstance(raw, Mapping):
            return None
        found, turns = raw.get("id"), raw.get("turns")
        if not isinstance(found, str) or not found.startswith(_PERSON_PREFIX) or len(found) <= len(_PERSON_PREFIX):
            return None
        return Participant(id=found, name=str(raw.get("name") or ""), camera=raw.get("camera") is True,
                           turns=turns if isinstance(turns, int) and not isinstance(turns, bool) and turns >= 0 else 0)


@dataclass(frozen=True)
class CallGroup:
    """The group whose call the bot was invited to, on Technas Chat: ``call.group``. ``None`` in a call with one
    person, and on every other channel.

        bot.group_calls()                                   # once: an admin may invite this bot to a group call

        @bot.on_call_start
        def greet(call: CallStart, ctx: Context) -> Say:
            group: Optional[CallGroup] = call.group
            if group is None:
                return Say("Bonjour !")
            return Say(f"Bonjour « {group.name} », je vous écoute un par un.")
    """

    #: The id of the group, the same as ``message.group.id``: ``"tcg-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"``.
    id: str = "tcg-00000000-0000-4000-8000-000000000001"
    #: The name the group gave itself, ``""`` when it has none.
    name: str = ""
    #: How many people are in the group, the bot aside (those in the call are ``call.participants``).
    size: int = MIN_GROUP_SIZE

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.startswith(_GROUP_PREFIX) or len(self.id) <= len(_GROUP_PREFIX):
            raise BotError(f"CallGroup(id=…): the id of a group starts with {_GROUP_PREFIX!r}, received {self.id!r}.")
        if not isinstance(self.name, str) or len(self.name) > MAX_GROUP_NAME:
            raise BotError(f"CallGroup(name=…): a str of {MAX_GROUP_NAME} characters at most.")
        if isinstance(self.size, bool) or not isinstance(self.size, int) or self.size < MIN_GROUP_SIZE:
            raise BotError(f"CallGroup(size=…): how many people are in the group, {MIN_GROUP_SIZE} at least, "
                           f"received {self.size!r}.")

    @staticmethod
    def from_event(raw: Any) -> Optional["CallGroup"]:
        """The group carried by a call event (``call_group``), or ``None`` (one person, another channel, an older
        Technas). Only what Technas wrote is read."""
        if not isinstance(raw, Mapping):
            return None
        found, size = raw.get("id"), raw.get("size")
        if not isinstance(found, str) or not found.startswith(_GROUP_PREFIX) or len(found) <= len(_GROUP_PREFIX):
            return None
        return CallGroup(id=found, name=str(raw.get("name") or "")[:MAX_GROUP_NAME],
                         size=size if isinstance(size, int) and not isinstance(size, bool) and size >= MIN_GROUP_SIZE
                         else MIN_GROUP_SIZE)


def _call_participants(event: Mapping[str, Any]) -> Tuple[Participant, ...]:
    """``participants`` of a call event: nobody outside the call of a group."""
    if CallGroup.from_event(event.get("call_group")) is None:
        return ()
    said = event.get("participants")
    return tuple(p for p in (Participant.from_event(raw) for raw in (said if isinstance(said, list) else [])) if p)


def _call_speaker(event: Mapping[str, Any]) -> Optional[Participant]:
    return Participant.from_event(event.get("speaker")) if _call_participants(event) else None


def _next_participant(participants: Tuple[Participant, ...], speaker: Optional[Participant]) -> Optional[Participant]:
    """Who comes after ``speaker`` in ``participants``, back to the first after the last. ``None`` when there is
    nobody else (one person, or no group)."""
    others = [p for p in participants if speaker is None or p.id != speaker.id]
    if not others or (speaker is None and len(participants) < 2):
        return None
    if speaker is None:
        return participants[0]
    ids = [p.id for p in participants]
    if speaker.id not in ids:
        return others[0]
    return participants[(ids.index(speaker.id) + 1) % len(participants)]


@dataclass(frozen=True)
class CallStart:
    """A person calls the number of the bot: what ``@bot.on_call_start`` receives.

        call.channel is Channel.PHONE        # a call on a real phone number (Channel.WHATSAPP, Channel.TECHNAS_CHAT)

    On ``Channel.PHONE``, ``sender`` is the number of the caller, digits only, or ``"tel-anonyme-…"`` (then a
    fingerprint) when the caller hides their number; nothing can be WRITTEN to the person during the call (no text,
    link or file), and Technas itself says that an automatic assistant is speaking, after your greeting.

        call.stream                          # the live stream of the call (bot.call_stream(…)), or None
    """

    #: The call, an opaque text of 10 characters: the same in every event of this call.
    id: str = ""
    #: The number of the caller, digits only.
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: Where the call takes place: ``Channel.WHATSAPP`` (a WhatsApp call, and what an older Technas means when it
    #: says nothing), ``Channel.PHONE`` (a real phone number) or ``Channel.TECHNAS_CHAT`` (a call in Technas Chat).
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: The live stream of this call (``CallStream``: ``url``, ``secret``, ``audio``, ``video``, ``fps``, ``send``), for a bot
    #: that declared ``bot.call_stream(…)``: give ``url`` and ``secret`` to your server. ``None`` otherwise.
    stream: Optional[CallStream] = None
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The group whose call this is (a ``CallGroup``), for a bot with ``bot.group_calls()`` invited by an admin of
    #: the group. ``None`` in a call with one person, and on every channel but Technas Chat.
    group: Optional[CallGroup] = None
    #: The people in the call right now (``Participant``), the bot aside. Empty outside the call of a group.
    participants: Tuple[Participant, ...] = ()

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallStart":
        return CallStart(id=str(event.get("call") or ""), sender=str(event.get("from") or ""),
                         country=_optional(event, "country"), language=_optional(event, "language"),
                         channel=_call_channel(event), stream=CallStream.from_event(event.get("stream")),
                         can_show=_can_show(event), group=CallGroup.from_event(event.get("call_group")),
                         participants=_call_participants(event))


@dataclass(frozen=True)
class CallUsage:
    """What the voice of a call has used SO FAR: the tokens the AI gateway bills, by kind (``audio_out``,
    ``text_in``…), and the model. In ``CallTurn``, ``CallKeys`` (from voice 0.3.13) and ``CallEnd``: the difference
    between two events is what the part of the call between them cost (reading a menu, an activity).

        before = entry.usage.total if entry.usage else 0
    """

    #: Tokens by kind, as the gateway counts them.
    tokens: Mapping[str, int] = field(default_factory=dict)
    #: The model of the voice, when it is said.
    model: str = ""

    @property
    def total(self) -> int:
        """All the tokens, every kind."""
        return sum(self.tokens.values())

    @staticmethod
    def from_event(raw: Any) -> Optional["CallUsage"]:
        if not isinstance(raw, Mapping) or not isinstance(raw.get("tokens", raw.get("jetons")), Mapping):
            return None
        tokens = {str(kind): count for kind, count in raw.get("tokens", raw.get("jetons")).items()
                  if isinstance(count, int) and not isinstance(count, bool) and count >= 0}
        if not tokens:
            return None
        return CallUsage(tokens=tokens, model=str(raw.get("model") or raw.get("modele") or ""))


@dataclass(frozen=True)
class CallTurn:
    """What the caller just said: what ``@bot.on_call_speech`` receives."""

    #: What the person said, as the voice heard it (1,000 characters at most).
    text: str = ""
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of speech, from 1.
    turn: int = 1
    #: Seconds since the call started.
    elapsed: int = 0
    #: The number of the caller, digits only.
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: Where the call takes place: ``Channel.WHATSAPP`` (a WhatsApp call, and what an older Technas means when it
    #: says nothing), ``Channel.PHONE`` (a real phone number) or ``Channel.TECHNAS_CHAT`` (a call in Technas Chat).
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``; ``None`` for a bot without ``bot.call_stream(…)``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)
    #: The group whose call this is (a ``CallGroup``), for a bot with ``bot.group_calls()`` invited by an admin of
    #: the group. ``None`` in a call with one person, and on every channel but Technas Chat.
    group: Optional[CallGroup] = None
    #: The people in the call right now (``Participant``), the bot aside. Empty outside the call of a group.
    participants: Tuple[Participant, ...] = ()
    #: Who just spoke or typed (a ``Participant``), said by Technas. ``None`` outside the call of a group.
    speaker: Optional[Participant] = None

    def next_participant(self) -> Optional[Participant]:
        """Who comes after ``speaker`` among ``participants``, back to the first after the last: to go round the
        group, ``Say("À toi.").listen_to(turn.next_participant())``. ``None`` when nobody else is in the call."""
        return _next_participant(self.participants, self.speaker)

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallTurn":
        return CallTurn(text=str(event.get("text") or ""), id=str(event.get("call") or ""),
                        turn=_count(event, "turn", 1), elapsed=_count(event, "elapsed"),
                        sender=str(event.get("from") or ""), country=_optional(event, "country"),
                        language=_optional(event, "language"), usage=CallUsage.from_event(event.get("usage")),
                        channel=_call_channel(event), can_show=_can_show(event),
                        group=CallGroup.from_event(event.get("call_group")),
                        participants=_call_participants(event), speaker=_call_speaker(event))


@dataclass(frozen=True)
class CallKeys:
    """The keys the caller typed on the keypad during a call: what ``@bot.on_call_keys`` receives.

        entry.keys == "1234"                    # the keys, in order, without the # that ended the entry
        entry.end is KeysEnd.TERMINATOR         # the caller typed #; or KeysEnd.TIMEOUT, KeysEnd.MAX
        entry.digits == "1234"                  # the digits only, without * and #

    A key may be a code or the number of a card: never log ``keys``, log ``len(entry.keys)``.
    """

    #: The keys typed, in order, among ``0-9``, ``*`` and ``#`` (32 at most). The ``#`` that ends the entry
    #: is not there: a ``#`` alone gives ``""``.
    keys: str = ""
    #: How the entry ended: ``KeysEnd.TERMINATOR`` (``#``), ``KeysEnd.TIMEOUT`` (3 seconds without a key) or
    #: ``KeysEnd.MAX`` (32 keys).
    end: Union[KeysEnd, str] = KeysEnd.TIMEOUT
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of the call, from 1: counted with the turns of speech (a turn of speech or an entry is one turn).
    turn: int = 1
    #: Seconds since the call started.
    elapsed: int = 0
    #: The number of the caller, digits only.
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: True when the caller SAID a choice of a ``Menu`` instead of pressing its key: ``keys`` is that key.
    spoken: bool = False
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: True when NOBODY answered a ``Menu(…, silence=4, default="1")``: ``keys`` is that default choice.
    silent: bool = False
    #: Where the call takes place: ``Channel.WHATSAPP`` (a WhatsApp call, and what an older Technas means when it
    #: says nothing), ``Channel.PHONE`` (a real phone number) or ``Channel.TECHNAS_CHAT`` (a call in Technas Chat).
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``; ``None`` for a bot without ``bot.call_stream(…)``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)

    @property
    def digits(self) -> str:
        """The digits typed, without ``*`` and ``#``: ``"12*3"`` gives ``"123"``."""
        return "".join(key for key in self.keys if key.isdigit())

    #: The group whose call this is (a ``CallGroup``), for a bot with ``bot.group_calls()`` invited by an admin of
    #: the group. ``None`` in a call with one person, and on every channel but Technas Chat.
    group: Optional[CallGroup] = None
    #: The people in the call right now (``Participant``), the bot aside. Empty outside the call of a group.
    participants: Tuple[Participant, ...] = ()
    #: Who just spoke or typed (a ``Participant``), said by Technas. ``None`` outside the call of a group.
    speaker: Optional[Participant] = None

    def next_participant(self) -> Optional[Participant]:
        """Who comes after ``speaker`` among ``participants``, back to the first after the last: to go round the
        group, ``Say("À toi.").listen_to(turn.next_participant())``. ``None`` when nobody else is in the call."""
        return _next_participant(self.participants, self.speaker)

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallKeys":
        # A voice of before does not say how the entry ended: what it does is end it after a silence.
        return CallKeys(keys=str(event.get("keys") or ""), end=_constant(event.get("end") or KeysEnd.TIMEOUT.value, KeysEnd),
                        id=str(event.get("call") or ""), turn=_count(event, "turn", 1), elapsed=_count(event, "elapsed"),
                        sender=str(event.get("from") or ""), country=_optional(event, "country"),
                        language=_optional(event, "language"), spoken=event.get("spoken") is True,
                        usage=CallUsage.from_event(event.get("usage")), silent=event.get("silent") is True,
                        channel=_call_channel(event), can_show=_can_show(event),
                        group=CallGroup.from_event(event.get("call_group")),
                        participants=_call_participants(event), speaker=_call_speaker(event))


def _jpeg_size(data: bytes) -> Tuple[int, int]:
    """(width, height) of a JPEG, read in its header; ``(0, 0)`` when it does not say."""
    at = 2
    while data[:2] == _JPEG_START and at + 9 <= len(data) and data[at] == 0xFF:
        marker, length = data[at + 1], int.from_bytes(data[at + 2:at + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):       # a start of frame: it holds the size
            return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        if length < 2:
            break
        at += 2 + length
    return 0, 0


def _seconds(event: Mapping[str, Any], key: str) -> float:
    value = event.get(key)
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else 0.0


@dataclass(frozen=True, repr=False)
class CallVideo:
    """An image of the camera of the caller, during a video call: what ``@bot.on_call_video`` receives.

        image.data                              # the bytes of the JPEG: Image.open(io.BytesIO(image.data))
        image.width, image.height               # its size, in pixels
        image.at                                # seconds since the call started: 12.4

    The image is personal data: read it, decide, and let it go. Never log it, never keep it in ``ctx.state``;
    ``repr(image)`` and ``str(image)`` never show it.
    """

    #: The image, as the bytes of a JPEG. ``b""`` when Technas sent none that could be read.
    data: bytes = b""
    #: Its MIME type: ``"image/jpeg"``.
    mime: str = _JPEG_MIME
    #: Its width and its height, in pixels.
    width: int = 0
    height: int = 0
    #: Seconds since the call started when the image was taken: ``12.4``.
    at: float = 0.0
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of the call the image was taken in, from 1.
    turn: int = 1
    #: Seconds since the call started, whole.
    elapsed: int = 0
    #: The caller: a number, digits only, or the id of the person on Technas Chat (``tc-…``).
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``; ``None`` for a bot without ``bot.call_stream(…)``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)

    def __repr__(self) -> str:  # never the image: it shows a person
        return (f"CallVideo(data=<{len(self.data):,} bytes hidden>, mime={self.mime!r}, width={self.width!r}, "
                f"height={self.height!r}, at={self.at!r}, id={self.id!r}, turn={self.turn!r}, elapsed={self.elapsed!r}, "
                f"sender={self.sender!r}, country={self.country!r}, language={self.language!r}, usage={self.usage!r})")

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallVideo":
        raw = event.get("image")
        image: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
        try:
            data = base64.b64decode(image.get("data") or "", validate=True) if isinstance(image.get("data"), str) else b""
        except ValueError:                      # not base64: an image that cannot be read is no image
            data = b""
        return CallVideo(data=data, mime=str(image.get("mime") or _JPEG_MIME), width=_count(image, "width"),
                         height=_count(image, "height"), at=_seconds(event, "at"), id=str(event.get("call") or ""),
                         turn=_count(event, "turn", 1), elapsed=_count(event, "elapsed"),
                         sender=str(event.get("from") or ""), country=_optional(event, "country"),
                         language=_optional(event, "language"), usage=CallUsage.from_event(event.get("usage")),
                         can_show=_can_show(event))

    def to_event(self) -> Dict[str, Any]:
        """The ``image`` of a ``call.video`` event, as Technas sends it."""
        return {"data": base64.b64encode(self.data).decode("ascii"), "mime": self.mime, "width": self.width,
                "height": self.height}


def _frame(image: Any, *, at: Any = 0.0, width: Optional[int] = None, height: Optional[int] = None, turn: int = 1,
           elapsed: Optional[int] = None, sender: str = "", country: Optional[str] = None, call: str = "essai",
           language: Optional[str] = None, refuse: Callable[[str], Exception], example: str) -> CallVideo:
    """The image a try plays: the bytes of a JPEG, or the path of one. ``refuse`` builds the error of the caller."""
    data = image
    if isinstance(image, (str, os.PathLike)):
        try:
            with open(image, "rb") as file:
                data = file.read()
        except OSError:
            raise refuse(f"{os.fspath(image)} is not a file of this machine: give the bytes of a JPEG or the path "
                         f"of one, e.g. {example}.") from None
    if not isinstance(data, (bytes, bytearray)) or bytes(data[:2]) != _JPEG_START:
        raise refuse(f"An image of the camera is a JPEG: give its bytes or the path of a .jpg file, e.g. {example}.")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
        raise refuse(f"at={at!r}: the seconds since the call started when the image was taken, 0 or more, e.g. at=12.5.")
    found = _jpeg_size(bytes(data))
    for name, given in (("width", width), ("height", height)):
        if given is not None and (isinstance(given, bool) or not isinstance(given, int) or given < 1):
            raise refuse(f"{name}={given!r}: the {name} of the image in pixels, a whole number from 1.")
    return CallVideo(data=bytes(data), width=found[0] if width is None else width,
                     height=found[1] if height is None else height, at=float(at), id=call, turn=turn,
                     elapsed=int(at) if elapsed is None else elapsed, sender=sender, country=country, language=language)


@dataclass(frozen=True)
class CallCamera:
    """The caller turned the camera off, or back on, during a video call: what ``@bot.on_call_camera`` receives.

        camera.on                               # True: the camera is back on; False: the caller turned it off
        camera.at                               # seconds since the call started: 12.4
    """

    #: ``True`` when the camera is on again, ``False`` when the caller turned it off.
    on: bool = False
    #: Seconds since the call started when the camera changed: ``12.4``.
    at: float = 0.0
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of the call the camera changed in, from 1.
    turn: int = 1
    #: Seconds since the call started, whole.
    elapsed: int = 0
    #: The caller: a number, digits only, or the id of the person on Technas Chat (``tc-…``).
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``; ``None`` for a bot without ``bot.call_stream(…)``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallCamera":
        raw = event.get("camera")
        camera: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
        return CallCamera(on=camera.get("on") is True, at=_seconds(event, "at"), id=str(event.get("call") or ""),
                          turn=_count(event, "turn", 1), elapsed=_count(event, "elapsed"),
                          sender=str(event.get("from") or ""), country=_optional(event, "country"),
                          language=_optional(event, "language"), usage=CallUsage.from_event(event.get("usage")),
                         can_show=_can_show(event))

    def to_event(self) -> Dict[str, Any]:
        """The ``camera`` of a ``call.camera`` event, as Technas sends it."""
        return {"on": self.on}


def _camera_change(on: Any, *, at: Any = 0.0, turn: int = 1, elapsed: Optional[int] = None, sender: str = "",
                   country: Optional[str] = None, call: str = "essai", language: Optional[str] = None,
                   refuse: Callable[[str], Exception], example: str) -> CallCamera:
    """The change of camera a try plays. ``refuse`` builds the error of the caller."""
    if not isinstance(on, bool):
        raise refuse(f"on={on!r}: True when the caller turns the camera back on, False when they turn it off, "
                     f"e.g. {example}.")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
        raise refuse(f"at={at!r}: the seconds since the call started when the camera changed, 0 or more, e.g. at=12.5.")
    return CallCamera(on=on, at=float(at), id=call, turn=turn, elapsed=int(at) if elapsed is None else elapsed,
                      sender=sender, country=country, language=language)


@dataclass(frozen=True)
class CallMicrophone:
    """The caller muted the microphone, or opened it again, during a call: what ``@bot.on_call_microphone`` receives.

        microphone.on                               # True: the microphone is open again; False: the caller muted it
        microphone.at                               # seconds since the call started: 12.4
    """

    #: ``True`` when the microphone is open again, ``False`` when the caller muted it.
    on: bool = False
    #: Seconds since the call started when the microphone changed: ``12.4``.
    at: float = 0.0
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of the call the microphone changed in, from 1.
    turn: int = 1
    #: Seconds since the call started, whole.
    elapsed: int = 0
    #: The caller: a number, digits only, or the id of the person on Technas Chat (``tc-…``).
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``; ``None`` for a bot without ``bot.call_stream(…)``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallMicrophone":
        raw = event.get("microphone")
        microphone: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
        return CallMicrophone(on=microphone.get("on") is True, at=_seconds(event, "at"), id=str(event.get("call") or ""),
                          turn=_count(event, "turn", 1), elapsed=_count(event, "elapsed"),
                          sender=str(event.get("from") or ""), country=_optional(event, "country"),
                          language=_optional(event, "language"), usage=CallUsage.from_event(event.get("usage")),
                         can_show=_can_show(event))

    def to_event(self) -> Dict[str, Any]:
        """The ``microphone`` of a ``call.microphone`` event, as Technas sends it."""
        return {"on": self.on}


def _microphone_change(on: Any, *, at: Any = 0.0, turn: int = 1, elapsed: Optional[int] = None, sender: str = "",
                   country: Optional[str] = None, call: str = "essai", language: Optional[str] = None,
                   refuse: Callable[[str], Exception], example: str) -> CallMicrophone:
    """The change of microphone a try plays. ``refuse`` builds the error of the caller."""
    if not isinstance(on, bool):
        raise refuse(f"on={on!r}: True when the caller opens the microphone again, False when they mute it, "
                     f"e.g. {example}.")
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
        raise refuse(f"at={at!r}: the seconds since the call started when the microphone changed, 0 or more, e.g. at=12.5.")
    return CallMicrophone(on=on, at=float(at), id=call, turn=turn, elapsed=int(at) if elapsed is None else elapsed,
                      sender=sender, country=country, language=language)


@dataclass(frozen=True)
class CallInterrupted:
    """The caller cut the assistant off during a call: what ``@bot.on_call_interrupted`` receives.

        interrupted.at                              # seconds since the call started: 12.4

    It is a moment, not a state: it carries when it happened, and nothing else.
    """

    #: Seconds since the call started when the caller cut the assistant off: ``12.4``.
    at: float = 0.0
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of the call the assistant was cut off in, from 1.
    turn: int = 1
    #: Seconds since the call started, whole.
    elapsed: int = 0
    #: The caller: a number, digits only, or the id of the person on Technas Chat (``tc-…``).
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: ``True`` when this call can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``; ``None`` for a bot without ``bot.call_stream(…)``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallInterrupted":
        return CallInterrupted(at=_seconds(event, "at"), id=str(event.get("call") or ""),
                               turn=_count(event, "turn", 1), elapsed=_count(event, "elapsed"),
                               sender=str(event.get("from") or ""), country=_optional(event, "country"),
                               language=_optional(event, "language"), usage=CallUsage.from_event(event.get("usage")),
                         can_show=_can_show(event))


def _interruption(*, at: Any = 0.0, turn: int = 1, elapsed: Optional[int] = None, sender: str = "",
                  country: Optional[str] = None, call: str = "essai", language: Optional[str] = None,
                  refuse: Callable[[str], Exception]) -> CallInterrupted:
    """The moment a try plays, when the caller cuts the assistant off. ``refuse`` builds the error of the caller."""
    if isinstance(at, bool) or not isinstance(at, (int, float)) or at < 0:
        raise refuse(f"at={at!r}: the seconds since the call started when the caller cut the assistant off, 0 or "
                     "more, e.g. at=12.5.")
    return CallInterrupted(at=float(at), id=call, turn=turn, elapsed=int(at) if elapsed is None else elapsed,
                           sender=sender, country=country, language=language)


@dataclass(frozen=True)
class Line:
    """One line of the transcript of a call."""

    #: ``"caller"`` or ``"bot"``.
    who: str
    #: What was said (300 characters at most).
    text: str = ""


@dataclass(frozen=True)
class CallStreamChange:
    """What becomes of the live stream of a call: what ``@bot.on_call_stream`` receives.

        change.state == CallStreamState.CONNECTED       # your server reads the call
        change.reason, change.duration                  # once it left: why, and how many seconds it read
        change.stream.close()                           # end it yourself
    """

    #: ``CallStreamState.CONNECTED``, ``DISCONNECTED``, ``REFUSED`` or ``STOPPED``. A word this version does not know
    #: arrives as it is.
    state: Union[CallStreamState, str] = CallStreamState.CONNECTED
    #: Why it is no longer read (``CallStreamEnd``); ``None`` for ``CONNECTED`` and ``REFUSED``.
    reason: Union[CallStreamEnd, str, None] = None
    #: How long your server read, in seconds; ``None`` for ``CONNECTED`` and ``REFUSED``.
    duration: Optional[int] = None
    #: ``True`` when your server came back after a cut. The caller, already told, does not hear it again.
    resumed: bool = False
    #: The call: the same ``id`` as in ``CallStart`` and ``CallEnd``.
    id: str = ""
    #: The turn of the call it happened in.
    turn: int = 0
    #: Seconds since the call started, whole.
    elapsed: int = 0
    #: The caller: a number, digits only, or the id of the person on Technas Chat (``tc-…``).
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: What the voice of the call has used so far, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: ``True`` when this call can show an image (``Say(…).show(url)``).
    can_show: bool = False
    #: The live stream of this call, to end it with ``stream.close()``.
    stream: Optional[CallStreamLink] = field(default=None, compare=False)

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallStreamChange":
        raw = event.get("stream")
        change: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
        lasted = change.get("duration")
        return CallStreamChange(
            state=_constant(str(change.get("state") or ""), CallStreamState),
            reason=_constant(change["reason"], CallStreamEnd) if isinstance(change.get("reason"), str) else None,
            duration=lasted if isinstance(lasted, int) and not isinstance(lasted, bool) and lasted >= 0 else None,
            resumed=change.get("resumed") is True, id=str(event.get("call") or ""), turn=_count(event, "turn"),
            elapsed=_count(event, "elapsed"), sender=str(event.get("from") or ""),
            country=_optional(event, "country"), language=_optional(event, "language"),
            usage=CallUsage.from_event(event.get("usage")), can_show=_can_show(event))

    def to_event(self) -> Dict[str, Any]:
        """The ``stream`` of a ``call.stream_state`` event, as Technas sends it."""
        wire: Dict[str, Any] = {"state": _plain(self.state)}
        if self.state == CallStreamState.CONNECTED:
            wire["resumed"] = self.resumed
        if self.reason is not None:
            wire["reason"] = _plain(self.reason)
        if self.duration is not None:
            wire["duration"] = self.duration
        return wire


def _stream_change(state: Any, *, reason: Any = None, duration: Optional[int] = None, resumed: bool = False,
                   turn: int = 1, elapsed: int = 0, sender: str = "", country: Optional[str] = None,
                   call: str = "essai", language: Optional[str] = None,
                   refuse: Callable[[str], Exception]) -> CallStreamChange:
    """The change of the stream a try plays. ``refuse`` builds the error of the caller."""
    states, reasons = [c.value for c in CallStreamState], [c.value for c in CallStreamEnd]
    state, reason = _plain(state), _plain(reason)
    if state not in states:
        raise refuse(f"state={state!r}: one of {', '.join(states)}, e.g. CallStreamState.CONNECTED.")
    over = state in ("disconnected", "stopped")
    if not over and (reason is not None or duration is not None):
        raise refuse(f"reason and duration go with disconnected and stopped, not with {state}.")
    if over:
        reason = reason or ("stopped" if state == "stopped" else "closed")
        duration = 0 if duration is None else duration
    if reason is not None and reason not in reasons:
        raise refuse(f"reason={reason!r}: one of {', '.join(reasons)}, e.g. CallStreamEnd.LOST.")
    if duration is not None and (isinstance(duration, bool) or not isinstance(duration, int) or duration < 0):
        raise refuse(f"duration={duration!r}: how many seconds your server read, a whole number, 0 or more.")
    return CallStreamChange(state=_constant(state, CallStreamState),
                            reason=None if reason is None else _constant(reason, CallStreamEnd), duration=duration,
                            resumed=resumed is True and state == "connected", id=call, turn=turn, elapsed=elapsed,
                            sender=sender, country=country, language=language)


@dataclass(frozen=True)
class CallEnd:
    """The call is over: what ``@bot.on_call_end`` receives."""

    #: The call: the same ``id`` as in ``CallStart``.
    id: str = ""
    #: ``"hangup"`` (the caller hung up), ``"silence"`` (nobody spoke for a long time), ``"bot"``
    #: (``Say(…).hangup()``), ``"handoff"`` (``Say(…).handoff()``), ``"limit"`` (the longest call) or ``"error"``.
    reason: str = "hangup"
    #: Seconds the call lasted.
    duration: int = 0
    #: Turns of speech.
    turns: int = 0
    #: The last 40 lines of the call, oldest first.
    transcript: Tuple[Line, ...] = ()
    #: The number of the caller, digits only.
    sender: str = ""
    #: What the voice of the call used, or None when Technas does not say it.
    usage: Optional[CallUsage] = None
    #: Where the call takes place: ``Channel.WHATSAPP`` (a WhatsApp call, and what an older Technas means when it
    #: says nothing), ``Channel.PHONE`` (a real phone number) or ``Channel.TECHNAS_CHAT`` (a call in Technas Chat).
    channel: Union[Channel, str] = Channel.WHATSAPP

    def __post_init__(self) -> None:
        object.__setattr__(self, "transcript", tuple(self.transcript))

    #: The group whose call this is (a ``CallGroup``), for a bot with ``bot.group_calls()`` invited by an admin of
    #: the group. ``None`` in a call with one person, and on every channel but Technas Chat.
    group: Optional[CallGroup] = None
    #: The people still in the call at its end (``Participant``), each with their ``turns``. Empty outside the call of a group.
    participants: Tuple[Participant, ...] = ()

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallEnd":
        said = event.get("transcript")
        lines = tuple(Line(str(line.get("who") or ""), str(line.get("text") or ""))
                      for line in (said if isinstance(said, list) else []) if isinstance(line, Mapping))
        return CallEnd(id=str(event.get("call") or ""), reason=str(event.get("reason") or "hangup"),
                       duration=_count(event, "duration"), turns=_count(event, "turns"), transcript=lines,
                       sender=str(event.get("from") or ""), usage=CallUsage.from_event(event.get("usage")),
                       channel=_call_channel(event), group=CallGroup.from_event(event.get("call_group")),
                       participants=_call_participants(event))


@dataclass(frozen=True)
class AiReply:
    """What the Technas AI is about to send: what ``@bot.after_reply`` receives."""

    #: The answer of the AI.
    text: str = ""
    #: What the person asked.
    question: str = ""
    #: The tools the AI called to answer, in order.
    tools: Tuple[str, ...] = ()
    #: The number of the person, digits only.
    sender: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "tools", tuple(self.tools))

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "AiReply":
        tools = event.get("tools")
        return AiReply(text=str(event.get("reply") or ""), question=str(event.get("text") or ""),
                       tools=tuple(str(tool) for tool in (tools if isinstance(tools, list) else [])),
                       sender=str(event.get("from") or ""))


def _later_seconds(after: Any) -> int:
    """The delay of ``ctx.later``, in whole seconds, refused with a sentence when it is out of bounds."""
    if isinstance(after, timedelta):
        seconds: Any = after.total_seconds()
    elif isinstance(after, (int, float)) and not isinstance(after, bool):
        seconds = after
    else:
        raise BotError(f"ctx.later(after=…) is a timedelta or a number of seconds (got a {_kind(after)}): e.g. "
                       "ctx.later(after=timedelta(minutes=5)) or ctx.later(after=30).")
    if seconds != seconds or seconds in _INFINITE or seconds != int(seconds):
        raise BotError(f"ctx.later(after=…) is a whole number of seconds (got {seconds!r}): e.g. after=30.")
    if not MIN_LATER <= seconds <= MAX_LATER:
        raise BotError(f"ctx.later(after=…) waits from {MIN_LATER} seconds to 24 hours ({MAX_LATER:,} seconds); "
                       f"this one is {int(seconds):,} seconds.")
    return int(seconds)


def _later_data(data: Any) -> Any:
    """The ``data`` of ``ctx.later`` as plain JSON, 4,096 bytes at most, through the converter of ``ToolResult``."""
    plain = _as_json(data, "ctx.later(data=…)", BotError)
    size = len(json.dumps(plain, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if size > MAX_LATER_DATA:
        raise BotError(f"ctx.later(data=…) weighs {size:,} bytes as JSON, {MAX_LATER_DATA:,} at most: keep an id "
                       "(the job at your server) and read the rest from there when the bot is called back.")
    return plain


_KEY_RE = re.compile(r"[A-Za-z0-9_.:-]{1,64}")


def _key(key: Any, where: str) -> Optional[str]:
    """A key of ``ctx.later``, ``ctx.callback`` or ``ctx.cancel``: a text (or a member of your ``Enum``), 1 to 64
    characters among A-Z a-z 0-9 _ . : -, or ``None``."""
    if key is None:
        return None
    plain = _plain(key)
    if not isinstance(plain, str) or not _KEY_RE.fullmatch(plain):
        raise BotError(f"{where}: a key is a short text, 1 to {MAX_KEY} characters among A-Z a-z 0-9 _ . : - "
                       f"(or a member of your Enum), e.g. key=\"report\"; got {key!r}.")
    return plain


def _retry(retry: Any, method: str) -> None:
    """``retry`` of a test: 0 the first time, 1 or 2 when Technas plays it again after a failure."""
    if isinstance(retry, bool) or not isinstance(retry, int) or not 0 <= retry <= MAX_RETRIES:
        raise BotError(f"{method}(retry={retry!r}): 0 the first time, 1 or 2 when Technas plays it again after a "
                       f"failure ({MAX_RETRIES} times at most).")


def _event_key(event: Mapping[str, Any]) -> Optional[str]:
    """The key an event carries back (``key``), or ``None``."""
    key = event.get("key")
    return key if isinstance(key, str) and _KEY_RE.fullmatch(key) else None


@dataclass(frozen=True)
class Later:
    """A reminder asked with ``ctx.later(…)``: Technas calls ``@bot.on_due`` back after ``after``, with ``data``.

    ``ctx.later`` returns it; ``turn.later`` lists what a played answer asked. Build it with ``ctx.later``.
    """

    #: How long Technas waits before calling the bot back: 5 seconds to 24 hours, whole seconds.
    after: timedelta
    #: What comes back in ``due.data``, as plain JSON (a dataclass is unfolded into an object, as in ``ToolResult``).
    data: Any = None
    #: Its key, or ``None``: a new reminder under the same key replaces it, ``ctx.cancel(key)`` cancels it.
    key: Optional[str] = None

    def to_wire(self) -> Dict[str, Any]:
        """The request in the format Technas reads: ``{"dans_s": 300, "data": …, "cle": …}``."""
        wire = {"dans_s": int(self.after.total_seconds()), "data": self.data}
        if self.key is not None:
            wire["cle"] = self.key
        return wire


@dataclass(frozen=True)
class Due:
    """A reminder asked with ``ctx.later``, now due: what ``@bot.on_due`` receives.

        due.data                       # what ctx.later(data=…) gave, as plain JSON
        due.key                        # what ctx.later(key=…) gave, or None
        due.attempt                    # 1 for the reminder a message asked, 2 for the one that reminder asked…
        due.retry                      # 0; 1, then 2 when Technas plays it again after your code failed
        due.can_reply                  # False: nothing returned is sent (due.blocked says why), ctx.state is kept
        due.reply_window               # how long the bot may still write to this person (a timedelta)
        due.on_call                    # True: the person is still on the call that asked it, the voice says the answer

    ``ctx.state`` is the memory of the conversation, as for a message. Return a ``Reply`` (or a ``str``), or
    ``None`` to send nothing; ``ctx.later(…)`` asks to be called back once more. During a call (``due.on_call``)
    the voice says the texts; links, files and choices leave by message.
    """

    #: What ``ctx.later(data=…)`` gave, as plain JSON (a dict, a list, a text, a number…). Never read by Technas.
    data: Any = None
    #: Its place in a chain, from 1: the reminder a message asked is 1, the one it asks in turn is 2… (100 at most,
    #: within 24 hours). Not a count of tries: ``retry`` is.
    attempt: int = 1
    #: 0 the first time. 1, then 2: Technas plays it again because your code failed the time before (an error,
    #: too late, an answer refused). Only when nothing left, so never the same message twice; after 3 failures it
    #: is lost. Write the work so that doing it again does no harm.
    retry: int = 0
    #: The id of THIS reminder: a new one for each reminder of a chain. Never shown to the person.
    task: str = ""
    #: True when what is returned is sent. False: nothing leaves (``blocked`` says why), the memory is kept.
    can_reply: bool = True
    #: ``Blocked.WINDOW_CLOSED`` or ``Blocked.HANDED_OVER`` when ``can_reply`` is False, else ``None``.
    blocked: Union[Blocked, str, None] = None
    #: How long the bot may still write to this person (WhatsApp's 24 hours, less a margin). Zero when blocked.
    reply_window: timedelta = timedelta(0)
    #: How late the reminder is played, after the moment it was due.
    late: timedelta = timedelta(0)
    #: The message that started the chain (``.id``), or ``None``. When there is one,
    #: ``Reply.text("…").quote(due.origin)`` shows the answer under it.
    origin: Optional[Quoted] = None
    #: The number of the person, digits only.
    sender: str = ""
    #: Their first name, as WhatsApp gives it.
    name: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: Where the answer goes: ``Channel.CALL`` while the person is still on the call that asked this reminder
    #: (the voice says it), else ``Channel.WHATSAPP`` (it is written).
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: The call that asked this reminder, while it is still going on (the ``id`` of ``CallStart``,
    #: ``CallTurn`` and ``CallKeys``), else ``None``.
    call_id: Optional[str] = None
    #: What ``ctx.later(key=…)`` gave, or ``None``.
    key: Optional[str] = None
    #: ``True`` when the call this reminder is played in can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False

    @property
    def on_call(self) -> bool:
        """True while the person is still on the call that asked this reminder: what you return is said by the voice."""
        return self.channel == Channel.CALL

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "Due":
        """The reminder carried by a ``task.due`` event."""
        blocked, channel, origin = _optional(event, "blocked"), _optional(event, "channel"), _optional(event, "origin_id")
        can_reply = event.get("can_reply")
        return Due(data=event.get("data"), attempt=_count(event, "attempt", 1), retry=_count(event, "retry"),
                   task=str(event.get("task") or ""),
                   can_reply=can_reply if isinstance(can_reply, bool) else blocked is None,
                   blocked=_constant(blocked, Blocked) if blocked else None,
                   reply_window=timedelta(seconds=_count(event, "reply_window_s")), late=timedelta(seconds=_count(event, "late")),
                   origin=Quoted(origin) if origin else None, sender=str(event.get("from") or ""),
                   name=str(event.get("name") or ""), country=_optional(event, "country"),
                   language=_optional(event, "language"), channel=_constant(channel, Channel) if channel else Channel.WHATSAPP,
                   call_id=_optional(event, "call") if channel == Channel.CALL.value else None, key=_event_key(event),
                   can_show=_can_show(event))


def _wire_moment(value: Any) -> Optional[datetime]:
    """An epoch of the wire as an aware ``datetime`` (UTC), or ``None``."""
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return datetime.fromtimestamp(value, _utc_holder.utc)
    return None


@dataclass(frozen=True)
class Status:
    """What WhatsApp says of a message the bot sent with ``.track(key)``: what ``@bot.on_status`` receives.

        status.kind                    # StatusKind.SENT, DELIVERED, READ or FAILED
        status.key                     # what Reply.….track(key) gave: which message it is
        status.at                      # when WhatsApp says it happened (an aware datetime)
        status.error_code              # FAILED only: WhatsApp's code (131047: the 24 hours were over)

    ``READ`` may never come (the person turned read receipts off): never wait for it. Several statuses of one
    message may arrive in any order, and each one once. Nothing is sent back: keep what you learn in ``ctx.state``.
    """

    #: ``StatusKind.SENT``, ``DELIVERED``, ``READ`` or ``FAILED``.
    kind: Union[StatusKind, str] = StatusKind.SENT
    #: What ``.track(key)`` gave to the reply whose last message this is.
    key: Optional[str] = None
    #: The id WhatsApp gave the message (``wamid.…``): ``Reply.text("…").quote(status.message_id)`` answers under it.
    message_id: str = ""
    #: When WhatsApp says it happened, an aware ``datetime`` (UTC; compare it with ``ctx.now()`` freely).
    at: Optional[datetime] = None
    #: When Technas sent the message, an aware ``datetime`` (UTC), or ``None``.
    sent_at: Optional[datetime] = None
    #: ``FAILED`` only: WhatsApp's error code, else ``None``.
    error_code: Optional[int] = None
    #: ``FAILED`` only: WhatsApp's short reason, else ``None``.
    error_title: Optional[str] = None
    #: The number of the person, digits only.
    sender: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: ``Channel.WHATSAPP``.
    channel: Union[Channel, str] = Channel.WHATSAPP

    @property
    def read(self) -> bool:
        return self.kind == StatusKind.READ

    @property
    def failed(self) -> bool:
        return self.kind == StatusKind.FAILED

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "Status":
        """The status carried by a ``whatsapp.status`` event."""
        error = event.get("error") if isinstance(event.get("error"), Mapping) else {}
        code = error.get("code")
        channel = _optional(event, "channel")
        return Status(kind=_constant(str(event.get("status") or ""), StatusKind), key=_event_key(event),
                      message_id=str(event.get("id") or ""), at=_wire_moment(event.get("at")),
                      sent_at=_wire_moment(event.get("sent_at")),
                      error_code=code if isinstance(code, int) and not isinstance(code, bool) else None,
                      error_title=_optional(error, "title"), sender=str(event.get("from") or ""),
                      country=_optional(event, "country"), language=_optional(event, "language"),
                      channel=_constant(channel, Channel) if channel else Channel.WHATSAPP)


@dataclass(frozen=True)
class ChannelConnected:
    """A WhatsApp number, an Instagram account or a Facebook page was just connected to the bot with a link: what
    ``@bot.on_channel_connected`` receives.

        connected.channel              # Channel.WHATSAPP, Channel.INSTAGRAM or Channel.MESSENGER
        connected.account_id           # the id Meta gives the number, the account or the page
        connected.account_name         # its name there ("salon.awa")
        connected.reference            # yours: the reference= of the link, or None

    Nobody wrote: the handler returns ``None`` and nothing is sent to anyone.
    """

    #: ``Channel.WHATSAPP``, ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``.
    channel: Union[Channel, str] = Channel.INSTAGRAM
    #: The id Meta gives the account or the page.
    account_id: str = ""
    #: The name of the account or of the page, ``""`` when Technas does not know it.
    account_name: str = ""
    #: The ``reference`` given to ``t.functions.channels.link(…, reference=…)``, or ``None``.
    reference: Optional[str] = None

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "ChannelConnected":
        """The account carried by a ``channel.connected`` event."""
        account = event.get("account") if isinstance(event.get("account"), Mapping) else {}
        return ChannelConnected(channel=_constant(str(event.get("channel") or ""), Channel),
                                account_id=str(account.get("id") or ""), account_name=str(account.get("name") or ""),
                                reference=account.get("reference") if _is_reference(account.get("reference")) else None)


def _callback_seconds(expires: Any) -> int:
    """How long a return address of ``ctx.callback`` waits, in whole seconds, refused with a sentence out of bounds."""
    if isinstance(expires, timedelta):
        seconds: Any = expires.total_seconds()
    elif isinstance(expires, (int, float)) and not isinstance(expires, bool):
        seconds = expires
    else:
        raise BotError(f"ctx.callback(expires=…) is a timedelta or a number of seconds (got a {_kind(expires)}): e.g. "
                       "ctx.callback(expires=timedelta(hours=1)) or ctx.callback(expires=3600).")
    if seconds != seconds or seconds in _INFINITE or seconds != int(seconds):
        raise BotError(f"ctx.callback(expires=…) is a whole number of seconds (got {seconds!r}): e.g. expires=3600.")
    if not MIN_CALLBACK <= seconds <= MAX_CALLBACK:
        raise BotError(f"ctx.callback(expires=…) waits from {MIN_CALLBACK} seconds to 24 hours ({MAX_CALLBACK:,} "
                       f"seconds); this one is {int(seconds):,} seconds.")
    return int(seconds)


def _callback_data(data: Any, where: str = "ctx.callback(data=…)") -> Any:
    """The ``data`` of ``ctx.callback`` as plain JSON, 4,096 bytes at most, through the converter of ``ToolResult``."""
    plain = _as_json(data, where, BotError)
    size = len(json.dumps(plain, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    if size > MAX_CALLBACK_DATA:
        raise BotError(f"{where} weighs {size:,} bytes as JSON, {MAX_CALLBACK_DATA:,} at most: keep an id (the job "
                       "at your server) and read the rest from there when the result comes back.")
    return plain


def _callback_body(body: Any) -> Any:
    """The body a server sends to a return address, as Technas takes it: plain JSON, 16 KB at most."""
    try:
        size = len(json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))
    except (TypeError, ValueError):
        raise BotError("body is what your server sends, plain JSON: a dict, a list, a text, a number, True, False "
                       "or None.") from None
    if size > MAX_CALLBACK_BODY:
        raise BotError(f"body weighs {size:,} bytes as JSON, {MAX_CALLBACK_BODY:,} at most: Technas answers 413 "
                       "to a larger one, and your bot never sees it.")
    return body


#: Where the return addresses of a run on this machine point: nothing listens there.
LOCAL_CALLBACK_URL = "https://example.com/technas/callbacks/"


def _local_callbacks() -> List[Dict[str, str]]:
    """Two return addresses as Technas prepares them, for a run on this machine: on example.com, never called."""
    import secrets as _random      # here: the file imports the same few modules at the top, wherever it runs

    offers = []
    for _ in range(MAX_CALLBACK_PER_REPLY):
        ident = _random.token_urlsafe(32)
        offers.append({"id": ident, "url": LOCAL_CALLBACK_URL + ident, "secret": _random.token_urlsafe(32)})
    return offers


def _offers(event: Mapping[str, Any]) -> Optional[List[Dict[str, str]]]:
    """The return addresses an event carries (``callbacks``), or ``None`` when it carries none at all."""
    given = event.get("callbacks")
    if not isinstance(given, list):
        return None
    return [{"id": one["id"], "url": one["url"], "secret": one["secret"] if isinstance(one.get("secret"), str) else ""}
            for one in given
            if isinstance(one, Mapping) and all(isinstance(one.get(key), str) and one.get(key) for key in ("id", "url"))]


def callback_signature(secret: str, body: Union[bytes, str]) -> str:
    """The value of ``X-Technas-Signature`` for a signed return address: ``sha256=`` and the hex of the
    HMAC-SHA256 of the body, with ``job.secret`` as the key. Sign the very bytes you send.

        body = json.dumps({"link": "https://example.com/d.pdf"}).encode()
        headers = {"Content-Type": "application/json", CALLBACK_SIGNATURE_HEADER: callback_signature(secret, body)}
    """
    import hashlib     # here: the file imports the same few modules at the top, wherever it runs
    import hmac

    if not isinstance(secret, str) or not secret:
        raise BotError("callback_signature(secret, body): secret is job.secret, from ctx.callback(…, signed=True).")
    if isinstance(body, str):
        body = body.encode("utf-8")
    if not isinstance(body, (bytes, bytearray)):
        raise BotError(f"callback_signature(secret, body): body is the bytes your server sends (or a str), got a "
                       f"{_kind(body)}. Sign the very bytes you send, e.g. json.dumps(…).encode().")
    return "sha256=" + hmac.new(secret.encode("utf-8"), bytes(body), hashlib.sha256).hexdigest()


@dataclass(frozen=True, repr=False)
class Callback:
    """A return address asked with ``ctx.callback(…)``: give ``url`` to the server that does the work.

        job = ctx.callback(expires=timedelta(hours=1), data={"job": "a1"})
        # your server, when it is done:  POST job.url   Content-Type: application/json   {"result": …}

    The address takes ONE call: Technas answers 202 and calls ``@bot.on_callback``. Unused when ``expires``
    is over, it calls ``@bot.on_callback`` once with ``result.expired``.

    Keep ``url`` like a secret: whoever knows it can hand in a result, once, until it expires, and only to the
    code of this bot. Give it to your server in the body of a request, never in an address. ``repr`` and
    ``ctx.log`` write it ``…/***``. Asked with ``signed=True``, it also carries ``secret``: your server then
    sends ``X-Technas-Signature: sha256=<hex of the HMAC-SHA256 of the body, keyed with secret>``.
    """

    #: The address your server calls with ``POST`` and a JSON body, once, without any other header. Keep it secret.
    url: str
    #: How long the address waits for the call: 30 seconds to 24 hours.
    expires: timedelta = timedelta(hours=1)
    #: What comes back in ``result.data``, as plain JSON.
    data: Any = None
    #: Its key, or ``None``: a new address under the same key replaces it, ``ctx.cancel(key)`` cancels it.
    key: Optional[str] = None
    #: True when your server signs the body it sends (``ctx.callback(…, signed=True)``).
    signed: bool = False
    #: With ``signed=True``: the key of the signature, for your server only. ``None`` otherwise. Never shown.
    secret: Optional[str] = None
    #: The last part of ``url``: as secret as ``url``. Never shown.
    id: str = ""

    def __repr__(self) -> str:
        shown = self.url.replace(self.id, "***") if self.id else self.url
        return (f"Callback(url={shown!r}, expires={self.expires!r}, data={self.data!r}, key={self.key!r}, "
                f"signed={self.signed!r})")

    def to_wire(self) -> Dict[str, Any]:
        """The claim in the format Technas reads: ``{"id": …, "expire_s": 3600, "data": …, "cle": …, "signe": true}``."""
        wire = {"id": self.id, "expire_s": int(self.expires.total_seconds()), "data": self.data}
        if self.key is not None:
            wire["cle"] = self.key
        if self.signed:
            wire["signe"] = True
        return wire


def _moment(event: Mapping[str, Any], key: str) -> Optional[datetime]:
    """An epoch second of an event as an aware ``datetime`` in universal time, or ``None``."""
    value = event.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return datetime.fromtimestamp(value, _utc_holder.utc)


@dataclass(frozen=True)
class CallbackResult:
    """A return address handed out with ``ctx.callback`` was called, or expired: what ``@bot.on_callback`` receives.

        result.body                    # the JSON your server sent, or None
        result.data                    # what ctx.callback(data=…) gave
        result.key                     # what ctx.callback(key=…) gave, or None
        result.expired                 # True: nobody called the address in time (result.body is None)
        result.can_reply               # False: nothing returned is sent (result.blocked says why), ctx.state is kept
        result.on_call                 # True: the person is still on the call that asked it, the voice says the answer

    ``ctx.state`` is the memory of the conversation, as for a message. Return a ``Reply`` (or a ``str``), or
    ``None`` to send nothing. During a call (``result.on_call``) the voice says the texts; links, files and
    choices leave by message.
    """

    #: What ``ctx.callback(data=…)`` gave, as plain JSON. Never read by Technas.
    data: Any = None
    #: The JSON body your server sent (16 KB at most), or ``None``: an empty body, or ``expired``.
    body: Any = None
    #: True when nobody called the address before it expired: ``body`` is ``None``. Called once, then.
    expired: bool = False
    #: When the address expires (or expired), in universal time.
    expires: Optional[datetime] = None
    #: When your server called it, in universal time; ``None`` when ``expired``.
    received: Optional[datetime] = None
    #: Its place in a chain of reminders and return addresses, from 1 (100 at most, within 24 hours).
    attempt: int = 1
    #: 0 the first time. 1, then 2: Technas plays it again because your code failed the time before (the body
    #: received is kept). Only when nothing left, so never the same message twice; after 3 failures it is lost.
    retry: int = 0
    #: A mark of THIS result, for your journal. It is not the address: find your job again with ``key`` or ``data``.
    task: str = ""
    #: True when what is returned is sent. False: nothing leaves (``blocked`` says why), the memory is kept.
    can_reply: bool = True
    #: ``Blocked.WINDOW_CLOSED`` or ``Blocked.HANDED_OVER`` when ``can_reply`` is False, else ``None``.
    blocked: Union[Blocked, str, None] = None
    #: How long the bot may still write to this person (WhatsApp's 24 hours, less a margin). Zero when blocked.
    reply_window: timedelta = timedelta(0)
    #: The message that started the chain (``.id``), or ``None``.
    origin: Optional[Quoted] = None
    #: The number of the person, digits only.
    sender: str = ""
    #: Their first name, as WhatsApp gives it.
    name: str = ""
    #: The country of the number, two letters, when it is known.
    country: Optional[str] = None
    #: The language of the bot (``Bot(language=…)``).
    language: Optional[str] = None
    #: Where the answer goes: ``Channel.CALL`` while the person is still on the call that asked this address
    #: (the voice says it), else ``Channel.WHATSAPP`` (it is written).
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: The call that asked this address, while it is still going on (the ``id`` of ``CallStart``, ``CallTurn``
    #: and ``CallKeys``), else ``None``.
    call_id: Optional[str] = None
    #: What ``ctx.callback(key=…)`` gave, or ``None``.
    key: Optional[str] = None
    #: ``True`` when the call this answer is played in can show an image (``Say(…).show(url)``): a video call on Technas Chat, for a bot with
    #: ``bot.call_show()``. ``False`` anywhere else: ``.show(…)`` is then ignored, without an error.
    can_show: bool = False

    @property
    def on_call(self) -> bool:
        """True while the person is still on the call that asked this address: what you return is said by the voice."""
        return self.channel == Channel.CALL

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "CallbackResult":
        """What a ``task.callback`` event carries."""
        blocked, channel, origin = _optional(event, "blocked"), _optional(event, "channel"), _optional(event, "origin_id")
        can_reply, expired = event.get("can_reply"), event.get("expired") is True
        return CallbackResult(data=event.get("data"), body=None if expired else event.get("body"), expired=expired,
                              expires=_moment(event, "expires"), received=None if expired else _moment(event, "received"),
                              attempt=_count(event, "attempt", 1), retry=_count(event, "retry"),
                              task=str(event.get("task") or ""),
                              can_reply=can_reply if isinstance(can_reply, bool) else blocked is None,
                              blocked=_constant(blocked, Blocked) if blocked else None,
                              reply_window=timedelta(seconds=_count(event, "reply_window_s")),
                              origin=Quoted(origin) if origin else None, sender=str(event.get("from") or ""),
                              name=str(event.get("name") or ""), country=_optional(event, "country"),
                              language=_optional(event, "language"),
                              channel=_constant(channel, Channel) if channel else Channel.WHATSAPP,
                              call_id=_optional(event, "call") if channel == Channel.CALL.value else None,
                              key=_event_key(event), can_show=_can_show(event))


#: Why ``ctx.callback`` is refused where it is called. ``None``: it works.
_CALLBACK_ELSEWHERE = ("ctx.callback(…) is asked in an answer to a written message, to a turn of a call "
                       "(@bot.on_call_start, @bot.on_call_speech, @bot.on_call_keys), in @bot.on_due or in "
                       "@bot.on_callback: not in a tool, at the end of a call or in a step into the Technas AI.")


#: Why ``ctx.later`` is refused where it is called. ``None``: it works.
_UPDATE_ELSEWHERE = ("ctx.update(…) replaces a message in a handler that answers a person (@bot.on_message, "
                     "@bot.on_choice, @bot.on_media, @bot.on_due, @bot.on_callback, @bot.on_limit), not here.")
_UPDATE_NOT_HERE = ("a message cannot be replaced on this channel (ctx.can_update is False): only Technas Chat lets a "
                    "bot do it, WhatsApp, Telegram, Instagram and Messenger do not. Write `if ctx.can_update:` before "
                    "ctx.update(…), and send a new message otherwise.")


def _group_scope(event: Mapping[str, Any]) -> Tuple[Optional[bool], Optional[bool]]:
    """(is this turn in a group, is its author an admin of it), as Technas says it. ``None``: it did not say."""
    group = GroupChat.from_event(event.get("group"))
    if group is not None:
        return True, group.sender_is_admin
    kind, channel = event.get("type"), event.get("channel")
    if isinstance(kind, str) and kind.endswith(_MESSAGE_SUFFIX):
        return False, False             # a message without a group is a private conversation
    if isinstance(channel, str) and channel != Channel.TECHNAS_CHAT.value:
        return False, False             # no other channel offers groups to bots
    return None, None


_LATER_ELSEWHERE = ("ctx.later(…) is called back after an answer to a written message, to a turn of a call "
                    "(@bot.on_call_start, @bot.on_call_speech, @bot.on_call_keys), in @bot.on_due or in "
                    "@bot.on_callback: not in a tool, at the end of a call or in a step into the Technas AI.")


#: Why ``ctx.cancel`` is refused where it is called. ``None``: it works.
_CANCEL_ELSEWHERE = ("ctx.cancel(…) is called in an answer to a written message, to a turn of a call "
                     "(@bot.on_call_start, @bot.on_call_speech, @bot.on_call_keys), in @bot.on_due or in "
                     "@bot.on_callback: not in a tool, at the end of a call or in a step into the Technas AI.")


#: The card families that have a public page: an estimated level, and a result (a quiz, a session).
PROOF_FAMILIES = ("niveau", "resultat")
#: Where the public pages of a run on this machine point: nothing listens there.
LOCAL_PROOF_URL = "https://example.com/technas/r/"
_PROOF_TOKEN = re.compile(r"^[A-Za-z0-9_-]{22}$")


def _local_proofs(mine: Iterable[str] = ()) -> Dict[str, Any]:
    """Two page tokens as Technas prepares them, for a run on this machine: on example.com, never served."""
    import secrets as _random      # here: the file imports the same few modules at the top, wherever it runs

    tokens = [_random.token_urlsafe(16) for _ in range(2)]
    return {"offers": [{"token": t, "url": LOCAL_PROOF_URL + t} for t in tokens], "mine": list(mine)}


class Proofs:
    """``ctx.preuves``: a public page for a share card, ``https://bot.technas.fr/r/<token>``, with the person's
    EXPLICIT consent. Present only where Technas offers it (account opened to cards, pages switched on, a written
    message); elsewhere ``ctx`` has no ``preuves``, so test it first::

        preuves = getattr(ctx, "preuves", None)
        if preuves is not None and message.choice == "publier":       # she said yes, just now, to THIS question
            url = preuves.publier(card, consentement=True)
            return Reply.text(f"Ta page : {url}")

    The page shows the card and nothing more: the FIRST NAME only (Technas keeps the first word of ``name``, on
    the page and on its image), never its caption. It is not indexed by search engines (``noindex``), it lives a
    limited time (decided by Technas), and the person can take it down at any time: ``preuves.retirer(token)``.
    """

    __slots__ = ("_offers", "_mine", "_published", "_withdrawn")

    def __init__(self, given: Mapping[str, Any]) -> None:
        offers = given.get("offers") if isinstance(given.get("offers"), list) else []
        self._offers: List[Dict[str, str]] = [
            {"token": o["token"], "url": o["url"]} for o in offers
            if isinstance(o, Mapping) and isinstance(o.get("token"), str) and isinstance(o.get("url"), str)]
        mine = given.get("mine") if isinstance(given.get("mine"), list) else []
        self._mine: List[str] = [t for t in mine if isinstance(t, str)]
        self._published: List[Dict[str, Any]] = []
        self._withdrawn: List[str] = []

    def publier(self, carte: "Card", consentement: Any = None) -> str:
        """Publish ``carte`` as a public page and return its address, at once (no network call).

        ``consentement`` is mandatory and must be exactly ``True``: the person said yes, explicitly, to a question
        that told her the page is public. Anything else raises ``ProofError`` and nothing is published. ``carte``:
        a ``Card`` of family ``"niveau"`` or ``"resultat"``. Two pages at most per answer. The page exists once
        your answer is sent: if the answer is refused, the address leads nowhere (404).
        """
        if consentement is not True:
            raise ProofError("ctx.preuves.publier(carte, consentement=True): a public page needs the explicit yes of "
                             "the person, asked just before (she sees what will be public). Nothing was published.")
        if not isinstance(carte, Card):
            raise ProofError(f"ctx.preuves.publier(carte, …): carte is a Card (Reply.card's fields), not "
                             f"{_kind(carte)}.")
        if carte.family not in PROOF_FAMILIES:
            raise ProofError(f"A public page is for a card of family {' or '.join(PROOF_FAMILIES)}, not "
                             f"{carte.family!r}.")
        if len(self._published) >= len(self._offers):
            raise ProofError(f"ctx.preuves.publier(…) publishes {len(self._offers)} pages at most in one answer.")
        offer = self._offers[len(self._published)]
        wire = carte.to_wire()
        wire["nom"] = carte.name.split()[0]                # the first name only: nothing more travels
        wire.pop("legende", None)                          # the caption is not on the card, not on the page
        self._published.append({"jeton": offer["token"], "carte": wire, "consentement": True})
        self._mine.append(offer["token"])
        return offer["url"]

    def retirer(self, jeton: str) -> bool:
        """Take one of the person's pages down: ``True`` when it is withdrawn (or was already); ``False`` for an
        unknown token, or a page of someone else (a person takes down only her own pages). ``jeton``: the token,
        or the whole address. Done once your answer is sent."""
        if not isinstance(jeton, str):
            return False
        token = jeton.rstrip("/").rsplit("/", 1)[-1]
        if not _PROOF_TOKEN.fullmatch(token) or token not in self._mine:
            return False
        published = [p for p in self._published if p["jeton"] == token]
        if published:                                       # published in this very answer: it never goes out
            self._published.remove(published[0])
            self._mine.remove(token)
        elif token not in self._withdrawn:
            self._withdrawn.append(token)
        return True

    @property
    def mine(self) -> Tuple[str, ...]:
        """The tokens of the person's pages for this bot's account (still up, or withdrawn but not expired)."""
        return tuple(self._mine)

    def _to_wire(self, wire: Dict[str, Any]) -> Dict[str, Any]:
        if self._published:
            wire["preuves"] = [dict(p) for p in self._published]
        if self._withdrawn:
            wire["preuves_retirees"] = list(self._withdrawn)
        return wire


def _whole_or(raw: Any, default: Optional[int]) -> Optional[int]:
    return raw if isinstance(raw, int) and not isinstance(raw, bool) else default


def _limit_of_event(event: Mapping[str, Any]) -> Tuple[Optional[int], Optional[int], Optional[int], Period, "LimitScope", Channel]:
    """What an event says of its limit: (messages, calls, call_minutes, period, scope, channel)."""
    given = event.get("limit") if isinstance(event.get("limit"), Mapping) else {}
    period = Period.MONTH if given.get("period") == "month" else Period.DAY
    scope = LimitScope.BOT if given.get("scope") == LimitScope.BOT.value else LimitScope.USER
    calls, minutes = _whole_or(given.get("calls"), None), _whole_or(given.get("call_minutes"), None)
    on_call = event.get("channel") == Channel.CALL.value or calls is not None or minutes is not None
    messages = None if on_call else _whole_or(given.get("messages"), 0)
    return messages, calls, minutes, period, scope, Channel.CALL if on_call else Channel.WHATSAPP


class PersonLimitReached(LimitReached):
    """What ``@bot.on_limit`` receives: a person went past one of YOUR limits (``bot.limits(PerUser(…))``).

    It is a ``technas.LimitReached`` (``limit``, ``value``, ``period``), with the rest of the story:
    ``count`` (the messages already counted in the period), ``resets_at`` (an aware ``datetime``: when the person
    may write again), ``first`` (True for the first refusal of the period: answer then, and stay quiet after, if
    you like) and ``message`` (what the person just wrote, a ``Message``: ``.text``, ``.choice``, ``.sender``).

    ``channel`` says what was refused: ``Channel.WHATSAPP`` (a message) or ``Channel.CALL`` (a call that was not
    taken). ``scope``: ``LimitScope.USER`` (a ``PerUser``) or ``LimitScope.BOT`` (a ``PerBot``, calls only). The
    measure of the limit is the one that is not ``None`` among ``messages``, ``calls`` and ``call_minutes``
    (``value`` is that number, ``count`` what was counted in the same unit). For a call, ``message`` carries no
    text (only ``.sender``), ``call_id`` is the id of the call refused and ``limit`` is ``None``.
    """

    def __init__(self, *, value: int, period: Period, count: int, resets_at: datetime, first: bool,
                 message: "Message", channel: Channel = Channel.WHATSAPP, scope: "LimitScope" = LimitScope.USER,
                 calls: Optional[int] = None, call_minutes: Optional[int] = None, call_id: Optional[str] = None) -> None:
        on_call = calls is not None or call_minutes is not None
        what = "calls" if calls is not None else "call minutes" if call_minutes is not None else "messages"
        super().__init__(f"{value} {what} per {period.value} reached")
        if on_call:
            self.limit = None                      # the limits of calls have no code in the Console yet
        else:
            self.limit = Limit.BOT_MESSAGES_PER_USER_DAY if period is Period.DAY else Limit.BOT_MESSAGES_PER_USER_MONTH
        self.value = value
        self.period = period
        self.count = count
        self.resets_at = resets_at
        self.first = first
        self.message = message
        self.channel = Channel.CALL if on_call else channel
        self.scope = scope
        self.messages: Optional[int] = None if on_call else value
        self.calls = calls
        self.call_minutes = call_minutes
        self.call_id = call_id
        self.retry_after = max(0, int(resets_at.timestamp() - time.time()))
        self.reprise: Optional[str] = None

    def reprise_locale(self) -> str:
        """When the person may write again, at THEIR time and in their language, ready to send:
        « demain à partir de 1 h (heure de Paris) ». ``local_resume()`` in English."""
        return self.reprise or self.resets_at.strftime("%Y-%m-%d %H:%M UTC")

    def local_resume(self) -> str:
        """``reprise_locale()`` in English: when the person may write again, at their time."""
        return self.reprise_locale()

    @property
    def sender(self) -> str:
        """The number of the person, digits only (``message.sender``)."""
        return self.message.sender

    @property
    def on_call(self) -> bool:
        """True when a CALL was refused (``channel is Channel.CALL``): what you return is written, never said."""
        return self.channel is Channel.CALL

    def __repr__(self) -> str:
        what = "calls" if self.calls is not None else "call_minutes" if self.call_minutes is not None else "value"
        scope = ", scope=LimitScope.BOT" if self.scope is LimitScope.BOT else ""
        return (f"PersonLimitReached({what}={self.value}, period=Period.{self.period.name}{scope}, count={self.count}, "
                f"first={self.first})")

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "PersonLimitReached":
        messages, calls, minutes, period, scope, channel = _limit_of_event(event)
        value = next((v for v in (calls, minutes, messages) if v is not None), 0)
        resets = event.get("resets_at")
        moment = float(resets) if isinstance(resets, (int, float)) and not isinstance(resets, bool) else time.time()
        hit = PersonLimitReached(value=value, period=period, count=_whole_or(event.get("count"), 0) or 0,
                                 resets_at=datetime.fromtimestamp(moment, _utc_holder.utc),
                                 first=event.get("first") is not False, message=Message.from_event(event),
                                 channel=channel, scope=scope, calls=calls, call_minutes=minutes,
                                 call_id=_optional(event, "call") if channel is Channel.CALL else None)
        if isinstance(event.get("reprise"), str):
            hit.reprise = event["reprise"]
        return hit


@dataclass(frozen=True)
class LimitNear:
    """What ``@bot.on_limit_near`` receives: a limit of calls is nearly reached (``LimitAlert.percent(80)``).

    ``percent``: the alert crossed (80); ``limit``: the value of the limit, ``used`` and ``remaining`` in the same
    unit (calls, or minutes); ``resets_at`` (an aware ``datetime``); ``channel`` (``Channel.CALL``); ``scope``
    (``LimitScope.USER`` for a ``PerUser``, ``LimitScope.BOT`` for a ``PerBot``); ``period``. The measure is the one
    that is not ``None`` between ``calls`` and ``call_minutes``. ``sender``: the person whose call crossed it.
    """

    limit: int
    percent: int
    used: int
    remaining: int
    resets_at: datetime
    channel: Channel = Channel.CALL
    scope: "LimitScope" = LimitScope.USER
    period: Period = Period.DAY
    calls: Optional[int] = None
    call_minutes: Optional[int] = None
    sender: str = ""
    call_id: Optional[str] = None

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "LimitNear":
        _, calls, minutes, period, scope, channel = _limit_of_event(event)
        value = next((v for v in (calls, minutes) if v is not None), 0)
        used = _whole_or(event.get("used"), 0) or 0
        resets = event.get("resets_at")
        moment = float(resets) if isinstance(resets, (int, float)) and not isinstance(resets, bool) else time.time()
        return LimitNear(limit=value, percent=_whole_or(event.get("percent"), 0) or 0, used=used,
                         remaining=_whole_or(event.get("remaining"), max(0, value - used)) or 0,
                         resets_at=datetime.fromtimestamp(moment, _utc_holder.utc), channel=channel, scope=scope,
                         period=period, calls=calls, call_minutes=minutes, sender=str(event.get("from") or ""),
                         call_id=_optional(event, "call"))


@dataclass(frozen=True)
class Usage:
    """One period of a person's limit, as Technas counted it with the message being answered: ``used`` (this
    message included), ``limit``, ``remaining`` and ``resets_at`` (an aware ``datetime``)."""

    used: int
    limit: int
    remaining: int
    resets_at: datetime

    @staticmethod
    def from_wire(raw: Any) -> Optional["Usage"]:
        if not isinstance(raw, Mapping):
            return None
        whole = [raw.get(k) for k in ("used", "limit", "remaining", "resets_at")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in whole):
            return None
        return Usage(int(whole[0]), int(whole[1]), int(whole[2]), datetime.fromtimestamp(whole[3], _utc_holder.utc))


class Limits:
    """``ctx.limits``: lift YOUR limits (``bot.limits(PerUser(…))``) for one person, from any handler of a
    conversation (``@bot.on_message``, ``@bot.on_limit``, ``@bot.on_due``, ``@bot.on_callback``)::

        ctx.limits.grant(message.sender, messages=100)     # 100 messages more, used past the limits (kept 400 days)
        ctx.limits.grant(message.sender, unlimited=True)   # no limit at all for this person
        ctx.limits.revoke(message.sender)                  # back to the limits, what was granted is erased

    The same for the calls of one person (``PerUser(calls=…)``, ``PerUser(call_minutes=…)``)::

        ctx.limits.grant(hit.sender, calls=2)              # 2 calls more, used past the limits
        ctx.limits.grant(hit.sender, call_minutes=30)      # 30 minutes more
        ctx.limits.grant(hit.sender, unlimited_calls=True) # no limit of calls for this person
        ctx.limits.grant(hit.sender, revoke_calls=True)    # back to the limits of calls (ctx.limits.revoke_calls)

    A limit of the whole bot (``PerBot``) is never lifted. Applied when the answer is accepted by Technas. The anti-abuse cap of Technas stays above.
    """

    def __init__(self, usage: Any = None) -> None:
        self._grants: List[Dict[str, Any]] = []
        given = usage if isinstance(usage, Mapping) else {}
        self._usage = {Period.DAY: Usage.from_wire(given.get("day")), Period.MONTH: Usage.from_wire(given.get("month"))}

    def usage(self, per: Period = Period.DAY) -> Optional[Usage]:
        """What the person who writes used of the limit of ``per`` (``Period.DAY`` or ``Period.MONTH``), with this
        message: a ``Usage`` (``.used``, ``.limit``, ``.remaining``, ``.resets_at``), or ``None`` when no limit of
        that period applies (or outside ``@bot.on_message``). E.g. warn at the last one::

            left = ctx.limits.usage(Period.DAY)
            if left and left.remaining == 0:
                reply = reply.text("C'était ton dernier message du jour.")
        """
        return self._usage.get(Period(per))

    @staticmethod
    def _person(person: Any) -> str:
        number = person.sender if isinstance(person, (Message, PersonLimitReached, LimitNear)) else person
        if not isinstance(number, str) or not _PERSON_RE.fullmatch(number):
            raise BotError(f"ctx.limits: the person is a number, digits only, e.g. message.sender (got {number!r}).")
        return number.lstrip("+")

    def _add(self, grant: Dict[str, Any]) -> None:
        if len(self._grants) >= MAX_GRANTS:
            raise BotError(f"ctx.limits: {MAX_GRANTS} grants at most in one answer.")
        self._grants.append(grant)

    def grant(self, person: Any, *, messages: Optional[int] = None, unlimited: Optional[bool] = None,
              calls: Optional[int] = None, call_minutes: Optional[int] = None,
              unlimited_calls: Optional[bool] = None, revoke_calls: Optional[bool] = None) -> None:
        """``messages=n``: n messages more for this person (1 to 1,000,000), used once past a limit, one per
        message. ``unlimited=True``: no limit for this person; ``unlimited=False``: the limits again.

        For calls: ``calls=n`` (n calls more), ``call_minutes=n`` (n minutes more), ``unlimited_calls=True`` (no
        limit of calls; ``False``: the limits again), ``revoke_calls=True`` (what was granted for calls is erased).
        ONE of the six per grant: two grants are two lines."""
        number = self._person(person)
        asked = {"messages": messages, "unlimited": unlimited, "calls": calls, "call_minutes": call_minutes,
                 "unlimited_calls": unlimited_calls, "revoke_calls": revoke_calls}
        given = [name for name, value in asked.items() if value is not None]
        if len(given) != 1:
            if set(given) <= {"messages", "unlimited"}:
                raise BotError("ctx.limits.grant(person, messages=100) or ctx.limits.grant(person, unlimited=True): one of the two.")
            raise BotError("ctx.limits.grant(person, …) takes ONE of messages=, unlimited=, calls=, call_minutes=, "
                           f"unlimited_calls=, revoke_calls= (got {', '.join(given)}): write one grant per line.")
        name, value = given[0], asked[given[0]]
        if name in ("messages", "calls", "call_minutes"):
            if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1_000_000:
                raise BotError(f"ctx.limits.grant({name}=…) is a whole number from 1 to 1,000,000 (got {value!r}).")
        elif name == "revoke_calls":
            if value is not True:
                raise BotError(f"ctx.limits.grant(revoke_calls=…) is True (got {value!r}): leave it out to revoke nothing.")
        elif not isinstance(value, bool):
            raise BotError(f"ctx.limits.grant({name}=…) is True or False (got {value!r}).")
        self._add({"de": number, _GRANT_KEYS[name]: value})

    def revoke(self, person: Any) -> None:
        """Back to the limits for this person: unlimited lifted, messages granted erased."""
        self._add({"de": self._person(person), "retirer": True})

    def revoke_calls(self, person: Any) -> None:
        """Back to the limits of calls for this person: unlimited lifted, calls and minutes granted erased."""
        self.grant(person, revoke_calls=True)

    @property
    def granted(self) -> Tuple[Dict[str, Any], ...]:
        """What this handler asked, in order (as Technas receives it)."""
        return tuple(dict(g) for g in self._grants)


class User:
    """The person who wrote to the bot: ``ctx.user``.

    ``phone``: their number as Technas received it (``"22890000000"``); ``country``: ``Country.TG``, read on the
    calling code with the same table as the prices (``Country.from_phone``), ``None`` when no country has it.
    On Instagram, Messenger and Telegram, ``phone`` is the id of the person (``"telegram-123…"``) and ``country`` is
    ``None``: ask for the number or the country when you need it. On Technas Chat it is their account there
    (``"tc-0b6e…"``, ``tc-`` then a UUID), and ``country`` is ``None`` too.
    ``ctx.user.country.name_in(Language.FR)``, ``ctx.user.country.timezones``. ``pays`` in French."""

    __slots__ = ("phone", "country")

    def __init__(self, phone: str, country: Optional["Country"] = None) -> None:
        self.phone = phone
        self.country = country

    @property
    def pays(self) -> Optional["Country"]:
        return self.country

    @property
    def telephone(self) -> str:
        return self.phone

    def __repr__(self) -> str:
        return f"User(phone={self.phone!r}, country={self.country!r})"

    def __eq__(self, other: Any) -> bool:
        return isinstance(other, User) and (self.phone, self.country) == (other.phone, other.country)

    def __hash__(self) -> int:
        return hash((self.phone, self.country))

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> Optional["User"]:
        phone = event.get("from")
        if not isinstance(phone, str) or not phone:
            return None
        country = None
        try:
            given = event.get("country")
            country = Country(given) if isinstance(given, str) and given in Country.__members__ else Country.from_phone(phone)
        except (NameError, AttributeError, ValueError):   # bot.py copied alone, without technas/limits.py
            country = None
        return User(phone, country)


class _NoLabel:
    """``bot.py`` copied alone: the runs carry no label."""

    def __enter__(self) -> None:
        return None

    def __exit__(self, *_: Any) -> None:
        return None


def _labelled_run(bot: str, event: Mapping[str, Any]) -> Any:
    """The label of the paid calls of one run: the bot, the person (their name, else their number: Technas masks
    it before writing it down) and the exchange (the message, the call, the scheduled run). Nothing without the
    SDK next to this file."""
    try:
        from ._ai import labelled
    except ImportError:
        return _NoLabel()
    person = str(event.get("name") or event.get("from") or "") or None
    exchange = next((str(event[k]) for k in ("id", "call", "run", "task") if event.get(k) not in (None, "")), None)
    return labelled(source=bot or None, person=person, exchange=exchange)


class AccountChangeKind(_Constant):
    """What happened to a conversation: ``change.kind == AccountChangeKind.LINKED``."""

    LINKED = "linked"
    #: Removed by the person, from this channel or from another one of the account.
    UNLINKED = "unlinked"
    #: « It wasn't me », on the channel that gave the code.
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class AccountChange:
    """ONE conversation joined or left an account: what ``@bot.on_account_change`` receives. The first link sends two of
    them, one per conversation. ``ctx.account`` is this conversation's account AFTER the change."""

    kind: Union[AccountChangeKind, str] = AccountChangeKind.LINKED
    #: The channel of this conversation.
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: The account it joined, or the one it left (``"acc_…"``): the key of your own database.
    account_id: str = ""
    #: This conversation, as in ``message.sender``. Never the others.
    sender: str = ""

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "AccountChange":
        return AccountChange(_constant(str(event.get("change") or ""), AccountChangeKind),
                             _constant(str(event.get("channel") or ""), Channel),
                             str(event.get("account_id") or ""), str(event.get("from") or ""))


@dataclass(frozen=True)
class AccountChangeTurn:
    """What ``bot.test_account_change`` returns."""

    state: Dict[str, Any] = field(default_factory=dict)
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas. Nothing is ever sent to the person.
    wire: Dict[str, Any] = field(default_factory=dict)
    profile: Dict[str, Any] = field(default_factory=dict)


_LINK_ELSEWHERE = ("ctx.account.propose_link(), manage() and unlink() work in an answer to a written message "
                   "(@bot.on_message, @bot.on_choice, @bot.on_media): elsewhere the person has not just written.")


class LinkingError(Exception):
    """Account linking used the wrong way: the message says how to write it."""


class AccountLink:
    """``ctx.account``: the account that gathers the channels this person linked themselves."""

    def __init__(self, given: Any = None, declared: bool = False, refused: Optional[str] = _LINK_ELSEWHERE) -> None:
        self._given: Optional[Mapping[str, Any]] = (
            given if declared and isinstance(given, Mapping) and isinstance(given.get("linked"), bool) else None)
        self._declared = declared
        self._refused = refused
        self._asked: Optional[str] = None

    @property
    def available(self) -> bool:
        """True when Technas opened linking for this bot and knows about this person. False: say nothing about
        accounts, it does NOT mean « not linked » (linking is closed, or could not be read just now)."""
        return self._given is not None

    @property
    def linked(self) -> bool:
        """True when this person linked this channel with at least one other."""
        return bool(self._given and self._given["linked"])

    @property
    def id(self) -> Optional[str]:
        """The account (``"acc_…"``), the same on every linked channel and stable: a key for your own database. None
        before the first link. It can stay when ``linked`` is False: the other channel left, this one kept the account."""
        value = self._given.get("id") if self._given else None
        return str(value) if value else None

    @property
    def channels(self) -> Tuple[Any, ...]:
        """The channels of the account (``(Channel.WHATSAPP, Channel.TELEGRAM)``), empty without an account."""
        return tuple(_constant(str(c), Channel) for c in (self._given or {}).get("channels") or ())

    def _usable(self) -> bool:
        if not self._declared:
            raise LinkingError("ctx.account needs bot.link_accounts() first, under Bot(…, channels=[…]).")
        if self._refused:
            raise LinkingError(self._refused)
        return self.available

    def _ask(self, what: str) -> bool:
        if not self._usable():
            return False
        self._asked = what
        return True

    def propose_link(self) -> bool:
        """Technas sends this person a code to write on another channel, right after your answer. True when it will;
        False when linking is not open: answer something else. Also works to add a third channel."""
        return self._ask("proposer")

    def manage(self) -> bool:
        """Technas shows its own screen, right after your answer: the linked channels, « link another », « unlink » for
        each. It fits the buttons of every channel. True when it will; False when linking is not open."""
        return self._ask("gerer")

    def unlink(self, channel: Any = None) -> bool:
        """Without argument, THIS channel leaves the account, now: the next message says ``linked`` False.

        ``unlink(Channel.INSTAGRAM)``: that one leaves (a lost phone), this one keeps the account. Technas asks the
        person to confirm first, and tells the channel that left when it still may write there. False when linking is not
        open, or when that channel is not in the account."""
        if channel is None:
            return self._ask("delier")
        name = _plain(channel)
        if name not in [_plain(c) for c in self.channels]:
            if name not in [c.value for c in _WRITTEN]:
                raise LinkingError(f"ctx.account.unlink({channel!r}): a Channel, e.g. ctx.account.unlink(Channel.TELEGRAM).")
            self._usable()
            return False
        return self._ask(f"delier:{name}")

    def unlink_all(self) -> bool:
        """Every OTHER channel leaves the account; this one keeps it. Technas asks to confirm first. False when linking
        is not open."""
        return self._ask("delier_tout")

    def to_wire(self) -> Optional[str]:
        return self._asked

    def __repr__(self) -> str:
        return f"AccountLink(available={self.available}, linked={self.linked}, id={self.id!r})"


class Context:
    """What Technas gives to each run: secrets, memory of the conversation, clock, logs."""

    __slots__ = ("_stream_closed", "_limits", "_raw", "_secrets", "_lines", "_deadline", "_now", "_timezone", "state", "_state_before", "_sdk",
                 "_technas", "_later", "_later_refused", "_offers", "_concealed", "_callbacks", "_callback_refused", "_cancelled",
                 "_cancelled_all", "_cancel_refused", "_window", "_sends", "_send_refused", "_settings", "_profile", "_profile_before", "_db", "_proofs", "_files", "_identity", "_user", "_referral", "_account", "_bubbles", "_credits_declared", "_sales_declared", "_sales_stars", "_sales_chat", "_sales_test", "_sales_language", "_persona_given", "_preloaded", "_track", "_model",
                 "_can_update", "_updates", "_update_refused", "_update_ignored", "_trial", "_in_group", "_admin",
                 "_shows")

    def __init__(self, raw: Any = None, event: Optional[Mapping[str, Any]] = None, *,
                 timezone: Optional[str] = None, sdk: bool = False, technas: Any = None) -> None:
        event = event or {}
        self._raw = raw
        self._sdk = sdk
        self._technas = technas
        #: ``Bot(…, model=…)``: a name, a ``Setting``, or None. Set by the bot; read by ``ctx.model``.
        self._model: Any = None
        self._secrets: Mapping[str, str] = types.MappingProxyType(dict(getattr(raw, "secrets", None) or {}))
        self._lines: List[str] = []
        deadline = getattr(raw, "deadline", None)
        self._deadline = float(deadline) if isinstance(deadline, (int, float)) else time.time() + 3.0
        now = event.get("now")
        self._now: Optional[float] = float(now) if isinstance(now, (int, float)) and not isinstance(now, bool) else None
        self._timezone = str(event.get("timezone") or timezone or "UTC")
        window = event.get("reply_window_until")
        self._window: Optional[float] = (float(window) if isinstance(window, (int, float)) and not isinstance(window, bool)
                                         and window > 0 else None)
        given = event.get("settings")
        self._settings = Settings(given if isinstance(given, Mapping) else None)
        self._user = User.from_event(event)
        person = event.get("profile")
        # What Technas keeps of this person for this bot (None: no person, e.g. a web request).
        self._profile: Optional[Dict[str, Any]] = json.loads(json.dumps(person)) if isinstance(person, dict) else None
        self._profile_before = _profile_json(self._profile)
        given_persona = event.get("persona")
        self._persona_given: Optional[str] = given_persona if isinstance(given_persona, str) else None
        preloaded = event.get("preloaded")
        self._preloaded: Dict[str, Any] = preloaded if isinstance(preloaded, dict) else {}
        self._track = _constant(str(event.get("track") or ""), Track) or Track.PRODUCTION
        before = event.get("state")
        #: The memory of this conversation: a dict you change in place. What it holds when your
        #: handler returns is kept for the next message of the same person (one day, 4,096 bytes
        #: of JSON at most). ``ctx.state.clear()`` forgets everything. Empty in a tool.
        self.state: Dict[str, Any] = json.loads(json.dumps(before)) if isinstance(before, dict) else {}
        self._state_before = bool(self.state)
        self._later: List[Later] = []
        self._later_refused: Optional[str] = _LATER_ELSEWHERE
        #: The return addresses Technas prepared for this run (``None``: it prepared none), and those asked.
        self._offers: Optional[List[Dict[str, str]]] = _offers(event)
        #: ``stream.close()`` was called: the answer ends the live stream of the call.
        self._stream_closed = False
        #: What ``ctx.log`` never writes: the secret and the name of the stream of the call (``call.stream``).
        offered = CallStream.from_event(event.get("stream"))
        self._concealed: List[str] = [] if offered is None else [text for text in (offered.secret, offered.id) if text]
        self._callbacks: List[Callback] = []
        self._callback_refused: Optional[str] = _CALLBACK_ELSEWHERE
        #: What ``ctx.cancel`` asked: keys, or everything.
        self._cancelled: List[str] = []
        self._bubbles: Optional[Bubbles] = None
        self._cancelled_all = False
        #: ``can_update`` of the event: true only when Technas says it can replace a message on this channel.
        self._can_update: bool = event.get("can_update") is True
        #: What ``ctx.update`` asked, and why it cannot work in this handler (``None``: it can).
        self._updates: List["Update"] = []
        self._update_refused: Optional[str] = _UPDATE_ELSEWHERE
        #: True once an update was left out in service: a handler that returns nothing after it is not an error.
        self._update_ignored = False
        #: True in a try on this machine (``bot.test_…``): what Technas would ignore is refused with a sentence.
        self._trial = False
        #: Is this turn in a group, and is its author an admin of it? ``None``: Technas did not say (a reminder).
        self._in_group, self._admin = _group_scope(event)
        found = GroupChat.from_event(event.get("group"))
        self._shows = found is not None and found.can_show_to_sender is not None
        self._cancel_refused: Optional[str] = _CANCEL_ELSEWHERE
        #: What ``ctx.send`` asked (a scheduled task only).
        self._sends: List[Send] = []
        self._send_refused: Optional[str] = _SEND_ELSEWHERE
        #: The database of the bot (``ctx.db``), opened on first use.
        self._db: Any = None
        self._files: Any = None
        self._identity: Any = None
        self._limits = Limits(event.get("usage"))
        #: ``ctx.referral`` (the bot completes it with its programme in ``handle``); None: bot.py copied alone.
        self._referral: Any = _referral_link(event.get("referral"), None)
        #: ``ctx.account`` (the bot completes it in ``handle``, once ``bot.link_accounts()`` is declared).
        self._account: Any = AccountLink(None, False)
        given_proofs = event.get("proofs")
        #: Public pages of cards (``ctx.preuves``): only when Technas offers them in this event.
        self._proofs: Optional[Proofs] = Proofs(given_proofs) if isinstance(given_proofs, Mapping) else None
        #: The credits declared by the bot (``bot.credits``), set by ``Bot.handle``.
        self._credits_declared: Any = None
        #: What the bot sells (``bot.sell``), and what Technas says of the Stars here: ``"open"`` or why not.
        self._sales_declared: Any = None
        self._sales_language: Optional[str] = None
        sales = event.get("sales")
        self._sales_stars: Optional[str] = str(sales.get("stars") or "") if isinstance(sales, Mapping) else None
        self._sales_chat: Optional[str] = str(sales.get("technas_chat") or "") if isinstance(sales, Mapping) else None
        self._sales_test: bool = isinstance(sales, Mapping) and sales.get("technas_chat_test") is True

    @property
    def sales(self) -> "SalesView":
        """What the person of this turn may buy here (``technas.sales``): ``ctx.sales.request("exam").reply``.
        Declare the products first: ``bot.sell(Product(…))``."""
        if self._sales_declared is None:
            raise BotError("ctx.sales needs bot.sell(Product(\"exam\", \"Mock exam\", stars=77), …) first.")
        from .sales import SalesView
        return SalesView(self, self._sales_declared, self._sales_language, self._sales_stars, self._sales_chat,
                         self._sales_test)

    @property
    def referral(self) -> "ReferralLink":
        """This person's referral link and code, and the milestone this turn reaches (``technas.referral``)::

            ctx.referral.link()                 # "https://wa.me/…?text=Dodokpo%20K7F2", this person's own
            ctx.referral.reach(TEST_DONE)       # the friend who came by a link is rewarded, and so is the referrer
        """
        return self._referral

    @property
    def account(self) -> AccountLink:
        """The account that gathers the channels this person linked themselves (``technas.linking``). Declare it first:
        ``bot.link_accounts()``::

            ctx.account.linked                  # this person linked WhatsApp and Telegram, for example
            ctx.account.id                      # "acc_…", the same on every linked channel: a key for your database
            ctx.account.propose_link()          # Technas sends the code after your answer; False when not open
            ctx.account.unlink()                # this channel leaves the account now
        """
        return self._account

    @property
    def track(self) -> Track:
        """The track this run serves: ``Track.PRODUCTION``, or ``Track.INTERNAL`` / ``Track.EXTERNAL`` for a tester."""
        return self._track

    @property
    def credits(self) -> "CreditsView":
        """The credits of the person of this turn (``technas.credits``): ``ctx.credits.charge("exam")``,
        ``ctx.credits.balance``, ``ctx.credits.packs_reply()``. Declare them first: ``bot.credits(Credits(…))``."""
        declared = self._credits_declared
        if declared is None:
            from .credits import CreditsError
            raise CreditsError("ctx.credits needs bot.credits(Credits(prices={\"lesson\": 5})) first.")
        from .credits import CreditsView
        return CreditsView(self, declared)

    @property
    def preuves(self) -> Proofs:
        """Public pages of share cards (``Proofs``). ABSENT where Technas does not offer them: read it with
        ``getattr(ctx, "preuves", None)``."""
        if self._proofs is None:
            raise AttributeError("ctx.preuves is offered only in an answer to a written message, on an account where "
                                 "Technas opened public card pages: read it with getattr(ctx, \"preuves\", None).")
        return self._proofs

    @classmethod
    def local(cls, function: str = "local", *, secrets: Optional[Mapping[str, str]] = None, timeout: float = 3.0,
              state: Optional[Mapping[str, Any]] = None, timezone: Optional[str] = None,
              now: Optional[float] = None, sdk: bool = False, technas: Any = None,
              reply_window_until: Optional[float] = None,
              settings: Optional[Mapping[str, Any]] = None,
              profile: Optional[Mapping[str, Any]] = None, db: Any = None,
              proofs: Union[bool, Iterable[str]] = False, files: Any = None, identity: Any = None,
              track: Union[Track, str] = Track.PRODUCTION, account: Any = None) -> "Context":
        """A context for a test on your machine: no key, no network. ``track``: what ``ctx.track`` gives. ``account``:
        what ``ctx.account`` says, ``True`` (linking is open, not linked) or the linked channels
        (``[Channel.WHATSAPP, Channel.TELEGRAM]``). ``reply_window_until``: an epoch, or ``None``
        (the 24 hours are over). ``db``: the database ``ctx.db`` gives (default: a new ``MemoryDatabase``).
        ``files``: what ``ctx.media`` gives (default: a new ``MemoryFiles``).
        ``identity``: what ``ctx.identity`` gives (default: a new ``MemoryIdentity``, nobody verified).
        ``proofs``: ``True`` (or the tokens of the person's pages) offers ``ctx.preuves``, on example.com;
        ``False``: no ``ctx.preuves``, as where Technas does not offer it."""
        raw = types.SimpleNamespace(function=function, version=0, secrets=dict(secrets or {}),
                                    deadline=time.time() + timeout, log=lambda *parts: None)
        # Two return addresses on example.com, as Technas prepares them: ctx.callback works in a test.
        event: Dict[str, Any] = {"state": dict(state or {}), "timezone": timezone, "callbacks": _local_callbacks()}
        if now is not None:
            event["now"] = now
        if reply_window_until is not None:
            event["reply_window_until"] = reply_window_until
        if settings is not None:
            event["settings"] = dict(settings)
        event["profile"] = json.loads(json.dumps(dict(profile or {})))
        event["track"] = Track(track).value
        if proofs is not False:
            event["proofs"] = _local_proofs(() if proofs is True else list(proofs))
        context = cls(raw, event, sdk=sdk, technas=technas)
        context._trial = True
        if account is not None:
            context._account = AccountLink(_local_account(account), True)
            context._account._refused = None
        if db is None:
            from .db import MemoryDatabase
            db = MemoryDatabase()
        context._db = db
        if files is None:
            from .files import MemoryFiles
            files = MemoryFiles()
        context._files = files
        if identity is None:
            from .identity import MemoryIdentity
            identity = MemoryIdentity()
        context._identity = identity
        return context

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
    def model(self) -> Optional[str]:
        """The AI model of this run: the one of ``Bot(…, model=…)``, or the value its ``Setting`` has now. Every
        ``ctx.technas.llm.chat`` and ``stream`` without ``model=`` uses it. ``None``: the bot names none (``Model.FAST``)."""
        if isinstance(self._model, Setting):
            return str(self._settings.get(self._model.name, self._model.default))
        return self._model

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
            self._technas = Technas(secret, timeout=max(0.1, self.remaining()), model=self.model)
        return self._technas

    def send(self, to: str, reply: Union[Reply, str]) -> Send:
        """Write to ``to`` (the number, digits only, with the country code) from a scheduled task. Returns the ``Send``.

            @bot.on_schedule(Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME))
            def morning(run: ScheduledRun, ctx: Context) -> None:
                for student in ctx.db.collection("students").find():
                    ctx.send(student["number"], Reply.text("Le mot du jour : …"))

        🔴 WhatsApp forbids a free message outside the 24 hours after the person's last message: Technas sends it
        only to a person who wrote to this account less than 24 hours ago, from the number they wrote to. The
        others receive nothing (a message outside the 24 hours needs a template approved by Meta: hosted bots do
        not send them yet), and ``technas logs`` counts them, without their numbers. A hand-off is refused: there
        is nobody to hand over. ``MAX_SENDS_PER_RUN`` people per run, one message each; a mistake raises HERE.
        """
        if self._send_refused:
            raise BotError(self._send_refused)
        number = str(to or "")
        if not re.fullmatch(r"[0-9]{6,15}", number):
            raise BotError(f"ctx.send(to=…) is the number, digits only with the country code (6 to 15 digits): "
                           f"\"22890000000\" (got {to!r}). message.sender gives it in this form.")
        written = Reply.of(reply)
        if written.says_nothing:
            raise ReplyError("ctx.send(…, Reply.silence()) sends nothing: do not call ctx.send for this person.")
        actions = written.to_wire()["actions"]
        if any(action.get("type") == "humain" for action in actions):
            raise ReplyError("ctx.send(…) cannot hand over (Reply.handoff): there is nobody to hand over in a "
                             "scheduled task. Write a text.")
        if any(asked.to == number for asked in self._sends):
            raise BotError(f"ctx.send({number!r}, …) is asked twice in one run: one message per person, put the "
                           "texts in one Reply (Reply.text(…).text(…)).")
        if len(self._sends) >= MAX_SENDS_PER_RUN:
            raise BotError(f"ctx.send(…) writes to {MAX_SENDS_PER_RUN} people at most in one run: send the rest in the "
                           "next run (keep where you stopped in ctx.db), or declare a second schedule.")
        made = Send(number, written)
        self._sends.append(made)
        return made

    def later(self, after: Union[timedelta, int, float], data: Any = None, key: Union[str, Enum, None] = None) -> Later:
        """Ask Technas to call this bot back after ``after``, in ``@bot.on_due``, with ``data``. Returns the ``Later``.

            ctx.later(after=timedelta(minutes=5), data={"job": job_id}, key="report")      # or after=300 (seconds)
            return Reply.text("Je lance l'analyse, je reviens vers vous.")

        ``after``: a ``timedelta`` or a number of seconds, whole, from 5 seconds to 24 hours. ``data``: what
        ``due.data`` gives back, 4,096 bytes of JSON at most: a dict, a list, a text, or a dataclass of yours
        (unfolded into an object, as in ``ToolResult``). ``key`` (optional): a short text or a member of your
        ``Enum``, 1 to 64 characters among A-Z a-z 0-9 _ . : -; a reminder already waiting for this person
        under the same key is REPLACED, and ``ctx.cancel(key)`` cancels it. 3 calls per answer. Works in a handler of written
        messages (``@bot.on_message``, ``@bot.on_media``, ``@bot.on_choice``), in a turn of a call
        (``@bot.on_call_start``, ``@bot.on_call_speech``, ``@bot.on_call_keys``), in ``@bot.on_due`` and in
        ``@bot.on_callback``, once the bot has ``@bot.on_due``. A mistake raises HERE, not when the answer leaves.

        When your code fails at that moment (an error, too late, an answer refused), Technas plays it again, 2 times at most, after 30 seconds then 2 minutes (``.retry`` says 1, then 2): only when nothing left, so never the same message twice; after 3 failures it is lost. Write the work so that doing it again does no harm. Nothing is
        sent while WhatsApp's 24 hours are over or your team has the conversation (``due.can_reply``); the
        memory is kept. A chain (a reminder that asks another) lasts 24 hours and 100 reminders at most from the
        message that started it; from the 11th, Technas waits 30 seconds at least, and 60 from the 31st.

        Asked during a call, it keeps the person on the line while your server works: the voice says what
        ``@bot.on_due`` returns if the call is still going on (``due.on_call``). The call is over, or the voice
        cannot say it: the sentence is written on WhatsApp, if the 24 hours are open. Your code is called once
        either way. Nothing tells the person to wait: say it yourself, e.g. ``Say("Je regarde, restez en ligne.")``.
        """
        if self._later_refused:
            raise BotError(self._later_refused)
        seconds = _later_seconds(after)
        plain = _later_data(data)
        named = _key(key, "ctx.later(key=…)")
        if len(self._later) >= MAX_LATER_PER_REPLY:
            raise BotError(f"ctx.later(…) is called {MAX_LATER_PER_REPLY} times at most in one answer: put what the "
                           "reminders share in one data, e.g. data={\"jobs\": [\"a1\", \"b2\"]}.")
        if named is not None and any(asked.key == named for asked in self._later):
            raise BotError(f"ctx.later(key={named!r}) is asked twice in one answer: one reminder per key.")
        asked = Later(timedelta(seconds=seconds), plain, named)
        self._later.append(asked)
        return asked

    def callback(self, expires: Union[timedelta, int, float] = timedelta(hours=1), data: Any = None,
                 key: Union[str, Enum, None] = None, signed: bool = False) -> Callback:
        """A return address for a server of yours that knows how to call back when its work is done. Returns a ``Callback``.

            job = ctx.callback(expires=timedelta(hours=1), data={"job": "a1"})
            start_the_job(callback_url=job.url)                              # in the body of your request
            return Reply.text("Je m'en occupe, je vous écris dès que c'est prêt.")

        Your server then sends ``POST job.url`` with a JSON body (16 KB at most), once, without any other header.
        Technas answers it 202, and calls ``@bot.on_callback`` with that body and ``data``. Nobody called before
        ``expires``: ``@bot.on_callback`` is called once with ``result.expired``.

        Keep ``job.url`` like a secret: whoever knows it can hand in a result, once, until it expires, and only
        to the code of this bot (never to the person). ``repr`` and ``ctx.log`` write it ``…/***``.

        ``expires``: a ``timedelta`` or a number of seconds, whole, from 30 seconds to 24 hours. ``data``: what
        ``result.data`` gives back, 4,096 bytes of JSON at most (a dataclass of yours is unfolded, as in
        ``ToolResult``). ``key`` (optional): as for ``ctx.later``, an address already waiting for this person
        under the same key is REPLACED (the old one answers 404), ``ctx.cancel(key)`` cancels it. ``signed=True``:
        ``job.secret`` is given too, and Technas takes the body only with ``X-Technas-Signature: sha256=<hex of the
        HMAC-SHA256 of the body, keyed with job.secret>`` (``callback_signature(job.secret, body)``; 401 otherwise).
        2 calls per answer. Works in a handler of written messages, in a turn of a call
        (``@bot.on_call_start``, ``@bot.on_call_speech``, ``@bot.on_call_keys``), in ``@bot.on_due`` and in
        ``@bot.on_callback``, once the bot has ``@bot.on_callback``. A mistake raises HERE, not when the answer
        leaves. Your server cannot call back? Use ``ctx.later`` and ask it yourself. Asked during a call, the
        voice says what ``@bot.on_callback`` returns if the person is still on the line (``result.on_call``), as
        for ``ctx.later``.
        """
        if self._callback_refused:
            raise BotError(self._callback_refused)
        seconds = _callback_seconds(expires)
        plain = _callback_data(data)
        named = _key(key, "ctx.callback(key=…)")
        if not isinstance(signed, bool):
            raise BotError(f"ctx.callback(signed=…) is True or False (got {signed!r}).")
        if named is not None and any(asked.key == named for asked in self._callbacks):
            raise BotError(f"ctx.callback(key={named!r}) is asked twice in one answer: one return address per key.")
        if len(self._callbacks) >= MAX_CALLBACK_PER_REPLY:
            raise BotError(f"ctx.callback(…) is called {MAX_CALLBACK_PER_REPLY} times at most in one answer: one "
                           "address per server that does a job, e.g. data={\"jobs\": [\"a1\", \"b2\"]}.")
        if self._offers is None:
            raise BotError("ctx.callback(…): this run carries no return address. Technas prepares them for a bot that "
                           "has @bot.on_callback: deploy this version, then try again.")
        if len(self._callbacks) >= len(self._offers):
            raise BotError("ctx.callback(…): Technas could not prepare a return address for this run (it happens "
                           "rarely). Catch BotError to tell the person, or ask ctx.later(…) to look again yourself.")
        offer = self._offers[len(self._callbacks)]
        if signed and not offer["secret"]:
            raise BotError("ctx.callback(…, signed=True): this run carries no secret to sign with. Update the technas "
                           "package, or ask it without signed=True.")
        asked = Callback(url=offer["url"], expires=timedelta(seconds=seconds), data=plain, key=named, signed=signed,
                         secret=offer["secret"] if signed else None, id=offer["id"])
        self._callbacks.append(asked)
        return asked

    @property
    def can_update(self) -> bool:
        """``True`` when the bot can replace a message it already posted here (``ctx.update``): on Technas Chat.
        ``False`` on WhatsApp, Telegram, Instagram and Messenger, which do not let a bot do it, and on an older
        Technas. Said by Technas in each event::

            if ctx.can_update:
                ctx.update(Handle("question-3"), Reply.text("Question 3 : 6 sur 8 ont répondu."))
        """
        return self._can_update

    def update(self, handle: Handle, reply: "Reply") -> None:
        """Replace a message the bot posted earlier and kept with ``reply.keep(handle)``: a counter that moves, a
        question frozen when its time is over, a ranking.

            ctx.update(Handle("question-3"), Reply.text("Question 3 : 6 sur 8 ont répondu."))
            return Reply.text("Question 4 : …")           # or nothing at all: an update may be the whole answer

        ``reply``: ONE text, or one question with its buttons. 5 updates per turn at most. A handle Technas does not
        know any more (20 per conversation, 24 hours) replaces nothing, and ``technas logs`` says ``poignee_inconnue``.

        Where a message cannot be replaced (``ctx.can_update`` is ``False``): in a try on your machine
        (``bot.test_message``) this is refused with a sentence, so that you learn it before anyone writes; in
        service nothing is sent, one line is logged and the turn goes on. Write ``if ctx.can_update:`` in a bot
        that also answers on WhatsApp.
        """
        asked = Update(handle, reply)
        refused = self._update_refused or (None if self._can_update else _UPDATE_NOT_HERE)
        if refused:
            if self._trial:
                raise BotError(refused)
            self.log(f"ctx.update({handle.name!r}) sent nothing: {refused}")
            self._update_ignored = True
            return
        if len(self._updates) >= MAX_UPDATES:
            raise BotError(f"ctx.update(…): a turn replaces {MAX_UPDATES} messages at most; this is the "
                           f"{MAX_UPDATES + 1}th. Replace the others in the next turn.")
        self._updates.append(asked)

    def cancel(self, *keys: Union[str, Enum]) -> None:
        """Cancel what waits for this person: the reminders (``ctx.later``) and return addresses (``ctx.callback``)
        asked under these keys; with no key, all of them.

            ctx.cancel(Job.REPORT)                   # what was asked with key=Job.REPORT
            ctx.cancel()                             # everything that waits for this person
            return Reply.text("C'est annulé.")

        Only for the person of this run, and only for this bot. A key that matches nothing does nothing. What
        Technas is playing at that very moment cannot be cancelled any more. The cancellation comes first: a
        ``ctx.later`` or ``ctx.callback`` of the same answer is kept. A cancelled return address answers 404.
        20 keys per answer at most. Works where ``ctx.later`` works.
        """
        if self._cancel_refused:
            raise BotError(self._cancel_refused)
        if not keys:
            self._cancelled_all = True
            return
        for key in keys:
            named = _key(key, "ctx.cancel(key)")
            if named not in self._cancelled:
                self._cancelled.append(cast(str, named))
        if len(self._cancelled) > MAX_CANCEL_KEYS:
            raise BotError(f"ctx.cancel(…) names {MAX_CANCEL_KEYS} keys at most in one answer; ctx.cancel() with no "
                           "key cancels everything that waits for this person.")

    def log(self, *parts: Any) -> None:
        """Write a line that ``technas logs`` shows. Never log a secret or a full message.

        The address of a return address (``ctx.callback``) is written ``…/***``, and its secret ``***``; the
        same for the stream of a call (``call.stream``)."""
        hidden = [one[key] for one in self._offers or () for key in ("id", "secret") if one.get(key)] + self._concealed
        if hidden:
            parts = tuple(self._masked(str(part), hidden) for part in parts)
        self._lines.append(" ".join(str(part) for part in parts))
        log = getattr(self._raw, "log", None)
        if callable(log):
            log(*parts)

    @staticmethod
    def _masked(text: str, hidden: List[str]) -> str:
        for secret in hidden:
            text = text.replace(secret, "***")
        return text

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

    @property
    def bubbles(self) -> Optional[Bubbles]:
        """How the texts of THIS run's replies reach the person (a ``Bubbles``: ``JOINED``, ``SEPARATE``, ``PER_TEXT``), or
        ``None``: the bot's choice (``Bot(…, bubbles=…)``). Set it from a setting to change it without redeploying::

            ctx.bubbles = Bubbles(ctx.settings["bulles"])

        A reply's own ``.with_bubbles(…)`` wins over it."""
        return self._bubbles

    @bubbles.setter
    def bubbles(self, value: Union[Bubbles, str, None]) -> None:
        self._bubbles = None if value is None else _bubbles(value, "ctx.bubbles")

    def now(self) -> datetime:
        """The time it is for the person, as an aware ``datetime``. Everything else on the server is UTC."""
        moment = self._now if self._now is not None else time.time()
        return datetime.fromtimestamp(moment, _zone(self._timezone))

    @property
    def settings(self) -> Settings:
        """The settings of the bot as they are set NOW: ``ctx.settings["images"]``, or
        ``ctx.settings.get("images", "noir_et_blanc")``. Each declared setting is there, with its default when
        nobody set it. Changed with ``technas settings set <bot> <name> <value>``, without deploying: the next
        event carries the new value. Read-only."""
        return self._settings

    @property
    def db(self) -> "Database":
        """The documents of the bot, kept by Technas: ``ctx.db.collection("sessions").insert({…}, ttl_days=7)``,
        ``.find(Where(student=message.sender), sort=Desc("created_at"))``, ``.count(…)``, ``.update(…)``,
        ``.delete(…)`` (see ``technas.db``). For lists that grow (a history of sessions, answers, orders): the
        profile stays for a few short values. The bot never sees the database itself; another bot cannot read
        these documents. Each call is synchronous: no ``await``. In your tests: ``bot.test_db``."""
        if self._db is None:
            from .db import _from_context
            self._db = _from_context(getattr(self._raw, "documents", None))
        return self._db

    @property
    def history(self) -> "History":
        """The conversation with the person of this turn, kept by Technas: ``ctx.history.add(Entry.user(message.text),
        Entry.assistant(answer))``, ``ctx.history.read(limit=20)`` (the oldest first), ``ctx.history.last(Author.ASSISTANT)``,
        ``.replace([...])``, ``.clear()`` (see ``technas.db``). For a bot that talks to its OWN model, or that needs
        what was said before. A sliding window: the 50 last turns (``keep``: 200 at most), 7 days after the last
        write (``ttl``: 30 at most). Another bot cannot read it; this bot cannot read another person's. A turn
        nobody wrote has none (``NoConversation``). Synchronous: no ``await``. In your tests:
        ``bot.test_db.history_of("22890000000")``."""
        return self.db.history

    @property
    def media(self) -> "Files":
        """The files the bot makes, kept by Technas: ``link = ctx.media.put(audio.audio,
        content_type=FileType.MP3, ttl_days=3)``, then ``Reply.audio(link)`` (see ``technas.files``). For a file
        the bot built itself (a synthesized audio, a drawn image): a bot sends a file by an https address only.
        5 MB at most, MP3, OGG, PNG or JPEG, 1 to 7 days, charged in AI credits (``link.credits_charged``).
        Synchronous: no ``await``. In your tests: ``bot.test_files``."""
        if self._files is None:
            from .files import _from_context
            self._files = _from_context(getattr(self._raw, "fichiers", None))
        return self._files

    @property
    def identity(self) -> "PersonIdentity":
        """Technas Identity for the person who wrote (see ``technas.identity``): ``v = ctx.identity.start("Kossi
        Agbeko")`` gives the link to send (``v.url``), ``ctx.identity.status()`` says ``verified``, the name read on
        the document and since when. No ``person``: Technas knows who wrote, the code cannot verify somebody else.
        Opened account by account (``IdentityNotAvailable`` elsewhere), paid in Technas credits at the verdict.
        Synchronous: no ``await``. In your tests: ``bot.test_identity``."""
        if self._identity is None:
            from .identity import _from_context as _identity_from_context
            self._identity = _identity_from_context(getattr(self._raw, "identite", None))
        return self._identity

    @property
    def profile(self) -> Dict[str, Any]:
        """What the bot keeps of THIS person, from one message to the next, with no end date: a dict you change
        in place. ``ctx.profile["level"] = "B1"``, ``ctx.profile.get("language", "fr")``, ``ctx.profile.clear()``.

        One per person and per bot, 4,096 bytes of JSON at most (``ProfileError`` beyond). Kept when your handler
        returns, only if it changed. ``ctx.state`` is the memory of a conversation and is forgotten after a day;
        the profile stays until your code clears it, the owner deletes it (``technas profile delete``) or the bot
        is removed. Not for sensitive data: no health, no password, no card number. Empty, and not kept, when the
        event has no person (a web request)."""
        if self._profile is None:
            self._profile = {}
        return self._profile

    @profile.setter
    def profile(self, value: Dict[str, Any]) -> None:
        if not isinstance(value, dict):
            raise ProfileError(f"ctx.profile is a dict, not {_kind(value)}: e.g. ctx.profile[\"level\"] = \"B1\".")
        if self._profile is None:
            self._profile = {}
        self._profile.clear()
        self._profile.update(value)

    @property
    def persona(self) -> Optional[str]:
        """The id of the persona of this person (``bot.personas``): their pick, else the default; None when
        the bot declares none. ``ctx.persona = "max"`` (or a ``Persona``) keeps a new pick in their profile
        (key ``_persona``); ``ctx.persona = None`` forgets it. ``bot.persona_of(ctx)`` gives the ``Persona``."""
        picked = (self._profile or {}).get(PROFILE_PERSONA_KEY)
        return picked if isinstance(picked, str) else self._persona_given

    @persona.setter
    def persona(self, value: Any) -> None:
        if isinstance(value, Persona):
            value = value.id
        if value is None:
            if self._profile is not None:
                self._profile.pop(PROFILE_PERSONA_KEY, None)
            self._persona_given = None
            return
        if not isinstance(value, str) or not _PERSONA_ID_RE.fullmatch(value):
            raise ProfileError(f"ctx.persona is the id of a Persona, a Persona or None (got {value!r}).")
        self.profile[PROFILE_PERSONA_KEY] = value

    def preloaded(self, collection: str) -> Optional[List[Any]]:
        """The documents of the caller that Technas read when it answered the call (``bot.preload``): a list of
        ``Document`` (maybe empty: this person has none), or None when they are not there (not a call, not read
        yet, too big, the database did not answer). On None, read ``ctx.db`` as before."""
        found = self._preloaded.get(collection)
        if not isinstance(found, list):
            return None
        from .db import Document
        return [Document._from_wire(d) for d in found if isinstance(d, dict) and "id" in d]

    def choose_persona(self, choice: Optional[str]) -> bool:
        """Keep the persona a person picked from ``bot.persona_question(…)``: ``ctx.choose_persona(message.choice)``
        is True (and the pick is kept) when the choice was a persona, False otherwise."""
        if not isinstance(choice, str) or not choice.startswith(PERSONA_CHOICE_PREFIX):
            return False
        self.persona = choice[len(PERSONA_CHOICE_PREFIX):]
        return True

    @property
    def user(self) -> Optional["User"]:
        """The person who wrote: ``ctx.user.phone``, ``ctx.user.country`` (``Country.TG``, read on the calling code).
        ``None`` when no person is behind this run (a web request, a scheduled task with nobody)."""
        return self._user

    @property
    def utilisateur(self) -> Optional["User"]:
        """``ctx.user`` in French: ``ctx.utilisateur.pays``."""
        return self._user

    @property
    def limits(self) -> Limits:
        """Lift your limits for one person: ``ctx.limits.grant(message.sender, messages=100)`` (see ``Limits``)."""
        return self._limits

    def _with_profile(self, wire: Dict[str, Any]) -> Dict[str, Any]:
        """The answer with ``profil`` in it when the handler changed the profile: a dict, or ``None`` to erase it."""
        if self._limits._grants:
            wire["accorder"] = [dict(g) for g in self._limits._grants]
        if self._referral is not None and self._referral.to_wire():
            wire["jalon"] = self._referral.to_wire()          # a milestone reached in this turn (technas.referral)
        if self._account.to_wire():
            wire["liaison"] = self._account.to_wire()         # link or unlink this channel (technas.linking)
        if self._profile_before is None:        # no person: nothing to keep
            return wire
        if not isinstance(self._profile, dict):
            raise ProfileError(f"ctx.profile is a dict, not {_kind(self._profile)}: change it in place.")
        try:
            encoded = json.dumps(self._profile, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as error:
            raise ProfileError(f"ctx.profile must be JSON (str, int, float, bool, None, list, dict): {error}. "
                               "Store a text or a number, not an object.") from None
        size = len(encoded.encode("utf-8"))
        if size > MAX_PROFILE_BYTES:
            raise ProfileError(f"ctx.profile weighs {size:,} bytes as JSON, {MAX_PROFILE_BYTES:,} at most: keep short "
                               "values (a level, a language, a choice), and the rest in your own database.")
        if encoded != self._profile_before:
            wire["profil"] = json.loads(encoded) if self._profile else None
        return wire

    @property
    def reply_window_until(self) -> Optional[datetime]:
        """Until when the bot may still write to this person, as an aware ``datetime`` (the time zone of
        ``ctx.now()``), or ``None`` when that time is over.

        WhatsApp lets a business write freely for 24 hours after the LAST message of the person; Technas closes
        15 minutes earlier, to keep a margin. Known in ``@bot.on_message`` (and ``@bot.on_media``,
        ``@bot.on_choice``), ``@bot.on_due``, ``@bot.on_callback`` and ``@bot.on_status``; ``None`` in a tool or a
        call, where it is not given. ``ctx.reply_window_until - ctx.now()`` is the time left.
        """
        if self._window is None:
            return None
        moment = self._now if self._now is not None else time.time()
        if self._window <= moment:
            return None
        return datetime.fromtimestamp(self._window, _zone(self._timezone))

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


def _referral_link(given: Any, programme: Any) -> Any:
    """``ctx.referral``: technas/referral.py travels with technas/bot.py (standard library only). None if it is not
    there (bot.py copied alone in a folder)."""
    try:
        from .referral import ReferralLink
    except ImportError:
        return None
    return ReferralLink(given, programme)


def _local_account(account: Any) -> Any:
    """``account=`` of a test, as Technas writes it in an event: ``True``, the linked channels, or that very dict."""
    if account is False or isinstance(account, Mapping):
        return account or None
    channels = [] if account is True else [_plain(one) for one in account]
    known = [c.value for c in _WRITTEN]
    if account is not True and (len(set(channels)) < 2 or not set(channels) <= set(known)):
        raise BotError("account is True (linking is open, this person linked nothing) or the channels they linked, two at "
                       "least: account=[Channel.WHATSAPP, Channel.TELEGRAM].")
    return {"id": "acc_" + "0" * 24 if channels else None, "linked": bool(channels),
            "channels": [c for c in known if c in channels]}


def _profiled(result: Any, context: "Context") -> Any:
    """A test result with ``.profile``: the profile of the person after the handler."""
    object.__setattr__(result, "profile", dict(context.profile))
    return result


def _profile_json(profile: Any) -> Optional[str]:
    """The profile as it arrived, in compact JSON: what tells a change apart. ``None``: no profile at all."""
    if not isinstance(profile, dict):
        return None
    return json.dumps(profile, ensure_ascii=False, separators=(",", ":"))


def _zone(name: str) -> tzinfo:
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:   # no time zone data on this machine
        fixed = re.fullmatch(r"Etc/GMT([+-])(\d{1,2})", name)
        if fixed:       # a fixed distance needs no data. The sign of the standard is the other way round.
            return _utc_holder(timedelta(hours=int(fixed.group(2)) * (1 if fixed.group(1) == "-" else -1)))
        return _utc_holder.utc   # UTC rather than a crash


# ── Scheduled tasks: @bot.on_schedule ─────────────────────────────────────────────────────

#: Tasks a bot declares, at most.
MAX_SCHEDULES = 5
#: Two runs of one task are 15 minutes apart at least.
MIN_SCHEDULE_GAP = timedelta(minutes=15)
#: People ``ctx.send`` writes to, in one run.
MAX_SENDS_PER_RUN = 50
#: A run missed by more than this (Technas was stopped) is not caught up: the next one plays.
MAX_SCHEDULE_LATE = timedelta(hours=1)
#: Characters of the name of a task: a-z, 0-9 and _, starting with a letter.
MAX_SCHEDULE_NAME = 32

_BOUNDS = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
_FIELDS = ("minute", "hour", "day of month", "month", "day of week")
_YEARS = 8      # "February 29" comes once in four years


class ScheduleError(BotError):
    """A schedule that cannot run: the sentence says what to write instead."""


class Weekday(IntEnum):
    """A day of the week, as cron counts it: ``Schedule.weekly(Weekday.MONDAY, at=time(9))``."""

    SUNDAY = 0
    MONDAY = 1
    TUESDAY = 2
    WEDNESDAY = 3
    THURSDAY = 4
    FRIDAY = 5
    SATURDAY = 6

    def __str__(self) -> str:                               # the same on every version of Python
        return str(int(self))


def _field(text: str, rank: int) -> Tuple[FrozenSet[int], bool]:
    low, high = _BOUNDS[rank]
    values = set()
    if not text:
        raise ScheduleError(f"cron: the {_FIELDS[rank]} is empty")
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, _, raw = part.partition("/")
            if not raw.isdigit() or int(raw) < 1:
                raise ScheduleError(f"cron: the step after / in the {_FIELDS[rank]} is a whole number, 1 or more")
            step = int(raw)
        if part == "*":
            start, end = low, high
        elif "-" in part:
            a, _, b = part.partition("-")
            if not (a.isdigit() and b.isdigit()):
                raise ScheduleError(f"cron: {part!r} in the {_FIELDS[rank]} is not a range of numbers")
            start, end = int(a), int(b)
        elif part.isdigit():
            start = int(part)
            end = high if step > 1 else start
        else:
            raise ScheduleError(f"cron: {part!r} in the {_FIELDS[rank]} is not a number, a range or *; names "
                                "(MON, JAN) are not read: write numbers, or use Weekday")
        if not (low <= start <= high and low <= end <= high and start <= end):
            raise ScheduleError(f"cron: the {_FIELDS[rank]} goes from {low} to {high}")
        values.update(range(start, end + 1, step))
    if rank == 4 and 7 in values:
        values.discard(7)
        values.add(0)
    return frozenset(values), text != "*"


@dataclass(frozen=True)
class _Cron:
    text: str
    minutes: FrozenSet[int]
    hours: FrozenSet[int]
    days: FrozenSet[int]
    months: FrozenSet[int]
    weekdays: FrozenSet[int]
    days_set: bool
    weekdays_set: bool

    @staticmethod
    def read(text: object) -> "_Cron":
        if not isinstance(text, str) or len(text) > 100 or len(text.split()) != 5:
            raise ScheduleError("cron: five fields separated by spaces, \"minute hour day month weekday\" "
                                "(\"0 8 * * *\": every day at 8:00)")
        read = [_field(part, rank) for rank, part in enumerate(text.split())]
        return _Cron(" ".join(text.split()), read[0][0], read[1][0], read[2][0], read[3][0], read[4][0],
                     read[2][1], read[4][1])

    def _day_fits(self, day: date) -> bool:
        if day.month not in self.months:
            return False
        of_month, of_week = day.day in self.days, (day.weekday() + 1) % 7 in self.weekdays
        return (of_month or of_week) if self.days_set and self.weekdays_set else (of_month and of_week)

    def after(self, moment: datetime, zone: tzinfo) -> Optional[datetime]:
        local = moment.astimezone(zone).replace(second=0, microsecond=0, tzinfo=None) + timedelta(minutes=1)
        hours, minutes, day = sorted(self.hours), sorted(self.minutes), local.date()
        for _ in range(366 * _YEARS):
            if self._day_fits(day):
                for h in hours:
                    for m in minutes:
                        naive = datetime(day.year, day.month, day.day, h, m)
                        if naive < local:
                            continue
                        aware = naive.replace(tzinfo=zone)
                        # A time the clock skips (summer time starts): it does not exist, it is skipped.
                        if datetime.fromtimestamp(aware.timestamp(), zone).replace(tzinfo=None) != naive:
                            continue
                        if aware.timestamp() > moment.timestamp():
                            return aware
            day += timedelta(days=1)
        return None


def _schedule_zone(name: object) -> tzinfo:
    """The zone of an IANA name. A machine without time zone data (the hosted function, sometimes) reads UTC:
    Technas, which has them, computes the real times; a mistake is told on your machine, where they are."""
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+\-]+){0,2}", name):
        raise ScheduleError(f"timezone={name!r} is not an IANA time zone: use Timezone.AFRICA_LOME, "
                            "Timezone.EUROPE_PARIS…")
    try:
        from zoneinfo import ZoneInfo        # here: this file imports nothing more at the top
        return ZoneInfo(name)
    except Exception:
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo("Europe/Paris")
        except Exception:
            return _utc_holder.utc            # no data on this machine at all
        raise ScheduleError(f"timezone={name!r} is not an IANA time zone: use Timezone.AFRICA_LOME, "
                            "Timezone.EUROPE_PARIS…") from None


def _clock(at: object, where: str) -> _dt_time:
    if not isinstance(at, _dt_time) or at.second or at.microsecond or at.tzinfo is not None:
        raise ScheduleError(f"{where}(at=…) is a datetime.time on the minute, without a time zone: at=time(8) or "
                            "time(8, 30); the time zone goes in timezone=…")
    return at


@dataclass(frozen=True)
class Schedule:
    """When a task runs: a cron expression read in a time zone. Build it with the methods below.

        Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME)       # every day at 8:00, Lomé time
        Schedule.weekly(Weekday.MONDAY, at=time(9))                    # every Monday at 9:00
        Schedule.monthly(1, at=time(7))                                # the 1st of each month at 7:00
        Schedule.hourly(minute=30)                                     # every hour at :30
        Schedule.cron("0 8 * * 1-5", timezone="Africa/Lome")           # weekdays at 8:00

    ``timezone``: absent, the one of the bot (``Bot(timezone=…)``), else UTC. Two runs of one task are
    ``MIN_SCHEDULE_GAP`` apart at least.
    """

    #: Five fields: minute, hour, day of the month, month, day of the week (0 or 7 = Sunday).
    expression: str
    #: An IANA time zone, or ``None`` for the one of the bot.
    timezone: Optional[str] = None

    def __post_init__(self) -> None:
        read = _Cron.read(self.expression)
        object.__setattr__(self, "expression", read.text)
        if self.timezone is not None:
            object.__setattr__(self, "timezone", str(self.timezone))
            _schedule_zone(self.timezone)

    @staticmethod
    def cron(expression: str, timezone: Optional[str] = None) -> "Schedule":
        """Any cron expression of five fields, numbers only: ``Schedule.cron("0 8 * * 1")``."""
        return Schedule(expression, timezone)

    @staticmethod
    def daily(at: _dt_time, timezone: Optional[str] = None) -> "Schedule":
        """Every day at ``at``."""
        at = _clock(at, "Schedule.daily")
        return Schedule(f"{at.minute} {at.hour} * * *", timezone)

    @staticmethod
    def weekly(day: Union[Weekday, int], at: _dt_time, timezone: Optional[str] = None) -> "Schedule":
        """Every week, on ``day`` (a ``Weekday``), at ``at``."""
        if isinstance(day, bool) or not isinstance(day, int) or not 0 <= int(day) <= 6:
            raise ScheduleError(f"Schedule.weekly(day=…) is a Weekday: Weekday.MONDAY (got {day!r}).")
        at = _clock(at, "Schedule.weekly")
        return Schedule(f"{at.minute} {at.hour} * * {int(day)}", timezone)

    @staticmethod
    def monthly(day: int, at: _dt_time, timezone: Optional[str] = None) -> "Schedule":
        """Every month, on ``day`` (1 to 28: every month has it), at ``at``."""
        if isinstance(day, bool) or not isinstance(day, int) or not 1 <= day <= 28:
            raise ScheduleError(f"Schedule.monthly(day=…) is 1 to 28, a day every month has (got {day!r}); for the "
                                "29th to the 31st, write Schedule.cron(…).")
        at = _clock(at, "Schedule.monthly")
        return Schedule(f"{at.minute} {at.hour} {day} * *", timezone)

    @staticmethod
    def hourly(minute: int = 0, timezone: Optional[str] = None) -> "Schedule":
        """Every hour, at ``minute``."""
        if isinstance(minute, bool) or not isinstance(minute, int) or not 0 <= minute <= 59:
            raise ScheduleError(f"Schedule.hourly(minute=…) is 0 to 59 (got {minute!r}).")
        return Schedule(f"{minute} * * * *", timezone)

    def next_runs(self, after: Optional[datetime] = None, count: int = 3,
                  timezone: Optional[str] = None) -> List[datetime]:
        """The next ``count`` runs after ``after`` (now by default), as aware datetimes in the time zone of the
        schedule (``timezone``: the one to use when the schedule has none, as the bot gives it)."""
        zone = _schedule_zone(self.timezone or timezone or "UTC")
        moment = after or datetime.now(zone)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=zone)
        read, found = _Cron.read(self.expression), []
        while len(found) < count:
            nxt = read.after(found[-1] if found else moment, zone)
            if nxt is None:
                break
            found.append(nxt)
        return found

    def _check(self, name: str, timezone: Optional[str]) -> None:
        """Raise when this schedule cannot run: never, or more often than MIN_SCHEDULE_GAP."""
        start = datetime(2027, 1, 1, tzinfo=_schedule_zone(self.timezone or timezone or "UTC"))
        runs = self.next_runs(start, 100, timezone)
        if not runs:
            raise ScheduleError(f"The schedule {name!r} ({self.expression}) never comes: that date does not exist.")
        gaps = [b - a for a, b in zip(runs, runs[1:])]
        if gaps and min(gaps) < MIN_SCHEDULE_GAP:
            raise ScheduleError(f"The schedule {name!r} ({self.expression}) runs more often than every "
                                f"{int(MIN_SCHEDULE_GAP.total_seconds() // 60)} minutes: a task runs every 15 minutes "
                                "at most. Something to do right after a message? ctx.later(…).")

    def to_wire(self, name: str, timezone: Optional[str]) -> dict:
        return {"nom": name, "cron": self.expression, "fuseau": self.timezone or timezone or "UTC"}


@dataclass(frozen=True)
class ScheduledRun:
    """One run of a scheduled task: what ``@bot.on_schedule`` receives.

        run.name           # the task: "morning"
        run.scheduled      # the time it was due, an aware datetime in the time zone of the task
        run.late           # how late it is played (a timedelta)
        run.retry          # 0; 1, then 2 when Technas plays it again after your code failed
        run.id             # the same for the tries of one run: "morning-1797310800" (keep it to do things once)

    There is nobody behind a run: no ``ctx.state``, no ``ctx.profile``. ``ctx.db`` works, and ``ctx.send(number,
    reply)`` writes to people whose 24 hours of WhatsApp are open with this account.
    """

    #: The name of the task (the function's name, or ``name=`` of ``@bot.on_schedule``).
    name: str
    #: The time this run was due, aware, in the time zone of the task.
    scheduled: datetime
    #: Same for the tries of one run: write the work so that doing it again does no harm.
    id: str = ""
    #: The cron expression of the task.
    expression: str = ""
    #: 0 the first time; 1, then 2: Technas plays it again because your code failed the time before. After 3
    #: failures the run is lost (``technas logs`` says so).
    retry: int = 0
    #: How late it is played, after the moment it was due.
    late: timedelta = timedelta(0)
    #: The IANA time zone of the task.
    timezone: str = "UTC"

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "ScheduledRun":
        zone_name = str(event.get("timezone") or "UTC")
        try:
            zone = _schedule_zone(zone_name)
        except ScheduleError:
            zone, zone_name = _utc_holder.utc, "UTC"
        due = event.get("scheduled")
        due = float(due) if isinstance(due, (int, float)) and not isinstance(due, bool) else 0.0
        late = event.get("late")
        retry = event.get("retry")
        return ScheduledRun(name=str(event.get("schedule") or ""), scheduled=datetime.fromtimestamp(due, zone),
                            id=str(event.get("run") or ""), expression=str(event.get("cron") or ""),
                            retry=retry if isinstance(retry, int) and not isinstance(retry, bool) else 0,
                            late=timedelta(seconds=late if isinstance(late, (int, float)) and not isinstance(late, bool)
                                           else 0),
                            timezone=zone_name)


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


def _utf16(text: str) -> int:
    """The length WhatsApp counts: an emoji outside the basic plane is 2."""
    return len(text.encode("utf-16-le")) // 2


@dataclass(frozen=True)
class Choice:
    """One choice of a question: ``Choice("oui", "Oui")``, a button (or a line of a list, beyond 3 choices).
    The person's pick comes back as ``message.choice``."""

    #: What your code receives: lowercase letters, digits and underscores, 40 at most.
    id: str
    #: What the button says, 20 characters at most.
    title: str
    #: A grey line under the title, ``MAX_LIST_DESCRIPTION`` UTF-16 units at most. Only a list shows it: with a
    #: description on any choice, the choices are sent as a list, even 3 or fewer.
    description: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "id", _plain(self.id))
        if self.description is not None:
            if not isinstance(self.description, str) or not self.description.strip() \
                    or _utf16(self.description.strip()) > MAX_LIST_DESCRIPTION:
                raise ReplyError(f"The description of the choice {self.id!r} is a text of 1 to {MAX_LIST_DESCRIPTION} "
                                 "UTF-16 units (an emoji counts 2), or nothing.")
            object.__setattr__(self, "description", self.description.strip())
        if not isinstance(self.id, str) or not _CHOICE_RE.fullmatch(self.id):
            raise ReplyError(f"The id of a choice is 1 to 40 lowercase letters, digits or underscores (got {self.id!r}): "
                             "write e.g. Choice(\"oui\", \"Oui\").")
        _text(self.title, f"The title of the choice {self.id!r}", MAX_CHOICE_TITLE)

    def to_wire(self) -> Dict[str, str]:
        return {"id": self.id, "titre": self.title, **({"description": self.description} if self.description else {})}


@dataclass(frozen=True)
class _Text:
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
    free_text: bool = False
    list_button: Optional[str] = None
    #: In a group: a tap reaches the bot and writes nothing in the group. Elsewhere: an ordinary button.
    silent: bool = False

    @property
    def as_list(self) -> bool:
        """Sent as a list: beyond ``MAX_BUTTONS`` choices, or as soon as one of them has a description."""
        return len(self.choices) > MAX_BUTTONS or any(isinstance(c, Choice) and c.description for c in self.choices)

    def __post_init__(self) -> None:
        _text(self.text, "The question above the choices", MAX_CHOICE_TEXT)
        if not isinstance(self.silent, bool):
            raise ReplyError("silent is True or False: True when, in a group, a tap must reach the bot without "
                             "writing anything in the group (the answers of an exam).")
        if self.list_button is not None:
            if not isinstance(self.list_button, str) or not self.list_button.strip() \
                    or _utf16(self.list_button.strip()) > MAX_LIST_BUTTON:
                raise ReplyError(f"list_button is what the button that opens the list says: 1 to {MAX_LIST_BUTTON} "
                                 "UTF-16 units (an emoji counts 2), or nothing for the usual one.")
            object.__setattr__(self, "list_button", self.list_button.strip())
        if any(not isinstance(choice, Choice) for choice in self.choices):
            raise ReplyError("Each choice is a Choice(id, title), or a keyword: .choices(\"…\", oui=\"Oui\", non=\"Non\").")
        if not 1 <= len(self.choices) <= MAX_CHOICES:
            raise ReplyError(f"A question has 1 to {MAX_CHOICES} choices (up to {MAX_BUTTONS} buttons, then a WhatsApp "
                             f"list); this one has {len(self.choices)}. For more, list them in a text and read the answer "
                             "typed.")
        if self.as_list:
            long = next((c for c in self.choices if _utf16(c.title) > MAX_LIST_ROW), None)
            if long is not None:
                raise ReplyError(f"Beyond {MAX_BUTTONS} choices, or with a description, WhatsApp shows a list, whose "
                                 f"lines hold {MAX_LIST_ROW} units (an emoji counts 2): the title of {long.id!r} is "
                                 "too long there.")
        ids = [choice.id for choice in self.choices]
        twice = sorted({i for i in ids if ids.count(i) > 1})
        if twice:
            raise ReplyError(f"Two choices have the id {twice[0]!r}: give each button its own id.")

    def to_wire(self) -> Dict[str, Any]:
        return {"type": "choix", "texte": self.text, "options": [choice.to_wire() for choice in self.choices],
                **({"libre": True} if self.free_text else {}),
                **({"bouton": self.list_button} if self.list_button else {}),
                **({"silencieux": True} if self.silent else {})}


#: The kinds of file a bot sends, and those that take a caption under them.
_SENT = (MediaKind.IMAGE, MediaKind.DOCUMENT, MediaKind.AUDIO, MediaKind.VIDEO, MediaKind.STICKER)
#: The endings that are surely not a sticker: WhatsApp takes WebP only, and refuses the rest after it took the message.
_NOT_STICKERS = (".gif", ".png", ".jpg", ".jpeg", ".mp4", ".webm", ".tgs", ".json")
_CAPTIONED = (MediaKind.IMAGE, MediaKind.DOCUMENT, MediaKind.VIDEO)


@dataclass(frozen=True)
class Attachment:
    """A file the bot sends, by its address: built by ``Reply.image(…)``, ``.document(…)``, ``.audio(…)``,
    ``.video(…)`` and ``.sticker(…)``. Read back from ``reply.attachments``."""

    #: ``MediaKind.IMAGE``, ``DOCUMENT``, ``AUDIO``, ``VIDEO`` or ``STICKER``.
    kind: MediaKind
    #: Where the file is: ``https://`` only, 2,000 characters at most. It is fetched when the message is sent.
    url: str
    #: The sentence under an image, a video or a document (1,000 characters at most), or ``None``.
    caption: Optional[str] = None
    #: The name the person sees for a document: ``"facture.pdf"``. Or ``None``.
    name: Optional[str] = None

    def __post_init__(self) -> None:
        kind = _constant(_plain(self.kind), MediaKind)
        if kind not in _SENT:
            raise ReplyError(f"A bot sends an image, a document, an audio, a video or a sticker (got "
                             f"{self.kind!r}): write Reply.image(…), .document(…), .audio(…), .video(…) or .sticker(…).")
        object.__setattr__(self, "kind", kind)
        how = f"Reply.{kind}(\"https://example.com/…\")"
        if not isinstance(self.url, str) or not _HTTPS_RE.fullmatch(self.url):
            raise ReplyError(f"The url of {_A[kind]} starts with https:// and has no space (got {self.url!r}): write "
                             f"{how}, with the address the file is read from. A file of your machine must be put "
                             "online first.")
        if len(self.url) > MAX_MEDIA_URL:
            raise ReplyError(f"The url of {_A[kind]} has {len(self.url):,} characters, {MAX_MEDIA_URL:,} at most: "
                             "give a shorter address.")
        if kind == MediaKind.STICKER and _file_name(self.url).lower().endswith(_NOT_STICKERS):
            raise ReplyError(f"A sticker is a WebP file, 512 × 512 (got {_file_name(self.url)!r}): give the address of a "
                             ".webp, or send this file with Reply.image(…) or .video(…).")
        if self.caption is not None:
            if kind == MediaKind.STICKER:
                raise ReplyError("A sticker has no caption: write the sentence in a text before it, "
                                 "Reply.text(\"…\").sticker(\"https://…\").")
            if kind not in _CAPTIONED:
                raise ReplyError("An audio has no caption: write the sentence in a text before it, "
                                 "Reply.text(\"…\").audio(\"https://…\").")
            _text(self.caption, f"The caption of {_A[kind]}", MAX_CAPTION,
                  empty=f"leave it out, {how}, or write the sentence the person reads under it.")
        if self.name is not None:
            if kind != MediaKind.DOCUMENT:
                raise ReplyError(f"Only a document has a name: write Reply.document(\"https://…\", name=\"facture.pdf\"), "
                                 f"and {how} without name.")
            _text(self.name, "The name of a document", MAX_MEDIA_NAME,
                  empty="leave it out, or write the name the person sees, e.g. name=\"facture.pdf\".")

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"type": "media", "genre": str(self.kind), "url": self.url}
        if self.caption is not None:
            wire["legende"] = self.caption
        if self.name is not None:
            wire["nom"] = self.name
        return wire


#: The card styles Technas draws (``Reply.card``), the free ones first: six plain ones (« Sobre », a background
#: drawn by Technas), then the patterned ones. The last eight are the premium ones (« ÉDITION RARE » on the card):
#: which person may have them is your bot's choice.
CARD_STYLES = ("blanc", "noir", "bleu-nuit", "sable", "gris-perle", "ligne",
               "kente", "bogolan", "indigo", "wax", "savane", "nuit", "emeraude", "terracotta", "billet", "sport",
               "sahel", "lagune", "or", "argent", "holo", "neon", "medaille", "trophee", "kente-royal", "aurore")
CARD_PREMIUM_STYLES = CARD_STYLES[-8:]
CARD_FORMATS = ("vertical", "carre")
#: ``"resultat"`` (0.22.0): a result (a quiz, a session) with its own ``overline``, ``footer`` and ``note``.
CARD_FAMILIES = ("niveau", "serie", "progression", "examen", "theme", "resultat")
MAX_CARD_NAME, MAX_CARD_BIG, MAX_CARD_LANGUAGE, MAX_CARD_DETAIL = 120, 24, 30, 60
MAX_CARD_FIGURES, MAX_CARD_LABEL, MAX_CARD_VALUE = 3, 20, 12
MAX_CARD_OVERLINE, MAX_CARD_FOOTER, MAX_CARD_NOTE = 30, 40, 60
#: Never on a card, whatever the case or the accents: a card is an estimate, not a certificate.
CARD_FORBIDDEN_WORDS = ("certifi", "diplome", "toeic")
#: The languages of the words Technas adds to a card or a report (« Identité vérifiée », the QR caption, the
#: headings of a report): ``ui_language``. ``None``: French.
CARD_UI_LANGUAGES = ("fr", "en", "es", "de", "pt", "it")
#: A report (``Reply.report``): 1 to 200 questions, a skill of 40 characters, a file name of 60.
MAX_REPORT_QUESTIONS, MAX_REPORT_SKILL, MAX_REPORT_FILE_NAME = 200, 40, 60
#: A conversation report (``ConversationReport``): its topic and skill names, its skills, its errors, and the three
#: texts of an error.
MAX_CONVERSATION_SKILLS, MAX_CONVERSATION_ERRORS = 8, 12
MAX_ERROR_SAID, MAX_ERROR_BETTER, MAX_ERROR_WHY = 200, 200, 300
#: 0.53.0: a short comment under a skill, the area to work on, one or two tips.
MAX_SKILL_COMMENT, MAX_IMPROVE, MAX_CONVERSATION_TIPS, MAX_TIP = 160, 200, 2, 240
_REPORT_FILE_NAME = re.compile(r"^[\w .()-]{1,56}\.pdf$")


def _ui_language(value: Any, where: str) -> Optional[str]:
    if value is None:
        return None
    if value not in CARD_UI_LANGUAGES:
        raise ReplyError(f"{where}: ui_language is one of {', '.join(CARD_UI_LANGUAGES)} (or None: French), not "
                         f"{value!r}.")
    return str(value)


def _forbidden_word(text: str) -> Optional[str]:
    flat = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    return next((w for w in CARD_FORBIDDEN_WORDS if w in flat), None)


def card_models() -> Tuple[str, ...]:
    """Every model ``Reply.card`` takes, style then format: ``"kente-vertical"``, ``"kente-royal-carre"``…"""
    return tuple(f"{s}-{f}" for s in CARD_STYLES for f in CARD_FORMATS)


class TestMode(_Constant):
    """How a test was taken, written on the page that confirms a card or a report (``TestRun.mode``)."""

    #: Answered in writing (WhatsApp messages and buttons).
    WRITTEN = "ecrit"
    #: Answered aloud, during a voice call.
    CALL = "appel"
    #: Listening questions: audios sent, answers written.
    LISTENING = "oreille"


TestMode.__test__ = False  # type: ignore[attr-defined]  # a name pytest would otherwise try to collect

#: A test run (``TestRun``): 1 to 200 questions, 8 skills at most, a skill name of 40 characters.
MAX_RUN_QUESTIONS, MAX_RUN_SKILLS, MAX_RUN_SKILL = 200, 8, 40


@dataclass(frozen=True)
class SkillScore:
    """The score of one skill in a test run: ``SkillScore("Écoute", 7, 10)`` (7 right out of 10 asked)."""

    __test__ = False

    name: str
    correct: int
    asked: int

    def __post_init__(self) -> None:
        _text(self.name, "The name of a skill", MAX_RUN_SKILL, empty="write it, e.g. \"Écoute\".")
        for what in ("correct", "asked"):
            value = getattr(self, what)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ReplyError(f"SkillScore.{what} is a whole number, not {_kind(value)}.")
        if self.asked < 1:
            raise ReplyError(f"SkillScore.asked is 1 or more, not {self.asked!r}.")
        if not 0 <= self.correct <= self.asked:
            raise ReplyError(f"SkillScore.correct is between 0 and asked ({self.asked}), not {self.correct!r}.")
        if _forbidden_word(self.name):
            raise ReplyError(f"A test run never says « certifié », « diplôme » or « TOEIC » (found {self.name!r}).")

    def to_wire(self) -> List[Any]:
        return [self.name, self.correct, self.asked]


@dataclass(frozen=True)
class TestRun:
    """How the test went, joined to a card or a report (``run=``) and shown on the public page that confirms it:
    the mode, the number of questions, the total time, the score per skill, and whether the person's WhatsApp read
    receipts were on. Never a question, an option or an answer.

    ``TestRun(TestMode.WRITTEN, 20, total_seconds=540, skills=[SkillScore("Écoute", 7, 10)], read_receipts=True)``.
    The time counts from the moment each question was READ when read receipts are on, from the moment it was SENT
    when they are off (``read_receipts=False``); ``None``: not known."""

    __test__ = False

    mode: TestMode
    questions: int
    #: The total time in seconds, rounded to the whole second (to the even one on a half); ``None``: not measured.
    total_seconds: Optional[float] = None
    #: 8 at most.
    skills: Tuple[SkillScore, ...] = ()
    #: ``True``/``False``: the person's WhatsApp read receipts were on/off; ``None``: not known.
    read_receipts: Optional[bool] = None

    def __post_init__(self) -> None:
        try:
            mode = TestMode(self.mode)
        except ValueError:
            raise ReplyError(f"TestRun.mode is a TestMode (WRITTEN, CALL, LISTENING), not {self.mode!r}.") from None
        object.__setattr__(self, "mode", mode)
        if isinstance(self.questions, bool) or not isinstance(self.questions, int) \
                or not 1 <= self.questions <= MAX_RUN_QUESTIONS:
            raise ReplyError(f"TestRun.questions is a whole number from 1 to {MAX_RUN_QUESTIONS}, not "
                             f"{self.questions!r}.")
        if self.total_seconds is not None and (isinstance(self.total_seconds, bool)
                                               or not isinstance(self.total_seconds, (int, float))
                                               or not 0 <= self.total_seconds <= 7 * 86400):
            raise ReplyError(f"TestRun.total_seconds is between 0 and a week, or None, not {self.total_seconds!r}.")
        if isinstance(self.skills, (str, SkillScore)):
            raise ReplyError("TestRun.skills is a list of SkillScore(name, correct, asked).")
        skills = tuple(self.skills)
        if len(skills) > MAX_RUN_SKILLS or not all(isinstance(s, SkillScore) for s in skills):
            raise ReplyError(f"TestRun.skills lists {MAX_RUN_SKILLS} SkillScore(name, correct, asked) at most.")
        object.__setattr__(self, "skills", skills)
        if self.read_receipts is not None and not isinstance(self.read_receipts, bool):
            raise ReplyError(f"TestRun.read_receipts is True, False or None, not {_kind(self.read_receipts)}.")

    def to_wire(self) -> Dict[str, Any]:
        return {"mode": self.mode.value, "questions": self.questions,
                "temps_total_s": None if self.total_seconds is None else int(round(self.total_seconds)),
                "competences": [s.to_wire() for s in self.skills], "lecture": self.read_receipts}


def _run(value: Any, where: str) -> Optional[TestRun]:
    if value is not None and not isinstance(value, TestRun):
        raise ReplyError(f"{where}: run is a TestRun(mode, questions, …) or None, not {_kind(value)}.")
    return value


@dataclass(frozen=True)
class Card:
    """An image Technas draws for the bot and sends: a share card (a level, a streak, a progress). Built by
    ``Reply.card(…)``. The bot gives the words; the background, the fonts, the contrast and the shortening of a
    long name are Technas's. The card is drawn after your code answered: it costs nothing of your timeout.
    Opened account by account: elsewhere it is not sent, and your journal says so."""

    #: ``"kente-vertical"`` (1080×1920, a WhatsApp status) or ``"kente-carre"`` (1080×1080): a style of
    #: ``CARD_STYLES``, then the format (``card_models()``).
    model: str
    #: ``"niveau"``, ``"serie"``, ``"progression"``, ``"examen"``, ``"theme"`` or ``"resultat"``: the title.
    family: str
    #: The name written on the card, as the person gave it: ``"Akossiwa Mawuénam KPODAR"``.
    name: str
    #: The big text: ``"B2"``, ``"30"``, ``"A2 → B1"``.
    big: str
    #: ``"Anglais"``.
    language: str
    #: One line under the big text, or ``None``.
    detail: Optional[str] = None
    #: Up to 3 pairs ``("Écoute", "78 %")``.
    figures: Tuple[Tuple[str, str], ...] = ()
    #: The date written on the card; ``None``: the day it is drawn.
    on: Optional[date] = None
    #: The sentence under the image, or ``None``.
    caption: Optional[str] = None
    #: ``"resultat"`` only: the title above the big text (``"SÉANCE DU JOUR"``), 30 characters; ``None``: « RÉSULTAT ».
    overline: Optional[str] = None
    #: ``"resultat"`` only: the foot of the card. ``None``: « niveau estimé »; ``""``: the date alone; else this
    #: text, 40 characters.
    footer: Optional[str] = None
    #: ``"resultat"`` only: one short line (``"Questions de niveau A2 à B1"``), 60 characters. Never dropped: when
    #: room runs short, the language joins it (« Anglais · questions de niveau A2 à B1 »).
    note: Optional[str] = None
    #: ``True``: Technas prints a QR code to a public page that confirms what the card says (``bot.technas.fr/v/…``,
    #: a long random address, never indexed) and, ONLY when Technas Identity verified this person, writes the name
    #: read on their document next to an « Identité vérifiée » seal instead of ``name``. Not verified: ``name``, no
    #: seal. The code never says who is verified: Technas reads it (``ctx.identity`` says it to the code).
    verifiable: bool = False
    #: The language of the words Technas adds (the seal, the QR caption): ``CARD_UI_LANGUAGES``; ``None``: French.
    ui_language: Optional[str] = None
    #: How the test went (``TestRun``), shown on the page that confirms the card; ``None``: nothing said.
    run: Optional[TestRun] = None

    def __post_init__(self) -> None:
        if not isinstance(self.verifiable, bool):
            raise ReplyError(f"verifiable is True or False, not {_kind(self.verifiable)}.")
        _run(self.run, "Reply.card(…)")
        object.__setattr__(self, "ui_language", _ui_language(self.ui_language, "Reply.card(…)"))
        if self.model not in card_models():
            raise ReplyError(f"Unknown card model {self.model!r}: a style ({', '.join(CARD_STYLES)}), then "
                             f"-vertical or -carre, e.g. \"kente-vertical\".")
        if self.family not in CARD_FAMILIES:
            raise ReplyError(f"Unknown card family {self.family!r}: one of {', '.join(CARD_FAMILIES)}.")
        _text(self.name, "The name on a card", MAX_CARD_NAME, empty="write the name the person confirmed.")
        _text(self.big, "The big text of a card", MAX_CARD_BIG, empty="write the level, e.g. \"B2\".")
        _text(self.language, "The language of a card", MAX_CARD_LANGUAGE, empty="write it, e.g. \"Anglais\".")
        if self.detail is not None:
            _text(self.detail, "The detail of a card", MAX_CARD_DETAIL, empty="leave it out.")
        figures = tuple(tuple(pair) for pair in self.figures)
        if len(figures) > MAX_CARD_FIGURES or any(len(pair) != 2 for pair in figures):
            raise ReplyError(f"A card has {MAX_CARD_FIGURES} figures at most, each a pair (\"Écoute\", \"78 %\").")
        for label, value in figures:
            _text(label, "The label of a figure", MAX_CARD_LABEL, empty="write it, e.g. \"Écoute\".")
            _text(value, "The value of a figure", MAX_CARD_VALUE, empty="write it, e.g. \"78 %\".")
        object.__setattr__(self, "figures", figures)
        if self.on is not None and not isinstance(self.on, date):
            raise ReplyError(f"The date of a card is a datetime.date, not {_kind(self.on)}.")
        if self.caption is not None:
            _text(self.caption, "The caption of a card", MAX_CAPTION, empty="leave it out.")
        given = [f for f in ("overline", "footer", "note") if getattr(self, f) is not None]
        if given and self.family != "resultat":
            raise ReplyError(f"{', '.join(given)}: for a family=\"resultat\" card only. A {self.family!r} card keeps "
                             "its title and « niveau estimé »: leave them out.")
        if self.overline is not None:
            _text(self.overline, "The overline of a card", MAX_CARD_OVERLINE,
                  empty="leave it out (the card says « RÉSULTAT »).")
        if self.footer is not None:
            if not isinstance(self.footer, str):
                raise ReplyError(f"The footer of a card is a str, not {_kind(self.footer)}.")
            if len(self.footer) > MAX_CARD_FOOTER:
                raise ReplyError(f"The footer of a card has {len(self.footer):,} characters, {MAX_CARD_FOOTER} at "
                                 "most: shorten it.")
        if self.note is not None:
            _text(self.note, "The note of a card", MAX_CARD_NOTE, empty="leave it out.")
        for text in (self.name, self.big, self.language, self.detail, self.caption, self.overline, self.footer,
                     self.note, *(t for pair in figures for t in pair)):
            word = _forbidden_word(text) if text else None
            if word:
                raise ReplyError(f"A card never says « certifié », « diplôme » or « TOEIC » (found {text!r}): it is "
                                 "an estimate. Write « niveau estimé », or « résultat ».")

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"type": "carte", "modele": self.model, "famille": self.family, "nom": self.name,
                                "grand": self.big, "langue": self.language}
        if self.detail is not None:
            wire["detail"] = self.detail
        if self.figures:
            wire["chiffres"] = [list(pair) for pair in self.figures]
        if self.on is not None:
            wire["date"] = self.on.isoformat()
        if self.caption is not None:
            wire["legende"] = self.caption
        if self.overline is not None:
            wire["surtitre"] = self.overline
        if self.footer is not None:
            wire["mention"] = self.footer
        if self.note is not None:
            wire["note"] = self.note
        if self.verifiable:
            wire["verifiable"] = True
        if self.ui_language is not None:
            wire["langue_interface"] = self.ui_language
        if self.run is not None:
            wire["deroule"] = self.run.to_wire()
        return wire


@dataclass(frozen=True)
class ReportQuestion:
    """One line of a report: the number of the question, the SKILL it measured (« Écoute », « Grammaire »), right or
    wrong, and the time spent. Never the question, its options, the answer or the correction: a report must not
    let anyone copy the test."""

    number: int
    skill: str
    correct: bool
    #: Seconds between the question sent and the answer received; ``None``: not measured.
    seconds: Optional[float] = None
    #: The topic of the question, in the reader's language (« Logement », « Santé »), shown in its own column;
    #: ``None``: no topic. A topic, never the question itself.
    topic: Optional[str] = None

    def __post_init__(self) -> None:
        if isinstance(self.number, bool) or not isinstance(self.number, int) or not 1 <= self.number <= 999:
            raise ReplyError(f"ReportQuestion.number is a whole number from 1 to 999, not {self.number!r}.")
        _text(self.skill, "The skill of a report line", MAX_REPORT_SKILL, empty="write it, e.g. \"Écoute\".")
        if not isinstance(self.correct, bool):
            raise ReplyError(f"ReportQuestion.correct is True or False, not {_kind(self.correct)}.")
        if self.seconds is not None:
            if isinstance(self.seconds, bool) or not isinstance(self.seconds, (int, float)) \
                    or not 0 <= self.seconds <= 86400:
                raise ReplyError(f"ReportQuestion.seconds is between 0 and 86400, or None, not {self.seconds!r}.")
        if self.topic is not None:
            _text(self.topic, "The topic of a report line", MAX_REPORT_SKILL, empty="write it, or leave it None.")
        for text in (self.skill, self.topic or ""):
            if _forbidden_word(text):
                raise ReplyError(f"A report never says « certifié », « diplôme » or « TOEIC » (found {text!r}).")

    def to_wire(self) -> List[Any]:
        line = [self.number, self.skill, self.correct, None if self.seconds is None else int(round(self.seconds))]
        return line + [self.topic] if self.topic is not None else line


@dataclass(frozen=True)
class ConversationError:
    """One error a conversation report shows: what the person ``said``, the ``better`` way to say it, and ``why``."""

    said: str
    better: str
    why: str

    def __post_init__(self) -> None:
        for value, what, most in ((self.said, "said", MAX_ERROR_SAID), (self.better, "better", MAX_ERROR_BETTER),
                                  (self.why, "why", MAX_ERROR_WHY)):
            _text(value, f"ConversationError.{what}", most, empty="write it.")

    def to_wire(self) -> List[str]:
        return [self.said, self.better, self.why]


@dataclass(frozen=True)
class ConversationReport:
    """The assessment of a CONVERSATION, in place of the questions of a report: the ``topic``, each skill assessed
    with its estimated level (``skills=[("Vocabulaire", "B1")]``), the ``strong_point``, the ``sentences`` the person
    said, the length (``seconds``), and each error with its better form and why (``errors``). The pages after page 1
    show them; the public page that confirms the report keeps the topic, the skills and the NUMBER of errors, never
    what the person said. ``error_count``: the number of errors when ``errors`` lists only some of them.
    A skill may carry a short comment (``("Grammaire", "A2", "The simple present is still to settle.")``);
    ``improve`` is the area to work on and ``tips`` one or two tips. They speak of the person only, never of
    the questions or the prompts of the bot, and the public page keeps none of them."""

    topic: Optional[str] = None
    skills: Sequence[Tuple[str, str]] = ()
    errors: Sequence[ConversationError] = ()
    strong_point: Optional[str] = None
    sentences: Optional[int] = None
    seconds: Optional[int] = None
    error_count: Optional[int] = None
    improve: Optional[str] = None
    tips: Sequence[str] = ()

    def __post_init__(self) -> None:
        if self.topic is not None:
            _text(self.topic, "The topic of a conversation report", MAX_REPORT_SKILL, empty="write it, or leave it None.")
        if self.strong_point is not None:
            _text(self.strong_point, "The strong point of a conversation report", MAX_REPORT_SKILL,
                  empty="write it, or leave it None.")
        skills = tuple(tuple(pair) for pair in self.skills)
        if len(skills) > MAX_CONVERSATION_SKILLS or any(len(pair) not in (2, 3) for pair in skills):
            raise ReplyError(f"A conversation report has {MAX_CONVERSATION_SKILLS} skills at most, each "
                             "(\"Vocabulaire\", \"B1\") or (\"Vocabulaire\", \"B1\", \"a short comment\").")
        for name, level, *comment in skills:
            _text(name, "The name of a skill", MAX_REPORT_SKILL, empty="write it, e.g. \"Grammaire\".")
            _text(level, "The level of a skill", MAX_CARD_BIG, empty="write it, e.g. \"B1\".")
            for c in comment:
                _text(c, "The comment of a skill", MAX_SKILL_COMMENT, empty="write it, or give the pair only.")
        if self.improve is not None:
            _text(self.improve, "The area to work on", MAX_IMPROVE, empty="write it, or leave it None.")
        tips = tuple(self.tips) if not isinstance(self.tips, str) else None
        if tips is None or len(tips) > MAX_CONVERSATION_TIPS:
            raise ReplyError(f"ConversationReport.tips is a list of {MAX_CONVERSATION_TIPS} tips at most.")
        for tip in tips:
            _text(tip, "A tip", MAX_TIP, empty="write it.")
        object.__setattr__(self, "tips", tips)
        object.__setattr__(self, "skills", skills)
        errors = tuple(self.errors)
        if len(errors) > MAX_CONVERSATION_ERRORS or not all(isinstance(e, ConversationError) for e in errors):
            raise ReplyError(f"A conversation report lists {MAX_CONVERSATION_ERRORS} errors at most, each a "
                             "ConversationError(said, better, why).")
        object.__setattr__(self, "errors", errors)
        for value, what, most in ((self.sentences, "sentences", 9999), (self.seconds, "seconds", 10 * 86400),
                                  (self.error_count, "error_count", 999)):
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= most):
                raise ReplyError(f"ConversationReport.{what} is a whole number from 0 to {most}, or None, "
                                 f"not {value!r}.")
        for text in (self.topic or "", self.strong_point or "", self.improve or "", *tips,
                     *(t for pair in skills for t in pair),
                     *(t for e in errors for t in e.to_wire())):
            if _forbidden_word(text):
                raise ReplyError(f"A report never says « certifié », « diplôme » or « TOEIC » (found {text!r}).")

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {}
        for key, value in (("theme", self.topic), ("point_fort", self.strong_point), ("phrases", self.sentences),
                           ("duree_s", self.seconds), ("nombre_d_erreurs", self.error_count), ("axe", self.improve)):
            if value is not None:
                wire[key] = value
        if self.skills:
            wire["criteres"] = [list(pair) for pair in self.skills]
        if self.errors:
            wire["erreurs"] = [e.to_wire() for e in self.errors]
        if self.tips:
            wire["conseils"] = list(self.tips)
        return wire


@dataclass(frozen=True)
class Report:
    """A PDF Technas draws for the bot and sends as a document: a level report. Built by ``Reply.report(…)``.

    Page 1 is the result, in the style of the share card (``style``, one of ``CARD_STYLES``) with the total time;
    the next pages list each question: its number, the skill measured, right or wrong, the time spent; the last
    one ends with the signature, the identity line (« Identité vérifiée par Technas Identity le … » only when
    Technas Identity verified this person, else « Identité non vérifiée ») and a QR code to the public page that
    confirms the report (``verifiable``). Never a question, an option, an answer or a correction of a TEST; a
    conversation report (``conversation``) shows its own errors, with their better form, to the person. It says
    « niveau estimé » (``estimate``) or « résultat d'entraînement », never « certifié ». Drawn after the turn."""

    style: str
    name: str
    big: str
    language: str
    questions: Tuple[ReportQuestion, ...]
    overline: Optional[str] = None
    detail: Optional[str] = None
    figures: Tuple[Tuple[str, str], ...] = ()
    on: Optional[date] = None
    #: ``None``: the sum of the measured times.
    total_seconds: Optional[int] = None
    #: ``True``: a level estimate (« niveau estimé »); ``False``: « résultat d'entraînement ».
    estimate: bool = True
    note: Optional[str] = None
    caption: Optional[str] = None
    #: The name the person sees (``"niveau-anglais.pdf"``); ``None``: chosen by Technas.
    file_name: Optional[str] = None
    ui_language: Optional[str] = None
    verifiable: bool = True
    #: How the test went (``TestRun``), shown on the page that confirms the report; ``None``: nothing said.
    run: Optional[TestRun] = None
    #: A conversation assessed (``ConversationReport``) in place of the questions, which may then be empty.
    conversation: Optional[ConversationReport] = None

    def __post_init__(self) -> None:
        _run(self.run, "Reply.report(…)")
        if self.conversation is not None and not isinstance(self.conversation, ConversationReport):
            raise ReplyError("conversation is a ConversationReport(topic=…, skills=…, errors=…), or None.")
        if self.style not in CARD_STYLES:
            raise ReplyError(f"Unknown report style {self.style!r}: one of {', '.join(CARD_STYLES)}.")
        _text(self.name, "The name on a report", MAX_CARD_NAME, empty="write the name the person confirmed.")
        _text(self.big, "The big text of a report", MAX_CARD_BIG, empty="write the level, e.g. \"B2\".")
        _text(self.language, "The language of a report", MAX_CARD_LANGUAGE, empty="write it, e.g. \"Anglais\".")
        questions = tuple(self.questions)
        least = 0 if self.conversation is not None else 1
        if not least <= len(questions) <= MAX_REPORT_QUESTIONS or not all(isinstance(q, ReportQuestion)
                                                                           for q in questions):
            raise ReplyError(f"A report lists 1 to {MAX_REPORT_QUESTIONS} questions, each a ReportQuestion(number, "
                             "skill, correct, seconds) (none with a conversation=ConversationReport(…)).")
        object.__setattr__(self, "questions", questions)
        figures = tuple(tuple(pair) for pair in self.figures)
        if len(figures) > MAX_CARD_FIGURES or any(len(pair) != 2 for pair in figures):
            raise ReplyError(f"A report has {MAX_CARD_FIGURES} figures at most, each a pair (\"Écoute\", \"78 %\").")
        for label, value in figures:
            _text(label, "The label of a figure", MAX_CARD_LABEL, empty="write it, e.g. \"Écoute\".")
            _text(value, "The value of a figure", MAX_CARD_VALUE, empty="write it, e.g. \"78 %\".")
        object.__setattr__(self, "figures", figures)
        for value, what, most in ((self.overline, "overline", MAX_CARD_OVERLINE), (self.detail, "detail", MAX_CARD_DETAIL),
                                  (self.note, "note", MAX_CARD_NOTE), (self.caption, "caption", MAX_CAPTION)):
            if value is not None:
                _text(value, f"The {what} of a report", most, empty="leave it out.")
        if self.on is not None and not isinstance(self.on, date):
            raise ReplyError(f"The date of a report is a datetime.date, not {_kind(self.on)}.")
        if self.total_seconds is not None and (isinstance(self.total_seconds, bool) or not isinstance(self.total_seconds, int)
                                               or not 0 <= self.total_seconds <= 7 * 86400):
            raise ReplyError(f"total_seconds is a whole number of seconds (0 to a week), or None, not {self.total_seconds!r}.")
        for flag in ("estimate", "verifiable"):
            if not isinstance(getattr(self, flag), bool):
                raise ReplyError(f"{flag} is True or False, not {_kind(getattr(self, flag))}.")
        if self.file_name is not None and (not isinstance(self.file_name, str)
                                           or not _REPORT_FILE_NAME.match(self.file_name)):
            raise ReplyError(f"file_name ends with .pdf, {MAX_REPORT_FILE_NAME} characters at most (letters, digits, "
                             "spaces, . ( ) - _), e.g. \"niveau-anglais.pdf\".")
        object.__setattr__(self, "ui_language", _ui_language(self.ui_language, "Reply.report(…)"))
        for text in (self.name, self.big, self.language, self.overline, self.detail, self.note, self.caption,
                     *(t for pair in figures for t in pair)):
            word = _forbidden_word(text) if text else None
            if word:
                raise ReplyError(f"A report never says « certifié », « diplôme » or « TOEIC » (found {text!r}): it is "
                                 "an estimate. Write « niveau estimé », or « résultat ».")

    @property
    def total(self) -> int:
        """The total time written on page 1, in seconds."""
        if self.total_seconds is not None:
            return self.total_seconds
        return int(round(sum(q.seconds or 0 for q in self.questions)))

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"type": "rapport", "style": self.style, "nom": self.name, "grand": self.big,
                                "langue": self.language, "questions": [q.to_wire() for q in self.questions],
                                "temps_total_s": self.total, "estime": self.estimate, "verifiable": self.verifiable}
        for key, value in (("surtitre", self.overline), ("detail", self.detail), ("note", self.note),
                           ("legende", self.caption), ("fichier", self.file_name),
                           ("langue_interface", self.ui_language)):
            if value is not None:
                wire[key] = value
        if self.figures:
            wire["chiffres"] = [list(pair) for pair in self.figures]
        if self.on is not None:
            wire["date"] = self.on.isoformat()
        if self.run is not None:
            wire["deroule"] = self.run.to_wire()
        if self.conversation is not None:
            wire["conversation"] = self.conversation.to_wire()
        return wire


_A = {MediaKind.IMAGE: "an image", MediaKind.DOCUMENT: "a document", MediaKind.AUDIO: "an audio",
      MediaKind.VIDEO: "a video", MediaKind.STICKER: "a sticker"}


def _bubbles(value: Any, where: str) -> "Bubbles":
    """A ``Bubbles``, from the member or its text; anything else is refused with what to write."""
    try:
        return value if isinstance(value, Bubbles) else Bubbles(value)
    except ValueError:
        raise ReplyError(f"{where}: Bubbles.SEPARATE (the texts in one bubble of their own), Bubbles.JOINED (the "
                         "texts inside the next bubble) or Bubbles.PER_TEXT (one bubble per text, each one billed), "
                         f"not {value!r}.") from None


def _quote_id(value: Any) -> Optional[str]:
    """The id to quote, from a ``Message``, a ``Quoted`` or a text. ``None``: a message without id."""
    if isinstance(value, Message):
        return value.id      # no id (a channel that gives none): nothing is quoted, the reply leaves as it is
    if isinstance(value, Quoted):
        value = value.id
    if not isinstance(value, str) or not value.strip():
        raise ReplyError(f"Quote a message, or its id: Reply.text(\"…\").quote(message), or .quote(message.reply_to), "
                         f"not {_kind(value)}.")
    if len(value) > MAX_QUOTE:
        raise ReplyError(f"The id of the message quoted has {len(value):,} characters, {MAX_QUOTE} at most: give "
                         "message.id as you received it.")
    return value


_Action = Union[_Text, Link, _Handoff, _Ask, Attachment, Card, Report]


class _TextCall(typing.Protocol):
    def __call__(self, text: str) -> "Reply": ...


class _ChoicesCall(typing.Protocol):
    def __call__(self, text: str, *choices: Choice, free_text: bool = False, list_button: Optional[str] = None,
                 silent: bool = False, **titles: str) -> "Reply": ...


class _GroupCall(typing.Protocol):
    def __call__(self) -> "Reply": ...


class _CaptionedCall(typing.Protocol):
    def __call__(self, url: str, *, caption: Optional[str] = None) -> "Reply": ...


class _DocumentCall(typing.Protocol):
    def __call__(self, url: str, *, name: Optional[str] = None, caption: Optional[str] = None) -> "Reply": ...


class _AudioCall(typing.Protocol):
    def __call__(self, url: str) -> "Reply": ...


class _CardCall(typing.Protocol):
    def __call__(self, model: str, *, family: str, name: str, big: str, language: str,
                 detail: Optional[str] = None, figures: Iterable[Tuple[str, str]] = (), on: Optional[date] = None,
                 caption: Optional[str] = None, overline: Optional[str] = None, footer: Optional[str] = None,
                 note: Optional[str] = None, verifiable: bool = False, ui_language: Optional[str] = None,
                 run: Optional[TestRun] = None) -> "Reply": ...


class _ReportCall(typing.Protocol):
    def __call__(self, style: str, *, name: str, big: str, language: str, questions: Iterable[ReportQuestion],
                 overline: Optional[str] = None, detail: Optional[str] = None,
                 figures: Iterable[Tuple[str, str]] = (), on: Optional[date] = None,
                 total_seconds: Optional[int] = None, estimate: bool = True, note: Optional[str] = None,
                 caption: Optional[str] = None, file_name: Optional[str] = None, ui_language: Optional[str] = None,
                 verifiable: bool = True, run: Optional[TestRun] = None,
                 conversation: Optional[ConversationReport] = None) -> "Reply": ...


class _QuoteCall(typing.Protocol):
    def __call__(self, message: Union["Message", Quoted, str]) -> "Reply": ...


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

        Reply.image("https://example.com/menu.jpg", caption="Le menu").document("https://…", name="facture.pdf")
        Reply.text("Bien reçu.").quote(message)

    5 actions at most, 2 links at most, 3 files at most. ``choices`` and ``handoff`` end the reply.
    """

    actions: Tuple[_Action, ...] = ()
    #: The id of the message this reply answers in particular (set by ``.quote(…)``), or ``None``.
    quoted: Optional[str] = None
    #: The key given to ``.track(key)``: WhatsApp's statuses of the last message of this reply reach
    #: ``@bot.on_status`` with it. ``None``: not tracked.
    tracked: Optional[str] = None
    #: ``Bubbles.JOINED``, ``Bubbles.SEPARATE``, ``Bubbles.PER_TEXT``, or ``None``: the run's or the bot's choice.
    bubbles: Optional[Bubbles] = None
    #: In a group, who reads each part, one ``Audience`` per action: ``Audience.GROUP`` unless ``.privately()``
    #: marked it ``Audience.PRIVATE`` or ``.only_to_sender()`` marked it ``Audience.SENDER``. Outside a group everything goes to the conversation, as before.
    audiences: Tuple[Audience, ...] = ()
    #: The sentence left in the group for what leaves in private (``.privately(notice=…)``), or ``None``: Technas
    #: writes its own.
    notice: Optional[str] = None
    #: The name under which Technas keeps the first message of this reply (``.keep(Handle(…))``), or ``None``.
    kept: Optional[Handle] = None
    #: Set by ``.close_group()`` and ``.open_group()``; read it with ``.closes_group`` and ``.opens_group``.
    _writing: Optional[_Writing] = None
    #: Set by ``Reply.silence()``; read it with ``.says_nothing``.
    _nothing: bool = False

    def __post_init__(self) -> None:
        if self._nothing and (self.actions or self.quoted is not None or self.tracked is not None or self.kept is not None
                              or self._writing is not None or self.notice is not None or self.bubbles is not None):
            raise ReplyError("Reply.silence() stands alone: the person receives nothing, so nothing can follow it. "
                             "To say something, start with Reply.text(\"…\").")
        if self.bubbles is not None:
            object.__setattr__(self, "bubbles", _bubbles(self.bubbles, "Reply.with_bubbles(…)"))
        actions = tuple(self.actions)
        object.__setattr__(self, "actions", actions)
        audiences = tuple(self.audiences) or (Audience.GROUP,) * len(actions)
        if len(audiences) != len(actions) or any(not isinstance(one, Audience) for one in audiences):
            raise ReplyError("Reply(audiences=…) is one Audience per part of the reply (Audience.GROUP, "
                             "Audience.PRIVATE or Audience.SENDER). Write reply.privately() or reply.only_to_sender() "
                             "rather than building it by hand.")
        object.__setattr__(self, "audiences", audiences)
        if self.notice is not None:
            _text(self.notice, "The notice of .privately(notice=…)", MAX_NOTICE,
                  empty="leave it out (Technas then writes a short sentence in the group), or write the sentence "
                        "the group reads, e.g. notice=\"Awa, je te l'ai envoyée en privé.\".")
        if self.kept is not None and not isinstance(self.kept, Handle):
            raise ReplyError(f"reply.keep(…) takes a Handle, e.g. reply.keep(Handle(\"question-3\")), not "
                             f"{_kind(self.kept)}.")
        if self.kept is not None and audiences and audiences[0] is Audience.SENDER:
            raise ReplyError("reply.keep(…) names the first message of the reply, and .only_to_sender() shows that one to "
                             "one person: it cannot be replaced later. Keep the message of the group in a reply that "
                             "starts with it.")
        if self._writing is not None and not isinstance(self._writing, _Writing):
            raise ReplyError("Close or open a group with Reply.close_group() and Reply.open_group().")
        if any(not isinstance(action, (_Text, Link, _Handoff, _Ask, Attachment, Card, Report, Payment)) for action in actions):
            raise ReplyError("Build a reply with Reply.text(…), .link(…), .image(…), .document(…), .audio(…), "
                             ".video(…), .sticker(…), .card(…), .report(…), .choices(…) and .handoff(…).")
        if self.quoted is not None:
            object.__setattr__(self, "quoted", _quote_id(self.quoted))
        if self.tracked is not None:
            object.__setattr__(self, "tracked", _key(self.tracked, "Reply.track(key)"))
        for action in actions[:-1]:
            if isinstance(action, _Handoff):
                raise ReplyError("Nothing can follow a hand-off: it ends the reply. Put texts and links BEFORE .handoff(…).")
            if isinstance(action, _Ask):
                raise ReplyError("Nothing can follow choices: the buttons are the last thing the person sees. "
                                 "Put texts and links BEFORE .choices(…).")
        if len(actions) + (self._writing is not None) > MAX_ACTIONS:
            raise ReplyError(f"A reply has {MAX_ACTIONS} actions at most (texts, links, choices and hand-off together, "
                             f"and closing or opening a group); this is the {len(actions) + (self._writing is not None)}th. "
                             "Put several sentences in one text.")
        if sum(1 for action in actions if isinstance(action, Link)) > MAX_LINKS:
            raise ReplyError(f"A reply has {MAX_LINKS} links at most; this is the {MAX_LINKS + 1}rd. "
                             "Keep the two that matter, or write the address in a text.")
        if sum(1 for action in actions if isinstance(action, (Attachment, Card, Report))) > MAX_ATTACHMENTS:
            raise ReplyError(f"A reply has {MAX_ATTACHMENTS} files at most (images, documents, audios, videos and cards "
                             f"together); this is the {MAX_ATTACHMENTS + 1}th. Send the others in the next reply, or "
                             "give their address in a text.")

    def _then(self, action: _Action) -> "Reply":
        return dataclasses.replace(self, actions=self.actions + (action,), audiences=self.audiences + (Audience.GROUP,))

    def _add_text(self, text: str) -> "Reply":
        """Add one message. ``Reply.text("…")`` starts a reply, ``.text("…")`` adds a second message."""
        return self._then(_Text(text))

    def _add_handoff(self, text: str) -> "Reply":
        """Hand the conversation over to a person of your team, with this sentence. Ends the reply.

        What happens then: (1) the person receives the sentence; (2) your team is told by e-mail, at the
        address of ``Bot(…, team=Team(email="…"))``: the first name, the number, what the person wrote, a
        link to answer on WhatsApp and how to give the conversation back (without ``team``, the owner of
        the account is told; when nobody can be told, the sentence is sent but the bot does not go
        silent); (3) the bot stays silent for THIS person, and only this one, for ``silence`` (2 hours
        by default; ``timedelta(0)``: never silent): what the person writes meanwhile is kept (20 messages) and sent to
        your team by e-mail; right after the hand-off the person receives a "Continuer ici" button, in
        their language, which gives the conversation back to the bot at once (your team stays told);
        (4) the bot answers again when your team gives the conversation back (``technas handback
        <number>``), or by itself after ``silence``. ``technas handoffs`` lists who is with your team. Voice calls are still answered
        during the silence. A failure is not a hand-off: when the code crashes or is too slow, the
        person receives the fallback and your team is told, but the bot does not go silent.
        """
        return self._then(_Handoff(text))

    def _add_choices(self, text: str, *choices: Choice, free_text: bool = False, list_button: Optional[str] = None,
                     silent: bool = False, **titles: str) -> "Reply":
        """Ask a question with 1 to 3 buttons. Ends the reply.

        ``.choices("On vous livre ?", Choice("oui", "Oui"), Choice("non", "Non"))`` or, shorter,
        ``.choices("On vous livre ?", oui="Oui", non="Non")``. The pick arrives as ``message.choice``,
        or straight in the handler of ``@bot.on_choice("oui")``.

        A person who TYPES the title instead of tapping it (« changer langue » for « Changer de langue ») is read
        as a tap: same ``message.choice``, and what they wrote in ``message.choice_typed``. ``free_text=True``
        turns that off for this question: the answer is written (a conversation, a dictation, a sentence to
        correct) and the buttons are only a way out, so what is typed always arrives as it is.

        Beyond 3 choices, or as soon as a choice has a description (``Choice("solde", "Mon solde",
        "Messages et date de fin")``), the choices are a list: one button opens it, each line shows its title and,
        in grey, its description. ``list_button="Voir les raccourcis"`` names that button (20 at most);
        without it, it says « Choisir » in the language of the bot. A reply sent as buttons ignores it.

        ``silent=True``, in a group of Technas Chat: a tap reaches the bot and writes NOTHING in the group (the
        answers of an exam; ``message.group.addressed`` is then ``Addressed.CHOICE``). Outside a group, and on the
        other channels, the buttons are ordinary ones: the same code serves both.
        """
        if not isinstance(free_text, bool):
            raise ReplyError("free_text is True or False: True when the person answers this question in their own "
                             "words (no typed text is read as one of the buttons).")
        return self._then(_Ask(text, tuple(choices) + tuple(Choice(key, title) for key, title in titles.items()),
                               free_text, list_button, silent))

    def _add_image(self, url: str, *, caption: Optional[str] = None) -> "Reply":
        """Send an image, by its address (``https://``). ``caption``: the sentence under it, 1,000 characters at most.

        ``Reply.image("https://example.com/menu.jpg", caption="Le menu")``. 3 files at most in a reply.
        """
        return self._then(Attachment(MediaKind.IMAGE, url, caption))

    def _add_document(self, url: str, *, name: Optional[str] = None, caption: Optional[str] = None) -> "Reply":
        """Send a document, by its address (``https://``). ``name``: the name the person sees, e.g.
        ``"facture.pdf"``. ``caption``: the sentence under it."""
        return self._then(Attachment(MediaKind.DOCUMENT, url, caption, name))

    def _add_audio(self, url: str) -> "Reply":
        """Send an audio, by its address (``https://``). No caption: write a text before it."""
        return self._then(Attachment(MediaKind.AUDIO, url))

    def _add_video(self, url: str, *, caption: Optional[str] = None) -> "Reply":
        """Send a video, by its address (``https://``). ``caption``: the sentence under it."""
        return self._then(Attachment(MediaKind.VIDEO, url, caption))

    def _add_sticker(self, url: str) -> "Reply":
        """Send a sticker, by its address (``https://``): a WebP file of 512 × 512, 100 KB at most, 500 KB when it moves.

        ``Reply.sticker("https://example.com/bravo.webp")``. No caption: write a text before it. Counts as a file (3 at
        most in a reply). Opened account by account: elsewhere the person reads the fallback of the bot. On Instagram
        and Messenger it leaves as an image.
        """
        return self._then(Attachment(MediaKind.STICKER, url))

    def _add_card(self, model: str, *, family: str, name: str, big: str, language: str,
                  detail: Optional[str] = None, figures: Iterable[Tuple[str, str]] = (), on: Optional[date] = None,
                  caption: Optional[str] = None, overline: Optional[str] = None, footer: Optional[str] = None,
                  note: Optional[str] = None, verifiable: bool = False, ui_language: Optional[str] = None,
                  run: Optional[TestRun] = None) -> "Reply":
        """Send a share card Technas draws from your words: a level, a streak, a progress.

        ``Reply.card("kente-vertical", family="niveau", name="Akossiwa KPODAR", big="B2", language="Anglais",
        figures=[("Écoute", "78 %")], caption="Ton niveau estimé")``. Counts as a file (3 at most in a reply).
        The name is the one the person CONFIRMED: never guess it. Opened account by account.

        ``family="resultat"`` (a quiz, a session) also takes ``overline="SÉANCE DU JOUR"`` (30 characters),
        ``footer`` (``None``: « niveau estimé »; ``""``: the date alone; else 40 characters) and
        ``note="Questions de niveau A2 à B1"`` (60 characters); any other family refuses them. No text of a card
        says « certifié », « diplôme » or « TOEIC ».

        ``verifiable=True``: a QR code to a public page that confirms the card, and the name read on the identity
        document with an « Identité vérifiée » seal when (and only when) Technas Identity verified this person.
        ``ui_language``: the language of those added words (``CARD_UI_LANGUAGES``; ``None``: French).
        ``run=TestRun(TestMode.WRITTEN, 20, total_seconds=540, skills=[SkillScore("Écoute", 7, 10)],
        read_receipts=True)``: how the test went, shown on that page (never a question or an answer).
        """
        return self._then(Card(model, family, name, big, language, detail, tuple(figures), on, caption, overline,
                               footer, note, verifiable, ui_language, run))

    def _add_report(self, style: str, *, name: str, big: str, language: str, questions: Iterable[ReportQuestion],
                    overline: Optional[str] = None, detail: Optional[str] = None,
                    figures: Iterable[Tuple[str, str]] = (), on: Optional[date] = None,
                    total_seconds: Optional[int] = None, estimate: bool = True, note: Optional[str] = None,
                    caption: Optional[str] = None, file_name: Optional[str] = None, ui_language: Optional[str] = None,
                    verifiable: bool = True, run: Optional[TestRun] = None,
                    conversation: Optional[ConversationReport] = None) -> "Reply":
        """Send a level report as a PDF Technas draws (see ``Report``): page 1 the result and the total time, then
        one line per question (number, skill, right or wrong, time), then the signature, the identity line and a QR
        code to the page that confirms it.

        ``Reply.report("kente", name="Akossiwa", big="B1", language="Anglais", questions=[ReportQuestion(1,
        "Écoute", True, 14), …], figures=[("Score", "14/20")], caption="Ton document de niveau")``. Counts as a
        file (3 at most in a reply). Never put a question, an option, an answer or a correction in it.
        ``run=TestRun(…)``: how the test went (mode, questions, total time, score per skill, read receipts), shown
        on the page that confirms the report.

        A CONVERSATION assessed: ``questions=[]`` and ``conversation=ConversationReport(topic="Restaurant",
        skills=[("Vocabulaire", "B1")], errors=[ConversationError("I am liking", "I like", "A preference")],
        sentences=21, seconds=600)``. The pages after page 1 show the topic, the skills, the strong point, and each
        error with its better form and why (the person's own words, sent to that person only).
        """
        return self._then(Report(style, name, big, language, tuple(questions), overline, detail, tuple(figures), on,
                                 total_seconds, estimate, note, caption, file_name, ui_language, verifiable,
                                 run, conversation))

    def _add_quote(self, message: Union["Message", Quoted, str]) -> "Reply":
        """Answer ONE message in particular: the first message of this reply is shown as an answer to it.

        ``Reply.text("Bien reçu.").quote(message)`` answers the message the handler received;
        ``.quote(message.reply_to)`` the one the person was answering; ``.quote("id")`` any id you kept.
        One quote per reply. A message without id quotes nothing.
        """
        if self.quoted is not None:
            raise ReplyError("A reply quotes ONE message, and this one already does: keep one .quote(…).")
        return dataclasses.replace(self, quoted=_quote_id(message))

    def _close_group(self) -> "Reply":
        """Close the group: from now on only the bot writes in it, until ``.open_group()``. Chainable.

        ``Reply.text("L'examen commence.").close_group()``, or ``Reply.close_group()`` alone. Only in a turn of a
        group whose author is an admin (``message.group.sender_is_admin``): anywhere else nothing is closed, the rest
        of the reply leaves as written and ``technas logs`` says so. Technas opens the group again by itself when
        the bot fails.
        """
        return dataclasses.replace(self, _writing=_Writing.CLOSED)

    def _open_group(self) -> "Reply":
        """Open the group again: everyone writes in it, as before ``.close_group()``. Chainable.

        ``Reply.text("C'est fini, bravo !").open_group()``. Same rule as ``.close_group()``: a turn of a group whose
        author is an admin.
        """
        return dataclasses.replace(self, _writing=_Writing.OPEN)

    text = _Starts[_TextCall](_add_text)
    handoff = _Starts[_TextCall](_add_handoff)
    choices = _Starts[_ChoicesCall](_add_choices)
    image = _Starts[_CaptionedCall](_add_image)
    document = _Starts[_DocumentCall](_add_document)
    audio = _Starts[_AudioCall](_add_audio)
    video = _Starts[_CaptionedCall](_add_video)
    sticker = _Starts[_AudioCall](_add_sticker)
    card = _Starts[_CardCall](_add_card)
    report = _Starts[_ReportCall](_add_report)
    quote = _Starts[_QuoteCall](_add_quote)
    close_group = _Starts[_GroupCall](_close_group)
    open_group = _Starts[_GroupCall](_open_group)

    def privately(self, *, notice: Optional[str] = None) -> "Reply":
        """In a group: send what this reply holds SO FAR in private, to the person who just wrote, and to them only.

            certificate: Reply = Reply.image(url, caption="Ton attestation B1.")
            return certificate.privately(notice="Awa, je te l'ai envoyée en privé.")

        ``notice``: the sentence the GROUP reads in its place (200 characters at most). Without it Technas writes a
        short one: never a silent private message. What you chain AFTER ``.privately()`` goes to the group:
        ``Reply.text("Tes erreurs : 3, 7.").privately().text("Podium : Awa, Koffi.")``.

        You say WHERE (the group, or in private); Technas knows WHO (the person who wrote this turn): nothing here
        takes a person, a number or a group. A person who never wrote to the bot in private
        (``message.group.can_reach_privately`` is ``False``) first receives, in the group, a button only they can
        tap. Outside a group this changes nothing: the same code answers a private conversation, on every channel.
        """
        if not self.actions:
            raise ReplyError("Nothing to send privately yet: write the reply first, then .privately(), e.g. "
                             "Reply.text(\"Ton résultat : 14/20.\").privately().")
        return dataclasses.replace(self, audiences=(Audience.PRIVATE,) * len(self.actions),
                                   notice=notice if notice is not None else self.notice)

    def only_to_sender(self, *, notice: Optional[str] = None) -> "Reply":
        """In a group: show what this reply holds SO FAR in the group, to the person who just wrote and to NOBODY else.

            mark: Reply = Reply.text("14 sur 20. Revois le passé simple.")
            return mark.only_to_sender()

        The message is at its place in the conversation of the group, marked « Visible par toi seul »; the other
        members do not receive it (Technas filters, not the app), and nothing tells them it exists. What you chain
        AFTER it goes to the group: ``Reply.text("Ta note : 14.").only_to_sender().text("Question suivante !")``.
        Buttons under it are silent. It cannot be kept (``.keep``), and it sends no notification: for what must be
        found again later (a certificate, a receipt), use ``.privately()``.

        You say WHERE; Technas knows WHO (the person who wrote this turn): nothing here takes a person or a number.
        Where it cannot be shown (``message.group.can_show_to_sender`` is not ``True``: an older app, an older
        Technas), it leaves in private, never to the group, exactly as ``.privately(notice=notice)``: ``notice`` is
        the sentence the group reads in that case only. Outside a group this changes nothing.
        """
        if not self.actions:
            raise ReplyError("Nothing to show yet: write the reply first, then .only_to_sender(), e.g. "
                             "Reply.text(\"Ta note : 14/20.\").only_to_sender().")
        if self.hands_off:
            raise ReplyError("A hand-off is never for one person of a group: the team takes the conversation where the "
                             "person wrote. Answer in one reply, hand over in another.")
        return dataclasses.replace(
            self, audiences=tuple(Audience.SENDER if one is Audience.GROUP else one for one in self.audiences),
            notice=notice if notice is not None else self.notice)

    def keep(self, handle: Handle) -> "Reply":
        """Keep the FIRST message of this reply under a name of yours, to replace it in a later turn.

            return Reply.choices("Question 3 :", a="A", b="B", silent=True).keep(Handle("question-3"))
            …
            ctx.update(Handle("question-3"), Reply.text("Question 3 : 6 sur 8 ont répondu."))

        Technas keeps 20 handles per conversation, for 24 hours. Where a message cannot be replaced
        (``ctx.can_update`` is ``False``: WhatsApp, Telegram…) nothing is kept and the reply leaves as written.
        """
        if self.kept is not None:
            raise ReplyError("A reply is kept under ONE handle, and this one already is: keep one .keep(…).")
        if not isinstance(handle, Handle):
            raise ReplyError(f"reply.keep(…) takes a Handle, e.g. reply.keep(Handle(\"question-3\")), not "
                             f"{_kind(handle)}.")
        return dataclasses.replace(self, kept=handle)

    def track(self, key: Union[str, Enum]) -> "Reply":
        """Follow the LAST message of this reply: WhatsApp's statuses (sent, delivered, read, failed) reach
        ``@bot.on_status`` with ``status.key == key``. Needs ``@bot.on_status`` in the bot.

            return Reply.text("Question 3 :").choices("Your answer?", a="A", b="B").track("q3")

        ``key``: 1 to 64 characters among A-Z a-z 0-9 _ . : - (or a member of your ``Enum``). Only the last message
        is followed (the question, the choices: what the person reads last; reading it reads those before). Each
        status is one more run of your code: 3 per message at most, fewer with ``@bot.on_status(StatusKind.READ)``.
        ``READ`` may never come: read receipts can be off. A reply without ``.track`` costs nothing more.
        """
        if self.tracked is not None:
            raise ReplyError("A reply is tracked under ONE key, and this one already is: keep one .track(…).")
        return dataclasses.replace(self, tracked=_key(key, "Reply.track(key)"))

    def with_bubbles(self, bubbles: Union[Bubbles, str]) -> "Reply":
        """This reply only: ``Bubbles.JOINED`` (the texts inside the bubble of the buttons or link that follows: one
        bubble billed instead of two), ``Bubbles.SEPARATE`` (the texts in one bubble of their own) or
        ``Bubbles.PER_TEXT`` (one bubble per text, each one billed). Wins over ``ctx.bubbles`` and
        ``Bot(…, bubbles=…)``."""
        return dataclasses.replace(self, bubbles=_bubbles(bubbles, "Reply.with_bubbles(…)"))

    def link(self, text: str, *, button: str, url: str) -> "Reply":
        """Add a button that opens a page (``https://`` only). 2 links at most, after at least one text."""
        return self._then(Link(text, button, url))

    @staticmethod
    def silence() -> "Reply":
        """Say nothing, on purpose: the person receives nothing, not even the ``fallback`` of the bot.

            if paused(message.receiver.reference):
                return Reply.silence()              # someone of the salon answers this conversation

        The run is not an error, and in a private conversation the message is not counted in your envelope (the
        compute of the run is, as usual). What the handler kept in ``ctx.state`` is kept. A handler that returns
        ``None`` by mistake is still an error: silence is said, never guessed. Not for ``@bot.before_reply``, where
        ``None`` lets the AI answer, nor on a call (``Say.silence()``)."""
        return Reply(_nothing=True)

    @property
    def says_nothing(self) -> bool:
        """``True`` for ``Reply.silence()``."""
        return self._nothing

    @staticmethod
    def of(value: Any) -> "Reply":
        """What a handler may return: a ``Reply``, or a ``str`` (the same as ``Reply.text(str)``)."""
        if isinstance(value, Reply):
            return value
        if isinstance(value, Say):
            raise ReplyError("The handler returned a Say, and nobody is on a call here: return a Reply, "
                             "e.g. Reply.text(\"…\").")
        if isinstance(value, str):
            return Reply((_Text(value),))
        if value is None:
            raise ReplyError("The handler returned nothing: return a Reply, e.g. return Reply.text(\"Bonjour !\"), "
                             "or Reply.silence() to say nothing on purpose.")
        raise ReplyError(f"The handler returned a {_kind(value)}: return a Reply (Reply.text(…)) or a str. "
                         "Raw dicts are not needed any more.")

    @property
    def texts(self) -> Tuple[str, ...]:
        """Every sentence the person reads, in order (texts, question, hand-off sentence)."""
        return tuple(action.text for action in self.actions
                     if not isinstance(action, (Link, Attachment, Card, Report, Payment)))

    @property
    def payment(self) -> Optional[Payment]:
        """The payment this reply asks (``ctx.sales.request(…).reply``), or ``None``."""
        return next((action for action in self.actions if isinstance(action, Payment)), None)

    @property
    def links(self) -> Tuple[Link, ...]:
        return tuple(action for action in self.actions if isinstance(action, Link))

    @property
    def attachments(self) -> Tuple[Attachment, ...]:
        """The files sent, in order: each has ``.kind``, ``.url``, ``.caption`` and ``.name``."""
        return tuple(action for action in self.actions if isinstance(action, Attachment))

    @property
    def cards(self) -> Tuple[Card, ...]:
        """The cards Technas draws and sends, in order (``Reply.card``)."""
        return tuple(action for action in self.actions if isinstance(action, Card))

    @property
    def reports(self) -> Tuple[Report, ...]:
        """The PDF reports Technas draws and sends, in order (``Reply.report``)."""
        return tuple(action for action in self.actions if isinstance(action, Report))

    @property
    def free_text(self) -> bool:
        """``True`` when the reply ends with a question asked with ``free_text=True``."""
        last = self.actions[-1] if self.actions else None
        return isinstance(last, _Ask) and last.free_text

    @property
    def offered(self) -> Tuple[Choice, ...]:
        """The choices offered, when the reply ends with a question."""
        last = self.actions[-1] if self.actions else None
        return last.choices if isinstance(last, _Ask) else ()

    @property
    def hands_off(self) -> bool:
        """True when the reply hands the conversation over to a person."""
        return bool(self.actions) and isinstance(self.actions[-1], _Handoff)

    @property
    def private(self) -> "Reply":
        """The parts sent in private (``.privately()``), as a reply of their own: ``turn.reply.private.texts``.
        Empty outside a group, where everything goes to the conversation."""
        return self._only(Audience.PRIVATE)

    @property
    def group(self) -> "Reply":
        """The parts everyone reads, as a reply of their own: ``turn.reply.group.texts``. In a group, what was not
        sent with ``.privately()`` nor ``.only_to_sender()``; outside a group, the whole reply."""
        return self._only(Audience.GROUP)

    @property
    def to_sender(self) -> "Reply":
        """The parts shown in the group to the person who wrote only (``.only_to_sender()``), as a reply of their own:
        ``turn.reply.to_sender.texts``. Empty outside a group."""
        return self._only(Audience.SENDER)

    def _only(self, audience: Audience) -> "Reply":
        mine = tuple(action for action, one in zip(self.actions, self.audiences) if one is audience)
        if audience is not Audience.GROUP:
            return Reply(mine, audiences=(audience,) * len(mine), notice=self.notice if mine else None)
        return dataclasses.replace(self, actions=mine, audiences=(audience,) * len(mine), notice=None)

    @property
    def silent(self) -> bool:
        """``True`` when the reply ends with a question whose buttons are silent in a group (``silent=True``)."""
        last = self.actions[-1] if self.actions else None
        return isinstance(last, _Ask) and last.silent

    @property
    def closes_group(self) -> bool:
        """``True`` when the reply closes the group (``.close_group()``): the bot alone writes in it afterwards."""
        return self._writing is _Writing.CLOSED

    @property
    def opens_group(self) -> bool:
        """``True`` when the reply opens the group again (``.open_group()``)."""
        return self._writing is _Writing.OPEN

    def _fitted(self, in_group: Optional[bool], admin: Optional[bool], can_update: Optional[bool],
                shows: bool = True) -> "Reply":
        """This reply as it leaves HERE. Outside a group (``in_group`` False): no audience, no notice, ordinary
        buttons, no group closed. A group whose author is not an admin (``admin`` False): no group closed. Where a
        message cannot be replaced (``can_update`` False): no handle. ``None``: Technas did not say, nothing is taken
        away and Technas decides. ``shows`` False: this Technas does not know ``.only_to_sender()``, which then leaves in
        private: written to the group it would be read by everyone."""
        fitted = self
        if in_group is not False and not shows and Audience.SENDER in fitted.audiences:
            fitted = dataclasses.replace(fitted, audiences=tuple(
                Audience.PRIVATE if one is Audience.SENDER else one for one in fitted.audiences))
        if in_group is False:
            fitted = dataclasses.replace(
                fitted, audiences=(), notice=None,
                actions=tuple(dataclasses.replace(action, silent=False) if isinstance(action, _Ask) and action.silent
                              else action for action in fitted.actions))
        if (in_group is False or admin is False) and fitted._writing is not None:
            fitted = dataclasses.replace(fitted, _writing=None)
        if can_update is False and fitted.kept is not None:
            fitted = dataclasses.replace(fitted, kept=None)
        return fitted

    def to_wire(self) -> Dict[str, Any]:
        """The answer in the format Technas reads: ``{"actions": […]}``, with ``"citer"`` when it quotes."""
        if self._nothing:
            return {"actions": [], "silence": True}
        if not self.actions and self._writing is None:
            raise ReplyError("An empty reply cannot be sent: start with Reply.text(\"…\")"
                             + (", then .quote(…): a quote alone says nothing." if self.quoted else "."))
        if self.actions and all(isinstance(action, Link) for action in self.actions):
            raise ReplyError("A reply needs at least one text, file, question or hand-off: a link alone says nothing. "
                             "Write Reply.text(\"…\").link(…).")
        written = [one if audience is Audience.GROUP else {**one, "audience": audience.value}
                   for one, audience in zip(_wire_actions(self.actions), self.audiences)]
        if self._writing is not None:
            # Closed BEFORE what is posted (nobody writes over the question), opened AFTER it.
            turned = {"type": "groupe", "ecriture": self._writing.value}
            written = [turned] + written if self._writing is _Writing.CLOSED else written + [turned]
        wire: Dict[str, Any] = {"actions": written}
        if self.notice is not None and any(one is not Audience.GROUP for one in self.audiences):
            wire["avis_prive"] = self.notice
        if self.kept is not None:
            wire["poignee"] = self.kept.name
        if self.quoted is not None:
            wire["citer"] = self.quoted
        if self.tracked is not None:
            wire["suivre"] = self.tracked
        if self.bubbles is not None:
            wire["bulles"] = self.bubbles.value
        return wire


@dataclass(frozen=True)
class Update:
    """One message replaced in a turn: what ``ctx.update(handle, reply)`` asked, read back in ``turn.updates``."""

    #: The name the message was kept under (``reply.keep(handle)``).
    handle: Handle
    #: What replaces it: ONE text, or one question with its buttons.
    reply: Reply

    def __post_init__(self) -> None:
        if not isinstance(self.handle, Handle):
            raise BotError(f"ctx.update(handle, reply): the handle is a Handle, e.g. Handle(\"question-3\"), the one "
                           f"given to reply.keep(…), not {_kind(self.handle)}.")
        reply = self.reply
        if not isinstance(reply, Reply) or len(reply.actions) != 1 or not isinstance(reply.actions[0], (_Text, _Ask)) \
                or reply.audiences != (Audience.GROUP,) or reply.kept is not None or reply._writing is not None \
                or reply.quoted is not None or reply.tracked is not None:
            raise BotError("ctx.update(handle, reply): the reply that replaces a message is ONE text "
                           "(Reply.text(\"…\")) or ONE question (Reply.choices(\"…\", a=\"A\")), nothing else: no "
                           "file, no link, no hand-off, no .privately(), .only_to_sender(), .keep(), .quote() or .track().")

    def to_wire(self) -> Dict[str, Any]:
        return {"poignee": self.handle.name, "actions": _wire_actions(self.reply.actions)}


@dataclass(frozen=True)
class ToolResult:
    """What a tool gives back to the AI, with links to send as buttons.

        return ToolResult(Order(number="42", state=State.SHIPPED))        # a dataclass of yours
        return ToolResult({"etat": "expédiée"}, links=[Link("Suivre", button="Ouvrir", url="https://…")])

    A tool may also return the dataclass, the ``dict``, the ``list`` or the ``str`` directly.

    ``content``: a dataclass of yours, a ``dict``, a ``list`` or a ``str``. A dataclass is unfolded into an
    object when the result is built, and so is everything inside it: another dataclass, a list, a constant
    of an ``Enum`` (its value), a ``datetime`` or a ``date`` (its ISO text), a ``Decimal`` (a number), a
    ``Money`` (``{"amount": …, "currency": …}``). ``result.content`` is then that plain value, the one the AI
    reads. What cannot be written as JSON is refused here, when the result is built.
    """

    #: What the AI reads, as plain JSON: a ``dict``, a ``list`` or a ``str``.
    content: Any
    #: 2 links at most.
    links: Tuple[Link, ...] = ()

    def __post_init__(self) -> None:
        if isinstance(self.links, Link):
            raise ToolError("links is a list: write links=[Link(…)].")
        links = tuple(self.links)
        object.__setattr__(self, "links", links)
        content = self.content
        if not self._plain_json(content):
            if content is None or isinstance(content, (bool, int, float, Enum, date, tuple)) or _decimal(content):
                hint = ("return a dict, e.g. {\"found\": False}" if content is None
                        else f"wrap it, e.g. {{\"value\": …}} (got {_kind(content)})")
                raise ToolError(f"A tool returns a dataclass, a dict, a list or a str for the AI to read: {hint}.")
            object.__setattr__(self, "content", _as_json(content, "ToolResult(…)", ToolError))
        if any(not isinstance(link, Link) for link in links):
            raise ToolError("Each link of a ToolResult is a Link(text, button=…, url=…).")
        if len(links) > MAX_LINKS:
            raise ToolError(f"A tool result has {MAX_LINKS} links at most; this one has {len(links)}.")

    @staticmethod
    def _plain_json(content: Any) -> bool:
        """True for what a tool always could return: a ``str``, a ``dict`` or a ``list`` that is JSON already.
        It is kept as it is, untouched."""
        if not isinstance(content, (str, dict, list)):
            return False
        try:
            json.dumps(content)
        except (TypeError, ValueError, RecursionError):
            return False
        return True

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


# ── A voice call: what the voice says ─────────────────────────────────────────────────────────

_HANGUP, _HANDOFF = "hangup", "handoff"
_ENDS = {_HANGUP: "raccrocher", _HANDOFF: "humain"}


@dataclass(frozen=True)
class Play:
    """An audio file played AS IT IS in the call, without the voice model: what ``Say.play`` adds.

    ``url``: ``https://`` only (a signed link works: it is never written in a log). mp3, wav, flac or ogg;
    ``MAX_PLAY_SECONDS`` seconds at most (cut beyond), ``MAX_PLAY_BYTES`` bytes at most (not played beyond, the
    call goes on). ``after``: a short sentence the voice says once the file has played.
    """

    url: str
    after: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.url, str):
            raise ReplyError(f"Say.play(url): the url is a str, not {_kind(self.url)}.")
        if not self.url.startswith("https://") or any(c.isspace() for c in self.url):
            raise ReplyError("Say.play(url): the file is played from an https:// address without spaces, e.g. "
                             "Say.play(\"https://example.com/question-3.mp3\"). Upload it, then give its link "
                             "(a signed link works).")
        if len(self.url) > MAX_PLAY_URL:
            raise ReplyError(f"Say.play(url): the address has {len(self.url):,} characters, {MAX_PLAY_URL:,} at most.")
        if self.after is not None:
            _text(self.after, "Say.play(…, after=…)", MAX_SAY,
                  empty="leave after out, or write the sentence the voice says after the file.")

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"url": self.url}
        if self.after:
            wire["apres"] = self.after
        return wire


@dataclass(frozen=True)
class Show:
    """What is shown in the video of the call, in place of the face of the assistant: what ``Say.show`` adds.

    An image, ``url``: ``https://`` only, a public address (a signed link works, e.g. the one ``ctx.media.put``
    returns: it is never written in a log). JPEG, PNG, WebP or GIF (its first image). Or a ``canvas``: a ``Canvas``
    of ``technas.canvas``, that Technas draws (``url`` is then ``None``). Never both. ``seconds``: how long it stays,
    a whole number from ``MIN_SHOW_SECONDS`` to ``MAX_SHOW_SECONDS``; ``None``: until the next one, ``.show(None)``
    or the end of the call.
    """

    url: Optional[str] = None
    seconds: Optional[int] = None
    canvas: Any = None

    def __post_init__(self) -> None:
        if self.canvas is not None:
            if self.url is not None:
                raise ReplyError("Say.show(…) shows an image or a canvas, never both: Show(url) or Show(canvas=…). To "
                                 "put an image in a canvas, add Image(url, x=…, y=…, width=…, height=…) to its items.")
            if _canvas_of(self.canvas) is not self.canvas:
                raise ReplyError(f"Show(canvas=…): a Canvas of technas.canvas, not {_kind(self.canvas)}. E.g. "
                                 "Say(\"Question 3.\").show(Canvas(720, 720, items=[Text(\"Question 3\", x=36, y=30)])).")
        else:
            if not isinstance(self.url, str):
                raise ReplyError(f"Say.show(url): the url is a str, not {_kind(self.url)}. To take the image away: "
                                 "Say(\"…\").show(None). To show a screen Technas draws: a Canvas, an ExamQuestion or "
                                 "an ExamPanel of technas.canvas, never a dict.")
            if not self.url.startswith("https://") or any(c.isspace() for c in self.url):
                raise ReplyError("Say.show(url): the image is read from an https:// address without spaces, e.g. "
                                 "Say(\"Question 3.\").show(\"https://example.com/question-3.png\"). Upload it, then give "
                                 "its link (a signed link works, e.g. the one ctx.media.put returns).")
            if len(self.url) > MAX_SHOW_URL:
                raise ReplyError(f"Say.show(url): the address has {len(self.url):,} characters, {MAX_SHOW_URL:,} at most.")
        if self.seconds is not None and (isinstance(self.seconds, bool) or not isinstance(self.seconds, int)
                                         or not MIN_SHOW_SECONDS <= self.seconds <= MAX_SHOW_SECONDS):
            raise ReplyError(f"Say.show(url, seconds=…): a whole number of seconds, from {MIN_SHOW_SECONDS} to "
                             f"{MAX_SHOW_SECONDS}, received {self.seconds!r}. E.g. .show(url, seconds=20); leave it "
                             "out and the image stays until the next one or .show(None).")

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"url": self.url} if self.canvas is None else {"canevas": self.canvas.to_wire()}
        if self.seconds is not None:
            wire["secondes"] = self.seconds
        return wire


def _canvas_of(value: Any) -> Any:
    """The ``Canvas`` of what ``Say.show`` received (a ``Canvas``, an ``ExamQuestion``, an ``ExamPanel``), or None.

    ``technas.canvas`` travels with a bot only when its code imports it: it is read here, never at import.
    """
    try:
        from . import canvas as drawn
    except ImportError:                                 # not in this archive: nothing here can be a canvas
        return None
    if isinstance(value, (drawn.Canvas, drawn.ExamQuestion, drawn.ExamPanel)):
        return value.canvas()
    return None


class _ClassOrInstance:
    """``Say.play(url)`` (a turn made only of the file) and ``Say("…").play(url)`` (the sentence, then the file)."""

    def __init__(self, function: Callable[..., Any]) -> None:
        self._function = function
        self.__doc__ = function.__doc__

    def __get__(self, obj: Any, cls: Any = None) -> Callable[..., Any]:
        target = obj if obj is not None else cls
        return lambda *args, **kwargs: self._function(target, *args, **kwargs)


@dataclass(frozen=True)
class Live:
    """What the voice follows while it leads a part of a call on its own. Built by ``Say(…).live(…)``."""

    #: The role, the language and the subject of this part of the call, added to the rules of Technas.
    instructions: str
    #: The names of the tools of the bot the voice may call; ``None``: all of them.
    tools: Optional[Tuple[str, ...]] = None
    #: Seconds from the start of the live part after which the voice hangs up by itself; ``None``: no limit of its own.
    max_seconds: Optional[int] = None
    #: What the voice says just before it hangs up at ``max_seconds``; ``None``: nothing.
    goodbye: Optional[str] = None

    def __post_init__(self) -> None:
        _text(self.instructions, "Say(…).live(instructions)", MAX_LIVE_INSTRUCTIONS,
              empty="write what the voice does in this part of the call: its role, the language, the subject.")
        if self.max_seconds is not None and (
                isinstance(self.max_seconds, bool) or not isinstance(self.max_seconds, int)
                or not MIN_LIVE_SECONDS <= self.max_seconds <= MAX_LIVE_SECONDS):
            raise ReplyError(f"Say(…).live(…, max_seconds=…) is a whole number of seconds from {MIN_LIVE_SECONDS} to "
                             f"{MAX_LIVE_SECONDS}, counted from the start of the live part, e.g. max_seconds=120.")
        if self.goodbye is not None:
            if self.max_seconds is None:
                raise ReplyError("Say(…).live(…, goodbye=…) is said when max_seconds is reached: give max_seconds too, "
                                 "e.g. max_seconds=120.")
            _text(self.goodbye, "Say(…).live(…, goodbye=…)", MAX_SAY,
                  empty="write what the voice says before it hangs up, or leave goodbye out.")
        if self.tools is not None:
            names = tuple(getattr(tool, "__name__", tool) for tool in self.tools)
            if any(not isinstance(name, str) or not name.strip() for name in names):
                raise ReplyError("Say(…).live(…, tools=[…]) takes the functions under @bot.tool, or their names, "
                                 "e.g. tools=[topics, \"weak_points\"].")
            if len(names) > MAX_TOOLS:
                raise ReplyError(f"Say(…).live(…, tools=[…]) gives {MAX_TOOLS} tools at most; this is {len(names)}.")
            object.__setattr__(self, "tools", names)

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"consignes": self.instructions}
        if self.tools is not None:
            wire["outils"] = list(self.tools)
        if self.max_seconds is not None:
            wire["max_s"] = self.max_seconds
        if self.goodbye is not None:
            wire["fin_dite"] = self.goodbye
        return wire


_MENU_KEYS = tuple("0123456789*")
#: How the keys are said in a sentence: the digit as it is, the star by its name.
_STAR = {"fr": "étoile", "en": "star", "de": "Sterntaste", "es": "asterisco"}


_MENU_PHRASE_NAMES = ("option", "announce", "wait", "unknown", "repeat", "goodbye", "back", "back_title", "say_option")


@dataclass(frozen=True)
class MenuPhrases:
    """The sentences the voice says around a ``Menu``. ``{label}`` and ``{key}`` are replaced.

        MenuPhrases(option="Pour {label}, fais le {key}.", unknown="Je n'ai pas compris ton choix.")

    A field left out keeps the ready sentence of the language of the menu (French, English, German, Spanish).
    """

    #: How one choice is read in the menu: ``"Pour {label}, faites le {key}."``.
    option: Optional[str] = None
    #: What the voice says AT ONCE when a choice is made: ``"Choix {key} : {label}."``.
    announce: Optional[str] = None
    #: What the voice says when your code is still working after the announcement: ``"Un instant."``.
    wait: Optional[str] = None
    #: What the voice says before it reads the menu again, on a key or a word that is no choice.
    unknown: Optional[str] = None
    #: How the key that reads the menu again is read: ``"Pour réécouter, faites le {key}."``.
    repeat: Optional[str] = None
    #: What the voice says before it hangs up, when nobody answers (``Menu(silence=…)``) or after too many readings.
    goodbye: Optional[str] = None
    #: What the choice of the menu before is called, read with ``option``: ``"le menu précédent"`` (``MenuTree``).
    back: Optional[str] = None
    #: The same choice in writing, on a button (20 characters at most): ``"Menu précédent"`` (``MenuTree``).
    back_title: Optional[str] = None
    #: How one choice is read with ``Menu(say_labels=True)``: ``"Dites « {label} », ou faites le {key}."``.
    say_option: Optional[str] = None

    def __post_init__(self) -> None:
        for name in _MENU_PHRASE_NAMES:
            value = getattr(self, name)
            if value is not None:
                _text(value, f"MenuPhrases({name}=…)", MAX_MENU_PHRASE,
                      empty="leave it out to keep the ready sentence of the language.")
        for name in ("option", "announce", "say_option"):
            value = getattr(self, name)
            if value is not None and ("{label}" not in value or (name != "announce" and "{key}" not in value)):
                raise ReplyError(f"MenuPhrases({name}=…) names the choice: write {{label}}"
                                 + (" and {key}" if name != "announce" else "") + " in it, e.g. "
                                 + ("\"Pour {label}, fais le {key}.\"" if name != "announce" else "\"Choix {key} : {label}.\""))
        if self.repeat is not None and "{key}" not in self.repeat:
            raise ReplyError("MenuPhrases(repeat=…) names the key: write {key} in it, e.g. \"Pour réécouter, fais le {key}.\"")


_MENU_PHRASES = {
    "fr": MenuPhrases("Pour {label}, faites le {key}.", "Choix {key} : {label}.", "Un instant.",
                      "Je n'ai pas compris votre choix.", "Pour réécouter, faites le {key}.",
                      "Je n'ai pas eu de réponse. À bientôt.", "le menu précédent", "Menu précédent",
                      "Dites « {label} », ou faites le {key}."),
    "en": MenuPhrases("For {label}, press {key}.", "Choice {key}: {label}.", "One moment.",
                      "I did not get your choice.", "To hear this again, press {key}.",
                      "I did not get an answer. Goodbye.", "the previous menu", "Previous menu",
                      "Say \"{label}\", or press {key}."),
    "de": MenuPhrases("Für {label} drücken Sie die {key}.", "Auswahl {key}: {label}.", "Einen Moment.",
                      "Ich habe Ihre Auswahl nicht verstanden.", "Zum Wiederholen drücken Sie die {key}.",
                      "Ich habe keine Antwort erhalten. Auf Wiederhören.", "das vorherige Menü", "Vorheriges Menü",
                      "Sagen Sie „{label}“ oder drücken Sie die {key}."),
    "es": MenuPhrases("Para {label}, pulse {key}.", "Opción {key}: {label}.", "Un momento.",
                      "No he entendido su opción.", "Para volver a escuchar, pulse {key}.",
                      "No he recibido respuesta. Hasta pronto.", "el menú anterior", "Menú anterior",
                      "Diga «{label}» o pulse {key}."),
}


def _menu_key(key: Any, what: str) -> str:
    plain = _plain(key)
    if isinstance(plain, int) and not isinstance(plain, bool):
        plain = str(plain)
    if not isinstance(plain, str) or plain not in _MENU_KEYS:
        raise ReplyError(f"{what}={key!r}: one key of the keypad among 0-9 and *, e.g. \"3\". The # ends an entry: "
                         "it is never a choice.")
    return plain


@dataclass(frozen=True)
class MenuChoice:
    """One choice of a ``Menu``: a key, what it is called, and the words the caller may say for it.

        MenuChoice("3", "la conversation en direct", words=("conversation", "parler"))

    The caller presses ``3``, or says "trois", "three", "le trois", "la conversation en direct", "conversation".
    """

    #: The key: one of ``0-9`` and ``*``.
    key: str
    #: What the choice is called, as it is read in the menu and announced: ``"la conversation en direct"``.
    label: str
    #: More words the caller may SAY for this choice (its number and its label are always heard).
    words: Tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "key", _menu_key(self.key, "MenuChoice(key)"))
        _text(self.label, "The label of a MenuChoice", MAX_MENU_LABEL,
              empty="write what the choice is called, e.g. MenuChoice(\"1\", \"le test de niveau\").")
        object.__setattr__(self, "label", " ".join(self.label.split()))
        if isinstance(self.words, str):
            raise ReplyError(f"MenuChoice(words={self.words!r}): several words go in a tuple, "
                             f"words=({self.words!r},).")
        words = tuple(self.words)
        if len(words) > MAX_MENU_WORDS:
            raise ReplyError(f"A MenuChoice takes {MAX_MENU_WORDS} words at most; this one has {len(words)}. Keep "
                             "the ones a caller really says.")
        for word in words:
            _text(word, "A word of a MenuChoice", MAX_MENU_WORD, empty="write a word the caller may say.")
            if not re.search(r"[^\W_]", word):
                raise ReplyError(f"MenuChoice(words=…): {word!r} has no letter and no digit, nobody can say it.")
        object.__setattr__(self, "words", tuple(" ".join(word.split()) for word in words))

    def heard(self) -> List[str]:
        """What the caller may say for this choice, besides its number: the label, then the words."""
        heard = [self.label] if len(self.label) <= MAX_MENU_WORD else []
        return list(dict.fromkeys(heard + list(self.words)))


class Menu:
    """The menu of a call: choices the caller picks with ONE key, or by SAYING the choice.

        MENU = Menu(
            "Bienvenue chez Dodokpo.",
            MenuChoice("1", "le test de niveau"),
            MenuChoice("2", "la révision", words=("réviser",)),
            MenuChoice("3", "la conversation en direct", words=("conversation",)),
            repeat="9", language=Language.FR)

        @bot.on_call_start
        def greet(call, ctx):
            return MENU.say()                     # reads the menu: « … Pour le test de niveau, faites le 1. … »

        @bot.on_call_keys
        def choose(entry, ctx):
            choice = MENU.choice(entry)           # the MenuChoice, pressed or said
            if choice.key == "3":
                return Say("C'est parti. What did you do today?").live("You chat in English…")
            ...

    ``audio="https://…/menu_fr.mp3"``: the menu recorded once, played
    as it is instead of read by the voice: no AI is spent on it. It is played again on each reading, and a key or a
    choice said aloud stops it. Its words should match the menu: the sentences around it (the announcement, the
    wait) are still said by the voice.

    ``MENU.say()`` is a ``Say`` that carries the menu. While this menu is the last thing your bot said, Technas
    guarantees, without a line of your code:

    - the reading stops as soon as a choice arrives, and the key sound plays;
    - the choice is ANNOUNCED at once (« Choix 3 : la conversation en direct. »), while your code works;
    - if your code is still working after that, the voice says a waiting sentence: the call is never silent;
    - the key of ``repeat``, a key that is no choice, or (after the reading) words that are no choice read the
      menu again. Your code is not called for them: ``MENU.choice(entry)`` is always a choice of the menu;
    - the caller may SAY the choice: its number ("trois", "three", "drei", "tres", "le trois"), its label or
      one of its ``words``. Anything else said during the reading is ignored, and the reading goes on.

    The menu ends with the next thing your bot says: return ``MENU.say()`` again to stay in it.
    ``language``: ``Language.FR``, ``EN``, ``DE`` or ``ES`` have ready sentences; ``phrases=MenuPhrases(…)``
    changes them (the informal "tu", another language). ``voice=False``: keys only, what the caller says goes to
    ``@bot.on_call_speech`` as before. Declare ``@bot.on_call_keys``: it is where the choice arrives.

    When nobody answers, counted from the END of the last reading (3 to 120 seconds):

    - ``silence=20``: the voice says ``goodbye`` (a ready sentence of the language) and hangs up;
    - ``silence=4, default="1"``: the choice 1 is made, announced, and reaches your code with ``entry.silent``;
    - ``max_readings=3``: after three readings of the menu, ``goodbye`` and the call ends.

    ``say_labels=True``: the menu invites the caller to SAY the name of a choice (« Dites « la révision », ou faites
    le 2. »). On the phone a short word such as "un" is often misheard, a name rarely is. The keys and the numbers are
    accepted as before. Put in ``words`` the short ways to say it: ``words=("réviser",)``. Off by default.

    Menus and sub-menus declared once, for calls and for writing: ``technas.menus.MenuTree``.
    """

    __slots__ = ("intro", "choices", "repeat", "language", "phrases", "voice", "audio", "second_listen", "say_labels",
                 "silence", "default", "goodbye", "max_readings")

    def __init__(self, intro: str = "", *choices: MenuChoice, repeat: Optional[str] = None,
                 language: Union[Language, str] = "fr", phrases: Optional[MenuPhrases] = None,
                 voice: bool = True, audio: Optional[str] = None, second_listen: bool = False,
                 silence: Optional[int] = None, default: Optional[str] = None, goodbye: Optional[str] = None,
                 max_readings: Optional[int] = None, say_labels: bool = False) -> None:
        if isinstance(intro, MenuChoice):
            intro, choices = "", (intro,) + tuple(choices)
        if not isinstance(intro, str):
            raise ReplyError(f"Menu(intro) is the sentence said before the choices, a str, not {_kind(intro)}: "
                             "Menu(\"Bienvenue.\", MenuChoice(\"1\", \"le test\"), …).")
        if any(not isinstance(choice, MenuChoice) for choice in choices):
            raise ReplyError("The choices of a Menu are MenuChoice objects: Menu(\"Bienvenue.\", "
                             "MenuChoice(\"1\", \"le test\"), MenuChoice(\"2\", \"la révision\")).")
        if not 1 <= len(choices) <= MAX_MENU_CHOICES:
            raise ReplyError(f"A Menu has from 1 to {MAX_MENU_CHOICES} choices; this one has {len(choices)}.")
        keys = [choice.key for choice in choices]
        twice = next((key for key in keys if keys.count(key) > 1), None)
        if twice is not None:
            raise ReplyError(f"Two choices of this Menu have the key {twice!r}: one key, one choice.")
        if repeat is not None:
            repeat = _menu_key(repeat, "Menu(repeat)")
            if repeat in keys:
                raise ReplyError(f"Menu(repeat={repeat!r}) is already the key of a choice: take a free key, e.g. \"9\" "
                                 "or \"*\".")
        plain = _plain(language)
        if not isinstance(plain, str) or not 2 <= len(plain) <= 8:
            raise ReplyError(f"Menu(language={language!r}): a Language, e.g. Language.FR.")
        if phrases is not None and not isinstance(phrases, MenuPhrases):
            raise ReplyError("Menu(phrases=…) is a MenuPhrases: MenuPhrases(option=\"Pour {label}, fais le {key}.\").")
        if not isinstance(voice, bool):
            raise ReplyError("Menu(voice=…) is True (the caller may say the choice) or False (keys only).")
        if not isinstance(say_labels, bool):
            raise ReplyError("Menu(say_labels=…) is True (the menu invites the caller to say the name of a choice) or False.")
        if say_labels and not voice:
            raise ReplyError("Menu(say_labels=True) invites the caller to SAY a choice: leave voice=False out.")
        self.say_labels = say_labels
        ready = _MENU_PHRASES.get(plain[:2].lower())
        given = phrases or MenuPhrases()
        if silence is not None and (isinstance(silence, bool) or not isinstance(silence, int)
                                    or not MIN_MENU_SILENCE <= silence <= MAX_MENU_SILENCE):
            raise ReplyError(f"Menu(silence={silence!r}) is a whole number of seconds without an answer, from "
                             f"{MIN_MENU_SILENCE} to {MAX_MENU_SILENCE}, e.g. silence=20.")
        if default is not None:
            default = _menu_key(default, "Menu(default)")
            if default not in keys:
                raise ReplyError(f"Menu(default={default!r}) is the key of one of its choices: {', '.join(keys)}.")
            if silence is None:
                raise ReplyError("Menu(default=…) is the choice made when nobody answers: say after how long, e.g. "
                                 f"Menu(…, silence=4, default={default!r}).")
        if max_readings is not None and (isinstance(max_readings, bool) or not isinstance(max_readings, int)
                                         or not 1 <= max_readings <= MAX_MENU_READINGS):
            raise ReplyError(f"Menu(max_readings={max_readings!r}) is a whole number of readings, from 1 to "
                             f"{MAX_MENU_READINGS}.")
        if goodbye is not None:
            _text(goodbye, "Menu(goodbye=…)", MAX_MENU_PHRASE, empty="leave it out to keep the ready sentence.")
        leaves = max_readings is not None or (silence is not None and default is None)
        needed = (("say_option" if say_labels else "option", "announce", "wait", "unknown") + (("repeat",) if repeat is not None else ())
                  + (("goodbye",) if leaves and goodbye is None else ()))
        missing = [name for name in needed if getattr(given, name) is None and ready is None]
        if missing:
            raise ReplyError(f"Menu(language={plain!r}): the ready sentences exist in fr, en, de and es. For this "
                             f"language, write them: phrases=MenuPhrases({', '.join(f'{name}=…' for name in missing)}).")
        self.intro = " ".join(intro.split())
        self.choices: Tuple[MenuChoice, ...] = tuple(choices)
        self.repeat: Optional[str] = repeat
        self.language: str = plain
        self.phrases = MenuPhrases(**{name: getattr(given, name) or getattr(ready, name, None)
                                      for name in _MENU_PHRASE_NAMES})
        self.silence: Optional[int] = silence
        self.default: Optional[str] = default
        self.max_readings: Optional[int] = max_readings
        #: Said before the call ends for want of an answer. None: this menu never ends the call.
        self.goodbye: Optional[str] = ((" ".join(goodbye.split()) if goodbye else self.phrases.goodbye)
                                       if silence is not None or max_readings is not None else None)
        self.voice = voice
        if not isinstance(second_listen, bool):
            raise ReplyError("Menu(second_listen=…) is True (a short word that is no choice is heard a second time, in "
                             "the language of the menu) or False.")
        #: True: a short word that matched no choice is transcribed once more, in the language of the menu
        #: ("dos" first heard as "Totally"). One more transcription for those words only. Off by default.
        self.second_listen = second_listen
        if audio is not None:
            Play(audio)                                   # the same checks as Say.play: https, a public address
        self.audio: Optional[str] = audio
        for choice in self.choices:                       # an announcement too long is refused here, not in a call
            _text(self.announcement(choice), f"The announcement of the choice {choice.key}", MAX_MENU_PHRASE)

    def __repr__(self) -> str:
        return f"Menu({self.intro!r}, {', '.join(repr(choice) for choice in self.choices)})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Menu) and self.to_wire() == other.to_wire() and self.sentence == other.sentence

    def __hash__(self) -> int:
        return hash(self.sentence)

    def _said(self, key: str) -> str:
        return _STAR.get(self.language[:2].lower(), "*") if key == "*" else key

    def _fill(self, phrase: str, key: str, label: str = "") -> str:
        if key == "*" and self.language[:2].lower() == "fr":
            phrase = phrase.replace("le {key}", "l'{key}")       # « faites l'étoile », never « le étoile »
        return phrase.replace("{label}", label).replace("{key}", self._said(key))

    def announcement(self, choice: MenuChoice) -> str:
        """What the voice says at once when this choice is made: « Choix 3 : la conversation en direct. »"""
        return self._fill(self.phrases.announce or "", choice.key, choice.label)

    @property
    def sentence(self) -> str:
        """The menu as the voice reads it: the intro, each choice, then the key that reads it again."""
        option = (self.phrases.say_option if self.say_labels else self.phrases.option) or ""
        parts = [self.intro] + [self._fill(option, choice.key, choice.label)
                                for choice in self.choices]
        if self.repeat is not None:
            parts.append(self._fill(self.phrases.repeat or "", self.repeat))
        return " ".join(part for part in parts if part)

    def say(self, before: str = "") -> "Say":
        """The ``Say`` that reads this menu, and carries it: return it from a call handler.

            return MENU.say()                                   # the intro, then the choices
            return MENU.say("Votre test est fini : 8 sur 10.")  # a sentence first, then the menu

        The whole sentence holds in a ``Say`` (600 characters, 400 for the greeting): a long menu is cut in two
        menus, never read in two turns.
        """
        if not isinstance(before, str):
            raise ReplyError(f"MENU.say(before) is a sentence said before the menu, a str, not {_kind(before)}.")
        if self.audio is not None:
            # The recorded menu: played as it is, no AI spent to read it, played again on each reading.
            return dataclasses.replace(Say(" ".join(before.split())).play(self.audio) if before.strip()
                                       else Say.play(self.audio), menu=self)
        return Say(" ".join(part for part in (" ".join(before.split()), self.sentence) if part), menu=self)

    def choice(self, entry: Any) -> Optional[MenuChoice]:
        """The choice made in ``@bot.on_call_keys``, pressed or said: ``MENU.choice(entry).key``.

        ``None`` when the entry is not ONE key of this menu (an entry typed outside the menu, a code): then
        it is not an answer to this menu.
        """
        keys = entry.keys if isinstance(entry, CallKeys) else entry
        return next((choice for choice in self.choices if choice.key == keys), None)

    def to_wire(self) -> Dict[str, Any]:
        """The menu in the format Technas reads, next to ``dire``."""
        wire: Dict[str, Any] = {
            "choix": [{"touche": choice.key, "annonce": self.announcement(choice),
                       **({"mots": choice.heard()} if choice.heard() else {})} for choice in self.choices],
            "attente": self.phrases.wait, "inconnu": self.phrases.unknown, "langue": self.language[:2].lower()}
        if self.repeat is not None:
            wire["relire"] = self.repeat
        if not self.voice:
            wire["voix"] = False
        if self.second_listen:
            wire["seconde_ecoute"] = True
        if self.silence is not None:
            wire["silence_s"] = self.silence
        if self.default is not None:
            wire["defaut"] = self.default
        if self.max_readings is not None:
            wire["lectures_max"] = self.max_readings
        if self.goodbye is not None:
            wire["au_revoir"] = self.goodbye
        return wire


@dataclass(frozen=True)
class Say:
    """What the voice says to the caller, in one turn of a call. Each call returns a new ``Say``.

        Say("Votre commande part demain.")
        Say("Merci, à bientôt.").hangup()
        Say("Je préviens l'équipe, on vous rappelle.").handoff()
        Say("Je vous envoie le suivi.").link("Suivre ma commande", button="Ouvrir", url="https://…")
        Say("Je vous envoie le plan.").image("https://example.com/plan.jpg", caption="Le plan d'accès")

    600 characters at most (400 for the greeting of ``@bot.on_call_start``), never empty: a call is
    never silent. ``.text(…)``, ``.link(…)``, ``.image(…)``, ``.document(…)``, ``.audio(…)`` and
    ``.video(…)`` send WhatsApp messages to the caller during the call, 3 at most. ``.hangup()`` and ``.handoff()`` end the call: nothing follows them. The voice is a
    model that says what you return: it may rephrase a word.
    """

    #: What the voice says. Empty only when the turn plays files (``Say.play(url)``).
    sentence: str = ""
    #: ``None`` (the call goes on), ``"hangup"`` or ``"handoff"``. Set by ``.hangup()`` and ``.handoff()``.
    end: Optional[str] = None
    #: The WhatsApp messages sent to the caller with this turn. Added by ``.text(…)``, ``.link(…)``,
    #: ``.image(…)``, ``.document(…)``, ``.audio(…)`` and ``.video(…)``.
    messages: Tuple[Any, ...] = ()
    #: The audio files played as they are, after the sentence. Added by ``.play(…)``.
    plays: Tuple[Play, ...] = ()
    #: True for ``Say.silence()``: the voice says nothing this turn (the caller is answering aloud).
    silent: bool = False
    #: True after ``.without_voice_line()`` in ``@bot.on_call_start``: the whole call runs without the voice model.
    no_voice_line: bool = False
    #: True after ``.without_sounds()`` in ``@bot.on_call_start``: no opening jingle and no waiting music in this call.
    no_sounds: bool = False
    #: ``Say.silence(wait=…)``: seconds the call waits for a written answer before the usual silence rule.
    wait: Optional[int] = None
    #: ``None`` (nothing changes), a ``Live`` after ``.live(…)`` (the voice leads from now on) or ``False`` after
    #: ``.end_live()`` (your code leads again).
    direct: Any = None
    #: The ``Menu`` this sentence reads, set by ``Menu.say()``: Technas announces the choice made, says a waiting
    #: sentence, reads the menu again on an unknown entry, and hears a choice said aloud.
    menu: Any = None
    #: ``None`` (the image of the call does not change), a ``Show`` after ``.show(…)`` (its ``url``, or its ``canvas``
    #: for a ``Canvas`` or a template, is shown in the video of the call) or ``False`` after ``.show(None)`` (the
    #: image is taken away, the face comes back).
    shown: Any = None
    #: After ``.listen_to(participant)``: the id of the person the bot listens to next, in the call of a group.
    #: ``""`` after ``.listen_to_nobody()``. ``None``: nothing changes.
    listening_to: Optional[str] = None

    def __post_init__(self) -> None:
        if self.shown is not None and self.shown is not False and not isinstance(self.shown, Show):
            raise ReplyError("A Say shows an image with .show(url), and takes it away with .show(None): "
                             "Say(\"Question 3.\").show(\"https://example.com/question-3.png\").")
        if self.menu is not None:
            if not isinstance(self.menu, Menu):
                raise ReplyError("A Say carries a menu with MENU.say(): MENU = Menu(\"Bienvenue.\", "
                                 "MenuChoice(\"1\", \"le test\"), …), then return MENU.say().")
            if self.silent or self.end is not None or self.direct is not None:
                raise ReplyError("A menu waits for a choice of the caller: MENU.say() does not go with "
                                 "Say.silence(), .hangup(), .handoff(), .live(…) or .end_live(). Read the menu in "
                                 "one turn, end the call or open the live talk in the turn of the choice.")
        if self.direct is not None and self.direct is not False and not isinstance(self.direct, Live):
            raise ReplyError("The voice leads a part of the call with Say(\"…\").live(\"…\"), and gives it back with "
                             "Say(\"…\").end_live().")
        if self.direct is not None and (self.silent or self.no_voice_line or self.end is not None):
            raise ReplyError(".live(…) and .end_live() go with a sentence the voice says, in a call with the voice "
                             "line: not with Say.silence(), .without_voice_line(), .hangup() or .handoff().")
        plays = tuple(self.plays)
        object.__setattr__(self, "plays", plays)
        if any(not isinstance(play, Play) for play in plays):
            raise ReplyError("A Say plays files with .play(url): Say(\"Question 3.\").play(\"https://…/q3.mp3\").")
        if len(plays) > MAX_PLAYS:
            raise ReplyError(f"A Say plays {MAX_PLAYS} files at most; this is the {len(plays)}th. Join them into one "
                             "file, or play the next ones in the next turn.")
        if self.wait is not None and (not self.silent or isinstance(self.wait, bool) or not isinstance(self.wait, int)
                                      or not 1 <= self.wait <= MAX_WAIT):
            raise ReplyError(f"Say.silence(wait=…) waits a whole number of seconds, from 1 to {MAX_WAIT}, "
                             "e.g. Say.silence(wait=600).")
        if self.silent:
            if self.sentence or plays or self.end is not None:
                raise ReplyError("Say.silence() says nothing: no sentence, no file and no .hangup() with it. To say "
                                 "something, return Say(\"…\") instead.")
        elif plays and isinstance(self.sentence, str) and not self.sentence.strip():
            object.__setattr__(self, "sentence", "")
        else:
            _text(self.sentence, "What a Say says", MAX_SAY,
                  empty="a call is never silent. Write the sentence the voice says, e.g. Say(\"Je vous écoute.\"), "
                        "or play a file: Say.play(\"https://…/question.mp3\").")
        if self.end not in (None, _HANGUP, _HANDOFF):
            raise ReplyError("End a call with Say(\"…\").hangup() or Say(\"…\").handoff().")
        messages = tuple(self.messages)
        object.__setattr__(self, "messages", messages)
        if any(not isinstance(message, (_Text, Link, Attachment)) for message in messages):
            raise ReplyError("During a call, a Say sends texts, links and files only: Say(\"…\").text(\"…\").link(…)"
                             ".image(…). No choices; to hand over, end with .handoff().")
        if len(messages) > MAX_CALL_MESSAGES:
            raise ReplyError(f"A Say sends {MAX_CALL_MESSAGES} WhatsApp messages at most (texts, links and files "
                             f"together); this is the {len(messages)}th. Put several sentences in one text.")
        if sum(1 for message in messages if isinstance(message, Link)) > MAX_LINKS:
            raise ReplyError(f"A Say sends {MAX_LINKS} links at most. Keep the two that matter, or write the "
                             "address in a text.")

    def _open(self, what: str) -> None:
        if self.end is not None:
            raise ReplyError(f"Nothing can follow .{self.end}(): it ends the call. Put {what} BEFORE it, "
                             f"e.g. Say(\"…\").text(\"…\").{self.end}().")

    def _send(self, message: Any) -> "Say":
        self._open("the messages (.text(…), .link(…), .image(…)…)")
        return dataclasses.replace(self, messages=self.messages + (message,))

    @_ClassOrInstance
    def play(self_or_cls: Any, url: str, after: Optional[str] = None) -> "Say":
        """Play an audio file AS IT IS in the call, without the voice model: no AI is spent for it.

            Say.play("https://…/q3.mp3")                       # only the file: no AI at all for this turn
            Say("Question 3.").play("https://…/q3.mp3")        # the voice says the sentence, then the file
            Say.play(url, after="Tapez 1, 2, 3 ou 4.")         # the file, then a sentence said by the voice

        ``https://`` only, mp3, wav, flac or ogg; ``MAX_PLAY_SECONDS`` seconds at most (cut beyond),
        ``MAX_PLAY_BYTES`` bytes at most (not played beyond: the call goes on). ``MAX_PLAYS`` files per Say, in
        order. A key of the keypad stops the file that plays. A ``.hangup()`` after it hangs up once the files
        have played. Unlike ``.audio(…)``, nothing is sent on WhatsApp.
        """
        say = self_or_cls if isinstance(self_or_cls, Say) else None
        if say is None:
            return Say("", None, (), (Play(url, after),))
        say._open("the files to play (.play(…))")
        if say.silent:
            raise ReplyError("Say.silence() plays nothing: to play a file, return Say.play(url) instead.")
        return dataclasses.replace(say, plays=say.plays + (Play(url, after),), wait=None)

    @_ClassOrInstance
    def show(self_or_cls: Any, url: Union[str, "Canvas", "ExamQuestion", "ExamPanel", None], *,
             seconds: Optional[int] = None) -> "Say":
        """Show an image or a canvas in the video of the call, in place of the face of the assistant; ``None`` takes
        it away.

            bot.call_show()                                              # once: this bot shows images in its calls

            @bot.on_call_speech
            def answer(turn: CallTurn, ctx: Context) -> Say:
                if turn.can_show:                                        # a video call on Technas Chat
                    return Say("Voici la question 3.").show("https://example.com/question-3.png")
                return Say("Question 3 : quelle est la capitale du Togo ?")

            Say("Regardez bien.").show(url, seconds=20)                  # the face comes back after 20 seconds
            Say("Merci.").show(None)                                     # the face comes back now
            Say.show(url)                                                # only the image: nothing is said this turn

        The image STAYS until another ``.show(url)`` replaces it, ``.show(None)`` takes it away, its ``seconds`` are
        over, or the call ends. A new ``.show`` cancels the time of the one before; there is no pile: to bring an
        image back, show it again. ``url``: a public ``https://`` address (JPEG, PNG, WebP or GIF; the link
        ``ctx.media.put`` returns works). Technas fetches it and resizes it: the image appears a moment after the
        sentence starts, and an address it cannot read shows nothing, the call goes on.

        In place of an address, a screen Technas draws for you (``from technas.canvas import …``): a ``Canvas`` of
        ``Text``, ``Box``, ``Circle``, ``Image``, ``Clock`` and ``Bar``, or a template, ``ExamQuestion`` and
        ``ExamPanel``. A clock and a bar then move by themselves, your code is not called again::

            question: ExamQuestion = ExamQuestion(number=3, total=10, text="Quelle est la capitale du Togo ?",
                                                  choices=["Lomé", "Accra", "Cotonou"], seconds=20)
            Say("Question 3. Quelle est la capitale du Togo ?").show(question)

        Where ``can_show`` is ``False`` (an audio call, WhatsApp, a phone number), ``.show(…)`` is ignored, without
        an error. On every answer of a call but ``@bot.on_call_end``. Needs ``bot.call_show()``.
        """
        if url is None and seconds is not None:
            raise ReplyError("Say.show(None) takes the image away now: seconds goes with an address, e.g. "
                             ".show(\"https://example.com/question-3.png\", seconds=20).")
        canvas = None if url is None or isinstance(url, str) else _canvas_of(url)
        shown: Any = False if url is None else Show(url, seconds) if canvas is None else Show(None, seconds, canvas)
        say = self_or_cls if isinstance(self_or_cls, Say) else None
        if say is None:
            return Say("", silent=True, shown=shown)
        say._open("the image (.show(…))")
        return dataclasses.replace(say, shown=shown)

    def text(self, text: str) -> "Say":
        """Send this WhatsApp message to the caller during the call (3 messages at most, links and files included)."""
        return self._send(_Text(text))

    def link(self, text: str, *, button: str, url: str) -> "Say":
        """Send a button that opens a page to the caller, on WhatsApp, during the call (``https://`` only)."""
        return self._send(Link(text, button, url))

    def image(self, url: str, *, caption: Optional[str] = None) -> "Say":
        """Send an image to the caller, on WhatsApp, during the call (``https://`` only)."""
        return self._send(Attachment(MediaKind.IMAGE, url, caption))

    def document(self, url: str, *, name: Optional[str] = None, caption: Optional[str] = None) -> "Say":
        """Send a document to the caller, on WhatsApp, during the call. ``name``: the name the person sees."""
        return self._send(Attachment(MediaKind.DOCUMENT, url, caption, name))

    def audio(self, url: str) -> "Say":
        """Send an audio to the caller, on WhatsApp, during the call. It is not played in the call."""
        return self._send(Attachment(MediaKind.AUDIO, url))

    def video(self, url: str, *, caption: Optional[str] = None) -> "Say":
        """Send a video to the caller, on WhatsApp, during the call."""
        return self._send(Attachment(MediaKind.VIDEO, url, caption))

    @classmethod
    def silence(cls, wait: Optional[int] = None) -> "Say":
        """Say nothing this turn: the caller is answering aloud, and the voice lets them speak.

            @bot.on_call_speech
            def answer(turn, ctx):
                ctx.state["answer"] = ctx.state.get("answer", "") + " " + turn.text
                return Say.silence()                  # keep listening; # on the keypad ends the answer

        Nothing is said and no AI is spent for this turn. ``.text(…)`` and the other WhatsApp messages may
        follow it; ``.hangup()`` may not (say goodbye with a sentence).

        ``wait`` (seconds, 1 to ``MAX_WAIT``): in a call ``.without_voice_line()``, the call does not hang up for
        silence before then, because the caller is WRITING the answer in WhatsApp (an essay, a dictation):

            return Say.silence(wait=600).text("Écris ta réponse ici, puis envoie-la.")

        Each message the caller sends restarts the usual silence rule; the next turn you return ends the wait.
        With the voice line, ``wait`` changes nothing.
        """
        return Say("", silent=True, wait=wait)

    def listen_to(self, participant: Optional["Participant"]) -> "Say":
        """In the call of a GROUP: after this sentence, listen to this person (``call.participants``,
        ``turn.next_participant()``).

            @bot.on_call_speech
            def answer(turn: CallTurn, ctx: Context) -> Say:
                following: Optional[Participant] = turn.next_participant()
                return Say("Merci. À la personne suivante.").listen_to(following)

        The bot hears one person at a time: the admin who invited it first, then whoever it listens to. The keys
        of everyone always reach ``@bot.on_call_keys``. ``None`` changes nothing (nobody else is in the call), and
        so does a person who has left. Outside the call of a group, and on every other channel, it is ignored.
        """
        if participant is None:
            return self
        if not isinstance(participant, Participant):
            raise BotError("Say(…).listen_to(…): a Participant of this call (call.participants, "
                           f"turn.next_participant()), received {participant!r}.")
        return dataclasses.replace(self, listening_to=participant.id)

    def listen_to_nobody(self) -> "Say":
        """In the call of a GROUP: after this sentence, listen to nobody. The keys of everyone still reach
        ``@bot.on_call_keys``: an exam answered on the keypad, each person for themselves.

            return Say("Question 1. Tapez 1, 2 ou 3.").listen_to_nobody()
        """
        return dataclasses.replace(self, listening_to="")

    def without_voice_line(self) -> "Say":
        """In ``@bot.on_call_start`` only: run this whole call WITHOUT the voice model (no realtime line).

            @bot.on_call_start
            def greet(call, ctx):
                return Say("Bonjour, examen blanc d'anglais.").without_voice_line()

        Then every sentence of the bot is read by speech synthesis (the same words, never rephrased), what the
        caller says reaches ``@bot.on_call_speech`` through transcription only, and the keypad works as before.
        No AI leads the call and the model never answers on its own: nothing is said unless your code returns
        it. Choose it for a test on the keypad, with files (``Say.play``) and answers spoken aloud.
        """
        return dataclasses.replace(self, no_voice_line=True, wait=None)

    def without_sounds(self) -> "Say":
        """In ``@bot.on_call_start`` only: this whole call has NO opening jingle and NO waiting music.

            @bot.on_call_start
            def greet(call, ctx):
                return Say("Bonjour, c'est Dodokpo. Pour le test, faites le 1.").without_sounds()

        Without it, a short jingle plays when the call is picked up (2.5 seconds at least), then your greeting,
        and a soft music covers a turn of your code that lasts. With it, the call starts with your greeting, about
        1.5 seconds sooner, and a slow turn is silent: say a waiting sentence yourself. The short sound that
        confirms a key (``Keypad(sound=…)``) is not changed by this.
        """
        return dataclasses.replace(self, no_sounds=True)

    def live(self, instructions: str, tools: Optional[Iterable[Any]] = None, *,
             max_seconds: Optional[int] = None, goodbye: Optional[str] = None) -> "Say":
        """From this turn on, the voice leads the call ON ITS OWN: a real-time conversation, no wait.

            @bot.on_call_keys
            def choose(entry, ctx):
                if entry.digits == "3":
                    return Say("C'est parti. What did you do today?").live(
                        "You chat in English with a B1 learner about travel. Short sentences, one question at a "
                        "time. Never correct during the talk.", tools=[topics, weak_points])
                ...

        The voice says the sentence, then answers the caller by itself, in less than a second: your
        ``@bot.on_call_speech`` is NOT called while it leads. ``instructions`` (``MAX_LIVE_INSTRUCTIONS`` characters
        at most) are added to the rules of Technas, never in their place: give the role, the language, the level,
        what to avoid. ``tools``: the functions under ``@bot.tool`` (or their names) the voice may call to read
        your data, e.g. the topics or the weak points of the person; leave it out for all the tools of the bot.
        Keep each tool fast: the caller waits while it runs.

        ``max_seconds`` (15 to 3600, from the start of the live part) is the longest it lasts: the voice then says
        ``goodbye`` if you give one, and hangs up BY ITSELF, without asking your code. Use it when time costs you
        money: a reminder that ends the call can be late or lost, this cannot. Another ``.live(…)`` or
        ``.end_live()`` cancels the count::

            Say("C'est parti.").live("You chat in English…", max_seconds=120, goodbye="Ton temps est fini.")

        The keypad still reaches ``@bot.on_call_keys``: return ``Say("…").end_live()`` there to lead again, or
        ``Say("…").hangup()``. ``@bot.on_call_end`` receives the whole conversation in ``transcript``. If the
        account cannot pay for the voice, the request is ignored and ``@bot.on_call_speech`` is called as before:
        keep it working. Not in ``@bot.on_call_start`` and not in a call ``.without_voice_line()``.
        """
        self._open("the live part (.live(…))")
        chosen = None if tools is None else tuple(tools)
        return dataclasses.replace(self, direct=Live(instructions, chosen, max_seconds, goodbye))

    def end_live(self) -> "Say":
        """After ``.live(…)``: the voice says the sentence and your code leads the call again.

        Return it from ``@bot.on_call_keys`` (the caller pressed a key): ``@bot.on_call_speech`` is called again
        for what the caller says next. To stop a live part after some time: ``.live(…, max_seconds=…)``.
        """
        self._open("the end of the live part (.end_live())")
        return dataclasses.replace(self, direct=False)

    def hangup(self) -> "Say":
        """The voice says the sentence, then hangs up. Ends the call: nothing follows."""
        self._open("the other calls")
        return dataclasses.replace(self, end=_HANGUP, silent=False, wait=None)

    def handoff(self) -> "Say":
        """The voice says the sentence, the call ends, and your team is told, as for a written hand-off.

        The call is NOT transferred to a phone: say in the sentence that someone calls or writes back.
        As after ``Reply.handoff``: your team is told by e-mail at the address of
        ``Bot(…, team=Team(email="…"))`` (without ``team``, the owner of the account is told), and the bot stays silent in
        writing for this person for ``silence`` (2 hours by default; ``timedelta(0)``: never silent), or until
        ``technas handback <number>``, or until the person picks the "Continuer ici" button. A new call of
        the same person is still answered: only written messages wait for your team.
        """
        self._open("the other calls")
        return dataclasses.replace(self, end=_HANDOFF, silent=False, wait=None)

    @staticmethod
    def of(value: Any) -> "Say":
        """What a call handler may return: a ``Say``, or a ``str`` (the same as ``Say(str)``)."""
        if isinstance(value, Say):
            return value
        if isinstance(value, str):
            return Say(value)
        if value is None:
            raise ReplyError("The handler returned nothing, and a call is never silent: return a Say, "
                             "e.g. return Say(\"Je vous écoute.\").")
        if isinstance(value, Reply):
            raise ReplyError("The handler returned a Reply, and the person is on a call: return a Say, e.g. "
                             "Say(\"…\"). Its .text(…) and .link(…) send WhatsApp messages during the call.")
        raise ReplyError(f"The handler returned a {_kind(value)}: return a Say (Say(\"…\")) or a str.")

    @property
    def hangs_up(self) -> bool:
        """True when the voice hangs up after the sentence."""
        return self.end == _HANGUP

    @property
    def hands_off(self) -> bool:
        """True when the call ends and your team is told."""
        return self.end == _HANDOFF

    @property
    def texts(self) -> Tuple[str, ...]:
        """The WhatsApp texts sent with this turn (not the sentence said: that is ``.sentence``)."""
        return tuple(message.text for message in self.messages if isinstance(message, _Text))

    @property
    def links(self) -> Tuple[Link, ...]:
        """The links sent on WhatsApp with this turn."""
        return tuple(message for message in self.messages if isinstance(message, Link))

    @property
    def attachments(self) -> Tuple[Attachment, ...]:
        """The files sent on WhatsApp with this turn."""
        return tuple(message for message in self.messages if isinstance(message, Attachment))

    def to_wire(self) -> Dict[str, Any]:
        """The answer in the format Technas reads: ``{"dire": …, "fin": …, "actions": […]}``."""
        wire: Dict[str, Any] = {"dire": self.sentence}
        if self.silent:
            wire["silence"] = True
        if self.no_voice_line:
            wire["sans_ligne"] = True
        if self.no_sounds:
            wire["sans_sons"] = True
        if self.listening_to is not None:
            wire["ecouter"] = self.listening_to
        if self.menu is not None:
            wire["menu"] = self.menu.to_wire()
        if self.wait is not None:
            wire["attente_s"] = self.wait
        if self.end is not None:
            wire["fin"] = _ENDS[self.end]
        if self.direct is not None:
            wire["direct"] = self.direct.to_wire() if isinstance(self.direct, Live) else False
        if self.messages:
            wire["actions"] = _wire_actions(self.messages)
        if self.plays:
            wire["jouer"] = [play.to_wire() for play in self.plays]
        if self.shown is not None:
            wire[_SHOW] = self.shown.to_wire() if isinstance(self.shown, Show) else False
        return wire

    def _only_shows(self) -> Dict[str, Any]:
        """The answer of ``Say.show(…)`` alone where nothing else is said (an image of the camera, a reminder)."""
        return {_SHOW: self.to_wire()[_SHOW]}


@dataclass(frozen=True)
class Payment:
    """A payment asked in a reply. ``ctx.sales.request(…)`` builds it; Technas sends the invoice or the button."""

    product: str
    data: Optional[Dict[str, Any]] = None
    text: Optional[str] = None
    button: Optional[str] = None
    url: Optional[str] = None

    def to_wire(self) -> Dict[str, Any]:
        given = (("donnees", self.data), ("texte", self.text), ("bouton", self.button), ("url", self.url))
        return {"type": "paiement", "produit": self.product, **{key: value for key, value in given if value is not None}}


def _wire_actions(actions: Iterable[Any]) -> List[Dict[str, Any]]:
    return [{"type": "lien", **action.to_wire()} if isinstance(action, Link) else action.to_wire() for action in actions]


# ── The Technas AI: what a guard decides about a tool call ───────────────────────────────────

_ALLOW, _DENY, _REPLACE = "allow", "deny", "replace"


def _arguments(value: Any, what: str) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise BotError(f"{what} are an object, e.g. {{\"montant\": 50}}, not {_kind(value)}.")
    try:
        copied = json.loads(json.dumps(dict(value), ensure_ascii=False))
    except (TypeError, ValueError) as error:
        raise BotError(f"{what} must be JSON (str, int, float, bool, None, list, dict): {error}.") from None
    if not isinstance(copied, dict):
        raise BotError(f"{what} are an object, e.g. {{\"montant\": 50}}.")
    return cast(Dict[str, Any], copied)


@dataclass(frozen=True)
class Decision:
    """What ``@bot.on_tool_call`` decides. Built by ``call.allow()``, ``call.deny("…")`` and ``call.replace(…)``."""

    #: ``"allow"``, ``"deny"`` or ``"replace"``.
    kind: str = _ALLOW
    #: For ``"deny"``: the sentence given back to the AI, which then answers the person with it in mind.
    reason: Optional[str] = None
    #: For ``"replace"``: the arguments the tool is called with.
    arguments: Optional[Mapping[str, Any]] = None

    def __post_init__(self) -> None:
        if self.kind not in (_ALLOW, _DENY, _REPLACE):
            raise BotError("Decide with call.allow(), call.deny(\"…\") or call.replace(…).")
        if self.kind == _DENY:
            _text(self.reason, "The reason of call.deny(…)", MAX_DENY_REASON, BotError,
                  empty="the AI needs it to answer the person. Write one sentence, e.g. "
                        "call.deny(\"Un remboursement de plus de 100 est fait par une personne.\").")
        elif self.reason is not None:
            raise BotError("Only call.deny(\"…\") takes a reason.")
        if self.kind == _REPLACE:
            object.__setattr__(self, "arguments",
                               types.MappingProxyType(_arguments(self.arguments, "The arguments of call.replace(…)")))
        elif self.arguments is not None:
            raise BotError("Only call.replace(…) takes arguments.")

    @property
    def allowed(self) -> bool:
        """True when the tool is called as the AI asked."""
        return self.kind == _ALLOW

    @property
    def denied(self) -> bool:
        """True when the tool is NOT called: the AI receives ``reason``."""
        return self.kind == _DENY

    @property
    def replaced(self) -> bool:
        """True when the tool is called with other arguments."""
        return self.kind == _REPLACE

    def to_wire(self) -> Dict[str, Any]:
        """The answer in the format Technas reads: ``{"decision": …}``."""
        if self.kind == _DENY:
            return {"decision": "refuser", "raison": self.reason}
        if self.kind == _REPLACE:
            return {"decision": "modifier", "arguments": dict(self.arguments or {})}
        return {"decision": "permettre"}


@dataclass(frozen=True)
class ToolCall:
    """The Technas AI is about to call a tool: what ``@bot.on_tool_call`` receives, and decides about.

        return call.allow()                      # the tool is called (returning None does the same)
        return call.deny("Un remboursement de plus de 100 est fait par une personne.")
        return call.replace(montant=50)          # the tool is called with montant=50, the rest unchanged
    """

    #: The name of the tool: yours without prefix (``etat_commande``), or the full name of a tool of a
    #: Technas connector (``agenda__creer``).
    tool: str = ""
    #: The arguments the AI gives, read-only. Change them with ``call.replace(…)``.
    arguments: Mapping[str, Any] = field(default_factory=dict)
    #: What the person asked.
    text: str = ""
    #: The number of the person, digits only.
    sender: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "arguments", types.MappingProxyType(_arguments(self.arguments, "The arguments of a tool call")))

    @staticmethod
    def from_event(event: Mapping[str, Any]) -> "ToolCall":
        given = event.get("arguments")
        return ToolCall(tool=str(event.get("tool") or ""), arguments=given if isinstance(given, Mapping) else {},
                        text=str(event.get("text") or ""), sender=str(event.get("from") or ""))

    def allow(self) -> Decision:
        """Let the AI call the tool as it asked."""
        return Decision(_ALLOW)

    def deny(self, reason: str) -> Decision:
        """Stop the call. ``reason`` (300 characters at most) goes back to the AI, which answers the person."""
        return Decision(_DENY, reason=reason)

    def replace(self, arguments: Optional[Mapping[str, Any]] = None, /, **named: Any) -> Decision:
        """Let the AI call the tool with other arguments.

        What you give is laid OVER the arguments the AI chose: an argument you name is changed (or
        added), every other one stays as the AI wrote it. Both ways of writing do the same:
        ``call.replace(montant=50)`` and ``call.replace({"montant": 50})``. The second one takes a
        name kept in a constant: ``call.replace({Argument.AMOUNT: 50})``. No argument is ever
        removed; to stop the call, ``call.deny("…")``.
        """
        if arguments is None and not named:
            raise BotError("call.replace(…) needs what to change, e.g. call.replace(montant=50). To change "
                           "nothing: call.allow().")
        given = _arguments(arguments, "The arguments of call.replace(…)") if arguments is not None else {}
        return Decision(_REPLACE, arguments={**self.arguments, **given, **named})

    @staticmethod
    def decided(value: Any, call: "ToolCall") -> Decision:
        """What ``@bot.on_tool_call`` may return: a ``Decision``, or ``None`` (the same as ``call.allow()``)."""
        if value is None:
            return call.allow()
        if isinstance(value, Decision):
            return value
        raise BotError(f"@bot.on_tool_call returned a {_kind(value)}: return call.allow(), call.deny(\"…\") or "
                       "call.replace(…). Returning nothing allows the call.")


def _person_on(channel: Any, sender: str) -> str:
    """The person of a test, as Technas names them: no phone number outside WhatsApp, an id (``telegram-…``, and
    ``tc-`` then a UUID on Technas Chat)."""
    where = _plain(channel)
    if sender == "22890000000" and where in [c.value for c in _WRITTEN if c is not Channel.WHATSAPP]:
        return _test_person(where)
    return sender


def _test_channel(channel: Any, method: str) -> Channel:
    """The channel a reminder is played on, in a test: ``Channel.WHATSAPP`` or ``Channel.CALL``."""
    given = _plain(channel)
    if given not in [c.value for c in _WRITTEN] + [Channel.CALL.value]:
        raise BotError(f"{method}(channel={channel!r}): Channel.WHATSAPP (written, the default), Channel.INSTAGRAM, "
                       "Channel.MESSENGER, Channel.TELEGRAM, Channel.TECHNAS_CHAT or Channel.CALL (the person is still on the call "
                       "that asked it).")
    return Channel(given)


def _come_back(value: Any, on_call: bool, where: str, subject: str,
               fit: Callable[[Reply], Reply] = lambda reply: reply) -> Tuple[Optional[Reply], Optional[Say], Dict[str, Any]]:
    """What ``@bot.on_due`` or ``@bot.on_callback`` returned: (what is written, what the voice says, the answer).

    Written (``on_call`` False): a ``Reply`` or a ``str``, as for a message. During the call (``on_call`` True):
    a ``Say`` (its ``.text(…)``, ``.link(…)`` and files leave by message), a ``str``, or a ``Reply``: its texts
    are said as one sentence, its links, files and choices leave by message, a hand-off at the end ends the call."""
    if value is None or isinstance(value, Reply) and value.says_nothing:
        return None, None, {"actions": []}
    if not on_call:
        if isinstance(value, Say):
            raise ReplyError(f"{where} returned a Say, and nobody is on a call now ({subject}.on_call is False): what "
                             "you return is written on WhatsApp. Return a Reply: the same Reply is said during a call "
                             "(its texts) and written after it.")
        reply = fit(Reply.of(value))
        return reply, None, _reply_wire(reply)
    if isinstance(value, str):
        value = Say(value)
    if isinstance(value, Say):
        # Say.show(url) alone says nothing: the image is shown, the call goes on.
        say = value if value.silent and value.shown is not None else Say(value.sentence, value.end, shown=value.shown)
        written: Tuple[Any, ...] = value.messages
        quoted = None
    elif isinstance(value, Reply):
        actions, quoted = value.actions, value.quoted
        ending = actions[-1] if actions and isinstance(actions[-1], _Handoff) else None
        spoken = [action.text.strip() for action in actions if isinstance(action, (_Text, _Handoff))]
        written = tuple(action for action in actions if not isinstance(action, (_Text, _Handoff)))
        try:
            say = Say(" ".join(spoken), _HANDOFF if ending is not None else None) if spoken else None
        except ReplyError:
            raise ReplyError(f"{where} returned a Reply whose texts make {len(' '.join(spoken)):,} characters, and the "
                             f"person is still on the call ({subject}.on_call): the voice says them, {MAX_SAY} "
                             "characters at most. Say less, and send the details by message: "
                             "Say(\"…\").text(\"…\").") from None
    else:
        raise ReplyError(f"{where} returned a {_kind(value)}, and the person is still on the call ({subject}.on_call): "
                         "return Say(\"…\"), a str or a Reply; or None to say nothing.")
    wire: Dict[str, Any] = {} if say is None else say._only_shows() if say.silent else say.to_wire()
    reply = Reply(written, quoted) if written else None
    if written:
        wire["actions"] = _wire_actions(written)      # sent by message, while the voice speaks
    if quoted is not None:
        wire["citer"] = quoted
    if not wire:
        wire = {"actions": []}
    return reply, say, wire


def _reply_wire(reply: Reply) -> Dict[str, Any]:
    """The answer of a reply; one that holds nothing any more (it only replaced messages, or only closed a group
    where it may not) sends no message."""
    return reply.to_wire() if reply.actions or reply._writing is not None or reply._nothing else {"actions": []}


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
    #: The reminders the handler asked with ``ctx.later``, in order: play one with ``bot.test_due(later.data)``.
    later: Tuple[Later, ...] = ()
    #: The return addresses the handler asked with ``ctx.callback``: play one with ``bot.test_callback(…, data=….data)``.
    callbacks: Tuple[Callback, ...] = ()
    #: The keys the handler cancelled with ``ctx.cancel(key)``, in order.
    cancelled: Tuple[str, ...] = ()
    #: True when the handler cancelled everything that waits for this person (``ctx.cancel()``).
    cancelled_all: bool = False
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)
    #: The channel the message was played on: ``Channel.WHATSAPP`` unless ``test_message(…, channel=…)`` says otherwise.
    channel: Union[Channel, str] = Channel.WHATSAPP
    #: The messages the handler replaced with ``ctx.update(handle, reply)``, in order: each has ``.handle`` and ``.reply``.
    updates: Tuple[Update, ...] = ()

    @property
    def fallbacks(self) -> Tuple[str, ...]:
        """What Technas replaces to send this answer on ``channel``, one sentence each: a list that becomes quick
        replies, a caption that becomes a message… Empty when it leaves as written, and always on WhatsApp.

            turn = bot.test_message("menu", channel=Channel.INSTAGRAM)
            assert turn.fallbacks == ()
        """
        from .channels import fallbacks

        return fallbacks(self.wire, self.channel)

    @property
    def bubbles_sent(self) -> int:
        """How many WhatsApp bubbles this answer makes, as Technas sends them (each one is billed by Meta).
        Compare ``Bubbles.SEPARATE`` and ``Bubbles.JOINED`` on the same exchange."""
        return bubbles_sent(self.wire)


#: The pages where people pay. The same list as Technas and technas-node: a link to one never leaves on Telegram.
PAYMENT_PAGES = (r"pay-api\.technas\.fr/checkout", r"pay\.technas\.fr", r"checkout\.stripe\.com", r"buy\.stripe\.com",
                 r"(?:[a-z0-9-]+\.)*saspay\.me", r"(?:www\.)?paypal\.me")
_PAYMENT_LINK = re.compile(r"(?<![\w.-])(?:" + "|".join(PAYMENT_PAGES) + r")(?![\w-])", re.I)


def _no_payment_on_telegram(turn: Turn) -> Turn:
    """A test refuses the reply Technas would have to mask: the developer learns it before anyone writes."""
    if _plain(turn.channel) == Channel.TELEGRAM.value and _PAYMENT_LINK.search(
            json.dumps([a for a in turn.wire.get("actions") or [] if a.get("type") != "paiement"], ensure_ascii=False)):
        raise ReplyError(
            "This reply has a payment link, and Telegram only allows its own Stars for digital goods: it closes a bot that "
            "takes another payment. Technas hides the link there, and the bot can no longer join Telegram with this "
            "version. Declare what you sell with bot.sell(Product(…)) and ask with ctx.sales.request(…): Technas "
            "then sends an invoice in Stars, or the page of an object.")
    return turn


#: The body of a bubble that takes the texts with ``Bubbles.JOINED`` (WhatsApp allows 1,024; Technas keeps a margin).
MAX_JOINED_BODY = 1000


def bubbles_sent(wire: Mapping[str, Any]) -> int:
    """The bubbles an answer (``turn.wire``) makes on WhatsApp, the way Technas sends it: every text together in
    ONE bubble, then one per link, file, card and question; with ``"bulles": "jointes"``, the texts go inside the
    first of them when it is a question or a link (the whole fits ``MAX_JOINED_BODY``), or become its caption when it
    is an image, a video or a document without one; with ``"bulles": "par_texte"``, one bubble per text."""
    actions = [a for a in (wire.get("actions") or []) if isinstance(a, Mapping)]
    texts = [a["texte"].strip() for a in actions if a.get("type") in ("texte", "humain")]
    others = [a for a in actions if a.get("type") not in ("texte", "humain")]
    if any(a.get("type") == "humain" for a in actions):
        return 1                                    # a hand-off: the texts and its sentence, one bubble
    if wire.get("bulles") == Bubbles.PER_TEXT.value:
        return len(texts) + len(others)
    first = others[0] if others else {}
    if texts and others and wire.get("bulles") == Bubbles.JOINED.value:
        if first.get("type") in ("choix", "lien") and len(
                "\n\n".join(texts + [str(first.get("texte") or "").strip()])) <= MAX_JOINED_BODY:
            return len(others)
        if (first.get("type") == "media" and first.get("genre") in ("image", "video", "document")
                and not first.get("legende") and len("\n\n".join(texts)) <= MAX_JOINED_BODY):
            return len(others)              # the texts become the caption of the image, video or document
    return (1 if texts else 0) + len(others)


@dataclass(frozen=True)
class DueTurn:
    """What ``bot.test_due`` returns: one reminder, played as Technas would play it."""

    #: What is written to the person, or ``None``. During the call: the links, files and choices sent by
    #: message while the voice speaks.
    reply: Optional[Reply] = None
    #: True when the person would receive it: a reply (or a sentence said on the call), and ``due.can_reply``.
    sent: bool = False
    #: The memory of the conversation after the reminder: kept even when nothing is sent.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: The reminders asked again with ``ctx.later``: play the next one with ``bot.test_due(…, attempt=2)``.
    later: Tuple[Later, ...] = ()
    #: The return addresses asked with ``ctx.callback``.
    callbacks: Tuple[Callback, ...] = ()
    #: What the voice says (``.sentence``, ``.hands_off``, ``.hangs_up``), when the reminder is played during the
    #: call (``channel=Channel.CALL``), else ``None``.
    say: Optional[Say] = None
    #: The keys the handler cancelled with ``ctx.cancel(key)``, in order.
    cancelled: Tuple[str, ...] = ()
    #: True when the handler cancelled everything that waits for this person (``ctx.cancel()``).
    cancelled_all: bool = False
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class CallbackTurn:
    """What ``bot.test_callback`` returns: one return address called (or expired), played as Technas would."""

    #: What is written to the person, or ``None``. During the call: the links, files and choices sent by
    #: message while the voice speaks.
    reply: Optional[Reply] = None
    #: True when the person would receive it: a reply (or a sentence said on the call), and ``result.can_reply``.
    sent: bool = False
    #: The memory of the conversation afterwards: kept even when nothing is sent.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged (the address of a return address is written ``…/***``).
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: The reminders asked with ``ctx.later``.
    later: Tuple[Later, ...] = ()
    #: The return addresses asked again with ``ctx.callback``.
    callbacks: Tuple[Callback, ...] = ()
    #: What the voice says (``.sentence``, ``.hands_off``, ``.hangs_up``), when the address is played during the
    #: call (``channel=Channel.CALL``), else ``None``.
    say: Optional[Say] = None
    #: The keys the handler cancelled with ``ctx.cancel(key)``, in order.
    cancelled: Tuple[str, ...] = ()
    #: True when the handler cancelled everything that waits for this person (``ctx.cancel()``).
    cancelled_all: bool = False
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Send:
    """A message a scheduled task writes to someone: ``ctx.send("22890000000", Reply.text("…"))`` makes it.

    It leaves only if the 24 hours of WhatsApp of that person with this account are open (they wrote less than
    24 hours ago): WhatsApp forbids a free message outside them. Otherwise nothing leaves, and ``technas logs``
    counts it.
    """

    #: The number, digits only, with the country code: ``"22890000000"``.
    to: str
    #: What is written: texts, links, files, choices, cards. Never a hand-off (``Reply.handoff``).
    reply: Reply

    def to_wire(self) -> Dict[str, Any]:
        return {"a": self.to, "actions": self.reply.to_wire()["actions"]}


@dataclass(frozen=True)
class ScheduleTurn:
    """What ``bot.test_schedule`` returns: one run of a scheduled task, played as Technas would play it."""

    #: The run the handler received.
    run: ScheduledRun
    #: The messages it asked to send (``ctx.send``), in order. Technas sends those whose 24 hours are open.
    sends: Tuple[Send, ...] = ()
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas: ``{}``, or ``{"envois": […]}``.
    wire: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StatusTurn:
    """What ``bot.test_status`` returns: one status of a tracked message, played as Technas would play it."""

    #: The memory of the conversation after it (``@bot.on_status`` keeps what it learns there).
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas: ``{}``, or ``{"etat": …}``. Nothing is ever sent to the person.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ChannelConnectedTurn:
    """What ``bot.test_channel_connected`` returns: one account just connected, played as Technas would play it."""

    #: What the handler kept in ``ctx.state``.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas: ``{}``, or ``{"etat": …}``. Nothing is ever sent to anyone.
    wire: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Spoken:
    """What ``bot.test_call_start``, ``bot.test_call_speech`` and ``bot.test_call_keys`` return: one turn of a call."""

    #: What the voice says, and what goes with it (``.sentence``, ``.hangs_up``, ``.hands_off``, ``.texts``, ``.links``).
    say: Say
    #: The memory of the conversation after this turn: give it to the next ``test_…(state=…)``.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: The reminders the handler asked with ``ctx.later``: play one on the call with
    #: ``bot.test_due(later.data, channel=Channel.CALL)``.
    later: Tuple[Later, ...] = ()
    #: The return addresses the handler asked with ``ctx.callback``.
    callbacks: Tuple[Callback, ...] = ()
    #: The keys the handler cancelled with ``ctx.cancel(key)``, in order.
    cancelled: Tuple[str, ...] = ()
    #: True when the handler cancelled everything that waits for this person (``ctx.cancel()``).
    cancelled_all: bool = False
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)

    @property
    def closes_stream(self) -> bool:
        """True when the handler ended the live stream of the call (``stream.close()``)."""
        return self.wire.get("flux") == _CLOSE_STREAM["flux"]


@dataclass(frozen=True)
class Watched:
    """What ``bot.test_call_video``, ``bot.test_call_camera``, ``bot.test_call_microphone`` and
    ``bot.test_call_interrupted`` return: what the bot did with one image of the camera, or when the caller turned
    the camera off or back on, muted the microphone or opened it again, or cut the assistant off."""

    #: What the voice says, or ``None`` when the bot only looked (the usual case). ``.say.hangs_up`` ends the call.
    say: Optional[Say] = None
    #: The memory of the conversation after this event: give it to the next ``test_…(state=…)``.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas: ``{}`` when the bot says nothing.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)

    @property
    def closes_stream(self) -> bool:
        """True when the handler ended the live stream of the call (``stream.close()``)."""
        return self.wire.get("flux") == _CLOSE_STREAM["flux"]


@dataclass(frozen=True)
class AfterCall:
    """What ``bot.test_call_end`` returns."""

    #: The WhatsApp messages sent to the caller after the call, or ``None`` when the bot sends nothing.
    reply: Optional[Reply] = None
    #: The memory of the conversation after the call.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Hooked:
    """What ``bot.test_before_reply``, ``bot.test_after_reply`` and ``bot.test_unknown`` return."""

    #: What the bot sends in place of the AI, or ``None`` when it lets the AI go on.
    reply: Optional[Reply] = None
    #: True when the bot stepped aside: the AI answers (before), its answer leaves unchanged (after),
    #: the hand-off of Technas is sent (unknown).
    passed: bool = True
    #: The memory of the conversation after this run.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Guarded:
    """What ``bot.test_tool_call`` returns."""

    #: What was decided: ``.allowed``, ``.denied`` (with ``.reason``) or ``.replaced`` (with ``.arguments``).
    decision: Decision
    #: The memory of the conversation after this run.
    state: Dict[str, Any] = field(default_factory=dict)
    #: What the handler logged.
    logs: Tuple[str, ...] = ()
    #: The exact answer sent to Technas.
    wire: Dict[str, Any] = field(default_factory=dict)
    #: What the bot keeps of this person after this event (``ctx.profile``): give it to the next ``test_…(profile=…)``.
    profile: Dict[str, Any] = field(default_factory=dict)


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


# ── The language and the clock of a bot, as constants ────────────────────────────────────────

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
    FR_MA = "fr-MA"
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


#: The same constants, in French: ``Langue.FR``.
Langue = Language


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
    AMERICA_BAHIA = "America/Bahia"
    AMERICA_BAHIA_BANDERAS = "America/Bahia_Banderas"
    AMERICA_BARBADOS = "America/Barbados"
    AMERICA_BELEM = "America/Belem"
    AMERICA_BELIZE = "America/Belize"
    AMERICA_BLANC_SABLON = "America/Blanc-Sablon"
    AMERICA_BOA_VISTA = "America/Boa_Vista"
    AMERICA_BOGOTA = "America/Bogota"
    AMERICA_BOISE = "America/Boise"
    AMERICA_CAMBRIDGE_BAY = "America/Cambridge_Bay"
    AMERICA_CAMPO_GRANDE = "America/Campo_Grande"
    AMERICA_CANCUN = "America/Cancun"
    AMERICA_CARACAS = "America/Caracas"
    AMERICA_CAYENNE = "America/Cayenne"
    AMERICA_CAYMAN = "America/Cayman"
    AMERICA_CHICAGO = "America/Chicago"
    AMERICA_CHIHUAHUA = "America/Chihuahua"
    AMERICA_CIUDAD_JUAREZ = "America/Ciudad_Juarez"
    AMERICA_COSTA_RICA = "America/Costa_Rica"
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
    AMERICA_FORT_NELSON = "America/Fort_Nelson"
    AMERICA_FORTALEZA = "America/Fortaleza"
    AMERICA_GLACE_BAY = "America/Glace_Bay"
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
    AMERICA_INUVIK = "America/Inuvik"
    AMERICA_IQALUIT = "America/Iqaluit"
    AMERICA_JAMAICA = "America/Jamaica"
    AMERICA_JUNEAU = "America/Juneau"
    AMERICA_KENTUCKY_LOUISVILLE = "America/Kentucky/Louisville"
    AMERICA_KENTUCKY_MONTICELLO = "America/Kentucky/Monticello"
    AMERICA_KRALENDIJK = "America/Kralendijk"
    AMERICA_LA_PAZ = "America/La_Paz"
    AMERICA_LIMA = "America/Lima"
    AMERICA_LOS_ANGELES = "America/Los_Angeles"
    AMERICA_LOWER_PRINCES = "America/Lower_Princes"
    AMERICA_MACEIO = "America/Maceio"
    AMERICA_MANAGUA = "America/Managua"
    AMERICA_MANAUS = "America/Manaus"
    AMERICA_MARIGOT = "America/Marigot"
    AMERICA_MARTINIQUE = "America/Martinique"
    AMERICA_MATAMOROS = "America/Matamoros"
    AMERICA_MAZATLAN = "America/Mazatlan"
    AMERICA_MENOMINEE = "America/Menominee"
    AMERICA_MERIDA = "America/Merida"
    AMERICA_METLAKATLA = "America/Metlakatla"
    AMERICA_MEXICO_CITY = "America/Mexico_City"
    AMERICA_MIQUELON = "America/Miquelon"
    AMERICA_MONCTON = "America/Moncton"
    AMERICA_MONTERREY = "America/Monterrey"
    AMERICA_MONTEVIDEO = "America/Montevideo"
    AMERICA_MONTSERRAT = "America/Montserrat"
    AMERICA_NASSAU = "America/Nassau"
    AMERICA_NEW_YORK = "America/New_York"
    AMERICA_NOME = "America/Nome"
    AMERICA_NORONHA = "America/Noronha"
    AMERICA_NORTH_DAKOTA_BEULAH = "America/North_Dakota/Beulah"
    AMERICA_NORTH_DAKOTA_CENTER = "America/North_Dakota/Center"
    AMERICA_NORTH_DAKOTA_NEW_SALEM = "America/North_Dakota/New_Salem"
    AMERICA_NUUK = "America/Nuuk"
    AMERICA_OJINAGA = "America/Ojinaga"
    AMERICA_PANAMA = "America/Panama"
    AMERICA_PARAMARIBO = "America/Paramaribo"
    AMERICA_PHOENIX = "America/Phoenix"
    AMERICA_PORT_AU_PRINCE = "America/Port-au-Prince"
    AMERICA_PORT_OF_SPAIN = "America/Port_of_Spain"
    AMERICA_PORTO_VELHO = "America/Porto_Velho"
    AMERICA_PUERTO_RICO = "America/Puerto_Rico"
    AMERICA_PUNTA_ARENAS = "America/Punta_Arenas"
    AMERICA_RANKIN_INLET = "America/Rankin_Inlet"
    AMERICA_RECIFE = "America/Recife"
    AMERICA_REGINA = "America/Regina"
    AMERICA_RESOLUTE = "America/Resolute"
    AMERICA_RIO_BRANCO = "America/Rio_Branco"
    AMERICA_SANTAREM = "America/Santarem"
    AMERICA_SANTIAGO = "America/Santiago"
    AMERICA_SANTO_DOMINGO = "America/Santo_Domingo"
    AMERICA_SAO_PAULO = "America/Sao_Paulo"
    AMERICA_SCORESBYSUND = "America/Scoresbysund"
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
    AMERICA_TIJUANA = "America/Tijuana"
    AMERICA_TORONTO = "America/Toronto"
    AMERICA_TORTOLA = "America/Tortola"
    AMERICA_VANCOUVER = "America/Vancouver"
    AMERICA_WHITEHORSE = "America/Whitehorse"
    AMERICA_WINNIPEG = "America/Winnipeg"
    AMERICA_YAKUTAT = "America/Yakutat"
    ANTARCTICA_CASEY = "Antarctica/Casey"
    ANTARCTICA_DAVIS = "Antarctica/Davis"
    ANTARCTICA_DUMONTDURVILLE = "Antarctica/DumontDUrville"
    ANTARCTICA_MACQUARIE = "Antarctica/Macquarie"
    ANTARCTICA_MAWSON = "Antarctica/Mawson"
    ANTARCTICA_MCMURDO = "Antarctica/McMurdo"
    ANTARCTICA_PALMER = "Antarctica/Palmer"
    ANTARCTICA_ROTHERA = "Antarctica/Rothera"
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
    ASIA_ATYRAU = "Asia/Atyrau"
    ASIA_BAGHDAD = "Asia/Baghdad"
    ASIA_BAHRAIN = "Asia/Bahrain"
    ASIA_BAKU = "Asia/Baku"
    ASIA_BANGKOK = "Asia/Bangkok"
    ASIA_BARNAUL = "Asia/Barnaul"
    ASIA_BEIRUT = "Asia/Beirut"
    ASIA_BISHKEK = "Asia/Bishkek"
    ASIA_BRUNEI = "Asia/Brunei"
    ASIA_CHITA = "Asia/Chita"
    ASIA_COLOMBO = "Asia/Colombo"
    ASIA_DAMASCUS = "Asia/Damascus"
    ASIA_DHAKA = "Asia/Dhaka"
    ASIA_DILI = "Asia/Dili"
    ASIA_DUBAI = "Asia/Dubai"
    ASIA_DUSHANBE = "Asia/Dushanbe"
    ASIA_FAMAGUSTA = "Asia/Famagusta"
    ASIA_GAZA = "Asia/Gaza"
    ASIA_HEBRON = "Asia/Hebron"
    ASIA_HO_CHI_MINH = "Asia/Ho_Chi_Minh"
    ASIA_HONG_KONG = "Asia/Hong_Kong"
    ASIA_HOVD = "Asia/Hovd"
    ASIA_IRKUTSK = "Asia/Irkutsk"
    ASIA_JAKARTA = "Asia/Jakarta"
    ASIA_JAYAPURA = "Asia/Jayapura"
    ASIA_JERUSALEM = "Asia/Jerusalem"
    ASIA_KABUL = "Asia/Kabul"
    ASIA_KAMCHATKA = "Asia/Kamchatka"
    ASIA_KARACHI = "Asia/Karachi"
    ASIA_KATHMANDU = "Asia/Kathmandu"
    ASIA_KHANDYGA = "Asia/Khandyga"
    ASIA_KOLKATA = "Asia/Kolkata"
    ASIA_KRASNOYARSK = "Asia/Krasnoyarsk"
    ASIA_KUALA_LUMPUR = "Asia/Kuala_Lumpur"
    ASIA_KUCHING = "Asia/Kuching"
    ASIA_KUWAIT = "Asia/Kuwait"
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
    ASIA_RIYADH = "Asia/Riyadh"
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
    ASIA_THIMPHU = "Asia/Thimphu"
    ASIA_TOKYO = "Asia/Tokyo"
    ASIA_TOMSK = "Asia/Tomsk"
    ASIA_ULAANBAATAR = "Asia/Ulaanbaatar"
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
    ATLANTIC_FAROE = "Atlantic/Faroe"
    ATLANTIC_MADEIRA = "Atlantic/Madeira"
    ATLANTIC_REYKJAVIK = "Atlantic/Reykjavik"
    ATLANTIC_SOUTH_GEORGIA = "Atlantic/South_Georgia"
    ATLANTIC_ST_HELENA = "Atlantic/St_Helena"
    ATLANTIC_STANLEY = "Atlantic/Stanley"
    AUSTRALIA_ADELAIDE = "Australia/Adelaide"
    AUSTRALIA_BRISBANE = "Australia/Brisbane"
    AUSTRALIA_BROKEN_HILL = "Australia/Broken_Hill"
    AUSTRALIA_DARWIN = "Australia/Darwin"
    AUSTRALIA_EUCLA = "Australia/Eucla"
    AUSTRALIA_HOBART = "Australia/Hobart"
    AUSTRALIA_LINDEMAN = "Australia/Lindeman"
    AUSTRALIA_LORD_HOWE = "Australia/Lord_Howe"
    AUSTRALIA_MELBOURNE = "Australia/Melbourne"
    AUSTRALIA_PERTH = "Australia/Perth"
    AUSTRALIA_SYDNEY = "Australia/Sydney"
    EUROPE_AMSTERDAM = "Europe/Amsterdam"
    EUROPE_ANDORRA = "Europe/Andorra"
    EUROPE_ASTRAKHAN = "Europe/Astrakhan"
    EUROPE_ATHENS = "Europe/Athens"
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
    EUROPE_ULYANOVSK = "Europe/Ulyanovsk"
    EUROPE_VADUZ = "Europe/Vaduz"
    EUROPE_VATICAN = "Europe/Vatican"
    EUROPE_VIENNA = "Europe/Vienna"
    EUROPE_VILNIUS = "Europe/Vilnius"
    EUROPE_VOLGOGRAD = "Europe/Volgograd"
    EUROPE_WARSAW = "Europe/Warsaw"
    EUROPE_ZAGREB = "Europe/Zagreb"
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
    PACIFIC_FAKAOFO = "Pacific/Fakaofo"
    PACIFIC_FIJI = "Pacific/Fiji"
    PACIFIC_FUNAFUTI = "Pacific/Funafuti"
    PACIFIC_GALAPAGOS = "Pacific/Galapagos"
    PACIFIC_GAMBIER = "Pacific/Gambier"
    PACIFIC_GUADALCANAL = "Pacific/Guadalcanal"
    PACIFIC_GUAM = "Pacific/Guam"
    PACIFIC_HONOLULU = "Pacific/Honolulu"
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
    PACIFIC_PORT_MORESBY = "Pacific/Port_Moresby"
    PACIFIC_RAROTONGA = "Pacific/Rarotonga"
    PACIFIC_SAIPAN = "Pacific/Saipan"
    PACIFIC_TAHITI = "Pacific/Tahiti"
    PACIFIC_TARAWA = "Pacific/Tarawa"
    PACIFIC_TONGATAPU = "Pacific/Tongatapu"
    PACIFIC_WAKE = "Pacific/Wake"
    PACIFIC_WALLIS = "Pacific/Wallis"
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
#: The id of the message ``bot.test_message`` and ``bot.test_media`` play, unless you give another one.
TEST_MESSAGE_ID = "essai"

#: One address, nothing around it: no space, no comma, no angle bracket.
_EMAIL_RE = re.compile(r"[^@\s,;<>\"()]+@[^@\s,;<>\"()]+\.[^@\s,;<>\"().]+")


class Notify(_Constant):
    """How a team with two contacts is told at a hand-off: ``Team(email="…", whatsapp="+228…", notify=Notify.FIRST)``."""

    #: By both: a WhatsApp message (when its 24 h window is open) and an e-mail. The default.
    BOTH = "les_deux"
    #: By the first that works: WhatsApp first (when its 24 h window is open), else the e-mail.
    FIRST = "le_premier"


#: A WhatsApp number: digits only, 8 to 15, a ``+`` in front if you like.
_WHATSAPP_RE = re.compile(r"\+?[0-9]{8,15}")


@dataclass(frozen=True)
class Team:
    """The people who take over when the bot hands a conversation over:
    ``Bot(…, team=Team(email="…", whatsapp="+228…"))``. One contact is enough; at least one is needed.

    ``email``: the address told at each hand-off, by an e-mail with the first name and the number of the
    person, what they wrote, a link to answer on WhatsApp and how to give the conversation back to the
    bot. One address, 254 characters at most: a shared mailbox reaches several people.
    ``whatsapp``: the number of your team, digits only (8 to 15, a ``+`` in front if you like). WhatsApp
    only goes out when the 24 h window is open between this number and the line of the bot; else the
    notice goes by e-mail. Each day the bot sends this number a summary of the hand-offs and asks for an
    answer (one word is enough) to keep the window open.
    ``notify``: ``Notify.BOTH`` (the default: both ways) or ``Notify.FIRST`` (the first that works:
    WhatsApp first, else the e-mail).
    ``silence``: how long the bot stays silent for the person after a hand-off, a ``datetime.timedelta``
    from 0 to 24 hours, to the minute (``silence=timedelta(minutes=30)``). Left out: the default of
    Technas (2 hours). ``timedelta(0)``: your team is told, but the bot never goes silent for this person.
    Right after a hand-off the person receives a "Continuer ici" button (in their language: the ``langue``
    of their profile, else the ``langue`` of the bot), which gives the conversation back to the bot at
    once; your team stays told.
    Your team answers the e-mail of the notice, or quotes the notice on WhatsApp: the bot sends the
    answer to the person ("Réponse de l'équipe : …") and takes the conversation back. The wa.me link
    also lets your team write to the person from its own number.
    Without a team, the e-mail goes to the owner of the account (the address they sign in to the
    Technas Console with), who is not always the one who answers your customers. When nobody can be
    told, there is no hand-off: the sentence is sent, but the bot does not go silent.
    """

    #: The address that receives an e-mail at each hand-off, or None.
    email: Optional[str] = None
    #: The WhatsApp number of the team, digits only (no ``+``), or None.
    whatsapp: Optional[str] = None
    #: Both ways, or the first that works.
    notify: Notify = Notify.BOTH
    #: How long the bot stays silent after a hand-off (0 to 24 h, to the minute; 0: never), or None: the default.
    silence: Optional[timedelta] = None

    def __post_init__(self) -> None:
        example = "Team(email=\"team@example.com\")"
        if self.email is None and self.whatsapp is None:
            raise BotError("A team needs a contact: Team(email=\"team@example.com\"), "
                           "Team(whatsapp=\"+22890000000\"), or both.")
        if self.email is not None:
            if not isinstance(self.email, str):
                raise BotError(f"The e-mail of a team is a text (got a {_kind(self.email)}): write {example}.")
            email = self.email.strip()
            if not email:
                raise BotError(f"The e-mail of a team is empty: write the address your team reads, e.g. {example}.")
            if len(email) > MAX_TEAM_EMAIL:
                raise BotError(f"The e-mail of a team has {len(email)} characters, {MAX_TEAM_EMAIL} at most.")
            if not _EMAIL_RE.fullmatch(email):
                raise BotError(f"The e-mail of a team is ONE address, and {email!r} is not one: write the address "
                               f"your team reads, e.g. {example}. For several people, give a shared mailbox.")
            object.__setattr__(self, "email", email)
        if self.whatsapp is not None:
            if not isinstance(self.whatsapp, str):
                raise BotError(f"The WhatsApp number of a team is a text (got a {_kind(self.whatsapp)}): "
                               "write Team(whatsapp=\"+22890000000\").")
            number = self.whatsapp.strip()
            if not _WHATSAPP_RE.fullmatch(number):
                raise BotError(f"The WhatsApp number of a team is digits only, 8 to 15, a + in front if you like, "
                               f"and {number!r} is not one: write Team(whatsapp=\"+22890000000\").")
            object.__setattr__(self, "whatsapp", number.lstrip("+"))
        if not isinstance(self.notify, Notify):
            raise BotError(f"notify is a Notify (got {self.notify!r}): write notify=Notify.BOTH or notify=Notify.FIRST.")
        if self.silence is not None:
            if not isinstance(self.silence, timedelta):
                raise BotError(f"silence is a duration, a datetime.timedelta (got a {_kind(self.silence)}): write "
                               "silence=timedelta(minutes=30), or timedelta(0) for a bot that is never silent.")
            if not timedelta(0) <= self.silence <= MAX_SILENCE:
                raise BotError(f"silence is from 0 to 24 hours (got {self.silence}): e.g. silence=timedelta(minutes=30).")
            if self.silence % timedelta(minutes=1):
                raise BotError(f"silence is counted to the minute (got {self.silence}): e.g. silence=timedelta(minutes=30).")

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {}
        if self.email is not None:
            wire["email"] = self.email
        if self.whatsapp is not None:
            wire["whatsapp"] = self.whatsapp
        if self.notify is not Notify.BOTH:
            wire["avis"] = self.notify.value
        if self.silence is not None:
            wire["silence_min"] = self.silence // timedelta(minutes=1)
        return wire


#: Settings of a bot, choices of a setting, characters of a text value, of a description (as Technas checks them).
MAX_SETTINGS = 20
MAX_SETTING_CHOICES = 20
MAX_SETTING_TEXT = 500
MAX_SETTING_DESCRIPTION = 200
_SETTING_NAME_RE = re.compile(r"[a-z][a-z0-9_]{0,39}")
#: The type of a value, as people read it, and as the manifest says it.
_SETTING_WIRE = {"string": "texte", "number": "nombre", "boolean": "booleen"}


def _setting_type(value: Any) -> Optional[str]:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number" if value == value and abs(value) < 1e15 else None
    if isinstance(value, str):
        return "string" if len(value) <= MAX_SETTING_TEXT else None
    return None


class Setting:
    """A value the owner of the bot changes WITHOUT deploying again: ``Bot(…, settings=[Setting(…)])``.

        bot = Bot("anglais", settings=[
            Setting("images", choices=["noir_et_blanc", "couleur"], default="noir_et_blanc"),
            Setting("questions", default=20, description="Questions per test"),
        ])

        @bot.on_message
        def answer(message, ctx):
            if ctx.settings["images"] == "couleur": …

    Change it with ``technas settings set anglais images couleur`` (or ``t.functions.settings.set``, or the
    Console): the next event of the bot carries the new value, defaults included. The type is the one of
    ``default``: a text, a number or ``True``/``False``. ``choices`` (texts or numbers) lists the values
    allowed; Technas refuses any other. A setting is not a secret: it is shown in the Console. A key goes in
    ``technas secrets set``.
    """

    __slots__ = ("name", "default", "choices", "description", "type")

    def __init__(self, name: str, *, default: Any, choices: Optional[Iterable[Any]] = None,
                 description: Optional[str] = None) -> None:
        if not isinstance(name, str) or not _SETTING_NAME_RE.fullmatch(name):
            raise SettingError(f"Setting name {name!r}: a lowercase letter, then up to 39 lowercase letters, digits or "
                               "underscores, e.g. Setting(\"images\", default=\"couleur\").")
        default = _plain(default)
        kind = _setting_type(default)
        if kind is None:
            raise SettingError(f"The default of the setting {name!r} is a text of {MAX_SETTING_TEXT} characters at most, "
                               f"a number or True/False (got a {_kind(default)}): it also gives the type of the setting.")
        allowed: Optional[Tuple[Any, ...]] = None
        if choices is not None:
            if isinstance(choices, (str, bytes, Mapping)):
                raise SettingError(f"choices of the setting {name!r} is a list, e.g. choices=[\"noir_et_blanc\", "
                                   "\"couleur\"].")
            allowed = tuple(_plain(choice) for choice in choices)
            if kind == "boolean":
                raise SettingError(f"The setting {name!r} is True or False: it takes no choices.")
            if not 1 <= len(allowed) <= MAX_SETTING_CHOICES:
                raise SettingError(f"The setting {name!r} has {len(allowed)} choices: 1 to {MAX_SETTING_CHOICES}.")
            for choice in allowed:
                if _setting_type(choice) != kind:
                    raise SettingError(f"The choice {choice!r} of the setting {name!r} is not a {kind} like its default.")
            if len({json.dumps(choice) for choice in allowed}) != len(allowed):
                raise SettingError(f"The setting {name!r} lists a choice twice.")
            if default not in allowed:
                raise SettingError(f"The default {default!r} of the setting {name!r} is not among its choices "
                                   f"({', '.join(map(repr, allowed))}).")
        if description is not None and (not isinstance(description, str) or len(description) > MAX_SETTING_DESCRIPTION):
            raise SettingError(f"The description of the setting {name!r} is a text of {MAX_SETTING_DESCRIPTION} "
                               "characters at most.")
        self.name = name
        self.default = default
        self.choices = allowed
        self.description = description.strip() if description else None
        #: ``"string"``, ``"number"`` or ``"boolean"``: the type of ``default``.
        self.type = kind

    def __repr__(self) -> str:
        return (f"Setting({self.name!r}, default={self.default!r}"
                + (f", choices={list(self.choices)!r}" if self.choices else "") + ")")

    def allows(self, value: Any) -> bool:
        """Whether ``value`` may be set: its type, then its choices."""
        value = _plain(value)
        return _setting_type(value) == self.type and (self.choices is None or value in self.choices)

    def check(self, value: Any) -> Any:
        """``value`` when allowed, else ``SettingError`` that says what is."""
        value = _plain(value)
        if not self.allows(value):
            raise SettingError(f"The setting {self.name!r} does not allow {value!r}: "
                               + (f"one of {', '.join(map(repr, self.choices))}." if self.choices else f"a {self.type}."))
        return value

    def to_wire(self) -> Dict[str, Any]:
        wire: Dict[str, Any] = {"nom": self.name, "type": _SETTING_WIRE[self.type], "defaut": self.default}
        if self.choices is not None:
            wire["choix"] = list(self.choices)
        if self.description:
            wire["description"] = self.description
        return wire


class Settings(Mapping[str, Any]):
    """``ctx.settings``: the settings of the bot, as they are set now (the default when nobody set one).
    Read-only: change them with ``technas settings set``, never from the code."""

    __slots__ = ("_values",)

    def __init__(self, values: Optional[Mapping[str, Any]] = None) -> None:
        self._values: Dict[str, Any] = dict(values or {})

    def __getitem__(self, name: str) -> Any:
        try:
            return self._values[name]
        except KeyError:
            known = ", ".join(sorted(self._values)) or "none"
            raise KeyError(f"No setting {name!r} (declared: {known}). Declare it with Bot(…, settings=[Setting({name!r}, "
                           "default=…)]), or read it with ctx.settings.get(name, default).") from None

    def __iter__(self) -> Iterator[str]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __repr__(self) -> str:
        return f"Settings({self._values!r})"


def _setting_values(declared: Mapping[str, Setting], given: Any, *, strict: bool) -> Dict[str, Any]:
    """The value of each declared setting: the one given when allowed, else its default. ``strict`` (a test on your
    machine): an unknown setting or a value not allowed raises ``SettingError`` instead of being left out."""
    values = {name: setting.default for name, setting in declared.items()}
    if not isinstance(given, Mapping):
        if strict and given is not None:
            raise SettingError(f"settings is a dict, e.g. settings={{\"images\": \"couleur\"}} (got a {_kind(given)}).")
        return values
    for name, value in given.items():
        setting = declared.get(name)
        if setting is None:
            if strict:
                raise SettingError(f"The bot declares no setting {name!r} (declared: "
                                   f"{', '.join(declared) or 'none'}): add Setting({name!r}, default=…) to "
                                   "Bot(…, settings=[…]).")
            continue
        if strict:
            values[name] = setting.check(value)
        elif setting.allows(value):
            values[name] = _plain(value)
    return values


class Bot:
    """The code of a bot, hosted by Technas.

    ``name``: how the bot is called on your account: a lowercase letter, then 1 to 31 lowercase
    letters, digits or underscores. It is the name you give to ``technas deploy``, ``invoke``, ``logs``
    and ``remove``, and the one a flow names. The people who write to the bot never see it. Change it
    and deploy: that creates ANOTHER bot, and the old one stays in service with its secrets and its memory.
    ``fallback``: the sentence the person receives when the code crashes, is too slow or answers
    wrong (300 characters at most; Technas has a default one).
    ``timeout``: how long one answer may take, in seconds: you choose, from 1 to 30 (3 by default).
    Past it, the person gets the fallback. If this bot has at least one tool called by our AI
    (``@bot.tool``), answers calls (``@bot.on_call_…``) or steps into the Technas AI
    (``@bot.before_reply``, ``@bot.on_tool_call``, ``@bot.after_reply``, ``@bot.on_unknown``), the most
    you can choose is 6, for the whole bot (messages included): the AI, or the caller, is waiting
    during a live conversation.
    ``timezone``: the clock ``ctx.now()`` reads, a constant: ``Timezone.AFRICA_LOME``,
    ``Timezone.EUROPE_PARIS`` (a city follows summer time), ``Timezone.offset(hours=1)`` (a fixed
    distance from UTC), a ``zoneinfo.ZoneInfo``, or ``None``: the zone of the person's number.
    ``language``: a constant, ``Language.FR`` or ``Language.FR_FR``, handed back in ``message.language``.
    ``network``: the hosts your code calls, e.g. ``["api.example.com"]``.
    ``sdk=True``: the whole Technas SDK travels with the code, and ``ctx.technas`` is a connected client
    (payments, AI, WhatsApp…). Without it, only this light module is packed.
    ``media=True``: the files people send (photo, voice note, video, document) reach ``@bot.on_message``,
    in ``message.media``. Not needed with ``@bot.on_media``, which asks for them by itself. Without
    either, Technas does not keep the files people send to this bot.
    ``team=Team(email="…")``: who is told, by e-mail, each time the bot hands a conversation over
    (``Reply.handoff``, ``Say(…).handoff()``, or the Technas AI that does not know). Without it, the owner
    of the account is told (the address they sign in to the Technas Console with): declare it anyway, with a
    mailbox your team reads. The hand-offs are also listed by ``technas handoffs``.
    ``calls=Calls.AI``: our AI answers the voice calls, with the tools and the instructions of this bot (the
    same 8 tools at most as in writing, at least one tool or instructions, no ``@bot.on_call_speech``; a
    ``@bot.on_call_keys`` stays possible). A call is paid from the AI credits of the account, as in writing.
    ``Calls.CODE``, or nothing: your code answers each turn, when it has ``@bot.on_call_speech``.
    ``channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER]``: where people write to this bot. Without
    it, WhatsApp only. Nothing else changes in the code (see ``Channel``); ``turn.fallbacks`` says what a channel
    renders differently.
    ``model=Model.CLAUDE_SONNET_4_6`` (``from technas import Model``): the AI model of every ``ctx.technas.llm.chat`` and
    ``stream`` of this bot; ``model=`` on one call wins. Left out: ``Model.FAST``. To change it without deploying, give a
    ``Setting``: ``model=Setting("model", default=Model.FAST, choices=[Model.FAST, Model.CLAUDE_SONNET_4_6])``. Needs
    ``sdk=True``. It is the model YOUR code calls: the AI that calls your tools and the voice of the calls stay the ones
    of Technas. A larger model is slower: give it time with ``timeout=``.

    End the file with ``handle = bot.handle``: that is what Technas calls.
    """

    #: How the ``technas`` command recognises a bot in the entry file.
    __technas_bot__ = True

    def __init__(self, name: str, *, fallback: Optional[str] = None, timeout: float = 3,
                 timezone: Union[Timezone, tzinfo, str, None] = Timezone.AFRICA_LOME,
                 language: Union[Language, str, None] = Language.FR,
                 network: Iterable[str] = (), sdk: bool = False, media: bool = False,
                 team: Optional[Team] = None, calls: Optional[Calls] = None,
                 settings: Iterable[Setting] = (), bubbles: Union[Bubbles, str, None] = None,
                 channels: Iterable[Union[Channel, str]] = (Channel.WHATSAPP,),
                 model: Union[Setting, str, None] = None) -> None:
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
        self._channels = _channels(channels)
        #: How the texts of every reply reach the person, unless the run or the reply says otherwise (``Bubbles``).
        self._bubbles: Optional[Bubbles] = None if bubbles is None else _bubbles(bubbles, "Bot(…, bubbles=…)")
        self._fallback = fallback.strip() if fallback else None
        self._timeout = timeout
        self._timezone = timezone
        self._language = language
        self._network = hosts
        if not isinstance(sdk, bool):
            raise BotError(f"sdk is True or False (got {sdk!r}).")
        self._sdk = sdk
        if not isinstance(media, bool):
            raise BotError(f"media is True or False (got {media!r}).")
        self._media = media
        if team is not None and not isinstance(team, Team):
            raise BotError(f"team is a Team (got a {_kind(team)}): write team=Team(email=\"team@example.com\").")
        self._team = team
        if calls is not None and not isinstance(calls, Calls):
            raise BotError(f"calls is a constant of Calls (got {calls!r}): write calls=Calls.AI (our AI answers the phone "
                           "with the tools and the instructions of this bot) or calls=Calls.CODE (your code answers each "
                           "turn, in @bot.on_call_speech).")
        self._calls = calls
        if isinstance(settings, (str, Setting, Mapping)):
            raise SettingError("settings is a list: write settings=[Setting(\"images\", default=\"couleur\")].")
        declared: Dict[str, Setting] = {}
        for setting in settings:
            if not isinstance(setting, Setting):
                raise SettingError(f"settings holds Setting(…) (got a {_kind(setting)}): write "
                                   "settings=[Setting(\"images\", default=\"couleur\")].")
            if setting.name in declared:
                raise SettingError(f"Two settings are named {setting.name!r}.")
            declared[setting.name] = setting
        if len(declared) > MAX_SETTINGS:
            raise SettingError(f"The bot declares {len(declared)} settings, {MAX_SETTINGS} at most.")
        self._settings = declared
        self._model = self._checked_model(model, sdk, declared)
        self._on_message: Optional[Tuple[_Handler, bool]] = None
        self._on_media: Optional[Tuple[_Handler, bool]] = None
        self._on_choice: Dict[str, Tuple[_Handler, bool]] = {}
        self._on_due: Optional[Tuple[_Handler, bool]] = None
        self._referral_programme: Any = None
        self._links_accounts = False
        self._credits_declared: Any = None
        self._sales_products: Tuple[Any, ...] = ()
        self._sales_contact: Optional[Tuple[Optional[str], Optional[str]]] = None
        self._on_paid: Optional[Tuple[_Handler, bool]] = None
        self._on_refunded: Optional[Tuple[_Handler, bool]] = None
        self._listing_declared: Any = None
        self._on_referral_reward: Optional[Tuple[_Handler, bool]] = None
        self._on_callback: Optional[Tuple[_Handler, bool]] = None
        self._on_status: Optional[Tuple[_Handler, bool]] = None
        self._on_channel_connected: Optional[Tuple[_Handler, bool]] = None
        self._on_account_change: Optional[Tuple[_Handler, bool]] = None
        self._on_limit: Optional[Tuple[_Handler, bool]] = None
        self._limits: Tuple[PerUser, ...] = ()
        self._call_limits: Tuple[Union[PerUser, PerBot], ...] = ()
        self._call_wire: Optional[Dict[str, Any]] = None
        self._on_limit_near: Optional[Tuple[_Handler, bool]] = None
        self._limit_message: Optional[LimitMessage] = None
        self._abuse_message: Optional[LimitMessage] = None
        self._countries: Optional[dict] = None
        self._bursts: Optional[BurstGrouping] = None
        self._keypad: Optional[Keypad] = None
        #: ``@bot.on_call_video(every=…)``: seconds between two images, or None when the bot sets nothing.
        self._video_every: Optional[int] = None
        #: bot.call_stream(…): the ``flux`` of the manifest, or None when the bot declares no stream.
        self._stream: Optional[Dict[str, Any]] = None
        self._shows = False
        self._group_chats = False
        self._group_calls = False
        self._personas: Tuple[Persona, ...] = ()
        self._default_persona: Optional[str] = None
        self._personas_live = False
        self._preloads: Tuple[Preload, ...] = ()
        self._on_envelope: Optional[Tuple[_Handler, bool, Tuple[Threshold, ...]]] = None
        self._schedules: Dict[str, Tuple[Schedule, _Handler, bool]] = {}
        self._status_kinds: Tuple[StatusKind, ...] = ()
        self._tools: Dict[str, Tool] = {}
        self._hooks: Dict[str, Tuple[_Handler, bool]] = {}
        self._tree: Any = None                      # bot.menu(…): the navigation of technas/menus.py
        self._instructions: Optional[str] = None

    def __repr__(self) -> str:
        return f"Bot({self._name!r}, tools={list(self._tools)})"

    @property
    def name(self) -> str:
        return self._name

    @staticmethod
    def _checked_model(model: Any, sdk: bool, declared: Dict[str, Setting]) -> Union[Setting, str, None]:
        """The model of the bot. A ``Setting`` joins the settings of the bot, unless it is already there."""
        model = _plain(model)
        if model is None:
            return None
        if not sdk:
            raise BotError("model is the AI model of ctx.technas.llm: write Bot(…, sdk=True, model=…).")
        if not isinstance(model, Setting):
            if not isinstance(model, str) or not model.strip():
                raise BotError(f"model is a Model, e.g. model=Model.CLAUDE_SONNET_4_6, or a Setting (got a {_kind(model)}).")
            return model
        if model.type != "string" or any(not name.strip() for name in (model.default, *(model.choices or ()))):
            raise SettingError(f"The setting {model.name!r} holds the model of the bot: its default and its choices are "
                               "Models, e.g. Setting(\"model\", default=Model.FAST, choices=[Model.FAST, "
                               "Model.CLAUDE_SONNET_4_6]).")
        if declared.get(model.name, model) is not model:
            raise SettingError(f"Two settings are named {model.name!r}.")
        if model.name not in declared and len(declared) >= MAX_SETTINGS:
            raise SettingError(f"The bot declares {len(declared) + 1} settings, {MAX_SETTINGS} at most.")
        declared[model.name] = model
        return model

    @property
    def model(self) -> Union[Setting, str, None]:
        """The AI model of the bot (``Bot(…, model=…)``): its name, the ``Setting`` that holds it, or ``None``."""
        return self._model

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
    def media(self) -> bool:
        """True when the files people send reach the bot (``@bot.on_media``, or ``Bot(…, media=True)``)."""
        return self._media or self._on_media is not None

    @property
    def team(self) -> Optional[Team]:
        """Who is told when the bot hands a conversation over (``Bot(…, team=Team(email="…"))``), or ``None``."""
        return self._team

    @property
    def channels(self) -> Tuple[Channel, ...]:
        """Where people write to this bot (``Bot(…, channels=[…])``): ``(Channel.WHATSAPP,)`` unless you say otherwise."""
        return self._channels

    @property
    def calls(self) -> Optional[Calls]:
        """Who answers a voice call: ``Calls.AI`` (``Bot(…, calls=Calls.AI)``), ``Calls.CODE`` (the bot has
        ``@bot.on_call_speech``), or ``None`` when the bot takes no call."""
        if self._calls is Calls.AI:
            return Calls.AI
        return Calls.CODE if _CALL_SPEECH in self._call_events() else None

    @property
    def tools(self) -> Tuple[Tool, ...]:
        """The tools declared with ``@bot.tool``, in order."""
        return tuple(self._tools.values())

    # ── Declaring ────────────────────────────────────────────────────────────────────────────

    @staticmethod
    def _handler(function: Any, decorator: str, shape: str = "message: Message, ctx: Context) -> Reply") -> Tuple[_Handler, bool]:
        subject = shape.split(":")[0]
        if not callable(function):
            raise BotError(f"Write {decorator} right above a function: def answer({subject}, ctx): …")
        own, context, _ = _takes_context(function, f"The handler `{getattr(function, '__name__', '?')}`")
        if len(own) != 1:
            raise BotError(f"The handler `{function.__name__}` takes the {subject}, then optionally the context: "
                           f"def {function.__name__}({shape}.")
        return function, context is not None

    def _declare(self, event: str, function: F) -> F:
        decorator, shape = _HOOKS[event]
        if event in self._hooks:
            raise BotError(f"A bot has ONE @bot.{decorator} (already `{self._hooks[event][0].__name__}`): "
                           "branch inside it.")
        if event == _CALL_SPEECH and self._calls is Calls.AI:
            raise BotError(f"The bot {self._name!r} has calls=Calls.AI and @bot.on_call_speech: in that mode our AI "
                           "answers the caller, and this function would never run. Remove it, or write calls=Calls.CODE.")
        if self._timeout > MAX_HOOK_TIMEOUT:
            raise BotError(f"The bot {self._name!r} has timeout={self._timeout:g} and @bot.{decorator}: a bot that "
                           f"answers calls or steps into the AI has {MAX_HOOK_TIMEOUT} seconds at most, because a person "
                           f"waits on the line or for the AI. Write timeout={MAX_HOOK_TIMEOUT} or less, or put the "
                           "slow work in a second bot.")
        self._hooks[event] = self._handler(function, f"@bot.{decorator} (without parentheses)", shape)
        return function

    def menu(self, tree: "MenuTree", *, written: bool = True, calls: Union[bool, "CallSettings"] = False,
             words: Iterable[str] = ("menu",)) -> "MenuTree":
        """Declare the menu of this bot, with its sub-menus, once: Technas leads the person through it. Returns it.

            from technas.menus import MenuTree, Option

            bot.menu(MenuTree("Que voulez-vous faire ?",
                Option("Nos horaires", opening_hours),            # your function: opening_hours(pick, ctx)
                Option("Mes commandes", MenuTree("Laquelle ?",    # a sub-menu
                    Option("La dernière", last_order),
                    Option("Une autre", other_order)))), calls=True)

        ``written`` (True): the menu answers messages, with buttons or a list. Without ``@bot.on_message``, any
        message opens it; with one, only the ``words`` (``"menu"``) do, and ``return TREE`` from your handler.
        ``calls`` (False): True, or a ``CallSettings`` (spoken choices, silence, readings…), answers the calls with
        it. You then need no ``@bot.on_call_…``; those you declare keep working, and ``return TREE`` opens the menu.
        """
        from .menus import Navigation
        if self._tree is not None:
            raise BotError("bot.menu(…) is called once: put every choice in one MenuTree, with sub-menus.")
        navigation = Navigation(self, tree, written=written, calls=calls, words=words)
        if navigation.calls is not None:
            if self._calls is Calls.AI:
                raise BotError(f"The bot {self._name!r} has calls=Calls.AI and bot.menu(…, calls=True): in that mode our "
                               "AI answers the caller. Write calls=Calls.CODE, or keep the menu for writing.")
            if self._timeout > MAX_HOOK_TIMEOUT:
                raise BotError(f"The bot {self._name!r} has timeout={self._timeout:g} and a menu on calls: a person waits "
                               f"on the line. Write timeout={MAX_HOOK_TIMEOUT} or less.")
        self._tree = navigation
        return tree

    def _call_events(self) -> Tuple[str, ...]:
        """The events of calls and of the AI this bot answers: its handlers, and those its menu answers."""
        led = () if self._tree is None or self._tree.calls is None else (_CALL_START, _CALL_SPEECH, _CALL_KEYS)
        return tuple(event for event in _HOOKS if event in self._hooks or event in led)

    # Voice calls. They are opened account by account by Technas: until then no call reaches the bot.

    def on_call_start(self, function: F) -> F:
        """Decorator: a person calls the number. Return the greeting the voice says: a ``Say`` or a ``str``.

            @bot.on_call_start
            def pick_up(call: CallStart, ctx: Context) -> Say:
                return Say("Bonjour, vous êtes bien à la boutique. Je vous écoute.")

        3 to 400 characters, one sentence only (no ``.hangup()``, no message). Without this handler the
        greeting is the default one of Technas. Needs ``@bot.on_call_speech``, or ``Bot(…, calls=Calls.AI)``.
        """
        return self._declare(_CALL_START, function)

    def on_call_speech(self, function: F) -> F:
        """Decorator: the caller just said something. Return what the voice answers: a ``Say`` or a ``str``.

            @bot.on_call_speech
            def listen(turn: CallTurn, ctx: Context) -> Say:
                if "au revoir" in turn.text.lower():
                    return Say("Merci, à bientôt.").hangup()
                return Say("Votre commande part demain.")

        Never nothing: a call is never silent. ``ctx.state`` is the same memory as for written messages.
        One bot per account answers calls. A long check? ``ctx.later(after=5, data=…)`` and
        ``Say("Je regarde, restez en ligne.")``: ``@bot.on_due`` says the result while the person waits.
        """
        return self._declare(_CALL_SPEECH, function)

    def on_call_keys(self, function: F) -> F:
        """Decorator: the caller typed keys on the keypad. Return what the voice answers: a ``Say`` or a ``str``.

            @bot.on_call_keys
            def keys_typed(entry: CallKeys, ctx: Context) -> Say:
                if entry.keys == "0":
                    return Say("Je préviens l'équipe, on vous rappelle.").handoff()
                return Say(f"La commande {entry.digits} part demain.")

        An entry ends on ``#`` (not in ``entry.keys``), after 3 seconds without a key, or at 32 keys:
        ``entry.end`` says which. Without this function, the keys a caller types reach nobody. With
        ``@bot.on_call_speech`` (your code answers the calls), or with ``Bot(…, calls=Calls.AI)``: then
        your code answers the keys and our AI says what it returns. Never log ``entry.keys``: it may be
        a code.
        """
        return self._declare(_CALL_KEYS, function)

    def on_call_video(self, function: Optional[F] = None, *, every: Optional[int] = None) -> Any:
        """Decorator: an image of the camera of the caller, during a VIDEO call. Return ``None``, or a ``Say``.

            @bot.on_call_video(every=5)                      # or @bot.on_call_video: an image every 5 seconds
            def watch(image: CallVideo, ctx: Context) -> Optional[Say]:
                if not candidate_looks_at_the_screen(image.data):       # image.data: the bytes of a JPEG
                    return Say("Merci de regarder votre écran pendant le test.")
                return None                                             # nothing to say: the call goes on

        When it comes: during a video call only, never an audio one, and only on a channel that carries the
        camera, which is Technas Chat today. The person agreed, before the call, that the bot sees their
        camera; without that agreement no image is sent.

        One image at a time: while your function has not returned, the next image is skipped, not queued.
        ``every``: seconds between two images, a whole number from 1 to 60 (5 when you set nothing).

        The image is personal data: read it, decide, and do not keep it longer than you need. Never log it,
        never put it in ``ctx.state``; ``repr(image)`` never shows it.

        Return ``None`` (the usual case: most images need no reaction), a ``Say`` or a ``str`` (the voice
        says the sentence), or ``Say("…").hangup()`` (it says it, then ends the call). Nothing else: no
        hand-off, menu, live talk, file, silence or written message here. Needs ``@bot.on_call_speech``,
        or ``Bot(…, calls=Calls.AI)``.
        """
        if every is not None and (isinstance(every, bool) or not isinstance(every, int)
                                  or not MIN_VIDEO_EVERY <= every <= MAX_VIDEO_EVERY):
            raise BotError(f"@bot.on_call_video(every={every!r}): every is a whole number of seconds between two "
                           f"images, from {MIN_VIDEO_EVERY} to {MAX_VIDEO_EVERY} ({VIDEO_EVERY} when you set nothing), "
                           f"e.g. @bot.on_call_video(every={VIDEO_EVERY}).")

        if function is not None and not callable(function):
            raise BotError(f"@bot.on_call_video({function!r}): write @bot.on_call_video right above a function, or "
                           f"name the seconds between two images, @bot.on_call_video(every={VIDEO_EVERY}).")

        def declare(handler: F) -> F:
            declared = self._declare(_CALL_VIDEO, handler)
            self._video_every = every
            return declared

        return declare if function is None else declare(function)

    def on_call_camera(self, function: F) -> F:
        """Decorator: the caller turned the camera off, or back on, during a VIDEO call. Return ``None``, or a ``Say``.

            @bot.on_call_camera
            def camera_changed(camera: CallCamera, ctx: Context) -> Optional[Say]:
                if not camera.on:                                       # camera.at: seconds since the call started
                    return Say("Merci de rallumer votre caméra pour continuer le test.")
                return None                                             # back on: nothing to say, the call goes on

        When it comes: during a video call only, each time the caller turns the camera off (``camera.on`` is
        ``False``) or back on (``True``). It is not a turn of the conversation: nobody spoke.

        Return ``None``, a ``Say`` or a ``str`` (the voice says the sentence), or ``Say("…").hangup()`` (it says
        it, then ends the call). Nothing else: no hand-off, menu, live talk, file, silence or written message
        here. Needs ``@bot.on_call_speech``, or ``Bot(…, calls=Calls.AI)``. It does not need
        ``@bot.on_call_video``: a bot may follow the state of the camera without seeing its images.
        """
        return self._declare(_CALL_CAMERA, function)

    def on_call_microphone(self, function: F) -> F:
        """Decorator: the caller muted the microphone, or opened it again, during a call. Return ``None``, or a ``Say``.

            @bot.on_call_microphone
            def microphone_changed(microphone: CallMicrophone, ctx: Context) -> Optional[Say]:
                if not microphone.on:                                       # microphone.at: seconds since the call started
                    return Say("Je ne vous entends plus : rouvrez votre micro quand vous voulez.")
                return None                                             # open again: nothing to say, the call goes on

        When it comes: during a call only, each time the caller mutes the microphone (``microphone.on`` is
        ``False``) or opens it again (``True``). It is not a turn of the conversation: nobody spoke.

        Return ``None``, a ``Say`` or a ``str`` (the voice says the sentence), or ``Say("…").hangup()`` (it says
        it, then ends the call). Nothing else: no hand-off, menu, live talk, file, silence or written message
        here. Needs ``@bot.on_call_speech``, or ``Bot(…, calls=Calls.AI)``. It needs nothing of the camera: it
        comes in an audio call as in a video call. While the microphone is muted, the caller says nothing: no
        ``@bot.on_call_speech`` comes, and the live stream of the call (``bot.call_stream``) carries no sound.
        """
        return self._declare(_CALL_MICROPHONE, function)

    def on_call_stream(self, function: F) -> F:
        """Decorator: your server connected to the live stream of the call, left it, another client was refused, or
        a person stopped it. Return ``None``, or a ``Say``.

            @bot.on_call_stream
            def stream_changed(change: CallStreamChange, ctx: Context) -> Optional[Say]:
                if change.state == CallStreamState.STOPPED:             # a person said no
                    return Say("D'accord, je continue sans transmettre l'appel.")
                if change.state == CallStreamState.REFUSED:             # someone else has the secret
                    change.stream.close()
                return None

        When your server connects, Technas ALWAYS tells the caller first: a short sound, then its own sentence, in
        the language of the call. No byte leaves before the end of that sentence. What you return comes after: it
        neither replaces it nor delays it. A server that comes back after a short cut is not announced again.

        Return ``None``, a ``Say`` or a ``str`` (the voice says the sentence), or ``Say("…").hangup()``. Nothing
        else: no hand-off, menu, live talk, file, silence or written message here. Needs ``bot.call_stream(…)``.
        """
        return self._declare(_CALL_STREAM_STATE, function)

    def on_call_interrupted(self, function: F) -> F:
        """Decorator: the caller cut the assistant off during a call. Return ``None``, or a ``Say``.

            @bot.on_call_interrupted
            def cut_off(interrupted: CallInterrupted, ctx: Context) -> Optional[Say]:
                ctx.state["cut_off"] = ctx.state.get("cut_off", 0) + 1      # interrupted.at: seconds since the call started
                return None                                                 # the caller speaks: the call goes on

        When it comes: during a call only, each time the caller cuts off what the assistant was saying (its
        voice, or a sentence of your bot), by speaking over it or with a key. Never during the announcement of a
        call that is listened to. It is not a turn of the conversation: what the caller says comes after, in
        ``@bot.on_call_speech``.

        Return ``None`` (the usual case), a ``Say`` or a ``str`` (the voice says the sentence), or
        ``Say("…").hangup()`` (it says it, then ends the call). Nothing else: no hand-off, menu, live talk, file,
        silence or written message here. Needs ``@bot.on_call_speech``, or ``Bot(…, calls=Calls.AI)``. It needs
        neither the camera nor ``bot.call_stream``; a server that reads the live stream of the call receives the
        same moment as an ``Interrupted`` frame.
        """
        return self._declare(_CALL_INTERRUPTED, function)

    def call_stream(self, *, audio: bool = True, video: bool = False, fps: int = STREAM_FPS,
                    announce: Optional[str] = None, send_audio: bool = False, send_video: bool = False,
                    interruptible: bool = True) -> None:
        """Ask for the live stream of each call, read by YOUR server: the sound of the caller, the images of the
        camera, as bytes, while the call is on; and, with ``send_audio`` or ``send_video``, let your server talk
        and show images in the call on the same connection::

            bot.call_stream(audio=True, video=True, fps=5)
            bot.call_stream(send_audio=True)                    # your server listens AND talks
            bot.call_stream(audio=False, send_audio=True)       # your server only talks: audio=False, in full

            @bot.on_call_start
            def greet(call: CallStart, ctx: Context) -> Say:
                if call.stream is not None:                 # url, secret, audio, video, fps
                    httpx.post(MY_SERVER, json={"url": call.stream.url, "secret": call.stream.secret}, timeout=3)
                return Say("Bonjour, je vous écoute.")

        Technas offers the stream when it answers a call: ``call.stream`` in ``@bot.on_call_start``. Your code
        gives ``url`` and ``secret`` to your server, which reads the stream with ``technas.stream.connect(url,
        secret)`` (a WebSocket; the secret goes in ``Authorization: Bearer``, never in an address).

        ``audio``: the sound of the caller (16-bit PCM, mono, 16,000 Hz, 20 ms a frame). ``video``: the images of
        the camera (JPEG), sent only in a video call on Technas Chat whose caller agreed that the bot sees the
        camera; ``call.stream.video`` says it for each call. At least one of the two. ``fps``: images a second, a
        whole number from 1 to 15 (5 when you set nothing).

        ``send_audio``: your server may send sound, played as the voice of the assistant
        (``stream.send_audio(pcm)``, ``stream.flush()``). ``send_video``: it may send images, shown as the video
        of the assistant, in a video call on Technas Chat (``stream.send_video(jpeg)``). ``call.stream.send``
        says, for each call, what Technas grants. Both are ``False`` when you set nothing.

        ``interruptible``: when the caller cuts the assistant off, Technas drops the sound your server sent that
        was not played yet, and tells your server with an ``Interrupted`` frame of the stream. ``False`` (with
        ``send_audio=True``) keeps that sound playing: the frame still comes, your server decides, and
        ``stream.flush()`` still drops it. ``True`` when you set nothing.

        ``audio`` is ``True`` when you leave it out, with ``send_audio`` too: the bot then LISTENS to the caller,
        and the call opens with the announcement. A bot whose server only talks writes ``audio=False`` in full:
        nothing is listened to, nothing is announced, and ``call.stream`` is ``None`` on a call where Technas
        grants nothing to send.

        The caller is always told, by Technas: when your server connects, a short sound, then a sentence in the
        language of the call says that the call is sent live to an outside service. No byte leaves before its end.
        ``announce`` is obsolete: still accepted, with a warning, and never said. Your bot can speak in its greeting.
        The announcement is not optional. ``@bot.on_call_stream`` tells your code who connects, leaves, is refused, or stops it.

        Needs ``@bot.on_call_start`` (the stream arrives there), and ``@bot.on_call_speech`` or
        ``Bot(…, calls=Calls.AI)``. Called once. Not open on every Technas yet: where it is not, the deploy
        is refused.
        """
        example = "bot.call_stream(audio=True, video=True, fps=5)"
        if self._stream is not None:
            raise BotError("bot.call_stream(…) is called once.")
        for name, value in (("audio", audio), ("video", video), ("send_audio", send_audio), ("send_video", send_video),
                            ("interruptible", interruptible)):
            if not isinstance(value, bool):
                raise BotError(f"bot.call_stream({name}=…): True or False, received {value!r}. E.g. {example}.")
        if not audio and not video and not send_audio and not send_video:
            raise BotError("bot.call_stream(…): a stream carries the sound, the images, or both. Write audio=True, "
                           f"video=True, or the two, e.g. {example} (or send_audio=True for a server that only "
                           "talks).")
        if not interruptible and not send_audio:
            raise BotError("bot.call_stream(interruptible=False) without send_audio=True: it keeps the sound YOUR "
                           "server sends playing when the caller cuts in, and this bot sends none. Write "
                           "bot.call_stream(send_audio=True, interruptible=False), or leave interruptible out.")
        if isinstance(fps, bool) or not isinstance(fps, int) or not MIN_STREAM_FPS <= fps <= MAX_STREAM_FPS:
            raise BotError(f"bot.call_stream(fps=…): images a second, a whole number from {MIN_STREAM_FPS} to "
                           f"{MAX_STREAM_FPS} ({STREAM_FPS} when you set nothing), received {fps!r}. E.g. {example}.")
        declared: Dict[str, Any] = {"audio": audio, "video": video, "images_par_s": fps}
        if announce is not None:
            if not isinstance(announce, str):
                raise BotError(f"bot.call_stream(announce=…): a text, received {announce!r}. {STREAM_ANNOUNCE_OBSOLETE}")
            warnings.warn(STREAM_ANNOUNCE_OBSOLETE, FutureWarning, stacklevel=2)      # accepted, never sent nor said
        if send_audio or send_video:                    # absent: nothing changes for a bot that only listens
            declared["entrant"] = {"audio": send_audio, "video": send_video}
            if not interruptible:                       # written only when False: True is what Technas does anyway
                declared["entrant"]["coupure"] = False
        self._stream = declared

    def group_chats(self) -> None:
        """Say that this bot also answers in the GROUPS of Technas Chat: ``message.group`` then says where.

            bot = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
            bot.group_chats()

            @bot.on_message
            def answer(message: Message, ctx: Context) -> Reply:
                group: Optional[GroupChat] = message.group
                if group is None:
                    return Reply.text("Bonjour !")
                if group.addressed is Addressed.MENTION:
                    return Reply.text(f"{message.name}, voici le défi de « {group.name} ».")
                return Reply.text("Bien noté.")

        In a group the bot receives ONLY what is written to it: a message that names it (``Addressed.MENTION``), an
        answer to one of its messages (``Addressed.REPLY``), a tap on one of its buttons (``Addressed.CHOICE``). The
        rest of the conversation never reaches it. Its answer goes to the group, quoting the message of the person
        who wrote (``message.sender``, ``message.name``). ``ctx.state`` is the state of the group, shared by its
        members; the profile and the limits are those of the person who wrote. Without this line nothing changes:
        the bot is never added to a group.

        On Technas Chat only: the other channels do not offer it, and nothing changes there. Needs
        ``Channel.TECHNAS_CHAT`` in ``channels`` and a handler of messages. Not open on every Technas yet: where it
        is not, the deploy is refused. Try it here: ``bot.test_message("@dodokpo défi",
        channel=Channel.TECHNAS_CHAT, group=GroupChat(name="Classe B1", size=12))``.
        """
        self._group_chats = True

    def group_calls(self) -> None:
        """Say that an admin of a group may invite this bot to the CALL of the group, on Technas Chat.

            bot = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
            bot.group_chats()
            bot.group_calls()

            @bot.on_call_speech
            def answer(turn: CallTurn, ctx: Context) -> Say:
                speaker: Optional[Participant] = turn.speaker
                if speaker is None:
                    return Say("Je t'écoute.")              # a call with one person, as before
                return Say(f"Merci {speaker.name}.").listen_to(turn.next_participant())

        In such a call ``call.group`` is the group (a ``CallGroup``), ``call.participants`` the people there, and
        ``turn.speaker`` who just spoke or typed: Technas says it, the code never does. The bot hears ONE person at
        a time: the admin who invited it first, then whoever ``Say(…).listen_to(participant)`` names;
        ``Say(…).listen_to_nobody()`` hears nobody, and the keys of everyone always reach ``@bot.on_call_keys``.
        ``ctx.state`` is the state of the call; count each person under their ``participant.id``.

        On Technas Chat only: on the other channels, and in a call with one person, ``group`` is ``None`` and
        ``participants`` is empty. Needs ``bot.group_chats()`` and ``@bot.on_call_speech``. Not open on every
        Technas yet: where it is not, the deploy is refused.
        """
        self._group_calls = True

    def call_show(self) -> None:
        """Say that this bot shows images in its video calls: ``Say("…").show(url)`` then works, without a server.

            bot.call_show()

            @bot.on_call_speech
            def answer(turn: CallTurn, ctx: Context) -> Say:
                if turn.can_show:
                    return Say("Voici le plan.").show("https://example.com/plan.png", seconds=30)
                return Say("Je vous envoie le plan par message.").image("https://example.com/plan.png")

        Technas then says ``can_show`` in each event of a call (``call.can_show``, ``turn.can_show``,
        ``entry.can_show``…): ``True`` in a video call on Technas Chat, ``False`` in an audio call, on WhatsApp and
        on a phone number, where ``.show(…)`` is ignored without an error. The image takes the place of the face of
        the assistant, and stays until the next ``.show(url)``, ``.show(None)``, the end of its ``seconds`` or the
        end of the call. A bot that also sends images from its own server (``bot.call_stream(send_video=True)``):
        the images of the server come first while they arrive.

        Needs a handler of a call (``@bot.on_call_start`` or ``@bot.on_call_speech``), or ``calls=Calls.AI`` with
        ``@bot.on_call_start``. Not open on every Technas yet: where it is not, the deploy is refused.
        """
        self._shows = True

    def on_call_end(self, function: F) -> F:
        """Decorator: the call is over (``call.reason``, ``call.duration``, ``call.transcript``).

            @bot.on_call_end
            def after(call: CallEnd, ctx: Context) -> Optional[Reply]:
                return Reply.text(f"Merci pour votre appel ({call.duration} s).")

        Return ``None``, or a ``Reply`` of 3 texts and links at most, sent to the caller on WhatsApp.
        A long silence ends the call and arrives here, with the reason ``"silence"``.
        Needs ``@bot.on_call_speech``, or ``Bot(…, calls=Calls.AI)``.
        """
        return self._declare(_CALL_END, function)

    # The Technas AI (a flow step built with ai_with_functions): where your code steps in.

    def before_reply(self, function: F) -> F:
        """Decorator: runs before the Technas AI answers a message. Return ``None`` and the AI answers;
        return a ``Reply`` (or a ``str``) and the bot answers instead: the AI is not called, no AI credit is spent.

            @bot.before_reply
            def before(message: Message, ctx: Context) -> Optional[Reply]:
                if message.text.strip().lower() == "horaires":
                    return Reply.text("Ouvert de 8 h à 18 h.")
        """
        return self._declare(_AI_BEFORE, function)

    def on_tool_call(self, function: F) -> F:
        """Decorator: runs before each tool the Technas AI calls. Decide: ``call.allow()`` (or ``None``),
        ``call.deny("why")`` or ``call.replace(montant=50)``.

            @bot.on_tool_call
            def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:
                if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
                    return call.deny("Un remboursement de plus de 100 est fait par une personne.")

        When this guard crashes or is too slow, the tool is NOT called.
        """
        return self._declare(_AI_TOOL, function)

    def after_reply(self, function: F) -> F:
        """Decorator: runs after the Technas AI wrote its answer, before it is sent. Return ``None`` and it
        leaves unchanged; return a ``Reply`` (or a ``str``) and that is sent instead.

            @bot.after_reply
            def sign(reply: AiReply, ctx: Context) -> str:
                return reply.text + "\n\nBoutique Awa"
        """
        return self._declare(_AI_AFTER, function)

    def on_unknown(self, function: F) -> F:
        """Decorator: the Technas AI does not answer (``message.reason``: ``"unknown"``, ``"unavailable"``,
        ``"no_credits"`` or ``"off"``). Return ``None`` and the hand-off of Technas is sent; return a
        ``Reply`` (or a ``str``) and the bot takes over.

            @bot.on_unknown
            def unknown(message: Message, ctx: Context) -> Optional[Reply]:
                return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit.")
        """
        return self._declare(_AI_UNKNOWN, function)

    def instructions(self, text: str) -> None:
        """Add your own instructions to the Technas AI, once: ``bot.instructions("Vouvoie toujours.")``.

        1 to 2,000 characters. They are ADDED after the rules of Technas, as the instructions of your
        company: they never replace those rules, and neither yours nor ours are ever shown to the
        person. They apply where the bot is named in ``ai_with_functions(…)``.
        """
        if self._instructions is not None:
            raise BotError("bot.instructions(…) is called ONCE per bot: put everything in one text.")
        _text(text, "bot.instructions(…)", MAX_INSTRUCTIONS, BotError,
              empty="write what the AI must follow, e.g. bot.instructions(\"Vouvoie toujours.\").")
        self._instructions = text.strip()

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

    def on_media(self, function: F) -> F:
        """Decorator: this function answers when a person sends a file: a photo, a voice note, a video,
        a document, a sticker. It returns a ``Reply`` (or a ``str``).

            @bot.on_media
            def received(message: Message, ctx: Context) -> Reply:
                media = message.media                    # .kind, .mime, .size, .name
                data = media.download()                  # its bytes, as long as the link lives (15 minutes)
                return Reply.text("Bien reçu.").quote(message)

        ``message.text`` is the caption, or ``""``. Without this handler, a file reaches
        ``@bot.on_message`` only for a bot created with ``Bot(…, media=True)``.
        """
        if self._on_media is not None:
            raise BotError(f"A bot has ONE @bot.on_media (already `{self._on_media[0].__name__}`): "
                           "branch inside it on message.media.kind.")
        self._on_media = self._handler(function, "@bot.on_media (without parentheses)")
        return function

    def referral(self, programme: "Referral") -> "Referral":
        """Declare the referral programme of this bot (``technas.referral``). Returns it.

            bot.referral(Referral(reward="one free lesson", when=Milestone("test_done"), cap=PerMonth(5)))

        Each person then has their own link (``ctx.referral.link()``); ``ctx.referral.reach(milestone)`` rewards the
        friend who came by a link and the person who shared it, each in ``@bot.on_referral_reward``. Once per bot."""
        from .referral import Referral, ReferralError
        if not isinstance(programme, Referral):
            raise ReferralError("bot.referral(…) takes a Referral: bot.referral(Referral(reward=\"one free lesson\", "
                                "when=Milestone(\"test_done\"), cap=PerMonth(5))).")
        if self._referral_programme is not None:
            raise ReferralError(f"The bot {self._name!r} already has a referral programme: one per bot.")
        self._referral_programme = programme
        return programme

    def credits(self, declared: "Credits") -> "Credits":
        """Declare the credits of this bot (``technas.credits``): what each activity costs, the packs sold, the free
        uses. Returns it. Each turn then reads ``ctx.credits``::

            bot.credits(Credits(prices={"lesson": 5, "exam": 60}, packs=[Pack(100, cfa=500, eur=0.99)],
                                free=[Free.daily("lesson")]))
            charge = ctx.credits.charge("exam")          # in a handler, BEFORE the activity

        Declares the setting of the prices (``credits_prix``, or the name in ``Credits(price_setting=…)``; a setting
        of yours with that name is kept). Once per bot."""
        from .credits import Credits, CreditsError
        if not isinstance(declared, Credits):
            raise CreditsError("bot.credits(…) takes a Credits: bot.credits(Credits(prices={\"lesson\": 5})).")
        if self._credits_declared is not None:
            raise CreditsError(f"The bot {self._name!r} already declares its credits: once per bot.")
        for setting in declared.settings():
            if setting.name not in self._settings:
                if len(self._settings) >= MAX_SETTINGS:
                    raise CreditsError(f"The bot already declares {MAX_SETTINGS} settings: free one, or name one of "
                                       f"yours in Credits(price_setting=…).")
                self._settings[setting.name] = setting
        self._credits_declared = declared
        return declared

    def sell(self, *products: "Product", support: Optional[str] = None, terms: Optional[str] = None) -> None:
        """Declare what this bot sells (``technas.sales``), and whether each product is digital::

            from technas.sales import Kind, Product
            bot.sell(Product("exam", "Mock exam", description="A full exam, corrected.", stars=77),
                     Product("book", "Workbook", kind=Kind.OBJECT),
                     support="help@example.com", terms="https://example.com/terms")

        Then ``ctx.sales.request("exam").reply`` asks for the payment, with the means this channel allows. ``support``
        and ``terms`` are required for Telegram Stars. The packs of ``bot.credits`` that have a price in Stars are
        products too: ``bot.sell(support=…, terms=…)`` is then enough. Once per bot."""
        from .sales import Sales, SalesError
        if self._sales_contact is not None:
            raise SalesError(f"The bot {self._name!r} already declares what it sells: one bot.sell(…) with every product.")
        Sales(tuple(products), support, terms)          # a mistake raises here, not at the deploy
        self._sales_products, self._sales_contact = tuple(products), (support, terms)

    def _sales(self) -> Optional["Sales"]:
        """Everything on sale: the products of ``bot.sell`` and the packs of credits (in Stars, and in money for a bot
        of Technas Chat). ``None``: nothing."""
        packs = self._packs_on_sale()
        if self._sales_contact is None and not packs:
            return None
        from .sales import Sales        # travels only with a bot that sells: never imported otherwise
        support, terms = self._sales_contact or (None, None)
        return Sales(self._sales_products + tuple(packs), support, terms)

    def _packs_on_sale(self) -> Tuple[Any, ...]:
        if self._credits_declared is None:
            return ()
        return self._credits_declared.star_products(self._language, Channel.TECHNAS_CHAT in self._channels)

    def on_paid(self, function: F) -> F:
        """Decorator: a payment is received, in Telegram Stars or in money in Technas Chat. Deliver here; it answers like ``@bot.on_message``.

            @bot.on_paid
            def paid(sale: Sale, ctx: Context) -> Optional[Reply]:
                ctx.profile["exams"] = ctx.profile.get("exams", 0) + 1
                return Reply.text(f"Paid. {sale.title} is yours.")

        Called once per payment, and again (after 30 seconds, 2 minutes, then up to every hour) only when your code
        failed. A pack of ``bot.credits`` is credited before this runs, once: without ``@bot.on_paid`` the person is
        told their new balance. ``ctx.later`` and ``ctx.callback`` do not work here."""
        if self._on_paid is not None:
            raise BotError(f"A bot has ONE @bot.on_paid (already `{self._on_paid[0].__name__}`): branch inside it on sale.product.")
        self._on_paid = self._handler(function, "@bot.on_paid (without parentheses)", "sale: Sale, ctx: Context) -> Optional[Reply]")
        return function

    def on_refunded(self, function: F) -> F:
        """Decorator: a payment in Telegram Stars was given back (``Technas().functions.sales.refund(…)``, or by Telegram).
        Take back what ``@bot.on_paid`` gave. A pack of credits leaves the balance by itself, before this runs."""
        if self._on_refunded is not None:
            raise BotError(f"A bot has ONE @bot.on_refunded (already `{self._on_refunded[0].__name__}`).")
        self._on_refunded = self._handler(function, "@bot.on_refunded (without parentheses)",
                                          "sale: Sale, ctx: Context) -> Optional[Reply]")
        return function

    def _sold(self, kind: str, sale: "Sale", context: Context) -> DueTurn:
        """``sale.paid`` or ``sale.refunded``: the pack moves the balance, then the handler answers."""
        paid = kind == _EVENT_PAID
        credited = context.credits._sold(sale, paid) if self._credits_declared is not None else None
        handler = self._on_paid if paid else self._on_refunded
        if handler is None and credited is None and paid:
            raise BotError(f"The bot {self._name!r} received a payment and has no @bot.on_paid: add one, it delivers.")
        value = credited
        if handler is not None:
            function, takes_context = handler
            value = _settle(function(sale, context) if takes_context else function(sale))
        reply, say, wire = _come_back(value, False, f"@bot.on_{'paid' if paid else 'refunded'}", "sale")
        wire, state = self._closed(self._with_later(wire, context), context)
        return _profiled(DueTurn(reply, reply is not None, state, context.lines, wire), context)

    def listing(self, declared: "Listing") -> "Listing":
        """Declare the listing of this bot (``technas.listing``): what a store shows of it. Returns it::

            from technas.listing import Category, Listing, Publisher, Texts
            bot.listing(Listing(slug="my-bot", name="My bot", icon="https://example.com/icon.png",
                                tagline=Texts(fr="…", en="…", pt="…", es="…", de="…", it="…"),
                                description=Texts(fr="…", en="…", pt="…", es="…", de="…", it="…"),
                                category=Category.EDUCATION, publisher=Publisher("My company")))

        ``technas deploy`` sends it; ``technas list`` shows the link and the QR code of the bot. A listing is born a
        draft: nothing here publishes it. Once per bot. ``bot.fiche(Fiche(…))`` in French."""
        from .listing import Listing, ListingError
        if not isinstance(declared, Listing):
            raise ListingError("fiche", "bot.listing(…) takes a Listing: bot.listing(Listing(slug=\"my-bot\", …)).")
        if self._listing_declared is not None:
            raise ListingError("fiche", f"The bot {self._name!r} already declares its listing: once per bot.")
        self._listing_declared = declared
        return declared

    fiche = listing

    def link_accounts(self) -> None:
        """Let a person link the channels they write on into one account (``technas.linking``)::

            bot = Bot("english_level", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
            bot.link_accounts()

        Your code then proposes it (``ctx.account.propose_link()``) and recognises the person everywhere
        (``ctx.account.id``). Technas writes the messages and checks the code. Opened bot by bot: until then
        ``ctx.account.available`` is False. Play it here with ``bot.test_linking()``."""
        self._links_accounts = True

    def on_account_change(self, function: F) -> F:
        """Decorator: a conversation joined or left an account. Keep your own database right here::

            @bot.on_account_change
            def changed(change: AccountChange, ctx: Context) -> None:
                if change.kind is AccountChangeKind.LINKED:
                    link(change.account_id, change.sender)
                else:
                    forget(change.account_id, change.sender)

        Called once per conversation, and once more when your code fails: write it so that twice is harmless. It returns
        ``None``: nothing is sent, Technas already told the person. ``ctx.account`` in the next message is always right,
        even if this call never came. Not called when Technas erases a person."""
        if self._on_account_change is not None:
            raise BotError(f"A bot has ONE @bot.on_account_change (already `{self._on_account_change[0].__name__}`): "
                           "branch inside it on change.kind.")
        self._on_account_change = self._handler(function, "@bot.on_account_change",
                                                "change: AccountChange, ctx: Context) -> None")
        return function

    def _account_changed(self, change: AccountChange, context: Context) -> AccountChangeTurn:
        if self._on_account_change is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_ACCOUNT_CHANGED} and has no @bot.on_account_change: add one.")
        function, takes_context = self._on_account_change
        value = _settle(function(change, context) if takes_context else function(change))
        if value is not None:
            raise ReplyError(f"@bot.on_account_change returned a {_kind(value)}: Technas already told the person, nothing "
                             "more is sent. Return None.")
        wire, state = self._closed({}, context)
        return _profiled(AccountChangeTurn(state, context.lines, wire), context)

    def test_account_change(self, kind: Union[AccountChangeKind, str] = AccountChangeKind.LINKED, *,
                            channel: Union[Channel, str] = Channel.WHATSAPP, account_id: str = "acc_" + "0" * 24,
                            account: Any = None, sender: Optional[str] = None, state: Optional[Mapping[str, Any]] = None,
                            profile: Optional[Mapping[str, Any]] = None, secrets: Optional[Mapping[str, str]] = None,
                            now: Optional[float] = None, technas: Any = None,
                            settings: Optional[Mapping[str, Any]] = None) -> AccountChangeTurn:
        """Play one change here: ``bot.test_account_change(AccountChangeKind.UNLINKED, channel=Channel.TELEGRAM)``.

        ``account``: what ``ctx.account`` says after it, as in ``test_message`` (by default: linked after LINKED, nothing
        otherwise). ``bot.test_linking()`` plays these changes by itself."""
        self._check_linking()
        what, where = _plain(kind), _plain(channel)
        if what not in [k.value for k in AccountChangeKind]:
            raise BotError(f"test_account_change({kind!r}): AccountChangeKind.LINKED, UNLINKED or CANCELLED.")
        if where not in [c.value for c in self._channels]:
            raise BotError(f"test_account_change(channel={channel!r}): the bot {self._name!r} does not answer there.")
        who = sender or ("22890000000" if where == Channel.WHATSAPP.value else _test_person(where, "17841400000001"))
        if account is None:
            account = list(self._channels) if what == AccountChangeKind.LINKED.value else True
        context = self._local(state, secrets, now, technas, settings=settings, profile=profile, person=who)
        context._account = AccountLink(_local_account(account), self._links_accounts)
        return self._account_changed(AccountChange(AccountChangeKind(what), Channel(where), account_id, who), context)

    def test_linking(self) -> "LinkingRehearsal":
        """People who link their channels, played here with no network (``technas.linking.LinkingRehearsal``)::

            play = bot.test_linking()
            code = play.write("link my accounts", on=Channel.WHATSAPP).code
            play.write(code, on=Channel.TELEGRAM)
            play.confirm(on=Channel.TELEGRAM)
            assert play.account(on=Channel.WHATSAPP).linked
        """
        from .linking import LinkingRehearsal
        self._check_linking()
        if not self._links_accounts:
            raise BotError(f"The bot {self._name!r} does not link accounts: add bot.link_accounts().")
        return LinkingRehearsal(self)

    def _check_linking(self) -> None:
        if self._links_accounts and len(self._channels) < 2:
            raise BotError(f"The bot {self._name!r} has bot.link_accounts() and one channel: there is nothing to link. "
                           "Declare another one, Bot(…, channels=[Channel.WHATSAPP, Channel.TELEGRAM]).")

    def on_referral_reward(self, function: F) -> F:
        """Decorator: a reward of the referral programme falls, for the person of this run. Answers like ``@bot.on_due``.

            @bot.on_referral_reward
            def rewarded(reward: ReferralReward, ctx: Context) -> Reply:
                ctx.profile["lessons"] = ctx.profile.get("lessons", 0) + 1
                if reward.role is ReferralRole.REFERRER:
                    return Reply.text("Your friend finished the test: one free lesson for you!")
                return Reply.text("Welcome gift: one free lesson!")

        Called once for the friend and once for the referrer (not for the referrer over the cap of the month). Give
        the reward even when ``reward.can_reply`` is False (outside WhatsApp's 24 hours): only the message waits."""
        if self._on_referral_reward is not None:
            raise BotError(f"A bot has ONE @bot.on_referral_reward (already `{self._on_referral_reward[0].__name__}`): "
                           "branch inside it on reward.role.")
        self._on_referral_reward = self._handler(function, "@bot.on_referral_reward (without parentheses)",
                                                 "reward: ReferralReward, ctx: Context) -> Optional[Reply]")
        return function

    def on_due(self, function: F) -> F:
        """Decorator: a reminder asked with ``ctx.later(…)`` is due. It answers like ``@bot.on_message``.

            @bot.on_message
            def answer(message: Message, ctx: Context) -> Reply:
                ctx.later(after=timedelta(minutes=5), data={"job": start_the_job(message.text)})
                return Reply.text("Je m'en occupe, je reviens vers vous.")

            @bot.on_due
            def come_back(due: Due, ctx: Context) -> Optional[Reply]:
                result = read_the_job(due.data["job"])
                if result is None:                                  # not ready: once more, later
                    ctx.later(after=60, data=due.data)
                    return None                                     # nothing is sent
                return Reply.text(f"C'est prêt : {result}.")

        Return a ``Reply`` (or a ``str``): texts, links, files, choices, a hand-off, as for a message. Return
        ``None`` to send nothing. ``ctx.state`` is the memory of the conversation, and is kept even when
        ``due.can_reply`` is False (WhatsApp's 24 hours are over, or your team has the conversation): keep
        the result there and give it at the next message. When your code fails at that moment (an error, too late, an answer refused), Technas plays it again, 2 times at most, after 30 seconds then 2 minutes (``.retry`` says 1, then 2): only when nothing left, so never the same message twice; after 3 failures it is lost. Write the work so that doing it again does no harm. Needs ``@bot.on_message`` (or
        ``@bot.on_media``, ``@bot.on_choice``).

        A reminder asked during a call (``ctx.later`` in ``@bot.on_call_speech``, for instance) keeps the person on
        the line: while the call goes on, ``due.on_call`` is True and the voice SAYS the texts you return; links,
        files and choices leave by message; a ``Say`` works too (``.hangup()``, ``.handoff()``). The call is over,
        or the voice cannot say it: what you return is written, if WhatsApp's 24 hours are open. This code is
        called once either way. The voice does not tell the person to wait: say it yourself when you ask the
        reminder, e.g. ``Say("Je regarde, restez en ligne.")``.
        """
        if self._on_due is not None:
            raise BotError(f"A bot has ONE @bot.on_due (already `{self._on_due[0].__name__}`): branch inside it on "
                           "due.data, e.g. due.data[\"kind\"].")
        self._on_due = self._handler(function, "@bot.on_due (without parentheses)", "due: Due, ctx: Context) -> Optional[Reply]")
        return function

    def on_schedule(self, schedule: Schedule, *, name: Optional[str] = None) -> Callable[[F], F]:
        """Decorator: run this function on a schedule, with nobody behind it (a report, cleaning ``ctx.db``, a
        message to the people who wrote today).

            @bot.on_schedule(Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME))
            def morning(run: ScheduledRun, ctx: Context) -> None:
                old = ctx.db.collection("sessions").delete(Where(day=Lt(run.scheduled.date().isoformat())))
                ctx.log(f"{old} sessions removed")

        The function receives a ``ScheduledRun`` (``.name``, ``.scheduled``, ``.late``, ``.retry``, ``.id``) and,
        optionally, the ``Context``; it returns ``None``. ``ctx.db``, ``ctx.settings``, ``ctx.secrets`` work; there is
        no ``ctx.state`` (nobody). ``ctx.send(number, reply)`` writes to people whose 24 hours of WhatsApp are open.
        Technas plays each run once, plays it again twice after a failure (``run.retry``), does not catch up a run
        missed by more than an hour, and writes each one in ``technas logs``. ``name``: the function's name by
        default (1 to 32 of a-z 0-9 _). ``MAX_SCHEDULES`` tasks per bot, each 15 minutes apart at least.
        """
        if not isinstance(schedule, Schedule):
            raise BotError("@bot.on_schedule(…) takes a Schedule: @bot.on_schedule(Schedule.daily(at=time(8))).")

        def declare(function: F) -> F:
            own = name if name is not None else getattr(function, "__name__", "")
            if not isinstance(own, str) or not _SCHEDULE_NAME.match(own):
                raise BotError(f"The name of a scheduled task is 1 to {MAX_SCHEDULE_NAME} of a-z, 0-9 and _, starting "
                               f"with a letter (got {own!r}): @bot.on_schedule(…, name=\"morning\").")
            if own in self._schedules:
                raise BotError(f"Two scheduled tasks are named {own!r}: give one name=\"…\".")
            if len(self._schedules) >= MAX_SCHEDULES:
                raise BotError(f"A bot has {MAX_SCHEDULES} scheduled tasks at most: run two things in one task.")
            try:
                schedule._check(own, self._timezone)
            except ScheduleError:
                raise
            handler, takes_context = self._handler(function, "@bot.on_schedule(Schedule…)",
                                                   "run: ScheduledRun, ctx: Context) -> None")
            self._schedules[own] = (schedule, handler, takes_context)
            return function
        return declare

    @property
    def schedules(self) -> Dict[str, Schedule]:
        """The scheduled tasks of this bot, by name."""
        return {name: entry[0] for name, entry in self._schedules.items()}

    def on_callback(self, function: F) -> F:
        """Decorator: a return address asked with ``ctx.callback(…)`` was called by your server, or expired.

            @bot.on_message
            def answer(message: Message, ctx: Context) -> Reply:
                job = ctx.callback(expires=timedelta(hours=1), data={"doc": "a1"})
                ask_the_partner(job.url)                            # in a body: their server calls it when done
                return Reply.text("Je m'en occupe, je vous écris dès que c'est prêt.")

            @bot.on_callback
            def document_ready(result: CallbackResult, ctx: Context) -> Optional[Reply]:
                if result.expired:                                  # nobody called in time
                    return Reply.text("Cela n'a pas abouti. Réessayez plus tard.")
                return Reply.text(f"C'est prêt : {result.body['link']}")

        It answers like ``@bot.on_due``: a ``Reply`` (or a ``str``), or ``None`` to send nothing; it may call
        ``ctx.later``, ``ctx.callback`` and ``ctx.cancel`` again. ``ctx.state`` is kept even when ``result.can_reply`` is False:
        keep the result there and give it at the next message. An address takes one call; when your code fails at that moment (an error, too late, an answer refused), Technas plays it again, 2 times at most, after 30 seconds then 2 minutes (``.retry`` says 1, then 2): only when nothing left, so never the same message twice; after 3 failures it is lost. Write the work so that doing it again does no harm. Needs ``@bot.on_message`` (or ``@bot.on_media``,
        ``@bot.on_choice``). Asked during a call, the answer is said while the person is on the line
        (``result.on_call``), as for ``@bot.on_due``.
        """
        if self._on_callback is not None:
            raise BotError(f"A bot has ONE @bot.on_callback (already `{self._on_callback[0].__name__}`): branch inside "
                           "it on result.data, e.g. result.data[\"kind\"].")
        self._on_callback = self._handler(function, "@bot.on_callback (without parentheses)",
                                          "result: CallbackResult, ctx: Context) -> Optional[Reply]")
        return function

    def countries(self, *rules: Union[Allowed, Blocked, MaxPricePerMessage, MaxPricePerMinute],
                  refusal_message: Optional[CountryMessage] = None,
                  message: Optional[LimitMessage] = None) -> None:
        """The countries the bot serves, read on the calling code of the person (the table of the prices)::

            bot.countries(Allowed(Country.TG, Country.BJ))
            bot.countries(Blocked(Country.FR), MaxPricePerMessage(eur=0.01), MaxPricePerMinute(eur=0.08))

        ``MaxPricePerMinute`` is the same rule for calls: a call from a country whose minute costs more is not taken
        (``PrixMaxParMinute(euros=0.08)`` in French). A message from a country refused never reaches ``@bot.on_message``: it is logged (``pays.refuse`` in
        ``technas logs``) and the person gets an apology that names their country in their language, once a day
        (« Sorry, this service is not available in your country (Brazil) yet. »). Your own text::

            bot.countries(Allowed(Country.TG), refusal_message=CountryMessage("We only deliver in Togo, not in {country}."))

        ``CountryMessage.silent()``: no answer. Each apology is a service message, at the price of that country.
        ``t.functions.set_countries(name, …)`` changes it without deploying. ``bot.pays(Autorises(Pays.TG),
        message_de_refus=MessageDePays("…{pays}…"))`` in French."""
        if self._countries is not None:
            raise BotError("bot.countries(…) is called once, with every rule.")
        if refusal_message is not None and message is not None:
            raise BotError("bot.countries(…, refusal_message=CountryMessage(…)): one message, not two.")
        try:
            self._countries = countries_to_wire(rules, refusal_message if refusal_message is not None else message)
        except ValueError as exc:
            raise BotError(str(exc)) from None

    def group_bursts(self, grouping: BurstGrouping) -> None:
        """How long Technas waits for the person to stop typing, then hands you their messages ONCE::

            bot.group_bursts(BurstGrouping(wait_s=3))

        Three bubbles in a row, or five photos forwarded at once, reach ``@bot.on_message`` as one ``Message``:
        ``message.texts`` (every text, in order; ``message.text`` joins them), ``message.medias`` (every file).
        Without this call Technas waits 2.5 seconds; ``BurstGrouping(wait_s=0)`` hands each message at once.
        ``bot.regrouper(Regroupement(attente_s=3))`` in French."""
        if not isinstance(grouping, BurstGrouping):
            raise BotError("bot.group_bursts(BurstGrouping(wait_s=3)): a BurstGrouping, never a bare number.")
        if self._bursts is not None:
            raise BotError("bot.group_bursts(…) is called once.")
        self._bursts = grouping

    def keypad(self, keypad: Keypad) -> None:
        """How a keypad entry ends during a call, for this bot::

            bot.keypad(Keypad(max_keys=1))       # a menu, a quiz: one key is the answer, at once

        Without this call, an entry ends on ``#``, after 3 seconds without a key or at 32 keys.
        ``bot.clavier(Clavier(touches_max=1))`` in French."""
        if not isinstance(keypad, Keypad):
            raise BotError("bot.keypad(Keypad(max_keys=1)): a Keypad, never a bare number.")
        if self._keypad is not None:
            raise BotError("bot.keypad(…) is called once.")
        self._keypad = keypad

    def clavier(self, clavier: Keypad) -> None:
        """``bot.keypad`` in French: ``bot.clavier(Clavier(touches_max=1))``."""
        self.keypad(clavier)

    def preload(self, *preloads: Preload) -> None:
        """What Technas reads from ``ctx.db`` as soon as it answers a call (1 to 3 ``Preload``):
        ``bot.preload(Preload("memory", by="student"))``, then ``ctx.preloaded("memory")`` in a call handler."""
        if self._preloads:
            raise BotError("bot.preload(…) is called once.")
        if not 1 <= len(preloads) <= MAX_PRELOADS or any(not isinstance(p, Preload) for p in preloads):
            raise BotError(f"bot.preload(Preload(\"memory\", by=\"student\"), …): 1 to {MAX_PRELOADS} Preload.")
        if len({p.collection for p in preloads}) != len(preloads):
            raise BotError("bot.preload(…): each collection once.")
        self._preloads = tuple(preloads)

    def personas(self, *personas: Persona, default: Any = None, live: bool = False) -> None:
        """The personalities a person can pick (1 to 8 ``Persona``), and the one used before any pick::

            bot.personas(Persona("camille", "Camille", tone="Warm."), Persona("max", "Max"), default="camille")

        Technas applies the persona of each person on its own: its tone before the instructions of the AI, its
        voice, pace and warmth on a call. Your code reads ``ctx.persona``; ``bot.persona_question("…")`` and
        ``bot.persona_menu("…")`` offer the list, ``ctx.choose_persona(message.choice)`` keeps the pick.

        ``live=True``: a pick made DURING a call changes the way of speaking at once (the ``manner`` or
        ``warmth`` of the new persona; in ``Say.live``, its tone at the next ``.live(…)``). The voice and the
        pace stay those of the start of the call. Without it, a pick counts from the next call."""
        if self._personas:
            raise BotError("bot.personas(…) is called once.")
        if not 1 <= len(personas) <= MAX_PERSONAS or any(not isinstance(p, Persona) for p in personas):
            raise BotError(f"bot.personas(Persona(…), …): 1 to {MAX_PERSONAS} Persona.")
        ids = [p.id for p in personas]
        if len(set(ids)) != len(ids):
            raise BotError("Two personas have the same id: each Persona has its own.")
        if isinstance(default, Persona):
            default = default.id
        default = ids[0] if default is None else default
        if default not in ids:
            raise BotError(f"bot.personas(…, default=…) is the id of one of them ({', '.join(ids)}), got {default!r}.")
        if not isinstance(live, bool):
            raise BotError("bot.personas(…, live=…) is True or False.")
        self._personas = tuple(personas)
        self._default_persona = default
        self._personas_live = live

    def persona_of(self, ctx: "Context") -> Optional[Persona]:
        """The ``Persona`` of the person of ``ctx``: their pick, else the default; None without personas."""
        if not self._personas:
            return None
        by_id = {p.id: p for p in self._personas}
        return by_id.get(ctx.persona or "") or by_id[self._default_persona or self._personas[0].id]

    def persona_question(self, text: str) -> "Reply":
        """A written question with one button per persona (a list beyond 3):
        ``return bot.persona_question("Who should talk with you?")``. Keep the pick with
        ``ctx.choose_persona(message.choice)``."""
        if not self._personas:
            raise BotError("bot.persona_question(…) needs bot.personas(…) first.")
        return Reply.choices(text, *(p.choice() for p in self._personas))

    def persona_menu(self, intro: str = "") -> "Menu":
        """The same choice on a call: a ``Menu`` with one key per persona (1, 2, 3…), said with
        ``bot.persona_menu("Who should talk with you?").say()``. In ``@bot.on_call_keys``,
        ``bot.persona_for_key(keys)`` gives the persona of a key. The voice changes from the next call."""
        if not self._personas:
            raise BotError("bot.persona_menu(…) needs bot.personas(…) first.")
        return Menu(intro, *(MenuChoice(str(i + 1), p.name) for i, p in enumerate(self._personas)))

    def persona_for_key(self, keys: Any) -> Optional[Persona]:
        """The persona of the key typed (or said) after ``bot.persona_menu``, or None."""
        key = str(keys or "").strip()
        if key.isdigit() and 1 <= int(key) <= len(self._personas):
            return self._personas[int(key) - 1]
        return None

    def parrainage(self, programme: "Referral") -> "Referral":
        """``bot.referral`` in French: ``bot.parrainage(Parrainage(reward="une leçon offerte", when=Jalon("test_fini")))``."""
        return self.referral(programme)

    def relier_les_comptes(self) -> None:
        """``bot.link_accounts`` in French."""
        self.link_accounts()

    def on_recompense_de_parrainage(self, function: F) -> F:
        """``@bot.on_referral_reward`` in French."""
        return self.on_referral_reward(function)

    def regrouper(self, regroupement: BurstGrouping) -> None:
        """``bot.group_bursts`` in French: ``bot.regrouper(Regroupement(attente_s=3))``."""
        self.group_bursts(regroupement)

    def pays(self, *regles: Union[Allowed, Blocked, MaxPricePerMessage, MaxPricePerMinute],
             message_de_refus: Optional[CountryMessage] = None, message: Optional[LimitMessage] = None) -> None:
        """``bot.countries`` in French: ``bot.pays(Autorises(Pays.TG, Pays.BJ), message_de_refus=MessageDePays("…"))``."""
        self.countries(*regles, refusal_message=message_de_refus, message=message)

    def limits(self, *limits: Union[PerUser, PerBot, MaxCallDuration], message: Optional[LimitMessage] = None,
               abuse_message: Optional[LimitMessage] = None,
               message_anti_abus: Optional[LimitMessage] = None,
               call_alerts: Iterable[LimitAlert] = (), call_message: Optional[LimitMessage] = None,
               alertes_d_appel: Iterable[LimitAlert] = (), message_d_appel: Optional[LimitMessage] = None) -> None:
        """The limits YOU put on each person who writes to the bot, to bill your clients by the message::

            bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(messages=1000, per=Period.MONTH),
                       message=LimitMessage("You used your messages of today. See you tomorrow!", times=1))

        ``message``: the text the person gets past a limit, ``times`` times per period at most, without a function
        (``MessageDeLimite("…", fois=1)`` in French). A ``@bot.on_limit`` comes first. This refusal does not count
        in the limit of the person. ``bot.limits(message=…)`` alone puts your text on the protection of Technas.

        One per period at most. A message past a limit does not reach ``@bot.on_message``: it reaches
        ``@bot.on_limit`` (a ``PersonLimitReached``), or, without it, the person gets a short sentence in the
        language of the bot, once per period. Each limit is a setting of the bot (``messages_per_day``,
        ``messages_per_month``): ``technas settings set NAME messages_per_day 100`` changes it without deploying.
        ``ctx.limits.grant(person, …)`` lifts it for one person. The anti-abuse cap of Technas stays above.

        ``abuse_message`` (``message_anti_abus`` in French): YOUR text when a person reaches the anti-abuse cap of
        Technas (500 messages a day), once a day, ``LimitMessage("…")`` with ``times=1``; the cap itself is not
        yours to change. In every text, ``{reprise}`` becomes the time the conversation starts again, at the time and
        in the language of the person (« demain à partir de 1 h (heure de Paris) »).

        ``LimitMessage("…")`` is sent AS WRITTEN to everyone: only ``{reprise}`` is translated, the rest of your
        text is not. For ``message`` and ``call_message`` (not ``abuse_message``), one text per language of the person:
        ``LimitMessage.per_language({Language.FR: "…", Language.EN: "…"}, default=None, times=1)``. Their language
        is the one of their profile, else of the country of their number, else of the bot; a language you did not
        write gets ``default``, or without it the sentence of Technas in that language.

        The same for CALLS, in the same call of ``bot.limits``::

            bot.limits(PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, per=Period.MONTH),
                       PerBot(call_minutes=2000, per=Period.MONTH), MaxCallDuration(minutes=10),
                       call_alerts=[LimitAlert.percent(80), LimitAlert.percent(95)],
                       call_message=LimitMessage.per_language({
                           Language.EN: "You can call me again {reprise}.",
                           Language.FR: "Tu pourras me rappeler {reprise}."}))

        ``PerUser(calls=…)`` / ``PerUser(call_minutes=…)``: per person; ``PerBot(…)``: for the whole bot;
        ``MaxCallDuration``: the longest call (1 to 30 minutes). Past a limit the call is not taken: the voice says
        ``call_message`` (or the sentence of Technas), hangs up, and ``@bot.on_limit`` receives it with
        ``hit.channel is Channel.CALL``; the text is also written, ``times`` times per period, when the 24 hours of
        WhatsApp are open. ``call_alerts``: where ``@bot.on_limit_near`` is told before a limit (five at most).
        You lower the caps of Technas, never raise them (``technas.limits.MAX_CALLS``). In French:
        ``alertes_d_appel=[AlerteDeLimite.pourcentage(80)]``, ``message_d_appel=MessageDeLimite("…")``,
        ``MessageDeLimite.par_langue({Langue.FR: "…"}, defaut=None, fois=1)``.
        """
        abuse = abuse_message if abuse_message is not None else message_anti_abus
        alerts = tuple(call_alerts or ()) + tuple(alertes_d_appel or ())
        spoken = call_message if call_message is not None else message_d_appel
        if call_message is not None and message_d_appel is not None:
            raise BotError("bot.limits(call_message=…) or message_d_appel=…: one text for the calls, not two.")
        for_calls = bool(alerts) or spoken is not None or any(
            isinstance(limit, (PerBot, MaxCallDuration)) or (isinstance(limit, PerUser) and limit.for_calls)
            for limit in limits)
        if abuse is not None:
            if not isinstance(abuse, LimitMessage) or abuse.times != 1:
                raise BotError("bot.limits(abuse_message=LimitMessage(\"…\")): a LimitMessage sent once a day "
                               "(times=1), never a bare text.")
            if abuse.is_per_language:
                raise BotError("bot.limits(abuse_message=…) takes ONE text for everyone, LimitMessage(\"…\"): a text "
                               "per language (LimitMessage.per_language) is for message=… and call_message=… only.")
            self._abuse_message = abuse
            if not limits and message is None and not for_calls:
                return
        if self._limits or self._limit_message is not None or self._call_wire is not None:
            raise BotError("bot.limits(…) is called once, with every limit: bot.limits(PerUser(…), PerUser(…)).")
        if message is not None and not isinstance(message, LimitMessage):
            raise BotError(f"bot.limits(message=…) is a LimitMessage(\"…\", times=1) (got a {_kind(message)}), never a "
                           "bare text.")
        if not limits and message is None and not for_calls:
            raise BotError("bot.limits(PerUser(messages=50, per=Period.DAY)): at least one limit.")
        for limit in limits:
            if not isinstance(limit, (PerUser, PerBot, MaxCallDuration)):
                raise BotError(f"bot.limits takes PerUser(…), PerBot(…) or MaxCallDuration(…) (got a {_kind(limit)}): "
                               "write bot.limits(PerUser(messages=50, per=Period.DAY)).")
        durations = [limit for limit in limits if isinstance(limit, MaxCallDuration)]
        if len(durations) > 1:
            raise BotError("bot.limits: one MaxCallDuration(minutes=…) at most.")
        on_calls = tuple(limit for limit in limits if not isinstance(limit, MaxCallDuration) and limit.for_calls)
        limits = tuple(limit for limit in limits if isinstance(limit, PerUser) and not limit.for_calls)
        if for_calls:
            try:
                call_wire = call_limits_to_wire(on_calls, durations[0] if durations else None, alerts, spoken)
            except ValueError as exc:
                raise BotError(f"bot.limits: {exc}") from None
        self._limit_message = message
        if len({limit.per for limit in limits}) != len(limits):
            raise BotError("bot.limits: one limit per period (Period.DAY, Period.MONTH).")
        added: Dict[str, Setting] = {}
        for limit in limits:
            if limit.setting is None:           # PerUser(…, adjustable=False): fixed in the code, no setting
                continue
            if limit.setting in self._settings or limit.setting in added:
                raise SettingError(f"The setting {limit.setting!r} already exists: the limit {limit!r} declares it. "
                                   f"Rename yours, or write PerUser(…, setting=\"another_name\").")
            added[limit.setting] = Setting(limit.setting, default=limit.messages,
                                           description=f"Messages per person per {limit.per.value}")
        if len(self._settings) + len(added) > MAX_SETTINGS:
            raise SettingError(f"The bot would declare {len(self._settings) + len(added)} settings, {MAX_SETTINGS} at "
                               "most (each limit is one; PerUser(…, adjustable=False) takes none).")
        self._settings.update(added)
        self._limits = tuple(limits)
        if for_calls:
            self._call_limits, self._call_wire = on_calls, call_wire

    def limites(self, *limites: Union[PerUser, PerBot, MaxCallDuration], **options: Any) -> None:
        """``bot.limits`` in French: ``bot.limites(ParPersonne(appels=3), alertes_d_appel=[AlerteDeLimite.pourcentage(80)],
        message_d_appel=MessageDeLimite.par_langue({Langue.FR: "Tu pourras me rappeler {reprise}.",
        Langue.EN: "You can call me again {reprise}."}))``. ``MessageDeLimite("…")`` est dit tel quel à tout le
        monde : seul ``{reprise}`` est traduit."""
        self.limits(*limites, **options)

    @property
    def user_limits(self) -> Tuple[PerUser, ...]:
        """The limits of messages declared with ``bot.limits(…)``."""
        return self._limits

    @property
    def call_limits(self) -> Tuple[Union[PerUser, PerBot], ...]:
        """The limits of calls declared with ``bot.limits(…)``: ``PerUser(calls=…)``, ``PerBot(call_minutes=…)``…"""
        return self._call_limits

    def on_limit(self, function: F) -> F:
        """Decorator: a person went past one of your limits (``bot.limits(PerUser(…))``). Return what they get:
        a ``Reply`` (texts, a pay link, buttons), or ``None`` to send nothing.

            bot.limits(PerUser(messages=3, per=Period.DAY))

            @bot.on_limit
            def at_the_limit(hit: PersonLimitReached, ctx: Context) -> Optional[Reply]:
                if hit.message.choice == "pack":                       # the button below, tapped
                    return Reply.text("Here it is:").link("50 messages for 500 F", button="Pay", url=pay_link(hit.sender))
                if not hit.first:
                    return None                                         # said once this period: quiet now
                return Reply.choices(f"You used your {hit.value} messages of today.",
                                     Choice("pack", "Buy 50 messages"))

        Called at EACH message past the limit (``hit.first`` is True for the first one of the period). The message
        does not reach ``@bot.on_message``. Once paid, lift the limit with ``ctx.limits.grant(person, messages=50)``
        (here, or in ``@bot.on_callback`` when Technas Pay calls back). Needs ``bot.limits(…)`` and
        ``@bot.on_message``.

        A CALL refused by a limit of calls reaches the same function: ``hit.channel is Channel.CALL``,
        ``hit.scope`` (``LimitScope.USER`` or ``LimitScope.BOT``), ``hit.calls`` or ``hit.call_minutes``. The voice
        already said why and hung up; the ``Reply`` you return is WRITTEN to the person when the 24 hours of
        WhatsApp are open. For calls alone, a bot that answers calls (``@bot.on_call_speech``) is enough.
        """
        if self._on_limit is not None:
            raise BotError(f"A bot has ONE @bot.on_limit (already `{self._on_limit[0].__name__}`): branch inside it on "
                           "hit.period or hit.message.choice.")
        self._on_limit = self._handler(function, "@bot.on_limit (without parentheses)",
                                       "hit: PersonLimitReached, ctx: Context) -> Optional[Reply]")
        return function

    def on_limit_near(self, function: F) -> F:
        """Decorator: a limit of calls is nearly reached, at one of the alerts of ``bot.limits(…, call_alerts=…)``::

            bot.limits(PerUser(call_minutes=60, per=Period.MONTH), call_alerts=[LimitAlert.percent(80)])

            @bot.on_limit_near
            def nearly(near: LimitNear, ctx: Context) -> None:
                ctx.log(f"{near.sender}: {near.remaining} minutes left of {near.limit}")

        Each alert fires once per limit and per period. What the function returns is sent to nobody; ``ctx.state``,
        ``ctx.profile`` and ``ctx.limits.grant`` work. Needs at least one alert: without ``call_alerts`` Technas
        would never call it, and refuses the bot. ``@bot.on_limite_proche`` in French.
        """
        if self._on_limit_near is not None:
            raise BotError(f"A bot has ONE @bot.on_limit_near (already `{self._on_limit_near[0].__name__}`): branch "
                           "inside it on near.percent or near.scope.")
        self._on_limit_near = self._handler(function, "@bot.on_limit_near (without parentheses)",
                                            "near: LimitNear, ctx: Context) -> None")
        return function

    def on_limite_proche(self, function: F) -> F:
        """``@bot.on_limit_near`` in French."""
        return self.on_limit_near(function)

    def on_envelope(self, *thresholds: Threshold) -> Callable[[F], F]:
        """Decorator: the envelope of the account crossed one of these thresholds (``Threshold.percent(20)``,
        ``Threshold.messages(100)``; ``Seuil.pourcentage(20)`` in French). Each fires once a month, and again after
        a top-up; the Console shows it too (Limits › Envelope)::

            @bot.on_envelope(Threshold.percent(20), Threshold.messages(100))
            def low(alert: EnvelopeAlert, ctx: Context) -> None:
                ctx.log(f"{alert.remaining} messages left of {alert.total}")

        What the function returns is sent to nobody. At most 5 thresholds.
        """
        if not thresholds or len(thresholds) > 5 or not all(isinstance(x, Threshold) for x in thresholds):
            raise BotError("@bot.on_envelope(Threshold.percent(20)): one to five Threshold objects, never a number or a "
                           "dict.")
        if self._on_envelope is not None:
            raise BotError(f"A bot has ONE @bot.on_envelope (already `{self._on_envelope[0].__name__}`): give it every "
                           "threshold, @bot.on_envelope(Threshold.percent(20), Threshold.messages(100)).")

        def wrap(function: F) -> F:
            handler, takes_context = self._handler(function, "@bot.on_envelope(Threshold…)",
                                                   "alert: EnvelopeAlert, ctx: Context) -> None")
            self._on_envelope = (handler, takes_context, tuple(dict.fromkeys(thresholds)))
            return function
        return wrap

    def on_status(self, *kinds: Any) -> Any:
        """Decorator: WhatsApp says what became of a message the bot sent with ``.track(key)``.

            @bot.on_message
            def ask(message: Message, ctx: Context) -> Reply:
                ctx.state["asked_at"] = ctx.now().timestamp()
                return Reply.text("Question 1 :").choices("Your answer?", a="A", b="B").track("q1")

            @bot.on_status(StatusKind.READ)                  # only READ: one run per message, not three
            def seen(status: Status, ctx: Context) -> None:
                ctx.state["read_at"] = status.at.timestamp()

        ``@bot.on_status`` alone receives the four kinds (``SENT``, ``DELIVERED``, ``READ``, ``FAILED``); name
        the ones you need, each kind is one run of your code per tracked message. It returns ``None``: nothing is
        sent to the person; keep what you learn in ``ctx.state`` (merged with what a message changes meanwhile).
        🔴 ``READ`` may never come: a person who turned read receipts off sends none, and nobody can tell. Never
        wait for it: measure from the moment you answered when it is missing. Needs ``@bot.on_message`` (or
        ``@bot.on_media``, ``@bot.on_choice``). One ``@bot.on_status`` per bot.
        """
        if len(kinds) == 1 and callable(kinds[0]) and not isinstance(kinds[0], (str, Enum)):
            return self._register_status(kinds[0], ())
        named: List[StatusKind] = []
        for kind in kinds:
            plain = _plain(kind)
            if plain not in {member.value for member in StatusKind}:
                raise BotError(f"@bot.on_status({kind!r}): name kinds of StatusKind, e.g. "
                               "@bot.on_status(StatusKind.READ, StatusKind.FAILED), or nothing to receive all four.")
            if StatusKind(plain) in named:
                raise BotError(f"@bot.on_status names {StatusKind(plain)!r} twice.")
            named.append(StatusKind(plain))
        if not named:
            raise BotError("@bot.on_status() with empty parentheses: write @bot.on_status (all four kinds) or name "
                           "them, e.g. @bot.on_status(StatusKind.READ).")
        return lambda function: self._register_status(function, tuple(named))

    def _register_status(self, function: F, kinds: Tuple[StatusKind, ...]) -> F:
        if self._on_status is not None:
            raise BotError(f"A bot has ONE @bot.on_status (already `{self._on_status[0].__name__}`): branch inside it "
                           "on status.kind and status.key.")
        self._on_status = self._handler(function, "@bot.on_status", "status: Status, ctx: Context) -> None")
        self._status_kinds = kinds
        return function

    def on_channel_connected(self, function: Any = None) -> Any:
        """Decorator: a WhatsApp number, an Instagram account or a Facebook page was just connected to this bot with
        a link (``t.functions.channels.link``, or ``technas channels connect``).

            @bot.on_channel_connected
            def connected(connected: ChannelConnected, ctx: Context) -> None:
                ctx.log(f"connected on {connected.channel}: {connected.account_name}")

        It returns ``None``: nobody wrote, nothing is sent to anyone. Needs ``Channel.WHATSAPP``,
        ``Channel.INSTAGRAM`` or ``Channel.MESSENGER`` in ``Bot(…, channels=[…])``. One ``@bot.on_channel_connected`` per bot.
        """
        if not callable(function) or isinstance(function, (str, Enum)):
            raise BotError("@bot.on_channel_connected takes no argument: write it without parentheses, above a "
                           "function (connected: ChannelConnected, ctx: Context) -> None.")
        if self._on_channel_connected is not None:
            raise BotError("A bot has ONE @bot.on_channel_connected (already "
                           f"`{self._on_channel_connected[0].__name__}`): branch inside it on connected.channel.")
        self._on_channel_connected = self._handler(function, "@bot.on_channel_connected",
                                                   "connected: ChannelConnected, ctx: Context) -> None")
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
        hears = bool(self._on_message or self._on_choice or self._on_media
                     or (self._tree is not None and self._tree.written))
        answered = self._call_events()
        if not hears and self._channels != (Channel.WHATSAPP,):
            raise BotError(f"The bot {self._name!r} has channels=[…] and nothing that answers a written message: add "
                           "@bot.on_message above a function.")
        events = ([channel.value + _MESSAGE_SUFFIX for channel in self._channels] if hears else []) + ([_EVENT_TOOL] if self._tools else [])
        events += list(answered)
        if self._on_due is not None:
            if not hears:
                raise BotError(f"The bot {self._name!r} has @bot.on_due and nothing that answers a written message: a "
                               "reminder follows a conversation, asked with ctx.later(…) in @bot.on_message. Add "
                               "@bot.on_message above a function.")
            events.append(_EVENT_DUE)
        self._check_linking()
        if self._on_account_change is not None:
            if not self._links_accounts:
                raise BotError(f"The bot {self._name!r} has @bot.on_account_change and does not link accounts: add bot.link_accounts().")
            events.append(_EVENT_ACCOUNT_CHANGED)
        if self._links_accounts and not hears:
            raise BotError(f"The bot {self._name!r} has bot.link_accounts() and nothing that answers a written message: add "
                           "@bot.on_message above a function (linking is proposed in a conversation).")
        if self._referral_programme is not None or self._on_referral_reward is not None:
            if self._referral_programme is None or self._on_referral_reward is None or not hears:
                raise BotError(f"The bot {self._name!r} needs the three of a referral programme: "
                               "bot.referral(Referral(…)), @bot.on_referral_reward (it gives the reward) and "
                               "@bot.on_message (the conversation where the milestone is reached).")
            if _EVENT_DUE not in events:
                events.append(_EVENT_DUE)          # a reward reaches the code like a reminder
        sales = self._sales()
        if sales is not None or self._on_paid is not None or self._on_refunded is not None:
            if sales is None or not sales.products or not hears:
                raise BotError(f"The bot {self._name!r} has @bot.on_paid, @bot.on_refunded or bot.sell(…) and nothing to "
                               "sell in a conversation: declare bot.sell(Product(…), …) and @bot.on_message.")
            packs = self._packs_on_sale()
            if self._on_paid is None and any((p.stars is not None or p.in_money) and p not in packs for p in sales.products):
                raise BotError(f"The bot {self._name!r} sells a digital product and has no @bot.on_paid: nobody would "
                               "deliver what is paid. Add @bot.on_paid above a function that receives a Sale.")
            if sales.in_stars or sales.in_money:
                events += [_EVENT_PAID, _EVENT_REFUNDED]
        if self._on_callback is not None:
            if not hears:
                raise BotError(f"The bot {self._name!r} has @bot.on_callback and nothing that answers a written message: "
                               "a return address follows a conversation, asked with ctx.callback(…) in "
                               "@bot.on_message. Add @bot.on_message above a function.")
            events.append(_EVENT_CALLBACK)
        if self._schedules:
            events.append(_EVENT_SCHEDULE)
        if self._on_status is not None:
            if not hears:
                raise BotError(f"The bot {self._name!r} has @bot.on_status and nothing that answers a written message: "
                               "a status follows a message the bot sent with .track(key), in @bot.on_message. Add "
                               "@bot.on_message above a function.")
            if Channel.WHATSAPP not in self._channels:
                raise BotError(f"The bot {self._name!r} has @bot.on_status and no Channel.WHATSAPP: Instagram, "
                               "Messenger, Telegram and Technas Chat send no status. Add Channel.WHATSAPP to channels, or remove @bot.on_status.")
            events.append(_EVENT_STATUS)
        if self._on_channel_connected is not None:
            if not any(c in self._channels for c in (Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER)):
                raise BotError(f"The bot {self._name!r} has @bot.on_channel_connected and none of Channel.WHATSAPP, "
                               "Channel.INSTAGRAM and Channel.MESSENGER: only a WhatsApp number, an Instagram account or a "
                               "Facebook page is connected with a link. Add one of them to Bot(…, channels=[…]), or remove @bot.on_channel_connected.")
            events.append(_EVENT_CHANNEL_CONNECTED)
        takes_calls = self._calls is Calls.AI or _CALL_SPEECH in answered
        if self._call_wire is not None and not takes_calls:
            raise BotError(f"The bot {self._name!r} has limits of calls and nothing that answers a call: add "
                           "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI.")
        # As Technas reads it: for calls, @bot.on_limit needs a call event (@bot.on_call_speech…) in the manifest.
        for_calls = self._call_wire is not None and any(event in answered for event in
                                                        (_CALL_START, _CALL_SPEECH, _CALL_KEYS, _CALL_VIDEO, _CALL_CAMERA, _CALL_MICROPHONE, _CALL_INTERRUPTED,
                                                         _CALL_STREAM_STATE, _CALL_END))
        if _CALL_STREAM_STATE in answered and self._stream is None:
            raise BotError(f"The bot {self._name!r} has @bot.on_call_stream and no live stream: add bot.call_stream(…), "
                           "or remove the function.")
        if self._on_limit is not None:
            if not self._limits and not for_calls:
                raise BotError(f"The bot {self._name!r} has @bot.on_limit and no limit: declare them with "
                               "bot.limits(PerUser(messages=50, per=Period.DAY))"
                               + (" (for the limits of calls of a bot with calls=Calls.AI, @bot.on_limit also needs "
                                  "a limit of messages and @bot.on_message)." if self._call_wire is not None else "."))
            if not hears and not for_calls:
                raise BotError(f"The bot {self._name!r} has @bot.on_limit and nothing that answers a written message: "
                               "add @bot.on_message above a function.")
            events.append(_EVENT_LIMIT)
        if self._on_limit_near is not None:
            if not (self._call_wire or {}).get("alertes"):
                raise BotError(f"The bot {self._name!r} has @bot.on_limit_near and no alert: it would never be called. "
                               "Declare at least one, bot.limits(PerUser(calls=3, per=Period.DAY), "
                               "call_alerts=[LimitAlert.percent(80)]).")
            events.append(_EVENT_LIMIT_NEAR)
        if self._on_envelope is not None:
            if not hears:
                raise BotError(f"The bot {self._name!r} has @bot.on_envelope and nothing that answers a written message: "
                               "the envelope counts the messages your bots answer. Add @bot.on_message.")
            events.append(_EVENT_ENVELOPE)
        if self._limits and not hears:
            raise BotError(f"The bot {self._name!r} has bot.limits(…) and nothing that answers a written message: a limit "
                           "counts the messages of a person. Add @bot.on_message above a function.")
        by_ai = self._calls is Calls.AI
        if by_ai and not self._tools and not self._instructions:
            raise BotError(f"The bot {self._name!r} has calls=Calls.AI and neither a tool nor instructions: our AI would "
                           "have nothing to say on the phone. Add @bot.tool above a function, or bot.instructions(\"…\").")
        if by_ai and not events:
            raise BotError(f"The bot {self._name!r} has instructions and nothing else: add @bot.tool above a function "
                           "(our AI calls it on the phone and in writing), @bot.on_message or @bot.on_call_start.")
        if not events:
            raise BotError(f"The bot {self._name!r} does nothing yet: add @bot.on_message (it answers messages), "
                           "@bot.on_media (it answers a photo, a voice note, a document), "
                           "@bot.tool (the AI calls it), @bot.on_call_speech (it answers calls) or @bot.before_reply "
                           "(it steps in before the AI)." + (" bot.instructions(…) alone declares nothing to run."
                                                             if self._instructions else ""))
        if _CALL_SPEECH not in answered and not by_ai:
            alone = next((event for event in (_CALL_START, _CALL_KEYS, _CALL_VIDEO, _CALL_CAMERA, _CALL_MICROPHONE, _CALL_INTERRUPTED, _CALL_STREAM_STATE, _CALL_END) if event in self._hooks), None)
            if alone:
                raise BotError(f"The bot {self._name!r} has @bot.{_HOOKS[alone][0]} and no @bot.on_call_speech: nobody "
                               "would answer the caller. Add @bot.on_call_speech above a function that returns a Say.")
        manifest: Dict[str, Any] = {"nom": self._name, "runtime": "python", "evenements": events,
                                    "outils": [tool.to_wire() for tool in self._tools.values()],
                                    "delai_s": self._timeout, "reseau": list(self._network)}
        if self._fallback:
            manifest["repli"] = self._fallback
        if self._timezone:
            manifest["fuseau"] = self._timezone
        if self._language:
            manifest["langue"] = self._language
        if self._instructions:
            manifest["consignes"] = self._instructions
        if self.media:
            manifest["medias"] = True      # Technas then keeps the files people send, and hands them over
        if self._team is not None:
            manifest["equipe"] = self._team.to_wire()      # who is told by e-mail at each hand-off
        if by_ai:
            manifest["appels"] = {"mode": Calls.AI.value}  # Calls.CODE writes nothing: what a bot always did
        if self._status_kinds:
            manifest["statuts"] = [kind.value for kind in self._status_kinds]   # absent: the four kinds
        if self._settings:
            manifest["reglages"] = [setting.to_wire() for setting in self._settings.values()]
        if self._limits:
            manifest["limites"] = [limit.to_wire() for limit in self._limits]
        if self._call_wire:
            manifest["limites_d_appel"] = json.loads(json.dumps(self._call_wire))
        if self._limit_message is not None:
            manifest["mot_de_limite"] = self._limit_message.to_wire()
        if self._abuse_message is not None:
            manifest["mot_anti_abus"] = self._abuse_message.to_wire()
        if self._countries is not None:
            manifest["pays"] = self._countries
        if self._bursts is not None:
            manifest["regroupement"] = self._bursts.to_wire()
        if self._keypad is not None:
            manifest["clavier"] = self._keypad.to_wire()
        if self._video_every is not None:
            manifest["camera"] = {"intervalle_s": self._video_every}     # absent: an image every 5 seconds
        if self._stream is not None:
            if _CALL_START not in self._hooks:
                raise BotError(f"The bot {self._name!r} has bot.call_stream(…) and no @bot.on_call_start: the stream "
                               "of a call is offered there (call.stream), and nobody would give it to your server. "
                               "Add @bot.on_call_start above a function that returns a Say.")
            if not takes_calls:
                raise BotError(f"The bot {self._name!r} has bot.call_stream(…) and nothing that answers a call: add "
                               "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI.")
            events.append(_CALL_STREAM)                 # not an event the code receives: what Technas then offers
            manifest["flux"] = dict(self._stream)
        if self._group_chats:
            if Channel.TECHNAS_CHAT not in self._channels:
                raise BotError(f"The bot {self._name!r} has bot.group_chats() and does not answer on Technas Chat: "
                               "groups are offered there only. Declare it, Bot(…, channels=[Channel.WHATSAPP, "
                               "Channel.TECHNAS_CHAT]).")
            if Channel.TECHNAS_CHAT.value + _MESSAGE_SUFFIX not in events:
                raise BotError(f"The bot {self._name!r} has bot.group_chats() and nothing that answers a message: "
                               "add @bot.on_message above a function that returns a Reply.")
            events.append(_GROUP_CHATS)                 # not an event the code receives: Technas then says message.group
        if self._group_calls:
            if not self._group_chats:
                raise BotError(f"The bot {self._name!r} has bot.group_calls() without bot.group_chats(): the bot is "
                               "first a member of the group. Add bot.group_chats() under the bot.")
            if "call.speech" not in events:
                raise BotError(f"The bot {self._name!r} has bot.group_calls() and nothing that answers a call: add "
                               "@bot.on_call_speech above a function that returns a Say (a call led by Calls.AI "
                               "is not offered in a group).")
            events.append(_GROUP_CALLS)                 # not an event the code receives: Technas then says call.group
        if self._shows:
            if not any(event in events for event in _HOOKS if event.startswith("call.") and event != _CALL_END):
                raise BotError(f"The bot {self._name!r} has bot.call_show() and nothing that answers a call: an "
                               "image is shown with what a call handler returns. Add @bot.on_call_speech above a "
                               "function that returns a Say, e.g. Say(\"Voici le plan.\").show(url).")
            events.append(_CALL_SHOW)                   # not an event the code receives: Technas then says can_show
        if self._personas:
            manifest["personas"] = {"liste": [p.to_wire() for p in self._personas], "defaut": self._default_persona,
                                    **({"en_appel": True} if self._personas_live else {})}
        if self._preloads:
            manifest["precharge"] = [p.to_wire() for p in self._preloads]
        if self._on_envelope is not None:
            manifest["enveloppe"] = {"seuils": [x.to_wire() for x in self._on_envelope[2]]}
        if self._referral_programme is not None:
            manifest["parrainage"] = dict(self._referral_programme.to_wire())
        if self._links_accounts:
            manifest["liaison"] = True
        if sales is not None:
            manifest["ventes"] = sales.to_wire()
        if self._listing_declared is not None:
            manifest["fiche"] = self._listing_declared.to_wire()     # what a store shows of the bot, born a draft
        if self._schedules:
            manifest["planifiees"] = [entry[0].to_wire(name, self._timezone) for name, entry in self._schedules.items()]
        return manifest

    @property
    def settings(self) -> Dict[str, Setting]:
        """The settings this bot declares, by name (``Bot(…, settings=[…])``)."""
        return dict(self._settings)

    # ── Running ──────────────────────────────────────────────────────────────────────────────

    def handle(self, event: Mapping[str, Any], ctx: Any = None) -> Dict[str, Any]:
        """What Technas calls for each event. Returns the answer in the format Technas reads.

        Every paid call of ``ctx.technas`` made during the run says, on the movements of your AI credits in the
        Console, which bot made it, for whom and in which exchange (``technas.labelled`` adds what it was for)."""
        if not isinstance(event, Mapping):
            raise BotError("handle(event, ctx) receives the event as a dict.")
        with _labelled_run(self._name, event):
            return self._handle(event, ctx)

    def _handle(self, event: Mapping[str, Any], ctx: Any = None) -> Dict[str, Any]:
        context = ctx if isinstance(ctx, Context) else Context(ctx, event, timezone=self._timezone, sdk=self._sdk)
        # What Technas sends, completed by the defaults of this bot (a value it no longer allows gives the default).
        context._settings = Settings(_setting_values(
            self._settings, event.get("settings") if "settings" in event else dict(context.settings), strict=False))
        context._model = self._model
        context._referral = _referral_link(event.get("referral"), self._referral_programme)
        context._credits_declared = self._credits_declared
        context._sales_declared, context._sales_language = self._sales(), self._language
        kind = event.get("type")
        if kind != _EVENT_CHANNEL_CONNECTED:         # there, `account` is the Instagram account just connected
            context._account = AccountLink(event.get("account"), self._links_accounts)
        if isinstance(kind, str) and kind.endswith(_MESSAGE_SUFFIX):     # whatsapp.message, and the next channels
            return self._answer(Message.from_event(event), context).wire
        if kind == _EVENT_TOOL:
            result = self._call(event.get("outil"), event.get("arguments") or {}, context, strict=False).to_wire()
            if context._limits._grants:
                raise ToolError("ctx.limits works in a conversation (@bot.on_message, @bot.on_limit, @bot.on_due, "
                                "@bot.on_callback), not in a tool called by the AI.")
            return _weigh(context._with_profile(result), ToolError)
        if kind == _EVENT_LIMIT:
            return self._limit_reached(PersonLimitReached.from_event(event), context).wire
        if kind == _EVENT_LIMIT_NEAR:
            return self._limit_near(LimitNear.from_event(event), context).wire
        if kind == _EVENT_ENVELOPE:
            if self._on_envelope is None:
                raise BotError(f"The bot {self._name!r} received {_EVENT_ENVELOPE} and has no @bot.on_envelope: add one.")
            function, takes_context, _ = self._on_envelope
            alert = EnvelopeAlert.from_event(event)
            _settle(function(alert, context) if takes_context else function(alert))
            return {"actions": []}
        if kind == _CALL_START:
            return self._speak(kind, CallStart.from_event(event), context).wire
        if kind == _CALL_SPEECH:
            return self._speak(kind, CallTurn.from_event(event), context).wire
        if kind == _CALL_KEYS:
            return self._speak(kind, CallKeys.from_event(event), context).wire
        if kind == _CALL_VIDEO:
            return self._watch(_CALL_VIDEO, CallVideo.from_event(event), context).wire
        if kind == _CALL_CAMERA:
            return self._watch(_CALL_CAMERA, CallCamera.from_event(event), context).wire
        if kind == _CALL_MICROPHONE:
            return self._watch(_CALL_MICROPHONE, CallMicrophone.from_event(event), context).wire
        if kind == _CALL_INTERRUPTED:
            return self._watch(_CALL_INTERRUPTED, CallInterrupted.from_event(event), context).wire
        if kind == _CALL_STREAM_STATE:
            return self._watch(_CALL_STREAM_STATE, CallStreamChange.from_event(event), context).wire
        if kind == _CALL_END:
            return self._after_call(CallEnd.from_event(event), context).wire
        if kind == _EVENT_DUE and event.get("referral_reward") is not None:
            from .referral import ReferralReward
            return self._rewarded(ReferralReward.from_event(event, getattr(self._referral_programme, "reward", None)),
                                  Due.from_event(event), context).wire
        if kind == _EVENT_DUE:
            return self._due(Due.from_event(event), context).wire
        if kind in (_EVENT_PAID, _EVENT_REFUNDED):
            from .sales import Sale
            return self._sold(kind, Sale.from_event(event), context).wire
        if kind == _EVENT_CALLBACK:
            return self._returned(CallbackResult.from_event(event), context).wire
        if kind == _EVENT_STATUS:
            return self._status(Status.from_event(event), context).wire
        if kind == _EVENT_CHANNEL_CONNECTED:
            return self._channel_connected(ChannelConnected.from_event(event), context).wire
        if kind == _EVENT_ACCOUNT_CHANGED:
            return self._account_changed(AccountChange.from_event(event), context).wire
        if kind == _EVENT_SCHEDULE:
            return self._scheduled(ScheduledRun.from_event(dict(event)), context).wire
        if kind in (_AI_BEFORE, _AI_UNKNOWN):
            return self._hooked(kind, Message.from_event(event), context).wire
        if kind == _AI_AFTER:
            return self._hooked(kind, AiReply.from_event(event), context).wire
        if kind == _AI_TOOL:
            return self._guarded(ToolCall.from_event(event), context).wire
        raise BotError(f"Unknown event type {kind!r}: this bot answers {_EVENT_MESSAGE}, {_EVENT_TOOL}, "
                       f"{', '.join(_HOOKS)}, {_EVENT_DUE}, {_EVENT_CALLBACK}, {_EVENT_STATUS}, {_EVENT_CHANNEL_CONNECTED}, {_EVENT_ACCOUNT_CHANGED}, {_EVENT_LIMIT}, {_EVENT_SCHEDULE}. Update the technas package if Technas "
                       "added an event.")

    def _answer(self, message: Message, context: Context) -> Turn:
        chosen = self._on_choice.get(message.choice) if message.choice else None
        handler = (self._on_media if message.media is not None else None) or chosen or self._on_message
        led = None if self._tree is None or chosen is not None or message.media is not None else self._tree.reads(message)
        if handler is None and led is None:
            if message.media is not None:
                raise BotError(f"The bot {self._name!r} received a file and has no @bot.on_media: add one.")
            if message.choice:
                raise BotError(f"The choice {message.choice!r} has no handler: add @bot.on_choice(\"{message.choice}\"), "
                               "or @bot.on_message to receive every message.")
            raise BotError(f"The bot {self._name!r} received a message and has no @bot.on_message: add one.")
        self._may_come_back(context)
        context._account._refused = None         # this person has just written: the code may leave after the answer
        if led is not None:
            value = self._tree.answer(led, message, context)
        else:
            function, takes_context = cast(Tuple[_Handler, bool], handler)
            value = _settle(function(message, context) if takes_context else function(message))
        # What Technas said of the group goes with the message (a try builds the message, not the event).
        context._in_group = message.group is not None
        context._admin = message.group is not None and message.group.sender_is_admin
        context._shows = message.group is not None and message.group.can_show_to_sender is not None
        if value is None and (context._updates or context._update_ignored) and self._tree is None:
            reply = Reply()                      # the whole answer is what ctx.update replaced: no new message
        else:
            reply = self._fit(Reply.of(value if self._tree is None else self._tree.written_reply(value, message, context)),
                              context)
        wire = self._with_later(_reply_wire(reply), context)
        send, state = context._state_to_wire()
        if send:
            wire["etat"] = state
        wire = context._with_profile(wire)
        if context._proofs is not None:
            wire = context._proofs._to_wire(wire)
        return _profiled(Turn(reply, state or {}, context.lines, _weigh(wire, ReplyError), tuple(context._later),
                    tuple(context._callbacks), tuple(context._cancelled), context._cancelled_all,
                    channel=message.channel, updates=tuple(context._updates)), context)

    @staticmethod
    def _fit(reply: Reply, context: Context) -> Reply:
        """The reply as it leaves in THIS turn: what only a group knows (a private part, a silent button, the group
        closed) stays out of a private conversation, and what the channel cannot do (a handle) stays out of it."""
        if reply._writing is not None and context._in_group and context._admin is False:
            context.log(f"Reply.{'close' if reply.closes_group else 'open'}_group() did nothing: the person who wrote "
                        "is not an admin of the group (message.group.sender_is_admin is False).")
        return reply._fitted(context._in_group, context._admin, context._can_update, context._shows)

    def _later_refused(self) -> Optional[str]:
        """Why ``ctx.later`` cannot work in a handler of messages of this bot, or ``None``."""
        if self._on_due is None:
            return (f"ctx.later(…) calls this bot back in @bot.on_due, and the bot {self._name!r} has none: add "
                    "@bot.on_due above a function that receives a Due.")
        return None

    def _callback_refused(self) -> Optional[str]:
        """Why ``ctx.callback`` cannot work in a handler of this bot, or ``None``."""
        if self._on_callback is None:
            return (f"ctx.callback(…) calls this bot back in @bot.on_callback, and the bot {self._name!r} has none: "
                    "add @bot.on_callback above a function that receives a CallbackResult.")
        return None

    def _cancel_refused(self) -> Optional[str]:
        """Why ``ctx.cancel`` cannot work in a handler of this bot, or ``None``."""
        if self._on_due is None and self._on_callback is None:
            return (f"ctx.cancel(…) cancels what ctx.later(…) or ctx.callback(…) asked, and the bot {self._name!r} has "
                    "neither @bot.on_due nor @bot.on_callback.")
        return None

    def _may_come_back(self, context: Context) -> None:
        """In a handler that may ask to be called back: ``ctx.later``, ``ctx.callback`` and ``ctx.cancel`` work."""
        context._later_refused = self._later_refused()
        context._callback_refused = self._callback_refused()
        context._cancel_refused = self._cancel_refused()
        context._update_refused = None

    def _with_later(self, wire: Dict[str, Any], context: Context) -> Dict[str, Any]:
        """The answer with what the handler cancelled (``annuler``, read first by Technas), the reminders
        (``plus_tard``) and the return addresses (``retours``) it asked."""
        if context._cancelled_all or context._cancelled:
            which: Any = True if context._cancelled_all else list(context._cancelled)
            cancel: Dict[str, Any] = {}
            if self._on_due is not None:
                cancel["rappels"] = which
            if self._on_callback is not None:
                cancel["retours"] = which
            wire["annuler"] = cancel
        bubbles = context._bubbles or self._bubbles
        if bubbles is not None and wire.get("actions") and "bulles" not in wire:
            wire["bulles"] = bubbles.value
        if "suivre" in wire and self._on_status is None:
            raise ReplyError(f"The reply is tracked (.track({wire['suivre']!r})) and the bot {self._name!r} has no "
                             "@bot.on_status: nobody would receive the statuses. Add @bot.on_status above a function, "
                             "or remove .track(…).")
        if context._updates:
            wire["modifier"] = [asked.to_wire() for asked in context._updates]
        if context._later:
            wire["plus_tard"] = [asked.to_wire() for asked in context._later]
        if context._callbacks:
            wire["retours"] = [asked.to_wire() for asked in context._callbacks]
        return wire

    def _rewarded(self, reward: Any, due: Due, context: Context) -> DueTurn:
        if self._on_referral_reward is None:
            raise BotError(f"The bot {self._name!r} received a referral reward and has no @bot.on_referral_reward: add one.")
        function, takes_context = self._on_referral_reward
        self._may_come_back(context)
        value = _settle(function(reward, context) if takes_context else function(reward))
        reply, say, wire = _come_back(value, False, "@bot.on_referral_reward", "reward", lambda reply: self._fit(reply, context))
        wire, state = self._closed(self._with_later(wire, context), context)
        return _profiled(DueTurn(reply, reply is not None and due.can_reply, state, context.lines, wire,
                                 tuple(context._later), tuple(context._callbacks), say, tuple(context._cancelled),
                                 context._cancelled_all), context)

    def _due(self, due: Due, context: Context) -> DueTurn:
        if self._on_due is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_DUE} and has no @bot.on_due: add one.")
        function, takes_context = self._on_due
        self._may_come_back(context)
        value = _settle(function(due, context) if takes_context else function(due))
        reply, say, wire = _come_back(value, due.on_call, "@bot.on_due", "due", lambda reply: self._fit(reply, context))
        self._may_show(say, "@bot.on_due")
        wire, state = self._closed(self._with_later(wire, context), context)
        return _profiled(DueTurn(reply, (reply is not None or say is not None) and due.can_reply, state, context.lines, wire,
                       tuple(context._later), tuple(context._callbacks), say, tuple(context._cancelled),
                       context._cancelled_all), context)

    def _limit_reached(self, hit: PersonLimitReached, context: Context) -> "LimitTurn":
        if self._on_limit is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_LIMIT} and has no @bot.on_limit: add one.")
        function, takes_context = self._on_limit
        self._may_come_back(context)
        value = _settle(function(hit, context) if takes_context else function(hit))
        if value is not None and isinstance(value, Say):
            raise ReplyError("@bot.on_limit returned a Say: " + ("the call was refused and the voice already said why, "
                             if hit.on_call else "the person wrote, ") + "return a Reply (or None to send nothing).")
        if isinstance(value, Reply) and value.says_nothing:
            value = None
        reply = self._fit(Reply.of(value), context) if value is not None else None
        wire, state = self._closed(self._with_later(_reply_wire(reply) if reply is not None else {"actions": []}, context),
                                   context)
        return _profiled(LimitTurn(reply, reply is not None, state, context.lines, wire, context.limits.granted), context)

    def _limit_near(self, near: LimitNear, context: Context) -> "LimitNearTurn":
        if self._on_limit_near is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_LIMIT_NEAR} and has no @bot.on_limit_near: add one.")
        function, takes_context = self._on_limit_near
        _settle(function(near, context) if takes_context else function(near))
        wire, state = self._closed({"actions": []}, context)
        return _profiled(LimitNearTurn(state, context.lines, wire, context.limits.granted), context)

    def _scheduled(self, run: ScheduledRun, context: Context) -> ScheduleTurn:
        entry = self._schedules.get(run.name)
        if entry is None:
            raise BotError(f"The bot {self._name!r} received the scheduled task {run.name!r} and declares "
                           f"{sorted(self._schedules) or 'none'}: deploy again (technas deploy) after renaming a task.")
        _, function, takes_context = entry
        context._send_refused = None
        value = _settle(function(run, context) if takes_context else function(run))
        if value is not None:
            raise ReplyError(f"@bot.on_schedule returned a {_kind(value)}: nobody wrote, there is nobody to answer. "
                             "Return None, and write to people with ctx.send(number, reply).")
        if context.state:
            raise BotError("ctx.state is the memory of one conversation, and a scheduled task has none: keep what "
                           "you need in ctx.db (ctx.db.collection(…).insert(…)).")
        wire: Dict[str, Any] = {"envois": [made.to_wire() for made in context._sends]} if context._sends else {}
        return ScheduleTurn(run, tuple(context._sends), tuple(context.lines), _weigh(wire, ReplyError))

    def _status(self, status: Status, context: Context) -> StatusTurn:
        if self._on_status is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_STATUS} and has no @bot.on_status: add one.")
        function, takes_context = self._on_status
        value = _settle(function(status, context) if takes_context else function(status))
        if value is not None:
            raise ReplyError(f"@bot.on_status returned a {_kind(value)}: a status sends nothing to the person. Return "
                             "None, and keep what you learn in ctx.state (the next message reads it).")
        wire, state = self._closed({}, context)
        return _profiled(StatusTurn(state, context.lines, wire), context)

    def _channel_connected(self, connected: ChannelConnected, context: Context) -> ChannelConnectedTurn:
        if self._on_channel_connected is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_CHANNEL_CONNECTED} and has no "
                           "@bot.on_channel_connected: add one.")
        function, takes_context = self._on_channel_connected
        value = _settle(function(connected, context) if takes_context else function(connected))
        if value is not None:
            raise ReplyError(f"@bot.on_channel_connected returned a {_kind(value)}: nobody wrote, there is nobody to "
                             "answer. Return None.")
        wire, state = self._closed({}, context)
        return ChannelConnectedTurn(state, context.lines, wire)

    def _returned(self, result: CallbackResult, context: Context) -> CallbackTurn:
        if self._on_callback is None:
            raise BotError(f"The bot {self._name!r} received {_EVENT_CALLBACK} and has no @bot.on_callback: add one.")
        function, takes_context = self._on_callback
        self._may_come_back(context)
        value = _settle(function(result, context) if takes_context else function(result))
        reply, say, wire = _come_back(value, result.on_call, "@bot.on_callback", "result", lambda reply: self._fit(reply, context))
        self._may_show(say, "@bot.on_callback")
        wire, state = self._closed(self._with_later(wire, context), context)
        return _profiled(CallbackTurn(reply, (reply is not None or say is not None) and result.can_reply, state, context.lines, wire,
                            tuple(context._later), tuple(context._callbacks), say, tuple(context._cancelled),
                            context._cancelled_all), context)

    def _play(self, event: str, subject: Any, context: Context) -> Any:
        handler = self._hooks.get(event)
        if handler is None and event == _CALL_SPEECH and self._calls is Calls.AI:
            raise BotError(f"The bot {self._name!r} has calls=Calls.AI: our AI answers the caller, so there is no turn "
                           "of a call to play in this code. Play a tool instead: bot.test_tool(\"…\"), or "
                           "technas run . --tool NAME.")
        if handler is None:
            raise BotError(f"The bot {self._name!r} received {event} and has no @bot.{_HOOKS[event][0]}: add one.")
        function, takes_context = handler
        subject = self._linked(subject, context)
        return _settle(function(subject, context) if takes_context else function(subject))

    @staticmethod
    def _closed(wire: Dict[str, Any], context: Context) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        """(the answer with the memory in it, the memory)."""
        send, state = context._state_to_wire()
        if send:
            wire["etat"] = state
        if context._stream_closed:
            wire.update(_CLOSE_STREAM)
        return _weigh(context._with_profile(wire), ReplyError), state or {}

    def _linked(self, subject: Any, context: Context) -> Any:
        """The event with ``stream.close()`` in reach, for a bot that declared ``bot.call_stream(…)``."""
        offered = getattr(subject, "stream", None)
        if isinstance(offered, CallStream):
            object.__setattr__(offered, "_link", CallStreamLink(context))
            return subject
        if self._stream is None or isinstance(subject, (CallStart, CallEnd)) or not hasattr(subject, "stream"):
            return subject
        return replace(subject, stream=CallStreamLink(context))

    def _speak(self, event: str, subject: Any, context: Context) -> Spoken:
        # A turn of a call may ask to be called back (ctx.later, ctx.callback): the person stays on the line meanwhile.
        self._may_come_back(context)
        offered = getattr(subject, "stream", None)
        if isinstance(offered, CallStream):
            # ctx.log never writes the secret of the stream, nor its name.
            context._concealed.extend(text for text in (offered.secret, offered.id) if text and text not in context._concealed)
        say = Say.of(self._play(event, subject, context) if self._tree is None
                     else self._tree.speak(event, subject, context))
        self._may_show(say, f"@bot.{_HOOKS[event][0]}")
        if say.no_voice_line and event != _CALL_START:
            raise ReplyError(".without_voice_line() is chosen when the call starts, in @bot.on_call_start: the "
                             "whole call then runs without the voice model. It cannot change during the call.")
        if say.menu is not None and _CALL_KEYS not in self._call_events():
            raise ReplyError("A Menu needs @bot.on_call_keys: it is where the choice of the caller arrives, pressed "
                             "or said. Add the handler, and read the choice with MENU.choice(entry).")
        if say.no_sounds and event != _CALL_START:
            raise ReplyError(".without_sounds() is chosen when the call starts, in @bot.on_call_start: the whole "
                             "call then has no jingle and no waiting music. It cannot change during the call.")
        if say.direct is not None and event == _CALL_START:
            raise ReplyError(".live(…) starts during the call, in @bot.on_call_speech or @bot.on_call_keys, after "
                             "your greeting. For a call the Technas AI leads from the first second, declare "
                             "Bot(…, calls=Calls.AI) instead.")
        if isinstance(say.direct, Live) and say.direct.tools is not None:
            unknown = [name for name in say.direct.tools if name not in self._tools]
            if unknown:
                raise ReplyError(f"Say(…).live(…, tools=[…]) names {unknown[0]!r}, which is not a tool of the bot "
                                 f"{self._name!r}: put @bot.tool above the function"
                                 + (f" (its tools: {', '.join(sorted(self._tools))})." if self._tools else "."))
        if event == _CALL_START and say.silent:
            raise ReplyError("A call starts with a greeting, not Say.silence(): say who answers, e.g. "
                             "Say(\"Bonjour, examen blanc.\").without_voice_line().")
        if event == _CALL_START:
            if say.end is not None or say.messages:
                raise ReplyError("The greeting of a call is one sentence: no .hangup(), .handoff(), .text(…) or "
                                 ".link(…) in @bot.on_call_start. They belong to @bot.on_call_speech.")
            if say.plays and not say.sentence:
                pass                      # a greeting made only of files: Say.play(url)
            elif not MIN_GREETING <= len(say.sentence.strip()) or len(say.sentence) > MAX_GREETING:
                raise ReplyError(f"The greeting of a call has {MIN_GREETING} to {MAX_GREETING} characters; this one "
                                 f"has {len(say.sentence.strip()):,}. Say who answers and that you listen.")
        wire, state = self._closed(self._with_later(say.to_wire(), context), context)
        return _profiled(Spoken(say, state, context.lines, wire, tuple(context._later), tuple(context._callbacks),
                      tuple(context._cancelled), context._cancelled_all), context)

    def _may_show(self, say: Optional[Say], where: str) -> None:
        if say is not None and say.shown is not None and not self._shows:
            raise ReplyError(f"{where} returned .show(…), and the bot {self._name!r} does not say it shows images: "
                             "write bot.call_show() once, under the bot. Technas then says can_show in each event "
                             "of a call, and shows the image in a video call on Technas Chat.")

    def _watch(self, kind: str, subject: Any, context: Context) -> Watched:
        value = self._play(kind, subject, context)
        say = None if value is None else Say.of(value)
        if say is not None:
            refused = ((say.hands_off, ".handoff()"), (say.menu is not None, "a Menu"),
                       (say.direct is not None, ".live(…) or .end_live()"),
                       (say.silent and say.shown is None, "Say.silence()"),
                       (bool(say.plays), ".play(…)"), (bool(say.messages), "a written message or a file"),
                       (say.no_voice_line, ".without_voice_line()"), (say.no_sounds, ".without_sounds()"))
            wrong = next((what for there, what in refused if there), None)
            if wrong:
                after = {_CALL_VIDEO: "an image", _CALL_CAMERA: "the camera goes off or back on",
                         _CALL_INTERRUPTED: "the caller cuts the assistant off",
                         _CALL_STREAM_STATE: "a change of the live stream"}.get(
                    kind, "the microphone is muted or opened again")
                raise ReplyError(f"@bot.{_HOOKS[kind][0]} returned {wrong}: after {after}, the voice says a sentence "
                                 "(Say(\"…\")), says it and hangs up (Say(\"…\").hangup()), or the bot returns None "
                                 "and the call goes on. The rest belongs to @bot.on_call_speech and @bot.on_call_keys.")
            self._may_show(say, f"@bot.{_HOOKS[kind][0]}")
        # Say.show(url) alone: the image is shown and nothing is said.
        wire, state = self._closed({} if say is None else say._only_shows() if say.silent else say.to_wire(), context)
        return _profiled(Watched(say, state, context.lines, wire), context)

    def _after_call(self, call: CallEnd, context: Context) -> AfterCall:
        value = self._play(_CALL_END, call, context)
        if isinstance(value, Say):
            raise ReplyError("@bot.on_call_end returned a Say, and the call is over: nobody hears it. Return "
                             "Reply.text(\"…\") to write to the caller on WhatsApp, or None.")
        reply = None if value is None or isinstance(value, Reply) and value.says_nothing else Reply.of(value)
        wire: Dict[str, Any] = {}
        if reply is not None:
            if any(not isinstance(action, (_Text, Link, Attachment)) for action in reply.actions):
                raise ReplyError("After a call, the bot sends texts, links and files only: no .choices(…) and no "
                                 ".handoff(…) in @bot.on_call_end. To hand over, end the call with Say(\"…\").handoff().")
            if len(reply.actions) > MAX_CALL_MESSAGES:
                raise ReplyError(f"After a call, the bot sends {MAX_CALL_MESSAGES} WhatsApp messages at most (texts, "
                                 f"links and files together); this reply has {len(reply.actions)}.")
            wire = reply.to_wire()
        wire, state = self._closed(wire, context)
        return _profiled(AfterCall(reply, state, context.lines, wire), context)

    def _hooked(self, event: str, subject: Any, context: Context) -> Hooked:
        value = self._play(event, subject, context)
        reply = None if value is None else Reply.of(value)
        if reply is not None and reply.says_nothing:
            raise ReplyError(f"@bot.{_HOOKS[event][0]} returned Reply.silence(), which belongs to a handler of messages "
                             "(@bot.on_message, @bot.on_choice, @bot.on_media). Here None lets Technas go on.")
        if reply is not None and reply.offered:
            raise ReplyError(f"No .choices(…) in what @bot.{_HOOKS[event][0]} returns: texts, links, files and a hand-off "
                             "only. Ask the question in a text and read the answer typed.")
        wire, state = self._closed({"passer": True} if reply is None else reply.to_wire(), context)
        return _profiled(Hooked(reply, reply is None, state, context.lines, wire), context)

    def _guarded(self, call: ToolCall, context: Context) -> Guarded:
        decision = ToolCall.decided(self._play(_AI_TOOL, call, context), call)
        wire, state = self._closed(decision.to_wire(), context)
        return _profiled(Guarded(decision, state, context.lines, wire), context)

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
                     technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None, id: Optional[str] = TEST_MESSAGE_ID,
                     reply_to: Union[Message, Quoted, str, None] = None,
                     location: Union[Location, Tuple[float, float], None] = None,
                     channel: Union[Channel, str] = Channel.WHATSAPP,
                     proofs: Union[bool, Iterable[str]] = False, after: Optional[Turn] = None,
                     account: Any = None, group: Optional[GroupChat] = None,
                     receiver: Optional[Receiver] = None) -> Turn:
        """Play one message as a person would send it, here. Returns a ``Turn``: ``.reply``, ``.state``, ``.logs``.

            turn = bot.test_message("42")
            assert "en préparation" in turn.reply.texts[0]
            turn = bot.test_message(choice="oui", state=turn.state)     # the next message of the same person
            turn = bot.test_message("Celle-ci", reply_to="wamid.1")     # the person answers one message in particular
            turn = bot.test_message(location=(6.13, 1.22))              # the person shares a place

        ``technas``: a stand-in for ``ctx.technas``, so that a test calls no real service. ``id``: the id
        of the message played, the one ``Reply.text("…").quote(message)`` quotes (read it back in
        ``turn.reply.quoted``). For a photo, a voice note or a document: ``bot.test_media("photo.jpg")``.
        ``proofs``: ``True`` (or the tokens of the person's pages) offers ``ctx.preuves``, as on an account where
        Technas opened public card pages; what was published is in ``turn.wire["preuves"]``.
        ``channel``: ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``, when the bot declares it; ``turn.fallbacks`` then
        says what the person sees differently there.
        ``account``: what ``ctx.account`` says, when the bot has ``bot.link_accounts()``: ``True`` (linking is open, this
        person linked nothing) or the channels they linked (``[Channel.WHATSAPP, Channel.TELEGRAM]``). Left out: linking
        is not open. The whole journey: ``bot.test_linking()``.
        ``group``: the group the message is written in, for a bot with ``bot.group_chats()``, on
        ``channel=Channel.TECHNAS_CHAT``: ``group=GroupChat(name="Classe B1", size=12)``. ``state`` is then the state
        of the group. Left out: a private conversation.
        ``receiver``: the account the person wrote to, on ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``, when one bot
        answers for several: ``receiver=Receiver("17841400000000001", reference="pro-42")``.
        ``after``: the turn this message answers. When it ended with buttons and ``text`` names one of them
        (« changer langue » for « Changer de langue »), the message arrives as the tap, as on WhatsApp:
        ``message.choice`` is set and ``message.choice_typed`` keeps what was written.

            turn = bot.test_message("menu")
            turn = bot.test_message("changer langue", state=turn.state, after=turn)
        """
        typed = None
        if choice is None and after is not None and text.strip() and after.reply.offered and not after.reply.free_text:
            from ._typed_choice import Option, match

            found = match(text, [Option(c.id, c.title) for c in after.reply.offered])
            if found is not None:
                choice, typed, text = found.option.id, text, found.option.title
        context = self._local(state, secrets, now, technas, settings=settings, profile=profile,
                              person=_person_on(channel, sender), channel=channel)
        if account is not None and not self._links_accounts:
            raise BotError(f"test_message(account=…): the bot {self._name!r} does not link accounts, add bot.link_accounts().")
        if account is not None:
            context._account = AccountLink(_local_account(account), True)
        if proofs is not False:
            context._proofs = Proofs(_local_proofs(() if proofs is True else list(proofs)))
        played = self._played(text, None, choice, sender, name, country, id, reply_to, location, channel, typed=typed)
        if group is not None:
            played = dataclasses.replace(played, group=self._in_group(group, channel))
        if receiver is not None:
            if not isinstance(receiver, Receiver):
                raise BotError("test_message(receiver=…): a Receiver, e.g. receiver=Receiver(\"17841400000000001\", "
                               f"reference=\"pro-42\"), not {_kind(receiver)}.")
            if _plain(channel) not in (Channel.INSTAGRAM.value, Channel.MESSENGER.value):
                raise BotError("test_message(receiver=…): only Instagram and Messenger say which account received the "
                               "message, write channel=Channel.INSTAGRAM or channel=Channel.MESSENGER with it.")
            played = dataclasses.replace(played, receiver=receiver)
        return _no_payment_on_telegram(self._answer(played, context))

    def _in_group(self, group: Any, channel: Any) -> GroupChat:
        """The group of a try: only for a bot that declares groups, on Technas Chat."""
        if not isinstance(group, GroupChat):
            raise BotError("test_message(group=…): a GroupChat, e.g. group=GroupChat(name=\"Classe B1\", size=12), "
                           f"never {_kind(group)}.")
        if not self._group_chats:
            raise BotError(f"test_message(group=…): the bot {self._name!r} does not answer in groups, add "
                           "bot.group_chats() once, under the bot. Without it Technas never hands it a message of a group.")
        if _plain(channel) != Channel.TECHNAS_CHAT.value:
            raise BotError("test_message(group=…): groups are on Technas Chat only, write "
                           "channel=Channel.TECHNAS_CHAT with it.")
        return group

    def _played(self, text: str, media: Optional[Media], choice: Optional[str], sender: str, name: str,
                country: Optional[str], id: Optional[str], reply_to: Any, location: Any, channel: Any,
                refused: Optional[MediaRefused] = None, typed: Optional[str] = None) -> Message:
        where = _plain(channel)
        if where in [c.value for c in _WRITTEN if c is not Channel.WHATSAPP]:
            if where not in [c.value for c in self._channels]:
                raise BotError(f"The bot {self._name!r} does not answer on {_CHANNEL_NAMES[where]}: declare it, "
                               f"Bot(…, channels=[Channel.WHATSAPP, Channel.{where.upper()}]).")
            sender = _person_on(channel, sender)
        quoted = None if reply_to is None else _quote_id(reply_to)
        if reply_to is not None and quoted is None:
            raise BotError("reply_to is the id of the message the person answers to, e.g. reply_to=\"wamid.1\": "
                           "this message has none.")
        return Message(text=text, sender=sender, name=name, choice=_plain(choice), id=id, country=country,
                       language=self._language, channel=_constant(_plain(channel), Channel), media=media,
                       reply_to=Quoted(quoted) if quoted else None,
                       location=None if location is None else Location.of(location), media_refused=refused,
                       choice_typed=typed)

    def test_media(self, path: Any, text: str = "", *, kind: Union[MediaKind, str, None] = None,
                   mime: Optional[str] = None, state: Optional[Mapping[str, Any]] = None,
                   sender: str = "22890000000", name: str = "Test", country: Optional[str] = None,
                   secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                   technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None, id: Optional[str] = TEST_MESSAGE_ID,
                   reply_to: Union[Message, Quoted, str, None] = None,
                   channel: Union[Channel, str] = Channel.WHATSAPP) -> Turn:
        """Play a message that carries a file of this machine, here. Returns a ``Turn``, as ``test_message``.

            turn = bot.test_media("photo.jpg", "Ma facture")            # a photo with its caption
            assert turn.reply.quoted == "essai"                         # the bot answered this very message
            turn = bot.test_media("note.ogg")                           # a voice note: MediaKind.AUDIO

        ``text``: the caption. The kind and the MIME type are read from the end of the name; give
        ``kind=MediaKind.STICKER`` or ``mime="…"`` for another one. In the handler,
        ``message.media.download()`` reads the file itself: nothing leaves this machine. A file heavier
        than 16 MB arrives as on the platform: ``message.media`` is ``None`` and ``message.media_refused``
        is ``MediaRefused.TOO_LARGE``.
        """
        if not self.media:
            raise BotError(f"The bot {self._name!r} does not receive files: add @bot.on_media above a function, or "
                           "create it with Bot(…, media=True) to read message.media in @bot.on_message.")
        media: Optional[Media] = Media.from_file(path, kind=kind, mime=mime)
        refused = None
        if media is not None and media.size > MAX_MEDIA_BYTES:
            media, refused = None, MediaRefused.TOO_LARGE
        return _no_payment_on_telegram(self._answer(
            self._played(text, media, None, sender, name, country, id, reply_to, None, channel, refused),
            self._local(state, secrets, now, technas, settings=settings, profile=profile,
                        person=_person_on(channel, sender), channel=channel)))

    def test_schedule(self, name: Optional[str] = None, *, at: Optional[datetime] = None, retry: int = 0,
                      late: Union[timedelta, int] = 0, secrets: Optional[Mapping[str, str]] = None,
                      technas: Any = None, settings: Optional[Mapping[str, Any]] = None) -> ScheduleTurn:
        """Play a run of a scheduled task, here, now. Returns a ``ScheduleTurn`` (``.sends``, ``.logs``, ``.wire``).

            run = bot.test_schedule("morning")                  # the next run of the task "morning"
            assert [s.to for s in run.sends] == ["22890000000"]
            assert run.sends[0].reply.texts[0].startswith("Le mot du jour")

        ``name``: the task (the only one when the bot has one). ``at``: the time it was due (an aware datetime;
        default: its next run). ``retry``: 0, or 1 and 2 as Technas plays it again after a failure. ``ctx.db`` is
        ``bot.test_db``, shared with the other turns you play here.
        """
        if not self._schedules:
            raise BotError(f"The bot {self._name!r} has no @bot.on_schedule.")
        if name is None:
            if len(self._schedules) > 1:
                raise BotError(f"test_schedule(name=…): the bot has {len(self._schedules)} tasks, "
                               f"{sorted(self._schedules)}.")
            name = next(iter(self._schedules))
        if name not in self._schedules:
            raise BotError(f"test_schedule({name!r}): the tasks are {sorted(self._schedules)}.")
        _retry(retry, "test_schedule")
        schedule = self._schedules[name][0]
        wire = schedule.to_wire(name, self._timezone)
        when = at if at is not None else schedule.next_runs(count=1, timezone=self._timezone)[0]
        if when.tzinfo is None:
            raise BotError("test_schedule(at=…) is an aware datetime: datetime(2027, 1, 4, 8, tzinfo=ZoneInfo(…)).")
        late = late if isinstance(late, timedelta) else timedelta(seconds=late)
        run = ScheduledRun.from_event({"schedule": name, "scheduled": when.timestamp(), "run": f"{name}-{int(when.timestamp())}",
                                       "cron": wire["cron"], "retry": retry, "late": late.total_seconds(),
                                       "timezone": wire["fuseau"]})
        context = Context.local(self._name, secrets=secrets, timeout=float(self._timeout), timezone=wire["fuseau"],
                                now=when.timestamp() + late.total_seconds(), sdk=self._sdk, technas=technas,
                                settings=_setting_values(self._settings, settings, strict=True),
                                db=self.test_db._for("schedule"), files=self.test_files, identity=self.test_identity)
        context._model = self._model
        return self._scheduled(run, context)

    def test_due(self, data: Any = None, *, attempt: int = 1, can_reply: bool = True,
                 blocked: Union[Blocked, str, None] = None, late: Union[timedelta, int] = 0,
                 state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000", name: str = "Test",
                 country: Optional[str] = None, origin: Union[Message, Quoted, str, None] = TEST_MESSAGE_ID,
                 secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                 task: str = "essai", channel: Union[Channel, str] = Channel.WHATSAPP, call: str = "essai",
                 key: Union[str, Enum, None] = None, retry: int = 0, can_show: bool = False) -> DueTurn:
        """Play a reminder asked with ``ctx.later``, here, without waiting. Returns a ``DueTurn``.

            turn = bot.test_message("analyse")                          # the handler asks ctx.later(…)
            due = bot.test_due(turn.later[0].data, state=turn.state)     # what Technas plays after the delay
            assert due.sent and due.reply.texts[0].startswith("C'est prêt")
            again = bot.test_due(turn.later[0].data, attempt=2, can_reply=False)   # 24 hours over: nothing sent
            said = bot.test_due({"order": "42"}, channel=Channel.CALL)   # the person is still on the call
            assert said.say.sentence.startswith("Votre commande")

        ``channel=Channel.CALL`` plays it while the person is still on the call that asked it (``due.on_call``,
        ``due.call_id`` is ``call``): ``.say`` is what the voice says, ``.reply`` what leaves by message meanwhile.
        ``data``: what ``ctx.later(data=…)`` gave (a dataclass is unfolded, as there). ``key``: what
        ``ctx.later(key=…)`` gave (``due.key``). ``attempt``: its place in the chain, 1 to 100. ``retry``: 0, or 1
        and 2 to play it as Technas plays it again after a failure (``due.retry``). ``can_reply=False`` plays it as WhatsApp's 24 hours over (``blocked``:
        ``Blocked.WINDOW_CLOSED`` by default, or ``Blocked.HANDED_OVER``): the handler runs, nothing is sent,
        ``.state`` is kept. ``origin``: the id of the message that started the chain (``due.origin``).
        """
        plain = _later_data(data)
        named = _key(key, "test_due(key=…)")
        _retry(retry, "test_due")
        if isinstance(attempt, bool) or not isinstance(attempt, int) or not 1 <= attempt <= MAX_LATER_CHAIN:
            raise BotError(f"attempt={attempt!r}: a reminder is the 1st to the {MAX_LATER_CHAIN}th of its chain.")
        given = _plain(blocked)
        if given is not None and given not in {member.value for member in Blocked}:
            raise BotError(f"blocked={blocked!r}: Blocked.WINDOW_CLOSED, Blocked.HANDED_OVER, or None.")
        if not isinstance(can_reply, bool):
            raise BotError(f"can_reply is True or False (got {can_reply!r}).")
        if given is not None and can_reply:
            can_reply = False                    # a reminder that is blocked cannot reply: blocked says why
        if not can_reply and given is None:
            given = Blocked.WINDOW_CLOSED.value
        late = late if isinstance(late, timedelta) else timedelta(seconds=late)
        quoted = None if origin is None else _quote_id(origin)
        where = _test_channel(channel, "test_due")
        subject = Due(data=plain, attempt=attempt, task=task, can_reply=can_reply,
                      blocked=Blocked(given) if given is not None else None,
                      reply_window=timedelta(seconds=24 * 3600 - 15 * 60) if can_reply else timedelta(0), late=late,
                      origin=Quoted(quoted) if quoted else None, sender=sender, name=name, country=country,
                      language=self._language, channel=where, call_id=call if where is Channel.CALL else None, key=named,
                      retry=retry)
        return self._due(_showing(subject, can_show, "test_due"), self._local(state, secrets, now, technas, settings=settings, profile=profile,
                                              window=given != Blocked.WINDOW_CLOSED.value, channel=where))

    def test_limit(self, text: str = "", *, choice: Optional[str] = None, per: Period = Period.DAY,
                   count: Optional[int] = None, first: bool = True, state: Optional[Mapping[str, Any]] = None,
                   sender: str = "22890000000", name: str = "Test", secrets: Optional[Mapping[str, str]] = None,
                   now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                   profile: Optional[Mapping[str, Any]] = None) -> LimitTurn:
        """Play a message past the limit of ``per`` (declared with ``bot.limits``), here. Returns a ``LimitTurn``.

            turn = bot.test_limit("encore une question")
            assert turn.reply.offered[0].id == "pack"
            paid = bot.test_limit(choice="pack", first=False, state=turn.state)
            assert bot.test_message("merci", state=paid.state).reply      # after ctx.limits.grant(…) on Technas

        ``count``: the messages counted in the period (the limit by default); ``first``: the first refusal of the
        period. The value of the limit follows ``settings`` (``messages_per_day``…), as on Technas.
        """
        limit = next((l for l in self._limits if l.per is Period(per)), None)
        if limit is None:
            raise BotError(f"test_limit(per={per!r}): the bot declares no limit for that period (bot.limits(PerUser(…))).")
        context = self._local(state, secrets, now, technas, settings=settings, profile=profile, person=sender)
        value = context.settings.get(limit.setting, limit.messages) if limit.setting else limit.messages
        moment = now if now is not None else time.time()
        days = 1 if limit.per is Period.DAY else 31
        hit = PersonLimitReached(value=int(value), period=limit.per, count=int(value) if count is None else count,
                                 resets_at=datetime.fromtimestamp(moment + days * 86400, _utc_holder.utc), first=first,
                                 message=self._played(text, None, choice, sender, name, None, TEST_MESSAGE_ID, None,
                                                      None, Channel.WHATSAPP))
        return self._limit_reached(hit, context)

    def _call_limit(self, method: str, calls: bool, call_minutes: bool, per: Period, scope: Any) -> Union[PerUser, PerBot]:
        """The limit of calls a test plays: the one named, or the first one declared."""
        if calls and call_minutes:
            raise BotError(f"{method}(calls=True) or {method}(call_minutes=True): one measure.")
        if not isinstance(scope, LimitScope):
            raise BotError(f"{method}(scope=…) is LimitScope.USER or LimitScope.BOT (got {scope!r}).")
        found = [l for l in self._call_limits if l.per is Period(per) and l.scope is scope
                 and (not calls or l.calls is not None) and (not call_minutes or l.call_minutes is not None)]
        if not found:
            raise BotError(f"{method}: the bot declares no such limit of calls for Period.{Period(per).name} and "
                           f"LimitScope.{scope.name} (it declares {list(self._call_limits) or 'none'}): "
                           "bot.limits(PerUser(calls=3, per=Period.DAY)).")
        return found[0]

    def test_call_limit(self, *, calls: bool = False, call_minutes: bool = False, per: Period = Period.DAY,
                        scope: "LimitScope" = LimitScope.USER, count: Optional[int] = None, first: bool = True,
                        window: bool = True, state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000",
                        call: str = "essai", secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                        technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                        profile: Optional[Mapping[str, Any]] = None) -> LimitTurn:
        """Play a call REFUSED by a limit of calls (declared with ``bot.limits``), here. Returns a ``LimitTurn``.

            bot.limits(PerUser(calls=3, per=Period.DAY))
            turn = bot.test_call_limit()                       # the 4th call of the day: not taken
            assert turn.sent and "tomorrow" in turn.reply.texts[0]
            closed = bot.test_call_limit(window=False)         # 24 hours over: nothing is written
            assert not closed.sent

        ``calls=True`` / ``call_minutes=True``, ``per`` and ``scope`` (``LimitScope.BOT`` for a ``PerBot``) choose
        the limit; without them, the first one declared for the day and per person. ``count``: what was counted
        (the limit by default). No call is placed and no voice speaks: only YOUR ``@bot.on_limit`` runs.
        ``window=False``: the 24 hours of WhatsApp are over, so what it returns is not sent (a call does not open them).
        """
        limit = self._call_limit("test_call_limit", calls, call_minutes, per, scope)
        value = limit.calls if limit.calls is not None else limit.call_minutes
        context = self._local(state, secrets, now, technas, settings=settings, profile=profile, person=sender,
                              window=window)
        moment = now if now is not None else time.time()
        days = 1 if limit.per is Period.DAY else 31
        hit = PersonLimitReached(value=int(value), period=limit.per, count=int(value) if count is None else count,
                                 resets_at=datetime.fromtimestamp(moment + days * 86400, _utc_holder.utc), first=first,
                                 message=Message(sender=sender, channel=Channel.CALL), channel=Channel.CALL,
                                 scope=limit.scope, calls=limit.calls, call_minutes=limit.call_minutes, call_id=call)
        turn = self._limit_reached(hit, context)
        return turn if window else LimitTurn(turn.reply, False, turn.state, turn.logs, turn.wire, turn.granted, turn.profile)

    def test_limit_near(self, percent: Optional[int] = None, *, calls: bool = False, call_minutes: bool = False,
                        per: Period = Period.DAY, scope: "LimitScope" = LimitScope.USER,
                        state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000", call: str = "essai",
                        secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None, technas: Any = None,
                        settings: Optional[Mapping[str, Any]] = None,
                        profile: Optional[Mapping[str, Any]] = None) -> LimitNearTurn:
        """Play an alert before a limit of calls (``call_alerts``), here. Returns a ``LimitNearTurn``.

            bot.limits(PerUser(call_minutes=60, per=Period.MONTH), call_alerts=[LimitAlert.percent(80)])
            turn = bot.test_limit_near(per=Period.MONTH)       # 80 % of the 60 minutes: 48 used, 12 left
            assert "12 minutes left" in turn.logs[0]

        ``percent``: one of the alerts declared (the first one by default). The limit is chosen as in
        ``test_call_limit``. ``used`` is the first count that crosses the alert, as on Technas.
        """
        alerts = (self._call_wire or {}).get("alertes") or []
        if not alerts:
            raise BotError("test_limit_near: the bot declares no alert (bot.limits(…, call_alerts=[LimitAlert.percent(80)])).")
        crossed = alerts[0] if percent is None else percent
        if crossed not in alerts:
            raise BotError(f"test_limit_near(percent={percent!r}): the bot declares the alerts {alerts}.")
        limit = self._call_limit("test_limit_near", calls, call_minutes, per, scope)
        value = int(limit.calls if limit.calls is not None else limit.call_minutes)
        used = min(value, -(-value * crossed // 100))                # the first count at or past the alert
        moment = now if now is not None else time.time()
        days = 1 if limit.per is Period.DAY else 31
        near = LimitNear(limit=value, percent=crossed, used=used, remaining=value - used,
                         resets_at=datetime.fromtimestamp(moment + days * 86400, _utc_holder.utc), channel=Channel.CALL,
                         scope=limit.scope, period=limit.per, calls=limit.calls, call_minutes=limit.call_minutes,
                         sender=sender, call_id=call)
        return self._limit_near(near, self._local(state, secrets, now, technas, settings=settings, profile=profile,
                                                  person=sender))

    def test_callback(self, body: Any = None, *, data: Any = None, expired: bool = False, attempt: int = 1,
                      can_reply: bool = True, blocked: Union[Blocked, str, None] = None,
                      state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000", name: str = "Test",
                      country: Optional[str] = None, origin: Union[Message, Quoted, str, None] = TEST_MESSAGE_ID,
                      secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                      task: str = "essai", channel: Union[Channel, str] = Channel.WHATSAPP, call: str = "essai",
                      key: Union[str, Enum, None] = None, retry: int = 0,
                      can_show: bool = False) -> CallbackTurn:
        """Play a return address called by your server (or expired), here, without a server. Returns a ``CallbackTurn``.

            turn = bot.test_message("document")                              # the handler asks ctx.callback(…)
            job = turn.callbacks[0]                                           # job.url, job.data, job.key
            done = bot.test_callback({"link": "https://example.com/d.pdf"}, data=job.data, state=turn.state)
            assert done.sent and "d.pdf" in done.reply.texts[0]
            late = bot.test_callback(data=job.data, expired=True)            # nobody called in time
            kept = bot.test_callback({"link": "…"}, data=job.data, can_reply=False)   # 24 hours over: nothing sent

        ``body``: what your server sends, plain JSON of 16 KB at most (``None`` for an empty body). ``data``:
        what ``ctx.callback(data=…)`` gave, ``key`` what ``ctx.callback(key=…)`` gave (``result.key``), ``retry``
        0, or 1 and 2 as Technas plays it again after a failure (``result.retry``).
        ``expired=True`` plays an address nobody called: no ``body``. A signed address plays the same: Technas
        checks the signature before your code runs (``callback_signature`` computes it for your server).
        ``can_reply=False`` plays it as WhatsApp's 24 hours over (``blocked``: ``Blocked.WINDOW_CLOSED`` by default,
        or ``Blocked.HANDED_OVER``): the handler runs, nothing is sent, ``.state`` is kept. ``channel=Channel.CALL``
        plays it while the person is still on the call that asked it: ``.say`` is what the voice says.
        """
        if not isinstance(expired, bool):
            raise BotError(f"expired is True or False (got {expired!r}).")
        if expired and body is not None:
            raise BotError("expired=True plays an address nobody called: it has no body. Give body=None.")
        sent = _callback_body(body)
        plain = _callback_data(data, "test_callback(data=…)")
        named = _key(key, "test_callback(key=…)")
        _retry(retry, "test_callback")
        if isinstance(attempt, bool) or not isinstance(attempt, int) or not 1 <= attempt <= MAX_LATER_CHAIN:
            raise BotError(f"attempt={attempt!r}: a return address is the 1st to the {MAX_LATER_CHAIN}th of its chain.")
        given = _plain(blocked)
        if given is not None and given not in {member.value for member in Blocked}:
            raise BotError(f"blocked={blocked!r}: Blocked.WINDOW_CLOSED, Blocked.HANDED_OVER, or None.")
        if not isinstance(can_reply, bool):
            raise BotError(f"can_reply is True or False (got {can_reply!r}).")
        if given is not None and can_reply:
            can_reply = False                    # an address that is blocked cannot reply: blocked says why
        if not can_reply and given is None:
            given = Blocked.WINDOW_CLOSED.value
        quoted = None if origin is None else _quote_id(origin)
        where = _test_channel(channel, "test_callback")
        moment = datetime.fromtimestamp(now if now is not None else time.time(), _utc_holder.utc)
        subject = CallbackResult(data=plain, body=sent, expired=expired, expires=moment, received=None if expired else moment,
                                 attempt=attempt, task=task, can_reply=can_reply,
                                 blocked=Blocked(given) if given is not None else None,
                                 reply_window=timedelta(seconds=24 * 3600 - 15 * 60) if can_reply else timedelta(0),
                                 origin=Quoted(quoted) if quoted else None, sender=sender, name=name, country=country,
                                 language=self._language, channel=where, call_id=call if where is Channel.CALL else None,
                                 key=named, retry=retry)
        return self._returned(_showing(subject, can_show, "test_callback"), self._local(state, secrets, now, technas, settings=settings, profile=profile,
                                                   window=given != Blocked.WINDOW_CLOSED.value, channel=where))

    def test_status(self, kind: Union[StatusKind, str] = StatusKind.READ, *, key: Union[str, Enum, None] = None,
                    at: Union[datetime, float, None] = None, sent_at: Union[datetime, float, None] = None,
                    message_id: str = "wamid.test", error_code: Optional[int] = None, error_title: Optional[str] = None,
                    state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000",
                    country: Optional[str] = None, secrets: Optional[Mapping[str, str]] = None,
                    now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None) -> StatusTurn:
        """Play a status of a tracked message, here: what ``@bot.on_status`` receives. Returns a ``StatusTurn``.

            asked = bot.test_message("go", now=MONDAY_NOON)                       # .track("q1") in the reply
            seen = bot.test_status(StatusKind.READ, key="q1", at=MONDAY_NOON + 20, state=asked.state)
            answer = bot.test_message("b", state=seen.state, now=MONDAY_NOON + 32)   # 12 s after it was read

        ``kind``: a ``StatusKind`` the bot receives (raises when ``@bot.on_status(…)`` does not name it: Technas
        would not call it). ``at`` and ``sent_at``: a ``datetime`` or an epoch (default: ``now``). ``error_code`` and
        ``error_title``: for ``StatusKind.FAILED``.
        """
        plain = _plain(kind)
        if plain not in {member.value for member in StatusKind}:
            raise BotError(f"test_status({kind!r}): StatusKind.SENT, DELIVERED, READ or FAILED.")
        kind = StatusKind(plain)
        if self._on_status is not None and self._status_kinds and kind not in self._status_kinds:
            raise BotError(f"The bot receives {', '.join(map(repr, self._status_kinds))} only "
                           f"(@bot.on_status(…)): Technas would not call it for {kind!r}.")
        if (error_code is not None or error_title is not None) and kind is not StatusKind.FAILED:
            raise BotError("error_code and error_title come with StatusKind.FAILED only.")
        moment = now if now is not None else time.time()

        def when(value: Union[datetime, float, None]) -> Optional[datetime]:
            if value is None:
                return datetime.fromtimestamp(moment, _utc_holder.utc)
            if isinstance(value, datetime):
                if value.tzinfo is None:
                    raise BotError("at and sent_at are aware datetimes (with a time zone), or epochs.")
                return value
            return datetime.fromtimestamp(float(value), _utc_holder.utc)
        subject = Status(kind=kind, key=_key(key, "test_status(key=…)"), message_id=message_id, at=when(at),
                         sent_at=when(sent_at), error_code=error_code, error_title=error_title, sender=sender,
                         country=country, language=self._language)
        return self._status(subject, self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_channel_connected(self, channel: Union[Channel, str] = Channel.INSTAGRAM, *,
                               account_id: str = "17841400000000001", account_name: str = "salon.awa",
                               reference: Optional[str] = None,
                               state: Optional[Mapping[str, Any]] = None, secrets: Optional[Mapping[str, str]] = None,
                               now: Optional[float] = None, technas: Any = None,
                               settings: Optional[Mapping[str, Any]] = None) -> ChannelConnectedTurn:
        """Play an account that was just connected with a link, here: what ``@bot.on_channel_connected`` receives.
        Returns a ``ChannelConnectedTurn``.

            turn = bot.test_channel_connected(Channel.MESSENGER, account_id="100000000000001", account_name="Salon Awa")
            assert turn.wire == {}                             # nothing is sent to anyone

        ``channel``: ``Channel.WHATSAPP``, ``Channel.INSTAGRAM`` or ``Channel.MESSENGER``, one the bot declares (``Bot(…, channels=[…])``).
        ``reference``: the one given to the link (``t.functions.channels.link(…, reference=…)``).
        """
        where = _plain(channel)
        if reference is not None and not _is_reference(reference):
            raise BotError(f"test_channel_connected(reference=…) is {REFERENCE_RULE} (got {reference!r}).")
        if where not in (Channel.WHATSAPP.value, Channel.INSTAGRAM.value, Channel.MESSENGER.value):
            raise BotError(f"test_channel_connected({channel!r}): Channel.WHATSAPP, Channel.INSTAGRAM or "
                           "Channel.MESSENGER. Only a WhatsApp number, an Instagram account or a Facebook page is connected with a link.")
        if where not in [c.value for c in self._channels]:
            raise BotError(f"The bot {self._name!r} does not answer on {where.capitalize()}: declare it, "
                           f"Bot(…, channels=[Channel.WHATSAPP, Channel.{where.upper()}]).")
        if not isinstance(account_id, str) or not account_id.strip():
            raise BotError("account_id is the id Meta gives the account or the page, e.g. \"17841400000000001\".")
        subject = ChannelConnected(channel=Channel(where), account_id=account_id, account_name=str(account_name),
                                   reference=reference)
        return self._channel_connected(subject, self._local(state, secrets, now, technas, settings=settings))

    def test_tool(self, name: str, arguments: Optional[Mapping[str, Any]] = None, /, *,
                  secrets: Optional[Mapping[str, str]] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None, **named: Any) -> ToolResult:
        """Call one tool as the AI would, here: ``bot.test_tool("etat_commande", numero="42")``.

        A wrong or missing argument raises ``ToolError``. For a parameter named ``secrets`` or
        ``technas``, give the arguments as a dict: ``bot.test_tool("my_tool", {"secrets": "…"})``.
        """
        context = Context.local(self._name, secrets=secrets, timeout=float(self._timeout), timezone=self._timezone,
                                sdk=self._sdk, technas=technas,
                                settings=_setting_values(self._settings, settings, strict=True), profile=profile,
                                db=self.test_db._for("22890000000"), files=self.test_files, identity=self.test_identity)
        context._model = self._model
        result = self._call(name, {**dict(arguments or {}), **named}, context, strict=True)
        _weigh(result.to_wire(), ToolError)
        return result

    def _local(self, state: Optional[Mapping[str, Any]], secrets: Optional[Mapping[str, str]], now: Optional[float],
               technas: Any, window: bool = True, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
               person: str = "22890000000", channel: Any = None) -> Context:
        """``window``: the 24 hours of WhatsApp are open (as after a message the person just wrote), or over.
        ``channel``: where the turn is played; a message can be replaced on Technas Chat only (``ctx.can_update``)."""
        moment = now if now is not None else time.time()
        context = Context.local(self._name, secrets=secrets, timeout=float(self._timeout), state=state,
                                timezone=self._timezone, now=now, sdk=self._sdk, technas=technas,
                                reply_window_until=moment + _WINDOW_SECONDS if window else None,
                                settings=_setting_values(self._settings, settings, strict=True), profile=profile,
                                db=self.test_db._for(str(person)), files=self.test_files, identity=self.test_identity)
        context._user = User.from_event({"from": str(person)})    # ctx.user, as Technas gives it
        context._model = self._model
        context._credits_declared = self._credits_declared
        context._account = AccountLink(None, self._links_accounts)
        context._sales_declared, context._sales_language = self._sales(), self._language
        context._sales_test = True
        context._sales_stars = context._sales_chat = "open"     # a local trial costs nothing: no switch is needed
        context._can_update = _plain(channel) == Channel.TECHNAS_CHAT.value
        return context

    def test_paid(self, product: Any, *, data: Optional[Mapping[str, Any]] = None, id: str = "sale-test",
                  state: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                  sender: str = "telegram-7000000001", secrets: Optional[Mapping[str, str]] = None,
                  now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                  refunded: bool = False) -> DueTurn:
        """Play a payment in Telegram Stars, here, without money: what ``@bot.on_paid`` answers. Returns a ``DueTurn``.
        With ``sender="tc-…"`` (a ``message.sender`` of Technas Chat): a payment in money, in Technas Chat.

            asked = bot.test_message("buy", channel=Channel.TELEGRAM)
            paid = bot.test_paid(asked.reply.payment, state=asked.state)        # or bot.test_paid("exam", data={…})
            again = bot.test_paid("exam", profile=paid.profile)                 # the same payment (same id): no effect
            back = bot.test_refunded("exam", profile=paid.profile)
        """
        from .sales import Sale, SalesError
        if isinstance(product, Payment):
            product, data = product.product, product.data if data is None else data
        sales = self._sales()
        found = sales.get(product) if sales is not None else None
        in_chat = _channel_of(sender) == Channel.TECHNAS_CHAT.value
        if found is None or not (found.in_money if in_chat else found.stars is not None):
            raise SalesError(f"test_paid({product!r}): a product of bot.sell with a price in {'cfa or eur' if in_chat else 'Stars'} "
                             "(or the id of a pack).")
        amount, currency = (str(found.stars), "XTR") if not in_chat else (
            (str(found.cfa), "XOF") if found.cfa is not None else (f"{found.eur:.2f}", "EUR"))
        moment = datetime.fromtimestamp(now if now is not None else time.time(), tz=_utc_holder.utc)
        sale = Sale(id=id, product=found.id, title=found.name, stars=0 if in_chat else found.stars or 0, amount=amount, currency=currency, data=dict(data or {}), paid_at=moment,
                    refunded_at=moment if refunded else None, charge_id="test", test=True, sender=sender)
        return self._sold(_EVENT_REFUNDED if refunded else _EVENT_PAID, sale,
                          self._local(state, secrets, now, technas, settings=settings, profile=profile, person=sender))

    def test_refunded(self, product: Any, **options: Any) -> DueTurn:
        """Play a payment given back: what ``@bot.on_refunded`` answers. Same options as ``test_paid``."""
        return self.test_paid(product, refunded=True, **options)

    @property
    def test_identity(self) -> "MemoryIdentity":
        """What ``ctx.identity`` answers in the turns you play here (in memory): nobody is verified until you say
        so. ``bot.test_identity.verify("KPODAR Akossiwa")``, ``.review()``, ``.reject()``, ``.withdraw()``;
        ``.started`` lists the names declared; ``.closed = True`` behaves as an account not opened."""
        found = self.__dict__.get("_test_identity")
        if found is None:
            from .identity import MemoryIdentity
            found = self.__dict__["_test_identity"] = MemoryIdentity()
        return found

    @property
    def test_files(self) -> "MemoryFiles":
        """What the turns you play here keep with ``ctx.media.put`` (in memory): ``bot.test_files.stored`` lists
        the links, ``bot.test_files.data_of(link)`` gives the bytes, ``bot.test_files.clear()`` empties it."""
        found = self.__dict__.get("_test_files")
        if found is None:
            from .files import MemoryFiles
            found = self.__dict__["_test_files"] = MemoryFiles()
        return found

    @property
    def test_db(self) -> "MemoryDatabase":
        """The database the turns you play here share (``ctx.db``), in memory: read what a turn wrote with
        ``bot.test_db.collection("sessions").find()``, empty it with ``bot.test_db.clear()``."""
        found = self.__dict__.get("_test_db")
        if found is None:
            from .db import MemoryDatabase
            found = self.__dict__["_test_db"] = MemoryDatabase()
        return found

    def test_call_start(self, *, sender: str = "22890000000", state: Optional[Mapping[str, Any]] = None,
                        country: Optional[str] = None, call: str = "essai", secrets: Optional[Mapping[str, str]] = None,
                        now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                        channel: Union[Channel, str] = Channel.WHATSAPP,
                        stream: Optional[CallStream] = None, can_show: bool = False) -> Spoken:
        """Play the start of a call, here: ``bot.test_call_start().say.sentence`` is the greeting.

        Returns a ``Spoken``: ``.say``, ``.state``, ``.logs``. No call is placed, nothing is heard.
        ``channel=Channel.PHONE`` plays a call on a real phone number (``call.channel``); the same on
        ``test_call_speech``, ``test_call_keys`` and ``test_call_end``.

        A bot with ``bot.call_stream(…)`` receives ``call.stream``: an address on example.com that nothing serves,
        unless you give ``stream=CallStream(url, secret, audio=True)`` (the one of ``technas.stream.replay(…)``,
        to read a real stream on this machine).

        ``can_show=True`` plays a call that can show an image (``spoken.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        if stream is not None and not isinstance(stream, CallStream):
            raise BotError("bot.test_call_start(stream=…): a CallStream, e.g. CallStream(played.url, played.secret, "
                           f"audio=True), received {stream!r}.")
        if stream is not None and self._stream is None:
            raise BotError(f"The bot {self._name!r} declares no stream: Technas would offer none. Add "
                           "bot.call_stream(audio=True).")
        if stream is None and self._stream is not None:
            stream = CallStream.from_event(_local_stream(self._stream))
        subject = CallStart(id=call, sender=sender, country=country, language=self._language,
                            channel=_test_call_channel(channel, "test_call_start"), stream=stream)
        return self._speak(_CALL_START, _showing(subject, can_show, "test_call_start"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_speech(self, text: str, *, turn: int = 1, elapsed: int = 0, sender: str = "22890000000",
                         state: Optional[Mapping[str, Any]] = None, country: Optional[str] = None, call: str = "essai",
                         secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                         technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                         channel: Union[Channel, str] = Channel.WHATSAPP, can_show: bool = False) -> Spoken:
        """Play one thing the caller says, here. Returns a ``Spoken``: ``.say``, ``.state``, ``.logs``.

            spoken = bot.test_call_speech("au revoir")
            assert spoken.say.hangs_up and spoken.say.sentence == "Merci, à bientôt."
            spoken = bot.test_call_speech("ma commande", turn=2, state=spoken.state)     # the next turn

        ``can_show=True`` plays a call that can show an image (``spoken.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        subject = CallTurn(text=text, id=call, turn=turn, elapsed=elapsed, sender=sender, country=country,
                           language=self._language, channel=_test_call_channel(channel, "test_call_speech"))
        return self._speak(_CALL_SPEECH, _showing(subject, can_show, "test_call_speech"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_keys(self, keys: str, *, end: Union[KeysEnd, str] = KeysEnd.TERMINATOR, turn: int = 1, elapsed: int = 0,
                       sender: str = "22890000000", state: Optional[Mapping[str, Any]] = None,
                       country: Optional[str] = None, call: str = "essai", secrets: Optional[Mapping[str, str]] = None,
                       now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                       spoken: bool = False, silent: bool = False,
                       channel: Union[Channel, str] = Channel.WHATSAPP, can_show: bool = False) -> Spoken:
        """Play keys the caller types on the keypad, here. Returns a ``Spoken``: ``.say``, ``.state``, ``.logs``.

            spoken = bot.test_call_keys("1234")                         # typed 1234, then #
            spoken = bot.test_call_keys("1", end=KeysEnd.TIMEOUT)       # typed 1, then nothing for 3 seconds
            spoken = bot.test_call_keys("3", end=KeysEnd.MAX, spoken=True)   # SAID the choice 3 of a Menu
            spoken = bot.test_call_keys("1", end=KeysEnd.MAX, silent=True)   # nobody answered: its default choice

        ``keys``: the keys among ``0-9`` and ``*``, 32 at most, without the ``#`` that ends the entry
        (``""`` is a ``#`` alone). ``end``: ``KeysEnd.TERMINATOR`` (the default), ``KeysEnd.TIMEOUT`` or ``KeysEnd.MAX``.

        ``can_show=True`` plays a call that can show an image (``spoken.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        if not isinstance(keys, str) or not _KEYS_RE.fullmatch(keys) or "#" in keys:
            raise BotError(f"keys={keys!r}: the keys typed, among 0-9 and *, without the # that ends the entry, e.g. "
                           "bot.test_call_keys(\"1234\"). A # alone: bot.test_call_keys(\"\").")
        if len(keys) > MAX_KEYS:
            raise BotError(f"keys has {len(keys)} keys: an entry holds {MAX_KEYS} at most, then ends with KeysEnd.MAX.")
        given = _plain(end)
        if given not in {member.value for member in KeysEnd}:
            raise BotError(f"end={end!r}: an entry ends with KeysEnd.TERMINATOR (#), KeysEnd.TIMEOUT or KeysEnd.MAX.")
        if not isinstance(spoken, bool) or (spoken and len(keys) != 1):
            raise BotError("spoken=True plays a choice of a Menu the caller SAID: one key, e.g. "
                           "bot.test_call_keys(\"3\", end=KeysEnd.MAX, spoken=True).")
        if not isinstance(silent, bool) or (silent and (len(keys) != 1 or spoken)):
            raise BotError("silent=True plays the default choice of a Menu nobody answered: one key, e.g. "
                           "bot.test_call_keys(\"1\", end=KeysEnd.MAX, silent=True).")
        subject = CallKeys(keys=keys, end=KeysEnd(given), id=call, turn=turn, elapsed=elapsed, sender=sender,
                           country=country, language=self._language, spoken=spoken, silent=silent,
                           channel=_test_call_channel(channel, "test_call_keys"))
        return self._speak(_CALL_KEYS, _showing(subject, can_show, "test_call_keys"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_video(self, image: Any, *, at: float = 0.0, width: Optional[int] = None, height: Optional[int] = None,
                        turn: int = 1, elapsed: Optional[int] = None, sender: str = "22890000000",
                        state: Optional[Mapping[str, Any]] = None, country: Optional[str] = None, call: str = "essai",
                        secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None, technas: Any = None,
                        settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Watched:
        """Play one image of the camera of the caller, here. Returns a ``Watched``: ``.say``, ``.state``, ``.logs``.

            watched = bot.test_call_video(Path("face.jpg").read_bytes())       # the bytes of a JPEG
            assert watched.say is None                                         # the bot looked, and said nothing
            watched = bot.test_call_video("empty_chair.jpg", at=42.5)          # or the path of a JPEG of this machine
            assert watched.say.sentence == "Merci de regarder votre écran pendant le test."

        ``image``: the bytes of a JPEG, or the path of one. ``at``: seconds since the call started (``image.at``).
        ``width`` and ``height``: read in the file unless you give them. No call is placed and no camera is opened.

        ``can_show=True`` plays a call that can show an image (``watched.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        subject = _frame(image, at=at, width=width, height=height, turn=turn, elapsed=elapsed, sender=sender,
                         country=country, call=call, language=self._language, refuse=BotError,
                         example="bot.test_call_video(Path(\"face.jpg\").read_bytes())")
        return self._watch(_CALL_VIDEO, _showing(subject, can_show, "test_call_video"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_camera(self, on: bool, *, at: float = 0.0, turn: int = 1, elapsed: Optional[int] = None,
                         sender: str = "22890000000", state: Optional[Mapping[str, Any]] = None,
                         country: Optional[str] = None, call: str = "essai", secrets: Optional[Mapping[str, str]] = None,
                         now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                         profile: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Watched:
        """Play the caller turning the camera off, or back on, here. Returns a ``Watched``: ``.say``, ``.state``, ``.logs``.

            watched = bot.test_call_camera(on=False, at=42.5)                  # the caller turned the camera off
            assert watched.say.sentence == "Merci de rallumer votre caméra pour continuer le test."
            assert bot.test_call_camera(on=True).say is None                   # back on: the bot says nothing

        ``on``: ``True`` for a camera turned back on, ``False`` for one turned off (``camera.on``). ``at``: seconds
        since the call started (``camera.at``). No call is placed and no camera is opened.

        ``can_show=True`` plays a call that can show an image (``watched.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        subject = _camera_change(on, at=at, turn=turn, elapsed=elapsed, sender=sender, country=country, call=call,
                                 language=self._language, refuse=BotError, example="bot.test_call_camera(on=False)")
        return self._watch(_CALL_CAMERA, _showing(subject, can_show, "test_call_camera"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_microphone(self, on: bool, *, at: float = 0.0, turn: int = 1, elapsed: Optional[int] = None,
                         sender: str = "22890000000", state: Optional[Mapping[str, Any]] = None,
                         country: Optional[str] = None, call: str = "essai", secrets: Optional[Mapping[str, str]] = None,
                         now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                         profile: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Watched:
        """Play the caller muting the microphone, or opening it again, here. Returns a ``Watched``: ``.say``, ``.state``, ``.logs``.

            watched = bot.test_call_microphone(on=False, at=42.5)                  # the caller muted the microphone
            assert watched.say.sentence == "Je ne vous entends plus : rouvrez votre micro quand vous voulez."
            assert bot.test_call_microphone(on=True).say is None                   # open again: the bot says nothing

        ``on``: ``True`` for a microphone opened again, ``False`` for one muted (``microphone.on``). ``at``: seconds
        since the call started (``microphone.at``). No call is placed and no microphone is opened.

        ``can_show=True`` plays a call that can show an image (``watched.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        subject = _microphone_change(on, at=at, turn=turn, elapsed=elapsed, sender=sender, country=country, call=call,
                                 language=self._language, refuse=BotError, example="bot.test_call_microphone(on=False)")
        return self._watch(_CALL_MICROPHONE, _showing(subject, can_show, "test_call_microphone"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_stream(self, state: Union[CallStreamState, str], *, reason: Union[CallStreamEnd, str, None] = None,
                         duration: Optional[int] = None, resumed: bool = False, turn: int = 1, elapsed: int = 0,
                         sender: str = "22890000000", memory: Optional[Mapping[str, Any]] = None,
                         country: Optional[str] = None, call: str = "essai", secrets: Optional[Mapping[str, str]] = None,
                         now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                         profile: Optional[Mapping[str, Any]] = None) -> Watched:
        """Play a change of the live stream of a call, here. Returns a ``Watched``: ``.say``, ``.state``, ``.closes_stream``.

            watched = bot.test_call_stream(CallStreamState.STOPPED, duration=12)      # a person stopped it
            assert watched.say.sentence == "D'accord, je continue sans transmettre l'appel."
            assert bot.test_call_stream(CallStreamState.REFUSED).closes_stream        # the bot ended the stream

        ``memory``: the memory of the conversation (``ctx.state``), named ``state`` in the other ``test_…``. No call is
        placed, nothing is sent out.
        """
        subject = _stream_change(state, reason=reason, duration=duration, resumed=resumed, turn=turn, elapsed=elapsed,
                                 sender=sender, country=country, call=call, language=self._language, refuse=BotError)
        return self._watch(_CALL_STREAM_STATE, subject, self._local(memory, secrets, now, technas, settings=settings, profile=profile))

    def test_call_interrupted(self, *, at: float = 0.0, turn: int = 1, elapsed: Optional[int] = None,
                              sender: str = "22890000000", state: Optional[Mapping[str, Any]] = None,
                              country: Optional[str] = None, call: str = "essai", secrets: Optional[Mapping[str, str]] = None,
                              now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None,
                              profile: Optional[Mapping[str, Any]] = None, can_show: bool = False) -> Watched:
        """Play the caller cutting the assistant off, here. Returns a ``Watched``: ``.say``, ``.state``, ``.logs``.

            watched = bot.test_call_interrupted(at=42.5)                    # the caller spoke over the assistant
            assert watched.say is None and watched.state == {"cut_off": 1}

        ``at``: seconds since the call started (``interrupted.at``). No call is placed and nobody is cut off.

        ``can_show=True`` plays a call that can show an image (``watched.say.shown`` is what the bot
        shows): a video call on Technas Chat, for a bot with ``bot.call_show()``.
        """
        subject = _interruption(at=at, turn=turn, elapsed=elapsed, sender=sender, country=country, call=call,
                                language=self._language, refuse=BotError)
        return self._watch(_CALL_INTERRUPTED, _showing(subject, can_show, "test_call_interrupted"), self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_call_end(self, *, reason: str = "hangup", duration: int = 0, turns: int = 0, transcript: Iterable[Any] = (),
                      sender: str = "22890000000", state: Optional[Mapping[str, Any]] = None, call: str = "essai",
                      secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                      technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                      channel: Union[Channel, str] = Channel.WHATSAPP) -> AfterCall:
        """Play the end of a call, here. Returns an ``AfterCall``: ``.reply`` (or ``None``), ``.state``, ``.logs``.

            after = bot.test_call_end(reason="silence", duration=95, transcript=[("caller", "Allô ?"), ("bot", "Bonjour.")])

        ``reason``: ``"hangup"``, ``"silence"``, ``"bot"``, ``"handoff"``, ``"limit"`` or ``"error"``.
        ``transcript``: ``Line("caller", "…")`` objects, or ``("caller", "…")`` pairs.
        """
        if reason not in CALL_REASONS:
            raise BotError(f"reason={reason!r}: a call ends with one of {', '.join(CALL_REASONS)}.")
        lines = []
        for line in transcript:
            if isinstance(line, Mapping):
                line = (line.get("who"), line.get("text"))
            if not isinstance(line, Line):
                if not isinstance(line, (tuple, list)) or len(line) != 2:
                    raise BotError("transcript is a list of Line(\"caller\", \"…\") or (\"caller\", \"…\") pairs.")
                line = Line(str(line[0]), str(line[1]))
            if line.who not in ("caller", "bot"):
                raise BotError(f"In a transcript, who is \"caller\" or \"bot\" (got {line.who!r}).")
            lines.append(line)
        subject = CallEnd(id=call, reason=reason, duration=duration, turns=turns, transcript=tuple(lines), sender=sender,
                          channel=_test_call_channel(channel, "test_call_end"))
        return self._after_call(subject, self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_before_reply(self, text: str, *, state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000",
                          name: str = "Test", country: Optional[str] = None,
                          secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                          technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None) -> Hooked:
        """Play a message that is about to reach the Technas AI, here. Returns a ``Hooked``.

            assert bot.test_before_reply("horaires").reply.texts == ("Ouvert de 8 h à 18 h.",)
            assert bot.test_before_reply("autre chose").passed          # the AI answers

        No model is called.
        """
        message = Message(text=text, sender=sender, name=name, country=country, language=self._language)
        return self._hooked(_AI_BEFORE, message, self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_tool_call(self, tool: str, arguments: Optional[Mapping[str, Any]] = None, /, *, question: str = "",
                       state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000",
                       secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None, technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None,
                       **named: Any) -> Guarded:
        """Play a tool call the Technas AI is about to make, here: ``bot.test_tool_call("rembourser", montant=150)``.

        Returns a ``Guarded``: ``.decision`` (``.allowed``, ``.denied`` with ``.reason``, ``.replaced`` with
        ``.arguments``), ``.state``, ``.logs``. The tool itself is NOT run. ``question``: what the person
        asked. For an argument named like an option (``question``, ``state``…), give the arguments as a
        dict: ``bot.test_tool_call("my_tool", {"state": "…"})``.
        """
        if not isinstance(tool, str) or not tool.strip():
            raise BotError("Name the tool the AI calls: bot.test_tool_call(\"rembourser\", montant=150).")
        subject = ToolCall(tool=tool, arguments={**dict(arguments or {}), **named}, text=question, sender=sender)
        return self._guarded(subject, self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_after_reply(self, reply: str, *, question: str = "", tools: Iterable[str] = (),
                         state: Optional[Mapping[str, Any]] = None, sender: str = "22890000000",
                         secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                         technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None) -> Hooked:
        """Play an answer the Technas AI is about to send, here. Returns a ``Hooked``.

            hooked = bot.test_after_reply("Votre commande part demain.", question="Où est ma commande ?")
            assert hooked.reply.texts[0].endswith("Boutique Awa")       # or hooked.passed: sent unchanged

        ``tools``: the names of the tools the AI called to answer.
        """
        if isinstance(tools, str):
            raise BotError(f"tools is a list of tool names: write tools=[\"{tools}\"].")
        subject = AiReply(text=reply, question=question, tools=tuple(tools), sender=sender)
        return self._hooked(_AI_AFTER, subject, self._local(state, secrets, now, technas, settings=settings, profile=profile))

    def test_unknown(self, text: str, *, reason: str = "unknown", state: Optional[Mapping[str, Any]] = None,
                     sender: str = "22890000000", name: str = "Test", country: Optional[str] = None,
                     secrets: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                     technas: Any = None, settings: Optional[Mapping[str, Any]] = None, profile: Optional[Mapping[str, Any]] = None) -> Hooked:
        """Play a message the Technas AI does not answer, here. Returns a ``Hooked``.

            hooked = bot.test_unknown("Vous livrez sur Mars ?", reason="unknown")
            assert hooked.reply.hands_off                               # or hooked.passed: the hand-off of Technas

        ``reason``: ``"unknown"``, ``"unavailable"``, ``"no_credits"`` or ``"off"``.
        """
        if reason not in UNKNOWN_REASONS:
            raise BotError(f"reason={reason!r}: the AI does not answer for one of {', '.join(UNKNOWN_REASONS)}.")
        message = Message(text=text, sender=sender, name=name, country=country, language=self._language, reason=reason)
        return self._hooked(_AI_UNKNOWN, message, self._local(state, secrets, now, technas, settings=settings, profile=profile))
