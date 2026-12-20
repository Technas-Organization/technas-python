"""ctx.db.cache (0.41.0) : clé → valeur rapide, tout expire ; ctx.db.document = la base de documents d'avant."""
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
