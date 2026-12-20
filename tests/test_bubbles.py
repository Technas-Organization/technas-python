"""Bubbles (0.40.0) : les textes d'une réponse dans leur propre bulle, ou dans la bulle des boutons qui suit."""
import pytest

from technas.bot import MAX_JOINED_BODY, Bot, Bubbles, Reply, ReplyError, bubbles_sent

QUESTION = Reply.text("Bravo, c'était juste.").choices("Question 2 : Which word fits?", a="A", b="B")


def _bot(**kwargs):
    bot = Bot("essai_bulles", fallback="Désolé.", **kwargs)

    @bot.on_message
    def answer(message, ctx):
        if message.text == "run":
            ctx.bubbles = Bubbles.SEPARATE
        if message.text == "reply":
            return QUESTION.with_bubbles(Bubbles.JOINED)
        return QUESTION

    return bot


def test_sans_reglage_rien_ne_change():
    turn = _bot().test_message("x")
    assert "bulles" not in turn.wire
    assert turn.bubbles_sent == 2


def test_le_bot_choisit_pour_toutes_ses_reponses():
    turn = _bot(bubbles=Bubbles.JOINED).test_message("x")
    assert turn.wire["bulles"] == "jointes"
    assert turn.bubbles_sent == 1


def test_le_tour_l_emporte_sur_le_bot():
    turn = _bot(bubbles=Bubbles.JOINED).test_message("run")
    assert turn.wire["bulles"] == "separees" and turn.bubbles_sent == 2


def test_la_reponse_l_emporte_sur_le_tour_et_le_bot():
    turn = _bot(bubbles=Bubbles.SEPARATE).test_message("reply")
    assert turn.wire["bulles"] == "jointes" and turn.bubbles_sent == 1


def test_with_bubbles_suit_la_chaine():
    r = Reply.text("a").with_bubbles(Bubbles.JOINED).text("b").choices("q ?", a="A").quote("wamid.1").track("q2")
    assert r.bubbles is Bubbles.JOINED
    assert r.to_wire()["bulles"] == "jointes"
    assert Reply.text("a").with_bubbles("separees").bubbles is Bubbles.SEPARATE


def test_une_valeur_inconnue_est_refusee_avec_quoi_ecrire():
    with pytest.raises(ReplyError, match="Bubbles.JOINED"):
        Reply.text("a").with_bubbles("une")
    with pytest.raises(ReplyError, match="Bubbles.JOINED"):
        Bot("essai_bulles", bubbles="une")


def test_ctx_bubbles_depuis_un_reglage():
    bot = Bot("essai_bulles")

    @bot.on_message
    def answer(message, ctx):
        ctx.bubbles = message.text or None
        return QUESTION

    assert bot.test_message("jointes").bubbles_sent == 1
    assert bot.test_message("separees").bubbles_sent == 2
    assert "bulles" not in bot.test_message("").wire


def test_le_compte_imite_l_envoi():
    joint = {"bulles": "jointes"}
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}, {"type": "texte", "texte": "b"}]}) == 1
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}], **joint}) == 1
    lien = {"type": "lien", "texte": "Payer", "bouton": "Payer", "url": "https://x"}
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}, lien], **joint}) == 1
    media = {"type": "media", "genre": "image", "url": "https://x"}
    choix = {"type": "choix", "texte": "q", "options": [{"id": "a", "titre": "A"}]}
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}, media, choix], **joint}) == 2   # caption
    audio = {"type": "media", "genre": "audio", "url": "https://x"}
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}, audio, choix], **joint}) == 3
    captioned = {**media, "legende": "IA"}
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}, captioned, choix], **joint}) == 3
    long = {"type": "texte", "texte": "x" * MAX_JOINED_BODY}
    assert bubbles_sent({"actions": [long, choix], **joint}) == 2
    assert bubbles_sent({"actions": [{"type": "texte", "texte": "a"}, {"type": "humain", "texte": "b"}]}) == 1
    assert bubbles_sent({"actions": []}) == 0


def test_un_texte_seul_n_ajoute_rien():
    bot = Bot("essai_bulles", bubbles=Bubbles.JOINED)

    @bot.on_message
    def answer(message):
        return "Bonjour."

    turn = bot.test_message("x")
    assert turn.bubbles_sent == 1
