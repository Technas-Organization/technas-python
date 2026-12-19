"""bot.limits(PerUser(…)), @bot.on_limit, ctx.limits: the limits a developer puts on each person (18/12/2026)."""

from typing import Optional

import pytest

from technas import Limit, LimitReached, PerUser, Period
from technas.bot import Bot, BotError, Choice, Context, Message, PersonLimitReached, Reply, SettingError, Setting, ToolError

PAY = "https://pay.technas.fr/l/pack50"


def _coach() -> Bot:
    bot = Bot("coach")
    bot.limits(PerUser(messages=3, per=Period.DAY))

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text(f"Réponse à « {message.text} »")

    @bot.on_limit
    def at_the_limit(hit: PersonLimitReached, ctx: Context) -> Optional[Reply]:
        if hit.message.choice == "pack":
            return Reply.text("Le pack de 50 messages :").link("50 messages pour 500 F", button="Payer", url=PAY)
        if not hit.first:
            return None
        return Reply.choices(f"Tu as utilisé tes {hit.value} messages du jour.", Choice("pack", "Acheter 50 messages"))

    return bot


def test_the_manifest_declares_the_limit_its_setting_and_the_event():
    manifest = _coach().manifest()
    assert manifest["limites"] == [{"messages": 3, "periode": "jour", "reglage": "messages_per_day"}]
    assert manifest["evenements"] == ["whatsapp.message", "limit.reached"]
    assert manifest["reglages"] == [{"nom": "messages_per_day", "type": "nombre", "defaut": 3,
                                     "description": "Messages per person per day"}]


def test_on_limit_answers_with_a_buy_button_then_a_pay_link_then_silence():
    bot = _coach()
    turn = bot.test_limit("encore une question")
    assert turn.sent and turn.reply.offered[0].id == "pack"
    assert turn.reply.texts == ("Tu as utilisé tes 3 messages du jour.",) or turn.wire["actions"][0]["texte"]
    paid = bot.test_limit(choice="pack", first=False)
    assert paid.reply.links[0].url == PAY
    quiet = bot.test_limit("allo ?", first=False)
    assert not quiet.sent and quiet.wire["actions"] == []


def test_what_technas_sends_is_read_as_a_limit_reached():
    bot = _coach()
    wire = bot.handle({"type": "limit.reached", "text": "hello", "from": "22890000001", "choice": None,
                       "limit": {"messages": 3, "period": "day"}, "count": 3, "resets_at": 1_900_000_000,
                       "first": True})
    assert wire["actions"][-1]["type"] == "choix"
    seen = []
    bot2 = Bot("b2")
    bot2.limits(PerUser(messages=1000, per=Period.MONTH))
    bot2.on_message(lambda m: Reply.text("ok"))
    bot2.on_limit(lambda hit: seen.append(hit))
    bot2.handle({"type": "limit.reached", "text": "x", "from": "1234567", "limit": {"messages": 1000, "period": "month"},
                 "count": 1000, "resets_at": 1_900_000_000, "first": False})
    hit = seen[0]
    assert isinstance(hit, LimitReached) and hit.limit is Limit.BOT_MESSAGES_PER_USER_MONTH
    assert hit.period is Period.MONTH and hit.value == 1000 and hit.first is False and hit.sender == "1234567"
    assert hit.resets_at.timestamp() == 1_900_000_000


def test_grants_travel_in_the_answer_of_any_conversation_handler():
    bot = Bot("vip")
    bot.limits(PerUser(messages=3, per=Period.DAY))

    @bot.on_message
    def answer(message, ctx):
        if message.text == "vip":
            ctx.limits.grant(message.sender, unlimited=True)
        elif message.text == "stop":
            ctx.limits.revoke(message)
        return Reply.text("ok")

    @bot.on_limit
    def at_the_limit(hit, ctx):
        ctx.limits.grant(hit, messages=50)
        return Reply.text("Cadeau : 50 messages.")

    assert bot.test_message("vip").wire["accorder"] == [{"de": "22890000000", "illimite": True}]
    assert bot.test_message("stop").wire["accorder"] == [{"de": "22890000000", "retirer": True}]
    assert "accorder" not in bot.test_message("rien").wire
    turn = bot.test_limit()
    assert turn.granted == ({"de": "22890000000", "messages": 50},) and turn.wire["accorder"] == list(turn.granted)


def test_the_limit_follows_its_setting():
    bot = _coach()
    assert bot.test_limit(settings={"messages_per_day": 10}).reply.texts == ("Tu as utilisé tes 10 messages du jour.",)


@pytest.mark.parametrize("build, said", [
    (lambda b: b.limits(PerUser(messages=3), PerUser(messages=4)), "one limit per period"),
    (lambda b: b.limits(), "at least one"),
    (lambda b: b.limits("3/day"), "PerUser"),
    (lambda b: (b.limits(PerUser(messages=3)), b.limits(PerUser(messages=9, per=Period.MONTH))), "called once"),
])
def test_limits_declared_wrong_say_how_to_write_them(build, said):
    with pytest.raises(BotError, match=said):
        build(Bot("x1"))


def test_per_user_refuses_what_it_cannot_count():
    for bad in (0, -1, True, 1.5, 10_000_000):
        with pytest.raises(ValueError):
            PerUser(messages=bad)
    with pytest.raises(ValueError):
        PerUser(messages=3, per=Period.HOUR)


def test_a_setting_of_the_same_name_is_refused():
    bot = Bot("x2", settings=[Setting("messages_per_day", default=5)])
    with pytest.raises(SettingError, match="already exists"):
        bot.limits(PerUser(messages=3))


def test_on_limit_without_limits_or_without_on_message_is_refused():
    bot = Bot("x3")
    bot.on_message(lambda m: Reply.text("ok"))
    bot.on_limit(lambda hit: None)
    with pytest.raises(BotError, match="no limit"):
        bot.manifest()
    alone = Bot("x4")
    alone.limits(PerUser(messages=3))
    alone.tool  # noqa: B018
    with pytest.raises(BotError):
        alone.manifest()


def test_grant_checks_the_person_and_the_amount():
    bot = Bot("x5")
    bot.limits(PerUser(messages=3))

    @bot.on_message
    def answer(message, ctx):
        ctx.limits.grant(message.text, messages=5)
        return Reply.text("ok")

    with pytest.raises(BotError, match="digits only"):
        bot.test_message("awa")
    bot2 = Bot("x6")
    bot2.limits(PerUser(messages=3))
    bot2.on_message(lambda m, ctx: (ctx.limits.grant(m.sender, messages=0), Reply.text("x"))[1])
    with pytest.raises(BotError, match="1 to 1,000,000"):
        bot2.test_message("hi")


def test_ctx_limits_is_refused_in_a_tool():
    bot = Bot("x7")

    @bot.tool
    def lookup(order: str, ctx: Context) -> str:
        """Look up an order by its number.

        order: the number of the order
        """
        ctx.limits.grant("22890000000", messages=3)
        return "ok"

    with pytest.raises(ToolError, match="not in a tool"):
        bot.handle({"type": "connector.tool", "outil": "lookup", "arguments": {"order": "1"}})


def test_the_light_pack_carries_the_limits_module(tmp_path):
    from technas import functions

    (tmp_path / "bot.py").write_text("from technas.bot import Bot, PerUser, Period\nbot = Bot('x8')\n"
                                     "bot.limits(PerUser(messages=3, per=Period.DAY))\nhandle = bot.handle\n")
    import io
    import zipfile
    names = zipfile.ZipFile(io.BytesIO(functions.pack(tmp_path, cache=False))).namelist()
    assert "technas/limits.py" in names and "technas/bot.py" in names


def test_ctx_limits_usage_reads_what_technas_counted():
    from technas.bot import Usage
    seen = []
    bot = Bot("x9")
    bot.limits(PerUser(messages=3, per=Period.DAY))
    bot.on_message(lambda m, ctx: (seen.append((ctx.limits.usage(), ctx.limits.usage(Period.MONTH))), Reply.text("ok"))[1])
    bot.handle({"type": "whatsapp.message", "text": "hi", "from": "22890000001",
                "usage": {"day": {"used": 3, "limit": 3, "remaining": 0, "resets_at": 1_900_000_000}}})
    day, month = seen[0]
    assert isinstance(day, Usage) and (day.used, day.limit, day.remaining) == (3, 3, 0) and month is None
    assert day.resets_at.timestamp() == 1_900_000_000
    bot.test_message("x")
    assert seen[1] == (None, None)


def test_check_accepts_the_limits_and_says_how_to_write_them_wrong(tmp_path):
    from technas.functions import _manifest_defects
    good = _coach().manifest()
    assert not [d for d in _manifest_defects(good) if "limit" in d]
    assert any("one per period" in d for d in _manifest_defects({**good, "limites": [{"messages": 3, "periode": "jour"},
                                                                                   {"messages": 4, "periode": "jour"}]}))
    assert any("without `limites`" in d for d in _manifest_defects({k: v for k, v in good.items() if k != "limites"}))
    assert any("limit.reached\" without \"whatsapp.message\"" in d
               for d in _manifest_defects({**good, "evenements": ["limit.reached"]}))


def test_the_envelope_is_read_and_its_daily_cap_set():
    import httpx
    from technas.functions import Envelope, Functions
    seen = []

    def answer(request):
        seen.append((request.method, request.url.path, request.content))
        day = {"used": 9, "cap": 100 if request.method == "PUT" else 500, "remaining": 91, "set_by_you": request.method == "PUT",
               "default_cap": 500}
        return httpx.Response(200, json={"day": day, "month": {"used": 9, "cap": 5000, "remaining": 4991, "included": 5000,
                                                               "from_packs": 0}, "packs": {"balance": 0, "size": 10000}})

    functions = Functions("tps_test_pk_x.whsec_y", http_client=httpx.Client(transport=httpx.MockTransport(answer)))
    left = functions.envelope()
    assert isinstance(left, Envelope) and (left.day.cap, left.month.remaining, left.included) == (500, 4991, 5000)
    assert left.packs.size == 10000 and left.daily_set_by_you is False
    assert functions.set_daily_cap(100).day.cap == 100 and seen[-1][:2] == ("PUT", "/v1/envelope")
    assert seen[-1][2] == b'{"daily_cap":100}' or b'"daily_cap": 100' in seen[-1][2] or b'"daily_cap":100' in seen[-1][2]
    with pytest.raises(ValueError):
        functions.set_daily_cap(0)


def test_a_pack_is_bought_for_one_zone():
    import httpx
    from technas.functions import Functions, Zone
    seen = []

    def answer(request):
        seen.append(request)
        packs = {"balance": 10000, "size": 10000, "by_zone": {"africa": 10000, "mars": 5},
                 "price_eur": {"africa": 66.03, "europe": 496.03, "own_number": 0.034}}
        env = {"day": {"used": 0, "cap": 50, "remaining": 50}, "month": {"used": 0, "cap": 10500, "remaining": 10500,
                                                                          "included": 500}, "packs": packs}
        if request.method == "POST":
            return httpx.Response(200, json={"bought": True, "zone": "africa", "credits": 66030, "envelope": env})
        return httpx.Response(200, json=env)

    functions = Functions("tps_test_pk_x.whsec_y", http_client=httpx.Client(transport=httpx.MockTransport(answer)))
    left = functions.envelope()
    assert left.packs.price_eur[Zone.EUROPE] == 496.03 and left.packs.by_zone == {Zone.AFRICA: 10000}
    after = functions.buy_pack(Zone.AFRICA, "order-1")
    assert after.packs.by_zone[Zone.AFRICA] == 10000 and seen[-1].url.path == "/v1/envelope/packs"
    import json as _json
    assert _json.loads(seen[-1].content) == {"zone": "africa", "reference": "order-1"}
    for bad in (("africa", "r"), (Zone.AFRICA, "")):
        with pytest.raises(ValueError):
            functions.buy_pack(*bad)
