"""What the ``technas`` command draws in a terminal: colours, live steps, a conversation, questions.

Everything is written by hand on the standard library: ANSI sequences, and the keyboard read with
``termios`` (macOS, Linux) or ``msvcrt`` (Windows). Not part of the public API.
"""

# The conventions of the rendering. The node command follows the same ones: the two print the same.
#
#   done            ✓  (green)
#   failed          ✗  (red)
#   warning         !  (yellow)
#   status line     parts joined by " · "              ok · v3 · 41 ms
#   a person        Test › text                         the bot answers as  Bot › text, a tool call is  AI › name(args)
#   a link          [Button] https://…                  on its own line, under the text of the bot
#   a voice call    Caller › text                       the bot answers as  Bot (voice) › text, then the WhatsApp
#                                                       messages it asked for as  Bot › text, then "hangs up" or the
#                                                       hand-off. The end:  Call ended · hangup · 95 s · 6 turns
#   keys typed      Caller › keys 1234 #                (or "(then 3 s without a key)", "(32 keys, the most)")
#   around the AI   AI › name(args)                     then  ✓ allowed,  ✗ denied · reason,  ! replaced · key=value
#                   AI › its answer                     then  Bot › what replaces it, or "sent as it is"
#                   AI › does not know (reason)         then  Bot › …, or "the Technas handover is sent"
#   a hand-off      handed over to a person of your team      (yellow) then, for run and invoke, dim:
#                   handed to your team · in production the bot then stays silent for this person for 2 hours, or
#                   until: technas handback +22890000000        and, yellow, when the bot declares no team:
#                   no team declared: the account owner is told by e-mail
#   choices         [ Title ]  [ Title ]                under the question; the one picked: [▸Title ]
#   memory          memory · step=…, order=42           or: memory · forgotten
#   a step          ✓ Label · detail · 212 ms           out of a terminal: written only when the command worked
#   a tree          ├─ file   └─ file   │  (inside a folder)
#   a frame         a title, then each line behind "│ "
#   live indicator  braille, one frame after the other  ⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏
#   bar             ████░░░░
#   ANSI codes      green 32, red 31, yellow 33, dim 2, bold 1, reset 0
#   palette         green: it worked. red: `error:`. yellow: a warning or a fallback. dim: hints
#                   ("Next: …", durations, paths). bold: names (a bot, a tool, a command to run).
#   texts           in English. The groups of the help: Write, Try, Ship, Watch.
#
# When colours are cut, in this order:
#   1. --json                      always: its output does not change by one byte
#   2. TECHNAS_PLAIN=1             no colour, no animation, no closing joke
#   3. NO_COLOR, --no-color        no colour
#   4. FORCE_COLOR=1               colours even when the output is not a terminal (never animation)
#   5. TERM=dumb, CI, not a terminal   no colour
# Animation and questions need a real terminal, whatever the colours. Out of a terminal nothing
# moves and nothing is asked. The MCP server never writes a control character.

from __future__ import annotations

import io
import json
import os
import re
import threading
import time
from contextlib import contextmanager
from typing import Any, Callable, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, TextIO, Tuple

GREEN, RED, YELLOW, DIM, BOLD, RESET = 32, 31, 33, 2, 1, 0
SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
BAR_WIDTH = 8
#: Seconds between two frames of the live indicator.
FRAME = 0.08
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

#: What is drawn when the terminal cannot show the real signs (an old Windows console).
_SIGNS = {"done": "✓", "failed": "✗", "warning": "!", "dot": " · ", "says": "›", "full": "█", "empty": "░",
          "tee": "├─ ", "end": "└─ ", "pipe": "│  ", "rule": "│", "picked": "▸"}
_PLAIN_SIGNS = {"done": "ok", "failed": "x", "warning": "!", "dot": " - ", "says": ">", "full": "#", "empty": ".",
                "tee": "|- ", "end": "`- ", "pipe": "|  ", "rule": "|", "picked": ">"}

#: How the outcome of a run is coloured.
_OUTCOME = {"ok": GREEN, "crash": RED, "timeout": RED, "failed": RED}


def strip(text: str) -> str:
    """The text without its ANSI sequences."""
    return _ANSI.sub("", text)


def _set(env: Mapping[str, str], name: str) -> bool:
    return (env.get(name) or "").strip().lower() not in ("", "0", "false", "no")


def _isatty(stream: Any) -> bool:
    try:
        return bool(stream.isatty())
    except Exception:
        return False


def _draws(stream: Any) -> bool:
    """Whether the stream can write our signs (an old Windows console cannot)."""
    try:
        "".join(_SIGNS.values()).encode(getattr(stream, "encoding", None) or "utf-8")
        SPINNER.encode(getattr(stream, "encoding", None) or "utf-8")
    except (UnicodeError, LookupError):
        return False
    return True


def _windows_console(stream: Any) -> bool:
    """Ask a Windows console to read ANSI sequences. False when it cannot."""
    try:
        import ctypes
        import msvcrt

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = msvcrt.get_osfhandle(stream.fileno())  # type: ignore[attr-defined]
        mode = ctypes.c_uint32()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:
        return False


class Style:
    """What one output may show: colours, movement, a closing joke, the real signs."""

    def __init__(self, color: bool = False, animate: bool = False, humour: bool = False, signs: bool = True) -> None:
        self.color, self.animate, self.humour = color, animate, humour
        self._signs = _SIGNS if signs else _PLAIN_SIGNS
        self.spinner = SPINNER if signs else "|/-\\"

    @classmethod
    def of(cls, stream: Any, *, as_json: bool = False, no_color: bool = False, plain: bool = False,
           env: Optional[Mapping[str, str]] = None) -> "Style":
        """The style of a stream, from the command line and the environment (the rules are at the top of this file)."""
        env = os.environ if env is None else env
        signs = _draws(stream)
        if as_json or plain:
            return cls(signs=signs)
        if _set(env, "TECHNAS_PLAIN"):
            return cls(signs=signs)
        terminal = _isatty(stream)
        quiet = (env.get("TERM") or "") == "dumb" or _set(env, "CI")
        if no_color or (env.get("NO_COLOR") or "") != "":
            color = False
        elif _set(env, "FORCE_COLOR"):
            color = True
        else:
            color = terminal and not quiet
            if color and os.name == "nt":
                color = _windows_console(stream)
        animate = terminal and not quiet and (os.name != "nt" or color or _windows_console(stream))
        return cls(color, animate, True, signs)

    def sign(self, name: str) -> str:
        return self._signs[name]

    def paint(self, text: str, *codes: int) -> str:
        if not self.color or not text:
            return text
        return f"\x1b[{';'.join(str(code) for code in codes)}m{text}\x1b[{RESET}m"

    def green(self, text: str) -> str:
        return self.paint(text, GREEN)

    def red(self, text: str) -> str:
        return self.paint(text, RED)

    def yellow(self, text: str) -> str:
        return self.paint(text, YELLOW)

    def dim(self, text: str) -> str:
        return self.paint(text, DIM)

    def bold(self, text: str) -> str:
        return self.paint(text, BOLD)

    def done(self) -> str:
        return self.green(self.sign("done"))

    def failed(self) -> str:
        return self.red(self.sign("failed"))

    def warning(self) -> str:
        return self.yellow(self.sign("warning"))

    def outcome(self, word: str) -> str:
        """ok green, crash and timeout red, everything else yellow."""
        return self.paint(word, _OUTCOME.get(word, YELLOW))

    def state(self, *parts: Optional[str]) -> str:
        """The parts of a state, joined: ``ok · v1 · 470 ms``. Empty parts are left out."""
        return self.sign("dot").join(part for part in parts if part)

    def status(self, outcome: str, *parts: Optional[str]) -> str:
        """``ok · v3 · 41 ms``: the outcome in its colour, then where it ran and how long."""
        return self.state(self.outcome(outcome), *parts)


def duration(ms: Optional[float]) -> str:
    if ms is None:
        return "- ms"
    return f"{int(ms + 0.5)} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def bar(style: Style, part: float, whole: float, width: int = BAR_WIDTH) -> str:
    """``████░░░░``: how much of ``whole`` is used. Anything above nothing shows one cell."""
    share = 0.0 if whole <= 0 else min(1.0, max(0.0, part / whole))
    cells = min(width, max(1 if part > 0 else 0, int(round(share * width))))
    return style.sign("full") * cells + style.dim(style.sign("empty") * (width - cells))


def table(style: Style, rows: Sequence[Tuple[str, str]]) -> List[str]:
    """Aligned rows: the label dim, the value as it is."""
    width = max([len(label) for label, _ in rows] + [9])
    return [f"  {style.dim(label.ljust(width))} {value}" for label, value in rows]


def tree(style: Style, root: str, files: Sequence[Tuple[str, str]]) -> List[str]:
    """The files of a folder as a tree. ``files``: (path with ``/``, a note or ``""``), in order."""
    nested: Dict[str, Any] = {}
    for path, note in files:
        node = nested
        parts = path.split("/")
        for part in parts[:-1]:
            node = node.setdefault(part + "/", {})
        node[parts[-1]] = note
    lines = [style.bold(root.rstrip("/\\") + "/")]

    def walk(node: Dict[str, Any], prefix: str) -> None:
        items = list(node.items())
        for index, (name, value) in enumerate(items):
            last = index == len(items) - 1
            branch = style.dim(prefix + style.sign("end" if last else "tee"))
            if isinstance(value, dict):
                lines.append(branch + name)
                walk(value, prefix + ("   " if last else style.sign("pipe")))
            else:
                lines.append(branch + name + (f"   {style.dim(value)}" if value else ""))

    walk(nested, "")
    return lines


def box(style: Style, title: str, lines: Sequence[str]) -> List[str]:
    """A light frame: a title, then each line behind a thin rule. No box around."""
    return [style.bold(title)] + [f"{style.dim(style.sign('rule'))} {line}" for line in lines]


def help_page(style: Style, version: str, groups: Sequence[Tuple[str, str, Sequence[Tuple[str, str]]]],
              options: Sequence[Tuple[str, str]], examples: Sequence[str]) -> List[str]:
    """The page of ``technas --help``: a short header, the commands by group, examples, options."""
    columns = 30
    lines = [style.state(f"{style.bold('Technas')} {version}", "host the code of your bot", "New here? Run: technas guide"),
             f"{style.bold('usage:')} technas [--json] [--no-color] <command>",
             style.dim("Everything offline: technas guide (`technas guide --json` for a program or a coding agent). "
                       "Open to every account.")]
    for title, where, commands in groups:
        lines += ["", f"{style.bold(title)}  {style.dim(where)}"]
        for usage, text in commands:
            first, *more = text.split("\n")
            wide = len(usage) > columns
            # The name of the command in bold: one word, two for `secrets set`.
            name = " ".join(usage.split(" ")[:2 if usage.startswith("secrets ") else 1])
            lines.append(f"  {style.bold(name)}{usage[len(name):]}" + ("" if wide else f"{' ' * (columns - len(usage))}  {first}"))
            lines += [f"  {' ' * columns}  {following}" for following in ([first, *more] if wide else more)]
    lines += ["", style.bold("Examples")] + [style.dim(f"  {example}") for example in examples]
    lines += ["", style.bold("Options")] + [f"  {flag.ljust(12)} {text}" for flag, text in options]
    return lines


def guide(style: Style, text: str) -> str:
    """The guide with its titles bold and its code dim. Without colours: the text, untouched."""
    if not style.color:
        return text
    lines = text.split("\n")
    out: List[str] = []
    for index, line in enumerate(lines):
        following = lines[index + 1] if index + 1 < len(lines) else ""
        if index == 0 or (line and following and set(following) == {"="}):
            out.append(style.bold(line))
        elif line and set(line) == {"="}:
            out.append(style.dim(line))
        elif line.startswith("    "):
            out.append(style.dim(line))
        else:
            out.append(line)
    return "\n".join(out)


# ── A conversation ───────────────────────────────────────────────────────────────────────────

BOT = "Bot"
AI = "AI"
#: The bot when it speaks in a voice call, and the one who calls.
VOICE = "Bot (voice)"
CALLER = "Caller"
#: What is shown when a conversation or a call goes to a person of the team.
HANDED_OVER = "handed over to a person of your team"
#: What is shown when the code of the bot leaves the hand to Technas, by event.
_LEFT = {"ai.before_reply": "left to the Technas AI", "ai.after_reply": "sent as it is",
         "ai.unknown": "the Technas handover is sent"}


def _short(value: Any, limit: int = 120) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def summary(state: Mapping[str, Any]) -> str:
    """The memory of a conversation in a few words: ``step=waiting_number, order=42``."""
    return _short(", ".join(f"{key}={_short(value, 40)}" for key, value in state.items()))


def memory(style: Style, kept: Any) -> str:
    """The memory of a conversation in one line: ``memory · step=waiting_number, order=42``, or ``memory · forgotten``."""
    return style.dim(style.state("memory", summary(kept) if isinstance(kept, dict) and kept else "forgotten"))


def says(style: Style, who: str, text: Any) -> List[str]:
    """``Test › text``. The next lines of the same text are aligned under it."""
    first, *rest = str(text if text is not None else "").splitlines() or [""]
    under = " " * (len(who) + 3)
    return [f"{style.bold(who)} {style.dim(style.sign('says'))} {first}"] + [under + line for line in rest]


def person(style: Style, name: str, text: str) -> str:
    """``Test › text``, on one line."""
    return f"{style.bold(name)} {style.dim(style.sign('says'))} {text}"


def _given(arguments: Any) -> str:
    """``numero=42, detail=court``: the arguments of a tool, in one line."""
    return ", ".join(f"{key}={_short(value, 40)}" for key, value in arguments.items()) if isinstance(arguments, dict) else ""


def size(count: Any) -> str:
    """The weight of a file: ``120.4 KB``, ``2.3 MB``."""
    count = count if isinstance(count, (int, float)) and not isinstance(count, bool) else 0
    return f"{count / 1024:.1f} KB" if count < 1024 * 1024 else f"{count / (1024 * 1024):.1f} MB"


def _degrees(value: Any) -> str:
    """A latitude or a longitude, without the zeros at its end: ``6.13``."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "?"
    return f"{value:.6f}".rstrip("0").rstrip(".")


def sent(style: Style, event: Mapping[str, Any]) -> str:
    """What a person sends other than words, between brackets: ``[image photo.jpg · 120.4 KB]``,
    ``[location 6.13, 1.22]``, or a file that did not reach the bot. Empty for a plain message."""
    media, place = event.get("media"), event.get("location")
    parts = []
    if isinstance(media, Mapping):
        named = " ".join(str(part) for part in (media.get("kind") or "file", media.get("name")) if part)
        parts.append(f"[{style.state(named, size(media['size']) if media.get('size') else None)}]")
    elif event.get("media_refused"):
        parts.append(f"[{style.state('file refused', str(event['media_refused']))}]")
    if isinstance(place, Mapping):
        parts.append(f"[location {_degrees(place.get('latitude'))}, {_degrees(place.get('longitude'))}]")
    return " ".join(parts)


def _quoting(style: Style, quoted: Any, under: str) -> List[str]:
    """``replying to <id>``, under the message that quotes another one."""
    identifier = quoted.get("id") if isinstance(quoted, Mapping) else quoted
    return [under + style.dim(f"replying to {identifier}")] if identifier else []


#: How keys typed on the keypad are shown, by the way the entry ended. Only on this machine, for the developer.
_KEYS_SAID = {"terminator": "keys {} #", "timeout": "keys {} (then 3 s without a key)", "max": "keys {} (32 keys, the most)"}


def said(style: Style, event: Mapping[str, Any]) -> List[str]:
    """What came in: a person who writes, picks a button, sends a file or a place, a caller, the AI that
    calls a tool or wrote its answer. A call that starts shows nothing: the bot speaks first."""
    kind = event.get("type")
    text = str(event.get("text") or "")
    who = str(event.get("name") or "Test")
    if kind == "connector.tool":
        return says(style, AI, f"{event.get('outil') or '?'}({_given(event.get('arguments'))})")
    if kind == "call.start":
        return []
    if kind == "call.speech":
        return says(style, CALLER, text)
    if kind == "call.keys":
        return says(style, CALLER, _KEYS_SAID.get(str(event.get("end") or ""), "keys {}").format(event.get("keys") or ""))
    if kind == "call.video":
        # Never the image: its size and when it was taken, nothing of what it shows.
        image = event.get("image") if isinstance(event.get("image"), Mapping) else {}
        return says(style, CALLER, f"camera image {image.get('width') or 0}×{image.get('height') or 0} "
                                   f"at {float(event.get('at') or 0):g} s")
    if kind == "call.camera":
        camera = event.get("camera") if isinstance(event.get("camera"), Mapping) else {}
        return says(style, CALLER, f"camera {'on' if camera.get('on') is True else 'off'} "
                                   f"at {float(event.get('at') or 0):g} s")
    if kind == "call.microphone":
        microphone = event.get("microphone") if isinstance(event.get("microphone"), Mapping) else {}
        return says(style, CALLER, f"microphone {'on' if microphone.get('on') is True else 'off'} "
                                   f"at {float(event.get('at') or 0):g} s")
    if kind == "call.interrupted":
        return says(style, CALLER, f"cuts the assistant off at {float(event.get('at') or 0):g} s")
    if kind == "call.end":
        return [style.state(style.bold("Call ended"), str(event.get("reason") or "hangup"), f"{event.get('duration') or 0} s",
                            f"{event.get('turns') or 0} turns")]
    if kind == "ai.tool_call":
        return says(style, AI, f"{event.get('tool') or '?'}({_given(event.get('arguments'))})")
    if kind == "ai.after_reply":
        return says(style, AI, str(event.get("reply") or ""))
    if kind == "ai.unknown":
        return says(style, who, text) + says(style, AI, f"does not know ({event.get('reason') or 'unknown'})")
    if kind == "task.due":
        return [due(style, event)]
    if kind == "channel.connected":
        account = event.get("account") if isinstance(event.get("account"), Mapping) else {}
        return [style.state(style.bold("Account connected"), str(event.get("channel") or ""),
                            str(account.get("name") or account.get("id") or ""))]
    if kind == "task.callback":
        return [returned(style, event)]
    picked = f"[ {event['choice']} ]" if event.get("choice") is not None else ""
    carried = sent(style, event)
    written = f"{text}  {picked}" if text and picked else text or picked
    return (says(style, who, f"{carried} {written}".strip() if carried else written)
            + _quoting(style, event.get("reply_to"), " " * (len(who) + 3)))


def due(style: Style, event: Mapping[str, Any]) -> str:
    """``Reminder · attempt 2 · {"job":"a1"}``: a reminder asked with ctx.later, now played. Says when nothing
    it returns can leave (WhatsApp's 24 hours over, or the team has the conversation)."""
    blocked = event.get("blocked")
    can_reply = event.get("can_reply", True) is not False and not blocked
    return style.state(style.bold("Reminder"), f"attempt {event.get('attempt') or 1}",
                       _short(json.dumps(event.get("data"), ensure_ascii=False, separators=(",", ":")), 60),
                       "on the call" if event.get("channel") == "call" else None,
                       None if can_reply else style.yellow(f"nothing is sent ({blocked or 'window_closed'})"))


def returned(style: Style, event: Mapping[str, Any]) -> str:
    """``Callback · {"link":"…"} · data {"job":"a1"}``: a return address asked with ctx.callback, called by a
    server, or ``Callback · expired``. Says when nothing it returns can leave."""
    blocked = event.get("blocked")
    can_reply = event.get("can_reply", True) is not False and not blocked
    written = lambda value: _short(json.dumps(value, ensure_ascii=False, separators=(",", ":")), 60)
    return style.state(style.bold("Callback"), style.yellow("expired: nobody called") if event.get("expired") is True
                       else written(event.get("body")), f"data {written(event.get('data'))}",
                       f"attempt {event.get('attempt')}" if (event.get("attempt") or 1) > 1 else None,
                       "on the call" if event.get("channel") == "call" else None,
                       None if can_reply else style.yellow(f"nothing is sent ({blocked or 'window_closed'})"))


def callbacks(response: Any) -> List[Tuple[int, Any]]:
    """The return addresses an answer claims (``retours``): (seconds before they expire, data), in order."""
    asked = response.get("retours") if isinstance(response, dict) else None
    return [(int(one.get("expire_s") or 0), one.get("data")) for one in asked if isinstance(one, dict)] \
        if isinstance(asked, list) else []


def asked_callbacks(style: Style, response: Any, command: Optional[str] = None, attempt: int = 1,
                    on_call: bool = False) -> List[str]:
    """One dim line per return address an answer claims: ``callback waits 1 h · {"job":"a1"}``, and how to play
    its call here (and its expiry). ``on_call``: asked during a call, played with ``--channel call``."""
    lines = []
    for seconds, data in callbacks(response):
        written = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        again = (f" --attempt {attempt}" if attempt > 1 else "") + (" --channel call" if on_call else "")
        play = (f" (play it: {command} --callback '{{\"ok\":true}}' --data '{written}'{again}, "
                f"or --callback --expired --data '{written}'{again})") if command else ""
        lines.append(style.dim(style.state(f"callback waits {span_seconds(seconds)}", _short(written, 60)) + play))
    return lines


def later(response: Any) -> List[Tuple[int, Any]]:
    """The reminders an answer asks (``plus_tard``): (seconds, data), in order. Empty when it asks none."""
    asked = response.get("plus_tard") if isinstance(response, dict) else None
    return [(int(one.get("dans_s") or 0), one.get("data")) for one in asked if isinstance(one, dict)] \
        if isinstance(asked, list) else []


def asked_later(style: Style, response: Any, command: Optional[str] = None, attempt: int = 1,
                on_call: bool = False) -> List[str]:
    """One dim line per reminder an answer asks: ``reminder in 30 s · {"job":"a1"}``, and how to play it here.
    ``attempt``: the place in the chain of the reminder asked (2 when a reminder asks one). ``on_call``: asked
    during a call, played with ``--channel call`` (the person still on the line)."""
    lines = []
    for seconds, data in later(response):
        written = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        again = (f" --attempt {attempt}" if attempt > 1 else "") + (" --channel call" if on_call else "")
        play = f" (play it: {command} --due '{written}'{again})" if command else ""
        lines.append(style.dim(style.state(f"reminder in {span_seconds(seconds)}", _short(written, 60)) + play))
    return lines


def span_seconds(seconds: int) -> str:
    """``30 s`` under a minute, else ``5 min``, ``1 h 30``: a delay of ctx.later, as a person reads it."""
    return f"{seconds} s" if seconds < 60 else span(seconds)


def buttons(style: Style, titles: Sequence[str], current: Optional[int] = None) -> str:
    """``[ Title ]  [ Title ]``. ``current``: the one the keyboard is on, drawn ``[▸Title ]``."""
    drawn = []
    for index, title in enumerate(titles):
        if current is None:
            drawn.append(style.bold(f"[ {title} ]"))
        elif index == current:
            drawn.append(style.bold(f"[{style.sign('picked')}{title} ]"))
        else:
            drawn.append(style.dim(f"[ {title} ]"))
    return "  ".join(drawn)


def _link(style: Style, link: Mapping[str, Any]) -> str:
    return f"{style.bold('[' + str(link.get('bouton') or '') + ']')} {link.get('url') or ''}"


def _file(style: Style, action: Mapping[str, Any], under: str) -> List[str]:
    """A file the bot sends: ``Bot › [image] https://…``, then its caption under it."""
    named = " ".join(str(part) for part in (action.get("genre") or "file", action.get("nom")) if part)
    lines = says(style, BOT, f"{style.bold('[' + named + ']')} {action.get('url') or ''}")
    return lines + [under + line for line in str(action.get("legende") or "").splitlines()]


def hands_off(response: Any) -> bool:
    """True when an answer hands the conversation, or the call, over to the team."""
    if not isinstance(response, dict):
        return False
    actions = response.get("actions")
    return response.get("fin") == "humain" or (
        isinstance(actions, list) and any(isinstance(action, dict) and action.get("type") == "humain" for action in actions))


def span(seconds: Any) -> str:
    """A length of time as a person reads it: ``1 h 30``, ``2 h``, ``45 min``. Rounded up to the minute."""
    seconds = seconds if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else 0
    minutes = max(1, -(-int(seconds) // 60))
    hours, minutes = divmod(minutes, 60)
    if not hours:
        return f"{minutes} min"
    return f"{hours} h {minutes:02d}" if minutes else f"{hours} h"


def answer(style: Style, response: Any, event: Optional[Mapping[str, Any]] = None,
           after_handoff: Sequence[str] = ()) -> List[str]:
    """What the code answered, as the person lives it: one line per message, a link as ``[Button] url``,
    a file as ``[image] url`` with its caption under it, ``replying to <id>`` under the first message of a
    reply that quotes, choices as buttons, a hand-off said, the memory in one dim line; the result of a
    tool as ``key: value``.
    In a call, what the voice says is ``Bot (voice) › …``, then the WhatsApp messages it asked for, then
    how the call goes on. Around the AI: what the bot sends, or what Technas does when it sends nothing;
    for a tool call, the decision. ``event``: the event answered, which tells a call and a step around
    the AI from a written message. ``after_handoff``: lines written right under a hand-off (what happens
    next in production). An answer in a shape Technas does not know is shown as JSON."""
    if response is None:
        return []
    under = " " * (len(BOT) + 3)
    handed = [under + style.yellow(HANDED_OVER)] + [under + line for line in after_handoff]
    raw = json.dumps(response, ensure_ascii=False, indent=2).split("\n")
    if not isinstance(response, dict):
        return raw
    kind = event.get("type") if isinstance(event, Mapping) else None
    lines: List[str] = []

    def links(found: Any) -> None:
        for one in found if isinstance(found, list) else []:
            if isinstance(one, dict):
                lines.extend(says(style, BOT, one.get("texte") or "") + [under + _link(style, one)])

    def messages(actions: Sequence[Any]) -> bool:
        """The messages of an answer, one after the other. False: a shape Technas does not know."""
        for index, action in enumerate(actions):
            what = action.get("type") if isinstance(action, dict) else None
            if index == 1:       # the first message is the one that quotes
                lines.extend(_quoting(style, response.get("citer"), under))
            if what == "texte":
                lines.extend(says(style, BOT, action.get("texte") or ""))
            elif what == "media":
                lines.extend(_file(style, action, under))
            elif what == "carte":     # drawn by Technas once the code answered: here, what it will say
                lines.extend(says(style, BOT, action.get("legende") or "")
                             + [under + style.dim(f"card {action.get('modele')} · {action.get('famille')} · "
                                                  f"{action.get('grand')} · {action.get('nom')}")])
            elif what == "lien":
                links([action])
            elif what == "paiement":  # Technas sends it: an invoice in Stars, or a button that opens the page of Technas Pay
                lines.extend(says(style, BOT, action.get("texte") or "")
                             + [under + style.dim(f"payment {action.get('produit')} · "
                                                  f"{'Technas Pay' if action.get('url') else 'Telegram Stars'}")])
            elif what == "choix":
                options = action.get("options") if isinstance(action.get("options"), list) else []
                titles = [str(o.get("titre") or o.get("id") or "") if isinstance(o, dict) else "" for o in options]
                from .bot import MAX_BUTTONS
                notes = [str(o.get("description") or "") if isinstance(o, dict) else "" for o in options]
                if len(titles) > MAX_BUTTONS or any(notes):   # a list: a button that opens one line per choice
                    opens = str(action.get("bouton") or "")
                    lines.extend(says(style, BOT, action.get("texte") or "")
                                 + [under + style.dim(f"list ({opens}):" if opens else "list:")]
                                 + [under + f"  {index + 1}. {title}" + (style.dim(f"  {note}") if note else "")
                                    for index, (title, note) in enumerate(zip(titles, notes))])
                else:
                    lines.extend(says(style, BOT, action.get("texte") or "") + [under + buttons(style, titles)])
            elif what == "humain":
                lines.extend(says(style, BOT, action.get("texte") or "") + handed)
            else:
                return False
        if len(actions) == 1:
            lines.extend(_quoting(style, response.get("citer"), under))
        return True

    def kept() -> List[str]:
        if "etat" in response:
            lines.append(memory(style, response["etat"]))
        return lines

    def shown() -> None:
        # Say(…).show(url): the image shown in the video of the call. Never the whole address: a signed link is a key.
        image = response.get("montrer")
        if image is False:
            lines.append(under + style.yellow("takes the image away"))
        elif isinstance(image, dict) and isinstance(image.get("canevas"), dict):
            # A canvas (technas.canvas): its size and what it holds, never its texts nor its addresses.
            canvas = image["canevas"]
            items = [item for item in canvas.get("elements") or [] if isinstance(item, dict)]
            moving = sum(1 for item in items if item.get("type") in ("horloge", "barre"))
            lines.append(under + style.yellow("shows ") + f"a canvas {canvas.get('largeur')} × {canvas.get('hauteur')}, "
                         f"{len(items)} object{'' if len(items) == 1 else 's'}"
                         + (f", {moving} moving" if moving else "")
                         + (f" for {image['secondes']} s" if image.get("secondes") else ""))
        elif isinstance(image, dict):
            address = str(image.get("url", "")).split("?", 1)[0]
            lines.append(under + style.yellow("shows ") + address[:60] + ("…" if len(address) > 60 else "")
                         + (f" for {image['secondes']} s" if image.get("secondes") else ""))

    if kind in ("call.start", "call.speech", "call.keys"):
        if not isinstance(response.get("dire"), str):
            return raw
        if response["dire"]:
            lines.extend(says(style, VOICE, response["dire"]))
        for play in response.get("jouer") or []:
            if isinstance(play, dict):
                lines.append(under + style.yellow("plays ") + str(play.get("url", ""))[:60]
                             + ("…" if len(str(play.get("url", ""))) > 60 else ""))
                if play.get("apres"):
                    lines.extend(says(style, VOICE, str(play["apres"])))
        shown()
        if isinstance(response.get("actions"), list) and not messages(response["actions"]):
            return raw
        if response.get("fin") == "raccrocher":
            lines.append(under + style.yellow("hangs up"))
        elif response.get("fin") == "humain":
            lines.extend(handed)
        return kept()
    if kind in ("call.video", "call.camera", "call.microphone", "call.interrupted"):
        if "dire" not in response:
            if any(key not in ("etat", "profil", "montrer") for key in response):
                return raw
            lines.append(under + style.dim("nothing said: the call goes on"))
            shown()
            return kept()
        if not isinstance(response["dire"], str) or response.get("fin") not in (None, "raccrocher"):
            return raw
        lines.extend(says(style, VOICE, response["dire"]))
        shown()
        if response.get("fin") == "raccrocher":
            lines.append(under + style.yellow("hangs up"))
        return kept()
    if kind == "call.end":
        actions = response.get("actions", [])
        if not isinstance(actions, list) or not messages(actions):
            return raw
        if not actions:
            lines.append(under + style.dim("nothing sent"))
        return kept()
    if kind == "ai.tool_call":
        decision = response.get("decision")
        if decision == "permettre":
            lines.append(f"{style.done()} allowed")
        elif decision == "refuser":
            lines.append(f"{style.failed()} {style.state('denied', str(response.get('raison') or ''))}")
        elif decision == "modifier":
            lines.append(f"{style.warning()} {style.state('replaced', _given(response.get('arguments')))}")
        else:
            return raw
        return kept()
    if kind in ("task.due", "task.callback") and isinstance(response.get("dire"), str):
        # Played during the call: the voice says the sentence, the other messages leave by message.
        lines.extend(says(style, VOICE, response["dire"]))
        shown()
        if isinstance(response.get("actions"), list) and not messages(response["actions"]):
            return raw
        if response.get("fin") == "raccrocher":
            lines.append(under + style.yellow("hangs up"))
        elif response.get("fin") == "humain":
            lines.extend(handed)
        return kept()
    if kind in ("task.due", "task.callback"):
        actions = response.get("actions", [])
        if not isinstance(actions, list) or not messages(actions):
            return raw
        if not actions:
            lines.append(under + style.dim("nothing sent"))
        elif event is not None and (event.get("can_reply") is False or event.get("blocked")):
            lines.append(under + style.yellow("not sent: the bot cannot write to this person now (the memory is kept)"))
        shown()
        return kept()
    if kind in _LEFT and response.get("passer") is True:
        lines.append(under + style.dim(_LEFT[kind]))
        return kept()
    if isinstance(response.get("actions"), list):
        return kept() if messages(response["actions"]) else raw
    if "contenu" in response:
        content = response["contenu"]
        if isinstance(content, str):
            lines += [f"  {line}" for line in content.splitlines()]
        elif isinstance(content, list):
            lines += [f"  - {_short(item)}" for item in content]
        elif isinstance(content, dict):
            lines += [f"  {style.dim(str(key) + ':')} {_short(value)}" for key, value in content.items()]
        else:
            return raw
        links(response.get("liens"))
        return lines
    return raw


def offered(response: Any) -> List[Tuple[str, str]]:
    """The buttons a reply ends with: (id, title)."""
    actions = response.get("actions") if isinstance(response, dict) else None
    last = actions[-1] if isinstance(actions, list) and actions else None
    if not isinstance(last, dict) or last.get("type") != "choix":
        return []
    return [(str(o.get("id") or ""), str(o.get("titre") or "")) for o in last.get("options") or [] if isinstance(o, dict)]


def free_text(response: Any) -> bool:
    """The reply ends with a question asked with ``free_text=True``: nothing typed is read as one of its buttons."""
    actions = response.get("actions") if isinstance(response, dict) else None
    last = actions[-1] if isinstance(actions, list) and actions else None
    return isinstance(last, dict) and last.get("type") == "choix" and last.get("libre") is True


def journal(style: Style, logs: str, margin: str = "  ") -> List[str]:
    """What the code logged, dim and set back."""
    return [style.dim(margin + line) for line in logs.splitlines() if line]


def margin(style: Style, lines: Sequence[str]) -> List[str]:
    """Lines in a margin, behind a thin rule: the memory and the logs of a live conversation."""
    return [f"  {style.dim(style.sign('rule') + ' ' + text)}" for text in lines]


# ── Live steps ───────────────────────────────────────────────────────────────────────────────

class Step:
    """One step being done: ``note`` shows what passes by, ``detail`` is kept on the finished line."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.passing = ""
        self.kept = ""
        self.timed = True

    def note(self, text: str) -> None:
        self.passing = text

    def detail(self, text: str) -> None:
        self.kept = text


class Live:
    """Steps shown one line each: ``✓ label · detail · 212 ms``.

    In a terminal a live indicator turns while the step runs, and a step that fails stays as
    ``✗ label`` in red. Elsewhere nothing can be redrawn: the finished lines are held, and ``flush``
    writes them once the command has worked. A command that fails there writes its error and
    nothing else, as a program expects.
    """

    def __init__(self, style: Style, write: Callable[[str], None], clock: Callable[[], float] = time.monotonic) -> None:
        self._style, self._write, self._clock = style, write, clock
        self._held: List[str] = []

    def flush(self) -> None:
        """Write the lines held while nothing could be redrawn."""
        held, self._held = self._held, []
        for line in held:
            self._write(line)

    @contextmanager
    def step(self, label: str, *, transient: bool = False) -> Iterator[Step]:
        """``transient``: the line only lives while the step runs (nothing is left, nothing out of a terminal)."""
        style, step, start = self._style, Step(label), self._clock()
        stop = threading.Event()
        thread: Optional[threading.Thread] = None
        if style.animate:
            def turn() -> None:
                frame = 0
                while not stop.is_set():
                    passing = style.sign("dot") + style.dim(step.passing) if step.passing else ""
                    self._write(f"\r\x1b[2K{style.spinner[frame % len(style.spinner)]} {label}{passing}")
                    frame += 1
                    stop.wait(FRAME)
            thread = threading.Thread(target=turn, daemon=True)
            thread.start()

        def settle() -> None:
            stop.set()
            if thread is not None:
                thread.join()
                self._write("\r\x1b[2K")

        def took() -> str:
            return style.dim(duration((self._clock() - start) * 1000))
        try:
            yield step
        except BaseException:
            settle()
            if style.animate and not transient:
                self._write(style.state(f"{style.failed()} {label}", took()) + "\n")
            raise
        settle()
        if transient:
            return
        line = style.state(f"{style.done()} {label}", step.kept, took() if step.timed else "") + "\n"
        if style.animate:
            self._write(line)
        else:
            self._held.append(line)


# ── The keyboard ─────────────────────────────────────────────────────────────────────────────

UP, DOWN, LEFT, RIGHT, ENTER, ESCAPE, BACKSPACE = "up", "down", "left", "right", "enter", "escape", "backspace"
_ARROWS = {"A": UP, "B": DOWN, "C": RIGHT, "D": LEFT}


class Keys:
    """One key at a time: an arrow, ``enter``, ``escape``, or the character typed. Ctrl-C raises ``KeyboardInterrupt``."""

    def read(self) -> str:
        raise NotImplementedError


class ScriptedKeys(Keys):
    """Keys given in advance (tests). When they run out: ``enter``."""

    def __init__(self, keys: Iterable[str]) -> None:
        self._keys = iter(keys)

    def read(self) -> str:
        return next(self._keys, ENTER)


class _PosixKeys(Keys):
    def __init__(self, fd: int) -> None:
        self._fd = fd

    def read(self) -> str:
        import select
        import termios
        import tty

        before = termios.tcgetattr(self._fd)
        try:
            tty.setcbreak(self._fd)          # one key at a time; Ctrl-C still interrupts
            first = os.read(self._fd, 1)
            if first == b"\x1b":
                if not select.select([self._fd], [], [], 0.05)[0]:
                    return ESCAPE
                rest = os.read(self._fd, 2).decode("ascii", "replace")
                return _ARROWS.get(rest[-1:], ESCAPE) if rest[:1] in ("[", "O") else ESCAPE
            if first in (b"\r", b"\n"):
                return ENTER
            if first in (b"", b"\x04"):
                raise EOFError
            if first == b"\x03":
                raise KeyboardInterrupt
            if first in (b"\x7f", b"\x08"):
                return BACKSPACE
            # A letter with an accent is several bytes: read them all.
            lead = first[0]
            for _ in range(3 if lead >= 0xF0 else 2 if lead >= 0xE0 else 1 if lead >= 0xC0 else 0):
                first += os.read(self._fd, 1)
            return first.decode("utf-8", "replace")
        finally:
            termios.tcsetattr(self._fd, termios.TCSADRAIN, before)


class _WindowsKeys(Keys):
    _SPECIAL = {"H": UP, "P": DOWN, "K": LEFT, "M": RIGHT}

    def read(self) -> str:
        import msvcrt

        key = msvcrt.getwch()  # type: ignore[attr-defined]
        if key in ("\x00", "\xe0"):
            return self._SPECIAL.get(msvcrt.getwch(), "")  # type: ignore[attr-defined]
        if key == "\x03":
            raise KeyboardInterrupt
        if key == "\x1a":
            raise EOFError
        return {"\r": ENTER, "\n": ENTER, "\x1b": ESCAPE, "\x08": BACKSPACE}.get(key, key)


def keyboard(stdin: Any) -> Optional[Keys]:
    """The keyboard behind ``stdin``, or ``None`` when keys cannot be read one by one (questions are then asked in lines)."""
    if not _isatty(stdin):
        return None
    try:
        fd = stdin.fileno()
    except Exception:
        return None
    try:
        import termios

        termios.tcgetattr(fd)
        return _PosixKeys(fd)
    except Exception:
        pass
    try:
        import msvcrt  # noqa: F401

        return _WindowsKeys()
    except Exception:
        return None


#: What ``read_line`` returns when ``wait`` seconds pass with nothing typed.
WOKEN = "\x00woken"


def read_line(stdin: TextIO, wait: Optional[float] = None) -> Optional[str]:
    """One line typed, without its line break. ``None`` at the end of the input. ``wait``: seconds after which
    ``WOKEN`` is returned when nothing was typed (a reminder is due); only on an input that can be watched,
    such as a terminal. Elsewhere the line is read as usual."""
    if wait is not None:
        try:
            import select as _select

            ready, _, _ = _select.select([stdin], [], [], max(0.0, wait))
            if not ready:
                return WOKEN
        except (OSError, ValueError, TypeError, AttributeError, io.UnsupportedOperation):
            pass
    line = stdin.readline()
    if line == "":
        return None
    return line.rstrip("\r\n")


def ask(style: Style, write: Callable[[str], None], stdin: TextIO, question: str, default: str) -> str:
    """A question answered by a line: ``? Name of the bot (my_bot) ``. Nothing typed: the default."""
    write(f"{style.bold('?')} {question} {style.dim('(' + default + ')')} ")
    line = read_line(stdin)
    return (line or "").strip() or default


def answered(style: Style, write: Callable[[str], None], question: str, value: str, *, over: bool = False) -> None:
    """``✓ Question · answer``. ``over``: written over the line just typed (a terminal that redraws)."""
    write(("\x1b[1A\r\x1b[2K" if over and style.animate else "") + style.state(f"{style.done()} {question}", style.bold(value)) + "\n")


def select(style: Style, write: Callable[[str], None], stdin: TextIO, keys: Optional[Keys], question: str,
           options: Sequence[str], *, who: Optional[str] = None) -> Tuple[Optional[int], str]:
    """One option among a few, on one line: ``? Language  [▸python ]  [ node ]``. The arrows or tab
    move, a digit picks, Enter confirms. Without keys to read one by one: its number on a line.

    ``who``: the buttons of a conversation, behind ``Test › ``. There the person may also write:
    Escape, or the first character typed, answers ``(None, that character)``.
    """
    if keys is None:
        numbered = ", ".join(f"{index + 1} {option}" for index, option in enumerate(options))
        write(f"{style.bold('?')} {question} {style.dim('(' + numbered + ') [1]')} ")
        typed = (read_line(stdin) or "").strip().lower()
        if typed.isdigit() and 1 <= int(typed) <= len(options):
            current = int(typed) - 1
        else:
            current = next((index for index, option in enumerate(options) if option.lower() == typed), 0)
        answered(style, write, question, options[current], over=True)
        return current, ""
    current = 0
    erase = "\r\x1b[2K" if style.animate else ""
    prompt = f"{style.bold('?')} {question}  " if who is None else f"{style.bold(who)} {style.dim(style.sign('says'))} "
    hint = style.dim("(arrows, then enter)" if who is None else "(arrows, enter; or write)")
    while True:
        if style.animate:
            write(f"{erase}{prompt}{buttons(style, options, current)}  {hint}")
        key = keys.read()
        if key in (UP, LEFT):
            current = (current - 1) % len(options)
        elif key in (DOWN, RIGHT, "\t"):
            current = (current + 1) % len(options)
        elif len(key) == 1 and key.isdigit() and 1 <= int(key) <= len(options):
            current = int(key) - 1
        elif key == ENTER:
            break
        elif who is not None and (key == ESCAPE or (len(key) == 1 and key.isprintable())):
            write(erase)
            return None, "" if key == ESCAPE else key
    if who is None:
        write(erase + style.state(f"{style.done()} {question}", style.bold(options[current])) + "\n")
    else:
        write(f"{erase}{prompt}{buttons(style, [options[current]])}\n")
    return current, ""


def closing(style: Style, sentences: Sequence[str], pick: Optional[Callable[[Sequence[str]], str]] = None) -> Optional[str]:
    """The sentence that ends a deploy. It changes from one time to the next; ``None`` when jokes are off."""
    if not style.humour or not sentences:
        return None
    if pick is None:
        import random

        pick = random.choice
    return style.dim(pick(sentences))


def is_terminal(*streams: Any) -> bool:
    return all(_isatty(stream) for stream in streams)

