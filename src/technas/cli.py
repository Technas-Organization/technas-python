"""The ``technas`` command: write, try and host the code of your bot from a terminal.

    technas guide                            # everything, offline (--json: the same as data)
    technas init my_bot                      # an example bot (never replaces a file; --more: every case)
    technas run my_bot --message "42"        # play it HERE: no key, no deploy
    technas run my_bot --call-speech "Allô"  # a turn of a voice call, or a step into the AI (--before-reply…)
    technas check my_bot                     # everything deploy verifies, nothing sent
    technas login 4821-7391-0264             # connect this machine: the line is in the Console (Developers › Keys)
    technas deploy my_bot                    # a new version in service
    technas secrets set my_bot CLE_API       # the value is read on standard input, never an argument
    technas settings set my_bot images couleur   # a setting of the bot, changed without deploying
    technas invoke my_bot --message "42"     # run the version in service once, as a person would write to it
    technas logs my_bot -n 20
    technas rollback my_bot
    technas handoffs                         # who the bot handed over to your team
    technas phone                            # the phone numbers your bot answers calls on
    technas handback +22890000001            # the bot answers this person again
    technas init my_api --web                # a JSON API instead of a bot (technas.web)
    technas run my_api --web                 # serve it HERE: http://127.0.0.1:8787
    technas invoke my_api --get /api/tarifs  # one request to the version in service
    technas mcp                              # the same commands for an agent (MCP server on stdio)

The secret is the key kept by ``technas login`` (``~/.technas/credentials.json``, readable by you alone);
``TECHNAS_SECRET`` wins when it is set (a CI, a server). ``--json`` prints the result as
data, for a program. The exit code is 0 when it worked, 1 on an error, 2 on a wrong command line.
An error says what is wrong, then what to do. Neither your Technas secret nor the value of a
function secret is ever printed.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import getpass
import json
import os
import re
import shlex
import sys
import time
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, TextIO, Tuple

from . import _guide, _serve, _templates, _tui, _typed_choice, _update
from . import login as _login
from ._version import __version__
from . import functions as _functions
from .bot import CALL_REASONS, LATER_INTERVALS, MAX_LATER_CHAIN, MEDIA_KEPT_HOURS, MEDIA_LINK_MINUTES, UNKNOWN_REASONS
from .functions import (CACHE_DIR, DB_FILE, CALL_EVENTS, KEY_SECRET, MANIFEST, MAX_ARCHIVE_BYTES, RUNTIMES, SECRET_ENVS, WEB_EVENT,
                        WEB_METHODS, Function, Functions, FunctionsError, HandoffBy, Log, TestTrack, Tracks, qr_text, after_reply_event,
                        before_reply_event, call_end_event, call_keys_event, call_speech_event, call_start_event, call_video_event, call_camera_event, call_microphone_event, call_interrupted_event, call_stream_event, callback_event, channel_connected_event, due_event, message_event, status_event,
                        _track, run_local,
                        tool_call_event, tool_event, unknown_event, web_event)
from .phone import NumberMode, Phone, PhoneError

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
_SECRET_NAME_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_STATE_FILE = "state.json"
#: What the bot keeps of each person between runs on this machine (``ctx.profile``), per sender.
_PROFILE_FILE = "profile.json"


class _Usage(Exception):
    """A wrong command line, said in one sentence."""


class _Out:
    """What the command prints. A value given to ``hide`` never leaves, whatever the server answers."""

    def __init__(self, stdout: TextIO, stderr: TextIO, as_json: bool, style: Optional[_tui.Style] = None,
                 err_style: Optional[_tui.Style] = None) -> None:
        self._stdout, self._stderr, self.as_json = stdout, stderr, as_json
        #: What standard output and standard error may show (colours, movement). Nothing with --json.
        self.style = style or _tui.Style()
        self.err_style = err_style or _tui.Style()
        self._hidden: List[str] = []
        #: Set by main: where questions are read, the keyboard (None: questions in lines), how to wait.
        self.stdin: TextIO = sys.stdin
        self.keys: Optional[_tui.Keys] = None
        self.interactive = False
        self.sleep: Callable[[float], None] = time.sleep

    def hide(self, value: Optional[str]) -> None:
        if value:
            self._hidden.append(value)
            self._hidden.sort(key=len, reverse=True)

    def _clean(self, text: str) -> str:
        for value in self._hidden:
            text = text.replace(value, "***")
        return text

    def say(self, text: str, data: Any = None) -> None:
        """One human line, or the data as JSON with ``--json``."""
        if self.as_json:
            text = json.dumps(_plain(data), ensure_ascii=False, indent=2)
        print(self._clean(text), file=self._stdout)

    def show(self, text: str) -> None:
        """Drawn as it comes (a live step, a prompt), exactly as given. Nothing with ``--json``."""
        if not self.as_json:
            self._stdout.write(self._clean(text))
            self._stdout.flush()

    def beside(self, text: str) -> None:
        """The same on standard error: a step that failed, just above its error."""
        if not self.as_json:
            self._stderr.write(self._clean(text))
            self._stderr.flush()

    def fail(self, code: str, message: str, defects: Sequence[str] = (), fix: Optional[str] = None) -> int:
        """What is wrong (the code, the message, one defect per line), then what to do."""
        if self.as_json:
            text = json.dumps({"error": {"code": code, "message": message, "defects": list(defects), "fix": fix}},
                              ensure_ascii=False, indent=2)
        else:
            style = self.err_style
            text = "\n".join([f"{style.red('error:')} {style.bold(code + ':')} {message}"] + [f"- {d}" for d in defects]
                             + ([f"{style.bold('fix:')} {fix}"] if fix else []))
        print(self._clean(text), file=self._stderr)
        return 1


#: What only a web app has, what only a bot whose calls are led by our AI has, and the tests of a bot. Left out of the JSON of the
#: others, which stays what it was.
_WEB_ONLY = {Function: ("web", "calls", "settings", "listing", "tracks"), Log: ("method", "path", "status")}


def _plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        data = dataclasses.asdict(value)
        for key in _WEB_ONLY.get(type(value), ()):
            if data.get(key) is None:
                del data[key]
        return data
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _when(epoch: Any) -> str:
    if not isinstance(epoch, (int, float)) or isinstance(epoch, bool):
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch)) + "Z"


def _summary(fn: Function, style: Optional[_tui.Style] = None) -> str:
    parts = [f"v{fn.version}" if fn.version is not None else "no version", fn.runtime or "-"]
    if fn.events:
        parts.append("events: " + ", ".join(fn.events))
    if fn.tools:
        parts.append("tools: " + ", ".join(fn.tools))
    if fn.instructions:
        parts.append("instructions: set")
    if fn.web is not None and fn.web.url:
        parts.append(fn.web.url)
    return f"{style.bold(fn.name) if style else fn.name}  " + "  ".join(parts) + _listing_lines(fn, style)


def _listing_lines(fn: Function, style: Optional[_tui.Style] = None) -> str:
    """Under a bot that has a listing: its public name and status, its wa.me link, its page when Technas shows it,
    and the QR code of the link."""
    listing = fn.listing
    if listing is None:
        return ""
    status = listing.status.value if listing.status is not None else "draft"
    lines = [f"  listing: {listing.name or '-'} ({listing.slug or '-'}), {status}"]
    if listing.link:
        lines.append(f"  link:    {listing.link}")
    else:
        lines.append("  link:    none yet (the bot is not opened on a WhatsApp number)")
    if listing.page:
        lines.append(f"  page:    {listing.page}")
    if listing.link and listing.qr:
        drawn = qr_text(listing.qr, color=bool(style and style.color))
        lines.append("\n".join("  " + row for row in drawn.split("\n")))
    return "\n" + "\n".join(lines)


# ── The commands that stay on this machine ───────────────────────────────────────────────────

#: Where `technas init --more` writes when no folder is named, and the name of the bot it holds.
COMPLETE_MODEL = "mon_bot_exhaustif"
_NAME_RULE = "a lowercase letter, then 1 to 31 lowercase letters, digits or underscores"
_MODELS = ("simple", "complete", "menu")


def _questions(out: _Out) -> Tuple[str, str, str]:
    """`technas init` alone, in a terminal: the name, the language, the model. (name, runtime, model)"""
    style = out.style
    out.show(style.state(style.bold("Technas"), "a new bot") + "\n")
    for _ in range(3):
        name = _tui.ask(style, out.show, out.stdin, "Name of the bot", "my_bot")
        if _NAME_RE.fullmatch(name):
            _tui.answered(style, out.show, "Name of the bot", name, over=True)
            break
        out.show(f"{style.yellow(style.sign('warning') + ' ' + _NAME_RULE)}\n")
    else:
        raise _Usage(f"the name of a bot is {_NAME_RULE}")
    runtime = RUNTIMES[_tui.select(style, out.show, out.stdin, out.keys, "Language", list(RUNTIMES))[0] or 0]
    model = _MODELS[_tui.select(style, out.show, out.stdin, out.keys, "Model", list(_MODELS))[0] or 0]
    return name, runtime, model


def _init(args: argparse.Namespace, out: _Out) -> int:
    style = out.style
    # Questions only for a person who typed `technas init` and nothing else, in a terminal.
    asked = (out.interactive and args.directory is None and args.runtime is None and args.name is None and not args.more
             and not args.web and not args.menu)
    if args.web and args.more:
        raise _Usage("--web and --more are two models: a web app, or the complete bot. Choose one")
    if args.menu and (args.web or args.more):
        raise _Usage("--menu, --more and --web are three models: a menu, the complete bot, or a web app. Choose one")
    menu = args.menu
    if asked:
        name, runtime, model = _questions(out)
        directory, more, menu = name, model == "complete", model == "menu"
    else:
        runtime, more = args.runtime or "python", args.more
        directory = args.directory or (COMPLETE_MODEL if more and args.name is None else ".")
        name = args.name or re.sub(r"[^a-z0-9_]", "_", Path(directory).resolve().name.lower())
        if not _NAME_RE.fullmatch(name):
            if args.name:
                raise _Usage(f"--name is {_NAME_RULE}")
            name = "my_api" if args.web else "my_bot"
    root = Path(directory)
    entry, files = _templates.files(runtime, name, more, args.web, menu)
    manifest = json.dumps({"runtime": runtime, "entree": entry}, indent=2) + "\n"
    root.mkdir(parents=True, exist_ok=True)
    created, kept = [], []
    for filename, content in [(MANIFEST, manifest)] + files:
        path = root / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            # "x": the file is created only if it does not exist. An existing file is never replaced.
            with open(path, "x", encoding="utf-8") as handle:
                handle.write(content)
            created.append(filename)
        except FileExistsError:
            kept.append(filename)
    lines = [] if asked else [style.state(style.bold("Technas"), f"{'web app' if args.web else 'bot'} {style.bold(name)}",
                                          runtime + (", the complete model" if more else ", a menu" if menu else ""))]
    lines += [""] + _tui.tree(style, str(root), [(f, "kept (already there)" if f in kept else "") for f in [MANIFEST] + [f for f, _ in files]])
    if created:
        where, python = directory, runtime == "python"
        first = "livraison" if more else "bonjour" if menu else "42"
        tests = ("python test_web.py" if args.web else "python test_bot.py") if python else "node --test"
        hint = "(in the folder)" if python else "(in the folder, with technas installed in the project)"
        todo = [] if python else ["First: npm install technas   (the node package: the "
                                  + ("app imports technas/web)" if args.web else "bot imports technas/bot)")]
        if args.web:
            address = f"http://{_serve.HOST}:{_serve.DEFAULT_PORT}{_templates.WEB_FIRST_PATH}"
            todo += [f"Try it here: {style.bold(f'technas run {where} --web')}   {style.dim(f'(then: curl {address})')}",
                     f"One request: {style.bold(f'technas run {where} --get {_templates.WEB_FIRST_PATH}')}",
                     f"Check it:    {style.bold(f'technas check {where}')}",
                     f"Deploy it:   {style.bold(f'technas deploy {where}')}",
                     f"Its tests:   {style.bold(tests)}   {style.dim(hint)}",
                     f"Everything:  {style.bold('technas guide')}"]
        else:
            todo += [f"Try it here: {style.bold(f'technas run {where} --message {chr(34)}{first}{chr(34)}')}",
                     f"Talk to it:  {style.bold(f'technas chat {where}')}",
                     f"Check it:    {style.bold(f'technas check {where}')}",
                     f"Deploy it:   {style.bold(f'technas deploy {where}')}"]
            if more or menu:
                todo.append(f"Its tests:   {style.bold(tests)}   {style.dim(hint)}")
            todo.append(f"Everything:  {style.bold('technas guide')}")
        lines += [""] + _tui.box(style, "Next", todo)
    out.say("\n".join(lines), {"directory": str(root), "name": name, "runtime": runtime, "entry": entry,
                               "created": created, "kept": kept})
    return 0


def _pairs(values: Optional[Sequence[str]], flag: str) -> Dict[str, str]:
    pairs: Dict[str, str] = {}
    for value in values or ():
        key, sign, rest = value.partition("=")
        if not sign or not key.strip():
            # Not echoed: with --secret it may hold a value.
            raise _Usage(f"{flag} is written key=value, e.g. {flag} " + ("CLE_API=test" if flag == "--secret" else "numero=42"))
        pairs[key.strip()] = rest
    return pairs


def _object(text: str, flag: str) -> Dict[str, Any]:
    try:
        value = json.loads(text)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise _Usage(f"{flag} is a JSON object, e.g. {flag} '{{\"step\": \"address\"}}'")
    return value


def _typed(pairs: Dict[str, str]) -> Dict[str, Any]:
    """The arguments of --tool-call, as the AI would give them: a number, true, false or null is read as such."""
    typed: Dict[str, Any] = {}
    for key, value in pairs.items():
        try:
            typed[key] = json.loads(value)
        except ValueError:
            typed[key] = value
    return typed


_PLAYED = ("one of: --message \"text\" (and/or --choice id, --media file, --location lat,lon), "
           "--tool name --arg key=value, --call-start, "
           "--call-speech \"text\", --call-keys 1234 [--keys-end timeout], --call-video face.jpg [--video-at 12.5], --call-camera off [--camera-at 12.5], --call-microphone off [--microphone-at 12.5], --call-interrupted [--interrupted-at 12.5], --call-stream [--stream-audio hello.wav] (run only), --call-end, --before-reply \"text\", --tool-call name --arg key=value, "
           "--after-reply \"answer\", --unknown \"text\", --due '{\"job\": \"a1\"}' [--attempt 2] [--key report] [--channel call], "
           "--callback '{\"ok\": true}' --data '{\"job\": \"a1\"}' (or --callback --expired), --status read [--key q1], --channel-connected instagram, --schedule morning; for a web app --get /path (or --post /path --data '{…}', "
           "--put, --patch, --delete)")
_WEB_FLAGS = tuple(method.lower() for method in WEB_METHODS)


_BOT_FLAGS = ("message", "choice", "tool", "state", "call_start", "call_speech", "call_keys", "keys_end", "call_video", "video_at", "call_camera", "camera_at", "call_microphone", "microphone_at", "call_interrupted", "interrupted_at", "call_stream_state", "call_stream", "stream_audio", "stream_video", "stream_seconds", "stream_port", "call_end", "before_reply", "tool_call",
              "after_reply", "unknown", "reason", "media", "reply_to", "location", "arg", "event", "due", "attempt", "callback",
              "expired", "channel", "key", "status", "schedule", "channel_connected")


def _web_request(args: argparse.Namespace, command: str) -> Optional[Dict[str, Any]]:
    """The event of --get PATH, --post PATH --data '{…}' and the like: one request of a web app, as a visitor
    would send it. ``None`` when the command line asks for none."""
    asked = [(method, getattr(args, method.lower(), None)) for method in WEB_METHODS]
    asked = [(method, path) for method, path in asked if path is not None]
    data, origin = getattr(args, "data", None), getattr(args, "origin", None)
    if not asked and origin is None and (data is None or getattr(args, "callback", None) is not None):
        return None                                  # --data with --callback: the data of the return address
    example = (f"technas {command} {'my_api' if command == 'invoke' else '.'} --post /api/rendez-vous "
               "--data '{\"service\": \"vidange\"}'")
    if len(asked) != 1:
        raise _Usage("give one request: --get PATH, --post PATH, --put PATH, --patch PATH or --delete PATH" if asked
                     else f"--data and --origin go with a request: {example}")
    if any(getattr(args, flag, None) not in (None, False, []) for flag in _BOT_FLAGS):
        raise _Usage("a request of a web app (--get, --post…) does not go with the options of a bot (--message, --tool, "
                     "--call-speech…): give one or the other")
    method, path = asked[0]
    body = None
    if data is not None:
        if method in ("GET", "DELETE"):
            raise _Usage(f"--data goes with --post, --put or --patch: a {method} request carries no body")
        try:
            body = json.loads(data)
        except ValueError:
            body = None
        if not isinstance(body, (dict, list)):
            raise _Usage(f"--data is the body of the request as JSON, an object or a list, e.g. {example}")
    try:
        return web_event(method, path, body=body, origin=origin)
    except FunctionsError as error:
        raise _Usage(f"--{method.lower()}: {error.message}") from None


def _event(args: argparse.Namespace) -> Dict[str, Any]:
    """The event the command line describes, in a call that can show an image when ``--can-show`` says so."""
    event = _described(args)
    if getattr(args, "can_show", False):
        if not str(event.get("type") or "").startswith("call.") or event.get("type") == "call.end":
            raise _Usage("--can-show goes with a turn of a call: --call-start, --call-speech \"…\", --call-keys 1, "
                         "--call-video face.jpg, --call-camera off, --call-microphone off or --call-interrupted")
        event["can_show"] = True
    return event


def _described(args: argparse.Namespace) -> Dict[str, Any]:
    """The event the command line describes: a message, a choice, a tool call, a turn of a voice call, a step
    into the AI, or (invoke) raw JSON."""
    request = _web_request(args, "invoke" if hasattr(args, "event") else "run")
    if request is not None:
        return request
    raw = getattr(args, "event", None)
    # With --tool-call and --after-reply, --message is the question of the person.
    asked = args.tool_call is not None or args.after_reply is not None
    message = ((args.message is not None and not asked) or args.choice is not None or args.media is not None
               or args.location is not None)
    given = [name for name, there in (
        ("event", raw is not None), ("message", message), ("tool", args.tool is not None),
        ("call_start", args.call_start), ("call_speech", args.call_speech is not None),
        ("call_keys", args.call_keys is not None), ("call_video", args.call_video is not None),
        ("call_camera", args.call_camera is not None),
        ("call_microphone", args.call_microphone is not None),
        ("call_interrupted", args.call_interrupted),
        ("call_stream_state", args.call_stream_state is not None),
        ("call_stream", bool(getattr(args, "call_stream", False))),
        ("call_end", args.call_end),
        ("before_reply", args.before_reply is not None), ("tool_call", args.tool_call is not None),
        ("after_reply", args.after_reply is not None), ("unknown", args.unknown is not None),
        ("due", args.due is not None), ("callback", args.callback is not None),
        ("status", getattr(args, "status", None) is not None),
        ("schedule", getattr(args, "schedule", None) is not None),
        ("channel_connected", getattr(args, "channel_connected", None) is not None)) if there]
    if len(given) != 1:
        raise _Usage(f"say what to play, {_PLAYED}" + (", or the event as JSON" if hasattr(args, "event") else ""))
    kind = given[0]
    if args.arg and kind not in ("tool", "tool_call"):
        raise _Usage("--arg goes with --tool or --tool-call: --tool etat_commande --arg numero=42")
    if args.state is not None and kind in ("event", "tool", "channel_connected"):
        raise _Usage("--state goes with a message, a call or a step into the AI: it is the memory of a conversation")
    for flag, value in (("--media", args.media), ("--reply-to", args.reply_to), ("--location", args.location)):
        if value is not None and kind != "message":
            raise _Usage(f"{flag} goes with a message a person sends: --message \"text\" {flag} …")
    if args.keys_end is not None and kind != "call_keys":
        raise _Usage("--keys-end goes with --call-keys: --call-keys 1234 --keys-end timeout")
    if args.video_at is not None and kind != "call_video":
        raise _Usage("--video-at goes with --call-video: --call-video face.jpg --video-at 12.5")
    if args.camera_at is not None and kind != "call_camera":
        raise _Usage("--camera-at goes with --call-camera: --call-camera off --camera-at 12.5")
    if args.microphone_at is not None and kind != "call_microphone":
        raise _Usage("--microphone-at goes with --call-microphone: --call-microphone off --microphone-at 12.5")
    if args.interrupted_at is not None and kind != "call_interrupted":
        raise _Usage("--interrupted-at goes with --call-interrupted: --call-interrupted --interrupted-at 12.5")
    for flag in ("stream_audio", "stream_video", "stream_seconds", "stream_port"):
        if getattr(args, flag, None) is not None and kind != "call_stream":
            option = "--" + flag.replace("_", "-")
            raise _Usage(f"{option} goes with --call-stream: technas run . --call-stream {option} "
                         + {"stream_audio": "hello.wav", "stream_video": "face.jpg", "stream_seconds": "10",
                            "stream_port": "8788"}[flag])
    if kind == "call_stream" and hasattr(args, "event"):
        raise _Usage("--call-stream serves the stream of a call on THIS machine, for a reader you write: it goes "
                     "with technas run, e.g. technas run . --call-stream. In production the stream comes with each "
                     "real call (call.stream in @bot.on_call_start)")
    if args.attempt is not None and kind not in ("due", "callback"):
        raise _Usage("--attempt goes with --due or --callback: --due '{\"job\": \"a1\"}' --attempt 2")
    if getattr(args, "key", None) is not None and kind not in ("due", "callback", "status"):
        raise _Usage("--key goes with --due, --callback or --status: --due '{\"job\": \"a1\"}' --key report")
    if args.expired and kind != "callback":
        raise _Usage("--expired goes with --callback: --callback --expired --data '{\"job\": \"a1\"}'")
    channel = getattr(args, "channel", None)
    if channel is not None and kind not in ("message", "due", "callback"):
        raise _Usage("--channel goes with --message, --due or --callback: --message \"menu\" --channel instagram")
    if channel == "call" and kind == "message":
        raise _Usage("--channel call goes with --due or --callback. A caller speaks with --call-speech \"…\"")
    if channel == "call" and hasattr(args, "event"):
        raise _Usage("--channel call is played on this machine only: technas run . --due '{\"job\": \"a1\"}' "
                     "--channel call (a try at Technas is written, never on a call)")
    if args.reason is not None:
        reasons = {"call_end": CALL_REASONS, "unknown": UNKNOWN_REASONS}.get(kind)
        if reasons is None:
            raise _Usage("--reason goes with --call-end (why the call ended) or --unknown (why the AI did not answer)")
        if args.reason not in reasons:
            raise _Usage(f"--reason is one of {', '.join(reasons)} with --{kind.replace('_', '-')}")
    if kind == "event":
        try:
            event = json.loads(raw)
        except ValueError:
            raise _Usage("the event is not valid JSON. Prefer --message \"42\" or --tool name --arg key=value") from None
        if not isinstance(event, dict):
            raise _Usage("the event is a JSON object. Prefer --message \"42\" or --tool name --arg key=value")
        return event
    if kind == "tool":
        return tool_event(args.tool, _pairs(args.arg, "--arg"), args.sender)
    state = _object(args.state, "--state") if args.state is not None else None
    if kind in ("call_start", "call_stream"):
        return call_start_event(args.sender, state=state)      # --call-stream: _run adds the stream it serves
    if kind == "call_speech":
        return call_speech_event(args.call_speech, args.sender, state=state)
    if kind == "call_keys":
        try:
            return call_keys_event(args.call_keys, args.sender, end=args.keys_end or "terminator", state=state)
        except FunctionsError as error:
            raise _Usage(f"--call-keys: {error.message}") from None
    if kind == "call_video":
        try:
            return call_video_event(args.call_video, args.sender, at=args.video_at or 0.0, state=state)
        except FunctionsError as error:
            raise _Usage(f"--call-video: {error.message}") from None
    if kind == "call_camera":
        try:
            return call_camera_event(args.call_camera == "on", args.sender, at=args.camera_at or 0.0, state=state)
        except FunctionsError as error:
            raise _Usage(f"--call-camera: {error.message}") from None
    if kind == "call_microphone":
        try:
            return call_microphone_event(args.call_microphone == "on", args.sender, at=args.microphone_at or 0.0, state=state)
        except FunctionsError as error:
            raise _Usage(f"--call-microphone: {error.message}") from None
    if kind == "call_interrupted":
        try:
            return call_interrupted_event(args.sender, at=args.interrupted_at or 0.0, state=state)
        except FunctionsError as error:
            raise _Usage(f"--call-interrupted: {error.message}") from None
    if kind == "call_stream_state":
        try:
            return call_stream_event(args.call_stream_state, args.sender, memory=state)
        except FunctionsError as error:
            raise _Usage(f"--call-stream-state: {error.message}") from None
    if kind == "call_end":
        return call_end_event(args.sender, reason=args.reason or "hangup", state=state)
    if kind == "schedule":
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", args.schedule):
            raise _Usage("--schedule is the name of a scheduled task (@bot.on_schedule), e.g. --schedule morning")
        moment = int(time.time())
        # Technas completes it (time zone, cron) from the deployed bot; on this machine the bot reads what it has.
        return {"type": "schedule.run", "schedule": args.schedule, "run": f"{args.schedule}-{moment}",
                "scheduled": moment, "late": 0, "retry": 0, "now": moment}
    if kind == "due":
        try:
            data = json.loads(args.due)
        except ValueError:
            raise _Usage("--due is the data of the reminder as JSON, what ctx.later(data=…) gave, e.g. "
                         "--due '{\"job\": \"a1\"}' (null for none)") from None
        try:
            return due_event(data, args.sender, attempt=1 if args.attempt is None else args.attempt,
                             name=args.sender_name, state=state, channel=channel or "whatsapp", key=args.key)
        except FunctionsError as error:
            raise _Usage(f"--due: {error.message}") from None
    if kind == "callback":
        try:
            body, data = json.loads(args.callback), json.loads(args.data) if args.data is not None else None
        except ValueError:
            raise _Usage("--callback is the body your server sends as JSON, and --data what ctx.callback(data=…) gave, "
                         "e.g. --callback '{\"ok\": true}' --data '{\"job\": \"a1\"}'") from None
        if args.expired and body is not None:
            raise _Usage("an expired return address has no body: --callback --expired --data '{\"job\": \"a1\"}'")
        try:
            return callback_event(body, data, args.sender, expired=args.expired,
                                  attempt=1 if args.attempt is None else args.attempt, name=args.sender_name, state=state,
                                  channel=channel or "whatsapp", key=args.key)
        except FunctionsError as error:
            raise _Usage(f"--callback: {error.message}") from None
    if kind == "status":
        try:
            return status_event(args.status, args.sender, key=args.key, state=state)
        except FunctionsError as error:
            raise _Usage(f"--status: {error.message}") from None
    if kind == "channel_connected":
        return channel_connected_event(args.channel_connected)
    if kind == "before_reply":
        return before_reply_event(args.before_reply, args.sender, args.sender_name, state=state)
    if kind == "tool_call":
        return tool_call_event(args.tool_call, _typed(_pairs(args.arg, "--arg")), args.sender, text=args.message or "",
                               state=state)
    if kind == "after_reply":
        return after_reply_event(args.after_reply, args.sender, text=args.message or "", state=state)
    if kind == "unknown":
        return unknown_event(args.unknown, args.sender, args.sender_name, reason=args.reason or "unknown", state=state)
    hosted = hasattr(args, "event")
    if args.media is not None and hosted != args.media.startswith("https://"):
        # run reads a file of this machine; the hosted bot cannot, so invoke takes an address it can read.
        raise _Usage("with invoke, --media is an address that starts with https://, which the hosted bot reads: "
                     "--media https://example.com/photo.jpg" if hosted else
                     "with run, --media is a file of this machine: --media ./photo.jpg")
    return message_event(args.message or "", args.sender, args.sender_name, choice=args.choice, state=state,
                         media=args.media, reply_to=args.reply_to, location=_place(args.location),
                         channel=channel or "whatsapp")


def _place(written: Optional[str]) -> Optional[Tuple[float, float]]:
    """--location 6.13,1.22: a latitude, a comma, a longitude."""
    if written is None:
        return None
    try:
        latitude, longitude = (float(part) for part in written.split(","))
    except ValueError:
        raise _Usage("--location is a latitude, a comma, a longitude: --location 6.13,1.22") from None
    return latitude, longitude


def _memory(root: Path) -> Dict[str, Any]:
    try:
        kept = json.loads((root / CACHE_DIR / _STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _profiles(root: Path) -> Dict[str, Any]:
    try:
        kept = json.loads((root / CACHE_DIR / _PROFILE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _database_marks(root: Path) -> List[Tuple[str, int, int]]:
    """The files of ``ctx.db`` on this machine, as they are now: compared before and after a run."""
    found = [path for path in (root / CACHE_DIR / DB_FILE, root / CACHE_DIR / "db.sqlite") if path.exists()]
    return [(path.name, path.stat().st_mtime_ns, path.stat().st_size) for path in found]


def _keep_profile(root: Path, sender: str, profile: Optional[Mapping[str, Any]]) -> None:
    kept = _profiles(root)
    if profile:
        kept[sender] = dict(profile)
    else:
        kept.pop(sender, None)
    folder = root / CACHE_DIR
    folder.mkdir(exist_ok=True)
    (folder / _PROFILE_FILE).write_text(json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _test_profile(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    written = getattr(args, "profile", None)
    if written is None:
        return None
    try:
        given = json.loads(written)
    except ValueError:
        given = None
    if not isinstance(given, dict):
        raise _Usage("--profile is a JSON object, e.g. --profile '{\"level\": \"B1\"}' ('{}' starts over)")
    return given


def _remember(root: Path, sender: str, state: Optional[Mapping[str, Any]]) -> None:
    kept = _memory(root)
    if state:
        kept[sender] = dict(state)
    else:
        kept.pop(sender, None)
    folder = root / CACHE_DIR
    folder.mkdir(exist_ok=True)
    (folder / _STATE_FILE).write_text(json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


#: How long the bot then stays silent, said by run and invoke, which do not ask Technas. Everywhere else the
#: length comes from the API (`pause_s`).
HANDOFF_PAUSE = "2 hours"
#: Said under a hand-off for a bot whose team declares silence=timedelta(0).
NEVER_SILENT = "in production your team is told, and the bot never goes silent for this person"


def _silence(team: Any) -> Optional[int]:
    """The minutes of silence the team of a manifest declares (``equipe.silence_min``), or None: the default."""
    minutes = team.get("silence_min") if isinstance(team, Mapping) else None
    return minutes if isinstance(minutes, int) and not isinstance(minutes, bool) else None


def _pause_words(minutes: Optional[int]) -> str:
    """How long the bot stays silent, in words: the default of Technas when the bot declares nothing."""
    if minutes is None:
        return HANDOFF_PAUSE
    hours, rest = divmod(minutes, 60)
    if not rest and hours:
        return f"{hours} hour{'s' if hours > 1 else ''}"
    return f"{minutes} minute{'s' if minutes > 1 else ''}"
NO_TEAM = "no team declared: the account owner is told by e-mail"
#: The row team of check and deploy for a bot without team.
TEAM_NONE = ("none declared: the account owner is told by e-mail at each hand-off; "
             "declare Team(email=…) for the box your team reads")


def _after_handoff(style: _tui.Style, event: Mapping[str, Any], team: Any) -> List[str]:
    """What follows a hand-off in production, under the line that says it. ``team``: the ``equipe`` of the
    manifest, False when the bot declares none (None: not known here, nothing is said about it). The silence
    said is the one the team declares (``silence_min``), else the default of Technas."""
    sender = str(event.get("from") or "").lstrip("+")
    minutes = _silence(team)
    lines = [style.dim(style.state("handed to your team", NEVER_SILENT if minutes == 0 else
                                   "in production the bot then stays silent for this person for "
                                   f"{_pause_words(minutes)}, or until: technas handback "
                                   f"{'+' + sender if sender else '<number>'}"))]
    return lines + ([style.yellow(NO_TEAM)] if team is False else [])


def _fallbacks(event: Mapping[str, Any], response: Any) -> Tuple[str, ...]:
    """What Technas replaces to send this answer on the channel of the person: nothing on WhatsApp."""
    from .channels import fallbacks

    kind = str(event.get("type"))
    where = kind[:-len(".message")] if kind.endswith(".message") else event.get("channel")
    return fallbacks(response, where) if isinstance(response, Mapping) else ()


def _show_run(out: _Out, args: argparse.Namespace, event: Mapping[str, Any], run: Any, where: str,
              more: Sequence[str] = (), team: Optional[Callable[[], Any]] = None) -> int:
    """One run, as the person lives it: who spoke, what the bot answered, then the state and the logs.
    ``team``: asked only when the answer hands over, says whether the bot declares a team."""
    if getattr(args, "raw", False):
        # What travels to Technas, and nothing else: already data, whatever --json says.
        print(out._clean(json.dumps(run.response, ensure_ascii=False, indent=2)), file=out._stdout)
        return 0 if run.ok else 1
    style = out.style
    if event.get("type") == WEB_EVENT:
        out.say("\n".join(_web_lines(style, event, run, where) + list(more)), run)
        return 0 if run.ok else 1
    handed = (_after_handoff(style, event, team() if team else None)
              if not out.as_json and _tui.hands_off(run.response) else [])
    lines = _tui.said(style, event) + _tui.answer(style, run.response, event, handed)
    lines += [style.dim(f"on {event.get('channel') or str(event.get('type')).split('.')[0]}: {sentence}")
              for sentence in _fallbacks(event, run.response)]
    if run.ok:
        # A reminder asked with ctx.later: played here with --due; during a try at Technas, it is not kept.
        # A return address asked with ctx.callback: played here with --callback; during a try, it is not kept.
        following = int(event.get("attempt") or 1) + 1 if event.get("type") in (_DUE_EVENT, _CALLBACK_EVENT) else 1
        command = f"technas run {args.directory}" if where == "local" else None
        on_call = event.get("type") in ("call.start", "call.speech", "call.keys") or event.get("channel") == "call"
        lines += (_tui.asked_later(style, run.response, command, following, on_call) if where == "local"
                  else [style.dim(line) for line in _tui.asked_later(style, run.response)]
                  + ([style.dim("a reminder asked during a try is not kept: nothing comes back")]
                     if _tui.later(run.response) else []))
        lines += (_tui.asked_callbacks(style, run.response, command, following, on_call) if where == "local"
                  else _tui.asked_callbacks(style, run.response)
                  + ([style.dim("a return address asked during a try is not kept: nothing comes back")]
                     if _tui.callbacks(run.response) else []))
    lines.append(style.status(run.outcome or ("ok" if run.ok else "failed"), where,
                              style.dim(_tui.duration(run.ms)) if run.ms is not None else ""))
    if run.logs:
        lines += [style.dim("logs:")] + _tui.journal(style, run.logs)
    out.say("\n".join(lines + list(more)), run)
    return 0 if run.ok else 1


def _status(style: _tui.Style, status: Any) -> str:
    """A status in its colour: green below 400, yellow below 500, red from there."""
    text = str(status)
    if not isinstance(status, int):
        return text
    return style.green(text) if status < 400 else style.yellow(text) if status < 500 else style.red(text)


def _asked(event: Mapping[str, Any]) -> str:
    """``GET /api/tarifs?jour=2026-12-20``: the request an event carries, as a person writes it."""
    from urllib.parse import urlencode

    query = event.get("query") or {}
    return f"{event.get('method')} {event.get('path')}" + (f"?{urlencode(query)}" if query else "")


def _web_lines(style: _tui.Style, event: Mapping[str, Any], run: Any, where: str) -> List[str]:
    """One web request, as the visitor lives it: what was asked, the status, the JSON, then how the run went."""
    lines = [style.bold(_asked(event))]
    if event.get("body") is not None:
        lines.append(style.dim(json.dumps(event["body"], ensure_ascii=False, separators=(",", ":"))))
    response = run.response
    if run.ok and isinstance(response, dict):
        lines.append(_status(style, response.get("status")))
        lines += json.dumps(response.get("json"), ensure_ascii=False, indent=2).splitlines()
    else:
        lines.append(style.yellow(f"{style.sign('warning')} the visitor would receive 502: {{ \"error\": \"unavailable\" }}"))
    lines.append(style.status(run.outcome or ("ok" if run.ok else "failed"), where,
                              style.dim(_tui.duration(run.ms)) if run.ms is not None else ""))
    if run.logs:
        lines += [style.dim("logs:")] + _tui.journal(style, run.logs)
    return lines


def _test_secrets(args: argparse.Namespace, out: _Out) -> Dict[str, str]:
    secrets = _pairs(args.secret, "--secret")
    for key, value in secrets.items():
        out.hide(value)
        if not _SECRET_NAME_RE.fullmatch(key):
            raise _Usage("the name of a secret is capital letters, digits and underscores, e.g. --secret CLE_API=test")
    return secrets


def _setting_value(text: str) -> Any:
    """A value typed on the command line: true/false, a number, else the text as it is."""
    if text in ("true", "false"):
        return text == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        number = float(text)
    except ValueError:
        return text
    return number if number == number and number not in (float("inf"), float("-inf")) else text


def _as_declared(declared: Optional[Mapping[str, Any]], text: str) -> Any:
    """The value typed, read as the type the bot declares (``texte`` keeps ``"20"`` a text)."""
    kind = (declared or {}).get("type")
    if kind in ("texte", "string"):
        return text
    return _setting_value(text)


def _test_settings(args: argparse.Namespace, root: Path) -> Optional[Dict[str, Any]]:
    given = _pairs(getattr(args, "setting", None), "--setting")
    if not given:
        return None
    declared = {str(x.get("nom")): x for x in _functions.read_manifest(root).get("reglages") or [] if isinstance(x, Mapping)}
    return {name: _as_declared(declared.get(name), value) for name, value in given.items()}


def _run(args: argparse.Namespace, out: _Out) -> int:
    root = Path(args.directory)
    secrets = _test_secrets(args, out)
    settings = _test_settings(args, root)
    if args.web:
        return _run_web(args, out, root, secrets)
    if args.port is not None:
        raise _Usage("--port goes with --web: technas run . --web --port 8787")
    event = _event(args)
    # Written messages, calls and AI steps share one memory. A tool and a web request have none.
    conversation = event.get("type") not in ("connector.tool", WEB_EVENT)
    sender = str(event.get("from") or "")
    if conversation:
        if "state" in event:
            _remember(root, sender, event["state"])        # --state replaces the memory kept
        else:
            event["state"] = _memory(root).get(sender) or {}
    # What the bot keeps of this person: given with --profile (and kept), else the one of the last run.
    profile = _test_profile(args)
    if sender and event.get("type") != WEB_EVENT:
        if profile is not None:
            _keep_profile(root, sender, profile)
        else:
            profile = _profiles(root).get(sender) or {}
    if event.get("type") == "call.start" and "stream" not in event and not getattr(args, "call_stream", False):
        # As Technas offers it to a bot with bot.call_stream(…): on example.com here. Its secret is never shown.
        manifest = _functions.read_manifest(root)
        if _functions.STREAM_EVENT in (manifest.get("evenements") or []) and isinstance(manifest.get("flux"), Mapping):
            from .bot import _local_stream

            event["stream"] = _local_stream(manifest["flux"])
            out.hide(event["stream"]["secret"])
            out.hide(event["stream"]["id"])
    if getattr(args, "call_stream", False):
        return _run_stream(args, out, root, event,
                           lambda offered: _run_once(args, out, root, offered, secrets, settings, profile, conversation, sender))
    return _run_once(args, out, root, event, secrets, settings, profile, conversation, sender)


def _run_once(args: argparse.Namespace, out: _Out, root: Path, event: Dict[str, Any], secrets: Dict[str, str],
              settings: Any, profile: Any, conversation: bool, sender: str) -> int:
    """Play ``event`` once on this machine, show it, keep the memory and the profile for the next run."""
    before = _database_marks(root)
    run = run_local(root, event, secrets=secrets, settings=settings, profile=profile)
    more = []
    if _database_marks(root) != before:
        more.append(out.style.dim(f"database kept in {root / CACHE_DIR / DB_FILE} for the next run (start over: "
                                  f"rm {root / CACHE_DIR}/db.*)"))
    if conversation and run.ok and isinstance(run.response, dict) and "etat" in run.response:
        kept = run.response["etat"]
        _remember(root, sender, kept)
        more.append(out.style.dim(f"memory kept in {root / CACHE_DIR / _STATE_FILE} for the next run (start over: --state '{{}}')"
                                  if kept else "memory of the conversation: forgotten"))
    if sender and run.ok and isinstance(run.response, dict) and "profil" in run.response:
        kept = run.response["profil"]
        _keep_profile(root, sender, kept)
        more.append(out.style.dim(f"profile kept in {root / CACHE_DIR / _PROFILE_FILE} for the next run (start over: "
                                  "--profile '{}')" if kept else "profile of the person: forgotten"))
    if not run.ok:
        more.append(f"{out.style.bold('fix:')} read the last line above, correct the code, run the same command again.")
    if run.calls == "ia":
        more.append(out.style.dim(_CALLS_HERE.format(directory=args.directory)))
    # Read only when the bot hands over: whether it declares who is told.
    return _show_run(out, args, event, run, "local", more, lambda: _functions.read_manifest(root).get("equipe") or False)


#: How long `technas run . --call-stream` waits for a reader before it gives up, in seconds.
_STREAM_WAIT = 120.0


def _run_stream(args: argparse.Namespace, out: _Out, root: Path, event: Dict[str, Any],
                play: Callable[[Dict[str, Any]], int]) -> int:
    """`technas run . --call-stream`: a call starts, and its live stream is served on this machine, in the very
    format of Technas, for the reader your server runs. The bot receives call.stream as in a real call."""
    import asyncio

    from . import stream as _stream

    manifest = _functions.read_manifest(root)
    declared = manifest.get("flux") if _functions.STREAM_EVENT in (manifest.get("evenements") or []) else None
    if not isinstance(declared, Mapping):
        raise _Usage("this bot declares no stream: add bot.call_stream(audio=True) (and video=True for the images), "
                     "then technas run . --call-stream")
    if args.stream_audio is not None and not declared.get("audio", True):
        raise _Usage("--stream-audio: this bot asks for no sound, bot.call_stream(audio=False). Write audio=True")
    if args.stream_video is not None and not declared.get("video"):
        raise _Usage("--stream-video: this bot asks for no image. Write bot.call_stream(video=True)")
    style = out.style
    audio: Any = True if declared.get("audio", True) else None
    video: Any = True if declared.get("video") else None
    incoming = declared.get("entrant") if isinstance(declared.get("entrant"), Mapping) else {}
    send_audio, send_video = incoming.get("audio") is True, incoming.get("video") is True
    try:
        # Read here, so that what is wrong is said under the name of its option.
        option = "--stream-audio"
        if args.stream_audio is not None:
            _stream._wav_pcm(args.stream_audio)
            audio = args.stream_audio
        option = "--stream-video"
        if args.stream_video is not None:
            _stream._jpeg(args.stream_video)
            video = args.stream_video
    except _stream.StreamError as error:
        raise _Usage(f"{option}: {error.message}") from None
    if args.stream_seconds is not None and not 0 < args.stream_seconds <= 3600:
        raise _Usage("--stream-seconds is how long the stream plays, more than 0 and an hour at most, e.g. "
                     "--stream-seconds 10")
    if args.stream_port is not None and not 0 < args.stream_port < 65536:
        raise _Usage("--stream-port is a port of this machine, e.g. --stream-port 8788")

    async def serve() -> int:
        replayed = _stream.replay(audio=audio, video=video, fps=declared.get("images_par_s") or _stream.DEFAULT_FPS,
                                  seconds=args.stream_seconds, port=args.stream_port or 0,
                                  send_audio=send_audio, send_video=send_video)
        async with replayed as played:
            out.hide(played.secret)
            out.hide(played.id)
            loop = asyncio.get_running_loop()
            code = await loop.run_in_executor(None, play, {**event, "stream": played.to_event()})
            if code != 0:
                return code
            carried = " and ".join(what for what, there in (("the sound", played.audio),
                                                            (f"{played.fps} images a second", played.video)) if there)
            taken = " and ".join(what for what, there in (("sound (stream.send_audio, stream.flush)", send_audio),
                                                          ("images (stream.send_video)", send_video)) if there)
            out.beside("\n".join([
                style.state(style.bold("stream"), f"served at {played.url}", "on this machine only"),
                style.dim(f"It {'carries ' + carried if carried else 'carries nothing, your server only sends'}, "
                          f"for {played.seconds:g} s once your reader connects: "
                          "technas.stream.connect(url, secret), with the url and the secret your @bot.on_call_start "
                          "just received in call.stream. "
                          + (f"It takes the {taken} your server sends, with the bounds of Technas, and counts "
                             "them; it plays none. " if taken else "") + "Ctrl-C stops."), ""]))
            give_up = loop.time() + _STREAM_WAIT
            while not played.finished.is_set():
                if not played.reading and (played.connections or loop.time() > give_up):
                    break                                   # the reader left before the end, or none came
                await asyncio.sleep(0.05)
            if not played.connections:
                out.beside(style.yellow(f"{style.sign('warning')} no reader came"
                                        + (f" ({played.refused} refused: wrong address or secret)" if played.refused else "")
                                        + ": in @bot.on_call_start, give call.stream.url and call.stream.secret to "
                                          "your server, which calls technas.stream.connect(url, secret).") + "\n")
                return 1
            out.beside(style.state("stream ended" if played.finished.is_set() else "stream stopped",
                                   f"{played.connections} reader{'' if played.connections == 1 else 's'}, "
                                   f"{played.audio_frames:,} frames of sound, "
                                   f"{played.images:,} image{'' if played.images == 1 else 's'}") + "\n")
            if send_audio or send_video:
                out.beside(style.state(
                    "received",
                    f"{played.received_audio_seconds:.2f} s of sound in {played.received_audio_frames:,} "
                    f"frame{'' if played.received_audio_frames == 1 else 's'}, "
                    f"{played.received_images:,} image{'' if played.received_images == 1 else 's'}, "
                    f"{played.received_flushes:,} flush{'' if played.received_flushes == 1 else 'es'}",
                    f"{played.received_ignored:,} ignored, {played.received_dropped:,} sent too fast") + "\n")
            return 0

    try:
        return asyncio.run(serve())
    except KeyboardInterrupt:
        return 0
    except _stream.StreamError as error:
        return out.fail(error.code, error.message,
                        fix="pip install \"technas[stream]\"" if error.code == "not_installed" else None)
    except OSError as error:
        raise _Usage(f"--stream-port {args.stream_port}: this port cannot be used here ({error.strerror or error}). "
                     "Leave it out and a free one is taken") from None


def _serve_forever(server: Any) -> None:
    """Answer requests until Ctrl-C. Apart, so that a test serves a few requests and stops."""
    server.serve_forever()


#: What `check`, `deploy` and `run --web` say of the origins of a web app.
_ORIGINS_NONE = "none: no page of another site reads the answers"
_ORIGINS_ANY = "every site (a public API)"
#: What `check` says of what a web app receives and answers.
_WEB_LIMITS_ROW = "16 KB received, 64 KB answered, 20 requests a minute per visitor for now"


def _origins_said(origins: Sequence[str]) -> str:
    return _ORIGINS_ANY if "*" in origins else ", ".join(origins) or _ORIGINS_NONE


def _run_web(args: argparse.Namespace, out: _Out, root: Path, secrets: Dict[str, str]) -> int:
    """`technas run . --web`: the web app of the folder on this machine, one line per request, until Ctrl-C."""
    style = out.style
    given = [flag for flag in ("message", "choice", "tool", "media", "location", "call_start", "call_speech", "call_keys",
                               "keys_end", "call_video", "video_at", "call_camera", "camera_at", "call_microphone", "microphone_at", "call_interrupted", "interrupted_at", "call_stream_state", "call_stream", "stream_audio", "stream_video", "stream_seconds", "stream_port", "call_end", "due", "attempt", "callback", "expired",
                               "before_reply", "tool_call", "after_reply", "unknown", "data", "origin", "raw", *_WEB_FLAGS)
             if getattr(args, flag, None) not in (None, False)]
    if given:
        raise _Usage("--web serves the app and waits for requests: it goes alone (with --port and --secret). One request "
                     "without a server: technas run . --get /api/tarifs")
    port = _serve.DEFAULT_PORT if args.port is None else args.port
    if not 0 <= port <= 65535:
        raise _Usage("--port is a whole number, e.g. --port 8787")
    manifest = _functions.read_manifest(root)
    if not isinstance(manifest.get("web"), dict):
        raise FunctionsError("invalid_request", "this folder holds a bot, not a web app: a web app is written with "
                                                "technas.web (technas init --web). Play a bot with technas run . --message \"42\"")
    web = _serve.LocalWeb(root, manifest, secrets=secrets, read=_functions.read_manifest)
    routes = [{"method": method, "path": path} for method, path in web.routes]
    origins = list(web.origins)

    def tell(method: str, answer: Any, ms: int) -> None:
        if out.as_json:
            print(out._clean(json.dumps({"method": method, "path": answer.path, "route": answer.route, "status": answer.status,
                                         "ms": ms, "outcome": answer.outcome, "note": answer.note, "logs": answer.logs},
                                        ensure_ascii=False)), file=out._stdout, flush=True)
            return
        line = style.state(f"{style.bold(method)} {answer.path}", _status(style, answer.status), answer.note,
                           style.dim(f"{ms} ms"))
        out.show("\n".join([line] + _tui.journal(style, answer.logs)) + "\n")

    try:
        server = _serve.server(web, port, tell)
    except OSError:
        raise FunctionsError("invalid_request", f"port {port} is already taken on this machine: choose another one with "
                                                f"--port, e.g. --port {port + 1}") from None
    listening = server.server_address[1]
    address = f"http://{_serve.HOST}:{listening}"
    first = next((r["path"] for r in routes if r["method"] == "GET" and "{" not in r["path"]), routes[0]["path"])
    if out.as_json:
        print(out._clean(json.dumps({"url": address, "port": listening, "name": web.name, "routes": routes,
                                     "origins": origins}, ensure_ascii=False)), file=out._stdout, flush=True)
    else:
        width = max(len(r["method"]) for r in routes)
        out.show("\n".join(
            [style.state(style.bold("Technas web"), style.bold(web.name), "on this machine, nothing is sent"),
             f"Listening on {style.bold(address)}"]
            + [f"  {r['method'].ljust(width)}  {r['path']}" for r in routes]
            + _tui.table(style, [("origins", _origins_said(origins))])
            + [style.dim(f"Try it: curl {address}{first}"),
               style.dim("The code is read again at each request. Ctrl-C stops."), ""]) + "\n")
    try:
        _serve_forever(server)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


def _chat(args: argparse.Namespace, out: _Out) -> int:
    """A conversation with the bot of a folder, on this machine: write, pick a button, read the memory
    and the logs in the margin, until Ctrl-C."""
    if not out.interactive:
        return out.fail("not_a_terminal", "`technas chat` is a live conversation: it needs a terminal, on the input and on "
                        "the output, and no --json.",
                        fix=f"Play one message instead: technas run {args.directory} --message \"…\" (add --json for a program).")
    style, root, sender, who = out.style, Path(args.directory), args.sender, args.sender_name
    secrets = _test_secrets(args, out)
    manifest = _functions.read_manifest(root)               # a folder that does not load says so before the first word
    settings = _test_settings(args, root)
    if isinstance(manifest.get("web"), dict):
        return out.fail("not_a_bot", f"{manifest['nom']} is a web app: there is no conversation to have with it.",
                        fix=f"Serve it here: technas run {args.directory} --web")
    out.show("\n".join([style.state(style.bold("Technas chat"), style.bold(manifest["nom"]), "on this machine, nothing is sent"),
                        style.dim("Write a message and press enter. /media FILE sends a file, /reset forgets the memory, "
                                  "Ctrl-C leaves."),
                        *([style.dim(f"ctx.db starts with what the last tries left (start over: rm {root / CACHE_DIR}/db.*).")]
                          if _database_marks(root) else []),
                        *([style.dim(f"A reminder (ctx.later) plays after its delay; {_DUE} plays it now.")]
                          if _DUE_EVENT in (manifest.get("evenements") or []) else []),
                        *([style.dim(f"A return address (ctx.callback) is on example.com: {_CALLBACK} BODY_JSON plays the call "
                                     f"of your server, {_CALLBACK} alone its expiry.")]
                          if _CALLBACK_EVENT in (manifest.get("evenements") or []) else []),
                        *_calls_here(style, manifest, args.directory), "", ""]))
    state: Dict[str, Any] = _memory(root).get(sender) or {}
    live = _tui.Live(style, out.show)
    pending: List[Tuple[str, str]] = []
    free = False                                            # the question of `pending` is answered in words
    # The reminders asked with ctx.later, as Technas keeps them: (when it is due, its place in the chain, its data,
    # its key).
    reminders: List[Tuple[float, int, Any, Optional[str]]] = []
    # The return addresses asked with ctx.callback: (when it expires, its place in the chain, its data, its key).
    returns: List[Tuple[float, int, Any, Optional[str]]] = []
    turns = 0
    with_team = False                                       # after a hand-off: the bot is silent, as in production

    def play(event: Dict[str, Any], attempt: int = 0) -> None:
        """One run of the bot, shown as the person lives it. ``attempt``: the place of a reminder in its chain."""
        nonlocal state, pending, turns, with_team, free
        with live.step(f"{_tui.BOT} is writing", transient=True):
            run = run_local(root, event, secrets=secrets, settings=settings)
        turns += 1
        due = event.get("type") in (_DUE_EVENT, _CALLBACK_EVENT)        # played by Technas, not written by the person
        kept = isinstance(run.response, dict) and "etat" in run.response
        lines = (_tui.said(style, event) if due else []) + _tui.answer(style, run.response, event if due else None)
        # The memory goes to the margin with the logs: what the person reads stays on its own.
        aside = [_tui.strip(lines.pop())] if kept else []
        aside += [style.state("log", line) for line in run.logs.splitlines() if line]
        asked = _keyed(run.response, "plus_tard", "dans_s") if run.ok else []
        claimed = _keyed(run.response, "retours", "expire_s") if run.ok else []
        cancel = run.response.get("annuler") if run.ok and isinstance(run.response, dict) else None
        if isinstance(cancel, dict):
            # As Technas reads the answer: what it cancels first, then what it asks.
            gone = sum(_cancelled(waiting, cancel.get(kind)) for waiting, kind in ((reminders, "rappels"), (returns, "retours")))
            aside.append(f"cancelled: {gone} waiting" if gone else "cancelled: nothing was waiting under it")
        if (asked or claimed) and attempt >= _LATER_CHAIN:
            aside.append(style.yellow(f"{style.sign('warning')} this one is the {_LATER_CHAIN}th of its chain: "
                                      "Technas refuses the reminder or return address it asks"))
            asked, claimed = [], []
        for seconds, data, key in asked:
            replaced = _cancelled(reminders, [key]) if key else 0
            seconds = max(seconds, _later_interval(attempt + 1))     # Technas pushes a delay too short for the chain
            reminders.append((time.monotonic() + seconds, attempt + 1, data, key))
            aside.append(f"reminder in {_tui.span_seconds(seconds)}" + (f", replaces {key}" if replaced else "")
                         + f"  ({_DUE} plays it now)")
        for seconds, data, key in claimed:
            replaced = _cancelled(returns, [key]) if key else 0
            returns.append((time.monotonic() + seconds, attempt + 1, data, key))
            aside.append(f"callback waits {_tui.span_seconds(seconds)} at {_LOCAL_CALLBACK}***"
                         + (f", replaces {key}" if replaced else "")
                         + f"  ({_CALLBACK} BODY_JSON plays the call, {_CALLBACK} its expiry)")
        lines += _tui.margin(style, aside)
        rule = f"  {style.dim(style.sign('rule'))} "
        handed = run.ok and _tui.hands_off(run.response) and not (due and with_team)
        lines.append(rule + style.status(run.outcome or ("ok" if run.ok else "failed"),
                                         style.dim(_tui.duration(run.ms)) if run.ms is not None else "",
                                         style.yellow("with your team") if handed else ""))
        if handed:
            with_team = _silence(manifest.get("equipe")) != 0    # 0: the team is told, the bot is never silent
            if not manifest.get("equipe"):
                lines.append(rule + style.yellow(NO_TEAM))
        if not run.ok:
            lines.append(rule + style.yellow(
                f"{style.sign('warning')} nothing is sent: Technas plays it again after 30 s, then 2 min (2 times at most)" if due
                else f"{style.sign('warning')} the person would receive the fallback: "
                     f"{manifest.get('repli') or 'the default sentence of Technas'}"))
        if run.ok and not (due and with_team):
            asked_now = _tui.offered(run.response)
            if asked_now or not due:
                free = _tui.free_text(run.response)
            pending = asked_now or (pending if due else [])
        elif not run.ok and not due:
            pending = []
        if run.ok and kept:
            state = dict(run.response["etat"] or {})
            _remember(root, sender, state)
        if pending and out.keys is None:
            lines += _tui.margin(style, [f"to pick a button, write its number (1 to {len(pending)})"])
        out.show("\n".join(lines + [""]) + "\n")

    def remind(every: bool = False) -> None:
        """Play the reminders that are due (``every``: all of them, now), in the order they fall due."""
        reminders.sort(key=lambda reminder: reminder[0])
        while reminders and (every or reminders[0][0] <= time.monotonic()):
            _, attempt, data, key = reminders.pop(0)
            # After a hand-off the team has the conversation: the bot runs, nothing it returns is sent.
            event = dict(due_event(data, sender, attempt=attempt, name=who, state=state, key=key), can_reply=not with_team,
                         blocked="handed_over" if with_team else None, reply_window_s=0 if with_team else 85500)
            play(event, attempt)
        # A return address nobody called before it expires: played once, expired.
        returns.sort(key=lambda waiting: waiting[0])
        while returns and returns[0][0] <= time.monotonic():
            _, attempt, data, key = returns.pop(0)
            call_back(None, attempt, data, key, expired=True)

    def call_back(body: Any, attempt: int, data: Any, key: Optional[str], expired: bool = False) -> None:
        """Play a return address: called by your server with this body, or expired."""
        event = dict(callback_event(body, data, sender, expired=expired, attempt=attempt, name=who, state=state, key=key),
                     can_reply=not with_team, blocked="handed_over" if with_team else None,
                     reply_window_s=0 if with_team else 85500)
        play(event, attempt)

    try:
        while True:
            remind()
            choice: Optional[str] = None
            text, begun = "", ""
            if pending and out.keys is not None:
                picked, begun = _tui.select(style, out.show, out.stdin, out.keys, "", [title for _, title in pending], who=who)
                if picked is not None:
                    choice, text = pending[picked]          # as WhatsApp sends a button: its title as the text, its id as the choice
            if choice is None:
                out.show(_tui.person(style, who, begun))
                wait = (min(waiting[0] for waiting in reminders + returns) - time.monotonic()
                        if reminders or returns else None)
                line = _tui.read_line(out.stdin, wait)
                if line == _tui.WOKEN:
                    out.show("\n")                    # a reminder is due: it speaks, then the person writes again
                    continue
                if line is None:
                    out.show("\n")
                    break
                text = (begun + line).strip()
                if not text:
                    continue
                if text in ("/quit", "/exit"):
                    break
                if text == _DUE:
                    if not reminders:
                        out.show("\n".join(_tui.margin(style, ["no reminder is waiting: ctx.later(…) asks one"])) + "\n")
                    remind(every=True)
                    continue
                if text.split(None, 1)[0] == _CALLBACK:
                    written = text[len(_CALLBACK):].strip()
                    try:
                        body = json.loads(written) if written else None
                    except ValueError:
                        out.show("\n".join(_tui.margin(style, [style.yellow(
                            f"{style.sign('warning')} {_CALLBACK} is followed by the body your server sends, as JSON: "
                            f"{_CALLBACK} {{\"ok\": true}}")])) + "\n")
                        continue
                    if not returns:
                        out.show("\n".join(_tui.margin(style, ["no return address is waiting: ctx.callback(…) asks one"]))
                                 + "\n")
                        continue
                    returns.sort(key=lambda waiting: waiting[0])
                    _, attempt, data, key = returns.pop(0)
                    try:
                        call_back(body, attempt, data, key, expired=not written)
                    except FunctionsError as error:
                        returns.append((time.monotonic() + 60, attempt, data, key))
                        out.show("\n".join(_tui.margin(style, [style.yellow(f"{style.sign('warning')} {error.message}")]))
                                 + "\n")
                    continue
                if text == "/reset":
                    state, pending, reminders[:], returns[:] = {}, [], [], []
                    _remember(root, sender, None)
                    out.show("\n".join(_tui.margin(style, [style.state("memory", "forgotten")])) + "\n")
                    continue
                if text == _HANDBACK:
                    out.show("\n".join(_tui.margin(style, [style.state("handed back", "the bot answers again") if with_team
                                                           else "no one is with your team: the bot answers"])) + "\n")
                    with_team = False
                    continue
            if with_team:
                # Not played: in production the bot is silent for this person, and the team reads what they write.
                out.show("\n".join(_tui.margin(style, [f"with your team: the bot stays silent  ({_HANDBACK} gives it back)"])
                                   + [""]) + "\n")
                continue
            if choice is None and pending and out.keys is None and text.isdigit() and 1 <= int(text) <= len(pending):
                choice, text = pending[int(text) - 1]           # no keys to read one by one: the number of the button
            media: Optional[str] = None
            if choice is None and text.split(None, 1)[0] == _MEDIA:
                media, text = _attached(text)
            typed: Optional[str] = None
            if choice is None and media is None and pending and not free:
                # As on WhatsApp: the title of a button written instead of tapped is read as the tap (no AI).
                found = _typed_choice.match(text, [_typed_choice.Option(i, t) for i, t in pending])
                if found is not None:
                    choice, typed, text = found.option.id, text, found.option.title
                    out.show("\n".join(_tui.margin(style, [f"typed, read as the button [ {text} ] (as on WhatsApp)"]))
                             + "\n")
            try:
                event = message_event(text, sender, who, choice=choice, state=state, media=media or None,
                                      choice_typed=typed)
                if media is not None:
                    if not media:
                        raise FunctionsError("usage", f"{_MEDIA} is followed by the path of a file, then its caption if "
                                                      f"it has one: {_MEDIA} ./photo.jpg Ma facture")
                    out.show("\n".join(_tui.said(style, event)) + "\n")     # what the bot receives: kind, name, weight
                play(event)
            except FunctionsError as error:
                if media is None:
                    raise
                out.show("\n".join(_tui.margin(style, [style.yellow(f"{style.sign('warning')} {error.message}")]) + [""]) + "\n")
                continue
    except (KeyboardInterrupt, EOFError):
        out.show("\n")
    out.show(style.dim(style.state("Conversation over", f"{turns} message{'' if turns == 1 else 's'}",
                                   f"next: technas check {args.directory}")) + "\n")
    return 0


#: In `technas chat`, the line that sends a file: /media ./photo.jpg Ma facture
_MEDIA = "/media"
#: In `technas chat`, the line that gives the conversation back to the bot after a hand-off.
_HANDBACK = "/handback"
#: In `technas chat`, the line that plays now the reminders asked with ctx.later, without waiting for their delay.
_DUE = "/due"
#: In `technas chat`, the line that plays the call of a server to a return address (ctx.callback); alone, its expiry.
_CALLBACK = "/callback"
#: In `technas chat`, where a return address points: a pretend address on example.com, nothing listens there.
_LOCAL_CALLBACK = "https://example.com/technas/callbacks/"


def _keyed(response: Any, field: str, seconds: str) -> List[Tuple[int, Any, Optional[str]]]:
    """What an answer asks under ``plus_tard`` or ``retours``: (seconds, data, key), in order."""
    asked = response.get(field) if isinstance(response, dict) else None
    return [(int(one.get(seconds) or 0), one.get("data"), one.get("cle") if isinstance(one.get("cle"), str) else None)
            for one in asked if isinstance(one, dict)] if isinstance(asked, list) else []


def _cancelled(waiting: List[Tuple[float, int, Any, Optional[str]]], which: Any) -> int:
    """Take out of ``waiting`` what ``which`` names: ``True`` (all), or a list of keys. Returns how many went."""
    if which is not True and not isinstance(which, list):
        return 0
    kept = [one for one in waiting if not (which is True or one[3] in which)]
    gone = len(waiting) - len(kept)
    waiting[:] = kept
    return gone


def _later_interval(attempt: int) -> int:
    """The shortest delay Technas lets a reminder of this place in its chain wait."""
    return next((seconds for up_to, seconds in LATER_INTERVALS if attempt <= up_to), LATER_INTERVALS[-1][1])
#: A reminder asked with ctx.later, and how many of them follow one another from one message.
_DUE_EVENT, _LATER_CHAIN = "task.due", MAX_LATER_CHAIN
#: A return address asked with ctx.callback, called or expired.
_CALLBACK_EVENT = "task.callback"


def _attached(line: str) -> Tuple[str, str]:
    """(the path, the caption) of a `/media` line. A path with spaces is written between quotes."""
    try:
        words = shlex.split(line)[1:]
    except ValueError:
        words = line.split()[1:]
    return (os.path.expanduser(words[0]) if words else ""), " ".join(words[1:])


_size = _functions._size

#: The steps of check, deploy and upgrade, as the person reads them.
#: The same steps for a web app (technas.web).
_READ_THE_APP = "Read the app"
_STEPS = {"read": "Read the bot", "install": "Install the packages", "pack": "Pack", "send": "Send", "serve": "Put in service",
          "key": "Store the key", "latest": "Read the latest version", "upgrade": "Install with pip"}
#: One of these ends a deploy. Never with --json, never with TECHNAS_PLAIN=1.
_CLOSING = ("It is live. WhatsApp will not know what hit it.",
            "In service. Go write it a message, it gets lonely.",
            "Shipped. The bot says thanks, in under three seconds.",
            "Deployed. No server was harmed: there was none to mind.",
            "Up and answering. You may now take the credit.",
            "Live. If it misbehaves: technas rollback, and nobody saw a thing.")


class _Steps(_functions._Watch):
    """Draws what check and deploy are doing: one line per step, live in a terminal."""

    def __init__(self, out: _Out, web: bool = False) -> None:
        self._out = out
        self._live = _tui.Live(out.style, out.show)
        self._step: Optional[_tui.Step] = None
        self._labels = {**_STEPS, "read": _READ_THE_APP} if web else _STEPS

    @contextlib.contextmanager
    def step(self, key: str) -> Iterator[None]:
        with self._live.step(self._labels.get(key, key)) as step:
            self._step = step
            try:
                yield
            finally:
                self._step = None

    def note(self, text: str) -> None:
        if self._step is not None:
            self._step.note(text)

    def detail(self, *parts: str) -> None:
        if self._step is not None:
            style = self._out.style
            # The first part of what was read is the name of the bot: a name is bold.
            first = style.bold(parts[0]) if len(parts) > 1 and parts[0] else (parts[0] if parts else "")
            self._step.detail(style.state(first, *parts[1:]))

    def untimed(self) -> None:
        if self._step is not None:
            self._step.timed = False

    def weigh(self, size: int, files: int) -> None:
        style = self._out.style
        if self._step is not None:
            self._step.detail(style.state(f"{_tui.bar(style, size, MAX_ARCHIVE_BYTES)} {_size(size)} of {_size(MAX_ARCHIVE_BYTES)}",
                                          f"{files} files"))

    def shown(self) -> None:
        """The command worked: the steps held (when nothing could be redrawn) are written now."""
        self._live.flush()


class _Silent(_functions._Watch):
    def shown(self) -> None:
        pass


def _holds_web_app(directory: Any) -> bool:
    """True when the code of this folder is written with technas.web: what check and deploy read is then an app."""
    try:
        return bool(_functions._uses_web_module(Path(directory)))
    except Exception:
        return False


def _watch(out: _Out, directory: Any = None) -> Any:
    return _Silent() if out.as_json else _Steps(out, directory is not None and _holds_web_app(directory))


def _team_row(style: _tui.Style, manifest: Mapping[str, Any]) -> Tuple[str, str]:
    """The row of check and deploy that says who is told at a hand-off."""
    team = manifest.get("equipe")
    email = team.get("email") if isinstance(team, Mapping) else None
    number = team.get("whatsapp") if isinstance(team, Mapping) else None
    if not email and not number:
        return ("team", style.yellow(TEAM_NONE))
    minutes = _silence(team)
    silence = "" if minutes is None else ", never silent" if minutes == 0 else f", silent {minutes} min"
    if not number:
        return ("team", f"{email} (told by e-mail at each hand-off){silence}")
    told = f"+{number} (WhatsApp when its 24 h window is open)"
    if not email:
        return ("team", told + silence)
    return ("team", f"{email} · {told}, {'first' if team.get('avis') == 'le_premier' else 'both'}{silence}")


def _by_ai(manifest: Mapping[str, Any]) -> bool:
    """True when our AI answers the voice calls of this bot (Bot(…, calls=Calls.AI))."""
    calls = manifest.get("appels")
    return isinstance(calls, Mapping) and calls.get("mode") == "ia"


def _calls_row(manifest: Mapping[str, Any]) -> List[Tuple[str, str]]:
    """The row of check and deploy that says who answers the phone. No row when the bot takes no call."""
    keys = "call.keys" in (manifest.get("evenements") or [])
    camera = manifest.get("camera") if isinstance(manifest.get("camera"), Mapping) else {}
    video = ("; in a video call your code sees an image of the camera every "
             f"{camera.get('intervalle_s', 5)} s (on_call_video)" if "call.video" in (manifest.get("evenements") or []) else "")
    video += ("; your code is told when the caller turns the camera off or back on (on_call_camera)"
              if "call.camera" in (manifest.get("evenements") or []) else "")
    video += ("; your code is told when the caller mutes the microphone or opens it again (on_call_microphone)"
              if "call.microphone" in (manifest.get("evenements") or []) else "")
    video += ("; your code is told when the caller cuts the assistant off (on_call_interrupted)"
              if "call.interrupted" in (manifest.get("evenements") or []) else "")
    video += ("; your code may show an image in a video call on Technas Chat (call_show)"
              if "call.show" in (manifest.get("evenements") or []) else "")
    stream = manifest.get("flux") if isinstance(manifest.get("flux"), Mapping) else {}
    if "call.stream" in (manifest.get("evenements") or []):
        carried = " and ".join(what for what, there in (("the sound", stream.get("audio", True)),
                                                        (f"{stream.get('images_par_s', 5)} images a second", stream.get("video"))) if there)
        incoming = stream.get("entrant") if isinstance(stream.get("entrant"), Mapping) else {}
        sent = " and ".join(what for what, there in (("sound", incoming.get("audio")), ("images", incoming.get("video"))) if there)
        if carried or not sent:
            video += (f"; your server reads {carried or 'the stream'} of each call live (call_stream)"
                      + (", and the caller is told first that the call is listened to" if stream.get("audio", True) else ""))
        if sent:
            video += f"; your server may send {sent} into each call (call_stream)"
            if incoming.get("coupure") is False:
                video += ", and its sound keeps playing when the caller cuts in (interruptible=False)"
    if _by_ai(manifest):
        tools = len(manifest.get("outils") or [])
        carried = ([f"your {tools} tool{'' if tools == 1 else 's'}"] if tools else []) \
            + (["your instructions"] if manifest.get("consignes") else [])
        return [("calls", "our AI answers the phone with " + " and ".join(carried)
                 + ("; your code answers the keys pressed (on_call_keys)" if keys else "") + video)]
    if "call.speech" in (manifest.get("evenements") or []):
        return [("calls", "your code answers each turn (on_call_speech)"
                 + (" and the keys pressed (on_call_keys)" if keys else "") + video)]
    return []


def _later_row(manifest: Mapping[str, Any], deployed: bool = False) -> List[Tuple[str, str]]:
    """The rows of check and deploy for a bot called back by its reminders (ctx.later, on_due) or by a server of
    yours (ctx.callback, on_callback). No row without them."""
    rows = [("reminders", "your code is called back after ctx.later (on_due); played again 2 times at most if it fails")] \
        if _DUE_EVENT in (manifest.get("evenements") or []) else []
    if _CALLBACK_EVENT in (manifest.get("evenements") or []):
        rows.append(("callbacks", "a server of yours calls the address of ctx.callback once, or it expires "
                                  "(on_callback)"))
    return rows


def _calls_here(style: _tui.Style, manifest: Mapping[str, Any], directory: Any) -> List[str]:
    """One dim line for a bot whose calls are answered by our AI: what can be played on this machine."""
    if not _by_ai(manifest):
        return []
    return [style.dim(_CALLS_HERE.format(directory=directory))]


#: What `run` and `chat` say, once, of a bot whose calls are led by our AI: what is played on this machine.
_CALLS_HERE = ("calls: our AI answers the phone with the tools of this bot. Play a tool here: technas run {directory} "
               "--tool NAME --arg KEY=VALUE. The voice itself is not simulated.")
#: The same for `invoke`, said when Technas refuses a turn of a call: the bot in service may be one whose calls
#: are led by our AI.
_CALLS_IN_SERVICE = ("When our AI answers the phone (calls=Calls.AI), no call turn reaches your code. Play a tool of the "
                     "version in service: technas invoke {name} --tool NAME --arg KEY=VALUE. The voice itself is not simulated.")


def _check(args: argparse.Namespace, out: _Out) -> int:
    style = out.style
    watch = _watch(out, args.directory)
    found = _functions._check(args.directory, not args.no_cache, watch)
    watch.shown()
    manifest = found.manifest
    if isinstance(manifest.get("web"), dict):
        return _check_web(args, out, found)
    tools = [f"{tool['nom']}({', '.join((tool.get('parametres') or {}).get('properties') or {})})"
             for tool in manifest.get("outils") or []]
    steps = [event for event in manifest.get("evenements") or [] if event.startswith("ai.")]
    rows = [("runtime", f"{manifest['runtime']} ({manifest['entree']})"),
            ("events", ", ".join(manifest.get("evenements") or ["whatsapp.message"])),
            ("tools", ", ".join(tools) or "none"),
            ("timeout", f"{manifest.get('delai_s', 3):g} s"),
            ("network", ", ".join(manifest.get("reseau") or []) or "no host named"),
            ("clock", f"{manifest.get('fuseau') or 'the time zone of each number'}, language {manifest.get('langue') or 'not set'}"),
            ("fallback", manifest.get("repli") or "the default sentence of Technas"),
            *_calls_row(manifest),
            *_later_row(manifest),
            *([("ai", "your code steps in: " + ", ".join(event[len("ai."):] for event in steps))] if steps else []),
            *([("instructions", "yes")] if manifest.get("consignes") else []),
            *([("media", f"received (kept {MEDIA_KEPT_HOURS} h, link valid {MEDIA_LINK_MINUTES} min)")]
              if manifest.get("medias") else []),
            _team_row(style, manifest),
            ("sdk", "the whole SDK is packed; deploy stores TECHNAS_SECRET for ctx.technas" if found.sdk
             else "technas.bot only (Bot(…, sdk=True) adds ctx.technas)"),
            ("archive", f"{found.files} files, {_size(found.size)} of {_size(MAX_ARCHIVE_BYTES)}")]
    lines = ["", f"{style.done()} {style.bold(manifest['nom'])} is ready to deploy. Nothing was sent."] + _tui.table(style, rows)
    lines += [f"{style.warning()} {warning}" for warning in found.warnings]
    lines.append(style.dim(f"Next: technas deploy {args.directory}"))
    out.say("\n".join(lines), {"ok": True, "manifest": manifest, "archive": {"bytes": found.size, "files": found.files},
                               "sdk": found.sdk, "warnings": found.warnings})
    return 0


def _web_rows(style: _tui.Style, web: Mapping[str, Any]) -> List[Tuple[str, str]]:
    """What check and deploy say of the routes and of the origins of a web app."""
    routes = [r for r in web.get("routes") or [] if isinstance(r, Mapping)]
    origins = [str(o) for o in web.get("origines") or []]
    return [("routes", ", ".join(f"{route.get('method')} {route.get('path')}" for route in routes) or "none"),
            ("origins", _origins_said(origins))]


def _check_web(args: argparse.Namespace, out: _Out, found: Any) -> int:
    style, manifest = out.style, found.manifest
    rows = [("runtime", f"{manifest['runtime']} ({manifest['entree']})"),
            ("events", ", ".join(manifest.get("evenements") or [])),
            *_web_rows(style, manifest["web"]),
            ("timeout", f"{manifest.get('delai_s', 3):g} s"),
            ("network", ", ".join(manifest.get("reseau") or []) or "no host named"),
            ("clock", f"{manifest.get('fuseau') or 'UTC'}, language {manifest.get('langue') or 'not set'}"),
            ("limits", _WEB_LIMITS_ROW),
            ("sdk", "the whole SDK is packed; deploy stores TECHNAS_SECRET for ctx.technas" if found.sdk
             else "technas.web only (App(name, sdk=True) adds ctx.technas)"),
            ("archive", f"{found.files} files, {_size(found.size)} of {_size(MAX_ARCHIVE_BYTES)}")]
    lines = ["", f"{style.done()} {style.bold(manifest['nom'])} is ready to deploy. Nothing was sent."] + _tui.table(style, rows)
    lines += [f"{style.warning()} {warning}" for warning in found.warnings]
    lines.append(style.dim(f"Next: technas deploy {args.directory}"))
    out.say("\n".join(lines), {"ok": True, "manifest": manifest, "archive": {"bytes": found.size, "files": found.files},
                               "sdk": found.sdk, "warnings": found.warnings})
    return 0


def _first_request(routes: Any) -> str:
    """The first request worth a try: a GET without a parameter when the app has one."""
    found = [(str(r.get("method")), str(r.get("path"))) for r in routes or [] if isinstance(r, Mapping)]
    plain = [(m, p) for m, p in found if "{" not in p]
    method, path = next(((m, p) for m, p in plain if m == "GET"), (plain or found or [("GET", "/")])[0])
    return f"--{method.lower()} {path}"


def _guide_command(args: argparse.Namespace, out: _Out) -> int:
    parser = _parser()
    out.say(_tui.guide(out.style, _guide.text(parser).rstrip("\n")), _guide.data(parser) if out.as_json else None)
    return 0


#: The commands of the help, by what one does with them: (name and arguments, what it does).
GROUPS: Tuple[Tuple[str, str, Tuple[Tuple[str, str], ...]], ...] = (
    ("Write", "on this machine, no secret", (
        ("guide", "the whole guide: steps, classes, commands, limits, errors"),
        ("init [directory] [--runtime node|python] [--name NAME] [--more|--menu]",
         "create technas.json and a bot (never replaces a file); --more: every case, commented.\n"
         "--menu: a menu with a sub-menu and its tests, the shortest start\n"
         "Without argument, on a terminal: it asks\n"
         "--web: a web app instead of a bot (a request comes in, JSON goes out), with its tests"),
        ("mcp", "serve these commands to a coding agent, as an MCP server"))),
    ("Try", "on this machine, no secret (invoke: the version in service)", (
        ("run [directory] --message \"42\"",
         "play the bot once here, shown as a conversation (also --choice ID, --tool NAME --arg KEY=VALUE, --raw)\n"
         "a file, a quote, a place: --media FILE [--message \"CAPTION\"], --reply-to ID, --location LAT,LON\n"
         "a voice call: --call-start, --call-speech \"TEXT\", --call-keys 1234 [--keys-end timeout],\n"
         "--call-end [--reason silence]\n"
         "a video call, an image of the camera: --call-video FILE.jpg [--video-at 12.5]\n"
         "a video call, the camera turned off or back on: --call-camera off [--camera-at 12.5]\n"
         "a call, the microphone muted or opened again: --call-microphone off [--microphone-at 12.5]\n"
         "a call, the caller cuts the assistant off: --call-interrupted [--interrupted-at 12.5]\n"
         "the live stream of a call, served here for your reader: --call-stream [--stream-audio hello.wav]\n"
         "[--stream-video face.jpg] [--stream-seconds 10] [--stream-port 8788] (run only)\n"
         "around the AI: --before-reply \"TEXT\", --tool-call NAME --arg KEY=VALUE,\n"
         "--after-reply \"ANSWER\" [--message \"QUESTION\"], --unknown \"TEXT\" [--reason off]\n"
         "a reminder asked with ctx.later: --due '{\"job\": \"a1\"}' [--attempt 2] [--channel call]\n"
         "a return address of ctx.callback: --callback '{\"ok\": true}' --data '{\"job\": \"a1\"}',\n"
         "or --callback --expired --data '{\"job\": \"a1\"}'\n"
         "a web app: --web [--port 8787] serves it here, one line per request;\n"
         "--get PATH, --post PATH --data '{…}' (also --put, --patch, --delete) play one request"),
        ("chat [directory]", "talk to the bot here, live: write, pick a button, send a file (/media FILE),\n"
                             "see its memory and its journal; a reminder plays after its delay, /due plays it now;\n"
                             "/callback BODY_JSON plays the call of your server to ctx.callback, /callback its expiry"),
        ("check [directory]", "everything deploy checks, without sending"),
        ("menus record [directory] --dry-run",
         "the menus of calls to record, then --voice marin --base-url https://…: record them (AI credits)"),
        ("invoke <name> --message \"42\"",
         "run the hosted bot once (also --choice ID, --tool NAME --arg KEY=VALUE, --raw, or '<json>',\n"
         "--media https://… for a file, and the same --reply-to, --location, --call-*, --due, --callback and AI\n"
         "options as run)\n"
         "a web app: --get PATH, --post PATH --data '{…}' (also --put, --patch, --delete)"))),
    ("Connect", "this machine to your app, once", (
        ("login <code>", "paste the line of the Console (Developers › Keys): a key for this machine is kept\n"
                         f"in ~/.technas, readable by you alone. In a CI, set {SECRET_ENVS[0]} instead: it always wins"),
        ("logout", "revoke the key of this machine and forget it (--keep-key: only forget it here)"))),
    ("Ship", "at Technas, once connected", (
        ("deploy [directory]", "put the code of a folder in service, as a new version"),
        ("secrets set <name> <KEY>", "set a secret: the value is read on standard input, never an argument"),
        ("secrets unset <name> <KEY>", "remove a secret"),
        ("secrets list <name>", "the names of the secrets (never their values)"),
        ("settings set <name> <setting> <value>", "change a setting of the bot (ctx.settings), without deploying"),
        ("settings unset <name> <setting>", "give a setting back its default"),
        ("settings list <name>", "the settings of the bot: type, choices, default, value now"),
        ("channels connect <name> <instagram|messenger|whatsapp> --return-url URL",
         "a link that connects an Instagram account or a Facebook page to the bot"),
        ("channels disconnect <name> <channel> <account>", "the bot answers nothing on this account any more"),
        ("channels list <name>", "the Instagram accounts and Facebook pages connected to the bot"),
        ("profile get <name> <number>", "what a bot keeps of one person (ctx.profile)"),
        ("profile delete <name> <number>", "forget what a bot keeps of one person"),
        ("profile export <number>", "what each bot of the app keeps of one person"),
        ("profile erase <number>", "forget one person in every bot of the app"),
        ("promote <name> --from internal|external", "move a tested version up: internal, external, then production"),
        ("rollback <name> [version]", "put an earlier version back in service (default: the previous one)"),
        ("remove <name>", "delete a bot, its versions and its secrets"))),
    ("Watch", "at Technas, once connected", (
        ("list", "your bots"),
        ("versions <name>", "the versions kept for a bot"),
        ("tracks <name> [--add NUMBER]", "the tests of a bot: versions, testers, link, what the testers wrote"),
        ("logs <name> [-n 20] [--follow]", "the last runs of a bot; --follow keeps watching"),
        ("handoffs", "who the bot handed over to your team, and whether it is silent for them"),
        ("handback <number> | --all", "give a conversation back to the bot: it answers this person again"),
        ("phone", "the phone numbers your bot answers calls on"),
        ("upgrade [--check]", "install the latest version of technas (--check: only say whether one exists)"))),
)
_HELP_EXAMPLES = ("technas init my_bot --more", "technas chat my_bot", "technas login 4821-7391-0264", "technas run my_bot --message \"42\"",
                  "technas run my_bot --media ./photo.jpg --message \"Ma facture\"",
                  "technas run my_bot --call-speech \"Où est ma commande ?\"",
                  "technas run my_bot --tool-call rembourser --arg montant=150", "technas deploy my_bot",
                  "technas logs my_bot --follow", "technas init my_api --web", "technas run my_api --web",
                  "technas invoke my_api --get /api/tarifs")
_HELP_OPTIONS = (("--json", "print data as JSON (errors too): never coloured"),
                 ("--no-color", "no colour (also: NO_COLOR, TERM=dumb, CI, or an output that is not a terminal)"),
                 ("--version", "print the version"),
                 ("-h, --help", "print this help; after a command, its options and examples: technas run --help"))


def _help_text(style: _tui.Style) -> str:
    return "\n".join(_tui.help_page(style, __version__, GROUPS, _HELP_OPTIONS, _HELP_EXAMPLES))


def _help(out: _Out) -> int:
    print(_help_text(out.style), file=out._stdout)
    return 0


# ── The commands that call Technas ───────────────────────────────────────────────────────────

def _deploy(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    style = out.style
    watch = _watch(out, args.directory)
    fn, sdk = functions._deploy(args.directory, not args.no_cache, not args.no_key, watch, args.note, args.track)
    watch.shown()
    rows = ([("events", ", ".join(fn.events))] if fn.events else []) + ([("tools", ", ".join(fn.tools))] if fn.tools else [])
    if fn.timeout_s is not None:
        rows.append(("timeout", f"{fn.timeout_s:g} s"))
    if fn.instructions:
        rows.append(("instructions", "yes"))                 # that there are some, never their text
    web = watch.manifest.get("web") if watch.manifest is not None else None
    deployed = style.state(style.bold(fn.name), f"v{fn.version}" if fn.version is not None else "no version", fn.runtime or "-")
    if isinstance(web, Mapping):
        # A web app: its routes, who may read it from a browser, and the address visitors call.
        url = fn.web.url if fn.web is not None else None
        rows = ([("events", ", ".join(fn.events))] if fn.events else []) + _web_rows(style, web)
        if fn.timeout_s is not None:
            rows.append(("timeout", f"{fn.timeout_s:g} s"))
        rows.append(("address", url or style.yellow("not given by Technas yet: technas list shows it")))
        lines = ["", f"{style.done()} Deployed {deployed}"] + _tui.table(style, rows)
        if sdk and KEY_SECRET in fn.secrets:
            lines.append(f"{KEY_SECRET} stored as a secret of this app, so ctx.technas works")
        elif sdk:
            lines.append(f"{style.warning()} {KEY_SECRET} is not a secret of this app yet, and ctx.technas needs it: "
                         f"technas secrets set {fn.name} {KEY_SECRET}")
        lines.append("Try it: " + style.bold(f"technas invoke {fn.name} {_first_request(web.get('routes'))}"))
        first = next((str(r.get("path")) for r in web.get("routes") or [] if isinstance(r, Mapping)
                      and r.get("method") == "GET" and "{" not in str(r.get("path"))), None)
        if url and first:
            lines.append("From anywhere: " + style.bold(f"curl {url.rstrip('/')}{first}"))
        out.say("\n".join(lines), fn)
        return 0
    if watch.manifest is not None:
        rows += _calls_row(watch.manifest)                   # from the folder too: who answers the phone
        rows += _later_row(watch.manifest, deployed=True)
        rows.append(_team_row(style, watch.manifest))        # from the folder: Technas never gives the address back
    if args.track in ("internal", "external"):
        rows.append(("track", f"{args.track} test: production has not moved"))
    lines = ["", f"{style.done()} Deployed {deployed}"] + (_tui.table(style, rows) if rows else [])
    if sdk and KEY_SECRET in fn.secrets:
        lines.append(f"{KEY_SECRET} stored as a secret of this bot, so ctx.technas works")
    elif sdk:
        lines.append(f"{style.warning()} {KEY_SECRET} is not a secret of this bot yet, and ctx.technas needs it: "
                     f"technas secrets set {fn.name} {KEY_SECRET}")
    lines.append("Try it: " + style.bold(f"technas invoke {fn.name} --message \"42\""
                                         + (f" --track {args.track}" if args.track in ("internal", "external") else "")))
    if args.track in ("internal", "external"):
        lines.append("When it is good: " + style.bold(f"technas promote {fn.name} --from {args.track}"))
    closing = _tui.closing(style, _CLOSING)
    if closing:
        lines.append(closing)
    out.say("\n".join(lines), fn)
    return 0


def _list(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    found = functions.list()
    out.say("\n".join(_summary(fn, out.style) for fn in found) or "No function yet. Start with: technas init", found)
    return 0


def _versions(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    fn = functions.get(args.name)
    lines = [f"v{v.version}  {_when(v.created_at)}  {(v.digest or '-')[:12]}{'  ' + out.style.green('in service') if v.active else ''}"
             f"{'  ' + ' '.join(v.note.split()) if v.note else ''}"
             for v in fn.versions]
    out.say("\n".join(lines) or f"{fn.name} has no version", fn.versions)
    return 0


def _rollback(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    fn = functions.rollback(args.name, args.version)
    out.say(f"{out.style.bold(fn.name)} is back on v{fn.version}", fn)
    return 0


def _tracks_text(name: str, tracks: Tracks, style: _tui.Style) -> str:
    def test(track: TestTrack) -> str:
        if track.version is None:
            return "no version"
        said = f"v{track.version}  {len(track.testers)}/{track.max_testers} testers  {track.stats.messages} messages in 30 days"
        return said + ("  ended" if track.ended else f"  until {_when(track.ends_at)}" if track.ends_at else "")
    rows = [("internal", test(tracks.internal)), ("external", test(tracks.external)),
            ("production", f"v{tracks.production}" if tracks.production is not None else "no version: testers only")]
    if tracks.external.link:
        rows.append(("link", tracks.external.link))
    elif tracks.external.code:
        rows.append(("to join", f"write « test {tracks.external.code} » to the bot"))
    lines = [style.bold(name)] + _tui.table(style, rows)
    lines += [f"v{said.version}  {_when(said.at)}  {' '.join(said.text.split())}" for said in tracks.feedback]
    return "\n".join(lines)


def _tracks(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    tracks = functions.add_testers(args.name, args.add) if args.add else functions.tracks(args.name)
    out.say(_tracks_text(args.name, tracks, out.style), tracks)
    return 0


def _promote(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    # Without --to: one step up, never straight from the internal test to everyone.
    target = args.to or ("external" if args.source == "internal" else "production")
    tracks = functions.promote(args.name, args.source, target)
    version = tracks.production if target == "production" else tracks.external.version
    who = "in production, for everyone" if target == "production" else "in the external test"
    out.say(f"{out.style.bold(args.name)} v{version} is now {who}", tracks)
    return 0


def _remove(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    removed = functions.remove(args.name)
    out.say(f"Removed {out.style.bold(args.name)}", {"removed": removed})
    return 0


def _read_secret(key: str, stdin: TextIO, ask: Callable[[str], str]) -> str:
    if stdin.isatty():
        value = ask(f"Value of {key} (hidden): ")
    else:
        value = stdin.read()
        # One trailing line break is the terminal's, not the secret's.
        value = value[:-1] if value.endswith("\n") else value
        value = value[:-1] if value.endswith("\r") else value
    if not value:
        raise _Usage("no value received: pipe it on standard input, e.g. `technas secrets set NAME KEY < key.txt`")
    return value


def _show_settings(name: str, settings: Sequence[Any]) -> str:
    if not settings:
        return (f"{name} declares no setting: add Bot(…, settings=[Setting(\"images\", default=\"couleur\")]) and "
                "deploy it once")
    lines = []
    for x in settings:
        allowed = f" (one of {', '.join(json.dumps(c, ensure_ascii=False) for c in x.choices)})" if x.choices else f" ({x.type})"
        lines.append(f"{x.name} = {json.dumps(x.value, ensure_ascii=False)}"
                     + ("" if x.is_set else " (default)") + allowed)
    return "\n".join(lines)


def _settings_wire(settings: Sequence[Any]) -> List[Dict[str, Any]]:
    return [{"name": x.name, "type": x.type, "choices": x.choices, "default": x.default, "description": x.description,
             "value": x.value, "set": x.is_set} for x in settings]


def _settings(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    if args.action == "list":
        found = functions.settings.list(args.name)
        out.say(_show_settings(args.name, found), {"settings": _settings_wire(found)})
        return 0
    if args.action == "set":
        if args.value is None:
            raise _Usage("a value is missing: technas settings set NAME SETTING VALUE (technas settings unset to go back "
                         "to the default)")
        declared = next((x for x in functions.settings.list(args.name) if x.name == args.setting), None)
        found = functions.settings.set(args.name, args.setting,
                                       _as_declared({"type": declared.type} if declared else None, args.value))
        verb = "set"
    else:
        found = functions.settings.unset(args.name, args.setting)
        verb = "back to its default"
    now = next((x for x in found if x.name == args.setting), None)
    said = f" = {json.dumps(now.value, ensure_ascii=False)}" if now is not None else ""
    out.say(f"{args.setting} {verb} on {args.name}{said}. The next event of the bot carries it, no deploy needed.",
            {"settings": _settings_wire(found)})
    return 0


_CHANNEL_NAMES = {"instagram": ("Instagram", "Instagram account"), "messenger": ("Messenger", "Facebook page"),
                  "whatsapp": ("WhatsApp", "WhatsApp number")}


def _lasts(seconds: int) -> str:
    """How long a link stays valid, in the largest whole unit: ``30 minutes``, ``2 hours``, ``90 seconds``."""
    for size, unit in ((3600, "hour"), (60, "minute")):
        if seconds >= size and seconds % size == 0:
            return f"{seconds // size} {unit}" + ("" if seconds == size else "s")
    return f"{seconds} seconds"


def _account_wire(account: Any) -> Dict[str, Any]:
    return {"channel": str(account.channel), "account": account.account, "name": account.name,
            "function": account.function, "open": account.open, "connected_at": account.connected_at,
            "quiet_after_team_reply_min": account.quiet_after_team_reply_min, "reference": account.reference}


def _show_accounts(name: str, accounts: Sequence[Any]) -> str:
    if not accounts:
        return (f"{name} has no account connected. Ask for a link: technas channels connect {name} instagram "
                "--return-url https://example.com/connected")
    lines = []
    for x in accounts:
        quiet = ("" if x.quiet_after_team_reply_min is None
                 else f"  silent {x.quiet_after_team_reply_min} min after a reply of the team")
        lines.append(f"{str(x.channel):<10} {x.name or '-'} ({x.account})  {'open' if x.open else 'not open'}{quiet}"
                     + (f"  reference {x.reference}" if x.reference else ""))
    return "\n".join(lines)


def _channels(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    if args.action == "list":
        found = functions.channels.list(args.name)
        out.say(_show_accounts(args.name, found), {"accounts": [_account_wire(x) for x in found]})
        return 0
    if args.action == "disconnect":
        gone = functions.channels.disconnect(args.name, args.channel, args.account)
        out.say(f"{args.name}: {args.account} is disconnected from {_CHANNEL_NAMES[args.channel][0]}" if gone
                else f"{args.account} is not connected to {args.name} on {_CHANNEL_NAMES[args.channel][0]}",
                {"disconnected": gone})
        return 0
    if args.return_url is None:
        raise _Usage("--return-url is missing: the page of yours the person lands on afterwards, e.g. technas channels "
                     f"connect {args.name} {args.channel} --return-url https://example.com/connected")
    quiet = None if args.quiet_after_team_reply is None else timedelta(minutes=args.quiet_after_team_reply)
    link = functions.channels.link(args.name, args.channel, return_url=args.return_url, expires_in=args.expires_in,
                                   reference=args.reference, quiet_after_team_reply=quiet)
    where, account = _CHANNEL_NAMES[args.channel]
    results = ", ".join(member.value for member in _functions.ChannelLinkResult)
    out.say(f"Send this link to the owner of the {account}: they open this link to connect it to {args.name} on "
            f"{where}. It is valid for {_lasts(link.expires_in)}.\n{link.url}\n"
            f"Your return page then receives ?channel={args.channel}&result=… ({results}).",
            {"url": link.url, "expires_in": link.expires_in, "channel": str(link.channel), "function": link.function})
    return 0


def _profile(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    if args.action == "get":
        found = functions.profiles.get(args.name, args.number)
        out.say(json.dumps(found, ensure_ascii=False, indent=2) if found else f"{args.name} keeps nothing of this person",
                {"profile": found})
    elif args.action == "delete":
        gone = functions.profiles.delete(args.name, args.number)
        out.say(f"{args.name}: profile of this person deleted" if gone else f"{args.name} kept nothing of this person",
                {"deleted": gone})
    elif args.action == "export":
        found = functions.profiles.export(args.name)
        out.say(json.dumps(found, ensure_ascii=False, indent=2) if found else "no bot keeps anything of this person",
                {"profiles": found})
    else:
        gone = functions.profiles.erase(args.name)
        out.say(f"forgotten in {len(gone)} bot(s): {', '.join(gone)}" if gone else "no bot kept anything of this person",
                {"deleted": gone})
    return 0


def _secrets(args: argparse.Namespace, out: _Out, functions: Functions, stdin: TextIO, ask: Callable[[str], str]) -> int:
    if args.action == "list":
        names = functions.get(args.name).secrets
        out.say("\n".join(names) or f"{args.name} has no secret", {"secrets": names})
        return 0
    if args.action == "set":
        value = _read_secret(args.key, stdin, ask)
        out.hide(value)
        names = functions.secrets.put(args.name, {args.key: value})
        verb = "set"
    else:
        names = functions.secrets.put(args.name, {args.key: None})
        verb = "unset"
    out.say(f"{args.key} {verb} on {args.name}. Secrets: {', '.join(names) or 'none'}", {"secrets": names})
    return 0


#: Seconds between two looks of `technas logs --follow` (the server has no stream).
FOLLOW_EVERY = 2.0


def _log_block(style: _tui.Style, log: Any) -> str:
    # A request of a web app: its method, its route as declared, the status answered.
    what = (f"{log.method} {log.path or '-'}  {_status(style, log.status) if log.status is not None else '-'}"
            if log.method else log.event or "-")
    head = (f"{style.dim(_when(log.at))}  v{log.version}  {what}  {style.outcome(log.outcome or '-')}  "
            + style.dim(f"{log.ms if log.ms is not None else '-'} ms"))
    return head + "".join(f"\n{line}" for line in _tui.journal(style, log.lines))


def _logs(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    if args.follow:
        return _follow(args, out, functions)
    logs = functions.logs(args.name, args.n)
    out.say("\n".join(_log_block(out.style, log) for log in logs) or f"{args.name} has not run yet", logs)
    return 0


def _follow(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    """The runs as they come, the oldest first, until Ctrl-C. With --json: one run per line."""
    style, seen, first = out.style, set(), True
    try:
        while True:
            for log in reversed(functions.logs(args.name, args.n)):
                key = (log.at, log.version, log.event, log.outcome, log.ms, log.lines)
                if key in seen:
                    continue
                seen.add(key)
                if out.as_json:
                    print(out._clean(json.dumps(_plain(log), ensure_ascii=False)), file=out._stdout, flush=True)
                else:
                    out.show(_log_block(style, log) + "\n")
            if first:
                out.beside(out.err_style.dim(f"Watching {args.name}: read again every {FOLLOW_EVERY:g} s. Ctrl-C stops.") + "\n")
            first = False
            out.sleep(FOLLOW_EVERY)
    except KeyboardInterrupt:
        return 0


#: Who handed a conversation over, as the list says it.
_HANDED_BY = {HandoffBy.BOT: "bot", HandoffBy.AI: "AI", HandoffBy.CALL: "call", HandoffBy.FAILURE: "failure"}


def _moment(at: Any) -> str:
    return at.strftime("%Y-%m-%d %H:%M:%S") + "Z" if at is not None else "-"


def _one_line(text: str) -> str:
    return _tui._short(" ".join(text.split())) or "-"


def _who(number: str) -> str:
    """``+22890000001``, or ``instagram-1784…`` as it is: a person who has no phone number there."""
    return "+" + number if number.isdigit() else number


def _handoff_block(style: _tui.Style, handoff: Any) -> str:
    state = (style.yellow(style.state("with your team", f"bot silent for {_tui.span(handoff.silent_for)} more"))
             if handoff.waiting else style.dim("bot answers"))
    head = (f"{style.bold(_who(handoff.number))}  {style.dim(_moment(handoff.at))}  "
            f"{_HANDED_BY.get(handoff.by, str(handoff.by or '-'))}  {_one_line(handoff.said)}  {state}")
    return head + "".join(f"\n    {style.dim(_moment(later.at))}  {_one_line(later.said)}" for later in handoff.since)


def _handoffs(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    style = out.style
    found, raw = functions._handoffs()
    lines = [_handoff_block(style, handoff) for handoff in found] or ["No one is with your team."]
    if not found.team:
        lines.append(style.yellow("Nobody can be told on this account, so the bot does not hand over. "
                                  "Add team=Team(email=\"…\") to your bot."))
    waiting = next((handoff.number for handoff in found.waiting if handoff.number.isdigit()), None)
    if waiting:
        lines.append(style.dim(f"Hand a conversation back: technas handback +{waiting}"))
    out.say("\n".join(lines), raw)
    return 0


def _phone_remedy(error: PhoneError) -> Optional[str]:
    """What to do about an error of ``technas phone``: the remedies of the guide speak of hosted bots, not of numbers."""
    if error.code == "not_found":
        return "Ask Technas to open phone numbers for your account."
    if error.code == "unavailable":
        return ("Phone numbers could not be read at Technas. Run the same command again in a moment." if error.status
                else "Check your connection, then run the same command again.")
    return _guide.remedy(error.code, error.status)


_NUMBER_MODES = {NumberMode.SHARED.value: "shared (lent by Technas)", NumberMode.OWN.value: "own (your number)"}


def _phone(args: argparse.Namespace, out: _Out, phone: Phone) -> int:
    """``technas phone``: the phone numbers of the account, one per line."""
    style = out.style
    found = phone.numbers.list()
    # With --json: the numbers as the two SDK read them, the same in technas-node.
    raw = {"numbers": [{"number": number.number, "mode": str(number.mode)} for number in found.numbers]}
    lines = [f"{style.bold(number.number)}  {_NUMBER_MODES.get(str(number.mode), str(number.mode))}"
             for number in found.numbers]
    if lines:
        lines.append(style.dim("A call to this number reaches the call handlers of your bot (call.channel is Channel.PHONE)."
                               if len(lines) == 1 else
                               "A call to one of these numbers reaches the call handlers of your bot "
                               "(call.channel is Channel.PHONE)."))
    else:
        lines = ["No phone number on this account. Technas gives a number to an account for now: ask Technas for one."]
    out.say("\n".join(lines), raw)
    return 0


def _handback(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    style = out.style
    if args.all == (args.number is not None):
        raise _Usage("say who the bot answers again: technas handback +22890000001, or everyone: technas handback --all")
    if args.all:
        count = functions.hand_back_all()
        out.say(f"{style.done()} The bot answers {count} {'person' if count == 1 else 'people'} again." if count
                else "No one was with your team.", {"returned": count})
        return 0
    # A person of another channel has an id, not a number: no "+" in front of instagram-… or tc-….
    number = _functions._number(args.number)
    number = number if _functions._CHANNEL_PERSON.fullmatch(number) else "+" + number
    returned = functions.hand_back(number)
    out.say(f"{style.done()} The bot answers {number} again." if returned else f"The bot was already answering {number}.",
            {"returned": returned})
    return 0


def _invoke(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    event = _event(args)
    try:
        run = functions.invoke(args.name, event, track=args.track)
    except FunctionsError as error:
        # A turn of a call Technas refuses to play: say what is played instead when our AI leads the calls.
        if event.get("type") != "call.speech" or not 400 <= error.status < 500 or error.status in (401, 403, 404):
            raise
        return out.fail(error.code, error.message, error.defects, _CALLS_IN_SERVICE.format(name=args.name))
    return _show_run(out, args, event, run, f"v{run.version}")


# ── The command line ─────────────────────────────────────────────────────────────────────────

class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        if message.startswith("unrecognized arguments"):
            # Not echoed: it may be the value of a secret typed as an argument by mistake.
            message = "too many arguments (the value of a secret is never an argument: it is read on standard input)"
        raise _Usage(message)


def _track_word(*allowed: str) -> Callable[[str], str]:
    """`internal`, `external`, `production`, or the French words."""
    def read(text: str) -> str:
        try:
            return _track(text.strip().lower(), *allowed)
        except FunctionsError as error:
            raise argparse.ArgumentTypeError(error.message) from None
    return read


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="print the result as JSON, for a program")
    common.add_argument("--no-color", action="store_true", default=argparse.SUPPRESS,
                        help="no colour (the same as NO_COLOR=1; TECHNAS_PLAIN=1 also stops what moves)")
    parser = _Parser(prog="technas", parents=[common], formatter_class=argparse.RawDescriptionHelpFormatter,
                     description="New here? Run `technas guide`: everything, offline, from the empty folder to the rollback.\n\n"
                                 "Write, try and host the code of your bot at Technas. Connect this machine once with "
                                 f"`technas login <code>` (the line is in the Console); {SECRET_ENVS[0]} wins when it is set.",
                     epilog="examples:\n  technas init my_bot\n  technas run my_bot --message \"42\"\n  technas check my_bot\n"
                            "  technas deploy my_bot\n  technas <command> --help")
    parser.add_argument("--version", action="version", version=f"technas {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command", parser_class=_Parser)

    def add(group: Any, name: str, help_: str, examples: Sequence[str]) -> argparse.ArgumentParser:
        sub = group.add_parser(name, help=help_, description=help_, parents=[common],
                               formatter_class=argparse.RawDescriptionHelpFormatter,
                               epilog="examples:\n" + "\n".join(f"  {example}" for example in examples))
        sub.examples = list(examples)
        return sub

    def track(sub: argparse.ArgumentParser, help_: str) -> None:
        sub.add_argument("--track", metavar="TRACK", type=_track_word("internal", "external", "production"), help=help_)

    def playable(sub: argparse.ArgumentParser, state_help: str, media_help: str) -> None:
        sub.add_argument("--message", metavar="TEXT", help="a person writes this text (with --tool-call and "
                                                           "--after-reply: the question the person asked)")
        sub.add_argument("--choice", metavar="ID", help="a person picks this choice (the id given to Reply.choices)")
        sub.add_argument("--media", metavar="FILE", help=media_help)
        sub.add_argument("--reply-to", metavar="ID", help="the person answers this message in particular "
                                                          "(message.reply_to.id)")
        sub.add_argument("--location", metavar="LAT,LON", help="the person shares a place (message.location): "
                                                               "--location 6.13,1.22")
        sub.add_argument("--state", metavar="JSON", help=state_help)
        sub.add_argument("--tool", metavar="NAME", help="the AI calls this tool")
        sub.add_argument("--arg", metavar="KEY=VALUE", action="append",
                         help="one argument of the tool (repeat it); with --tool the bot reads the text as the declared "
                              "type; with --tool-call a number, true, false or null is read as such")
        sub.add_argument("--call-start", action="store_true", help="a person calls the number (@bot.on_call_start): "
                                                                   "prints the greeting. No call is placed")
        sub.add_argument("--call-speech", metavar="TEXT", help="the caller says this (@bot.on_call_speech)")
        sub.add_argument("--call-keys", metavar="KEYS",
                         help="a voice call: the caller presses these keys, 0-9 and *, 32 at most, then # "
                              "(@bot.on_call_keys); \"\" for a # alone")
        sub.add_argument("--keys-end", choices=("terminator", "timeout", "max"), default=None,
                         help="with --call-keys: how the keys ended, terminator (the caller pressed #, default), "
                              "timeout (3 seconds without a key) or max (32 keys)")
        sub.add_argument("--call-video", metavar="FILE",
                         help="a video call: the bot receives this image of the camera of the caller, a JPEG file of "
                              "this machine (@bot.on_call_video). No camera is opened, the image is never printed")
        sub.add_argument("--video-at", metavar="SECONDS", type=float, default=None,
                         help="with --call-video: seconds since the call started when the image was taken (image.at)")
        sub.add_argument("--call-camera", choices=("on", "off"), default=None,
                         help="a video call: the caller turns the camera off, or back on (@bot.on_call_camera). "
                              "No camera is opened")
        sub.add_argument("--camera-at", metavar="SECONDS", type=float, default=None,
                         help="with --call-camera: seconds since the call started when the camera changed (camera.at)")
        sub.add_argument("--call-microphone", choices=("on", "off"), default=None,
                         help="a call: the caller mutes the microphone, or opens it again (@bot.on_call_microphone). "
                              "No microphone is opened")
        sub.add_argument("--microphone-at", metavar="SECONDS", type=float, default=None,
                         help="with --call-microphone: seconds since the call started when the microphone changed (microphone.at)")
        sub.add_argument("--call-interrupted", action="store_true",
                         help="a call: the caller cuts the assistant off, by speaking over it or with a key "
                              "(@bot.on_call_interrupted). No call is placed")
        sub.add_argument("--interrupted-at", metavar="SECONDS", type=float, default=None,
                         help="with --call-interrupted: seconds since the call started when the caller cut in (interrupted.at)")
        sub.add_argument("--call-stream-state", choices=("connected", "disconnected", "refused", "stopped"), default=None,
                         help="a call: your server connected to the live stream, left it, another client was refused, "
                              "or a person stopped it (@bot.on_call_stream). No call is placed")
        sub.add_argument("--can-show", action="store_true",
                         help="with a turn of a call: the call can show an image (can_show), as a video call on "
                              "Technas Chat for a bot with bot.call_show(). The answer says what the bot shows")
        sub.add_argument("--call-stream", action="store_true",
                         help="run only: a call starts (@bot.on_call_start) and its live stream is served on this "
                              "machine, as Technas sends it, for the reader of your server (bot.call_stream). "
                              "Needs the websockets package: pip install \"technas[stream]\"")
        sub.add_argument("--stream-audio", metavar="FILE.wav", default=None,
                         help="with --call-stream: the sound to replay, a WAV file (16-bit PCM, mono, 16,000 Hz). "
                              "Silence without it")
        sub.add_argument("--stream-video", metavar="FILE.jpg", default=None,
                         help="with --call-stream: the image to repeat, a JPEG. A small grey image without it")
        sub.add_argument("--stream-seconds", metavar="SECONDS", type=float, default=None,
                         help="with --call-stream: how long the stream plays once a reader connects (the length of "
                              "the WAV file, else 10)")
        sub.add_argument("--stream-port", metavar="PORT", type=int, default=None,
                         help="with --call-stream: the port of this machine to serve on (a free one without it)")
        sub.add_argument("--call-end", action="store_true", help="the call is over (@bot.on_call_end)")
        sub.add_argument("--schedule", metavar="TASK", default=None,
                         help="a scheduled task runs now (@bot.on_schedule): its name, e.g. --schedule morning. "
                              "With invoke, the next run in production stays where it is")
        sub.add_argument("--due", metavar="DATA_JSON",
                         help="a reminder asked with ctx.later is due (@bot.on_due): its data as JSON, e.g. "
                              "--due '{\"job\": \"a1\"}' (null for none)")
        sub.add_argument("--attempt", metavar="N", type=int, default=None,
                         help="with --due or --callback: its place in the chain, 1 (default) to 100")
        sub.add_argument("--key", metavar="KEY", default=None,
                         help="with --due, --callback or --status: the key it was asked under (due.key, result.key, "
                              "status.key), e.g. --key report")
        sub.add_argument("--status", choices=("sent", "delivered", "read", "failed"), default=None,
                         help="Meta says how a message sent with .track(key) went (@bot.on_status), e.g. --status read "
                              "--key q1. read may never come: never wait for it")
        sub.add_argument("--channel-connected", choices=("instagram", "messenger", "whatsapp"), default=None,
                         help="an Instagram account, a Facebook page or a WhatsApp number was just connected to the bot with a link "
                              "(@bot.on_channel_connected), e.g. --channel-connected instagram. Nothing is connected")
        sub.add_argument("--callback", metavar="BODY_JSON", nargs="?", const="null",
                         help="a return address asked with ctx.callback was called (@bot.on_callback): the body your "
                              "server sends, as JSON, e.g. --callback '{\"ok\": true}'; its data with --data")
        sub.add_argument("--expired", action="store_true",
                         help="with --callback: nobody called the address in time (no body)")
        sub.add_argument("--channel", choices=("whatsapp", "instagram", "messenger", "telegram", "technas_chat", "call"), default=None,
                         help="where the person writes: whatsapp (default), instagram or messenger (a bot that declares "
                              "them: Bot(…, channels=[…])); what changes there is listed. With --due or --callback, also "
                              "call (the person is still on the call that asked it: the voice says the answer; "
                              "technas run only)")
        sub.add_argument("--reason", metavar="WHY",
                         help=f"with --call-end: {', '.join(CALL_REASONS)} (default hangup); "
                              f"with --unknown: {', '.join(UNKNOWN_REASONS)} (default unknown)")
        sub.add_argument("--before-reply", metavar="TEXT", help="a message is about to reach the Technas AI "
                                                                "(@bot.before_reply). No model is called")
        sub.add_argument("--tool-call", metavar="NAME", help="the Technas AI is about to call this tool "
                                                             "(@bot.on_tool_call decides). The tool is not run")
        sub.add_argument("--after-reply", metavar="ANSWER", help="the Technas AI wrote this answer (@bot.after_reply)")
        sub.add_argument("--unknown", metavar="TEXT", help="the Technas AI does not answer this message (@bot.on_unknown)")
        sub.add_argument("--sender", metavar="NUMBER", default="22890000000",
                         help="the number of the person, digits only (default 22890000000)")
        sub.add_argument("--sender-name", metavar="NAME", default="Test", help="their first name (default Test)")
        for method in WEB_METHODS:
            sub.add_argument(f"--{method.lower()}", metavar="PATH",
                             help=f"for a web app: a visitor sends {method} on this path" + (
                                 ", e.g. --get \"/api/tarifs?jour=2026-12-20\" (what follows the ? is the query)"
                                 if method == "GET" else " (the body: --data)" if method in ("POST", "PUT", "PATCH") else ""))
        sub.add_argument("--data", metavar="JSON", help="with --post, --put or --patch: the body, a JSON object or a list; "
                                                        "with --callback: what ctx.callback(data=…) gave")
        sub.add_argument("--origin", metavar="SITE", help="with a request of a web app: the site whose page asks, as a "
                                                          "browser sends it, e.g. --origin https://example.com")
        sub.add_argument("--raw", action="store_true",
                         help="print only what the code answered, as JSON, with or without --json (without --raw, --json prints "
                              "the whole run, with outcome and logs)")

    guide = add(commands, "guide", "print the whole guide, offline: classes, commands, limits, errors and what to do",
                ["technas guide", "technas guide --json"])
    del guide

    init = add(commands, "init", "create a bot to start from: technas.json and its code (never replaces a file)",
               ["technas init my_bot", "technas init my_bot --menu", "technas init --more", "technas init my_bot --runtime node --name suivi_commande",
                "technas init my_api --web",
                "technas init     (alone, in a terminal: asks the name, the language and the model)"])
    init.add_argument("directory", nargs="?", default=None,
                      help=f"the folder to create or fill (default: here; with --more: {COMPLETE_MODEL})")
    init.add_argument("--runtime", choices=RUNTIMES, default=None, help="python (default) or node")
    init.add_argument("--name", help="the name of the bot (default: the name of the folder)")
    init.add_argument("--web", action="store_true",
                      help="a JSON API instead of a bot (technas.web): web.py with three routes, a typed body and "
                           "its tests (node: web.mjs)")
    init.add_argument("--menu", action="store_true",
                      help="a menu: the person picks a choice, a function answers; a sub-menu, a number kept in ctx.db, "
                           "and its tests")
    init.add_argument("--more", action="store_true",
                      help="the complete, commented model: several messages, link, choices, memory of the conversation, "
                           "hand-off, typed tools, secret, logs, outbound call, error caught, a file received and "
                           "read, an image and a document sent, a reply to one message, a voice call, the four "
                           "steps into the Technas AI, a long job that calls the bot back (ctx.later), a server that "
                           "calls back when it is done (ctx.callback), a second file, "
                           "and its tests")

    run = add(commands, "run", "play the bot of a folder on THIS machine: no key, no deploy",
              ["technas run my_bot --message \"42\"", "technas run my_bot --choice oui",
               "technas run my_bot --message \"42\" --secret CLE_API=test",
               "technas run my_bot --tool etat_commande --arg numero=42", "technas run my_bot --message \"Bonjour\" --state '{}'",
               "technas run my_bot --media ./photo.jpg --message \"Ma facture\"",
               "technas run my_bot --message \"Celle-ci\" --reply-to wamid.1", "technas run my_bot --location 6.13,1.22",
               "technas run my_bot --call-start", "technas run my_bot --call-speech \"Où est ma commande ?\"",
               "technas run my_bot --call-keys 1234", "technas run my_bot --call-keys 1 --keys-end timeout",
               "technas run my_bot --call-video face.jpg --video-at 12.5",
               "technas run my_bot --call-camera off --camera-at 12.5",
               "technas run my_bot --call-microphone off --microphone-at 12.5",
               "technas run my_bot --call-interrupted --interrupted-at 12.5",
               "technas run my_bot --call-stream --stream-audio hello.wav",
               "technas run my_bot --call-end --reason silence", "technas run my_bot --before-reply \"horaires\"",
               "technas run my_bot --tool-call rembourser --arg montant=150",
               "technas run my_bot --after-reply \"Votre commande part demain.\" --message \"Où est ma commande ?\"",
               "technas run my_bot --unknown \"Vous livrez sur Mars ?\" --reason unknown",
               "technas run my_bot --due '{\"job\": \"a1\"}'", "technas run my_bot --due '{\"job\": \"a1\"}' --attempt 2",
               "technas run my_bot --due '{\"commande\": \"42\"}' --channel call",
               "technas run my_bot --callback '{\"ok\": true}' --data '{\"job\": \"a1\"}'",
               "technas run my_bot --callback --expired --data '{\"job\": \"a1\"}'",
               "technas run my_api --web", "technas run my_api --web --port 8080",
               "technas run my_api --get \"/api/tarifs?jour=2026-12-20\"",
               "technas run my_api --post /api/rendez-vous --data '{\"service\": \"vidange\"}'"])
    run.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    playable(run, "the memory of the conversation to start from, as JSON. Without it, the memory of the last run is "
                  "reused (kept in .technas/state.json, per sender); --state '{}' starts over",
             "a person sends this file of your machine: a photo, a voice note, a video, a document (@bot.on_media). "
             "--message is then its caption. The bot reads the file itself: nothing is sent")
    run.add_argument("--secret", metavar="KEY=VALUE", action="append",
                     help="a secret for this run only (repeat it). A test value: the real one goes through `technas secrets set`")
    run.add_argument("--profile", metavar="JSON", default=None,
                     help="what the bot keeps of this person (ctx.profile), as JSON, e.g. --profile '{\"level\": \"B1\"}'. "
                          "Without it, the profile of the last run is reused (kept in .technas/profile.json, per sender); "
                          "--profile '{}' starts over")
    run.add_argument("--setting", metavar="NAME=VALUE", action="append",
                     help="a setting for this run only (repeat it), e.g. --setting images=couleur. Without it, the "
                          "defaults of the bot. In service: technas settings set")
    run.add_argument("--web", action="store_true",
                     help="for a web app: serve it on this machine (127.0.0.1) until Ctrl-C, one line per request. It "
                          "answers 404, 405, 413, 400 and the preflight as Technas does, without calling your code")
    run.add_argument("--port", metavar="PORT", type=int, default=None, help="with --web: the port to listen on (default 8787)")

    chat = add(commands, "chat", "talk with the bot of a folder on THIS machine, in a terminal: write, pick a button with "
                                 "the arrows, send a file with /media FILE [caption], read the memory and the logs in "
                                 "the margin, until Ctrl-C. After a hand-off the bot is silent, as in production: "
                                 "/handback gives the conversation back to it. A reminder asked with ctx.later plays "
                                 "after its delay; /due plays it now. /callback BODY_JSON plays the call of a server "
                                 "to a return address of ctx.callback, /callback alone its expiry",
               ["technas chat my_bot", "technas chat my_bot --secret CLE_API=test", "technas chat my_bot --sender-name Awa"])
    chat.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    chat.add_argument("--sender", metavar="NUMBER", default="22890000000",
                      help="the number of the person, digits only (default 22890000000)")
    chat.add_argument("--sender-name", metavar="NAME", default="Test", help="their first name (default Test)")
    chat.add_argument("--secret", metavar="KEY=VALUE", action="append",
                      help="a secret for this conversation only (repeat it). A test value, never the real one")
    chat.add_argument("--setting", metavar="NAME=VALUE", action="append",
                      help="a setting for this conversation only (repeat it), e.g. --setting images=couleur")

    checked = add(commands, "check", "verify everything deploy verifies (the bot loads, manifest, limits, packages, "
                                     "archive) and send nothing", ["technas check my_bot", "technas check my_bot --json"])
    checked.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    checked.add_argument("--no-cache", action="store_true", help="install the packages of requirements.txt again")

    deploy = add(commands, "deploy", "put the bot of a folder in service, as a new version",
                 ["technas deploy my_bot", "technas deploy my_bot --note \"Fixes the price on Mondays\"",
                  "technas deploy my_bot --track internal", "technas deploy my_bot --no-cache"])
    deploy.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    deploy.add_argument("--no-cache", action="store_true", help="install the packages of requirements.txt again")
    deploy.add_argument("--no-key", action="store_true",
                        help="for a bot with sdk=True: do not store TECHNAS_SECRET as a secret of the bot")
    deploy.add_argument("--note", metavar="TEXT",
                        help="what this version changes, for you and your team (500 characters at most)")
    track(deploy, "give this version to the people of a test only: internal (you and your team) or external (the people "
                  "you invite). Default: production")

    add(commands, "list", "your bots in service", ["technas list", "technas list --json"])
    add(commands, "versions", "the versions kept for a bot, and the one in service",
        ["technas versions my_bot"]).add_argument("name", help="the name of the bot")

    promote = add(commands, "promote", "move the version of a test up, as it was tested, without a new deploy",
                  ["technas promote my_bot --from internal", "technas promote my_bot --from external --to production"])
    promote.add_argument("name", help="the name of the bot")
    promote.add_argument("--from", dest="source", required=True, metavar="TRACK", type=_track_word("internal", "external"),
                         help="the test the version comes from: internal or external")
    promote.add_argument("--to", metavar="TRACK", type=_track_word("external", "production"),
                         help="external or production (default: one step up)")

    tracks = add(commands, "tracks", "the tests of a bot and its production: versions, testers, link, what the testers wrote",
                 ["technas tracks my_bot", "technas tracks my_bot --add 22890000000"])
    tracks.add_argument("name", help="the name of the bot")
    tracks.add_argument("--add", metavar="NUMBER", action="append",
                        help="give the internal test to this number, with its country code, or to this person of "
                             "Technas Chat (tc- then a UUID); repeat it")

    rollback = add(commands, "rollback", "put an earlier version back in service (default: the previous one)",
                   ["technas rollback my_bot", "technas rollback my_bot 2"])
    rollback.add_argument("name", help="the name of the bot")
    rollback.add_argument("version", nargs="?", type=int, help="the version to go back to (see technas versions)")

    secrets = commands.add_parser("secrets", help="what the code reads with ctx.secret(\"KEY\")",
                                  description="what the code reads with ctx.secret(\"KEY\")", parents=[common])
    actions = secrets.add_subparsers(dest="action", metavar="set|unset|list", parser_class=_Parser)
    for action, help_, examples in (
            ("set", "set a secret: the value is read on standard input, never an argument",
             ["technas secrets set my_bot CLE_API < key.txt", "printf %s \"$CLE_API\" | technas secrets set my_bot CLE_API",
              "technas secrets set my_bot CLE_API     (asks for the value without showing it)"]),
            ("unset", "remove a secret", ["technas secrets unset my_bot CLE_API"]),
            ("list", "the names of the secrets (never their values)", ["technas secrets list my_bot"])):
        sub = add(actions, action, help_, examples)
        sub.add_argument("name", help="the name of the bot")
        if action != "list":
            sub.add_argument("key", help="the name of the secret, e.g. CLE_API")

    settings = commands.add_parser("settings", help="what the code reads with ctx.settings, changed without deploying",
                                   description="what the code reads with ctx.settings, changed without deploying",
                                   parents=[common])
    actions = settings.add_subparsers(dest="action", metavar="set|unset|list", parser_class=_Parser)
    for action, help_, examples in (
            ("set", "change a setting: the next event of the bot carries it",
             ["technas settings set my_bot images couleur", "technas settings set my_bot questions 10"]),
            ("unset", "give a setting back the default the bot declares", ["technas settings unset my_bot images"]),
            ("list", "each setting: type, choices, default, and the value now", ["technas settings list my_bot",
                                                                                  "technas settings list my_bot --json"])):
        sub = add(actions, action, help_, examples)
        sub.add_argument("name", help="the name of the bot")
        if action != "list":
            sub.add_argument("setting", help="the name of the setting, e.g. images")
        if action == "set":
            sub.add_argument("value", nargs="?", help="the value: a text, a number, true or false")

    channels = commands.add_parser("channels", help="connect an Instagram account, a Facebook page or a WhatsApp number to a bot",
                                   description="connect an Instagram account, a Facebook page or a WhatsApp number to a bot",
                                   parents=[common])
    actions = channels.add_subparsers(dest="action", metavar="connect|disconnect|list", parser_class=_Parser)
    for action, help_, examples in (
            ("connect", "a link the owner of the account opens: the bot then answers its messages. Technas opens this "
                        "account by account",
             ["technas channels connect my_bot instagram --return-url https://example.com/connected",
              "technas channels connect my_bot messenger --return-url https://example.com/connected --expires-in 3600"]),
            ("disconnect", "the bot answers nothing on this account any more; its owner connects it again with a new link",
             ["technas channels disconnect my_bot instagram 17841400000000001"]),
            ("list", "the accounts connected: channel, name, open or not, minutes of silence after a reply of the team",
             ["technas channels list my_bot", "technas channels list my_bot --json"])):
        sub = add(actions, action, help_, examples)
        sub.add_argument("name", help="the name of the bot")
        if action == "disconnect":
            sub.add_argument("channel", choices=("instagram", "messenger", "whatsapp"), help="where the account is")
            sub.add_argument("account", help="the id of the account, as technas channels list gives it")
        if action == "connect":
            sub.add_argument("channel", choices=("instagram", "messenger", "whatsapp"),
                             help="instagram (an Instagram professional account), messenger (a Facebook page) or "
                                  "whatsapp (a number of its owner, who pays Meta: one per app)")
            sub.add_argument("--return-url", metavar="URL", default=None,
                             help="the page of yours the person lands on afterwards, in https:// and on the list of "
                                  "your app in the Technas Console; it receives ?channel=…&result=…")
            sub.add_argument("--expires-in", metavar="SECONDS", type=int, default=None,
                             help="how long the link stays valid, 300 to 86400 seconds")
            sub.add_argument("--reference", metavar="ID", default=None,
                             help="whose account it is on your side, when one bot answers for many customers (Instagram "
                                  "and Messenger): it comes back in message.receiver.reference")
            sub.add_argument("--quiet-after-team-reply", metavar="MINUTES", type=int, default=None,
                             help="how long the bot stays silent for a person after the owner answered them, 0 to 1440 "
                                  "minutes (Instagram and Messenger)")

    profile = commands.add_parser("profile", help="what a bot keeps of one person (ctx.profile), by phone number",
                                  description="what a bot keeps of one person (ctx.profile), by phone number. Never a list "
                                              "of everyone", parents=[common])
    actions = profile.add_subparsers(dest="action", metavar="get|delete|export|erase", parser_class=_Parser)
    for action, help_, examples in (
            ("get", "what one bot keeps of this person", ["technas profile get my_bot +22890000000"]),
            ("delete", "forget what one bot keeps of this person", ["technas profile delete my_bot +22890000000"]),
            ("export", "what EACH bot of the app keeps of this person (the answer to « what do you keep of me »)",
             ["technas profile export +22890000000", "technas profile export +22890000000 --json"]),
            ("erase", "forget this person in every bot of the app", ["technas profile erase +22890000000"])):
        sub = add(actions, action, help_, examples)
        if action in ("get", "delete"):
            sub.add_argument("name", help="the name of the bot")
            sub.add_argument("number", help="the phone number of the person, with its country code")
        else:
            sub.add_argument("name", metavar="number", help="the phone number of the person, with its country code")

    menus = commands.add_parser("menus", help="record the menus of calls once, so that no AI is spent to read them",
                                description="record the menus of calls once, so that no AI is spent to read them",
                                parents=[common])
    actions = menus.add_subparsers(dest="action", metavar="record", parser_class=_Parser)
    record = add(actions, "record", "say each menu of bot.menu(…, calls=…) in a voice, check it, keep the file (AI credits)",
                 ["technas menus record my_bot --dry-run",
                  "technas menus record my_bot --voice marin --base-url https://media.example.com/menus"])
    record.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: this one)")
    record.add_argument("--voice", default="marin", help="the voice, the one of your calls (default: marin)")
    record.add_argument("--base-url", metavar="URL", help="the public https address where you put the files")
    record.add_argument("--out", metavar="FOLDER", default="menus_audio", help="where the files are written (default: menus_audio)")
    record.add_argument("--max-credits", metavar="N", type=int, default=200, help="stop at this many AI credits (default 200)")
    record.add_argument("--dry-run", action="store_true", help="what is missing, nothing recorded, nothing spent")

    logs = add(commands, "logs", "the last runs of a bot: outcome, duration, what ctx.log wrote",
               ["technas logs my_bot", "technas logs my_bot -n 5 --json", "technas logs my_bot --follow"])
    logs.add_argument("name", help="the name of the bot")
    logs.add_argument("-n", type=int, default=20, help="how many runs (default 20)")
    logs.add_argument("--follow", "-f", action="store_true",
                      help="keep looking every 2 seconds and print the new runs, until Ctrl-C (with --json: one run per line)")

    invoke = add(commands, "invoke", "run the version in service once, as if a person wrote to it, and print its answer "
                                     "(sends nothing to anyone)",
                 ["technas invoke my_bot --message \"42\"", "technas invoke my_bot --choice oui",
                  "technas invoke my_bot --tool etat_commande --arg numero=42",
                  "technas invoke my_bot --media https://example.com/photo.jpg --message \"Ma facture\"",
                  "technas invoke my_bot --call-start",
                  "technas invoke my_bot --call-speech \"Où est ma commande ?\"", "technas invoke my_bot --call-keys 1234",
                  "technas invoke my_bot --call-video face.jpg",
                  "technas invoke my_bot --call-camera off",
                  "technas invoke my_bot --call-microphone off",
                  "technas invoke my_bot --call-interrupted",
                  "technas invoke my_bot --call-end --reason silence",
                  "technas invoke my_bot --before-reply \"horaires\"", "technas invoke my_bot --tool-call rembourser --arg montant=150",
                  "technas invoke my_bot --after-reply \"Votre commande part demain.\" --message \"Où est ma commande ?\"",
                  "technas invoke my_bot --unknown \"Vous livrez sur Mars ?\"",
                  "technas invoke my_bot --due '{\"job\": \"a1\"}'",
                  "technas invoke my_bot --callback '{\"ok\": true}' --data '{\"job\": \"a1\"}'",
                  "technas invoke my_api --get /api/tarifs",
                  "technas invoke my_api --post /api/rendez-vous --data '{\"service\": \"vidange\"}'"])
    invoke.add_argument("name", help="the name of the bot")
    invoke.add_argument("event", nargs="?", help="the event as raw JSON (prefer --message, --tool, --call-speech…)")
    playable(invoke, "the memory of the conversation to start from, as JSON (default: the one the server keeps for the sender)",
             "a person sends the file at this https:// address (@bot.on_media): the hosted bot reads it from there. "
             "--message is then its caption")
    track(invoke, "run the version of a test (internal or external) instead of production")

    add(commands, "phone", "the real phone numbers your bot answers calls on, one per line: the number, then whose it "
                           "is (shared: lent by Technas; own: yours). A call there reaches the call handlers of the "
                           "bot (call.channel is Channel.PHONE). Technas gives a number to an account for now",
        ["technas phone", "technas phone --json"])
    add(commands, "handoffs", "who the bot handed over to your team, the most recent first: the number, when, what handed "
                              "over (bot, AI, call, failure), what the person wrote, and whether the bot is still silent "
                              "for them", ["technas handoffs", "technas handoffs --json"])
    handback = add(commands, "handback", "give a conversation back to the bot after a hand-off: it answers this person "
                                         "again, now (without it, the bot answers again by itself after 2 hours)",
                   ["technas handback +22890000001", "technas handback --all"])
    handback.add_argument("number", nargs="?", help="the number of the person, with or without the +")
    handback.add_argument("--all", action="store_true", help="every person who is with your team")

    add(commands, "remove", "delete a bot, its versions and its secrets", ["technas remove my_bot"]) \
        .add_argument("name", help="the name of the bot")
    login = add(commands, "login", "connect this machine to your app with the code shown in the Console "
                                   "(Developers › Keys): it changes every 30 seconds and works once. A new key, named "
                                   "after this machine, is kept in ~/.technas/credentials.json, readable by you alone. "
                                   f"{SECRET_ENVS[0]} still wins when it is set (a CI, a server)",
                ["technas login 4821-7391-0264", "technas login 4821-7391-0264 --device \"laptop of Ama\""])
    login.add_argument("code", nargs="?", help="the code of the Console, as pasted (dashes and spaces accepted)")
    login.add_argument("--device", metavar="NAME", help="the name of this machine in the Console (default: its host name)")
    logout = add(commands, "logout", "revoke the key of this machine at Technas and forget it here. When a hosted bot "
                                     f"may run with it (a bot with sdk=True keeps {KEY_SECRET}), the key is only "
                                     "forgotten here and the command says so",
                 ["technas logout", "technas logout --keep-key", "technas logout --revoke"])
    choice = logout.add_mutually_exclusive_group()
    choice.add_argument("--keep-key", action="store_true", help="forget the key on this machine without revoking it")
    choice.add_argument("--revoke", action="store_true", help="revoke it even when a hosted bot may run with it")
    upgrade = add(commands, "upgrade", "install the latest version of technas, with the Python that runs this command",
                  ["technas upgrade", "technas upgrade --check"])
    upgrade.add_argument("--check", action="store_true", help="only say whether a newer version exists (exit code 0)")
    add(commands, "mcp", "serve these commands to an agent: an MCP server on standard input and output "
                         "(no tool sets a secret)", ["technas mcp"])
    return parser


#: What to do about a refused login, by code. Never quotes the code that was typed.
_LOGIN_REMEDIES = {
    "invalid_code": "Copy a new line from the Console (Developers › Keys) and paste it right away: a code lasts "
                    "30 seconds and works once.",
    "rate_limited": "Wait a minute, then copy a new line from the Console.",
    "too_many_codes": "Wait a minute, then copy a new line from the Console.",
    "key_unrestricted": "A production key must be limited first: in the Console, open API access and add an IP "
                        "address or a domain. Or log in with the test mode.",
    "unreachable": "Check your connection, then copy a new line from the Console.",
    "unavailable": "Run the same command in a moment, with a new line from the Console.",
    "last_live_key": "This is the last production key of the app: create another one in the Console first, or "
                     "run: technas logout --keep-key",
    "not_a_login_key": "Revoke it in the Console (Developers › Keys).",
}


def _login_fail(out: _Out, error: _login.LoginError) -> int:
    return out.fail(error.code, error.message, fix=_LOGIN_REMEDIES.get(error.code, _LOGIN_REMEDIES["unavailable"]))


def _login_command(args: argparse.Namespace, out: _Out) -> int:
    out.hide(args.code)                     # never printed back, whatever comes next
    if not args.code:
        raise _Usage("the code is missing. Copy the whole line from the Console (Developers › Keys): "
                     "technas login 4821-7391-0264")
    try:
        session = _login.Session.open(args.code, device=args.device)
    except _login.LoginError as error:
        return _login_fail(out, error)
    out.hide(session.secret)
    place = str(_login.credentials_path())
    lines = [f"{out.style.done()} Connected to {session.app or 'your app'} ({session.mode})"
             + (f", account {session.account}" if session.account else ""),
             f"The key of this machine ({session.device}) is kept in {place}, readable by you alone.",
             "Revoke it: technas logout, or the Console (Developers › Keys)."]
    if _login.secret_source() is _login.SecretSource.ENVIRONMENT:
        lines.append(f"{out.style.warning()} {SECRET_ENVS[0]} is set in this terminal and wins over the login: "
                     f"unset {SECRET_ENVS[0]}")
    out.say("\n".join(lines), {"app": session.app, "account": session.account, "mode": session.mode,
                               "device": session.device, "key_id": session.key_id, "stored_in": place})
    return 0


def _logout_command(args: argparse.Namespace, out: _Out, functions: Optional[Functions] = None) -> int:
    session = _login.Session.current()
    if session is None:
        out.say("Nobody is logged in on this machine: nothing to do.", {"logged_out": False, "revoked": False})
        return 0
    out.hide(session.secret)
    result: Dict[str, Any] = {"logged_out": True, "revoked": False, "app": session.app, "mode": session.mode,
                              "device": session.device, "bots": []}
    bots: List[str] = []
    if not args.keep_key and not args.revoke:
        # Read with the key itself, whatever the environment holds: it is THIS key we are about to revoke.
        try:
            client = functions or Functions(session.secret)
            try:
                bots = sorted(fn.name for fn in client.list() if KEY_SECRET in fn.secrets)
            finally:
                if functions is None:
                    client.close()
        except FunctionsError:
            bots = []                       # no access to hosted bots: no bot can hold the key
    if args.keep_key or bots:
        _login.Session.forget()
        result["bots"] = bots
        why = (f"{', '.join(bots)} may run with it ({KEY_SECRET} of a bot with sdk=True). Once they have another "
               "key, revoke it in the Console (Developers › Keys), or: technas login <code>, then "
               "technas logout --revoke" if bots else "Revoke it in the Console (Developers › Keys) when you want.")
        out.say(f"{out.style.done()} Logged out of {session.app or 'your app'} ({session.mode}) on this machine.\n"
                f"{out.style.warning()} The key is still valid. {why}", result)
        return 0
    try:
        _login.Session.close()
    except _login.LoginError as error:
        # The file is gone already; the key may still be valid.
        out.beside(f"{out.err_style.done()} Logged out on this machine, but the key is not revoked.\n")
        return _login_fail(out, error)
    result["revoked"] = True
    out.say(f"{out.style.done()} Logged out of {session.app or 'your app'} ({session.mode}): the key of this "
            f"machine ({session.device}) is revoked and forgotten.", result)
    return 0


def _upgrade(args: argparse.Namespace, out: _Out) -> int:
    live = _tui.Live(out.style, out.show)                    # steps in a terminal only: elsewhere the lines of 0.6.0
    with live.step(_STEPS["latest"]) as step:
        found = _update.latest(_update.UPGRADE_TIMEOUT)
        step.detail(_update.show(found) if found is not None else "")
    if found is None:
        return out.fail("update_check", "The latest version could not be read from GitHub.",
                        fix="Check your connection and run the same command again. By hand: pip install --upgrade "
                            "technas.")
    current = _update.parse(__version__)
    newer = current is None or found > current
    result = {"current": __version__, "latest": _update.show(found), "update_available": newer, "upgraded": False}
    if not newer:
        out.say(f"technas {__version__} is up to date.", result)
        return 0
    if args.check:
        out.say(f"technas {_update.show(found)} is available (you have {__version__}).\nUpdate: technas upgrade", result)
        return 0
    with live.step(_STEPS["upgrade"]) as step:
        step.note(f"pip install technas {_update.show(found)}")
        done = _update.pip_upgrade(found)
        step.detail(f"technas {_update.show(found)}")
    if done.returncode != 0:
        lines = [line.strip() for line in (done.stderr or done.stdout or "").splitlines() if line.strip()]
        return out.fail("upgrade_failed", f"pip could not install technas {_update.show(found)}: "
                        + (lines[-1] if lines else "no reason given"),
                        fix=f"Run it yourself to see everything: {Path(sys.executable).name} -m pip install --upgrade "
                            f"\"{_update.install_spec(found)}\". If a private index of this machine does not answer, "
                            f"put PIP_CONFIG_FILE={os.devnull} in front.")
    out.say(f"technas {_update.show(found)} is installed (you had {__version__}).", {**result, "upgraded": True})
    return 0


def _menus(args: argparse.Namespace, out: _Out, speech: Any = None) -> int:
    from . import _local, _menus_record

    root = Path(args.directory)
    manifest = _functions._check(args.directory, True, _functions._Watch()).manifest
    try:
        sentences = _local.menus(root, manifest["runtime"], manifest["entree"])
    except _local.LocalError as error:
        raise FunctionsError(error.code, error.message) from None
    except ValueError as error:
        raise FunctionsError("invalid_function", str(error)) from None
    if not sentences:
        raise FunctionsError("invalid_request", "this bot has no menu on calls: declare it with bot.menu(TREE, calls=True)")
    registry, folder = root / "menus.json", Path(args.out)
    left = _menus_record.missing(sentences, registry, folder, args.voice)
    signs = sum(len(words) for _, words in left)
    if args.dry_run or not left:
        out.say("\n".join([f"{len(sentences)} menu(s), {len(left)} to record ({signs} characters)"]
                          + [f"  {language}  {words}" for language, words in left]),
                {"menus": len(sentences), "missing": [{"language": x, "text": y} for x, y in left], "characters": signs})
        return 0
    if not (args.base_url or "").startswith("https://"):
        raise _Usage("--base-url is missing: the public https address of the folder where you put the files, e.g. "
                     "--base-url https://media.example.com/menus")
    if speech is None:
        from .speech import Speech
        speech = Speech()
    from .llm import AIError
    try:
        done = _menus_record.record(sentences, speech, registry=registry, out=folder, base_url=args.base_url.rstrip("/"),
                                    voice=args.voice, max_credits=args.max_credits, tell=lambda line: out.show(line + "\n"))
    except AIError as error:
        raise FunctionsError(error.code, f"{error.message}. What was recorded is kept: run the command again") from None
    out.say(f"{len(done['recorded'])} menu(s) recorded in {folder} for {done['credits']} AI credits. Now put these files at "
            f"{args.base_url}, then `technas deploy {args.directory}`.", {**done, "registry": str(registry)})
    return 0


_LOCAL = {"init": _init, "run": _run, "chat": _chat, "check": _check, "guide": _guide_command, "upgrade": _upgrade, "menus": _menus}
_REMOTE = {"deploy": _deploy, "list": _list, "versions": _versions, "rollback": _rollback, "promote": _promote, "tracks": _tracks, "remove": _remove,
           "logs": _logs, "invoke": _invoke, "handoffs": _handoffs, "handback": _handback}


def main(argv: Optional[Sequence[str]] = None, *, functions: Optional[Functions] = None, phone: Optional[Phone] = None,
         stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None, stderr: Optional[TextIO] = None,
         ask: Callable[[str], str] = getpass.getpass, keys: Optional[Iterable[str]] = None,
         sleep: Callable[[float], None] = time.sleep, plain: bool = False) -> int:
    """Run the command and return its exit code. The keyword arguments are for tests.

    ``phone``: the ``Phone`` client of ``technas phone``. ``keys``: the keys pressed, given in advance. ``sleep``: how ``logs --follow`` waits. ``plain``: no
    colour and nothing that moves, whatever the environment says (the MCP server asks for it).
    """
    arguments = list(sys.argv[1:] if argv is None else argv)
    code = _main(arguments, functions, stdin, stdout, stderr, ask, keys, sleep, plain, phone)
    # After the command, never before: say when a newer version exists (at most one look a day).
    _update.notice(next((a for a in arguments if not a.startswith("-")), None), "--json" in arguments, stderr or sys.stderr)
    return code


def _main(arguments: List[str], functions: Optional[Functions], stdin: Optional[TextIO], stdout: Optional[TextIO],
          stderr: Optional[TextIO], ask: Callable[[str], str], keys: Optional[Iterable[str]],
          sleep: Callable[[float], None], plain: bool, phone: Optional[Phone] = None) -> int:
    as_json, cut = "--json" in arguments, {"no_color": "--no-color" in arguments, "plain": plain}
    out = _Out(stdout or sys.stdout, stderr or sys.stderr, as_json,
               _tui.Style.of(stdout or sys.stdout, as_json=as_json, **cut),
               _tui.Style.of(stderr or sys.stderr, as_json=as_json, **cut))
    out.stdin, out.sleep = stdin or sys.stdin, sleep
    # Questions and keys: only for a person at a terminal (or keys given in advance, for tests).
    out.interactive = not as_json and not plain and (keys is not None or _tui.is_terminal(out.stdin, stdout or sys.stdout))
    if out.interactive:
        out.keys = _tui.ScriptedKeys(keys) if keys is not None else (_tui.keyboard(out.stdin) if out.style.animate else None)
    for name in SECRET_ENVS:
        out.hide(os.environ.get(name))
    kept = _login.Session.current()
    out.hide(kept.secret if kept else None)
    parser = _parser()
    try:
        if [a for a in arguments if a not in ("--json", "--no-color")] in (["--help"], ["-h"]):
            return _help(out)
        args = parser.parse_args(arguments)
        if args.command is None or (args.command in ("secrets", "settings", "channels", "profile", "menus") and args.action is None):
            raise _Usage("a command is missing. Try: technas --help (or: technas guide)")
        if args.command in _LOCAL:
            return _LOCAL[args.command](args, out)
        if args.command == "login":
            return _login_command(args, out)
        if args.command == "logout":
            return _logout_command(args, out, functions)
        if args.command == "mcp":
            from .mcp import serve  # imported here: only an agent needs it

            return serve(stdin or sys.stdin, stdout or sys.stdout, functions=functions)
        if args.command == "phone":
            # Its own client: the numbers are not read through the hosted bots.
            numbers = phone or Phone()
            try:
                return _phone(args, out, numbers)
            finally:
                if phone is None:
                    numbers.close()
        client = functions or Functions()
        try:
            if args.command == "secrets":
                return _secrets(args, out, client, stdin or sys.stdin, ask)
            if args.command == "settings":
                return _settings(args, out, client)
            if args.command == "channels":
                return _channels(args, out, client)
            if args.command == "profile":
                return _profile(args, out, client)
            return _REMOTE[args.command](args, out, client)
        finally:
            if functions is None:
                client.close()
    except _Usage as usage:
        command = next((a for a in arguments if not a.startswith("-")), None)
        known = command if command in {**_LOCAL, **_REMOTE, "login": 0, "logout": 0, "phone": 0, "secrets": 0, "settings": 0, "channels": 0, "profile": 0, "menus": 0, "mcp": 0} else None
        out.fail("usage", str(usage), fix=f"See the examples: technas {known} --help." if known else "See: technas --help, or technas guide.")
        if not arguments:
            # `technas` alone: the help follows, where the error went.
            out.beside("\n" + _help_text(out.err_style) + "\n")
        return 2
    except FunctionsError as error:
        return out.fail(error.code, error.message, error.defects, fix=_guide.remedy(error.code, error.status))
    except PhoneError as error:
        return out.fail(error.code, error.message, fix=_phone_remedy(error))
    except OSError as error:
        return out.fail("io", error.strerror or "the file or folder could not be read or written",
                        fix=_guide.remedy("io"))


if __name__ == "__main__":
    sys.exit(main())
