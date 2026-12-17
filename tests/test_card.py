"""0.19.0: ``Reply.card(…)``, a share card Technas draws from the bot's words (the hub's action ``carte``)."""

from datetime import date

import pytest

import technas
from technas.bot import MAX_ATTACHMENTS, Bot, Card, Reply, ReplyError, Say, card_models
from technas.bot import CARD_PREMIUM_STYLES

KW = dict(family="niveau", name="Akossiwa Mawuénam KPODAR", big="B2", language="Anglais")


def test_a_card_goes_out_as_the_hub_reads_it():
    reply = Reply.text("Bravo !").card("kente-vertical", **KW, detail="Intermédiaire avancé",
                                         figures=[("Écoute", "78 %"), ("Lecture", "71 %")], on=date(2026, 12, 17),
                                         caption="Ton niveau estimé")
    assert reply.to_wire() == {"actions": [
        {"type": "texte", "texte": "Bravo !"},
        {"type": "carte", "modele": "kente-vertical", "famille": "niveau", "nom": "Akossiwa Mawuénam KPODAR",
         "grand": "B2", "langue": "Anglais", "detail": "Intermédiaire avancé",
         "chiffres": [["Écoute", "78 %"], ["Lecture", "71 %"]], "date": "2026-12-17", "legende": "Ton niveau estimé"}]}
    assert reply.texts == ("Bravo !",) and reply.cards[0].big == "B2" and reply.attachments == ()


def test_a_card_alone_starts_a_reply_and_says_enough():
    assert Reply.card("wax-carre", **KW).to_wire() == {"actions": [
        {"type": "carte", "modele": "wax-carre", "famille": "niveau", "nom": KW["name"], "grand": "B2",
         "langue": "Anglais"}]}


def test_the_twelve_models():
    assert len(card_models()) == 52 and "bleu-nuit-carre" in card_models() and "blanc-vertical" in card_models() and "kente-royal-carre" in card_models() and "or-vertical" in card_models()
    assert CARD_PREMIUM_STYLES == ("or", "argent", "holo", "neon", "medaille", "trophee", "kente-royal", "aurore")


@pytest.mark.parametrize("change", [
    {"model": "kente"}, {"model": "kente-paysage"}, {"model": "tissu-vertical"}, {"model": "kente-vertical-premium"}, {"family": "diplome"}, {"name": ""},
    {"name": "x" * 121}, {"big": ""}, {"big": "x" * 25}, {"language": ""}, {"detail": "x" * 61},
    {"figures": [("a", "1")] * 4}, {"figures": [("a",)]}, {"figures": [("", "1")]}, {"figures": [("a", "x" * 13)]},
    {"on": "2026-12-17"}, {"caption": ""},
])
def test_a_wrong_card_raises_where_it_is_written(change):
    fields = {"model": "kente-carre", **KW, **change}
    with pytest.raises(ReplyError):
        Reply.card(fields.pop("model"), **fields)


def test_cards_count_as_files():
    reply = Reply.card("kente-carre", **KW).card("wax-carre", **KW).image("https://exemple.com/a.jpg")
    assert len(reply.cards) == 2 and MAX_ATTACHMENTS == 3
    with pytest.raises(ReplyError, match="cards"):
        reply.card("or-carre", **KW)


def test_no_card_during_a_call():
    with pytest.raises(ReplyError):
        Say("Bonjour", messages=(Card("kente-carre", **KW),))


def test_a_bot_returns_a_card():
    bot = Bot("cartes_essai")

    @bot.on_message
    def answer(message, ctx):
        return Reply.text("Voici ta carte.").card("kente-royal-vertical", **KW)

    turn = bot.test_message("carte")
    assert turn.reply.cards[0].model == "kente-royal-vertical"
    assert turn.wire["actions"][1]["type"] == "carte"
    assert technas.__version__ == "0.19.0"
