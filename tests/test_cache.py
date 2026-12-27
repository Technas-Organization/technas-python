"""ctx.db.cache (0.42.0) : clé → valeur rapide, tout expire ; ctx.db.document = la base de documents d'avant."""
import pytest

from technas.bot import Bot, Reply
from technas.db import Cache, Database, DatabaseNotAvailable, DocumentTooLarge, QueryError, _from_context


def _bot():
    bot = Bot("essai_cache")

    @bot.on_message
    def answer(message, ctx):
        n = ctx.db.cache.incr("minute", ttl=60)
        if n > 2:
            return Reply.text("Doucement")
        ctx.db.document.collection("vus").insert({"n": n})
        return Reply.text(f"{n} {ctx.db.collection('vus').count()}")

    return bot


def test_un_compteur_par_minute_et_les_documents_par_les_deux_chemins():
    bot = _bot()
    bot.test_db.now = 1_000
    assert bot.test_message("a").reply.texts == ("1 1",)
    assert bot.test_message("a").reply.texts == ("2 2",)
    assert bot.test_message("a").reply.texts == ("Doucement",)
    bot.test_db.now = 1_061                                     # la minute est passée : le compteur repart
    assert bot.test_message("a").reply.texts == ("1 3",)


def test_set_get_verrou_et_quotas_en_memoire():
    db = _bot().test_db
    db.now = 5_000                                              # l'horloge de la base, figée
    c = db.cache
    assert c.get("x", "rien") == "rien"
    assert c.set("x", {"a": 1}) and c.get("x") == {"a": 1}
    assert not c.set("x", 2, only_if_absent=True)
    assert c.lock("v") and not c.lock("v") and c.unlock("v") and c.lock("v")
    assert c.ttl("x") == 86_400 and c.ttl("absente") is None
    with pytest.raises(QueryError):
        c.set("x", 1, ttl=31 * 86_400)
    with pytest.raises(QueryError):
        c.get("")
    with pytest.raises(DocumentTooLarge):
        c.set("x", "a" * 70_000)
    with pytest.raises(QueryError):
        c.incr("x")                                              # pas un entier


def test_sans_cache_dans_le_tour_l_erreur_dit_pourquoi():
    db = _from_context({"url": "https://x/fonctions/documents", "jeton": "j"})
    assert isinstance(db, Database) and isinstance(db.cache, Cache) and db.document is db
    with pytest.raises(DatabaseNotAvailable):
        db.cache.get("k")
    avec = _from_context({"url": "https://x/fonctions/documents", "jeton": "j", "cache": "https://x/fonctions/cache"})
    assert avec.cache._transport is not None


def test_un_verrou_est_un_objet_que_seul_son_proprietaire_rend():
    db = _bot().test_db
    db.now = 5_000
    c = db.cache
    a = c.acquire("fiche", ttl=15)
    b = c.acquire("fiche", ttl=15)
    assert a and a.acquired and not b and not b.acquired and a.token != b.token
    assert b.release() is False and not c.acquire("fiche")           # celui qui ne l'a pas ne rend rien
    db.now = 5_016                                                   # a a dépassé la durée : b le prend
    b = c.acquire("fiche", ttl=15)
    assert b
    assert a.release() is False and not c.acquire("fiche")           # a ne rend PAS le verrou de b
    assert b.release() is True and b.release() is False and not b
    with c.acquire("fiche") as tenu:
        assert tenu and not c.acquire("fiche")
    assert c.acquire("fiche").release()                              # rendu à la sortie du bloc
    with c.acquire("envoi", ttl=120) as tenu:
        tenu.keep()                                                  # un envoi réussi : tenu jusqu'à sa durée
    assert not c.acquire("envoi")
    db.now += 121
    assert c.acquire("envoi")
    with pytest.raises(RuntimeError):
        with c.acquire("casse"):
            raise RuntimeError("le travail a échoué")
    assert c.acquire("casse")                                        # rendu même quand le bloc lève
    assert c.unlock("casse") and c.lock("casse") is True             # l'ancien verrou par le nom marche comme avant
    assert c.lock("casse") is False and not c.acquire("casse")


def test_un_compteur_peut_renouveler_sa_duree():
    db = _bot().test_db
    db.now = 1_000
    c = db.cache
    assert c.incr("echanges", ttl=60, renew=True) == 1
    db.now = 1_050
    assert c.incr("echanges", ttl=60, renew=True) == 2
    db.now = 1_100
    assert c.incr("echanges", ttl=60) == 3                           # encore là : la durée était repartie
    db.now = 1_150
    assert c.incr("echanges", ttl=60) == 1                           # sans renew elle ne repart pas


def test_un_cache_range_sous_un_prefixe():
    c = _bot().test_db.cache
    awa, kossi = c.scoped("p:awa:"), c.scoped("p:kossi:")
    awa.set("etape", 2)
    assert awa.get("etape") == 2 and kossi.get("etape") is None and c.get("p:awa:etape") == 2
    assert awa.scoped("cv:").incr("n") == 1 and c.get("p:awa:cv:n") == 1
    assert awa.acquire("v") and not c.lock("p:awa:v") and kossi.lock("v")
    with pytest.raises(QueryError):
        c.scoped("")
    with pytest.raises(QueryError):
        c.scoped("x" * 150).get("y" * 51)                            # 200 signes, préfixe compris


def test_ce_que_le_verrou_et_le_compteur_envoient():
    vus = []

    def porte(demande):
        vus.append(demande)
        return {"acquired": True, "deleted": True, "value": 1}

    c = Cache(porte)
    assert c.lock("k", ttl=5) is True and vus[-1] == {"op": "lock", "key": "k", "ttl_s": 5}      # comme avant
    verrou = c.acquire("k", ttl=5)
    assert vus[-1] == {"op": "lock", "key": "k", "ttl_s": 5, "token": verrou.token} and len(verrou.token) == 16
    verrou.release()
    assert vus[-1] == {"op": "unlock", "key": "k", "token": verrou.token}
    c.incr("n", ttl=60, renew=True)
    assert vus[-1] == {"op": "incr", "key": "n", "by": 1, "ttl_s": 60, "renew": True}
    c.incr("n")
    assert vus[-1] == {"op": "incr", "key": "n", "by": 1}             # sans renew, rien de plus qu'avant
