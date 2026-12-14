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
#   a person        Test › text
#   a link          [Button] https://…
#   choices         [ Title ]  [ Title ]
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
#   3. --no-color, NO_COLOR        no colour
#   4. FORCE_COLOR=1               colours even when the output is not a terminal (never animation)
#   5. TERM=dumb, CI, not a terminal   no colour
# Animation and questions need a real terminal, whatever the colours. Out of a terminal nothing
# moves and nothing is asked. The MCP server never writes a control character.

from __future__ import annotations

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
          "tee": "├── ", "end": "└── ", "pipe": "│   ", "top": "╭─ ", "side": "│  ", "bottom": "╰─", "rule": "│ "}
_PLAIN_SIGNS = {"done": "ok", "failed": "x", "warning": "!", "dot": " - ", "says": ">", "full": "#", "empty": ".",
                "tee": "|-- ", "end": "`-- ", "pipe": "|   ", "top": "+- ", "side": "|  ", "bottom": "+-", "rule": "| "}

#: How the outcome of a run is coloured.
_OUTCOME = {"ok": GREEN, "crash": RED, "timeout": RED, "memory": RED, "invalid_response": RED, "failed": RED,
            "unavailable": YELLOW, "suspended": YELLOW}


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
        code = _OUTCOME.get(word)
        return self.paint(word, code) if code else word

    def status(self, outcome: str, *parts: str) -> str:
        """``ok · v3 · 41 ms``: the outcome in its colour, the rest dim."""
        return self.outcome(outcome) + "".join(self.dim(self.sign("dot") + part) for part in parts if part)


def duration(ms: Optional[float]) -> str:
    if ms is None:
        return "- ms"
    return f"{int(ms)} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def bar(style: Style, part: float, whole: float, width: int = BAR_WIDTH) -> str:
    """``████░░░░``: how much of ``whole`` is used. Anything above nothing shows one cell."""
    share = 0.0 if whole <= 0 else min(1.0, max(0.0, part / whole))
    cells = min(width, max(1 if part > 0 else 0, int(round(share * width))))
    return style.sign("full") * cells + style.dim(style.sign("empty") * (width - cells))


def table(style: Style, rows: Sequence[Tuple[str, str]]) -> List[str]:
    """Aligned rows: the label dim, the value as it is."""
    width = max([len(label) for label, _ in rows] + [8]) + 1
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
                lines.append(branch + style.bold(name))
                walk(value, prefix + ("    " if last else style.sign("pipe")))
            else:
                lines.append(branch + name + (style.dim("  " + value) if value else ""))

    walk(nested, "")
    return lines


def box(style: Style, title: str, rows: Sequence[Tuple[str, str]]) -> List[str]:
    """A light frame around the commands to run next: (what it does, the command)."""
    width = max([len(label) for label, _ in rows] + [0]) + 2
    lines = [style.dim(style.sign("top")) + style.bold(title)]
    lines += [style.dim(style.sign("side")) + style.dim(label.ljust(width)) + style.bold(command) for label, command in rows]
    return lines + [style.dim(style.sign("bottom"))]


def header(style: Style, version: str) -> str:
    """The short brand line above the help and ``init``."""
    return style.bold("Technas") + style.dim(f"{style.sign('dot')}hosted WhatsApp bots{style.sign('dot')}{version}")


def help_page(style: Style, version: str, lead: Sequence[str], groups: Sequence[Tuple[str, Sequence[Tuple[str, str]]]],
              options: Sequence[Tuple[str, str]], examples: Sequence[str], foot: Sequence[str]) -> List[str]:
    """The page of ``technas`` and ``technas --help``: a header, the commands by group, examples."""
    width = max(len(name) for _, commands in groups for name, _ in commands) + 2
    lines = [header(style, version), *lead, "", f"{style.bold('Usage')}  technas <command> [options]"
             + style.dim("     one command: technas <command> --help")]
    for title, commands in groups:
        lines += ["", style.bold(title)]
        lines += [f"  {style.green(name.ljust(width))}{summary}" for name, summary in commands]
    lines += ["", style.bold("Options")]
    lines += [f"  {flag.ljust(max(len(f) for f, _ in options) + 2)}{style.dim(text)}" for flag, text in options]
    lines += ["", style.bold("Examples")] + [f"  {style.dim(example)}" for example in examples]
    return lines + ["", *(style.dim(line) for line in foot)]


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


def _short(value: Any, limit: int = 60) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit - 1] + "…"


def summary(state: Mapping[str, Any]) -> str:
    """The memory of a conversation in a few words: ``step=waiting_number, order=42``."""
    return ", ".join(f"{key}={_short(value, 40)}" for key, value in state.items())


def person(style: Style, name: str, text: str) -> str:
    """``Test › text``."""
    return f"{style.bold(name)} {style.dim(style.sign('says'))} {text}"


def said(style: Style, event: Mapping[str, Any]) -> List[str]:
    """What came in: a person who writes or picks a button, or the AI that calls a tool."""
    kind = event.get("type")
    if kind == "whatsapp.message":
        text = str(event.get("text") or "")
        if event.get("choice"):
            text = (text + " " if text else "") + f"[ {event['choice']} ]"
        return [person(style, str(event.get("name") or "Test"), text)]
    if kind == "connector.tool":
        arguments = event.get("arguments") if isinstance(event.get("arguments"), dict) else {}
        call = f"{event.get('outil')}({', '.join(f'{key}={_short(value, 40)}' for key, value in arguments.items())})"
        return [person(style, AI, style.bold(call))]
    return []


def buttons(style: Style, titles: Sequence[str], current: Optional[int] = None) -> str:
    """``[ Title ]  [ Title ]``. ``current``: the one the keyboard is on."""
    drawn = []
    for index, title in enumerate(titles):
        button = f"[ {title} ]"
        if current is None:
            drawn.append(style.bold(button))
        else:
            drawn.append(style.bold(button) if index == current else style.dim(button))
    return "  ".join(drawn)


def _link(style: Style, link: Mapping[str, Any]) -> str:
    return f"{style.bold('[' + str(link.get('bouton') or '') + ']')} {link.get('url') or ''}"


def answer(style: Style, response: Any) -> List[str]:
    """What the code answered, as the person lives it: one line per message, links, buttons, hand-off."""
    label = f"{style.bold(BOT)} {style.dim(style.sign('says'))} "
    under = " " * (len(BOT) + 3)
    lines: List[str] = []

    def bubble(text: Any) -> None:
        for index, line in enumerate(str(text or "").split("\n")):
            lines.append((label if index == 0 else under) + line)

    if isinstance(response, dict) and isinstance(response.get("actions"), list):
        for action in response["actions"]:
            kind = action.get("type") if isinstance(action, dict) else None
            if kind == "texte":
                bubble(action.get("texte"))
            elif kind == "lien":
                bubble(action.get("texte"))
                lines.append(under + _link(style, action))
            elif kind == "choix":
                bubble(action.get("texte"))
                options = [o for o in action.get("options") or [] if isinstance(o, dict)]
                lines.append(under + buttons(style, [str(o.get("titre") or "") for o in options]))
            elif kind == "humain":
                bubble(action.get("texte"))
                lines.append(under + style.yellow(f"{style.sign('warning')} handed over to a person of your team"))
            else:
                lines.append(under + json.dumps(action, ensure_ascii=False))
        return lines
    if isinstance(response, dict) and "contenu" in response:
        content = response["contenu"]
        if isinstance(content, dict):
            lines += [f"  {style.dim(str(key) + ':')} {_short(value, 200)}" for key, value in content.items()]
        elif isinstance(content, list):
            lines += [f"  {style.dim('-')} {_short(item, 200)}" for item in content]
        else:
            lines += [f"  {line}" for line in str(content).split("\n")]
        for link in response.get("liens") or []:
            if isinstance(link, dict):
                lines += [f"  {link.get('texte') or ''}", "  " + _link(style, link)]
        return lines
    if response is not None:
        lines += json.dumps(response, ensure_ascii=False, indent=2).split("\n")
    return lines


def offered(response: Any) -> List[Tuple[str, str]]:
    """The buttons a reply ends with: (id, title)."""
    actions = response.get("actions") if isinstance(response, dict) else None
    last = actions[-1] if isinstance(actions, list) and actions else None
    if not isinstance(last, dict) or last.get("type") != "choix":
        return []
    return [(str(o.get("id") or ""), str(o.get("titre") or "")) for o in last.get("options") or [] if isinstance(o, dict)]


def journal(style: Style, logs: str, margin: str = "  ") -> List[str]:
    """What the code logged, dim and set back."""
    return [style.dim(margin + line) for line in logs.splitlines()]


# ── Live steps ───────────────────────────────────────────────────────────────────────────────

class Step:
    """One step being done: ``note`` shows what passes by, ``detail`` is kept on the finished line."""

    def __init__(self, label: str) -> None:
        self.label = label
        self.passing = ""
        self.kept = ""

    def note(self, text: str) -> None:
        self.passing = text

    def detail(self, text: str) -> None:
        self.kept = text


class Live:
    """Steps shown one line each: a live indicator while it runs, then a check and how long it took.

    In a terminal the line moves; elsewhere it is written once, when the step ends. A step that
    fails stays, in red, on ``fail`` (the error and what to do follow it).
    """

    def __init__(self, style: Style, write: Callable[[str], None], fail: Callable[[str], None],
                 clock: Callable[[], float] = time.monotonic) -> None:
        self._style, self._write, self._fail, self._clock = style, write, fail, clock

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
                    passing = f"  {step.passing}" if step.passing else ""
                    self._write(f"\r\x1b[2K{style.green(style.spinner[frame % len(style.spinner)])} {label}{style.dim(passing)}")
                    frame += 1
                    stop.wait(FRAME)
            thread = threading.Thread(target=turn, daemon=True)
            thread.start()

        def settle() -> None:
            stop.set()
            if thread is not None:
                thread.join()
                self._write("\r\x1b[2K")
        try:
            yield step
        except BaseException:
            settle()
            if not transient:
                self._fail(f"{style.failed()} {style.red(label)}\n")
            raise
        settle()
        if transient:
            return
        took = style.dim("  " + duration((self._clock() - start) * 1000))
        self._write(f"{style.done()} {label}" + (f"  {step.kept}" if step.kept else "") + took + "\n")


# ── The keyboard ─────────────────────────────────────────────────────────────────────────────

UP, DOWN, LEFT, RIGHT, ENTER, ESCAPE = "up", "down", "left", "right", "enter", "escape"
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
        return {"\r": ENTER, "\n": ENTER, "\x1b": ESCAPE}.get(key, key)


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


def read_line(stdin: TextIO) -> Optional[str]:
    """One line typed, without its line break. ``None`` at the end of the input."""
    line = stdin.readline()
    if line == "":
        return None
    return line.rstrip("\r\n")


def ask(style: Style, write: Callable[[str], None], stdin: TextIO, question: str, default: str) -> str:
    """A question answered by a line. Nothing typed: the default."""
    write(f"{style.bold(question)} {style.dim('(' + default + ')')} ")
    line = read_line(stdin)
    return (line or "").strip() or default


def select(style: Style, write: Callable[[str], None], stdin: TextIO, keys: Optional[Keys], question: str,
           options: Sequence[str], *, inline: bool = False, escape: bool = False) -> Optional[int]:
    """One option among a few. With a keyboard: the arrows, then Enter. Without: its number on a line.

    ``inline``: the options side by side, as buttons. ``escape``: Escape answers ``None``.
    """
    if keys is None:
        numbered = ", ".join(f"{index + 1} {option}" for index, option in enumerate(options))
        write(f"{style.bold(question)} {style.dim('(' + numbered + ') [1]')} ")
        typed = (read_line(stdin) or "").strip().lower()
        if typed.isdigit() and 1 <= int(typed) <= len(options):
            return int(typed) - 1
        return next((index for index, option in enumerate(options) if option.lower() == typed), 0)
    current = 0
    hint = style.dim("arrows, then Enter" + (f"{style.sign('dot')}Esc to write instead" if escape else ""))

    def draw() -> List[str]:
        if inline:
            return [f"{style.dim(style.sign('says'))} {buttons(style, options, current)}   {hint}"]
        rows = [f"{style.green(style.sign('says'))} {style.bold(option)}" if index == current else f"  {style.dim(option)}"
                for index, option in enumerate(options)]
        return [f"{style.bold(question)}  {hint}"] + rows

    drawn = 0
    while True:
        if style.animate:
            if drawn:
                write(f"\x1b[{drawn}A")
            lines = draw()
            write("".join(f"\r\x1b[2K{line}\n" for line in lines))
            drawn = len(lines)
        key = keys.read()
        if key in (UP, LEFT, "k", "h"):
            current = (current - 1) % len(options)
        elif key in (DOWN, RIGHT, "j", "l", "\t"):
            current = (current + 1) % len(options)
        elif key.isdigit() and 1 <= int(key) <= len(options):
            current = int(key) - 1
        elif key == ESCAPE and escape:
            current = -1
            break
        elif key == ENTER:
            break
    if style.animate and drawn:
        write(f"\x1b[{drawn}A" + "\r\x1b[2K\n" * drawn + f"\x1b[{drawn}A")
    if current < 0:
        return None
    if not inline:
        write(f"{style.done()} {question}  {style.bold(options[current])}\n")
    return current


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

