"""``technas.bot``: the objects a hosted bot is written with, and what they send on the wire."""

from __future__ import annotations

import ast
import asyncio
import json
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Literal, Optional

import pytest

import technas.bot as module
from technas.bot import (Bot, BotError, Choice, Context, Link, Message, MissingSecret, Reply, ReplyError, StateError, Tool,
                         ToolError, ToolResult, Turn)

KEY = "tps_test_pk_demo12345678.whsec_demo"
MESSAGE = {"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Awa"}


def _bot(**options) -> Bot:
    bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.", **options)

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        ctx.log("message from", message.name)
        if not message.text.isdigit():
            return Reply.text(f"Bonjour {message.name} !")
        ctx.state["order"] = message.text
        return (Reply.text(f"Commande {message.text} : en préparation.")
                .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{message.text}")
                .choices("On vous la livre ?", oui="Oui", non="Non"))

    @bot.on_choice("oui")
    def delivery(message: Message, ctx: Context) -> Reply:
        order = ctx.state.pop("order", "?")
        return Reply.text(f"Livraison de la commande {order} notée.")

    @bot.tool
    def etat_commande(numero: str, ctx: Context) -> dict:
        """L'état d'une commande, par son numéro.

        numero: Le numéro de la commande
        """
        return {"numero": numero, "etat": "en préparation", "cle": ctx.secret("CLE_API")}

    return bot


# ── The module travels alone ─────────────────────────────────────────────────────────────────

def test_the_module_needs_nothing_but_the_standard_library():
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    top = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))]
    names = {(n.module or "").split(".")[0] if isinstance(n, ast.ImportFrom) else n.names[0].name.split(".")[0] for n in top}
    assert all(isinstance(n, ast.Import) or n.level == 0 for n in top)             # no relative import: it is copied alone
    if hasattr(sys, "stdlib_module_names"):                                        # Python 3.10 and later
        assert names <= set(sys.stdlib_module_names), names - set(sys.stdlib_module_names)
    # Alone in a folder, with no package installed, it still imports.
    code = f"import sys; sys.path.insert(0, {str(Path(module.__file__).parent)!r}); import bot; print(bot.Bot('ab').name)"
    done = subprocess.run([sys.executable, "-I", "-S", "-c", code], capture_output=True, text=True)
    assert (done.returncode, done.stdout.strip()) == (0, "ab"), done.stderr


# ── Reply: each method and its limits ────────────────────────────────────────────────────────

def test_text_starts_a_reply_and_adds_a_message():
    reply = Reply.text("Un").text("Deux")
    assert reply.to_wire() == {"actions": [{"type": "texte", "texte": "Un"}, {"type": "texte", "texte": "Deux"}]}
    assert reply.texts == ("Un", "Deux") and reply.links == () and reply.offered == () and reply.hands_off is False
    first = Reply.text("Un")
    assert first.text("Deux") is not first and first.texts == ("Un",)        # each call returns a new reply


def test_link_is_a_button_after_a_text():
    reply = Reply.text("Voici").link("Suivre ma commande", button="Ouvrir", url="https://example.com/c/42")
    assert reply.to_wire()["actions"][1] == {"type": "lien", "texte": "Suivre ma commande", "bouton": "Ouvrir",
                                             "url": "https://example.com/c/42"}
    assert reply.links == (Link("Suivre ma commande", "Ouvrir", "https://example.com/c/42"),)
    assert Link("t", button="b", url="https://x.io").to_wire() == {"texte": "t", "bouton": "b", "url": "https://x.io"}


def test_choices_are_one_to_three_buttons_that_end_the_reply():
    reply = Reply.text("Commande prête.").choices("On vous la livre ?", oui="Oui", non="Non")
    assert reply.to_wire()["actions"][-1] == {"type": "choix", "texte": "On vous la livre ?",
                                              "options": [{"id": "oui", "titre": "Oui"}, {"id": "non", "titre": "Non"}]}
    assert reply.offered == (Choice("oui", "Oui"), Choice("non", "Non"))
    assert Reply.choices("Alors ?", Choice("oui", "Oui")).to_wire() == {"actions": [
        {"type": "choix", "texte": "Alors ?", "options": [{"id": "oui", "titre": "Oui"}]}]}


def test_beyond_three_choices_a_whatsapp_list_of_ten_at_most():
    """0.14.0: 4 to 10 choices go out as a WhatsApp list; the wire is the same, the pick comes back the same way."""
    from technas.bot import MAX_BUTTONS, MAX_CHOICES, MAX_LIST_ROW
    assert (MAX_BUTTONS, MAX_CHOICES, MAX_LIST_ROW) == (3, 10, 24)
    ten = [Choice(f"c{i}", f"Réponse {i}") for i in range(10)]
    assert Reply.choices("Laquelle ?", *ten).to_wire() == {"actions": [
        {"type": "choix", "texte": "Laquelle ?", "options": [{"id": f"c{i}", "titre": f"Réponse {i}"} for i in range(10)]}]}
    # three buttons keep what they always accepted, emojis included (the 24 units are a rule of the list only)
    assert len(Reply.choices("q", *[Choice(f"c{i}", "🙂" * 13) for i in range(3)]).offered) == 3
    assert len(Reply.choices("q", *[Choice(f"c{i}", "é" * 20) for i in range(4)]).offered) == 4


def test_handoff_gives_the_conversation_to_a_person():
    reply = Reply.text("Je regarde.").handoff("Un conseiller prend le relais.")
    assert reply.to_wire()["actions"][-1] == {"type": "humain", "texte": "Un conseiller prend le relais."}
    assert reply.hands_off and Reply.handoff("Seul").to_wire() == {"actions": [{"type": "humain", "texte": "Seul"}]}


@pytest.mark.parametrize("build, said", [
    (lambda: Reply.text(""), "empty"),
    (lambda: Reply.text("   "), "empty"),
    (lambda: Reply.text(42), "str"),
    (lambda: Reply.text("x" * 3501), "3,500 at most"),
    (lambda: Reply.text("a").link("t", button="b" * 21, url="https://x.io"), "20 at most"),
    (lambda: Reply.text("a").link("t", button="", url="https://x.io"), "empty"),
    (lambda: Reply.text("a").link("t", button="b", url="http://x.io"), "https://"),
    (lambda: Reply.text("a").link("t", button="b", url="https://x.io/a b"), "https://"),
    (lambda: Reply.text("a").link("1", button="b", url="https://x.io").link("2", button="b", url="https://x.io")
        .link("3", button="b", url="https://x.io"), "2 links at most"),
    (lambda: Reply.text("1").text("2").text("3").text("4").text("5").text("6"), "5 actions at most"),
    (lambda: Reply.choices("q", oui="Oui").text("après"), "Nothing can follow choices"),
    (lambda: Reply.handoff("h").text("après"), "Nothing can follow a hand-off"),
    (lambda: Reply.choices("q"), "1 to 10 choices"),
    (lambda: Reply.choices("q", *[Choice(f"c{i}", str(i)) for i in range(11)]), "1 to 10 choices"),
    (lambda: Reply.choices("q", *[Choice(f"c{i}", "🙂" * 13) for i in range(4)]), "a list"),
    (lambda: Reply.choices("q", Choice("oui", "Oui"), Choice("oui", "Encore")), "its own id"),
    (lambda: Reply.choices("q", Choice("OUI", "Oui")), "lowercase"),
    (lambda: Reply.choices("q", oui="x" * 21), "20 at most"),
    (lambda: Reply.choices("x" * 1001, oui="Oui"), "1,000 at most"),
    (lambda: Reply().to_wire(), "empty reply"),
    (lambda: Reply.of(42), "return a Reply"),
    (lambda: Reply.of({"actions": []}), "return a Reply"),
])
def test_a_reply_over_a_limit_says_which_one_and_what_to_do(build, said):
    with pytest.raises(ReplyError) as caught:
        build()
    assert said in str(caught.value)


def test_a_link_alone_is_refused_because_whatsapp_needs_a_text():
    with pytest.raises(ReplyError) as caught:
        Reply().link("t", button="b", url="https://x.io").to_wire()
    assert "text" in str(caught.value)


def test_a_handler_may_return_a_plain_string():
    assert Reply.of("Bonjour").to_wire() == {"actions": [{"type": "texte", "texte": "Bonjour"}]}
    bot = Bot("salut_bot")
    bot.on_message(lambda message: "Bonjour")
    assert bot.handle(MESSAGE) == {"actions": [{"type": "texte", "texte": "Bonjour"}]}


# ── Tools: the signature is the declaration ──────────────────────────────────────────────────

def _search_bot() -> Bot:
    bot = Bot("boutique")

    @bot.tool
    def chercher(categorie: Literal["sacs", "robes"], prix_max: int = 100, ratio: float = 1.0, neuf: bool = False,
                 note: Optional[str] = None, *, ctx: Context) -> dict:
        """Cherche des produits dans la boutique.

        Ce paragraphe n'est pas envoyé.

        categorie: La catégorie
        prix_max: Le prix maximum
        """
        return {"c": categorie, "p": prix_max, "r": ratio, "n": neuf, "note": note, "f": ctx.function}

    return bot


def test_the_schema_comes_from_the_annotations_the_defaults_and_the_docstring():
    tool = _search_bot().tools[0]
    assert isinstance(tool, Tool) and (tool.name, tool.description) == ("chercher", "Cherche des produits dans la boutique.")
    assert tool.schema() == {
        "type": "object",
        "properties": {
            "categorie": {"type": "string", "description": "La catégorie", "enum": ["sacs", "robes"]},
            "prix_max": {"type": "integer", "description": "Le prix maximum", "default": 100},
            "ratio": {"type": "number", "default": 1.0},
            "neuf": {"type": "boolean", "default": False},
            "note": {"type": "string"},
        },
        "required": ["categorie"],
    }
    assert [p.name for p in tool.parameters if not p.required] == ["prix_max", "ratio", "neuf", "note"]
    assert tool.to_wire() == {"nom": "chercher", "description": tool.description, "parametres": tool.schema()}


def test_optional_without_a_default_is_not_required_and_literal_numbers_are_integers():
    bot = Bot("essai_bot")

    @bot.tool
    def noter(note: Literal[1, 2, 3], commentaire: Optional[str]) -> str:
        """Enregistre la note d'un client."""
        return f"{note} {commentaire}"

    schema = bot.tools[0].schema()
    assert schema["properties"]["note"] == {"type": "integer", "enum": [1, 2, 3]} and schema["required"] == ["note"]
    assert bot.test_tool("noter", note="2").content == "2 None"


def test_a_tool_is_called_with_typed_arguments_and_texts_are_converted():
    bot = _search_bot()
    assert bot.test_tool("chercher", categorie="sacs", prix_max="20", neuf="true", ratio="0.5").content == {
        "c": "sacs", "p": 20, "r": 0.5, "n": True, "note": None, "f": "boutique"}
    assert bot.test_tool("chercher", {"categorie": "robes"}).content["p"] == 100          # the default
    # As the AI calls it: an argument the tool does not have is ignored, not a crash.
    wire = bot.handle({"type": "connector.tool", "outil": "chercher", "arguments": {"categorie": "sacs", "extra": 1}})
    assert wire["contenu"]["c"] == "sacs" and "liens" not in wire


@pytest.mark.parametrize("arguments, said", [
    ({}, "`categorie` is required"),
    ({"categorie": "chaussures"}, "must be one of 'sacs', 'robes'"),
    ({"categorie": "sacs", "prix_max": "abc"}, "`prix_max` must be a whole number"),
    ({"categorie": "sacs", "ratio": "x"}, "`ratio` must be a number"),
    ({"categorie": "sacs", "neuf": "peut-être"}, "`neuf` must be true or false"),
    ({"categorie": "sacs", "inconnu": 1}, "has no parameter `inconnu`"),
])
def test_a_wrong_argument_names_the_tool_and_the_parameter(arguments, said):
    with pytest.raises(ToolError) as caught:
        _search_bot().test_tool("chercher", arguments)
    assert "Tool `chercher`" in str(caught.value) and said in str(caught.value)


def test_an_unknown_tool_lists_the_tools():
    with pytest.raises(ToolError) as caught:
        _search_bot().test_tool("stock")
    assert "has no tool `stock`" in str(caught.value) and "chercher" in str(caught.value)


def test_a_function_that_cannot_be_a_tool_is_refused_when_it_is_declared():
    bot = Bot("essai_bot")

    def untyped(x):
        "Une description assez longue."

    def a_list(x: list):
        "Une description assez longue."

    def no_docstring(x: str):
        pass

    def short(x: str):
        "Court."

    for function, said in ((untyped, "has no type"), (a_list, "annotated list"), (no_docstring, "docstring"),
                           (short, "10 to 600 characters")):
        with pytest.raises(ToolError) as caught:
            bot.tool(function)
        assert said in str(caught.value) and f"Tool `{function.__name__}`" in str(caught.value)
    assert bot.tools == ()


def test_nine_tools_and_two_tools_of_the_same_name_are_refused():
    bot = Bot("essai_bot")

    def make(name: str):
        def function(x: str) -> str:
            "Une description assez longue."
            return x
        function.__name__ = name
        return function

    for i in range(8):
        bot.tool(make(f"outil_{i}"))
    with pytest.raises(ToolError) as caught:
        bot.tool(make("outil_8"))
    assert "8" in str(caught.value)
    other = Bot("autre_bot")
    other.tool(make("un"))
    with pytest.raises(ToolError) as caught:
        other.tool(make("un"))
    assert "`un`" in str(caught.value)


def test_a_tool_result_is_a_dict_a_list_or_a_str_with_two_links_at_most():
    assert ToolResult.of({"a": 1}).to_wire() == {"contenu": {"a": 1}}
    assert ToolResult.of("ok").to_wire() == {"contenu": "ok"} and ToolResult.of([1]).to_wire() == {"contenu": [1]}
    link = Link("Toute la boutique", button="Voir", url="https://example.com/b")
    assert ToolResult({"a": 1}, links=(link,)).to_wire() == {"contenu": {"a": 1}, "liens": [link.to_wire()]}
    chained = ToolResult({"a": 1}).link("Toute la boutique", button="Voir", url="https://example.com/b")
    assert chained == ToolResult({"a": 1}, links=(link,)) and chained.link("x", button="y", url="https://x.io").links[1].button == "y"
    with pytest.raises(ToolError):
        chained.link("2", button="b", url="https://x.io").link("3", button="b", url="https://x.io")
    with pytest.raises(ToolError):
        ToolResult({"a": 1}, links=(link, link, link)).to_wire()
    with pytest.raises(ToolError):
        ToolResult.of(object())


# ── Context ──────────────────────────────────────────────────────────────────────────────────

def test_secret_gives_the_value_or_says_the_command_that_sets_it():
    ctx = Context.local("suivi_commande", secrets={"CLE_API": "s3cr3t"})
    assert ctx.secret("CLE_API") == "s3cr3t" and dict(ctx.secrets) == {"CLE_API": "s3cr3t"}
    with pytest.raises(MissingSecret) as caught:
        ctx.secret("AUTRE")
    error = caught.value
    assert (error.name, error.function, error.command) == ("AUTRE", "suivi_commande", "technas secrets set suivi_commande AUTRE")
    assert error.command in str(error) and "standard input" in str(error) and isinstance(error, BotError)
    assert "s3cr3t" not in repr(ctx) and "s3cr3t" not in str(error)


def test_the_context_wraps_what_the_server_gives():
    raw = SimpleNamespace(function="suivi_commande", version=4, secrets={"CLE_API": "x"}, deadline=1797000003.0,
                          log=lambda *parts: logged.append(parts))
    logged: list = []
    ctx = Context(raw, {**MESSAGE, "timezone": "Europe/Paris", "now": 1797000000, "state": {"step": "a"}})
    assert (ctx.function, ctx.version, ctx.secret("CLE_API"), ctx.deadline) == ("suivi_commande", 4, "x", 1797000003.0)
    ctx.log("une", "ligne")
    assert logged == [("une", "ligne")] and ctx.lines == ("une ligne",)
    assert ctx.state == {"step": "a"} and ctx.timezone == "Europe/Paris"
    assert ctx.now().isoformat() == "2026-12-11T15:40:00+01:00"


def test_now_is_the_time_of_the_person_in_the_time_zone_of_the_bot():
    turn_at: list = []
    bot = Bot("heure_bot", timezone="Africa/Lome")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> str:
        turn_at.append(ctx.now())
        return ctx.now().strftime("%H:%M") + " " + ctx.timezone

    assert bot.test_message("x", now=1797000000).reply.texts == ("14:40 Africa/Lome",)
    assert turn_at[0].utcoffset() == timedelta(0) and turn_at[0].tzinfo is not None
    # timezone=None follows the number of the person: the server gives it in the event.
    free = Bot("libre_bot", timezone=None)
    free.on_message(lambda message, ctx: ctx.now().strftime("%H:%M") + " " + ctx.timezone)
    wire = free.handle({**MESSAGE, "timezone": "Europe/Paris", "now": 1797000000})
    assert wire["actions"][0]["texte"] == "15:40 Europe/Paris"
    assert free.handle({**MESSAGE, "now": 1797000000})["actions"][0]["texte"] == "14:40 UTC"


def test_remaining_counts_down_to_the_deadline():
    ctx = Context.local(timeout=3)
    assert 2.5 < ctx.remaining() <= 3 and ctx.deadline > 0


# ── ctx.state: the memory of the conversation ────────────────────────────────────────────────

def test_state_is_sent_back_when_it_holds_something_and_erased_when_emptied():
    bot = _bot()
    wire = bot.handle({**MESSAGE, "state": {}})
    assert wire["etat"] == {"order": "42"}
    wire = bot.handle({**MESSAGE, "text": "Oui", "choice": "oui", "state": {"order": "42"}})
    assert wire == {"actions": [{"type": "texte", "texte": "Livraison de la commande 42 notée."}], "etat": None}
    wire = bot.handle({**MESSAGE, "text": "bonjour", "state": {}})
    assert "etat" not in wire                                       # empty before, empty after: nothing to say


def test_state_must_be_json_under_4096_bytes_and_stay_a_dict():
    def bot_that(change) -> Bot:
        bot = Bot("etat_bot")

        @bot.on_message
        def answer(message: Message, ctx: Context) -> str:
            change(ctx)
            return "ok"
        return bot

    with pytest.raises(StateError) as caught:
        bot_that(lambda ctx: ctx.state.update(big="x" * 5000)).test_message("x")
    assert "4,096 at most" in str(caught.value)
    with pytest.raises(StateError) as caught:
        bot_that(lambda ctx: ctx.state.update(when=object())).test_message("x")
    assert "JSON" in str(caught.value)
    with pytest.raises(StateError) as caught:
        bot_that(lambda ctx: setattr(ctx, "state", "texte")).test_message("x")
    assert "ctx.state is a dict" in str(caught.value)


# ── Bot: handle on both events, choices, manifest ────────────────────────────────────────────

def test_handle_answers_a_message_and_a_tool_call():
    bot = _bot()
    raw = SimpleNamespace(function="suivi_commande", version=1, secrets={"CLE_API": "k"}, deadline=0, log=lambda *p: None)
    assert bot.handle(MESSAGE, raw) == {
        "actions": [
            {"type": "texte", "texte": "Commande 42 : en préparation."},
            {"type": "lien", "texte": "Suivre ma commande", "bouton": "Ouvrir", "url": "https://example.com/c/42"},
            {"type": "choix", "texte": "On vous la livre ?", "options": [{"id": "oui", "titre": "Oui"}, {"id": "non", "titre": "Non"}]},
        ],
        "etat": {"order": "42"},
    }
    tool = bot.handle({"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}, "from": "228"}, raw)
    assert tool == {"contenu": {"numero": "42", "etat": "en préparation", "cle": "k"}}
    json.dumps(tool)
    with pytest.raises(BotError) as caught:
        bot.handle({"type": "whatsapp.reaction"})
    assert "Unknown event type" in str(caught.value)
    with pytest.raises(BotError) as caught:                     # a status, and no @bot.on_status to hear it
        bot.handle({"type": "whatsapp.status", "status": "read"})
    assert "@bot.on_status" in str(caught.value)


def test_a_choice_goes_to_its_handler_and_an_unhandled_one_to_on_message():
    bot = _bot()
    assert bot.test_message(choice="oui", state={"order": "7"}).reply.texts == ("Livraison de la commande 7 notée.",)
    seen = bot.test_message("Non", choice="non")                    # no @bot.on_choice("non"): on_message receives it
    assert seen.reply.texts == ("Bonjour Test !",)
    only = Bot("choix_bot")
    only.on_choice("oui", "non")(lambda message: f"Vous avez choisi {message.choice}")
    assert only.test_message(choice="non").reply.texts == ("Vous avez choisi non",)
    with pytest.raises(BotError) as caught:
        only.test_message(choice="autre")
    assert '@bot.on_choice("autre")' in str(caught.value)
    with pytest.raises(BotError):
        only.on_choice("OUI")
    with pytest.raises(BotError):
        only.on_choice()


def test_the_message_carries_what_the_server_knows():
    message = Message.from_event({**MESSAGE, "id": "wamid.1", "choice": "oui", "country": "TG", "language": "fr"})
    assert message == Message(text="42", sender="22890000000", name="Awa", choice="oui", id="wamid.1", country="TG", language="fr")
    assert Message.from_event({"type": "whatsapp.message"}) == Message()
    with pytest.raises(Exception):
        message.text = "autre"                                      # frozen


def test_manifest_is_what_deploy_sends():
    manifest = _bot(timeout=4, network=["api.example.com"]).manifest()
    assert manifest == {
        "nom": "suivi_commande", "runtime": "python", "evenements": ["whatsapp.message", "connector.tool"],
        "outils": [{"nom": "etat_commande", "description": "L'état d'une commande, par son numéro.",
                    "parametres": {"type": "object", "properties": {"numero": {"type": "string", "description": "Le numéro de la commande"}},
                                   "required": ["numero"]}}],
        "delai_s": 4, "reseau": ["api.example.com"], "repli": "Un conseiller vous répond dans un instant.",
        "fuseau": "Africa/Lome", "langue": "fr",
    }
    only_messages = Bot("simple_bot", timezone=None, language=None)
    only_messages.on_message(lambda message: "ok")
    assert only_messages.manifest() == {"nom": "simple_bot", "runtime": "python", "evenements": ["whatsapp.message"],
                                        "outils": [], "delai_s": 3, "reseau": []}
    assert "sdk" not in _bot(sdk=True).manifest()                   # the server refuses a key it does not know
    with pytest.raises(BotError) as caught:
        Bot("vide_bot").manifest()
    assert "does nothing yet" in str(caught.value)


@pytest.mark.parametrize("options, said", [
    ({"name": "X"}, "lowercase"), ({"name": "a"}, "lowercase"), ({"timeout": 31}, "1 to 30"), ({"timeout": 0}, "1 to 30"),
    ({"fallback": "x" * 301}, "300 at most"), ({"fallback": ""}, "fallback"), ({"timezone": "Mars/Phobos"}, "time zone"),
    ({"language": "french"}, "language"), ({"network": ["https://api.example.com"]}, "host"),
    ({"network": [f"h{i}.example.com" for i in range(21)]}, "20"), ({"sdk": "yes"}, "True or False"),
])
def test_a_wrong_bot_is_refused_when_it_is_created(options, said):
    with pytest.raises(BotError) as caught:
        Bot(**{"name": "essai_bot", **options})
    assert said in str(caught.value)


def test_a_run_has_30_seconds_at_most_and_6_with_tools():
    slow = Bot("lent_bot", timeout=30)
    slow.on_message(lambda message: "ok")
    assert slow.manifest()["delai_s"] == 30

    def outil(x: str) -> str:
        "Un outil que l'IA appelle."
        return x

    with pytest.raises(ToolError) as caught:
        slow.tool(outil)
    assert "timeout=30" in str(caught.value) and "6 seconds at most" in str(caught.value) and slow.tools == ()
    quick = Bot("vif_bot", timeout=6)
    quick.tool(outil)
    assert quick.manifest()["delai_s"] == 6


def test_an_async_handler_is_awaited():
    bot = Bot("lent_bot")

    @bot.on_message
    async def answer(message: Message) -> Reply:
        await asyncio.sleep(0)
        return Reply.text("fait")

    @bot.tool
    async def outil(x: str) -> dict:
        """Un outil qui attend un peu."""
        return {"x": x}

    assert bot.test_message("x").reply.texts == ("fait",) and bot.test_tool("outil", x="1").content == {"x": "1"}


# ── Tests on your machine ────────────────────────────────────────────────────────────────────

def test_test_message_returns_the_reply_the_state_and_the_logs():
    bot = _bot()
    turn = bot.test_message("42", sender="22899999999", name="Awa")
    assert isinstance(turn, Turn) and turn.state == {"order": "42"} and turn.logs == ("message from Awa",)
    assert turn.reply.texts == ("Commande 42 : en préparation.", "On vous la livre ?")
    assert turn.reply.links[0].url == "https://example.com/c/42" and [c.id for c in turn.reply.offered] == ["oui", "non"]
    assert turn.wire["etat"] == {"order": "42"}
    again = bot.test_message(choice="oui", state=turn.state)        # the next message of the same person
    assert again.reply.texts == ("Livraison de la commande 42 notée.",) and again.state == {}
    seen: list = []
    who = Bot("qui_bot")
    who.on_message(lambda message: seen.append(message) or "ok")
    who.test_message("x", sender="22811111111", country="TG")
    assert (seen[0].sender, seen[0].country, seen[0].language) == ("22811111111", "TG", "fr")


def test_test_tool_gives_secrets_and_a_missing_one_says_what_to_run():
    bot = _bot()
    assert bot.test_tool("etat_commande", numero="42", secrets={"CLE_API": "k"}).content["cle"] == "k"
    with pytest.raises(MissingSecret) as caught:
        bot.test_tool("etat_commande", numero="42")
    assert "technas secrets set suivi_commande CLE_API" in str(caught.value)


# ── ctx.technas: the whole SDK in the bot ────────────────────────────────────────────────────

def _paying_bot(**options) -> Bot:
    bot = Bot("caisse", **options)

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        payment = ctx.technas.pay.payments.create(amount=5000, reference="c-1", customer={"email": "a@example.com", "name": "Awa"},
                                                  return_url="https://example.com/merci")
        return Reply.text("Voici.").link("Payer 5 000 F", button="Payer", url=payment.checkout_url)

    return bot


def test_a_test_gives_a_stand_in_for_ctx_technas():
    asked: list = []
    fake = SimpleNamespace(pay=SimpleNamespace(payments=SimpleNamespace(
        create=lambda **options: asked.append(options) or SimpleNamespace(checkout_url="https://pay.example.com/c-1"))))
    turn = _paying_bot(sdk=True).test_message("payer", technas=fake)
    assert turn.reply.links[0].url == "https://pay.example.com/c-1" and asked[0]["amount"] == 5000
    tools = Bot("outils_bot", sdk=True)

    @tools.tool
    def solde(ctx: Context) -> dict:
        """Le solde du compte marchand."""
        return {"solde": ctx.technas.pay.balance.get()}

    assert tools.test_tool("solde", technas=SimpleNamespace(pay=SimpleNamespace(balance=SimpleNamespace(get=lambda: 12)))).content == {"solde": 12}


def test_ctx_technas_without_sdk_true_says_to_ask_for_it():
    with pytest.raises(BotError) as caught:
        _paying_bot().test_message("payer")
    assert "Bot(…, sdk=True)" in str(caught.value)


def test_ctx_technas_without_the_key_says_how_it_gets_there():
    with pytest.raises(MissingSecret) as caught:
        _paying_bot(sdk=True).test_message("payer")
    said = str(caught.value)
    assert caught.value.name == "TECHNAS_SECRET" and "technas secrets set caisse TECHNAS_SECRET" in said
    assert "technas deploy" in said and "--no-key" in said


def test_ctx_technas_is_the_client_created_once_with_the_key_of_the_bot_and_the_time_left():
    from technas import Technas

    ctx = Context.local("caisse", sdk=True, secrets={"TECHNAS_SECRET": KEY}, timeout=3)
    client = ctx.technas
    assert isinstance(client, Technas) and ctx.technas is client                  # created at the first read, once
    assert 0 < client._options["timeout"] <= 3                                     # never more than what is left
    assert KEY not in repr(client) and KEY not in repr(ctx)
    late = Context.local("caisse", sdk=True, secrets={"TECHNAS_SECRET": KEY}, timeout=0)
    assert late.technas._options["timeout"] == pytest.approx(0.1, abs=0.01)        # a run already over: the shortest wait
    # Not read, not created: a bot that never touches ctx.technas pays nothing for it.
    assert Context.local("caisse", sdk=True)._technas is None


def test_the_object_api_is_typed_all_the_way():
    import inspect

    for cls in (Bot, Reply, Context, Message, Link, Choice, ToolResult, Tool):
        for name, member in vars(cls).items():
            function = member.fget if isinstance(member, property) else getattr(member, "__func__", member)
            if name.startswith("_") or not inspect.isfunction(function):
                continue
            assert "return" in function.__annotations__, f"{cls.__name__}.{name} has no return annotation"


# ── 0.83.0 : a described line, a named list button ───────────────────────────

def test_a_described_choice_makes_a_list_and_the_bot_names_its_button():
    from technas.bot import MAX_LIST_BUTTON, MAX_LIST_DESCRIPTION
    assert (MAX_LIST_DESCRIPTION, MAX_LIST_BUTTON) == (72, 20)
    reply = Reply.choices("Pour aller vite :", Choice("avancement", "Mon avancement", "Où en est mon dossier"),
                          Choice("solde", "Mon solde"), list_button=" Voir les raccourcis ")
    assert reply.to_wire() == {"actions": [{"type": "choix", "texte": "Pour aller vite :", "bouton": "Voir les raccourcis",
                                            "options": [{"id": "avancement", "titre": "Mon avancement",
                                                         "description": "Où en est mon dossier"},
                                                        {"id": "solde", "titre": "Mon solde"}]}]}
    assert reply.offered[0].description == "Où en est mon dossier" and reply.offered[1].description is None


def test_without_a_description_nor_a_button_the_wire_is_what_it_was():
    wire = Reply.choices("Alors ?", Choice("oui", "Oui"), non="Non").to_wire()["actions"][0]
    assert set(wire) == {"type", "texte", "options"} and all(set(o) == {"id", "titre"} for o in wire["options"])
    assert Choice("oui", "Oui") == Choice("oui", "Oui", None)


@pytest.mark.parametrize("description", ["", "   ", "x" * 73, "🙂" * 37, 5])
def test_a_description_out_of_bounds_is_refused_before_it_leaves(description):
    with pytest.raises(ReplyError, match="description"):
        Choice("a", "A", description)


def test_a_description_and_a_button_at_their_bounds_pass():
    assert Choice("a", "A", "x" * 72).description == "x" * 72 and Choice("a", "A", "🙂" * 36).description
    assert Choice("a", "A", "  Où en est mon dossier \n").to_wire()["description"] == "Où en est mon dossier"
    assert Reply.choices("?", Choice("a", "A", "d"), list_button="🙂" * 10).to_wire()["actions"][0]["bouton"] == "🙂" * 10


@pytest.mark.parametrize("button", ["", "  ", "x" * 21, "🙂" * 11, 3])
def test_a_list_button_out_of_bounds_is_refused(button):
    with pytest.raises(ReplyError, match="list_button"):
        Reply.choices("?", Choice("a", "A", "d"), list_button=button)


def test_a_description_makes_the_titles_follow_the_rule_of_a_list():
    assert len(Reply.choices("q", *[Choice(f"c{i}", "🙂" * 13) for i in range(3)]).offered) == 3      # buttons: as before
    with pytest.raises(ReplyError, match="list"):
        Reply.choices("q", Choice("a", "🙂" * 13, "described"), Choice("b", "B"))


def test_technas_dev_shows_the_described_list_and_its_button():
    from technas import _tui
    wire = Reply.choices("Pour aller vite :", Choice("solde", "Mon solde", "Messages et date de fin"),
                         list_button="Voir les raccourcis").to_wire()
    shown = "\n".join(_tui.answer(_tui.Style(), wire))
    assert "list (Voir les raccourcis):" in shown and "1. Mon solde  Messages et date de fin" in shown
    plain = "\n".join(_tui.answer(_tui.Style(), Reply.choices("?", oui="Oui", non="Non").to_wire()))
    assert "list" not in plain                                             # two bare choices stay buttons
