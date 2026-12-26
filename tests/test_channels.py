"""0.56.0: Instagram and Messenger. The bot declares its channels, its code does not change, and what a channel does
not have is replaced and said, never dropped in silence."""

import json

import pytest

from technas.bot import Bot, BotError, Channel, Choice, MediaKind, Reply, ReplyError, StatusKind
from technas.channels import fallbacks
from technas.cli import main
from technas.functions import EVENTS, FunctionsError, _manifest_defects, callback_event, due_event, message_event, run_local

ALL = [Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER]
NEW = pytest.mark.parametrize("channel", [Channel.INSTAGRAM, Channel.MESSENGER])


def _bot(channels=ALL, answer=lambda message: Reply.text("ok"), **options):
    bot = Bot("accueil", channels=channels, **options)
    bot.on_message(answer)
    return bot


def test_without_channels_nothing_changes():
    bot = Bot("accueil")
    bot.on_message(lambda message: "ok")
    assert bot.channels == (Channel.WHATSAPP,) and bot.manifest()["evenements"] == ["whatsapp.message"]
    assert bot.test_message("a").fallbacks == ()


def test_the_manifest_lists_one_event_per_channel_and_is_accepted():
    manifest = _bot().manifest()
    assert manifest["evenements"] == ["whatsapp.message", "instagram.message", "messenger.message"]
    assert _bot([Channel.MESSENGER, "whatsapp"]).manifest()["evenements"] == ["whatsapp.message", "messenger.message"]
    assert _bot([Channel.INSTAGRAM]).manifest()["evenements"] == ["instagram.message"]
    assert _manifest_defects({**manifest, "entree": "bot.py"}) == [] and set(manifest["evenements"]) < set(EVENTS)


@pytest.mark.parametrize("channels, said", [([], "at least one"), (Channel.INSTAGRAM, "a list"), ("instagram", "a list"),
                                            (["signal"], "'signal'"), ([Channel.CALL], "on_call_speech"),
                                            ([Channel.INSTAGRAM, "instagram"], "each once")])
def test_wrong_channels_are_refused_with_what_to_write(channels, said):
    with pytest.raises(BotError, match=said):
        Bot("accueil", channels=channels)


def test_channels_without_a_message_handler_or_a_status_without_whatsapp():
    alone = Bot("accueil", channels=[Channel.INSTAGRAM])
    alone.tool(etat)
    with pytest.raises(BotError, match="on_message"):
        alone.manifest()
    bot = _bot([Channel.INSTAGRAM])
    bot.on_status(StatusKind.READ)(lambda status: None)
    with pytest.raises(BotError, match="no status"):
        bot.manifest()


def etat(numero: str) -> str:
    """Etat d'une commande."""
    return numero


def test_a_reminder_goes_with_a_bot_of_instagram_alone():
    bot = _bot([Channel.INSTAGRAM])
    bot.on_due(lambda due: Reply.text(due.channel))
    manifest = {**bot.manifest(), "entree": "bot.py"}
    assert _manifest_defects(manifest) == []
    assert bot.test_due(None, channel=Channel.INSTAGRAM).reply.texts == ("instagram",)
    assert _manifest_defects({**manifest, "evenements": ["task.due"]})


@NEW
def test_the_same_code_receives_the_message(channel):
    seen = []
    bot = _bot(answer=lambda message: seen.append(message) or Reply.text("Commande 42 : prête."))
    answer = bot.handle({"type": f"{channel}.message", "channel": str(channel), "text": "42", "name": "Awa",
                         "from": f"{channel}-178", "country": None, "id": "m-1"}, None)
    assert answer["actions"] == [{"type": "texte", "texte": "Commande 42 : prête."}]
    assert (seen[0].channel, seen[0].sender, seen[0].country) == (channel, f"{channel}-178", None)
    turn = bot.test_message("42", channel=channel)
    assert turn.channel is channel and turn.fallbacks == () and seen[1].sender.startswith(f"{channel}-")


@NEW
def test_a_test_on_a_channel_the_bot_does_not_declare_says_what_to_add(channel):
    with pytest.raises(BotError, match=f"Channel.{channel.name}"):
        _bot([Channel.WHATSAPP]).test_message("42", channel=channel)


def _said(reply, channel):
    bot = _bot(answer=lambda message: reply)
    bot.on_status(StatusKind.READ)(lambda status: None)
    turn = bot.test_message("menu", channel=channel)
    return " ".join(turn.fallbacks)


@NEW
@pytest.mark.parametrize("reply, said", [
    (Reply.text("C'est *prêt*."), "no bold"),
    (Reply.text("é" * 2100), "several messages"),
    (Reply.choices("Quoi ?", *[Choice(f"c{i}", f"Choix {i}") for i in range(5)]), "the 5 choices are quick replies"),
    (Reply.choices("x" * 700, Choice("a", "Oui")), "quick replies"),
    (Reply.text("Voici.").link("x" * 700, button="Ouvrir", url="https://a.example.com/"), "leaves before"),
    (Reply.image("https://a.example.com/a.jpg", caption="La coupe"), "no caption"),
    (Reply.text("Lu ?").track("q1"), "no status"),
])
def test_each_replacement_is_said_and_never_on_whatsapp(channel, reply, said):
    assert said in _said(reply, channel)
    assert _said(reply, Channel.WHATSAPP) == ""


@NEW
@pytest.mark.parametrize("reply", [
    Reply.text("2 * 3 * 4, mon_fichier_a_moi, https://a.example.com/a_b_c?d=_e_"),
    Reply.choices("Quoi ?", Choice("a", "Oui"), Choice("b", "Non"), Choice("c", "Plus tard")),
    Reply.text("Voici.").link("Voir", button="Ouvrir", url="https://a.example.com/"),
    Reply.document("https://a.example.com/a.pdf?s=1", name="a.pdf"),
])
def test_what_leaves_as_written_says_nothing(channel, reply):
    assert _said(reply, channel) == ""


def test_what_only_one_of_the_two_does():
    sheet, quote = Reply.document("https://a.example.com/a.xlsx", name="a.xlsx"), Reply.text("Oui").quote("m-1")
    five = Reply.choices("Quoi ?", *[Choice(f"c{i}", f"Choix {i}") for i in range(5)])
    assert "PDF" in _said(sheet, Channel.INSTAGRAM) and _said(sheet, Channel.MESSENGER) == ""
    assert _said(quote, Channel.INSTAGRAM) == "" and "cannot quote" in _said(quote, Channel.MESSENGER)
    assert "computer" in _said(five, Channel.INSTAGRAM) and "computer" not in _said(five, Channel.MESSENGER)
    # 600 accented letters: 1,200 bytes for Instagram, 600 characters for Messenger.
    assert "bytes" in _said(Reply.text("é" * 600), Channel.INSTAGRAM) and _said(Reply.text("é" * 600), Channel.MESSENGER) == ""


def test_a_card_has_its_caption_after():
    wire = {"actions": [{"type": "carte", "legende": "Bravo"}]}
    assert "no caption" in " ".join(fallbacks(wire, "instagram")) and fallbacks(wire, "whatsapp") == ()


CODE = '''from technas.bot import Bot, Channel, Choice, Reply

bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM])


@bot.on_message
def answer(message):
    return Reply.choices(f"{message.channel} {message.sender}", *[Choice(f"c{i}", f"Choix {i}") for i in range(5)])


handle = bot.handle
'''


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "technas.json").write_text(json.dumps({"runtime": "python", "entree": "bot.py"}))
    (tmp_path / "bot.py").write_text(CODE)
    return tmp_path


def test_run_plays_it_on_instagram_and_says_what_changes(folder, capsys):
    assert main(["run", str(folder), "--message", "menu", "--channel", "instagram"]) == 0
    out = capsys.readouterr().out
    assert "instagram instagram-1784" in out and "on instagram: Instagram has no list" in out
    assert main(["run", str(folder), "--message", "menu"]) == 0
    assert "has no list" not in capsys.readouterr().out
    assert main(["run", str(folder), "--message", "menu", "--channel", "messenger"]) == 1
    printed = capsys.readouterr()
    assert "Channel.MESSENGER" in printed.out + printed.err
    assert main(["run", str(folder), "--message", "menu", "--channel", "call"]) == 2


def test_the_events_to_play_by_hand(folder):
    event = message_event("menu", channel=Channel.INSTAGRAM)
    assert event["type"] == "instagram.message" and event["from"].startswith("instagram-")
    run = run_local(str(folder), event)
    assert run.ok and run.response["actions"][0]["texte"].startswith("instagram ")
    assert due_event(None, channel="messenger")["channel"] == callback_event(None, None, channel="messenger")["channel"] == "messenger"
    assert "channel" not in due_event(None)
    with pytest.raises(FunctionsError, match="channel is"):
        message_event("menu", channel="signal")


def test_a_photo_of_instagram_reaches_on_media(tmp_path):
    photo = tmp_path / "a.jpg"
    photo.write_bytes(b"jpeg")
    bot = _bot()
    bot.on_media(lambda message: Reply.text(message.media.kind))
    assert bot.test_media(str(photo), channel=Channel.INSTAGRAM).reply.texts == (MediaKind.IMAGE.value,)


# ── 0.62.0: one sheet per channel, and Telegram ──────────────────────────────

SHEET_SHA256 = "4d582544ca4917704892a5487244ca0340b7531de4a34c4760b751afcecea88c"


def test_the_channel_sheets_are_the_file_technas_reads():
    """The same bytes as the sheet Technas sends with, and as technas-node (src/channel_sheets.json): changing one
    is changing the three."""
    import hashlib
    from pathlib import Path

    import technas.channels as module

    raw = Path(module.__file__).with_name("channel_sheets.json").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == SHEET_SHA256
    assert list(module.SHEETS) == ["whatsapp", "instagram", "messenger", "telegram", "technas_chat"]
    assert [c.value for c in Channel if c.value in module.SHEETS] == list(module.SHEETS)
    assert (module.MAX_BUTTON_BODY, module.MAX_INSTAGRAM_BYTES, module.MAX_MESSENGER_TEXT) == (640, 1000, 2000)


def test_the_sheet_travels_in_the_package():
    from importlib import resources

    assert resources.files("technas").joinpath("channel_sheets.json").is_file()


def test_a_bot_declares_telegram_like_the_others():
    bot = _bot([Channel.WHATSAPP, Channel.TELEGRAM])
    assert bot.manifest()["evenements"][:2] == ["whatsapp.message", "telegram.message"]
    assert "telegram.message" in EVENTS
    turn = bot.test_message("menu", channel=Channel.TELEGRAM)
    assert turn.reply.texts and turn.fallbacks == ()
    with pytest.raises(BotError, match="does not answer on Telegram"):
        _bot([Channel.WHATSAPP]).test_message("menu", channel=Channel.TELEGRAM)
    assert message_event("menu", channel=Channel.TELEGRAM)["from"].startswith("telegram-")


@pytest.mark.parametrize("wire, said", [
    ({"actions": [{"type": "texte", "texte": "*gras* et _italique_"}]}, ()),
    ({"actions": [{"type": "choix", "texte": "Choisis", "options": [{"id": str(i), "titre": str(i)} for i in range(5)]}]},
     ("Telegram has no list: the 5 choices are buttons under the message, one a line.",)),
    ({"actions": [{"type": "choix", "texte": "x" * 700, "options": [{"id": "a", "titre": "A"}]}]}, ()),
    ({"actions": [{"type": "texte", "texte": "😀" * 2100}]},
     ("Telegram takes 4,096 characters a message: the text leaves in several messages, cut between paragraphs.",)),
    ({"actions": [{"type": "media", "genre": "document", "url": "https://x.fr/a.docx", "legende": "Le devis"}]}, ()),
    ({"actions": [{"type": "media", "genre": "image", "url": "https://x.fr/a.jpg", "legende": "L" * 1100}]},
     ("Telegram takes 1,024 characters in a caption: a longer one is a message of its own, right after the file.",)),
    ({"actions": [{"type": "texte", "texte": "ok"}], "citer": "m-1"}, ()),
    ({"actions": [{"type": "texte", "texte": "ok"}], "suivre": "k"},
     ("Telegram sends no status: @bot.on_status is not called for this reply.",))])
def test_what_telegram_replaces(wire, said):
    assert fallbacks(wire, Channel.TELEGRAM) == said


def test_a_sheet_decides_not_the_name_of_the_channel(monkeypatch):
    """Nothing about a channel is written in the code: change the sheet, the sentences follow."""
    import technas.channels as module

    monkeypatch.setitem(module.SHEETS["messenger"], "citation", True)
    monkeypatch.setitem(module.SHEETS["messenger"], "documents", "pdf")
    wire = {"actions": [{"type": "media", "genre": "document", "url": "https://x.fr/a.docx"}], "citer": "m-1"}
    assert fallbacks(wire, Channel.MESSENGER) == (
        "Messenger only takes PDF documents: the address of the file is written in a text.",)
    assert fallbacks(wire, "signal") == () == fallbacks(wire, Channel.WHATSAPP)


def test_one_person_of_another_channel_is_named_by_its_id():
    from technas.functions import _number, _profile_number
    for who in ("instagram-17841400000000000", "messenger-24010000000000009", "telegram-5550001234",
                "tc-0b6e4f1a-2c3d-4e5f-8a9b-0c1d2e3f4a5b"):
        assert _number(who) == _profile_number(who) == who
    for wrong in ("signal-17841400000000000", "instagram-", "instagram-12/../x", "instagram-178414000\n", "instagram",
                  "technas_chat-17841400000000000", "tc-17841400000000000", "tc-0b6e4f1a-2c3d-4e5f-8a9b-0c1d2e3f4a5b/x",
                  "tc-0b6e4f1a2c3d4e5f8a9b0c1d2e3f4a5b", "tc-"):
        for read in (_number, _profile_number):
            with pytest.raises(FunctionsError):
                read(wrong)


def test_a_sticker_is_an_image_where_the_channel_has_none():
    from technas.channels import fallbacks

    wire = Reply.sticker("https://example.com/bravo.webp").to_wire()
    for channel, name in ((Channel.INSTAGRAM, "Instagram"), (Channel.MESSENGER, "Messenger")):
        assert fallbacks(wire, channel) == (f"{name} has no sticker of your own: the file leaves as an image, or as its "
                                            f"address when {name} does not take it.",)
    assert fallbacks(wire, Channel.WHATSAPP) == fallbacks(wire, Channel.TELEGRAM) == ()


# ── 0.67.0: nothing is sold on Telegram ──────────────────────────────────────

PAY_PAGE = "https://pay-api.technas.fr/checkout/0b1c-2d3e?lang=fr"


def _seller(reply):
    bot = Bot("seller", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
    bot.on_message(lambda message: reply)
    return bot


@pytest.mark.parametrize("reply", [
    Reply.text(f"Paie ici : {PAY_PAGE}"), Reply.text("100 crédits").link("Régler", button="Payer", url=PAY_PAGE),
    Reply.text("https://buy.stripe.com/x"), Reply.image("https://x.fr/a.jpg", caption="paypal.me/awa")])
def test_a_payment_link_is_refused_on_telegram_only(reply):
    with pytest.raises(ReplyError, match="Telegram only allows its own Stars"):
        _seller(reply).test_message("acheter", channel=Channel.TELEGRAM)
    assert _seller(reply).test_message("acheter").reply == reply


def test_another_link_and_a_price_in_a_lesson_leave_on_telegram():
    reply = Reply.text("This shirt costs $20.").link("La leçon", button="Ouvrir", url="https://technas.fr/lecon")
    assert _seller(reply).test_message("x", channel=Channel.TELEGRAM).reply == reply


# ── 0.78.0: Technas Chat ─────────────────────────────────────────────────────

CHAT_PERSON = "tc-0b6e4f1a-2c3d-4e5f-8a9b-0c1d2e3f4a5b"


def test_a_bot_declares_technas_chat_like_the_others():
    from technas.functions import EventType

    assert Channel.TECHNAS_CHAT == "technas_chat" and EventType.TECHNAS_CHAT_MESSAGE == "technas_chat.message"
    bot = _bot([Channel.WHATSAPP, Channel.TECHNAS_CHAT])
    assert bot.channels == (Channel.WHATSAPP, Channel.TECHNAS_CHAT)
    assert bot.manifest()["evenements"][:2] == ["whatsapp.message", "technas_chat.message"]
    assert "technas_chat.message" in EVENTS
    assert _manifest_defects({"runtime": "python", "entree": "bot.py", **bot.manifest()}) == []
    turn = bot.test_message("menu", channel=Channel.TECHNAS_CHAT)
    assert turn.reply.texts and turn.fallbacks == () and turn.channel == Channel.TECHNAS_CHAT
    with pytest.raises(BotError, match="does not answer on Technas Chat: declare it, .*Channel.TECHNAS_CHAT"):
        _bot([Channel.WHATSAPP]).test_message("menu", channel=Channel.TECHNAS_CHAT)


def test_a_person_of_technas_chat_is_their_account_never_a_number():
    """``tc-`` then the UUID of the account: no ``technas_chat-`` and digits, no country, no phone number."""
    import re

    from technas.bot import Country, _channel_of
    from technas.functions import _number, _profile_number

    uuid = r"tc-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    event = message_event("menu", channel=Channel.TECHNAS_CHAT)
    assert event["type"] == "technas_chat.message" and re.fullmatch(uuid, event["from"])
    seen = []
    bot = _bot([Channel.WHATSAPP, Channel.TECHNAS_CHAT], lambda message: seen.append(message) or Reply.text("ok"))
    bot.test_message("menu", channel=Channel.TECHNAS_CHAT)
    bot.test_message("menu", channel=Channel.TECHNAS_CHAT, sender=CHAT_PERSON)
    assert re.fullmatch(uuid, seen[0].sender) and seen[1].sender == CHAT_PERSON
    assert [m.channel for m in seen] == [Channel.TECHNAS_CHAT] * 2 and [m.country for m in seen] == [None, None]
    assert Country.from_phone(CHAT_PERSON) is None and Country.from_phone("tc-22890000-0000-4000-8000-000000000001") is None
    assert _number(CHAT_PERSON) == _profile_number(CHAT_PERSON) == CHAT_PERSON
    assert _channel_of(CHAT_PERSON) == "technas_chat" and _channel_of("22890000000") == "whatsapp"
    assert _channel_of("telegram-5550001234") == "telegram" and _channel_of("technas_chat-5550001234") == "whatsapp"


def test_the_hub_gives_the_channel_and_no_country_on_technas_chat():
    """As Technas sends it: ``channel`` is ``technas_chat`` and ``country`` is null, under ``technas_chat.message`` for a bot
    that declares the channel, under ``whatsapp.message`` for one that does not."""
    seen = []
    bot = _bot([Channel.WHATSAPP, Channel.TECHNAS_CHAT], lambda message: seen.append(message) or Reply.text("ok"))
    for kind in ("technas_chat.message", "whatsapp.message"):
        out = bot.handle({"type": kind, "text": "menu", "from": CHAT_PERSON, "name": "Awa", "channel": "technas_chat",
                          "country": None, "state": {}})
        assert out["actions"][0]["texte"] == "ok"
    assert [(m.channel, m.sender, m.country) for m in seen] == [(Channel.TECHNAS_CHAT, CHAT_PERSON, None)] * 2


@pytest.mark.parametrize("wire, said", [
    ({"actions": [{"type": "texte", "texte": "*gras* et _italique_"}]}, ()),
    ({"actions": [{"type": "choix", "texte": "Choisis", "options": [{"id": str(i), "titre": str(i)} for i in range(12)]}]},
     ()),
    ({"actions": [{"type": "texte", "texte": "x" * 4100}]},
     ("Technas Chat takes 4,000 characters a message: the text leaves in several messages, cut between paragraphs.",)),
    ({"actions": [{"type": "media", "genre": "document", "url": "https://x.fr/a.docx", "legende": "Le devis"}]}, ()),
    ({"actions": [{"type": "media", "genre": "image", "url": "https://x.fr/a.jpg", "legende": "L" * 1100}]},
     ("Technas Chat takes 1,000 characters in a caption: a longer one is a message of its own, right after the file.",)),
    ({"actions": [{"type": "media", "genre": "sticker", "url": "https://x.fr/bravo.webp"}]},
     ("Technas Chat has no sticker of your own: the file leaves as an image, or as its address when Technas Chat does "
      "not take it.",)),
    ({"actions": [{"type": "texte", "texte": "ok"}], "citer": "m-1"}, ()),
    ({"actions": [{"type": "texte", "texte": "ok"}], "suivre": "k"},
     ("Technas Chat sends no status: @bot.on_status is not called for this reply.",))])
def test_what_technas_chat_replaces(wire, said):
    assert fallbacks(wire, Channel.TECHNAS_CHAT) == said


def test_technas_chat_has_no_window_no_status_and_no_calls():
    import technas.channels as module

    sheet = module.SHEETS["technas_chat"]
    assert (sheet["fenetre_h"], sheet["accuses"], sheet["appels"], sheet["personne"]) == (None, False, False, "compte")
    bot = Bot("suivi", channels=[Channel.TECHNAS_CHAT])
    bot.on_message(lambda message: "ok")
    bot.on_status(lambda status: None)
    with pytest.raises(BotError, match="Messenger, Telegram and Technas Chat send no status"):
        bot.manifest()


def test_nothing_is_sold_in_stars_on_technas_chat_and_a_reminder_is_played_there():
    from technas.sales import Kind, Product, RefusalReason, SalesView, choose

    assert choose(Product("exam", "Exam", kind=Kind.DIGITAL, stars=77), "technas_chat", "open") == (
        None, RefusalReason.DIGITAL_NOT_ALLOWED)

    class _Ctx:
        class user:
            phone = CHAT_PERSON

    assert SalesView(_Ctx(), None, None, None).channel == "technas_chat"
    assert due_event("rappel", channel=Channel.TECHNAS_CHAT)["channel"] == "technas_chat"
    assert callback_event("retour", channel=Channel.TECHNAS_CHAT)["channel"] == "technas_chat"


def test_the_command_line_plays_a_message_on_technas_chat(tmp_path, capsys):
    (tmp_path / "technas.json").write_text(json.dumps({"runtime": "python", "entree": "bot.py"}))
    (tmp_path / "bot.py").write_text(
        "from technas.bot import Bot, Channel, Reply\n"
        "bot = Bot('accueil', channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])\n"
        "@bot.on_message\n"
        "def answer(message):\n"
        "    return Reply.text(f'{message.channel} {message.sender[:3]} {message.country}')\n"
        "handle = bot.handle\n")
    assert main(["run", str(tmp_path), "--message", "menu", "--channel", "technas_chat"]) == 0
    assert "technas_chat tc- None" in capsys.readouterr().out
