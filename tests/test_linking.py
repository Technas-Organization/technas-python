"""Account linking (technas.linking): what the bot declares, reads and asks, and the whole journey played here."""

import hashlib
import json
from pathlib import Path

import pytest

from technas.bot import AccountChange, AccountChangeKind, AccountLink, Bot, BotError, Channel, Context, LinkingError, Message, Reply, ReplyError
from technas.linking import LinkAnswer

RAW = Path(__file__).with_name("linking_cases.json").read_bytes()
CASES = json.loads(RAW)["cases"]
#: The same value is written in technas-node (test/linking.test.mjs): change the file there too, then both values.
CONTRACT_SHA256 = "fb6c2e5f23d0030f58ce9e85710c68742e2b44d97c6d79ae1cda58553170b794"
LINKED = {"id": "acc_0123456789abcdef01234567", "linked": True, "channels": ["whatsapp", "telegram"]}
OPEN = {"id": None, "linked": False, "channels": []}


FOUR = [Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER, Channel.TELEGRAM]


def _bot(declare: bool = True, channels: list = [Channel.WHATSAPP, Channel.INSTAGRAM, Channel.TELEGRAM]) -> Bot:
    bot = Bot("english_level", channels=channels)
    if declare:
        bot.link_accounts()

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        ctx.profile["messages"] = ctx.profile.get("messages", 0) + 1
        if message.text == "link":
            return Reply.text("Here is how:" if ctx.account.propose_link() else "Not yet.")
        if message.text == "unlink":
            return Reply.text(str(ctx.account.unlink()))
        if message.text == "unlink all":
            return Reply.text(str(ctx.account.unlink_all()))
        if message.text.startswith("unlink "):
            return Reply.text(str(ctx.account.unlink(message.text[7:])))
        if message.text == "manage":
            return Reply.text(str(ctx.account.manage()))
        return Reply.text(f"{ctx.account.available} {ctx.account.linked} {ctx.account.id}")

    return bot


def _event(text: str, **more: object) -> dict:
    return {"type": "telegram.message", "text": text, "from": "telegram-5550001234", "profile": {}, **more}


def _said(wire: dict) -> str:
    return wire["actions"][0]["texte"]


def test_the_cases_are_those_of_technas_node() -> None:
    assert hashlib.sha256(RAW).hexdigest() == CONTRACT_SHA256


@pytest.mark.parametrize("case", CASES, ids=[c["name"] for c in CASES])
def test_the_journey(case: dict) -> None:
    bot, heard = _bot(channels=FOUR), []
    bot.on_account_change(lambda change, ctx: heard.append((change, ctx.account.id, ctx.account.linked)))
    play, codes, ids = bot.test_linking(), {}, {}
    for number, step in enumerate(case["steps"], 1):
        who = {"on": step["on"], "person": step.get("person", "me")}
        do, where = step["do"], f"step {number}: {step}"
        if do == "wait":
            play.wait(step["seconds"])
            continue
        if do == "account":
            seen = play.account(**who)
            assert seen.available and seen.linked is step["linked"], where
            assert [str(c) for c in seen.channels] == step["channels"], where
            if "id" in step:
                assert seen.id == step["id"], where
            if "same_as" in step:
                assert seen.id and ids.setdefault(step["same_as"], seen.id) == seen.id, where
            continue
        if do == "write":
            got = play.write(step["text"], **who)
            assert got.turn is not None and got.answer is None, where
            continue
        heard.clear()
        if do in ("propose", "manage", "unlink"):
            got = play.write({"propose": "link", "unlink": f"unlink {step.get('channel', '')}".strip()}.get(do, do), **who)
            assert got.turn is not None, where
        elif do == "code":
            text = step.get("text") or codes[step["code"]]
            text = {"nodash": text.replace("-", ""), "lower": text.lower(), "bold": f" *{text}* ", "sentence": f"My code: {text}"}.get(step.get("written"), text)
            got = play.write(text, **who)
            assert got.turn is None, where                  # the bot never sees a code
        elif do == "remove":
            got = play.unlink(step["channel"], **who)
        elif do == "not_me":
            got = play.not_me(joined=step.get("channel"), **who)
        else:
            got = getattr(play, {"remove_all": "unlink_all"}.get(do, do))(**who)
        assert got.answer is LinkAnswer(step["expect"]), where
        assert [one[0] for one in heard] == list(got.changes), where                 # the bot hears each change, once
        for change, account, linked in heard:                                        # and reads the account after it
            assert change.account_id and change.sender, where
            assert (account == change.account_id and linked is play.account(on=change.channel, person=who["person"]).linked) if change.kind is AccountChangeKind.LINKED else account is None, where
        if "changes" in step:
            assert [[str(c.kind), str(c.channel)] for c in got.changes] == step["changes"], where
        if "shown" in step:
            assert [str(c) for c in got.channels] == step["shown"], where
        if "keep" in step:
            codes[step["keep"]] = got.code


def test_nothing_is_merged_each_channel_keeps_its_profile() -> None:
    play = _bot().test_linking()
    play.write("hi", on=Channel.WHATSAPP)
    code = play.write("link", on=Channel.WHATSAPP).code
    play.write(code, on=Channel.TELEGRAM)
    play.confirm(on=Channel.TELEGRAM)
    assert play.write("hi", on=Channel.TELEGRAM).turn.profile == {"messages": 1}
    assert play.write("hi", on=Channel.WHATSAPP).turn.profile == {"messages": 3}


def test_the_manifest_says_it_only_when_declared() -> None:
    assert _bot().manifest()["liaison"] is True
    assert "liaison" not in _bot(declare=False).manifest()
    alone = Bot("alone")
    alone.on_message(lambda message: "hi")
    alone.link_accounts()
    with pytest.raises(BotError, match="one channel"):
        alone.manifest()
    deaf = Bot("deaf", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
    deaf.relier_les_comptes()
    with pytest.raises(BotError):
        deaf.manifest()


def test_what_the_bot_reads_and_asks_on_the_wire() -> None:
    bot = _bot()
    assert _said(bot.handle(_event("hi", account=LINKED))) == f"True True {LINKED['id']}"
    assert _said(bot.handle(_event("hi", account=OPEN))) == "True False None"
    assert bot.handle(_event("link", account=OPEN))["liaison"] == "proposer"
    assert bot.handle(_event("unlink", account=LINKED))["liaison"] == "delier"
    assert "liaison" not in bot.handle(_event("hi", account=LINKED))


def test_not_open_is_not_the_same_as_not_linked() -> None:
    bot = _bot()
    closed = bot.handle(_event("link"))                       # no `account`: closed, or Technas could not read it
    assert _said(closed) == "Not yet." and "liaison" not in closed
    assert _said(bot.handle(_event("hi"))) == "False False None"
    assert _said(bot.handle(_event("hi", account={"id": "x"}))) == "False False None"


def test_it_says_how_to_write_it() -> None:
    with pytest.raises(LinkingError, match="link_accounts"):
        _bot(declare=False).handle(_event("link", account=OPEN))
    with pytest.raises(BotError, match="link_accounts"):
        _bot(declare=False).test_linking()
    with pytest.raises(BotError, match="link_accounts"):
        _bot(declare=False).test_message("hi", account=True)
    with pytest.raises(LinkingError, match="messenger"):
        _bot().test_linking().write("hi", on=Channel.MESSENGER)
    bot = _bot()

    @bot.on_due
    def due(due: object, ctx: Context) -> Reply:
        assert ctx.account.id == LINKED["id"]                 # readable everywhere
        ctx.account.propose_link()
        return Reply.text("never")

    with pytest.raises(LinkingError, match="written message"):
        bot.handle({"type": "task.due", "task": "r1", "data": None, "attempt": 1, "can_reply": True,
                    "from": "22890000001", "profile": {}, "account": LINKED})


def test_the_instagram_account_just_connected_is_something_else() -> None:
    bot, seen = _bot(), []
    bot.on_channel_connected(lambda connected, ctx: seen.append((connected.account_id, ctx.account.available)))
    bot.handle({"type": "channel.connected", "channel": "instagram", "account": {"id": "178414", "name": "salon.awa"}})
    assert seen == [("178414", False)]


def test_one_turn_in_a_test() -> None:
    bot = _bot()
    assert bot.test_message("link").reply.texts == ["Not yet."] or bot.test_message("link").reply.texts == ("Not yet.",)
    assert bot.test_message("link", account=True).wire["liaison"] == "proposer"
    assert "True True acc_" in bot.test_message("hi", account=[Channel.WHATSAPP, Channel.TELEGRAM]).reply.texts[0]
    with pytest.raises(BotError):
        bot.test_message("hi", account=[Channel.WHATSAPP])
    ctx = Context.local(account=[Channel.TELEGRAM, Channel.WHATSAPP])
    assert ctx.account.channels == (Channel.WHATSAPP, Channel.TELEGRAM) and ctx.account.propose_link()
    assert not Context.local().account.available


def test_a_file_can_answer_with_a_proposal() -> None:
    bot = _bot()
    bot.on_media(lambda message, ctx: Reply.text(str(ctx.account.propose_link())))
    wire = bot.handle(_event("", account=OPEN, media={"kind": "image", "mime": "image/jpeg", "url": "https://example.com/a.jpg"}))
    assert wire["liaison"] == "proposer"


def test_a_link_never_shows_the_other_side() -> None:
    assert set(vars(AccountLink(LINKED, True))) == {"_given", "_declared", "_refused", "_asked"}
    play = _bot().test_linking()
    code = play.write("link", on=Channel.WHATSAPP).code
    play.write(code, on=Channel.TELEGRAM)
    play.confirm(on=Channel.TELEGRAM)
    assert "2289" not in json.dumps(play._wire(("me", "telegram")))


def test_what_it_asks_to_manage_every_channel() -> None:
    bot = _bot()
    asked = {text: bot.handle(_event(text, account=LINKED)) for text in
             ("manage", "unlink all", "unlink whatsapp", "unlink telegram", "unlink instagram")}
    assert [wire.get("liaison") for wire in asked.values()] == ["gerer", "delier_tout", "delier:whatsapp", "delier:telegram", None]
    assert _said(asked["unlink instagram"]) == "False"                               # not in the account: nothing to ask
    assert "liaison" not in bot.handle(_event("manage")) and "liaison" not in bot.handle(_event("unlink whatsapp"))
    with pytest.raises(LinkingError, match="Channel.TELEGRAM"):
        bot.handle(_event("unlink fax", account=LINKED))
    # A channel this version does not know yet, but that Technas lists: it leaves like the others.
    later = {**LINKED, "channels": ["whatsapp", "pigeon"]}
    assert bot.handle(_event("unlink pigeon", account=later))["liaison"] == "delier:pigeon"


def test_the_bot_hears_that_an_account_changed() -> None:
    bot, seen = _bot(), []
    assert "account.changed" not in bot.manifest()["evenements"]

    @bot.on_account_change
    def changed(change: AccountChange, ctx: Context) -> None:
        seen.append((change, ctx.account.linked))
        ctx.profile["account"] = change.account_id if change.kind is AccountChangeKind.LINKED else None

    assert "account.changed" in bot.manifest()["evenements"]
    event = {"type": "account.changed", "change": "linked", "channel": "telegram", "account_id": LINKED["id"],
             "account": LINKED, "from": "telegram-5550001234", "profile": {}, "state": {}}
    assert bot.handle(event) == {"profil": {"account": LINKED["id"]}}
    assert seen == [(AccountChange(AccountChangeKind.LINKED, Channel.TELEGRAM, LINKED["id"], "telegram-5550001234"), True)]
    turn = bot.test_account_change(AccountChangeKind.UNLINKED, channel=Channel.TELEGRAM, profile={"account": "x"})
    assert turn.profile == {"account": None} and seen[-1][1] is False
    with pytest.raises(BotError, match="ONE"):
        bot.on_account_change(changed)
    for wrong in ({"kind": "gone"}, {"channel": Channel.MESSENGER}):
        with pytest.raises(BotError):
            bot.test_account_change(**wrong)


def test_the_change_answers_nobody_and_needs_the_declaration() -> None:
    talks = _bot()
    talks.on_account_change(lambda change: Reply.text("hello"))
    with pytest.raises(ReplyError, match="on_account_change"):
        talks.test_account_change()
    asks = _bot()
    asks.on_account_change(lambda change, ctx: ctx.account.manage() and None)
    with pytest.raises(LinkingError, match="written message"):
        asks.test_account_change()
    alone = _bot(declare=False)
    alone.on_account_change(lambda change: None)
    with pytest.raises(BotError, match="link_accounts"):
        alone.manifest()
    with pytest.raises(BotError, match="on_account_change"):
        _bot().handle({"type": "account.changed", "change": "linked", "channel": "telegram", "from": "telegram-5550001234"})


def test_the_journey_keeps_what_the_change_wrote() -> None:
    bot = _bot()
    bot.on_account_change(lambda change, ctx: ctx.profile.update(account=change.account_id))
    play = bot.test_linking()
    play.write("hi", on=Channel.WHATSAPP)
    play.write(play.write("link", on=Channel.WHATSAPP).code, on=Channel.TELEGRAM)
    account = play.confirm(on=Channel.TELEGRAM).changes[0].account_id
    assert play.write("hi", on=Channel.WHATSAPP).turn.profile == {"messages": 3, "account": account}
    assert play.write("hi", on=Channel.TELEGRAM).turn.profile == {"messages": 1, "account": account}


def test_no_channel_is_written_in_the_journey() -> None:
    source = Path(__file__).resolve().parents[1].joinpath("src/technas/linking.py").read_text(encoding="utf-8")
    code = source.split("class LinkingRehearsal")[1]
    assert not [name for name in ("instagram", "messenger", "telegram") if f'"{name}"' in code]
