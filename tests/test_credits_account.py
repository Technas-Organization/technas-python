"""technas.credits (0.91.0) : un seul solde pour les messageries qu'une personne a reliées (``AccountBalance``).

24 heures après son entrée dans un compte, une messagerie verse son solde au compte et lit celui du compte ; avant,
chacune garde le sien. Une messagerie qui quitte le compte repart de zéro. Base muette : rien n'est perdu."""
from types import SimpleNamespace
from typing import Any, Dict, Optional

import pytest

from technas.bot import AccountChange, AccountChangeKind, Bot, Channel, Context, Reply
from technas.credits import (ACCOUNT_COLLECTION, PROFILE_KEY, SHARE_AFTER_SECONDS, AccountBalance, Credits,
                             CreditsError, CreditsView, Pack)
from technas.db import MemoryDatabase

MAINTENANT = 1797422400
HEURE = 3600
COMPTE, AUTRE = "acc_" + "1" * 24, "acc_" + "2" * 24
DECLARE = Credits(prices={"lecon": 5}, packs=[Pack(100, cfa=500, eur=0.99)])
MARQUE = AccountBalance.MARK


class Lien:
    def __init__(self, id: Optional[str] = COMPTE, available: bool = True) -> None:
        self.id, self.available = id, available


class Tour:
    """Un tour d'une messagerie : son profil à elle, la base du bot partagée."""

    def __init__(self, base: Any, profil: Optional[Dict[str, Any]] = None, quand: int = MAINTENANT,
                 lien: Optional[Lien] = None, declare: Credits = DECLARE, qui: str = "22890000000") -> None:
        self.db, self.profile, self.quand, self.declare = base, dict(profil or {}), quand, declare
        self.user = SimpleNamespace(phone=qui, country=None)
        self.account = lien if lien is not None else Lien()
        self.settings, self.lignes = {}, []
        self.credits = CreditsView(self, declare)

    def now(self) -> Any:
        return SimpleNamespace(timestamp=lambda: self.quand)

    def log(self, ligne: str) -> None:
        self.lignes.append(ligne)


class BaseMuette:
    def collection(self, nom: str) -> Any:
        raise RuntimeError("base muette")


class BaseQuiNEcritPas:
    def __init__(self, vraie: Any) -> None:
        self.vraie = vraie

    def collection(self, nom: str) -> Any:
        col = self.vraie.collection(nom)

        def refuse(*a: Any, **k: Any) -> Any:
            raise RuntimeError("écriture refusée")

        return SimpleNamespace(find=col.find, insert=refuse, update=refuse)


@pytest.fixture
def base() -> MemoryDatabase:
    return MemoryDatabase()


def avec(solde: int, achat: Optional[int] = None) -> Dict[str, Any]:
    return {PROFILE_KEY: {"s": solde, **({"x": achat} if achat else {})}}


def du_compte(base: Any, compte: str = COMPTE) -> int:
    return sum(d["s"] for d in base.collection(ACCOUNT_COLLECTION).find() if d["account"] == compte)


def apres(tour: Tour, secondes: int, base: Any = None, lien: Optional[Lien] = None) -> Tour:
    vraie = getattr(base if base is not None else tour.db, "vraie", base if base is not None else tour.db)
    if isinstance(vraie, MemoryDatabase):
        vraie.now = float(tour.quand + secondes)         # l'horloge de la base suit : un verrou de versement expire
    return Tour(base if base is not None else tour.db, tour.profile, tour.quand + secondes, lien or tour.account,
                tour.declare, tour.user.phone)


def garde(tour: Tour) -> int:
    return tour.profile[PROFILE_KEY]["s"]


def test_sans_compte_rien_ne_change(base):
    t = Tour(base, avec(40), lien=Lien(id=None))
    assert t.credits.balance == 40 and t.credits.grant(10, "cadeau", "r1")
    assert garde(t) == 50 and MARQUE not in t.profile[PROFILE_KEY]
    assert not t.credits.shared and t.credits.shared_from is None
    assert not base.collection(ACCOUNT_COLLECTION).find()


def test_avant_24_heures_chaque_messagerie_garde_son_solde(base):
    wa, tg = Tour(base, avec(40)), Tour(base, avec(7), qui="telegram-1")
    assert (wa.credits.balance, tg.credits.balance) == (40, 7)
    assert wa.profile[PROFILE_KEY][MARQUE] == [COMPTE, MAINTENANT]
    wa, tg = apres(wa, SHARE_AFTER_SECONDS - 1), apres(tg, SHARE_AFTER_SECONDS - 1)
    assert (wa.credits.balance, tg.credits.balance) == (40, 7)
    assert not wa.credits.shared and int(wa.credits.shared_from.timestamp()) == MAINTENANT + SHARE_AFTER_SECONDS
    assert not base.collection(ACCOUNT_COLLECTION).find()
    assert "24 heures" in wa.credits.balance_text()


def test_apres_24_heures_un_seul_solde_sur_les_deux(base):
    wa, tg = Tour(base, avec(40)), Tour(base, avec(7), qui="telegram-1")
    wa.credits.balance, tg.credits.balance
    wa = apres(wa, SHARE_AFTER_SECONDS)
    assert wa.credits.balance == 40                      # l'autre n'a encore rien versé
    tg = apres(tg, SHARE_AFTER_SECONDS)
    assert tg.credits.balance == 47 and tg.credits.shared and tg.credits.shared_from is None
    assert apres(wa, 60).credits.balance == 47
    assert garde(wa) == 0 and garde(tg) == 0             # versé : plus rien dans les profils
    assert du_compte(base) == 47 and len(base.collection(ACCOUNT_COLLECTION).find()) == 1
    assert "toutes tes messageries reliées" in tg.credits.balance_text()
    assert "all your linked channels" in tg.credits.balance_text("en")


def test_relire_ne_verse_pas_deux_fois(base):
    wa = Tour(base, avec(40))
    wa.credits.balance
    for n in range(3):
        wa = apres(wa, SHARE_AFTER_SECONDS + n)
        assert wa.credits.balance == 40 and wa.credits.balance == 40
    assert du_compte(base) == 40


def test_payer_ici_se_voit_la_bas_et_un_don_aussi(base):
    wa, tg = Tour(base, avec(40)), Tour(base, avec(0), qui="telegram-1")
    wa.credits.balance, tg.credits.balance
    wa, tg = apres(wa, SHARE_AFTER_SECONDS), apres(tg, SHARE_AFTER_SECONDS)
    wa.credits.charge("lecon"), wa.credits.charge("lecon")          # la première du jour n'est pas offerte ici
    assert wa.credits.balance == 30
    tg = apres(tg, 60)
    assert tg.credits.balance == 30 and tg.credits.grant(100, "cadeau", "p1")
    assert apres(wa, 120).credits.balance == 130 and du_compte(base) == 130


def test_deux_tours_en_meme_temps_ne_s_effacent_pas(base):
    """Chacun a lu 40 ; l'un dépense 5, l'autre 5 : il reste 30, pas 35."""
    wa, tg = Tour(base, avec(40)), Tour(base, avec(0), qui="telegram-1")
    wa.credits.balance, tg.credits.balance
    wa, tg = apres(wa, SHARE_AFTER_SECONDS), apres(tg, SHARE_AFTER_SECONDS)
    assert wa.credits.balance == 40 and tg.credits.balance == 40
    assert wa.credits.charge("lecon").ok and tg.credits.charge("lecon").ok
    assert du_compte(base) == 30


def test_deux_tours_ensemble_au_moment_de_verser_un_seul_verse(base):
    """Un clic et un message joués ensemble lisent tous deux 40 à la messagerie : le compte reçoit 40, pas 80."""
    wa = Tour(base, avec(40))
    wa.credits.balance
    a = apres(wa, SHARE_AFTER_SECONDS)
    b = apres(wa, SHARE_AFTER_SECONDS)
    assert a.credits.balance == 40 and du_compte(base) == 40
    assert b.credits.charge("lecon").ok and du_compte(base) == 35       # son débit seul part au compte
    assert garde(a) == 0 and garde(b) == 40             # b n'a rien retiré à la messagerie : le hub réunit 40 - 40 + 0
    for cle in (AccountBalance.READ, AccountBalance.OWED, AccountBalance.HELD):
        assert cle not in b.profile[PROFILE_KEY]
    suite = Tour(base, {PROFILE_KEY: {**b.profile[PROFILE_KEY], "s": 0}}, b.quand + 5)
    assert suite.credits.balance == 35


def test_un_achat_ailleurs_prolonge_la_validite(base):
    wa, tg = Tour(base, avec(40, MAINTENANT - 300 * 86400)), Tour(base, avec(5, MAINTENANT), qui="telegram-1")
    wa.credits.balance, tg.credits.balance
    apres(tg, SHARE_AFTER_SECONDS).credits.balance
    wa = apres(wa, SHARE_AFTER_SECONDS + 100 * 86400)    # 400 jours après SON achat, 100 après celui de l'autre
    assert wa.credits.balance == 45
    assert int(wa.credits.expires_at.timestamp()) == MAINTENANT + 365 * 86400


def test_base_muette_rien_n_est_perdu(base):
    wa = Tour(base, avec(40))
    wa.credits.balance
    muette = apres(wa, SHARE_AFTER_SECONDS, BaseMuette())
    assert muette.credits.balance == 40 and garde(muette) == 40     # pas versé : toujours à elle
    assert muette.credits.charge("lecon").ok and garde(muette) == 35
    revenue = apres(muette, 60, base)
    assert revenue.credits.balance == 35 and du_compte(base) == 35 and garde(revenue) == 0


def test_ecriture_refusee_l_ecart_attend_dans_le_profil(base):
    wa = Tour(base, avec(40))
    wa.credits.balance
    wa = apres(wa, SHARE_AFTER_SECONDS)
    wa.credits.balance
    panne = apres(wa, 60, BaseQuiNEcritPas(base))
    assert panne.credits.grant(100, "cadeau", "p1")
    assert panne.credits.balance == 140 and du_compte(base) == 40
    assert garde(panne) == 100                           # le don n'est pas perdu : il attend
    assert AccountBalance.READ not in panne.profile[PROFILE_KEY] and AccountBalance.OWED not in panne.profile[PROFILE_KEY]
    ensuite = apres(panne, 61, base)                     # le verrou du premier versement est tombé
    assert ensuite.credits.balance == 140 and du_compte(base) == 140 and garde(ensuite) == 0


def test_compte_illisible_la_marque_fait_foi(base):
    """Un événement sans ``account`` (un appel, un rappel) : le solde versé ne disparaît pas."""
    wa = Tour(base, avec(40))
    wa.credits.balance
    wa = apres(wa, SHARE_AFTER_SECONDS)
    wa.credits.balance
    sans = apres(wa, 60, lien=Lien(available=False))
    assert sans.credits.balance == 40 and sans.credits.charge("lecon").ok
    assert du_compte(base) == 35


def test_quitter_le_compte_on_repart_de_zero_et_le_compte_garde_tout(base):
    wa, tg = Tour(base, avec(40)), Tour(base, avec(7), qui="telegram-1")
    wa.credits.balance, tg.credits.balance
    wa, tg = apres(wa, SHARE_AFTER_SECONDS), apres(tg, SHARE_AFTER_SECONDS)
    wa.credits.balance, tg.credits.balance
    partie = apres(tg, 60, lien=Lien(id=None))
    assert partie.credits.balance == 0 and MARQUE not in partie.profile[PROFILE_KEY]
    assert apres(wa, 120).credits.balance == 47


def test_ce_n_est_pas_moi_avant_24_heures_rien_n_a_bouge(base):
    wa, tg = Tour(base, avec(40)), Tour(base, avec(7), qui="telegram-1")
    wa.credits.balance, tg.credits.balance
    for t in (wa, tg):
        annule = apres(t, HEURE, lien=Lien(available=False))
        annule.credits.account_changed(AccountChange(AccountChangeKind.CANCELLED, Channel.WHATSAPP, COMPTE, "x"))
        t.profile, t.account = annule.profile, Lien(id=None)
    assert apres(wa, 2 * SHARE_AFTER_SECONDS).credits.balance == 40
    assert apres(tg, 2 * SHARE_AFTER_SECONDS).credits.balance == 7
    assert not base.collection(ACCOUNT_COLLECTION).find()


def test_changer_de_compte_les_24_heures_repartent(base):
    wa = Tour(base, avec(40))
    wa.credits.balance
    ailleurs = apres(wa, SHARE_AFTER_SECONDS - 60, lien=Lien(id=AUTRE))
    assert ailleurs.credits.balance == 40
    assert apres(ailleurs, 120).credits.balance == 40 and not base.collection(ACCOUNT_COLLECTION).find()
    assert apres(ailleurs, SHARE_AFTER_SECONDS).credits.balance == 40 and du_compte(base, AUTRE) == 40


def test_l_avis_pose_l_heure_et_se_rejoue_sans_la_bouger(base):
    wa = Tour(base, avec(40), lien=Lien(available=False))
    entre = AccountChange(AccountChangeKind.LINKED, Channel.WHATSAPP, COMPTE, "x")
    wa.credits.account_changed(entre)
    plus_tard = apres(wa, HEURE)
    plus_tard.credits.account_changed(entre)
    assert plus_tard.profile[PROFILE_KEY][MARQUE] == [COMPTE, MAINTENANT]
    assert apres(plus_tard, SHARE_AFTER_SECONDS - HEURE).credits.balance == 40 and du_compte(base) == 40


def test_deux_documents_pour_un_compte_s_ajoutent(base):
    col = base.collection(ACCOUNT_COLLECTION)
    col.insert({"account": COMPTE, "s": 30})
    col.insert({"account": COMPTE, "s": 12})
    wa = Tour(base, {PROFILE_KEY: {"s": 0, MARQUE: [COMPTE, MAINTENANT - SHARE_AFTER_SECONDS]}})
    assert wa.credits.balance == 42 and wa.credits.charge("lecon").ok
    assert du_compte(base) == 37


def test_shared_false_un_solde_par_messagerie_comme_avant(base):
    seul = Credits(prices={"lecon": 5}, shared=False)
    wa = Tour(base, avec(40), declare=seul)
    wa.credits.balance
    wa = apres(wa, 2 * SHARE_AFTER_SECONDS)
    assert wa.credits.balance == 40 and garde(wa) == 40 and not wa.credits.shared
    assert MARQUE not in wa.profile[PROFILE_KEY] and not base.collection(ACCOUNT_COLLECTION).find()
    with pytest.raises(CreditsError):
        Credits(prices={"lecon": 5}, shared="oui")


def test_un_bot_qui_tient_son_propre_solde(base):
    """``AccountBalance`` seul, sur un dict du bot : sa collection, son délai."""
    partage = AccountBalance("mes_soldes", after=60)
    t = Tour(base)
    c = {"s": 12}
    assert partage.follow(t, c, MAINTENANT) and not partage.gather(t, c, MAINTENANT)
    assert partage.shared_from(c, MAINTENANT) == MAINTENANT + 60 and partage.account_of(c, MAINTENANT) is None
    assert partage.gather(t, c, MAINTENANT + 60) and c["s"] == 12
    c["s"] -= 2
    assert partage.settle(t, c) == 0
    assert AccountBalance.stored(c) == {"s": 10, MARQUE: [COMPTE, MAINTENANT]}
    assert [d["s"] for d in base.collection("mes_soldes").find()] == [10]
    with pytest.raises(CreditsError):
        AccountBalance("")


# ── Par un bot entier ───────────────────────────────────────────────────────────────────────────────────

def _bot() -> Bot:
    bot = Bot("essai_solde_commun", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
    bot.link_accounts()
    bot.credits(DECLARE)

    @bot.on_message
    def answer(message: Any, ctx: Context) -> Reply:
        if message.text == "lecon":
            ctx.credits.charge("lecon")
        return Reply.text(ctx.credits.balance_text())

    @bot.on_account_change
    def changed(change: AccountChange, ctx: Context) -> None:
        ctx.credits.account_changed(change)

    return bot


def test_un_bot_relie_son_solde_passe_d_une_messagerie_a_l_autre():
    bot = _bot()
    lie = {"id": COMPTE, "linked": True, "channels": ["whatsapp", "telegram"]}
    entre = bot.test_account_change(AccountChangeKind.LINKED, channel=Channel.WHATSAPP, account_id=COMPTE,
                                    profile=avec(40), now=MAINTENANT)
    assert entre.profile[PROFILE_KEY][MARQUE] == [COMPTE, MAINTENANT]
    tot = bot.test_message("solde", profile=entre.profile, now=MAINTENANT + HEURE, account=lie)
    assert "40 crédits" in tot.reply.texts[0] and "24 heures" in tot.reply.texts[0]
    wa = bot.test_message("lecon", profile=tot.profile, now=MAINTENANT + SHARE_AFTER_SECONDS, account=lie)
    assert "35 crédits" in wa.reply.texts[0] and "messageries reliées" in wa.reply.texts[0]
    tg = bot.test_message("solde", profile={PROFILE_KEY: {"s": 0, MARQUE: [COMPTE, MAINTENANT]}},
                          now=MAINTENANT + SHARE_AFTER_SECONDS, sender="telegram-17841400000001",
                          channel=Channel.TELEGRAM, account=lie)
    assert "35 crédits" in tg.reply.texts[0]
    assert [d["s"] for d in bot.test_db.collection(ACCOUNT_COLLECTION).find()] == [35]


def test_la_version_et_le_journal_le_disent():
    import pathlib

    import technas
    racine = pathlib.Path(__file__).resolve().parent.parent
    haut = (racine / "CHANGELOG.md").read_text(encoding="utf-8").split("## ", 2)[1]
    assert technas.__version__ == "0.91.0" and haut.startswith("0.91.0\n")
    for dit in ("bot.link_accounts()", "ctx.credits.shared", "shared_from", "account_changed", "Credits(shared=False)",
                "AccountBalance", "credits_accounts", "24 hours"):
        assert dit in haut, dit
    agents = (racine / "AGENTS.md").read_text(encoding="utf-8")
    assert "Un seul solde pour les messageries reliées" in agents and "—" not in haut
