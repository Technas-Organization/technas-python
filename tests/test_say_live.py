"""Say(…).live(…) et Say(…).end_live() (0.39.0) : la voix mène seule une partie de l'appel, en direct."""
import pytest

from technas.bot import MAX_LIVE_INSTRUCTIONS, Bot, Live, ReplyError, Say

CONSIGNE = "You chat in English with a B1 learner about travel. Short sentences."


def _bot():
    bot = Bot("essai_direct", fallback="Désolé.")

    @bot.tool
    def topics(level: str = "B1"):
        """The topics of conversation for a level.

        level: the CEFR level, e.g. B1.
        """
        return {"topics": ["travel"]}

    @bot.on_call_start
    def greet(call):
        return Say("Bonjour, tape 3 pour discuter.")

    @bot.on_call_speech
    def speech(turn):
        return Say("Je t'écoute.")

    return bot, topics


def test_live_rend_direct_avec_les_consignes_et_les_outils_choisis():
    bot, topics = _bot()
    s = Say("C'est parti.").live(CONSIGNE, tools=[topics])
    assert isinstance(s.direct, Live) and s.direct.tools == ("topics",)
    assert s.to_wire() == {"dire": "C'est parti.", "direct": {"consignes": CONSIGNE, "outils": ["topics"]}}
    assert Say("Go.").live(CONSIGNE).to_wire()["direct"] == {"consignes": CONSIGNE}          # tous les outils
    assert Say("Go.").live(CONSIGNE, tools=["topics"]).direct.tools == ("topics",)
    assert "direct" not in Say("Bonjour.").to_wire()


def test_la_duree_maximale_et_sa_phrase_partent_avec_le_direct():
    assert Say("Go.").live(CONSIGNE, max_seconds=120, goodbye="Ton temps est fini.").to_wire()["direct"] == {
        "consignes": CONSIGNE, "max_s": 120, "fin_dite": "Ton temps est fini."}
    assert Say("Go.").live(CONSIGNE, max_seconds=15).to_wire()["direct"] == {"consignes": CONSIGNE, "max_s": 15}


def test_end_live_rend_direct_false():
    assert Say("Merci pour cette conversation.").end_live().to_wire() == {
        "dire": "Merci pour cette conversation.", "direct": False}


def test_le_direct_se_garde_le_long_de_la_chaine():
    s = Say("Go.").live(CONSIGNE).text("Le thème : voyage.").play("https://x/a.mp3")
    wire = s.to_wire()
    assert wire["direct"] == {"consignes": CONSIGNE} and wire["actions"] and wire["jouer"]
    assert Say("Fini.").end_live().text("Ton bilan arrive.").to_wire()["direct"] is False


@pytest.mark.parametrize("fabrique", [
    lambda: Say("Go.").live(""),
    lambda: Say("Go.").live("x" * (MAX_LIVE_INSTRUCTIONS + 1)),
    lambda: Say("Go.").live(CONSIGNE, tools=[3]),
    lambda: Say("Go.").live(CONSIGNE, max_seconds=14),
    lambda: Say("Go.").live(CONSIGNE, max_seconds=3601),
    lambda: Say("Go.").live(CONSIGNE, max_seconds=60.5),
    lambda: Say("Go.").live(CONSIGNE, max_seconds=True),
    lambda: Say("Go.").live(CONSIGNE, goodbye="Au revoir."),
    lambda: Say("Go.").live(CONSIGNE, max_seconds=60, goodbye=" "),
    lambda: Say("Go.").live(CONSIGNE, max_seconds=60, goodbye="x" * 601),
    lambda: Say("Go.").live(CONSIGNE, tools=[f"t{i}" for i in range(9)]),
    lambda: Say("Au revoir.").hangup().live(CONSIGNE),
    lambda: Say("Au revoir.").live(CONSIGNE).hangup(),
    lambda: Say("Au revoir.").end_live().handoff(),
    lambda: Say.silence().live(CONSIGNE),
    lambda: Say("Bonjour.").without_voice_line().live(CONSIGNE),
    lambda: Say("Go.", None, (), (), False, False, None, True),
])
def test_un_direct_de_travers_est_refuse(fabrique):
    with pytest.raises(ReplyError):
        fabrique()


def test_le_direct_s_ouvre_et_se_ferme_sur_des_touches():
    bot, topics = _bot()

    @bot.on_call_keys
    def keys(entry):
        if entry.digits == "3":
            return Say("C'est parti.").live(CONSIGNE, tools=[topics])
        return Say("Merci.").end_live()

    assert "call.keys" in bot.manifest()["evenements"]
    ouvert = bot.test_call_keys("3")
    assert ouvert.say.direct.instructions == CONSIGNE and ouvert.say.to_wire()["direct"]["outils"] == ["topics"]
    assert bot.test_call_keys("*").say.direct is False


def test_un_outil_inconnu_du_bot_est_refuse_avec_son_nom():
    bot, _ = _bot()

    @bot.on_call_keys
    def keys(entry):
        return Say("Go.").live(CONSIGNE, tools=["weak_points"])

    with pytest.raises(ReplyError, match="weak_points.*@bot.tool"):
        bot.test_call_keys("3")


def test_le_direct_au_decroche_est_refuse():
    bot = Bot("essai_direct_debut", fallback="Désolé.")

    @bot.on_call_start
    def greet(call):
        return Say("Bonjour.").live(CONSIGNE)

    @bot.on_call_speech
    def speech(turn):
        return Say("Oui.")

    with pytest.raises(ReplyError, match="on_call_keys"):
        bot.test_call_start()
