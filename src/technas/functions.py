"""``t.functions``: host the code of your WhatsApp bot at Technas, with your Technas secret.

    from technas import Technas
    t = Technas()                                   # reads TECHNAS_SECRET
    fn = t.functions.deploy("./suivi_commande")     # reads technas.json, zips the folder, puts it in service
    t.functions.secrets.put(fn.name, {"CLE_API": "…"})
    run = t.functions.invoke(fn.name, {"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Awa"})
    t.functions.logs(fn.name)                       # the last runs
    t.functions.rollback(fn.name)                   # back to the previous version

A function is a folder: ``technas.json`` (the manifest, keys in French like the flows) and your code,
which exports ``handle(event, ctx)``. The same things from a terminal: the ``technas`` command
(``technas init``, ``technas deploy``…).

Hosted functions are a **pilot**: access opens on request. ``unavailable`` means your account is not
in it yet.

This module needs neither ``technas-pay`` nor ``technas-accounts``.
"""

from __future__ import annotations

import base64
import fnmatch
import io
import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Generic, List, Mapping, Optional, Tuple, TypeVar, Union

import httpx

from ._version import __version__

__all__ = [
    "Functions", "FunctionsError", "Function", "FunctionVersion", "Log", "Invocation",
    "read_manifest", "pack", "message_event",
    "MANIFEST", "MAX_ARCHIVE_BYTES", "MAX_FILES", "EVENTS", "RUNTIMES",
]

DEFAULT_BASE_URL = "https://pay-api.technas.fr"
SECRET_ENVS = ("TECHNAS_SECRET", "TECHNAS_PAY_SECRET")
_SECRET_RE = re.compile(r"^tps_(live|test)_([^.\s]+)\.([^.\s]+)$")
_RETRYABLE = {"rate_limited", "unavailable"}
_USER_AGENT = f"technas-python/{__version__}"

#: The manifest file, at the root of the folder you deploy.
MANIFEST = "technas.json"
#: The limits of the archive, checked before any call.
MAX_ARCHIVE_BYTES = 1024 * 1024
MAX_FILES = 200
RUNTIMES = ("python", "node")
EVENTS = ("whatsapp.message", "connector.tool")
MAX_TIMEOUT_S = 6
MAX_MEMORY_MB = 128
#: Putting a version in service can take a while: the deploy call waits this long (seconds).
DEPLOY_TIMEOUT = 60.0

_NAME_RE = re.compile(r"[a-z][a-z0-9_]{1,31}")
#: Never in the archive. ``node_modules`` is NOT here: your dependencies leave with your code.
_EXCLUDED_DIRS = {".git", "__pycache__", ".venv", "venv"}
_EXCLUDED_FILES = (".env*", "*.pyc", ".DS_Store")

T = TypeVar("T")


# ── What the API returns. Unknown fields are ignored: a newer server never breaks you. ───────

@dataclass(frozen=True)
class FunctionVersion:
    version: int
    digest: Optional[str] = None
    #: Epoch seconds.
    created_at: Optional[int] = None
    #: The one in service.
    active: bool = False

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "FunctionVersion":
        return FunctionVersion(version=int(raw["version"]), digest=raw.get("digest"), created_at=raw.get("created_at"),
                               active=bool(raw.get("active")))


@dataclass(frozen=True)
class Function:
    name: str
    runtime: Optional[str] = None
    #: The version in service.
    version: Optional[int] = None
    events: List[str] = field(default_factory=list)
    #: The names of the tools the AI of a flow may call.
    tools: List[str] = field(default_factory=list)
    timeout_s: Optional[float] = None
    memory_mb: Optional[int] = None
    #: The sentence sent when the code crashes, is too slow or answers wrong.
    fallback: Optional[str] = None
    #: Epoch seconds.
    updated_at: Optional[int] = None
    #: The versions kept (10 at most), for ``rollback``.
    versions: List[FunctionVersion] = field(default_factory=list)
    #: The NAMES of the secrets set. Their values never come back.
    secrets: List[str] = field(default_factory=list)

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Function":
        return Function(name=str(raw["name"]), runtime=raw.get("runtime"), version=raw.get("version"),
                        events=[str(x) for x in raw.get("events") or []], tools=[str(x) for x in raw.get("tools") or []],
                        timeout_s=raw.get("timeout_s"), memory_mb=raw.get("memory_mb"), fallback=raw.get("fallback"),
                        updated_at=raw.get("updated_at"),
                        versions=[FunctionVersion.parse(x) for x in raw.get("versions") or []],
                        secrets=[str(x) for x in raw.get("secrets") or []])


@dataclass(frozen=True)
class Log:
    """One run of the function."""

    #: Epoch seconds.
    at: Optional[int] = None
    version: Optional[int] = None
    #: ``whatsapp.message`` or ``connector.tool``.
    event: Optional[str] = None
    #: ``ok``, ``crash``, ``timeout``, ``memory``, ``invalid_response``, ``suspended`` or ``unavailable``.
    outcome: Optional[str] = None
    ms: Optional[int] = None
    #: What the code wrote with ``ctx.log`` (text).
    lines: str = ""

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Log":
        return Log(at=raw.get("at"), version=raw.get("version"), event=raw.get("event"), outcome=raw.get("outcome"),
                   ms=raw.get("ms"), lines=str(raw.get("lines") or ""))


@dataclass(frozen=True)
class Invocation:
    """What ``invoke`` returns: the answer of the code to one event, and what it logged."""

    ok: bool
    #: Same values as ``Log.outcome``.
    outcome: Optional[str] = None
    version: Optional[int] = None
    ms: Optional[int] = None
    #: What ``handle`` returned (``{"actions": […]}`` or ``{"contenu": …}``).
    response: Any = None
    logs: str = ""

    @staticmethod
    def parse(raw: Mapping[str, Any]) -> "Invocation":
        return Invocation(ok=bool(raw.get("ok")), outcome=raw.get("outcome"), version=raw.get("version"),
                          ms=raw.get("ms"), response=raw.get("response"), logs=str(raw.get("logs") or ""))


# ── Errors ───────────────────────────────────────────────────────────────────────────────────

class FunctionsError(Exception):
    """An error returned by Technas, or caught before any call (``status`` is then 0).

    ``code`` is stable: test it, not the message (``invalid_function``, ``not_found``, ``unavailable``,
    ``invalid_request``, ``rate_limited``…). ``invalid_function`` carries ``defects``: what to fix, one
    sentence each. ``invalid_request`` carries ``errors``. ``unavailable``: hosted functions are a pilot and
    this account is not in it yet (or Technas could not be reached: ``status`` is then 0).
    """

    def __init__(self, code: str, message: str, status: int = 0, errors: Optional[List[Dict[str, Any]]] = None,
                 defects: Optional[List[str]] = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.errors = errors or []
        self.defects = defects or []

    @property
    def retryable(self) -> bool:
        return self.code in _RETRYABLE or self.status >= 500

    def __repr__(self) -> str:
        return f"FunctionsError(code={self.code!r}, status={self.status})"


def _result(status: int, text: str, parse_json: Callable[[], Any]) -> Any:
    try:
        data = parse_json() if text else None
    except ValueError:
        data = None
    if status >= 400:
        if isinstance(data, dict) and "code" in data:
            errors = data.get("errors") if isinstance(data.get("errors"), list) else None
            defects = [str(d) for d in data["defects"]] if isinstance(data.get("defects"), list) else None
            raise FunctionsError(str(data["code"]), str(data.get("message", "")), status, errors, defects)
        raise FunctionsError("unavailable" if status >= 500 else "request_refused", f"HTTP {status}", status)
    return data


def _path(name: Any, suffix: str = "") -> str:
    # Refused before any call, as the server would (404): the value never reaches a URL.
    if not isinstance(name, str) or not _NAME_RE.fullmatch(name):
        raise FunctionsError("not_found", "a function name is a lowercase letter, then 1 to 31 lowercase letters, "
                                          "digits or underscores")
    return f"/v1/functions/{name}{suffix}"


# ── The folder you deploy: its manifest, its archive ─────────────────────────────────────────

def _manifest_defects(manifest: Any) -> List[str]:
    if not isinstance(manifest, dict):
        return [f"{MANIFEST} is a JSON object: {{\"nom\": …, \"runtime\": …, \"entree\": …}}"]
    defects: List[str] = []
    nom = manifest.get("nom")
    if not isinstance(nom, str) or not _NAME_RE.fullmatch(nom):
        defects.append("`nom` is required: a lowercase letter, then 1 to 31 lowercase letters, digits or underscores")
    if manifest.get("runtime") not in RUNTIMES:
        defects.append("`runtime` is required: \"python\" or \"node\"")
    entree = manifest.get("entree")
    if not isinstance(entree, str) or not entree.strip():
        defects.append("`entree` is required: the file that exports handle(event, ctx), e.g. \"bot.py\" or \"bot.mjs\"")
    elif entree.startswith(("/", "\\")) or ".." in re.split(r"[\\/]", entree):
        defects.append("`entree` is a path inside the folder")
    if "evenements" in manifest:
        events = manifest["evenements"]
        if not isinstance(events, list) or not events or any(e not in EVENTS for e in events):
            defects.append("`evenements` is a list among \"whatsapp.message\" and \"connector.tool\"")
    if "outils" in manifest:
        tools = manifest["outils"]
        if not isinstance(tools, list):
            defects.append("`outils` is a list of {\"nom\", \"description\", \"parametres\"}")
        else:
            for i, tool in enumerate(tools):
                if (not isinstance(tool, dict) or not isinstance(tool.get("nom"), str)
                        or not _NAME_RE.fullmatch(tool["nom"])):
                    defects.append(f"`outils[{i}].nom` is a lowercase letter, then 1 to 31 lowercase letters, digits "
                                   "or underscores")
                    continue
                if not isinstance(tool.get("description"), str) or not tool["description"].strip():
                    defects.append(f"`outils[{i}].description` is required: the AI reads it to know when to call the tool")
                if "parametres" in tool and not isinstance(tool["parametres"], dict):
                    defects.append(f"`outils[{i}].parametres` is a JSON Schema object")
    if "delai_s" in manifest:
        delay = manifest["delai_s"]
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not 0 < delay <= MAX_TIMEOUT_S:
            defects.append(f"`delai_s` is a number of seconds, {MAX_TIMEOUT_S} at most")
    if "memoire_mo" in manifest:
        memory = manifest["memoire_mo"]
        if isinstance(memory, bool) or not isinstance(memory, int) or not 0 < memory <= MAX_MEMORY_MB:
            defects.append(f"`memoire_mo` is a whole number, {MAX_MEMORY_MB} at most")
    if "reseau" in manifest:
        hosts = manifest["reseau"]
        if not isinstance(hosts, list) or any(not isinstance(h, str) or not h.strip() or "/" in h for h in hosts):
            defects.append("`reseau` is a list of host names, e.g. [\"api.example.com\"]")
    if "repli" in manifest and not isinstance(manifest["repli"], str):
        defects.append("`repli` is a sentence: what the person receives when the code fails")
    return defects


def _invalid(defects: List[str]) -> FunctionsError:
    return FunctionsError("invalid_function", "Function refused before any call: " + defects[0], 0, None, defects)


def read_manifest(directory: Union[str, "os.PathLike[str]"]) -> Dict[str, Any]:
    """Read and check ``technas.json`` in this folder. Nothing here calls the network.

    A missing or wrong manifest raises ``FunctionsError`` ``invalid_function`` with its ``defects``.
    """
    root = Path(directory)
    if not root.is_dir():
        raise _invalid([f"{root} is not a folder"])
    path = root / MANIFEST
    if not path.is_file():
        raise _invalid([f"{MANIFEST} is missing in {root}: run `technas init` to create it"])
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _invalid([f"{MANIFEST} is not valid JSON"]) from None
    defects = _manifest_defects(manifest)
    if not defects and not (root / manifest["entree"]).is_file():
        defects.append(f"`entree`: {manifest['entree']} is not in the folder")
    if not defects and _excluded(manifest["entree"]):
        defects.append(f"`entree`: {manifest['entree']} is in a place the archive leaves out")
    if defects:
        raise _invalid(defects)
    return manifest


def _excluded(relative: str) -> bool:
    parts = relative.split("/")
    if any(p in _EXCLUDED_DIRS or fnmatch.fnmatchcase(p, ".env*") for p in parts[:-1]):
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pattern) for pattern in _EXCLUDED_FILES)


def _files(root: Path) -> List[Tuple[str, Path]]:
    found: List[Tuple[str, Path]] = []
    for current, dirs, files in os.walk(root):
        here = Path(current)
        # Pruned in place: an excluded folder is never walked. Links are left out (they may point outside).
        dirs[:] = sorted(d for d in dirs if d not in _EXCLUDED_DIRS and not fnmatch.fnmatchcase(d, ".env*")
                         and not (here / d).is_symlink())
        for name in sorted(files):
            path = here / name
            relative = path.relative_to(root).as_posix()
            if path.is_symlink() or not path.is_file() or _excluded(relative):
                continue
            found.append((relative, path))
    return sorted(found)


def pack(directory: Union[str, "os.PathLike[str]"]) -> bytes:
    """The zip archive ``deploy`` sends: the folder without ``.git``, ``__pycache__``, ``.venv``, ``venv``,
    ``.env*``, ``*.pyc`` and ``.DS_Store``. ``node_modules`` is kept: dependencies leave with the code.

    The same folder always gives the same bytes. More than 200 files or more than 1 MB raises
    ``FunctionsError`` ``invalid_function`` before any call.
    """
    root = Path(directory)
    files = _files(root)
    if len(files) > MAX_FILES:
        raise _invalid([f"the folder has {len(files)} files, {MAX_FILES} at most (node_modules included)"])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative, path in files:
            info = zipfile.ZipInfo(relative, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
    data = buffer.getvalue()
    if len(data) > MAX_ARCHIVE_BYTES:
        raise _invalid([f"the archive weighs {len(data)} bytes, {MAX_ARCHIVE_BYTES} at most (1 MB): remove what the "
                        "code does not need"])
    return data


def message_event(text: str, sender: str = "22890000000", name: str = "Test") -> Dict[str, Any]:
    """A ``whatsapp.message`` event to give to ``invoke``, as your code receives it from a real person."""
    return {"type": "whatsapp.message", "text": text, "from": sender, "name": name}


@dataclass(frozen=True)
class _Call(Generic[T]):
    method: str
    path: str
    parse: Callable[[Any], T]
    body: Optional[Dict[str, Any]] = None
    timeout: Optional[float] = None


# ── The resources ────────────────────────────────────────────────────────────────────────────

class _Secrets:
    """What your code reads in ``ctx.secrets``. Values go in, never out: only the names are listed."""

    def __init__(self, send: Callable[[_Call[Any]], Any]) -> None:
        self._send = send

    def put(self, name: str, values: Mapping[str, Optional[str]]) -> List[str]:
        """Set secrets (``{"CLE_API": "…"}``) or remove them (``{"ANCIENNE": None}``). Returns the names now set.

        20 secrets of 4 KB at most. Read the values from your environment: never write them in code.
        """
        path = _path(name, "/secrets")
        if not isinstance(values, Mapping) or not values:
            raise FunctionsError("invalid_request", "values is an object, e.g. {\"CLE_API\": \"…\"} (None removes one)")
        for key, value in values.items():
            # Never quote a value: it would end up in logs.
            if not isinstance(key, str) or not key.strip():
                raise FunctionsError("invalid_request", "a secret name is a string, e.g. CLE_API")
            if value is not None and not isinstance(value, str):
                raise FunctionsError("invalid_request", f"the value of {key} is a string, or None to remove it")
        return self._send(_Call("PUT", path, lambda raw: [str(x) for x in raw.get("secrets") or []],
                                {"values": dict(values)}))


class Functions:
    """Your hosted functions. Created by ``Technas().functions``, or on its own with the same options."""

    def __init__(self, secret: Optional[str] = None, *, base_url: str = DEFAULT_BASE_URL, timeout: float = 30.0,
                 http_client: Optional[httpx.Client] = None) -> None:
        # The secret is read at the first call: importing without environment variables breaks nothing.
        self.__raw = secret
        self.__api_key: Optional[str] = None
        self.__mode: Optional[str] = None
        self._base_url = base_url.rstrip("/")
        self._http = http_client or httpx.Client(timeout=timeout)
        self._owns_http = http_client is None
        self.secrets = _Secrets(self._send)

    def __repr__(self) -> str:
        return f"Functions(base_url={self._base_url!r})"

    def _key(self) -> str:
        if self.__api_key is None:
            raw = self.__raw
            if raw is None:
                raw = next((os.environ[name] for name in SECRET_ENVS if os.environ.get(name)), None)
            match = _SECRET_RE.match(raw or "")
            if not match:
                # Never quote the value received: it would end up in logs.
                raise FunctionsError("invalid_secret", f"Technas secret missing or malformed. Check the {SECRET_ENVS[0]} variable.")
            self.__mode, self.__api_key = match.group(1), match.group(2)
        return self.__api_key

    @property
    def test_mode(self) -> bool:
        """True with a ``tps_test_`` secret."""
        self._key()
        return self.__mode == "test"

    def _send(self, call: _Call[T]) -> T:
        headers = {"Authorization": f"Bearer {self._key()}", "User-Agent": _USER_AGENT}
        options: Dict[str, Any] = {}
        if call.body is not None:
            headers["Content-Type"] = "application/json"
        if call.timeout is not None:
            options["timeout"] = call.timeout
        try:
            response = self._http.request(call.method, self._base_url + call.path, json=call.body, headers=headers,
                                          **options)
        except httpx.HTTPError as exc:
            raise FunctionsError("unavailable", "Technas could not be reached") from exc
        return call.parse(_result(response.status_code, response.text, response.json))

    def deploy(self, directory: Union[str, "os.PathLike[str]"] = ".") -> Function:
        """Put the code of this folder in service, as a new version of the function named in ``technas.json``.

        The manifest and the limits (1 MB, 200 files) are checked first: a wrong folder raises
        ``FunctionsError`` ``invalid_function`` with ``defects`` and nothing is sent. The call can take up
        to a minute. The previous versions stay (10 kept): ``rollback`` brings one back.
        """
        manifest = read_manifest(directory)
        archive = base64.b64encode(pack(directory)).decode("ascii")
        return self._send(_Call("PUT", _path(manifest["nom"]), Function.parse,
                                {"manifest": manifest, "archive": archive}, DEPLOY_TIMEOUT))

    def list(self) -> List[Function]:
        """Your functions (5 at most per account)."""
        return self._send(_Call("GET", "/v1/functions",
                                lambda raw: [Function.parse(x) for x in raw.get("functions") or []]))

    def get(self, name: str) -> Function:
        """One function: the version in service, the versions kept, the names of its secrets."""
        return self._send(_Call("GET", _path(name), Function.parse))

    def rollback(self, name: str, version: Optional[int] = None) -> Function:
        """Put an earlier version back in service. Without ``version``: the previous one."""
        path = _path(name, "/rollback")
        body: Dict[str, Any] = {}
        if version is not None:
            if isinstance(version, bool) or not isinstance(version, int) or version < 1:
                raise FunctionsError("invalid_request", "version is a whole number, as listed in Function.versions")
            body["version"] = version
        return self._send(_Call("POST", path, Function.parse, body))

    def remove(self, name: str) -> bool:
        """Delete the function, its versions and its secrets. A flow that still names it sends its fallback."""
        return self._send(_Call("DELETE", _path(name), lambda raw: bool((raw or {}).get("removed"))))

    def logs(self, name: str, limit: int = 20) -> List[Log]:
        """The last runs, most recent first: outcome, duration, and what the code logged."""
        path = _path(name, "/logs")
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise FunctionsError("invalid_request", "limit is a whole number, 1 or more")
        return self._send(_Call("GET", f"{path}?limit={limit}", lambda raw: [Log.parse(x) for x in raw.get("logs") or []]))

    def invoke(self, name: str, event: Mapping[str, Any]) -> Invocation:
        """Run the function once with this event, as WhatsApp would, and read its answer. Sends nothing to anyone.

        ``event``: ``{"type": "whatsapp.message", "text": …, "from": …, "name": …}`` (see ``message_event``)
        or ``{"type": "connector.tool", "outil": …, "arguments": {…}, "from": …}``. A code that crashes does
        not raise: read ``ok`` and ``outcome``.
        """
        path = _path(name, "/invoke")
        if not isinstance(event, Mapping) or not isinstance(event.get("type"), str):
            raise FunctionsError("invalid_request", "event is a JSON object with a `type`, e.g. "
                                                    "{\"type\": \"whatsapp.message\", \"text\": \"42\"}")
        return self._send(_Call("POST", path, Invocation.parse, {"event": dict(event)}))

    def close(self) -> None:
        if self._owns_http:
            self._http.close()

    def __enter__(self) -> "Functions":
        return self

    def __exit__(self, *_: Any) -> None:
        self.close()
