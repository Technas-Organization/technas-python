"""The capabilities of the two Technas SDK (``tests/capabilities.json``): what each one offers, one by one.

The same file, byte for byte, is in technas-node (``test/capabilities.json``). A capability is ``present``,
``planned`` (not yet in that SDK) or ``none`` (no meaning there). This test goes red when a capability written
``present`` for python is not exported, and when the bot, the context, a client or the command gains something the
file does not name: adding to one SDK means writing the line, and deciding what the other SDK does. No network."""
from __future__ import annotations

import hashlib
import importlib
import json
import re
from pathlib import Path
from typing import Any, Iterator, List, Set

import pytest

from technas import Technas
from technas.bot import Bot, Context
from technas.cli import main

FILE = Path(__file__).resolve().parent / "capabilities.json"
RAW = FILE.read_bytes()
CAPABILITIES = json.loads(RAW.decode("utf-8"))["capabilities"]
#: The same file in technas-node. A capability added or caught up changes the two files, and this.
<<<<<<< HEAD
CONTRACT_SHA256 = "0ceeba9f1bb29d636625741c46ca909422858416f5d4fc4437c6c5581ab4fafe"
=======
CONTRACT_SHA256 = "65994805239112e0d696248a806cbf8fadaf4c21f6c59bacb61244b68f4f2f82"
>>>>>>> 037e201 (0.66.0: test a version before production (tracks, promote, ctx.track))
SECRET = "tps_test_pk_x.whsec_y"
STATES = ("present", "planned", "none")
#: The products whose methods must each be named. ``accounts`` and ``pay.client`` belong to the thin packages.
PRODUCTS = ("pay", "whatsapp", "functions", "llm", "speech", "images", "identity")
MISSING = object()


def _help() -> str:
    import contextlib
    import io
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main(["--help"])
    return out.getvalue().split("\nExamples", 1)[0]


def _commands(text: str) -> Set[str]:
    return set(re.findall(r"^  ([a-z]+)(?: |$)", text, flags=re.M))


def _reach(start: Any, path: str) -> Any:
    found = start
    for name in path.split("."):
        found = getattr(found, name, MISSING)
        if found is MISSING:
            return MISSING
    return found


def _missing(where: str, client: Technas, commands: Set[str]) -> bool:
    kind, _, path = where.partition(":")
    if kind == "cli":
        return path not in commands
    if kind == "client":
        return _reach(client, path) is MISSING
    try:
        module = importlib.import_module(kind)
    except ImportError:
        return True
    return _reach(module, path) is MISSING


def _leaves(found: Any, prefix: str, depth: int = 0) -> Iterator[str]:
    for name in sorted(n for n in dir(found) if not n.startswith("_")):
        value = getattr(found, name)
        if callable(value) or isinstance(value, (str, int, float, bool, type(None))) or depth:
            yield f"{prefix}.{name}"
        elif f"{prefix}.{name}" != "pay.client":
            yield from _leaves(value, f"{prefix}.{name}", depth + 1)


def _named() -> Set[str]:
    return {where for capability in CAPABILITIES if capability["python"]["state"] == "present"
            for where in capability["python"]["where"]}


def test_the_file_is_the_one_of_technas_node() -> None:
    assert hashlib.sha256(RAW).hexdigest() == CONTRACT_SHA256, (
        "tests/capabilities.json changed: copy it to technas-node (test/capabilities.json) and write the new SHA-256 "
        "in the two tests.")


def test_each_capability_says_where_it_stands_in_the_two_sdk() -> None:
    ids = [capability["id"] for capability in CAPABILITIES]
    assert len(ids) == len(set(ids))
    for capability in CAPABILITIES:
        assert capability["what"].strip(), capability["id"]
        for sdk in ("python", "node"):
            side = capability[sdk]
            assert side["state"] in STATES, capability["id"]
            assert bool(side.get("where")) == (side["state"] == "present"), f"{capability['id']} ({sdk})"
        assert "present" in (capability["python"]["state"], capability["node"]["state"]), capability["id"]


def test_what_is_written_present_is_exported() -> None:
    client, commands = Technas(SECRET), _commands(_help())
    absent: List[str] = [f"{capability['id']}: {where}" for capability in CAPABILITIES
                         if capability["python"]["state"] == "present"
                         for where in capability["python"]["where"] if _missing(where, client, commands)]
    assert absent == [], "written present for python in tests/capabilities.json, but not exported: " + ", ".join(absent)


def test_nothing_public_is_left_out_of_the_file() -> None:
    named, client = _named(), Technas(SECRET)
    public = [f"technas.bot:{cls.__name__}.{name}" for cls in (Bot, Context) for name in dir(cls) if not name.startswith("_")]
    public += [f"client:{leaf}" for product in PRODUCTS for leaf in _leaves(getattr(client, product), product)]
    public += [f"cli:{command}" for command in sorted(_commands(_help()))]
    unnamed = [where for where in public if where not in named]
    assert unnamed == [], ("not named in tests/capabilities.json: " + ", ".join(unnamed) + ". Add each to a capability "
                           "(present for python; for node: present, planned or none), in the two repositories.")


def test_the_guard_sees_what_is_missing() -> None:
    client, commands = Technas(SECRET), _commands(_help())
    assert len(commands) >= 15 and "deploy" in commands
    assert not _missing("technas.bot:Bot.on_message", client, commands)
    for where in ("technas.bot:Bot.on_nothing", "technas.nothing:Bot", "client:functions.nothing", "client:nothing.deploy",
                  "cli:nothing"):
        assert _missing(where, client, commands), where


@pytest.mark.parametrize("sdk", ["python", "node"])
def test_each_sdk_has_capabilities(sdk: str) -> None:
    assert sum(1 for capability in CAPABILITIES if capability[sdk]["state"] == "present") >= 50
