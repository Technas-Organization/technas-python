"""What every test shares: pip never leaves this machine.

``technas deploy`` and ``technas check`` install packages with pip. Here pip only sees a folder of
wheels built on the spot: the packages already installed for the tests (re-zipped as wheels) and a
few written by hand. No test calls a real index.
"""

from __future__ import annotations

import base64
import hashlib
import importlib.metadata
import os
import zipfile
from pathlib import Path
from typing import Dict, Optional

import pytest

#: What the SDK needs at run time, as installed for the tests.
INSTALLED = ("httpx", "httpcore", "h11", "anyio", "certifi", "idna", "typing_extensions", "sniffio", "exceptiongroup")


def build_wheel(folder: Path, name: str, version: str, files: Dict[str, bytes], *, tag: str = "py3-none-any",
                requires: tuple = (), scripts: Optional[Dict[str, bytes]] = None) -> Path:
    """Write a wheel by hand: enough for pip to install it, nothing more."""
    info = f"{name}-{version}.dist-info"
    content = dict(files)
    for script, body in (scripts or {}).items():
        content[f"{name}-{version}.data/scripts/{script}"] = body
    metadata = f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n" + "".join(f"Requires-Dist: {r}\n" for r in requires)
    content[f"{info}/METADATA"] = metadata.encode()
    content[f"{info}/WHEEL"] = f"Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: {tag}\n".encode()
    record = "".join(f"{path},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}\n"
                     for path, data in content.items()) + f"{info}/RECORD,,\n"
    content[f"{info}/RECORD"] = record.encode()
    path = folder / f"{name}-{version}-{tag}.whl"
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for relative, data in content.items():
            archive.writestr(relative, data)
    return path


def _rewheel(folder: Path, distribution: str) -> None:
    """The wheel of a pure package installed here, rebuilt from its files."""
    try:
        found = importlib.metadata.distribution(distribution)
    except importlib.metadata.PackageNotFoundError:
        return
    files: Dict[str, bytes] = {}
    for item in found.files or []:
        relative = item.as_posix()
        if relative.startswith("..") or "__pycache__" in relative or ".dist-info/" in relative:
            continue
        located = Path(str(found.locate_file(item)))
        if located.is_file():
            files[relative] = located.read_bytes()
    requires = tuple(r for r in (found.requires or []) if "extra ==" not in r)
    build_wheel(folder, found.metadata["Name"].replace("-", "_"), found.version, files, requires=requires)


@pytest.fixture(scope="session")
def wheelhouse(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("wheels")
    for distribution in INSTALLED:
        _rewheel(folder, distribution)
    build_wheel(folder, "petitpaquet", "1.0", {"petitpaquet/__init__.py": b"VALEUR = 42\n",
                                               "petitpaquet/donnees.txt": b"x" * 2000},
                scripts={"petit-outil": b"#!python\nprint('outil')\n"})
    build_wheel(folder, "grospaquet", "2.0", {"grospaquet/__init__.py": b"", "grospaquet/poids.bin": os.urandom(300_000)})
    # A package that only has a wheel for another machine: nothing to install on the server.
    build_wheel(folder, "natif", "1.0", {"natif/__init__.py": b""}, tag="cp313-cp313-macosx_11_0_arm64")
    # A package that tries to take the name of the SDK.
    build_wheel(folder, "technas", "9.9", {"technas/__init__.py": b"IMPOSTOR = True\n", "technas/bot.py": b"IMPOSTOR = True\n"})
    return folder


@pytest.fixture(autouse=True)
def pip_stays_here(wheelhouse: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIP_NO_INDEX", "1")
    monkeypatch.setenv("PIP_FIND_LINKS", str(wheelhouse))
    monkeypatch.setenv("PIP_CONFIG_FILE", os.devnull)
    monkeypatch.delenv("PIP_INDEX_URL", raising=False)
    monkeypatch.delenv("PIP_EXTRA_INDEX_URL", raising=False)
    # And the command never looks for a newer version of itself, unless a test simulates the source.
    monkeypatch.setenv("TECHNAS_NO_UPDATE_CHECK", "1")


@pytest.fixture(autouse=True)
def no_login_of_this_machine(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Path:
    """No test reads (or writes) the key that `technas login` keeps for the person who runs the tests."""
    folder = tmp_path_factory.mktemp("technas-home")
    monkeypatch.setenv("TECHNAS_CONFIG_DIR", str(folder))
    return folder
