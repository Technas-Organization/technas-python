"""ctx.db.sql (0.41.0) : une base relationnelle par bot ; en essai, SQLite en mémoire avec les bornes de Technas."""
import pytest

from technas.bot import Bot, Reply
from technas.db import DatabaseNotAvailable, LimitReached, QueryError, Rows, _from_context


def _bot():
    bot = Bot("essai_sql")

    @bot.on_message
    def answer(message, ctx):
        sql = ctx.db.sql
        sql.execute("create table if not exists achats (client text, total int)")
        sql.execute("insert into achats (client, total) values (:client, :total)", client="x",
                    total=int(message.text))
        somme = sql.query("select sum(total) as s from achats where client = :c", c="x").scalar()
        return Reply.text(str(somme))

    return bot


def test_les_tours_partagent_la_base_et_les_parametres():
    bot = _bot()
    assert bot.test_message("5").reply.texts == ("5",)
    assert bot.test_message("7").reply.texts == ("12",)
    assert bot.test_db.sql.tables() == ["achats"]


def test_une_transaction_est_tout_ou_rien():
    sql = _bot().test_db.sql
    sql.execute("create table comptes (id int primary key, solde int check (solde >= 0))")
    sql.execute("insert into comptes values (1, 10)")
    with pytest.raises(QueryError) as e:
        with sql.transaction() as tx:
            tx.execute("update comptes set solde = solde + 5 where id = :id", id=1)
            tx.execute("update comptes set solde = solde - 100 where id = :id", id=1)
    assert e.value.code == "conflict"
    assert sql.query("select solde from comptes").scalar() == 10
    with sql.transaction() as tx:
        tx.execute("update comptes set solde = solde - 3 where id = 1")
        tx.execute("select solde from comptes")
    assert tx.results[1].scalar() == 7


def test_les_bornes_en_memoire():
    sql = _bot().test_db.sql
    sql.execute("create table t (n int)")
    with sql.transaction() as tx:
        for i in range(50):
            tx.execute("insert into t values (:i)", i=i)
    lignes = sql.query("select n from t order by n", limit=3)
    assert isinstance(lignes, Rows) and lignes == [{"n": 0}, {"n": 1}, {"n": 2}] and lignes.truncated
    assert lignes.columns == ["n"]
    with pytest.raises(QueryError):
        sql.query("select 1; select 2")
    with pytest.raises(QueryError):
        sql.query("select n from t", limit=1001)
    with pytest.raises(QueryError):
        with sql.transaction() as tx:
            for _ in range(51):
                tx.execute("select 1")


def test_sans_porte_sql_le_tour_dit_pourquoi():
    db = _from_context({"url": "https://x/fonctions/documents", "jeton": "j"})
    with pytest.raises(DatabaseNotAvailable):
        db.sql.query("select 1")


def test_le_format_envoye_et_les_erreurs_du_serveur(monkeypatch):
    import technas.db as d

    envoye = {}

    def faux(url, jeton):
        def appel(demande):
            envoye.update(url=url, demande=demande)
            if demande["op"] == "execute":
                raise LimitReached("trop", "rate_limited")
            return {"columns": ["a"], "rows": [[1]], "truncated": False}
        return appel

    monkeypatch.setattr(d, "_over_http", faux)
    db = _from_context({"url": "https://x/fonctions/documents", "jeton": "j", "sql": "https://x/fonctions/sql"})
    assert db.sql.query("select :v as a", v=1, limit=5) == [{"a": 1}]
    assert envoye["url"] == "https://x/fonctions/sql"
    assert envoye["demande"] == {"op": "query", "sql": "select :v as a", "params": {"v": 1}, "limit": 5}
    with pytest.raises(LimitReached):
        db.sql.execute("delete from t")
    assert d._ERRORS["rate_limited"] is LimitReached and d._ERRORS["forbidden"] is QueryError
