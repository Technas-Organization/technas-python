"""The files a hosted bot makes: ``ctx.media.put(...)`` keeps one for a few days and gives its https link.

    from technas import Speech
    from technas.files import FileType

    audio = Speech().synthesize("Écoute bien : le passé composé.")      # bytes
    link = ctx.media.put(audio.audio, content_type=FileType.MP3, ttl_days=3)
    return Reply.audio(link)                                            # link is the https address

A bot can only SEND a file by an https address. When the bot makes the file itself (a synthesized audio, a
drawn image), Technas keeps it and gives that address. The link works without a key and dies with the file.

What Technas enforces, whatever the code does:

- **bounded**: 5 MB a file at most; a closed list of types (``FileType``: MP3, OGG, PNG, JPEG), checked on the
  content itself; a lifetime of 1 to 7 days (3 by default); a quota of files per bot and per day;
- **charged** in the AI credits of the account, as ``llm`` and the voice: ``link.credits_charged`` says how
  many. An account without credits gets ``NoCreditsForFile`` and nothing is kept;
- another bot cannot write in the place of this one; removing the bot removes its files.

Each call is synchronous: no ``await``. ``ctx.media`` exists during a turn of a hosted bot. In your tests,
``bot.test_files`` (a ``MemoryFiles``) stands in: read what a turn kept with ``bot.test_files.stored``.

This module uses the standard library only: it travels with the bot.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request

from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Union

__all__ = ["Files", "StoredFile", "FileType", "MemoryFiles", "FileError", "FileTooLarge", "UnsupportedFileType",
           "FileQuotaExceeded", "NoCreditsForFile", "FilesUnavailable", "FilesNotAvailable",
           "MAX_FILE_BYTES", "MAX_TTL_DAYS", "DEFAULT_TTL_DAYS"]

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TTL_DAYS = 7
DEFAULT_TTL_DAYS = 3
_TIMEOUT_S = 30

#: Sent with every call: the edge of Technas (Cloudflare) refuses a call without one ("error code: 1010").
_USER_AGENT = "technas-python"


class FileType(str, Enum):
    """What a bot may keep. ``ctx.media.put(data, content_type=FileType.MP3)``."""

    MP3 = "audio/mpeg"
    OGG = "audio/ogg"
    PNG = "image/png"
    JPEG = "image/jpeg"

    def __str__(self) -> str:  # the same text on every Python version
        return str(self.value)


def _mp3(data: bytes) -> bool:
    return data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)


_LOOKS_LIKE: Dict[str, Callable[[bytes], bool]] = {
    "audio/mpeg": _mp3,
    "audio/ogg": lambda data: data[:4] == b"OggS",
    "image/png": lambda data: data[:8] == b"\x89PNG\r\n\x1a\n",
    "image/jpeg": lambda data: data[:3] == b"\xff\xd8\xff",
}


# ── Errors ───────────────────────────────────────────────────────────────────

class FileError(Exception):
    """Something Technas refused or could not do with a file. ``code`` is stable, the message says why."""

    code = "file_error"

    def __init__(self, message: str, code: Optional[str] = None) -> None:
        super().__init__(message)
        if code:
            self.code = code


class FileTooLarge(FileError):
    """The file is heavier than ``MAX_FILE_BYTES`` (5 MB)."""

    code = "file_too_large"


class UnsupportedFileType(FileError):
    """The type is not a ``FileType``, or the content is not a file of that type."""

    code = "unsupported_type"


class FileQuotaExceeded(FileError):
    """The bot kept all the files of its day. Tomorrow it can again."""

    code = "quota_exceeded"


class NoCreditsForFile(FileError):
    """The account has not enough AI credits to keep this file. Nothing was kept."""

    code = "no_credits"


class FilesUnavailable(FileError):
    """Technas could not keep the file for now: try again. Nothing was charged."""

    code = "unavailable"


class FilesNotAvailable(FileError):
    """``ctx.media`` is not offered here: outside a turn of a hosted bot, or where Technas has not opened it."""

    code = "not_available"


_ERRORS = {"file_too_large": FileTooLarge, "unsupported_type": UnsupportedFileType,
           "quota_exceeded": FileQuotaExceeded, "no_credits": NoCreditsForFile, "unavailable": FilesUnavailable,
           "timeout": FilesUnavailable, "unauthorized": FilesNotAvailable, "not_found": FilesNotAvailable}


# ── What put() gives ─────────────────────────────────────────────────────────

class StoredFile(str):
    """The https link of a kept file. It IS the address (a ``str``): give it to ``Reply.audio(link)``.

    It also says ``url`` (the same address), ``expires_at`` (a datetime, UTC), ``size`` (bytes),
    ``content_type`` and ``credits_charged`` (the AI credits this file cost).
    """

    expires_at: Optional[datetime]
    size: int
    content_type: str
    credits_charged: int

    def __new__(cls, url: str, *, expires_at: Optional[datetime] = None, size: int = 0, content_type: str = "",
                credits_charged: int = 0) -> "StoredFile":
        made = super().__new__(cls, url)
        made.expires_at, made.size, made.content_type, made.credits_charged = expires_at, size, content_type, credits_charged
        return made

    @property
    def url(self) -> str:
        return str(self)

    def __repr__(self) -> str:      # never the link itself in a log: it opens the file without a key
        return f"StoredFile({self.content_type}, {self.size} bytes, credits_charged={self.credits_charged})"


def _checked(data: Any, content_type: Any, ttl_days: Any) -> "tuple[bytes, str, int]":
    """The same refusals as Technas, before the network: a mistake is told here, at once."""
    if isinstance(content_type, Enum):
        content_type = content_type.value
    if not isinstance(content_type, str) or content_type.split(";")[0].strip().lower() not in _LOOKS_LIKE:
        raise UnsupportedFileType("content_type is a FileType: FileType.MP3, FileType.OGG, FileType.PNG or FileType.JPEG")
    kind = content_type.split(";")[0].strip().lower()
    if isinstance(data, (bytearray, memoryview)):
        data = bytes(data)
    if not isinstance(data, bytes) or not data:
        raise FileError("data is the bytes of the file (not empty): for a synthesized audio, give audio.audio",
                        "invalid_request")
    if len(data) > MAX_FILE_BYTES:
        raise FileTooLarge(f"a file is {MAX_FILE_BYTES // (1024 * 1024)} MB at most; this one is {len(data)} bytes")
    if not _LOOKS_LIKE[kind](data[:16]):
        raise UnsupportedFileType(f"these bytes are not a {kind} file: give the content_type of what the file really is")
    if isinstance(ttl_days, bool) or not isinstance(ttl_days, int) or not 1 <= ttl_days <= MAX_TTL_DAYS:
        raise FileError(f"ttl_days is a whole number of days, 1 to {MAX_TTL_DAYS}", "invalid_request")
    return data, kind, ttl_days


class Files:
    """``ctx.media``: keeps the files the bot makes. One method: ``put``."""

    def __init__(self, send: Callable[[bytes, str, int], Dict[str, Any]]) -> None:
        self._send = send

    def put(self, data: Union[bytes, bytearray, memoryview], *, content_type: Union[FileType, str],
            ttl_days: int = DEFAULT_TTL_DAYS) -> StoredFile:
        """Keep a file the bot made and get its https link (a ``StoredFile``, which is the address itself).

        ``data``: the bytes, 5 MB at most. ``content_type``: a ``FileType``. ``ttl_days``: 1 to 7; after that
        the file and its link are gone. Charged in AI credits (``.credits_charged``). Synchronous: no ``await``.
        """
        data, kind, days = _checked(data, content_type, ttl_days)
        said = self._send(data, kind, days)
        url = said.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            raise FilesUnavailable("Technas did not give a link for this file: try again.")
        expires = said.get("expires")
        try:
            when = datetime.fromisoformat(expires.replace("Z", "+00:00")) if isinstance(expires, str) else None
        except ValueError:
            when = None
        return StoredFile(url, expires_at=when, size=int(said.get("bytes") or len(data)),
                          content_type=str(said.get("content_type") or kind),
                          credits_charged=int(said.get("credits_charged") or 0))

    def __repr__(self) -> str:
        return "Files()"


def _over_http(url: str, token: str) -> Callable[[bytes, str, int], Dict[str, Any]]:
    """Each file goes to Technas, the token in a header (never in the address)."""

    def send(data: bytes, kind: str, days: int) -> Dict[str, Any]:
        request = urllib.request.Request(url, data=data, method="POST", headers={
            "Authorization": f"Bearer {token}", "Content-Type": kind, "X-Ttl-Days": str(days),
            "Accept": "application/json", "User-Agent": _USER_AGENT})
        try:
            with urllib.request.urlopen(request, timeout=_TIMEOUT_S) as answer:
                return json.loads(answer.read() or b"{}")
        except urllib.error.HTTPError as error:
            try:
                said = json.loads(error.read() or b"{}")
            except ValueError:
                said = {}
            code = str(said.get("error") or "")
            kind_of_error = _ERRORS.get(code, FilesUnavailable if error.code >= 500 else FileError)
            raise kind_of_error(str(said.get("message") or f"Technas answered {error.code}"), code or None) from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise FilesUnavailable(f"Technas could not be reached ({type(error).__name__}): try again.") from None

    return send


def _not_available(data: bytes, kind: str, days: int) -> Dict[str, Any]:
    raise FilesNotAvailable("ctx.media is not offered here: it exists during a turn of a hosted bot, where Technas "
                            "has opened it. In a test on your machine, use bot.test_files.")


def _from_context(access: Any) -> Files:
    """The files of the run: what the launcher put on the context (an address and a token for THIS turn)."""
    if isinstance(access, dict) and isinstance(access.get("url"), str) and isinstance(access.get("jeton"), str):
        return Files(_over_http(access["url"], access["jeton"]))
    return Files(_not_available)


class MemoryFiles(Files):
    """The same ``ctx.media``, in memory, for your tests: same refusals, no network, no credits.

    ``stored``: what the turns kept, in order (each a ``StoredFile``; ``data_of(link)`` gives its bytes).
    ``credits_per_mb``: what a file costs here (2 a started MB, as on Technas today). ``now``: an epoch, to
    move the clock.
    """

    def __init__(self, *, credits_per_mb: int = 2, now: Optional[float] = None) -> None:
        super().__init__(self._keep)
        self.stored: List[StoredFile] = []
        self._data: Dict[str, bytes] = {}
        self.credits_per_mb = credits_per_mb
        self.now = now

    def _keep(self, data: bytes, kind: str, days: int) -> Dict[str, Any]:
        moment = datetime.fromtimestamp(self.now if self.now is not None else time.time(), timezone.utc)
        url = f"https://files.example.com/{len(self._data) + 1}"
        self._data[url] = data
        megabytes = -(-len(data) // (1024 * 1024))
        return {"url": url, "expires": (moment + timedelta(days=days)).isoformat(), "bytes": len(data),
                "content_type": kind, "credits_charged": max(1, megabytes * self.credits_per_mb)}

    def put(self, data: Any, *, content_type: Any, ttl_days: int = DEFAULT_TTL_DAYS) -> StoredFile:
        kept = super().put(data, content_type=content_type, ttl_days=ttl_days)
        self.stored.append(kept)
        return kept

    def data_of(self, link: str) -> bytes:
        """The bytes kept under this link."""
        return self._data[str(link)]

    def clear(self) -> None:
        self.stored.clear()
        self._data.clear()

    def __repr__(self) -> str:
        return f"MemoryFiles({len(self.stored)} files)"
