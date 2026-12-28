"""Connect this machine to your Technas app with one line copied from the Console.

    technas login 4821-7391-0264          # the line shown in the Console: Developers › Keys
    technas deploy my_bot                  # no TECHNAS_SECRET to export
    technas logout                         # revoke the key of this machine and forget it

The Console shows a code that changes every 30 seconds. It is never your secret: it works once, for
less than a minute. ``login`` exchanges it for a NEW key, named after this machine, and keeps it in
``~/.technas/credentials.json``, which only you can read (mode 600). You see that key in the Console,
with the name of the machine, and you revoke it there or with ``technas logout``.

Every client of the SDK and every command reads the secret in this order:

1. the ``secret=`` you pass in your code;
2. ``TECHNAS_SECRET`` (then ``TECHNAS_PAY_SECRET``): the way of a CI or a server, and it always wins;
3. the key kept by ``technas login``.

From your code::

    from technas.login import Session

    session = Session.open("4821-7391-0264")     # exchange the code, keep the key
    session.app, session.test_mode, session.device
    Session.current()                             # the session kept on this machine, or None
    Session.close()                               # what `technas logout` does

Neither the code nor the key is ever printed, logged or put in an address.
"""

from __future__ import annotations

import contextlib
import enum
import json
import os
import platform
import re
import stat
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Mapping, Optional

import httpx

__all__ = ["Session", "LoginError", "CONFIG_DIR_ENV", "SECRET_ENVS", "credentials_path", "resolve_secret", "secret_source", "SecretSource"]

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
#: Where ``update.json`` and ``credentials.json`` live when it is not ``~/.technas`` (a container, a test).
CONFIG_DIR_ENV = "TECHNAS_CONFIG_DIR"
FILE_NAME = "credentials.json"
#: Twelve digits, shown as 4821-7391-0264. Dashes and spaces are accepted, as pasted.
CODE_DIGITS = 12
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
_TIMEOUT = 20.0


class SecretSource(str, enum.Enum):
    """Where the secret in use comes from."""

    ENVIRONMENT = "environment"
    LOGIN = "login"
    NONE = "none"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


class LoginError(Exception):
    """``technas login`` or ``technas logout`` did not work. ``code`` says why; the message never holds the code you typed."""

    def __init__(self, code: str, message: str, status: int = 0) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


def config_dir() -> Path:
    return Path(os.environ.get(CONFIG_DIR_ENV) or (Path.home() / ".technas"))


def credentials_path() -> Path:
    """The file that keeps the key of this machine: ``~/.technas/credentials.json``."""
    return config_dir() / FILE_NAME


def clean_code(typed: str) -> str:
    """The twelve digits of what was pasted. Raises ``LoginError("invalid_code")`` on anything else."""
    digits = re.sub(r"[\s-]", "", typed or "")
    if len(digits) != CODE_DIGITS or not (digits.isascii() and digits.isdigit()):
        raise LoginError("invalid_code", f"A login code is {CODE_DIGITS} digits, like 4821-7391-0264.")
    return digits


def device_name() -> str:
    """The name this machine will carry in the Console."""
    return (platform.node() or "").split(".")[0][:40] or "terminal"


@dataclass(frozen=True)
class Session:
    """The connection of this machine to one app, in one mode. The secret never shows in ``repr``."""

    app: str
    account: str
    test_mode: bool
    device: str
    key_id: str
    opened_at: int
    _secret: str

    def __repr__(self) -> str:
        return f"Session(app={self.app!r}, mode={self.mode!r}, device={self.device!r})"

    @property
    def mode(self) -> str:
        """``"test"`` or ``"live"``."""
        return "test" if self.test_mode else "live"

    @property
    def secret(self) -> str:
        """The key of this machine (``tps_test_…`` or ``tps_live_…``). Never print it."""
        return self._secret

    # ── on this machine ──────────────────────────────────────────────────────────────────────

    @classmethod
    def current(cls) -> Optional["Session"]:
        """The session kept by ``technas login``, or ``None`` (no file, or a file that cannot be read)."""
        path = credentials_path()
        try:
            if os.name == "posix" and stat.S_IMODE(path.stat().st_mode) & 0o077:
                # Readable by others (copied, restored from a backup): close it before using it.
                os.chmod(path, 0o600)
            written = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return cls._from_file(written) if isinstance(written, dict) else None

    @classmethod
    def _from_file(cls, written: Mapping[str, Any]) -> Optional["Session"]:
        secret = written.get("secret")
        match = _SECRET_RE.match(secret) if isinstance(secret, str) else None
        if not match:
            return None
        return cls(app=str(written.get("app") or ""), account=str(written.get("account") or ""),
                   test_mode=match.group(1) == "test", device=str(written.get("device") or ""),
                   key_id=str(written.get("key_id") or ""), opened_at=int(written.get("opened_at") or 0), _secret=secret)

    def save(self) -> Path:
        """Write the file, readable by you alone (600, in a folder at 700), in one move."""
        path = credentials_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.chmod(path.parent, 0o700)
        body = json.dumps({"secret": self._secret, "mode": self.mode, "app": self.app, "account": self.account,
                           "device": self.device, "key_id": self.key_id, "opened_at": self.opened_at},
                          ensure_ascii=False, indent=2) + "\n"
        # mkstemp creates the file at 600: the key is never on disk under wider rights, even for an instant.
        handle, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".credentials-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(body)
            if os.name == "posix":
                os.chmod(temporary, 0o600)
            os.replace(temporary, path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise
        return path

    @staticmethod
    def forget() -> bool:
        """Remove the file of this machine. True when there was one."""
        try:
            credentials_path().unlink()
            return True
        except FileNotFoundError:
            return False

    # ── with Technas ─────────────────────────────────────────────────────────────────────────

    @classmethod
    def open(cls, code: str, *, device: Optional[str] = None, base_url: str = DEFAULT_BASE_URL,
             http_client: Optional[httpx.Client] = None, keep: bool = True) -> "Session":
        """Exchange the code of the Console for a key of this machine, and keep it (``keep=False``: only return it).

        The code travels in the body of one POST, never in an address. It works once: a second call with the
        same code raises ``LoginError("invalid_code")``.
        """
        digits = clean_code(code)
        name = (device or device_name())[:40]
        answer = _post(base_url, "/v1/cli/login", {"code": digits, "machine": name}, None, http_client)
        secret = answer.get("secret")
        if not isinstance(secret, str) or not _SECRET_RE.match(secret):
            raise LoginError("unavailable", "Technas answered without a key. Run the same command with a new code.")
        app = answer.get("app") if isinstance(answer.get("app"), dict) else {}
        session = cls(app=str(app.get("name") or ""), account=str(answer.get("account") or ""),
                      test_mode=secret.startswith("tps_test_"), device=str(answer.get("device") or name),
                      key_id=str(answer.get("key_id") or ""), opened_at=int(time.time()), _secret=secret)
        if keep:
            session.save()
        return session

    @classmethod
    def close(cls, *, base_url: str = DEFAULT_BASE_URL, http_client: Optional[httpx.Client] = None) -> Optional["Session"]:
        """Revoke the key of this machine at Technas, then forget it here. ``None`` when nobody was logged in.

        The file is removed even when Technas cannot be reached; the ``LoginError`` raised then says that the
        key is still valid and where to revoke it.
        """
        session = cls.current()
        if session is None:
            return None
        try:
            _post(base_url, "/v1/cli/logout", {}, session._secret, http_client)
        except LoginError as error:
            cls.forget()
            if error.code == "key_not_found":      # already revoked in the Console: nothing left to do
                return session
            raise
        cls.forget()
        return session


def _post(base_url: str, path: str, body: Dict[str, Any], secret: Optional[str], http_client: Optional[httpx.Client]) -> Dict[str, Any]:
    headers = {"Content-Type": "application/json", "User-Agent": "technas-cli"}
    if secret:
        match = _SECRET_RE.match(secret)
        headers["Authorization"] = f"Bearer {match.group(2) if match else secret}"
    client = http_client or httpx.Client(timeout=_TIMEOUT)
    try:
        response = client.post(base_url.rstrip("/") + path, json=body, headers=headers)
    except httpx.HTTPError:
        # Never the exception itself: its text can quote the request.
        raise LoginError("unreachable", "Technas could not be reached.") from None
    finally:
        if http_client is None:
            client.close()
    try:
        answer = response.json()
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    if response.status_code >= 400:
        code = answer.get("code") if isinstance(answer.get("code"), str) else "unavailable"
        message = answer.get("message") if isinstance(answer.get("message"), str) else "Technas refused the request."
        raise LoginError(code, message, response.status_code)
    return answer


# ── The secret every client reads ────────────────────────────────────────────────────────────

def secret_source(environ: Optional[Mapping[str, str]] = None) -> SecretSource:
    """``SecretSource.ENVIRONMENT``, ``SecretSource.LOGIN`` or ``SecretSource.NONE``: where the secret would come from."""
    env = os.environ if environ is None else environ
    if any(env.get(name) for name in SECRET_ENVS):
        return SecretSource.ENVIRONMENT
    return SecretSource.LOGIN if Session.current() is not None else SecretSource.NONE


def resolve_secret(environ: Optional[Mapping[str, str]] = None) -> Optional[str]:
    """The secret of this process: ``TECHNAS_SECRET`` first (a CI, a server), else the key kept by ``technas login``."""
    env = os.environ if environ is None else environ
    found = next((env[name] for name in SECRET_ENVS if env.get(name)), None)
    if found:
        return found
    session = Session.current()
    return session.secret if session is not None else None
