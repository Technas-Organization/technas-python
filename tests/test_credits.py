"""technas.credits (0.42.0) : les crédits d'un bot, extraits de Dodokpo."""
from datetime import datetime, timedelta, timezone

import pytest

from technas.bot import Bot, Reply
from technas.credits import BUY_CHOICE, MENU_CHOICE, PROFILE_KEY, Credits, CreditsError, Free, Pack, Reason

JOUR = datetime(2026, 12, 20, 10, tzinfo=timezone.utc)
PAQUETS = [Pack(50, cfa=250), Pack(100, cfa=500, eur=0.99), Pack(1000, cfa=3500, eur=6.99)]


def _bot(**kwargs):
    bot = Bot("essai_credits")
    bot.credits(Credits(prices={"lecon": 5, "examen": 60}, packs=PAQUETS, **kwargs))
    vu = {}

    @bot.on_message
    def answer(message, ctx):
        vu["ctx"] = ctx
        if message.text.startswith("donne"):
            ctx.credits.grant(int(message.text.split()[1]), "essai", message.text)
            return Reply.text(str(ctx.credits.balance))
        if message.text == "rate":
            c = ctx.credits.charge("examen")
            if not c.ok:
                return c.reply
            c.refund()
            c.refund()
            return Reply.text(str(ctx.credits.balance))
        c = ctx.credits.charge(message.text, key=message.choice)
        if not c.ok:
            return c.reply
        return Reply.text(f"{c.reason.value} {c.price} {c.balance}")

    return bot, vu


NUMEROS = {"TG": "22890000000", "FR": "33612345678", "CM": "237690000000"}


def _tour(bot, texte, profil=None, pays="TG", now=JOUR, settings=None):
    """Le pays de ctx.user se lit sur l'indicatif du numéro, comme chez Technas."""
    return bot.test_message(texte, profile=profil, sender=NUMEROS[pays], now=int(now.timestamp()), settings=settings)


def test_solde_insuffisant_rien_n_est_pris_et_la_reponse_est_prete():
    bot, _ = _bot()
    t = _tour(bot, "examen")
    assert "60 crédits" in t.reply.texts[0] and "0 crédit*" in t.reply.texts[0]
    assert [o.id for o in t.reply.offered] == [BUY_CHOICE, MENU_CHOICE]
    assert PROFILE_KEY not in (t.profile or {}) or t.profile[PROFILE_KEY].get("s", 0) == 0


def test_payer_puis_rendre_une_seule_fois():
    bot, _ = _bot()
    t = _tour(bot, "donne 100")
    t = _tour(bot, "rate", t.profile)
    assert t.reply.texts[0] == "100"                     # 60 pris, puis rendus une seule fois malgré deux refund()
    t = _tour(bot, "examen", t.profile)
    assert t.reply.texts[0] == "paid 60 40"
    assert sum(1 for m in t.profile[PROFILE_KEY]["j"] if m[2] == "refund") == 1


def test_un_cadeau_ne_se_donne_qu_une_fois_par_reference():
    bot, _ = _bot()
    t = _tour(bot, "donne 30")
    t = _tour(bot, "donne 30", t.profile)
    assert t.profile[PROFILE_KEY]["s"] == 30


def test_gratuites_du_jour_une_fois_et_par_cle():
    bot, _ = _bot(free=[Free.daily("lecon"), Free.once("examen", per="langue")])
    t = _tour(bot, "lecon")
    assert t.reply.texts[0].startswith("free")
    t = _tour(bot, "lecon", t.profile)
    assert "5 crédits" in t.reply.texts[0]                # la deuxième du jour se paie
    t = _tour(bot, "lecon", t.profile, now=JOUR + timedelta(days=1))
    assert t.reply.texts[0].startswith("free")             # le lendemain, de nouveau gratuite


def test_prix_releve_par_pays_et_reglage():
    bot, vu = _bot(messages={"examen": 84})
    _tour(bot, "examen", pays="TG")
    togo = vu["ctx"].credits.price("examen")
    _tour(bot, "examen", pays="FR")
    france = vu["ctx"].credits.price("examen")
    assert togo == 105 and france == 600                  # les chiffres de Dodokpo du 20/12/2026
    _tour(bot, "examen", pays="FR", settings={"credits_prix": "examen=60 pays=non"})
    assert vu["ctx"].credits.price("examen") == 60
    _tour(bot, "examen", pays="FR", settings={"credits_prix": "examen=0"})
    assert vu["ctx"].credits.price("examen") == 0


def test_paquets_selon_le_pays():
    bot, vu = _bot()
    _tour(bot, "examen", pays="FR")
    assert [p.credits for p, _, _ in vu["ctx"].credits.packs()] == [100, 1000]
    _tour(bot, "examen", pays="CM")
    assert [(p.credits, cur) for p, _, cur in vu["ctx"].credits.packs()][0] == (50, "XAF")


def test_achat_credite_une_fois_au_bon_montant():
    bot, vu = _bot()
    t = _tour(bot, "examen")
    v = vu["ctx"].credits
    vu["ctx"].profile[PROFILE_KEY] = {"s": 0, "a": {"cr-1": [100, 0, "500", "XOF"]}}
    assert v.settle("cr-1", "completed", 400, "XOF") is None
    assert v.settle("cr-1", "pending", 500, "XOF") is None
    assert v.settle("cr-1", "completed", 500, "XOF") == 100
    assert v.settle("cr-1", "completed", 500, "XOF") is None
    assert v.balance == 100 and v.expires_at is not None


def test_le_solde_expire_apres_la_validite():
    bot, vu = _bot(validity_days=30)
    vieux = int((JOUR - timedelta(days=31)).timestamp())
    t = _tour(bot, "examen", profil={PROFILE_KEY: {"s": 80, "x": vieux}})
    assert "0 crédit*" in t.reply.texts[0]


def test_declarations_fausses_dites_sur_la_machine():
    with pytest.raises(CreditsError):
        Credits(prices={})
    with pytest.raises(CreditsError):
        Credits(prices={"lecon": 5}, free=[Free.daily("autre")])
    with pytest.raises(CreditsError):
        Pack(10)
    bot = Bot("essai_credits")
    bot.credits(Credits(prices={"lecon": 5}))
    with pytest.raises(CreditsError):
        bot.credits(Credits(prices={"lecon": 5}))
    assert "credits_prix" in bot.settings


def test_credits_py_ne_part_que_si_le_bot_l_importe(tmp_path):
    import io
    import zipfile

    from technas.functions import pack

    def archive(code):
        (tmp_path / "bot.py").write_text(code)
        return zipfile.ZipFile(io.BytesIO(pack(tmp_path, cache=False))).namelist()

    assert "technas/credits.py" not in archive("from technas.bot import Bot\nbot = Bot('essai')\n")
    assert "technas/credits.py" in archive("from technas.bot import Bot\nfrom technas.credits import Credits\n"
                                           "bot = Bot('essai')\n")


def test_ctx_db_et_les_fichiers_se_presentent(monkeypatch):
    """Sans User-Agent, Cloudflare répond 403 « error code: 1010 » au code d'un bot (vu en prod le 20/12/2026)."""
    import urllib.request

    from technas import db, files
    vus = []

    def urlopen(request, timeout=None):
        vus.append(request.get_header("User-agent"))
        raise OSError("hors ligne")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    for module, contexte in ((db, {"url": "https://x/fonctions/documents", "jeton": "j"}), ):
        try:
            module._from_context(contexte).collection("c").count()
        except Exception:  # noqa: BLE001
            pass
    assert vus and all(v and v.startswith("technas-python") for v in vus)
    assert files._USER_AGENT.startswith("technas-python")


def test_les_compteurs_du_mois_pour_la_console():
    """Le journal ne garde que les derniers mouvements : le mois se compte à part (`m`), pour la Console."""
    from datetime import timedelta
    bot, _ = _bot()
    t = _tour(bot, "donne 200")
    t = _tour(bot, "rate", t.profile)                    # 60 pris puis rendus : 0 dépensé
    t = _tour(bot, "examen", t.profile)
    t = _tour(bot, "lecon", t.profile)
    m = t.profile[PROFILE_KEY]["m"]
    assert m == {"k": JOUR.strftime("%Y-%m"), "o": 200, "u": {"examen": 60, "lecon": 5}}
    t = _tour(bot, "lecon", t.profile, now=JOUR + timedelta(days=40))   # un autre mois repart de zéro
    assert t.profile[PROFILE_KEY]["m"] == {"k": (JOUR + timedelta(days=40)).strftime("%Y-%m"), "u": {"lecon": 5}}


# ── L'essai gratuit : N utilisations offertes par personne (0.60.0) ──────────────────────

def _bot_d_essai(free):
    bot = Bot("essai_gratuit")
    bot.credits(Credits(prices={"message": 2, "lecon": 5}, packs=PAQUETS, free=free))

    @bot.on_message
    def answer(message, ctx):
        if message.text == "reste":
            return Reply.text(str(ctx.credits.free_left("message")))
        if message.text == "rend":
            c = ctx.credits.charge("message")
            c.refund()
            return Reply.text(f"{c.reason.value} {ctx.credits.free_left('message')}")
        if message.text.startswith("donne"):
            ctx.credits.grant(int(message.text.split()[1]), "essai", message.text)
            return Reply.text("ok")
        c = ctx.credits.charge(message.text)
        return c.reply if not c.ok else Reply.text(f"{c.reason.value} {c.price} {ctx.credits.free_left(message.text)}")

    return bot


def test_les_n_premieres_utilisations_sont_gratuites_puis_le_prix_s_applique():
    bot = _bot_d_essai([Free.first("message", 3)])
    profil = _tour(bot, "donne 10").profile
    vus = []
    for _ in range(5):
        t = _tour(bot, "message", profil)
        profil = t.profile
        vus.append(t.reply.texts[0])
    assert vus == ["free 0 2", "free 0 1", "free 0 0", "paid 2 0", "paid 2 0"]
    assert profil[PROFILE_KEY]["s"] == 6
    t = _tour(bot, "message", profil, now=JOUR + timedelta(days=400))
    assert t.reply.texts[0].startswith("paid") or "crédits" in t.reply.texts[0]      # pour de bon : jamais de retour


def test_l_essai_fini_sans_credits_propose_d_acheter_et_ne_prend_rien():
    bot = _bot_d_essai([Free.first("message", 1)])
    t = _tour(bot, "message")
    t = _tour(bot, "message", t.profile)
    assert "2 crédits" in t.reply.texts[0] and [o.id for o in t.reply.offered] == [BUY_CHOICE, MENU_CHOICE]


def test_free_left_dit_ce_qui_reste_et_une_utilisation_rendue_revient():
    bot = _bot_d_essai([Free.first("message", 3)])
    assert _tour(bot, "reste").reply.texts[0] == "3"
    t = _tour(bot, "message")
    t = _tour(bot, "message", t.profile)
    assert _tour(bot, "reste", t.profile).reply.texts[0] == "1"
    t = _tour(bot, "rend", t.profile)
    assert t.reply.texts[0] == "free 1"                    # prise puis rendue : il en reste toujours une
    t = _tour(bot, "message", t.profile)
    assert t.reply.texts[0] == "free 0 0"


def test_plusieurs_gratuites_par_jour_et_par_mois():
    bot = _bot_d_essai([Free.daily("message", uses=2)])
    t = _tour(bot, "message")
    t = _tour(bot, "message", t.profile)
    assert t.reply.texts[0] == "free 0 0"
    assert "2 crédits" in _tour(bot, "message", t.profile).reply.texts[0]
    assert _tour(bot, "message", t.profile, now=JOUR + timedelta(days=1)).reply.texts[0] == "free 0 1"
    assert Free.monthly("lecon", uses=4).uses == 4 and Free.daily("lecon").uses == 1 and Free.once("lecon").uses == 1


def test_un_profil_ecrit_avant_l_essai_garde_sa_gratuite_prise():
    """Avant 0.60.0 une gratuité prise est rangée comme le tampon seul : elle compte pour une."""
    bot = _bot_d_essai([Free.first("message", 2)])
    ancien = {PROFILE_KEY: {"s": 0, "f": {"message:ever": "1"}}}
    t = _tour(bot, "message", ancien)
    assert t.reply.texts[0] == "free 0 0" and t.profile[PROFILE_KEY]["f"]["message:ever"] == "1#2"
    assert "2 crédits" in _tour(bot, "message", t.profile).reply.texts[0]


@pytest.mark.parametrize("uses", [0, -1, 10_001, True, 2.5, "3", None])
def test_un_nombre_d_utilisations_faux_est_dit_sur_la_machine(uses):
    with pytest.raises(CreditsError, match="Free.first"):
        Free.first("message", uses)


def test_free_left_refuse_une_activite_inconnue():
    bot = Bot("essai_inconnu")
    bot.credits(Credits(prices={"message": 2}))

    @bot.on_message
    def answer(message, ctx):
        with pytest.raises(CreditsError):
            ctx.credits.free_left("autre")
        return Reply.text("vu")
    assert _tour(bot, "x").reply.texts[0] == "vu"


def test_deux_achats_dans_la_meme_seconde_ont_deux_references():
    """Technas Pay rend le même paiement pour la même référence : deux clients ne doivent jamais la partager."""
    class Paiements:
        references = []

        def create(self, *, reference, **_):
            self.references.append(reference)
            return type("P", (), {"checkout_url": f"https://pay.exemple/{reference}"})()

    pay = type("Pay", (), {"payments": Paiements()})()
    en_attente = []
    for _ in range(2):
        bot, vu = _bot()
        _tour(bot, "examen")
        v = vu["ctx"].credits
        reponse = v.checkout(v.packs()[0][0], pay=pay, customer=None)
        (reference,) = v.pending()
        assert reference in reponse.texts[0]
        en_attente.append(reference)
    assert en_attente == Paiements.references and len(set(en_attente)) == 2
    assert all(r.startswith(f"cr-{int(JOUR.timestamp())}-") for r in en_attente)      # même seconde, vraiment
    v.checkout(v.packs()[0][0], pay=pay, customer=None, reference="commande-7")
    assert Paiements.references[-1] == "commande-7"


def test_nothing_is_sold_on_telegram():
    """Telegram only allows its own Stars: no pack, no button to buy, and no payment created."""
    from technas.bot import Channel

    bot, vu = Bot("essai_telegram", channels=[Channel.WHATSAPP, Channel.TELEGRAM]), {}
    bot.credits(Credits(prices={"examen": 60}, packs=PAQUETS))

    @bot.on_message
    def answer(message, ctx):
        vu["ctx"] = ctx
        return ctx.credits.charge("examen").reply

    for country in ("TG", "FR", None):
        turn = bot.test_message("x", channel=Channel.TELEGRAM, country=country)
        assert [c.id for c in turn.reply.offered] == [MENU_CHOICE]
        credits = vu["ctx"].credits
        assert credits.packs() == [] and credits.pack_of(PAQUETS[1].id) is None and not credits.packs_reply().offered
        with pytest.raises(CreditsError, match="Nothing can be sold on Telegram"):
            credits.checkout(PAQUETS[1], pay=None, customer=None)          # refused before any payment
        assert credits.pending() == {}
    assert BUY_CHOICE in [c.id for c in bot.test_message("x", sender=NUMEROS["TG"]).reply.offered]
