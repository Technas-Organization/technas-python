"""0.8.0: the bot receives the files people send, sends some, answers one message in particular, and reads
the channel and the place of a message. What it reads and writes on the wire is the contract shared with the
platform: no key of it changes here."""

from __future__ import annotations

import io
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest

from technas import bot as module
from technas.bot import (MAX_ATTACHMENTS, MAX_CAPTION, MAX_MEDIA_BYTES, MAX_MEDIA_URL, MAX_QUOTE, TEST_MESSAGE_ID,
                         Attachment, Bot, BotError, Channel, Context, Location, Media, MediaError, MediaKind,
                         MediaRefused, Message, Quoted, Reply, ReplyError, Say)

IMAGE = "https://example.com/menu.jpg"
PDF = "https://example.com/facture.pdf"
EXPIRES = 1797000900
#: A message as the platform sends it once the bot asked for files.
EVENT = {"type": "whatsapp.message", "channel": "whatsapp", "id": "wamid.A1", "text": "Ma facture", "from": "22890000000",
         "name": "Awa", "choice": None, "reply_to": {"id": "wamid.Z9"}, "location": None,
         "media": {"kind": "image", "mime": "image/jpeg", "size": 123456, "name": None,
                   "url": "https://media.technas.fr/k/abc?signature=SECRET", "expires": EXPIRES},
         "country": "TG", "language": "fr", "timezone": "Africa/Lome", "now": 1797000000, "state": {}}


def _bot(**options) -> Bot:
    bot = Bot("accueil", fallback="Un instant.", **options)

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        if message.media is not None:
            return Reply.text(f"fichier dans on_message : {message.media.kind}")
        if message.location:
            return Reply.text(f"{message.location.latitude}, {message.location.longitude}")
        if message.reply_to:
            return Reply.text("vu").quote(message.reply_to)
        return Reply.text(f"{message.channel} {message.media_refused}")

    return bot


def _with_media() -> Bot:
    bot = _bot()

    @bot.on_media
    def received(message: Message, ctx: Context) -> Reply:
        data = message.media.download()
        ctx.log("file", message.media.kind, len(data))
        return Reply.text(f"{message.media.name} : {len(data)} octets, « {message.text} »").quote(message)

    return bot


# ── What the bot receives ────────────────────────────────────────────────────────────────────

def test_a_message_carries_its_channel_its_file_the_message_answered_and_a_place():
    message = Message.from_event(EVENT)
    assert message.channel is Channel.WHATSAPP and message.channel == "whatsapp"
    media = message.media
    assert (media.kind, media.mime, media.size, media.name) == (MediaKind.IMAGE, "image/jpeg", 123456, None)
    assert media.url.startswith("https://media.technas.fr/") and media.expires_at == datetime.fromtimestamp(EXPIRES, timezone.utc)
    assert message.reply_to == Quoted("wamid.Z9") and message.reply_to.id == "wamid.Z9"
    assert message.text == "Ma facture" and message.location is None and message.media_refused is None

    place = Message.from_event({"type": "whatsapp.message", "location": {"latitude": 6.13, "longitude": 1.22}})
    assert place.location == Location(6.13, 1.22) and place.media is None and place.reply_to is None
    assert place.channel is Channel.WHATSAPP          # an event of 0.7.0, without `channel`


def test_a_message_of_0_7_0_reads_as_before():
    message = Message.from_event({"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Awa"})
    assert (message.text, message.media, message.reply_to, message.location, message.media_refused) == ("42", None, None, None, None)
    assert message == Message(text="42", sender="22890000000", name="Awa")


@pytest.mark.parametrize("refused,constant", [("too_large", MediaRefused.TOO_LARGE), ("unavailable", MediaRefused.UNAVAILABLE)])
def test_a_file_that_did_not_reach_the_bot_says_why(refused, constant):
    message = Message.from_event({**EVENT, "media": None, "media_refused": refused})
    assert message.media is None and message.media_refused is constant and message.media_refused == refused


def test_a_value_this_version_does_not_know_yet_is_kept_as_text():
    message = Message.from_event({**EVENT, "type": "telegram.message", "channel": "telegram", "media_refused": "virus",
                                  "media": {**EVENT["media"], "kind": "contact"}})
    assert (message.channel, message.media_refused, message.media.kind) == ("telegram", "virus", "contact")
    # Without `channel`, the type says it.
    assert Message.from_event({"type": "instagram.message"}).channel == "instagram"


def test_the_link_of_a_file_never_shows_when_the_file_or_the_message_is_printed():
    message = Message.from_event(EVENT)
    assert "SECRET" not in repr(message.media) and "SECRET" not in repr(message) and "url=<hidden>" in repr(message.media)
    assert "SECRET" not in str(message.media)


def test_every_type_that_ends_in_message_is_handled_as_a_message():
    bot = _bot()
    for kind in ("whatsapp.message", "instagram.message", "telegram.message"):
        wire = bot.handle({"type": kind, "text": "Bonjour", "from": "22890000000"})
        assert wire["actions"][0]["texte"] == f"{kind.split('.')[0]} None"
    with pytest.raises(BotError) as caught:
        bot.handle({"type": "whatsapp.reaction"})
    assert "Unknown event type" in str(caught.value)


# ── Reading the file ─────────────────────────────────────────────────────────────────────────

class _Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def _later(media: Media) -> Media:
    """The same file, with a link that still lives whenever the test runs."""
    return Media(media.kind, media.mime, media.size, media.name, media.url,
                 datetime.fromtimestamp(time.time() + 600, timezone.utc))


def test_download_reads_the_bytes_at_the_signed_link(monkeypatch):
    asked = []

    def urlopen(request, timeout):
        assert request.get_header("User-agent") == "technas-bot", "a client that names itself: the media host refuses the others"
        asked.append((request.full_url, request.get_method(), timeout))
        return _Answer(b"\xff\xd8 the photo")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    media = _later(Message.from_event(EVENT).media)
    assert not media.expired and media.download(timeout=2.5) == b"\xff\xd8 the photo"
    assert asked == [("https://media.technas.fr/k/abc?signature=SECRET", "GET", 2.5)]


def test_download_after_the_link_expired_says_so_and_calls_nothing(monkeypatch):
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("no call once the link expired"))
    media = Message.from_event({**EVENT, "media": {**EVENT["media"], "expires": int(time.time()) - 1}}).media
    assert media.expired
    with pytest.raises(MediaError) as caught:
        media.download()
    said = str(caught.value)
    assert "expired" in said and "15 minutes" in said and "@bot.on_media" in said and "SECRET" not in said
    assert isinstance(caught.value, BotError)


@pytest.mark.parametrize("status,said", [(403, "not there any more"), (404, "not there any more"), (410, "not there any more"),
                                         (500, "could not be fetched (HTTP 500)")])
def test_download_refused_by_the_storage_says_what_to_do_and_never_the_link(monkeypatch, status, said):
    def urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, status, "refused", None, None)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    with pytest.raises(MediaError) as caught:
        _later(Message.from_event(EVENT).media).download()
    assert said in str(caught.value) and "SECRET" not in str(caught.value) and "media.technas.fr" not in str(caught.value)


def test_download_when_the_network_fails_or_the_file_is_too_heavy(monkeypatch):
    def down(request, timeout):
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", down)
    with pytest.raises(MediaError) as caught:
        _later(Message.from_event(EVENT).media).download()
    assert "timed out" in str(caught.value) and "ctx.remaining()" in str(caught.value)

    class Heavy:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self, most):
            return bytes(most)             # as many bytes as asked for: one more than allowed

    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: Heavy())
    with pytest.raises(MediaError) as caught:
        _later(Message.from_event(EVENT).media).download()
    assert "16 MB" in str(caught.value)


def test_download_refuses_a_link_that_is_neither_https_nor_a_local_test_file():
    with pytest.raises(MediaError) as caught:
        Media(MediaKind.IMAGE, "image/jpeg", 3, None, "http://example.com/a.jpg").download()
    assert "bot.test_media" in str(caught.value)


@pytest.mark.parametrize("name,kind,mime", [("photo.jpg", MediaKind.IMAGE, "image/jpeg"), ("PHOTO.PNG", MediaKind.IMAGE, "image/png"),
                                            ("note.ogg", MediaKind.AUDIO, "audio/ogg"), ("clip.mp4", MediaKind.VIDEO, "video/mp4"),
                                            ("facture.pdf", MediaKind.DOCUMENT, "application/pdf"),
                                            ("archive.xyz", MediaKind.DOCUMENT, "application/octet-stream"),
                                            ("sans_extension", MediaKind.DOCUMENT, "application/octet-stream")])
def test_a_local_file_is_read_as_the_bot_would_receive_it(tmp_path, name, kind, mime):
    path = tmp_path / name
    path.write_bytes(b"0123456789")
    media = Media.from_file(path)
    assert (media.kind, media.mime, media.size, media.name) == (kind, mime, 10, name)
    assert media.url.startswith("file:") and not media.expired and media.download() == b"0123456789"
    assert Media.from_event(media.to_wire()) == media       # the same file, through the wire


def test_a_local_file_takes_another_kind_and_refuses_what_is_not_a_file(tmp_path):
    path = tmp_path / "autocollant.webp"
    path.write_bytes(b"x")
    assert Media.from_file(path).kind is MediaKind.IMAGE
    assert Media.from_file(str(path), kind=MediaKind.STICKER, mime="image/webp").kind is MediaKind.STICKER
    for wrong, said in ((tmp_path / "absent.jpg", "is not a file of this machine"), (tmp_path, "is a folder")):
        with pytest.raises(MediaError) as caught:
            Media.from_file(wrong)
        assert said in str(caught.value) and "bot.test_media" in str(caught.value)
    with pytest.raises(MediaError) as caught:
        Media.from_file(path, kind="gif")
    assert "MediaKind.IMAGE" in str(caught.value)
    path.unlink()
    with pytest.raises(MediaError) as caught:
        Media(MediaKind.IMAGE, "image/webp", 1, "autocollant.webp", path.as_uri()).download()
    assert "could not be read" in str(caught.value)


# ── @bot.on_media, Bot(media=True) and the manifest ──────────────────────────────────────────

def test_on_media_receives_the_file_and_the_manifest_asks_for_files(tmp_path):
    bot = _with_media()
    assert bot.media is True and bot.manifest()["medias"] is True
    assert bot.manifest()["evenements"] == ["whatsapp.message"]
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"x" * 2048)
    turn = bot.test_media(photo, "Ma facture")
    assert turn.reply.texts == ("photo.jpg : 2048 octets, « Ma facture »",) and turn.reply.quoted == TEST_MESSAGE_ID == "essai"
    assert turn.wire == {"actions": [{"type": "texte", "texte": "photo.jpg : 2048 octets, « Ma facture »"}], "citer": "essai"}
    assert turn.logs == ("file image 2048",)
    # The same through handle, as the platform calls it: the file of the event goes to @bot.on_media.
    wire = bot.handle({**EVENT, "media": Media.from_file(photo).to_wire()})
    assert wire["citer"] == "wamid.A1" and wire["actions"][0]["texte"].startswith("photo.jpg : 2048 octets")
    # A written message still goes to @bot.on_message.
    assert bot.test_message("Bonjour").reply.texts == ("whatsapp None",)


def test_a_bot_with_only_on_media_is_a_bot_and_says_what_it_misses_for_a_written_message(tmp_path):
    bot = Bot("photos")
    bot.on_media(lambda message: "reçu")
    assert bot.manifest()["evenements"] == ["whatsapp.message"] and bot.manifest()["medias"] is True
    photo = tmp_path / "a.png"
    photo.write_bytes(b"x")
    assert bot.test_media(photo).reply.texts == ("reçu",)
    with pytest.raises(BotError) as caught:
        bot.test_message("Bonjour")
    assert "no @bot.on_message" in str(caught.value)


def test_without_on_media_a_file_reaches_on_message_only_with_media_true(tmp_path):
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"x")
    asked = _bot(media=True)
    assert asked.media is True and asked.manifest()["medias"] is True
    assert asked.test_media(photo).reply.texts == ("fichier dans on_message : image",)

    plain = _bot()
    assert plain.media is False and "medias" not in plain.manifest()       # the manifest of 0.7.0, to the byte
    with pytest.raises(BotError) as caught:
        plain.test_media(photo)
    assert "@bot.on_media" in str(caught.value) and "Bot(…, media=True)" in str(caught.value)


def test_one_on_media_per_bot_and_media_is_true_or_false():
    bot = _with_media()
    with pytest.raises(BotError) as caught:
        bot.on_media(lambda message: "encore")
    assert "ONE @bot.on_media (already `received`)" in str(caught.value) and "message.media.kind" in str(caught.value)
    with pytest.raises(BotError) as caught:
        Bot("accueil", media="yes")
    assert "media is True or False" in str(caught.value)
    with pytest.raises(BotError) as caught:
        Bot("accueil").on_media("pas une fonction")
    assert "@bot.on_media (without parentheses)" in str(caught.value)


def test_a_file_too_heavy_arrives_as_on_the_platform_without_the_file(tmp_path, monkeypatch):
    monkeypatch.setattr(module, "MAX_MEDIA_BYTES", 10)
    heavy = tmp_path / "film.mp4"
    heavy.write_bytes(b"x" * 11)
    turn = _with_media().test_media(heavy)
    assert turn.reply.texts == ("whatsapp too_large",)          # @bot.on_message, with message.media_refused
    assert MAX_MEDIA_BYTES == 16 * 1024 * 1024


def test_the_helpers_play_a_quote_a_place_an_id_and_a_channel():
    bot = _bot()
    turn = bot.test_message("Celle-ci", reply_to="wamid.Z9")
    assert turn.reply.quoted == "wamid.Z9" and turn.wire["citer"] == "wamid.Z9"
    assert bot.test_message("Celle-ci", reply_to=Quoted("wamid.Z8")).reply.quoted == "wamid.Z8"
    assert bot.test_message(location=(6.13, 1.22)).reply.texts == ("6.13, 1.22",)
    assert bot.test_message(location=Location(6.0, 1.0)).reply.texts == ("6.0, 1.0",)
    assert bot.test_message("x", channel="signal").reply.texts == ("signal None",)
    for wrong in ((6.13,), (91, 1.22), ("6.13", "1.22"), 6.13, (6.13, 181)):
        with pytest.raises(BotError) as caught:
            bot.test_message(location=wrong)
        assert "Location(6.13, 1.22)" in str(caught.value)
    with pytest.raises(BotError) as caught:
        bot.test_message("x", reply_to=Message(text="sans id"))
    assert "reply_to=\"wamid.1\"" in str(caught.value)


# ── What the bot sends ───────────────────────────────────────────────────────────────────────

def test_a_reply_sends_files_chained_or_first_in_the_format_technas_reads():
    reply = (Reply.image(IMAGE, caption="Le menu").document(PDF, name="facture.pdf", caption="Votre facture")
             .audio("https://example.com/note.mp3").text("Voilà."))
    assert reply.to_wire() == {"actions": [
        {"type": "media", "genre": "image", "url": IMAGE, "legende": "Le menu"},
        {"type": "media", "genre": "document", "url": PDF, "legende": "Votre facture", "nom": "facture.pdf"},
        {"type": "media", "genre": "audio", "url": "https://example.com/note.mp3"},
        {"type": "texte", "texte": "Voilà."}]}
    assert [sent.kind for sent in reply.attachments] == [MediaKind.IMAGE, MediaKind.DOCUMENT, MediaKind.AUDIO]
    assert reply.attachments[1] == Attachment(MediaKind.DOCUMENT, PDF, "Votre facture", "facture.pdf")
    assert reply.texts == ("Voilà.",) and reply.links == () and reply.quoted is None
    video = Reply.text("Regardez.").video("https://example.com/demo.mp4", caption="La démo")
    assert video.to_wire()["actions"][1] == {"type": "media", "genre": "video", "url": "https://example.com/demo.mp4",
                                             "legende": "La démo"}
    # Started on the class or chained, the same reply; and a reply never changes.
    first = Reply.text("A")
    assert first.image(IMAGE) == Reply((first.actions[0], Attachment(MediaKind.IMAGE, IMAGE))) and first.attachments == ()
    assert Reply.image(IMAGE).to_wire() == {"actions": [{"type": "media", "genre": "image", "url": IMAGE}]}   # a file alone is a reply


def test_a_reply_sends_a_sticker():
    url = "https://example.com/bravo.webp"
    wire = {"type": "media", "genre": "sticker", "url": url}
    assert Reply.sticker(url).to_wire() == {"actions": [wire]}
    assert Reply.text("Bravo !").sticker(url).to_wire()["actions"][1] == wire
    assert Reply.sticker(url).attachments[0].kind is MediaKind.STICKER
    assert Reply.sticker("https://example.com/s/42?size=512")        # an address without an ending is trusted


def test_a_reply_quotes_one_message_by_the_message_its_quote_or_an_id():
    message = Message.from_event(EVENT)
    assert Reply.text("Reçu.").quote(message).to_wire() == {"actions": [{"type": "texte", "texte": "Reçu."}], "citer": "wamid.A1"}
    assert Reply.quote(message).text("Reçu.").to_wire() == Reply.text("Reçu.").quote(message).to_wire()
    assert Reply.text("Reçu.").quote(message.reply_to).quoted == "wamid.Z9"
    assert Reply.text("Reçu.").quote("wamid.B2").image(IMAGE).to_wire()["citer"] == "wamid.B2"      # kept by what follows
    # A message without id (a channel that gives none) quotes nothing, and nothing breaks.
    assert Reply.text("Reçu.").quote(Message(text="sans id")).to_wire() == {"actions": [{"type": "texte", "texte": "Reçu."}]}
    assert "citer" not in Reply.text("Reçu.").to_wire()


@pytest.mark.parametrize("build,said", [
    (lambda: Reply.image("http://example.com/menu.jpg"), "starts with https://"),
    (lambda: Reply.image("menu.jpg"), "must be put online first"),
    (lambda: Reply.image("https://example.com/" + "a" * MAX_MEDIA_URL), "2,000 at most"),
    (lambda: Reply.image(IMAGE, caption="x" * (MAX_CAPTION + 1)), "The caption of an image has 1,001 characters, 1,000 at most"),
    (lambda: Reply.image(IMAGE, caption=" "), "The caption of an image is empty: leave it out"),
    (lambda: Reply.video(IMAGE, caption=12), "The caption of a video is a str, not int"),
    (lambda: Attachment(MediaKind.AUDIO, IMAGE, "Écoutez"), "An audio has no caption"),
    (lambda: Attachment(MediaKind.IMAGE, IMAGE, None, "menu.jpg"), "Only a document has a name"),
    (lambda: Reply.document(PDF, name=""), "The name of a document is empty"),
    (lambda: Attachment(MediaKind.STICKER, IMAGE), "A sticker is a WebP file"),
    (lambda: Reply.sticker("https://example.com/bravo.gif?v=2"), "A sticker is a WebP file"),
    (lambda: Attachment(MediaKind.STICKER, "https://example.com/bravo.webp", "Bravo"), "A sticker has no caption"),
    (lambda: Attachment(MediaKind.STICKER, "https://example.com/bravo.webp", None, "bravo.webp"), "Only a document has a name"),
    (lambda: Attachment("dessin", IMAGE), "A bot sends an image, a document, an audio, a video or a sticker"),
    (lambda: Reply.image(IMAGE).image(IMAGE).image(IMAGE).image(IMAGE), "3 files at most"),
    (lambda: Reply.text("A").quote("x").quote("y"), "A reply quotes ONE message"),
    (lambda: Reply.text("A").quote(""), "Quote a message, or its id"),
    (lambda: Reply.text("A").quote(42), "Quote a message, or its id"),
    (lambda: Reply.text("A").quote("x" * (MAX_QUOTE + 1)), "200 at most"),
    (lambda: Reply.quote("wamid.A1").to_wire(), "a quote alone says nothing"),
    (lambda: Reply.handoff("Un conseiller arrive.").image(IMAGE), "Nothing can follow a hand-off"),
    (lambda: Reply.choices("Oui ?", oui="Oui").image(IMAGE), "Nothing can follow choices"),
    (lambda: Reply.text("1").text("2").text("3").image(IMAGE).image(IMAGE).image(IMAGE), "5 actions at most"),
])
def test_a_reply_over_a_limit_says_which_one_and_what_to_write(build, said):
    with pytest.raises(ReplyError) as caught:
        build()
    assert said in str(caught.value)
    assert MAX_ATTACHMENTS == 3


def test_a_say_sends_files_during_a_call_and_never_quotes():
    say = Say("Je vous envoie le plan.").image(IMAGE, caption="Le plan").document(PDF, name="plan.pdf")
    assert say.to_wire() == {"dire": "Je vous envoie le plan.", "actions": [
        {"type": "media", "genre": "image", "url": IMAGE, "legende": "Le plan"},
        {"type": "media", "genre": "document", "url": PDF, "nom": "plan.pdf"}]}
    assert [sent.kind for sent in say.attachments] == [MediaKind.IMAGE, MediaKind.DOCUMENT] and say.texts == ()
    assert Say("Écoutez.").audio("https://example.com/a.mp3").video("https://example.com/v.mp4").hangup().hangs_up
    assert not hasattr(say, "quote")
    with pytest.raises(ReplyError) as caught:
        Say("Voici.").text("1").image(IMAGE).document(PDF).video(IMAGE)
    assert "3 WhatsApp messages at most (texts, links and files together)" in str(caught.value)
    with pytest.raises(ReplyError) as caught:
        Say("Au revoir.").hangup().image(IMAGE)
    assert "Nothing can follow .hangup()" in str(caught.value)


def test_files_and_a_quote_leave_after_a_call_and_from_the_steps_into_the_ai():
    bot = Bot("accueil", fallback="Un instant.")
    bot.on_call_speech(lambda turn: Say("Je vous envoie le plan.").image(IMAGE))
    bot.on_call_end(lambda call: Reply.text("Merci.").document(PDF, name="recu.pdf"))
    bot.before_reply(lambda message: Reply.image(IMAGE, caption="Le menu").quote(message))
    bot.on_unknown(lambda message: Reply.video("https://example.com/v.mp4").handoff("Un conseiller arrive."))
    assert bot.test_call_speech("le plan").wire["actions"] == [{"type": "media", "genre": "image", "url": IMAGE}]
    assert bot.test_call_end().wire == {"actions": [{"type": "texte", "texte": "Merci."},
                                                    {"type": "media", "genre": "document", "url": PDF, "nom": "recu.pdf"}]}
    before = bot.handle({"type": "ai.before_reply", "text": "menu", "id": "wamid.C3", "from": "22890000000"})
    assert before == {"actions": [{"type": "media", "genre": "image", "url": IMAGE, "legende": "Le menu"}], "citer": "wamid.C3"}
    assert bot.test_unknown("?").reply.attachments[0].kind is MediaKind.VIDEO
    assert "medias" not in bot.manifest()                    # sending files asks for nothing
