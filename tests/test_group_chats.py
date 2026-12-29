"""0.91.0: a hosted bot answers in the GROUPS of Technas Chat. ``bot.group_chats()`` declares it (off by default),
Technas then hands over only what is written TO the bot in a group, and ``message.group`` (a ``GroupChat``) says
where and how (``Addressed``). No test here reaches a network."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional

import pytest

import technas
from technas import functions as module
from technas.bot import (Addressed, Bot, BotError, Channel, Context, GroupChat, MAX_GROUP_NAME, MIN_GROUP_SIZE,
                         Message, Reply)
from technas.functions import EventType

ROOT = Path(__file__).resolve().parent.parent
GROUP_ID = "tcg-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"
PERSON = "tc-00000000-0000-4000-8000-017840000000"


def _bot(groups: bool = True, channels: Any = (Channel.WHATSAPP, Channel.TECHNAS_CHAT)) -> Bot:
    bot = Bot("defi", channels=list(channels))
    if groups:
        bot.group_chats()

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        group: Optional[GroupChat] = message.group
        if group is None:
            return Reply.text("prive")
        seen = int(ctx.state.get("tours", 0)) + 1
        ctx.state["tours"] = seen
        return Reply.text(f"{group.id}|{group.name}|{group.size}|{group.addressed.name}|{message.sender}|{seen}")

    return bot


def _event(group: Any) -> Dict[str, Any]:
    return {"type": EventType.TECHNAS_CHAT_MESSAGE.value, "channel": Channel.TECHNAS_CHAT.value, "from": PERSON,
            "name": "Awa", "text": "@defi go", "group": group}


# ── The declaration ────────────────────────────────────────────────────────────────────────────

def test_a_bot_says_nothing_about_groups_unless_it_asks_for_them() -> None:
    assert EventType.TECHNAS_CHAT_GROUPS.value not in _bot(groups=False).manifest()["evenements"]


def test_group_chats_is_listed_in_the_events_next_to_the_messages_of_technas_chat() -> None:
    events = _bot().manifest()["evenements"]
    assert EventType.TECHNAS_CHAT_GROUPS.value in events and EventType.TECHNAS_CHAT_MESSAGE.value in events
    assert EventType.TECHNAS_CHAT_GROUPS.value == module.GROUPS_EVENT == "technas_chat.groups"


def test_group_chats_needs_technas_chat_among_the_channels() -> None:
    with pytest.raises(BotError, match="Channel.TECHNAS_CHAT"):
        _bot(channels=(Channel.WHATSAPP,)).manifest()


def test_group_chats_needs_something_that_answers_a_message() -> None:
    bot = Bot("muet", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
    bot.group_chats()
    with pytest.raises(BotError, match="on_message"):
        bot.manifest()


def test_the_manifest_check_refuses_groups_without_the_messages_of_technas_chat() -> None:
    manifest = dict(_bot().manifest())
    assert not [d for d in module._manifest_defects(manifest) if "groups" in d]
    manifest["evenements"] = ["whatsapp.message", module.GROUPS_EVENT]
    assert any("technas_chat.groups" in d for d in module._manifest_defects(manifest))


# ── What the bot reads ────────────────────────────────────────────────────────────────────────

def test_a_private_message_has_no_group() -> None:
    assert Message.from_event(_event(None)).group is None
    assert Message.from_event({"type": "whatsapp.message", "from": "22890000000", "text": "x"}).group is None


def test_the_group_of_a_message_is_read_from_what_technas_wrote() -> None:
    group = Message.from_event(_event({"id": GROUP_ID, "name": "Classe B1", "size": 12, "addressed": "reply"})).group
    assert group == GroupChat(id=GROUP_ID, name="Classe B1", size=12, addressed=Addressed.REPLY)
    assert group is not None and group.addressed is Addressed.REPLY


@pytest.mark.parametrize("text, constant", [("mention", Addressed.MENTION), ("reply", Addressed.REPLY),
                                            ("choice", Addressed.CHOICE)])
def test_each_way_of_being_addressed_has_its_constant(text: str, constant: Addressed) -> None:
    group = GroupChat.from_event({"id": GROUP_ID, "size": 3, "addressed": text})
    assert group is not None and group.addressed is constant and constant.value == text


def test_a_way_of_being_addressed_this_version_does_not_know_stays_a_text() -> None:
    group = GroupChat.from_event({"id": GROUP_ID, "size": 3, "addressed": "command"})
    assert group is not None and group.addressed == "command"


@pytest.mark.parametrize("wrong", [{}, {"id": "tc-" + GROUP_ID[4:]}, {"id": "tcg-"}, {"id": 12}, "tcg-x", [GROUP_ID]])
def test_what_is_not_a_group_of_technas_is_no_group(wrong: Any) -> None:
    assert GroupChat.from_event(wrong) is None


def test_a_size_technas_did_not_say_is_the_smallest_group() -> None:
    for size in (None, True, 0, "12"):
        group = GroupChat.from_event({"id": GROUP_ID, "size": size})
        assert group is not None and group.size == MIN_GROUP_SIZE


# ── The object a developer builds for a try ──────────────────────────────────────────────────

@pytest.mark.parametrize("wrong", [{"id": "3f2a9c1e"}, {"id": PERSON}, {"name": "x" * (MAX_GROUP_NAME + 1)},
                                   {"size": 1}, {"size": True}, {"size": "12"}, {"addressed": "command"}])
def test_a_group_chat_refuses_what_technas_would_never_send(wrong: Dict[str, Any]) -> None:
    with pytest.raises(BotError):
        GroupChat(**wrong)


def test_a_group_chat_takes_the_text_of_a_constant_and_gives_the_constant_back() -> None:
    assert GroupChat(addressed="choice").addressed is Addressed.CHOICE
    assert GroupChat(id=GROUP_ID, name="Amis", size=4).to_wire() == {
        "id": GROUP_ID, "name": "Amis", "size": 4, "addressed": "mention"}


# ── The local try ─────────────────────────────────────────────────────────────────────────────

def test_a_message_of_a_group_is_played_here_with_its_group_and_the_person_who_wrote() -> None:
    turn = _bot().test_message("@defi go", channel=Channel.TECHNAS_CHAT, sender=PERSON,
                               group=GroupChat(id=GROUP_ID, name="Classe B1", size=12, addressed=Addressed.CHOICE))
    assert turn.reply.texts == (f"{GROUP_ID}|Classe B1|12|CHOICE|{PERSON}|1",)


def test_the_state_of_a_group_follows_from_one_member_to_the_next() -> None:
    bot, group = _bot(), GroupChat(id=GROUP_ID, name="Amis", size=3)
    first = bot.test_message("@defi", channel=Channel.TECHNAS_CHAT, sender=PERSON, group=group)
    other = "tc-00000000-0000-4000-8000-017840000001"
    second = bot.test_message("@defi", channel=Channel.TECHNAS_CHAT, sender=other, group=group, state=first.state)
    assert second.reply.texts[0].endswith(f"|{other}|2")


def test_without_a_group_the_same_bot_answers_in_private() -> None:
    assert _bot().test_message("bonjour", channel=Channel.TECHNAS_CHAT).reply.texts == ("prive",)


def test_a_try_in_a_group_is_refused_for_a_bot_that_does_not_declare_groups() -> None:
    with pytest.raises(BotError, match="group_chats"):
        _bot(groups=False).test_message("x", channel=Channel.TECHNAS_CHAT, group=GroupChat())


def test_a_try_in_a_group_is_on_technas_chat_only() -> None:
    with pytest.raises(BotError, match="Technas Chat only"):
        _bot().test_message("x", group=GroupChat())


def test_a_try_in_a_group_takes_a_group_chat_never_a_dict() -> None:
    with pytest.raises(BotError, match="GroupChat"):
        _bot().test_message("x", channel=Channel.TECHNAS_CHAT, group={"id": GROUP_ID})      # type: ignore[arg-type]


# ── The version and what is written about it ─────────────────────────────────────────────────

def test_the_version() -> None:
    assert technas.__version__ == "0.91.0"


def test_the_changelog_tells_the_version() -> None:
    top = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## ", 2)[1]
    assert top.startswith("0.91.0\n")
    for said in ("bot.group_chats()", "technas_chat.groups", "GroupChat", "Addressed.MENTION", "Addressed.REPLY",
                 "Addressed.CHOICE", "message.group", "tcg-", "group=GroupChat("):
        assert said in top, said
    assert "—" not in top


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_each_document_tells_the_groups_with_typed_objects(name: str) -> None:
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("bot.group_chats()", "GroupChat", "Addressed.MENTION", "Addressed.REPLY", "Addressed.CHOICE",
                 "message.group", "(0.91.0)", "group=GroupChat(name=\"Classe B1\", size=12)"):
        assert said in text, f"{name}: {said}"
