"""``technas mcp``: the ``technas`` command for an agent, as an MCP server on standard input and output.

    {"mcpServers": {"technas": {"command": "technas", "args": ["mcp"], "env": {"TECHNAS_SECRET": "tps_test_…"}}}}

JSON-RPC 2.0, one message per line (``initialize``, ``ping``, ``tools/list``, ``tools/call``). Written
by hand on the standard library: no dependency. Each tool runs the command of the same name with
``--json`` and returns what it printed.

No tool sets a secret: the value of a secret must never pass through an agent. The agent gives the
person the command to run (``technas secrets set <name> <KEY>``), and the person runs it.
"""

from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Mapping, Optional, TextIO

from ._version import __version__

__all__ = ["serve", "TOOLS", "Tool"]

#: The versions of the protocol this server speaks; the first is the one offered to an unknown client.
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

_NAME = {"type": "string", "description": "The name of the bot: a lowercase letter, then 1 to 31 lowercase letters, "
                                          "digits or underscores", "pattern": "^[a-z][a-z0-9_]{1,31}$"}
_DIRECTORY = {"type": "string", "description": "The folder of the bot (absolute, or relative to where the server runs)"}
_SENDER = {"type": "string", "description": "The number of the person, digits only (default 22890000000)"}
_PLAY: Dict[str, Any] = {
    "message": {"type": "string", "description": "A person writes this text"},
    "choice": {"type": "string", "description": "A person picks this choice (the id given to Reply.choices)"},
    "media": {"type": "string", "description": "A person sends this file (@bot.on_media), `message` being its caption. "
                                               "With technas_run: the path of a file of this machine. With "
                                               "technas_invoke: an https:// address the hosted bot reads"},
    "reply_to": {"type": "string", "description": "The person answers this message in particular: its id (message.reply_to.id)"},
    "location": {"type": "string", "description": "The person shares a place: a latitude, a comma, a longitude, e.g. 6.13,1.22"},
    "state": {"type": "object", "description": "The memory of the conversation to start from"},
    "tool": {"type": "string", "description": "The AI calls this tool (instead of message or choice)"},
    "arguments": {"type": "object", "description": "The arguments of the tool (`tool` or `tool_call`), e.g. {\"numero\": \"42\"}"},
    "call_start": {"type": "boolean", "description": "A person calls the number (@bot.on_call_start): reads the greeting. No call is placed"},
    "call_speech": {"type": "string", "description": "The caller says this (@bot.on_call_speech)"},
    "call_keys": {"type": "string", "description": "A voice call: the caller presses these keys, 0-9 and *, 32 at "
                                                   "most, then # (@bot.on_call_keys); \"\" for a # alone"},
    "keys_end": {"type": "string", "enum": ["terminator", "timeout", "max"],
                 "description": "With call_keys: how the keys ended, terminator (the caller pressed #, default), "
                                "timeout (3 seconds without a key) or max (32 keys)"},
    "call_video": {"type": "string", "description": "A video call: the bot receives this image of the camera of the "
                                                    "caller, the path of a JPEG file of this machine "
                                                    "(@bot.on_call_video). The image is never printed"},
    "video_at": {"type": "number", "minimum": 0,
                 "description": "With call_video: seconds since the call started when the image was taken"},
    "call_camera": {"type": "string", "enum": ["on", "off"],
                    "description": "A video call: the caller turns the camera off, or back on (@bot.on_call_camera)"},
    "camera_at": {"type": "number", "minimum": 0,
                  "description": "With call_camera: seconds since the call started when the camera changed"},
    "call_microphone": {"type": "string", "enum": ["on", "off"],
                    "description": "A call: the caller mutes the microphone, or opens it again (@bot.on_call_microphone)"},
    "microphone_at": {"type": "number", "minimum": 0,
                  "description": "With call_microphone: seconds since the call started when the microphone changed"},
    "call_interrupted": {"type": "boolean",
                         "description": "A call: the caller cuts the assistant off, by speaking over it or with a key "
                                        "(@bot.on_call_interrupted)"},
    "interrupted_at": {"type": "number", "minimum": 0,
                       "description": "With call_interrupted: seconds since the call started when the caller cut in"},
    "can_show": {"type": "boolean",
                 "description": "With a turn of a call: the call can show an image (can_show), as a video call on "
                                "Technas Chat for a bot with bot.call_show(); the answer says what the bot shows"},
    "call_stream": {"type": "boolean",
                    "description": "technas_run only: a call starts (@bot.on_call_start) and its live stream is "
                                   "served on this machine for the reader of the user's server (bot.call_stream). "
                                   "The call returns when the reader has read the stream to its end, or left"},
    "stream_audio": {"type": "string", "description": "With call_stream: a WAV file to replay (16-bit PCM, mono, "
                                                       "16,000 Hz); silence without it"},
    "stream_video": {"type": "string", "description": "With call_stream: a JPEG to repeat; a small grey image without it"},
    "stream_seconds": {"type": "number", "exclusiveMinimum": 0,
                       "description": "With call_stream: how long the stream plays once a reader connects"},
    "call_end": {"type": "boolean", "description": "The call is over (@bot.on_call_end)"},
    "due": {"description": "A reminder asked with ctx.later is due (@bot.on_due): its data, any JSON value, e.g. "
                           "{\"job\": \"a1\"} (null for none)"},
    "attempt": {"type": "integer", "minimum": 1, "maximum": 100,
                "description": "With due or callback: its place in the chain, 1 (default) to 100"},
    "key": {"type": "string", "description": "With due or callback: the key it was asked under (ctx.later(key=…), "
                                             "ctx.callback(key=…)), e.g. report"},
    "callback": {"description": "A return address asked with ctx.callback was called (@bot.on_callback): the body the "
                                "server sent, any JSON value, e.g. {\"ok\": true} (null for an empty body); its data in "
                                "`data`"},
    "expired": {"type": "boolean", "description": "With callback (null): nobody called the address in time"},
    "channel": {"type": "string", "enum": ["whatsapp", "instagram", "messenger", "telegram", "technas_chat", "call"],
                "description": "Where the person writes: whatsapp (default), instagram or messenger (a bot that declares "
                               "them with Bot(…, channels=[…])). With due or callback, also call (the person is still on "
                               "the call that asked it: the voice says the answer; technas_run only)"},
    "reason": {"type": "string", "description": "With call_end: hangup, silence, bot, handoff, limit or error. "
                                                "With unknown: unknown, unavailable, no_credits or off"},
    "before_reply": {"type": "string", "description": "A message is about to reach the Technas AI (@bot.before_reply). No model is called"},
    "tool_call": {"type": "string", "description": "The Technas AI is about to call this tool (@bot.on_tool_call decides). "
                                                   "The tool is not run. `message` is then the question of the person"},
    "after_reply": {"type": "string", "description": "The Technas AI wrote this answer (@bot.after_reply). "
                                                     "`message` is then the question of the person"},
    "unknown": {"type": "string", "description": "The Technas AI does not answer this message (@bot.on_unknown)"},
    "sender": _SENDER,
    "get": {"type": "string", "description": "For a web app (technas.web): a visitor sends GET on this path, e.g. "
                                             "/api/tarifs?jour=2026-12-20 (what follows the ? is the query)"},
    "post": {"type": "string", "description": "For a web app: a visitor sends POST on this path, with `data` as the body"},
    "put": {"type": "string", "description": "For a web app: a visitor sends PUT on this path, with `data` as the body"},
    "patch": {"type": "string", "description": "For a web app: a visitor sends PATCH on this path, with `data` as the body"},
    "delete": {"type": "string", "description": "For a web app: a visitor sends DELETE on this path"},
    "data": {"description": "With post, put or patch: the body of the request, a JSON object or a list. With "
                            "callback: what ctx.callback(data=…) gave"},
    "origin": {"type": "string", "description": "With a request of a web app: the site whose page asks, as a browser "
                                                "sends it, e.g. https://example.com"},
}
SECRET_REFUSAL = ("No MCP tool sets a secret: its value must never pass through an agent. Ask the person to run this "
                  "in their own terminal (the value is read on standard input, never an argument):\n"
                  "    technas secrets set {name} {key}\n"
                  "To remove one: technas secrets unset {name} {key}. To see the names: the technas_secrets_list tool.")


class _Refused(Exception):
    """A tool call that cannot run, said in one sentence the agent can act on."""


def _word(arguments: Mapping[str, Any], key: str, required: bool = True) -> Optional[str]:
    value = arguments.get(key)
    if value is None or value == "":
        if required:
            raise _Refused(f"`{key}` is required.")
        return None
    if not isinstance(value, str):
        raise _Refused(f"`{key}` is a string.")
    if value.startswith("-"):
        raise _Refused(f"`{key}` cannot start with a dash.")
    return value


def _play(arguments: Mapping[str, Any]) -> List[str]:
    argv: List[str] = []
    for key in ("message", "choice", "media", "reply_to", "location", "tool", "sender", "call_speech", "call_keys", "keys_end", "call_video", "call_camera", "call_microphone", "stream_audio", "stream_video", "reason", "channel", "key",
                "before_reply", "tool_call", "after_reply", "unknown", "get", "post", "put", "patch", "delete", "origin"):
        value = arguments.get(key)
        if value is not None:
            if not isinstance(value, str):
                raise _Refused(f"`{key}` is a string.")
            argv.append(f"--{key.replace('_', '-')}={value}")
    for key in ("call_start", "call_interrupted", "can_show", "call_stream", "call_end"):
        if arguments.get(key) is not None and not isinstance(arguments[key], bool):
            raise _Refused(f"`{key}` is true or false.")
        if arguments.get(key):
            argv.append(f"--{key.replace('_', '-')}")
    if arguments.get("video_at") is not None:
        if isinstance(arguments["video_at"], bool) or not isinstance(arguments["video_at"], (int, float)):
            raise _Refused("`video_at` is a number of seconds.")
        argv.append(f"--video-at={arguments['video_at']}")
    if arguments.get("camera_at") is not None:
        if isinstance(arguments["camera_at"], bool) or not isinstance(arguments["camera_at"], (int, float)):
            raise _Refused("`camera_at` is a number of seconds.")
        argv.append(f"--camera-at={arguments['camera_at']}")
    if arguments.get("microphone_at") is not None:
        if isinstance(arguments["microphone_at"], bool) or not isinstance(arguments["microphone_at"], (int, float)):
            raise _Refused("`microphone_at` is a number of seconds.")
        argv.append(f"--microphone-at={arguments['microphone_at']}")
    if arguments.get("interrupted_at") is not None:
        if isinstance(arguments["interrupted_at"], bool) or not isinstance(arguments["interrupted_at"], (int, float)):
            raise _Refused("`interrupted_at` is a number of seconds.")
        argv.append(f"--interrupted-at={arguments['interrupted_at']}")
    if arguments.get("stream_seconds") is not None:
        if isinstance(arguments["stream_seconds"], bool) or not isinstance(arguments["stream_seconds"], (int, float)):
            raise _Refused("`stream_seconds` is a number of seconds.")
        argv.append(f"--stream-seconds={arguments['stream_seconds']}")
    if "due" in arguments:
        argv.append("--due=" + json.dumps(arguments["due"], ensure_ascii=False))
    if "callback" in arguments:
        argv.append("--callback=" + json.dumps(arguments["callback"], ensure_ascii=False))
    if arguments.get("expired") is not None and not isinstance(arguments["expired"], bool):
        raise _Refused("`expired` is true or false.")
    if arguments.get("expired"):
        argv.append("--expired")
    if arguments.get("attempt") is not None:
        argv.append(f"--attempt={_whole(arguments, 'attempt')}")
    if arguments.get("data") is not None:
        if not isinstance(arguments["data"], (dict, list)):
            raise _Refused("`data` is an object or a list.")
        argv.append("--data=" + json.dumps(arguments["data"], ensure_ascii=False))
    if arguments.get("state") is not None:
        if not isinstance(arguments["state"], dict):
            raise _Refused("`state` is an object.")
        argv.append("--state=" + json.dumps(arguments["state"], ensure_ascii=False))
    given = arguments.get("arguments") or {}
    if not isinstance(given, dict):
        raise _Refused("`arguments` is an object, e.g. {\"numero\": \"42\"}.")
    guarded = arguments.get("tool_call") is not None
    for key, value in given.items():
        # With `tool`, the bot reads a text as the type the tool declares. With `tool_call`, the guard
        # receives each value with the type given here.
        argv.append(f"--arg={key}=" + (value if isinstance(value, str) and not guarded else json.dumps(value)))
    return argv


@dataclass(frozen=True)
class Tool:
    """One MCP tool: the command it runs, and what it takes."""

    name: str
    description: str
    properties: Dict[str, Any]
    argv: Callable[[Mapping[str, Any]], List[str]] = field(repr=False, compare=False, default=lambda a: [])
    required: tuple = ()
    #: True when the tool changes nothing, here or at Technas.
    read_only: bool = False
    #: True when what it does cannot be undone.
    destructive: bool = False

    def describe(self) -> Dict[str, Any]:
        schema: Dict[str, Any] = {"type": "object", "properties": self.properties, "additionalProperties": False}
        if self.required:
            schema["required"] = list(self.required)
        return {"name": self.name, "description": self.description, "inputSchema": schema,
                "annotations": {"readOnlyHint": self.read_only, "destructiveHint": self.destructive}}


TOOLS: List[Tool] = [
    Tool("technas_guide",
         "Read this first. The whole guide to hosted WhatsApp bots, offline: how to write a bot with technas.bot (Bot, "
         "Reply, tools, memory, choices, voice calls with Say, steps into the Technas AI), every command, every limit, "
         "every error and what to do about it.",
         {"format": {"type": "string", "enum": ["text", "json"], "description": "text (default) or json (the same as data)"}},
         lambda a: ["guide"] + (["--json"] if a.get("format") == "json" else []), read_only=True),
    Tool("technas_init",
         "Create a bot to start from in a folder: technas.json and its code. Never replaces a file. `more` writes the "
         "complete, commented model (several messages, link, choices, memory, hand-off, typed tools, secret, outbound "
         "call, a voice call, the steps into the Technas AI, a second file, tests), written with constants "
         "(Timezone, Language) and no magic string.",
         {"directory": _DIRECTORY, "runtime": {"type": "string", "enum": ["python", "node"]},
          "name": {**_NAME, "description": "The name of the bot (default: the name of the folder)"},
          "more": {"type": "boolean", "description": "Write the complete, commented model"},
          "menu": {"type": "boolean", "description": "Write a menu instead: choices, a sub-menu, a number kept, its "
                                                     "tests. Not with `more` or `web`"},
          "web": {"type": "boolean", "description": "A JSON API instead of a bot (technas.web): web.py with three "
                                                    "routes, a typed body and its tests. Not with `more`"}},
         lambda a: ["init", _word(a, "directory") or "."]
         + ([f"--runtime={_word(a, 'runtime')}"] if a.get("runtime") else [])
         + ([f"--name={_word(a, 'name')}"] if a.get("name") else []) + (["--more"] if a.get("more") is True else [])
         + (["--menu"] if a.get("menu") is True else []) + (["--web"] if a.get("web") is True else []),
         required=("directory",)),
    Tool("technas_check",
         "Verify everything deploy verifies for the bot of a folder (it loads, manifest, limits, packages, archive) "
         "and send nothing. Run it after each change, before technas_deploy.",
         {"directory": _DIRECTORY}, lambda a: ["check", _word(a, "directory") or "."], required=("directory",),
         read_only=True),
    Tool("technas_run",
         "Play the bot of a folder on this machine, with no key and no deploy: give `message` and/or `choice`, or "
         "`tool` with `arguments`; for a file a person sends, `media` (a path here), with `reply_to` and `location` "
         "when wanted; for a voice call, `call_start`, `call_speech`, `call_keys` (with `keys_end`), `call_video` (with `video_at`), `call_camera` (with `camera_at`), `call_microphone` (with `microphone_at`), `call_interrupted` (with `interrupted_at`), each with `can_show` for a call that can show an image, `call_stream` (the live stream of a call, served here for a reader) or `call_end`; "
         "for a step into the "
         "Technas AI, `before_reply`, `tool_call` with `arguments`, `after_reply` or `unknown`; for a reminder asked "
         "with ctx.later, `due` (its data) with `attempt`; for a return address of ctx.callback, `callback` (the body) "
         "with `data`, or `expired`. No call is placed and "
         "no model is called. The memory of the conversation is kept between two runs (per sender) unless `state` "
         "is given. Secrets are not taken here: a bot that reads one is run by the person, with "
         "`technas run <folder> --secret KEY=test-value`. For a web app (technas.web): one request, with `get`, or "
         "`post`, `put` or `patch` with `data`, or `delete`; the answer is {\"status\", \"json\"}. The local server "
         "(`technas run <folder> --web`) is started by the person: it runs until stopped.",
         {"directory": _DIRECTORY, **_PLAY}, lambda a: ["run", _word(a, "directory") or "."] + _play(a),
         required=("directory",)),
    Tool("technas_deploy",
         "Put the bot of a folder in service, as a new version (needs TECHNAS_SECRET). Run technas_check first.",
         {"directory": _DIRECTORY,
          "no_key": {"type": "boolean", "description": "For a bot with sdk=True: do not store TECHNAS_SECRET as a secret of the bot"},
          "note": {"type": "string", "maxLength": 500, "description": "What this version changes, for the person and their team"},
          "track": {"type": "string", "enum": ["internal", "external", "production"],
                    "description": "Give the version to a test only: internal (the team) or external (invited people). Default: production"}},
         lambda a: ["deploy", _word(a, "directory") or "."] + (["--no-key"] if a.get("no_key") is True else [])
         + _note(a) + _track_option(a, "track", "--track"),
         required=("directory",)),
    Tool("technas_list", "The bots in service on this account.", {}, lambda a: ["list"], read_only=True),
    Tool("technas_versions", "The versions kept for a bot, and the one in service.", {"name": _NAME},
         lambda a: ["versions", _word(a, "name") or ""], required=("name",), read_only=True),
    Tool("technas_rollback", "Put an earlier version of a bot back in service (default: the previous one).",
         {"name": _NAME, "version": {"type": "integer", "minimum": 1, "description": "The version to go back to"}},
         lambda a: ["rollback", _word(a, "name") or ""] + ([str(_whole(a, "version"))] if a.get("version") is not None else []),
         required=("name",)),
    Tool("technas_tracks", "The tests of a bot and its production: the version, the testers and the last 30 days of each, "
         "the link to share, and what the testers wrote.", {"name": _NAME},
         lambda a: ["tracks", _word(a, "name") or ""], required=("name",), read_only=True),
    Tool("technas_promote",
         "Move the version of a test up, as it was tested, without a new deploy. To production, everyone gets it: ask the "
         "person first.",
         {"name": _NAME, "from": {"type": "string", "enum": ["internal", "external"], "description": "The test it comes from"},
          "to": {"type": "string", "enum": ["external", "production"], "description": "Where it goes"}},
         lambda a: ["promote", _word(a, "name") or ""] + _track_option(a, "from", "--from") + _track_option(a, "to", "--to"),
         required=("name", "from", "to")),
    Tool("technas_logs", "The last runs of a bot: outcome, duration, what ctx.log wrote.",
         {"name": _NAME, "limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "How many runs (default 20)"}},
         lambda a: ["logs", _word(a, "name") or ""] + (["-n", str(_whole(a, "limit"))] if a.get("limit") is not None else []),
         required=("name",), read_only=True),
    Tool("technas_invoke",
         "Run the version in service once, as a person's message would, and read its answer. Sends nothing to anyone. Give "
         "`message` and/or `choice`, or `tool` with `arguments`; for a file a person sends, `media` (an https:// "
         "address); for a voice call, `call_start`, `call_speech`, `call_keys` (with `keys_end`), `call_video` (with `video_at`), `call_camera` (with `camera_at`), `call_microphone` (with `microphone_at`), `call_interrupted` (with `interrupted_at`) or "
         "`call_end`; for a step into the Technas AI, `before_reply`, `tool_call` with `arguments`, `after_reply` or "
         "`unknown`; for a reminder asked with ctx.later, `due` (its data) with `attempt`; for a return address of "
         "ctx.callback, `callback` (the body) with `data`, or `expired`. No call is placed and no "
         "model is called. For a web app (technas.web): one request, with `get`, "
         "or `post`, `put` or `patch` with `data`, or `delete`.",
         {"name": _NAME, **_PLAY}, lambda a: ["invoke", _word(a, "name") or ""] + _play(a), required=("name",)),
    Tool("technas_remove", "Delete a bot, its versions and its secrets. This cannot be undone: ask the person first.",
         {"name": _NAME}, lambda a: ["remove", _word(a, "name") or ""], required=("name",), destructive=True),
    Tool("technas_secrets_list",
         "The NAMES of the secrets of a bot (never their values). To set one, the person runs "
         "`technas secrets set <name> <KEY>` in their own terminal: no tool does it.",
         {"name": _NAME}, lambda a: ["secrets", "list", _word(a, "name") or ""], required=("name",), read_only=True),
]


def _track_option(arguments: Mapping[str, Any], key: str, option: str) -> List[str]:
    value = arguments.get(key)
    if value is None:
        return []
    if value not in ("internal", "external", "production"):
        raise _Refused(f"`{key}` is internal, external or production.")
    return [f"{option}={value}"]


def _note(arguments: Mapping[str, Any]) -> List[str]:
    """`--note=<text>`, in one word: a note may start with a dash."""
    note = arguments.get("note")
    if note is None:
        return []
    if not isinstance(note, str):
        raise _Refused("`note` is a string.")
    return [f"--note={note}"] if note.strip() else []


def _whole(arguments: Mapping[str, Any], key: str) -> int:
    value = arguments.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise _Refused(f"`{key}` is a whole number, 1 or more.")
    return value


class _Empty(io.StringIO):
    def isatty(self) -> bool:
        return False


def _call(name: Any, arguments: Any, functions: Any) -> Dict[str, Any]:
    """Run one tool and return an MCP tool result."""
    def result(text: str, failed: bool = False) -> Dict[str, Any]:
        return {"content": [{"type": "text", "text": text}], "isError": failed}

    if not isinstance(arguments, dict):
        return result("`arguments` is an object.", True)
    if isinstance(name, str) and name.startswith("technas_secret") and name != "technas_secrets_list":
        return result(SECRET_REFUSAL.format(name=arguments.get("name") if isinstance(arguments.get("name"), str) else "<name>",
                                            key=arguments.get("key") if isinstance(arguments.get("key"), str) else "<KEY>"), True)
    tool = next((t for t in TOOLS if t.name == name), None)
    if tool is None:
        raise LookupError(f"Unknown tool: {name!r}. The tools: {', '.join(t.name for t in TOOLS)}")
    unknown = sorted(k for k in arguments if k not in tool.properties)
    if unknown:
        hint = " A secret never goes through a tool." if any("secret" in k.lower() for k in unknown) else ""
        return result(f"{tool.name} does not take `{unknown[0]}`. It takes: {', '.join(tool.properties) or 'nothing'}.{hint}", True)
    try:
        argv = tool.argv(arguments)
    except _Refused as refused:
        return result(f"{tool.name}: {refused}", True)
    from .cli import main  # imported here: the command imports this module

    as_text = tool.name == "technas_guide" and "--json" not in argv
    stdout, stderr = io.StringIO(), io.StringIO()
    # plain: an agent reads this, so never a colour nor a control character, whatever the environment says.
    code = main(argv + ([] if as_text or "--json" in argv else ["--json"]), functions=functions, stdin=_Empty(""),
                stdout=stdout, stderr=stderr, plain=True)
    printed = stdout.getvalue().strip()
    if code == 0:
        return result(printed or "{}")
    # A run that failed still printed its answer (outcome, logs): the agent needs both.
    return result("\n".join(part for part in (printed, stderr.getvalue().strip()) if part), True)


def _answer(message: Any, functions: Any) -> Optional[Dict[str, Any]]:
    """The response to one JSON-RPC message, or ``None`` for a notification."""
    def error(code: int, text: str, identifier: Any = None) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": text}}

    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return error(-32600, "Invalid request: a JSON-RPC 2.0 object with a method is expected",
                     message.get("id") if isinstance(message, dict) else None)
    if "id" not in message:
        return None     # a notification (notifications/initialized, notifications/cancelled…): nothing to answer
    identifier, method = message["id"], message["method"]
    params = message.get("params") if isinstance(message.get("params"), dict) else {}

    def done(value: Dict[str, Any]) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": identifier, "result": value}

    if method == "initialize":
        wanted = params.get("protocolVersion")
        return done({"protocolVersion": wanted if wanted in PROTOCOLS else PROTOCOLS[0],
                     "capabilities": {"tools": {"listChanged": False}},
                     "serverInfo": {"name": "technas", "title": "Technas hosted bots", "version": __version__},
                     "instructions": "Write, try and host the code of a WhatsApp bot at Technas. Call technas_guide "
                                     "first. Work in this order: technas_init, edit the code, technas_run, "
                                     "technas_check, technas_deploy, technas_invoke, technas_logs. Never ask for, read "
                                     "or write the value of a secret: give the person the command "
                                     "`technas secrets set <name> <KEY>` to run themselves."})
    if method == "ping":
        return done({})
    if method == "tools/list":
        return done({"tools": [tool.describe() for tool in TOOLS]})
    if method == "tools/call":
        try:
            return done(_call(params.get("name"), params.get("arguments") or {}, functions))
        except LookupError as unknown:
            return error(-32602, str(unknown), identifier)
        except Exception as failure:  # the server must answer whatever a tool does
            return done({"content": [{"type": "text", "text": f"{type(failure).__name__}: the tool failed. "
                                                              "Run the same command in a terminal to see why."}],
                         "isError": True})
    return error(-32601, f"Method not found: {method}", identifier)


def serve(stdin: TextIO, stdout: TextIO, *, functions: Any = None) -> int:
    """Answer JSON-RPC messages, one per line, until standard input closes. ``functions``: for tests."""
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            answer: Optional[Dict[str, Any]] = {"jsonrpc": "2.0", "id": None,
                                                "error": {"code": -32700, "message": "Parse error: one JSON message per line"}}
        else:
            answer = _answer(message, functions)
        if answer is not None:
            stdout.write(json.dumps(answer, ensure_ascii=False) + "\n")
            stdout.flush()
    return 0
