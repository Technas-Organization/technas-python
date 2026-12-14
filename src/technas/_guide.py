"""``technas guide``: everything about hosted bots, offline, as text for a person and as data for a program.

Nothing here is written twice: the commands are read from the command line itself, the classes from
``technas.bot``, the limits from the constants the code checks.
"""

from __future__ import annotations

import argparse
import dataclasses
import inspect
from typing import Any, Dict, List, Optional

from . import bot as _bot
from . import functions as _functions
from ._version import __version__

#: The classes of ``technas.bot``, in the order a newcomer meets them.
_CLASSES = ("Bot", "Message", "Context", "Reply", "Choice", "Link", "ToolResult", "Turn", "Tool", "Parameter")
_EXCEPTIONS = ("BotError", "ReplyError", "ToolError", "StateError", "MissingSecret")

MCP_CONFIG = {"mcpServers": {"technas": {"command": "technas", "args": ["mcp"], "env": {"TECHNAS_SECRET": "tps_test_…"}}}}

SERVER = {
    "python": "3.13", "node": "22", "architecture": "Linux x86_64", "memory_mb": _functions.MAX_MEMORY_MB,
    "clock": "UTC everywhere, except ctx.now() which is the time of the person",
    "packages": "The server installs nothing. `technas deploy` installs requirements.txt INTO the archive, as "
                "ready-made wheels for Linux x86_64 and Python 3.13 (kept in .technas/deps until the file changes; "
                "--no-cache installs again). A pure module copied into the folder works too. `technas run` uses the "
                "packages of your own environment. For a node bot, node_modules leaves with the code.",
    "module": "The hosted function has no SDK installed: `technas deploy` copies technas/bot.py (standard library "
              "only) into the archive. With Bot(…, sdk=True) the whole technas package and what it needs go in instead.",
    "sdk": "Bot(…, sdk=True) gives ctx.technas: the Technas SDK already connected (ctx.technas.pay, ctx.technas.llm, "
           "ctx.technas.whatsapp…), the same client as on your machine, created the first time you read it. It "
           "connects with the secret TECHNAS_SECRET of the bot, which `technas deploy` stores by itself (--no-key "
           "leaves it to you; the value is never shown). Each call to a Technas service from the bot counts as a call "
           "of your account: same quotas, same credits. Its network timeout is what is left of the run, and a run has "
           "30 seconds at most (6 with tools). On your machine, `technas run` gives ctx.technas the TECHNAS_SECRET of your terminal "
           "(use a tps_test_… key), and a test gives a stand-in: bot.test_message(…, technas=fake).",
}

UPDATE = {
    "command": "technas upgrade", "check": "technas upgrade --check", "disable_env": ["TECHNAS_NO_UPDATE_CHECK", "CI"],
    "source": "https://api.github.com/repos/Technas-Organization/technas-python/tags", "every_hours": 24,
    "cache": "~/.technas/update.json",
    "note": "After a command, at most once a day, technas looks whether a newer version exists and says so in two lines "
            "on standard error: `technas X.Y.Z is available (you have A.B.C).` then `Update: technas upgrade`. Never with "
            "--json, never when standard error is not a terminal, never for mcp and guide, never when "
            "TECHNAS_NO_UPDATE_CHECK=1 or CI is set. The look is one GET on the public tags of the repository: nothing "
            "about you is sent, and a failure is silent. `technas upgrade` installs the latest version with the Python "
            "that runs the command (pip install --upgrade \"technas @ git+https://github.com/Technas-Organization/"
            "technas-python@vX.Y.Z\"); `technas upgrade --check` only says whether there is one.",
}

#: What a newcomer must know before writing: the name, the timeout, constants, several messages, several files.
WRITING = {
    "name": "The name of a bot (the first argument of Bot) is how it is called on your account: a lowercase letter, then "
            "1 to 31 lowercase letters, digits or underscores. It is the name you give to technas deploy, invoke, logs "
            "and remove, and the one you write in a flow (\"fonction\": \"<name>\", or \"fonctions\": [\"<name>\"]). The "
            "people who write to the bot never see it. A bot, its secrets and its memory are kept under your account and "
            "this name: change the name and deploy, and you create ANOTHER bot, while the old one stays in service with "
            "its secrets and its memory (remove it with technas remove <old name>).",
    "timeout": f"timeout is how long one answer may take, in seconds: you choose, from {_bot.MIN_TIMEOUT} to "
               f"{_bot.MAX_TIMEOUT}. Past it, the person gets the fallback. If this bot has at least one tool called by "
               f"our AI (@bot.tool), the most you can choose is {_bot.MAX_TOOL_TIMEOUT}, for the whole bot (messages "
               "included): the AI is waiting for the tool during a live conversation. It is ONE value per bot; technas "
               "check refuses a greater one and says the value to write.",
    "constants": "Write constants, not strings: from technas.bot import Timezone, Language. Timezone.AFRICA_LOME, "
                 "Timezone.EUROPE_PARIS… (every IANA zone), Timezone.UTC, Language.FR, Language.EN, Language.FR_FR… "
                 "Prefer a city: Timezone.EUROPE_PARIS follows summer time by itself, while Timezone.offset(hours=1) is a "
                 f"fixed distance from universal time (whole hours, {_bot.MIN_OFFSET} to +{_bot.MAX_OFFSET}) and never moves. "
                 "Bot(timezone=…) also takes a zoneinfo.ZoneInfo. A string still works, and an unknown one is refused by "
                 "technas check with the closest constant. Do the same for your own words: the steps of the memory, the "
                 "ids of the buttons (the same constant in Choice(…) and @bot.on_choice(…)), the names of the secrets, "
                 "Model.FAST for the AI model. Only the texts people read and the hosts of network stay strings.",
    "messages": "Each .text(…) is a separate WhatsApp message, and they are sent in the order written: "
                "Reply.text(\"A\").text(\"B\") sends two messages. For ONE message on two lines, write one text with a "
                "line break: Reply.text(\"A\\nB\"). A Reply never changes: each call (.text, .link, .choices, .handoff) "
                "gives back a NEW Reply, so keep what the call returns.",
    "files": "A bot can be several files and folders: the whole folder is packed, and technas run finds them the same "
             "way. Python: put a folder next to bot.py and import it (from boutique.livraison import delivery_fees). "
             "Node: import your files with a relative path (import { x } from \"./boutique/livraison.mjs\"). "
             "technas init --more shows it.",
    "terminal": "In a terminal the command draws: colours, live steps, a conversation for run and invoke. Colours are cut "
                "by --json (always), TECHNAS_PLAIN=1 (also nothing that moves and no closing joke), --no-color, NO_COLOR, "
                "TERM=dumb, CI, and when the output is not a terminal; FORCE_COLOR=1 forces them. run and invoke take "
                "--raw: the answer of the code alone, as JSON.",
}

STEPS = [
    {"do": "Create the bot (never replaces a file; alone in a terminal it asks the name, the language and the model; "
           "--more writes every case, commented, with its tests: `technas init --more` creates mon_bot_exhaustif)",
     "command": "technas init suivi_commande"},
    {"do": "Write your logic in bot.py with Bot, Reply, @bot.on_message, @bot.tool", "command": None},
    {"do": "Play it on your machine: no key, no deploy", "command": "technas run suivi_commande --message \"42\""},
    {"do": "Or talk with it in the terminal, as on WhatsApp, until Ctrl-C", "command": "technas chat suivi_commande"},
    {"do": "Verify everything deploy verifies, without sending anything", "command": "technas check suivi_commande"},
    {"do": "Set your Technas secret (tps_test_… for the sandbox)", "command": "export TECHNAS_SECRET=tps_test_…"},
    {"do": "Put it in service, as a new version", "command": "technas deploy suivi_commande"},
    {"do": "Set the secrets the code reads with ctx.secret (the value on standard input, never an argument)",
     "command": "technas secrets set suivi_commande CLE_API < cle.txt"},
    {"do": "Run the version in service once, as WhatsApp would", "command": "technas invoke suivi_commande --message \"42\""},
    {"do": "Put the bot in a WhatsApp flow, in a step that waits for free text: reply_with_function(\"suivi_commande\") "
           "(your code answers) or ai_with_functions(\"suivi_commande\") (the AI calls your tools)", "command": None},
    {"do": "Watch the last runs (--follow: as they come, a look every 2 seconds)", "command": "technas logs suivi_commande -n 20"},
    {"do": "Go back when a version misbehaves", "command": "technas rollback suivi_commande"},
]

EXAMPLE = '''from technas.bot import Bot, Choice, Context, Language, Message, Reply, Timezone

bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.", timeout=3,
          timezone=Timezone.AFRICA_LOME, language=Language.FR)
YES, NO, ORDER = "oui", "non", "order"                      # the ids of the buttons and a name of the memory, written once

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if not message.text.isdigit():
        return Reply.text("Bonjour ! Écrivez votre numéro de commande.")
    ctx.state[ORDER] = message.text                         # remembered for the next message
    return (Reply.text(f"Commande {message.text} : en préparation.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{message.text}")
            .choices("On vous la livre ?", Choice(YES, "Oui"), Choice(NO, "Non")))

@bot.on_choice(YES)
def delivery(message: Message, ctx: Context) -> Reply:
    return Reply.text(f"C'est noté pour la commande {ctx.state.get(ORDER)}.")

@bot.tool
def etat_commande(numero: str, ctx: Context) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {"numero": numero, "etat": "en préparation"}

handle = bot.handle      # Technas calls handle(event, ctx): keep this line
'''

FLOW = [
    {"want": "Your code answers the message", "python": "reply_with_function(bot)  # or the name",
     "action": {"type": "ia", "fonction": "suivi_commande"}, "note": "No model is called, no AI credit is spent."},
    {"want": "The AI answers and calls your tools", "python": "ai_with_functions(bot)  # or names",
     "action": {"type": "ia", "fonctions": ["suivi_commande"]},
     "note": "The model sees each tool as fn__<tool>, e.g. fn__etat_commande."},
]

WIRE = {
    "note": "What travels between Technas and your code. The objects of technas.bot write and read it for you; "
            "you only need it for a bare handle(event, ctx).",
    "technas.json": {"runtime": "python | node", "entree": "bot.py | bot.mjs"},
    "manifest": {"nom": "suivi_commande", "runtime": "python", "entree": "bot.py",
                 "evenements": ["whatsapp.message", "connector.tool"],
                 "outils": [{"nom": "etat_commande", "description": "…", "parametres": {"type": "object", "properties": {}}}],
                 "delai_s": 3, "reseau": ["api.example.com"], "repli": "…", "fuseau": "Africa/Lome", "langue": "fr"},
    "events": [
        {"event": {"type": "whatsapp.message", "id": None, "text": "42", "choice": None, "from": "22890000000",
                   "name": "Awa", "country": "TG", "language": "fr", "timezone": "Africa/Lome", "now": 1797000000,
                   "state": {}},
         "answer": {"actions": [{"type": "texte", "texte": "…"},
                                {"type": "lien", "texte": "…", "bouton": "Ouvrir", "url": "https://…"},
                                {"type": "choix", "texte": "…", "options": [{"id": "oui", "titre": "Oui"}]},
                                {"type": "humain", "texte": "…"}],
                    "etat": {"order": "42"}},
         "rules": "1 to 5 actions; 2 links at most; choix and humain are last; etat: an object replaces the memory, "
                  "null erases it, absent leaves it."},
        {"event": {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}, "from": "22890000000"},
         "answer": {"contenu": {"numero": "42", "etat": "…"}, "liens": [{"texte": "…", "bouton": "Ouvrir", "url": "https://…"}]},
         "rules": "contenu: a text, an object or a list the AI reads; liens: optional, 2 at most."},
    ],
    "ctx": ["secrets", "log(...)", "deadline", "function", "version"],
}


def limits() -> List[Dict[str, Any]]:
    b, f = _bot, _functions
    mb = 1024 * 1024
    return [
        {"name": "archive", "value": f.MAX_ARCHIVE_BYTES // mb, "unit": "MB",
         "text": f"The archive: {f.MAX_ARCHIVE_BYTES // mb} MB zipped, {f.MAX_UNPACKED_BYTES // mb} MB unzipped and "
                 f"{f.MAX_FILES:,} files at most, packages included. Left out: .git, __pycache__, .venv, venv, "
                 ".technas, .pytest_cache, .env*, *.pyc, .DS_Store and links."},
        {"name": "archive_unzipped", "value": f.MAX_UNPACKED_BYTES // mb, "unit": "MB", "text": "The archive once unzipped."},
        {"name": "archive_files", "value": f.MAX_FILES, "unit": "files", "text": "Files in the archive."},
        {"name": "functions", "value": 5, "unit": "per account", "text": "5 hosted bots per account."},
        {"name": "versions", "value": 10, "unit": "kept", "text": "10 versions kept per bot, for rollback."},
        {"name": "timeout", "value": [b.MIN_TIMEOUT, b.MAX_TIMEOUT], "unit": "seconds",
         "text": f"One answer: {b.MIN_TIMEOUT} to {b.MAX_TIMEOUT} seconds, you choose (Bot(timeout=…), 3 by default); "
                 f"{b.MAX_TOOL_TIMEOUT} at most for the whole bot when it has a tool called by our AI (@bot.tool)."},
        {"name": "timeout_with_tools", "value": b.MAX_TOOL_TIMEOUT, "unit": "seconds",
         "text": "The longest timeout of a bot that has tools."},
        {"name": "memory", "value": f.MAX_MEMORY_MB, "unit": "MB", "text": f"Memory: {f.MAX_MEMORY_MB} MB, fixed."},
        {"name": "answer", "value": b.MAX_RESPONSE_BYTES // 1024, "unit": "KB",
         "text": f"One answer: {b.MAX_RESPONSE_BYTES // 1024} KB of JSON at most."},
        {"name": "actions", "value": b.MAX_ACTIONS, "unit": "per reply",
         "text": f"A reply: {b.MAX_ACTIONS} actions at most (texts, links, choices and hand-off together), with at "
                 "least one text, question or hand-off."},
        {"name": "text", "value": b.MAX_TEXT, "unit": "characters", "text": f"One text: {b.MAX_TEXT:,} characters at most."},
        {"name": "links", "value": b.MAX_LINKS, "unit": "per reply",
         "text": f"Links: {b.MAX_LINKS} per reply or tool result, a button of {b.MAX_BUTTON} characters at most, https:// only."},
        {"name": "button", "value": b.MAX_BUTTON, "unit": "characters", "text": "The button of a link."},
        {"name": "choices", "value": b.MAX_CHOICES, "unit": "per question",
         "text": f"Choices: 1 to {b.MAX_CHOICES} buttons, a title of {b.MAX_CHOICE_TITLE} characters at most, a question "
                 f"of {b.MAX_CHOICE_TEXT:,} characters at most, an id of 1 to 40 lowercase letters, digits or "
                 "underscores, each id once. Choices end the reply."},
        {"name": "state", "value": b.MAX_STATE_BYTES, "unit": "bytes",
         "text": f"ctx.state: {b.MAX_STATE_BYTES:,} bytes of JSON at most, kept one day after the last message."},
        {"name": "tools", "value": b.MAX_TOOLS, "unit": "per bot",
         "text": f"Tools: {b.MAX_TOOLS} per bot, a description of {b.MIN_DESCRIPTION} to {b.MAX_DESCRIPTION} characters, "
                 f"parameters of {b.MAX_SCHEMA:,} characters of JSON at most."},
        {"name": "fallback", "value": b.MAX_FALLBACK, "unit": "characters",
         "text": f"The fallback sentence: {b.MAX_FALLBACK} characters at most."},
        {"name": "network", "value": b.MAX_HOSTS, "unit": "hosts",
         "text": f"Outbound network is open: name each host your code calls in Bot(network=[…]), {b.MAX_HOSTS} at most. "
                 "10 MB sent on the network per run at most."},
        {"name": "network_sent", "value": 10, "unit": "MB per run", "text": "Bytes sent on the network in one run."},
        {"name": "secrets", "value": 20, "unit": "per bot",
         "text": "Secrets: 20 per bot, 4 KB each; a name is capital letters, digits and underscores."},
        {"name": "calls", "value": {"at_once": 2, "per_minute": 60, "per_day": 2000}, "unit": "per account",
         "text": "Calls: 2 at the same time, 60 a minute, 2,000 a day per account. Beyond: the fallback is sent."},
        {"name": "not_from_code", "value": None, "unit": None,
         "text": "From code: text, link, choices and hand-off. Media and payment stay in the flow."},
    ]


ERRORS = [
    {"code": "usage", "where": "command", "meaning": "The command line is wrong (exit code 2).",
     "fix": "Read the examples: technas <command> --help"},
    {"code": "invalid_secret", "where": "command, SDK", "meaning": "TECHNAS_SECRET is missing or malformed.",
     "fix": "Set it: export TECHNAS_SECRET=tps_test_… (the secret of your app, from your Technas space)"},
    {"code": "invalid_function", "where": "command, SDK, server",
     "meaning": "The folder cannot be deployed: read each defect (bot that does not load, manifest, limits, packages).",
     "fix": "Fix each line listed, then run: technas check"},
    {"code": "runtime_missing", "where": "command", "meaning": "The runtime of the bot (node) is not installed on this machine.",
     "fix": "Install Node.js 22 (https://nodejs.org), then run the same command again"},
    {"code": "not_found", "where": "server", "meaning": "No bot of that name on this account and in this mode (test or live), or a malformed name.",
     "fix": "See the names: technas list"},
    {"code": "unavailable", "where": "server",
     "meaning": "Hosted bots are a pilot and this account is not in it yet; with status 0, Technas could not be reached.",
     "fix": "Ask Technas for access to the pilot; if the network failed, run the same command again"},
    {"code": "invalid_request", "where": "server, SDK", "meaning": "An argument is wrong.", "fix": "Fix the field named in the message"},
    {"code": "rate_limited", "where": "server", "meaning": "Too many calls.", "fix": "Wait a minute, then run the same command again"},
    {"code": "io", "where": "command", "meaning": "A file or a folder could not be read or written.", "fix": "Check the path and its permissions"},
]

OUTCOMES = [
    {"outcome": "ok", "meaning": "The code answered.", "fix": None},
    {"outcome": "crash", "meaning": "The code raised. The person received the fallback.",
     "fix": "Read the lines: technas logs <name>. Reproduce here: technas run <folder> --message \"…\""},
    {"outcome": "timeout", "meaning": "The run took longer than Bot(timeout=…). The person received the fallback.",
     "fix": "Give outbound calls a timeout of ctx.remaining(), or raise timeout (6 at most)"},
    {"outcome": "memory", "meaning": "The run needed more than 128 MB.", "fix": "Load less at once"},
    {"outcome": "invalid_response", "meaning": "The code returned something Technas cannot send.",
     "fix": "Return a Reply (messages) or a dict, list, str or ToolResult (tools): they are checked when built"},
    {"outcome": "suspended", "meaning": "Three failures in a row: the bot rests 30 seconds, the fallback is sent meanwhile.",
     "fix": "Fix the failure shown by technas logs, or go back: technas rollback <name>"},
    {"outcome": "unavailable", "meaning": "A call limit of the account was reached, or the host did not answer.",
     "fix": "Nothing to change in the code; the fallback was sent"},
]


def remedy(code: str, status: int = 0) -> Optional[str]:
    """What to do about an error code, in one sentence."""
    if code == "unavailable":
        return ("Hosted bots are a pilot: this account may not be in it yet. Ask Technas for access." if status
                else "Check your connection, then run the same command again.")
    return next((error["fix"] + "." for error in ERRORS if error["code"] == code), None)


# ── Read from the code ───────────────────────────────────────────────────────────────────────

def _first(doc: Optional[str]) -> str:
    lines: List[str] = []
    for line in (inspect.cleandoc(doc) if doc else "").splitlines():
        if not line.strip():
            break
        lines.append(line.strip())
    return " ".join(lines).replace("``", "`")


def _signature(function: Any, drop_self: bool = True) -> str:
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        return "()"
    parameters = list(signature.parameters.values())
    if drop_self and parameters and parameters[0].name in ("self", "cls"):
        parameters = parameters[1:]
    text = str(signature.replace(parameters=parameters))
    return text.replace("technas.bot.", "").replace("typing.", "").replace("'", "")


def _class(name: str) -> Dict[str, Any]:
    cls = getattr(_bot, name)
    members: List[Dict[str, str]] = []
    if dataclasses.is_dataclass(cls):
        for item in dataclasses.fields(cls):
            members.append({"name": item.name, "kind": "attribute", "signature": f"{item.name}: {item.type}", "summary": ""})
    for member, value in vars(cls).items():
        if member.startswith("_"):
            continue
        if isinstance(value, _bot._Starts):
            signature = _signature(value._method)
            members.append({"name": member, "kind": "method", "summary": _first(value.__doc__),
                            "signature": f"{name}.{member}{signature} or reply.{member}{signature}"})
        elif isinstance(value, property):
            members.append({"name": member, "kind": "attribute", "signature": member, "summary": _first(value.__doc__)})
        elif isinstance(value, (staticmethod, classmethod)):
            members.append({"name": member, "kind": "method", "signature": f"{name}.{member}{_signature(value.__func__)}",
                            "summary": _first(value.__func__.__doc__)})
        elif inspect.isfunction(value):
            members.append({"name": member, "kind": "method", "signature": f"{member}{_signature(value)}",
                            "summary": _first(value.__doc__)})
    if name == "Context":
        members.insert(0, {"name": "state", "kind": "attribute", "signature": "state: dict",
                           "summary": "The memory of this conversation: change it in place (ctx.state[\"step\"] = \"address\"); "
                                      "what it holds when the handler returns is kept for the next message of the same "
                                      "person. ctx.state.clear() forgets everything."})
    return {"name": name, "summary": _first(cls.__doc__), "constructor": f"{name}{_signature(cls, drop_self=False)}",
            "members": members}


#: The commands that work with no key: everything on your machine. (The tools of `mcp` that call Technas need one.)
NO_SECRET = ("guide", "init", "run", "chat", "check", "upgrade", "mcp")


def commands(parser: argparse.ArgumentParser, prefix: str = "") -> List[Dict[str, Any]]:
    """Every command of the parser, with its arguments, options and examples."""
    found: List[Dict[str, Any]] = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for name, sub in action.choices.items():
            nested = commands(sub, f"{prefix}{name} ")
            if nested:
                found += nested
                continue
            arguments, options = [], []
            for item in sub._actions:
                if isinstance(item, argparse._HelpAction):
                    continue
                if item.option_strings:
                    option: Dict[str, Any] = {"flags": list(item.option_strings), "help": item.help or "",
                                              "takes_value": item.nargs != 0, "repeatable": isinstance(item, argparse._AppendAction)}
                    if item.choices:
                        option["choices"] = list(item.choices)
                    options.append(option)
                else:
                    arguments.append({"name": item.dest, "help": item.help or "", "required": item.nargs not in ("?", "*")})
            found.append({"name": f"{prefix}{name}", "summary": sub.description or "",
                          "usage": " ".join(sub.format_usage().split()[1:]), "arguments": arguments, "options": options,
                          "examples": list(getattr(sub, "examples", [])),
                          # False: the command works with no key and no network.
                          "needs_secret": f"{prefix}{name}".split()[0] not in NO_SECRET})
    return found


def data(parser: argparse.ArgumentParser) -> Dict[str, Any]:
    """The whole guide as data: what ``technas guide --json`` prints."""
    return {
        "version": __version__,
        "summary": "Host the code of your WhatsApp bot at Technas: write it with objects (technas.bot), try it on your "
                   "machine, deploy it with one command. Pilot: access opens on request.",
        "steps": STEPS,
        "example": EXAMPLE,
        "writing": WRITING,
        "commands": commands(parser),
        "exit_codes": {"0": "it worked", "1": "an error (error: <code>: <message>, one defect per line, then what to do)",
                       "2": "a wrong command line"},
        "classes": [_class(name) for name in _CLASSES],
        "exceptions": [{"name": name, "summary": _first(getattr(_bot, name).__doc__)} for name in _EXCEPTIONS],
        "tool_parameters": {"types": {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
                                      "Optional[…]": "not required", "Literal[…]": "one of these values"},
                            "rule": "The name of the function is the name of the tool; the first line of the docstring "
                                    "is its description; a `name: text` line of the docstring describes a parameter; a "
                                    "default value makes it optional; ctx, when wanted, comes last."},
        "flow": FLOW,
        "server": SERVER,
        "limits": limits(),
        "errors": ERRORS,
        "outcomes": OUTCOMES,
        "wire": WIRE,
        "update": UPDATE,
        "mcp": {"command": "technas mcp", "config": MCP_CONFIG,
                "note": "No MCP tool sets a secret: its value never passes through an agent. The agent gives the person "
                        "the command to run: technas secrets set <name> <KEY>."},
    }


def text(parser: argparse.ArgumentParser) -> str:
    """The whole guide as text: what ``technas guide`` prints."""
    guide = data(parser)
    out: List[str] = [f"TECHNAS HOSTED BOTS, THE GUIDE (technas {guide['version']})", "", guide["summary"], ""]

    def title(name: str) -> None:
        out.extend(["", name.upper(), "=" * len(name)])

    title("1. From the empty folder to the rollback")
    for number, step in enumerate(guide["steps"], 1):
        out.append(f"{number:>2}. {step['do']}")
        if step["command"]:
            out.append(f"      {step['command']}")

    title("2. The bot you write")
    out += ["", *("    " + line for line in guide["example"].splitlines()), ""]
    out += [f"{topic.capitalize()}. {text}" for topic, text in guide["writing"].items()] + [""]
    out.append(guide["tool_parameters"]["rule"])
    out.append("Types: " + ", ".join(f"{py} ({js})" for py, js in guide["tool_parameters"]["types"].items()) + ".")
    for cls in guide["classes"]:
        out += ["", f"{cls['constructor']}", f"    {cls['summary']}"]
        for member in cls["members"]:
            out.append(f"  .{member['signature']}" + (f"\n        {member['summary']}" if member["summary"] else ""))
    out += ["", "Exceptions (each message says what is wrong and what to do):"]
    out += [f"  {e['name']}: {e['summary']}" for e in guide["exceptions"]]

    title("3. The commands")
    out.append("Every command takes --json (the result as data) and exits with 0 (worked), 1 (error) or 2 (wrong command line).")
    for command in guide["commands"]:
        out += ["", f"technas {command['usage'].split(' ', 1)[1] if ' ' in command['usage'] else command['name']}",
                f"    {command['summary']}"]
        for option in command["options"]:
            if option["flags"] not in (["--json"], ["--no-color"]):
                out.append(f"    {', '.join(option['flags'])}: {option['help']}")
        out += [f"    $ {example}" for example in command["examples"]]

    title("4. In a WhatsApp flow")
    out.append("from technas.whatsapp import reply_with_function, ai_with_functions   (in a step that waits for free text)")
    for way in guide["flow"]:
        out.append(f"  {way['want']}: {way['python']}. {way['note']}")

    title("5. On the server")
    server = guide["server"]
    out += [f"Python {server['python']} or Node {server['node']}, {server['architecture']}, {server['memory_mb']} MB.",
            f"The clock: {server['clock']}.", server["packages"], server["module"], server["sdk"],
            "When the code crashes, is too slow or answers wrong, the person receives the fallback of the bot: never silence."]

    title("6. The limits")
    out += [f"- {limit['text']}" for limit in guide["limits"] if limit["text"].count(" ") > 4]

    title("7. Errors and what to do")
    out += [f"- {error['code']} ({error['where']}): {error['meaning']} Do: {error['fix']}." for error in guide["errors"]]
    out += ["", "The outcome of a run (technas logs, technas invoke):"]
    out += [f"- {o['outcome']}: {o['meaning']}" + (f" Do: {o['fix']}." if o["fix"] else "") for o in guide["outcomes"]]

    title("8. From an agent (MCP)")
    import json
    out += ["technas mcp   is an MCP server on standard input and output. Configuration:",
            "    " + json.dumps(guide["mcp"]["config"], ensure_ascii=False), guide["mcp"]["note"]]

    title("9. Staying up to date")
    out.append(guide["update"]["note"])

    title("10. The wire format")
    wire = guide["wire"]
    out += [wire["note"], "technas.json: " + json.dumps(wire["technas.json"]),
            "The manifest sent (written by the Bot): " + json.dumps(wire["manifest"], ensure_ascii=False)]
    for exchange in wire["events"]:
        out += ["Receives: " + json.dumps(exchange["event"], ensure_ascii=False),
                "Answers:  " + json.dumps(exchange["answer"], ensure_ascii=False), "          " + exchange["rules"]]
    out.append("A bare handle receives ctx with: " + ", ".join(wire["ctx"]) + ".")
    return "\n".join(out) + "\n"
