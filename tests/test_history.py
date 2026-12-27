"""ctx.history (0.81.0) : la conversation d'une personne avec le bot, en objets, cloisonnée, fenêtre glissante."""
from datetime import datetime, time, timedelta, timezone

import pytest

from technas.bot import Bot, Reply, Schedule
from technas.db import (HISTORY_KEEP_MAX, HISTORY_TEXT_MAX, HISTORY_TURNS_PER_CALL, Author, Database,
                        DatabaseNotAvailable, DocumentTooLarge, Entry, History, NoConversation, QueryError,
                        _from_context)

AWA, KOSSI = "22890000001", "22890000002"


def _bot():
    bot = Bot("essai_historique")

    @bot.on_message
    def answer(message, ctx):
        deja = ctx.history.read()
        reponse = "Enchanté" if not ctx.history else f"Tu m'as déjà dit : {deja[-2].text}"
        ctx.history.add(Entry.user(message.text), Entry.assistant(reponse))
        return Reply.text(reponse)

    @bot.on_schedule(Schedule.daily(at=time(8)))
    def matin(run, ctx):
        ctx.history.read()

    return bot


def test_un_bot_relit_ce_que_la_personne_lui_a_dit_et_pas_ce_qu_une_autre_a_dit():
    bot = _bot()
    assert bot.test_message("Je veux un master", sender=AWA).reply.texts == ("Enchanté",)
    assert bot.test_message("Bonjour", sender=KOSSI).reply.texts == ("Enchanté",)          # Kossi n'a pas le fil d'Awa
    assert bot.test_message("Et la licence ?", sender=AWA).reply.texts == ("Tu m'as déjà dit : Je veux un master",)
    fil = bot.test_db.history_of(AWA).read()
    assert fil == [Entry.user("Je veux un master"), Entry.assistant("Enchanté"), Entry.user("Et la licence ?"),
                   Entry.assistant("Tu m'as déjà dit : Je veux un master")]
    assert [e.author for e in fil[:2]] == [Author.USER, Author.ASSISTANT]
    assert all(isinstance(e.at, datetime) and e.at.tzinfo is timezone.utc for e in fil)
    assert len(bot.test_db.history_of(KOSSI)) == 2


def test_lire_les_derniers_le_dernier_d_un_auteur_remplacer_effacer():
    h = _bot().test_db.history_of(AWA)
    assert not h and len(h) == 0 and h.last() is None and h.read() == []
    assert h.add(Entry.user("a"), Entry.assistant("b")) == 2
    assert h.add(Entry.user("c")) == 3
    assert h and [e.text for e in h] == ["a", "b", "c"]
    assert [e.text for e in h.read(limit=2)] == ["b", "c"]
    assert h.last() == Entry.user("c") and h.last(Author.ASSISTANT) == Entry.assistant("b")
    assert h.last("assistant").text == "b"
    assert h.replace([Entry.assistant("résumé")]) == 1 and h.read() == [Entry.assistant("résumé")]
    assert h.clear() is True and h.clear() is False and not h
    assert h.add() == 0 and not h                                   # rien à ajouter : rien n'est créé


def test_fenetre_glissante_et_duree():
    bot = _bot()
    h = lambda: bot.test_db.history_of(AWA)                 # une vue garde l'horloge du moment où elle est prise
    bot.test_db.now = 1_000
    for n in range(5):
        h().add(Entry.user(f"m{n}"), keep=3, ttl=60)
    assert [e.text for e in h()] == ["m2", "m3", "m4"]
    bot.test_db.now = 1_059
    h().add(Entry.assistant("là"), keep=3, ttl=timedelta(seconds=60))      # l'écriture repousse la fin
    bot.test_db.now = 1_118
    assert len(h()) == 3
    bot.test_db.now = 1_120
    assert not h()
    h().add(Entry.user("x"))                                               # par défaut : 7 jours, 50 gardés
    bot.test_db.now = 1_120 + 7 * 86_400 - 1
    assert len(h()) == 1
    bot.test_db.now += 2
    assert not h()
    for n in range(60):
        h().add(Entry.user(str(n)))
    assert len(h()) == 50 and h().read()[0].text == "10"


def test_les_bornes_refusent_avant_d_envoyer():
    h = _bot().test_db.history_of(AWA)
    with pytest.raises(DocumentTooLarge):
        Entry.user("x" * (HISTORY_TEXT_MAX + 1))
    assert Entry.assistant("x" * HISTORY_TEXT_MAX).text
    with pytest.raises(QueryError):
        Entry("system", "x")
    with pytest.raises(QueryError):
        Entry.user(3)
    with pytest.raises(QueryError):
        h.add({"role": "user", "text": "x"})                        # jamais un dict
    with pytest.raises(QueryError):
        h.add(*[Entry.user("x")] * (HISTORY_TURNS_PER_CALL + 1))
    for refuse in (0, HISTORY_KEEP_MAX + 1, True, "3"):
        with pytest.raises(QueryError):
            h.add(Entry.user("x"), keep=refuse)
        with pytest.raises(QueryError):
            h.read(limit=refuse)
    with pytest.raises(QueryError):
        h.add(Entry.user("x"), ttl=31 * 86_400)
    assert not h


def test_un_tour_sans_personne_n_a_pas_d_historique():
    bot = _bot()
    with pytest.raises(NoConversation):
        bot.test_schedule("matin")


def test_ce_qui_part_a_technas_et_ce_qui_en_revient():
    vus = []

    def porte(demande):
        vus.append(demande)
        if demande["op"] == "read":
            return {"turns": [{"role": "user", "text": "Bonjour", "at": 1_700_000_000}]}
        return {"count": 2, "deleted": True}

    h = History(porte)
    assert h.add(Entry.user("a"), Entry.assistant("b"), keep=20, ttl=timedelta(days=2)) == 2
    assert vus[-1] == {"op": "append", "turns": [{"role": "user", "text": "a"}, {"role": "assistant", "text": "b"}],
                       "keep": 20, "ttl_s": 172_800}
    h.add(Entry.user("a"))
    assert vus[-1] == {"op": "append", "turns": [{"role": "user", "text": "a"}]}        # les défauts sont ceux de Technas
    lu = h.read(limit=5)
    assert vus[-1] == {"op": "read", "limit": 5}
    assert lu == [Entry.user("Bonjour")] and lu[0].at == datetime.fromtimestamp(1_700_000_000, timezone.utc)
    h.replace([Entry.assistant("r")])
    assert vus[-1] == {"op": "replace", "turns": [{"role": "assistant", "text": "r"}]}
    assert h.clear() is True and vus[-1] == {"op": "clear"}


def test_sans_historique_dans_le_tour_l_erreur_dit_pourquoi():
    db = _from_context({"url": "https://x/fonctions/documents", "jeton": "j"})
    assert isinstance(db, Database) and isinstance(db.history, History)
    with pytest.raises(DatabaseNotAvailable):
        db.history.read()
    avec = _from_context({"url": "https://x/fonctions/documents", "jeton": "j",
                          "historique": "https://x/fonctions/historique"})
    assert avec.history._transport is not None and avec.cache._transport is None


def test_effacer_la_base_des_tests_efface_les_historiques():
    bot = _bot()
    bot.test_db.history_of(AWA).add(Entry.user("x"))
    bot.test_db.clear()
    assert not bot.test_db.history_of(AWA)
