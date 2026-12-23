"""0.56.0: Instagram and Messenger. The bot declares its channels, its code does not change, and what a channel does
not have is replaced and said, never dropped in silence."""

import json

import pytest

from technas.bot import Bot, BotError, Channel, Choice, MediaKind, Reply, StatusKind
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
                                            (["telegram"], "'telegram'"), ([Channel.CALL], "on_call_speech"),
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
        message_event("menu", channel="telegram")


def test_a_photo_of_instagram_reaches_on_media(tmp_path):
    photo = tmp_path / "a.jpg"
    photo.write_bytes(b"jpeg")
    bot = _bot()
    bot.on_media(lambda message: Reply.text(message.media.kind))
    assert bot.test_media(str(photo), channel=Channel.INSTAGRAM).reply.texts == (MediaKind.IMAGE.value,)
