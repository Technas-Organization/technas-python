# technas (Python) : règles pour un agent de code

Consignes pour un assistant de code. Appliquez-les dans l'application de l'utilisateur, pas dans ce dépôt. Le README détaille chaque produit ; les docstrings et les types (`src/technas/*.py`) commentent chaque fonction.

Un seul client, un seul secret, dix produits : les paiements (`t.pay`), les comptes des utilisateurs (`t.accounts`), les parcours WhatsApp (`t.whatsapp`), le code du bot hébergé par Technas (`t.functions`), l'IA de Technas (`t.llm`), la voix (`t.speech`), les images (`t.images`), la vérification d'identité (`t.identity`), les comptes sociaux (`t.social`) et les numéros de téléphone où le bot décroche (`t.phone`). Vous partez d'un besoin ? Allez aux [recettes](#recettes--partir-du-besoin).

## Avant de commencer

1. Python 3.9+, **côté serveur seulement** (Django, FastAPI, Flask, un script). Jamais dans une app mobile ni dans du code envoyé au navigateur : le secret y serait lisible.
2. `TECHNAS_SECRET` doit exister dans l'environnement serveur ou dans `.env`, et commencer par `tps_test_`. Sur la machine du développeur, `technas login <code>` le remplace (la clé est rangée dans `~/.technas/credentials.json`, lue quand `TECHNAS_SECRET` est absent). S'il manque, demandez à l'utilisateur de lancer lui-même la ligne `technas login …` affichée dans la Console. **N'en inventez pas, ne l'affichez pas, ne le loggez pas, ne le commitez pas.** Vérifiez que `.env` est ignoré par git.
3. Installez : `pip install technas` (depuis PyPI ; ajoutez l'extra `[realtime]` pour le voix à voix). Pour la commande seule : `brew install technas-organization/tap/technas` ou `pipx install technas`. Une étiquette précise, sans PyPI : `pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.102.0"`.

```python
# technas_client.py
from technas import Technas

t = Technas()   # lit TECHNAS_SECRET
```

## Quel produit pour quoi

| Besoin | Appel | Règles détaillées |
|---|---|---|
| Faire payer, rembourser, recevoir les webhooks | `t.pay.payments.create(...)`, `t.pay.webhooks.handle(...)` | README de [`technas-pay-python`](https://github.com/Technas-Organization/technas-pay-python#readme) |
| Suivre, annuler, rembourser un paiement ; lire le solde | `t.pay.payments.get(id)`, `payments.get_by_reference(ref)`, `payments.list()`, `payments.cancel(id)`, `payments.refund(id)`, `t.pay.refunds.get(id)`, `t.pay.webhooks.verify(...)`, `t.pay.balance.get()`, `balance.top_up(...)` | même README |
| Retrouver ou créer le compte d'un utilisateur, vérifier un jeton | `t.accounts.users.resolve(...)`, `t.accounts.tokens.verify(token)` | README de [`technas-accounts-python`](https://github.com/Technas-Organization/technas-accounts-python#readme) |
| Gérer les comptes et les rôles | `t.accounts.users.list()`, `users.get`, `users.disable`, `users.enable`, `users.revoke_sessions`, `users.set_roles`, `t.accounts.roles.declare([...])`, `roles.list()`, `t.accounts.config()` | même README |
| Lister les numéros WhatsApp de l'app | `t.whatsapp.lines.list()` | ci-dessous |
| Vérifier un parcours sans rien enregistrer | `t.whatsapp.flows.validate(flow)` | ci-dessous |
| Mettre un parcours sur un numéro (remplace l'ancien) | `t.whatsapp.flows.put(phone_number_id, flow, not_understood=...)` | ci-dessous |
| Lire ou retirer le parcours d'un numéro | `t.whatsapp.flows.get(phone_number_id)`, `t.whatsapp.flows.remove(phone_number_id)` | ci-dessous |
| Lister les vrais numéros de téléphone où le bot décroche | `t.phone.numbers.list()` (`.numbers` : `.number`, `.mode` valant `NumberMode.SHARED` ou `NumberMode.OWN`), ou la commande `technas phone` | README, « Appels au téléphone » |
| Savoir si un message libre peut encore partir vers une personne (24 h) | `t.whatsapp.reply_window(number)` | [Savoir ce qu'est devenu un message](#savoir-ce-quest-devenu-un-message--track-botonstatus) |
| Brancher le bot sur un service (agenda, catalogue) | `t.whatsapp.connectors.catalog()`, `t.whatsapp.connectors.list(phone_number_id)`, `t.whatsapp.connectors.put(phone_number_id, name, config)`, `t.whatsapp.connectors.remove(phone_number_id, name)` | [Connecteurs](#whatsapp--connecteurs) |
| Un bot de salon prêt à l'emploi (soins, prix, créneaux, lien de réservation) | `t.whatsapp.salon_bot(phone_number_id, beautygo_key)`, `salon_flow(...)` | [Bot de salon](#bot-de-salon-tout-prêt) |
| Mettre SA logique derrière le bot WhatsApp (code hébergé par Technas) | `t.functions.deploy(directory)`, `t.functions.invoke(name, event)`, ou la commande `technas` | [Fonctions hébergées](#fonctions-hébergées--le-code-du-bot) |
| Une petite API JSON derrière un site (code hébergé par Technas) | `technas.web` : `App`, `@app.get(path)`, `Json`, puis `technas deploy` | [API JSON hébergée](#une-api-json-hébergée--technasweb) |
| Faire répondre l'IA (résumer, classer, rédiger…) | `t.llm.chat(messages=[...], model=Model.FAST)`, `t.llm.stream(...)` | [IA](#ia--tllm) |
| Lire les modèles et leur prix en crédits IA, le solde | `t.llm.catalog()`, `t.llm.models()`, `t.llm.balance()` | [IA](#ia--tllm) |
| Générer une image | `t.images.generate(...)`, `t.images.providers()` | [Images](#images--timages) |
| Lire le compte Instagram ou TikTok d'une personne, avec son accord | `t.social.account(...).connect(...)`, `.profile(...)` | [Comptes sociaux](#comptes-sociaux--tsocial) |
| Vérifier qu'un nom correspond à une pièce d'identité | `t.identity.start(...)`, `t.identity.status(...)`, `ctx.identity` | [Identité](#identité--tidentity) |
| Transcrire un audio, dire un texte, converser à la voix | `t.speech.transcribe(...)`, `t.speech.synthesize(...)`, `t.speech.voices()`, `t.speech.realtime()`, `t.speech.realtime_endpoint()` | [Voix](#voix--tspeech) |

## Des constantes, pas des chaînes

Quand le SDK attend une valeur d'une liste fermée, il existe une constante : votre éditeur la complète, et une faute de
frappe se voit tout de suite. Les noms sont les mêmes en Python et en Node.

```python
from technas import ErrorCode, Model, ResponseFormat, Role, Technas
from technas.llm import AIError

t = Technas()
try:
    order = t.llm.chat(model=Model.FAST, response_format=ResponseFormat.JSON,
                       messages=[{"role": Role.USER, "content": "Rends du JSON avec article et quantite : deux pains"}]).content
except AIError as error:
    if error.code == ErrorCode.INSUFFICIENT_CREDITS:
        order = None
```

| À importer de | Constantes |
|---|---|
| `technas` | `ResponseFormat.JSON`, `Role.USER`, `FinishReason.LENGTH`, `AudioFormat.MP3`, `ErrorCode.INSUFFICIENT_CREDITS`, `Model`, `Voice`, `ImageProvider`, `Limit`, `Period` |
| `technas.bot` | `Language`, `Timezone`, `Channel`, `Calls`, `Bubbles`, `Track`, `Notify`, `Weekday`, `MediaKind`, `MediaRefused`, `StatusKind`, `Blocked`, `KeysEnd`, `KeySound`, `Warmth`, `TestMode`, `CallEndReason`, `UnknownReason`, `Speaker`, `DecisionKind`, `CardModel`, `CardStyle`, `CardFormat`, `CardFamily`, `AccountChangeKind` |
| `technas.functions` | `EventType`, `FunctionOutcome`, `Runtime`, `SettingType`, `MessageCategory`, `HandoffBy`, `ChannelLinkResult`, `ListingStatus`, `ListingSource`, `AlertSource`, `StarSaleStatus`, `StarSaleHolder` |
| `technas.pay` | `Currency`, `Country`, `PaymentMethod`, `PaymentStatus` |
| `technas.whatsapp` | `ActionType` |
| `technas.db` | `Direction` |
| `technas.web` | `Method`, `Status` |

- Une constante **est** son texte : `Role.USER == "user"`. Les chaînes que vous avez déjà écrites marchent toujours.
- Technas peut répondre par une valeur plus récente que votre SDK (`error.code`, `finish_reason`, `outcome`…) : elle reste un
  texte et ne casse rien. Gardez toujours un dernier cas pour ce que vous ne connaissez pas.
- Restent des chaînes : ce que les personnes lisent, les noms et identifiants que vous choisissez, les adresses et les types de fichier.

## Paiements : quelle devise s'applique

Écrivez le montant et le client avec des objets (`from technas.pay import Country, Currency, Customer, Money, PaymentMethod`) :
`t.pay.payments.create(amount=Money(5000, Currency.XOF), reference="commande-42", customer=Customer(email="awa@example.com", name="Awa", phone="+22890000000", country=Country.TG), return_url="https://example.com/merci")`.

La devise, dans cet ordre :

1. **La devise écrite** : `Money(5000, Currency.XOF)` (ou l'option `currency=`). Les deux à la fois et différentes : erreur `invalid_request` avant tout appel.
2. **Sinon le pays du client**, s'il est dans la zone franc CFA : `Country.TG` → XOF, `Country.CM` → XAF (`Country.TG.currency`). Un pays hors zone sans devise écrite : `currency_conversion_unavailable`, sauf si les paiements hors zone sont ouverts sur le compte.
3. **Sinon le payeur choisit** son pays sur la page de paiement : `Money.cfa(5000)` sans pays (`payment.currency` vaut alors `None` jusqu'à son choix).
4. **Par carte (`method=PaymentMethod.CARD`), la devise est toujours écrite** : sans elle, `currency_required`.

- **L'unité** : le montant est en unité principale, **jamais multiplié par 100**. `5000` = 5 000 francs CFA ; `12.5` = 12,50 euros. En franc CFA et pour tout paiement mobile money : un nombre entier. Par carte : les décimales de la devise (`Currency.EUR.decimals` = 2, `Currency.XOF.decimals` = 0, `Currency.TND.decimals` = 3).
- **XOF et XAF** sont à parité fixe : le même montant dans les deux.
- `Money(montant, devise)` accepte un `int` ou un `Decimal`, un `float` ou un texte seulement s'ils tombent juste sur les décimales de la devise ; il refuse zéro, un négatif, un booléen, trop de décimales, une devise qui n'est pas un `Currency` (`TechnasPayError`, code `invalid_amount`). `money.amount` est un `Decimal`, `str(money)` se lit `5 000 FCFA` (XOF et XAF s'écrivent FCFA pour la personne : `Currency.XOF.label` ; le code ISO reste dans `money.currency`) ou `12.50 EUR`. `Money.cfa(5000)` : des francs CFA dont la devise (XOF ou XAF) suit le pays du client ; c'est ce que fait un nombre nu.
- `Customer(email=…, name=…, phone=None, country=None)` : `email` et `name` obligatoires (de vrais champs du client, jamais inventés ; `name` de 1 à 120 signes), `phone` en `+` puis 7 à 15 chiffres, `country` un `Country` (ou les deux lettres d'un pays sans constante ici). Refus : `TechnasPayError`, code `invalid_request`.
- Les `Currency` : `XOF`, `XAF` ; mobile money hors zone (ouvert compte par compte) `GHS`, `NGN`, `KES`, `GNF`, `CDF`, `RWF`, `UGX`, `TZS`, `ZMW`, `MWK`, `MZN`, `SLE` ; carte `EUR`, `USD`, sans décimales `BIF`, `CLP`, `DJF`, `JPY`, `KMF`, `KRW`, `MGA`, `PYG`, `VND`, `VUV`, `XPF`, à trois décimales `BHD`, `JOD`, `KWD`, `OMR`, `TND`. Les `Country` : les 14 pays de la zone franc CFA (`BJ`, `BF`, `CI`, `GW`, `ML`, `NE`, `SN`, `TG`, `CM`, `CF`, `CG`, `GA`, `GQ`, `TD`) et `GH`, `NG`, `KE`, `GN`, `CD`, `RW`, `UG`, `TZ`, `ZM`, `MW`, `MZ`, `SL`. Ce que VOTRE compte peut encaisser se règle sur le compte (`currency_not_enabled`).
- `t.pay.balance.top_up(amount=Money(5000, Currency.XOF))` : la devise d'une recharge est toujours écrite.
- L'ancienne forme reste acceptée et envoie la même requête : `amount=5000`, `customer={"email": …, "name": …}`, `currency=Currency.XOF`, `method=TopUpMethod.CARD`.

## WhatsApp : ce qu'est un parcours

Un parcours est un bot décrit en **données** : un objet JSON aux clés **en français**, joué par Technas sur le numéro WhatsApp de l'app. Aucun serveur à héberger, aucun webhook à recevoir. Le SDK l'envoie tel quel.

```python
{
    "depart": "accueil",                  # la première étape
    "mots": {"menu": "accueil"},          # un mot qui ramène à une étape, d'où qu'on soit
    "etapes": {
        "accueil": {
            "actions": [...],             # ce que le bot envoie, 5 au plus
            "suite": {"horaires": "horaires", "*": "reponse_ia"},   # réponse -> étape suivante
        },
    },
}
```

Une étape :

- `actions` : la liste de ce que le bot envoie, **5 au plus**.
- `suite` : où aller selon la réponse. La clé est l'`id` d'un choix de l'étape, ou `"*"` pour un texte libre.
- `puis` : enchaîne tout de suite sur une autre étape, sans attendre de réponse. Jamais avec `suite`, jamais après des choix.
- `retenir` : range la réponse sous ce nom ; `{nom}` la ressort dans les textes suivants. Exige une `suite`.
- Sans `suite` ni `puis`, l'étape **termine** la conversation.

`{prenom}` insère le prénom de la personne. 200 étapes au plus ; un parcours fait au plus 192 Ko.

### Les actions

| `type` | Champs | Règles |
|---|---|---|
| `texte` | `texte` | 4 096 signes au plus |
| `choix` | `texte`, `choix: [{"id", "titre", "description"?}]`, `bouton?` | 3 choix sans description = des boutons ; au-delà, ou avec une description, une liste (ouverte par `bouton`). `id` : lettres, chiffres, `_ . -`, 64 au plus, uniques. Chaque `id` a sa `suite` (ou l'étape a `"*"`) |
| `media` | `genre` (`image`, `document`, `video`, `audio`, `sticker`), `url`, `legende?` | `url` en `https://` ; pas de légende sur un audio |
| `lien` | `texte`, `bouton`, `url` | Un bouton qui ouvre une page `https://` |
| `paiement` | `texte`, `bouton`, `montant`, `devise` | **Jamais d'`url`** : Technas crée lui-même le lien de paiement. `montant` : entier positif, dans la plus petite unité de la devise (XOF : `5000` = 5 000 F). `devise` : `XOF`, `EUR`… |
| `humain` | `texte?` | Passe la conversation à une personne de l'équipe |
| `ia` | `consigne?` | Voir ci-dessous |

**N'utilisez jamais `modele`** : c'est un modèle de message facturé par Meta, refusé aux clients (`invalid_flow`). Ce n'est pas une IA.

### L'action `ia`

`{"type": "ia"}` ou `{"type": "ia", "consigne": "Réponds en deux phrases."}` (`consigne` facultative, 500 signes au plus).

- L'IA répond au **dernier message texte** de la personne, à partir des informations que le client a saisies dans la console (réglage IA de WhatsApp). Ce réglage et le plafond quotidien ne passent **pas** par le SDK : renvoyez l'utilisateur vers la console. Le solde de crédits IA (partagé avec `t.llm`) se lit par `t.llm.balance()`.
- Si elle ne sait pas, elle passe la main à un humain (message de renvoi du réglage).
- **Une seule `ia` par étape.**
- Atteinte par un bouton (aucune question tapée), elle invite la personne à poser sa question.
- IA désactivée ou crédits épuisés : le message de renvoi part. Jamais de silence.
- Pour enchaîner plusieurs questions, l'étape `ia` revient sur elle-même (`"suite": {"*": "reponse_ia"}`) ; prévoyez un mot (`menu`) pour en sortir, et dites-le dans un texte.

## WhatsApp : étapes

1. `lu = t.whatsapp.lines.list()` rend `lu.lines` et `lu.pilot_join_code`. Chaque ligne : `phone_number_id` (des chiffres, en **chaîne**), `display_number`, `pilot`. Ne codez jamais un `phone_number_id` en dur : lisez-le ici, ou dans une variable d'environnement que l'utilisateur fournit.
2. Écrivez le parcours (un `dict` dans `whatsapp/flow.py`, ou un `.json`, versionné avec l'app).
3. `check = t.whatsapp.flows.validate(flow)`. Si `check.valid` est faux, **corrigez chaque ligne de `check.defects`** puis revalidez. `validate` ne lève jamais pour un parcours faux.
4. `t.whatsapp.flows.put(phone_number_id, flow, not_understood="Je n'ai pas compris. Écrivez menu pour revenir.")`. `not_understood` (facultatif) : la réponse à un message que le parcours n'attendait pas. `put` remplace le parcours précédent ; un parcours faux est refusé **en entier** (`invalid_flow`, avec `error.defects`), l'ancien reste en place.
5. Testez sur le numéro pilote (ci-dessous) avant tout numéro réel.

Placez ces appels dans un script de déploiement ou une commande d'administration, **jamais** dans une route publique : `put` change ce que reçoivent les clients de l'utilisateur.

## Tester sur le numéro pilote

Avec un secret `tps_test_`, `lines.list()` rend en plus le **numéro pilote** de Technas (`pilot` vrai). Il est partagé : chaque app y range son propre parcours, sans gêner les autres.

1. `pilot = next(l for l in lu.lines if l.pilot)`
2. `validate`, puis `put(pilot.phone_number_id, flow)`.
3. Depuis un téléphone, le testeur écrit **`test <pilot_join_code>`** (par exemple `test AB12CD`) sur WhatsApp au `pilot.display_number`. Il est rattaché au parcours de CETTE app pendant 24 h.
4. Il écrit ensuite comme un client (`bonjour`, une question…).

   Sur le numéro pilote, partagé, les mots `menu`, `retour`, `quitter`, `sortir` et `recommencer` appartiennent à l'accueil de Technas : ils font sortir le testeur de votre parcours (il y revient par `test <code>`). Pour l'essai, donnez un autre mot à votre retour à l'accueil (`debut`) ; sur votre propre numéro, ces mots sont à vous.

Donnez à l'utilisateur le numéro et la phrase exacte à envoyer. Ne prétendez pas avoir testé sur WhatsApp vous-même.

Si `lines.list()` ne rend aucun numéro pilote avec un secret de test, ou si `validate` lève `not_found`, WhatsApp n'est pas encore ouvert pour cette app : demandez à l'utilisateur de l'ouvrir dans la Console (section WhatsApp de l'app), n'essayez pas de contourner.

## Exemple complet : accueil et questions fréquentes

Un menu de trois choix, deux réponses fixes, puis l'IA pour les questions libres ; `menu` ramène à l'accueil.

```python
# scripts/whatsapp_flow.py : python scripts/whatsapp_flow.py
import sys

from technas import Technas
from technas.whatsapp import ActionType

t = Technas()

flow = {
    "depart": "accueil",
    "mots": {"menu": "accueil"},
    "etapes": {
        "accueil": {
            "actions": [{
                "type": ActionType.CHOICE,
                "texte": "Bonjour {prenom} ! Que voulez-vous savoir ?",
                "choix": [
                    {"id": "horaires", "titre": "Nos horaires"},
                    {"id": "adresse", "titre": "Notre adresse"},
                    {"id": "question", "titre": "Une autre question"},
                ],
            }],
            # Une question tapée au lieu d'un bouton va directement à l'IA.
            "suite": {"horaires": "horaires", "adresse": "adresse", "question": "poser", "*": "reponse_ia"},
        },
        "horaires": {"actions": [{"type": ActionType.TEXT, "texte": "Du lundi au samedi, de 8 h à 19 h."}], "puis": "accueil"},
        "adresse": {"actions": [{"type": ActionType.TEXT, "texte": "Rue des Cocotiers, à Lomé."}], "puis": "accueil"},
        "poser": {
            "actions": [{"type": ActionType.TEXT, "texte": "Posez votre question. Écrivez menu pour revenir au début."}],
            "suite": {"*": "reponse_ia"},
        },
        "reponse_ia": {"actions": [{"type": ActionType.AI}], "suite": {"*": "reponse_ia"}},
    },
}

check = t.whatsapp.flows.validate(flow)
if not check.valid:
    sys.exit("Parcours refusé :\n- " + "\n- ".join(check.defects))

lu = t.whatsapp.lines.list()
pilot = next((l for l in lu.lines if l.pilot), None)   # présent en mode test seulement
if pilot is None:
    sys.exit("Aucun numéro pilote : utilisez un secret tps_test_.")

t.whatsapp.flows.put(pilot.phone_number_id, flow,
                     not_understood="Je n'ai pas compris. Écrivez menu pour revenir au début.")
print(f"Sur WhatsApp, écrivez « test {lu.pilot_join_code} » au {pilot.display_number}.")
```

Pour que l'IA réponde vraiment, l'utilisateur active l'IA et saisit ses informations (horaires, tarifs, adresse, conditions) dans la console. Sans cela, l'étape `reponse_ia` envoie le message de renvoi.

## WhatsApp : connecteurs

Un connecteur donne à l'étape `ia` de quoi **lire ailleurs** pendant la conversation : les prestations, les prix et les créneaux libres d'un salon, par exemple. Sans connecteur, l'IA ne sait que ce que l'utilisateur a saisi dans la console.

1. `t.whatsapp.connectors.catalog()` rend les connecteurs proposés : `name`, `title`, `summary`, `fields` (ce qu'il faut fournir) et `secret_fields`.
2. `t.whatsapp.connectors.put(phone_number_id, "beautygo", {"cle": cle})` relie le connecteur à CE numéro. Le réglage est vérifié sur-le-champ (une clé fausse lève `invalid_connector`, avec `error.defects`) ; `put` rend `preview` (ce que le connecteur a lu : le nom du salon, le nombre de prestations).
3. Dans le parcours, l'action `ia` nomme ce dont elle se sert : `{"type": "ia", "connecteurs": ["beautygo"]}`.
4. `t.whatsapp.flows.validate(flow, phone_number_id)` refuse un connecteur inconnu, ou non relié à ce numéro. Sans `phone_number_id`, seul le nom est vérifié.

Règles :

- **Un champ secret ne revient jamais** : `t.whatsapp.connectors.list(phone_number_id)` rend `config` sans lui, et le nomme dans `secret_fields`. Lisez la clé dans une variable d'environnement (`BEAUTYGO_KEY`), ne l'écrivez pas dans le code.
- Reliez **avant** de ranger le parcours : `flows.put` refuse (`invalid_flow`) un parcours dont un connecteur n'est pas relié au numéro.
- `t.whatsapp.connectors.remove(phone_number_id, name)` débranche tout de suite : l'action `ia` répond alors sans lui.
- Une action `ia` avec connecteur garde le fil des derniers échanges (« mardi », puis « 10 h »). Elle accepte `question` (300 signes au plus) : la question traitée quand la personne arrive par un bouton, sans rien avoir écrit.
- Un service en panne ne rend jamais la conversation muette : l'IA répond avec ce qu'elle a, ou le message de renvoi part.

Connecteur `beautygo` : champ `cle`, la clé publique d'un site relié (`bgo_pk_…`), que la pro ou le salon lit dans l'app BeautyGo Pro, section « Mon site ». Le bot lit les prestations, les prix et les créneaux libres, puis envoie un bouton « Réserver » qui ouvre la réservation dans BeautyGo, sur le jour et l'heure choisis. **Le bot ne réserve pas lui-même** : la personne confirme dans BeautyGo. Ne lui faites jamais écrire qu'un rendez-vous est pris.

## Bot de salon tout prêt

`t.whatsapp.salon_bot(phone_number_id, beautygo_key)` relie le connecteur `beautygo` au numéro et **rend** un parcours complet : accueil, soins et prix, créneaux, lien de réservation, renvoi à l'équipe. Il ne range rien : modifiez le parcours si besoin, puis `flows.put`.

```python
import os

from technas import Technas

t = Technas()
lu = t.whatsapp.lines.list()
pilot = next(l for l in lu.lines if l.pilot)              # en test ; en production, le numéro du salon

flow = t.whatsapp.salon_bot(pilot.phone_number_id, os.environ["BEAUTYGO_KEY"], salon_name="Studio Azur")
flow["etapes"]["accueil"]["actions"][0]["texte"] = "Bonjour {prenom} 👋 Ici Studio Azur. Que puis-je pour vous ?"

check = t.whatsapp.flows.validate(flow, pilot.phone_number_id)
assert check.valid, check.defects
t.whatsapp.flows.put(pilot.phone_number_id, flow)
print(f"Sur WhatsApp, écrivez « test {lu.pilot_join_code} » au {pilot.display_number}.")
```

- Options : `salon_name`, `welcome` (le texte d'accueil), `instruction` (le ton de l'IA, 500 signes au plus), `handoff` (le texte du renvoi à l'équipe), `home_word` (le mot qui ramène à l'accueil, `debut` par défaut : `menu` appartient à Technas sur le numéro pilote).
- `from technas.whatsapp import salon_flow` rend le même parcours sans aucun appel (pour le versionner ou le tester).
- L'utilisateur doit avoir activé l'IA dans la console, et la pro avoir relié un site dans BeautyGo (sa clé `bgo_pk_…`). Sans IA, les questions reçoivent le message de renvoi.

## WhatsApp : erreurs

`from technas.whatsapp import WhatsAppError`. Testez `error.code`, jamais le message. `error.status` vaut 0 quand l'erreur est levée avant tout appel.

| `error.code` | Statut | Que faire |
|---|---|---|
| `missing_api_key`, `invalid_api_key` | 401 | Secret refusé : demandez à l'utilisateur d'en vérifier la valeur dans la console |
| `not_found` | 0 ou 404 | `phone_number_id` mal formé, ou numéro hors de cette app ou de ce mode (test/réel) ; sur `remove`, aucun parcours n'était rangé |
| `invalid_request` | 0 ou 422 | Corriger les champs de `error.errors` |
| `invalid_flow` | 422 | Corriger chaque ligne de `error.defects`, revalider, renvoyer |
| `invalid_connector` | 422 | Connecteur inconnu, ou réglage refusé (clé fausse) : lire `error.defects`, demander la bonne valeur à l'utilisateur |
| `line_taken` | 409 | Le numéro est pris par une autre app : contacter Technas, ne pas réessayer |
| `too_large` | 413 | Parcours de plus de 192 Ko : le raccourcir |
| `rate_limited` | 429 | Ralentir, réessayer |
| `unavailable` | 503 ou 0 | Panne passagère : refaire le même appel |

## Fonctions hébergées : le code du bot

**L'utilisateur veut sa propre logique derrière son bot WhatsApp** (retrouver une commande, calculer un devis, appeler son API, répondre autrement que par un texte fixe ou par l'IA seule) **→ faites ceci.** Technas héberge son code et le joue à chaque message : aucun serveur à tenir, aucun webhook à recevoir.

**Ouvert à tout compte** : rien à demander à Technas pour déployer. Si un appel répond `unavailable`, l'hébergement est momentanément arrêté chez Technas : dites-le à l'utilisateur, n'essayez pas de contourner et ne réessayez pas en boucle.

**Lisez d'abord `technas guide`** (ou `technas guide --json`, ou l'outil MCP `technas_guide`) : tout le mode d'emploi tient dedans, sans réseau, à jour avec la version installée : classes, commandes, limites, erreurs et quoi faire. Ce qui suit en est le résumé.

**On écrit des objets, jamais de JSON.** Le bot s'écrit avec `technas.bot` ; `technas.json` dit seulement où est le code (`{"runtime": "python", "entree": "bot.py"}`) et vous n'y touchez pas.

### La recette, pas à pas

1. **Créez le dossier** : `technas init suivi_commande` écrit `technas.json`, `bot.py` et `.gitignore`. La commande ne remplace jamais un fichier existant. `technas init suivi_commande --more` écrit le modèle complet et commenté (plusieurs messages, lien, choix, mémoire, passage de main, outils typés, secret, appel sortant, `ctx.technas`, un appel vocal, les quatre points de reprise sur l'IA et `bot.instructions`, un second fichier `boutique/livraison.py`, le tout écrit avec des constantes) avec ses essais `test_bot.py` : partez de lui dès que le bot fait plus qu'une réponse. Le nom : une minuscule, puis 1 à 31 minuscules, chiffres ou tirets bas.
2. **Écrivez la logique** dans `bot.py` avec `Bot`, `Reply`, `@bot.on_message`, `@bot.on_choice`, `@bot.tool` (ci-dessous) ; pour un appel vocal ou une reprise sur l'IA, voir [Appels vocaux](#appels-vocaux) et [Points de reprise sur notre IA](#points-de-reprise-sur-notre-ia). Gardez la dernière ligne `handle = bot.handle` : Technas appelle `handle(event, ctx)`.
3. **Jouez-le sur la machine**, sans clé ni déploiement : `technas run suivi_commande --message "42"`, `--choice oui`, `--tool etat_commande --arg numero=42`, `--call-speech "…"`, `--before-reply "…"`, `--tool-call rembourser --arg montant=150`. La mémoire de la conversation est gardée entre deux lancements (`--state '{}'` repart de zéro).
4. **Vérifiez** : `technas check suivi_commande` fait tout ce que `deploy` vérifie et n'envoie rien. En cas de refus, la commande sort avec 1 et écrit un défaut par ligne, puis `fix:` : corrigez-les tous.
5. **Déposez** : `technas deploy suivi_commande`. La machine doit être connectée : `technas login <code>` (0.85.0). **Le code vient de la Console (Développeurs › Clés) et change toutes les 30 secondes : vous, l'agent, ne pouvez pas le lire. Demandez à l'utilisateur de copier la ligne affichée et de la lancer lui-même.** La commande échange ce code (usage unique) contre une clé neuve au nom de la machine, rangée dans `~/.technas/credentials.json` (droits 600) : ne lisez pas ce fichier, ne l'affichez pas, ne le commitez pas. En CI ou sur un serveur : `TECHNAS_SECRET`, qui garde toujours la priorité. `technas logout` révoque la clé (sauf si un bot `sdk=True` tourne avec : la commande le dit ; `--revoke` force, `--keep-key` oublie seulement). Depuis le code : `from technas.login import Session` (`Session.open(code)`, `Session.current()`, `Session.close()`), `resolve_secret()`, `secret_source()` → `SecretSource.ENVIRONMENT | LOGIN | NONE`. Erreurs `LoginError.code` : `invalid_code` (faux, expiré ou déjà servi), `rate_limited`, `unreachable`, `key_unrestricted` (clé de production sans adresse ni domaine).
6. **Les secrets** que le code lit avec `ctx.secret("CLE_API")` : `technas secrets set suivi_commande CLE_API`. **La valeur ne va jamais en argument et ne passe jamais par vous, l'agent** : elle est lue sur l'entrée standard (`technas secrets set suivi_commande CLE_API < cle.txt`) ou demandée sans écho au terminal. Donnez la commande à l'utilisateur, il la lance lui-même. N'écrivez jamais un secret dans le code ni dans un fichier versionné. Pour un essai local : `technas run suivi_commande --message "42" --secret CLE_API=valeur-de-test`.
7. **Essayez la version en service** : `technas invoke suivi_commande --message "42"` ou `--tool etat_commande --arg numero=42` ; code de sortie 1 si le code a échoué.
8. **Posez le bot dans le parcours**, dans une étape qui attend un texte libre (jamais l'étape de départ), puis `validate` et `put` comme pour tout parcours :

```python
# scripts/whatsapp_flow.py : le code hébergé répond aux messages de l'étape « suivi »
from technas import Technas
from technas.whatsapp import ActionType, reply_with_function

t = Technas()
flow = {
    "depart": "accueil",
    "etapes": {
        "accueil": {"actions": [{"type": ActionType.TEXT, "texte": "Bonjour ! Quel est votre numéro de commande ?"}],
                    "suite": {"*": "suivi"}},
        "suivi": {"actions": [reply_with_function("suivi_commande")], "suite": {"*": "suivi"}},
    },
}
lu = t.whatsapp.lines.list()
pilot = next(l for l in lu.lines if l.pilot)
check = t.whatsapp.flows.validate(flow, pilot.phone_number_id)
assert check.valid, check.defects
t.whatsapp.flows.put(pilot.phone_number_id, flow)
print(f"Sur WhatsApp, écrivez « test {lu.pilot_join_code} » au {pilot.display_number}.")
```

9. **Suivez** : `technas logs suivi_commande -n 20` (issue, durée, ce que `ctx.log` a écrit).
   **Tester avant la production** (0.66.0, ouvert bot par bot par Technas) : `technas deploy --track internal` donne la version à l'équipe seulement (`technas tracks suivi_commande --add 22890000000` ajoute un numéro), `technas promote suivi_commande --from internal` la passe en test externe (des personnes invitées par un lien, `t.functions.tracks(name).external.link`), puis `technas promote suivi_commande --from external` en production. En Python : `t.functions.add_testers(name, ["22890000000"])`, `t.functions.promote(name, "internal", "external")`. Ne mettez jamais en production sans l'accord de l'utilisateur. Dans le code : `ctx.track is Track.PRODUCTION` (`from technas.bot import Track`). Un testeur a une mémoire, un profil, une base (`ctx.db`) et des documents à part ; seules les pages de `ctx.preuves` et le parcours du compte sont communs aux versions. Une clé Technas réelle n'est jamais donnée au code d'un test : sans le secret `TECHNAS_SECRET_TEST` (une clé `tps_test_…`), `ctx.technas` n'y marche pas. Les tâches planifiées et les applis web servent toujours la production.
10. **Revenez en arrière** si une version se comporte mal : `technas rollback suivi_commande` (la précédente) ou `technas rollback suivi_commande 2` ; `technas versions suivi_commande` liste celles qui sont gardées.

Donnez ensuite à l'utilisateur la phrase `test <code>` à écrire au numéro pilote. Ne prétendez pas avoir testé sur WhatsApp vous-même : `run` et `invoke` prouvent le code, pas la conversation.

### Ce que le développeur écrit

```python
# bot.py
from technas.bot import Bot, Choice, Context, Language, Message, Reply, Timezone

bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.", timeout=3,
          timezone=Timezone.AFRICA_LOME, language=Language.FR)
YES, NO = "oui", "non"                                      # the ids of the buttons, written once


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if not message.text.isdigit():
        return Reply.text(f"Bonjour {message.name} ! Écrivez votre numéro de commande.")
    ctx.state["order"] = message.text                       # retenu pour le message suivant
    return (Reply.text(f"Commande {message.text} : en préparation.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{message.text}")
            .choices("On vous la livre ?", Choice(YES, "Oui"), Choice(NO, "Non")))


@bot.on_choice(YES)
def delivery(message: Message, ctx: Context) -> Reply:
    return Reply.text(f"C'est noté pour la commande {ctx.state.get('order')}.")


@bot.tool
def etat_commande(numero: str, ctx: Context) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {"numero": numero, "etat": "en préparation"}


handle = bot.handle
```

| Objet | Ce qu'il offre |
|---|---|
| `Bot(name, fallback=None, timeout=3, timezone=Timezone.AFRICA_LOME, language=Language.FR, network=(), sdk=False, media=False, team=None, settings=())` | `@bot.on_message`, `@bot.on_choice("oui", …)`, `@bot.on_media`, `@bot.tool`, `bot.handle`, `bot.manifest()`, `bot.test_message(text, choice=, state=, sender=, secrets=, settings=, technas=, id=, reply_to=, location=, after=)`, `bot.test_media(path, text)`, `bot.test_tool(name, **arguments)` |
| `Message` | `.text`, `.sender`, `.name`, `.choice`, `.choice_typed`, `.id`, `.country`, `.language`, `.channel`, `.media`, `.media_refused`, `.reply_to`, `.location` |
| `Reply` | `Reply.text(…)`, `.text(…)`, `.link(text, button=, url=)`, `.choices(question, Choice(YES, "Oui"), Choice(NO, "Non"), free_text=False)` (une liste au-delà de 3 choix, ou dès qu'un choix a sa description : `Choice(id, titre, "ligne grise de 72 au plus")` ; `list_button="Voir les raccourcis"` nomme le bouton qui l'ouvre, 20 au plus), `.handoff(…)`, `.image(url, caption=)`, `.document(url, name=, caption=)`, `.audio(url)`, `.video(url, caption=)`, `.quote(message)` ; lecture : `.texts`, `.links`, `.attachments`, `.quoted`, `.offered`, `.free_text`, `.hands_off` |
| `Context` | `ctx.secret(name)`, `ctx.state`, `ctx.profile`, `ctx.db`, `ctx.media`, `ctx.now()`, `ctx.timezone`, `ctx.log(…)`, `ctx.remaining()`, `ctx.function`, `ctx.version`, `ctx.technas` |
| `ToolResult(content, links=(Link(text, button=, url=),))`, `Choice(id, title)` | Le résultat d'un outil avec des boutons (`content` : une dataclass, un `dict`, une `list` ou un `str`) ; un choix nommé |
| `BotError` : `ReplyError`, `ToolError`, `StateError`, `MissingSecret`, `MediaError` | Levées à la construction, avec la phrase qui dit quoi faire |

Règles à tenir :

- **Un outil se déclare par sa signature** : nom de la fonction = nom de l'outil ; première ligne de la docstring = description (10 à 600 signes) ; paramètres typés `str`, `int`, `float`, `bool`, `Optional[…]`, `Literal[…]` ; une valeur par défaut = facultatif ; une ligne `nom: texte` de la docstring décrit un paramètre ; `ctx` en dernier s'il sert.
- **La mémoire** est `ctx.state`, un dict modifié sur place (4 096 octets de JSON, gardé un jour). `ctx.state.clear()` oublie tout. Pas de variable globale : chaque message peut arriver sur une machine neuve.
- **Le profil** est `ctx.profile`, un dict par personne et par bot, SANS date de fin (4 096 octets de JSON, `ProfileError` au-delà) : `ctx.profile["niveau"] = "B1"`, `ctx.profile.get("langue", "fr")`, `ctx.profile.clear()`. Gardé seulement s'il a changé. Pas pour des données sensibles. Essai : `bot.test_message(…, profile={…})`, puis `turn.profile`.
- **Les documents** (0.20.0) sont `ctx.db` : une base par bot, tenue par Technas, pour une liste qui grandit (historique de séances, réponses). `from technas.db import Where, Desc, Gte, Set, Push` ; `ctx.db.collection("seances").insert({…}, ttl_days=7)`, `.find(Where(eleve=message.sender), sort=Desc("created_at"), limit=20)`, `.count(…)`, `.update(Where(id=doc.id), Set(…), Inc(…), Push(…), Unset(…))`, `.delete(Where(…))`, `.drop()`, `ctx.db.forget_person()` (tout ce que la personne du tour a laissé). Des objets, jamais de dict d'opérateurs ; synchrone, sans `await`. 32 Ko par document (`id` réservé), 20 collections, 10 000 documents par collection, 100 résultats, quota du compte ; `QueryError`, `DocumentTooLarge`, `LimitReached`, `QuotaExceeded`, `DatabaseUnavailable`, `DatabaseNotAvailable` (bot déployé avant 0.20.0 : le redéployer). Le bot ne voit jamais la base. Essai : `bot.test_db` (en mémoire, mêmes règles).
- **Trois genres de base** (0.42.0), un seul jeton par tour : `ctx.db.document` (les documents ci-dessus ; `ctx.db.collection` reste), `ctx.db.cache` (`Cache` : clé → valeur rapide, tout expire ; `get(cle, defaut)`, `set(cle, valeur, ttl=60, only_if_absent=True)`, `delete`, `incr(cle, ttl=60)` pour un compteur par minute, `lock`/`unlock` pour un verrou court, `ttl` ; 64 Ko par valeur, 10 000 clés vivantes, 1 jour par défaut et 30 au plus) et `ctx.db.sql` (`Sql` : PostgreSQL du bot, ouvert compte par compte ; `ctx.db.sql.execute("create table if not exists commandes (client text, total int)")`, `ctx.db.sql.execute("insert into commandes values (:client, :total)", client=…, total=12)`, `ctx.db.sql.query("select client, sum(total) as t from commandes group by client", limit=10)` rend des `Rows` (des dict, `.columns`, `.truncated`, `.first()`, `.scalar()`), `with ctx.db.sql.transaction() as tx: tx.execute(…)` (`Transaction` : tout ou rien, 50 instructions, `tx.results` après le bloc), `ctx.db.sql.tables()`). Les valeurs vont en paramètres `:nom`, jamais collées dans le texte ; une instruction par appel ; permis : SELECT, WITH, INSERT, UPDATE, DELETE, CREATE/ALTER/DROP TABLE, INDEX, VIEW ; 2 s et 1 000 lignes au plus, 50 tables, place et requêtes du jour comptées sur le compte (Console). Erreurs : `QueryError` (texte refusé, `conflict` pour une contrainte), `LimitReached` (quota, `rate_limited`), `DatabaseUnavailable` (délai), `DatabaseNotAvailable` (pas ouvert). Essai : `bot.test_db.sql` (SQLite en mémoire : la syntaxe propre à PostgreSQL, `= any(:liste)`, `::int`, `serial`, s'essaie chez Technas).
- **La conversation** (0.81.0) est `ctx.history` (`History`, `from technas.db import Entry, Author`) : ce que la personne et le bot se sont dit, pour CETTE personne et CE bot (un autre bot ne le lit pas, le bot ne lit pas celle d'une autre personne). `ctx.history.add(Entry.user(message.text), Entry.assistant(texte))` en UN appel, `ctx.history.read(limit=20)` rend des `Entry` (`.author` : `Author.USER` ou `Author.ASSISTANT`, `.text`, `.at`), la plus ancienne d'abord, `ctx.history.last(Author.ASSISTANT)`, `if not ctx.history:` (personne jamais vue), `.replace([...])`, `.clear()`. Des objets, jamais de dict ; synchrone, sans `await`. Fenêtre glissante : 50 entrées gardées (`keep`, 200 au plus), 7 jours après la dernière écriture (`ttl`, 30 au plus) ; 16 000 signes par entrée, 50 entrées par appel, refusé au-delà (`DocumentTooLarge`, `QueryError`), jamais coupé. Un tour sans personne (`@bot.on_schedule`) : `NoConversation`. Ne pas y ranger ce qui doit durer (`ctx.profile`, `ctx.db`). Essai : `bot.test_db.history_of("22890000000")`. Avec lui, le cache gagne un verrou à propriétaire (`with ctx.db.cache.acquire("rapport", ttl=15) as lock:` ; `lock.acquired`, `lock.release()`, `lock.keep()` ; `lock`/`unlock` par le nom restent), un compteur dont la durée repart (`incr(cle, ttl=60, renew=True)`) et un préfixe (`ctx.db.cache.scoped(f"personne:{message.sender}:")`).
- **`ctx.db.graph`** (0.43.0, `Graph`) : un graphe par bot, dans la même base PostgreSQL et sous le rôle du bot, ouvert avec `ctx.db.sql`. `merge_node("Eleve", id, niveau="B1")`, `merge_edge(("Eleve", a), "CONNAIT", ("Eleve", b), inc={"fois": 1})` (nœuds créés au besoin), `neighbors(("Eleve", a), "CONNAIT", depth=2, direction=Direction.OUT|"in"|"both", label=…)` rend des `Node` (`.label`, `.key`, `.props`, `.depth`, `n["niveau"]`), `shortest_path(a, b, max_hops=6)` rend un `Path` (liste de `Node`, `.edges`) ou `None`, `nodes("Eleve", {"niveau": "B1"})`, `node`, `delete_node` (ses liens avec), `delete_edge`, `count()`. Pas de Cypher : profondeur 6, 1 000 nœuds rendus, 100 000 nœuds et 500 000 liens par bot. Essai : `bot.test_db.graph` en mémoire.
- **Un fichier que le bot fabrique** (0.24.0) se garde par `ctx.media.put` : un bot n'envoie un fichier que par une adresse https, et un audio synthétisé n'est que des octets. `from technas.files import FileType` ; `lien = ctx.media.put(audio.audio, content_type=FileType.MP3, ttl_days=3)` puis `Reply.audio(lien)` (le lien EST l'adresse ; il porte `.credits_charged`, `.expires_at`, `.size`, `.content_type`). Synchrone, sans `await`. Borné : 5 Mo, `FileType.MP3`, `OGG`, `PNG` ou `JPEG` (vérifié sur le contenu), 1 à 7 jours (3 par défaut), un quota de fichiers par bot et par jour. Payé en crédits d'IA du compte. `FileTooLarge`, `UnsupportedFileType`, `FileQuotaExceeded`, `NoCreditsForFile` (rien n'est gardé), `FilesUnavailable`, `FilesNotAvailable` (bot déployé avant 0.24.0 : le redéployer). Ne jamais écrire le lien dans un journal : il ouvre le fichier sans clé. Essai : `bot.test_files.stored`, `bot.test_files.data_of(lien)`.
- **L'heure** : `ctx.now()` est l'heure de la personne (fuseau du bot) ; tout le reste du serveur est en UTC.
- **Les choix terminent la réponse** ; le bouton choisi revient dans `message.choice` et va à `@bot.on_choice(id)` s'il existe, sinon à `@bot.on_message`.
- **Un choix TAPÉ vaut le clic** : la personne écrit « changer langue » sous le bouton « Changer de langue » au lieu de le toucher ; Technas le rapproche, sans IA, des titres qu'il vient d'envoyer (titre entier, ses premiers mots, une faute de frappe ; seuil plus bas si elle cite le message des boutons), et le bot reçoit le CLIC : même `message.choice`, `message.text` = le titre, et ce qu'elle a écrit dans `message.choice_typed` (`None` pour un vrai clic). Jamais rapproché : un long texte, une négation (« je ne veux pas changer de langue »), deux options aussi proches (on ne devine pas), un choix de paiement ou d'achat (identifiant ou titre qui le dit) sauf titre écrit exactement. Une question à réponse libre (conversation, dictée, rédaction) le coupe : `.choices(…, free_text=True)`. `technas chat` applique la même règle (la marge dit « typed, read as the button ») ; dans un test : `bot.test_message("changer langue", state=turn.state, after=turn)`.
- **Écrivez les essais** avec `bot.test_message` et `bot.test_tool` (et `bot.test_call_speech`, `bot.test_tool_call`… pour les appels et les reprises) : ni clé, ni réseau.

### Fichiers reçus et envoyés, réponse à un message précis, position, canal

```python
# bot.py
from technas.bot import Bot, Context, MediaError, MediaKind, MediaRefused, Message, Reply

bot = Bot("accueil", fallback="Un conseiller vous répond dans un instant.")
MENU, PRICES = "https://example.com/menu.jpg", "https://example.com/tarifs.pdf"


@bot.on_media                                             # une photo, un vocal, une vidéo, un document
def received(message: Message, ctx: Context) -> Reply:
    media = message.media                                 # .kind, .mime, .size, .name, .expires_at
    try:
        data = media.download(timeout=ctx.remaining())    # ses octets, tant que son lien vit (15 minutes)
    except MediaError:
        return Reply.text("Je n'arrive pas à lire ce fichier. Pouvez-vous le renvoyer ?").quote(message)
    return Reply.text(f"Bien reçu : {len(data) // 1024} Ko.").quote(message)      # répond à ce message-là


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.media_refused == MediaRefused.TOO_LARGE:   # un fichier de plus de 16 Mo n'arrive pas
        return Reply.text("Ce fichier est trop lourd (16 Mo au plus).")
    if message.location:
        return Reply.text(f"Noté : {message.location.latitude}, {message.location.longitude}.")
    reply = Reply.image(MENU, caption="Le menu").document(PRICES, name="tarifs.pdf")
    return reply.quote(message.reply_to) if message.reply_to else reply


handle = bot.handle
```

- **Recevoir** : un fichier arrive dans `@bot.on_media` (`message.media` : `Media` avec `.kind` parmi `MediaKind.IMAGE`, `AUDIO`, `VIDEO`, `DOCUMENT`, `STICKER`, `.mime`, `.size`, `.name`, `.expires_at`, `.expired`, `.download(timeout=10.0)` qui rend des `bytes`) ; `message.text` porte la légende. Sans `@bot.on_media`, un fichier n'arrive à `@bot.on_message` que si le bot est créé avec `Bot(…, media=True)`. **Sans l'un ni l'autre rien ne change** : Technas ne garde pas les fichiers envoyés à un bot qui ne les lit pas. Le manifeste porte alors `"medias": true`, posé par le `Bot`.
- **Durées** : un fichier reçu est gardé 24 heures, son lien vit 15 minutes. Appelez `download()` dans la fonction qui reçoit le message ; après, `MediaError`. **N'écrivez jamais `media.url` dans un journal ni dans une réponse** : le lien ouvre le fichier (`repr(media)` le masque).
- **Refus** : plus de 16 Mo, ou fichier illisible : le message arrive quand même, `message.media` vaut `None` et `message.media_refused` vaut `MediaRefused.TOO_LARGE` ou `MediaRefused.UNAVAILABLE`.
- **Envoyer** : `Reply.image(url, caption=…)`, `.document(url, name=…, caption=…)`, `.audio(url)`, `.video(url, caption=…)`, en tête ou à la suite ; adresse en `https://` (2 000 signes au plus), légende de 1 000 signes au plus (aucune pour un audio), `name` pour un document seulement, 3 fichiers au plus par réponse (ils comptent dans les 5 actions). `.sticker(url)` (0.65.0) envoie un WebP de 512 × 512 (100 Ko au plus, 500 Ko animé), sans légende ; ouvert compte par compte (ailleurs la personne lit le repli du bot), en image sur Instagram et Messenger ; trop lourd, WhatsApp le refuse après coup (`failed` dans `@bot.on_status`). `Say(…)` prend les quatre premiers pendant un appel. Pour faire ENTENDRE un enregistrement dans l'appel, tel quel et sans IA : `Say.play(url)` (ou `Say("Question 3.").play(url, after="Tapez 1 à 4.")`), https seulement, 3 fichiers par `Say`, 180 s chacun au plus ; une touche du pavé l'arrête. Pour un test au pavé et à voix haute (0.20.0) : `Say("…").without_voice_line()` dans `@bot.on_call_start` fait tout l'appel SANS modèle de voix (phrases lues par synthèse mot pour mot, parole reçue par transcription seule, rien n'est dit si le code ne le rend pas), et `Say.silence()` ne dit rien à ce tour pendant que la personne répond ; `Say.silence(wait=600)` (1 à 900 s) retient aussi le raccroché pour silence pendant qu'elle ÉCRIT sa réponse dans WhatsApp (sans ligne seulement). Lecture dans un essai : `reply.attachments` (`.kind`, `.url`, `.caption`, `.name`). Un fichier fabriqué par le bot (des octets) ne s'envoie pas encore : il faut une adresse.
- **Carte à partager** (0.19.0) : `Reply.card(CardModel.KENTE_VERTICAL, family=CardFamily.LEVEL, name=…, big="B2", language="Anglais", detail=…, figures=[("Écoute", "78 %")], on=date(…), caption=…)`. Technas dessine l'image (fond, polices, contraste, nom long raccourci) APRÈS la réponse du code, hors de son délai, et l'envoie : 52 modèles (`card_models()` : un style de `CARD_STYLES` (blanc, noir… les 6 « Sobre » en tête, puis kente, wax, or…), dont les 8 derniers, `CARD_PREMIUM_STYLES`, portent « ÉDITION RARE » (le bot décide qui y a droit), puis `-vertical` 1080×1920 ou `-carre` 1080×1080), familles `niveau`, `serie`, `progression`, `examen`, `theme`, `resultat` (0.22.0 : un quiz, une séance ; elle seule prend `overline="SÉANCE DU JOUR"` (30 signes, sinon « RÉSULTAT »), `footer` (`None` : « niveau estimé » ; `""` : la date seule ; sinon 40 signes) et `note="Questions de niveau A2 à B1"` (60 signes, jamais retirée : la langue la rejoint si la place manque) ; toute autre famille les refuse, une carte de niveau garde « niveau estimé »). Aucun texte d'une carte, légende comprise, ne dit « certifié », « diplôme » ni « TOEIC » (`ReplyError`). Compte dans les 3 fichiers ; pas pendant un appel. Ouverte compte par compte : ailleurs elle ne part pas et le journal le dit. Le nom est celui que la personne a confirmé, jamais deviné. Essai : `turn.reply.cards`.
- **Page publique d'une carte** (0.23.0, ouverte compte par compte, absente ailleurs) : `preuves = getattr(ctx, "preuves", None)` ; avec l'accord EXPLICITE de la personne, demandé juste avant : `url = preuves.publier(card, consentement=True)` (un `Card` de famille `niveau` ou `resultat` ; `consentement` doit valoir exactement `True`, sinon `ProofError` et rien n'est publié ; 2 par réponse). La page montre la carte et rien de plus, le PRÉNOM seul, jamais la légende ; non indexée ; durée limitée, décidée par Technas. `preuves.retirer(jeton_ou_adresse)` : `True` retirée (ou déjà), `False` inconnue ou à une autre personne. Essai : `bot.test_message(…, proofs=True)`, puis `turn.wire["preuves"]`.
- **Répondre à un message précis** : `Reply.text("…").quote(message)` (ou `Reply.quote(message).text("…")`) ; `quote` prend le `Message` reçu, `message.reply_to` ou un identifiant ; une seule citation par réponse ; lecture : `reply.quoted`. `message.reply_to` (`.id`) dit à quel message la personne répond, `None` sinon. Pas de citation dans un `Say`.
- **Position** : `message.location` (`.latitude`, `.longitude`), `None` sinon.
- **Canaux** (0.56.0) : `Bot(…, channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER])` et rien d'autre ne change : mêmes `@bot.on_message`, `@bot.on_media`, `@bot.on_choice`, même `Reply`. Sans `channels` : WhatsApp seul. Technas ouvre Instagram et Messenger compte par compte ; avant, `technas deploy` refuse `instagram.message`. N'écrivez pas « WhatsApp » en dur dans la logique du bot ; là-bas `message.sender` est un identifiant (`instagram-…`), jamais un numéro, et `message.country` vaut `None`. Ce qu'un canal n'a pas est remplacé, jamais perdu : liste → réponses rapides, légende → message à part, gras retiré, texte long → plusieurs messages, document autre que PDF sur Instagram → son adresse, citation absente de Messenger. **Vérifiez chaque réponse** : `bot.test_message("menu", channel=Channel.INSTAGRAM).fallbacks`, ou `technas run . --message menu --channel instagram`. N'existent pas là : appels, `@bot.on_status`, parrainage, limites par pays (`technas handback` et `technas profile` prennent l'identifiant `instagram-…`). **Technas Chat** (0.78.0) : `Channel.TECHNAS_CHAT` dans `channels`, événement `EventType.TECHNAS_CHAT_MESSAGE` (`technas_chat.message`) ; `message.sender` vaut `tc-` puis l'UUID du compte (jamais `technas_chat-…`, jamais un numéro), `message.country` vaut `None` ; pas de fenêtre de 24 heures, pas de `@bot.on_status`, pas d'appels ; essai : `bot.test_message("menu", channel=Channel.TECHNAS_CHAT)`, `technas run . --message menu --channel technas_chat`.
- **Appels au téléphone** (0.80.0) : un vrai numéro de téléphone arrive dans les mêmes `@bot.on_call_start`, `@bot.on_call_speech`, `@bot.on_call_keys`, `@bot.on_call_end`. `call.channel` vaut `Channel.PHONE` (`Channel.WHATSAPP` pour un appel WhatsApp, et quand un Technas plus ancien ne dit rien ; `Channel.TECHNAS_CHAT`). Rien à déclarer : `Bot(channels=[Channel.PHONE])` est refusé. Pendant cet appel RIEN ne s'écrit à la personne (ni texte, ni lien, ni fichier) : ne promettez pas « je vous envoie le lien ». `call.sender` est le numéro en chiffres, ou `tel-anonyme-…` si le numéro est masqué : ne le traitez pas comme un numéro. Technas dit lui-même « assistant automatique » après l'accueil. Numéros du compte : `t.phone.numbers.list()` ou `technas phone` ; c'est Technas qui attribue un numéro pour l'instant, aucun appel n'en demande un. Essai : `bot.test_call_start(channel=Channel.PHONE)`.
- **Connecter un compte par un lien** (0.59.0, ouvert compte par compte ; avant l'accord de Meta, seuls les comptes qui ont un rôle sur l'app peuvent accepter) : `link = t.functions.channels.link(nom, Channel.INSTAGRAM, return_url="https://example.com/connecte", expires_in=None)` (`Channel.INSTAGRAM`, `Channel.MESSENGER` ou, depuis 0.96.0, `Channel.WHATSAPP` ; `return_url` en `https://`, `http://` pour localhost seulement, sans `?` ni `#`, et dans la liste de l'app : Console Technas, app › API access › return URLs ; `expires_in` de 300 à 86 400 s) rend un `ChannelLink` (`url`, `expires_in`, `channel`, `function`) : envoyez `link.url` au propriétaire du compte, qui l'ouvre. La page de retour reçoit `?channel=…&result=…` : `channel, result = parse_channel_return(adresse)` (`from technas.functions import ChannelLinkResult, parse_channel_return`) rend `(Channel, ChannelLinkResult)` : `CONNECTED`, `REFUSED`, `MISSING_PERMISSION` (une autorisation retirée : nouveau lien, tout laisser), `CHOOSE_ONE_PAGE` (plusieurs pages Facebook cochées : recommencer en n'en cochant qu'une), `TAKEN` (ce compte répond déjà pour un autre client), et pour WhatsApp `CHOOSE_ONE_NUMBER` (plusieurs numéros, aucun choisi), `ALREADY_HAS_NUMBER` (un seul numéro par app), `TWO_STEP_PIN` (désactiver la vérification en deux étapes dans WhatsApp Manager), `ERROR` ; une valeur inconnue lève `FunctionsError`. Cette adresse ne prouve rien : `t.functions.channels.list(nom)` rend les `ConnectedAccount` (`channel`, `account`, `name`, `function`, `open`, `connected_at`, `quiet_after_team_reply_min`). Erreurs : `return_url_not_allowed` (ajoutez l'adresse dans la Console), `channel_link_unavailable` (pas encore ouvert pour ce canal). Dans le bot : `@bot.on_channel_connected` sur `(connected: ChannelConnected, ctx: Context) -> None` (`connected.channel`, `.account_id`, `.account_name`) ; un seul par bot, exige `Channel.WHATSAPP`, `Channel.INSTAGRAM` ou `Channel.MESSENGER` dans `channels`, rend `None` (rien n'est envoyé à personne). Essai : `bot.test_channel_connected(Channel.INSTAGRAM, account_id="17841400000000001", account_name="salon.awa")`, `technas run . --channel-connected instagram`. En commande : `technas channels connect <nom> <instagram|messenger|whatsapp> --return-url URL [--expires-in N]`, `technas channels list <nom>`. Numéro WhatsApp du client (`Channel.WHATSAPP`) : le numéro, le compte et la carte sont à lui, Meta le facture ; ces messages ne sortent ni de vos crédits ni de votre enveloppe ; un numéro par app, donc une app par client ; ni appels, ni numéro encore utilisé dans l'app WhatsApp Business. Pas encore ouvert : `channel_link_unavailable`.
- **Un seul bot, un compte Instagram ou une page par client** (0.98.0) : `t.functions.channels.link(nom, Channel.INSTAGRAM, return_url=…, reference="pro-42")` ; `reference` = l'identifiant du client chez l'utilisateur (1 à 64 caractères parmi `A-Z a-z 0-9 _ -`, jamais un nom ni un numéro ; refusée pour WhatsApp, un numéro par app). Il revient dans `message.receiver.reference` (`message.receiver` est un `Receiver(id, reference)`, `None` hors Instagram et Messenger), `connected.reference` et `ConnectedAccount.reference`. Lisez TOUJOURS les données du client par `message.receiver.reference`, jamais par le texte de la personne. Mémoire et silence de l'équipe sont tenus par compte. Silence quand le propriétaire répond lui-même (0.99.0) : `link(…, quiet_after_team_reply=timedelta(minutes=60))` (0 à 24 h ; absent, un compte neuf vaut 0 : le bot ne se tait JAMAIS), ou `t.functions.channels.set_quiet_after_team_reply(nom, canal, compte, timedelta(minutes=60))` sur un compte connecté. Compte déjà connecté avec une autre référence : `ChannelLinkResult.TAKEN`, rien ne change ; `t.functions.channels.disconnect(nom, canal, compte) -> bool` d'abord (`technas channels disconnect <nom> <canal> <compte>`). Se taire exprès : `return Reply.silence()` (rien n'est envoyé, pas même le `fallback` ; en privé le message n'est pas compté dans l'enveloppe, le calcul l'est ; rien ne s'enchaîne derrière ; `reply.says_nothing`) ; rendre `None` reste une erreur. Essai : `bot.test_message("Bonjour", channel=Channel.INSTAGRAM, receiver=Receiver("17841400000000001", reference="pro-42"))`, `bot.test_channel_connected(…, reference="pro-42")`.
- **Deux cas courants** (le modèle `technas init --more` les montre, avec leurs essais) : la photo d'un reçu, téléchargée (`media.download(…)`), envoyée à l'API de l'utilisateur qui la garde (Technas l'efface au bout de 24 heures), puis saluée par `Reply.text("Reçu enregistré…").quote(message)` ; un message vocal (`MediaKind.AUDIO`) mis par écrit par `ctx.technas.speech.transcribe(data, filename=…, content_type=media.mime, language=Language.FR)` (`Bot(…, sdk=True)`, payé en crédits IA), puis traité comme un texte : `answer(dataclasses.replace(message, text=heard.text, media=None), ctx)`. Si l'API ou la transcription échoue, une phrase à la personne (« Pouvez-vous me l'écrire ? »), jamais le silence. Ne journalisez jamais ce que dit un vocal.
- **Essais** : `bot.test_media("photo.jpg", "légende")` joue un message qui porte un fichier de la machine (rien ne la quitte ; `kind=`, `mime=` pour forcer) ; `bot.test_message("…", reply_to="wamid.1")`, `bot.test_message(location=(6.13, 1.22))`, `id=` pour l'identifiant du message joué (`TEST_MESSAGE_ID`, `"essai"`, par défaut). En commande : `technas run accueil --media ./photo.jpg --message "légende"`, `--reply-to ID`, `--location 6.13,1.22` ; `technas invoke accueil --media https://…` (une adresse que le bot hébergé peut lire). Rendu : `Test › [image photo.jpg · 120.4 KB] légende`, `Bot › [image] https://…` puis la légende en retrait, `replying to <id>` sous le message qui cite, `Test › [location 6.13, 1.22]`. `technas check` ajoute la ligne `media        received (kept 24 h, link valid 15 min)`.

### Encaisser dans un bot : `bot.sell`, `ctx.sales`, `@bot.on_paid`

Déclarer chaque produit et dire la vérité sur sa nature : numérique (`Kind.DIGITAL`), objet (`Kind.OBJECT`), rendez-vous (`Kind.APPOINTMENT`).
`ctx.sales.request("exam").reply` rend la demande de paiement permise sur la messagerie de la personne, ou une phrase sans prix (`.ok` faux, `.reason`).
Numérique : Telegram Stars sur Telegram, refusé sur WhatsApp, Instagram et Messenger. Crédits dans Technas Chat : les packs `cfa` / `eur` de `bot.credits` y sont vendus par le bouton « Recharger » de la discussion privée (compte par compte ; carte fermée aux autres développeurs : un pack sans `cfa` n'y est pas montré), crédités par Technas une fois le paiement confirmé ; rien à écrire, `@bot.on_paid` reçoit `sale.amount` et `sale.currency`. Objet ou rendez-vous : Technas Pay partout, avec la page créée par
`ctx.technas.pay.payments.create(…)` passée dans `payment`. **Ne jamais** contourner un refus par un lien écrit à la main ni déclarer « objet » un produit numérique : Technas vérifie, et la messagerie ferme le bot.
`@bot.on_paid` reçoit une `Sale` une fois par paiement en Stars : livrer là, ranger `sale.id`. `@bot.on_refunded` : reprendre ce qui a été livré.
`support` et `terms` obligatoires pour vendre en Stars. Une Star n'est pas un euro reçu : ne jamais l'afficher ni la compter ainsi.
Hors du bot : `t.functions.sales.get`, `t.functions.sales.open`, `t.functions.sales.close`, `t.functions.sales.history`, `t.functions.sales.receipt`, `t.functions.sales.refund`. Ouvrir la vente est un geste
du propriétaire du bot : le lui demander. Essai sans argent : `bot.test_message("exam", channel=Channel.TELEGRAM)`, `bot.test_paid("exam")`, `bot.test_refunded("exam")`.

### Une personne, un seul compte sur toutes les messageries : `bot.link_accounts()`, `ctx.account`

Le bot a deux messageries au moins et déclare `bot.link_accounts()`. Dans la réponse à un message écrit : `ctx.account.propose_link()` (Technas envoie
le code juste après la réponse, et tient toute la suite), `ctx.account.unlink()`. Lire : `ctx.account.linked`, `ctx.account.id` (`acc_…`, le même partout),
`ctx.account.channels`, `ctx.account.available`. `available` faux veut dire « pas ouvert par Technas, ou illisible », jamais « pas relié » : ne
rien dire à la personne. Le code du bot ne voit ni le code de liaison ni l'identifiant de l'autre messagerie. Profil et état
restent ceux de chaque messagerie ; les crédits de `bot.credits`, eux, se réunissent 24 heures après la liaison (0.92.0, voir « Crédits »). Essai complet sans réseau : `bot.test_linking()` (module `technas.linking`, pour les tests seulement).
**Tout gérer** (0.70.0) : `ctx.account.manage()` ouvre l'écran de Technas (à préférer) ; `unlink(Channel.TELEGRAM)` et `unlink_all()` retirent d'autres
messageries après une confirmation de Technas. `@bot.on_account_change` reçoit `AccountChange` (`.kind`, `.channel`, `.account_id`, `.sender`), une fois
par conversation : mettre sa base à jour, rendre `None`. Essai : `play.unlink(…)`, `play.unlink_all(…)`, `play.link_another(…)`, `bot.test_account_change(…)`.

### Le passage de main : `Reply.handoff`, `Team`, `technas handoffs`

```python
from technas.bot import Bot, Context, Message, Reply, Team

bot = Bot("accueil", fallback="Un instant.", team=Team(email="equipe@example.com"))


@bot.on_message
def repondre(message: Message, ctx: Context) -> Reply:
    return Reply.handoff("Je vous mets en relation avec un conseiller.")


handle = bot.handle
```

Ce que fait un passage de main (`Reply.handoff("…")`, `Say("…").handoff()` pendant un appel, une action `humain` du parcours, ou notre IA qui ne sait pas répondre), exactement :

1. La personne reçoit la phrase.
2. L'équipe est prévenue par e-mail et/ou WhatsApp aux contacts de `Bot(…, team=Team(email="…", whatsapp="+228…", notify=Notify.BOTH))` (un contact au moins ; `whatsapp` : chiffres, 8 à 15, `+` facultatif, `BotError` sinon ; `Notify.BOTH` par défaut, les deux moyens, ou `Notify.FIRST`, le premier qui marche : WhatsApp d'abord, sinon e-mail ; jamais une chaîne brute). WhatsApp ne part que si la fenêtre de 24 h est ouverte entre le numéro de l'équipe et la ligne du bot, sinon l'avis part par e-mail ; chaque jour le bot envoie à ce numéro un récapitulatif des renvois et demande une réponse (un mot suffit) pour garder la fenêtre ouverte. L'équipe répond à l'e-mail d'avis ou cite l'avis sur WhatsApp : le bot transmet la réponse à la personne (« Réponse de l'équipe : … ») et reprend la main ; le lien wa.me permet aussi d'écrire à la personne depuis son propre numéro. Contenu de l'avis : prénom, numéro, ce que la personne a écrit, lien pour lui répondre sur WhatsApp, comment rendre la main. 30 messages par heure et par compte au plus. **Sans `team`, l'e-mail part au titulaire du compte** (l'adresse avec laquelle il se connecte à la Technas Console) : proposez quand même d'ajouter `team` avec une boîte que l'équipe lit vraiment, le titulaire n'est pas toujours celui qui répond aux clients. **Quand personne ne peut être prévenu** (ni `team`, ni titulaire joignable), il n'y a pas de passage de main : notre IA dit qu'elle n'a pas la réponse et laisse la personne poser une autre question ; un `Reply.handoff` envoie sa phrase telle quelle, mais le bot ne se tait pas. `Team(email=…)` valide l'adresse à la construction (`BotError` sinon) ; une seule adresse, une boîte partagée pour plusieurs personnes.
3. Le bot ne répond plus à CETTE personne (les autres ne sont pas touchées) pendant `silence` (2 heures par défaut ; `timedelta(0)` : jamais de silence), ou jusqu'à ce que l'équipe rende la main. `Team(…, silence=timedelta(minutes=30))` : un `datetime.timedelta` de 0 à 24 h, à la minute près, rien d'autre (un nombre, un texte ou des secondes en trop : `BotError`) ; manifeste `equipe.silence_min` en minutes, omis quand absent ; `timedelta(0)` : l'équipe est prévenue, le bot ne se tait jamais. Juste après le renvoi, la personne reçoit un bouton « Continuer ici » (dans sa langue : `langue` de son profil, sinon `langue` du manifeste) qui rend la main au bot tout de suite ; l'équipe reste prévenue. Ce qu'elle écrit entre-temps est gardé (20 messages) et transmis à l'équipe par e-mail.
4. La main revient au bot : `technas handback +22890000001` (ou `t.functions.hand_back(number)`), quand la personne choisit « Continuer ici », ou seule au bout de `silence`.

- **Une panne n'est pas un passage de main** : code qui plante ou traîne → la personne reçoit le `fallback`, l'équipe est prévenue (le même e-mail dit « a failure »), mais le bot ne se tait pas : le message suivant est rejoué.
- **Les appels vocaux restent décrochés** pendant le silence : seul l'écrit attend l'équipe.
- **Lire et rendre la main depuis le code** : `t.functions.handoffs()` rend un `Handoffs` (se parcourt comme une liste ; `.team` : quelqu'un est prévenu, l'adresse déclarée ou sinon le titulaire du compte ; `.pause` : durée du silence en secondes ; `.waiting` : ceux pour qui le bot se tait). Chaque `Handoff` : `.number`, `.at` (un `datetime`), `.by` (`HandoffBy.BOT`, `HandoffBy.AI`, `HandoffBy.CALL`, `HandoffBy.FAILURE`, importés de `technas.functions`), `.said`, `.silent_for` (secondes, 0 : le bot répond), `.waiting`, `.since` (ses messages suivants : `.at`, `.said`). `t.functions.hand_back(number)` rend `True` (ou `False` : le bot lui répondait déjà), `t.functions.hand_back_all()` rend le nombre de personnes rendues au bot. N'écrivez jamais la durée du silence en dur : lisez `handoffs().pause`.
- **Sur la machine** : `technas check` écrit la ligne `team` (l'adresse, ou en jaune `none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads` ; avec `silence` : `, silent 30 min` ou `, never silent` à la fin) ; `technas run` écrit sous un passage de main ce qui suit en production ; `technas chat` simule le silence (`/handback` rend la main).

### Les paquets et `ctx.technas`

- Sur le serveur : Python 3.13 (Node 22), Linux x86_64, 128 Mo, rien d'installé. `technas deploy` et `technas check` installent `requirements.txt` DANS l'archive, en roues prêtes pour le serveur (gardées dans `.technas/deps/` ; `--no-cache` réinstalle). Un paquet sans roue pour Linux x86_64 et Python 3.13 est refusé, avec son nom : épinglez une version qui en publie une. `technas run` se sert des paquets de l'environnement local.
- Sans `sdk=True`, le code hébergé n'a que `technas.bot` : n'importez rien d'autre de `technas`.
- `Bot(…, sdk=True)` met le SDK entier dans l'archive : `ctx.technas` est le client `Technas` déjà connecté (`ctx.technas.pay.payments.create(amount=Money(5000, Currency.XOF), customer=Customer(…), …)`, avec `from technas.pay import Currency, Customer, Money`, `ctx.technas.llm.chat(…)`, `ctx.technas.whatsapp…`). `technas deploy` pose alors lui-même la clé en secret `TECHNAS_SECRET` du bot et le dit en une ligne (`--no-key` pour refuser ; la valeur n'est jamais affichée). Chaque appel compte comme un appel du compte : mêmes quotas, mêmes crédits. En local, `technas run` prend le `TECHNAS_SECRET` du terminal (une clé `tps_test_…`) ; dans un essai, `bot.test_message(…, technas=faux)`.

### Les deux actions du parcours

| Vous voulez | Vous écrivez | Ce qui se passe |
|---|---|---|
| Le code répond lui-même | `reply_with_function(bot)` ou `reply_with_function("suivi_commande")` | `@bot.on_message` reçoit le message et rend la réponse ; aucun modèle, aucun crédit IA |
| L'IA répond et appelle les outils du code | `ai_with_functions(bot)` ou `ai_with_functions("suivi_commande")` | l'IA voit chaque `@bot.tool` sous le nom `fn__<outil>` et l'appelle |

`from technas.whatsapp import reply_with_function, ai_with_functions`.

### Appels vocaux

**L'utilisateur veut que son bot réponde quand on appelle son numéro WhatsApp → faites ceci, et dites-lui ce qui suit.** Les appels vocaux sont **ouverts compte par compte par Technas** : tant que son compte n'est pas ouvert, aucun appel n'arrive au bot. Écrivez les fonctions, essayez-les sur la machine, puis dites-lui de demander l'ouverture des appels sur son numéro. Ne prétendez pas avoir passé un appel.

```python
# bot.py
from typing import Optional

from technas.bot import Bot, CallEnd, CallKeys, CallStart, CallTurn, Context, Reply, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_start
def decrocher(call: CallStart, ctx: Context) -> Say:
    return Say("Bonjour, vous êtes bien à la boutique. Je vous écoute.")              # l'accueil : 3 à 400 signes

@bot.on_call_speech
def ecouter(turn: CallTurn, ctx: Context) -> Say:                       # turn.text : ce que la personne vient de dire
    if "conseiller" in turn.text.lower():
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()  # termine l'appel, prévient l'équipe
    if "au revoir" in turn.text.lower():
        return Say("Merci, à bientôt.").hangup()                         # le dit, puis raccroche
    return (Say("Votre commande part demain.")                           # 600 signes au plus, jamais vide
            .text("Le suivi de votre commande :")                        # envoyés sur WhatsApp pendant l'appel
            .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))

@bot.on_call_keys
def touches(entry: CallKeys, ctx: Context) -> Say:                      # la personne a tapé des touches
    if entry.keys == "0":                                               # entry.keys : "1234", sans le # final
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()
    if not entry.digits:
        return Say("Pour une commande, le 1 ; ou votre numéro de commande, puis dièse.")   # l'invite du clavier
    return Say(f"La commande {entry.digits} part demain.")              # le même Say que on_call_speech

@bot.on_call_end
def apres(call: CallEnd, ctx: Context) -> Optional[Reply]:              # call.reason, .duration, .turns, .transcript
    return Reply.text(f"Merci pour votre appel ({call.duration} s).")    # envoyé sur WhatsApp ; None n'envoie rien

handle = bot.handle
```

Règles à tenir :

- **`Say("…")`** est ce que dit la voix : 1 à 600 signes, jamais vide (un appel n'est jamais muet). `.text(…)` et `.link(…)` envoient des messages WhatsApp à l'appelant pendant l'appel (3 au plus, 2 liens). `.hangup()` et `.handoff()` terminent l'appel : rien ne les suit. Pas de choix dans un appel. Rendre un `str` vaut `Say(str)`.
- **`@bot.on_call_start`** rend l'accueil, une seule phrase de 3 à 400 signes (facultatif : Technas a un accueil par défaut). **`@bot.on_call_speech`** est obligatoire dès qu'une fonction d'appel est déclarée (sauf avec `calls=Calls.AI`). **`@bot.on_call_keys`** (facultatif) reçoit les touches tapées au clavier et rend un `Say`, comme `@bot.on_call_speech` ; sans lui, les touches n'arrivent à personne. **`@bot.on_call_end`** rend `None` ou un `Reply` de 3 textes et liens au plus.
- **La caméra en appel vidéo** (0.79.0) : `@bot.on_call_video(every=5)` (`from technas.bot import CallVideo` ; `every` de 1 à 60 secondes, 5 sans réglage, refusé hors bornes dès la déclaration) remet une image de la caméra de l'appelant : `def watch(image: CallVideo, ctx: Context) -> Optional[Say]`, avec `image.data` (octets d'un JPEG), `image.width`, `image.height`, `image.at` (secondes depuis le début de l'appel). En appel vidéo seulement, jamais en appel audio, sur un canal qui porte la caméra (Technas Chat aujourd'hui), et seulement si la personne a accepté avant l'appel que le bot voie sa caméra. Une image à la fois : la suivante est sautée tant que la fonction n'a pas rendu. Rendre `None` (cas normal), un `Say` (la voix le dit) ou `Say("…").hangup()` ; tout le reste (`.handoff()`, menu, direct, fichier, message écrit) est refusé. Exige `@bot.on_call_speech` ou `calls=Calls.AI`. **L'image est une donnée personnelle : ne jamais la journaliser, ne jamais la mettre dans `ctx.state`, ne pas la garder plus longtemps que nécessaire** ; `repr(image)` ne la montre jamais. Essai : `bot.test_call_video(Path("face.jpg").read_bytes(), at=12.5)` rend un `Watched` (`.say` vaut `None` quand le bot n'a fait que regarder), `technas run . --call-video face.jpg --video-at 12.5`, `call_video_event(jpeg)`.
- **La caméra coupée ou rallumée** (0.82.0) : `@bot.on_call_camera` (`from technas.bot import CallCamera`) prévient le code quand l'appelant coupe ou rallume sa caméra pendant un appel vidéo : `def camera_changed(camera: CallCamera, ctx: Context) -> Optional[Say]`, avec `camera.on` (`False` : coupée ; `True` : rallumée) et `camera.at` (secondes depuis le début de l'appel). Ce n'est pas un tour de conversation. Rendre `None`, un `Say` (la voix le dit) ou `Say("…").hangup()` ; tout le reste (`.handoff()`, menu, direct, fichier, message écrit) est refusé. Exige `@bot.on_call_speech` ou `calls=Calls.AI`, pas `@bot.on_call_video`. Essai : `bot.test_call_camera(on=False, at=12.5)` rend un `Watched`, `technas run . --call-camera off --camera-at 12.5`, `call_camera_event(False)`.
- **Le micro coupé ou rouvert** (0.88.0) : `@bot.on_call_microphone` (`from technas.bot import CallMicrophone`) prévient le code quand l'appelant coupe ou rouvre son micro, dans tout appel, audio ou vidéo : `def microphone_changed(microphone: CallMicrophone, ctx: Context) -> Optional[Say]`, avec `microphone.on` (`False` : coupé ; `True` : rouvert) et `microphone.at` (secondes depuis le début de l'appel). Ce n'est pas un tour de conversation. Rendre `None`, un `Say` (la voix le dit) ou `Say("…").hangup()` ; tout le reste (`.handoff()`, menu, direct, fichier, message écrit) est refusé. Exige `@bot.on_call_speech` ou `calls=Calls.AI`, et rien de la caméra (ni `@bot.on_call_video` ni `@bot.on_call_camera`). Tant que le micro est coupé, l'appelant ne dit rien : aucun `@bot.on_call_speech` n'arrive. Essai : `bot.test_call_microphone(on=False, at=12.5)` rend un `Watched`, `technas run . --call-microphone off --microphone-at 12.5`, `call_microphone_event(False)`.
- **Une image dans la vidéo de l'appel, montrée par le bot** (0.90.0) : sans serveur ni flux. `bot.call_show()` une fois (le manifeste liste `call.show`, qui exige un gestionnaire d'appel), puis `Say("…").show(url)` sur toute réponse d'appel sauf `@bot.on_call_end` : Technas va chercher l'image et la montre à la place du visage de l'assistant. Elle RESTE jusqu'au prochain `.show(url)`, à `.show(None)` (le visage revient) ou à la fin de l'appel ; `.show(url, seconds=20)` l'enlève seule (entier de 1 à 600), un nouveau `.show` annule le compte, pas de pile. `Say.show(url)` seul montre sans rien dire (accepté aussi après une image de la caméra, un changement de caméra ou de micro, une parole coupée, un rappel joué en appel). Chaque événement d'appel porte `can_show` (`call.can_show`, `turn.can_show`, `entry.can_show`, `due.can_show`…) : `True` seulement en appel vidéo de Technas Chat ; ailleurs `.show(…)` est ignoré sans erreur, TOUJOURS tester `can_show` pour dire la même chose en mots. `url` : `https://` public, nom de domaine, port 443, JPEG/PNG/WebP/GIF, 10 Mo au plus, aucune redirection suivie ; le lien de `ctx.media.put` convient ; jamais l'adresse dans un journal. `.show(…)` sans `bot.call_show()` lève une `ReplyError` qui dit quoi écrire. Fil : `montrer: {"url", "secondes"}` ou `montrer: false`. Essai : `bot.test_call_speech("…", can_show=True).say.shown` (un `Show`, `False`, ou `None`), `call_speech_event("…", can_show=True)`, `technas run . --call-speech "…" --can-show`.
- **Le canevas : l'écran d'un appel dessiné depuis le code** (0.93.0, `technas.canvas`) : à la place d'une adresse, `Say("…").show(canvas)` ; le bot décrit l'écran en objets typés, Technas le dessine (aucune image à fabriquer, aucune police, aucun serveur). Exige `bot.call_show()` ; `can_show` vaut pareil. `from technas.canvas import Canvas, Text, Box, Circle, Image, Clock, Bar, Align, Weight, Fit, ClockFormat, Shown, ExamQuestion, ExamPanel, ExamStyle, ExamLabels`. TOUJOURS des objets et des constantes, JAMAIS un dictionnaire ni une chaîne libre (`ReplyError` qui dit quoi écrire). `Canvas(width=720, height=720, background="#000000", items=[…])` : côtés pairs de 240 à 720, de 1 à 80 objets (jamais un canevas vide : pour un écran uni, une `Box` de la taille du canevas) dont au plus 4 images et 6 horloges ou barres, 16 000 octets ; dessinés dans l'ordre de la liste. `Text(text, x=, y=, size=32, color="#FFFFFF", weight=Weight.SEMIBOLD, align=Align.LEFT, width=None, max_lines=1, min_size=None)` (300 signes ; un texte qui peut être long prend `width`, `max_lines`, `min_size` : mis à la ligne, réduit, puis coupé ; JAMAIS deux textes côte à côte en devinant une largeur), `Box(x=, y=, width=, height=, color=, radius=0)`, `Circle(x=, y=, radius=, color=)` (x, y : le centre ; rayon de 1 à 360), `Image(url, x=, y=, width=, height=, fit=Fit.CONTAIN, radius=0)`, `Clock.remaining(seconds, x=, y=, …, format=ClockFormat.MINUTES, alert_below=None, alert_color=None)` (décompte, 1 à 3600), `Clock.elapsed(start=0, x=, y=, …)` (compte), `Bar.remaining(seconds, x=, y=, width=, height=, color=, track=, radius=0, elapsed=0)` (se vide), `Bar.elapsed(…)` (se remplit). Horloges et barres BOUGENT seules : ne rien renvoyer chaque seconde. `ClockFormat.MINUTES` écrit `00:05`, `ClockFormat.SECONDS` écrit `5 s` (unité dessinée par Technas), `ClockFormat.NUMBER` écrit `5` ; l'étiquette (« Il reste ») est un `Text` à part. Gabarits : `ExamQuestion(number=3, total=10, text="…", choices=["Lomé", "Accra", "Cotonou"], shown=Shown.TEXT, seconds=20, elapsed=95)` (2 à 4 réponses ; `seconds=None` : ni horloge du temps restant ni barre ; `elapsed=None` : pas d'horloge depuis le début ; alerte sous 7 s), `Shown.LISTEN` n'écrit RIEN de la question ni des réponses (seulement les touches), `Shown.PICTURE` exige `picture=` (adresse `https://` ou `Image`) et écrit les réponses avec `write_choices=True` ; `ExamPanel("Examen fini", ["8 sur 10"])` ; `ExamLabels.FRENCH` / `ExamLabels.ENGLISH` / `ExamLabels(number="Question {number} / {total}")`, `ExamStyle(accent="#F2B441")` ; `.canvas()` rend le `Canvas` du gabarit. `.show(canvas, seconds=20)` l'enlève seul, `.show(None)` aussi. Fil : `montrer: {"canevas": {"largeur", "hauteur", "fond", "elements"}, "secondes"}`, jamais avec `url`. Le module voyage dans l'archive du bot qui l'importe. Essai : `bot.test_call_speech("…", can_show=True).say.shown.canvas`.
- **Les groupes de Technas Chat** (0.91.0) : `bot.group_chats()` une fois (éteint sans cette ligne ; le manifeste liste `technas_chat.groups`, qui exige `Channel.TECHNAS_CHAT` et un gestionnaire de messages). Dans un groupe le bot ne reçoit QUE ce qui lui est adressé, et `message.group` (un `GroupChat`, `None` en privé ; `from technas.bot import Addressed, GroupChat`) le dit : `.id` (`tcg-` puis un UUID), `.name`, `.size`, `.addressed` (`Addressed.MENTION` : il est nommé ; `Addressed.REPLY` : on répond à l'un de ses messages ; `Addressed.CHOICE` : un de ses boutons est touché). `message.sender` et `message.name` sont la personne qui a écrit ; la réponse part dans le groupe en citant son message ; `ctx.state` est l'état du GROUPE (partagé, un tour à la fois), profil et limites ceux de l'auteur. Jamais de dict : l'essai prend un objet, `bot.test_message("@dodokpo défi", channel=Channel.TECHNAS_CHAT, group=GroupChat(name="Classe B1", size=12))`. Sur Technas Chat seulement ; pas encore ouvert partout (dépôt refusé là où il ne l'est pas).
- **Dans un groupe : visible par une seule personne** (0.97.0) : `reply.only_to_sender(notice="…")` montre ce que la réponse contient JUSQUE-LÀ dans le fil du groupe, à la personne qui vient d'écrire et à elle seule (« Visible par toi seul ») ; les autres ne la reçoivent pas ; ce qui suit part au groupe. Boutons silencieux, aucune notification, pas de `.keep`. `message.group.can_show_to_sender` : `True`, `False` (pas pour elle) ou `None` (Technas plus ancien) ; si ce n'est pas `True`, tout part en privé comme `.privately()`, jamais au groupe. `Audience.SENDER`, `turn.reply.to_sender`. Essai : `GroupChat(…, can_show_to_sender=True)`.
- **Dans un groupe : privé, boutons silencieux, message remplacé** (0.94.0) : `from technas.bot import Audience, GroupChat, Handle`. `message.group.sender_is_admin` et `message.group.can_reach_privately` (dits par Technas, `False` sinon). `reply.privately(notice="…")` envoie ce que la réponse contient JUSQUE-LÀ à la personne qui vient d'écrire, en privé, et à elle seule ; ce qui suit part dans le groupe ; `notice` (200 signes) est la phrase laissée au groupe (sans elle Technas écrit la sienne). Le code dit OÙ, Technas sait QUI : aucune méthode ne prend une personne, un numéro ou un groupe. `reply.audiences` : un `Audience.GROUP` ou `Audience.PRIVATE` par partie. `Reply.choices("…", a="A", silent=True)` : le toucher va au bot sans rien écrire dans le groupe. `Reply.close_group()` / `Reply.open_group()` (seuls ou chaînés) : seul le bot écrit entre les deux, uniquement dans un tour dont l'auteur est admin. `reply.keep(Handle("question-3"))` garde le premier message, `ctx.update(Handle("question-3"), Reply.text("…"))` le remplace (UN texte ou une question, 5 par tour, 20 poignées par conversation, 24 h) ; un gestionnaire peut alors rendre `None` (la modification est toute la réponse). `ctx.can_update` : `True` sur Technas Chat seulement ; ailleurs un essai refuse `ctx.update` avec une phrase, en service rien n'est envoyé et le tour continue : écrire `if ctx.can_update:`. Hors d'un groupe (privé, WhatsApp, Telegram…) tout cela est ignoré sans exception : le même code sert partout. Essai : `bot.test_message("@dodokpo", channel=Channel.TECHNAS_CHAT, group=GroupChat(name="Classe B1", size=12, sender_is_admin=True, can_reach_privately=True))`, puis `turn.reply.private`, `turn.reply.group`, `turn.reply.notice`, `turn.reply.silent`, `turn.reply.closes_group`, `turn.reply.kept`, `turn.updates`. Limite : `Limit.GROUP_TURNS_PER_HOUR` (30 tours par heure et par groupe). Boutons silencieux : `Limit.GROUP_TAPS_PER_PERSON_HOUR` (60) et `Limit.GROUP_TAPS_PER_DAY` (20 000 par compte).
- **L'appel d'un groupe** (0.95.0) : `from technas.bot import CallGroup, Participant`. `bot.group_calls()` une fois (avec `bot.group_chats()` et `@bot.on_call_speech` ; éteint sans cette ligne ; le manifeste liste `technas_chat.group_calls`) : un admin du groupe peut alors inviter le bot dans l'appel du groupe. Chaque événement d'appel dit `group` (`CallGroup` : `id`, `name`, `size`) et `participants` (tuple de `Participant` : `id` en `tc-…`, `name`, `camera`) ; `CallTurn` et `CallKeys` disent `speaker`, qui vient de parler ou de taper : Technas le dit, le code jamais. Le bot entend UNE personne à la fois : l'admin qui l'a invité d'abord, puis celle de `Say(…).listen_to(participant)` ; `turn.next_participant()` fait le tour du groupe (`None` s'il n'y a personne d'autre, et `.listen_to(None)` ne change rien) ; `Say(…).listen_to_nobody()` n'écoute personne, les touches de tous arrivent toujours à `@bot.on_call_keys`. **Aucune caméra ne sort d'un appel de groupe**, pas même celle de l'admin qui a invité : `Participant.camera` vaut `False`, `@bot.on_call_video` ne reçoit rien, et `bot.call_stream` ne donne que le son de cet admin, jamais celui des autres. `CallEnd.participants` porte les `turns` de chacun ; compter par personne sous `participant.id`. Dans un appel à deux et sur tout autre canal : `group` vaut `None`, `participants` est vide, `speaker` vaut `None`, `.listen_to(…)` est ignoré sans exception. **Qui paie, qui reçoit l'écrit** : dans un tour de parole ou de touches, `ctx.credits` et les limites sont ceux de la personne qui parle (`speaker`), pas de l'admin qui a invité ; ce que le tour écrit part chez elle en privé, jamais dans le groupe, et sans discussion privée avec le bot elle reçoit dans le groupe le bouton « Recevoir en privé », pour elle seule (24 h). Au début et à la fin de l'appel (pas de `speaker`) : l'admin qui a invité.
- **La parole de l'assistant coupée par l'appelant** (0.89.0) : `@bot.on_call_interrupted` (`from technas.bot import CallInterrupted`) prévient le code quand l'appelant coupe la parole de l'assistant, en parlant par-dessus ou par une touche, dans tout appel : `def cut_off(interrupted: CallInterrupted, ctx: Context) -> Optional[Say]`, avec `interrupted.at` (secondes depuis le début de l'appel). C'est un moment, pas un état, et ce n'est pas un tour de conversation : ce que dit l'appelant arrive ensuite dans `@bot.on_call_speech`. Rendre `None` (cas normal), un `Say` (la voix le dit) ou `Say("…").hangup()` ; tout le reste (`.handoff()`, menu, direct, fichier, message écrit) est refusé. Exige `@bot.on_call_speech` ou `calls=Calls.AI`, et ni la caméra ni `bot.call_stream`. Essai : `bot.test_call_interrupted(at=12.5)` rend un `Watched`, `technas run . --call-interrupted --interrupted-at 12.5`, `call_interrupted_event(at=12.5)`.
- **Le flux d'un appel en direct, lu par le serveur de l'utilisateur** (0.84.0) : `bot.call_stream(audio=True, video=False, fps=5, announce=None)` (au moins un de `audio` et `video` ; `fps` : images par seconde, 1 à 15 ; appelé une fois ; exige `@bot.on_call_start`, et `@bot.on_call_speech` ou `calls=Calls.AI` ; pas encore ouvert partout : là où il ne l'est pas, le déploiement est refusé). Au décroché, `@bot.on_call_start` reçoit `call.stream` (`from technas.bot import CallStream` ; `None` sans `bot.call_stream`) : `url`, `secret`, `audio`, `video` (`True` seulement en appel vidéo sur Technas Chat, la personne ayant accepté que le bot voie sa caméra), `fps`. Le code du bot donne `url` et `secret` au serveur de l'utilisateur dans le corps d'une requête : `httpx.post(MON_SERVEUR, json={"url": call.stream.url, "secret": call.stream.secret}, timeout=2)`. **L'appelant est toujours prévenu, par Technas : quand le serveur se connecte pour de vrai, un son court puis une phrase de Technas dans la langue de l'appel ; aucun octet ne part avant sa fin ; `announce="…"` est obsolète (accepté avec un avertissement, jamais dit : le bot parle dans son accueil), l'annonce est obligatoire.** **Un seul client par appel** : le premier garde la place, un autre reçoit `StreamTaken` ; après une coupure, rappeler `connect(url, secret)` du même processus, ou `connect(url, secret, resume=stream.resume_token)` d'un autre ; arrêté par une personne ou par le bot : la boucle finit, `stream.stopped`, `stream.stopped_by`, puis `StreamStopped`. `@bot.on_call_stream` reçoit un `CallStreamChange` (`state` : `CallStreamState.CONNECTED`, `DISCONNECTED`, `REFUSED`, `STOPPED` ; `reason` : `CallStreamEnd` ; `duration` ; `resumed`) ; `change.stream.close()`, `call.stream.close()` et `turn.stream.close()` mettent fin à la transmission. Essai : `bot.test_call_stream(CallStreamState.STOPPED)`, `technas run . --call-stream-state stopped`. **Le secret ne s'affiche jamais** (`repr`, `str` et `ctx.log` écrivent `***`) et ne va jamais dans une adresse : il part dans l'en-tête `Authorization: Bearer` du WebSocket, suivi du secret. Sur le serveur (jamais dans le bot hébergé), `pip install "technas[stream]"` puis `from technas.stream import connect, Audio, Video, Camera` : `async with connect(url, secret) as stream:` puis `async for frame in stream:` rend des `Audio(pcm, at_ms)` (PCM 16 bits signé petit-boutiste, mono, 16 000 Hz, 20 ms, 640 octets), `Video(jpeg, at_ms)` (un JPEG entier) et `Camera(on, at_ms)` jusqu'à la fin de l'appel, ainsi que `Microphone(on, at_ms)` (0.88.0 ; trame de type 5 : l'état du micro de l'appelant, redit à chaque lecteur qui se connecte puis à chaque changement ; `on` vaut `False` quand il est coupé, et **tant qu'il est coupé Technas n'envoie aucun son, aucune trame `Audio` avant `Microphone(on=True)`** : ce silence est celui de l'appelant, pas un flux cassé ; dans un test, `replay(microphone_off=(2, 3))`) ; `Interrupted(at_ms)` (0.89.0 ; trame de type 6, sans charge : l'appelant a coupé la parole de l'assistant, en parlant par-dessus ou par une touche ; une trame à chaque fois, même sans le son de l'appelant, jamais pendant l'annonce, jamais redite à un lecteur qui se connecte plus tard ; **quand elle arrive, Technas a déjà jeté le son envoyé par le serveur et pas encore joué : cesser d'envoyer la suite de la phrase** ; `bot.call_stream(send_audio=True, interruptible=False)` laisse ce son jouer, la trame arrive quand même et `stream.flush()` le jette toujours ; `interruptible=False` sans `send_audio=True` est refusé ; dans un test, `replay(interrupted_at=2.5)`) ; `stream.format` dit ce que portent les trames ; `StreamRefused` (flux inconnu ou fini, mauvais secret : ne pas réessayer), `StreamError` (`code` : `unavailable`, `closed`, `invalid_frame`, `not_installed`, `invalid_request`, `not_granted`, `certificates`) ; sur un vrai appel, `call.stream` peut valoir `None` même pour un bot qui déclare un flux, le son commence après l'annonce (premier instant au-dessus de 0), une trame `Camera` dit l'état courant (redit à chaque nouveau lecteur), rien n'est gardé pour un lecteur qui arrive tard, une connexion refusée veut dire pas de flux pour cet appel (ne jamais la réessayer en boucle) ; un seul lecteur à la fois ; `decode(frame)` lit une trame sans réseau. Le son et les images montrent une personne : ne jamais les journaliser. Essai sans appel : `technas run . --call-stream [--stream-audio hello.wav] [--stream-video face.jpg] [--stream-seconds 10] [--stream-port 8788]` sert le même flux sur cette machine et joue `@bot.on_call_start` avec son `url` et son `secret` ; dans un test, `async with replay(video=True, seconds=2) as played:` (`played.url`, `played.secret`) ; `bot.test_call_start()` offre une adresse que personne ne sert. **Le serveur de l'utilisateur peut aussi parler et montrer des images dans l'appel** (0.87.0), sur la même connexion : `bot.call_stream(send_audio=True)` (son joué comme la voix de l'assistant), `bot.call_stream(send_video=True)` (images montrées comme sa vidéo, en appel vidéo sur Technas Chat seulement) ; `call.stream.send.audio` et `call.stream.send.video` disent ce que Technas accorde pour chaque appel (`False` sans déclaration), `stream.format.send` le redit sur la connexion (`None` pour ce qui n'est pas pris). **`audio` vaut `True` quand on ne l'écrit pas, avec `send_audio` aussi : le bot écoute alors et l'annonce est dite ; un bot dont le serveur ne fait que parler écrit `bot.call_stream(audio=False, send_audio=True)`**, et `call.stream` vaut alors `None` sur un appel où rien n'est accordé. Sur le serveur : `await stream.send_audio(pcm)` (PCM 16 bits signé petit-boutiste, mono, 16 000 Hz, 640 octets au moins, nombre pair ; un tampon plus long est découpé en trames de 20 ms et envoyé à la cadence d'un appel avec une seconde d'avance au plus, car Technas jette sans rien dire ce qui dépasse 1,5 fois la cadence avec 3 s d'avance ; un seul `send_audio` à la fois), `await stream.send_video(jpeg)` (un JPEG entier, qui commence par `FF D8`, 300 000 octets au plus, 15 par seconde au plus), `await stream.flush()` (jette le son envoyé et pas encore joué ; arrête un `send_audio` en cours ; du son envoyé juste avant peut ne jamais être joué). Refus sur le serveur, avant tout envoi, par `StreamError` : `not_granted` (sens non accordé pour cet appel), `invalid_frame` (demi-échantillon, moins de 20 ms, pas un JPEG, image trop lourde), `closed`. Ne jamais compter sur : les toutes premières trames (rien n'est gardé avant que la voix soit là, ni pendant qu'une connexion en remplace une autre), le son envoyé pendant que l'assistant dit autre chose (il attend la fin de la phrase, 3 s au plus), le son en cours quand l'appelant coupe la parole (la trame `Interrupted` le dit). Essai sans appel : `technas run . --call-stream` prend ce que le serveur envoie avec les bornes de Technas et le compte (`received`) ; dans un test, `replay(send_audio=True, send_video=True)` puis `played.received_audio_frames`, `played.received_images`, `played.received_flushes`, `played.received_ignored`, `played.received_dropped`. `StreamError` de code `certificates` : ce Python n'a pas pu vérifier le certificat de l'adresse (Python de python.org sous macOS, sans certificats) ; Technas n'est pas en panne, `pip install "technas[stream]"` installe `certifi`, que `connect` emploie.
- `CallStart` : `.id`, `.sender`, `.country`, `.language`. `CallTurn` : `.text`, `.turn`, `.elapsed` (secondes), `.id`, `.sender`, `.country`, `.language`. `CallKeys` : `.keys` (`0-9` et `*`, dans l'ordre, 32 au plus, SANS le `#` qui a fini la saisie ; un `#` seul donne `""`), `.end` (`KeysEnd.TERMINATOR` : `#` ; `KeysEnd.TIMEOUT` : 3 secondes sans touche ; `KeysEnd.MAX` : 32 touches), `.digits`, `.turn` (compté avec les tours de parole), `.elapsed`, `.id`, `.sender`. **Ne journalisez jamais `entry.keys`** (un code, un numéro de carte) : journalisez `len(entry.keys)`. `CallEnd` : `.reason` (`hangup`, `silence`, `bot`, `handoff`, `limit`, `error`), `.duration`, `.turns`, `.transcript` (des `Line(who, text)`), `.id`, `.sender`.
- `ctx.state` est la même mémoire que pour les messages écrits ; `ctx.secret`, `ctx.now()` et `ctx.technas` marchent comme dans `@bot.on_message`.
- Un bot qui répond aux appels a un `timeout` de 6 secondes au plus. Un seul bot par compte répond aux appels.
- **Deux modes d'appel** : `Bot("accueil", calls=Calls.CODE)` (ou rien) : le code répond à chaque tour dans `@bot.on_call_speech` ; à choisir quand l'appel suit un chemin écrit (menu, numéro à lire, script). `Bot("accueil", calls=Calls.AI)` (`from technas.bot import Calls`) : notre IA mène l'appel avec les outils `@bot.tool` du bot, déclarés une seule fois pour l'écrit et pour la voix ; à choisir quand les personnes posent des questions ouvertes. En mode `Calls.AI` : au moins un outil ou `bot.instructions(…)`, les 8 mêmes outils au plus qu'à l'écrit (plus notre passage à l'équipe), pas de `@bot.on_call_speech` (`technas check` refuse le premier et le dernier cas) ; `@bot.on_call_start`, `@bot.on_call_keys` (le code répond aux touches, notre IA dit ce qu'il rend) et `@bot.on_call_end` restent facultatifs ; un appel se paie en crédits IA du compte, comme l'écrit, sous le même plafond du jour : IA éteinte ou crédits épuisés, la voix dit le `fallback` du bot et raccroche, et l'équipe est prévenue comme pour une panne ; les consignes du bot sont AJOUTÉES à celles de Technas, jamais à leur place ; `@bot.on_tool_call` garde chaque outil (pendant un appel, `call.text` est ce que la personne vient de dire) ; les liens d'un `ToolResult` partent sur WhatsApp pendant l'appel ; notre IA passe d'elle-même la personne à l'équipe quand elle ne peut pas aider ; 40 appels d'outil par appel au plus. En local un outil se joue comme toujours (`technas run . --tool etat_commande --arg numero=42`) ; la voix elle-même n'est pas simulée. Manifeste : `"appels": {"mode": "ia"}`, absent en mode code.
- **Bulles jointes** (0.40.0) : Meta facture chaque bulle envoyée. Tous les textes d'une réponse partent déjà en UNE bulle ; avec `Bubbles.JOINED`, ils vont DANS la bulle des boutons ou du lien qui suit : `Reply.text("Bravo !").choices("Question 2 ?", a="A", b="B")` fait une bulle au lieu de deux, mêmes mots. Une fois pour le bot (`Bot(…, bubbles=Bubbles.JOINED)`), pour un tour (`ctx.bubbles = Bubbles(ctx.settings["bulles"])`, pour le changer sans redéployer) ou pour une réponse (`reply.with_bubbles(Bubbles.SEPARATE)`) : la réponse l'emporte sur le tour, le tour sur le bot ; rien de posé : `Bubbles.SEPARATE`, comme avant. Une image, une vidéo ou un document sans légende qui vient en premier prend les textes en légende. Rien ne se perd : au-delà de 1 000 signes, ou devant un audio, une carte ou un fichier déjà légendé, Technas envoie des bulles séparées et son journal le dit. `turn.bubbles_sent` compte les bulles d'un essai, comme Technas les envoie.
- **Une bulle par texte** (0.86.0) : sans rien demander, tous les textes d'une réponse arrivent en UN message (une ligne vide entre eux). `Bubbles.PER_TEXT` envoie un message PAR texte, dans l'ordre écrit, puis les liens, fichiers et la question : `Reply.text("Voici ton lien.").text("Transfère ce message : …").with_bubbles(Bubbles.PER_TEXT)` fait deux messages, le second prêt à transférer. Mêmes trois endroits que `JOINED` (bot, tour, réponse). Chaque message est facturé par Meta et compte dans l'enveloppe du compte ; un passage à l'équipe reste un seul message. `turn.bubbles_sent` le compte.
- **Fiche du bot** (0.47.0, `technas.listing`) : ce qu'un magasin de bots montre du vôtre, déclaré en objets, jamais en JSON. `from technas.listing import Listing, Texts, Price, PriceUnit, Category, Publisher`, puis `bot.listing(Listing(slug="mon-bot", name="Mon bot", icon="https://example.com/icone.png", tagline=Texts(fr=…, en=…, pt=…, es=…, de=…, it=…), description=Texts(fr=…, en=…, pt=…, es=…, de=…, it=…), category=Category.EDUCATION, prices=[Price(500, "XOF", per=PriceUnit.MONTH, countries=[Country.TG])], countries=[Country.TG, Country.BJ], publisher=Publisher("Ma société", website="https://example.com", email="bonjour@example.com")))`. `slug` : le nom public du bot dans son adresse (3 à 32 signes : une minuscule, puis minuscules, chiffres ou tirets simples), unique chez Technas, au premier qui le prend. `name` : 2 à 30 signes. `icon` et `screenshots` (8 au plus) : des adresses https d'images png, jpg ou webp, sans `?`. `tagline` (10 à 80 signes, une ligne) et `description` (40 à 1 500) sont des `Texts` : les SIX langues (fr, en, pt, es, de, it), toutes obligatoires ; `Texts.same("Pack")` écrit le même mot partout. `category` : une constante de `Category` (`EDUCATION`, `SHOPPING`, `BEAUTY`, `REAL_ESTATE`, `HEALTH`, `FINANCE`, `PUBLIC_SERVICES`, `TRANSPORT`, `FOOD`, `ENTERTAINMENT`, `PRODUCTIVITY`, `JOBS`, `OTHER`). `prices` : 12 `Price(montant, devise, per=PriceUnit.…)` au plus (`ONCE`, `MESSAGE`, `MINUTE`, `SESSION`, `DAY`, `WEEK`, `MONTH`, `YEAR` ; `countries=` et `label=Texts(…)` facultatifs) ; aucun prix : le bot est gratuit (`listing.free`). `countries` : où le bot est proposé ; absent : partout. Une erreur lève `ListingError` dès la construction, avec `error.field` (la clé de `technas.json` en cause : `identifiant`, `editeur.site`…) et une phrase qui dit quoi écrire. `technas deploy` envoie la fiche (clé `fiche` du manifeste) ; `technas list` montre sous chaque bot sa fiche, son lien `wa.me`, sa page quand Technas la montre, et le QR code du lien (`--json` : `listing.qr`, que `qr_text(rows)` de `technas.functions` dessine). Sans redéployer : `t.functions.listing.get(name)` rend un `ListingState` (`listing`, `status`, `source`, `updated_at`, `link`, `qr`, `page`), `t.functions.listing.put(name, listing)` l'écrit, `t.functions.listing.remove(name)` la retire et libère son `slug` ; la Console l'édite aussi. Un déploiement ne remplace la fiche gardée par Technas que si celle du code a changé depuis le déploiement d'avant : une retouche faite dans la Console tient. 🔴 Une fiche naît en brouillon (`ListingStatus.DRAFT`) et rien dans le SDK ne la publie : le statut ne se déclare jamais (`ListingStatus.PREVIEW` : Technas montre sa page par son lien, hors de tout catalogue). Le magasin n'est pas encore ouvert au public. `listing.py` ne part dans l'archive que si le bot l'importe. En français : `bot.fiche(Fiche(…))`, `Textes`, `Prix`, `Unite`, `Categorie`, `Editeur`.
- **Crédits** (0.42.0, `technas.credits`) : vendre et dépenser des crédits en quelques lignes, sans rien recoder. `bot.credits(Credits(prices={"lecon": 5, "examen": 60}, packs=[Pack(100, cfa=500, eur=0.99)], free=[Free.daily("lecon")], messages={"examen": 84}))`, puis dans un gestionnaire `charge = ctx.credits.charge("examen")` AVANT l'activité : une gratuité s'il en reste, sinon le prix pris tout de suite (l'activité n'est jamais coupée ensuite) ; solde trop bas : `charge.ok` est faux, rien n'est pris, `charge.reply` est la réponse à envoyer (prix, solde, bouton « Acheter des crédits »). `charge.refund()` rend une seule fois. Prix changés sans redéployer (réglage `credits_prix` : `"lecon=5 examen=60"`, ou le vôtre : `Credits(price_setting="prix")`) ; avec `messages=` (les bulles qu'envoie l'activité), le prix est relevé dans le pays de la personne pour couvrir ses messages (grille Technas, Meta × 2) ; `pays=non` coupe ce plancher, 0 reste gratuit. Paquets : F CFA dans la zone CFA, euros ailleurs ; `ctx.credits.packs_reply()`, `checkout(paquet, pay=ctx.technas.pay, customer=…)` (lien Technas Pay), `settle(référence, statut, montant, devise)` crédite UNE fois au montant demandé. `grant(crédits, raison, référence)` une fois par référence. Validité : 365 jours après le dernier achat. Phrases en français, anglais, espagnol, allemand. Le solde vit dans le profil (clé `_cr`). **Un seul solde pour les messageries reliées** (0.92.0) : avec `bot.link_accounts()`, une personne qui a relié WhatsApp, Telegram… retrouve UN solde sur toutes, sans rien changer à votre code. Pendant 24 heures après la liaison (le temps du bouton « Ce n'est pas moi » de Technas), chaque messagerie garde son solde ; ensuite elle le verse au compte (`ctx.db`, collection `credits_accounts`, un document par compte, mises à jour atomiques) et toutes lisent et dépensent les mêmes crédits. Une messagerie qui quitte le compte repart de zéro : ce qu'elle a versé reste au compte. Base muette : rien n'est perdu, l'écart attend dans le profil. Gratuités, journal et liens de paiement restent ceux de chaque messagerie. Lire : `ctx.credits.shared`, `ctx.credits.shared_from` ; `balance_text()` le dit à la personne. Dans `@bot.on_account_change`, `ctx.credits.account_changed(change)` fait partir les 24 heures de l'entrée dans le compte (facultatif). `Credits(shared=False)` garde un solde par messagerie. Un bot qui tient son propre solde utilise la même brique : `AccountBalance("ma_collection")` (`follow`, `gather`, `settle`, voir sa docstring). **Essai gratuit** (0.60.0) : `free=[Free.first("message", 20)]` offre les 20 premières utilisations d'une activité à chaque personne, pour de bon ; ensuite le prix s'applique et `charge.reply` propose les paquets. `Free.daily("lecon", uses=3)` et `Free.monthly(…, uses=…)` en offrent plusieurs par période. `ctx.credits.free_left("message")` rend ce qu'il reste, pour l'annoncer avant la fin de l'essai ; `charge.refund()` rend aussi une utilisation offerte. Pour un bot payant au message : une activité `"message"` avec son prix, `ctx.credits.charge("message")` en tête de `@bot.on_message`.
- **Une partie de l'appel en direct** (0.39.0) : dans un appel mené par le code, `Say("C'est parti.").live("Tu converses en anglais, niveau B1…", tools=[sujets])`, rendu par `@bot.on_call_speech` ou `@bot.on_call_keys`, confie la suite à la voix : elle répond seule, en une demi-seconde environ, sans rappeler `@bot.on_call_speech`. Les consignes (4 000 signes au plus) s'ajoutent à celles de Technas ; `tools` nomme les fonctions `@bot.tool` que la voix peut appeler pour lire vos données (toutes si absent ; chacune doit répondre vite). Les touches arrivent toujours à `@bot.on_call_keys` : `Say("Merci.").end_live()` y reprend la main, `Say("…").hangup()` raccroche. `max_seconds=120, goodbye="Ton temps est fini."` (0.74.0) : au bout de ce temps, compté du début du direct (15 à 3600), la voix dit la phrase et raccroche seule, sans rappeler votre code ; un autre `.live(…)` ou `.end_live()` annule le compte. À mettre dès que la durée vous coûte. `@bot.on_call_end` reçoit la conversation dans `transcript`. Si le compte ne peut pas payer la voix, la demande est ignorée et `@bot.on_call_speech` est rappelé comme avant : gardez-le en état de marche. Pas dans `@bot.on_call_start`, ni dans un appel `.without_voice_line()`.
- **Les sons de l'appel** (0.54.0) : `bot.keypad(Keypad(max_keys=1))` (`from technas.bot import Keypad, KeySound`) : une saisie arrive à `@bot.on_call_keys` dès cette touche, sans attendre 3 secondes ni `#` (un menu, un quiz ; de 1 à 32, 32 sans cet appel). Dès qu'une touche est prise, Technas joue un son court AVANT d'appeler votre code : la personne sait que sa touche a compté même si la réponse met une seconde. `Keypad(max_keys=1, sound=KeySound.SOFT)` le choisit : `KeySound.CLICK` (par défaut), `KeySound.SOFT`, `KeySound.RISING`, `KeySound.NONE` (aucun son) ; `Clavier(touches_max=1, son=KeySound.SOFT)` en français. `Say("Bonjour, c'est Dodokpo.").without_sounds()`, rendu par `@bot.on_call_start` seulement : cet appel n'a ni jingle au décroché ni musique d'attente, il commence par votre phrase, environ 1,5 seconde plus tôt. Sans lui : un jingle de 2,5 secondes au moins, puis l'accueil, et une musique douce quand un tour de votre code dure. Sans musique, un tour lent est silencieux : dites vous-même une phrase d'attente. Le son de touche ne dépend pas de `.without_sounds()`.
- **Le menu d'un appel** (0.54.0) : `MENU = Menu("Bienvenue chez Dodokpo.", MenuChoice("1", "le test de niveau"), MenuChoice("3", "la conversation en direct", words=("conversation",)), repeat="9", language=Language.FR)` (`from technas.bot import Menu, MenuChoice, MenuPhrases`). `return MENU.say()` lit le menu (« … Pour le test de niveau, faites le 1. … Pour réécouter, faites le 9. ») et le porte ; `MENU.say("Test fini : 8 sur 10.")` dit une phrase avant. Tant que ce menu est la dernière chose dite par le bot, Technas garantit chaque étape, sans une ligne de votre code : la lecture s'arrête dès qu'un choix arrive et le son de touche joue ; le choix est ANNONCÉ aussitôt (« Choix 3 : la conversation en direct. ») pendant que votre code travaille ; s'il travaille encore après, la voix dit « Un instant. » (jamais de silence) ; la touche `repeat`, une touche hors des choix ou, après la lecture, des mots qui ne sont pas un choix font relire le menu SANS appeler votre code. La personne peut DIRE son choix : son numéro (« trois », « three », « drei », « tres », « le trois »), son libellé ou un de ses `words` ; il arrive à `@bot.on_call_keys` comme la touche, avec `entry.spoken` vrai. Tout autre mot dit pendant la lecture est ignoré, la lecture continue. Le choix dit utilise la transcription que l'appel fait déjà : aucun coût en plus. Dans `@bot.on_call_keys` : `choice = MENU.choice(entry)` (le `MenuChoice`, ou `None` si la saisie n'est pas une touche de ce menu), puis `choice.key`. Pièges : le menu finit avec la phrase suivante du bot, donc rendez de nouveau `MENU.say()` pour y rester (sous-menu : un autre `Menu`) ; un `Menu` exige `@bot.on_call_keys` (refusé sinon) et ne va pas avec `.hangup()`, `.handoff()`, `.live(…)` ni `Say.silence()` ; 12 choix au plus, touches `0-9` et `*` (jamais `#`) ; toute la phrase tient dans un `Say` (600 signes, 400 à l'accueil) ; phrases prêtes en français, anglais, allemand, espagnol, à changer par `phrases=MenuPhrases(option="Pour {label}, fais le {key}.", announce=…, wait=…, unknown=…, repeat=…)` (obligatoires pour une autre langue) ; `voice=False` : touches seulement, ce que dit la personne repart à `@bot.on_call_speech`. **Inviter à dire le nom** (0.71.0) : `Menu(…, say_labels=True)` lit « Dites « le bilan », ou faites le 2. » (éteint par défaut ; touches et numéros toujours acceptés ; `MenuPhrases(say_option="Dis « {label} », ou tape {key}.")`). Déclarez dans `words` ce que la personne dira : `words=("à l'oreille",)`, `words=("les deux ensemble",)` ; jamais le même mot pour deux choix. Un menu enregistré (`audio=`) se réenregistre avec la nouvelle phrase. Essai local : `bot.test_call_keys("3", end=KeysEnd.MAX, spoken=True)`. Ce que coûte chaque partie de l'appel : `entry.usage` (`CallUsage` : `tokens` par genre, `total`, `model`) dans `call.speech`, `call.keys` et `call.end` est le cumul de la voix jusque-là ; la différence entre deux événements est le coût de ce qui s'est passé entre eux. Pour l'enregistrer avec la voix des appels : `t.speech.synthesize(…, voice=Voice.CALL)` (`marin`). Menu enregistré : `Menu(…, audio="https://…/menu_fr.mp3")` joue le fichier au lieu de faire lire le menu par la voix (aucune IA dépensée pour le lire) ; rejoué à chaque relecture, coupé par une touche ou un choix dit ; ses mots doivent correspondre aux choix (l'annonce et l'attente restent dites par la voix). Après un choix, la phrase d'attente part 0,7 s après l'annonce si votre code travaille encore. Avec `bot.keypad(Keypad(max_keys=1))` ou sans, la touche d'un menu part tout de suite.
- **Un menu avec des sous-menus** (0.64.0) : vous écrivez l'arbre et ce que fait chaque choix, le SDK fait le reste, à l'écrit comme en appel. **À choisir avant `Menu` et avant tout menu écrit à la main.** Le bot entier :

```python
from technas.bot import Language, Bot
from technas.menus import MenuTree, Option

bot = Bot("boutique", language=Language.FR)
bot.menu(MenuTree("Que voulez-vous faire ?",
    Option("Nos horaires", lambda pick: "Nous ouvrons de 8 h à 18 h."),
    Option("Mes commandes", MenuTree("Laquelle ?",
        Option("La dernière", lambda pick: "Elle part demain.", after_silence=5),
        Option("La précédente", lambda pick: "Elle est livrée.")))), calls=True)
handle = bot.handle
```

  À l'écrit : des boutons, ou une liste au-delà de 3 choix, sur WhatsApp, Instagram et Messenger, avec « Menu précédent » dans un sous-menu. En appel : « Pour Nos horaires, faites le 1. », le choix annoncé dès la touche, `*` pour réécouter, `0` pour revenir, une touche coupe la voix, un au revoir puis la fin de l'appel après 20 s sans réponse ou 3 lectures.
  - **Votre fonction** reçoit `pick` (et `ctx` si elle le demande) et rend : un `str` (dit ou écrit, suivi du retour au menu) ; rien (`None`, le même menu) ; un `MenuTree` de l'arbre (`return TREE`, `return TREE.after("Test fini : 8 sur 10.")`) ; ou un `Reply` à l'écrit, un `Say` en appel (`pick.on_call`) : le menu s'efface alors, par exemple pour `Say("C'est parti.").live("…")` ou `.hangup()`. `pick.option.value` est ce que vous avez mis dans `Option(…, value=…)` : une seule fonction sert plusieurs choix. `pick.path`, `pick.language`, `pick.sender`, `pick.spoken`, `pick.silent`, `pick.message`, `pick.entry`.
  - **Un choix par défaut sur silence** : `Option("Facile", jouer, after_silence=4)` part tout seul après 4 s sans réponse (3 à 120), en appel seulement, compté depuis la fin de la lecture. Un par menu.
  - **`Option`** : titre de 20 signes au plus (c'est un bouton) ; `said="le test de niveau"` pour la voix ; `words=("test",)` à dire ; `key="5"` ; `id="horaires"` pour que les vieux boutons marchent après un changement de titre.
  - **Tout se règle** : `bot.menu(TREE, calls=CallSettings(spoken=True, say_labels=False, second_listen=False, silence=15, readings=3, repeat="*", back="0", sounds=True, voice_line=True, phrases=MenuPhrases(option="Pour {label}, tape {key}.")))`. `spoken` (dire son choix) est éteint par défaut ; `silence=None`, `readings=None`, `repeat=None` ou `back=None` éteignent chacun leur règle. `written=False` : appels seulement. Sans `calls` : écrit seulement.
  - **Langues** : chaque texte est un `str`, ou un texte par langue (`{Language.FR: "Nos horaires", Language.EN: "Opening hours"}`) ; la langue est celle du profil (`ctx.profile["langue"]`), sinon celle du bot.
  - **Choix propres à une personne** : `MenuTree("Quel thème ?", options=themes)`, où `themes(ctx)` rend la liste d'`Option`. Elle est rappelée pour comprendre la réponse : elle ne fait que lire.
  - **Avec vos fonctions** : sans `@bot.on_message`, tout message ouvre le menu ; avec, seul le mot `menu` l'ouvre (`words=("menu", "aide")`). `@bot.on_call_start`, `on_call_speech`, `on_call_keys` ne sont plus obligatoires ; les vôtres gardent la main quand aucun menu n'est lu.
  - **Menus enregistrés** (moins cher : aucune IA pour les lire) : `technas menus record . --dry-run` montre ce qui manque, `technas menus record . --voice marin --base-url https://media.example.com/menus` enregistre, réécoute chaque fichier et écrit `menus.json`. Mettez les fichiers à cette adresse, puis `CallSettings(recordings=Recordings.load(Path(__file__).with_name("menus.json")))`. Un texte changé est relu par la voix jusqu'au prochain enregistrement.
  - **Limites** : 9 choix par menu, 6 niveaux, 600 signes lus (400 pour le premier menu, l'accueil de l'appel) ; dépassées, le fichier refuse de se charger et dit quoi raccourcir. Essai local : `bot.test_message("bonjour")`, `bot.test_call_start()`, puis `bot.test_call_keys("2", end=KeysEnd.MAX, state=turn.state)`.
- **Le silence d'un `Menu`** (0.64.0) : `Menu(…, silence=20, goodbye="À bientôt.")` dit au revoir et raccroche ; `Menu(…, silence=4, default="1")` fait le choix 1, et `entry.silent` est vrai ; `max_readings=3` plafonne les lectures. Compté par Technas depuis la fin de la dernière lecture, relectures comprises.
- **Personas** (0.55.0) : `bot.personas(Persona("camille", "Camille", tone="Chaleureuse et patiente.", voice=Voice.CEDAR, pace=0.8, warmth=Warmth.WARM), Persona("max", "Max", tone="Direct."), default="camille")` (`from technas.bot import Persona, Warmth` ; 1 à 8, id de 1 à 32 minuscules, chiffres ou `_`, nom de 20 signes, ton de 600, débit de 0,5 à 1,5). Technas applique seul la persona de chaque personne : le ton s'ajoute APRÈS les consignes (écrit, appel, mode direct), voix, débit et chaleur font la voix de l'appel, fixée au décroché (un choix fait en appel vaut dès le suivant ; `Voice.FLORE`, `NINA`, `OSCAR` n'existent qu'en synthèse : l'appel garde `Voice.CALL`). Proposer : `return bot.persona_question("Qui doit te parler ?")` (un bouton `persona_<id>` par persona), puis `ctx.choose_persona(message.choice)` garde le choix (profil, clé `_persona`) ; en appel `bot.persona_menu("…").say()` et `bot.persona_for_key(entry.keys)`. Lire : `ctx.persona` (l'id), `bot.persona_of(ctx)` (la `Persona`). `ctx.persona = None` oublie le choix. Aucun appel d'IA en plus. Node : prévu.
- **Appels, suites** (0.58.0) : `Persona(…, manner="Glacial et courtois. Une pause avant chaque chute.")` écrit la manière de parler (300 signes) à la place de `warmth` ; `bot.personas(…, live=True)` : un choix fait PENDANT un appel change la manière de parler tout de suite (voix et débit restent ceux du décroché ; éteint par défaut). `bot.preload(Preload("memoire", by="eleve"))` (1 à 3, `from technas.bot import Preload`) : Technas lit au décroché les documents de l'appelant (5 au plus, 8 ko par collection) et les donne à `@bot.on_call_speech` et `@bot.on_call_keys` : `ctx.preloaded("memoire")` rend la liste de `Document`, ou None (pas encore lue, trop grosse, base muette, hors appel) : lire alors `ctx.db` comme avant. `Menu(…, second_listen=True)` : un mot court hors des choix est réécouté dans la langue du menu (une transcription de plus pour ces mots-là). La durée d'un appel se règle par bot avec `MaxCallDuration` (1 à 30 minutes). Node : prévu.
- **Essais** : `bot.test_call_start()`, `bot.test_call_speech("au revoir", turn=2, elapsed=30)`, `bot.test_call_keys("1234")`, `bot.test_call_keys("1", end=KeysEnd.TIMEOUT)`, `bot.test_call_end(reason=CallEndReason.SILENCE, duration=95, transcript=[(Speaker.CALLER, "Allô ?")])` rendent `.say` (ou `.reply`), `.state`, `.logs`. En commande : `technas run accueil --call-start`, `--call-speech "…"`, `--call-keys 1234 [--keys-end timeout]`, `--call-end --reason silence` ; les mêmes options sur `technas invoke accueil`. Aucun appel n'est passé.

À dire à l'utilisateur tel quel, sans l'embellir :

- **La voix est un modèle qui dit ce que le bot rend** : elle peut reformuler un mot. Il n'y a pas de mode mot pour mot.
- **Pas de transfert d'appel vers un téléphone.** `.handoff()` dit la phrase, termine l'appel et prévient l'équipe comme un passage de main écrit (e-mail à `team`, puis bot muet à l'écrit pour cette personne : voir « Le passage de main ») : la phrase doit dire que quelqu'un rappelle ou écrit.
- **Le silence arrive à la fin** : pas d'événement de silence pendant l'appel ; un long silence termine l'appel et `@bot.on_call_end` reçoit la raison `silence`.
- **Quand le bot échoue** : `@bot.on_call_start` en panne → l'accueil par défaut de Technas, l'appel continue ; `@bot.on_call_speech` ou `@bot.on_call_keys` en panne → la voix dit le `fallback` du bot, l'appel continue ; deux pannes de suite → la voix dit le `fallback` et raccroche (raison `error`) ; `@bot.on_call_end` en panne → rien n'est envoyé.

### L'enveloppe de messages du compte : `t.functions.envelope()`

- Chaque compte a 20 messages par mois inclus (20 par jour au plus), puis chaque message coûte le tarif de Meta du pays de la personne × 2, selon sa catégorie, débité en crédits. Le prix d'un pays : `t.functions.message_price(country=Country.TG, category=MessageCategory.SERVICE)` (ou `number=`), toute la grille : `t.functions.message_prices()`, jamais écrite en dur. Votre propre numéro : 5 € par mois + 0,50 € les 1 000 messages (`envelope().own_number`). Plafond du jour : `t.functions.set_daily_cap(n)` (`None` : le défaut). Alertes : `t.functions.set_alerts(Threshold.percent(20), Threshold.messages(100))`, et dans le bot `@bot.on_envelope(Threshold.percent(20))` (une fois par seuil franchi et par mois). Recharge automatique : `t.functions.set_auto_top_up(AutoTopUp(threshold=Threshold.percent(30), amount_eur=20, monthly_cap_eur=60))` : plafond du mois obligatoire ; carte gardée chez Stripe, reçu à chaque recharge ; le mobile money n'est jamais débité seul : une demande à valider vous est envoyée. Texte d'une limite sans fonction : `bot.limits(PerUser(...), message=LimitMessage("…", times=1))` ; `@bot.on_limit` passe d'abord. `t.functions.buy_pack` n'existe plus (erreur `gone`).
- Pays servis : `bot.countries(Allowed(Country.TG, Country.BJ))` (ou `Blocked(...)`, `MaxPricePerMessage(eur=0.01)`, en français `bot.pays(Autorises(Pays.TG))`) ; un pays refusé n'atteint pas le bot, est journalisé (`pays.refuse`) et ne coûte rien ; `t.functions.set_countries(nom, ...)` sans redéployer, `t.functions.countries(nom)` le lit. Texte anti-abus : `bot.limits(abuse_message=LimitMessage("..."))`, une fois par jour. `{reprise}` dans un texte : l'heure de reprise à l'heure de la personne ; `hit.reprise_locale()` dans `@bot.on_limit`.
- Rafales : trois bulles ou cinq photos transférées arrivent en UN `Message` après 2,5 s de calme : `message.texts`, `message.medias` (`message.text` joint les textes, `message.media` est le premier fichier). `bot.group_bursts(BurstGrouping(wait_s=3))` (`bot.regrouper(Regroupement(attente_s=3))`), 0 à 5 s ; 0 = chaque message tout de suite. Un clic, une position, « stop » ou un mot de paiement n'attend pas.
- `t.functions.envelope()` rend une `Envelope` : `.day` et `.month` (`used`, `cap`, `remaining`), `.included`, `.from_packs`, `.packs.balance`, `.daily_set_by_you`. Ne recomptez jamais les messages vous-même.
- Enveloppe vide : les bots ne sont pas appelés, chaque personne reçoit une phrase courte une fois ; le compte est prévenu à 80 % et 100 % (e-mail, Console, WhatsApp) ; `technas logs` montre `limit.reached`, issue `enveloppe_du_compte`.

### Vos limites de messages par personne : `bot.limits`, `@bot.on_limit`, `ctx.limits`

**L'utilisateur refacture ses messages à ses clients** (un forfait par jour ou par mois, un pack à acheter) **→ faites ceci**, jamais un compteur maison dans `ctx.state` ou `ctx.db`.

- `bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(messages=1000, per=Period.MONTH))` (`from technas.bot import PerUser, Period`, une limite par période). Le jour et le mois sont ceux de la conversation (le fuseau du bot). Chaque limite est aussi un réglage (`messages_per_day`, `messages_per_month`, ou `PerUser(…, setting="…")`) : `technas settings set <nom> messages_per_day 100` la change **sans redéployer**.
- Au-delà, le message **n'atteint pas** `@bot.on_message` : `@bot.on_limit` reçoit un `PersonLimitReached` (c'est un `technas.LimitReached` : `.limit` vaut `Limit.BOT_MESSAGES_PER_USER_DAY` ou `_MONTH`, `.value`, `.period` ; plus `.count`, `.resets_at` en `datetime`, `.first` vrai au premier refus de la période, `.message` ce que la personne a écrit, `.sender`) et rend un `Reply` (un texte, un lien Technas Pay par `Reply.text(…).link(…)`, des boutons par `Reply.choices(…)`) ou `None` pour se taire. Il est appelé à CHAQUE message refusé : se taire quand `hit.first` est faux, si on veut. Le bouton tapé arrive à `@bot.on_limit` (`hit.message.choice`). Sans `@bot.on_limit` : une phrase courte dans la langue du bot, une fois par période.
- Lever la limite pour une personne, depuis tout gestionnaire de la conversation (pas un outil) : `ctx.limits.grant(message.sender, messages=100)` (consommés au-delà de la limite, un par message, gardés 400 jours), `ctx.limits.grant(person, unlimited=True)`, `ctx.limits.revoke(person)`. Typiquement dans `@bot.on_callback` quand Technas Pay confirme le paiement.
- Ce que la personne a consommé, avec ce message : `ctx.limits.usage(Period.DAY)` rend un `Usage` (`.used`, `.limit`, `.remaining`, `.resets_at`) ou `None` (dans `@bot.on_message`). Pour prévenir au dernier message : `if u and u.remaining == 0`.
- Technas pose une protection par personne même sans `bot.limits` (contre le pillage de votre enveloppe par un seul numéro) : 100 messages par jour et 1 500 par mois pour la période que vous ne déclarez pas. La valeur que vous déclarez ou réglez est bornée à 500 par jour : vous l'ajustez de 1 à 500, vous ne la supprimez pas. Un numéro qui prend plus de 30 % des messages du jour du compte (dès 50) est signalé au compte. Le plafond anti-abus de Technas (500 messages par jour et par personne) reste au-dessus et passe d'abord.
- Chaque refus s'écrit dans `technas logs` : événement `limit.reached`, issue `ok` (réponse de `@bot.on_limit`), `mot_par_defaut` ou `silence`. Essai : `bot.test_limit("…", choice=, first=, settings=)` rend un `LimitTurn` (`.reply`, `.sent`, `.state`, `.granted`, `.wire`).
- **Limites d'APPELS** (même `bot.limits`, pour un bot qui répond aux appels) : `PerUser(calls=3, per=Period.DAY)`, `PerUser(call_minutes=60, per=Period.MONTH)` par personne, `PerBot(calls=… | call_minutes=…, per=…)` pour tout le bot, `MaxCallDuration(minutes=10)` (1 à 30), `call_alerts=[LimitAlert.percent(80), LimitAlert.percent(95)]` (cinq au plus, jamais un nombre nu), `call_message=LimitMessage("… {reprise}", times=1)`. `LimitMessage("…")` est dit TEL QUEL à tout le monde (seul `{reprise}` est traduit) ; pour `message=` et `call_message=` seulement (jamais `abuse_message=` ni le message d'un pays refusé), un texte par langue de la personne : `LimitMessage.per_language({Language.FR: "…", Language.EN: "…"}, default=None, times=1)` (`MessageDeLimite.par_langue({Langue.FR: "…"}, defaut=None, fois=1)`), clés parmi `Language.FR`, `EN`, `DE`, `ES`, `PT`, `IT` ; langue de la personne = profil, sinon pays du numéro, sinon bot ; une langue non écrite reçoit `default`, sinon la phrase de Technas traduite. Vous baissez les plafonds de Technas, jamais plus : par personne 20 appels/jour, 200/mois, 120 min/jour, 1 200 min/mois ; bot 2 000 appels/jour, 30 000/mois, 6 000 min/jour, 100 000 min/mois. Au-delà l'appel n'est pas mené (la voix dit le texte et raccroche) ; `@bot.on_limit` reçoit le même `PersonLimitReached` avec `.channel` (`Channel.CALL`, `Channel.WHATSAPP` pour un message), `.scope` (`LimitScope.USER` ou `LimitScope.BOT`), `.calls` ou `.call_minutes` (`None` quand ce n'est pas la mesure ; `.messages` pour un message), `.call_id` ; `.limit` vaut alors `None`. Le `Reply` rendu est ÉCRIT, seulement si les 24 heures de WhatsApp sont ouvertes.
- `@bot.on_limit_near` (sans parenthèses) reçoit un `LimitNear` à chaque alerte : `.limit`, `.percent`, `.used`, `.remaining`, `.resets_at`, `.channel`, `.scope`, `.period`, `.calls` ou `.call_minutes`, `.sender`. Sans `call_alerts`, le bot est refusé (il ne serait jamais appelé). Ce qu'il rend n'est envoyé à personne.
- Lever les limites d'appels d'une personne : `ctx.limits.grant(person, calls=2)`, `call_minutes=30`, `unlimited_calls=True`, `revoke_calls=True` (`ctx.limits.revoke_calls(person)`), UN seul par appel de `grant`. Une limite `PerBot` ne se lève pas. Pays : `bot.countries(MaxPricePerMinute(eur=0.08))` refuse les appels d'un pays dont la minute coûte plus. Essais : `bot.test_call_limit(calls=, call_minutes=, per=, scope=, window=)` rend un `LimitTurn`, `bot.test_limit_near(80, per=, scope=)` un `LimitNearTurn`. En français : `ParPersonne(appels=3, par=Periode.DAY)`, `ParBot`, `Portee`, `DureeMaxDAppel`, `AlerteDeLimite.pourcentage(80)`, `PrixMaxParMinute(euros=…)`, `bot.limites(…, alertes_d_appel=, message_d_appel=)`, `@bot.on_limite_proche`.

### Répondre tout de suite, revenir plus tard : `ctx.later`, `@bot.on_due`

**L'utilisateur a un travail plus long qu'une réponse** (un bilan, une vérification chez un partenaire, un traitement chez lui) **→ faites ceci**, jamais `time.sleep` (une exécution a 30 secondes au plus). Si son serveur sait prévenir quand il a fini, préférez `ctx.callback` (section suivante).

- Dans `@bot.on_message` (ou `@bot.on_media`, `@bot.on_choice`, un tour d'appel `@bot.on_call_start`, `@bot.on_call_speech`, `@bot.on_call_keys`, `@bot.on_due`, `@bot.on_callback`) : `ctx.later(after=timedelta(minutes=5), data={"job": job_id})` (ou `after=300`, en secondes entières, de 5 s à 24 h) ; `data` : dict, liste, texte ou dataclass (dépliée comme dans `ToolResult`), 4 096 octets de JSON au plus ; 3 appels par réponse. Une erreur lève à l'appel ; `ctx.later` sans `@bot.on_due` lève aussi.
- `@bot.on_due` reçoit un `Due` (`.data`, `.key`, `.attempt` de 1 à 100, `.retry` de 0 à 2, `.task`, `.can_reply`, `.blocked` : `Blocked.WINDOW_CLOSED`, `Blocked.HANDED_OVER` ou `None`, `.reply_window` et `.late` en `timedelta`, `.origin`, la personne) et `ctx.state` ; il rend un `Reply` (ou un `str`) comme `@bot.on_message`, ou `None` pour ne rien envoyer, et peut rappeler `ctx.later`. Il faut aussi `@bot.on_message` (sinon `technas check` refuse).
- Clé et annulation : `ctx.later(…, key="bilan")` (un texte de 1 à 64 signes parmi `A-Z a-z 0-9 _ . : -`, ou un membre de votre `Enum`) nomme le rappel ; un nouveau sous la même clé **remplace** celui qui attend pour cette personne ; `ctx.cancel("bilan")` l'annule, `ctx.cancel()` annule tout ce qui attend pour cette personne (rappels et retours, ce bot seulement, 20 clés par réponse au plus) ; le test le montre dans `turn.cancelled` et `turn.cancelled_all`.
- À dire tel quel : quand le code échoue au moment du rappel (erreur, délai, réponse refusée), Technas le **rejoue 2 fois au plus**, après 30 s puis 2 min (`due.retry` vaut 1 puis 2), seulement si rien n'est parti : jamais deux fois le même message ; après 3 pannes, le rappel est perdu. Le code doit pouvoir refaire son travail sans dommage. **Rien ne part** quand les 24 heures de WhatsApp sont passées ou que l'équipe a la conversation (`due.can_reply` vaut `False`), mais `ctx.state` est gardé : y ranger le résultat et le donner au prochain message ; 3 rappels en attente par personne, 20 par compte (réglable par Technas pour votre compte) ; une chaîne (un rappel qui en demande un autre) vit 24 h et 100 rappels au plus depuis le message d'origine, avec un délai minimal qui grandit : 5 s jusqu'au 10e, 30 s jusqu'au 30e, 60 s ensuite (un délai plus court est repoussé). Pour abandonner, comptez le temps (gardez l'heure de départ dans `data`).
- Essais : `bot.test_message("bilan").later`, `bot.test_due({"job": "a1"}, attempt=2, key="bilan", retry=1, can_reply=False)` (rend `.reply`, `.sent`, `.state`, `.later`) ; `technas run <dossier> --due '{"job": "a1"}' [--attempt 2] [--key bilan]` (même option sur `technas invoke`) ; dans `technas chat`, le rappel se joue après son délai, `/due` le joue tout de suite. Le modèle de `technas init --more` montre un long travail, et son annulation quand la personne écrit « annuler ».

### Tous les jours à 8 h, chaque lundi : `@bot.on_schedule`

**Le bot doit faire quelque chose à heure fixe, sans que personne n'écrive** (un relevé, le ménage de `ctx.db`, un message aux inscrits) **→ faites ceci**. Une suite à un message d'UNE personne : `ctx.later`.

```python
from datetime import time
from technas.bot import Bot, Context, Reply, Schedule, ScheduledRun, Timezone, Weekday

@bot.on_schedule(Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME))
def morning(run: ScheduledRun, ctx: Context) -> None:
    for student in ctx.db.collection("students").find():
        ctx.send(student["number"], Reply.text("Le mot du jour : …"))
```

- Plannings : `Schedule.daily(at=time(8))`, `Schedule.weekly(Weekday.MONDAY, at=time(9))`, `Schedule.monthly(1, at=time(7))` (1 à 28), `Schedule.hourly(minute=30)`, `Schedule.cron("0 8 * * 1-5", timezone=…)` (cinq champs, nombres seulement, 0 ou 7 = dimanche). Sans `timezone` : celui du bot (`Bot(timezone=…)`), sinon UTC. `schedule.next_runs(count=3)` donne les prochaines heures. `name=` nomme la tâche (le nom de la fonction par défaut, 1 à 32 signes `a-z 0-9 _`).
- La fonction reçoit un `ScheduledRun` (`.name`, `.scheduled` : `datetime` dans le fuseau de la tâche, `.late`, `.retry`, `.id`, le même pour les essais d'une exécution) et rend `None`. `ctx.db`, `ctx.settings`, `ctx.secrets` marchent ; `ctx.state` non (personne derrière) : gardez ce qu'il faut dans `ctx.db`.
- 🔴 **Écrire depuis une tâche : seulement dans la fenêtre de 24 h.** `ctx.send(numero, Reply…)` (chiffres avec l'indicatif, un message par personne et par exécution, jamais `Reply.handoff`) ne part QUE vers une personne qui a écrit à ce compte il y a moins de 24 h, depuis le numéro où elle a écrit. Au-delà, WhatsApp exige un **modèle approuvé par Meta**, que les bots hébergés n'envoient pas encore : rien ne part, et `technas logs` les compte (sans leurs numéros). À dire tel quel à l'utilisateur.
- À dire tel quel : Technas joue chaque exécution **une seule fois**, quel que soit le nombre de ses serveurs ; une exécution en échec est **rejouée 2 fois** (30 s puis 2 min, `run.retry`), puis perdue ; une exécution manquée de plus d'une heure (Technas arrêté) n'est pas rattrapée. Chaque exécution s'écrit dans `technas logs` (`schedule.run` : l'heure prévue, le retard, les messages partis et ceux hors fenêtre). Une exécution est un appel du bot : comptée et facturée comme les autres.
- Limites : 5 tâches par bot, 15 minutes au moins entre deux exécutions d'une tâche (sinon le décorateur lève à l'import), 50 personnes par exécution (`ctx.send` lève au-delà ; côté Technas, `Limit.SCHEDULED_SENDS_PER_RUN` : rien de plus ne part et le compte est prévenu).
- Essais : `bot.test_schedule("morning")` (rend `.sends`, `.logs`, `.wire` ; `at=`, `retry=`, `late=`) ; en production, `technas invoke <bot> --schedule morning` joue la tâche tout de suite sans déplacer la prochaine.

### Un serveur qui prévient quand il a fini : `ctx.callback`, `@bot.on_callback`

**Le travail est fait par un serveur qui sait prévenir à la fin** (un document généré par un partenaire, une vérification longue) **→ faites ceci**. Son serveur ne sait pas prévenir : `ctx.later` (le bot va voir lui-même).

- Dans `@bot.on_message` (ou `@bot.on_media`, `@bot.on_choice`, un tour d'appel, `@bot.on_due`, `@bot.on_callback`) : `job = ctx.callback(expires=timedelta(hours=1), data={"job": job_id})` (ou `expires=3600`, secondes entières, de 30 s à 24 h) rend un `Callback` (`.url`, `.expires`, `.data`, `.key`, `.signed`, `.secret`) ; `data` : 4 096 octets de JSON au plus ; `key` comme pour `ctx.later` (une nouvelle adresse sous la même clé remplace l'ancienne, qui rend alors 404) ; 2 appels par réponse. Une erreur lève à l'appel ; `ctx.callback` sans `@bot.on_callback` lève aussi.
- Donnez `job.url` au serveur distant **dans le corps d'une requête, jamais dans une adresse**. Ce lien se garde comme un secret : qui le connaît peut déposer un résultat, une seule fois, jusqu'à son expiration, et seulement au code de ce bot. `repr(job)` et `ctx.log` l'écrivent `…/***`.
- Ce que le serveur distant envoie, une fois : `POST job.url` avec un corps JSON de 16 Ko au plus, sans autre en-tête. Réponses : `202` pris, `400` pas du JSON (l'adresse attend encore), `404` adresse inconnue, expirée, annulée ou déjà servie (ne pas réessayer), `413` corps trop lourd, `429` et `503` (réessayer après `Retry-After`), `401` signature absente ou fausse.
- Le serveur distant envoie son propre `User-Agent` (`my-server/1.0`) : Cloudflare répond `403` à `urllib` de Python quand il n'en a pas, et l'appel n'arrive jamais.
- Signature, en option : `ctx.callback(…, signed=True)` donne aussi `job.secret` (masqué comme le lien) ; le serveur distant envoie alors `X-Technas-Signature: sha256=<hex du HMAC-SHA256 du corps brut, clé job.secret>`. `callback_signature(job.secret, corps)` la calcule (constante `CALLBACK_SIGNATURE_HEADER`).
- `@bot.on_callback` reçoit un `CallbackResult` (`.body` : le JSON reçu ou `None`, `.data`, `.key`, `.expired`, `.received`, `.expires`, `.attempt`, `.retry`, `.can_reply`, `.blocked`, `.reply_window`, `.origin`, la personne) et `ctx.state` ; il répond comme `@bot.on_due`, ou `None`, et peut rappeler `ctx.later`, `ctx.callback` et `ctx.cancel`. Il faut aussi `@bot.on_message`.
- À dire tel quel : **un seul appel par adresse** ; personne n'a appelé avant l'expiration : `@bot.on_callback` est appelé **une fois** avec `result.expired` ; le code qui échoue est rejoué comme un rappel (`result.retry`, le corps reçu est gardé) ; **rien ne part** quand les 24 heures de WhatsApp sont passées ou que l'équipe a la conversation, mais `ctx.state` est gardé ; 3 adresses en attente par personne, 20 par compte (réglable par Technas pour votre compte).
- Essais : `bot.test_message("document").callbacks`, `bot.test_callback({"lien": "…"}, data=…, key="document", retry=0, expired=False, can_reply=True)` (rend `.reply`, `.sent`, `.state`, `.later`, `.callbacks`) ; `technas run <dossier> --callback '{"lien": "…"}' --data '{"job": "a1"}'` ou `--callback --expired` (même option sur `technas invoke`) ; dans `technas chat`, l'adresse est sur `example.com`, `/callback CORPS_JSON` joue l'appel et `/callback` seul l'expiration. Le modèle de `technas init --more` montre un document fait par un partenaire.

### Savoir ce qu'est devenu un message : `.track`, `@bot.on_status`

**Le bot doit savoir si un message est arrivé, a été lu ou a échoué** (mesurer un temps de réflexion, relancer un message en échec) **→ faites ceci**.

- Sur la réponse qui compte : `Reply.text("Question 1 : …").track("q1")` (clé de 1 à 64 signes parmi `A-Z a-z 0-9 _ . : -`, ou un membre de votre `Enum`) ; marche dans `@bot.on_message`, `@bot.on_due`, `@bot.on_callback`. Seul le DERNIER message de la réponse est suivi. `.track` sans `@bot.on_status` lève.
- `@bot.on_status(StatusKind.READ, StatusKind.FAILED)` (ou `@bot.on_status` seul : les quatre ; nommer les statuts réduit les appels) reçoit un `Status` (`.kind` : `StatusKind.SENT`, `DELIVERED`, `READ`, `FAILED` ; `.key`, `.message_id`, `.at`, `.sent_at`, `.error_code`, `.error_title`, `.read`, `.failed`, la personne) et `ctx.state` ; il rend `None` et ne peut que changer `ctx.state` (rien n'est envoyé). Il faut aussi `@bot.on_message`.
- À dire tel quel : **`read` peut ne jamais venir** (la personne a coupé les confirmations de lecture) ; ne jamais l'attendre ni en faire une condition, mesurer depuis `status.sent_at` quand il manque. Chaque statut vient une fois, pas toujours dans l'ordre parti, arrivé, lu.
- `ctx.reply_window_until` (message, rappel, retour, statut) : jusqu'à quand un message libre peut encore partir vers cette personne, un `datetime` avec le fuseau du bot, `None` une fois fermée. Hors d'un bot : `t.whatsapp.reply_window("+22890123456")` rend `.open`, `.until` (UTC), `.lines` ; une personne qui n'a jamais écrit à un numéro de CETTE app répond « fermée », comme une fenêtre fermée.
- Essai sans réseau : `bot.test_message("…").reply.tracked`, puis `bot.test_status(StatusKind.READ, key="q1")` rend `.state`, `.logs`, `.wire` ; au terminal `technas run . --status read --key q1`.

### Garder la personne en ligne pendant un appel : `ctx.later` dans un tour d'appel

**L'utilisateur veut répondre au téléphone après un traitement de quelques secondes** (lire une commande saisie au clavier, vérifier chez un partenaire) **→ faites ceci**.

- Dans `@bot.on_call_start`, `@bot.on_call_speech` ou `@bot.on_call_keys` : `ctx.later(after=5, data={"commande": entry.digits})` (ou `ctx.callback(…)`), et rendre `Say("Je regarde votre commande, restez en ligne.")`. La voix ne dit rien d'autre d'elle-même : **le bot doit dire lui-même « restez en ligne »**.
- À l'échéance, **appel encore ouvert** : `due.on_call` vaut `True` (`due.channel is Channel.CALL`, `due.call_id`). La voix DIT les textes de ce que rend `@bot.on_due` (600 signes au plus, une phrase) ; les liens, fichiers et choix partent **par message** si les 24 heures de WhatsApp sont ouvertes. `Reply.handoff(…)` à la fin finit l'appel et prévient l'équipe ; un `Say` marche aussi (`.hangup()`, `.handoff()`, `.text(…)`, `.link(…)`, fichiers).
- **Appel fini, ou voix injoignable** : la même réponse part par écrit si les 24 heures sont ouvertes (l'appel ne les ouvre pas : seul un message de la personne), sinon rien ne part et `ctx.state` est gardé. `due.on_call` vaut alors `False`, et un `Say` est refusé : rendez une `Reply`. Le code est appelé **une seule fois** (sauf panne : voir les nouvelles tentatives plus haut). La même `Reply.text("…").link(…)` convient aux deux cas.
- `@bot.on_callback` suit la même règle (`result.on_call`).
- Essais : `bot.test_call_keys("42").later`, `bot.test_due({"commande": "42"}, channel=Channel.CALL)` (rend `.say` : ce que dit la voix, `.reply` : ce qui part par message) ; `technas run <dossier> --due '{"commande": "42"}' --channel call` (sur la machine seulement : un essai chez Technas part toujours par écrit). Le modèle de `technas init --more` le montre au clavier.

### Points de reprise sur notre IA

**L'utilisateur veut garder la main sur ce que fait l'IA de Technas dans son bot** (répondre lui-même à certaines questions, interdire ou corriger un appel d'outil, relire la réponse, prendre la suite quand l'IA ne sait pas, donner ses consignes) **→ faites ceci.** Ces fonctions jouent dans une étape faite avec `ai_with_functions(bot)`.

```python
# bot.py
from typing import Optional

from technas.bot import AiReply, Bot, Context, Decision, Message, Reply, ToolCall

bot = Bot("garde", fallback="Un conseiller vous répond dans un instant.")
bot.instructions("Vouvoie toujours. Ne parle jamais de la concurrence.")   # AJOUTÉES aux règles de Technas

@bot.before_reply
def avant(message: Message, ctx: Context) -> Optional[Reply]:             # None : l'IA répond
    if message.text.strip().lower() == "horaires":
        return Reply.text("Ouvert de 8 h à 18 h.")                         # l'IA n'est pas appelée
    return None

@bot.on_tool_call
def garder(call: ToolCall, ctx: Context) -> Optional[Decision]:           # avant chaque outil que l'IA appelle
    if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
        return call.deny("Un remboursement de plus de 100 est fait par une personne.")
    return call.allow()                       # ou call.replace(montant=50) : les autres arguments restent ; None permet

@bot.after_reply
def relire(reply: AiReply, ctx: Context) -> Optional[str]:                # None : la réponse part telle quelle
    return reply.text + "\n\nBoutique Awa"

@bot.on_unknown
def inconnu(message: Message, ctx: Context) -> Optional[Reply]:           # None : le renvoi de Technas part
    return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit.")

handle = bot.handle
```

Règles à tenir :

- **`@bot.before_reply`** reçoit un `Message`. `None` : l'IA répond. Un `Reply` ou un `str` : le bot répond, l'IA n'est pas appelée, aucun crédit IA n'est dépensé.
- **`@bot.on_tool_call`** reçoit un `ToolCall` (`.tool`, `.arguments` en lecture, `.text` : la question). Il rend `call.allow()` (ou `None`), `call.deny("raison")` (l'outil n'est pas appelé, l'IA lit la raison, 300 signes au plus) ou `call.replace(montant=50)` (l'outil est appelé avec cet argument changé ; `call.replace({"montant": 50})` fait la même chose : les deux formes se posent PAR-DESSUS les arguments choisis par l'IA, aucun n'est retiré). `call.tool` est le nom de l'outil du bot sans préfixe (`etat_commande`), ou le nom complet d'un outil d'un connecteur de Technas (`agenda__creer`).
- **`@bot.after_reply`** reçoit un `AiReply` (`.text` : la réponse de l'IA, `.question`, `.tools` : les outils appelés). `None` : inchangée. Un `Reply` ou un `str` : part à la place.
- **`@bot.on_unknown`** reçoit un `Message` avec `.reason` (`unknown`, `unavailable`, `no_credits`, `off`). `None` : le renvoi à l'équipe de Technas part. Un `Reply` ou un `str` : le bot prend la suite.
- Ce que rendent ces fonctions : 1 à 5 textes, liens et un passage de main. **Pas de choix.**
- **`bot.instructions("…")`** : une fois, 1 à 2 000 signes. Vos consignes sont **ajoutées** après les règles de Technas, comme consignes de l'entreprise ; elles ne les remplacent jamais. Les règles de Technas ne se lisent pas et ne se changent pas : ne promettez jamais à l'utilisateur de les contourner. Les siennes restent secrètes aussi (une réponse qui en reprend sept mots de suite est retenue) ; n'y mettez aucun secret.
- Le bot qui reprend la main est le **premier** nommé dans `ai_with_functions(…)` qui déclare une de ces fonctions ; il peut n'avoir aucun outil. Les consignes sont celles du premier bot nommé qui en a.
- Un bot qui déclare une reprise a un `timeout` de 6 secondes au plus. Chaque reprise est un passage du bot : elle compte dans les appels du compte (60 par minute, 2 000 par jour) ; aucune ne dépense de crédit IA par elle-même.
- **Essais** : `bot.test_before_reply("horaires")` et `bot.test_unknown("…", reason=UnknownReason.UNKNOWN)` rendent `.reply` et `.passed` ; `bot.test_tool_call("rembourser", montant=150)` rend `.decision` (`.allowed`, `.denied` et `.reason`, `.replaced` et `.arguments`) ; `bot.test_after_reply("réponse", question="…", tools=["etat_commande"])`. En commande : `technas run garde --before-reply "horaires"`, `--tool-call rembourser --arg montant=150`, `--after-reply "réponse" --message "question"`, `--unknown "…" --reason unknown` ; les mêmes options sur `technas invoke garde`. Aucun modèle n'est appelé, l'outil n'est pas lancé.
- **Quand une reprise échoue** : `before_reply` en panne → l'IA répond ; `after_reply` en panne → la réponse de l'IA part telle quelle ; `on_unknown` en panne → le renvoi de Technas part ; **`on_tool_call` en panne → l'outil n'est PAS appelé** (une garde qui tombe ne laisse pas passer ce qu'elle devait arrêter).

### Depuis le code

`t.functions.deploy(directory)`, `t.functions.list()` (chaque `Function` porte `.listing` : un `ListingSummary` `slug`, `name`, `status`, `link`, `qr`, `page`, ou `None`), `t.functions.listing.get(name)`, `t.functions.listing.put(name, listing)`, `t.functions.listing.remove(name)`, `t.functions.get(name)`, `t.functions.rollback(name, version=None)`, `t.functions.remove(name)`, `t.functions.secrets.put(name, values)`, `t.functions.settings.list(name)`, `t.functions.settings.set(name, setting, value)`, `t.functions.settings.unset(name, setting)`, `t.functions.settings.put(name, {setting: value | None})`, `t.functions.profiles.get(name, number)` (un `dict`), `t.functions.profiles.delete(name, number)` (un `bool`), `t.functions.profiles.export(number)` (`{bot: profil}`), `t.functions.profiles.erase(number)` (les bots qui gardaient quelque chose) (chacun rend des `FunctionSetting` : `name`, `type`, `choices`, `default`, `value`, `is_set`), `t.functions.logs(name, limit=20)`, `t.functions.invoke(name, event)`, `t.functions.handoffs()` (un `Handoffs` : se lit comme une liste de `Handoff`, plus `.pause` en secondes et `.team`), `t.functions.hand_back(number)` (rend un `bool`), `t.functions.hand_back_all()` (rend un `int`).

`deploy`, `get` et `rollback` rendent un `Function` (`name`, `runtime`, `version`, `events`, `tools`, `timeout_s`, `memory_mb`, `fallback`, `updated_at`, `versions` : des `FunctionVersion` `version`, `digest`, `created_at`, `active` ; `secrets` : des noms ; `instructions` : `True` quand le bot ajoute des consignes à l'IA, leur texte ne ressort jamais) ; `list` en rend la liste ; `remove` rend `True` ; `secrets.put` rend les noms posés ; `logs` rend des `Log` (`at`, `version`, `event`, `outcome`, `ms`, `lines`) ; `invoke` rend une `Invocation` (`ok`, `outcome`, `version`, `ms`, `response`, `logs`). `from technas.functions import message_event, tool_event, run_local, check` : `message_event("42", choice=None, state=None, media=None, reply_to=None, location=None, choice_typed=None)` (`media` : le chemin d'un fichier pour `run_local`, une adresse `https://` pour `invoke`) et `tool_event("etat_commande", {"numero": "42"})` fabriquent les événements ; `run_local(directory, event)` joue le bot sur la machine ; `check(directory)` vérifie sans rien envoyer.

Les événements à donner à `invoke` (et à `run_local`) se construisent, jamais à la main : `message_event("42")`, `tool_event("etat_commande", {"numero": "42"})`, `call_start_event()`, `call_speech_event("…", turn=1, elapsed=0)`, `call_keys_event("1234", end=KeysEnd.TERMINATOR)`, `call_end_event(reason=CallEndReason.SILENCE)`, `before_reply_event("…")`, `tool_call_event("rembourser", {"montant": 150})`, `after_reply_event("réponse", text="question")`, `unknown_event("…", reason=UnknownReason.UNKNOWN)`, `due_event({"job": "a1"}, attempt=1)` (tous dans `technas.functions`).

`deploy` attend jusqu'à 60 secondes. Placez ces appels dans un script de déploiement, jamais dans une route publique.

### La commande `technas`

| Commande | Ce qu'elle fait |
|---|---|
| `technas guide` | Tout le mode d'emploi, sans réseau. `--json` : les mêmes données pour un programme |
| `technas init [dossier] [--runtime python\|node] [--more\|--menu]` | Crée `technas.json` et un bot de départ. Ne remplace jamais un fichier. `--name` fixe le nom. `--menu` : un menu avec un sous-menu, un numéro gardé dans `ctx.db`, et ses essais, le départ le plus court. `--more` : le modèle complet avec ses essais et un second fichier ; `technas init --more` seul crée `mon_bot_exhaustif`. Seul dans un terminal, `technas init` pose trois questions ; avec un argument ou hors terminal, aucune |
| `technas run [dossier] --message "42"` | Joue le bot sur la machine, sans clé. Aussi `--choice`, `--state`, `--tool … --arg cle=valeur`, `--secret CLE=valeur`, `--raw` (la réponse du code seule). Un fichier envoyé par la personne : `--media ./photo.jpg` (`--message` porte la légende) ; un message auquel elle répond : `--reply-to ID` ; une position : `--location 6.13,1.22`. Un appel : `--call-start`, `--call-speech "…"`, `--call-keys 1234 [--keys-end timeout]`, `--call-end [--reason silence]`. Une reprise sur l'IA : `--before-reply "…"`, `--tool-call nom --arg cle=valeur`, `--after-reply "réponse" [--message "question"]`, `--unknown "…" [--reason no_credits]` |
| `technas chat [dossier]` | Conversation avec le bot sur la machine, pour une personne dans un terminal (boutons aux flèches, `/media chemin légende` pour envoyer un fichier, `/handback` pour rendre la main au bot après un passage de main (il se tait, comme en production), mémoire et journal dans la marge, Ctrl-C pour sortir). Pas pour un agent |
| `technas check [dossier]` | Tout ce que `deploy` vérifie, sans rien envoyer |
| `technas deploy [dossier]` | Vérifie, installe les paquets, met une nouvelle version en service. `--no-cache`, `--no-key`, `--note "…"` (ce que cette version change), `--track internal` ou `external` (cette version pour les personnes d'un test seulement) |
| `technas list` | Les bots du compte ; sous un bot qui a une fiche (`bot.listing(…)`) : sa fiche, son lien `wa.me` et le QR code du lien |
| `technas versions <nom>` | Les versions gardées, et celle en service |
| `technas tracks <nom> [--add NUMERO]` | Les tests d'un bot et sa production : versions, testeurs, lien, avis |
| `technas promote <nom> --from internal\|external [--to production]` | Fait monter une version testée, sans nouveau déploiement |
| `technas rollback <nom> [version]` | Retour à la version précédente, ou à celle que vous nommez |
| `technas secrets set <nom> <CLE>` | Pose un secret. La valeur est lue sur l'entrée standard, ou demandée sans écho au terminal. **Jamais en argument** |
| `technas secrets unset <nom> <CLE>` / `technas secrets list <nom>` | Retire un secret / liste les noms (les valeurs ne ressortent jamais) |
| `technas settings set <nom> <réglage> <valeur>` / `technas settings unset <nom> <réglage>` / `technas settings list <nom>` | Change un réglage déclaré (`Bot(…, settings=[Setting("images", choices=[…], default="noir_et_blanc")])`, lu par `ctx.settings["images"]` ou `ctx.settings.get("images", "noir_et_blanc")`) **sans redéployer** : chaque événement suivant porte la valeur à jour, défauts compris ; un réglage inconnu ou une valeur hors liste est refusé. Ce n'est pas un secret. Essai : `bot.test_message("…", settings={"images": "couleur"})`, `technas run . --setting images=couleur` |
| `technas channels connect <nom> <instagram\|messenger\|whatsapp> --return-url URL [--expires-in N] [--reference ID] [--quiet-after-team-reply MINUTES]` / `technas channels disconnect <nom> <canal> <compte>` / `technas channels list <nom>` | Un lien qui connecte un compte Instagram ou une page Facebook au bot (son propriétaire l'ouvre ; écrit le lien, sa durée et ce que la page de retour reçoit) / le bot n'y répond plus / les comptes connectés : canal, nom, ouvert ou non, minutes de silence après une réponse de l'équipe. Ouvert compte par compte |
| `technas profile get <nom> <numéro>` / `technas profile delete <nom> <numéro>` / `technas profile export <numéro>` / `technas profile erase <numéro>` | Ce qu'un bot garde d'une personne (`ctx.profile`) / l'oublier / ce que chaque bot de l'app garde d'elle / l'oublier partout. Par numéro, jamais une liste |
| `technas logs <nom> [-n 20] [--follow]` | Les derniers passages : issue, durée, ce que `ctx.log` a écrit. `--follow` relève toutes les 2 secondes jusqu'à Ctrl-C (avec `--json` : un passage par ligne) |
| `technas invoke <nom> --message "42"` | Joue une fois la version en service. Aussi `--choice`, `--state`, `--tool … --arg cle=valeur`, `--raw`, `--media https://…`, `--reply-to`, `--location`, les options d'appel et de reprise de `run`, ou l'événement en JSON. N'envoie rien à personne |
| `technas handoffs` | Qui le bot a remis à l'équipe, le plus récent d'abord : numéro, date, par qui (`bot`, `AI`, `call`, `failure`), ce que la personne a écrit, puis `with your team · bot silent for 1 h 30 more` ou `bot answers`. `--json` : la réponse de l'API (`handoffs`, `pause_s`, `team`) |
| `technas phone` | Les numéros de téléphone où le bot décroche, un par ligne : numéro, puis `shared` (prêté par Technas) ou `own` (celui du compte). `--json` rend la réponse brute |
| `technas handback <numéro>` / `technas handback --all` | Rend une conversation au bot, qui répond de nouveau tout de suite. `--json` : `{"returned": true}`, ou le nombre de personnes avec `--all` |
| `technas remove <nom>` | Supprime le bot, ses versions et ses secrets |
| `technas upgrade [--check]` | Installe la dernière version de `technas` avec le Python courant. `--check` dit seulement s'il y en a une (code 0) |
| `technas mcp` | Les mêmes commandes en serveur MCP (entrée et sortie standard) |

`--json` rend ce que l'API a rendu (à préférer quand c'est vous, l'agent, qui lisez la sortie) ; une erreur y porte `code`, `message`, `defects` et `fix`. Code de sortie : 0 réussi, 1 erreur, 2 ligne de commande fausse. Le secret vient de `TECHNAS_SECRET`. Ni lui ni la valeur d'un secret du bot ne sont jamais affichés : ne les affichez pas non plus.

**Mise à jour** : après une commande, au plus une fois par jour et seulement dans un terminal, la commande écrit deux lignes sur la sortie d'erreur quand une version plus récente existe (`technas X.Y.Z is available (you have A.B.C).` puis `Update: technas upgrade`). Jamais avec `--json`, ni pour `mcp` et `guide` ; `TECHNAS_NO_UPDATE_CHECK=1` ou `CI` la désactive. Ne lancez `technas upgrade` qu'avec l'accord de l'utilisateur : il change le paquet installé.

**pip lent ou en échec** pendant `deploy` ou `check` : si la configuration pip du poste nomme un index privé qui ne répond pas, relancez avec `PIP_CONFIG_FILE=/dev/null technas deploy …`.

**Serveur MCP** : `{"mcpServers": {"technas": {"command": "technas", "args": ["mcp"], "env": {"TECHNAS_SECRET": "tps_test_…"}}}}`. Outils : `technas_guide`, `technas_init`, `technas_check`, `technas_run`, `technas_deploy`, `technas_list`, `technas_versions`, `technas_tracks`, `technas_promote`, `technas_rollback`, `technas_logs`, `technas_invoke`, `technas_remove`, `technas_secrets_list`. **Aucun outil ne pose un secret** : donnez à l'utilisateur la commande `technas secrets set <nom> <CLE>`. `technas_run` et `technas_invoke` jouent aussi un appel (`call_start`, `call_speech`, `call_keys` avec `keys_end`, `call_end`, `reason`) une reprise (`before_reply`, `tool_call` avec `arguments`, `after_reply`, `unknown`) et un rappel (`due` avec `attempt`), et prennent `media` (un chemin pour `technas_run`, une adresse `https://` pour `technas_invoke`), `reply_to` et `location` (`"6.13,1.22"`).

### Repli, limites, réseau

- **Le repli** : si le code plante, traîne ou répond mal, la personne reçoit le `fallback` du bot (`repli` sur le fil) et le passage paraît dans `logs` (`crash`, `timeout`, `memory`, `invalid_response`). Écrivez toujours un `fallback` : le bot ne reste jamais muet.
- **L'archive** : 10 Mo zippée, 50 Mo dépliée et 5 000 fichiers au plus, paquets compris. Sont laissés de côté `.git`, `__pycache__`, `.venv`, `venv`, `.technas`, `.pytest_cache`, `.env*`, `*.pyc`, `.DS_Store` et les liens ; `node_modules` est **inclus** s'il existe.
- 5 bots par compte, 10 versions gardées, 20 secrets de 4 Ko, 128 Mo par passage, une réponse de 64 Ko au plus.
- **Le délai** : `timeout` est le temps qu'une réponse peut prendre, en secondes : on choisit, de 1 à 30 (3 par défaut). Au-delà, la personne reçoit le repli. **Si le bot a au moins un outil appelé par notre IA (`@bot.tool`), le plus qu'on peut choisir est 6, pour tout le bot** (messages compris) : l'IA attend l'outil pendant une conversation en direct. **Le même 6 vaut pour un bot qui répond aux appels ou déclare un point de reprise sur l'IA.** C'est UNE valeur par bot ; `technas check` refuse une valeur plus grande et dit laquelle écrire.
- **Le nom du bot** (`Bot("suivi_commande")`) est son identifiant sur le compte : celui de `technas deploy`, `invoke`, `logs`, `remove`, et celui qu'on écrit dans le parcours (`"fonction": "<nom>"`, `"fonctions": [...]`). Il n'est jamais montré aux personnes qui écrivent. Un bot, ses secrets et sa mémoire sont rangés par (compte, nom) : **changer le nom puis déployer crée UN AUTRE bot**, l'ancien reste en service avec ses secrets et sa mémoire. Ne renommez pas un bot en service sans le dire à l'utilisateur.
- **Des constantes, jamais de chaînes magiques** : `from technas.bot import Timezone, Language` ; `Timezone.AFRICA_LOME`, `Timezone.EUROPE_PARIS` (tous les fuseaux IANA), `Timezone.UTC`, `Language.FR`, `Language.EN`, `Language.FR_FR`. Préférez une ville (elle suit l'heure d'été) ; `Timezone.offset(hours=1)` est un écart fixe avec l'heure universelle, en heures entières de -12 à +14 (sur le fil `Etc/GMT-1` : le signe inversé de la norme est caché). `Bot(timezone=…)` accepte aussi un `zoneinfo.ZoneInfo`. Une chaîne reste acceptée ; une chaîne inconnue est refusée par `technas check` avec la constante la plus proche. Écrivez de même les mots du développeur : étapes de la mémoire, identifiants des boutons (la même constante dans `Choice(…)` et `@bot.on_choice(…)`), noms des secrets, `Model.FAST` pour le modèle d'IA, et, avec les appels et l'IA, les raisons de fin d'appel (`call.reason`), les raisons de `@bot.on_unknown` (`message.reason`) et les noms des outils gardés (le modèle `--more` les écrit `CallEndReason.SILENCE`, `UnknownReason.UNKNOWN`, `Tools.ORDER_STATE`). Ne restent en chaînes que les textes lus par les personnes et les hôtes de `network`.
- **Plusieurs messages** : les textes d'une réponse arrivent en UN message, dans l'ordre écrit, une ligne vide entre eux (`Reply.text("A").text("B")` : un message). Un message PAR texte se demande : `.with_bubbles(Bubbles.PER_TEXT)` (deux messages, chacun facturé et compté dans l'enveloppe). Pour deux lignes sans ligne vide : un seul texte avec un saut de ligne, `Reply.text("A\nB")`. Un `Reply` est immuable : chaque appel (`.text`, `.link`, `.choices`, `.handoff`) rend un NOUVEAU `Reply` ; gardez ce que l'appel rend.
- **Des objets plutôt que des dictionnaires** : un outil peut rendre une dataclass à vous, et `ToolResult(order)` comme `Json(booking)` en prennent une aussi. Elle est dépliée en objet JSON à la construction du résultat, avec tout ce qu'elle contient : une autre dataclass, une liste, une constante d'un `Enum` (sa valeur), un `datetime` ou une `date` (son texte ISO), un `Decimal` (un nombre), un `Money` (`{"amount": 5000, "currency": "XOF"}`). Une seule règle pour les deux. Une valeur qui ne s'écrit pas en JSON est refusée à cet endroit, par une phrase, pas au moment où la réponse part. Un `dict`, une `list` et un `str` restent acceptés et rendent la même réponse qu'avant. Ce qui voyage reste du JSON : l'objet est déplié dans votre propre code, et cela ne coûte rien de mesurable à côté d'un échange sur le réseau.
- **Plusieurs fichiers** : un bot peut être réparti sur plusieurs fichiers et dossiers, tout le dossier est emballé (`from boutique.livraison import delivery_fees` ; pour Node, des imports relatifs : `import { deliveryFees } from "./boutique/livraison.mjs"`). `technas init --more` le montre ; sans nom de dossier il crée `mon_bot_exhaustif`.
- **Le rendu du terminal** : couleurs, étapes en direct, conversation pour `run` et `invoke`. Un appel se lit `Caller › …` puis `Bot (voice) › …` (puis les messages WhatsApp en `Bot › …`, `hangs up` ou `handed over to a person of your team`), sa fin `Call ended · <raison> · <n> s · <n> turns` ; une reprise `AI › nom(cle=valeur)` puis `✓ allowed`, `✗ denied · <raison>` ou `! replaced · cle=valeur`, et `left to the Technas AI`, `sent as it is` ou `the Technas handover is sent` quand le bot laisse faire. `technas check` ajoute les lignes `calls`, `ai`, `instructions` (`yes`, jamais le texte) et `media` à son tableau. Vous, l'agent, lisez `--json` (ou `--raw`) : sa sortie est de la donnée, la même dans un terminal et ailleurs, et ne porte jamais de couleur. Les couleurs sont coupées aussi par `TECHNAS_PLAIN=1` (plus rien ne bouge), `--no-color`, `NO_COLOR`, `TERM=dumb`, `CI` et hors terminal ; `FORCE_COLOR=1` les force. `technas chat` et les questions de `technas init` sont pour une personne dans un terminal : hors terminal `chat` rend l'erreur `not_a_terminal`, utilisez `technas run`.
- Un appel : accueil de 3 à 400 signes, 1 à 600 signes dits par tour, 3 messages WhatsApp (textes, liens, fichiers) par tour et après l'appel, un seul bot par compte. Une reprise : 1 à 5 textes, liens, fichiers et passage de main, raison de refus de 300 signes, consignes de 1 à 2 000 signes.
- Une réponse : 5 actions au plus, un texte de 3 500 signes, 2 liens (`https://`, bouton de 20 signes), 3 fichiers (adresse `https://` de 2 000 signes, légende de 1 000), une citation, 1 à 10 choix (titre de 20 signes ; jusqu'à 3 des boutons, au-delà une liste WhatsApp dont la ligne tient 24 unités UTF-16, un émoji compte 2 ; le choix revient pareil dans `message.choice`). 8 outils par bot. Un fichier reçu : 16 Mo au plus, gardé 24 heures, lien de 15 minutes.
- Depuis le code : texte, lien, fichiers par leur adresse `https://`, choix et passage de main. Un fichier fabriqué par le bot (des octets) ne s'envoie pas encore ; le paiement en étape reste dans le parcours.
- **Réseau** : *outbound network is open* (le réseau sortant est ouvert) ; nommez chaque hôte que le code appelle dans `Bot(network=["api.example.com"])` (`reseau` sur le fil).

### Le format du fil (référence, à ne pas écrire à la main)

`Bot`, `Reply`, `Say`, `ToolCall` et `ToolResult` le produisent. Un bot écrit pour la 0.5.0 (un `handle(event, ctx)` nu et un `technas.json` complet) s'en sert encore et se déploie sans changement.

| Le code reçoit | Quand | Il rend |
|---|---|---|
| `{"type": "whatsapp.message", "channel": "whatsapp", "text", "from", "name", "id", "choice", "media": {"kind", "mime", "size", "name", "url", "expires"} \| null, "media_refused", "reply_to": {"id"} \| null, "location": {"latitude", "longitude"} \| null, "country", "language", "timezone", "now", "state"}` | une personne écrit dans une étape dont l'action est `{"type": "ia", "fonction": "suivi_commande"}` | `{"actions": […], "etat": {…}}` : 1 à 5 actions parmi `texte`, `lien`, `media` (`{"type": "media", "genre": "image" \| "audio" \| "video" \| "document", "url", "legende", "nom"}`, 3 au plus), `choix`, `humain` ; `"citer": "<id>"` fait citer ce message par le premier message envoyé ; `etat` remplace la mémoire (`null` l'efface) |
| `{"type": "connector.tool", "outil": "etat_commande", "arguments": {…}, "from": "…"}` | l'IA d'une étape dont l'action est `{"type": "ia", "fonctions": ["suivi_commande"]}` appelle un outil | `{"contenu": …, "liens": […]}` |

| `{"type": "call.start", "call"}` | une personne appelle le numéro | `{"dire": "…"}` : 3 à 400 signes |
| `{"type": "call.keys", "call", "keys", "end", "turn", "elapsed"}` | la personne a tapé des touches (`end` : `terminator`, `timeout` ou `max` ; `keys` sans le `#` final) | la réponse de `call.speech` |
| `{"type": "call.speech", "call", "text", "turn", "elapsed"}` | la personne vient de parler | `{"dire": "…", "fin": "raccrocher" \| "humain", "actions": […]}` : `dire` obligatoire, 1 à 600 signes ; 0 à 3 actions `texte`, `lien` ou `media` |
| `{"type": "call.end", "call", "reason", "duration", "turns", "transcript"}` | l'appel est fini | `{"actions": […]}` : 0 à 3 actions `texte`, `lien` ou `media` ; `{}` est valable |
| `{"type": "ai.before_reply", "text"}` | avant que l'IA d'une étape `fonctions` réponde | `{"passer": true}` ou `{"actions": […]}` : 1 à 5 actions `texte`, `lien`, `media`, `humain` |
| `{"type": "ai.tool_call", "tool", "arguments", "text"}` | avant chaque outil que l'IA appelle | `{"decision": "permettre"}`, `{"decision": "refuser", "raison"}` ou `{"decision": "modifier", "arguments"}` |
| `{"type": "ai.after_reply", "text", "reply", "tools"}` | l'IA a écrit sa réponse | `{"passer": true}` ou `{"actions": […]}` |
| `{"type": "ai.unknown", "text", "reason"}` | l'IA ne répond pas | `{"passer": true}` ou `{"actions": […]}` |

Chaque événement d'appel et d'IA porte aussi `from`, `country`, `language`, `timezone`, `now` et `state` ; chaque réponse accepte `etat`.

Manifeste envoyé par `deploy` : `nom`, `runtime`, `entree`, `evenements`, `outils`, `delai_s`, `reseau`, `repli`, `fuseau`, `langue`, `consignes` (ce qu'ajoute `bot.instructions(…)`), `medias` (`true` quand le bot lit les fichiers reçus), `equipe` (`{"email"?: "…", "whatsapp"?: "<chiffres sans +>", "avis"?: "les_deux" | "le_premier"}`, posé par `Bot(…, team=Team(…))` : un contact au moins, clés absentes omises, `avis` omis pour le défaut `les_deux` ; `"silence_min"?: 0 à 1440` ; l'ancienne forme `{"email": "…"}` reste valable ; une seule adresse, 254 signes au plus). Tout type d'événement qui finit par `.message` est traité comme un message : un autre canal viendra sous `<canal>.message`, avec son `channel`.

### Erreurs

`from technas.functions import FunctionsError` : `error.code`, `error.defects`, `error.status` (0 avant tout appel).

| `error.code` | Que faire |
|---|---|
| `invalid_function` | Corriger chaque ligne de `error.defects` (bot qui ne se charge pas, limites, paquet sans roue, code refusé), puis `technas check`. Levée avant tout appel quand c'est le dossier qui est faux |
| `not_found` | Nom mal formé, ou bot inconnu de ce compte et de ce mode (test/réel) |
| `unavailable` | L'hébergement est momentanément arrêté chez Technas : le dire à l'utilisateur. Avec `status` 0 : Technas injoignable, refaire le même appel |
| `invalid_request` | Corriger les champs de `error.errors` |
| `rate_limited` | Ralentir, réessayer |

## Une API JSON hébergée : `technas.web`

Besoin : l'utilisateur veut une petite API derrière son site (formulaire de rendez-vous, tarifs, état d'une commande) sans tenir de serveur. C'est une fonction hébergée d'un autre genre : une requête web entre, du JSON sort. **Pilote** : le web s'ouvre compte par compte ; d'ici là `technas deploy` répond par un refus clair, à dire à l'utilisateur, et tout marche en local. **Du JSON seulement** : pas de page, pas de HTML, pas de cookie, pas de session, pas de cache, pas de domaine propre. Ne proposez pas `technas.web` pour servir un site. Une fonction est soit un bot, soit une app web : jamais `Bot` et `App` dans le même dossier.

```python
# web.py
from dataclasses import dataclass

from technas.bot import Context
from technas.web import App, Json, Origin, Request, Status


class Path:                                    # les adresses, écrites une fois
    PRICES = "/api/tarifs"
    PRICE = "/api/tarifs/{code}"               # request.params["code"]
    BOOKINGS = "/api/rendez-vous"


@dataclass(frozen=True)
class Booking:                                 # ce qu'attend POST /api/rendez-vous
    service: str
    day: str
    phone: str


app = App("garage_api", origins=[Origin("https://example.com")], timeout=3)


@app.get(Path.PRICES)
def prices(request: Request, ctx: Context) -> Json:
    return Json([{"code": "vidange", "price": 15000}])


@app.get(Path.PRICE)
def price(request: Request, ctx: Context) -> Json:
    if request.params["code"] != "vidange":
        return Json.error(Status.NOT_FOUND, "unknown service")
    return Json({"price": 15000})


@app.post(Path.BOOKINGS, body=Booking)         # un corps qui ne va pas : 422, book() n'est pas appelée
def book(request: Request, ctx: Context) -> Json:
    booking = request.body                     # un Booking
    ctx.log("booking", booking.service, booking.day)
    return Json({"number": request.id}, status=Status.CREATED)


handle = app.handle                            # Technas appelle handle(event, ctx) : gardez cette ligne
```

Règles :

- Partez du modèle : `technas init my_api --web` écrit `web.py`, `test_web.py` et `technas.json` (`--runtime node` : `web.mjs`). `--web` ne va pas avec `--more`.
- **Aucune chaîne magique** : `Method.GET`, `Status.NOT_FOUND`, `Origin.ANY`, et les chemins dans une classe de constantes (`class Path`), seuls textes libres. Un chemin : minuscules, chiffres, `.`, `-`, `_` entre deux `/`, ou un paramètre `{code}` ; pas de `/` final.
- Les objets (`from technas.web import App, Route, Request, Json, Origin, Status, Method, Served, WebError, Unprocessable`) : `App(name, origins=[…], timeout=3, timezone=…, language=…, network=[…], sdk=False)` ; `@app.get(path)`, `@app.post(path, body=Type)`, `@app.put`, `@app.patch`, `@app.delete` ; `Request` (`.id`, `.method`, `.path`, `.params`, `.query`, `.headers`, `.body`, `.visitor`, `.origin`, `request.query_as(Type)`) ; `Json(value, status=Status.CREATED)` ; `Json.error(Status.NOT_FOUND, "phrase")` rend `{"error": "not_found", "message": "phrase"}`.
- Un corps typé (`body=Booking`, une dataclass) est vérifié AVANT le code : champ manquant, champ en trop ou mauvais type donnent 422 `{"error": "unprocessable", "message": …, "fields": […]}`. N'écrivez pas cette vérification à la main.
- `origins` : les sites dont les pages lisent les réponses depuis un navigateur. `Origin("https://example.com")` (https, l'hôte, rien après), `Origin.local(5173)` pour un site en cours d'écriture, `Origin.ANY` seul pour une API publique. Demandez l'adresse du site à l'utilisateur, n'en inventez pas. 5 au plus.
- La requête ne porte que `accept-language`, `content-type` et `user-agent` : jamais de cookie ni d'autorisation, donc pas de connexion d'utilisateur par cet en-tête. `ctx.state` n'existe pas (erreur) : ce qui doit durer va dans le stockage de l'utilisateur, dont l'hôte est nommé dans `App(network=[…])`.
- L'adresse publique porte un identifiant aléatoire, pas le nom. Elle n'est pas un secret : ce qui doit rester privé est vérifié par le code. Jamais de numéro de téléphone ni de donnée personnelle dans `ctx.log`.
- Limites : 16 Ko reçus (`MAX_BODY_BYTES`), 64 Ko rendus (`MAX_RESPONSE_BYTES`), 20 routes (`MAX_ROUTES`), 5 origines (`MAX_ORIGINS`), chemin de 200 caractères (`MAX_PATH`), 20 requêtes par minute et par visiteur pour l'instant ; le web a ses propres compteurs, à part de ceux des bots. En-têtes transmis : `HEADERS`. Événement : `EVENT` (`"web.request"`).
- Technas répond seul, sans appeler le code : 404 (adresse inconnue), 405 (autre méthode), 413 (corps trop lourd), 400 (corps qui n'est pas du JSON), 204 à la pré-requête, 429 et 503 aux limites, 502 quand le code tombe. Une route qui lève une exception : 500 `{"error": "server_error"}`, la trace dans `technas logs`.

Essayer, vérifier, déposer :

```bash
technas init my_api --web                      # web.py, test_web.py, technas.json
technas run my_api --web                       # http://127.0.0.1:8787 (--port 8080 change le port)
curl http://127.0.0.1:8787/api/tarifs          # dans un autre terminal
technas run my_api --get /api/tarifs           # une requête, sans serveur
technas run my_api --post /api/rendez-vous --data '{"service": "vidange", "day": "2026-12-20", "phone": "+22890000000"}'
technas check my_api                           # tout ce que deploy vérifie ; rien n'est envoyé
technas deploy my_api                          # affiche l'adresse publique
technas invoke my_api --get /api/tarifs        # une requête sur la version en service
technas logs my_api                            # méthode, chemin déclaré, statut
```

`technas run . --web` tourne jusqu'à Ctrl-C : c'est l'utilisateur qui le lance (un agent joue plutôt `technas run . --get /api/tarifs`, qui rend la main). Les tests se jouent sans réseau : `app.test_get(path)`, `app.test_post(path, body)`, `app.test_put`, `app.test_patch`, `app.test_delete` rendent un `Served` (`.status`, `.json`, `.logs`) ; l'identifiant et le visiteur d'essai sont `TEST_REQUEST_ID` et `TEST_VISITOR`.

```python
# test_web.py
from technas.web import TEST_REQUEST_ID, Method, Status
from web import Path, app

def test_a_booking_is_created():
    served = app.test_post(Path.BOOKINGS, {"service": "vidange", "day": "2026-12-20", "phone": "+22890000000"})
    assert served.status == Status.CREATED and served.json == {"number": TEST_REQUEST_ID}

def test_a_body_that_does_not_fit_is_a_422():
    served = app.test_post(Path.BOOKINGS, {"service": "vidange"})
    assert served.status == Status.UNPROCESSABLE and served.json["fields"] == ["day", "phone"]

def test_the_prices():
    assert app.test_get(Path.PRICES).json == [{"code": "vidange", "price": 15000}]
    assert {"method": Method.GET, "path": Path.PRICES} in app.manifest()["web"]["routes"]
```

Depuis le code : `from technas.functions import web_event` puis `t.functions.invoke("garage_api", web_event(Method.GET, "/api/tarifs"))` ; `t.functions.get("garage_api").web.url` rend l'adresse publique. Outils MCP : `technas_init` accepte `web`, `technas_run` et `technas_invoke` acceptent `get`, `post`, `put`, `patch`, `delete` et `data`. Manifeste écrit par l'`App` (à ne pas écrire à la main) : `"evenements": ["web.request"]` et `"web": {"routes": [{"method": "GET", "path": "/api/tarifs"}], "origines": ["https://example.com"]}`. Ce que répond Technas seul se lit mot pour mot en local : `{"error": "not_found", "message": "Not found"}`, `method_not_allowed` (avec l'en-tête `Allow`), `payload_too_large`, `bad_request`, `unavailable`. `--origin https://example.com` joue ce qu'envoie le navigateur d'une page de ce site.

## IA : `t.llm`

L'IA de Technas, seule, payée en **crédits IA** prépayés chez Technas : le solde et les mouvements se lisent dans la Console Technas (Développeurs › Crédits IA). Un solde par app et par mode (test/réel), partagé avec l'action `ia` des parcours WhatsApp. **N'écrivez aucun prix ni aucune conversion en monnaie des crédits IA** dans l'app de l'utilisateur : on parle de « crédits IA », rien d'autre.

1. **Côté serveur seulement.** L'interface appelle le serveur de l'app, qui appelle Technas : sinon n'importe qui dépenserait les crédits IA.
2. Pour `model`, écrivez une constante, `from technas import Model`. Par besoin : `Model.FAST` (défaut, réponses courtes), `Model.BALANCED` (rédaction, jugement), `Model.EXPERT` (raisonnement difficile) ; Technas choisit le modèle. Si l'utilisateur nomme un modèle précis : `Model.CLAUDE_HAIKU_4_5`, `Model.CLAUDE_SONNET_4_6`, `Model.CLAUDE_OPUS_4_7`, `Model.CLAUDE_HAIKU_5_5`, `Model.CLAUDE_SONNET_5_6` (ces deux derniers réfléchissent d'abord : jusqu'à 1 536 jetons en plus de `max_tokens`, débités s'ils servent ; ils ignorent `temperature`) ; ce modèle répond, ou l'erreur `model_unavailable`, jamais un remplaçant. **Tout passe par Technas** : ne demandez jamais la clé d'un fournisseur et n'écrivez pas son identifiant nu (`claude-…`, `gpt-…`), il serait refusé (`unknown_model`). Pour tout un bot : `Bot(…, sdk=True, model=Model.CLAUDE_SONNET_4_6)` ; un `model` sur un appel l'emporte ; un `Setting` à la place du nom se change depuis la Console. Un modèle plus grand est plus lent que les 3 secondes d'un bot : ajoutez `timeout=15`.
3. `chat` rend une réponse entière ; `stream` la rend au fil de l'eau, son dernier morceau porte `usage` et `credits_charged`.
4. **Dites à quoi sert chaque appel** : `label="correction d'une réponse"` sur `chat` / `stream`, ou un bloc `with technas.labelled("bilan vocal", person=…, exchange=…):` autour de plusieurs appels payants (IA, voix, images). La Console montre ce libellé sur chaque mouvement de crédits IA et regroupe les débits d'un même échange ; sans lui, elle écrit « IA par l'API ». Dans un bot, le bot, la personne et le message sont remplis seuls : ne passez que `label`. Jamais de donnée sensible dans un libellé (un numéro est masqué par Technas, le reste est écrit tel quel).

```python
# FastAPI (serveur)
from fastapi import FastAPI, HTTPException
from technas import ErrorCode, Role, Model
from technas.llm import AIError

from technas_client import t

app = FastAPI()


@app.post("/api/resume")
def resume(corps: dict):
    try:
        reponse = t.llm.chat(
            model=Model.FAST,                      # ou Model.BALANCED, Model.EXPERT, Model.CLAUDE_SONNET_4_6
            messages=[
                {"role": Role.SYSTEM, "content": "Résume le texte en deux phrases, en français."},
                {"role": Role.USER, "content": corps["texte"]},
            ],
            max_tokens=300,
        )
    except AIError as error:
        if error.code == ErrorCode.INSUFFICIENT_CREDITS:
            # Dire à l'utilisateur que les crédits IA sont épuisés. NE PAS réessayer.
            raise HTTPException(402, "Les crédits IA sont épuisés.")
        raise
    return {"resume": reponse.content}
```

La réponse (`ChatResult`) : `content`, `model`, `id`, `finish_reason`, `usage`, `credits_charged`, `raw`. `t.llm.balance().balance` peut être négatif. `t.llm.catalog()` rend, pour chaque modèle, `id`, `credits_per_1k_input`, `credits_per_1k_output`, `default`.

Vérifié avant tout appel (sinon `invalid_request`, statut 0, rien ne part) : 1 à 100 messages ; `role` vaut `system`, `user` ou `assistant` ; `content` est une chaîne ; `max_tokens` entier de 1 à 4096 ; `temperature` de 0 à 2 ; `response_format` vaut `"text"` ou `"json_object"`.

| `error.code` | Statut | Que faire |
|---|---|---|
| `insufficient_credits` | 402 | Rien n'a été appelé ni débité. Le **dire** à l'utilisateur. **Ne jamais réessayer en boucle** : `error.retryable` est faux |
| `invalid_request` | 0 ou 422 | Corriger les champs de `error.errors` |
| `unknown_model`, `unknown_voice` | 422 | Écrire une constante `Model` ou `Voice` |
| `model_unavailable` | 503 | Le modèle précis demandé ne répond pas, rien n'est débité : refaire l'appel un peu plus tard, ou proposer `Model.FAST` à l'utilisateur |
| `ai_not_available` | 404 | La clé n'est rattachée à aucune app : demander à l'utilisateur de vérifier sa clé |
| `missing_api_key`, `invalid_api_key` | 401 | Secret refusé : demander à l'utilisateur d'en vérifier la valeur dans la console |
| `rate_limited` | 429 | Ralentir, réessayer |
| `unavailable` | 503 ou 0 | IA ou crédits injoignables, rien n'est débité : refaire le même appel, avec un délai |

## Voix : `t.speech`

Mêmes crédits IA que `t.llm`, mêmes erreurs (`AIError`), même règle : côté serveur seulement.

| Besoin | Appel | Débité |
|---|---|---|
| Transcrire un audio (25 Mo, 10 min) | `t.speech.transcribe(audio, language=Language.FR)` → `text`, `language`, `duration_seconds`, `credits_charged` ; `audio` : des octets, un chemin ou un fichier binaire ouvert | par minute d'audio |
| Dire un texte (4 000 caractères) | `t.speech.synthesize("Bonjour.", voice=Voice.NINA, format=AudioFormat.MP3)` → `audio` (octets), `content_type`, `credits_charged` | pour 1 000 caractères |
| Choisir une voix | constante `Voice.ALBA` (défaut), `Voice.ELIOTT`, `Voice.FLORE`, `Voice.NINA`, `Voice.OSCAR`, `Voice.SOPHIE`, et la voix des appels `Voice.CALL` (`Voice.MARIN`) ou `Voice.CEDAR`, pour enregistrer un menu d'appel ; `t.speech.voices()` les liste | rien |
| Converser à la voix (en direct) | `t.speech.realtime()` (extra `[realtime]`) : une session aux événements OpenAI Realtime | à chaque tour |
| Brancher LiveKit, Pipecat… | `t.speech.realtime_endpoint()` → `url`, `base_url`, `api_key`, `headers` | à chaque tour |

N'inventez pas d'identifiant de voix ni de modèle, et n'affichez jamais de prix ni d'équivalent en euros des crédits IA.

## Images : `t.images`

Mêmes crédits IA que `t.llm`, mêmes erreurs (`AIError`). Aujourd'hui un seul fournisseur : `ImageProvider.FLUX` (FLUX.1 [schnell], sur la carte graphique de Technas), ouvert par défaut ; les autres s'ajouteront à la même liste, fermés tant que l'environnement ne les ouvre pas dans la Console (app › Accès de l'API).

| Besoin | Appel | Débité |
|---|---|---|
| Générer une image (PNG, ~15 s) | `t.images.generate("A red bicycle against a blue wall", width=1024, height=768, seed=7)` → `url` (expire vite), `credits_charged`, `width`, `height`, `seed` ; `image.save("velo.png")` ou `image.download()` | par image, seulement si elle revient |
| Savoir quels fournisseurs sont ouverts | `t.images.providers()` → `providers` (`provider`, `model`, `enabled`), `enabled`, `images_per_day` | rien |

Écrire pour FLUX : décrire ce qu'on veut VOIR. Une consigne négative fait apparaître ce qu'elle nomme (« no bicycle » dessine un vélo). FLUX écrit mal un texte et dessine mal les mains : ajoutez le texte ensuite, par le code. Une image à la fois par environnement (`Limit.IMAGES_CONCURRENT`) et un plafond par jour (`Limit.IMAGES_PER_DAY`), levés en `LimitReached`.

## Comptes sociaux : `t.social`

Lire le profil et les publications Instagram d'une personne, avec son accord. Lecture seule ; le jeton d'accès ne quitte jamais Technas.

| Besoin | Appel |
|---|---|
| Relier son compte | `t.social.account("user-42").connect(return_url="https://…")` → `SocialLink` : `.url` (y envoyer la personne, sert une fois), `.expires_in` |
| Relier son TikTok | `t.social.account("user-42", SocialProvider.TIKTOK).connect(return_url="https://…")` ; les mêmes gestes ensuite. `.cover_url` est la couverture : TikTok ne rend jamais le fichier d'une vidéo |
| Savoir où elle en est | `t.social.account("user-42").status()` → `SocialStatus` : `.linked`, `.available`, `.username`, `.since`, `.needs_relink` |
| Lire son profil | `t.social.account("user-42").profile(limit=12)` → `SocialProfile` : `.username`, `.name`, `.bio`, `.website`, `.posts` (`SocialPost` : `.caption`, `.type`, `.cover_url`, `.media`) |
| Oublier l'accès | `t.social.account("user-42").disconnect()` |

`"user-42"` est VOTRE identifiant de la personne (minuscules, chiffres, `-`, `_`), jamais un numéro ni un e-mail. Au retour sur votre page : `SocialOutcome.of(query)` rend `LINKED`, `REFUSED`, `MISSING_PERMISSION` ou `ERROR` ; il sert à afficher, l'état se lit par `status()`. `NotLinked` (`.expired`) : relancer `connect`. Copiez les images : leur adresse expire en quelques jours. Avant le premier appel, dans la Console : service « Comptes sociaux » allumé et adresse de retour déclarée (Accès de l'API).

## Identité : `t.identity`

Technas Identity vérifie qu'un nom correspond à une pièce d'identité : la personne ouvre un lien, montre sa pièce et son visage au prestataire ; l'app ne voit jamais la pièce, seulement le verdict et le nom lu dessus. Payé par le compte, en crédits Technas, au verdict facturé. Ouvert compte par compte (`IdentityNotAvailable` sinon) ; `tps_test_` vérifie dans le bac à sable du prestataire.

| Besoin | Appel | Débité |
|---|---|---|
| Ouvrir une vérification | `t.identity.start(person="user-42", declared_name="Awa Mensah", return_url=…, country=Country.TG)` → `IdentityVerification` : `.url` (le lien à envoyer), `.expires_at`, `.state` | au verdict |
| Lire où elle en est | `t.identity.status(person="user-42")` → `IdentityStatus` : `.verified`, `.state` (`IdentityState.VERIFIED`, `PENDING`… ; `.pending`), `.name` (lu sur la pièce, seulement vérifiée), `.since`, `.document` (`IdentityDocument` : `type`, `country`) | rien |
| Dans un bot hébergé, pour la personne du tour | `ctx.identity.start("Awa Mensah", country=Country.TG)`, `ctx.identity.status()` : Technas sait qui écrit, le code ne peut pas demander la vérification d'un autre | au verdict |

`person` est VOTRE identifiant stable de la personne (jamais un numéro en clair si vous pouvez l'éviter). Erreurs : `IdentityNotAvailable` (compte fermé, ou bot déployé avant 0.45.0 : le redéployer), `NoCreditsForIdentity`, `IdentityUnavailable` (service muet), `IdentityError`. Essai : `bot.test_identity` (`MemoryIdentity` : `.verify(nom)`, `.reject()`, `.withdraw()`).

**Documents vérifiables.** `Reply.card(…, verifiable=True, ui_language=Language.FR)` ajoute un QR vers une page publique de Technas qui confirme ce que la carte affirme ; le sceau « Identité vérifiée » et le nom lu sur la pièce n'apparaissent que si Technas Identity a vérifié la personne (écrits par Technas, jamais par le code). `Reply.report(style=CardStyle.KENTE, name=…, big="B1", language="Anglais", questions=[ReportQuestion(1, "Écoute", True, 42, topic="Logement")], total_seconds=…, verifiable=True)` envoie un PDF de niveau : page 1 le résultat, puis une ligne par question (numéro, compétence, juste ou non, temps, et le thème si `topic` est donné : 0.48.0), puis signature, identité et QR. Jamais l'énoncé, les options, la réponse ni la correction. « niveau estimé », jamais « certifié ».

**Déroulé du test.** `run=TestRun(TestMode.WRITTEN, 20, total_seconds=540, skills=[SkillScore("Écoute", 7, 10), SkillScore("Grammaire", 9, 10)], read_receipts=True)` se passe à `Reply.card(…)` comme à `Reply.report(…)` (`from technas.bot import SkillScore, TestMode, TestRun`). `TestMode` : `WRITTEN` (à l'écrit), `CALL` (pendant un appel), `LISTENING` (audios écoutés, réponses écrites). 1 à 200 questions, 8 compétences au plus (`SkillScore(name, correct, asked)`, nom de 40 caractères, `correct` ≤ `asked`), secondes arrondies à l'entier, jamais « certifié », « diplôme » ni « TOEIC » ; une valeur fausse lève `ReplyError` à la construction. La page de vérification montre le mode, le nombre de questions, le temps total, le score par compétence et la ligne « confirmations de lecture WhatsApp activées ou non » (`read_receipts` ; `None` : inconnu). Le temps est compté depuis la lecture si elles sont activées, depuis l'envoi sinon. Jamais l'énoncé ni la réponse. Sans `run`, rien ne change.

## Recettes : partir du besoin

Sept besoins courants, et ce qu'il faut pour chacun. « En test » : marche tout de suite avec un secret `tps_test_`. « Demande Technas » : ce que l'utilisateur doit avoir ouvert ou acheté avant la production. Dites-le-lui, ne le contournez pas.

| # | Besoin | Appels | En test | Demande Technas |
|---|---|---|---|---|
| 1 | Encaisser (mobile money, carte) | `t.pay.payments.create(…)`, puis le webhook `on_completed` | oui : page de test, `simulate_test_payment` | production ouverte dans la Console (compte d'encaissement) |
| 2 | Connecter une personne par son numéro ou son e-mail | `t.accounts.users.resolve(phone=…, proof=…)`, `t.accounts.tokens.verify(token)` | oui | la connexion ouverte pour l'app dans la Console |
| 3 | Accueillir sur WhatsApp (menu, réponses fixes) | `t.whatsapp.flows.validate(flow)`, `flows.put(…)` | oui, sur le numéro pilote, une fois WhatsApp ouvert pour l'app dans la Console | un numéro WhatsApp relié à l'app pour la production |
| 4 | Vendre dans la conversation | action `paiement` du parcours (Technas crée le lien) | oui, sur le numéro pilote | un numéro relié et la production ouverte |
| 5 | Faire répondre, résumer, classer par l'IA | `t.llm.chat(…)`, ou l'action `ia` d'un parcours | oui, tant que le solde de test a des crédits IA | des crédits IA |
| 6 | Notes vocales : transcrire un audio, dire un texte | `t.speech.transcribe(…)`, `t.speech.synthesize(…)` | oui, tant qu'il reste des crédits IA | des crédits IA |
| 7 | Appels téléphoniques (appeler quelqu'un, téléphonie hors WhatsApp) | **pas dans le SDK aujourd'hui** ; un appel vocal REÇU, sur un numéro WhatsApp ou sur un vrai numéro de téléphone (`t.phone.numbers.list()`), se traite par un bot hébergé ([Appels vocaux](#appels-vocaux)) | non pour la téléphonie ; un appel reçu s'essaie en local (`technas run --call-speech`, `bot.test_call_start(channel=Channel.PHONE)`) | ne l'inventez pas : dites-le à l'utilisateur ; les appels reçus sont ouverts compte par compte, et c'est Technas qui attribue un numéro de téléphone à un compte |

### 1. Encaisser

Créez le paiement côté serveur, envoyez la personne sur `checkout_url`, et ne marquez la commande payée **que** dans `on_completed` (avis signé), jamais au retour sur `return_url`. `reference` est votre numéro de commande, unique. Les règles complètes (webhook selon le cadre web, remboursement, `failed` qui n'est pas définitif) : le README de [`technas-pay-python`](https://github.com/Technas-Organization/technas-pay-python#readme).

### 2. Connecter par numéro

`resolve` retrouve le compte d'un numéro ou d'un e-mail, ou le crée. `proof` dit ce que VOTRE app a vérifié : `"verified"` seulement si elle vient de vérifier ce numéro elle-même (code reçu), sinon `"none"`. Un jeton reçu d'un navigateur se vérifie toujours par `tokens.verify` avant de croire ce qu'il contient.

### 3 et 4. Accueil et vente sur WhatsApp

Un parcours est du JSON (sections WhatsApp ci-dessus) : validez, rangez sur le numéro pilote, donnez la phrase `test <code>` à l'utilisateur. Pour vendre, une étape porte une action `paiement` avec `montant` et `devise` ; n'écrivez jamais d'`url` de paiement.

### 5 et 6. IA et voix

Toujours côté serveur, toujours une constante (`Model.FAST`, `Voice.ALBA`…). `insufficient_credits` se dit à l'utilisateur et ne se réessaie pas. Une note vocale : votre serveur a le fichier audio, `transcribe` rend le texte, `chat` le résume ou le classe, `synthesize` rend une réponse parlée.

### Sa propre logique derrière le bot WhatsApp

Le bot doit lire une commande, calculer un devis ou appeler l'API de l'utilisateur : c'est une **fonction hébergée** : un bot écrit avec `technas.bot`, essayé par `technas run`, déposé par `technas deploy` (ou `t.functions.deploy("./suivi_commande")`), posé dans le parcours par `reply_with_function(bot)`. La recette pas à pas est dans [Fonctions hébergées](#fonctions-hébergées--le-code-du-bot). Ouvert à tout compte : si l'appel répond `unavailable`, l'hébergement est momentanément arrêté chez Technas, dites-le à l'utilisateur.

### Automatiser un process d'entreprise

Exemple : prise de commande, devis ou relance, pour une entreprise cliente de l'utilisateur. Assemblez trois briques, dans cet ordre :

1. **Le guichet** : un parcours WhatsApp (menu `choix`, `retenir` pour garder une réponse, `humain` pour passer la main). Il tourne chez Technas : aucun serveur à héberger pour la conversation.
2. **Le jugement** : l'action `ia` pour les questions libres dans la conversation ; `t.llm.chat` sur votre serveur pour ce qui touche vos données (classer une demande, rédiger un devis, résumer un dossier). Demandez `response_format=ResponseFormat.JSON` quand votre code doit lire la réponse.
3. **L'argent** : l'action `paiement` dans la conversation, ou `t.pay.payments.create` depuis votre serveur ; la commande n'avance que sur `on_completed`.

Limites à dire à l'utilisateur plutôt qu'à contourner : un parcours a 200 étapes au plus et ne lit pas vos bases de données (pour une donnée propre à l'entreprise, envoyez un `lien` vers une page de l'app, traitez sur votre serveur, ou déposez une fonction hébergée qui la lit par votre API) ; chaque entreprise cliente a son app, son secret et son numéro ; la production demande un numéro relié, des crédits IA et l'encaissement ouvert. Faites tout marcher en test d'abord, sur le numéro pilote.

## Passer en réel

Remplacez seulement le secret par `tps_live_…` : `lines.list()` rend alors les numéros réels de l'app, sans numéro pilote. Un `put` sur un numéro réel répond aussitôt aux vrais clients : **ne le faites qu'avec l'accord explicite de l'utilisateur**, après un test sur le pilote.
