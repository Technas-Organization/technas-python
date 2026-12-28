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


# ── Bubbles.PER_TEXT (0.86.0) : un message par texte, sur demande ──────────────────────────────────────────────────

TWO = Reply.text("Voici ce que ça rapporte.").text("Transfère ce message : https://wa.me/33700000000")


def _two(**kwargs):
    bot = Bot("essai_par_texte", fallback="Désolé.", **kwargs)

    @bot.on_message
    def answer(message, ctx):
        if message.text == "run":
            ctx.bubbles = Bubbles.PER_TEXT
        if message.text == "reply":
            return TWO.with_bubbles(Bubbles.PER_TEXT)
        if message.text == "team":
            return TWO.with_bubbles(Bubbles.PER_TEXT).handoff("Je passe la main.")
        if message.text == "question":
            return TWO.choices("Et ensuite ?", a="A", b="B").with_bubbles(Bubbles.PER_TEXT)
        return TWO

    return bot


def test_sans_demande_deux_textes_font_un_message():
    turn = _two().test_message("x")
    assert "bulles" not in turn.wire and turn.bubbles_sent == 1
    assert _two(bubbles=Bubbles.SEPARATE).test_message("x").bubbles_sent == 1
    assert _two(bubbles=Bubbles.JOINED).test_message("x").bubbles_sent == 1


def test_par_texte_se_demande_pour_la_reponse_le_tour_ou_le_bot():
    assert Bubbles.PER_TEXT.value == "par_texte"
    for turn in (_two().test_message("reply"), _two().test_message("run"), _two(bubbles=Bubbles.PER_TEXT).test_message("x"),
                 _two(bubbles="par_texte").test_message("x")):
        assert turn.wire["bulles"] == "par_texte" and turn.bubbles_sent == 2
        assert [a["texte"] for a in turn.wire["actions"]] == list(TWO.texts)        # deux actions, dans l'ordre écrit


def test_par_texte_compte_chaque_texte_puis_la_question():
    assert _two().test_message("question").bubbles_sent == 3
    assert bubbles_sent({"bulles": "par_texte", "actions": [{"type": "texte", "texte": "a"}] * 3}) == 3
    assert bubbles_sent({"bulles": "par_texte", "actions": [{"type": "texte", "texte": "a"}]}) == 1


def test_par_texte_un_passage_a_l_equipe_reste_un_message():
    turn = _two().test_message("team")
    assert turn.wire["bulles"] == "par_texte" and turn.bubbles_sent == 1


def test_la_reponse_l_emporte_encore_sur_le_bot():
    assert _two(bubbles=Bubbles.PER_TEXT).test_message("x").bubbles_sent == 2
    separate = Bot("essai_separe", fallback="Désolé.", bubbles=Bubbles.PER_TEXT)
    separate.on_message(lambda message, ctx: TWO.with_bubbles(Bubbles.SEPARATE))
    assert separate.test_message("x").bubbles_sent == 1


def test_une_valeur_inconnue_est_refusee_avec_les_trois_noms():
    with pytest.raises(ReplyError) as refus:
        TWO.with_bubbles("par-texte")
    for nom in ("Bubbles.SEPARATE", "Bubbles.JOINED", "Bubbles.PER_TEXT", "'par-texte'"):
        assert nom in str(refus.value)
