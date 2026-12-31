"""0.94.0: what a bot does in a GROUP of Technas Chat beyond answering it. A part of the answer sent in private
(``reply.privately``, ``Audience``), a silent button, the group closed and opened again, a message kept by a
``Handle`` and replaced (``ctx.update``), and what Technas says of the person who wrote (``sender_is_admin``,
``can_reach_privately``). The same code serves WhatsApp and a private conversation: nothing of it leaves there.
No test here reaches a network."""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import pytest

from technas import functions as module
from technas.bot import (MAX_NOTICE, MAX_UPDATES, Audience, Bot, BotError, Channel, Context, Due, GroupChat, Handle,
                         Message, Reply, ReplyError, Turn)
from technas.functions import EventType, Functions, FunctionsError
from technas.limits import Limit

ROOT = Path(__file__).resolve().parent.parent
GROUP_ID = "tcg-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"
PERSON = "tc-00000000-0000-4000-8000-017840000000"
ADMINS = GroupChat(id=GROUP_ID, name="Classe B1", size=12, sender_is_admin=True, can_reach_privately=True)
MEMBERS = GroupChat(id=GROUP_ID, name="Classe B1", size=12)
QUESTION = Handle("question-3")

Answer = Callable[[Message, Context], Optional[Reply]]


def _bot(answer: Answer, *, due: Optional[Callable[[Due, Context], Optional[Reply]]] = None) -> Bot:
    bot = Bot("examen", channels=[Channel.WHATSAPP, Channel.TELEGRAM, Channel.TECHNAS_CHAT])
    bot.group_chats()
    bot.on_message(answer)
    if due is not None:
        bot.on_due(due)
    return bot


def _in_group(answer: Answer, group: GroupChat = ADMINS, **given: Any) -> Turn:
    return _bot(answer).test_message("@examen", channel=Channel.TECHNAS_CHAT, sender=PERSON, group=group, **given)


def _event(group: Any = None, **more: Any) -> Dict[str, Any]:
    event: Dict[str, Any] = {"type": EventType.TECHNAS_CHAT_MESSAGE.value, "channel": Channel.TECHNAS_CHAT.value,
                             "from": PERSON, "name": "Awa", "text": "@examen"}
    if group is not None:
        event["group"] = group
    return {**event, **more}


def _wire_group(**more: Any) -> Dict[str, Any]:
    return {"id": GROUP_ID, "name": "Classe B1", "size": 12, "addressed": "mention", **more}


def certificate(message: Message, ctx: Context) -> Reply:
    return Reply.text("Podium : Awa, Koffi.").image("https://example.com/b1.png", caption="Ton attestation B1.")


# ── What Technas says of the person who wrote ────────────────────────────────────────────────

def test_the_group_says_whether_the_person_is_an_admin_and_can_be_reached_privately() -> None:
    group = Message.from_event(_event(_wire_group(sender_is_admin=True, can_reach_privately=True))).group
    assert group is not None and group.sender_is_admin is True and group.can_reach_privately is True


@pytest.mark.parametrize("said", [{}, {"sender_is_admin": False, "can_reach_privately": False},
                                  {"sender_is_admin": "true", "can_reach_privately": 1},
                                  {"sender_is_admin": None, "can_reach_privately": None}])
def test_what_technas_did_not_say_is_false(said: Dict[str, Any]) -> None:
    group = GroupChat.from_event(_wire_group(**said))
    assert group is not None and group.sender_is_admin is False and group.can_reach_privately is False


def test_a_group_chat_of_a_try_takes_the_two_and_refuses_what_is_not_a_bool() -> None:
    assert ADMINS.sender_is_admin and ADMINS.can_reach_privately
    assert not MEMBERS.sender_is_admin and not MEMBERS.can_reach_privately
    assert ADMINS.to_wire() == _wire_group(sender_is_admin=True, can_reach_privately=True)
    assert MEMBERS.to_wire() == _wire_group()
    for wrong in ({"sender_is_admin": "yes"}, {"can_reach_privately": 1}):
        with pytest.raises(BotError, match="True or False"):
            GroupChat(**wrong)


def test_the_handler_reads_them_in_a_try() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        group: Optional[GroupChat] = message.group
        assert group is not None
        return Reply.text(f"{group.sender_is_admin}|{group.can_reach_privately}")

    assert _in_group(answer).reply.texts == ("True|True",)
    assert _in_group(answer, MEMBERS).reply.texts == ("False|False",)


# ── A part of the answer in private ──────────────────────────────────────────────────────────

def test_the_audiences_are_constants() -> None:
    assert Audience.GROUP.value == "groupe" and Audience.PRIVATE.value == "prive"
    assert [one.name for one in Audience] == ["GROUP", "PRIVATE", "SENDER"]


def test_privately_marks_what_was_written_before_it_and_leaves_the_sentence_for_the_group() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return certificate(message, ctx).privately(notice="Awa, je te l'ai envoyée en privé.")

    turn = _in_group(answer)
    assert turn.wire["actions"] == [
        {"type": "texte", "texte": "Podium : Awa, Koffi.", "audience": "prive"},
        {"type": "media", "genre": "image", "url": "https://example.com/b1.png", "legende": "Ton attestation B1.",
         "audience": "prive"}]
    assert turn.wire["avis_prive"] == "Awa, je te l'ai envoyée en privé."
    assert turn.reply.audiences == (Audience.PRIVATE, Audience.PRIVATE)
    assert turn.reply.notice == "Awa, je te l'ai envoyée en privé."


def test_what_follows_privately_goes_to_the_group_and_a_try_gives_the_two_parts_apart() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text("Tes erreurs : 3, 7.").privately().text("Podium : Awa, Koffi.")

    turn = _in_group(answer)
    assert turn.wire["actions"] == [{"type": "texte", "texte": "Tes erreurs : 3, 7.", "audience": "prive"},
                                    {"type": "texte", "texte": "Podium : Awa, Koffi."}]
    assert "avis_prive" not in turn.wire          # no sentence given: Technas writes its own
    assert turn.reply.private.texts == ("Tes erreurs : 3, 7.",)
    assert turn.reply.group.texts == ("Podium : Awa, Koffi.",)
    assert turn.reply.audiences == (Audience.PRIVATE, Audience.GROUP)
    assert turn.reply.texts == ("Tes erreurs : 3, 7.", "Podium : Awa, Koffi.")


def test_a_reply_without_privately_says_nothing_of_an_audience() -> None:
    turn = _in_group(certificate)
    assert all("audience" not in action for action in turn.wire["actions"]) and "avis_prive" not in turn.wire
    assert turn.reply.private.actions == () and turn.reply.group.texts == ("Podium : Awa, Koffi.",)


@pytest.mark.parametrize("channel", [Channel.WHATSAPP, Channel.TELEGRAM, Channel.TECHNAS_CHAT])
def test_outside_a_group_privately_changes_nothing(channel: Channel) -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return certificate(message, ctx).privately(notice="Envoyée en privé.")

    bot = _bot(answer)
    plain = _bot(certificate).test_message("bonjour", channel=channel)
    turn = bot.test_message("bonjour", channel=channel)
    assert turn.wire == plain.wire and "audience" not in str(turn.wire) and "avis_prive" not in turn.wire
    assert turn.reply.private.actions == () and turn.reply.notice is None
    assert turn.reply.texts == plain.reply.texts
    served = bot.handle({"type": f"{channel.value}.message", "channel": channel.value, "from": "22890000000",
                         "text": "bonjour"})
    assert served == plain.wire


def test_in_service_the_audience_leaves_only_in_a_group() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text("Ton résultat : 14/20.").privately(notice="Envoyé en privé.")

    bot = _bot(answer)
    assert bot.handle(_event(_wire_group())) == {
        "actions": [{"type": "texte", "texte": "Ton résultat : 14/20.", "audience": "prive"}],
        "avis_prive": "Envoyé en privé."}
    assert bot.handle(_event()) == {"actions": [{"type": "texte", "texte": "Ton résultat : 14/20."}]}


@pytest.mark.parametrize("wrong", ["", "   ", 12, "x" * (MAX_NOTICE + 1)])
def test_the_sentence_left_in_the_group_is_a_short_text(wrong: Any) -> None:
    with pytest.raises(ReplyError, match="notice"):
        Reply.text("x").privately(notice=wrong)
    assert MAX_NOTICE == 200 and Reply.text("x").privately(notice="x" * MAX_NOTICE).notice == "x" * MAX_NOTICE


def test_privately_needs_something_to_send() -> None:
    with pytest.raises(ReplyError, match="privately"):
        Reply().privately()


def test_no_method_lets_the_code_name_who_receives() -> None:
    """Technas knows WHO (the person who wrote); the code only says WHERE. Nothing takes a person or a room."""
    named = {"to", "recipient", "person", "sender", "user", "room", "member", "number", "id", "group", "chat"}
    for method in (Reply.privately, Reply.close_group, Reply.open_group, Reply.keep, Context.update):
        assert not named & set(inspect.signature(method).parameters), method
    assert list(inspect.signature(Reply.privately).parameters) == ["self", "notice"]
    with pytest.raises(TypeError):
        Reply.text("x").privately(PERSON)                                  # type: ignore[misc]
    with pytest.raises(TypeError):
        Reply.text("x").privately(to=PERSON)                               # type: ignore[call-arg]
    wire = Reply.text("x").privately(notice="n").to_wire()
    assert set(wire) == {"actions", "avis_prive"} and set(wire["actions"][0]) == {"type", "texte", "audience"}
    assert PERSON not in str(wire) and GROUP_ID not in str(wire)


def test_a_reply_refuses_an_audience_that_is_not_one() -> None:
    with pytest.raises(ReplyError, match="Audience"):
        Reply(Reply.text("x").actions, audiences=("everyone",))            # type: ignore[arg-type]
    with pytest.raises(ReplyError, match="Audience"):
        Reply(Reply.text("x").actions, audiences=(Audience.GROUP, Audience.PRIVATE))


# ── A silent button ──────────────────────────────────────────────────────────────────────────

def _question(message: Message, ctx: Context) -> Reply:
    return Reply.choices("Question 3 : « marché » ?", a="market", b="shop", silent=True)


def test_a_silent_question_says_so_and_only_in_a_group() -> None:
    turn = _in_group(_question)
    assert turn.wire["actions"] == [{"type": "choix", "texte": "Question 3 : « marché » ?", "silencieux": True,
                                     "options": [{"id": "a", "titre": "market"}, {"id": "b", "titre": "shop"}]}]
    assert turn.reply.silent is True
    private = _bot(_question).test_message("x", channel=Channel.WHATSAPP)
    assert "silencieux" not in private.wire["actions"][0] and private.reply.silent is False
    assert [c.id for c in private.reply.offered] == ["a", "b"]             # an ordinary button there


def test_a_question_is_not_silent_unless_asked_and_silent_is_a_bool() -> None:
    assert "silencieux" not in Reply.choices("?", a="A").to_wire()["actions"][0]
    assert Reply.choices("?", a="A").silent is False
    with pytest.raises(ReplyError, match="silent"):
        Reply.choices("?", a="A", silent="yes")                            # type: ignore[arg-type]


# ── The group closed, then opened again ──────────────────────────────────────────────────────

def test_close_group_and_open_group_start_a_reply_or_follow_one() -> None:
    assert Reply.close_group().to_wire() == {"actions": [{"type": "groupe", "ecriture": "fermee"}]}
    assert Reply.open_group().to_wire() == {"actions": [{"type": "groupe", "ecriture": "ouverte"}]}
    closing = Reply.text("L'examen commence.").close_group()
    assert closing.closes_group and not closing.opens_group
    assert closing.to_wire()["actions"] == [{"type": "groupe", "ecriture": "fermee"},
                                            {"type": "texte", "texte": "L'examen commence."}]
    opening = Reply.text("C'est fini.").choices("Rejouer ?", oui="Oui").open_group()
    assert opening.opens_group and not opening.closes_group
    assert opening.to_wire()["actions"][-1] == {"type": "groupe", "ecriture": "ouverte"}
    assert Reply.close_group().open_group().opens_group                    # the last one said wins
    assert not Reply.text("x").closes_group and not Reply.text("x").opens_group


def test_the_group_is_closed_only_for_an_admin_in_a_group() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text("L'examen commence.").close_group()

    asked = _in_group(answer, ADMINS)
    assert asked.wire["actions"][0] == {"type": "groupe", "ecriture": "fermee"} and asked.reply.closes_group
    refused = _in_group(answer, MEMBERS)
    assert refused.wire["actions"] == [{"type": "texte", "texte": "L'examen commence."}]
    assert not refused.reply.closes_group and any("admin" in line for line in refused.logs)
    private = _bot(answer).test_message("x", channel=Channel.WHATSAPP)
    assert private.wire["actions"] == [{"type": "texte", "texte": "L'examen commence."}] and private.logs == ()
    served = _bot(answer).handle(_event(_wire_group()))
    assert served["actions"] == [{"type": "texte", "texte": "L'examen commence."}]


def test_the_group_action_counts_among_the_five() -> None:
    full = Reply.text("1").text("2").text("3").text("4").text("5")
    with pytest.raises(ReplyError, match="5 actions"):
        full.close_group()


# ── A message kept, then replaced ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["q", "question-3", "q_3", "3", "a" * 40])
def test_a_handle_is_a_short_name(name: str) -> None:
    assert Handle(name).name == name and str(Handle(name)) == name


@pytest.mark.parametrize("wrong", ["", "Question", "-q", "_q", "q 3", "q.3", "é", "a" * 41, 3, None,
                                   "$abc:technas.fr"])
def test_a_malformed_handle_is_refused(wrong: Any) -> None:
    with pytest.raises(BotError, match="Handle"):
        Handle(wrong)


def test_keep_names_the_first_message_of_the_reply() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return _question(message, ctx).keep(QUESTION)

    turn = _in_group(answer)
    assert turn.wire["poignee"] == "question-3" and turn.reply.kept == QUESTION
    for wrong in ("question-3", None, 3):
        with pytest.raises(ReplyError, match="Handle"):
            Reply.text("x").keep(wrong)                                    # type: ignore[arg-type]
    with pytest.raises(ReplyError, match="ONE"):
        Reply.text("x").keep(QUESTION).keep(Handle("other"))


def test_update_replaces_a_message_and_may_be_the_whole_answer() -> None:
    def answer(message: Message, ctx: Context) -> None:
        assert ctx.can_update is True
        ctx.update(QUESTION, Reply.text("6 sur 8 ont répondu."))

    turn = _in_group(answer)
    assert turn.wire == {"actions": [], "modifier": [
        {"poignee": "question-3", "actions": [{"type": "texte", "texte": "6 sur 8 ont répondu."}]}]}
    assert turn.reply.actions == () and [u.handle for u in turn.updates] == [QUESTION]
    assert turn.updates[0].reply.texts == ("6 sur 8 ont répondu.",)


def test_update_goes_with_a_new_message_and_takes_a_question() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        ctx.update(QUESTION, Reply.choices("Question 3 (figée)", a="market"))
        return Reply.text("Question 4 :").keep(Handle("question-4"))

    wire = _in_group(answer).wire
    assert wire["actions"] == [{"type": "texte", "texte": "Question 4 :"}] and wire["poignee"] == "question-4"
    assert wire["modifier"] == [{"poignee": "question-3", "actions": [
        {"type": "choix", "texte": "Question 3 (figée)", "options": [{"id": "a", "titre": "market"}]}]}]


def test_in_service_can_update_is_what_technas_says() -> None:
    seen: List[bool] = []

    def answer(message: Message, ctx: Context) -> Reply:
        seen.append(ctx.can_update)
        ctx.update(QUESTION, Reply.text("7 sur 8 ont répondu."))
        return Reply.text("Noté.").keep(Handle("note"))

    bot = _bot(answer)
    served = bot.handle(_event(_wire_group(), can_update=True))
    assert served["modifier"][0]["poignee"] == "question-3" and served["poignee"] == "note"
    for said in ({}, {"can_update": False}, {"can_update": "true"}, {"can_update": 1}):
        assert bot.handle(_event(_wire_group(), **said)) == {"actions": [{"type": "texte", "texte": "Noté."}]}
    whatsapp = bot.handle({"type": "whatsapp.message", "channel": "whatsapp", "from": "22890000000", "text": "x"})
    assert whatsapp == {"actions": [{"type": "texte", "texte": "Noté."}]}
    assert seen == [True, False, False, False, False, False]


def test_in_service_an_update_that_cannot_leave_is_logged_and_breaks_nothing() -> None:
    lines: List[str] = []

    def answer(message: Message, ctx: Context) -> None:
        ctx.update(QUESTION, Reply.text("7 sur 8."))
        lines.extend(ctx.lines)

    assert _bot(answer).handle(_event(_wire_group())) == {"actions": []}
    assert len(lines) == 1 and "ctx.update" in lines[0] and "can_update" in lines[0]


@pytest.mark.parametrize("channel", [Channel.WHATSAPP, Channel.TELEGRAM])
def test_a_try_refuses_update_where_a_message_cannot_be_replaced(channel: Channel) -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        ctx.update(QUESTION, Reply.text("7 sur 8."))
        return Reply.text("Noté.")

    with pytest.raises(BotError, match="ctx.can_update"):
        _bot(answer).test_message("x", channel=channel)


def test_a_try_on_technas_chat_can_update_and_elsewhere_says_it_cannot() -> None:
    seen: List[bool] = []

    def answer(message: Message, ctx: Context) -> Reply:
        seen.append(ctx.can_update)
        if ctx.can_update:
            ctx.update(QUESTION, Reply.text("7 sur 8."))
        return Reply.text("Noté.").keep(Handle("note"))

    bot = _bot(answer)
    assert "modifier" in bot.test_message("x", channel=Channel.TECHNAS_CHAT).wire
    elsewhere = bot.test_message("x", channel=Channel.WHATSAPP)
    assert "modifier" not in elsewhere.wire and "poignee" not in elsewhere.wire and elsewhere.reply.kept is None
    assert seen == [True, False]


def test_update_takes_a_handle_and_one_text_or_one_question() -> None:
    def trying(reply: Any, handle: Any = QUESTION) -> None:
        def answer(message: Message, ctx: Context) -> Reply:
            ctx.update(handle, reply)
            return Reply.text("x")

        _in_group(answer)

    for wrong in ("question-3", None, {"poignee": "question-3"}):
        with pytest.raises(BotError, match="Handle"):
            trying(Reply.text("x"), wrong)
    for wrong in (Reply.text("a").text("b"), Reply.image("https://example.com/a.png"), Reply.handoff("x"),
                  Reply.text("a").privately(), Reply.text("a").keep(Handle("b")), Reply.text("a").close_group(),
                  Reply.text("a").quote("wamid.1"), Reply.close_group(), "texte", {"actions": []}, None):
        with pytest.raises(BotError, match="ctx.update"):
            trying(wrong)


def test_five_updates_at_most_in_a_turn() -> None:
    def answer(count: int) -> Answer:
        def handler(message: Message, ctx: Context) -> Reply:
            for index in range(count):
                ctx.update(Handle(f"q{index}"), Reply.text("figée"))
            return Reply.text("x")

        return handler

    assert MAX_UPDATES == 5 and len(_in_group(answer(5)).wire["modifier"]) == 5
    with pytest.raises(BotError, match="5"):
        _in_group(answer(6))


def test_a_handler_that_returns_nothing_and_updates_nothing_is_still_refused() -> None:
    def answer(message: Message, ctx: Context) -> None:
        return None

    with pytest.raises(ReplyError, match="returned nothing"):
        _in_group(answer)


def test_a_reminder_updates_a_message_too() -> None:
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text("x")

    def due(due: Due, ctx: Context) -> None:
        ctx.update(QUESTION, Reply.text("Temps écoulé."))

    bot = _bot(answer, due=due)
    played = bot.test_due(channel=Channel.TECHNAS_CHAT)
    assert played.wire["modifier"] == [{"poignee": "question-3", "actions": [{"type": "texte", "texte": "Temps écoulé."}]}]
    with pytest.raises(BotError, match="ctx.can_update"):
        bot.test_due(channel=Channel.WHATSAPP)


# ── The limit of a group ─────────────────────────────────────────────────────────────────────

def test_the_turns_of_a_group_have_their_limit() -> None:
    assert Limit.GROUP_TURNS_PER_HOUR.value == "group_turns_per_hour"
    assert Limit("group_turns_per_hour") is Limit.GROUP_TURNS_PER_HOUR


# ── A tester of Technas Chat ─────────────────────────────────────────────────────────────────

class _Sent(Functions):
    def __init__(self) -> None:
        self.calls: List[Any] = []

    def _send(self, call: Any) -> Any:                                     # type: ignore[override]
        self.calls.append(call)
        return call


def test_a_person_of_technas_chat_is_a_tester_like_a_number() -> None:
    sent = _Sent()
    sent.add_testers("examen", [PERSON, "+228 90 00 00 00"])
    assert sent.calls[0].body == {"numbers": [PERSON, "+228 90 00 00 00"]}
    for wrong in (["tc-123"], ["tcg-" + PERSON[3:]], ["instagram"], [""], [12], []):
        with pytest.raises(FunctionsError):
            sent.add_testers("examen", wrong)                              # type: ignore[arg-type]
    assert len(sent.calls) == 1 and module.MAX_TESTERS_PER_CALL >= 1


# ── The version and what is written about it ─────────────────────────────────────────────────

SAID = ("privately(notice=", "Audience.GROUP", "Audience.PRIVATE", "sender_is_admin", "can_reach_privately",
        "silent=True", "Reply.close_group()", "Reply.open_group()", "Handle(\"question-3\")", "ctx.update(",
        "ctx.can_update", "Limit.GROUP_TURNS_PER_HOUR")


def test_the_version_and_the_changelog_tell_it() -> None:
    import technas

    top = next(part for part in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## ") if part.startswith("0.94.0\n"))
    assert technas.__version__ == "0.100.0" and "technas-node 0.76.0" in top
    for said in SAID + ("turn.reply.private", "turn.reply.group", "turn.updates", "tc-"):
        assert said in top, said
    assert "—" not in top


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_each_document_tells_it_with_typed_objects(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in SAID + ("(0.94.0)", "turn.reply.private", "turn.reply.group",
                        "sender_is_admin=True, can_reach_privately=True)"):
        assert said in text, f"{name}: {said}"


def test_the_guide_for_agents_tells_it() -> None:
    import contextlib
    import io

    from technas.cli import main

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert main(["guide"]) == 0
    text = " ".join(out.getvalue().split())
    for said in ("reply.privately(notice=", "Audience.PRIVATE", "silent=True", "Reply.close_group()", "ctx.can_update",
                 "Handle(\"question-3\")", "sender_is_admin"):
        assert said in text, said
