"""The ``technas`` command: host the code of your WhatsApp bot from a terminal.

    technas init my_bot --runtime python     # technas.json and an example bot (never replaces a file)
    technas deploy my_bot                    # a new version in service
    technas secrets set my_bot CLE_API       # the value is read on standard input, never an argument
    technas invoke my_bot --message "42"     # run it once, as WhatsApp would
    technas logs my_bot -n 20
    technas rollback my_bot

The secret comes from ``TECHNAS_SECRET``, like the rest of the SDK. ``--json`` prints what the API
returned, for a program. The exit code is 0 when it worked, 1 on an error, 2 on a wrong command line.
Neither your Technas secret nor the value of a function secret is ever printed.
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
from typing import Any, Callable, List, Optional, Sequence, TextIO

from ._version import __version__
from .functions import EVENTS, MANIFEST, RUNTIMES, SECRET_ENVS, Function, Functions, FunctionsError, message_event

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")

_FALLBACK = "Désolé, je n'arrive pas à répondre pour le moment. Réessayez dans un instant."

_TOOL = {
    "nom": "etat_commande",
    "description": "Donne l'état d'une commande à partir de son numéro.",
    "parametres": {"type": "object",
                   "properties": {"numero": {"type": "string", "description": "Le numéro de la commande"}},
                   "required": ["numero"]},
}

_BOT_PYTHON = '''"""The code of your WhatsApp bot, hosted by Technas. Put it in service: technas deploy

Technas calls handle(event, ctx) for each event named in technas.json.
ctx.secrets: what `technas secrets set` stored. ctx.log(...): what `technas logs` shows.
"""


def handle(event, ctx):
    if event["type"] == "whatsapp.message":
        # A person wrote to the bot: answer with 1 to 5 actions.
        text = (event.get("text") or "").strip()
        ctx.log("message", text)
        if not text.isdigit():
            return {"actions": [{"type": "texte", "texte": "Bonjour ! Écrivez votre numéro de commande."}]}
        return {"actions": [{"type": "texte", "texte": f"Commande {text} : {order_state(text)}."}]}

    if event["type"] == "connector.tool" and event["outil"] == "etat_commande":
        # The AI of the flow calls one of the tools declared in technas.json.
        number = str(event["arguments"].get("numero", ""))
        return {"contenu": {"numero": number, "etat": order_state(number)}}

    return {"actions": [{"type": "humain", "texte": "Je préviens l'équipe."}]}


def order_state(number):
    # Replace with your own logic: a call to your API (declare its host in `reseau`), a computation…
    return "en préparation"
'''

_BOT_NODE = '''// The code of your WhatsApp bot, hosted by Technas. Put it in service: technas deploy
//
// Technas calls handle(event, ctx) for each event named in technas.json.
// ctx.secrets: what `technas secrets set` stored. ctx.log(...): what `technas logs` shows.

export async function handle(event, ctx) {
  if (event.type === "whatsapp.message") {
    // A person wrote to the bot: answer with 1 to 5 actions.
    const text = (event.text ?? "").trim();
    ctx.log("message", text);
    if (!/^[0-9]+$/.test(text)) {
      return { actions: [{ type: "texte", texte: "Bonjour ! Écrivez votre numéro de commande." }] };
    }
    return { actions: [{ type: "texte", texte: `Commande ${text} : ${orderState(text)}.` }] };
  }

  if (event.type === "connector.tool" && event.outil === "etat_commande") {
    // The AI of the flow calls one of the tools declared in technas.json.
    const number = String(event.arguments?.numero ?? "");
    return { contenu: { numero: number, etat: orderState(number) } };
  }

  return { actions: [{ type: "humain", texte: "Je préviens l'équipe." }] };
}

function orderState(number) {
  // Replace with your own logic: a call to your API (declare its host in `reseau`), a computation…
  return "en préparation";
}
'''

_ENTRIES = {"python": ("bot.py", _BOT_PYTHON), "node": ("bot.mjs", _BOT_NODE)}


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

    def fail(self, code: str, message: str, defects: Sequence[str] = ()) -> int:
        if self.as_json:
            text = json.dumps({"error": {"code": code, "message": message, "defects": list(defects)}},
                              ensure_ascii=False, indent=2)
        else:
            text = "\n".join([f"error: {code}: {message}"] + [f"- {d}" for d in defects])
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
    return f"{fn.name}  " + "  ".join(parts)


# ── The commands ─────────────────────────────────────────────────────────────────────────────

def _init(args: argparse.Namespace, out: _Out) -> int:
    root = Path(args.directory)
    name = args.name or re.sub(r"[^a-z0-9_]", "_", root.resolve().name.lower())
    if not _NAME_RE.fullmatch(name):
        if args.name:
            raise _Usage("--name is a lowercase letter, then 1 to 31 lowercase letters, digits or underscores")
        name = "my_bot"
    entry, code = _ENTRIES[args.runtime]
    manifest = {"nom": name, "runtime": args.runtime, "entree": entry, "evenements": list(EVENTS),
                "outils": [_TOOL], "delai_s": 3, "memoire_mo": 128, "reseau": [], "repli": _FALLBACK}
    root.mkdir(parents=True, exist_ok=True)
    created, kept = [], []
    for filename, content in ((MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"), (entry, code)):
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
        lines.append(f"Next: technas deploy {args.directory}")
    out.say("\n".join(lines), {"directory": str(root), "name": name, "created": created, "kept": kept})
    return 0


def _deploy(args: argparse.Namespace, out: _Out, functions: Functions) -> int:
    fn = functions.deploy(args.directory)
    out.say(f"Deployed {_summary(fn)}\nTry it: technas invoke {fn.name} --message \"42\"", fn)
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
    if (args.event is None) == (args.message is None):
        raise _Usage("give the event as JSON, or --message \"text\" (one of the two)")
    if args.message is not None:
        event = message_event(args.message)
    else:
        try:
            event = json.loads(args.event)
        except ValueError:
            raise _Usage("the event is not valid JSON, e.g. '{\"type\": \"whatsapp.message\", \"text\": \"42\"}'") from None
        if not isinstance(event, dict):
            raise _Usage("the event is a JSON object")
    run = functions.invoke(args.name, event)
    lines = [f"{run.outcome or ('ok' if run.ok else 'failed')}  v{run.version}  {run.ms if run.ms is not None else '-'} ms",
             json.dumps(run.response, ensure_ascii=False, indent=2)]
    if run.logs:
        lines += ["logs:"] + [f"  {line}" for line in run.logs.splitlines()]
    out.say("\n".join(lines), run)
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
                        help="print what the API returned, as JSON")
    parser = _Parser(prog="technas", parents=[common],
                     description="Host the code of your WhatsApp bot at Technas. The secret is read from "
                                 f"{SECRET_ENVS[0]}. Pilot: access opens on request.")
    parser.add_argument("--version", action="version", version=f"technas {__version__}")
    commands = parser.add_subparsers(dest="command", metavar="command", parser_class=_Parser)

    def add(name: str, help_: str) -> argparse.ArgumentParser:
        return commands.add_parser(name, help=help_, description=help_, parents=[common])

    init = add("init", "create technas.json and an example bot (never replaces a file)")
    init.add_argument("directory", nargs="?", default=".")
    init.add_argument("--runtime", choices=RUNTIMES, default="python")
    init.add_argument("--name", help="the name of the function (default: the name of the folder)")

    deploy = add("deploy", "put the code of a folder in service, as a new version")
    deploy.add_argument("directory", nargs="?", default=".")

    add("list", "your functions")
    add("versions", "the versions kept for a function").add_argument("name")

    rollback = add("rollback", "put an earlier version back in service (default: the previous one)")
    rollback.add_argument("name")
    rollback.add_argument("version", nargs="?", type=int)

    secrets = add("secrets", "what the code reads in ctx.secrets")
    actions = secrets.add_subparsers(dest="action", metavar="set|unset|list", parser_class=_Parser)
    for action, help_ in (("set", "set a secret: the value is read on standard input, never an argument"),
                          ("unset", "remove a secret"), ("list", "the names of the secrets (never their values)")):
        sub = actions.add_parser(action, help=help_, description=help_, parents=[common])
        sub.add_argument("name")
        if action != "list":
            sub.add_argument("key")

    logs = add("logs", "the last runs of a function")
    logs.add_argument("name")
    logs.add_argument("-n", type=int, default=20, help="how many runs (default 20)")

    invoke = add("invoke", "run a function once with an event, and print its answer")
    invoke.add_argument("name")
    invoke.add_argument("event", nargs="?", help="the event, as JSON")
    invoke.add_argument("--message", help="a whatsapp.message event with this text")

    add("remove", "delete a function, its versions and its secrets").add_argument("name")
    return parser


def main(argv: Optional[Sequence[str]] = None, *, functions: Optional[Functions] = None,
         stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None, stderr: Optional[TextIO] = None,
         ask: Callable[[str], str] = getpass.getpass) -> int:
    """Run the command and return its exit code. The keyword arguments are for tests."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    out = _Out(stdout or sys.stdout, stderr or sys.stderr, "--json" in arguments)
    for name in SECRET_ENVS:
        out.hide(os.environ.get(name))
    parser = _parser()
    try:
        args = parser.parse_args(arguments)
        if args.command is None or (args.command == "secrets" and args.action is None):
            raise _Usage("a command is missing. Try: technas --help")
        if args.command == "init":
            return _init(args, out)
        client = functions or Functions()
        try:
            if args.command == "secrets":
                return _secrets(args, out, client, stdin or sys.stdin, ask)
            run = {"deploy": _deploy, "list": _list, "versions": _versions, "rollback": _rollback, "remove": _remove,
                   "logs": _logs, "invoke": _invoke}[args.command]
            return run(args, out, client)
        finally:
            if functions is None:
                client.close()
    except _Usage as usage:
        out.fail("usage", str(usage))
        return 2
    except FunctionsError as error:
        message = error.message
        if error.code == "unavailable" and error.status:
            message = (message + " " if message else "") + \
                "(hosted functions are a pilot: this account may not be in it yet. Ask Technas for access.)"
        return out.fail(error.code, message, error.defects)
    except OSError as error:
        return out.fail("io", error.strerror or "the file or folder could not be read or written")


if __name__ == "__main__":
    sys.exit(main())
