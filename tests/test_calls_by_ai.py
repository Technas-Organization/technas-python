"""0.12.0: ``Bot(…, calls=Calls.AI)``, our AI answers the voice calls with the tools of the bot. One declaration of
the tools for writing and for the voice; ``Calls.CODE`` and no ``calls`` at all are the bot of before, byte for byte.
No test here places a call or calls a model."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import technas
from technas import _guide, _templates
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, Calls, Say
from technas.functions import FunctionsError, read_manifest
from tests.test_cli_calls import _folder, _run

AI_BOT = '''from technas.bot import Bot, Calls, CallStart, Context, Say, ToolCall

bot = Bot("accueil", calls=Calls.AI, fallback="Un instant, je vous passe quelqu'un."{options})
bot.instructions("Vouvoie toujours. Les retours se font sous 14 jours.")


@bot.tool
def etat_commande(numero: str) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {{"numero": numero, "etat": "en préparation"}}


@bot.tool
def horaires(jour: str) -> str:
    """Les horaires de la boutique, pour un jour de la semaine."""
    return "8 h à 18 h"


@bot.on_call_start
def pick_up(call: CallStart, ctx: Context) -> Say:
    return Say("Bonjour, vous êtes bien à la boutique. Je vous écoute.")


@bot.on_tool_call
def guard(call: ToolCall, ctx: Context):
    return call.deny("Pas celle-ci.") if call.arguments.get("numero") in ("0", 0) else None


handle = bot.handle
'''


def _tool(bot: Bot, name: str = "etat_commande") -> None:
    def function(numero: str) -> dict:
        "L'état d'une commande, par son numéro."
        return {"numero": numero}
    function.__name__ = name
    bot.tool(function)


# ── The constants and the bot ─────────────────────────────────────────────────────────────────

def test_the_constants():
    assert (Calls.AI.value, Calls.CODE.value) == ("ia", "code") and list(Calls) == [Calls.AI, Calls.CODE]
    # 0.13.0: the voice carries the same 8 tools as writing (plus our hand-off): the name stays, its value follows MAX_TOOLS.
    assert (bot_module.MAX_CALL_TOOLS, bot_module.MAX_CALL_TOOL_CALLS, module.MAX_CALL_TOOLS) == (8, 40, 8)
    assert bot_module.MAX_CALL_TOOLS == bot_module.MAX_TOOLS == module.MAX_TOOLS
    assert module.CALL_MODES == ("code", "ia") and "Calls" in bot_module.__all__


def test_calls_ai_writes_the_mode_and_code_writes_nothing():
    bot = Bot("accueil", calls=Calls.AI)
    _tool(bot)
    assert bot.calls is Calls.AI
    assert bot.manifest()["appels"] == {"mode": "ia"} and bot.manifest()["evenements"] == ["connector.tool"]
    # The greeting and the end of the call stay possible, without @bot.on_call_speech.
    bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    bot.on_call_end(lambda call: None)
    assert bot.manifest()["evenements"] == ["connector.tool", "call.start", "call.end"]
    assert bot.test_call_start().say.sentence == "Bonjour, je vous écoute."

    def same(calls):
        one = Bot("accueil", fallback="Un instant.") if calls is None else Bot("accueil", fallback="Un instant.", calls=calls)
        one.on_call_speech(lambda turn: Say("Oui."))
        return one

    assert json.dumps(same(Calls.CODE).manifest()) == json.dumps(same(None).manifest())     # byte for byte
    assert "appels" not in same(None).manifest() and same(Calls.CODE).calls is Calls.CODE is same(None).calls
    silent = Bot("accueil", calls=Calls.CODE)
    silent.on_message(lambda message: "ok")
    assert silent.calls is None and "appels" not in silent.manifest() and Bot("accueil").calls is None


def test_instructions_and_nothing_that_receives_an_event_are_refused():
    # The service refuses an empty list of events, and a list left out would mean written messages.
    bot = Bot("accueil", calls=Calls.AI)
    bot.instructions("Vouvoie toujours. Les retours se font sous 14 jours.")
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'accueil' has instructions and nothing else: add @bot.tool above a function (our AI "
                                 "calls it on the phone and in writing), @bot.on_message or @bot.on_call_start.")
    bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    manifest = bot.manifest()
    assert manifest["appels"] == {"mode": "ia"} and manifest["evenements"] == ["call.start"] and manifest["outils"] == []
    assert module._manifest_defects({**manifest, "entree": "bot.py"}) == []


@pytest.mark.parametrize("wrong", ["ia", "ai", True, 1, "code"])
def test_calls_is_a_constant(wrong):
    with pytest.raises(BotError) as caught:
        Bot("accueil", calls=wrong)
    assert str(caught.value) == (f"calls is a constant of Calls (got {wrong!r}): write calls=Calls.AI (our AI answers the phone "
                                 "with the tools and the instructions of this bot) or calls=Calls.CODE (your code answers each "
                                 "turn, in @bot.on_call_speech).")


def test_the_three_cases_the_hub_refuses_are_refused_here_first():
    bot = Bot("accueil", calls=Calls.AI)
    with pytest.raises(BotError) as caught:
        bot.on_call_speech(lambda turn: "Oui.")
    assert str(caught.value) == ("The bot 'accueil' has calls=Calls.AI and @bot.on_call_speech: in that mode our AI answers "
                                 "the caller, and this function would never run. Remove it, or write calls=Calls.CODE.")
    bot.on_call_start(lambda call: "Bonjour, je vous écoute.")
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert str(caught.value) == ("The bot 'accueil' has calls=Calls.AI and neither a tool nor instructions: our AI would have "
                                 "nothing to say on the phone. Add @bot.tool above a function, or bot.instructions(\"…\").")
    # 0.13.0: 8 tools on the phone as in writing; the ninth is refused where it is declared, as always.
    eight = Bot("accueil", calls=Calls.AI)
    for i in range(8):
        _tool(eight, f"outil_{i}")
    assert len(eight.manifest()["outils"]) == 8
    with pytest.raises(bot_module.ToolError):
        _tool(eight, "outil_8")
    six = Bot("accueil")                                      # without calls=Calls.AI, 8 tools as before
    for i in range(8):
        _tool(six, f"outil_{i}")
    assert len(six.manifest()["outils"]) == 8


def test_a_turn_of_a_call_cannot_be_played_and_says_what_can():
    bot = Bot("accueil", calls=Calls.AI)
    _tool(bot)
    with pytest.raises(BotError) as caught:
        bot.test_call_speech("Où est ma commande ?")
    assert str(caught.value) == ("The bot 'accueil' has calls=Calls.AI: our AI answers the caller, so there is no turn of a "
                                 "call to play in this code. Play a tool instead: bot.test_tool(\"…\"), or technas run . --tool NAME.")
    assert bot.test_tool("etat_commande", numero="42").content == {"numero": "42"}      # the same tool as in writing
    assert bot.handle({"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}}) == {"contenu": {"numero": "42"}}


# ── A manifest written by hand ────────────────────────────────────────────────────────────────

TOOL = {"nom": "etat_commande", "description": "L'état d'une commande, par son numéro.",
        "parametres": {"type": "object", "properties": {"numero": {"type": "string"}}}}
BY_AI = {"nom": "accueil", "runtime": "python", "entree": "bot.py", "evenements": ["connector.tool", "call.start", "call.end"],
         "outils": [TOOL], "consignes": "Vouvoie toujours la cliente du salon.", "appels": {"mode": "ia"}}


@pytest.mark.parametrize("change, said", [
    ({"evenements": ["connector.tool", "call.start", "call.speech"]},
     "`appels` is in mode \"ia\" and `evenements` lists \"call.speech\": our AI answers the caller. Remove "
     "@bot.on_call_speech, or write calls=Calls.CODE"),
    ({"outils": [], "consignes": None, "evenements": ["call.start", "call.end"]},
     "`appels` is in mode \"ia\" with neither a tool nor instructions: our AI would have nothing to say on the phone. "
     "Add @bot.tool above a function, or bot.instructions(\"…\")"),
    ({"outils": [{**TOOL, "nom": f"outil_{i}"} for i in range(9)]}, "`outils` has 9 tools, 8 at most"),
    ({"appels": {"mode": "auto"}}, None), ({"appels": "ia"}, None), ({"appels": {"mode": "ia", "voix": "x"}}, None),
])
def test_a_manifest_in_ai_mode_is_checked_like_the_hub_checks_it(change, said):
    manifest = {key: value for key, value in {**BY_AI, **change}.items() if value is not None}
    said = said or ("`appels` is {\"mode\": \"ia\"} (our AI answers the phone with your tools and your instructions: "
                    "Bot(…, calls=Calls.AI)) or {\"mode\": \"code\"} (your code answers each turn, by call.speech)")
    assert module._manifest_defects(manifest) == [said]


def test_a_right_manifest_passes_and_the_old_rule_still_holds_without_the_mode():
    assert module._manifest_defects(BY_AI) == []
    assert module._manifest_defects({**BY_AI, "appels": {"mode": "code"}, "evenements": ["connector.tool", "call.speech"]}) == []
    without = {key: value for key, value in BY_AI.items() if key != "appels"}
    assert any("without \"call.speech\"" in defect for defect in module._manifest_defects(without))
    assert any("without \"call.speech\"" in defect for defect in module._manifest_defects({**BY_AI, "appels": {"mode": "code"}}))


# ── The command ───────────────────────────────────────────────────────────────────────────────

DIM = ("calls: our AI answers the phone with the tools of this bot. Play a tool here: technas run {} --tool NAME "
       "--arg KEY=VALUE. The voice itself is not simulated.")


def test_check_and_deploy_say_who_answers_the_phone(tmp_path):
    root = _folder(tmp_path, source=AI_BOT)
    assert read_manifest(root)["appels"] == {"mode": "ia"}
    code, out, err, seen = _run(["check", str(root)])
    assert (code, err, seen) == (0, "", [])
    assert "  calls        our AI answers the phone with your 2 tools and your instructions" in out.splitlines()
    assert "  events       connector.tool, call.start, ai.tool_call" in out.splitlines()
    data = json.loads(_run(["check", str(root), "--json"])[1])
    assert data["manifest"]["appels"] == {"mode": "ia"} and "call.speech" not in data["manifest"]["evenements"]
    code, out, err, seen = _run(["deploy", str(root)])
    assert (code, err) == (0, "") and json.loads(seen[0].content)["manifest"]["appels"] == {"mode": "ia"}
    assert "  calls        our AI answers the phone with your 2 tools and your instructions" in out.splitlines()


@pytest.mark.parametrize("source, row", [
    ("from technas.bot import Bot, Calls\nbot = Bot('accueil', calls=Calls.AI)\n"
     "bot.instructions('Vouvoie toujours. Les retours se font sous 14 jours.')\n"
     "bot.on_call_start(lambda call: 'Bonjour, je vous écoute.')\nhandle = bot.handle\n",
     "our AI answers the phone with your instructions"),
    ("from technas.bot import Bot, Calls\nbot = Bot('accueil', calls=Calls.AI)\n\n@bot.tool\ndef horaires(jour: str) -> str:\n"
     "    'Les horaires de la boutique, pour un jour.'\n    return '8 h'\n\nhandle = bot.handle\n",
     "our AI answers the phone with your 1 tool"),
    ("from technas.bot import Bot, Calls\nbot = Bot('accueil', calls=Calls.CODE)\n"
     "bot.on_call_speech(lambda turn: 'Oui.')\nhandle = bot.handle\n", "your code answers each turn (on_call_speech)"),
    ("from technas.bot import Bot\nbot = Bot('accueil')\nbot.on_message(lambda message: 'ok')\nhandle = bot.handle\n", None),
])
def test_the_calls_row_of_each_bot(tmp_path, source, row):
    root = _folder(tmp_path, source=source.replace("{", "{{").replace("}", "}}"))
    code, out, err, _ = _run(["check", str(root)])
    assert (code, err) == (0, "")
    rows = [line.split(None, 1)[1] for line in out.splitlines() if line.startswith("  calls ")]
    assert rows == ([row] if row else [])


def test_a_bot_without_calls_gives_the_same_json_as_before(tmp_path):
    root = _folder(tmp_path, source="from technas.bot import Bot\nbot = Bot('accueil')\n"
                                    "bot.on_message(lambda message: 'ok')\nhandle = bot.handle\n")
    manifest = json.loads(_run(["check", str(root), "--json"])[1])["manifest"]
    assert manifest == {"nom": "accueil", "runtime": "python", "evenements": ["whatsapp.message"], "outils": [], "delai_s": 3,
                        "reseau": [], "fuseau": "Africa/Lome", "langue": "fr", "entree": "bot.py"}
    played = json.loads(_run(["run", str(root), "--message", "bonjour", "--json"])[1])
    assert played["response"] == {"actions": [{"type": "texte", "texte": "ok"}]} and "calls" not in json.dumps(played)


def test_run_plays_a_tool_and_says_in_one_line_what_is_playable(tmp_path):
    root = _folder(tmp_path, source=AI_BOT)
    code, out, err, _ = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42"])
    assert (code, err) == (0, "") and "en préparation" in out
    assert out.splitlines()[-1] == DIM.format(root)
    # The same guard as in writing, with the empty text of a call.
    code, out, _, _ = _run(["run", str(root), "--tool-call", "etat_commande", "--arg", "numero=0"])
    assert code == 0 and "Pas celle-ci." in out and out.splitlines()[-1] == DIM.format(root)
    code, out, _, _ = _run(["run", str(root), "--call-start"])
    assert code == 0 and "Bonjour, vous êtes bien à la boutique. Je vous écoute." in out and out.splitlines()[-1] == DIM.format(root)
    # A turn of a call is not played: the sentence says why, the line says what is.
    code, out, err, _ = _run(["run", str(root), "--call-speech", "Où est ma commande ?"])
    assert code == 1 and out == "" and err.splitlines()[0] == (
        "error: invalid_request: this bot has calls=Calls.AI: our AI answers the caller, so there is no turn of a call to "
        "play in this code. Play a tool instead: technas run . --tool NAME --arg key=value (the voice itself is not simulated)")
    # Data stays data, and a written message says nothing about calls.
    played = json.loads(_run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42", "--json"])[1])
    assert played["response"] == {"contenu": {"numero": "42", "etat": "en préparation"}} and "calls:" not in json.dumps(played)
    raw = _run(["run", str(root), "--tool", "etat_commande", "--arg", "numero=42", "--raw"])[1]
    assert json.loads(raw) == {"contenu": {"numero": "42", "etat": "en préparation"}}


def test_a_bot_whose_code_answers_says_nothing_more(tmp_path):
    root = _folder(tmp_path)
    out = _run(["run", str(root), "--call-speech", "bonjour"])[1]
    assert "calls: our AI" not in out


# ── The model, the guide and the docs ─────────────────────────────────────────────────────────

def test_the_complete_model_shows_the_option_commented_out():
    model = _templates.PYTHON_MORE
    assert "\n    # calls=Calls.AI,\n" in model and "\n    calls=" not in model
    assert "@bot.on_call_speech" in model            # the model still answers the phone in its own code


def test_the_guide_tells_the_two_modes():
    modes = _guide.CALLS["modes"]
    assert list(modes) == ["summary", "choose", "example", "rules"]         # the keys of the node guide
    assert [one["mode"] for one in modes["choose"]] == ["Calls.CODE", "Calls.AI"] and len(modes["rules"]) == 15
    compile(modes["example"], "guide", "exec")
    said = " ".join(modes["rules"])
    for words in ("declared once, for writing and for voice", "same 8 tools at most as in writing", "plus our hand-off",
                  "ADDED", "@bot.on_call_speech is refused", "leaves on WhatsApp during the call",
                  "hands the caller to your team", "40 tool calls per call", "not simulated",
                  "call.text is what the caller just said", "paid from the AI credits of the account",
                  "the voice says the fallback of the bot and hangs up", "@bot.on_call_keys stays possible"):
        assert words in said, words
    code, out, _, _ = _run(["guide"])
    assert code == 0 and "Your code, or our AI with your tools" in out and "calls=Calls.AI" in out and "\u2014" not in out
    data = json.loads(_run(["guide", "--json"])[1])
    assert data["calls"]["modes"]["example"] == modes["example"]
    limits = {limit["name"]: limit["value"] for limit in data["limits"]}
    assert (limits["call_tools"], limits["call_tool_calls"], limits["call_keys"]) == (8, 40, 32)


def test_a_function_says_when_our_ai_leads_its_calls_and_the_json_of_the_others_does_not_change():
    from technas.cli import _plain
    from technas.functions import Function, Invocation
    assert Function.parse({"name": "accueil", "calls": "ia"}).calls == "ia" == Function.parse({"name": "accueil", "appels": "ia"}).calls
    assert Function.parse({"name": "accueil"}).calls is None and Function.parse({"name": "accueil", "calls": "code"}).calls is None
    assert "calls" not in _plain(Function.parse({"name": "accueil"})) and _plain(Function.parse({"name": "accueil", "calls": "ia"}))["calls"] == "ia"
    from tests.test_cli_calls import FUNCTION
    assert list(_plain(Function.parse(FUNCTION))) == ["name", "runtime", "version", "events", "tools", "timeout_s", "memory_mb",
                                                      "fallback", "updated_at", "versions", "secrets", "instructions"]
    assert "calls" not in {field.name for field in __import__("dataclasses").fields(Invocation)}


def test_invoke_says_what_is_played_when_technas_refuses_a_turn_of_a_call():
    import io
    import httpx
    from technas.cli import main
    from technas.functions import Functions
    from tests.test_cli_calls import SECRET, Piped

    def refuse(status):
        def handler(request):
            return httpx.Response(status, json={"error": {"code": "invalid_request", "message": "this function does not receive call.speech"}})
        stdout, stderr = io.StringIO(), io.StringIO()
        functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
        return main(["invoke", "accueil", "--call-speech", "allô"], functions=functions, stdin=Piped(""), stdout=stdout, stderr=stderr), stderr.getvalue()

    code, err = refuse(422)
    assert code == 1 and err.splitlines()[-1] == (
        "fix: When our AI answers the phone (calls=Calls.AI), no call turn reaches your code. Play a tool of the version in "
        "service: technas invoke accueil --tool NAME --arg KEY=VALUE. The voice itself is not simulated.")
    code, err = refuse(404)
    assert code == 1 and "When our AI answers the phone" not in err


@pytest.mark.parametrize("name, said", [
    ("README.md", ("Two ways to answer the phone", "calls=Calls.AI", "calls=Calls.CODE", "declared once, for writing and",
                   "the same 8 tools at most as in", "ADDED to those of Technas", "40 tool calls per call", "not simulated")),
    ("README.fr.md", ("Deux façons de répondre au téléphone", "calls=Calls.AI", "calls=Calls.CODE", "une seule\nfois, pour l'écrit",
                      "les 8 mêmes outils au plus qu'à l'écrit", "AJOUTÉES à celles de Technas", "40 appels\n  d'outil par appel", "pas simulée")),
    ("AGENTS.md", ("Deux modes d'appel", "calls=Calls.AI", "calls=Calls.CODE", "une seule fois pour l'écrit et pour la voix",
                   "les 8 mêmes outils au plus qu'à l'écrit", "AJOUTÉES à celles de Technas", "40 appels d'outil par appel", "pas simulée")),
    ("llms.txt", ("deux modes d'appel", "calls=Calls.AI", "calls=Calls.CODE", "une fois pour l'écrit et la voix",
                  "les 8 mêmes outils au plus qu'à l'écrit", "AJOUTÉES à celles de Technas", "40 appels d'outil par appel", "ne se simule pas")),
])
def test_the_docs_tell_the_two_modes(name, said):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for words in said:
        assert words in text, f"{name}: {words!r} is missing"
    assert "—" not in text and technas.__version__ == "0.102.0"


def test_a_folder_in_ai_mode_with_a_turn_handler_is_refused_by_check(tmp_path):
    root = _folder(tmp_path, source="from technas.bot import Bot, Calls\nbot = Bot('accueil', calls=Calls.AI)\n"
                                    "bot.on_call_speech(lambda turn: 'Oui.')\nhandle = bot.handle\n")
    code, out, err, _ = _run(["check", str(root)])
    assert code == 1 and "has calls=Calls.AI and @bot.on_call_speech" in out + err
    with pytest.raises(FunctionsError):
        read_manifest(root)
