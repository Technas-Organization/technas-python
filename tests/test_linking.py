"""Account linking (technas.linking): what the bot declares, reads and asks, and the whole journey played here."""

import hashlib
import json
from pathlib import Path

import pytest

from technas.bot import AccountLink, Bot, BotError, Channel, Context, LinkingError, Message, Reply
from technas.linking import LinkAnswer

RAW = Path(__file__).with_name("linking_cases.json").read_bytes()
CASES = json.loads(RAW)["cases"]
#: The same value is written in technas-node (test/linking.test.mjs): change the file there too, then both values.
CONTRACT_SHA256 = "e4a6cece2fbd4af0267b073c481dd49c2b1d501aeaa3fb636356d12dee695ec1"
LINKED = {"id": "acc_0123456789abcdef01234567", "linked": True, "channels": ["whatsapp", "telegram"]}
OPEN = {"id": None, "linked": False, "channels": []}


def _bot(declare: bool = True) -> Bot:
    bot = Bot("english_level", channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.TELEGRAM])
    if declare:
        bot.link_accounts()

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        ctx.profile["messages"] = ctx.profile.get("messages", 0) + 1
        if message.text == "link":
            return Reply.text("Here is how:" if ctx.account.propose_link() else "Not yet.")
        if message.text == "unlink":
            return Reply.text(str(ctx.account.unlink()))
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
    play, codes, ids = _bot().test_linking(), {}, {}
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
        if do in ("propose", "unlink"):
            got = play.write("link" if do == "propose" else "unlink", **who)
            assert got.turn is not None, where
        elif do == "code":
            text = step.get("text") or codes[step["code"]]
            text = {"nodash": text.replace("-", ""), "lower": text.lower(), "bold": f" *{text}* "}.get(step.get("written"), text)
            got = play.write(text, **who)
            assert got.turn is None, where                  # the bot never sees a code
        else:
            got = getattr(play, do)(**who)
        assert got.answer is LinkAnswer(step["expect"]), where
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
