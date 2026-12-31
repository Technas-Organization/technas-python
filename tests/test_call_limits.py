"""The limits of calls, as for messages: bot.limits(PerUser(calls=…), PerBot(…), MaxCallDuration(…)), @bot.on_limit
on a call, @bot.on_limit_near, ctx.limits.grant(calls=…) and MaxPricePerMinute (0.38.0)."""

from typing import Optional

import pytest

import technas
from technas import (AlerteDeLimite, DureeMaxDAppel, LimitAlert, LimitMessage, LimitScope, MaxCallDuration,
                     MaxPricePerMinute, MessageDeLimite, ParBot, ParPersonne, PerBot, PerUser, Period, Periode, Portee,
                     PrixMaxParMinute)
from technas.bot import (Allowed, Bot, BotError, Calls, CallTurn, Channel, Context, Country, LimitNear,
                         LimitNearTurn, Message, PersonLimitReached, Reply, ReplyError, Say)
from technas.functions import EVENTS, LIMIT_NEAR_EVENT, FunctionsError, check, read_manifest
from technas.limits import MAX_CALLS

CONTRACT = {"limites": [{"appels": 3, "periode": "jour"},
                        {"minutes": 60, "periode": "mois"},
                        {"minutes": 2000, "periode": "mois", "portee": "bot"}],
            "duree_max_min": 30, "alertes": [80, 95], "mot": {"texte": "À bientôt {reprise}", "fois": 1}}


def _desk(*, near: bool = True) -> Bot:
    bot = Bot("accueil")
    bot.limits(PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, per=Period.MONTH),
               PerBot(call_minutes=2000, per=Period.MONTH), MaxCallDuration(minutes=30),
               call_alerts=[LimitAlert.percent(95), LimitAlert.percent(80)],
               call_message=LimitMessage("À bientôt {reprise}", times=1))

    @bot.on_call_speech
    def speech(turn: CallTurn, ctx: Context) -> Say:
        return Say("Bonjour.")

    @bot.on_limit
    def at_the_limit(hit: PersonLimitReached, ctx: Context) -> Optional[Reply]:
        ctx.state["seen"] = [hit.channel.value, hit.scope.value, hit.calls, hit.call_minutes, hit.messages]
        if not hit.first:
            return None
        ctx.limits.grant(hit, call_minutes=10)
        return Reply.text(f"Limite de {hit.value} atteinte, 10 minutes offertes.")

    if near:
        @bot.on_limit_near
        def nearly(alert: LimitNear, ctx: Context) -> None:
            ctx.log(f"{alert.percent} % : {alert.remaining} sur {alert.limit}")
            ctx.state["near"] = alert.percent
    return bot


# ── The manifest ─────────────────────────────────────────────────────────────

def test_the_manifest_is_the_block_the_hub_reads():
    manifest = _desk().manifest()
    assert manifest["limites_d_appel"] == CONTRACT
    assert manifest["evenements"] == ["call.speech", "limit.reached", "limit.near"]
    assert "limites" not in manifest and "reglages" not in manifest      # a limit of calls is not a setting


def test_message_limits_are_written_as_before_next_to_the_calls():
    bot = Bot("deux")
    bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(calls=2, per=Period.DAY), message=LimitMessage("Demain."))
    bot.on_message(lambda message: Reply.text("ok"))
    bot.on_call_speech(lambda turn: Say("Bonjour."))
    manifest = bot.manifest()
    assert manifest["limites"] == [{"messages": 50, "periode": "jour", "reglage": "messages_per_day"}]
    assert manifest["limites_d_appel"] == {"limites": [{"appels": 2, "periode": "jour"}]}
    assert manifest["mot_de_limite"] == {"texte": "Demain.", "fois": 1}
    assert bot.user_limits[0].messages == 50 and bot.call_limits[0].calls == 2
    assert [setting["nom"] for setting in manifest["reglages"]] == ["messages_per_day"]


def test_the_same_in_french():
    bot = Bot("accueil_fr")
    bot.limites(ParPersonne(appels=3, par=Periode.DAY), ParPersonne(minutes_d_appel=60, par=Periode.MONTH),
                ParBot(minutes_d_appel=2000, par=Periode.MONTH), DureeMaxDAppel(minutes=30),
                alertes_d_appel=[AlerteDeLimite.pourcentage(80), AlerteDeLimite.pourcentage(95)],
                message_d_appel=MessageDeLimite("À bientôt {reprise}", fois=1))
    bot.on_call_speech(lambda turn: Say("Bonjour."))
    bot.on_limite_proche(lambda near: None)
    assert bot.manifest()["limites_d_appel"] == CONTRACT
    assert Periode is Period and Portee is LimitScope and DureeMaxDAppel is MaxCallDuration and AlerteDeLimite is LimitAlert
    assert isinstance(ParPersonne(messages=5), PerUser) and ParPersonne(messages=5, reglage="quota").setting == "quota"


def test_a_bot_answered_by_our_ai_declares_them_too():
    bot = Bot("ia", calls=Calls.AI)
    bot.instructions("Tu réponds aux horaires.")
    bot.on_message(lambda message: Reply.text("ok"))
    bot.limits(MaxCallDuration(minutes=5), PerBot(calls=100, per=Period.DAY))
    manifest = bot.manifest()
    assert manifest["limites_d_appel"] == {"limites": [{"appels": 100, "periode": "jour", "portee": "bot"}],
                                           "duree_max_min": 5}
    assert manifest["appels"] == {"mode": "ia"} and "limit.reached" not in manifest["evenements"]


# ── The bounds of Technas, said before the deploy ────────────────────────────

@pytest.mark.parametrize("measure, scope, per, cap", [
    ("calls", LimitScope.USER, Period.DAY, 20), ("calls", LimitScope.USER, Period.MONTH, 200),
    ("call_minutes", LimitScope.USER, Period.DAY, 120), ("call_minutes", LimitScope.USER, Period.MONTH, 1200),
    ("calls", LimitScope.BOT, Period.DAY, 2000), ("calls", LimitScope.BOT, Period.MONTH, 30000),
    ("call_minutes", LimitScope.BOT, Period.DAY, 6000), ("call_minutes", LimitScope.BOT, Period.MONTH, 100000),
])
def test_each_cap_is_the_one_of_technas(measure, scope, per, cap):
    kind = PerUser if scope is LimitScope.USER else PerBot
    assert MAX_CALLS[(measure, scope, per)] == cap and len(MAX_CALLS) == 8
    assert getattr(kind(**{measure: cap}, per=per), measure) == cap
    assert kind(**{measure: 1}, per=per).scope is scope
    for bad in (0, cap + 1, True, 1.5, "3"):
        with pytest.raises(ValueError, match=f"from 1 to {cap:,}"):
            kind(**{measure: bad}, per=per)


@pytest.mark.parametrize("build", [
    lambda: PerUser(), lambda: PerUser(messages=5, calls=2), lambda: PerUser(calls=2, call_minutes=10),
    lambda: PerBot(), lambda: PerBot(calls=2, call_minutes=10), lambda: PerUser(calls=2, per=Period.HOUR),
    lambda: PerBot(calls=2, per=Period.MINUTE), lambda: PerUser(calls=2, setting="quota"),
    lambda: MaxCallDuration(minutes=0), lambda: MaxCallDuration(minutes=31), lambda: MaxCallDuration(minutes=True),
    lambda: LimitAlert.percent(0), lambda: LimitAlert.percent(100), lambda: LimitAlert.percent(80.0),
    lambda: MaxPricePerMinute(eur=0), lambda: MaxPricePerMinute(eur=10.5), lambda: MaxPricePerMinute(eur="0.08"),
    lambda: MaxPricePerMinute(eur=0.0000001),
])
def test_what_cannot_be_counted_is_refused(build):
    with pytest.raises(ValueError):
        build()


@pytest.mark.parametrize("build, said", [
    (lambda b: b.limits(PerUser(calls=3), PerUser(calls=4)), "same thing"),
    (lambda b: b.limits(PerBot(calls=3), PerBot(calls=4)), "same thing"),
    (lambda b: b.limits(MaxCallDuration(minutes=5), MaxCallDuration(minutes=6)), "one MaxCallDuration"),
    (lambda b: b.limits(PerUser(calls=3), call_alerts=[80, 95]), "never a bare number"),
    (lambda b: b.limits(PerUser(calls=3), call_alerts=[LimitAlert.percent(n) for n in (10, 20, 30, 40, 50, 60)]), "5 alerts"),
    (lambda b: b.limits(PerUser(calls=3), call_message="À demain"), "never a bare text"),
    (lambda b: b.limits(PerUser(calls=3), call_message=LimitMessage("a"), message_d_appel=LimitMessage("b")), "not two"),
    (lambda b: (b.limits(PerUser(calls=3)), b.limits(MaxCallDuration(minutes=5))), "called once"),
    (lambda b: b.limits({"appels": 3}), "PerUser"),
])
def test_limits_of_calls_declared_wrong_say_how_to_write_them(build, said):
    with pytest.raises(BotError, match=said):
        build(Bot("x1"))


def test_a_user_limit_and_a_bot_limit_of_the_same_measure_live_together():
    bot = Bot("x2")
    bot.limits(PerUser(calls=3), PerBot(calls=300), PerUser(calls=30, per=Period.MONTH),
               call_alerts=[LimitAlert.percent(80), LimitAlert.percent(80)])
    bot.on_call_speech(lambda turn: Say("Bonjour."))
    block = bot.manifest()["limites_d_appel"]
    assert len(block["limites"]) == 3 and block["alertes"] == [80]


def test_the_manifest_refuses_what_technas_would_refuse():
    silent = Bot("x3")
    silent.limits(PerUser(calls=3))
    silent.on_message(lambda message: Reply.text("ok"))
    with pytest.raises(BotError, match="nothing that answers a call"):
        silent.manifest()
    with pytest.raises(BotError, match="no alert"):
        bot = Bot("x4")
        bot.limits(PerUser(calls=3))
        bot.on_call_speech(lambda turn: Say("Bonjour."))
        bot.on_limit_near(lambda near: None)
        bot.manifest()
    with pytest.raises(BotError, match="ONE @bot.on_limit_near"):
        _desk().on_limit_near(lambda near: None)
    with pytest.raises(BotError, match="no limit"):
        bot = Bot("x5")
        bot.on_call_speech(lambda turn: Say("Bonjour."))
        bot.on_limit(lambda hit: None)
        bot.manifest()


# ── What Technas sends ───────────────────────────────────────────────────────

def test_a_call_refused_is_read_with_its_channel_its_scope_and_its_measure():
    bot = _desk()
    wire = bot.handle({"type": "limit.reached", "call": "c-1", "from": "22890000001", "channel": "call",
                       "limit": {"calls": 3, "period": "day", "scope": "user"}, "count": 3,
                       "resets_at": 1_900_000_000, "first": True, "reprise": "demain à partir de 0 h"})
    assert wire["actions"] == [{"type": "texte", "texte": "Limite de 3 atteinte, 10 minutes offertes."}]
    assert wire["accorder"] == [{"de": "22890000001", "minutes_d_appel": 10}]
    assert wire["etat"]["seen"] == ["call", "user", 3, None, None]
    hit = PersonLimitReached.from_event({"type": "limit.reached", "call": "c-2", "from": "22890000002",
                                         "channel": "call", "limit": {"call_minutes": 2000, "period": "month",
                                                                      "scope": "bot"},
                                         "count": 2000, "resets_at": 1_900_000_000, "first": False,
                                         "reprise": "le 1er janvier"})
    assert (hit.channel, hit.scope, hit.calls, hit.call_minutes, hit.messages) == (Channel.CALL, LimitScope.BOT, None, 2000, None)
    assert (hit.value, hit.count, hit.period, hit.first, hit.call_id) == (2000, 2000, Period.MONTH, False, "c-2")
    assert hit.on_call and hit.limit is None and hit.sender == "22890000002" and hit.message.text == ""
    assert hit.local_resume() == "le 1er janvier" and isinstance(hit, technas.LimitReached)
    assert "call_minutes=2000" in repr(hit) and "LimitScope.BOT" in repr(hit)


def test_a_message_refused_keeps_its_fields_and_gains_the_new_ones():
    hit = PersonLimitReached.from_event({"type": "limit.reached", "text": "encore", "from": "1234567",
                                         "limit": {"messages": 50, "period": "day"}, "count": 50,
                                         "resets_at": 1_900_000_000, "first": True})
    assert (hit.value, hit.period, hit.count, hit.first, hit.message.text) == (50, Period.DAY, 50, True, "encore")
    assert hit.limit is technas.Limit.BOT_MESSAGES_PER_USER_DAY
    assert (hit.channel, hit.scope, hit.messages, hit.calls, hit.call_minutes, hit.call_id) == (
        Channel.WHATSAPP, LimitScope.USER, 50, None, None, None)
    assert not hit.on_call and repr(hit) == "PersonLimitReached(value=50, period=Period.DAY, count=50, first=True)"


def test_limit_near_is_read_and_its_answer_is_sent_to_nobody():
    bot = _desk()
    seen = []
    other = Bot("y1")
    other.limits(PerBot(call_minutes=2000, per=Period.MONTH), call_alerts=[LimitAlert.percent(80)])
    other.on_call_speech(lambda turn: Say("Bonjour."))
    other.on_limit_near(lambda near: seen.append(near) or Reply.text("ignored"))
    event = {"type": "limit.near", "call": "c-3", "from": "22890000003", "channel": "call",
             "limit": {"call_minutes": 2000, "period": "month", "scope": "bot"}, "percent": 80, "used": 1600,
             "remaining": 400, "resets_at": 1_900_000_000}
    assert other.handle(event) == {"actions": []}
    near = seen[0]
    assert (near.limit, near.percent, near.used, near.remaining) == (2000, 80, 1600, 400)
    assert (near.channel, near.scope, near.period, near.calls, near.call_minutes) == (
        Channel.CALL, LimitScope.BOT, Period.MONTH, None, 2000)
    assert near.resets_at.timestamp() == 1_900_000_000 and near.sender == "22890000003" and near.call_id == "c-3"
    wire = bot.handle({**event, "limit": {"calls": 3, "period": "day", "scope": "user"}, "used": 3, "remaining": 0})
    assert wire == {"actions": [], "etat": {"near": 80}}
    with pytest.raises(BotError, match="no @bot.on_limit_near"):
        _desk(near=False).handle(event)


# ── Played here ──────────────────────────────────────────────────────────────

def test_a_refused_call_is_played_here():
    bot = _desk()
    turn = bot.test_call_limit()
    assert turn.sent and turn.reply.texts == ("Limite de 3 atteinte, 10 minutes offertes.",)
    assert turn.granted == ({"de": "22890000000", "minutes_d_appel": 10},)
    assert turn.state["seen"] == ["call", "user", 3, None, None]
    again = bot.test_call_limit(first=False)
    assert not again.sent and again.wire["actions"] == [] and again.granted == ()
    month = bot.test_call_limit(call_minutes=True, per=Period.MONTH)
    assert month.state["seen"] == ["call", "user", None, 60, None]
    whole = bot.test_call_limit(per=Period.MONTH, scope=LimitScope.BOT)
    assert whole.state["seen"] == ["call", "bot", None, 2000, None]
    closed = bot.test_call_limit(window=False)       # a call does not open the 24 hours: nothing is written
    assert not closed.sent and closed.reply is not None
    with pytest.raises(BotError, match="no such limit"):
        bot.test_call_limit(per=Period.DAY, scope=LimitScope.BOT)
    with pytest.raises(BotError, match="one measure"):
        bot.test_call_limit(calls=True, call_minutes=True)
    with pytest.raises(BotError, match="LimitScope"):
        bot.test_call_limit(scope="bot")


def test_on_limit_cannot_speak_to_a_call_that_was_refused():
    bot = Bot("y2")
    bot.limits(PerUser(calls=1))
    bot.on_call_speech(lambda turn: Say("Bonjour."))
    bot.on_limit(lambda hit: Say("Trop d'appels."))
    with pytest.raises(ReplyError, match="the voice already said why"):
        bot.test_call_limit()


def test_an_alert_is_played_here():
    bot = _desk()
    turn = bot.test_limit_near()
    assert isinstance(turn, LimitNearTurn) and turn.logs == ("80 % : 0 sur 3",) and turn.state == {"near": 80}
    assert turn.wire == {"actions": [], "etat": {"near": 80}}
    late = bot.test_limit_near(95, call_minutes=True, per=Period.MONTH)
    assert late.logs == ("95 % : 3 sur 60",)
    with pytest.raises(BotError, match=r"declares the alerts \[80, 95\]"):
        bot.test_limit_near(50)
    with pytest.raises(BotError, match="declares no alert"):
        other = Bot("y3")
        other.limits(PerUser(calls=1))
        other.test_limit_near()


# ── ctx.limits.grant for calls ───────────────────────────────────────────────

def test_grants_for_calls_travel_with_the_keys_the_hub_reads():
    bot = Bot("vip")
    bot.limits(PerUser(messages=3), PerUser(calls=1))
    bot.on_call_speech(lambda turn: Say("Bonjour."))

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if message.text == "calls":
            ctx.limits.grant(message.sender, calls=2)
        elif message.text == "minutes":
            ctx.limits.grant(message, call_minutes=30)
        elif message.text == "vip":
            ctx.limits.grant(message.sender, unlimited_calls=True)
        elif message.text == "normal":
            ctx.limits.grant(message.sender, unlimited_calls=False)
        elif message.text == "stop":
            ctx.limits.grant(message.sender, revoke_calls=True)
            ctx.limits.revoke_calls(message.sender)
        elif message.text == "both":
            ctx.limits.grant(message.sender, messages=10)
            ctx.limits.grant(message.sender, calls=1)
        return Reply.text("ok")

    def granted(text):
        return bot.test_message(text).wire.get("accorder")

    assert granted("calls") == [{"de": "22890000000", "appels": 2}]
    assert granted("minutes") == [{"de": "22890000000", "minutes_d_appel": 30}]
    assert granted("vip") == [{"de": "22890000000", "appels_illimites": True}]
    assert granted("normal") == [{"de": "22890000000", "appels_illimites": False}]
    assert granted("stop") == [{"de": "22890000000", "retirer_appels": True}] * 2
    assert granted("both") == [{"de": "22890000000", "messages": 10}, {"de": "22890000000", "appels": 1}]
    assert granted("rien") is None


@pytest.mark.parametrize("asked, said", [
    ({"calls": 2, "call_minutes": 10}, "ONE of"), ({"messages": 5, "calls": 2}, "ONE of"), ({}, "one of the two"),
    ({"calls": 0}, "from 1 to 1,000,000"), ({"call_minutes": True}, "from 1 to 1,000,000"),
    ({"calls": 1_000_001}, "from 1 to 1,000,000"), ({"unlimited_calls": 1}, "True or False"),
    ({"revoke_calls": False}, "is True"),
])
def test_a_grant_says_one_thing(asked, said):
    bot = Bot("z1")
    bot.on_message(lambda message, ctx: ctx.limits.grant(message.sender, **asked) or Reply.text("ok"))
    with pytest.raises(BotError, match=said):
        bot.test_message("x")


# ── Countries: the price of a minute ─────────────────────────────────────────

def test_the_price_of_a_minute_is_written_in_micro_euros():
    bot = Bot("pays")
    bot.on_message(lambda message: Reply.text("ok"))
    bot.countries(Allowed(Country.TG), technas.MaxPricePerMessage(eur=0.01), MaxPricePerMinute(eur=0.08))
    assert bot.manifest()["pays"] == {"autorises": ["TG"], "prix_max_ueur": 10000, "prix_max_minute_ueur": 80000}
    alone = Bot("pays_fr")
    alone.on_message(lambda message: Reply.text("ok"))
    alone.pays(PrixMaxParMinute(euros=10))
    assert alone.manifest()["pays"] == {"prix_max_minute_ueur": 10_000_000}
    assert isinstance(alone.manifest()["pays"]["prix_max_minute_ueur"], int)
    with pytest.raises(BotError, match="One MaxPricePerMinute"):
        Bot("deux").countries(technas.Blocked(Country.FR), MaxPricePerMinute(eur=0.05), MaxPricePerMinute(eur=0.06))


def test_set_countries_says_the_price_of_a_minute_lives_in_the_code():
    with pytest.raises(ValueError, match="in the code of the bot"):
        technas.Technas("tps_test_pk_x.whsec_y").functions.set_countries("shop", MaxPricePerMinute(eur=0.08))


# ── technas check / deploy read the same manifest ────────────────────────────

FOLDER_BOT = '''
from technas.bot import (Allowed, Bot, BurstGrouping, CallTurn, Context, Country, LimitAlert, LimitMessage, LimitNear,
                         MaxCallDuration, MaxPricePerMinute, PerBot, PerUser, Period, PersonLimitReached, Reply, Say)

bot = Bot("accueil")
bot.limits(PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, per=Period.MONTH),
           PerBot(call_minutes=2000, per=Period.MONTH), MaxCallDuration(minutes=30),
           call_alerts=[LimitAlert.percent(80), LimitAlert.percent(95)],
           call_message=LimitMessage("À bientôt {reprise}", times=1), abuse_message=LimitMessage("Trop, {reprise}."))
bot.countries(Allowed(Country.TG), MaxPricePerMinute(eur=0.08))
bot.group_bursts(BurstGrouping(wait_s=3))


@bot.on_call_speech
def speech(turn: CallTurn, ctx: Context) -> Say:
    return Say("Bonjour.")


@bot.on_limit
def at_the_limit(hit: PersonLimitReached, ctx: Context):
    return Reply.text("Plus tard.")


@bot.on_limit_near
def nearly(near: LimitNear, ctx: Context) -> None:
    ctx.log(str(near.percent))


handle = bot.handle
'''


def _folder(tmp_path, source=FOLDER_BOT, written='{"runtime": "python", "entree": "bot.py"}'):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(written, encoding="utf-8")
    (root / "bot.py").write_text(source, encoding="utf-8")
    return root


def test_check_and_deploy_accept_the_limits_of_calls_and_the_keys_of_the_countries(tmp_path):
    root = _folder(tmp_path)
    manifest = check(root).manifest
    assert manifest["limites_d_appel"] == CONTRACT and manifest == read_manifest(root)
    assert manifest["evenements"] == ["call.speech", "limit.reached", "limit.near"] and LIMIT_NEAR_EVENT in EVENTS
    # With the keys of the countries, of the anti-abuse text and of the bursts, in the same manifest.
    assert manifest["pays"] == {"autorises": ["TG"], "prix_max_minute_ueur": 80000}
    assert manifest["mot_anti_abus"] == {"texte": "Trop, {reprise}.", "fois": 1}
    assert manifest["regroupement"] == {"attente_s": 3.0}


@pytest.mark.parametrize("block, said", [
    ({"limites": [{"appels": 21, "periode": "jour"}]}, "from 1 to 20"),
    ({"limites": [{"minutes": 100001, "periode": "mois", "portee": "bot"}]}, "from 1 to 100000"),
    ({"limites": [{"appels": 3, "periode": "jour"}, {"appels": 4, "periode": "jour"}]}, "one limit of appels"),
    ({"limites": [{"appels": 3, "minutes": 4, "periode": "jour"}]}, "`limites_d_appel` is"),
    ({"limites": [{"appels": 3, "periode": "semaine"}]}, "`limites_d_appel` is"),
    ({"duree_max_min": 31}, "from 1 to 30"),
    ({"alertes": [80, 100]}, "from 1 to 99"),
    ({"alertes": [1, 2, 3, 4, 5, 6]}, "5 whole numbers at most"),
    ({"mot": {"texte": "", "fois": 1}}, "limites_d_appel.mot"),
    ({"duree": 5}, "`limites_d_appel` is"),
    ({"duree_max_min": 5}, "without `limites_d_appel.alertes`"),
])
def test_a_manifest_written_by_hand_gets_the_defects_technas_would_give(tmp_path, block, said):
    import json

    written = {"nom": "accueil", "runtime": "python", "entree": "bot.py",
               "evenements": ["call.speech", "limit.reached", "limit.near"], "limites_d_appel": block}
    root = _folder(tmp_path, "def handle(event, ctx):\n    return {}\n", json.dumps(written))
    with pytest.raises(FunctionsError) as refused:
        read_manifest(root)
    assert any(said in defect for defect in refused.value.defects), refused.value.defects


def test_a_hand_written_manifest_with_limit_reached_for_calls_alone_is_accepted(tmp_path):
    import json

    written = {"nom": "accueil", "runtime": "python", "entree": "bot.py",
               "evenements": ["call.speech", "limit.reached", "limit.near"],
               "limites_d_appel": {"limites": [{"appels": 3, "periode": "jour"}], "alertes": [80]}}
    root = _folder(tmp_path, "def handle(event, ctx):\n    return {}\n", json.dumps(written))
    assert read_manifest(root)["limites_d_appel"] == written["limites_d_appel"]
    del written["limites_d_appel"]
    (root / "technas.json").write_text(json.dumps(written), encoding="utf-8")
    with pytest.raises(FunctionsError) as refused:
        read_manifest(root)
    assert any("limit.reached" in defect for defect in refused.value.defects)


def test_the_new_names_are_exported():
    for name in ("PerBot", "ParBot", "ParPersonne", "Periode", "LimitScope", "Portee", "MaxCallDuration",
                 "DureeMaxDAppel", "LimitAlert", "AlerteDeLimite", "MaxPricePerMinute", "PrixMaxParMinute"):
        assert name in technas.__all__ and getattr(technas, name) is getattr(technas.bot, name)
    for name in ("LimitNear", "LimitNearTurn"):
        assert name in technas.bot.__all__
    assert technas.__version__ == "0.101.0"
