# Technas pour Python

Les paiements, les comptes de vos utilisateurs, les parcours WhatsApp, l'IA et la voix derrière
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
pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.3.0"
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
| `t.llm` | `chat`, `stream`, `models`, `catalog`, `balance` (l'IA de Technas, payée en crédits IA) |
| `t.speech` | `transcribe`, `synthesize`, `voices`, `realtime`, `realtime_endpoint` (de la voix au texte, du texte à la voix, voix à voix) |
| `t.whatsapp.calls` | `get`, `put`, `remove`, `keys_pressed` (la voix qui décroche les appels WhatsApp d'un numéro, et son pavé numérique) |
| `Model` / `Voice` / `Key` | Les noms des modèles, des voix et des douze touches d'un pavé, en constantes |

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
- **Erreurs** : `WhatsAppError` (`code`, `message`, `status`, `retryable`) : `not_found` (numéro
  hors de votre app, ou rien de rangé pour `remove`), `line_taken`, `too_large` (plus de 192 Ko),
  `invalid_flow` (lisez `defects`), `invalid_request` (lisez `errors`), `rate_limited`,
  `unavailable`. Un `phone_number_id` qui n'a pas 5 à 30 chiffres lève `not_found` avant tout appel.

## Appels WhatsApp : la voix qui décroche, et le pavé numérique

Un numéro peut répondre à ses appels WhatsApp par une voix. Vous lui donnez sa consigne, sa
première phrase et une `Voice`. Pendant l'appel, l'appelant peut ouvrir le pavé numérique de son
téléphone : `keypad` dit ce que deviennent les touches, un choix parmi trois.

```python
from technas import Technas, Key, Voice
from technas.whatsapp import Keypad

t = Technas()
t.whatsapp.calls.put(
    "1234567890",
    instructions="Tu réponds pour le Salon Awa. Touche 1 : les horaires (lun-sam, 8 h - 19 h). Touche 2 : l'adresse.",
    greeting="Salon Awa, bonjour !",
    voice=Voice.NINA,
    keypad=Keypad.to_voice(accept=[Key.ONE, Key.TWO]),
)
```

| Choix | La voix | Votre serveur |
|---|---|---|
| `Keypad.to_voice()` | apprend chaque touche et y répond, selon `instructions` | ne reçoit rien |
| `Keypad.to_voice_and_app(url)` | apprend les touches, avec ce que votre serveur a répondu | reçoit les touches |
| `Keypad.to_app(url)` | ne voit jamais les touches : le choix pour un code | reçoit les touches |

`accept` ne garde que certaines touches (`Key.ZERO` à `Key.NINE`, `Key.STAR`, `Key.HASH` ; les
douze par défaut). Sans `keypad`, les touches sont ignorées. Des touches composées d'un trait (un
code, puis `#`) arrivent ensemble.

Votre serveur reçoit les touches par un POST signé sur `url` (HTTPS). Lisez-le avec le corps BRUT :

```python
@app.post("/technas/keys")
async def touches(request):
    try:
        evenement = t.whatsapp.calls.keys_pressed(await request.body(), request.headers.get("X-Technas-Signature"))
    except WhatsAppError:
        return JSONResponse({}, status_code=400)
    commande = trouver_la_commande(evenement.digits)   # « 42# » : ne le journalisez jamais, ce peut être un code
    return JSONResponse(KeysPressed.reply(f"La commande {commande.numero} est prête." if commande else "Aucune commande sous ce numéro."))
```

`reply(note)` est ce que la voix doit savoir de ces touches (ignoré avec `Keypad.to_app`).
`calls.get(numero)` relit le réglage, `calls.remove(numero)` arrête de décrocher. Les appels
s'ouvrent numéro par numéro, par Technas : d'ici là le serveur répond `calls_not_available`.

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
