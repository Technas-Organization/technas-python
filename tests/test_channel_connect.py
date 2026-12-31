"""0.59.0: connect an Instagram account or a Facebook page to a bot with a link.

``t.functions.channels.link`` asks for the link, its owner opens it, the return page reads ``?channel=…&result=…``
(``parse_channel_return``), ``t.functions.channels.list`` says what is connected, and ``@bot.on_channel_connected``
hears it in the bot. ``technas channels connect`` and ``technas channels list`` do the same from a terminal. No test
reaches a real network."""
from __future__ import annotations

import io
import json
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import _guide
from technas import bot as bot_module
from technas import functions as module
from technas.bot import Bot, BotError, Channel, ChannelConnected, ChannelConnectedTurn, Context, Message, Receiver, Reply, ReplyError
from technas.cli import main
from technas.functions import (CHANNEL_CONNECTED_EVENT, ChannelLink, ChannelLinkResult, ConnectedAccount, Functions,
                               FunctionsError, channel_connected_event, message_event, parse_channel_return, run_local)

SECRET = "tps_test_pk_x.whsec_y"
BACK = "https://example.com/connected"
LINK = {"url": "https://connect.example.com/l/abc", "expires_in": 1800, "channel": "instagram", "function": "accueil"}
ACCOUNTS = {"accounts": [
    {"channel": "instagram", "account": "17841400000000001", "name": "salon.awa", "function": "accueil", "open": True,
     "connected_at": 1797000000, "quiet_after_team_reply_min": 30, "reference": "pro-42"},
    {"channel": "messenger", "account": "100000000000001", "name": None, "function": "accueil", "open": False,
     "connected_at": None, "quiet_after_team_reply_min": None, "reference": None}]}

CONNECT_BOT = '''from technas.bot import Bot, Channel, ChannelConnected, Context, Message, Reply

bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM])


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    return Reply.text("Bonjour")


@bot.on_channel_connected
def connected(connected: ChannelConnected, ctx: Context) -> None:
    ctx.log(f"{connected.channel}:{connected.account_id}:{connected.account_name}")


handle = bot.handle
'''


def _functions(seen: List[httpx.Request], status: int = 200, payload: Any = None) -> Functions:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json=payload)
        return httpx.Response(200, json=payload or (LINK if request.method == "POST" else ACCOUNTS))
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer)))


def _run(argv: List[str], status: int = 200, payload: Any = None) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(argv, functions=_functions(seen, status, payload), stdin=io.StringIO(""), stdout=stdout, stderr=stderr)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _bot(*channels: Channel, handler: Any = None) -> Bot:
    bot = Bot("accueil", channels=list(channels) or [Channel.WHATSAPP, Channel.INSTAGRAM])
    bot.on_message(lambda message, ctx: Reply.text("Bonjour"))

    def connected(connected: ChannelConnected, ctx: Context) -> None:
        ctx.log(f"{connected.channel}:{connected.account_id}:{connected.account_name}")
        return None
    bot.on_channel_connected(handler or connected)
    return bot


def _folder(tmp_path: Path, source: str = CONNECT_BOT) -> Path:
    root = tmp_path / "accueil"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


# ── The names ─────────────────────────────────────────────────────────────────────────────────

def test_the_new_names_and_the_version():
    for name in ("ChannelConnected", "ChannelConnectedTurn"):
        assert name in bot_module.__all__
    for name in ("ChannelLink", "ChannelLinkResult", "ConnectedAccount", "parse_channel_return",
                 "channel_connected_event", "CHANNEL_CONNECTED_EVENT", "LINK_CHANNELS", "MIN_LINK_SECONDS",
                 "MAX_LINK_SECONDS"):
        assert name in module.__all__ and hasattr(module, name)
    assert CHANNEL_CONNECTED_EVENT == "channel.connected" and CHANNEL_CONNECTED_EVENT in module.EVENTS
    assert module.LINK_CHANNELS == ("instagram", "messenger", "whatsapp")
    assert (module.MIN_LINK_SECONDS, module.MAX_LINK_SECONDS) == (300, 86400)
    assert [r.value for r in ChannelLinkResult] == ["connected", "refused", "missing_permission", "choose_one_page",
                                                    "choose_one_number", "already_has_number", "two_step_pin", "taken",
                                                    "error"]
    assert str(ChannelLinkResult.TAKEN) == "taken" == ChannelLinkResult.TAKEN
    assert technas.__version__ == "0.100.0"


# ── The client ────────────────────────────────────────────────────────────────────────────────

def test_link_asks_by_the_public_route_and_reads_the_answer():
    seen: List[httpx.Request] = []
    channels = _functions(seen).channels
    link = channels.link("accueil", Channel.INSTAGRAM, return_url=BACK)
    assert link == ChannelLink(url=LINK["url"], expires_in=1800, channel=Channel.INSTAGRAM, function="accueil")
    assert link.channel is Channel.INSTAGRAM
    channels.link("accueil", Channel.MESSENGER, return_url="http://localhost:3000/back", expires_in=300)
    channels.link("accueil", "messenger", return_url="http://127.0.0.1/back", expires_in=86400)
    assert [(r.method, r.url.path) for r in seen] == [
        ("POST", "/v1/functions/accueil/channels/instagram/link"), ("POST", "/v1/functions/accueil/channels/messenger/link"),
        ("POST", "/v1/functions/accueil/channels/messenger/link")]
    assert [json.loads(r.content) for r in seen] == [
        {"return_url": BACK}, {"return_url": "http://localhost:3000/back", "expires_in": 300},
        {"return_url": "http://127.0.0.1/back", "expires_in": 86400}]
    assert seen[0].headers["authorization"] == "Bearer pk_x"


def test_list_reads_each_account():
    seen: List[httpx.Request] = []
    accounts = _functions(seen).channels.list("accueil")
    assert [(r.method, r.url.path) for r in seen] == [("GET", "/v1/functions/accueil/channels")]
    assert accounts == [
        ConnectedAccount(channel=Channel.INSTAGRAM, account="17841400000000001", name="salon.awa", function="accueil",
                         open=True, connected_at=1797000000, quiet_after_team_reply_min=30, reference="pro-42"),
        ConnectedAccount(channel=Channel.MESSENGER, account="100000000000001", name=None, function="accueil",
                         open=False, connected_at=None, quiet_after_team_reply_min=None)]
    assert accounts[0].channel is Channel.INSTAGRAM


def test_the_reference_goes_in_the_body_of_the_link():
    seen: List[httpx.Request] = []
    channels = _functions(seen).channels
    channels.link("accueil", Channel.INSTAGRAM, return_url=BACK, reference="pro-42")
    assert json.loads(seen[0].content) == {"return_url": BACK, "reference": "pro-42"} and "pro-42" not in str(seen[0].url)
    for wrong in ("", "Awa Salon", "é", "a" * 65, "pro-42\n", 42):
        with pytest.raises(FunctionsError, match="reference is 1 to 64"):
            channels.link("accueil", Channel.INSTAGRAM, return_url=BACK, reference=wrong)  # type: ignore[arg-type]
    with pytest.raises(FunctionsError, match="one WhatsApp number"):
        channels.link("accueil", Channel.WHATSAPP, return_url=BACK, reference="pro-42")
    assert len(seen) == 1


def test_disconnect_answers_true_or_false():
    seen: List[httpx.Request] = []
    assert _functions(seen, payload={"disconnected": True}).channels.disconnect(
        "accueil", Channel.INSTAGRAM, "17841400000000001") is True
    assert [(r.method, r.url.path) for r in seen] == [
        ("DELETE", "/v1/functions/accueil/channels/instagram/17841400000000001")]
    assert _functions([], 404, {"code": "not_found", "message": "x"}).channels.disconnect(
        "accueil", Channel.MESSENGER, "100000000000001") is False
    with pytest.raises(FunctionsError):
        _functions([], 503, {"code": "unavailable", "message": "x"}).channels.disconnect(
            "accueil", Channel.INSTAGRAM, "17841400000000001")
    untouched: List[httpx.Request] = []
    for wrong in ("salon.awa", "../x", "", 17841400000000001):
        with pytest.raises(FunctionsError, match="digits only"):
            _functions(untouched).channels.disconnect("accueil", Channel.INSTAGRAM, wrong)  # type: ignore[arg-type]
    assert untouched == []


def test_the_silence_goes_with_the_link_and_on_a_connected_account():
    seen: List[httpx.Request] = []
    channels = _functions(seen).channels
    for minutes in (0, 60, 1440):
        channels.link("accueil", Channel.INSTAGRAM, return_url=BACK, quiet_after_team_reply=timedelta(minutes=minutes))
        assert json.loads(seen[-1].content) == {"return_url": BACK, "quiet_after_team_reply_min": minutes}
    one = _functions(seen, payload=ACCOUNTS["accounts"][0]).channels.set_quiet_after_team_reply(
        "accueil", Channel.INSTAGRAM, "17841400000000001", timedelta(minutes=30))
    assert isinstance(one, ConnectedAccount) and one.quiet_after_team_reply_min == 30
    assert (seen[-1].method, seen[-1].url.path, json.loads(seen[-1].content)) == (
        "PUT", "/v1/functions/accueil/channels/instagram/17841400000000001", {"quiet_after_team_reply_min": 30})
    with pytest.raises(FunctionsError) as missing:
        _functions([], 404, {"code": "not_found", "message": "x"}).channels.set_quiet_after_team_reply(
            "accueil", Channel.INSTAGRAM, "17841400000000001", timedelta(0))
    assert missing.value.code == "not_found"


def test_a_wrong_silence_is_refused_before_any_call():
    seen: List[httpx.Request] = []
    channels = _functions(seen).channels
    for wrong in (60, "60", True, timedelta(minutes=-1), timedelta(hours=25), timedelta(seconds=90)):
        with pytest.raises(FunctionsError, match="datetime.timedelta from 0 to 24 hours"):
            channels.link("accueil", Channel.INSTAGRAM, return_url=BACK, quiet_after_team_reply=wrong)  # type: ignore[arg-type]
        with pytest.raises(FunctionsError, match="datetime.timedelta from 0 to 24 hours"):
            channels.set_quiet_after_team_reply("accueil", Channel.INSTAGRAM, "17841400000000001", wrong)  # type: ignore[arg-type]
    with pytest.raises(FunctionsError, match="Instagram and Messenger"):
        channels.link("accueil", Channel.WHATSAPP, return_url=BACK, quiet_after_team_reply=timedelta(minutes=60))
    with pytest.raises(FunctionsError, match="digits only"):
        channels.set_quiet_after_team_reply("accueil", Channel.INSTAGRAM, "salon.awa", timedelta(minutes=60))
    assert seen == []


# ── One bot, one account per customer ─────────────────────────────────────────────────────────

def _of_many() -> Bot:
    bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM])

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        ctx.state["seen"] = True
        if message.receiver is not None and message.receiver.reference == "paused":
            return Reply.silence()
        return Reply.text(str(message.receiver and (message.receiver.id, message.receiver.reference)))

    @bot.on_channel_connected
    def connected(connected: ChannelConnected, ctx: Context) -> None:
        ctx.log(connected.reference)

    return bot


def test_each_message_says_which_account_received_it():
    bot = _of_many()
    one, two = Receiver("17841400000000001", reference="pro-42"), Receiver("17841400000000002", reference="pro-43")
    assert bot.test_message("hi", channel=Channel.INSTAGRAM, receiver=one).reply.texts == ("('17841400000000001', 'pro-42')",)
    assert bot.test_message("hi", channel=Channel.INSTAGRAM, receiver=two).reply.texts == ("('17841400000000002', 'pro-43')",)
    assert bot.test_message("hi").reply.texts == ("None",)
    # As Technas sends it: an account connected without a reference.
    event = {**message_event("hi", channel="instagram"), "receiver": {"id": "17841400000000003", "reference": None}}
    assert bot.handle(event)["actions"] == [{"type": "texte", "texte": "('17841400000000003', None)"}]
    assert "receiver" not in message_event("hi", channel="instagram")
    assert message_event("hi", channel="instagram", receiver=one)["receiver"] == {"id": one.id, "reference": "pro-42"}
    with pytest.raises(BotError, match="only Instagram and Messenger"):
        bot.test_message("hi", receiver=one)
    with pytest.raises(BotError, match="a Receiver"):
        bot.test_message("hi", channel=Channel.INSTAGRAM, receiver="1784")  # type: ignore[arg-type]
    with pytest.raises(BotError, match="1 to 64"):
        Receiver("1784", reference="Awa Salon")
    with pytest.raises(FunctionsError, match="on Instagram or Messenger"):
        message_event("hi", receiver=one)


def test_the_connection_says_the_reference():
    assert _of_many().test_channel_connected(reference="pro-42").logs == ("pro-42",)
    assert _of_many().test_channel_connected().logs == ("None",)
    assert channel_connected_event(reference="pro-42")["account"]["reference"] == "pro-42"
    assert "reference" not in channel_connected_event()["account"]


def test_silence_sends_nothing_and_keeps_the_memory():
    paused = Receiver("17841400000000001", reference="paused")
    turn = _of_many().test_message("hi", channel=Channel.INSTAGRAM, receiver=paused)
    assert turn.reply.says_nothing and turn.wire["actions"] == [] and turn.wire["silence"] is True and turn.state == {"seen": True}
    event = message_event("hi", channel="instagram", receiver=paused)
    assert _of_many().handle(event) == {"actions": [], "silence": True, "etat": {"seen": True}}
    assert not Reply.text("ok").says_nothing and "silence" not in Reply.text("ok").to_wire()


@pytest.mark.parametrize("chained", [lambda r: r.text("x"), lambda r: r.quote("wamid.1"), lambda r: r.track("k"),
                                     lambda r: r.close_group(), lambda r: r.handoff("x")])
def test_nothing_follows_silence(chained):
    with pytest.raises(ReplyError, match="stands alone"):
        chained(Reply.silence())


def test_silence_is_said_never_guessed():
    bot = Bot("accueil")
    bot.on_message(lambda message, ctx: None)
    with pytest.raises(ReplyError, match="Reply.silence"):
        bot.test_message("hi")
    ai = Bot("accueil")
    ai.before_reply(lambda message, ctx: Reply.silence())
    with pytest.raises(ReplyError, match="handler of messages"):
        ai.handle({"type": "ai.before_reply", "text": "hi", "from": "22890000000", "name": "Awa"})


@pytest.mark.parametrize("channel, said", [(Channel.CALL, "voice call has no account"),
                                           ("telegram", "Channel.INSTAGRAM or Channel.MESSENGER"),
                                           (None, "Channel.INSTAGRAM or Channel.MESSENGER")])
def test_link_refuses_a_channel_that_has_no_link_before_any_call(channel, said):
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError, match=said) as error:
        _functions(seen).channels.link("accueil", channel, return_url=BACK)
    assert error.value.code == "invalid_request" and error.value.status == 0 and seen == []


@pytest.mark.parametrize("url", ["http://example.com/connected", "https://example.com/connected?step=2",
                                 "https://example.com/connected?", "https://example.com/connected#done",
                                 "https://example.com/connected#", "ftp://example.com/connected", "example.com/connected",
                                 "https:///connected", "https://someone:word@example.com/connected",
                                 "https://example.com/conn ected", " https://example.com/connected", "", None, 42,
                                 "http://localhost.example.com/back", "https://example.com/" + "a" * 2000])
def test_link_refuses_a_return_url_technas_would_refuse_before_any_call(url):
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError, match="return_url is the https:// address") as error:
        _functions(seen).channels.link("accueil", Channel.INSTAGRAM, return_url=url)
    assert error.value.code == "invalid_request" and seen == []
    assert "someone" not in error.value.message                # what was given is never quoted


@pytest.mark.parametrize("expires_in", [299, 86401, 0, -1, True, 1800.0, "1800"])
def test_link_refuses_a_duration_out_of_bounds_before_any_call(expires_in):
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError, match="from 300 to 86,400"):
        _functions(seen).channels.link("accueil", Channel.INSTAGRAM, return_url=BACK, expires_in=expires_in)
    assert seen == []


def test_a_malformed_name_never_reaches_a_url():
    seen: List[httpx.Request] = []
    for call in (lambda c: c.link("Mal nom", Channel.INSTAGRAM, return_url=BACK), lambda c: c.list("../x")):
        with pytest.raises(FunctionsError) as error:
            call(_functions(seen).channels)
        assert error.value.code == "not_found"
    assert seen == []


@pytest.mark.parametrize("status, code, said", [
    (403, "return_url_not_allowed", "add this return URL in the Technas Console: app › API access › return URLs"),
    (503, "channel_link_unavailable", "connecting an account with a link is not open yet for this channel")])
def test_the_two_refusals_of_technas_say_what_to_do(status, code, said):
    seen: List[httpx.Request] = []
    functions = _functions(seen, status, {"code": code, "message": "refused"})
    for call in (lambda c: c.link("accueil", Channel.INSTAGRAM, return_url=BACK), lambda c: c.list("accueil")):
        with pytest.raises(FunctionsError) as error:
            call(functions.channels)
        assert (error.value.code, error.value.status) == (code, status)
        assert said in error.value.message and "refused" not in error.value.message
    assert len(seen) == 2
    assert _guide.remedy(code, status) and "pilot" not in _guide.remedy(code, status)


def test_the_other_refusals_keep_the_words_of_technas():
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError) as error:
        _functions(seen, 404, {"code": "not_found", "message": "No function named accueil"}).channels.list("accueil")
    assert (error.value.code, error.value.status, error.value.message) == ("not_found", 404, "No function named accueil")
    refused = {"code": "invalid_request", "message": "return_url is not valid", "errors": [{"field": "return_url"}]}
    with pytest.raises(FunctionsError) as error:
        _functions(seen, 422, refused).channels.link("accueil", Channel.INSTAGRAM, return_url=BACK)
    assert (error.value.code, error.value.status) == ("invalid_request", 422)
    assert error.value.message == "return_url is not valid" and error.value.errors == [{"field": "return_url"}]


# ── The return page ───────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("given", ["https://example.com/connected?channel=instagram&result=connected",
                                   "https://example.com/connected?result=connected&channel=instagram#top",
                                   "channel=instagram&result=connected", "?channel=instagram&result=connected",
                                   {"channel": "instagram", "result": "connected"},
                                   {"channel": ["instagram"], "result": ["connected"]}])
def test_the_return_page_reads_constants(given):
    channel, result = parse_channel_return(given)
    assert channel is Channel.INSTAGRAM and result is ChannelLinkResult.CONNECTED


def test_the_return_page_reads_every_result_on_the_two_channels():
    for channel in (Channel.INSTAGRAM, Channel.MESSENGER):
        for result in ChannelLinkResult:
            assert parse_channel_return(f"{BACK}?channel={channel.value}&result={result.value}") == (channel, result)


@pytest.mark.parametrize("given, said", [
    (f"{BACK}?channel=instagram&result=linked", "result='linked'"),
    (f"{BACK}?channel=instagram&result=Connected", "result='Connected'"),
    (f"{BACK}?channel=instagram", "result=nothing"),
    (f"{BACK}?channel=telegram&result=connected", "channel='telegram'"),
    (f"{BACK}?channel=call&result=connected", "channel='call'"),
    (f"{BACK}?result=connected", "channel=nothing"),
    (BACK, "channel=nothing"),
    ({"channel": "instagram", "result": None}, "result=nothing"),
    (None, "address of your return page"), (42, "address of your return page")])
def test_the_return_page_never_guesses(given, said):
    with pytest.raises(FunctionsError, match=said) as error:
        parse_channel_return(given)
    assert error.value.code == "invalid_request"


def test_a_long_unknown_value_is_cut_in_the_sentence():
    with pytest.raises(FunctionsError) as error:
        parse_channel_return(f"{BACK}?channel=instagram&result=" + "x" * 500)
    assert len(error.value.message) < 300


# ── The bot ───────────────────────────────────────────────────────────────────────────────────

def test_the_manifest_lists_the_event_only_with_the_handler():
    assert _bot().manifest()["evenements"] == ["whatsapp.message", "instagram.message", "channel.connected"]
    without = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM])
    without.on_message(lambda message, ctx: Reply.text("Bonjour"))
    assert "channel.connected" not in without.manifest()["evenements"]
    assert "channel.connected" in _bot(Channel.MESSENGER).manifest()["evenements"]


def test_the_manifest_refuses_the_handler_without_a_channel_that_connects():
    bot = Bot("accueil", channels=[Channel.TELEGRAM])
    bot.on_message(lambda message, ctx: Reply.text("Bonjour"))
    bot.on_channel_connected(lambda connected, ctx: None)
    with pytest.raises(BotError, match="none of Channel.WHATSAPP, Channel.INSTAGRAM and Channel.MESSENGER"):
        bot.manifest()


def test_one_handler_per_bot_and_no_parentheses():
    bot = _bot()
    with pytest.raises(BotError, match="ONE @bot.on_channel_connected"):
        bot.on_channel_connected(lambda connected, ctx: None)
    for wrong in ((), ("instagram",), (Channel.INSTAGRAM,)):
        with pytest.raises(BotError, match="without parentheses"):
            Bot("accueil").on_channel_connected(*wrong)


def test_the_handler_receives_the_account_and_nothing_is_sent():
    turn = _bot().test_channel_connected()
    assert isinstance(turn, ChannelConnectedTurn)
    assert turn.logs == ("instagram:17841400000000001:salon.awa",) and turn.wire == {} and turn.state == {}
    seen: List[ChannelConnected] = []
    bot = _bot(Channel.WHATSAPP, Channel.MESSENGER, handler=lambda connected, ctx: seen.append(connected))
    bot.test_channel_connected(Channel.MESSENGER, account_id="100000000000001", account_name="Salon Awa")
    assert seen == [ChannelConnected(channel=Channel.MESSENGER, account_id="100000000000001", account_name="Salon Awa")]
    assert seen[0].channel is Channel.MESSENGER


def test_handle_plays_the_event_of_technas():
    seen: List[ChannelConnected] = []
    bot = _bot(handler=lambda connected, ctx: seen.append(connected))
    event = {"type": "channel.connected", "channel": "instagram", "account": {"id": "17841400000000001", "name": "salon.awa"}}
    assert bot.handle(event) == {}
    assert bot.handle({"type": "channel.connected", "channel": "threads", "account": None}) == {}
    assert seen == [ChannelConnected(Channel.INSTAGRAM, "17841400000000001", "salon.awa"),
                    ChannelConnected("threads", "", "")]


@pytest.mark.parametrize("returned", [Reply.text("Bienvenue"), "Bienvenue", {"actions": []}])
def test_a_reply_is_refused_nobody_wrote(returned):
    bot = _bot(handler=lambda connected, ctx: returned)
    with pytest.raises(ReplyError, match="@bot.on_channel_connected returned"):
        bot.test_channel_connected()
    with pytest.raises(ReplyError, match="nobody wrote"):
        bot.handle(channel_connected_event())


def test_the_event_without_a_handler_says_what_to_add():
    bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM])
    bot.on_message(lambda message, ctx: Reply.text("Bonjour"))
    with pytest.raises(BotError, match="has no @bot.on_channel_connected"):
        bot.handle(channel_connected_event())
    with pytest.raises(BotError, match="has no @bot.on_channel_connected"):
        bot.test_channel_connected()


def test_the_sentence_of_an_unknown_event_names_this_one():
    with pytest.raises(BotError, match="Unknown event type") as error:
        _bot().handle({"type": "channel.unknown"})
    assert "channel.connected" in str(error.value) and "whatsapp.status" in str(error.value)


def test_the_try_refuses_what_technas_would_not_send():
    bot = _bot()
    for channel in (Channel.CALL, "telegram"):
        with pytest.raises(BotError, match="Channel.INSTAGRAM or Channel.MESSENGER"):
            bot.test_channel_connected(channel)
    with pytest.raises(BotError, match="does not answer on Messenger"):
        bot.test_channel_connected(Channel.MESSENGER)
    for wrong in ("", "  ", None, 17841400000000001):
        with pytest.raises(BotError, match="account_id"):
            bot.test_channel_connected(account_id=wrong)


# ── Played here: the event, the manifest check, technas run ───────────────────────────────────

def test_the_event_to_play():
    assert channel_connected_event() == {"type": "channel.connected", "channel": "instagram",
                                         "account": {"id": "17841400000000001", "name": "salon.awa"}}
    assert channel_connected_event(Channel.MESSENGER, "100000000000001", "Salon Awa")["channel"] == "messenger"
    for wrong in ((Channel.TELEGRAM,), ("call",), ("instagram", ""), ("instagram", 12), ("instagram", "1", None),
                  ("instagram", "1" * 201)):
        with pytest.raises(FunctionsError) as error:
            channel_connected_event(*wrong)
        assert error.value.code == "invalid_request"


def test_check_refuses_the_event_without_a_channel_that_connects():
    base = {"nom": "accueil", "runtime": "python", "entree": "bot.py"}
    said = "\"channel.connected\" without \"whatsapp.message\", \"instagram.message\" nor \"messenger.message\""
    assert any(said in d for d in module._manifest_defects({**base, "evenements": ["telegram.message", "channel.connected"]}))
    for channel in ("instagram", "messenger", "whatsapp"):
        events = [f"{channel}.message", "channel.connected"]
        assert module._manifest_defects({**base, "evenements": events}) == []


def test_run_local_plays_it_and_refuses_a_bot_that_does_not_hear_it(tmp_path):
    root = _folder(tmp_path)
    run = run_local(root, channel_connected_event(Channel.INSTAGRAM, "17841400000000009", "atelier.kossi"))
    assert (run.ok, run.outcome, run.response) == (True, "ok", {})
    assert "instagram:17841400000000009:atelier.kossi" in run.logs
    assert run_local(root, {"type": "channel.connected"}).logs.count("instagram:17841400000000001:salon.awa") == 1
    deaf = tmp_path / "sourd"
    deaf.mkdir()
    silent = CONNECT_BOT.split("@bot.on_channel_connected")[0] + "handle = bot.handle\n"
    (deaf / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (deaf / "bot.py").write_text(silent, encoding="utf-8")
    with pytest.raises(FunctionsError, match="add @bot.on_channel_connected above a function"):
        run_local(deaf, channel_connected_event())


def test_technas_run_plays_it(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--channel-connected", "instagram"])
    assert (code, err, seen) == (0, "", [])
    assert "Account connected" in out and "instagram" in out and "salon.awa" in out
    assert "instagram:17841400000000001:salon.awa" in out
    code, out, err, _ = _run(["run", str(root), "--channel-connected", "instagram", "--message", "menu"])
    assert code == 2 and "--channel-connected instagram" in err
    code, _, err, _ = _run(["run", str(root), "--channel-connected", "telegram"])
    assert code == 2
    code, _, err, _ = _run(["run", str(root), "--channel-connected", "instagram", "--state", "{}"])
    assert code == 2 and "--state" in err


# ── The command ───────────────────────────────────────────────────────────────────────────────

def test_channels_connect_prints_the_link_its_duration_and_what_comes_back():
    code, out, err, seen = _run(["channels", "connect", "accueil", "instagram", "--return-url", BACK])
    assert (code, err) == (0, "")
    assert [(r.method, r.url.path, json.loads(r.content)) for r in seen] == [
        ("POST", "/v1/functions/accueil/channels/instagram/link", {"return_url": BACK})]
    lines = out.strip().splitlines()
    assert lines[1] == LINK["url"]
    assert "open this link" in lines[0] and "Instagram account" in lines[0] and "valid for 30 minutes" in lines[0]
    assert lines[2] == ("Your return page then receives ?channel=instagram&result=… (connected, refused, "
                        "missing_permission, choose_one_page, choose_one_number, already_has_number, "
                        "two_step_pin, taken, error).")
    lowered = out.lower()
    for banned in ("click", "tap ", "press"):
        assert banned not in lowered


def test_channels_connect_passes_the_reference():
    code, _, err, seen = _run(["channels", "connect", "accueil", "instagram", "--return-url", BACK, "--reference", "pro-42"])
    assert (code, err) == (0, "") and json.loads(seen[0].content) == {"return_url": BACK, "reference": "pro-42"}


def test_channels_connect_passes_the_silence():
    base = ["channels", "connect", "accueil", "instagram", "--return-url", BACK, "--quiet-after-team-reply"]
    code, _, err, seen = _run([*base, "60"])
    assert (code, err) == (0, "") and json.loads(seen[0].content) == {"return_url": BACK, "quiet_after_team_reply_min": 60}
    code, _, err, seen = _run([*base, "2000"])
    assert code == 1 and seen == [] and "0 to 24 hours" in err


def test_channels_disconnect_says_what_happened():
    argv = ["channels", "disconnect", "accueil", "instagram", "17841400000000001"]
    code, out, err, seen = _run(argv, payload={"disconnected": True})
    assert (code, err) == (0, "") and "is disconnected from Instagram" in out
    assert [(r.method, r.url.path) for r in seen] == [
        ("DELETE", "/v1/functions/accueil/channels/instagram/17841400000000001")]
    code, out, _, _ = _run(argv, 404, {"code": "not_found", "message": "no such account"})
    assert code == 0 and "is not connected to accueil on Instagram" in out


def test_channels_connect_passes_the_duration_and_speaks_json():
    code, out, _, seen = _run(["channels", "connect", "accueil", "messenger", "--return-url", BACK, "--expires-in",
                               "3600", "--json"])
    assert code == 0 and json.loads(seen[0].content) == {"return_url": BACK, "expires_in": 3600}
    assert seen[0].url.path == "/v1/functions/accueil/channels/messenger/link"
    assert json.loads(out) == {"url": LINK["url"], "expires_in": 1800, "channel": "instagram", "function": "accueil"}


@pytest.mark.parametrize("seconds, said", [(1800, "30 minutes"), (3600, "1 hour"), (86400, "24 hours"), (60, "1 minute"),
                                           (330, "330 seconds")])
def test_a_duration_reads_in_its_largest_whole_unit(seconds, said):
    from technas.cli import _lasts
    assert _lasts(seconds) == said


@pytest.mark.parametrize("argv, said", [
    (["channels", "connect", "accueil", "instagram"], "--return-url is missing"),
    (["channels", "connect", "accueil", "telegram", "--return-url", BACK], "telegram"),
    (["channels", "connect", "accueil"], "channel"),
    (["channels"], "a command is missing")])
def test_channels_refuses_a_wrong_command_line_before_any_call(argv, said):
    code, out, err, seen = _run(argv)
    assert (code, out, seen) == (2, "", []) and said in err


def test_channels_connect_says_what_to_do_when_technas_refuses():
    argv = ["channels", "connect", "accueil", "instagram", "--return-url", BACK]
    code, out, err, _ = _run(argv, 403, {"code": "return_url_not_allowed", "message": "refused"})
    assert (code, out) == (1, "") and "return_url_not_allowed" in err
    assert "app › API access › return URLs" in err
    code, _, err, _ = _run(argv, 503, {"code": "channel_link_unavailable", "message": "refused"})
    assert code == 1 and "not open yet for this channel" in err and "pilot" not in err
    code, _, err, seen = _run(["channels", "connect", "accueil", "instagram", "--return-url", "http://example.com/x"])
    assert code == 1 and seen == [] and "return_url is the https:// address" in err


def test_channels_list_shows_each_account():
    code, out, err, seen = _run(["channels", "list", "accueil"])
    assert (code, err) == (0, "") and [(r.method, r.url.path) for r in seen] == [("GET", "/v1/functions/accueil/channels")]
    first, second = out.strip().splitlines()
    assert first.split() == ["instagram", "salon.awa", "(17841400000000001)", "open", "silent", "30", "min", "after", "a",
                             "reply", "of", "the", "team", "reference", "pro-42"]
    assert second.split() == ["messenger", "-", "(100000000000001)", "not", "open"]
    code, out, _, _ = _run(["channels", "list", "accueil", "--json"])
    assert code == 0 and json.loads(out) == {"accounts": [
        {**ACCOUNTS["accounts"][0]}, {**ACCOUNTS["accounts"][1]}]}


def test_channels_list_with_nothing_connected_says_how_to_connect():
    seen: List[httpx.Request] = []
    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"accounts": []}))))
    stdout = io.StringIO()
    assert main(["channels", "list", "accueil"], functions=functions, stdin=io.StringIO(""), stdout=stdout,
                stderr=io.StringIO()) == 0
    assert "has no account connected" in stdout.getvalue() and "technas channels connect accueil" in stdout.getvalue()
    assert seen == []


# ── Said everywhere ───────────────────────────────────────────────────────────────────────────

def test_the_help_and_the_guide_know_the_command():
    code, out, _, _ = _run(["--help"])
    assert code == 0 and "channels connect <name> <instagram|messenger|whatsapp> --return-url URL" in out
    assert "channels list <name>" in out
    code, out, _, _ = _run(["guide", "--json"])
    data = json.loads(out)
    names = [c["name"] for c in data["commands"]]
    assert "channels connect" in names and "channels list" in names
    assert {"return_url_not_allowed", "channel_link_unavailable"} <= {e["code"] for e in data["errors"]}
    assert "channel.connected" in data["wire"]["manifest"]["evenements"]
    assert "—" not in out


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt", "CHANGELOG.md"])
def test_the_documents_say_it_and_promise_nothing_more(name):
    text = (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")
    for said in ("t.functions.channels.link(", "parse_channel_return(", "@bot.on_channel_connected",
                 "technas channels connect", "technas channels list", "return_url_not_allowed",
                 "channel_link_unavailable"):
        assert said in text, f"{name}: {said}"
    words = {"README.md": ("account by account", "have a role on the app"),
             "CHANGELOG.md": ("account by account", "have a role on the app")}.get(
                 name, ("compte par compte", "ont un rôle sur l'app"))
    for said in words:
        assert said in text, f"{name}: {said}"


# ── A WhatsApp number of the customer (0.96.0) ────────────────────────────────────────────────

def test_a_whatsapp_number_is_connected_like_the_others():
    seen: List[httpx.Request] = []
    _functions(seen).channels.link("accueil", Channel.WHATSAPP, return_url=BACK)
    assert [r.url.path for r in seen] == ["/v1/functions/accueil/channels/whatsapp/link"]
    assert parse_channel_return(f"{BACK}?channel=whatsapp&result=already_has_number") == (
        Channel.WHATSAPP, ChannelLinkResult.ALREADY_HAS_NUMBER)
    code, out, err, _ = _run(["channels", "connect", "accueil", "whatsapp", "--return-url", BACK])
    assert (code, err) == (0, "") and "owner of the WhatsApp number" in out


def test_a_bot_on_whatsapp_alone_hears_its_number():
    bot = Bot("accueil")

    @bot.on_message
    def answer(message, ctx):
        return Reply.text("Bonjour")

    heard = []

    @bot.on_channel_connected
    def connected(connected: ChannelConnected, ctx: Context) -> None:
        heard.append((connected.channel, connected.account_id))

    assert bot.manifest()["evenements"] == ["whatsapp.message", "channel.connected"]
    bot.test_channel_connected(Channel.WHATSAPP, account_id="555000111222333", account_name="Salon Awa")
    assert heard == [(Channel.WHATSAPP, "555000111222333")]
