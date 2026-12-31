"""0.13.0: the keys a caller types during a call. ``@bot.on_call_keys`` receives a ``CallKeys`` (``.keys`` without the
``#`` that ended the entry, ``.end`` a ``KeysEnd``, ``.digits``) and returns the same ``Say`` as ``@bot.on_call_speech``.
The voice of an AI call carries the same 8 tools as writing. No test here places a call, calls a model or reaches a
real network: the service is a stand-in."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

import pytest

import technas
from technas import _guide, _templates, mcp
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, CallKeys, Calls, KeysEnd, Say
from technas.functions import FunctionsError, call_keys_event, run_local
from tests.test_cli_calls import NAME, _call, _run

KEYS_BOT = '''from technas.bot import Bot, CallKeys, CallTurn, Context, KeysEnd, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Je vous écoute.")


@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:
    ctx.log("keys", len(entry.keys), entry.end)
    if entry.keys == "0":
        return Say("Je préviens l'équipe.").handoff()
    if entry.end is not KeysEnd.TERMINATOR:
        return Say(f"Fini par {entry.end.value}, {entry.digits or 'rien'}.")
    return Say(f"Commande {entry.digits}.").text(f"Suivi de la commande {entry.digits}")


handle = bot.handle
'''


def _folder(tmp_path: Path, source: str = KEYS_BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def _speaking_bot(**options: Any) -> Bot:
    bot = Bot("accueil", **options)
    if options.get("calls") is not Calls.AI:
        bot.on_call_speech(lambda turn: "Je vous écoute.")
    return bot


# ── The names and the object ─────────────────────────────────────────────────────────────────

def test_the_new_names_and_the_limits():
    assert [(member.name, member.value) for member in KeysEnd] == [("TERMINATOR", "terminator"), ("TIMEOUT", "timeout"),
                                                                    ("MAX", "max")]
    assert (bot_module.MAX_KEYS, bot_module.KEYS_TIMEOUT) == (32, 3)
    assert {"CallKeys", "KeysEnd", "MAX_KEYS", "KEYS_TIMEOUT"} <= set(bot_module.__all__)
    assert module.CALL_EVENTS == ("call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone", "call.interrupted", "call.stream_state", "call.end") and "call.keys" in module.EVENTS
    assert "call_keys_event" in module.__all__ and tuple(map(int, technas.__version__.split("."))) >= (0, 34, 0)


def test_a_call_keys_event_becomes_an_object():
    entry = CallKeys.from_event({"type": "call.keys", "call": "3f9a1c0b7e", "keys": "12*34", "end": "terminator", "turn": 3,
                                 "elapsed": 42, "from": "22890000001", "country": "TG", "language": "fr"})
    assert (entry.keys, entry.end, entry.digits, entry.id, entry.turn, entry.elapsed, entry.sender, entry.country) == (
        "12*34", KeysEnd.TERMINATOR, "1234", "3f9a1c0b7e", 3, 42, "22890000001", "TG")
    assert entry.end is KeysEnd.TERMINATOR and entry.end == "terminator"
    assert CallKeys.from_event({"keys": "1", "end": "max"}).end is KeysEnd.MAX
    # A voice of before does not say how the entry ended: it ended after a silence.
    assert CallKeys.from_event({"keys": "1"}).end is KeysEnd.TIMEOUT
    assert CallKeys.from_event({"end": "terminator"}).keys == "" == CallKeys.from_event({"keys": None}).digits
    assert CallKeys.from_event({"keys": "1", "end": "later"}).end == "later"        # a new end is kept as its text


# ── The bot ──────────────────────────────────────────────────────────────────────────────────

def test_the_handler_answers_with_a_say_as_the_speech_handler_does():
    bot = _speaking_bot()

    @bot.on_call_keys
    def keys_typed(entry: CallKeys) -> Say:
        if entry.keys == "9":
            return Say("Au revoir.").hangup()
        return Say(f"Commande {entry.digits}.").text("Le suivi :")

    wire = bot.handle({"type": "call.keys", "call": "c", "keys": "42", "end": "terminator", "turn": 2, "elapsed": 10})
    assert wire == {"dire": "Commande 42.", "actions": [{"type": "texte", "texte": "Le suivi :"}]}
    assert bot.handle({"type": "call.keys", "keys": "9", "end": "timeout"}) == {"dire": "Au revoir.", "fin": "raccrocher"}
    assert bot.manifest()["evenements"] == ["call.speech", "call.keys"]
    spoken = bot.test_call_keys("42")
    assert spoken.say.sentence == "Commande 42." and spoken.wire == wire and spoken.logs == ()   # the SDK logs nothing


def test_the_local_try_takes_the_keys_and_how_the_entry_ended():
    seen: List[CallKeys] = []
    bot = _speaking_bot()
    bot.on_call_keys(lambda entry: seen.append(entry) or "Oui.")
    bot.test_call_keys("1")
    bot.test_call_keys("", end=KeysEnd.TIMEOUT, turn=4, elapsed=50, call="c1")
    bot.test_call_keys("1" * 32, end="max")
    assert [(e.keys, e.end, e.turn, e.elapsed, e.id, e.language) for e in seen] == [
        ("1", KeysEnd.TERMINATOR, 1, 0, "essai", "fr"), ("", KeysEnd.TIMEOUT, 4, 50, "c1", "fr"),
        ("1" * 32, KeysEnd.MAX, 1, 0, "essai", "fr")]
    for wrong, said in (("12#", "without the # that ends the entry"), ("1a", "among 0-9 and *"), (12, "among 0-9 and *"),
                        ("1" * 33, "33 keys: an entry holds 32 at most")):
        with pytest.raises(BotError) as caught:
            bot.test_call_keys(wrong)
        assert said in str(caught.value)
    with pytest.raises(BotError) as caught:
        bot.test_call_keys("1", end="hash")
    assert str(caught.value) == "end='hash': an entry ends with KeysEnd.TERMINATOR (#), KeysEnd.TIMEOUT or KeysEnd.MAX."


def test_in_code_mode_the_keys_need_the_speech_handler():
    bot = Bot("accueil")
    bot.on_call_keys(lambda entry: "Oui.")
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'accueil' has @bot.on_call_keys and no @bot.on_call_speech: nobody would answer "
                                 "the caller. Add @bot.on_call_speech above a function that returns a Say.")
    with pytest.raises(BotError) as caught:
        bot.on_call_keys(lambda entry: "Encore.")
    assert "A bot has ONE @bot.on_call_keys" in str(caught.value)


def test_with_our_ai_the_keys_stay_with_your_code():
    bot = Bot("accueil", calls=Calls.AI, timeout=5)
    bot.instructions("Vouvoie toujours.")
    bot.on_call_keys(lambda entry: Say(f"Code {len(entry.keys)} chiffres reçu."))
    manifest = bot.manifest()
    assert manifest["appels"] == {"mode": "ia"} and manifest["evenements"] == ["call.keys"]
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []
    assert bot.test_call_keys("1234").say.sentence == "Code 4 chiffres reçu."
    assert bot.calls is Calls.AI


def test_a_slow_bot_cannot_answer_the_keys():
    with pytest.raises(BotError) as caught:
        Bot("accueil", timeout=10).on_call_keys(lambda entry: "Oui.")
    assert "timeout=10 and @bot.on_call_keys" in str(caught.value)


def test_a_bot_without_the_handler_says_what_to_add():
    bot = _speaking_bot()
    with pytest.raises(BotError) as caught:
        bot.handle({"type": "call.keys", "keys": "1"})
    assert str(caught.value) == "The bot 'accueil' received call.keys and has no @bot.on_call_keys: add one."


# ── The voice of an AI call carries the same tools as writing ─────────────────────────────────

def test_an_ai_call_takes_the_eight_tools_of_writing():
    bot = Bot("accueil", calls=Calls.AI, timeout=5)
    for i in range(8):
        def function(numero: str) -> dict:
            "L'état d'une commande, par son numéro."
            return {"numero": numero}
        function.__name__ = f"outil_{i}"
        bot.tool(function)
    assert len(bot.manifest()["outils"]) == 8 == bot_module.MAX_CALL_TOOLS == module.MAX_CALL_TOOLS
    assert module._manifest_defects({**bot.manifest(), "entree": "bot.py"}) == []
    assert "MAX_CALL_TOOLS" in bot_module.__all__                          # the name stays for whoever imports it


# ── The wire, run_local, the manifest written by hand ─────────────────────────────────────────

def test_the_event_builder_writes_the_wire_and_refuses_what_a_keypad_cannot_send():
    assert call_keys_event("12") == {"type": "call.keys", "keys": "12", "end": "terminator", "from": "22890000000", "turn": 1,
                                     "elapsed": 0, "channel": "whatsapp"}
    assert call_keys_event("", "228", end=KeysEnd.TIMEOUT, turn=2, elapsed=9, state={"a": 1}) == {
        "type": "call.keys", "keys": "", "end": "timeout", "from": "228", "turn": 2, "elapsed": 9, "channel": "whatsapp", "state": {"a": 1}}
    for keys, end in (("12#", "terminator"), ("1" * 33, "terminator"), ("1", "hash"), (None, "max")):
        with pytest.raises(FunctionsError) as caught:
            call_keys_event(keys, end=end)
        assert caught.value.code == "invalid_request"


def test_run_local_completes_the_event_as_the_server_does(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, {"type": "call.keys", "keys": "42"})
    assert run.ok and run.response == {"dire": "Commande 42.", "actions": [{"type": "texte", "texte": "Suivi de la commande 42"}]}
    assert run_local(root, {"type": "call.keys"}).response["dire"] == "Commande ."      # keys "", end terminator: a # alone
    assert run_local(root, call_keys_event("", end="timeout")).response == {"dire": "Fini par timeout, rien."}


def test_a_manifest_with_the_keys_is_checked_like_the_hub_checks_it():
    base = {"nom": "accueil", "runtime": "python", "entree": "bot.py", "outils": []}
    assert module._manifest_defects({**base, "evenements": ["call.speech", "call.keys"]}) == []
    assert module._manifest_defects({**base, "evenements": ["call.keys"]}) == [
        "`evenements` lists \"call.keys\" without \"call.speech\": nobody would answer what the caller says. Add "
        "@bot.on_call_speech above a function that returns a Say, or write calls=Calls.AI (our AI answers, your code "
        "answers the keys)"]
    assert module._manifest_defects({**base, "evenements": ["call.keys"], "consignes": "Vouvoie.",
                                     "appels": {"mode": "ia"}}) == []


# ── The command ──────────────────────────────────────────────────────────────────────────────

def _lines(out: str) -> List[str]:
    return [line.rstrip() for line in out.splitlines()]


def test_run_plays_the_keys_and_draws_them(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--call-keys", "42"])
    assert (code, err, seen) == (0, "", [])
    assert _lines(out)[:3] == ["Caller › keys 42 #", "Bot (voice) › Commande 42.", "Bot › Suivi de la commande 42"]
    code, out, _, _ = _run(["run", str(root), "--call-keys", "4", "--keys-end", "timeout"])
    assert code == 0 and _lines(out)[:2] == ["Caller › keys 4 (then 3 s without a key)", "Bot (voice) › Fini par timeout, 4."]
    code, out, _, _ = _run(["run", str(root), "--call-keys", "", "--keys-end", "max"])
    assert code == 0 and _lines(out)[:2] == ["Caller › keys  (32 keys, the most)", "Bot (voice) › Fini par max, rien."]
    code, out, _, _ = _run(["run", str(root), "--call-keys", "0"])
    assert code == 0 and "handed over to a person of your team" in out
    played = json.loads(_run(["run", str(root), "--call-keys", "42", "--json"])[1])
    assert played["response"]["dire"] == "Commande 42." and played["logs"].strip() == "keys 2 terminator"


@pytest.mark.parametrize("argv, said", [
    (["--call-keys", "12#"], "--call-keys: keys are among 0-9 and *, 32 at most, without the # that ends the entry"),
    (["--call-keys", "1", "--keys-end", "hash"], "invalid choice: 'hash'"),
    (["--message", "42", "--keys-end", "timeout"], "--keys-end goes with --call-keys"),
    (["--call-keys", "1", "--call-speech", "Allô"], "say what to play"),
])
def test_run_refuses_a_wrong_entry(tmp_path, argv, said):
    code, _, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert code == 2 and seen == [] and said in err, err


def test_check_says_who_answers_the_keys(tmp_path):
    code, out, _, _ = _run(["check", str(_folder(tmp_path))])
    assert code == 0
    assert "your code answers each turn (on_call_speech) and the keys pressed (on_call_keys)" in out
    (tmp_path / "x").mkdir()
    without = _folder(tmp_path / "x", KEYS_BOT.replace("@bot.on_call_keys\n", ""))
    out = _run(["check", str(without)])[1]
    assert "your code answers each turn (on_call_speech)\n" in out and "on_call_keys" not in out


def test_invoke_sends_the_keys_to_the_version_in_service():
    code, out, _, seen = _run(["invoke", NAME, "--call-keys", "1234", "--keys-end", "timeout", "--sender", "22891111111"])
    assert code == 0 and seen[0].url.path == f"/v1/functions/{NAME}/invoke"
    assert json.loads(seen[0].content)["event"] == {"type": "call.keys", "keys": "1234", "end": "timeout",
                                                    "from": "22891111111", "turn": 1, "elapsed": 0, "channel": "whatsapp"}
    assert _lines(out)[0] == "Caller › keys 1234 (then 3 s without a key)"


def test_the_help_and_the_mcp_server_know_the_keys(tmp_path):
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        assert "--call-keys KEYS" in helped and "--keys-end {terminator,timeout,max}" in helped, command
        assert f"technas {command} my_bot --call-keys 1234" in helped, command
    tools = {tool.name: tool for tool in mcp.TOOLS}
    for name in ("technas_run", "technas_invoke"):
        assert {"call_keys", "keys_end"} <= set(tools[name].properties) and "`call_keys`" in tools[name].description
    text, failed = _call("technas_run", {"directory": str(_folder(tmp_path)), "call_keys": "7", "keys_end": "timeout"})
    assert not failed and json.loads(text)["response"] == {"dire": "Fini par timeout, 7."}


# ── The guide, the model, the docs ───────────────────────────────────────────────────────────

def test_the_guide_tells_the_keys_and_the_ai_call_as_it_now_is():
    handlers = {handler["decorator"]: handler for handler in _guide.CALLS["handlers"]}
    assert handlers["@bot.on_call_keys"]["receives"] == "a CallKeys"
    assert "without the # that ended the entry" in handlers["@bot.on_call_keys"]["note"]
    assert "Never log entry.keys" in handlers["@bot.on_call_keys"]["note"]
    assert "bot.test_call_keys(\"1234\")" in _guide.CALLS["try"] and "technas run my_bot --call-keys 1234" in _guide.CALLS["try"]
    compile(_guide.EXAMPLE_CALLS, "guide", "exec")
    assert "@bot.on_call_keys" in _guide.EXAMPLE_CALLS
    events = {event["event"]["type"]: event for event in _guide.WIRE["events"]}
    assert events["call.keys"]["event"]["keys"] == "1234" and "call.keys" in _guide.WIRE["manifest"]["evenements"]
    limits = {limit["name"]: limit for limit in _guide.limits()}
    assert limits["call_keys"]["value"] == 32 and limits["call_tools"]["value"] == 8
    assert "5 tools" not in json.dumps(_guide.CALLS) and "call.text is empty" not in json.dumps(_guide.CALLS)


def test_the_complete_model_shows_a_keypad_and_two_media_cases():
    model = _templates.PYTHON_MORE
    for shown in ("@bot.on_call_keys", "def keys_typed(entry: CallKeys, ctx: Context) -> Say:", "KeysEnd.TERMINATOR",
                  "entry.digits", "ou votre numéro de commande, puis dièse", "technas run . --call-keys 42",
                  "ctx.technas.speech.transcribe(", "keep_receipt(", "Reçu enregistré"):
        assert shown in model, shown
    assert 'ctx.log("call", entry.id, "keys:", len(entry.keys)' in model and "entry.keys)" not in model.replace("len(entry.keys)", "")
    tests = _templates.PYTHON_TEST
    for shown in ("bot.test_call_keys(", "KeysEnd.TIMEOUT", "transcribe=", "code.keep_receipt ="):
        assert shown in tests, shown


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_the_keys(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("@bot.on_call_keys", "CallKeys", "KeysEnd.TIMEOUT", "bot.test_call_keys(", "--call-keys", "transcribe(",
                 f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    for gone in ("—", "AWS", "Lambda", "Amazon", "5 tools", "5 outils", "call.text` is empty", "`call.text` est vide",
                 "`call.text` vide"):
        assert gone not in text, f"{name}: {gone}"
