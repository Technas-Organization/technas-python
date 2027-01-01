"""0.7.0 from the terminal: ``technas run`` and ``technas invoke`` play a voice call and the steps into the Technas AI,
``technas check`` verifies the new rules, ``technas init --more`` shows them, the guide and the MCP server know them.
No test here places a call, calls a model or reaches a real network."""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import _guide, mcp
from technas import bot as bot_module
from technas import functions as module
from technas.cli import main
from technas.functions import (Function, Functions, FunctionsError, after_reply_event, before_reply_event, call_end_event,
                               call_speech_event, call_start_event, check, read_manifest, run_local, tool_call_event,
                               unknown_event)

SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "accueil"
FUNCTION = {"name": NAME, "runtime": "python", "version": 3, "events": ["call.start", "call.speech", "ai.before_reply"],
            "tools": [], "timeout_s": 3, "memory_mb": 128, "fallback": "Un instant.", "updated_at": 1797000000,
            "versions": [], "secrets": [], "instructions": True}
INVOKED = {"ok": True, "outcome": "ok", "version": 3, "ms": 12, "response": {"dire": "Bonjour, je vous écoute."}, "logs": ""}
BOT = '''from typing import Optional

from technas.bot import AiReply, Bot, CallEnd, CallStart, CallTurn, Context, Decision, Message, Reply, Say, ToolCall

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un."{options})
bot.instructions("Vouvoie toujours. Ne parle jamais de la concurrence.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    return Reply.text(f"écrit après {{ctx.state.get('turns', 0)}} tours d'appel")


@bot.on_call_start
def pick_up(call: CallStart, ctx: Context) -> Say:
    return Say(f"Bonjour, vous êtes bien à la boutique. Appel {{call.id}}.")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    ctx.state["turns"] = ctx.state.get("turns", 0) + 1
    ctx.log("heard", turn.text)
    if turn.text == "boom":
        raise RuntimeError("cassé exprès")
    if turn.text == "rien":
        return None
    if "au revoir" in turn.text:
        return Say("Merci, à bientôt.").hangup()
    return Say(f"Tour {{ctx.state['turns']}}.").text("Le suivi :").link("Suivre", button="Ouvrir", url="https://example.com/c/42")


@bot.on_call_end
def after(call: CallEnd, ctx: Context) -> Optional[Reply]:
    turns = ctx.state.pop("turns", 0)
    return None if call.reason == "silence" else Reply.text(f"Merci pour votre appel : {{call.reason}}, {{turns}} tours.")


@bot.before_reply
def before(message: Message, ctx: Context) -> Optional[Reply]:
    return Reply.text(f"Ouvert de 8 h à 18 h, {{message.name}}.") if message.text == "horaires" else None


@bot.on_tool_call
def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:
    if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
        return call.deny(f"Trop élevé pour « {{call.text}} ».")
    if call.arguments.get("express") is True:
        return call.replace(express=False)
    return None


@bot.after_reply
def sign(reply: AiReply, ctx: Context) -> str:
    return f"{{reply.text}} (question : {{reply.question}})"


@bot.on_unknown
def unknown(message: Message, ctx: Context) -> Optional[Reply]:
    return None if message.reason == "off" else Reply.handoff(f"Un conseiller vous écrit ({{message.reason}}).")


handle = bot.handle
'''


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


def _functions(seen: List[httpx.Request], answer: Optional[Callable[[httpx.Request], httpx.Response]] = None) -> Functions:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/invoke"):
            return httpx.Response(200, json=INVOKED)
        return (answer or (lambda _r: httpx.Response(200, json=FUNCTION)))(request)
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _run(argv: List[str]) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(argv, functions=_functions(seen), stdin=Piped(""), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _folder(tmp_path: Path, options: str = "", source: str = BOT) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source.format(options=options), encoding="utf-8")
    return root


def _play(root: Path, *argv: str) -> Dict[str, Any]:
    code, out, err, seen = _run(["run", str(root), *argv, "--json"])
    played = json.loads(out)
    assert (code, err, seen, played["outcome"]) == (0, "", [], "ok"), played["logs"]
    return played


def _call(name: str, arguments: Dict[str, Any], functions: Any = None) -> Tuple[str, bool]:
    stdin = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                    "params": {"name": name, "arguments": arguments}}) + "\n")
    stdout = io.StringIO()
    assert mcp.serve(stdin, stdout, functions=functions) == 0
    result = json.loads(stdout.getvalue())["result"]
    return result["content"][0]["text"], result["isError"]


# ── technas run ──────────────────────────────────────────────────────────────────────────────

def test_run_plays_a_voice_call_and_keeps_one_memory_with_the_written_messages(tmp_path):
    root = _folder(tmp_path)
    assert _play(root, "--call-start")["response"] == {"dire": "Bonjour, vous êtes bien à la boutique. Appel essai."}
    first = _play(root, "--call-speech", "Où est ma commande ?")
    assert first["response"] == {"dire": "Tour 1.", "etat": {"turns": 1}, "actions": [
        {"type": "texte", "texte": "Le suivi :"},
        {"type": "lien", "texte": "Suivre", "bouton": "Ouvrir", "url": "https://example.com/c/42"}]}
    assert "heard Où est ma commande ?" in first["logs"]
    assert _play(root, "--call-speech", "et ensuite ?")["response"]["dire"] == "Tour 2."          # the memory was kept
    # A written message of the same person reads the memory the call left.
    assert _play(root, "--message", "bonjour")["response"]["actions"][0]["texte"] == "écrit après 2 tours d'appel"
    assert _play(root, "--call-speech", "merci, au revoir")["response"] == {"dire": "Merci, à bientôt.", "fin": "raccrocher",
                                                                            "etat": {"turns": 3}}
    ended = _play(root, "--call-end", "--reason", "bot")
    assert ended["response"] == {"actions": [{"type": "texte", "texte": "Merci pour votre appel : bot, 3 tours."}], "etat": None}
    assert not json.loads((root / ".technas" / "state.json").read_text(encoding="utf-8"))       # forgotten
    assert _play(root, "--call-end", "--reason", "silence")["response"] == {}
    assert _play(root, "--call-speech", "x", "--state", '{"turns": 9}')["response"]["dire"] == "Tour 10."
    assert _play(root, "--call-speech", "x", "--sender", "22891111111")["response"]["dire"] == "Tour 1."   # another caller


def test_run_plays_the_four_steps_into_the_ai(tmp_path):
    root = _folder(tmp_path)
    assert _play(root, "--before-reply", "horaires", "--sender-name", "Awa")["response"] == {
        "actions": [{"type": "texte", "texte": "Ouvert de 8 h à 18 h, Awa."}]}
    assert _play(root, "--before-reply", "autre chose")["response"] == {"passer": True}
    # --arg with --tool-call: a number or true is read as such, as the AI would give it.
    refused = _play(root, "--tool-call", "rembourser", "--arg", "montant=150", "--message", "Remboursez-moi")
    assert refused["response"] == {"decision": "refuser", "raison": "Trop élevé pour « Remboursez-moi »."}
    assert _play(root, "--tool-call", "rembourser", "--arg", "montant=50")["response"] == {"decision": "permettre"}
    assert _play(root, "--tool-call", "livrer", "--arg", "ville=Lomé", "--arg", "express=true")["response"] == {
        "decision": "modifier", "arguments": {"ville": "Lomé", "express": False}}
    assert _play(root, "--tool-call", "agenda__creer")["response"] == {"decision": "permettre"}
    signed = _play(root, "--after-reply", "Elle part demain.", "--message", "Où est ma commande ?")
    assert signed["response"] == {"actions": [{"type": "texte", "texte": "Elle part demain. (question : Où est ma commande ?)"}]}
    assert _play(root, "--unknown", "Vous livrez sur Mars ?")["response"] == {
        "actions": [{"type": "humain", "texte": "Un conseiller vous écrit (unknown)."}]}
    assert _play(root, "--unknown", "x", "--reason", "no_credits")["response"]["actions"][0]["texte"].endswith("(no_credits).")
    assert _play(root, "--unknown", "x", "--reason", "off")["response"] == {"passer": True}


def _shown(root: Path, *argv: str) -> List[str]:
    """What `technas run` prints for a person, without the duration of the status line."""
    code, out, err, seen = _run(["run", str(root), *argv])
    assert (code, err, seen) == (0, "", []), out + err
    lines = out.splitlines()
    status = next(index for index, line in enumerate(lines) if line.startswith("ok · local · "))
    assert lines[status].endswith(" ms")
    return lines[:status] + ["ok · local"] + lines[status + 1:]


def test_run_draws_a_voice_call_as_a_conversation(tmp_path):
    root = _folder(tmp_path)
    kept = f"memory kept in {root / '.technas' / 'state.json'} for the next run (start over: --state '{{}}')"
    # The bot speaks first: nobody is shown before it.
    assert _shown(root, "--call-start") == ["Bot (voice) › Bonjour, vous êtes bien à la boutique. Appel essai.", "ok · local"]
    # What the caller said, what the voice answers, then each WhatsApp message asked for during the call.
    assert _shown(root, "--call-speech", "Où est ma commande ?") == [
        "Caller › Où est ma commande ?", "Bot (voice) › Tour 1.", "Bot › Le suivi :", "Bot › Suivre",
        "      [Ouvrir] https://example.com/c/42", "memory · turns=1", "ok · local", "logs:", "  heard Où est ma commande ?", kept]
    assert _shown(root, "--call-speech", "merci, au revoir") == [
        "Caller › merci, au revoir", "Bot (voice) › Merci, à bientôt.", "      hangs up", "memory · turns=2", "ok · local",
        "logs:", "  heard merci, au revoir", kept]
    assert _shown(root, "--call-end", "--reason", "bot") == [
        "Call ended · bot · 0 s · 0 turns", "Bot › Merci pour votre appel : bot, 2 tours.", "memory · forgotten", "ok · local",
        "memory of the conversation: forgotten"]
    assert _shown(root, "--call-end", "--reason", "silence") == ["Call ended · silence · 0 s · 0 turns", "      nothing sent",
                                                                 "ok · local"]
    # A call handed to the team, from the complete model.
    model = tmp_path / "suivi_commande"
    assert _run(["init", str(model), "--more"])[0] == 0
    assert _shown(model, "--call-speech", "un conseiller")[:3] == [
        "Caller › un conseiller", "Bot (voice) › Je préviens l'équipe, un conseiller vous rappelle.",
        "      handed over to a person of your team"]


def test_run_draws_the_four_steps_into_the_ai(tmp_path):
    root = _folder(tmp_path)
    assert _shown(root, "--before-reply", "horaires", "--sender-name", "Awa") == [
        "Awa › horaires", "Bot › Ouvert de 8 h à 18 h, Awa.", "ok · local"]
    assert _shown(root, "--before-reply", "autre chose") == ["Test › autre chose", "      left to the Technas AI", "ok · local"]
    assert _shown(root, "--tool-call", "rembourser", "--arg", "montant=50") == ["AI › rembourser(montant=50)", "✓ allowed", "ok · local"]
    assert _shown(root, "--tool-call", "rembourser", "--arg", "montant=150", "--message", "Remboursez-moi") == [
        "AI › rembourser(montant=150)", "✗ denied · Trop élevé pour « Remboursez-moi ».", "ok · local"]
    assert _shown(root, "--tool-call", "livrer", "--arg", "ville=Lomé", "--arg", "express=true") == [
        "AI › livrer(ville=Lomé, express=true)", "! replaced · ville=Lomé, express=false", "ok · local"]
    assert _shown(root, "--after-reply", "Elle part demain.", "--message", "Où ?") == [
        "AI › Elle part demain.", "Bot › Elle part demain. (question : Où ?)", "ok · local"]
    assert _shown(root, "--unknown", "Vous livrez sur Mars ?") == [
        "Test › Vous livrez sur Mars ?", "AI › does not know (unknown)", "Bot › Un conseiller vous écrit (unknown).",
        "      handed over to a person of your team",
        "      handed to your team · in production the bot then stays silent for this person for 2 hours, or until: technas handback +22890000000",
        "      no team declared: the account owner is told by e-mail", "ok · local"]
    assert _shown(root, "--unknown", "x", "--reason", "off") == [
        "Test › x", "AI › does not know (off)", "      the Technas handover is sent", "ok · local"]
    # An answer of the AI that leaves untouched, from the complete model.
    model = tmp_path / "suivi_commande"
    assert _run(["init", str(model), "--more"])[0] == 0
    assert _shown(model, "--after-reply", "Bonjour !") == ["AI › Bonjour !", "      sent as it is", "ok · local"]


def test_json_and_raw_did_not_change_and_an_unknown_shape_is_shown_as_it_is(tmp_path):
    root = _folder(tmp_path)
    code, out, _, _ = _run(["run", str(root), "--call-speech", "au revoir", "--raw"])
    assert code == 0 and json.loads(out) == {"dire": "Merci, à bientôt.", "fin": "raccrocher", "etat": {"turns": 1}}
    assert "›" not in out
    code, out, _, _ = _run(["run", str(root), "--tool-call", "rembourser", "--arg", "montant=150", "--json"])
    played = json.loads(out)
    assert code == 0 and played["response"]["decision"] == "refuser" and played["outcome"] == "ok" and "›" not in out
    # The server answered something this version does not know: nothing is lost, the JSON is printed.
    from technas import _tui
    odd = {"dire": 3}
    assert _tui.answer(_tui.Style(), odd, {"type": "call.speech"}) == json.dumps(odd, indent=2).split("\n")
    assert _tui.answer(_tui.Style(), {"decision": "plus tard"}, {"type": "ai.tool_call"})[0] == "{"


def test_invoke_draws_the_same_conversation_from_the_version_in_service():
    answers = {"call.start": {"dire": "Bonjour, je vous écoute."},
               "call.speech": {"dire": "Je préviens l'équipe.", "fin": "humain", "actions": [{"type": "texte", "texte": "On vous rappelle."}]},
               "call.end": {}, "ai.before_reply": {"passer": True},
               "ai.tool_call": {"decision": "refuser", "raison": "Trop élevé."}, "ai.after_reply": {"passer": True},
               "ai.unknown": {"actions": [{"type": "texte", "texte": "Je note."}], "etat": {"asked": 1}}}

    def handler(request: httpx.Request) -> httpx.Response:
        event = json.loads(request.content)["event"]
        return httpx.Response(200, json={**INVOKED, "response": answers[event["type"]]})

    def shown(*argv: str) -> List[str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        client = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
        assert main(["invoke", NAME, *argv], functions=client, stdin=Piped(""), stdout=stdout, stderr=stderr) == 0, stderr.getvalue()
        return stdout.getvalue().splitlines()

    done = "ok · v3 · 12 ms"
    assert shown("--call-start") == ["Bot (voice) › Bonjour, je vous écoute.", done]
    assert shown("--call-speech", "Un conseiller") == ["Caller › Un conseiller", "Bot (voice) › Je préviens l'équipe.",
                                                        "Bot › On vous rappelle.", "      handed over to a person of your team",
                                                        "      handed to your team · in production the bot then stays silent for this person for 2 hours, or until: technas handback +22890000000", done]
    assert shown("--call-end", "--reason", "limit") == ["Call ended · limit · 0 s · 0 turns", "      nothing sent", done]
    assert shown("--before-reply", "horaires") == ["Test › horaires", "      left to the Technas AI", done]
    assert shown("--tool-call", "rembourser", "--arg", "montant=150") == ["AI › rembourser(montant=150)", "✗ denied · Trop élevé.", done]
    assert shown("--after-reply", "Demain.") == ["AI › Demain.", "      sent as it is", done]
    assert shown("--unknown", "Mars ?", "--reason", "no_credits") == ["Test › Mars ?", "AI › does not know (no_credits)", "Bot › Je note.",
                                                                      "memory · asked=1", done]
    # The event written as JSON is drawn the same way.
    assert shown('{"type": "call.end", "reason": "hangup", "duration": 95, "turns": 6}')[0] == "Call ended · hangup · 95 s · 6 turns"


def test_run_says_plainly_when_a_call_handler_stays_silent_or_crashes(tmp_path):
    root = _folder(tmp_path)
    code, out, err, _ = _run(["run", str(root), "--call-speech", "rien"])
    assert code == 1 and "a call is never silent" in out and "fix:" in out
    code, out, _, _ = _run(["run", str(root), "--call-speech", "boom", "--json"])
    played = json.loads(out)
    assert code == 1 and (played["ok"], played["outcome"]) == (False, "crash") and "cassé exprès" in played["logs"]
    assert "bot.py, line" in played["logs"] or "bot.py\", line" in played["logs"]


@pytest.mark.parametrize("argv, said", [
    (["--call-start", "--call-speech", "x"], "say what to play"),
    (["--call-speech", "x", "--message", "y"], "say what to play"),
    (["--before-reply", "x", "--unknown", "y"], "say what to play"),
    (["--tool-call", "t", "--tool", "t"], "say what to play"),
    (["--after-reply", "x", "--choice", "oui"], "say what to play"),
    (["--call-speech", "x", "--arg", "a=b"], "--arg goes with --tool or --tool-call"),
    (["--tool-call", "t", "--arg", "montant"], "key=value"),
    (["--call-speech", "x", "--reason", "silence"], "--reason goes with --call-end"),
    (["--message", "x", "--reason", "silence"], "--reason goes with --call-end"),
    (["--call-end", "--reason", "ennui"], "--reason is one of hangup, silence, bot, handoff, limit, error with --call-end"),
    (["--unknown", "x", "--reason", "silence"], "--reason is one of unknown, unavailable, no_credits, off with --unknown"),
    (["--call-speech", "x", "--state", "[1]"], "JSON object"),
    (["--call-speech"], "expected one argument"),
])
def test_a_wrong_line_for_a_call_or_a_step_exits_2(tmp_path, argv, said):
    root = _folder(tmp_path)
    code, out, err, _ = _run(["run", str(root), *argv])
    assert code == 2 and out == "" and said in err


def test_run_refuses_an_event_the_bot_does_not_receive_and_names_the_decorator(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('simple_bot')\n"
                                 "bot.on_message(lambda message: 'ok')\nhandle = bot.handle\n", encoding="utf-8")
    for argv, decorator in ((["--call-start"], "@bot.on_call_start"), (["--call-speech", "x"], "@bot.on_call_speech"),
                            (["--call-end"], "@bot.on_call_end"), (["--before-reply", "x"], "@bot.before_reply"),
                            (["--tool-call", "t"], "@bot.on_tool_call"), (["--after-reply", "x"], "@bot.after_reply"),
                            (["--unknown", "x"], "@bot.on_unknown")):
        code, _, err, _ = _run(["run", str(root), *argv])
        assert code == 1 and "invalid_request" in err and f"add {decorator} above a function" in err, argv


# ── technas invoke ───────────────────────────────────────────────────────────────────────────

def test_invoke_sends_the_seven_new_events_and_leaves_the_rest_to_the_server():
    def sent(*argv: str) -> Dict[str, Any]:
        code, out, _, seen = _run(["invoke", NAME, *argv])
        assert code == 0 and out.endswith("ok · v3 · 12 ms\n") and seen[0].url.path == f"/v1/functions/{NAME}/invoke"
        return json.loads(seen[0].content)["event"]

    assert sent("--call-start") == {"type": "call.start", "from": "22890000000", "channel": "whatsapp"}
    assert sent("--call-speech", "Allô", "--sender", "22891111111") == {
        "type": "call.speech", "text": "Allô", "from": "22891111111", "turn": 1, "elapsed": 0, "channel": "whatsapp"}
    assert sent("--call-end", "--reason", "silence") == {"type": "call.end", "from": "22890000000", "reason": "silence",
                                                         "duration": 0, "turns": 0, "transcript": [], "channel": "whatsapp"}
    assert sent("--call-end")["reason"] == "hangup"
    assert sent("--before-reply", "horaires", "--sender-name", "Awa") == {
        "type": "ai.before_reply", "text": "horaires", "from": "22890000000", "name": "Awa"}
    assert sent("--tool-call", "rembourser", "--arg", "montant=150", "--arg", "motif=retard", "--message", "Remboursez-moi") == {
        "type": "ai.tool_call", "tool": "rembourser", "arguments": {"montant": 150, "motif": "retard"},
        "text": "Remboursez-moi", "from": "22890000000"}
    assert sent("--after-reply", "Demain.", "--message", "Quand ?") == {
        "type": "ai.after_reply", "text": "Quand ?", "reply": "Demain.", "tools": [], "from": "22890000000"}
    assert sent("--unknown", "Mars ?", "--reason", "unavailable") == {
        "type": "ai.unknown", "text": "Mars ?", "reason": "unavailable", "from": "22890000000", "name": "Test"}
    assert sent("--call-speech", "Allô", "--state", '{"turns": 2}')["state"] == {"turns": 2}
    # The event as raw JSON still goes through untouched.
    assert sent('{"type": "call.speech", "text": "Allô", "turn": 4}') == {"type": "call.speech", "text": "Allô", "turn": 4}
    code, _, err, seen = _run(["invoke", NAME, "--call-start", "--call-end"])
    assert code == 2 and seen == [] and "say what to play" in err and "or the event as JSON" in err


def test_the_event_builders_write_the_wire_for_invoke():
    assert call_start_event() == {"type": "call.start", "from": "22890000000", "channel": "whatsapp"}
    assert call_speech_event("Allô", "228", turn=3, elapsed=42, state={"a": 1}) == {
        "type": "call.speech", "text": "Allô", "from": "228", "turn": 3, "elapsed": 42, "channel": "whatsapp", "state": {"a": 1}}
    assert call_end_event(reason="limit", duration=600, turns=9, transcript=[{"who": "caller", "text": "Allô"}]) == {
        "type": "call.end", "from": "22890000000", "reason": "limit", "duration": 600, "turns": 9,
        "transcript": [{"who": "caller", "text": "Allô"}], "channel": "whatsapp"}
    assert before_reply_event("horaires") == {"type": "ai.before_reply", "text": "horaires", "from": "22890000000", "name": "Test"}
    assert tool_call_event("rembourser", {"montant": 150}, text="Remboursez-moi") == {
        "type": "ai.tool_call", "tool": "rembourser", "arguments": {"montant": 150}, "text": "Remboursez-moi", "from": "22890000000"}
    assert after_reply_event("Demain.", text="Quand ?", tools=["etat_commande"]) == {
        "type": "ai.after_reply", "text": "Quand ?", "reply": "Demain.", "tools": ["etat_commande"], "from": "22890000000"}
    assert unknown_event("Mars ?", reason="off") == {"type": "ai.unknown", "text": "Mars ?", "reason": "off",
                                                     "from": "22890000000", "name": "Test"}
    seen: List[httpx.Request] = []
    run = _functions(seen).invoke(NAME, call_speech_event("Allô"))
    assert run.response == {"dire": "Bonjour, je vous écoute."} and json.loads(seen[0].content)["event"]["type"] == "call.speech"
    for name in ("call_start_event", "call_speech_event", "call_end_event", "before_reply_event", "tool_call_event",
                 "after_reply_event", "unknown_event"):
        assert name in module.__all__ and getattr(module, name).__doc__


def test_run_local_completes_an_event_as_the_server_does(tmp_path, monkeypatch):
    root = _folder(tmp_path)
    assert run_local(root, {"type": "call.start"}).response == {"dire": "Bonjour, vous êtes bien à la boutique. Appel essai."}
    assert run_local(root, {"type": "call.speech"}).response["dire"] == "Tour 1."
    assert run_local(root, {"type": "call.end"}).response["actions"][0]["texte"] == "Merci pour votre appel : hangup, 0 tours."
    assert run_local(root, {"type": "ai.before_reply"}).response == {"passer": True}
    assert run_local(root, {"type": "ai.tool_call", "tool": "x"}).response == {"decision": "permettre"}
    assert run_local(root, {"type": "ai.after_reply"}).response["actions"][0]["texte"] == " (question : )"
    assert run_local(root, {"type": "ai.unknown"}).response["actions"][0]["texte"].endswith("(unknown).")
    with pytest.raises(FunctionsError) as caught:
        run_local(root, {"type": "call.transfer"})
    assert caught.value.code == "invalid_request" and "call_speech_event" in str(caught.value)


# ── technas check: the new rules, before anything is sent ────────────────────────────────────

def test_check_shows_the_calls_the_instructions_and_the_events(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["check", str(root)])
    assert (code, err, seen) == (0, "", [])
    assert "call.start, call.speech, call.end, ai.before_reply, ai.tool_call, ai.after_reply, ai.unknown" in out
    # 0.7.0 on the rendering of 0.6.1: three more rows in the table, and never the text of the instructions.
    rows = out.splitlines()
    assert "  calls        your code answers each turn (on_call_speech)" in rows
    assert "  ai           your code steps in: before_reply, tool_call, after_reply, unknown" in rows
    assert "  instructions yes" in rows and "Vouvoie" not in out
    assert rows.index("  instructions yes") == rows.index("  fallback     Un instant, je vous passe quelqu'un.") + 3
    manifest = json.loads(_run(["check", str(root), "--json"])[1])["manifest"]
    assert manifest["consignes"] == "Vouvoie toujours. Ne parle jamais de la concurrence."
    assert manifest == read_manifest(root) == check(root).manifest
    # A bot without calls or instructions says nothing about them.
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (plain / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('simple_bot', fallback='Un instant.')\n"
                                  "bot.on_message(lambda message: 'ok')\nhandle = bot.handle\n", encoding="utf-8")
    out = _run(["check", str(plain)])[1]
    assert "  calls " not in out and "  ai " not in out and "  instructions " not in out
    # Without @bot.on_call_start, Technas greets.
    silent = tmp_path / "sans_accueil"
    silent.mkdir()
    (silent / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (silent / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('sans_accueil')\n"
                                   "bot.on_call_speech(lambda turn: 'Oui.')\nhandle = bot.handle\n", encoding="utf-8")
    out = _run(["check", str(silent)])[1]
    assert "  calls     your code answers each turn (on_call_speech)" in out and "  ai " not in out


@pytest.mark.parametrize("source, said", [
    ("from technas.bot import Bot\nbot = Bot('lent', timeout=10)\nbot.on_call_speech(lambda turn: 'Oui.')\nhandle = bot.handle\n",
     "6 seconds at most"),
    ("from technas.bot import Bot\nbot = Bot('seul')\nbot.on_call_start(lambda call: 'Bonjour, je vous écoute.')\nhandle = bot.handle\n",
     "no @bot.on_call_speech"),
    ("from technas.bot import Bot\nbot = Bot('seul')\nbot.on_call_end(lambda call: None)\nhandle = bot.handle\n",
     "no @bot.on_call_speech"),
    ("from technas.bot import Bot\nbot = Bot('long')\nbot.instructions('x' * 2001)\nbot.before_reply(lambda m: None)\nhandle = bot.handle\n",
     "2,000 at most"),
    ("from technas.bot import Bot\nbot = Bot('deux')\nbot.instructions('a')\nbot.instructions('b')\nhandle = bot.handle\n", "ONCE"),
    ("from technas.bot import Bot, Say\nbot = Bot('muet')\nGREETING = Say('')\nhandle = bot.handle\n", "a call is never silent"),
])
def test_check_refuses_a_bot_that_breaks_a_new_rule_with_the_sentence_of_the_bot(tmp_path, source, said):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    code, out, err, seen = _run(["check", str(root)])
    assert code == 1 and out == "" and seen == [] and "invalid_function" in err and said in err


@pytest.mark.parametrize("change, said", [
    ({"evenements": ["call.start"]}, "without \"call.speech\""),
    ({"evenements": ["whatsapp.message", "call.end"]}, "without \"call.speech\""),
    ({"evenements": ["call.speech"], "delai_s": 7}, "6 at most for a bot that answers calls or steps into the AI"),
    ({"evenements": ["ai.unknown"], "delai_s": 30}, "6 at most for a bot that answers calls or steps into the AI"),
    ({"evenements": ["call.transfer"]}, "\"ai.unknown\""),
    ({"consignes": ""}, "`consignes`"),
    ({"consignes": "x" * 2001}, "`consignes`"),
    ({"consignes": ["Vouvoie."]}, "`consignes`"),
])
def test_a_manifest_written_by_hand_follows_the_same_rules(tmp_path, change, said):
    """A folder of 0.5.0: a bare ``handle`` and the whole manifest in ``technas.json``."""
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps({"nom": "a_la_main", "runtime": "python", "entree": "bot.py", **change}),
                                       encoding="utf-8")
    (root / "bot.py").write_text("def handle(event, ctx):\n    return {'dire': 'Oui.'}\n", encoding="utf-8")
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert caught.value.code == "invalid_function" and any(said in defect for defect in caught.value.defects), caught.value.defects


def test_a_manifest_written_by_hand_may_declare_the_new_events(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    written = {"nom": "a_la_main", "runtime": "python", "entree": "bot.py", "delai_s": 6, "consignes": "Vouvoie toujours.",
               "evenements": ["call.speech", "call.end", "ai.before_reply", "ai.tool_call", "ai.after_reply", "ai.unknown"]}
    (root / "technas.json").write_text(json.dumps(written), encoding="utf-8")
    (root / "bot.py").write_text("def handle(event, ctx):\n    return {'dire': 'Oui.'}\n", encoding="utf-8")
    assert read_manifest(root) == written
    assert run_local(root, call_speech_event("Allô")).response == {"dire": "Oui."}


# ── deploy and the API ───────────────────────────────────────────────────────────────────────

def test_deploy_sends_the_events_and_the_instructions_and_never_prints_them(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["deploy", str(root)])
    sent = json.loads(seen[0].content)["manifest"]
    assert (code, err) == (0, "") and seen[0].method == "PUT" and seen[0].url.path == f"/v1/functions/{NAME}"
    assert sent["consignes"] == "Vouvoie toujours. Ne parle jamais de la concurrence." and "call.speech" in sent["evenements"]
    assert "  instructions yes" in out.splitlines() and "Vouvoie" not in out


def test_a_function_says_whether_it_has_instructions_never_their_text():
    assert Function.parse(FUNCTION).instructions is True
    assert Function.parse({"name": NAME}).instructions is False                    # absent: False
    assert Function.parse({"name": NAME, "instructions": "Vouvoie toujours."}).instructions is False   # never a text
    assert "instructions" in {field.name for field in __import__("dataclasses").fields(Function)}
    code, out, _, _ = _run(["list", "--json"])
    assert code == 0


# ── init --more ──────────────────────────────────────────────────────────────────────────────

def test_the_minimal_model_did_not_change(tmp_path):
    assert _run(["init", str(tmp_path / "petit")])[0] == 0
    source = (tmp_path / "petit" / "bot.py").read_text(encoding="utf-8")
    assert "from technas.bot import Bot, Context, Message, Reply\n" in source
    for absent in ("Say", "on_call", "before_reply", "instructions", "on_tool_call"):
        assert absent not in source, absent


def test_init_more_shows_a_call_the_four_steps_and_the_instructions_with_their_tests(tmp_path):
    root = tmp_path / "suivi_commande"
    assert _run(["init", str(root), "--more"])[0] == 0
    source = (root / "bot.py").read_text(encoding="utf-8")
    for shown in ("@bot.on_call_start", "@bot.on_call_speech", "@bot.on_call_end", "Say(", ".hangup()", ".handoff()",
                  ".text(f\"Le suivi", ".link(\"Suivre ma commande\"", "call.reason == CallEndReason.SILENCE", "@bot.before_reply",
                  "@bot.on_tool_call", "call.deny(", "call.replace(", "call.allow()", "@bot.after_reply", "reply.tools",
                  "@bot.on_unknown", "message.reason", "bot.instructions(", "ADDED", "opened account by account",
                  "technas run . --call-speech", "technas run . --tool-call", "technas run . --before-reply"):
        assert shown in source, shown
    tests = (root / "test_bot.py").read_text(encoding="utf-8")
    for shown in ("bot.test_call_start()", "bot.test_call_speech(", "bot.test_call_end(", "bot.test_before_reply(",
                  "bot.test_tool_call(", "bot.test_after_reply(", "bot.test_unknown(", ".say.hangs_up", ".say.hands_off",
                  "refused.denied", "changed.replaced", ".decision.allowed", ".passed", "consignes"):
        assert shown in tests, shown
    done = subprocess.run([sys.executable, "test_bot.py"], cwd=str(root), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0 and "27 tests passed" in done.stdout, done.stdout + done.stderr
    # The whole call, from the terminal, with no secret: the caller always hears something.
    assert _play(root, "--call-start")["response"]["dire"].startswith("Bonjour, vous êtes bien à la boutique.")
    assert _play(root, "--call-speech", "La commande 42")["response"]["fin"] == "humain"       # CLE_API is not set
    assert _play(root, "--call-speech", "au revoir")["response"] == {"dire": "Merci de votre appel, à bientôt.", "fin": "raccrocher"}
    assert _play(root, "--call-end", "--reason", "silence")["response"]["actions"][0]["texte"].startswith("Nous ne vous avons pas")
    assert _play(root, "--call-end")["response"] == {}
    assert _play(root, "--before-reply", "horaires")["response"]["actions"][0]["texte"].startswith("Nous ouvrons")
    assert _play(root, "--tool-call", "frais_livraison", "--arg", "ville=Lomé", "--arg", "colis=12")["response"]["decision"] == "refuser"
    assert _play(root, "--tool-call", "etat_commande", "--arg", "numero=\"42\"", "--arg", "detail=complet")["response"] == {
        "decision": "modifier", "arguments": {"numero": "42", "detail": "court"}}
    assert _play(root, "--after-reply", "Bonjour !")["response"] == {"passer": True}
    assert _play(root, "--unknown", "Vous livrez sur Mars ?")["response"]["actions"][-1]["type"] == "humain"
    manifest = json.loads(_run(["check", str(root), "--json"])[1])["manifest"]
    assert manifest["evenements"] == [e for e in module.EVENTS if e not in module.MESSAGE_EVENTS[1:] + ("call.video", "call.camera", "call.microphone", "call.interrupted", "call.stream_state", module.LIMIT_EVENT, module.SCHEDULE_EVENT, module.ENVELOPE_EVENT, module.LIMIT_NEAR_EVENT, module.CHANNEL_CONNECTED_EVENT, module.SALE_PAID_EVENT, module.SALE_REFUNDED_EVENT, module.ACCOUNT_CHANGED_EVENT)] and manifest["consignes"].startswith("Vouvoie toujours.")


# ── The guide, the help, the MCP server ──────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_0_7_0_on_top_of_0_6_1(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in (f"@v{technas.__version__}", "Bot (voice) ›", "Caller ›", "AI ›", "@bot.on_call_speech", "@bot.on_tool_call", "bot.instructions(",
                 'call.replace({"montant": 50})', "--call-speech", "--tool-call", "technas chat", "Timezone.AFRICA_LOME"):
        assert said in text, f"{name}: {said}"
    for gone in ("@v0.7.0", "@v0.6.1", "@v0.6.0", "gives the whole set", "donne tous les arguments"):
        assert gone not in text, f"{name}: {gone}"


def test_the_guide_says_how_a_call_and_a_step_are_drawn_and_that_replace_keeps_the_rest():
    out = _run(["guide"])[1]
    for said in ("Caller › … then Bot (voice) › …", "✓ allowed, ✗ denied · reason or ! replaced · key=value",
                 "what you give is laid over the arguments the AI chose", "CallEndReason.SILENCE, UnknownReason.UNKNOWN, Tools.ORDER_STATE",
                 "The same 6 holds for a bot that answers voice calls or steps into the AI"):
        assert said in out, said
    assert f"(technas {technas.__version__})" in out and technas.__version__ == "0.102.0"

def test_the_guide_tells_calls_steps_limits_and_what_happens_when_the_bot_fails():
    code, text, err, seen = _run(["guide"])
    assert (code, err, seen) == (0, "", [])
    for said in ("5. VOICE CALLS", "6. STEPS INTO THE TECHNAS AI", "@bot.on_call_start", "@bot.on_call_speech", "@bot.on_call_end",
                 "@bot.before_reply", "@bot.on_tool_call", "@bot.after_reply", "@bot.on_unknown", "bot.instructions(",
                 "Say(sentence: str", "call.deny(", "call.replace(", "bot.test_call_speech(", "bot.test_tool_call(",
                 "technas run my_bot --call-speech", "technas run my_bot --tool-call rembourser --arg montant=150",
                 "--call-start", "--call-end", "--reason", "--before-reply", "--after-reply", "--unknown",
                 # what is true today
                 "Voice calls are opened account by account by Technas", "The voice is a model that says what the bot returns",
                 "There is no transfer of the call to a phone", "arrives in @bot.on_call_end with the reason \"silence\"",
                 "One bot per account answers calls",
                 # what happens when the bot is slow or crashes
                 "the voice says the default greeting of Technas", "the voice says the fallback of the bot",
                 "the voice says the fallback and hangs up", "nothing is sent: the call is already over",
                 "the tool is NOT called", "the answer of the AI leaves unchanged", "the hand-off of Technas is sent",
                 # the instructions add, never replace
                 "ADDED after the rules of Technas", "It never replaces them", "cannot be read or changed",
                 # the limits
                 "1 to 600 characters", "3 to 400", "3 WhatsApp messages", "300 characters at most", "1 to 2,000 characters",
                 "60 a minute, 2,000 a day", "No step spends an AI credit by itself"):
        assert said in text, said
    assert "\u2014" not in text
    for banned in ("AWS", "Lambda", "Amazon", "click", "tap "):
        assert banned not in text, banned
    # The wire format stays in its own section, the last one.
    wire = text.index("12. THE WIRE FORMAT")
    for key in ('"dire"', '"fin"', '"passer"', '"decision"', '"raison"', '"consignes"'):
        assert key in text[wire:] and key not in text[:text.index("2. THE BOT YOU WRITE")], key
        assert key not in text[text.index("5. VOICE CALLS"):text.index("7. ON THE SERVER")], key


def test_guide_json_carries_the_calls_the_steps_and_the_limits_as_data():
    data = json.loads(_run(["guide", "--json"])[1])
    assert data["version"] == technas.__version__ == "0.102.0"
    names = [c["name"] for c in data["classes"]]
    assert names[17:] == ["Say", "CallStart", "CallTurn", "CallKeys", "KeysEnd", "CallVideo", "CallCamera", "CallMicrophone", "CallInterrupted", "Show", "CallStream", "CallStreamLink", "CallStreamChange", "CallStreamState", "CallStreamEnd", "CallStreamSend", "CallEnd", "Line", "Spoken", "Watched", "AfterCall", "ToolCall", "Decision",
                          "AiReply", "Hooked", "Guarded", "Later", "Due", "Blocked", "DueTurn",
                          "Callback", "CallbackResult", "CallbackTurn", "Setting", "Settings",
                          "PerUser", "PersonLimitReached", "Limits", "LimitTurn",
                          "PerBot", "MaxCallDuration", "LimitAlert", "LimitNear", "LimitNearTurn"]
    members = {c["name"]: [m["name"] for m in c["members"]] for c in data["classes"]}
    assert {"on_call_start", "on_call_speech", "on_call_end", "before_reply", "on_tool_call", "after_reply", "on_unknown",
            "instructions", "test_call_start", "test_call_speech", "test_call_end", "test_before_reply", "test_tool_call",
            "test_after_reply", "test_unknown"} <= set(members["Bot"])
    assert {"sentence", "text", "link", "hangup", "handoff", "hangs_up", "hands_off"} <= set(members["Say"])
    assert {"tool", "arguments", "text", "allow", "deny", "replace"} <= set(members["ToolCall"])
    assert {"id", "text", "language", "turn", "elapsed", "sender", "country"} <= set(members["CallTurn"])
    assert {"id", "reason", "duration", "turns", "transcript", "sender"} <= set(members["CallEnd"])
    assert {"text", "question", "tools"} <= set(members["AiReply"]) and "reason" in members["Message"]
    limits = {limit["name"]: limit["value"] for limit in data["limits"]}
    assert (limits["say"], limits["greeting"], limits["call_messages"], limits["deny_reason"], limits["instructions"],
            limits["timeout_with_calls_or_ai"], limits["call_bots"], limits["ai_reply"]) == (
        bot_module.MAX_SAY, [3, 400], 3, 300, 2000, 6, 1, 5)
    calls, ai = data["calls"], data["ai"]
    assert [h["decorator"] for h in calls["handlers"]] == ["@bot.on_call_start", "@bot.on_call_speech", "@bot.on_call_keys",
                                                         "@bot.on_call_video", "@bot.on_call_camera", "@bot.on_call_microphone", "@bot.on_call_interrupted",
                                                         "@bot.on_call_stream", "@bot.on_call_end"]
    assert [h["decorator"] for h in ai["handlers"]] == ["@bot.before_reply", "@bot.on_tool_call", "@bot.after_reply", "@bot.on_unknown"]
    assert "account by account" in calls["status"] and len(calls["fallbacks"]) == 4 and len(ai["fallbacks"]) == 4
    assert list(calls["reasons"]) == list(bot_module.CALL_REASONS) and list(ai["unknown_reasons"]) == list(bot_module.UNKNOWN_REASONS)
    assert "ADDED" in ai["instructions"] and "never replaces" in ai["instructions"]
    compile(calls["example"], "guide", "exec")
    events = [exchange["event"]["type"] for exchange in data["wire"]["events"]]
    assert events == list(module.EVENTS)
    run = next(c for c in data["commands"] if c["name"] == "run")
    invoke = next(c for c in data["commands"] if c["name"] == "invoke")
    for command in (run, invoke):
        flags = {flag for option in command["options"] for flag in option["flags"]}
        assert {"--call-start", "--call-speech", "--call-end", "--reason", "--before-reply", "--tool-call", "--after-reply",
                "--unknown", "--arg", "--message"} <= flags
        assert any("--call-speech" in example for example in command["examples"])
        assert any("--tool-call" in example for example in command["examples"])


def test_the_example_of_the_guide_runs_as_written():
    scope: Dict[str, Any] = {}
    exec(compile(_guide.EXAMPLE_CALLS, "guide", "exec"), scope)
    bot = scope["bot"]
    assert bot.test_call_start().say.sentence == "Bonjour, vous êtes bien à la boutique. Je vous écoute."
    assert bot.test_call_speech("au revoir").say.hangs_up and bot.test_call_speech("un conseiller").say.hands_off
    assert bot.test_call_speech("ma commande").say.links[0].url == "https://example.com/c/42"
    assert bot.test_call_end(duration=95).reply.texts == ("Merci pour votre appel (95 s).",)
    assert bot.test_before_reply("horaires").reply.texts == ("Ouvert de 8 h à 18 h.",)
    assert bot.test_tool_call("rembourser", montant=150).decision.denied and bot.test_tool_call("rembourser", montant=5).decision.allowed
    assert bot.test_after_reply("Demain.").reply.texts == ("Demain.\n\nBoutique Awa",)
    assert bot.test_unknown("Mars ?").reply.hands_off
    assert scope["handle"]({"type": "call.speech", "text": "au revoir"}) == {"dire": "Merci, à bientôt.", "fin": "raccrocher"}


def test_the_help_of_run_and_invoke_shows_the_new_options_with_examples():
    for command in ("run", "invoke"):
        helped = subprocess.run([sys.executable, "-m", "technas", command, "--help"], capture_output=True, text=True).stdout
        for said in ("--call-start", "--call-speech TEXT", "--call-end", "--reason WHY", "--before-reply TEXT", "--tool-call NAME",
                     "--after-reply ANSWER", "--unknown TEXT", "examples:", f"technas {command} my_bot --call-speech",
                     f"technas {command} my_bot --tool-call rembourser --arg montant=150", "No call is placed",
                     "No model is called"):
            assert said in helped, (command, said)


def test_mcp_run_and_invoke_take_the_new_cases(tmp_path):
    root = _folder(tmp_path)
    tools = {tool.name: tool for tool in mcp.TOOLS}
    assert len(mcp.TOOLS) == 14
    for name in ("technas_run", "technas_invoke"):
        assert {"call_start", "call_speech", "call_end", "reason", "before_reply", "tool_call", "after_reply", "unknown"} \
            <= set(tools[name].properties)
        assert "No call is placed" in tools[name].description

    def run(**arguments: Any) -> Dict[str, Any]:
        text, failed = _call("technas_run", {"directory": str(root), **arguments})
        assert not failed, text
        return json.loads(text)["response"]

    assert run(call_start=True)["dire"].startswith("Bonjour, vous êtes bien à la boutique.")
    assert run(call_speech="au revoir", state={})["fin"] == "raccrocher"
    assert run(call_end=True, reason="bot")["actions"][0]["texte"].startswith("Merci pour votre appel : bot")
    assert run(before_reply="horaires")["actions"][0]["texte"].startswith("Ouvert de 8 h à 18 h")
    # The guard receives each argument with the type the agent gave: 150 is a number, "150" a text.
    assert run(tool_call="rembourser", arguments={"montant": 150}, message="Remboursez-moi") == {
        "decision": "refuser", "raison": "Trop élevé pour « Remboursez-moi »."}
    assert run(tool_call="livrer", arguments={"ville": "42", "express": True}) == {
        "decision": "modifier", "arguments": {"ville": "42", "express": False}}
    assert run(after_reply="Demain.", message="Quand ?")["actions"][0]["texte"] == "Demain. (question : Quand ?)"
    assert run(unknown="Mars ?", reason="off") == {"passer": True}
    assert run(call_start=False, message="bonjour")["actions"][0]["texte"].startswith("écrit après")

    text, failed = _call("technas_run", {"directory": str(root), "call_start": "yes"})
    assert failed and "`call_start` is true or false" in text
    text, failed = _call("technas_run", {"directory": str(root), "call_speech": 3})
    assert failed and "`call_speech` is a string" in text
    text, failed = _call("technas_run", {"directory": str(root), "call_start": True, "call_end": True})
    assert failed and "say what to play" in text

    seen: List[httpx.Request] = []
    text, failed = _call("technas_invoke", {"name": NAME, "tool_call": "rembourser", "arguments": {"montant": 150, "motif": "42"}},
                         _functions(seen))
    assert not failed and json.loads(seen[0].content)["event"] == {
        "type": "ai.tool_call", "tool": "rembourser", "arguments": {"montant": 150, "motif": "42"}, "text": "", "from": "22890000000"}
    text, failed = _call("technas_invoke", {"name": NAME, "call_end": True, "reason": "silence"}, _functions(seen))
    assert not failed and json.loads(seen[-1].content)["event"]["reason"] == "silence"
