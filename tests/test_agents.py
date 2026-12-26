"""AGENTS.md et llms.txt suivent le code : ce sont les fichiers que lisent les agents de code des clients
(Jonas, 13/12/2026 : « les gens développent avec des agents »). Une méthode publique ajoutée au SDK et
oubliée dans AGENTS.md échoue ici, comme un exemple Python qui ne compile plus."""

import inspect
import re
from pathlib import Path

import pytest

import technas
from technas import Model, Technas, Voice

RACINE = Path(__file__).resolve().parent.parent
AGENTS = (RACINE / "AGENTS.md").read_text(encoding="utf-8")
LLMS = (RACINE / "llms.txt").read_text(encoding="utf-8")
PRODUITS = sorted(n for n, v in vars(Technas).items() if isinstance(v, property))
#: Appels d'entretien, sans intérêt pour un agent.
HORS_SUJET = {"close"}


def _appels(objet, prefixe, profondeur=0):
    """Chaque méthode publique, par son chemin : ``t.whatsapp.flows.put``."""
    for nom in sorted(n for n in dir(objet) if not n.startswith("_") and n not in HORS_SUJET):
        valeur = getattr(objet, nom)
        if inspect.ismethod(valeur):
            yield f"{prefixe}.{nom}"
        elif profondeur < 1 and type(valeur).__module__.startswith("technas") and not isinstance(valeur, (str, bytes)):
            yield from _appels(valeur, f"{prefixe}.{nom}", profondeur + 1)


def _appels_du_sdk():
    t = Technas("tps_test_pk_x.whsec_y")
    # `t.pay.client` est le client complet du paquet mince : son README le documente, pas ce fichier.
    return [a for p in PRODUITS for a in _appels(getattr(t, p), f"t.{p}") if not a.startswith("t.pay.client.")]


def test_la_garde_voit_les_six_produits_et_leurs_appels():
    assert PRODUITS == ["accounts", "functions", "identity", "images", "llm", "pay", "phone", "social", "speech", "whatsapp"]
    appels = _appels_du_sdk()
    assert {"t.whatsapp.flows.put", "t.functions.deploy", "t.functions.secrets.put", "t.llm.chat", "t.speech.synthesize", "t.pay.payments.create",
            "t.accounts.users.resolve"} <= set(appels) and len(appels) > 30


def test_chaque_appel_public_est_nomme_dans_agents_md():
    def nomme(appel):
        # « t.accounts.users.resolve(...) », ou la forme courte d'une liste : « users.get », « flows.remove ».
        return appel in AGENTS or f"`{appel.split('.', 2)[2]}" in AGENTS
    assert [a for a in _appels_du_sdk() if not nomme(a)] == []


@pytest.mark.parametrize("texte", [AGENTS, LLMS], ids=["AGENTS.md", "llms.txt"])
def test_chaque_produit_et_chaque_constante_y_sont(texte):
    assert [p for p in PRODUITS if f"t.{p}." not in texte] == []
    assert [m.name for m in Model if f"Model.{m.name}" not in texte] == []
    assert "Voice.ALBA" in texte
    assert f"technas-python@v{technas.__version__}" in texte


def test_toutes_les_voix_sont_dans_agents_md():
    assert [v.name for v in Voice if f"Voice.{v.name}" not in AGENTS] == []


def test_les_exemples_python_compilent():
    blocs = re.findall(r"```python\n(.*?)```", AGENTS, flags=re.S)
    assert len(blocs) >= 4
    for bloc in blocs:
        compile(bloc, "AGENTS.md", "exec")


def test_les_sept_recettes_et_ce_qui_manque():
    i = AGENTS.index("## Recettes : partir du besoin")
    recettes = AGENTS[i:AGENTS.index("\n## ", i + 1)]
    lignes = [l for l in recettes.splitlines() if re.match(r"\| [1-7] \|", l)]
    assert len(lignes) == 7
    assert "pas dans le SDK" in lignes[6] and "Automatiser un process d'entreprise" in recettes
    for l in lignes:  # chaque recette dit ce qui marche en test et ce qui demande Technas
        assert len([c for c in l.split("|") if c.strip()]) == 5, l
    assert "Recettes" in LLMS and "pas dans le SDK" in LLMS
