"""Bursts grouped by Technas: three bubbles or five photos reach the bot once (19/12/2026)."""

import pytest

from technas import BurstGrouping, Regroupement
from technas.bot import Bot, BotError, Message


def _bot():
    bot = Bot("shop")

    @bot.on_message
    def answer(message, ctx):
        return None
    return bot


def test_the_wait_goes_in_the_manifest_as_a_typed_object():
    bot = _bot()
    bot.group_bursts(BurstGrouping(wait_s=3))
    assert bot.manifest()["regroupement"] == {"attente_s": 3.0}


def test_the_same_in_french_and_zero_turns_it_off():
    bot = _bot()
    bot.regrouper(Regroupement(attente_s=0))
    assert bot.manifest()["regroupement"] == {"attente_s": 0.0}


def test_without_the_call_the_manifest_is_unchanged():
    assert "regroupement" not in _bot().manifest()


@pytest.mark.parametrize("bad", [-1, 6, True, "3"])
def test_out_of_range_is_refused(bad):
    with pytest.raises(ValueError):
        BurstGrouping(wait_s=bad)


def test_a_bare_number_or_twice_is_refused():
    bot = _bot()
    with pytest.raises(BotError):
        bot.group_bursts(3)
    bot.group_bursts(BurstGrouping())
    with pytest.raises(BotError):
        bot.group_bursts(BurstGrouping())


def test_a_burst_gives_every_text_and_every_file():
    photo = {"kind": "image", "mime": "image/png", "size": 10, "url": "https://media.technas.fr/a"}
    other = {**photo, "url": "https://media.technas.fr/b"}
    m = Message.from_event({"type": "whatsapp.message", "text": "Hello\nthe price?", "texts": ["Hello", "the price?"],
                            "media": photo, "medias": [photo, other], "from": "22890000000"})
    assert m.texts == ("Hello", "the price?")
    assert [x.url for x in m.medias] == ["https://media.technas.fr/a", "https://media.technas.fr/b"]
    assert m.media.url == "https://media.technas.fr/a"


def test_a_message_alone_has_one_text():
    m = Message.from_event({"type": "whatsapp.message", "text": "Hello", "from": "22890000000"})
    assert m.texts == ("Hello",) and m.medias == ()
    assert Message.from_event({"type": "whatsapp.message", "text": ""}).texts == ()
