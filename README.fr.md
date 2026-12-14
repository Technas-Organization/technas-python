# Technas pour Python

Les paiements, les comptes de vos utilisateurs, les parcours WhatsApp, le code de votre bot hébergé pour vous, l'IA et la voix derrière
**un seul client et un seul secret**. [Read in English](README.md). Ce qu'on construit avec :
[technas.fr/sdk](https://technas.fr/sdk).

```python
from technas import Technas, Model, Voice

t = Technas()                                    # lit TECHNAS_SECRET

payment = t.pay.payments.create(
    amount=5000, reference="commande-42",
    customer={"email": "awa@exemple.com", "name": "Awa Mensah"},
    return_url="https://boutique.exemple/merci",
)
print(payment.checkout_url)

user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
check = t.accounts.tokens.verify(jeton_d_acces)

t.whatsapp.flows.put(t.whatsapp.lines.list().lines[0].phone_number_id, parcours)   # la conversation que joue un numéro WhatsApp

t.functions.deploy("./suivi_commande")           # votre propre code derrière le bot, hébergé par Technas (pilote)

reponse = t.llm.chat(model=Model.FAST, messages=[{"role": "user", "content": "Bonjour"}])
entendu = t.speech.transcribe(open("note.ogg", "rb"))                        # de la voix au texte
dit = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)         # du texte à la voix
```

## Choisir son paquet

Comme une boîte à outils livrée en plusieurs variantes, Technas se prend à la carte. Le même
code, plusieurs découpes :

| Vous voulez | Installer | Importer |
|---|---|---|
| Tout | `technas` (ce paquet) | `from technas import Technas` |
| Les paiements seuls | [`technas-pay`](https://github.com/Technas-Organization/technas-pay-python) | `from technas_pay import TechnasPay` |
| Les comptes seuls | [`technas-accounts`](https://github.com/Technas-Organization/technas-accounts-python) | `from technas_accounts import TechnasAccounts` |

Le paquet complet dépend des paquets minces, jamais l'inverse : un paquet mince ne tire rien d'un
autre produit. Dans `technas`, un produit n'est importé qu'au moment où vous y touchez
(`t.accounts` seul ne charge jamais le code des paiements).

## Installer

```bash
pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.5.0"
```

Python 3.9 ou plus. Votre secret vient de la [console](https://console.technas.fr)
(**Développeurs › Clés**) : `tps_test_…` pour le bac à sable (aucun argent réel, utilisateurs du
bac à sable), `tps_live_…` pour la production. Posez-le dans `TECHNAS_SECRET`.

## Ce qu'il y a dedans

| | |
|---|---|
| `t.pay.payments` | `create`, `get`, `get_by_reference`, `cancel`, `refund`, `list` |
| `t.pay.refunds` / `t.pay.balance` | `get` / `get`, `top_up` |
| `t.pay.webhooks` | `verify`, `handle` (webhooks signés) |
| `t.pay.client` | Tout le client mince `technas-pay`, pour le reste (numéro de reversement, compte carte, règles de devise, routes toutes faites pour l'app…) |
| `t.accounts.users` | `resolve`, `get`, `list`, `set_roles`, `disable`, `enable`, `revoke_sessions` |
| `t.accounts.roles` / `t.accounts.tokens` | `list`, `declare` / `verify` |
| `t.accounts.config()` | Ce que votre app branche pour connecter ses utilisateurs |
| `t.whatsapp.lines` / `t.whatsapp.flows` | `list` / `validate`, `get`, `put`, `remove` (la conversation que joue chaque numéro WhatsApp) |
| `t.whatsapp.connectors` / `t.whatsapp.salon_bot` | `catalog`, `list`, `put`, `remove` (ce que l'étape IA peut lire ailleurs) / un bot de salon tout prêt |
| `t.functions` | `deploy`, `list`, `get`, `rollback`, `remove`, `logs`, `invoke`, `secrets.put` (le code de votre bot WhatsApp, hébergé par Technas ; aussi la commande `technas`) |
| `t.llm` | `chat`, `stream`, `models`, `catalog`, `balance` (l'IA de Technas, payée en crédits IA) |
| `t.speech` | `transcribe`, `synthesize`, `voices`, `realtime`, `realtime_endpoint` (de la voix au texte, du texte à la voix, voix à voix) |
| `Model` / `Voice` | Les noms des modèles et des voix, en constantes |

Chaque produit garde sa documentation : [paiements](https://github.com/Technas-Organization/technas-pay-python#readme),
[comptes](https://github.com/Technas-Organization/technas-accounts-python/blob/main/README.fr.md). La
référence complète de l'API est dans la console (**Développeurs › Référence**).

## WhatsApp : la conversation que joue votre numéro

Un parcours est du JSON simple (clés en français, le même document que la console modifie) :
des étapes, les `actions` que chacune envoie, et où mène une réponse (`suite` ; `"*"` = n'importe
quel texte). Celui-ci accueille avec un menu, donne les horaires, et laisse l'IA répondre aux
questions libres (`{"type": "ia"}`, à partir des informations réglées dans la console ; quand
elle ne sait pas, une personne prend le relais). Écrire `menu` ramène au début, de n'importe où.

```python
from technas import Technas
from technas.whatsapp import Flow, WhatsAppError

t = Technas()                                    # lit TECHNAS_SECRET

accueil: Flow = {
    "depart": "accueil",
    "mots": {"menu": "accueil"},
    "etapes": {
        "accueil": {
            "actions": [{"type": "choix", "texte": "Bonjour {prenom} ! Que voulez-vous ?",
                         "choix": [{"id": "horaires", "titre": "Nos horaires"},
                                   {"id": "question", "titre": "Une autre question"}]}],
            "suite": {"horaires": "horaires", "question": "poser", "*": "reponse_ia"},
        },
        "horaires": {"actions": [{"type": "texte", "texte": "Lun-sam, 8 h - 19 h."}], "puis": "accueil"},
        "poser": {"actions": [{"type": "texte", "texte": "Posez votre question."}], "suite": {"*": "reponse_ia"}},
        "reponse_ia": {"actions": [{"type": "ia"}], "suite": {"*": "reponse_ia"}},
    },
}

bilan = t.whatsapp.flows.validate(accueil)       # ne range rien
if not bilan.valid:
    raise SystemExit("\n".join(bilan.defects))

numeros = t.whatsapp.lines.list()
pilote = next(n for n in numeros.lines if n.pilot)   # mode test : le numéro pilote de Technas
try:
    t.whatsapp.flows.put(pilote.phone_number_id, accueil, not_understood="Tapez menu pour revenir au début.")
except WhatsAppError as e:
    print(e.code, e.defects)                     # invalid_flow : ce qu'il faut corriger
print(f"Sur WhatsApp, écrivez  test {numeros.pilot_join_code}  au {pilote.display_number}, puis  menu")
```

- **L'essayer sur le numéro pilote.** Avec un secret `tps_test_`, `lines.list()` renvoie aussi
  le numéro pilote partagé de Technas (`pilot=True`). Chaque app y range son propre parcours :
  depuis votre téléphone, écrivez `test <pilot_join_code>` à ce numéro et, pendant 24 heures, il
  joue VOTRE parcours.
- **Actions** : `texte`, `choix`, `media`, `lien`, `paiement`, `humain` et `ia`
  (`{"type": "ia", "consigne": "Réponds en deux phrases."}`, `consigne` facultative, 500 signes
  au plus). Une `ia` ne va que dans une étape qui attend un texte libre, jamais celle de départ.
  IA éteinte ou sans crédits : le message de renvoi part, jamais de silence. `modele` (un modèle
  de message WhatsApp facturé par Meta) est refusé aux clés d'API.
- **Connecteurs** : ils donnent à une action `ia` de quoi lire des données à jour.
  `t.whatsapp.connectors.catalog()` les liste ;
  `t.whatsapp.connectors.put(phone_number_id, "beautygo", {"cle": "bgo_pk_…"})` en relie un à un
  numéro (vérifié sur-le-champ ; un champ secret ne revient jamais de
  `t.whatsapp.connectors.list(phone_number_id)`) ; `t.whatsapp.connectors.remove(phone_number_id, name)`
  le débranche. L'action nomme ce dont elle se sert : `{"type": "ia", "connecteurs": ["beautygo"]}`,
  et `t.whatsapp.flows.validate(flow, phone_number_id)` refuse un connecteur inconnu ou non relié
  à ce numéro.
- **Bot de salon tout prêt** : avec la clé publique d'un site relié BeautyGo,
  `parcours = t.whatsapp.salon_bot(phone_number_id, beautygo_key, salon_name="Studio Azur")` relie
  le connecteur `beautygo` et rend un parcours complet (accueil, soins et prix, créneaux libres,
  lien de réservation, renvoi à l'équipe). Il ne range rien : modifiez-le, puis `flows.put`. Le bot
  lit les vrais soins, prix et créneaux, puis envoie un bouton qui ouvre la réservation dans
  BeautyGo ; il ne réserve jamais lui-même. `from technas.whatsapp import salon_flow` rend le même
  parcours sans aucun appel.
- **Erreurs** : `WhatsAppError` (`code`, `message`, `status`, `retryable`) : `not_found` (numéro
  hors de votre app, ou rien de rangé pour `remove`), `line_taken`, `too_large` (plus de 192 Ko),
  `invalid_flow` et `invalid_connector` (lisez `defects`), `invalid_request` (lisez `errors`), `rate_limited`,
  `unavailable`. Un `phone_number_id` qui n'a pas 5 à 30 chiffres lève `not_found` avant tout appel.

## Héberger le code de votre bot

> **Pilote.** Les fonctions hébergées s'ouvrent sur demande : demandez à Technas d'ajouter votre
> compte. D'ici là chaque appel répond `unavailable`, ce qui veut dire que votre compte n'est pas
> encore dans le pilote.

Un parcours est une donnée. Quand le bot a besoin de VOTRE logique (retrouver une commande,
calculer un devis, appeler votre propre API), écrivez une fonction : Technas l'héberge et la joue à
chaque message. Aucun serveur à tenir, aucun webhook à recevoir. Du dossier vide au bot qui répond :

```bash
export TECHNAS_SECRET=tps_test_…                       # le même secret que le reste du SDK
technas init suivi_commande --runtime python           # technas.json et bot.py ; ne remplace jamais un fichier
technas deploy suivi_commande                          # zippe le dossier, met la version 1 en service
technas secrets set suivi_commande CLE_API < cle.txt   # la valeur arrive sur l'entrée standard, jamais en argument
technas invoke suivi_commande --message "42"           # la joue une fois, comme WhatsApp : la réponse et le journal
```

`pip install` pose la commande `technas` dans votre PATH (`python -m technas` marche aussi). Elle ne demande rien de plus que le paquet. `--runtime node` marche tout autant : la commande dépose l'un comme l'autre.

Posez ensuite l'action dans un parcours, dans une étape qui attend un texte libre (`from technas.whatsapp import reply_with_function, ai_with_functions`) :

```python
from technas import Technas
from technas.whatsapp import reply_with_function

t = Technas()
flow = {
    "depart": "accueil",
    "etapes": {
        "accueil": {"actions": [{"type": "texte", "texte": "Bonjour ! Quel est votre numéro de commande ?"}],
                    "suite": {"*": "suivi"}},
        "suivi": {"actions": [reply_with_function("suivi_commande")], "suite": {"*": "suivi"}},
    },
}
lines = t.whatsapp.lines.list()
pilot = next(n for n in lines.lines if n.pilot)          # en test : le numéro pilote partagé
t.whatsapp.flows.put(pilot.phone_number_id, flow)
```

Suivez-la, et revenez en arrière quand une version se comporte mal :

```bash
technas logs suivi_commande -n 20   # les derniers passages : issue, durée, ce que ctx.log a écrit
technas versions suivi_commande
technas rollback suivi_commande     # la version précédente (ou : rollback suivi_commande 2)
```

### Ce que vous écrivez

Un dossier avec `technas.json` (le manifeste, aux clés françaises comme les parcours) et votre code :

```json
{ "nom": "suivi_commande", "runtime": "python", "entree": "bot.py",
  "evenements": ["whatsapp.message", "connector.tool"],
  "outils": [{ "nom": "etat_commande", "description": "Donne l'état d'une commande à partir de son numéro.",
               "parametres": { "type": "object", "properties": { "numero": { "type": "string" } }, "required": ["numero"] } }],
  "delai_s": 3, "memoire_mo": 128, "reseau": ["api.example.com"],
  "repli": "Un instant, je reviens vers vous." }
```

`nom` (une minuscule, puis 1 à 31 minuscules, chiffres ou tirets bas), `runtime` (`python` ou
`node`) et `entree` sont obligatoires. Le reste a des valeurs par défaut : `evenements`
`["whatsapp.message"]`, `outils` `[]`, `delai_s` 3, `memoire_mo` 128, `reseau` `[]`.

Le fichier d'entrée exporte `handle(event, ctx)` :

```python
# bot.py
def handle(event, ctx):
    if event["type"] == "whatsapp.message":
        ctx.log("message", event["text"])
        return {"actions": [{"type": "texte", "texte": f"Commande {event['text']} : en préparation."}]}
    if event["type"] == "connector.tool" and event["outil"] == "etat_commande":
        return {"contenu": {"numero": event["arguments"]["numero"], "etat": "en préparation"}}
    return {"actions": [{"type": "humain"}]}
```

`ctx.secrets` est ce que `secrets set` a rangé, `ctx.log(...)` ce que `logs` montre ; `ctx.deadline`,
`ctx.function` et `ctx.version` y sont aussi.

| Votre code reçoit | Quand | Il rend |
|---|---|---|
| `{"type": "whatsapp.message", "text": "…", "from": "22890000000", "name": "Awa"}` | une personne écrit dans une étape dont l'action est `{"type": "ia", "fonction": "suivi_commande"}` | `{"actions": […]}` : 1 à 5 actions parmi `{"type": "texte", "texte"}`, `{"type": "lien", "texte", "bouton", "url"}` (2 liens au plus, un bouton de 20 signes au plus, `https://` seulement) et `{"type": "humain", "texte"}` (passe la main à votre équipe) |
| `{"type": "connector.tool", "outil": "etat_commande", "arguments": {…}, "from": "…"}` | l'IA d'une étape dont l'action est `{"type": "ia", "fonctions": ["suivi_commande"]}` appelle un de vos `outils` | `{"contenu": …, "liens": […]}` : `contenu` est un texte ou un objet que l'IA lit ; `liens` (facultatif) est une liste de `{"texte", "bouton", "url"}` envoyés en boutons |

### Deux façons de s'en servir dans un parcours

- **Votre code répond** : `reply_with_function("suivi_commande")` rend `{"type": "ia", "fonction": "suivi_commande"}`. Aucun
  modèle n'est appelé, aucun crédit IA n'est dépensé.
- **L'IA répond et appelle vos outils** : `ai_with_functions("suivi_commande")` rend `{"type": "ia", "fonctions": ["suivi_commande"]}`.
  Le modèle voit chacun de vos `outils` sous le nom `fn__<outil>` (ici `fn__etat_commande`).

### Le repli : jamais de silence

Si le code plante, traîne ou rend autre chose que le tableau ci-dessus, la personne reçoit le
`repli` du manifeste, et le passage paraît dans `logs` avec son issue (`crash`, `timeout`, `memory`,
`invalid_response`). Le bot ne reste pas muet.

### Limites (v1)

- L'archive : 1 Mo et 200 fichiers au plus, vérifiés avant tout envoi. Laissés de côté : `.git`,
  `__pycache__`, `.venv`, `venv`, `.env*`, `*.pyc`, `.DS_Store` et les liens. `node_modules` est
  **inclus** s'il existe : les dépendances partent avec le code.
- 5 fonctions par compte, 10 versions gardées par fonction, 20 secrets de 4 Ko chacun.
- Un passage : 6 secondes au plus (`delai_s`, 3 par défaut), 128 Mo, une réponse de 64 Ko au plus.
- Depuis le code : texte, lien et passage à l'équipe. Pas encore de choix, de média ni de paiement :
  gardez-les dans le parcours.
- Le réseau sortant est ouvert, déclarez vos hôtes dans `reseau`
  (*outbound network is open, declare your hosts in `reseau`*).

### Depuis le code, et depuis le terminal

`t.functions` fait ce que fait la commande.

```python
from technas import Technas
from technas.functions import FunctionsError, message_event

t = Technas()
try:
    fn = t.functions.deploy("./suivi_commande")          # Function: name, version, events, tools, versions, secrets…
except FunctionsError as e:
    raise SystemExit("\n".join([e.code, *e.defects]))    # invalid_function: quoi corriger, une phrase par défaut
t.functions.secrets.put(fn.name, {"CLE_API": "…", "ANCIENNE": None})   # None retire ; seuls les noms reviennent
run = t.functions.invoke(fn.name, message_event("42"))   # Invocation: ok, outcome, ms, response, logs
for log in t.functions.logs(fn.name, limit=20):          # Log: at, version, event, outcome, ms, lines
    print(log.outcome, log.ms, log.lines)
t.functions.rollback(fn.name)                            # ou rollback(fn.name, 2)
t.functions.list(); t.functions.get(fn.name); t.functions.remove(fn.name)
```

| Commande | Ce qu'elle fait |
|---|---|
| `technas init [dossier] --runtime python\|node` | Crée `technas.json` et un bot d'exemple qui répond aux deux événements. Ne remplace jamais un fichier. `--name` fixe le nom (par défaut : celui du dossier) |
| `technas deploy [dossier]` | Vérifie le manifeste et les limites, zippe le dossier, met une nouvelle version en service |
| `technas list` | Vos fonctions |
| `technas versions <nom>` | Les versions gardées, et celle en service |
| `technas rollback <nom> [version]` | Retour à la version précédente, ou à celle que vous nommez |
| `technas secrets set <nom> <CLE>` | Pose un secret. La valeur est lue sur l'entrée standard, ou demandée sans écho au terminal. **Jamais en argument** |
| `technas secrets unset <nom> <CLE>` / `technas secrets list <nom>` | Retire un secret / liste les noms (les valeurs ne ressortent jamais) |
| `technas logs <nom> [-n 20]` | Les derniers passages : issue, durée, ce que `ctx.log` a écrit |
| `technas invoke <nom> '<json>'` / `technas invoke <nom> --message "42"` | Joue la fonction une fois avec cet événement (ou un `whatsapp.message` portant ce texte). N'envoie rien à personne |
| `technas remove <nom>` | Supprime la fonction, ses versions et ses secrets |

Chaque commande accepte `--json` (ce que l'API a rendu, pour un programme) et sort avec 0 quand
tout s'est bien passé, 1 sur une erreur, 2 sur une ligne de commande fausse. Une erreur écrit
`error: <code>: <message>`, puis un défaut par ligne. Ni votre secret Technas ni la valeur d'un
secret de fonction ne sont jamais affichés.

Les erreurs sont des `FunctionsError` (`from technas.functions import FunctionsError`) : `invalid_function` (lisez `defects` ; levée
avant tout appel quand c'est le dossier qui est faux), `not_found`, `unavailable` (votre compte
n'est pas encore dans le pilote), `invalid_request`, `rate_limited`.

## IA : réponses, voix et voix à voix

`t.llm` et `t.speech` appellent l'IA de Technas avec le même secret. Aucune clé de fournisseur, rien
à configurer. Vous payez en crédits IA prépayés (un solde par app et par mode, commun avec l'IA des
parcours WhatsApp) : pour 1 000 jetons de texte, par minute d'audio écoutée, pour 1 000 caractères
dits, pour 1 000 jetons d'un tour de voix à voix. Solde trop bas : `AIError` `insufficient_credits`,
rien n'est appelé ni débité.

```python
from technas import Technas, Model, Voice
t = Technas()

reponse = t.llm.chat(messages=[{"role": "user", "content": "Bonjour"}])   # sans modèle : Model.FAST
for morceau in t.llm.stream(model=Model.BALANCED, messages=[{"role": "user", "content": "Bonjour"}]):
    print(morceau.content, end="")          # le dernier morceau porte usage et credits_charged

entendu = t.speech.transcribe(open("note.ogg", "rb"), language="fr")    # 25 Mo et 10 minutes au plus
dit = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)    # sans voix : Voice.ALBA
```

Les modèles et les voix portent des noms Technas, en constantes. Vous n'écrivez jamais l'identifiant
d'un fournisseur : Technas résout le nom, et le modèle derrière peut changer sans toucher à votre code.

| Constante | Nom | Pour |
|---|---|---|
| `Model.FAST` (défaut) | `technas-fast` | réponses courtes, tri, extraction |
| `Model.BALANCED` | `technas-balanced` | rédaction, résumés, conversations qui demandent du jugement |
| `Model.EXPERT` | `technas-expert` | raisonnement difficile, travail long et soigné |

Voix : `Voice.ALBA` (défaut), `Voice.ELIOTT`, `Voice.FLORE`, `Voice.NINA`, `Voice.OSCAR`, `Voice.SOPHIE` ;
elles valent aussi pour la `voice` d'une session de voix à voix. Le prix en crédits est attaché au nom,
pas au modèle derrière : `t.llm.catalog()` le donne, pour 1 000 jetons lus et pour 1 000 jetons écrits.
La chaîne simple (`model="technas-fast"`) marche aussi.

Le voix à voix (appels en direct) parle les événements OpenAI Realtime, tels quels
(`pip install "technas[realtime]"`) : `with t.speech.realtime() as session: …`. Un outil qui parle
déjà OpenAI Realtime (LiveKit, Pipecat…) se branche avec `t.speech.realtime_endpoint()`
(`base_url` et `api_key`). Côté serveur seulement.

## Tests

```bash
pip install -e ".[test]" && pytest
```

Licence MIT.
