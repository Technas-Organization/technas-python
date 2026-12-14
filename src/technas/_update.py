"""Is there a newer ``technas``? The notice after a command, and ``technas upgrade``.

The latest version is the greatest ``vX.Y.Z`` tag of the public repository. Reading it sends nothing
about you: one GET with a generic User-Agent, no identifier. The notice is checked at most once a
day (kept in ``~/.technas/update.json``), AFTER the command has run, and any failure is silent.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, List, Optional, TextIO, Tuple

from ._version import __version__

REPOSITORY = "Technas-Organization/technas-python"
TAGS_URL = f"https://api.github.com/repos/{REPOSITORY}/tags"
#: Seconds the notice may wait for the network. It runs after the command, and never holds it longer.
NOTICE_TIMEOUT = 1.5
UPGRADE_TIMEOUT = 10.0
CHECK_EVERY = 24 * 3600
#: Set to 1 to never look for a newer version. ``CI`` does the same.
OFF_ENV = "TECHNAS_NO_UPDATE_CHECK"
#: The commands that never print the notice: their output belongs to a program or is the guide itself.
QUIET = ("mcp", "guide", "upgrade")
_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")

Version = Tuple[int, int, int]


def cache_path() -> Path:
    return Path.home() / ".technas" / "update.json"


def parse(text: Any) -> Optional[Version]:
    """``"v0.6.1"`` or ``"0.6.1"`` as numbers; anything else (a pre-release, another tag) is ``None``."""
    match = _TAG.fullmatch(text if isinstance(text, str) and text.startswith("v") else f"v{text}")
    return (int(match.group(1)), int(match.group(2)), int(match.group(3))) if match else None


def show(version: Version) -> str:
    return ".".join(str(part) for part in version)


def fetch_tags(timeout: float) -> List[str]:
    """The names of the tags of the repository. Raises on any network or format trouble."""
    request = urllib.request.Request(TAGS_URL, headers={"User-Agent": "technas-cli", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 (a fixed https address)
        tags = json.loads(response.read().decode("utf-8"))
    return [str(tag.get("name")) for tag in tags if isinstance(tag, dict)]


def latest(timeout: float, fetch: Optional[Callable[[float], List[str]]] = None) -> Optional[Version]:
    """The greatest released version, or ``None`` when it cannot be read."""
    try:
        versions = [found for found in (parse(name) for name in (fetch or fetch_tags)(timeout)) if found]
    except Exception:  # no network, a proxy page, a rate limit: never the developer's problem
        return None
    return max(versions) if versions else None


def install_spec(version: Version) -> str:
    return f"technas @ git+https://github.com/{REPOSITORY}@v{show(version)}"


def notice(command: Optional[str], as_json: bool, stderr: TextIO, *, now: Optional[float] = None) -> None:
    """After a command: two lines on stderr when a newer version exists. Silent in every other case."""
    try:
        if as_json or command in QUIET or command is None:
            return
        if os.environ.get(OFF_ENV) or os.environ.get("CI"):
            return
        if not getattr(stderr, "isatty", lambda: False)():
            return
        moment = time.time() if now is None else now
        path = cache_path()
        try:
            checked = float(json.loads(path.read_text(encoding="utf-8")).get("checked_at") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            checked = 0.0
        if 0 <= moment - checked < CHECK_EVERY:
            return
        found = latest(NOTICE_TIMEOUT)
        # Written even when nothing was read: an unreachable network is not asked again for a day.
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"checked_at": int(moment), "latest": show(found) if found else None}) + "\n", encoding="utf-8")
        current = parse(__version__)
        if found and current and found > current:
            stderr.write(f"\ntechnas {show(found)} is available (you have {__version__}).\nUpdate: technas upgrade\n")
    except Exception:  # the notice never breaks a command that worked
        return


def pip_upgrade(version: Version) -> "subprocess.CompletedProcess[str]":
    """Install this version with the interpreter that runs the command."""
    return subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", install_spec(version)],
                          capture_output=True, text=True)
