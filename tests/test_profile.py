"""0.18.0: what a bot keeps of one person, ``ctx.profile``.

Technas sends ``profile`` with every event that has a person (``{}`` when nothing is kept, ``null`` without a person);
the code changes ``ctx.profile`` in place; the SDK answers ``profil`` only when it changed (``None`` once cleared). 4,096
bytes of JSON at most, ``ProfileError`` beyond, with the size and the limit. Read and deleted by number:
``t.functions.profiles``, ``technas profile``. A test on this machine takes ``profile=`` and its result has ``.profile``;
``technas run --profile`` keeps it in ``.technas/profile.json``. No test reaches a real network."""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, List

import httpx
import pytest

import technas
from technas.bot import MAX_PROFILE_BYTES, Bot, Context, Message, ProfileError, Reply
from technas.cli import main
from technas.functions import Functions, FunctionsError, message_event, run_local, tool_event

ROOT = Path(__file__).resolve().parents[1]
SECRET = "tps_test_pk_x.whsec_y"

PROFILE_BOT = '''from technas.bot import Bot, Context, Message, Reply

bot = Bot("anglais")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.text == "oublie":
        ctx.profile.clear()
    elif message.text:
        ctx.profile["niveau"] = message.text
    return Reply.text(ctx.profile.get("niveau", "aucun"))


handle = bot.handle
'''


def _bot() -> Bot:
    bot = Bot("anglais")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if message.text == "oublie":
            ctx.profile.clear()
        elif message.text == "gros":
            ctx.profile["x"] = "a" * MAX_PROFILE_BYTES
        elif message.text == "objet":
            ctx.profile["quand"] = object()
        elif message.text:
            ctx.profile["niveau"] = message.text
        return Reply.text(ctx.profile.get("niveau", "aucun"))

    @bot.tool
    def niveau(ctx: Context) -> str:
        """Le niveau de la personne."""
        return str(ctx.profile.get("niveau"))

    return bot


# ── The wire ──────────────────────────────────────────────────────────────────────────────────

def test_profil_is_sent_only_when_it_changed_and_none_once_cleared():
    bot = _bot()
    turn = bot.test_message("B1")
    assert turn.profile == {"niveau": "B1"} and turn.wire["profil"] == {"niveau": "B1"}
    turn = bot.test_message("", profile=turn.profile)                  # read, not changed: nothing sent
    assert list(turn.reply.texts) == ["B1"] and "profil" not in turn.wire and turn.profile == {"niveau": "B1"}
    turn = bot.test_message("B1", profile={"niveau": "B1"})             # same value written again: nothing sent
    assert "profil" not in turn.wire
    turn = bot.test_message("oublie", profile={"niveau": "B1"})
    assert turn.profile == {} and turn.wire["profil"] is None
    assert "profil" not in bot.test_message("oublie").wire              # empty stays empty: nothing to erase


def test_handle_reads_what_technas_sends_and_answers_profil():
    bot = _bot()
    wire = bot.handle({"type": "whatsapp.message", "text": "C1", "from": "22890000000", "profile": {"langue": "en"}})
    assert wire["profil"] == {"langue": "en", "niveau": "C1"}
    # Without a person (no `profile` in the event): nothing is kept, nothing is sent.
    assert "profil" not in bot.handle({"type": "whatsapp.message", "text": "C1", "from": "22890000000"})
    assert bot.handle({"type": "connector.tool", "outil": "niveau", "arguments": {}, "profile": {"niveau": "A2"}}) \
        == {"contenu": "A2"}


def test_more_than_4096_bytes_or_not_json_raises_profile_error_with_the_size_and_the_limit():
    bot = _bot()
    with pytest.raises(ProfileError) as error:
        bot.test_message("gros")
    assert f"{MAX_PROFILE_BYTES + 8:,} bytes" in str(error.value) and f"{MAX_PROFILE_BYTES:,} at most" in str(error.value)
    with pytest.raises(ProfileError, match="must be JSON"):
        bot.test_message("objet")


def test_every_local_test_takes_profile_and_its_result_has_profile():
    bot = _bot()
    bot.on_due(lambda due, ctx: ctx.profile.__setitem__("rappel", True))
    due = bot.test_due(profile={"niveau": "B1"})
    assert due.profile == {"niveau": "B1", "rappel": True} and due.wire["profil"] == {"niveau": "B1", "rappel": True}
    assert bot.test_tool("niveau", profile={"niveau": "A2"}) is not None
    for name in ("test_message", "test_media", "test_due", "test_callback", "test_status", "test_tool", "test_call_start",
                 "test_call_speech", "test_call_keys", "test_call_end", "test_before_reply", "test_tool_call",
                 "test_after_reply", "test_unknown"):
        assert "profile" in getattr(Bot, name).__code__.co_varnames, name


def test_ctx_profile_is_a_dict_and_a_wrong_assignment_says_how():
    ctx = Context.local(profile={"niveau": "B1"})
    assert isinstance(ctx.profile, dict) and ctx.profile.get("langue", "fr") == "fr"
    ctx.profile = {"langue": "en"}
    assert ctx.profile == {"langue": "en"}
    with pytest.raises(ProfileError, match="is a dict"):
        ctx.profile = ["B1"]


# ── On this machine ───────────────────────────────────────────────────────────────────────────

def _folder(tmp_path: Path) -> Path:
    root = tmp_path / "anglais"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(PROFILE_BOT, encoding="utf-8")
    return root


def test_run_local_sends_the_profile_given(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, message_event(""), profile={"niveau": "B2"})
    assert run.response["actions"][0]["texte"] == "B2" and "profil" not in run.response
    assert run_local(root, message_event("")).response["actions"][0]["texte"] == "aucun"
    with pytest.raises(FunctionsError):
        run_local(root, message_event(""), profile=["B2"])


def test_technas_run_keeps_the_profile_per_sender_until_profile_empty(tmp_path):
    root = _folder(tmp_path)

    def run(*more: str) -> str:
        out = io.StringIO()
        assert main(["run", str(root), "--raw", *more], stdout=out, stderr=io.StringIO()) == 0
        return out.getvalue()

    assert "C1" in run("--message", "C1")
    kept = json.loads((root / ".technas" / "profile.json").read_text(encoding="utf-8"))
    assert list(kept.values()) == [{"niveau": "C1"}]
    assert "C1" in run("--message", "")                                       # the next run reads it back
    assert "A1" in run("--message", "", "--profile", '{"niveau": "A1"}')       # --profile replaces it
    assert "aucun" in run("--message", "", "--profile", "{}")                  # '{}' starts over
    err = io.StringIO()
    assert main(["run", str(root), "--message", "", "--profile", "[1]"], stdout=io.StringIO(), stderr=err) == 2
    assert "--profile is a JSON object" in err.getvalue()


# ── Read and deleted by number ────────────────────────────────────────────────────────────────

def _functions(seen: List[httpx.Request], payload: Any) -> Functions:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=payload)
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer)))


def test_the_client_reads_exports_and_deletes_by_the_public_route():
    seen: List[httpx.Request] = []
    assert _functions(seen, {"profile": {"niveau": "B1"}}).profiles.get("anglais", "+228 90 00 00 00") == {"niveau": "B1"}
    assert _functions(seen, {"deleted": True}).profiles.delete("anglais", "22890000000") is True
    assert _functions(seen, {"profiles": {"anglais": {"niveau": "B1"}}}).profiles.export("+22890000000") == {
        "anglais": {"niveau": "B1"}}
    assert _functions(seen, {"deleted": ["anglais"]}).profiles.erase("22890000000") == ["anglais"]
    assert [(r.method, r.url.path) for r in seen] == [
        ("GET", "/v1/functions/anglais/profiles/22890000000"), ("DELETE", "/v1/functions/anglais/profiles/22890000000"),
        ("GET", "/v1/profiles/22890000000"), ("DELETE", "/v1/profiles/22890000000")]


@pytest.mark.parametrize("call", [lambda p: p.get("anglais", "abc"), lambda p: p.export("123"),
                                  lambda p: p.erase("2289000000000000"), lambda p: p.get("Mal nom", "22890000000")])
def test_the_client_refuses_before_sending(call):
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError):
        call(_functions(seen, {}).profiles)
    assert seen == []


def test_technas_profile_get_delete_export_erase():
    seen: List[httpx.Request] = []
    out = io.StringIO()
    assert main(["profile", "get", "anglais", "+22890000000", "--json"], functions=_functions(seen, {"profile": {"n": 1}}),
                stdout=out, stderr=io.StringIO()) == 0
    assert json.loads(out.getvalue()) == {"profile": {"n": 1}}
    out = io.StringIO()
    main(["profile", "erase", "+22890000000"], functions=_functions(seen, {"deleted": ["anglais"]}), stdout=out,
         stderr=io.StringIO())
    assert "anglais" in out.getvalue()
    main(["profile", "export", "22890000000"], functions=_functions(seen, {"profiles": {}}), stdout=io.StringIO(),
         stderr=io.StringIO())
    main(["profile", "delete", "anglais", "22890000000"], functions=_functions(seen, {"deleted": False}),
         stdout=io.StringIO(), stderr=io.StringIO())
    assert [(r.method, r.url.path) for r in seen] == [
        ("GET", "/v1/functions/anglais/profiles/22890000000"), ("DELETE", "/v1/profiles/22890000000"),
        ("GET", "/v1/profiles/22890000000"), ("DELETE", "/v1/functions/anglais/profiles/22890000000")]


# ── Docs ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_0_18_0(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("ctx.profile", "ProfileError", "profile={", "technas profile", "t.functions.profiles", "4 096",
                 f"@v{technas.__version__}"):
        assert said in text or said.replace("4 096", "4,096") in text, f"{name}: {said}"
    assert technas.__version__ == "0.100.0"
