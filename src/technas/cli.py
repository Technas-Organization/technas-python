"""The ``technas`` command: write, try and host the code of your WhatsApp bot from a terminal.

    technas guide                            # everything, offline (--json: the same as data)
    technas init my_bot                      # an example bot (never replaces a file; --more: every case)
    technas run my_bot --message "42"        # play it HERE: no key, no deploy
    technas run my_bot --call-speech "Allô"  # a turn of a voice call, or a step into the AI (--before-reply…)
    technas check my_bot                     # everything deploy verifies, nothing sent
    technas deploy my_bot                    # a new version in service
    technas secrets set my_bot CLE_API       # the value is read on standard input, never an argument
    technas invoke my_bot --message "42"     # run the version in service once, as WhatsApp would
    technas logs my_bot -n 20
    technas rollback my_bot
    technas mcp                              # the same commands for an agent (MCP server on stdio)

The secret comes from ``TECHNAS_SECRET``, like the rest of the SDK. ``--json`` prints the result as
data, for a program. The exit code is 0 when it worked, 1 on an error, 2 on a wrong command line.
An error says what is wrong, then what to do. Neither your Technas secret nor the value of a
function secret is ever printed.
"""

from __future__ import annotations

import argparse
import dataclasses
import getpass
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, TextIO

from . import _guide, _templates, _update
from ._version import __version__
from .bot import CALL_REASONS, UNKNOWN_REASONS
from .functions import (CACHE_DIR, CALL_EVENTS, KEY_SECRET, MANIFEST, RUNTIMES, SECRET_ENVS, Function, Functions,
                        FunctionsError, after_reply_event, before_reply_event, call_end_event, call_speech_event,
                        call_start_event, check, message_event, run_local, tool_call_event, tool_event, unknown_event)

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
_SECRET_NAME_RE = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
_STATE_FILE = "state.json"


class _Usage(Exception):
    """A wrong command line, said in one sentence."""


class _Out:
    """What the command prints. A value given to ``hide`` never leaves, whatever the server answers."""

    def __init__(self, stdout: TextIO, stderr: TextIO, as_json: bool) -> None:
        self._stdout, self._stderr, self.as_json = stdout, stderr, as_json
        self._hidden: List[str] = []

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

    def fail(self, code: str, message: str, defects: Sequence[str] = (), fix: Optional[str] = None) -> int:
        """What is wrong (the code, the message, one defect per line), then what to do."""
        if self.as_json:
            text = json.dumps({"error": {"code": code, "message": message, "defects": list(defects), "fix": fix}},
                              ensure_ascii=False, indent=2)
        else:
            text = "\n".join([f"error: {code}: {message}"] + [f"- {d}" for d in defects] + ([f"fix: {fix}"] if fix else []))
        print(self._clean(text), file=self._stderr)
        return 1


def _plain(value: Any) -> Any:
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def _when(epoch: Any) -> str:
    if not isinstance(epoch, (int, float)) or isinstance(epoch, bool):
        return "-"
    return time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(epoch)) + "Z"


def _summary(fn: Function) -> str:
    parts = [f"v{fn.version}" if fn.version is not None else "no version", fn.runtime or "-"]
    if fn.events:
        parts.append("events: " + ", ".join(fn.events))
    if fn.tools:
        parts.append("tools: " + ", ".join(fn.tools))
    if fn.instructions:
        parts.append("instructions: set")
    return f"{fn.name}  " + "  ".join(parts)


# ── The commands that stay on this machine ───────────────────────────────────────────────────

def _init(args: argparse.Namespace, out: _Out) -> int:
    root = Path(args.directory)
    name = args.name or re.sub(r"[^a-z0-9_]", "_", root.resolve().name.lower())
    if not _NAME_RE.fullmatch(name):
        if args.name:
            raise _Usage("--name is a lowercase letter, then 1 to 31 lowercase letters, digits or underscores")
        name = "my_bot"
    entry, files = _templates.files(args.runtime, name, args.more)
    manifest = json.dumps({"runtime": args.runtime, "entree": entry}, indent=2) + "\n"
    root.mkdir(parents=True, exist_ok=True)
    created, kept = [], []
    for filename, content in [(MANIFEST, manifest)] + files:
        path = root / filename
        try:
            # "x": the file is created only if it does not exist. An existing file is never replaced.
            with open(path, "x", encoding="utf-8") as handle:
                handle.write(content)
            created.append(filename)
        except FileExistsError:
            kept.append(filename)
    lines = [f"created {root / f}" for f in created] + [f"kept {root / f} (already there)" for f in kept]
    if created:
        where = args.directory
        if args.runtime == "node":
            lines.append(f"First: npm install technas   (in {where})")
        lines += [f"Try it here: technas run {where} --message \"42\"", f"Check it:    technas check {where}",
                  f"Deploy it:   technas deploy {where}", "Everything:  technas guide"]
    out.say("\n".join(lines), {"directory": str(root), "name": name, "runtime": args.runtime, "entry": entry,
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


_PLAYED = ("one of: --message \"text\" (and/or --choice id), --tool name --arg key=value, --call-start, "
           "--call-speech \"text\", --call-end, --before-reply \"text\", --tool-call name --arg key=value, "
           "--after-reply \"answer\", --unknown \"text\"")


def _event(args: argparse.Namespace) -> Dict[str, Any]:
    """The event the command line describes: a message, a choice, a tool call, a turn of a voice call, a step
    into the AI, or (invoke) raw JSON."""
    raw = getattr(args, "event", None)
    # With --tool-call and --after-reply, --message is the question of the person.
    asked = args.tool_call is not None or args.after_reply is not None
    message = (args.message is not None and not asked) or args.choice is not None
    given = [name for name, there in (
        ("event", raw is not None), ("message", message), ("tool", args.tool is not None),
        ("call_start", args.call_start), ("call_speech", args.call_speech is not None), ("call_end", args.call_end),
        ("before_reply", args.before_reply is not None), ("tool_call", args.tool_call is not None),
        ("after_reply", args.after_reply is not None), ("unknown", args.unknown is not None)) if there]
    if len(given) != 1:
        raise _Usage(f"say what to play, {_PLAYED}" + (", or the event as JSON" if hasattr(args, "event") else ""))
    kind = given[0]
    if args.arg and kind not in ("tool", "tool_call"):
        raise _Usage("--arg goes with --tool or --tool-call: --tool etat_commande --arg numero=42")
    if args.state is not None and kind in ("event", "tool"):
        raise _Usage("--state goes with a message, a call or a step into the AI: it is the memory of a conversation")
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
    if kind == "call_start":
        return call_start_event(args.sender, state=state)
    if kind == "call_speech":
        return call_speech_event(args.call_speech, args.sender, state=state)
    if kind == "call_end":
        return call_end_event(args.sender, reason=args.reason or "hangup", state=state)
    if kind == "before_reply":
        return before_reply_event(args.before_reply, args.sender, args.sender_name, state=state)
    if kind == "tool_call":
        return tool_call_event(args.tool_call, _typed(_pairs(args.arg, "--arg")), args.sender, text=args.message or "",
                               state=state)
    if kind == "after_reply":
        return after_reply_event(args.after_reply, args.sender, text=args.message or "", state=state)
    if kind == "unknown":
        return unknown_event(args.unknown, args.sender, args.sender_name, reason=args.reason or "unknown", state=state)
    return message_event(args.message or "", args.sender, args.sender_name, choice=args.choice, state=state)


def _memory(root: Path) -> Dict[str, Any]:
    try:
        kept = json.loads((root / CACHE_DIR / _STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _remember(root: Path, sender: str, state: Optional[Mapping[str, Any]]) -> None:
    kept = _memory(root)
    if state:
        kept[sender] = dict(state)
    else:
        kept.pop(sender, None)
    folder = root / CACHE_DIR
    folder.mkdir(exist_ok=True)
    (folder / _STATE_FILE).write_text(json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _answer_lines(run: Any, where: str) -> List[str]:
    lines = [f"{run.outcome or ('ok' if run.ok else 'failed')}  {where}  {run.ms if run.ms is not None else '-'} ms"]
    if run.response is not None:
        lines.append(json.dumps(run.response, ensure_ascii=False, indent=2))
    if run.logs:
        lines += ["logs:"] + [f"  {line}" for line in run.logs.splitlines()]
    return lines


def _run(args: argparse.Namespace, out: _Out) -> int:
    root = Path(args.directory)
    secrets = _pairs(args.secret, "--secret")
    for key, value in secrets.items():
        out.hide(value)
        if not _SECRET_NAME_RE.fullmatch(key):
            raise _Usage("the name of a secret is capital letters, digits and underscores, e.g. --secret CLE_API=test")
    event = _event(args)
    conversation = event.get("type") != "connector.tool"     # written messages, calls and AI steps share one memory
    sender = str(event.get("from") or "")
    if conversation:
        if "state" in event:
            _remember(root, sender, event["state"])        # --state replaces the memory kept
        else:
            event["state"] = _memory(root).get(sender) or {}
    run = run_local(root, event, secrets=secrets)
    lines = _answer_lines(run, "local")
    if conversation and run.ok and isinstance(run.response, dict) and "etat" in run.response:
        _remember(root, sender, run.response["etat"])
        lines.append(f"memory kept in {root / CACHE_DIR / _STATE_FILE} for the next run (start over: --state '{{}}')"
                     if run.response["etat"] else "memory of the conversation: forgotten")
    if not run.ok and not out.as_json:
        lines.append("fix: read the last line above, correct the code, run the same command again.")
    out.say("\n".join(lines), run)
    return 0 if run.ok else 1


def _size(count: int) -> str:
    return f"{count / 1024:.1f} KB" if count < 1024 * 1024 else f"{count / (1024 * 1024):.1f} MB"


def _check(args: argparse.Namespace, out: _Out) -> int:
    found = check(args.directory, cache=not args.no_cache)
    manifest = found.manifest
    tools = [f"{tool['nom']}({', '.join((tool.get('parametres') or {}).get('properties') or {})})"
             for tool in manifest.get("outils") or []]
    rows = [("runtime", f"{manifest['runtime']} ({manifest['entree']})"),
            ("events", ", ".join(manifest.get("evenements") or ["whatsapp.message"])),
            ("tools", ", ".join(tools) or "none"),
            ("timeout", f"{manifest.get('delai_s', 3):g} s"),
            ("network", ", ".join(manifest.get("reseau") or []) or "no host named"),
            ("clock", f"{manifest.get('fuseau') or 'the time zone of each number'}, language {manifest.get('langue') or 'not set'}"),
            ("fallback", manifest.get("repli") or "the default sentence of Technas"),
            *([("calls", "answered by this bot once Technas has opened voice calls for your account (one bot per account)")]
              if any(event in CALL_EVENTS for event in manifest.get("evenements") or []) else []),
            *([("ai", f"your instructions ({len(manifest['consignes']):,} characters) are added after the rules of Technas")]
              if manifest.get("consignes") else []),
            ("sdk", "the whole SDK is packed; deploy stores TECHNAS_SECRET for ctx.technas" if found.sdk
             else "technas.bot only (Bot(…, sdk=True) adds ctx.technas)"),
            ("archive", f"{found.files} files, {_size(found.size)} of {_size(10 * 1024 * 1024)}")]
    lines = [f"{manifest['nom']} is ready to deploy. Nothing was sent."] + [f"  {name:<9} {value}" for name, value in rows]
    lines += [f"warning: {warning}" for warning in found.warnings]
    lines.append(f"Next: technas deploy {args.directory}")
    out.say("\n".join(lines), {"ok": True, "manifest": manifest, "archive": {"bytes": found.size, "files": found.files},
                               "sdk": found.sdk, "warnings": found.warnings})
    return 0


def _guide_command(args: argparse.Namespace, out: _Out) -> int:
    parser = _parser()
    out.say(_guide.text(parser).rstrip("\n"), _guide.data(parser) if out.as_json else None)
    return 0


# ── The commands that call Technas ───────────────────────────────────────────────────────────

def _deploy(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    fn, sdk = functions._deploy(args.directory, not args.no_cache, not args.no_key)
    lines = [f"Deployed {_summary(fn)}"]
    if sdk and KEY_SECRET in fn.secrets:
        lines.append(f"{KEY_SECRET} stored as a secret of this bot, so ctx.technas works")
    elif sdk:
        lines.append(f"{KEY_SECRET} is not a secret of this bot yet, and ctx.technas needs it: "
                     f"technas secrets set {fn.name} {KEY_SECRET}")
    lines.append(f"Try it: technas invoke {fn.name} --message \"42\"")
    out.say("\n".join(lines), fn)
    return 0


def _list(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    found = functions.list()
    out.say("\n".join(_summary(fn) for fn in found) or "No function yet. Start with: technas init", found)
    return 0


def _versions(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    fn = functions.get(args.name)
    lines = [f"v{v.version}  {_when(v.created_at)}  {(v.digest or '-')[:12]}{'  in service' if v.active else ''}"
             for v in fn.versions]
    out.say("\n".join(lines) or f"{fn.name} has no version", fn.versions)
    return 0


def _rollback(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    fn = functions.rollback(args.name, args.version)
    out.say(f"{fn.name} is back on v{fn.version}", fn)
    return 0


def _remove(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    removed = functions.remove(args.name)
    out.say(f"Removed {args.name}", {"removed": removed})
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


def _logs(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    logs = functions.logs(args.name, args.n)
    blocks = []
    for log in logs:
        head = f"{_when(log.at)}  v{log.version}  {log.event or '-'}  {log.outcome or '-'}  {log.ms if log.ms is not None else '-'} ms"
        blocks.append(head + "".join(f"\n  {line}" for line in log.lines.splitlines()))
    out.say("\n".join(blocks) or f"{args.name} has not run yet", logs)
    return 0


def _invoke(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    run = functions.invoke(args.name, _event(args))
    out.say("\n".join(_answer_lines(run, f"v{run.version}")), run)
    return 0 if run.ok else 1


# ── The command line ─────────────────────────────────────────────────────────────────────────

class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        if message.startswith("unrecognized arguments"):
            # Not echoed: it may be the value of a secret typed as an argument by mistake.
            message = "too many arguments (the value of a secret is never an argument: it is read on standard input)"
        raise _Usage(message)


def _parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="print the result as JSON, for a program")
    parser = _Parser(prog="technas", parents=[common], formatter_class=argparse.RawDescriptionHelpFormatter,
                     description="New here? Run `technas guide`: everything, offline, from the empty folder to the rollback.\n\n"
                                 "Write, try and host the code of your WhatsApp bot at Technas. The secret is read from "
                                 f"{SECRET_ENVS[0]}.\nPilot: access opens on request.",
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

    def playable(sub: argparse.ArgumentParser, state_help: str) -> None:
        sub.add_argument("--message", metavar="TEXT", help="a person writes this text (with --tool-call and "
                                                           "--after-reply: the question the person asked)")
        sub.add_argument("--choice", metavar="ID", help="a person picks this choice (the id given to Reply.choices)")
        sub.add_argument("--state", metavar="JSON", help=state_help)
        sub.add_argument("--tool", metavar="NAME", help="the AI calls this tool")
        sub.add_argument("--arg", metavar="KEY=VALUE", action="append",
                         help="one argument of the tool (repeat it); with --tool the bot reads the text as the declared "
                              "type; with --tool-call a number, true, false or null is read as such")
        sub.add_argument("--call-start", action="store_true", help="a person calls the number (@bot.on_call_start): "
                                                                   "prints the greeting. No call is placed")
        sub.add_argument("--call-speech", metavar="TEXT", help="the caller says this (@bot.on_call_speech)")
        sub.add_argument("--call-end", action="store_true", help="the call is over (@bot.on_call_end)")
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

    guide = add(commands, "guide", "print the whole guide, offline: classes, commands, limits, errors and what to do",
                ["technas guide", "technas guide --json"])
    del guide

    init = add(commands, "init", "create a bot to start from: technas.json and its code (never replaces a file)",
               ["technas init my_bot", "technas init my_bot --more", "technas init my_bot --runtime node --name suivi_commande"])
    init.add_argument("directory", nargs="?", default=".", help="the folder to create or fill (default: here)")
    init.add_argument("--runtime", choices=RUNTIMES, default="python", help="python (default) or node")
    init.add_argument("--name", help="the name of the bot (default: the name of the folder)")
    init.add_argument("--more", action="store_true",
                      help="the complete, commented model: several messages, link, choices, memory of the conversation, "
                           "hand-off, typed tools, secret, logs, outbound call, error caught, a voice call, the four "
                           "steps into the Technas AI, and its tests")

    run = add(commands, "run", "play the bot of a folder on THIS machine: no key, no deploy",
              ["technas run my_bot --message \"42\"", "technas run my_bot --choice oui",
               "technas run my_bot --message \"42\" --secret CLE_API=test",
               "technas run my_bot --tool etat_commande --arg numero=42", "technas run my_bot --message \"Bonjour\" --state '{}'",
               "technas run my_bot --call-start", "technas run my_bot --call-speech \"Où est ma commande ?\"",
               "technas run my_bot --call-end --reason silence", "technas run my_bot --before-reply \"horaires\"",
               "technas run my_bot --tool-call rembourser --arg montant=150",
               "technas run my_bot --after-reply \"Votre commande part demain.\" --message \"Où est ma commande ?\"",
               "technas run my_bot --unknown \"Vous livrez sur Mars ?\" --reason unknown"])
    run.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    playable(run, "the memory of the conversation to start from, as JSON. Without it, the memory of the last run is "
                  "reused (kept in .technas/state.json, per sender); --state '{}' starts over")
    run.add_argument("--secret", metavar="KEY=VALUE", action="append",
                     help="a secret for this run only (repeat it). A test value: the real one goes through `technas secrets set`")

    checked = add(commands, "check", "verify everything deploy verifies (the bot loads, manifest, limits, packages, "
                                     "archive) and send nothing", ["technas check my_bot", "technas check my_bot --json"])
    checked.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    checked.add_argument("--no-cache", action="store_true", help="install the packages of requirements.txt again")

    deploy = add(commands, "deploy", "put the bot of a folder in service, as a new version",
                 ["technas deploy my_bot", "technas deploy my_bot --no-cache"])
    deploy.add_argument("directory", nargs="?", default=".", help="the folder of the bot (default: here)")
    deploy.add_argument("--no-cache", action="store_true", help="install the packages of requirements.txt again")
    deploy.add_argument("--no-key", action="store_true",
                        help="for a bot with sdk=True: do not store TECHNAS_SECRET as a secret of the bot")

    add(commands, "list", "your bots in service", ["technas list", "technas list --json"])
    add(commands, "versions", "the versions kept for a bot, and the one in service",
        ["technas versions my_bot"]).add_argument("name", help="the name of the bot")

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

    logs = add(commands, "logs", "the last runs of a bot: outcome, duration, what ctx.log wrote",
               ["technas logs my_bot", "technas logs my_bot -n 5 --json"])
    logs.add_argument("name", help="the name of the bot")
    logs.add_argument("-n", type=int, default=20, help="how many runs (default 20)")

    invoke = add(commands, "invoke", "run the version in service once, as WhatsApp would, and print its answer "
                                     "(sends nothing to anyone)",
                 ["technas invoke my_bot --message \"42\"", "technas invoke my_bot --choice oui",
                  "technas invoke my_bot --tool etat_commande --arg numero=42", "technas invoke my_bot --call-start",
                  "technas invoke my_bot --call-speech \"Où est ma commande ?\"", "technas invoke my_bot --call-end --reason silence",
                  "technas invoke my_bot --before-reply \"horaires\"", "technas invoke my_bot --tool-call rembourser --arg montant=150",
                  "technas invoke my_bot --after-reply \"Votre commande part demain.\" --message \"Où est ma commande ?\"",
                  "technas invoke my_bot --unknown \"Vous livrez sur Mars ?\""])
    invoke.add_argument("name", help="the name of the bot")
    invoke.add_argument("event", nargs="?", help="the event as raw JSON (prefer --message, --tool, --call-speech…)")
    playable(invoke, "the memory of the conversation to start from, as JSON (default: the one the server keeps for the sender)")

    add(commands, "remove", "delete a bot, its versions and its secrets", ["technas remove my_bot"]) \
        .add_argument("name", help="the name of the bot")
    upgrade = add(commands, "upgrade", "install the latest version of technas, with the Python that runs this command",
                  ["technas upgrade", "technas upgrade --check"])
    upgrade.add_argument("--check", action="store_true", help="only say whether a newer version exists (exit code 0)")
    add(commands, "mcp", "serve these commands to an agent: an MCP server on standard input and output "
                         "(no tool sets a secret)", ["technas mcp"])
    return parser


def _upgrade(args: argparse.Namespace, out: _Out) -> int:
    found = _update.latest(_update.UPGRADE_TIMEOUT)
    if found is None:
        return out.fail("update_check", "The latest version could not be read from GitHub.",
                        fix="Check your connection and run the same command again. By hand: pip install --upgrade "
                            f"\"technas @ git+https://github.com/{_update.REPOSITORY}@vX.Y.Z\".")
    current = _update.parse(__version__)
    newer = current is None or found > current
    result = {"current": __version__, "latest": _update.show(found), "update_available": newer, "upgraded": False}
    if not newer:
        out.say(f"technas {__version__} is up to date.", result)
        return 0
    if args.check:
        out.say(f"technas {_update.show(found)} is available (you have {__version__}).\nUpdate: technas upgrade", result)
        return 0
    done = _update.pip_upgrade(found)
    if done.returncode != 0:
        lines = [line.strip() for line in (done.stderr or done.stdout or "").splitlines() if line.strip()]
        return out.fail("upgrade_failed", f"pip could not install technas {_update.show(found)}: "
                        + (lines[-1] if lines else "no reason given"),
                        fix=f"Run it yourself to see everything: {Path(sys.executable).name} -m pip install --upgrade "
                            f"\"{_update.install_spec(found)}\". If a private index of this machine does not answer, "
                            f"put PIP_CONFIG_FILE={os.devnull} in front.")
    out.say(f"technas {_update.show(found)} is installed (you had {__version__}).", {**result, "upgraded": True})
    return 0


_LOCAL = {"init": _init, "run": _run, "check": _check, "guide": _guide_command, "upgrade": _upgrade}
_REMOTE = {"deploy": _deploy, "list": _list, "versions": _versions, "rollback": _rollback, "remove": _remove,
           "logs": _logs, "invoke": _invoke}


def main(argv: Optional[Sequence[str]] = None, *, functions: Optional[Functions] = None,
         stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None, stderr: Optional[TextIO] = None,
         ask: Callable[[str], str] = getpass.getpass) -> int:
    """Run the command and return its exit code. The keyword arguments are for tests."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    code = _main(arguments, functions, stdin, stdout, stderr, ask)
    # After the command, never before: say when a newer version exists (at most one look a day).
    _update.notice(next((a for a in arguments if not a.startswith("-")), None), "--json" in arguments, stderr or sys.stderr)
    return code


def _main(arguments: List[str], functions: Optional[Functions], stdin: Optional[TextIO], stdout: Optional[TextIO],
          stderr: Optional[TextIO], ask: Callable[[str], str]) -> int:
    out = _Out(stdout or sys.stdout, stderr or sys.stderr, "--json" in arguments)
    for name in SECRET_ENVS:
        out.hide(os.environ.get(name))
    parser = _parser()
    try:
        args = parser.parse_args(arguments)
        if args.command is None or (args.command == "secrets" and args.action is None):
            raise _Usage("a command is missing. Start with: technas guide")
        if args.command in _LOCAL:
            return _LOCAL[args.command](args, out)
        if args.command == "mcp":
            from .mcp import serve  # imported here: only an agent needs it

            return serve(stdin or sys.stdin, stdout or sys.stdout, functions=functions)
        client = functions or Functions()
        try:
            if args.command == "secrets":
                return _secrets(args, out, client, stdin or sys.stdin, ask)
            return _REMOTE[args.command](args, out, client)
        finally:
            if functions is None:
                client.close()
    except _Usage as usage:
        command = next((a for a in arguments if not a.startswith("-")), None)
        known = command if command in {**_LOCAL, **_REMOTE, "secrets": 0, "mcp": 0} else None
        out.fail("usage", str(usage), fix=f"See the examples: technas {known} --help." if known else "See: technas --help, or technas guide.")
        return 2
    except FunctionsError as error:
        return out.fail(error.code, error.message, error.defects, fix=_guide.remedy(error.code, error.status))
    except OSError as error:
        return out.fail("io", error.strerror or "the file or folder could not be read or written",
                        fix=_guide.remedy("io"))


if __name__ == "__main__":
    sys.exit(main())
