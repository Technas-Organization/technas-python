"""Take a payment in a bot: the same table, the same refusals and the same words as technas-node (test/sales.test.mjs)."""
import json

import httpx
import pytest

from technas.bot import Bot, BotError, Channel, Reply, ReplyError
from technas.credits import Credits, Pack
from technas.functions import Functions, FunctionsError, sale_event
from technas.sales import Kind, Method, Product, RefusalReason, SalesError, choose

PAGE = "https://pay-api.technas.fr/checkout/0b1c2d3e-aaaa"
EXAM = Product("exam", "Mock exam", description="Corrected.", stars=77)
BOOK = Product("book", "Workbook", kind=Kind.OBJECT)
CONTACT = {"support": "help@example.com", "terms": "https://example.com/terms"}
ALL = [Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER, Channel.TELEGRAM]


def shop(*products, **contact):
    bot = Bot("shop", channels=ALL, language="en")
    bot.sell(*(products or (EXAM, BOOK)), **(contact or CONTACT))

    @bot.on_message
    def answer(message, ctx):
        asked = ctx.sales.request(message.text or "exam", data={"level": "B1"}, payment=ctx.state.get("page"))
        ctx.log(asked.reason.value if asked.reason else asked.method.value)
        return asked.reply

    @bot.on_paid
    def paid(sale, ctx):
        ctx.profile["seen"] = ctx.profile.get("seen", []) + [sale.id]
        return Reply.text(f"{sale.title}: {sale.stars} Stars, {sale.data.get('level')}")

    @bot.on_refunded
    def refunded(sale, ctx):
        return Reply.text(f"{sale.title} refunded")
    return bot


@pytest.mark.parametrize("kind, channel, stars, page, expected", [
    ("digital", "telegram", "open", None, "telegram_stars"), ("digital", "telegram", "stars_off", None, "stars_off"),
    ("digital", "telegram", "shared_bot", None, "shared_bot"), ("digital", "whatsapp", "open", None, "digital_not_allowed"),
    ("digital", "instagram", "open", PAGE, "digital_not_allowed"), ("digital", "messenger", "open", None, "digital_not_allowed"),
    ("object", "telegram", "open", PAGE, "technas_pay"), ("object", "whatsapp", "stars_off", PAGE, "technas_pay"),
    ("appointment", "instagram", "stars_off", PAGE, "technas_pay"), ("object", "whatsapp", "open", None, "no_payment_page"),
    ("object", "whatsapp", "open", "https://elsewhere.example/pay", "no_payment_page")])
def test_the_means_of_each_channel(kind, channel, stars, page, expected):
    product = Product("p", "P", kind=Kind(kind), stars=5 if kind == "digital" else None)
    method, reason = choose(product, channel, stars, page)
    assert (method or reason).value == expected and (method is None) is not (reason is None)


def test_no_star_price_and_unknown_product():
    assert choose(Product("p", "P"), "telegram", "open") == (None, RefusalReason.NO_STAR_PRICE)
    assert choose(None, "telegram", "open") == (None, RefusalReason.UNKNOWN_PRODUCT)


def test_a_digital_product_on_telegram_is_an_invoice():
    turn = shop().test_message("exam", channel=Channel.TELEGRAM)
    assert turn.wire["actions"] == [{"type": "paiement", "produit": "exam", "donnees": {"level": "B1"}}]
    assert turn.logs == ("telegram_stars",) and turn.reply.payment.product == "exam"


@pytest.mark.parametrize("channel, name", [(Channel.WHATSAPP, "WhatsApp"), (Channel.INSTAGRAM, "Instagram"),
                                           (Channel.MESSENGER, "Messenger")])
def test_a_digital_product_is_refused_elsewhere_without_a_price(channel, name):
    turn = shop().test_message("exam", channel=channel)
    assert turn.reply.payment is None and turn.reply.texts == (f"You can't pay here, on {name}.",)
    assert turn.logs == ("digital_not_allowed",)


@pytest.mark.parametrize("channel", ALL)
def test_an_object_is_paid_with_technas_pay_everywhere(channel):
    turn = shop().test_message("book", channel=channel, state={"page": PAGE})
    assert turn.wire["actions"][0]["url"] == PAGE and turn.logs == ("technas_pay",)


def test_a_link_written_by_hand_is_still_refused_on_telegram():
    bot = Bot("shop", channels=ALL)
    bot.on_message(lambda message, ctx: Reply.text(f"Pay: {PAGE}"))
    with pytest.raises(ReplyError):
        bot.test_message("x", channel=Channel.TELEGRAM)


def test_in_production_the_stars_are_off_unless_technas_says_open():
    event = {"type": "telegram.message", "text": "exam", "from": "telegram-7", "channel": "telegram"}
    assert shop().handle(event)["actions"][0]["type"] == "texte"
    assert shop().handle({**event, "sales": {"stars": "shared_bot"}})["actions"][0]["type"] == "texte"
    assert shop().handle({**event, "sales": {"stars": "open"}})["actions"][0]["type"] == "paiement"


def test_a_payment_and_a_refund_without_money():
    bot = shop()
    asked = bot.test_message("exam", channel=Channel.TELEGRAM)
    paid = bot.test_paid(asked.reply.payment)
    assert paid.reply.texts == ("Mock exam: 77 Stars, B1",) and paid.profile["seen"] == ["sale-test"]
    assert bot.test_refunded("exam", profile=paid.profile).reply.texts == ("Mock exam refunded",)
    with pytest.raises(SalesError):
        bot.test_paid("book")


def test_the_event_of_technas():
    answer = shop().handle(sale_event("exam", title="Mock exam", stars=77, data={"level": "C1"}))
    assert answer["actions"] == [{"type": "texte", "texte": "Mock exam: 77 Stars, C1"}]


def test_the_manifest_says_it_all():
    manifest = shop().manifest()
    assert manifest["ventes"] == {
        "produits": [{"id": "exam", "titre": "Mock exam", "description": "Corrected.", "nature": "numerique", "etoiles": 77},
                     {"id": "book", "titre": "Workbook", "description": "Workbook", "nature": "objet"}],
        "aide": "help@example.com", "conditions": "https://example.com/terms"}
    assert {"sale.paid", "sale.refunded"} <= set(manifest["evenements"])


def test_what_is_refused_before_the_deploy():
    for wrong in (lambda: Product("Exam", "x"), lambda: Product("e", "x" * 33), lambda: Product("e", "x", stars=0),
                  lambda: Product("e", "x", kind=Kind.OBJECT, stars=5), lambda: Product("e", "x", photo="http://x"),
                  lambda: shop(EXAM, support="help@example.com"), lambda: shop(EXAM, EXAM, **CONTACT)):
        with pytest.raises(SalesError):
            wrong()
    bot = Bot("shop")
    bot.on_message(lambda message, ctx: "x")
    bot.sell(EXAM, **CONTACT)
    with pytest.raises(BotError, match="on_paid"):
        bot.manifest()
    with pytest.raises(BotError):
        Bot("empty")._local(None, None, None, None).sales


# ── credits in Stars ──

def tutor():
    bot = Bot("tutor", channels=ALL, language="en")
    bot.credits(Credits(prices={"exam": 60}, packs=[Pack(100, cfa=500, eur=0.99, stars=77), Pack(50, cfa=250)], language="en"))
    bot.sell(**CONTACT)

    @bot.on_message
    def answer(message, ctx):
        pack = ctx.credits.pack_of(message.choice)
        return ctx.credits.checkout(pack) if pack else ctx.credits.packs_reply()
    return bot


def test_a_pack_in_stars_is_credited_once_and_taken_back_once():
    bot = tutor()
    listed = bot.test_message("buy", channel=Channel.TELEGRAM)
    assert "77 Stars" in listed.reply.texts[0] and [c.id for c in listed.reply.offered] == ["credits_pack_100"]
    asked = bot.test_message(choice="credits_pack_100", channel=Channel.TELEGRAM)
    paid = bot.test_paid(asked.reply.payment)
    assert paid.profile["_cr"]["s"] == 100 and "100" in paid.reply.texts[0]
    again = bot.test_paid(asked.reply.payment, profile=paid.profile)
    assert again.profile["_cr"]["s"] == 100
    back = bot.test_refunded(asked.reply.payment, profile=again.profile)
    assert back.profile["_cr"]["s"] == 0
    assert bot.test_refunded(asked.reply.payment, profile=back.profile).profile["_cr"]["s"] == 0


def test_the_packs_elsewhere_do_not_change():
    reply = tutor().test_message("buy", country="TG").reply
    assert "500 FCFA" in reply.texts[0] and "Stars" not in reply.texts[0]
    assert tutor().manifest()["ventes"]["produits"][0]["titre"] == "100 credits"


def test_a_pack_without_stars_is_still_never_sold_on_telegram():
    bot = Bot("tutor", channels=ALL)
    bot.credits(Credits(prices={"exam": 60}, packs=[Pack(100, cfa=500)]))
    bot.on_message(lambda message, ctx: ctx.credits.packs_reply())
    assert bot.test_message("x", channel=Channel.TELEGRAM).reply.offered == () and "ventes" not in bot.manifest()


# ── outside the bot ──

def client(status=200, body=None, content=None):
    calls = []

    def answer(request):
        calls.append((request.method, str(request.url).split("test", 1)[1], json.loads(request.content or b"null")))
        return httpx.Response(status, content=content) if content else httpx.Response(status, json=body)
    http = httpx.Client(transport=httpx.MockTransport(answer))
    return Functions("tps_test_pk_x.whsec_y", base_url="https://api.test", http_client=http), calls


def test_the_switch_the_refund_the_history_and_the_receipt():
    t, calls = client(body={"stars": True, "can_enable": True, "products": [{"id": "exam"}], "support": "h@x.co", "terms": None})
    assert t.sales.open("shop").stars is True and t.sales.close("shop") and t.sales.get("shop").products[0]["id"] == "exam"
    assert calls == [("PUT", "/v1/functions/shop/sales", {"stars": True}), ("PUT", "/v1/functions/shop/sales", {"stars": False}),
                     ("GET", "/v1/functions/shop/sales", None)]
    sale = "a" * 32
    t, calls = client(body={"id": sale, "product": "exam", "title": "Mock exam", "amount": 77, "currency": "XTR", "status": "refunded"})
    assert t.sales.refund("shop", sale).status == "refunded" and calls[0][1] == f"/v1/functions/shop/sales/{sale}/refund"
    with pytest.raises(FunctionsError):
        t.sales.refund("shop", "../x")
    t, calls = client(body={"items": [{"id": "x", "product": "exam", "title": "t", "amount": 7, "status": "completed"}], "next_cursor": "n"})
    page = t.sales.history(bot="shop", limit=1)
    assert page.items[0].amount == 7 and page.next_cursor == "n" and calls[0][1] == "/v1/star-sales?bot=shop&limit=1"
    t, _ = client(content=b"%PDF-1.7")
    assert t.sales.receipt("0b5e2f7c-1a2b-4c3d-8e9f-0123456789ab") == b"%PDF-1.7"
    t, _ = client(409, {"code": "stars_not_available", "message": "Not open yet"})
    with pytest.raises(FunctionsError) as refused:
        t.sales.open("shop")
    assert refused.value.code == "stars_not_available" and Method.TELEGRAM_STARS.value == "telegram_stars"


# ── Technas Chat: the packs in francs and euros ──

ME = "tc-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c"


def chat_tutor(channels=(Channel.WHATSAPP, Channel.TECHNAS_CHAT)):
    bot = Bot("tutor", channels=list(channels), language="en")
    bot.credits(Credits(prices={"exam": 60}, packs=[Pack(100, cfa=500, eur=0.99), Pack(50, cfa=250), Pack(9, eur=0.999)], language="en"))

    @bot.on_message
    def answer(message, ctx):
        pack = ctx.credits.pack_of(message.choice)
        return ctx.credits.checkout(pack) if pack else ctx.credits.packs_reply()
    return bot


def test_the_packs_of_a_bot_of_technas_chat_are_products_in_money():
    manifest = chat_tutor().manifest()
    assert manifest["ventes"] == {"produits": [
        {"id": "credits_pack_100", "titre": "100 credits", "description": "100 credits", "nature": "numerique",
         "prix": {"cfa": 500, "eur": "0.99"}},
        {"id": "credits_pack_50", "titre": "50 credits", "description": "50 credits", "nature": "numerique", "prix": {"cfa": 250}}]}
    assert {"sale.paid", "sale.refunded"} <= set(manifest["evenements"])
    assert "ventes" not in chat_tutor(channels=[Channel.WHATSAPP]).manifest()


def test_in_technas_chat_the_packs_are_listed_then_paid_with_the_button():
    bot = chat_tutor()
    listed = bot.test_message("buy", channel=Channel.TECHNAS_CHAT)
    assert "500 FCFA / 0,99 €" in listed.reply.texts[0] and [c.id for c in listed.reply.offered] == ["credits_pack_100", "credits_pack_50"]
    asked = bot.test_message(choice="credits_pack_50", channel=Channel.TECHNAS_CHAT)
    assert asked.reply.payment.product == "credits_pack_50" and asked.reply.payment.url is None


def test_until_technas_chat_sells_nothing_changes_there():
    event = {"type": "technas_chat.message", "from": ME, "text": "buy", "channel": "technas_chat"}
    closed = chat_tutor().handle(event)
    open_ = chat_tutor().handle({**event, "sales": {"stars": "stars_off", "technas_chat": "open"}})
    assert "FCFA" not in json.dumps(closed) and "0,99" in json.dumps(closed, ensure_ascii=False)
    assert "500 FCFA / 0,99" in json.dumps(open_, ensure_ascii=False)


def test_the_bot_knows_that_a_sale_in_technas_chat_is_a_test():
    seen = []
    bot = Bot("tutor", channels=[Channel.TECHNAS_CHAT])
    bot.sell(Product("exam", "Exam", cfa=500), support="help@example.com", terms="https://example.com/terms")

    @bot.on_paid
    def paid(sale, ctx):
        return Reply.text("ok")

    @bot.on_message
    def answer(message, ctx):
        seen.append(ctx.sales.test)
        return Reply.text("ok")

    event = {"type": "technas_chat.message", "from": ME, "text": "buy", "channel": "technas_chat"}
    for sales in ({"technas_chat": "open", "technas_chat_test": True}, {"technas_chat": "open"},
                  {"technas_chat": "open", "technas_chat_test": "yes"}):
        bot.handle({**event, "sales": {"stars": "stars_off", **sales}})
    assert seen == [True, False, False]
    bot.test_message("buy", channel=Channel.TECHNAS_CHAT)
    assert seen[-1] is True


def test_a_pack_paid_in_money_is_credited_once_and_taken_back_once():
    bot = chat_tutor()
    paid = bot.test_paid("credits_pack_100", sender=ME)
    again = bot.test_paid("credits_pack_100", sender=ME, profile=paid.profile)
    assert paid.profile["_cr"]["s"] == again.profile["_cr"]["s"] == 100
    back = bot.test_refunded("credits_pack_100", sender=ME, profile=again.profile)
    assert back.profile["_cr"]["s"] == 0


def test_the_sale_in_money_says_its_amount_and_no_star():
    seen = []
    bot = chat_tutor()
    bot.on_paid(lambda sale, ctx: seen.append(sale) or Reply.text("ok"))
    bot.handle(sale_event("credits_pack_100", amount="0.99", currency="EUR", sender=ME))
    assert (seen[0].amount, seen[0].currency, seen[0].stars, seen[0].sender) == ("0.99", "EUR", 0, ME)
    bot.handle(sale_event("credits_pack_100", stars=77))
    assert (seen[1].amount, seen[1].currency, seen[1].stars) == ("77", "XTR", 77)


def test_a_price_in_money_refused_before_the_deploy():
    for wrong in ({"cfa": 0}, {"cfa": 1_000_001}, {"cfa": True}, {"eur": 0.999}, {"eur": 0}, {"cfa": 5, "kind": Kind.OBJECT}):
        with pytest.raises(SalesError):
            Product("e", "x", **wrong)
