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
    assert technas.__version__ == "0.100.0"


# 0.22.0: family="resultat", with its own overline, footer and note; never « certifié », « diplôme », « TOEIC ».
RESULT = dict(family="resultat", name="Akossiwa KPODAR", big="5/6", language="Anglais",
              detail="Quiz de grammaire du jour")


def test_a_result_card_goes_out_with_its_overline_footer_and_note():
    from technas.bot import CARD_FAMILIES
    assert "resultat" in CARD_FAMILIES and "resultat" in technas.bot.CARD_FAMILIES
    wire = Reply.card("blanc-carre", **RESULT, overline="SÉANCE DU JOUR", footer="résultat d'entraînement",
                      note="Questions de niveau A2 à B1").to_wire()["actions"][0]
    assert (wire["famille"], wire["surtitre"], wire["mention"], wire["note"]) == (
        "resultat", "SÉANCE DU JOUR", "résultat d'entraînement", "Questions de niveau A2 à B1")


def test_the_footer_none_empty_or_a_text():
    bare = Reply.card("blanc-carre", **RESULT).to_wire()["actions"][0]
    assert not {"surtitre", "mention", "note"} & set(bare)          # None: « RÉSULTAT » and « niveau estimé »
    assert Reply.card("blanc-carre", **RESULT, footer="").to_wire()["actions"][0]["mention"] == ""   # the date alone
    assert Reply.card("blanc-carre", **RESULT, footer="x" * 40).cards[0].footer == "x" * 40


@pytest.mark.parametrize("change", [
    {"overline": ""}, {"overline": "x" * 31}, {"overline": 3}, {"footer": "x" * 41}, {"footer": 0},
    {"note": ""}, {"note": "x" * 61}, {"note": ["a"]},
])
def test_a_wrong_result_field_raises(change):
    with pytest.raises(ReplyError):
        Reply.card("blanc-carre", **RESULT, **change)


@pytest.mark.parametrize("family", [f for f in technas.bot.CARD_FAMILIES if f != "resultat"])
@pytest.mark.parametrize("change", [{"overline": "MON QUIZ"}, {"footer": ""}, {"footer": "quiz"}, {"note": "En 4 min"}])
def test_overline_footer_and_note_are_for_a_result_only(family, change):
    # The guard: a level card can never lose « niveau estimé ».
    with pytest.raises(ReplyError, match="resultat"):
        Reply.card("kente-vertical", **{**KW, "family": family}, **change)


@pytest.mark.parametrize("field", ["name", "big", "language", "detail", "caption", "overline", "footer", "note",
                                   "figures"])
@pytest.mark.parametrize("word", ["Certifié", "CERTIFICAT", "diplôme", "DIPLOMÉ", "toeic", "Score TOEIC"])
def test_a_forbidden_word_raises_in_every_text_of_a_card(field, word):
    fields = {**RESULT, field: [(word[:20], "1")] if field == "figures" else word}
    with pytest.raises(ReplyError, match="TOEIC"):
        Reply.card("blanc-vertical", **fields)
    assert Reply.card("blanc-vertical", **{**RESULT, "note": "Questions de niveau A2 à B1"}).cards
