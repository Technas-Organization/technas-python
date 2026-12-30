"""The call of a group on Technas Chat (``bot.group_calls()``): who is there, who spoke, who the bot listens to.

``tests/group_call_cases.json`` is the same file, byte for byte, in technas-node (``test/group_call_cases.json``)."""

import json
from pathlib import Path
from typing import Optional

import pytest

from technas.bot import Bot, BotError, CallEnd, CallGroup, CallKeys, CallStart, CallTurn, Channel, Context, Participant, Reply, Say
from technas.functions import GROUP_CALLS_EVENT, EventType

CASES = json.loads((Path(__file__).resolve().parent / "group_call_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES["events"], ids=[c["name"] for c in CASES["events"]])
def test_each_call_event_says_the_group_the_people_and_who_spoke(case):
    turn = (CallKeys if case["event"]["type"] == "call.keys" else CallTurn).from_event(case["event"])
    wanted = case["group"]
    assert turn.group == (None if wanted is None else CallGroup(id=wanted["id"], name=wanted["name"], size=wanted["size"]))
    assert [p.id for p in turn.participants] == case["participants"]
    assert [p.camera for p in turn.participants] == case["cameras"]
    assert (turn.speaker.id if turn.speaker else None) == case["speaker"]
    following: Optional[Participant] = turn.next_participant()
    assert (following.id if following else None) == case["next"]
    start = CallStart.from_event(case["event"])
    assert start.group == turn.group and start.participants == turn.participants


def test_the_end_says_the_turns_of_each_person():
    end = CallEnd.from_event(CASES["end"]["event"])
    assert {p.id: p.turns for p in end.participants} == CASES["end"]["turns"]
    assert end.group is not None and end.turns == 3


@pytest.mark.parametrize("case", CASES["says"], ids=[c["name"] for c in CASES["says"]])
def test_say_gives_the_turn(case):
    say = Say("À toi.")
    if case["listen"] == "":
        say = say.listen_to_nobody()
    elif case["listen"] is not None:
        say = say.listen_to(Participant(id=case["listen"], name="Awa"))
    assert say.to_wire() == case["wire"]


def test_listening_to_nobody_else_changes_nothing_and_a_dict_is_refused():
    assert Say("Merci.").listen_to(None).to_wire() == {"dire": "Merci."}
    assert Say("Merci.").listen_to_nobody().listen_to(None).to_wire() == {"dire": "Merci.", "ecouter": ""}
    with pytest.raises(BotError, match="a Participant of this call"):
        Say("Merci.").listen_to({"id": "tc-b2"})
    with pytest.raises(BotError, match="a Participant of this call"):
        Say("Merci.").listen_to("tc-b2")


@pytest.mark.parametrize("wrong", [{"id": "22890000000"}, {"id": "tc-"}, {"id": "tc-a", "camera": 1},
                                   {"id": "tc-a", "name": 3}, {"id": "tc-a", "turns": -1}, {"id": "tc-a", "turns": True}])
def test_a_participant_is_typed(wrong):
    with pytest.raises(BotError):
        Participant(**wrong)


def _bot(group_chats=True, speech=True, channels=(Channel.WHATSAPP, Channel.TECHNAS_CHAT)):
    bot = Bot("dodokpo", channels=list(channels))
    if group_chats:
        bot.group_chats()
    bot.group_calls()

    @bot.on_message
    def answer(message, ctx: Context) -> Reply:
        return Reply.text("Bonjour")

    if speech:
        @bot.on_call_speech
        def speak(turn: CallTurn, ctx: Context) -> Say:
            return Say("Merci.").listen_to(turn.next_participant())
    return bot


def test_the_manifest_asks_for_group_calls_only_when_the_bot_says_so():
    assert GROUP_CALLS_EVENT == EventType.TECHNAS_CHAT_GROUP_CALLS.value == "technas_chat.group_calls"
    assert GROUP_CALLS_EVENT in _bot().manifest()["evenements"]
    quiet = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
    quiet.group_chats()

    @quiet.on_message
    def answer(message, ctx: Context) -> Reply:
        return Reply.text("Bonjour")

    assert GROUP_CALLS_EVENT not in quiet.manifest()["evenements"]


def test_group_calls_need_the_groups_and_a_code_that_leads_the_call():
    with pytest.raises(BotError, match="without bot.group_chats"):
        _bot(group_chats=False).manifest()
    with pytest.raises(BotError, match="nothing that answers a call"):
        _bot(speech=False).manifest()


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt", "CHANGELOG.md"])
def test_the_docs_tell_the_call_of_a_group(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("0.95.0", "bot.group_calls()", "listen_to(participant)", "listen_to_nobody()", "next_participant()",
                 "CallGroup", "Participant", "speaker"):
        assert said in text, said
    part = text[text.index("0.95.0"):][:6000]
    assert "\u2014" not in part
