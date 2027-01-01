"""0.7.0: the same ``Bot`` answers voice calls (``Say``) and steps into the Technas AI, and what it sends on the wire."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any, Dict, Optional

import pytest

import technas.bot as module
from technas.bot import (AfterCall, AiReply, Bot, BotError, CallEnd, CallStart, CallTurn, Context, Decision, Guarded, Hooked,
                         Line, Link, Message, Reply, ReplyError, Say, Spoken, StateError, ToolCall)

COMMON = {"from": "22890000000", "country": "TG", "language": "fr", "timezone": "Africa/Lome", "now": 1797000000, "state": {}}


def _bot(**options: Any) -> Bot:
    bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.", **options)
    bot.instructions("Vouvoie toujours. Ne parle jamais de la concurrence.")

    @bot.on_call_start
    def pick_up(call: CallStart, ctx: Context) -> Say:
        ctx.state["calls"] = ctx.state.get("calls", 0) + 1
        return Say("Bonjour, vous êtes bien à la boutique. Je vous écoute.")

    @bot.on_call_speech
    def listen(turn: CallTurn, ctx: Context) -> Say:
        ctx.log("turn", turn.turn)
        if "conseiller" in turn.text.lower():
            return Say("Je préviens l'équipe, on vous rappelle.").handoff()
        if "au revoir" in turn.text.lower():
            return Say("Merci, à bientôt.").hangup()
        ctx.state["asked"] = turn.text
        return (Say("Votre commande part demain.").text("Le suivi de votre commande :")
                .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))

    @bot.on_call_end
    def after(call: CallEnd, ctx: Context) -> Optional[Reply]:
        ctx.state.clear()
        if call.reason == "silence":
            return None
        return Reply.text(f"Merci pour votre appel ({call.duration} s).")

    @bot.before_reply
    def before(message: Message, ctx: Context) -> Optional[Reply]:
        if message.text.strip().lower() == "horaires":
            return Reply.text("Ouvert de 8 h à 18 h.")
        return None

    @bot.on_tool_call
    def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:
        if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
            ctx.state["refused"] = call.arguments["montant"]
            return call.deny("Un remboursement de plus de 100 est fait par une personne.")
        if call.tool == "livrer":
            return call.replace(express=False)
        return None

    @bot.after_reply
    def sign(reply: AiReply, ctx: Context) -> Optional[str]:
        return None if "sans signature" in reply.question else reply.text + "\n\nBoutique Awa"

    @bot.on_unknown
    def unknown(message: Message, ctx: Context) -> Optional[Reply]:
        if message.reason == "off":
            return None
        return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit.")

    return bot


# ── Say: what the voice says ─────────────────────────────────────────────────────────────────

def test_say_is_a_sentence_that_may_end_the_call_and_send_messages():
    assert Say("Votre commande part demain.").to_wire() == {"dire": "Votre commande part demain."}
    assert Say("Merci, à bientôt.").hangup().to_wire() == {"dire": "Merci, à bientôt.", "fin": "raccrocher"}
    assert Say("On vous rappelle.").handoff().to_wire() == {"dire": "On vous rappelle.", "fin": "humain"}
    say = Say("Je vous envoie le suivi.").text("Le suivi :").link("Suivre", button="Ouvrir", url="https://example.com/c/42")
    assert say.to_wire() == {"dire": "Je vous envoie le suivi.", "actions": [
        {"type": "texte", "texte": "Le suivi :"},
        {"type": "lien", "texte": "Suivre", "bouton": "Ouvrir", "url": "https://example.com/c/42"}]}
    assert (say.sentence, say.texts, say.links, say.hangs_up, say.hands_off) == (
        "Je vous envoie le suivi.", ("Le suivi :",), (Link("Suivre", "Ouvrir", "https://example.com/c/42"),), False, False)
    ended = say.hangup()
    assert ended.hangs_up and ended.texts == say.texts and not say.hangs_up        # each call returns a new Say
    assert Say("Au revoir.").handoff().hands_off
    with pytest.raises(Exception):
        say.sentence = "autre"                                                     # frozen


@pytest.mark.parametrize("build, said", [
    (lambda: Say(""), "a call is never silent"),
    (lambda: Say("   "), "a call is never silent"),
    (lambda: Say(42), "is a str"),
    (lambda: Say("x" * 601), "600 at most"),
    (lambda: Say("Au revoir.").hangup().text("Encore un mot"), "Nothing can follow .hangup()"),
    (lambda: Say("Au revoir.").handoff().link("Suivre", button="Ouvrir", url="https://example.com"), "Nothing can follow .handoff()"),
    (lambda: Say("Au revoir.").hangup().handoff(), "Nothing can follow .hangup()"),
    (lambda: Say("Au revoir.").handoff().hangup(), "Nothing can follow .handoff()"),
    (lambda: Say("Voici.").text("1").text("2").text("3").text("4"), "3 WhatsApp messages at most"),
    (lambda: Say("Voici.").link("a", button="b", url="https://example.com/1").link("a", button="b", url="https://example.com/2")
        .link("a", button="b", url="https://example.com/3"), "2 links at most"),
    (lambda: Say("Voici.").link("a", button="b", url="http://example.com"), "https://"),
    (lambda: Say("Voici.").text(""), "empty"),
    (lambda: Say("Voici.", "transfer"), ".hangup() or"),
    (lambda: Say("Voici.", None, (Reply.choices("Oui ?", oui="Oui").actions[0],)), "texts, links and files only"),
])
def test_a_say_over_a_limit_says_which_one_and_what_to_do(build, said):
    with pytest.raises(ReplyError) as caught:
        build()
    assert said in str(caught.value)


def test_say_has_no_choices_and_no_written_handoff():
    assert not hasattr(Say("x"), "choices")
    assert inspect.signature(Say.handoff).parameters.keys() == {"self"}            # the sentence said IS the hand-off


# ── A call, event by event ───────────────────────────────────────────────────────────────────

def test_handle_answers_the_three_call_events_in_the_wire_format():
    bot = _bot()
    assert bot.handle({"type": "call.start", "call": "k3J9xQ2mLp", **COMMON}) == {
        "dire": "Bonjour, vous êtes bien à la boutique. Je vous écoute.", "etat": {"calls": 1}}
    speech = {"type": "call.speech", "call": "k3J9xQ2mLp", "turn": 3, "elapsed": 42, **COMMON}
    assert bot.handle({**speech, "text": "Où est ma commande ?"}) == {
        "dire": "Votre commande part demain.",
        "actions": [{"type": "texte", "texte": "Le suivi de votre commande :"},
                    {"type": "lien", "texte": "Suivre", "bouton": "Ouvrir", "url": "https://example.com/c/42"}],
        "etat": {"asked": "Où est ma commande ?"}}
    assert bot.handle({**speech, "text": "Merci, au revoir"}) == {"dire": "Merci, à bientôt.", "fin": "raccrocher"}
    assert bot.handle({**speech, "text": "Un conseiller"}) == {"dire": "Je préviens l'équipe, on vous rappelle.", "fin": "humain"}
    end = {"type": "call.end", "call": "k3J9xQ2mLp", "reason": "hangup", "duration": 95, "turns": 6,
           "transcript": [{"who": "caller", "text": "Allô"}, {"who": "bot", "text": "Bonjour"}], **COMMON}
    assert bot.handle({**end, "state": {"asked": "x"}}) == {
        "actions": [{"type": "texte", "texte": "Merci pour votre appel (95 s)."}], "etat": None}
    assert bot.handle({**end, "reason": "silence"}) == {}                          # nothing sent, memory untouched


def test_the_call_objects_carry_what_the_server_knows_and_are_frozen():
    seen: Dict[str, Any] = {}
    bot = Bot("ecoute")
    bot.on_call_start(lambda call: seen.update(start=call) or "Bonjour, je vous écoute.")
    bot.on_call_speech(lambda turn: seen.update(turn=turn) or "Oui.")
    bot.on_call_end(lambda call: seen.update(end=call))
    bot.handle({"type": "call.start", "call": "abc", **COMMON})
    bot.handle({"type": "call.speech", "call": "abc", "text": "Allô", "turn": 2, "elapsed": 7, **COMMON})
    bot.handle({"type": "call.end", "call": "abc", "reason": "limit", "duration": 600, "turns": 9,
                "transcript": [{"who": "caller", "text": "Allô"}, {"who": "bot", "text": "Oui."}], **COMMON})
    assert seen["start"] == CallStart(id="abc", sender="22890000000", country="TG", language="fr")
    assert seen["turn"] == CallTurn(text="Allô", id="abc", turn=2, elapsed=7, sender="22890000000", country="TG", language="fr")
    assert seen["end"] == CallEnd(id="abc", reason="limit", duration=600, turns=9, sender="22890000000",
                                  transcript=(Line("caller", "Allô"), Line("bot", "Oui.")))
    for value in seen.values():
        with pytest.raises(Exception):
            value.id = "autre"
    # An event that leaves fields out is read with the defaults the server uses.
    bot.handle({"type": "call.speech"})
    assert (seen["turn"].turn, seen["turn"].elapsed, seen["turn"].text, seen["turn"].country) == (1, 0, "", None)
    bot.handle({"type": "call.end"})
    assert (seen["end"].reason, seen["end"].duration, seen["end"].transcript) == ("hangup", 0, ())


def test_a_str_is_a_say_and_nothing_is_never_an_answer_to_a_caller():
    bot = Bot("ecoute")
    answers = {"rien": None, "vide": "", "reply": Reply.text("écrit"), "nombre": 42}
    bot.on_call_speech(lambda turn: answers.get(turn.text, "Bien noté."))
    assert bot.test_call_speech("bonjour").say == Say("Bien noté.")
    for text, said in (("rien", "a call is never silent"), ("vide", "a call is never silent"),
                       ("reply", "return a Say"), ("nombre", "returned a int")):
        with pytest.raises(ReplyError) as caught:
            bot.test_call_speech(text)
        assert said in str(caught.value), text


@pytest.mark.parametrize("greeting, said", [
    ("Ok", "3 to 400 characters"),
    ("x" * 401, "3 to 400 characters"),
    (Say("Bonjour.").hangup(), "one sentence"),
    (Say("Bonjour.").text("Notre catalogue"), "one sentence"),
    (None, "a call is never silent"),
])
def test_the_greeting_is_one_sentence_of_3_to_400_characters(greeting, said):
    bot = Bot("ecoute")
    bot.on_call_start(lambda call: greeting)
    bot.on_call_speech(lambda turn: "Oui.")
    with pytest.raises(ReplyError) as caught:
        bot.handle({"type": "call.start"})
    assert said in str(caught.value)
    assert Bot("ecoute2").on_call_start(lambda call: "Oui") is not None


def test_a_greeting_of_exactly_3_and_400_characters_passes():
    greetings = iter(("Oui", "x" * 400))
    bot = Bot("ecoute")
    bot.on_call_start(lambda call: next(greetings))
    bot.on_call_speech(lambda turn: "Oui.")
    assert bot.test_call_start().say.sentence == "Oui" and bot.test_call_start().say.sentence == "x" * 400


@pytest.mark.parametrize("returned, said", [
    (Say("Merci."), "the call is over"),
    (Reply.choices("Content ?", oui="Oui"), "texts, links and files only"),
    (Reply.handoff("Un conseiller vous écrit."), "texts, links and files only"),
    (Reply.text("1").text("2").text("3").text("4"), "3 WhatsApp messages at most"),
    (42, "returned a int"),
])
def test_after_a_call_the_bot_sends_three_texts_and_links_at_most(returned, said):
    bot = Bot("ecoute")
    bot.on_call_speech(lambda turn: "Oui.")
    bot.on_call_end(lambda call: returned)
    with pytest.raises(ReplyError) as caught:
        bot.handle({"type": "call.end"})
    assert said in str(caught.value)


def test_after_a_call_a_str_is_a_text_and_three_messages_pass():
    bot = Bot("ecoute")
    bot.on_call_speech(lambda turn: "Oui.")
    bot.on_call_end(lambda call: "Merci pour votre appel." if call.reason == "hangup"
                    else Reply.text("1").text("2").link("3", button="Ouvrir", url="https://example.com"))
    assert bot.handle({"type": "call.end"}) == {"actions": [{"type": "texte", "texte": "Merci pour votre appel."}]}
    assert len(bot.handle({"type": "call.end", "reason": "bot"})["actions"]) == 3


# ── The Technas AI: the four steps ───────────────────────────────────────────────────────────

def test_handle_answers_the_four_ai_events_in_the_wire_format():
    bot = _bot()
    before = {"type": "ai.before_reply", **COMMON}
    assert bot.handle({**before, "text": "Horaires"}) == {"actions": [{"type": "texte", "texte": "Ouvert de 8 h à 18 h."}]}
    assert bot.handle({**before, "text": "Où est ma commande ?"}) == {"passer": True}

    tool = {"type": "ai.tool_call", "text": "Remboursez-moi", **COMMON}
    assert bot.handle({**tool, "tool": "rembourser", "arguments": {"montant": 150}}) == {
        "decision": "refuser", "raison": "Un remboursement de plus de 100 est fait par une personne.", "etat": {"refused": 150}}
    assert bot.handle({**tool, "tool": "rembourser", "arguments": {"montant": 50}}) == {"decision": "permettre"}
    assert bot.handle({**tool, "tool": "livrer", "arguments": {"ville": "Lomé", "express": True}}) == {
        "decision": "modifier", "arguments": {"ville": "Lomé", "express": False}}
    assert bot.handle({**tool, "tool": "agenda__creer"}) == {"decision": "permettre"}   # no arguments at all

    after = {"type": "ai.after_reply", "reply": "Elle part demain.", "tools": ["etat_commande"], **COMMON}
    assert bot.handle({**after, "text": "Où est ma commande ?"}) == {
        "actions": [{"type": "texte", "texte": "Elle part demain.\n\nBoutique Awa"}]}
    assert bot.handle({**after, "text": "sans signature"}) == {"passer": True}

    unknown = {"type": "ai.unknown", "text": "Vous livrez sur Mars ?", **COMMON}
    assert bot.handle({**unknown, "reason": "unknown"}) == {"actions": [
        {"type": "texte", "texte": "Je note votre question."}, {"type": "humain", "texte": "Un conseiller vous écrit."}]}
    assert bot.handle({**unknown, "reason": "off"}) == {"passer": True}
    # The memory travels in every answer: kept when it holds something, as for a written message.
    assert bot.handle({**before, "text": "x", "state": {"order": "42"}}) == {"passer": True, "etat": {"order": "42"}}


def test_the_ai_objects_carry_what_the_server_knows():
    seen: Dict[str, Any] = {}
    bot = Bot("garde")
    bot.before_reply(lambda message: seen.update(before=message))
    bot.on_tool_call(lambda call: seen.update(call=call))
    bot.after_reply(lambda reply: seen.update(after=reply))
    bot.on_unknown(lambda message: seen.update(unknown=message))
    bot.handle({"type": "ai.before_reply", "text": "Bonjour", "name": "Awa", **COMMON})
    bot.handle({"type": "ai.tool_call", "tool": "etat_commande", "arguments": {"numero": "42", "options": {"a": [1]}},
                "text": "Ma commande ?", **COMMON})
    bot.handle({"type": "ai.after_reply", "text": "Ma commande ?", "reply": "Demain.", "tools": ["etat_commande"], **COMMON})
    bot.handle({"type": "ai.unknown", "text": "Mars ?", "reason": "no_credits", **COMMON})
    assert seen["before"] == Message(text="Bonjour", sender="22890000000", name="Awa", country="TG", language="fr")
    assert seen["before"].reason is None
    call = seen["call"]
    assert (call.tool, dict(call.arguments), call.text, call.sender) == (
        "etat_commande", {"numero": "42", "options": {"a": [1]}}, "Ma commande ?", "22890000000")
    with pytest.raises(TypeError):
        call.arguments["numero"] = "43"                                            # read-only: change with call.replace
    assert seen["after"] == AiReply(text="Demain.", question="Ma commande ?", tools=("etat_commande",), sender="22890000000")
    assert (seen["unknown"].text, seen["unknown"].reason) == ("Mars ?", "no_credits")


def test_a_tool_call_is_allowed_denied_or_replaced():
    call = ToolCall("rembourser", {"commande": "42", "montant": 150}, "Remboursez-moi")
    assert call.allow() == Decision() and call.allow().allowed and call.allow().to_wire() == {"decision": "permettre"}
    denied = call.deny("Trop élevé.")
    assert (denied.denied, denied.reason, denied.to_wire()) == (True, "Trop élevé.", {"decision": "refuser", "raison": "Trop élevé."})
    named = call.replace(montant=50)                               # the named argument changes, the others stay
    assert named.replaced and named.arguments == {"commande": "42", "montant": 50}
    # Both ways of writing are laid over the arguments of the AI: nothing the AI chose is lost.
    given = call.replace({"montant": 50})
    assert given == named and given.to_wire() == {"decision": "modifier", "arguments": {"commande": "42", "montant": 50}}
    assert call.replace({"motif": "geste"}).arguments == {"commande": "42", "montant": 150, "motif": "geste"}   # one more
    assert call.replace({"montant": 50}, commande="43").arguments == {"commande": "43", "montant": 50}
    assert call.replace({"montant": 50}, montant=20).arguments["montant"] == 20        # a named argument has the last word
    assert dict(call.arguments) == {"commande": "42", "montant": 150}              # the call itself never changes


@pytest.mark.parametrize("decide, said", [
    (lambda call: call.deny(""), "the AI needs it"),
    (lambda call: call.deny("x" * 301), "300 at most"),
    (lambda call: call.deny(42), "is a str"),
    (lambda call: call.replace(), "needs what to change"),
    (lambda call: call.replace(["montant"]), "are an object"),
    (lambda call: call.replace(montant=object()), "must be JSON"),
    (lambda call: Decision("peut-être"), "call.allow()"),
    (lambda call: Decision("allow", reason="x"), "Only call.deny"),
    (lambda call: Decision("deny", "x", {"a": 1}), "Only call.replace"),
])
def test_a_wrong_decision_says_what_to_write(decide, said):
    with pytest.raises(BotError) as caught:
        decide(ToolCall("rembourser", {"montant": 150}))
    assert said in str(caught.value)


def test_the_guard_returns_a_decision_or_nothing():
    bot = Bot("garde")
    bot.on_tool_call(lambda call: {"oui": True, "non": False, "texte": "permettre"}.get(call.tool))
    assert bot.test_tool_call("autre").decision.allowed                            # None allows
    for tool in ("oui", "non", "texte"):
        with pytest.raises(BotError) as caught:
            bot.test_tool_call(tool)
        assert "return call.allow(), call.deny(" in str(caught.value)


@pytest.mark.parametrize("decorator", ["before_reply", "after_reply", "on_unknown"])
def test_the_steps_into_the_ai_send_texts_links_and_a_handoff_but_no_choices(decorator):
    answers = {"choix": Reply.choices("Content ?", oui="Oui"), "vide": "", "nombre": 42, "say": Say("Bonjour."),
               "six": Reply.text("1"), "plein": Reply.text("1").text("2").link("3", button="Ouvrir", url="https://example.com")
               .text("4").handoff("5"), "texte": "Bonjour."}
    bot = Bot("garde")
    getattr(bot, decorator)(lambda subject: answers[getattr(subject, "question", "") or subject.text])
    play = {"before_reply": bot.test_before_reply, "on_unknown": bot.test_unknown,
            "after_reply": lambda text: bot.test_after_reply("réponse", question=text)}[decorator]
    assert play("texte").reply == Reply.text("Bonjour.") and not play("texte").passed
    assert [action["type"] for action in play("plein").wire["actions"]] == ["texte", "texte", "lien", "texte", "humain"]
    for text, said in (("choix", "No .choices("), ("vide", "empty"), ("nombre", "returned a int"), ("say", "nobody is on a call")):
        with pytest.raises(ReplyError) as caught:
            play(text)
        assert said in str(caught.value), text


# ── Declaring: what is refused at import ─────────────────────────────────────────────────────

def test_the_manifest_adds_the_events_of_the_handlers_declared_and_the_instructions():
    manifest = _bot().manifest()
    assert manifest["evenements"] == ["call.start", "call.speech", "call.end", "ai.before_reply", "ai.tool_call",
                                      "ai.after_reply", "ai.unknown"]
    assert manifest["consignes"] == "Vouvoie toujours. Ne parle jamais de la concurrence."
    assert (manifest["outils"], manifest["delai_s"]) == ([], 3)

    mixed = Bot("mixte")
    mixed.on_message(lambda message: "ok")
    mixed.on_call_speech(lambda turn: "Oui.")
    mixed.on_unknown(lambda message: None)
    assert mixed.manifest()["evenements"] == ["whatsapp.message", "call.speech", "ai.unknown"]
    assert "consignes" not in mixed.manifest()

    only_instructions = Bot("consignes")
    only_instructions.instructions("Vouvoie toujours.")
    with pytest.raises(BotError) as caught:
        only_instructions.manifest()
    assert "does nothing yet" in str(caught.value) and "bot.instructions(…) alone" in str(caught.value)


@pytest.mark.parametrize("alone", ["on_call_start", "on_call_end"])
def test_a_call_handler_without_on_call_speech_is_refused(alone):
    bot = Bot("ecoute")
    getattr(bot, alone)(lambda call: "Bonjour, je vous écoute.")
    with pytest.raises(BotError) as caught:
        bot.manifest()
    assert f"@bot.{alone} and no @bot.on_call_speech" in str(caught.value)
    bot.on_call_speech(lambda turn: "Oui.")                                        # the order does not matter
    assert "call.speech" in bot.manifest()["evenements"]


@pytest.mark.parametrize("text, said", [("", "is empty"), ("   ", "is empty"), ("x" * 2001, "2,000 at most"), (42, "is a str")])
def test_instructions_are_one_text_of_1_to_2000_characters_given_once(text, said):
    bot = Bot("consignes")
    with pytest.raises(BotError) as caught:
        bot.instructions(text)
    assert said in str(caught.value) and "bot.instructions(…)" in str(caught.value)
    bot.instructions("x" * 2000)
    with pytest.raises(BotError) as caught:
        bot.instructions("Encore.")
    assert "ONCE" in str(caught.value)


@pytest.mark.parametrize("decorator", list(dict(module._HOOKS.values())))
def test_a_bot_with_a_call_or_an_ai_step_has_6_seconds_at_most(decorator):
    slow = Bot("lent", timeout=7)
    with pytest.raises(BotError) as caught:
        getattr(slow, decorator)(lambda subject: None)
    assert "timeout=7" in str(caught.value) and "6 seconds at most" in str(caught.value) and f"@bot.{decorator}" in str(caught.value)
    quick = Bot("vif", timeout=6)
    getattr(quick, decorator)(lambda subject: None)
    with pytest.raises(BotError) as caught:
        getattr(quick, decorator)(lambda subject: None)
    assert f"ONE @bot.{decorator}" in str(caught.value)


def test_a_handler_written_wrong_is_refused_where_it_is_declared():
    bot = Bot("ecoute")
    with pytest.raises(BotError) as caught:
        bot.on_call_speech(lambda: "Oui.")
    assert "takes the turn, then optionally the context" in str(caught.value) and "turn: CallTurn, ctx: Context) -> Say" in str(caught.value)
    with pytest.raises(BotError) as caught:
        bot.on_tool_call("garder")
    assert "@bot.on_tool_call (without parentheses)" in str(caught.value)
    with pytest.raises(BotError) as caught:
        bot.after_reply(lambda ctx, reply: None)
    assert "written last" in str(caught.value)


def test_an_event_without_its_handler_names_the_decorator_to_add():
    bot = Bot("message")
    bot.on_message(lambda message: "ok")
    for event, decorator in (("call.start", "on_call_start"), ("call.speech", "on_call_speech"), ("call.end", "on_call_end"),
                             ("ai.before_reply", "before_reply"), ("ai.tool_call", "on_tool_call"),
                             ("ai.after_reply", "after_reply"), ("ai.unknown", "on_unknown")):
        with pytest.raises(BotError) as caught:
            bot.handle({"type": event})
        assert f"received {event} and has no @bot.{decorator}" in str(caught.value)
    with pytest.raises(BotError) as caught:
        bot.handle({"type": "call.transfer"})
    assert "Unknown event type 'call.transfer'" in str(caught.value) and "ai.unknown" in str(caught.value)


# ── The context is the same everywhere ───────────────────────────────────────────────────────

def test_state_secrets_and_ctx_technas_work_in_every_new_handler():
    fake = SimpleNamespace(llm=SimpleNamespace(chat=lambda messages: SimpleNamespace(content="dit par l'IA")),
                           speech="speech", pay="pay", whatsapp="whatsapp")
    bot = Bot("partout", sdk=True)

    def use(subject: Any, ctx: Context) -> Any:
        ctx.state["runs"] = ctx.state.get("runs", 0) + 1
        ctx.state["key"] = ctx.secret("CLE_API")
        ctx.state["said"] = ctx.technas.llm.chat(messages=[]).content
        assert (ctx.technas.speech, ctx.technas.pay, ctx.technas.whatsapp) == ("speech", "pay", "whatsapp")
        ctx.log("ran")
        return None if isinstance(subject, (CallEnd, ToolCall, Message, AiReply)) else "Bien noté."

    for decorator, _ in module._HOOKS.values():
        getattr(bot, decorator)(use)
    options: Dict[str, Any] = {"secrets": {"CLE_API": "k"}, "technas": fake, "state": {"runs": 4}}
    played = [bot.test_call_start(**options), bot.test_call_speech("Allô", **options), bot.test_call_end(**options),
              bot.test_before_reply("x", **options), bot.test_tool_call("outil", **options),
              bot.test_after_reply("x", **options), bot.test_unknown("x", **options)]
    for result in played:
        assert result.state == {"runs": 5, "key": "k", "said": "dit par l'IA"} and result.logs == ("ran",)
        assert result.wire["etat"] == result.state
    # Without sdk=True, ctx.technas says how to get it, in a call as in a message.
    light = Bot("leger")
    light.on_call_speech(lambda turn, ctx: ctx.technas.llm and "x")
    with pytest.raises(BotError) as caught:
        light.test_call_speech("Allô")
    assert "sdk=True" in str(caught.value)


def test_a_memory_that_cannot_be_kept_is_refused_in_a_call_too():
    bot = Bot("memoire")

    @bot.on_call_speech
    def listen(turn: CallTurn, ctx: Context) -> str:
        ctx.state["trop"] = "x" * 5000
        return "Oui."

    with pytest.raises(StateError) as caught:
        bot.test_call_speech("Allô")
    assert "4,096" in str(caught.value)


def test_an_async_handler_is_awaited_in_a_call_and_in_a_step():
    bot = Bot("asynchrone")

    @bot.on_call_speech
    async def listen(turn: CallTurn, ctx: Context) -> Say:
        return Say("Oui.")

    @bot.on_tool_call
    async def guard(call: ToolCall) -> Decision:
        return call.deny("Non.")

    assert bot.handle({"type": "call.speech"}) == {"dire": "Oui."}
    assert bot.handle({"type": "ai.tool_call", "tool": "x"}) == {"decision": "refuser", "raison": "Non."}


# ── Trying on the machine ────────────────────────────────────────────────────────────────────

def test_the_local_tries_return_typed_results():
    bot = _bot()
    start = bot.test_call_start(sender="22891111111", state={"calls": 2})
    assert isinstance(start, Spoken) and start.say.sentence.startswith("Bonjour") and start.state == {"calls": 3}
    assert start.wire == {"dire": "Bonjour, vous êtes bien à la boutique. Je vous écoute.", "etat": {"calls": 3}}

    spoken = bot.test_call_speech("Où est ma commande ?", turn=2, elapsed=12, state=start.state)
    assert isinstance(spoken, Spoken) and spoken.say.texts == ("Le suivi de votre commande :",) and spoken.logs == ("turn 2",)
    assert spoken.state == {"calls": 3, "asked": "Où est ma commande ?"}
    assert bot.test_call_speech("au revoir").say.hangs_up and bot.test_call_speech("un conseiller").say.hands_off

    after = bot.test_call_end(reason="bot", duration=95, turns=2, state=spoken.state,
                              transcript=[("caller", "Allô"), Line("bot", "Bonjour"), {"who": "caller", "text": "Merci"}])
    assert isinstance(after, AfterCall) and after.reply.texts == ("Merci pour votre appel (95 s).",) and after.state == {}
    assert after.wire["etat"] is None
    silent = bot.test_call_end(reason="silence")
    assert (silent.reply, silent.wire) == (None, {})

    assert isinstance(bot.test_before_reply("horaires"), Hooked)
    assert bot.test_before_reply("horaires").reply.texts == ("Ouvert de 8 h à 18 h.",) and not bot.test_before_reply("horaires").passed
    passed = bot.test_before_reply("autre chose")
    assert (passed.passed, passed.reply, passed.wire) == (True, None, {"passer": True})

    guarded = bot.test_tool_call("rembourser", montant=150, question="Remboursez-moi")
    assert isinstance(guarded, Guarded) and guarded.decision.denied and guarded.state == {"refused": 150}
    assert bot.test_tool_call("rembourser", {"montant": 20}).decision.allowed
    assert bot.test_tool_call("livrer", {"ville": "Lomé"}, express=True).decision.arguments == {"ville": "Lomé", "express": False}

    signed = bot.test_after_reply("Elle part demain.", question="Où est ma commande ?", tools=["etat_commande"])
    assert signed.reply.texts == ("Elle part demain.\n\nBoutique Awa",)
    assert bot.test_after_reply("Bonjour.", question="sans signature").passed

    assert bot.test_unknown("Mars ?").reply.hands_off and bot.test_unknown("Mars ?", reason="off").passed


@pytest.mark.parametrize("play, said", [
    (lambda bot: bot.test_call_end(reason="ennui"), "a call ends with one of hangup, silence, bot, handoff, limit, error"),
    (lambda bot: bot.test_call_end(transcript=["Allô"]), "transcript is a list"),
    (lambda bot: bot.test_call_end(transcript=[("client", "Allô")]), "\"caller\" or \"bot\""),
    (lambda bot: bot.test_unknown("x", reason="fatigue"), "one of unknown, unavailable, no_credits, off"),
    (lambda bot: bot.test_tool_call(""), "Name the tool"),
    (lambda bot: bot.test_after_reply("x", tools="etat_commande"), "tools is a list"),
])
def test_a_wrong_local_try_says_what_to_write(play, said):
    with pytest.raises(BotError) as caught:
        play(_bot())
    assert said in str(caught.value)


def test_the_new_objects_are_exported_typed_and_documented():
    for name in ("Say", "CallStart", "CallTurn", "CallEnd", "Line", "ToolCall", "Decision", "AiReply", "Spoken", "AfterCall",
                 "Hooked", "Guarded", "MAX_SAY", "MIN_GREETING", "MAX_GREETING", "MAX_CALL_MESSAGES", "MAX_DENY_REASON",
                 "MAX_INSTRUCTIONS", "MAX_HOOK_TIMEOUT", "CALL_REASONS", "UNKNOWN_REASONS"):
        assert name in module.__all__ and hasattr(module, name), name
    assert (module.MAX_SAY, module.MIN_GREETING, module.MAX_GREETING, module.MAX_CALL_MESSAGES, module.MAX_DENY_REASON,
            module.MAX_INSTRUCTIONS, module.MAX_HOOK_TIMEOUT) == (600, 3, 400, 3, 300, 2000, 6)
    for cls in (Bot, Say, ToolCall, Decision, CallStart, CallTurn, CallEnd, AiReply):
        assert cls.__doc__
        for name, member in vars(cls).items():
            function = member.fget if isinstance(member, property) else getattr(member, "__func__", member)
            if name.startswith("_") or not inspect.isfunction(function):
                continue
            assert "return" in function.__annotations__, f"{cls.__name__}.{name} has no return annotation"
            assert function.__doc__ or cls is Bot or name == "from_event", f"{cls.__name__}.{name} has no docstring"
    for name in [decorator for decorator, _ in module._HOOKS.values()] + ["test_call_start", "test_call_speech", "test_call_end", "test_before_reply", "test_tool_call",
                                                                         "test_after_reply", "test_unknown", "instructions"]:
        assert getattr(Bot, name).__doc__, name
    # The instructions add to the rules of Technas: the docstring says so, and never offers to replace them.
    said = Bot.instructions.__doc__
    assert "ADDED after the rules of Technas" in said and "never replace" in said
