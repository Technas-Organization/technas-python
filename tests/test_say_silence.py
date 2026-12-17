"""Say.silence() et Say(…).without_voice_line() (0.21.0) : le test au pavé et à voix haute, sans modèle de voix."""
import pytest

from technas.bot import Bot, ReplyError, Say


def test_silence_rend_un_dire_vide_marque_silence():
    s = Say.silence()
    assert s.sentence == "" and s.silent and s.to_wire() == {"dire": "", "silence": True}
    assert Say.silence().text("Noté.").to_wire()["actions"][0]["texte"] == "Noté."


@pytest.mark.parametrize("fabrique", [lambda: Say("", None, (), (), True).play("https://x/a.mp3"),
                                      lambda: Say("Oui.", None, (), (), True),
                                      lambda: Say.silence().hangup()])
def test_silence_ne_porte_ni_phrase_ni_fichier_ni_fin(fabrique):
    with pytest.raises(ReplyError):
        fabrique()


def test_sans_ligne_se_garde_le_long_de_la_chaine():
    s = Say("Bonjour, examen blanc.").without_voice_line()
    assert s.no_voice_line and s.to_wire() == {"dire": "Bonjour, examen blanc.", "sans_ligne": True}
    assert Say.play("https://x/a.mp3").without_voice_line().to_wire()["sans_ligne"] is True
    assert "sans_ligne" not in Say("Bonjour.").to_wire()


def _bot():
    bot = Bot("essai_silence", fallback="Désolé.")

    @bot.on_call_start
    def decrocher(call, ctx):
        return Say("Bonjour, examen blanc.").without_voice_line()

    @bot.on_call_speech
    def parole(turn, ctx):
        if turn.text == "ligne":
            return Say("Non.").without_voice_line()
        return Say.silence()

    @bot.on_call_keys
    def touches(entry, ctx):
        return Say.silence()

    return bot


def test_le_decroche_sans_ligne_et_les_tours_silencieux():
    bot = _bot()
    assert bot.test_call_start().say.no_voice_line
    tour = bot.test_call_speech("I think that")
    assert tour.say.silent and tour.say.sentence == ""
    assert bot.test_call_keys("5").say.silent


def test_sans_ligne_hors_du_decroche_est_refuse():
    with pytest.raises(ReplyError, match="on_call_start"):
        _bot().test_call_speech("ligne")


def test_silence_au_decroche_est_refuse():
    bot = Bot("essai_silence2", fallback="Désolé.")
    bot.on_call_start(lambda call, ctx: Say.silence())
    bot.on_call_speech(lambda turn, ctx: Say("Oui."))
    with pytest.raises(ReplyError, match="greeting"):
        bot.test_call_start()


def test_silence_avec_attente_porte_attente_s_et_la_garde_avec_un_message():
    s = Say.silence(wait=600).text("Écris ta réponse ici.")
    assert s.wait == 600 and s.to_wire()["attente_s"] == 600 and s.to_wire()["silence"] is True
    assert "attente_s" not in Say.silence().to_wire()


@pytest.mark.parametrize("attente", [0, 901, True, 12.5, "600"])
def test_l_attente_est_un_entier_borne(attente):
    with pytest.raises(ReplyError):
        Say.silence(wait=attente)


def test_l_attente_n_existe_que_sur_un_silence():
    with pytest.raises(ReplyError):
        Say("Oui.", wait=600)
