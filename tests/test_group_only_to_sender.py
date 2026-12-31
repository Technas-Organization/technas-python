"""0.99.0: in a group of Technas Chat, a message shown to the person who wrote and to nobody else
(``reply.only_to_sender``, ``Audience.SENDER``, ``message.group.can_show_to_sender``). Where Technas cannot show it, it
leaves in private: never to the group. No test here reaches a network."""

from __future__ import annotations

import inspect
from typing import Any, Callable, Optional

import pytest

from technas.bot import (Audience, Bot, BotError, Channel, Context, GroupChat, Handle, Message, Reply, ReplyError, Turn)

GROUP_ID = "tcg-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"
PERSON = "tc-00000000-0000-4000-8000-017840000000"


def _group(shows: Optional[bool]) -> GroupChat:
    return GroupChat(id=GROUP_ID, name="Classe B1", size=12, can_show_to_sender=shows)


def _turn(answer: Callable[[Message, Context], Reply], shows: Optional[bool] = True) -> Turn:
    bot = Bot("examen", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
    bot.group_chats()
    bot.on_message(answer)
    return bot.test_message("@examen", channel=Channel.TECHNAS_CHAT, sender=PERSON, group=_group(shows))


def mark(message: Message, ctx: Context) -> Reply:
    return Reply.text("14 sur 20.").only_to_sender(notice="Awa, ta note t'attend en privé.").text("Question suivante !")


def test_what_was_written_before_it_is_for_the_person_and_the_rest_for_the_group() -> None:
    turn = _turn(mark)
    assert turn.wire["actions"] == [{"type": "texte", "texte": "14 sur 20.", "audience": "auteur"},
                                    {"type": "texte", "texte": "Question suivante !"}]
    assert turn.wire["avis_prive"] == "Awa, ta note t'attend en privé."
    assert turn.reply.audiences == (Audience.SENDER, Audience.GROUP)
    assert turn.reply.to_sender.texts == ("14 sur 20.",)
    assert turn.reply.group.texts == ("Question suivante !",)
    assert turn.reply.private.texts == ()


def test_technas_says_it_cannot_and_decides_itself() -> None:
    assert _turn(mark, False).wire["actions"][0]["audience"] == "auteur"


def test_a_technas_that_does_not_know_it_receives_a_private_part_never_one_for_the_group() -> None:
    turn = _turn(mark, None)
    assert turn.wire["actions"][0]["audience"] == "prive"
    assert turn.reply.private.texts == ("14 sur 20.",) and turn.reply.to_sender.texts == ()
    assert turn.wire["avis_prive"] == "Awa, ta note t'attend en privé."


def test_outside_a_group_the_same_code_answers_as_before() -> None:
    bot = Bot("examen", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
    bot.on_message(mark)
    for channel in (Channel.WHATSAPP, Channel.TECHNAS_CHAT):
        turn = bot.test_message("note", channel=channel)
        assert all("audience" not in action for action in turn.wire["actions"])
        assert "avis_prive" not in turn.wire


def test_a_part_already_private_stays_private() -> None:
    reply = Reply.text("Attestation").privately().text("Bravo Awa").only_to_sender().text("Suivant")
    assert reply.audiences == (Audience.PRIVATE, Audience.SENDER, Audience.GROUP)


@pytest.mark.parametrize("said, read", [({"can_show_to_sender": True}, True), ({"can_show_to_sender": False}, False),
                                        ({}, None), ({"can_show_to_sender": "yes"}, None)])
def test_the_group_says_whether_it_can_be_shown(said: Any, read: Optional[bool]) -> None:
    group = GroupChat.from_event({"id": GROUP_ID, "name": "Classe B1", "size": 12, "addressed": "mention", **said})
    assert group is not None and group.can_show_to_sender is read
    assert GroupChat.from_event(group.to_wire()) == group


def test_what_is_refused_says_what_to_write() -> None:
    with pytest.raises(ReplyError, match="Nothing to show yet"):
        Reply().only_to_sender()
    with pytest.raises(ReplyError, match="hand-off"):
        Reply.handoff("Un conseiller arrive.").only_to_sender()
    for build in (lambda: Reply.text("x").keep(Handle("a")).only_to_sender(),
                  lambda: Reply.text("x").only_to_sender().keep(Handle("a"))):
        with pytest.raises(ReplyError, match="cannot be replaced"):
            build()
    with pytest.raises(BotError, match="can_show_to_sender"):
        GroupChat(can_show_to_sender="yes")                                # type: ignore[arg-type]


def test_nothing_names_a_person() -> None:
    assert list(inspect.signature(Reply.only_to_sender).parameters) == ["self", "notice"]
