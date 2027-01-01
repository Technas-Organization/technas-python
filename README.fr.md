# Technas pour Python

Les paiements, les comptes de vos utilisateurs, les parcours WhatsApp, le code de votre bot hébergé pour vous, l'IA et la voix derrière
**un seul client et un seul secret**. [Read in English](README.md). Ce qu'on construit avec :
[technas.fr/sdk](https://technas.fr/sdk).

```python
from technas import Role, Technas, Model, Voice
from technas.pay import Currency, Customer, Money

t = Technas()                                    # lit TECHNAS_SECRET

payment = t.pay.payments.create(
    amount=Money(5000, Currency.XOF),            # 5 000 francs CFA : l'unité principale, jamais multipliée par 100
    reference="commande-42",
    customer=Customer(email="awa@example.com", name="Awa Mensah"),
    return_url="https://example.com/merci",
)
print(payment.checkout_url)

user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
check = t.accounts.tokens.verify(jeton_d_acces)

t.whatsapp.flows.put(t.whatsapp.lines.list().lines[0].phone_number_id, parcours)   # la conversation que joue un numéro WhatsApp

t.functions.deploy("./suivi_commande")           # votre propre code derrière le bot, hébergé par Technas

reponse = t.llm.chat(model=Model.FAST, messages=[{"role": Role.USER, "content": "Bonjour"}])
entendu = t.speech.transcribe(open("note.ogg", "rb"))                        # de la voix au texte
dit = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)         # du texte à la voix
t.images.generate("A red bicycle against a blue wall").save("velo.png")      # une image, par FLUX
link = t.identity.start(person="user-42", declared_name="Awa Mensah")   # un nom correspond-il à une pièce d'identité ?
insta = t.social.account("user-42").connect(return_url="https://example.com/profil")   # son Instagram, avec son accord
numeros = t.phone.numbers.list().numbers         # les vrais numéros de téléphone où votre bot décroche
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
pip install technas
```

Python 3.9+. Vous avez la bibliothèque et la commande `technas`. Si vous ne voulez que la commande,
ces voies marchent aussi :

```bash
brew install technas-organization/tap/technas     # macOS et Linux, avec Homebrew
pipx install technas                              # dans son propre virtualenv
curl -fsSL https://raw.githubusercontent.com/Technas-Organization/technas-python/main/install.sh | sh
npm install -g technas                            # la même commande, par le paquet Node
```

Le script ne demande pas les droits root et n'envoie rien : il passe par pipx si vous l'avez, sinon
il crée un virtualenv dans `~/.technas` et pose un lien dans `~/.local/bin`. [Lisez-le d'abord](install.sh)
si vous voulez ; relancez-le pour mettre à jour. Une version précise : `pip install technas==X.Y.Z`, ou
l'étiquette (`pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.102.0"`).

Votre secret vient de la [console](https://console.technas.fr)
(**Développeurs › Clés**) : `tps_test_…` pour le bac à sable (aucun argent réel, utilisateurs du
bac à sable), `tps_live_…` pour la production. Posez-le dans `TECHNAS_SECRET` sur un serveur ou dans une CI.

Sur votre machine, vous ne recopiez plus le secret. La même page affiche une ligne, `technas login
4821-7391-0264`, dont le code change toutes les 30 secondes : copiez-la, collez-la dans votre terminal.
Ce code n'est pas votre secret, vit moins d'une minute et ne sert qu'une fois. `technas` l'échange contre
une clé neuve, au nom de votre machine, rangée dans `~/.technas/credentials.json`, lisible par vous seul
(droits 600). `deploy`, `logs`, `secrets` et `Technas()` dans un script local la lisent ensuite d'eux-mêmes.
`TECHNAS_SECRET` garde toujours la priorité. `technas logout` révoque cette clé et l'oublie ; vous la
voyez aussi, avec le nom de la machine, dans la Console.

## Ce qu'il y a dedans

| | |
|---|---|
| `t.phone.numbers` | `list` (les vrais numéros de téléphone où votre bot décroche : `.number`, `.mode`). Voir [Appels au téléphone](#appels-au-téléphone) |
| `t.social` | `account(nom)` : `connect` (un lien où la personne accepte sur Instagram ou TikTok), `status`, `profile` (bio et publications), `disconnect`. Lecture seule. |
| `t.identity` | `start` (un lien où la personne montre une pièce d'identité), `status` (`IdentityStatus` : vérifiée, nom lu sur la pièce, date). Dans un bot hébergé : `ctx.identity.start(declared_name)`, `ctx.identity.status()` |
| Documents vérifiables (bots) | `Reply.card(…, verifiable=True)`, `Reply.report(…)` (un PDF de niveau). `run=TestRun(TestMode.WRITTEN, 20, total_seconds=540, skills=[SkillScore("Écoute", 7, 10)], read_receipts=True)` y joint le déroulé du test : la page de vérification montre le mode, le nombre de questions, le temps total, le score par compétence et si les confirmations de lecture WhatsApp étaient activées (temps compté depuis la lecture si oui, depuis l'envoi sinon). Jamais l'énoncé ni la réponse |
| `t.pay.payments` | `create`, `get`, `get_by_reference`, `cancel`, `refund`, `list` |
| `t.pay.refunds` / `t.pay.balance` | `get` / `get`, `top_up` |
| `t.pay.webhooks` | `verify`, `handle` (webhooks signés) |
| `t.pay.client` | Tout le client mince `technas-pay`, pour le reste (numéro de reversement, compte carte, règles de devise, routes toutes faites pour l'app…) |
| `t.accounts.users` | `resolve`, `get`, `list`, `set_roles`, `disable`, `enable`, `revoke_sessions` |
| `t.accounts.roles` / `t.accounts.tokens` | `list`, `declare` / `verify` |
| `t.accounts.config()` | Ce que votre app branche pour connecter ses utilisateurs |
| `t.whatsapp.lines` / `t.whatsapp.flows` | `list` / `validate`, `get`, `put`, `remove` (la conversation que joue chaque numéro WhatsApp) |
| `t.whatsapp.connectors` / `t.whatsapp.salon_bot` | `catalog`, `list`, `put`, `remove` (ce que l'étape IA peut lire ailleurs) / un bot de salon tout prêt |
| `t.functions` | `deploy`, `list`, `get`, `tracks`, `promote`, `add_testers`, `rollback`, `remove`, `logs`, `invoke`, `secrets.put`, `settings.set`, `channels.link`, `channels.list`, `channels.disconnect`, `handoffs`, `hand_back`, `hand_back_all`, `envelope`, `countries`, `set_countries`, `set_daily_cap`, `set_alerts`, `set_auto_top_up`, `message_price`, `message_prices`, `buy_pack` (le code de votre bot WhatsApp, hébergé par Technas ; aussi la commande `technas`) |
| `technas.web` | `App`, `Request`, `Json`, `Origin`, `Status`, `Method` : une petite API JSON hébergée par Technas ([plus bas](#une-api-json-hébergée-pour-vous-technasweb)) |
| `t.llm` | `chat`, `stream`, `models`, `catalog`, `balance` (l'IA de Technas, payée en crédits IA) |
| `t.speech` | `transcribe`, `synthesize`, `voices`, `realtime`, `realtime_endpoint` (de la voix au texte, du texte à la voix, voix à voix) |
| `t.images` | `generate`, `providers` (des images payées en crédits IA ; aujourd'hui `ImageProvider.FLUX` seul, sur la carte graphique de Technas, ouvert par défaut ; les autres s'ouvriront par environnement dans la Console). FLUX écrit mal un texte et dessine mal les mains, et une consigne négative fait apparaître ce qu'elle nomme (« sans vélo » en dessine un) : décrivez ce que vous voulez voir. Une image à la fois par environnement, un plafond par jour (`Limit.IMAGES_PER_DAY`) ; l'adresse expire : `save` tout de suite |
| `Model` / `Voice` / `ImageProvider` | Les noms des modèles, des voix et des fournisseurs d’images, en constantes |
| `technas.pay` | `Money`, `Currency`, `Customer`, `Country`, `PaymentMethod` : un montant avec sa devise, et qui paie |

Chaque produit garde sa documentation : [paiements](https://github.com/Technas-Organization/technas-pay-python#readme),
[comptes](https://github.com/Technas-Organization/technas-accounts-python/blob/main/README.fr.md). La
référence complète de l'API est dans la console (**Développeurs › Référence**).

### Quelle devise s'applique

```python
from technas.pay import Country, Currency, Customer, Money, PaymentMethod

Money(5000, Currency.XOF)        # 5 000 francs CFA : la devise est écrite
Money(12.5, Currency.EUR)        # 12,50 euros, pour un paiement par carte (method=PaymentMethod.CARD)
Money.cfa(5000)                  # francs CFA, XOF ou XAF : le pays du client décide
Customer(email="awa@example.com", name="Awa Mensah", phone="+22890000000", country=Country.TG)
```

Dans cet ordre :

1. **La devise écrite** : `Money(5000, Currency.XOF)` (ou l'option `currency=`).
2. **Sinon le pays du client**, s'il est dans la zone franc CFA : `Country.TG` donne XOF, `Country.CM` donne
   XAF (`Country.TG.currency`). Un pays hors zone sans devise écrite est refusé
   (`currency_conversion_unavailable`), sauf si les paiements hors zone sont ouverts sur votre compte.
3. **Sinon le payeur choisit** son pays sur la page de paiement : c'est `Money.cfa(5000)` sans pays.
4. **Par carte, la devise est toujours écrite** : sans elle, `currency_required`.

Le montant est en unité principale, **jamais multiplié par 100** : `5000` vaut 5 000 francs CFA, `12.5` vaut
12,50 euros. En franc CFA, et pour tout paiement mobile money, c'est un nombre entier ; par carte il peut avoir
les décimales de sa devise (`Currency.EUR.decimals` vaut 2, `Currency.XOF.decimals` vaut 0,
`Currency.TND.decimals` vaut 3). XOF et XAF sont à parité fixe : le même montant dans les deux. `Money` et
`Customer` refusent une valeur fausse dès leur création, par une phrase qui dit quoi écrire.
`str(Money(5000, Currency.XOF))` se lit `5 000 FCFA` (`Currency.XOF.label` ; le code reste dans `.currency`). Un nombre nu (`amount=5000`, la même chose que
`Money.cfa(5000)`) et un client en `dict` restent acceptés.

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

## WhatsApp : la conversation que joue votre numéro

Un parcours est du JSON simple (clés en français, le même document que la console modifie) :
des étapes, les `actions` que chacune envoie, et où mène une réponse (`suite` ; `"*"` = n'importe
quel texte). Celui-ci accueille avec un menu, donne les horaires, et laisse l'IA répondre aux
questions libres (`{"type": "ia"}`, à partir des informations réglées dans la console ; quand
elle ne sait pas, une personne prend le relais). Écrire `menu` ramène au début, de n'importe où.

```python
from technas import Technas
from technas.whatsapp import ActionType, Flow, WhatsAppError

t = Technas()                                    # lit TECHNAS_SECRET

accueil: Flow = {
    "depart": "accueil",
    "mots": {"menu": "accueil"},
    "etapes": {
        "accueil": {
            "actions": [{"type": ActionType.CHOICE, "texte": "Bonjour {prenom} ! Que voulez-vous ?",
                         "choix": [{"id": "horaires", "titre": "Nos horaires"},
                                   {"id": "question", "titre": "Une autre question"}]}],
            "suite": {"horaires": "horaires", "question": "poser", "*": "reponse_ia"},
        },
        "horaires": {"actions": [{"type": ActionType.TEXT, "texte": "Lun-sam, 8 h - 19 h."}], "puis": "accueil"},
        "poser": {"actions": [{"type": ActionType.TEXT, "texte": "Posez votre question."}], "suite": {"*": "reponse_ia"}},
        "reponse_ia": {"actions": [{"type": ActionType.AI}], "suite": {"*": "reponse_ia"}},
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
- **Un message libre peut-il encore partir ?** `fenetre = t.whatsapp.reply_window("+22890123456")`
  donne `fenetre.open` et `fenetre.until` (UTC) : WhatsApp laisse partir un message libre pendant
  24 heures après le dernier message de la personne, et Technas garde 15 minutes de marge. Au-delà,
  seul un modèle approuvé part. Seule une personne qui a écrit à un numéro de CETTE app a une
  fenêtre : tout autre numéro répond « fermée », la même réponse, pour qu'une clé ne sonde jamais
  un numéro. Le numéro voyage dans le corps, jamais dans l'adresse.
- **Erreurs** : `WhatsAppError` (`code`, `message`, `status`, `retryable`) : `not_found` (numéro
  hors de votre app, ou rien de rangé pour `remove`), `line_taken`, `too_large` (plus de 192 Ko),
  `invalid_flow` et `invalid_connector` (lisez `defects`), `invalid_request` (lisez `errors`), `rate_limited`,
  `unavailable`. Un `phone_number_id` qui n'a pas 5 à 30 chiffres lève `not_found` avant tout appel.

## Héberger le code de votre bot

> **Ouvert à tout compte.** Rien à demander à Technas : créez votre compte dans la Console et
> déployez. Un appel qui répond `unavailable` dit que l'hébergement est momentanément arrêté.

Un parcours, c'est de la donnée. Quand le bot a besoin de VOTRE logique (lire une commande,
calculer un devis, appeler votre API), écrivez un bot : Technas l'héberge et le lance à chaque
message. Aucun serveur à tenir, aucun webhook à recevoir. Vous écrivez des objets, jamais de JSON :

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


handle = bot.handle      # Technas appelle handle(event, ctx) : gardez cette ligne
```

Du dossier vide au bot qui répond :

```bash
technas init suivi_commande                            # technas.json et bot.py ; ne remplace jamais un fichier. --more : tous les cas, commentés, avec leurs tests
technas run suivi_commande --message "42"              # le joue sur VOTRE machine : ni clé, ni déploiement
technas check suivi_commande                           # tout ce que deploy vérifie, et rien n'est envoyé
technas login 4821-7391-0264                           # la ligne affichée dans la Console (Développeurs › Clés) ; en CI : export TECHNAS_SECRET=tps_test_…
technas deploy suivi_commande                          # met la version 1 en service
technas secrets set suivi_commande CLE_API < cle.txt   # la valeur arrive sur l'entrée standard, jamais en argument
technas invoke suivi_commande --message "42"           # lance une fois la version en service, comme WhatsApp le ferait
```

`pip install` pose la commande `technas` dans votre PATH (`python -m technas` marche aussi).
**`technas guide` affiche tout le guide dans le terminal, sans réseau** (`technas guide --json` rend
la même chose en données) : chaque classe, chaque commande, chaque limite, chaque erreur et quoi
faire. `technas init --runtime node` écrit le même bot pour Node. `technas init mon_menu --menu` part d'un menu.

Posez ensuite le bot dans un parcours, dans une étape qui attend un texte libre :

```python
from technas import Technas
from technas.whatsapp import ActionType, reply_with_function

from bot import bot                                       # ou son nom : reply_with_function("suivi_commande")

t = Technas()
flow = {
    "depart": "accueil",
    "etapes": {
        "accueil": {"actions": [{"type": ActionType.TEXT, "texte": "Bonjour ! Quel est votre numéro de commande ?"}],
                    "suite": {"*": "suivi"}},
        "suivi": {"actions": [reply_with_function(bot)], "suite": {"*": "suivi"}},
    },
}
lines = t.whatsapp.lines.list()
pilot = next(n for n in lines.lines if n.pilot)          # mode test : le numéro pilote partagé
t.whatsapp.flows.put(pilot.phone_number_id, flow)
```

Suivez-le, et revenez en arrière quand une version se comporte mal :

```bash
technas logs suivi_commande -n 20   # les dernières exécutions : issue, durée, ce que ctx.log a écrit
technas versions suivi_commande
technas rollback suivi_commande     # la version précédente (ou : rollback suivi_commande 2)
technas deploy --track internal     # une version pour votre équipe seulement ; puis : technas promote suivi_commande --from internal
```

### Les objets

| Objet | À quoi il sert |
|---|---|
| `Bot(name, fallback=…, timeout=3, timezone=Timezone.AFRICA_LOME, language=Language.FR, network=[…], sdk=False, media=False, team=Team(email="…"))` | Le bot. `@bot.on_message` répond à ce qu'une personne écrit, `@bot.on_choice("oui")` à un bouton, `@bot.on_media` à un fichier qu'elle envoie, `@bot.tool` est une fonction que l'IA peut appeler. `handle = bot.handle` termine le fichier |
| `Message` | `.text`, `.sender` (le numéro), `.name`, `.choice` (l'id du bouton choisi, ou `None`), `.id`, `.country`, `.language`, `.channel` (`Channel.WHATSAPP`), `.media` (un `Media`, ou `None`), `.media_refused`, `.reply_to` (le message auquel la personne répond : `.id`), `.location` (`.latitude`, `.longitude`) |
| `Reply` | `Reply.text("…")`, puis à la suite `.text(…)`, `.link(text, button=…, url=…)`, `.choices(question, Choice(YES, "Oui"), Choice(NO, "Non"))` (ou, plus court, `oui="Oui", non="Non"`), `.handoff("…")` (passe la main à votre équipe, prévenue par e-mail, et le bot se tait pour cette personne : voir « Le passage de main » plus bas) ; des fichiers par leur adresse : `.image(url, caption=…)`, `.document(url, name=…, caption=…)`, `.audio(url)`, `.video(url, caption=…)` ; `.quote(message)` répond à un message précis. Une fonction peut aussi rendre un simple `str` |
| `Context` | `ctx.secret("CLE_API")`, `ctx.state` (la mémoire de la conversation : un dict modifié sur place, gardé un jour), `ctx.now()` (l'heure qu'il est pour la personne ; tout le reste du serveur est en UTC), `ctx.timezone`, `ctx.log(…)`, `ctx.remaining()`, `ctx.technas` |
| `ToolResult(content, links=(Link(…),))` | Ce qu'un outil rend quand il envoie aussi des boutons. `content` : une dataclass à vous, un `dict`, une `list` ou un `str`. Sinon un outil rend l'un d'eux directement |

Un outil se déclare par sa signature : le nom de la fonction est le nom de l'outil, la première
ligne de la docstring est sa description, chaque paramètre est typé (`str`, `int`, `float`, `bool`,
`Optional[…]`, `Literal["a", "b"]` ; une valeur par défaut le rend facultatif) et décrit par une
ligne `nom: texte` de la docstring. Les limites sont vérifiées à la construction de l'objet, avec
une phrase qui dit quoi faire : `ReplyError`, `ToolError`, `StateError`, `MissingSecret`, `MediaError` (toutes des
`BotError`).

Cinq choses à savoir avant d'écrire :

- **Le nom** (`Bot("suivi_commande")`) est celui du bot sur votre compte : celui que vous donnez à
  `technas deploy`, `invoke`, `logs` et `remove`, et celui qu'un parcours nomme
  (`"fonction": "<nom>"`, `"fonctions": [...]`). Les personnes qui écrivent au bot ne le voient
  jamais. Un bot, ses secrets et sa mémoire sont rangés sous votre compte et ce nom : changez-le puis
  déployez, et vous créez UN AUTRE bot, pendant que l'ancien reste en service avec ses secrets et sa
  mémoire.
- **`timeout`** est le temps qu'une réponse peut prendre, en secondes : vous choisissez, de 1 à 30.
  Au-delà, la personne reçoit le repli. Si le bot a au moins un outil appelé par notre IA
  (`@bot.tool`), le plus que vous pouvez choisir est 6, pour tout le bot (messages compris) : l'IA
  attend l'outil pendant une conversation en direct. `technas check` refuse une valeur plus grande
  et dit laquelle écrire.
- **Des constantes, pas des chaînes** : `from technas.bot import Timezone, Language`, puis
  `Timezone.AFRICA_LOME`, `Timezone.EUROPE_PARIS` (tous les fuseaux IANA), `Timezone.UTC`,
  `Language.FR`, `Language.FR_FR`. Préférez une ville, elle suit l'heure d'été ;
  `Timezone.offset(hours=1)` est un écart fixe avec l'heure universelle (heures entières, de -12 à
  +14) et ne bouge jamais. Un `zoneinfo.ZoneInfo` convient aussi. Une chaîne reste acceptée, et une
  chaîne inconnue est refusée par `technas check` avec la constante la plus proche. Faites pareil
  avec vos propres mots : les étapes de la mémoire, les identifiants des boutons, les noms des
  secrets, `Model.FAST` pour le modèle d'IA et, avec les appels et l'IA, la raison de fin d'un appel
  (`call.reason`), la raison pour laquelle l'IA n'a pas répondu (`message.reason`) et les noms des
  outils gardés : `technas init --more` les écrit `CallEndReason.SILENCE`, `UnknownReason.UNKNOWN`,
  `Tools.ORDER_STATE`.
- **Les textes d'une réponse arrivent en UN message**, dans l'ordre écrit, une ligne vide entre eux :
  `Reply.text("A").text("B")` envoie un message. Pour un message par texte, demandez-le :
  `Reply.text("A").text("B").with_bubbles(Bubbles.PER_TEXT)` en envoie deux, chacun facturé par Meta et compté
  dans votre enveloppe. Pour deux lignes sans ligne vide, écrivez un seul texte avec un saut de ligne :
  `Reply.text("A\nB")`. Un `Reply` ne change jamais : chaque appel
  en rend un nouveau.
- **Un bot peut tenir sur plusieurs fichiers et dossiers** : tout le dossier est emballé. Posez un
  dossier à côté de `bot.py` et importez-le (`from boutique.livraison import delivery_fees`) ; pour
  Node, importez vos fichiers par un chemin relatif (`import { deliveryFees } from "./boutique/livraison.mjs"`).
  `technas init --more` le montre, dans un bot nommé `mon_bot_exhaustif`.

Les essais ne demandent ni clé ni réseau :

```python
from bot import bot

turn = bot.test_message("42")                                   # .reply, .state, .logs
assert turn.reply.texts[0] == "Commande 42 : en préparation." and turn.state == {"order": "42"}
turn = bot.test_message(choice="oui", state=turn.state)          # le message suivant de la même personne
assert bot.test_tool("etat_commande", numero="42").content["etat"] == "en préparation"
```

### Les fichiers, la réponse à un message précis, la position

Une photo, un vocal, une vidéo, un document ou un autocollant qu'une personne envoie arrive dans
`@bot.on_media`. Le bot envoie aussi des fichiers, répond à un message précis, et lit la position
qu'une personne partage :

```python
from technas.bot import Bot, Context, MediaKind, Message, Reply

bot = Bot("accueil")
MENU, PRICES = "https://example.com/menu.jpg", "https://example.com/tarifs.pdf"


@bot.on_media                                             # une photo, un vocal, une vidéo, un document
def received(message: Message, ctx: Context) -> Reply:
    media = message.media                                 # .kind, .mime, .size, .name, .expires_at
    if media.kind == MediaKind.AUDIO:
        return Reply.text("Pouvez-vous me l'écrire ?").quote(message)
    data = media.download(timeout=ctx.remaining())        # ses octets, tant que son lien vit (15 minutes)
    return Reply.text(f"Bien reçu : {len(data) // 1024} Ko.").quote(message)      # répond à ce message-là


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.location:                                  # la personne a partagé sa position
        return Reply.text(f"Noté : {message.location.latitude}, {message.location.longitude}.")
    reply = Reply.image(MENU, caption="Le menu").document(PRICES, name="tarifs.pdf")
    return reply.quote(message.reply_to) if message.reply_to else reply    # le message auquel elle répondait


handle = bot.handle
```

- **Recevoir.** `message.media` est un `Media` : `.kind` (`MediaKind.IMAGE`, `AUDIO`, `VIDEO`,
  `DOCUMENT`, `STICKER`), `.mime`, `.size` (en octets), `.name` (un document), `.expires_at`, et
  `.download()`, qui rend les octets. `message.text` porte la légende. Technas garde un fichier reçu
  24 heures, et son lien vit 15 minutes : téléchargez-le quand le message arrive ; plus tard,
  `download()` lève `MediaError`. N'écrivez jamais `media.url` dans le journal : le lien ouvre le
  fichier. Un fichier de plus de 16 Mo n'arrive pas : le message, lui, arrive dans `@bot.on_message`,
  avec `message.media` à `None` et `message.media_refused` à `MediaRefused.TOO_LARGE`
  (`MediaRefused.UNAVAILABLE` quand il n'a pas pu être lu ou rangé).
- **Seulement si vous le demandez.** Les fichiers parviennent à un bot qui a un `@bot.on_media`, ou
  créé avec `Bot(…, media=True)` (ils arrivent alors dans `@bot.on_message`). Sans l'un ni l'autre,
  rien ne change : Technas ne garde pas les fichiers envoyés à un bot qui ne les lit pas.
- **Envoyer.** `Reply.image(url, caption=…)`, `.document(url, name=…, caption=…)`, `.audio(url)`,
  `.video(url, caption=…)` : l'adresse est en `https://`, 3 fichiers au plus par réponse, une légende
  de 1 000 signes au plus (aucune pour un audio). `Say(…)` prend les quatre mêmes pendant un appel.
  `.sticker(url)` envoie un WebP de 512 × 512 (100 Ko au plus, 500 Ko animé), sans légende ; il est ouvert
  compte par compte, et part en image sur Instagram et Messenger.
  Un fichier que le bot fabriquerait lui-même (des octets, pas une adresse) ne s'envoie pas encore :
  mettez-le d'abord en ligne.
- **Répondre à un message précis.** `Reply.text("…").quote(message)` montre le premier message de la
  réponse comme une réponse à ce message ; `quote` prend aussi `message.reply_to` ou un identifiant
  que vous avez gardé. Une seule citation par réponse. `message.reply_to.id` est le message auquel
  la personne répondait, quand elle répondait à un message précis.
- **Le canal.** `message.channel` dit où la personne a écrit : `Channel.WHATSAPP`, sauf si le bot en
  déclare d'autres. Voir « Instagram et Messenger » juste après.

#### Instagram et Messenger

```python
bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER])
```

Cette ligne est tout le changement : les messages privés du compte Instagram et de la page Facebook arrivent aux
mêmes `@bot.on_message`, `@bot.on_media` et `@bot.on_choice`, et le même `Reply` y répond. Technas ouvre ces canaux
compte par compte ; avant cela, `technas deploy` refuse le manifeste et le dit.

Ce qu'un canal n'a pas est remplacé, jamais perdu. `turn.fallbacks` le liste avant que quelqu'un le voie :

```python
turn = bot.test_message("menu", channel=Channel.INSTAGRAM)
print(turn.fallbacks)
```

ou `technas run . --message menu --channel instagram`.

| Dans votre `Reply` | WhatsApp | Instagram | Messenger | Telegram (pas encore ouvert) |
|---|---|---|---| --- |
| un long texte | un message | plusieurs, 1 000 octets chacun | plusieurs, 2 000 signes chacun | plusieurs, 4 096 signes chacun |
| `*gras*`, `_italique_` | affichés | marques retirées | marques retirées | affichés |
| 1 à 3 choix | boutons | boutons | boutons | boutons |
| 4 à 10 choix | une liste | réponses rapides, aussi écrites dans le texte | réponses rapides | boutons, un par ligne |
| un lien | un bouton | un bouton | un bouton | un bouton |
| une légende | sous le fichier | un message juste après | un message juste après | sous le fichier jusqu'à 1 024 signes |
| un document | tous | PDF ; sinon son adresse dans un texte | tous | tous |
| `.quote(message)` | oui | oui | envoyé sans la citation | oui |

Là, `message.sender` est un identifiant (`instagram-…`, `messenger-…`), jamais un numéro, et `message.country` vaut
`None`. N'existent pas là : les appels, `@bot.on_status`, les liens de parrainage et les limites par pays.
`technas handback` et `technas profile` prennent cet identifiant. Comme sur WhatsApp, rien ne part après les 24 heures qui suivent le
dernier message de la personne.

##### Technas Chat

```python
bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
```

Le même bot répond sur Technas Chat (chat.technas.fr) : mêmes `@bot.on_message`, `@bot.on_media` et `@bot.on_choice`,
même `Reply`. `message.channel` vaut `Channel.TECHNAS_CHAT`, l'événement `EventType.TECHNAS_CHAT_MESSAGE`
(`technas_chat.message`).

- Une personne y est son compte : `message.sender` vaut `tc-` puis un UUID (`tc-0b6e4f1a-2c3d-4e5f-8a9b-0c1d2e3f4a5b`),
  jamais un numéro, et `message.country` vaut `None`. Demandez le numéro ou le pays quand il vous les faut.
- Un texte prend 4 000 signes, le gras et l'italique s'affichent, jusqu'à 10 boutons, une liste jusqu'à 30 choix, une
  légende jusqu'à 1 000 signes, tout document, les citations. Un sticker part en image.
- Pas de fenêtre de 24 heures. N'existent pas là : `@bot.on_status`, les appels, les Telegram Stars.
- Pour essayer : `bot.test_message("menu", channel=Channel.TECHNAS_CHAT).fallbacks`, ou
  `technas run . --message menu --channel technas_chat`.

###### Les groupes (0.91.0)

```python
from typing import Optional

from technas.bot import Addressed, Bot, Channel, Context, GroupChat, Message, Reply

bot: Bot = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
bot.group_chats()                      # une fois : ce bot répond aussi dans les groupes de Technas Chat


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    group: Optional[GroupChat] = message.group
    if group is None:                  # une conversation privée, comme avant
        return Reply.text("Bonjour !")
    if group.addressed is Addressed.MENTION:
        return Reply.text(f"{message.name}, voici le défi de « {group.name} » ({group.size} personnes).")
    return Reply.text("Bien noté.")
```

Éteint tant que le bot n'écrit pas `bot.group_chats()` : le manifeste liste alors `EventType.TECHNAS_CHAT_GROUPS`
(`technas_chat.groups`, demandé, jamais reçu). Sur Technas Chat seulement ; les autres canaux n'ouvrent pas leurs
groupes aux bots, et rien n'y change.

- Dans un groupe, le bot ne reçoit QUE ce qui lui est adressé : un message qui le nomme (`Addressed.MENTION`), une
  réponse à l'un de ses messages (`Addressed.REPLY`), un bouton touché sous l'un de ses messages
  (`Addressed.CHOICE`). Le reste de la conversation ne lui parvient jamais.
- `message.group` est un `GroupChat` : `.id` (`tcg-` puis un UUID), `.name`, `.size` (les personnes, sans le bot),
  `.addressed`. `None` en conversation privée. `message.sender` et `message.name` sont la personne qui a écrit.
- La réponse part dans le groupe, en citant le message de cette personne. `ctx.state` est l'état du GROUPE, partagé
  par ses membres, un tour à la fois ; le profil et les limites sont ceux de la personne qui a écrit. C'est Technas
  qui dit qui a écrit et où : jamais le code.
- À essayer :
  `bot.test_message("@dodokpo défi", channel=Channel.TECHNAS_CHAT, group=GroupChat(name="Classe B1", size=12))`.
  Pas encore ouvert sur tout Technas : là où il ne l'est pas, le dépôt d'un bot qui le déclare est refusé.

###### Dans un groupe : répondre en privé, boutons silencieux, message remplacé (0.94.0)

```python
from typing import Optional

from technas.bot import Bot, Channel, Context, GroupChat, Handle, Message, Reply

bot: Bot = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
bot.group_chats()
QUESTION: Handle = Handle("question-3")


@bot.on_message
def certificate(message: Message, ctx: Context) -> Reply:
    group: Optional[GroupChat] = message.group
    sent: Reply = Reply.image(ctx.state["certificate_url"], caption="Ton attestation B1.")
    if group is None:
        return sent                                   # déjà en privé : rien ne change
    return sent.privately(notice=f"{message.name}, ton attestation t'attend en privé.")


@bot.on_choice("start")
def start(message: Message, ctx: Context) -> Reply:
    group: Optional[GroupChat] = message.group
    if group is not None and not group.sender_is_admin:
        return Reply.text("Demande à un admin du groupe.")
    question: Reply = Reply.choices("Question 3 : « marché » ?", a="market", b="shop", silent=True)
    return question.keep(QUESTION).close_group()      # seul le bot écrit jusqu'à .open_group()


@bot.on_choice("a")
def answered(message: Message, ctx: Context) -> Optional[Reply]:
    ctx.state["answers"] = int(ctx.state.get("answers", 0)) + 1
    if not ctx.can_update:                            # WhatsApp, Telegram : un message ne se remplace pas
        return Reply.text("Noté.")
    ctx.update(QUESTION, Reply.text(f"Question 3 : {ctx.state['answers']} ont répondu."))
    return None                                       # la modification est toute la réponse
```

- **Répondre en privé.** `reply.privately(notice="…")` envoie ce que la réponse contient JUSQUE-LÀ à la personne
  qui vient d'écrire, dans sa conversation privée avec le bot, et à elle seule ; ce qui est ajouté après part dans
  le groupe (`Reply.text("Tes erreurs : 3, 7.").privately().text("Podium : Awa, Koffi.")`). `notice` (200 signes)
  est la phrase que le groupe lit à la place ; sans elle Technas en écrit une courte, jamais un privé muet. Vous
  dites OÙ, Technas sait QUI : rien ne prend une personne, un numéro ou un groupe. `reply.audiences` porte un
  `Audience.GROUP` ou un `Audience.PRIVATE` par partie. `message.group.can_reach_privately` dit si cette personne a
  déjà une conversation privée avec le bot ; sinon Technas lui montre d'abord, dans le groupe, un bouton qu'elle
  seule peut toucher (« Recevoir en privé », valable 24 heures) : le contenu n'arrive qu'à ce moment-là. Écrivez
  donc une `notice` qui dit que le contenu ATTEND (« ta réponse t'attend en privé »), jamais qu'il est déjà parti
  (« je te l'ai envoyée ») : la phrase est juste dans les deux cas.
- **Une réponse que la personne est seule à voir, dans le groupe** (0.97.0). `reply.only_to_sender()` montre ce que la
  réponse contient JUSQUE-LÀ à sa place dans le fil du groupe, à la personne qui vient d'écrire, avec la mention
  « Visible par toi seul ». Les autres membres ne la reçoivent pas. Ce qui est ajouté après part au groupe. Ses boutons
  sont silencieux, elle ne notifie personne et ne se remplace pas : pour une attestation ou un reçu, préférez
  `.privately()`. Là où elle ne peut pas être montrée (`message.group.can_show_to_sender` n'est pas `True`), elle part
  en privé, jamais au groupe ; `notice="…"` est la phrase que le groupe lit alors. À l'essai :
  `GroupChat(…, can_show_to_sender=True)`, `turn.reply.to_sender`.

  ```python
  from technas.bot import Bot, Channel, Context, Message, Reply

  bot: Bot = Bot("quiz", channels=[Channel.TECHNAS_CHAT])
  bot.group_chats()


  @bot.on_message
  def answer(message: Message, ctx: Context) -> Reply:
      mark: Reply = Reply.text("14 sur 20. Revois le passé simple.")
      return mark.only_to_sender()
  ```
- **Qui peut lancer.** `message.group.sender_is_admin` : dit par Technas, jamais deviné.
- **Un bouton silencieux.** `Reply.choices("…", a="A", b="B", silent=True)` : le toucher parvient au bot
  (`Addressed.CHOICE`) et n'écrit rien dans le groupe.
- **Le groupe fermé.** `Reply.close_group()` et `Reply.open_group()`, seuls ou à la suite d'une réponse : entre les
  deux, seul le bot écrit. Seulement dans un tour dont l'auteur est admin ; ailleurs rien n'est fermé et
  `technas logs` le dit.
- **Un message remplacé.** `reply.keep(Handle("question-3"))` nomme le premier message d'une réponse ;
  `ctx.update(Handle("question-3"), Reply.text("…"))` le remplace plus tard par UN texte ou une question (5 par
  tour ; Technas garde 20 poignées par conversation, 24 heures). `ctx.can_update` vaut `True` sur Technas Chat
  seulement : ailleurs un essai refuse `ctx.update` avec une phrase, et en service rien n'est envoyé, une ligne est
  journalisée, le tour continue.
- **Le même code partout.** Hors d'un groupe (conversation privée, WhatsApp, Telegram…) `.privately()` ne change
  rien, un bouton silencieux est un bouton ordinaire, rien n'est fermé, rien n'est gardé : aucune exception, rien
  à tester sauf `ctx.can_update`.
- **À essayer :** `turn = bot.test_message("@dodokpo attestation", channel=Channel.TECHNAS_CHAT,
  group=GroupChat(name="Classe B1", size=12, sender_is_admin=True, can_reach_privately=True))`, puis
  `turn.reply.private` et `turn.reply.group` (chacun un `Reply`), `turn.reply.notice`, `turn.reply.silent`,
  `turn.reply.closes_group`, `turn.reply.kept`, `turn.updates`.
- Un groupe répond à 30 tours par heure : `Limit.GROUP_TURNS_PER_HOUR`.
- Les boutons silencieux ont leurs limites : 60 par heure et par personne (`Limit.GROUP_TAPS_PER_PERSON_HOUR`), 20 000 par
  jour pour ton compte (`Limit.GROUP_TAPS_PER_DAY`), moins si le code de ton bot est long. Ils ne comptent pas dans tes messages.

###### L'appel d'un groupe : qui est là, qui parle, à qui le tour (0.95.0)

```python
from typing import Optional

from technas.bot import Bot, CallGroup, CallKeys, CallStart, CallTurn, Channel, Context, Participant, Say

bot = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
bot.group_chats()
bot.group_calls()                      # once: an admin of a group may invite this bot to the call of the group


@bot.on_call_start
def greet(call: CallStart, ctx: Context) -> Say:
    group: Optional[CallGroup] = call.group
    if group is None:
        return Say("Bonjour !")                              # a call with one person, as before
    return Say(f"Bonjour « {group.name} ». Je vous écoute un par un.")


@bot.on_call_speech
def answer(turn: CallTurn, ctx: Context) -> Say:
    speaker: Optional[Participant] = turn.speaker
    if speaker is None:
        return Say("Je t'écoute.")
    following: Optional[Participant] = turn.next_participant()
    return Say(f"Merci {speaker.name}.").listen_to(following)


@bot.on_call_keys
def count(entry: CallKeys, ctx: Context) -> Say:
    if entry.speaker is not None:
        ctx.state[entry.speaker.id] = entry.keys             # each person answers for themselves
    return Say.silence()
```

Technas dit qui est dans l'appel (`call.participants`) et qui vient de parler ou de taper (`turn.speaker`) : le code
ne le dit jamais. Le bot entend UNE personne à la fois : l'admin qui l'a invité d'abord, puis celle que
`Say(…).listen_to(participant)` désigne ; `Say(…).listen_to_nobody()` n'écoute personne, et les touches de tous
arrivent toujours à `@bot.on_call_keys`. Aucune caméra ne sort d'un appel de groupe, pas même celle de l'admin qui a
invité le bot : `Participant.camera` vaut `False`, `@bot.on_call_video` ne reçoit rien, et `bot.call_stream` ne donne
que le son de cet admin, jamais celui des autres. `CallEnd.participants` porte les `turns` de chacun. Dans un appel à deux et
sur tout autre canal, `group` vaut `None`, `participants` est vide, `speaker` vaut `None` et `.listen_to(…)` est
ignoré : le même code sert partout. Éteint tant que le bot n'écrit pas `bot.group_calls()` (avec `bot.group_chats()`
et `@bot.on_call_speech`) : le manifeste liste alors `EventType.TECHNAS_CHAT_GROUP_CALLS`. Pas encore ouvert sur tout
Technas : là où il ne l'est pas, le dépôt d'un bot qui le déclare est refusé.

Chacun paie ses propres tours. Dans un tour d'appel de groupe (`@bot.on_call_speech`, `@bot.on_call_keys`),
`ctx.credits` et les limites sont ceux de `turn.speaker`, pas de l'admin qui a invité le bot : un
`ctx.credits.charge(…)` dépense les usages offerts et le solde de la personne qui parle, et
`ctx.credits.packs_reply()` propose les packs à cette personne. Ce que le tour écrit (`Say(…).text(…)`, `.link(…)`)
part chez la personne qui parle, dans sa discussion privée avec le bot, jamais dans le groupe. Si elle n'a pas encore
de discussion privée avec le bot, elle reçoit dans le groupe un bouton « Recevoir en privé », pour elle seule (valable
24 heures) : le contenu arrive quand elle le touche. `@bot.on_call_start` et `@bot.on_call_end` n'ont pas de
`speaker` : là, crédits et écrits sont ceux de l'admin qui a invité le bot. Quand une personne n'a plus de crédit,
dites-le à voix haute et passez la parole : `Say("…").text(comment_recharger).listen_to(turn.next_participant())`.

##### Connecter un compte par un lien

Le propriétaire d'un compte Instagram, d'une page Facebook ou d'un numéro WhatsApp ouvre un lien, accepte sur la page
de Meta, et le bot répond aux messages de ce compte. Vous demandez le lien, il l'ouvre :

```python
from technas.bot import Channel
from technas.functions import ChannelLinkResult, parse_channel_return

link = t.functions.channels.link("accueil", Channel.INSTAGRAM, return_url="https://example.com/connecte")
print(link.url, link.expires_in)                     # envoyez link.url au propriétaire du compte

channel, result = parse_channel_return(request_url)  # sur votre page de retour : ?channel=instagram&result=connected
if result is ChannelLinkResult.CONNECTED:
    accounts = t.functions.channels.list("accueil")  # ConnectedAccount : channel, account, name, open, connected_at…
```

ou `technas channels connect accueil instagram --return-url https://example.com/connecte`, puis `technas channels
list accueil`.

- `return_url` est une page à vous, en `https://` (`http://` pour localhost seulement), sans paramètres ni ancre.
  Elle doit être dans la liste de votre app dans la Console Technas (app › API access › return URLs) ; sinon l'appel
  lève `FunctionsError` `return_url_not_allowed`. `expires_in` : de 300 à 86 400 secondes.
- La page de retour reçoit `?channel=<instagram|messenger|whatsapp>&result=<…>`. N'importe qui peut ouvrir cette adresse :
  elle ne prouve rien. `t.functions.channels.list(nom)` dit ce qui est vraiment connecté.

| `result` | Ce qui s'est passé |
|---|---|
| `connected` | Le compte est connecté : le bot répond à ses messages |
| `refused` | La personne a refusé sur la page de Meta |
| `missing_permission` | La personne a retiré une autorisation dont le bot a besoin : elle ouvre un nouveau lien et laisse toutes les autorisations |
| `choose_one_page` | La personne a coché plusieurs pages Facebook : elle recommence avec un nouveau lien et n'en coche qu'une |
| `choose_one_number` | WhatsApp : la personne a plusieurs numéros et n'en a choisi aucun : elle ouvre un nouveau lien et en choisit un |
| `already_has_number` | WhatsApp : cette app a déjà un numéro à elle : retirez-le d'abord |
| `two_step_pin` | WhatsApp : le numéro a un code de vérification en deux étapes : la personne le désactive dans WhatsApp Manager, puis ouvre un nouveau lien |
| `taken` | Ce compte répond déjà pour un autre client, ou avec une autre `reference` |
| `error` | La connexion a échoué en route : la personne ouvre un nouveau lien |

Le bot peut l'apprendre. Personne n'a écrit : la fonction rend `None` et rien n'est envoyé à personne :

```python
@bot.on_channel_connected
def connected(connected: ChannelConnected, ctx: Context) -> None:
    ctx.log(f"connecté sur {connected.channel} : {connected.account_name} ({connected.account_id})")
```

Essayez ici avec `bot.test_channel_connected(Channel.INSTAGRAM, account_id="17841400000000001",
account_name="salon.awa")`, ou `technas run . --channel-connected instagram`. Le bot a besoin de `Channel.WHATSAPP`,
de `Channel.INSTAGRAM` ou de `Channel.MESSENGER` dans ses `channels`, et d'un seul `@bot.on_channel_connected` au plus.

La connexion par lien s'ouvre compte par compte : `FunctionsError` `channel_link_unavailable` veut dire qu'elle n'est
pas encore ouverte pour ce canal. Avant l'accord de Meta, seuls les comptes qui ont un rôle sur l'app peuvent accepter
le lien.

**Un seul bot, un compte par client** (0.98.0). Donnez à chaque lien l'identifiant de votre client : un seul bot répond
pour tous, sans jamais en mélanger deux :

```python
link = t.functions.channels.link("accueil", Channel.INSTAGRAM, return_url="https://example.com/connecte",
                                 reference="pro-42")

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.receiver is None or is_paused(message.receiver.reference):   # "pro-42"
        return Reply.silence()                                              # rien ne part, exprès
    return Reply.text(answer_of(message.receiver.reference, message.text))
```

- `reference` : de 1 à 64 caractères parmi `A-Z a-z 0-9 _ -`, un identifiant à vous, jamais un nom ni un numéro de
  téléphone. Il revient dans `message.receiver.reference`, `connected.reference` et `ConnectedAccount.reference`, jamais
  dans une adresse. `message.receiver.id` est le compte chez Meta. Instagram et Messenger seulement : ailleurs,
  `message.receiver` vaut `None`.
- La mémoire (`ctx.state`, `ctx.profile`) et le silence après une réponse de l'équipe appartiennent à un seul compte.
- `quiet_after_team_reply=timedelta(minutes=60)` (0.99.0) : quand le propriétaire répond lui-même à une personne, depuis
  Instagram ou Facebook, le bot se tait pour elle pendant ce temps (0 à 24 h). Sans ce réglage, un compte neuf vaut 0 :
  le bot ne se tait jamais. Sur un compte déjà connecté : `t.functions.channels.set_quiet_after_team_reply("accueil",
  Channel.INSTAGRAM, account, timedelta(minutes=60))`. Au terminal : `--quiet-after-team-reply 60`.
- Un compte déjà connecté avec une autre référence est refusé (`TAKEN`) et rien ne change. Appelez d'abord
  `t.functions.channels.disconnect("accueil", Channel.INSTAGRAM, account)` : `True` s'il était connecté à ce bot. Au
  terminal : `--reference`, et `technas channels disconnect accueil instagram <compte>`. Reconnecté avec une autre
  référence, il repart de zéro.
- `Reply.silence()` : la personne ne reçoit rien, pas même le `fallback`, et en conversation privée le message n'est pas
  compté dans votre enveloppe (le calcul, si). Rendre `None` par oubli reste une erreur.
- Pour essayer : `bot.test_message("Bonjour", channel=Channel.INSTAGRAM, receiver=Receiver("17841400000000001", reference="pro-42"))`.

**Un numéro WhatsApp du client** (0.96.0). `Channel.WHATSAPP` dans le même appel : le propriétaire choisit son
entreprise et son numéro dans la fenêtre de Meta, et votre bot y répond. Le numéro, le compte WhatsApp et la carte sont à
lui : c'est lui que Meta facture, donc ces messages ne sortent ni de vos crédits ni de votre enveloppe. Le calcul et l'IA
se paient comme d'habitude. Un numéro par app : pour plusieurs clients, une app chacun. Un numéro encore utilisé dans l'app
WhatsApp Business d'un téléphone, et les appels sur ce numéro, ne marchent pas encore. Quand le propriétaire le retire,
le bot s'y tait et rien ne part d'un autre numéro.

Deux cas courants, avec ce qui existe déjà. La photo d'un reçu, gardée par votre propre API, puis
saluée sous le message de la personne ; un message vocal, mis par écrit par notre IA puis traité par
`answer` ci-dessus comme s'il avait été écrit (`ctx.technas` demande `Bot(…, sdk=True)` ; la
transcription se paie en crédits IA) :

```python
import dataclasses

from technas.bot import Context, Language, MediaError, MediaKind, Message, Reply

# le bot ci-dessus, créé avec Bot("accueil", sdk=True, network=["api.example.com"])
@bot.on_media
def received(message: Message, ctx: Context) -> Reply:
    media = message.media
    try:
        data = media.download(timeout=max(0.2, ctx.remaining() - 0.5))
    except MediaError:
        return Reply.text("Je n'arrive pas à lire ce fichier. Pouvez-vous le renvoyer ?").quote(message)
    if media.kind == MediaKind.IMAGE:                     # un reçu : Technas l'efface au bout de 24 h, gardez-le
        number = keep_receipt(data, media.mime, ctx)      # votre API (urllib, httpx…), avec ctx.secret("…")
        return Reply.text(f"Reçu enregistré (n° {number}). Merci, nous le vérifions.").quote(message)
    if media.kind == MediaKind.AUDIO:                     # un message vocal : mis par écrit, puis traité comme un texte
        heard = ctx.technas.speech.transcribe(data, filename=media.name or "note.ogg", content_type=media.mime,
                                              language=Language.FR)
        return answer(dataclasses.replace(message, text=heard.text, media=None), ctx)
    return Reply.text("Bien reçu.").quote(message)
```

`technas init --more` montre les deux, avec ce qu'il faut répondre quand l'API ou la transcription
échoue, et leurs essais (une doublure pour l'API et pour `ctx.technas` : rien ne quitte votre
machine). Ne journalisez jamais ce que dit un message vocal : c'est le message de la personne.

L'essai se fait avec un fichier de votre machine, qui ne la quitte pas :

```python
turn = bot.test_media("photo.jpg", "Ma facture")                 # la deuxième valeur est la légende
assert turn.reply.quoted == "essai"                               # l'identifiant que test_media donne au message
assert bot.test_message(location=(6.13, 1.22)).reply.texts[0].startswith("Noté")
assert bot.test_message("menu", reply_to="wamid.1").reply.attachments[0].kind == MediaKind.IMAGE
```

```text
$ technas run accueil --media ./photo.jpg --message "Ma facture"
Test › [image photo.jpg · 120.4 KB] Ma facture
Bot › Bien reçu : 120 Ko.
      replying to local
ok · local · 2 ms

$ technas run accueil --message "menu" --reply-to wamid.1
Test › menu
       replying to wamid.1
Bot › [image] https://example.com/menu.jpg
      Le menu
      replying to wamid.1
Bot › [document tarifs.pdf] https://example.com/tarifs.pdf
ok · local · 0 ms

$ technas run accueil --location 6.13,1.22
Test › [location 6.13, 1.22]
Bot › Noté : 6.13, 1.22.
ok · local · 0 ms
```

`technas invoke` prend les mêmes options ; son `--media` est une adresse `https://` que le bot
hébergé peut lire. Dans `technas chat`, `/media ./photo.jpg Ma facture` envoie un fichier.
`technas check` ajoute la ligne `media        received (kept 24 h, link valid 15 min)`.

### Encaisser dans un bot, quelle que soit la messagerie : `technas.sales` (0.69.0)

Dites ce que vous vendez, et si c'est numérique. Le SDK et Technas choisissent le moyen, ou refusent avec une raison : la
même réponse sur votre machine, en production, en Python et en Node.

| Ce que vous vendez | Telegram | WhatsApp | Instagram, Messenger |
|---|---|---|---|
| Du numérique (`Kind.DIGITAL`) : crédits, leçon, fichier | Telegram Stars | refusé | refusé |
| Un objet (`Kind.OBJECT`) ou un rendez-vous (`Kind.APPOINTMENT`) | Technas Pay | Technas Pay | Technas Pay |

**Un produit numérique, en Telegram Stars.** `@bot.on_paid` est appelé une fois par paiement : c'est là qu'on livre.

```python
from technas.bot import Bot, Channel, Context, Message, Reply
from technas.sales import Kind, Product, Sale

bot = Bot("tutor", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
bot.sell(Product("exam", "Mock exam", description="A full exam, corrected.", stars=77),
         Product("book", "Workbook", description="Printed, sent home.", kind=Kind.OBJECT),
         support="help@example.com", terms="https://example.com/terms")

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    return ctx.sales.request("exam", data={"level": "B1"}).reply    # the invoice, or a sentence that says no

@bot.on_paid
def paid(sale: Sale, ctx: Context) -> Reply:
    return Reply.text(f"Paid. Your {sale.title} ({sale.data['level']}) is ready.")
```

**Sur une messagerie qui refuse**, `.reply` est une courte phrase sans prix, et `.reason` dit pourquoi
(`RefusalReason.DIGITAL_NOT_ALLOWED`, `STARS_OFF`, `SHARED_BOT`, `NO_STAR_PRICE`, `NO_PAYMENT_PAGE`, `UNKNOWN_PRODUCT`).
`ctx.sales.products` ne liste que ce que cette personne peut payer ici.

**Un objet ou un rendez-vous**, avec la page de Technas Pay (carte, mobile money) :

```python
def order(ctx: Context, customer) -> Reply:
    payment = ctx.technas.pay.payments.create(amount=5000, currency=Currency.XOF, reference="order-42", customer=customer)
    return ctx.sales.request("book", payment=payment, button="Pay").reply
```

**Les crédits** : donnez au pack un prix en Stars, `Pack(100, cfa=500, eur=0.99, stars=77)`. Sur Telegram, les
packs, la facture et le crédit sont alors faits pour vous, une fois par paiement, et un remboursement reprend le pack.

**Les crédits, dans Technas Chat (chat.technas.fr).** Les mêmes packs, avec leurs prix `cfa` (mobile money) et `eur` (carte) :
rien à ajouter quand le bot déclare `Channel.TECHNAS_CHAT`. La personne ouvre « Recharger » dans sa discussion privée avec
le bot, choisit un pack et paie sur Technas Pay ; l'argent va sur votre compte Technas Pay. Technas crédite le pack quand le
paiement est confirmé, une fois par paiement, et un remboursement entier le reprend. `@bot.on_paid` reçoit la vente
(`sale.amount`, `sale.currency` ; `sale.stars` vaut 0). Technas ouvre ceci compte par compte : d'ici là,
`ctx.credits.checkout` donne un lien de paiement, comme avant. La carte n'y est pas ouverte aux autres développeurs pour l'instant :
donnez un prix `cfa` à chaque pack, un pack qui n'a que `eur` n'y est pas montré. La personne y reste anonyme pour vous : la
Console montre une référence d'acheteur, sans nom ni e-mail. Sur le web seulement pour l'instant : l'app mobile ne montre aucun paiement. **Les vrais paiements
ne sont pas encore ouverts.** D'ici là, vos testeurs sont seuls à voir le bouton, aucun argent ne bouge et `ctx.sales.test` est vrai :
un bot en essai reçoit la vente avec `sale.test`, un bot ouvert à tous ne reçoit rien, donc un essai ne donne jamais de vrais
crédits. Pour essayer : `bot.test_paid("credits_pack_100", sender="tc-…")`.

**Hors du bot** : l'interrupteur, l'historique, le reçu (un PDF), le remboursement.

```python
from technas import Technas

t = Technas()
t.functions.sales.open("tutor")                      # selling in Stars is off until you say so; close() stops it
page = t.functions.sales.history(bot="tutor")        # page.items, page.next_cursor
pdf = t.functions.sales.receipt(page.items[0].id)
t.functions.sales.refund("tutor", page.items[0].reference)      # @bot.on_refunded runs
```

**Sans argent**, sur votre machine : `bot.test_message("exam", channel=Channel.TELEGRAM)`, `bot.test_paid("exam")`, `bot.test_refunded("exam")`.

- Les Stars ne sont pas des euros reçus. Elles restent sur le solde de **votre** bot Telegram et sortent par Fragment.
  Technas Pay les liste à part (devise `XTR`) et ne les ajoute jamais à votre solde.
- Technas ouvre les Stars compte par compte : d'ici là, `open` répond `stars_not_available` et le bot refuse poliment.
  Un bot joint par le bot Telegram partagé de Technas ne peut pas vendre en Stars : reliez votre propre bot Telegram.
- Technas vérifie encore au départ de la réponse : un code qui fabrique la réponse à la main reçoit le même refus.
- Telegram exige un contact pour les paiements et des conditions de vente : Technas répond à `/paysupport` et `/terms` avec les vôtres.

### Une personne, un seul compte partout : `bot.link_accounts`, `ctx.account` (0.68.0)

Une personne qui écrit sur WhatsApp et sur Telegram est deux personnes pour votre code, tant qu'elle n'a pas relié les deux
elle-même. Votre bot le propose, Technas fait le reste : un code ici, à écrire au même bot sur l'autre messagerie, à
confirmer là-bas ; toutes les messageries du compte sont prévenues et peuvent annuler pendant 24 heures. Votre code ne voit jamais ce code.

```python
from technas.bot import Bot, Channel, Context, Message, Reply

bot = Bot("english_level", channels=[Channel.WHATSAPP, Channel.TELEGRAM])
bot.link_accounts()

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.text == "link my accounts" and ctx.account.propose_link():
        return Reply.text("Here is how:")          # Technas sends the code right after
    if message.text == "unlink" and ctx.account.unlink():
        return Reply.text("Done.")
    if ctx.account.linked:
        return Reply.text(f"Same account everywhere: {ctx.account.id}")
    return Reply.text("Hello!")
```

`ctx.account.id` (`acc_…`) est le même sur toutes les messageries reliées : c'est une clé pour votre base. Technas ouvre la liaison
bot par bot : d'ici là, `ctx.account.available` vaut `False` et `propose_link()` rend `False`. Ce n'est pas la même chose que « pas relié ».

Le code sert une fois, pendant 10 minutes, sur une autre messagerie, avec cinq essais par heure. Une messagerie n'appartient
qu'à un compte à la fois. Une messagerie reliée depuis moins de 24 heures ne peut retirer qu'elle-même. « Ce n'est pas moi » retire
aussi ce qui est entré par la messagerie annulée. Après 90 jours sans un mot d'une messagerie, son lien dort jusqu'à un nouveau code.
Ce que vous rangez sous `ctx.account.id` se partage avec toutes les messageries du compte, la plus récente comprise : rien de
sensible pendant les premières 24 heures.
Le lien est à vous seul : le bot d'un autre client voit un autre identifiant. Technas ne donne
jamais à votre bot le numéro ou l'identifiant de l'autre messagerie ; si vous rangez `ctx.account.id` à côté de chaque expéditeur,
vous pouvez les rapprocher vous-même : dites-le à la personne.

`ctx.profile` et `ctx.state` restent ceux de chaque messagerie ; les crédits de `bot.credits` deviennent un seul solde 24 heures après la liaison (0.92.0). Le parcours entier, sur votre
machine :

```python
from technas.linking import LinkAnswer
from technas.bot import Channel

play = bot.test_linking()
code = play.write("link my accounts", on=Channel.WHATSAPP).code
assert play.write(code, on=Channel.TELEGRAM).answer is LinkAnswer.ASKED
assert play.confirm(on=Channel.TELEGRAM).answer is LinkAnswer.LINKED
assert play.account(on=Channel.WHATSAPP).id == play.account(on=Channel.TELEGRAM).id
```

**Tout gérer en une ligne** (0.70.0). `ctx.account.manage()` ouvre l'écran de Technas : les messageries reliées, « Relier une autre », « Délier »
pour chacune, dans les limites de boutons de chaque messagerie.

```python
from technas.bot import AccountChange, AccountChangeKind

@bot.on_choice("accounts")
def accounts(message: Message, ctx: Context) -> Reply:
    return Reply.text("Your accounts:" if ctx.account.manage() else "Not open yet.")

@bot.on_account_change
def changed(change: AccountChange, ctx: Context) -> None:
    ctx.profile["account"] = change.account_id if change.kind is AccountChangeKind.LINKED else None
```

`ctx.account.unlink(Channel.TELEGRAM)` retire une autre messagerie (un téléphone perdu), `ctx.account.unlink_all()` toutes les autres : Technas demande
une confirmation, puis prévient celle qui part si elle peut encore recevoir un message gratuit. Celle où la personne écrit garde le compte.
`@bot.on_account_change` reçoit chaque conversation qui rejoint ou quitte un compte, une fois, et une seconde fois si votre code échoue. Rien
n'est envoyé. Dans l'essai : `play.unlink(Channel.TELEGRAM, on=…)`, puis `play.confirm(on=…).changes`.

### Les paquets, et le SDK entier dans le bot

Sur le serveur : Python 3.13 (Node 22), Linux x86_64, 128 Mo. Le serveur n'installe rien :
`technas deploy` (et `check`) installent votre `requirements.txt` DANS l'archive, en roues prêtes
pour le serveur, quelle que soit votre machine. Le résultat est gardé dans `.technas/deps/` tant
que le fichier ne change pas (`--no-cache` réinstalle) ; votre dossier n'est jamais modifié. Un
paquet sans roue pour Linux x86_64 et Python 3.13 est refusé, avec son nom. Si un index privé nommé
dans la configuration pip de votre poste ne répond pas, lancez `PIP_CONFIG_FILE=/dev/null technas deploy …`. `technas run` se sert
des paquets de votre propre environnement. Pour un bot Node, `node_modules` part avec le code.

`Bot(…, sdk=True)` met tout le paquet `technas` dans l'archive, et `ctx.technas` est le SDK déjà
connecté :

```python
bot = Bot("caisse", sdk=True)

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    price = Money(5000, Currency.XOF)            # from technas.pay import Currency, Customer, Money
    payment = ctx.technas.pay.payments.create(amount=price, reference=f"commande-{message.id}",
                                              customer=Customer(email="awa@example.com", name=message.name),
                                              return_url="https://example.com/merci")
    return Reply.text("Voici votre lien de paiement.").link(f"Payer {price}", button="Payer", url=payment.checkout_url)
```

**Essai gratuit d'un bot payant** (0.60.0, `technas.credits`) : `free=[Free.first("message", 20)]` offre les 20
premières utilisations d'une activité à chaque personne ; ensuite le prix s'applique et `charge.reply` propose les
paquets. `ctx.credits.free_left("message")` dit ce qu'il reste.

`technas deploy` pose alors la clé du déploiement en secret `TECHNAS_SECRET` du bot et le dit en une
ligne (`--no-key` vous le laisse ; la valeur n'est jamais affichée). Chaque appel d'un service
Technas depuis le bot compte comme un appel de votre compte : mêmes quotas, mêmes crédits. En local,
`technas run` donne à `ctx.technas` le `TECHNAS_SECRET` de votre terminal (prenez une clé
`tps_test_…`), et un essai donne un faux client : `bot.test_message("payer", technas=faux)`.

### Deux façons de s'en servir dans un parcours

- **Votre code répond** : `reply_with_function(bot)`. Aucun modèle n'est appelé, aucun crédit IA
  n'est dépensé.
- **L'IA répond et appelle vos outils** : `ai_with_functions(bot)`. Le modèle voit chaque
  `@bot.tool` sous le nom `fn__<outil>` (ici `fn__etat_commande`).

### Le repli : jamais de silence

Si le code plante, traîne ou répond mal, la personne reçoit le `fallback` du bot (Technas a une
phrase par défaut), et l'exécution paraît dans `logs` avec son issue (`crash`, `timeout`, `memory`,
`invalid_response`). Le bot ne reste pas muet.

### Le passage de main : votre équipe prend la suite

`Reply.handoff("…")` remet la conversation à votre équipe. De même `Say("…").handoff()` pendant un
appel, une action `humain` d'un parcours, et notre IA quand elle ne sait pas répondre. Ensuite,
exactement :

1. **La personne reçoit la phrase** du passage de main.
2. **Votre équipe est prévenue**, par e-mail et/ou sur WhatsApp, aux contacts que le bot déclare :
   `Bot(…, team=Team(email="equipe@example.com", whatsapp="+22890000000"))`. L'avis donne le prénom
   et le numéro de la personne, ce qu'elle a écrit, un lien pour lui répondre sur WhatsApp, et
   comment rendre la main. 30 e-mails par heure et par compte au plus. **Sans `team`, l'e-mail part
   au titulaire du compte** : l'adresse avec laquelle il se connecte à la Technas Console (plus tard,
   le chat de la Console aussi). Déclarez `team` quand
   même, avec une boîte que votre équipe lit vraiment : le titulaire n'est pas toujours celui qui
   répond à vos clients. Les passages de main restent aussi lisibles avec `technas handoffs`.
3. **Le bot ne répond plus à CETTE personne** (les autres ne sont pas touchées) pendant
   `silence` (2 heures par défaut ; `timedelta(0)` : jamais de silence), ou jusqu'à ce que votre équipe
   rende la main. Ce qu'elle écrit entre-temps est gardé (20 messages) et transmis à votre équipe
   par e-mail. Juste après le passage de main, la personne reçoit un bouton « Continuer ici », dans
   sa langue (la `langue` de son profil, sinon la `langue` du bot) : il rend la main au bot tout de
   suite, et votre équipe reste prévenue.
4. **Le bot répond de nouveau** quand votre équipe rend la main (`technas handback +22890000001`),
   quand la personne choisit « Continuer ici », ou de lui-même au bout de `silence`.

`Team` prend un contact ou deux, au moins un : `email`, `whatsapp` (des chiffres, 8 à 15, un `+`
devant si vous voulez ; vérifié quand l'objet est construit, `BotError` sinon), et
`notify=Notify.BOTH` (par défaut : les deux moyens) ou `notify=Notify.FIRST` (le premier qui
marche : WhatsApp d'abord, sinon l'e-mail). `silence` règle la durée du silence du bot après un
passage de main : un `datetime.timedelta` de 0 à 24 heures, à la minute près
(`silence=timedelta(minutes=30)`). Un nombre ou un texte est refusé (`BotError`), des secondes en
trop aussi. Absent : le défaut de Technas, 2 heures. `timedelta(0)` : votre équipe est prévenue,
mais le bot ne se tait jamais pour cette personne.

- **WhatsApp ne part que si la fenêtre de 24 h est ouverte** entre le numéro de votre équipe et la
  ligne du bot. Sinon l'avis part par e-mail. Chaque jour, le bot envoie au numéro de votre équipe
  un récapitulatif des passages de main et lui demande de répondre (un mot suffit) pour garder la
  fenêtre ouverte.
- **Votre équipe répond là où elle est prévenue.** Elle répond à l'e-mail d'avis, ou cite l'avis
  sur WhatsApp : le bot transmet la réponse à la personne (« Réponse de l'équipe : … ») et reprend
  la main. Le lien wa.me de l'avis permet aussi d'écrire à la personne depuis son propre numéro.

Quand personne ne peut être prévenu (ni `team`, ni titulaire à qui écrire), il n'y a pas de passage
de main. L'IA de Technas ne dit pas qu'elle transmet : elle dit qu'elle n'a pas la réponse, et la
personne peut poser une autre question. Un `Reply.handoff` de votre code envoie toujours sa phrase
telle quelle, mais le bot ne se tait pas.

Une panne n'est pas un passage de main. Quand le code plante ou traîne, la personne reçoit le
`fallback` et votre équipe est prévenue par le même e-mail (il dit « a failure »), mais le bot ne
se tait pas : le message suivant est rejoué. Les appels vocaux restent décrochés pendant le
silence : seuls les messages écrits attendent votre équipe.

```python
from datetime import timedelta

from technas.bot import Bot, Notify, Team

bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.",
          team=Team(email="equipe@example.com",      # une seule adresse ; une boîte partagée joint plusieurs personnes
                    whatsapp="+22890000000",         # prévenu sur WhatsApp quand sa fenêtre de 24 h est ouverte
                    notify=Notify.BOTH,              # ou Notify.FIRST : WhatsApp d'abord, sinon l'e-mail
                    silence=timedelta(minutes=30)))  # silence de 30 min après un passage de main (timedelta(0) : jamais)
```

```text
$ technas handoffs
+22890000001  2026-12-14 08:13:20Z  bot  Je veux parler à quelqu'un  with your team · bot silent for 1 h 30 more
    2026-12-14 08:14:20Z  Vous êtes là ?
+22890000002  2026-12-14 07:02:11Z  AI  Vous livrez à Kara ?  bot answers
Hand a conversation back: technas handback +22890000001

$ technas handback +22890000001
✓ The bot answers +22890000001 again.
```

`technas check` et `technas deploy` disent qui est prévenu (ligne `team` : l'adresse, ou, en jaune,
`none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads` ;
avec un numéro : `equipe@example.com · +22890000000 (WhatsApp when its 24 h window is open), both` ;
puis `, silent 30 min` ou `, never silent` quand `silence` est déclaré). `technas run` et `technas invoke` disent, sous un
passage de main, ce qui se passe ensuite en production, et `technas chat` le joue : après un passage
de main le bot se tait, et `/handback` lui rend la conversation. Depuis le code :

```python
from technas import Technas
from technas.functions import HandoffBy

t = Technas()
handoffs = t.functions.handoffs()            # un Handoff par personne, le plus récent d'abord
handoffs.team                                # True quand quelqu'un est prévenu : l'adresse de l'équipe, sinon le titulaire du compte
handoffs.pause                               # secondes de silence du bot après un passage de main
for handoff in handoffs:                     # .number, .at (un datetime), .by, .said, .silent_for, .waiting, .since
    if handoff.waiting and handoff.by == HandoffBy.BOT:      # HandoffBy.BOT, .AI, .CALL, .FAILURE
        t.functions.hand_back(handoff.number)                # True ; False quand le bot lui répondait déjà
t.functions.hand_back_all()                  # combien de personnes ont été rendues au bot
```

### Appels vocaux

> **Ouverts compte par compte.** Technas ouvre les appels vocaux sur un numéro à la demande. Tant
> que le vôtre n'est pas ouvert, aucun appel n'arrive au bot : écrivez les fonctions et essayez-les
> sur votre machine, comme ci-dessous.

Le même bot répond aux appels passés à votre numéro WhatsApp. Votre code rend ce que dit la voix,
avec un `Say` :

```python
from typing import Optional

from technas.bot import Bot, CallEnd, CallKeys, CallStart, CallTurn, Context, Reply, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_start
def pick_up(call: CallStart, ctx: Context) -> Say:
    return Say("Bonjour, vous êtes bien à la boutique. Je vous écoute.")              # l'accueil : 3 à 400 signes

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:                        # turn.text : ce que la personne vient de dire
    if "conseiller" in turn.text.lower():
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()  # termine l'appel, prévient votre équipe
    if "au revoir" in turn.text.lower():
        return Say("Merci, à bientôt.").hangup()                         # le dit, puis raccroche
    return (Say("Votre commande part demain.")                           # 600 signes au plus, jamais vide
            .text("Le suivi de votre commande :")                        # envoyés sur WhatsApp pendant l'appel
            .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))

@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:                   # la personne a tapé des touches
    if entry.keys == "0":                                               # entry.keys : "1234", sans le # final
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()
    if not entry.digits:
        return Say("Pour une commande, le 1 ; ou votre numéro de commande, puis dièse.")   # l'invite du clavier
    return Say(f"La commande {entry.digits} part demain.")              # le même Say que on_call_speech

@bot.on_call_end
def after_call(call: CallEnd, ctx: Context) -> Optional[Reply]:         # call.reason, .duration, .turns, .transcript
    return Reply.text(f"Merci pour votre appel ({call.duration} s).")    # envoyé sur WhatsApp ; None n'envoie rien

handle = bot.handle
```

| Objet | À quoi il sert |
|---|---|
| `Say("…")` | Ce que dit la voix dans un tour de parole. `.text(…)` et `.link(text, button=…, url=…)` envoient des messages WhatsApp à l'appelant pendant l'appel (3 au plus, 2 liens). `.hangup()` dit la phrase puis raccroche ; `.handoff()` la dit, termine l'appel et prévient votre équipe. Rien ne les suit. Une fonction peut rendre un simple `str` |
| `CallStart` | `.id` (l'appel), `.sender`, `.country`, `.language` |
| `CallTurn` | `.text` (ce que la personne a dit), `.turn` (à partir de 1), `.elapsed` (secondes depuis le début), `.id`, `.sender`, `.country`, `.language` |
| `CallKeys` | `.keys` (les touches tapées, `0-9` et `*`, dans l'ordre, 32 au plus, sans le `#` qui a fini la saisie : un `#` seul donne `""`), `.end` (`KeysEnd.TERMINATOR` : la personne a tapé `#` ; `KeysEnd.TIMEOUT` : 3 secondes sans touche ; `KeysEnd.MAX` : 32 touches), `.digits` (les chiffres seuls), `.turn` (compté avec les tours de parole), `.elapsed`, `.id`, `.sender`, `.country`, `.language` |
| `CallEnd` | `.reason` (`hangup`, `silence`, `bot`, `handoff`, `limit`, `error`), `.duration` (secondes), `.turns`, `.transcript` (les 40 dernières `Line(who, text)`, `who` valant `"caller"` ou `"bot"`), `.id`, `.sender` |

`ctx.state` est la même mémoire que pour les messages écrits, et `ctx.secret`, `ctx.now()`,
`ctx.technas` marchent comme dans `@bot.on_message`. Essayez un appel sans passer d'appel :

```python
from bot import bot
from technas.bot import Speaker, CallEndReason, KeysEnd

assert bot.test_call_start().say.sentence.startswith("Bonjour")                      # .say, .state, .logs
spoken = bot.test_call_speech("au revoir", turn=2, elapsed=30)
assert spoken.say.hangs_up and spoken.say.sentence == "Merci, à bientôt."
assert bot.test_call_keys("42").say.sentence == "La commande 42 part demain."        # 4, 2, puis #
assert bot.test_call_keys("", end=KeysEnd.TIMEOUT).say.sentence.startswith("Pour une commande")
after = bot.test_call_end(reason=CallEndReason.SILENCE, duration=95, transcript=[(Speaker.CALLER, "Allô ?"), (Speaker.BOT, "Bonjour.")])
assert after.reply.texts == ("Merci pour votre appel (95 s).",)                      # .reply vaut None quand rien n'est envoyé
```

Ce qui est vrai aujourd'hui, dit simplement :

- **La voix est un modèle qui dit ce que vous rendez.** Elle peut reformuler un mot. Pour un
  enregistrement exact, jouez un fichier : `Say.play("https://…/q3.mp3")` le joue TEL QUEL, sans le
  modèle, et un tour fait seulement de fichiers ne dépense aucune IA. `Say("Question 3.").play(url,
  after="Tapez 1 à 4.")` : la phrase, le fichier, puis `after`. `https://` seulement, mp3, wav, flac
  ou ogg, 3 fichiers par `Say`, 180 s chacun au plus (coupé au-delà), 10 Mo (pas joué au-delà) ;
  une touche du pavé arrête le fichier. `.audio(…)` est autre chose : il envoie le fichier sur WhatsApp.
- **Pas de transfert vers un téléphone.** `.handoff()` dit la phrase, termine l'appel et prévient
  votre équipe, comme un passage de main écrit (l'e-mail à `team`, puis le bot muet à l'écrit pour
  cette personne : voir « Le passage de main »). Dites dans la phrase que quelqu'un rappelle ou écrit.
- **Le silence arrive à la fin.** Il n'y a pas d'événement de silence pendant l'appel : un long
  silence termine l'appel, et `@bot.on_call_end` reçoit la raison `silence`.
- **Un seul bot par compte répond aux appels.** Un second bot qui déclare une fonction d'appel est
  refusé au déploiement. `@bot.on_call_start`, `@bot.on_call_keys`, `@bot.on_call_video`, `@bot.on_call_camera`, `@bot.on_call_microphone`, `@bot.on_call_interrupted`, `@bot.on_call_stream` ou `@bot.on_call_end` sans
  `@bot.on_call_speech` est refusé aussi : personne ne répondrait (sauf avec `calls=Calls.AI`, plus bas).
- **La caméra, en appel vidéo** (0.79.0). `@bot.on_call_video(every=5)` (`from technas.bot import CallVideo`)
  remet à votre code une image de la caméra de l'appelant toutes les 5 secondes (`every` : de 1 à 60 ;
  `@bot.on_call_video` seul : 5) : `def watch(image: CallVideo, ctx: Context) -> Optional[Say]`, avec
  `image.data` (les octets d'un JPEG), `image.width`, `image.height` et `image.at` (secondes depuis le début
  de l'appel). Elle n'arrive qu'en appel vidéo, jamais en appel audio, sur un canal qui porte la caméra
  (Technas Chat aujourd'hui), et seulement si la personne a accepté avant l'appel que le bot voie sa caméra.
  Une image à la fois : la suivante est sautée tant que votre fonction n'a pas rendu. Rendez `None` (le cas
  normal : la plupart des images ne demandent rien), un `Say` (la voix le dit) ou `Say("…").hangup()` ; rien
  d'autre n'y est accepté. L'image est une donnée personnelle : ne la journalisez jamais, ne la gardez pas
  dans `ctx.state`, ni plus longtemps que nécessaire ; `repr(image)` ne la montre jamais. À essayer :
  `bot.test_call_video(Path("face.jpg").read_bytes(), at=12.5)` rend un `Watched` (`.say` vaut `None` quand
  le bot n'a fait que regarder), et `technas run . --call-video face.jpg --video-at 12.5` joue un fichier.
- **La caméra coupée, ou rallumée** (0.82.0). `@bot.on_call_camera` (`from technas.bot import CallCamera`) prévient
  votre code quand l'appelant coupe ou rallume sa caméra pendant un appel vidéo :
  `def camera_changed(camera: CallCamera, ctx: Context) -> Optional[Say]`, avec `camera.on` (`False` : coupée ;
  `True` : rallumée) et `camera.at` (secondes depuis le début de l'appel). Ce n'est pas un tour de conversation.
  Rendez `None`, un `Say` (la voix le dit) ou `Say("…").hangup()` ; rien d'autre n'y est accepté. Il exige
  `@bot.on_call_speech` ou `calls=Calls.AI`, et se passe de `@bot.on_call_video`. À essayer :
  `bot.test_call_camera(on=False, at=12.5)` rend un `Watched`, et
  `technas run . --call-camera off --camera-at 12.5` le joue.
- **Le micro coupé, ou rouvert** (0.88.0). `@bot.on_call_microphone` (`from technas.bot import CallMicrophone`)
  prévient votre code quand l'appelant coupe ou rouvre son micro, dans tout appel, audio ou vidéo :
  `def microphone_changed(microphone: CallMicrophone, ctx: Context) -> Optional[Say]`, avec `microphone.on`
  (`False` : coupé ; `True` : rouvert) et `microphone.at` (secondes depuis le début de l'appel). Ce n'est pas un
  tour de conversation. Rendez `None`, un `Say` (la voix le dit) ou `Say("…").hangup()` ; rien d'autre n'y est
  accepté. Il exige `@bot.on_call_speech` ou `calls=Calls.AI`, et rien de la caméra : ni `@bot.on_call_video` ni
  `@bot.on_call_camera`. Tant que le micro est coupé l'appelant ne dit rien, donc aucun `@bot.on_call_speech`
  n'arrive. À essayer : `bot.test_call_microphone(on=False, at=12.5)` rend un `Watched`, et
  `technas run . --call-microphone off --microphone-at 12.5` le joue.
- **Une image dans la vidéo de l'appel, montrée par le bot** (0.90.0). Sans serveur ni flux : écrivez
  `bot.call_show()` une fois, puis rendez `Say("Voici la question 3.").show(url)` depuis n'importe quel
  gestionnaire d'appel (`from technas.bot import Say`). Technas va chercher l'image et la montre à la place du
  visage de l'assistant. Elle RESTE jusqu'à ce qu'un autre `.show(url)` la remplace, que `.show(None)` l'enlève,
  ou que l'appel finisse ; `.show(url, seconds=20)` l'enlève seule au bout de 20 secondes (1 à 600).
  `Say.show(url)` seul montre l'image sans rien dire. Chaque événement d'appel dit `can_show`
  (`call.can_show`, `turn.can_show`, …) : `True` dans un appel vidéo de Technas Chat, `False` dans un appel audio,
  sur WhatsApp et sur un numéro de téléphone, où `.show(…)` est ignoré sans erreur. `url` : une adresse
  `https://` publique (JPEG, PNG, WebP ou GIF, 10 Mo au plus) ; le lien rendu par `ctx.media.put` convient, et
  l'adresse n'est jamais écrite dans un journal. À essayer :
  `bot.test_call_speech("…", can_show=True).say.shown`, et `technas run . --call-speech "…" --can-show`.
- **Le canevas : l'écran d'un appel, dessiné depuis votre code** (0.93.0). Donnez à `.show(…)` un `Canvas` à la
  place d'une adresse : vous décrivez l'écran en objets typés (`from technas.canvas import …`) et Technas le
  dessine. Aucune image à fabriquer, aucune police à embarquer, aucun serveur. Il faut `bot.call_show()`, comme
  pour une image, et `can_show` dit où cela marche.

  ```python
  from technas.bot import Bot, CallTurn, Context, Say
  from technas.canvas import ExamPanel, ExamQuestion, Shown

  bot = Bot("examen", fallback="Un instant, je vous passe quelqu'un.")
  bot.call_show()                                  # this bot draws the screen of its video calls

  @bot.on_call_speech
  def ask(turn: CallTurn, ctx: Context) -> Say:
      if not turn.can_show:                        # an audio call, WhatsApp, a phone number: say it all
          return Say("Question 3 : quelle est la capitale du Togo ? 1, Lomé. 2, Accra. 3, Cotonou.")
      if "fini" in turn.text.lower():
          return Say("C'est fini, bravo.").show(ExamPanel("Examen fini", ["8 bonnes réponses sur 10"]))
      question = ExamQuestion(number=3, total=10, text="Quelle est la capitale du Togo ?",
                              choices=["Lomé", "Accra", "Cotonou"], shown=Shown.TEXT, seconds=20, elapsed=95)
      return Say("Question 3.").show(question)     # the clocks and the bar move by themselves: nothing to send again

  handle = bot.handle
  ```

  `ExamQuestion` et `ExamPanel` sont des écrans déjà mis en page. `seconds=20` dessine le temps pour répondre :
  une horloge en secondes sous « Il reste » et une barre qui se vide, toutes deux en alerte sous 7 secondes.
  `elapsed=95` dessine l'horloge depuis le début de l'examen. Sans l'un, il n'est pas dessiné. `Shown.TEXT` écrit
  la question et chaque réponse à côté de sa touche ; `Shown.LISTEN` n'écrit RIEN de la question ni des
  réponses, seulement les touches (la voix les dit) ; `Shown.PICTURE` montre `picture=` (une adresse `https://`
  ou un `Image`) et les touches, et les réponses dessous avec `write_choices=True`. Les mots :
  `ExamLabels.FRENCH`, `ExamLabels.ENGLISH`, ou les vôtres avec
  `ExamLabels(number="Question {number} / {total}", …)`. Les couleurs : `ExamStyle(…)`.

  Votre propre écran, objet par objet :

  ```python
  from technas.bot import Say
  from technas.canvas import Align, Bar, Box, Canvas, Clock, ClockFormat, Image, Text, Weight

  screen = Canvas(720, 720, background="#0F1B2D", items=[
      Text("Votre commande", x=36, y=30, size=34, weight=Weight.BOLD, width=648, min_size=22),
      Box(x=36, y=110, width=648, height=94, color="#1B2B45", radius=20),
      Text("Livraison dans", x=60, y=138, size=30, width=360, min_size=20),
      Clock.remaining(90, x=660, y=138, size=30, align=Align.RIGHT, format=ClockFormat.MINUTES),
      Image("https://example.com/boutique/pagne.png", x=36, y=230, width=648, height=400),
      Bar.remaining(90, x=36, y=668, width=648, height=22, color="#F2B441", track="#1B2B45", radius=11,
                    alert_below=10, alert_color="#F26D5B"),
  ])
  answer = Say("Voici votre commande.").show(screen, seconds=90)
  ```

  `Canvas(width, height, background=…, items=[…])` : 720 × 720 par défaut, chaque côté pair, de 240 à 720 ; de 1
  à 80 objets (un cercle a un rayon de 1 au moins), dont 4 images et 6 horloges et barres au plus ; 16 000 octets une fois écrit. Les objets : `Text`,
  `Box`, `Circle`, `Image`, `Clock.remaining(seconds, …)`, `Clock.elapsed(start=…)`,
  `Bar.remaining(seconds, …)`, `Bar.elapsed(seconds, …)`. Une horloge et une barre BOUGENT seules, seconde après
  seconde : rien à renvoyer. `ClockFormat.MINUTES` écrit `00:05`, `ClockFormat.SECONDS` écrit `5 s` (Technas
  dessine l'unité), `ClockFormat.NUMBER` écrit `5` seul ; `alert_below=7, alert_color="#F26D5B"` change la
  couleur sous 7 secondes. Un texte qui peut être long prend `width=`, `max_lines=` et `min_size=` : Technas le
  met à la ligne, le réduit jusqu'à `min_size`, puis le coupe. Ne placez jamais deux textes côte à côte en
  devinant où finit le premier : donnez à chacun sa `width`, ou ancrez l'un en `Align.LEFT` et l'autre en
  `Align.RIGHT`. Des objets et des constantes seulement (`Align`, `Weight`, `Fit`, `ClockFormat`, `Shown`) : un
  dictionnaire ou une chaîne libre lève une `ReplyError` qui dit quoi écrire. `.canvas()` rend le `Canvas` d'un
  gabarit, pour copier ses `items` dans le vôtre. Essai :
  `bot.test_call_speech("…", can_show=True).say.shown.canvas` ; `technas run . --call-speech "…" --can-show`
  affiche la taille du canevas et son nombre d'objets, jamais ses textes.
- **La parole de l'assistant coupée par l'appelant** (0.89.0). `@bot.on_call_interrupted`
  (`from technas.bot import CallInterrupted`) prévient votre code quand l'appelant coupe la parole de l'assistant,
  en parlant par-dessus ou par une touche, dans tout appel :
  `def cut_off(interrupted: CallInterrupted, ctx: Context) -> Optional[Say]`, avec `interrupted.at` (secondes
  depuis le début de l'appel). C'est un moment, pas un état, et ce n'est pas un tour de conversation : ce que dit
  l'appelant arrive ensuite, dans `@bot.on_call_speech`. Rendez `None` (le cas normal), un `Say` (la voix le dit)
  ou `Say("…").hangup()` ; rien d'autre n'y est accepté. Il exige `@bot.on_call_speech` ou `calls=Calls.AI`, et
  ni la caméra ni `bot.call_stream`. À essayer : `bot.test_call_interrupted(at=12.5)` rend un `Watched`, et
  `technas run . --call-interrupted --interrupted-at 12.5` le joue.
- **Le flux d'un appel en direct, lu par votre serveur** (0.84.0). `bot.call_stream(audio=True, video=False, fps=5,
  announce=None)` demande le son de l'appelant et, en appel vidéo, les images de sa caméra, en octets, pendant
  l'appel : un serveur à vous qui transcrit, note ou enregistre ce qui se dit. Au décroché, `@bot.on_call_start`
  reçoit `call.stream` (`url`, `secret`, `audio`, `video`, `fps` ; `None` pour un bot qui ne déclare pas de flux),
  et votre code donne `url` et `secret` à votre serveur, dans le corps d'une requête :

  ```python
  bot.call_stream(audio=True, video=True, fps=5)

  @bot.on_call_start
  def greet(call: CallStart, ctx: Context) -> Say:
      if call.stream is not None:
          httpx.post("https://api.example.com/calls", json={"url": call.stream.url, "secret": call.stream.secret}, timeout=2)
      return Say("Bonjour, je vous écoute.")
  ```

  Votre serveur (pas le bot hébergé) lit le flux avec `technas.stream` (`pip install "technas[stream]"`) :

  ```python
  from technas.stream import Audio, Camera, Video, connect

  async def follow(url: str, secret: str) -> None:
      seconds, images = 0.0, 0
      async with connect(url, secret) as stream:            # le secret part dans Authorization: Bearer
          async for frame in stream:
              if isinstance(frame, Audio):
                  seconds += len(frame.pcm) / 2 / stream.format.audio.rate     # PCM 16 bits, mono, 16 kHz, 20 ms
              elif isinstance(frame, Video):
                  images += 1                               # frame.jpeg : un JPEG entier
              elif isinstance(frame, Camera):
                  print("caméra allumée" if frame.on else "caméra coupée", frame.at_ms)
      print(f"appel fini : {seconds:.1f} s de son, {images} images")
  ```

  - **La personne est toujours prévenue, par Technas.** Quand votre serveur se connecte pour de vrai, elle entend un son
    court, puis une phrase de Technas, dans la langue de l'appel : le son (ou l'image) de cet appel est transmis en
    direct à un service extérieur utilisé par votre bot. Aucun octet ne part avant la fin de cette phrase, rien n'est
    dit pour un flux que personne ne lit, et un autre son dit le départ de votre serveur. `announce="…"` est
    obsolète : accepté avec un avertissement, jamais dit ; votre bot peut parler dans son accueil. Dans Technas Chat, une bande rouge reste à l'écran
    de tous ceux qui sont dans l'appel, avec un bouton qui arrête la transmission sans raccrocher. En bref, l'annonce est obligatoire : si
    elle ne peut pas être dite, rien n'est transmis.
  - **Un seul client par appel.** Le premier qui présente le secret garde la place ; tout autre est refusé
    (`StreamTaken`), même après le départ du premier. Après une coupure, rappelez `connect(url, secret)` depuis le même
    processus : le paquet présente le jeton de reprise qu'il a reçu (`stream.resume_token` ; `connect(url, secret,
    resume=token)` depuis un autre processus), et la personne n'est pas prévenue deux fois. Quand une personne arrête la
    transmission, la boucle finit, `stream.stopped` vaut `True` (`stream.stopped_by` : `"person"` ou `"bot"`), et se
    reconnecter lève `StreamStopped`.
  - **Votre bot le sait aussi.** `@bot.on_call_stream` reçoit un `CallStreamChange` : `change.state`
    (`CallStreamState.CONNECTED`, `DISCONNECTED`, `REFUSED`, `STOPPED`), `change.reason` (`CallStreamEnd`),
    `change.duration`, `change.resumed`. Ce qu'il rend se dit après la phrase de Technas, sans la remplacer ni la
    retarder. `change.stream.close()`, comme `call.stream.close()` et `turn.stream.close()`, met fin à la transmission :

    ```python
    from technas.bot import CallStreamChange, CallStreamState

    @bot.on_call_stream
    def stream_changed(change: CallStreamChange, ctx: Context) -> Optional[Say]:
        if change.state == CallStreamState.REFUSED:         # quelqu'un d'autre a le secret
            change.stream.close()
        if change.state == CallStreamState.STOPPED:
            return Say("D'accord, je continue sans transmettre l'appel.")
        return None
    ```

    Pour essayer : `bot.test_call_stream(CallStreamState.STOPPED, duration=12)`, ou `technas run . --call-stream-state stopped`.
  - Au moins un de `audio` et `video` ; `fps` est le nombre d'images par seconde, de 1 à 15. `call.stream.video`
    vaut `True` seulement en appel vidéo sur Technas Chat, quand la personne a accepté que le bot voie sa caméra ;
    sinon aucune image ne part. Exige `@bot.on_call_start`, et `@bot.on_call_speech` ou `calls=Calls.AI`. Pas
    encore ouvert partout : là où il ne l'est pas, le déploiement est refusé.
  - Le secret ne s'affiche jamais : `repr`, `str` et `ctx.log` écrivent `***`, et `technas run` le cache. Il
    voyage dans l'en-tête `Authorization: Bearer` du WebSocket, suivi du secret, jamais dans une adresse ;
    `connect(url, secret)` refuse une adresse qui le contient, et une adresse qui n'est pas en `wss://`.
  - `connect(url, secret)` rend des `Audio(pcm, at_ms)`, `Video(jpeg, at_ms)`, `Camera(on, at_ms)` et
    `Microphone(on, at_ms)` (0.88.0) jusqu'à la fin de l'appel. `Microphone` dit le micro de l'appelant : son état
    courant à chaque lecteur qui se connecte, puis une trame par changement (`on` vaut `False` : coupé). Tant qu'il
    est coupé, Technas n'envoie aucun son, aucune trame `Audio` n'arrive avant `Microphone(on=True)` : ce silence
    est celui de l'appelant, pas un flux cassé. Dans un test, `replay(microphone_off=(2, 3))` le coupe de 2 s à 3 s. `Interrupted(at_ms)` (0.89.0) dit que
    l'appelant a coupé la parole de l'assistant, en parlant par-dessus ou par une touche : une trame à chaque fois,
    que le flux porte le son de l'appelant ou non, jamais pendant l'annonce, et jamais redite à un lecteur qui se
    connecte plus tard. Quand elle arrive, Technas a déjà jeté le son que votre serveur avait envoyé et qui n'était
    pas encore joué : cessez d'envoyer la suite de votre phrase. Dans un test, `replay(interrupted_at=2.5)` en
    envoie une à 2,5 s ; `stream.format` est le premier message du flux (`audio.rate`, `audio.frame_ms`,
    `video.fps`) ; `StreamRefused` veut dire un flux inconnu ou fini, ou un mauvais secret. Sur un vrai appel :
    `call.stream` peut valoir `None` même pour un bot qui déclare un flux ; le son commence après l'annonce (son
    premier instant est au-dessus de 0) ; une trame `Camera` dit l'état courant, redit à chaque nouveau lecteur ;
    rien n'est gardé pour un lecteur qui arrive tard ; une connexion refusée veut dire pas de flux pour cet appel,
    ne jamais la réessayer en boucle. Un seul client par appel, le premier. Un
    lecteur trop lent perd des trames, les images d'abord.
    `decode(frame)` lit une trame sans réseau (5 octets : le type, puis les millisecondes depuis le début de
    l'appel, gros-boutiste ; puis la charge), `encode(frame)` en écrit une.
  - Le son et les images montrent une personne : ne les journalisez jamais, ne les gardez pas plus longtemps que
    nécessaire.
  - À essayer sans appel : `technas run . --call-stream` joue `@bot.on_call_start` avec un flux servi sur cette
    machine, au format même de Technas (`--stream-audio hello.wav` rejoue un fichier WAV, PCM 16 bits, mono,
    16 000 Hz, sinon du silence ; `--stream-video face.jpg` répète un JPEG ; `--stream-seconds 10` ;
    `--stream-port 8788`). Dans un test, `async with replay(audio="hello.wav", video=True, seconds=2) as played:`
    sert le même flux et donne `played.url` et `played.secret` ; `bot.test_call_start()` offre une adresse que
    personne ne sert.
  - **Votre serveur peut aussi parler et montrer des images dans l'appel** (0.87.0), sur la même connexion.
    `bot.call_stream(send_audio=True)` : le son que votre serveur envoie est joué comme la voix de l'assistant.
    `bot.call_stream(send_video=True)` : ses images sont montrées comme la vidéo de l'assistant, en appel vidéo
    sur Technas Chat seulement. `call.stream.send` (`.audio`, `.video`) dit ce que Technas accorde pour chaque
    appel, et `stream.format.send` le redit sur la connexion (`None` pour ce qui n'est pas pris) ; les deux valent
    `False` pour un bot qui ne déclare ni l'un ni l'autre.

    ```python
    bot.call_stream(send_audio=True)                    # votre serveur écoute ET parle
    bot.call_stream(audio=False, send_audio=True)       # votre serveur ne fait que parler : audio=False, en toutes lettres
    ```

    ```python
    async with connect(url, secret) as stream:
        await stream.send_audio(pcm)                    # PCM 16 bits, mono, 16 000 Hz, toute longueur à partir de 20 ms
        await stream.send_video(jpeg)                   # un JPEG entier, 300 000 octets au plus
        await stream.flush()                            # jeter le son envoyé et pas encore joué
    ```

    - **`audio` vaut `True` quand vous ne l'écrivez pas**, avec `send_audio` aussi : le bot écoute alors
      l'appelant, et l'appel s'ouvre sur l'annonce. Un bot dont le serveur ne fait que parler écrit `audio=False`
      en toutes lettres : rien n'est écouté, rien n'est annoncé, et `call.stream` vaut `None` sur un appel où
      rien n'est accordé.
    - `stream.send_audio(pcm)` : 640 octets (20 ms) au moins, un nombre pair d'octets, aussi long que vous voulez.
      Un tampon plus long est découpé pour vous en trames de 20 ms (la dernière porte le reste) et envoyé à la
      cadence d'un appel, avec une seconde d'avance au plus : Technas jette, sans rien dire, ce qui arrive plus
      vite que 1,5 fois la cadence d'un appel avec 3 secondes d'avance. Un seul `send_audio` à la fois.
    - `stream.send_video(jpeg)` : un JPEG entier (il commence par `FF D8`), 300 000 octets au plus, 15 par seconde
      au plus ; Technas le ramène à 640 points. Deux secondes sans image et le visage de l'assistant revient.
    - `stream.flush()` jette le son envoyé et pas encore joué. Il arrête un `send_audio` en cours et emporte le son
      qui attend chez Technas : du son envoyé juste avant un `flush` peut ne jamais être joué.
    - Quand l'appelant coupe la parole, Technas jette le son que vous aviez envoyé et qui n'était pas encore joué,
      et envoie une trame `Interrupted` : votre serveur cesse d'envoyer la suite de sa phrase, sans `flush`.
      `bot.call_stream(send_audio=True, interruptible=False)` (0.89.0) laisse au contraire votre son jouer : la
      trame `Interrupted` arrive quand même, votre serveur décide, et `stream.flush()` le jette toujours.
      `interruptible=False` sans `send_audio=True` est refusé.
    - Ce que Technas ne prendrait pas est refusé sur votre serveur, avant tout envoi, par une `StreamError` :
      `not_granted` (ce flux ne le prend pas pour cet appel), `invalid_frame` (un demi-échantillon, moins de
      20 ms, pas un JPEG, une image trop lourde), `closed`.
    - Ce sur quoi vous ne pouvez pas compter : les toutes premières trames peuvent se perdre (rien n'est gardé
      avant que la voix de l'appel soit là, ni pendant que votre propre connexion revient) ; le son envoyé
      pendant que l'assistant dit autre chose attend la fin de sa phrase, 3 secondes au plus ; le son se tait
      quand l'appelant coupe la parole. Technas n'en dit rien à votre serveur.
    - À essayer sans appel : pour un bot qui déclare `send_audio` ou `send_video`, `technas run . --call-stream`
      prend ce que votre serveur envoie avec les bornes de Technas, n'en joue rien et le compte (`received` :
      secondes de son, images, `flush`, ignorés, envoyés trop vite). Dans un test,
      `replay(send_audio=True, send_video=True)` puis `played.received_audio_frames`, `played.received_images`,
      `played.received_flushes`, `played.received_ignored` et `played.received_dropped`.
  - **Un Python sans certificats** (0.87.0). Sur le Python de python.org sous macOS, `connect` échouait avec
    `unavailable`, comme si Technas était en panne. `pip install "technas[stream]"` installe maintenant `certifi`,
    que `connect` emploie ; quand le certificat ne peut toujours pas être vérifié, la `StreamError` porte le code
    `certificates` et son message dit quoi installer.
- **Le clavier seulement si vous le demandez.** Sans `@bot.on_call_keys`, les touches tapées
  n'arrivent à personne. Avec, une saisie finit sur `#`, après 3 secondes sans touche, ou à 32
  touches. Une touche peut être un code ou un numéro de carte : ne journalisez jamais `entry.keys`
  (journalisez `len(entry.keys)`) ; Technas journalise combien, jamais lesquelles.
- **Une touche, tout de suite.** `bot.keypad(Keypad(max_keys=1))` (`from technas.bot import Keypad,
  KeySound`) : la saisie arrive à `@bot.on_call_keys` dès cette touche, pour un menu ou un quiz.
- **Une touche est confirmée par un son.** Dès qu'une touche est prise, Technas joue un son court,
  avant d'appeler votre code. `Keypad(max_keys=1, sound=KeySound.SOFT)` le choisit : `KeySound.CLICK`
  (par défaut), `KeySound.SOFT`, `KeySound.RISING`, ou `KeySound.NONE` pour aucun son.
- **Pas de jingle si vous le dites.** Un appel commence par un court jingle (2,5 secondes au moins),
  et une musique douce couvre un tour de votre code qui dure. `Say("Bonjour, c'est Dodokpo.").without_sounds()`,
  rendu par `@bot.on_call_start`, retire les deux pour cet appel : il commence par votre phrase,
  environ 1,5 seconde plus tôt. Un tour lent est alors silencieux : dites vous-même une phrase d'attente.
- **Un menu avec des sous-menus, écrit une fois** ([le guide en 10 lignes](https://github.com/Technas-Organization/technas-python/blob/main/docs/un-menu-en-10-lignes.md), [l'exemple](https://github.com/Technas-Organization/technas-python/tree/main/examples/dodokpo_menu)). Vous écrivez l'arbre et ce que fait chaque choix ; le
  même arbre répond aux messages (boutons, ou liste au-delà de 3 choix, sur chaque canal) et aux appels :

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

  En appel : chaque choix annoncé dès la touche, `*` pour réécouter, `0` pour revenir, une touche coupe la
  voix, un au revoir quand personne ne répond. `after_silence=5` : ce choix part tout seul après 5 secondes.
  Votre fonction rend un `str` (suivi du retour au menu), rien (le même menu), un `MenuTree`, un `Reply` ou
  un `Say`. Dans un test, on choisit un bouton par son titre : `tour = bot.test_message("Mes commandes",
  state=tour.state, after=tour)`. Chaque règle est un réglage : `calls=CallSettings(spoken=True, silence=15, readings=3,
  repeat="*", back="0", phrases=MenuPhrases(…))` ; `None` éteint une règle, et dire son choix (`spoken`)
  est éteint tant que vous ne le demandez pas. Textes par langue, choix par personne (`MenuTree("…",
  options=themes)`), vos propres fonctions à côté. `technas menus record . --voice marin --base-url
  https://media.example.com/menus` enregistre les menus une fois, réécoute chaque fichier et écrit
  `menus.json` pour `Recordings.load(…)` : aucune IA dépensée pour les lire.
- **Un menu, en objet.** `MENU = Menu("Bienvenue.", MenuChoice("1", "le test de niveau"),
  MenuChoice("3", "la conversation en direct", words=("conversation",)), repeat="9")`
  (`from technas.bot import Menu, MenuChoice`). `return MENU.say()` lit le menu ; dans
  `@bot.on_call_keys`, `MENU.choice(entry)` est le choix fait. Technas garantit alors chaque étape : la
  lecture s'arrête dès qu'un choix arrive, le choix est annoncé aussitôt (« Choix 3 : la conversation
  en direct. ») pendant que votre code travaille, une phrase d'attente suit s'il travaille encore, et
  une touche hors des choix fait relire le menu sans appeler votre code.
- **La personne peut dire son choix.** Son numéro (« trois », « three », « drei », « tres »), son
  libellé ou un de ses `words` : il arrive à `@bot.on_call_keys` comme la touche, avec `entry.spoken`
  vrai. Tout autre mot dit pendant la lecture est ignoré. Le choix dit utilise la transcription que
  l'appel fait déjà : aucun coût en plus. Phrases prêtes en français, anglais, allemand, espagnol ;
  `phrases=MenuPhrases(…)` les change ; `voice=False` garde les touches seulement.
- **Personas : la personne choisit qui lui parle.** `bot.personas(Persona("camille", "Camille",
  tone="Chaleureuse et patiente.", voice=Voice.CEDAR, pace=0.8, warmth=Warmth.WARM), Persona("max", "Max",
  tone="Direct."), default="camille")` (`from technas.bot import Persona, Warmth`). Technas applique seul
  la persona de chaque personne : son ton s'ajoute après les consignes de l'IA (à l'écrit, en appel, dans
  `Say.live`), sa voix, son débit et sa chaleur font la voix de l'appel. `return bot.persona_question("Qui
  doit te parler ?")` propose un bouton par persona ; `ctx.choose_persona(message.choice)` garde le choix
  dans le profil. En appel : `bot.persona_menu("…").say()` et `bot.persona_for_key(entry.keys)`.
  `ctx.persona` est l'identifiant, `bot.persona_of(ctx)` la `Persona`. La voix se fixe au décroché : un
  choix fait pendant un appel vaut dès l'appel suivant. Aucun appel d'IA en plus : le ton est une
  consigne, facturée avec le reste. `Persona(…, manner="Glacial et courtois. Une pause avant chaque chute.")`
  écrit la manière de parler avec vos mots, à la place de `warmth`. `bot.personas(…, live=True)` : un choix
  fait pendant un appel change la manière de parler tout de suite (la voix et le débit restent).
- **La mémoire du bot, lue pendant que l'appel s'ouvre.** `bot.preload(Preload("memoire", by="eleve"))`
  (`by` : le champ qui porte le numéro de la personne). Dans un gestionnaire d'appel, `ctx.preloaded("memoire")`
  rend les documents de l'appelant, ou None (lisez alors `ctx.db` comme avant) : une requête de moins en appel.
- **Inviter à dire le nom du choix.** `Menu(…, say_labels=True)` lit « Dites « le bilan », ou faites le 2. »
  au lieu de « Pour le bilan, faites le 2. ». Au téléphone, un mot d'une syllabe (« un ») s'entend souvent
  mal ; un nom, rarement. Les touches et les numéros restent acceptés. Mettez dans `words` ce que la
  personne dit vraiment : `MenuChoice("1", "le test à l'oreille", words=("à l'oreille",))`,
  `MenuChoice("3", "les deux", words=("les deux ensemble",))`. `MenuPhrases(say_option="Dis « {label} », ou
  tape {key}.")` écrit l'invitation à votre façon. Avec un `MenuTree` : `CallSettings(spoken=True,
  say_labels=True)`. Éteint par défaut.
- **Une seconde écoute pour un mot court.** `Menu(…, second_listen=True)` : un mot court qui n'est aucun choix
  est transcrit une seconde fois, dans la langue du menu. Une transcription de plus pour ces mots-là seulement.
- Technas termine un appel qui dure trop longtemps, avec la raison `limit`.

**Deux façons de répondre au téléphone.** Le bot ci-dessus répond à chaque tour dans son propre code
(`@bot.on_call_speech`) : c'est `calls=Calls.CODE`, et ce que fait un bot qui n'écrit rien.
Choisissez-le quand l'appel suit un chemin que vous écrivez : un menu, un numéro à lire, un script.
`Bot("accueil", calls=Calls.AI)` laisse notre IA mener l'appel : elle parle avec la personne et
appelle les outils du bot, ceux-là mêmes déclarés avec `@bot.tool`. Les outils se déclarent une seule
fois, pour l'écrit et pour la voix. Choisissez-le quand les personnes posent des questions ouvertes
auxquelles vos outils et vos consignes répondent.

```python
from technas.bot import Bot, Calls

bot = Bot("accueil", calls=Calls.AI, timeout=5, fallback="Un instant, je vous passe quelqu'un.")
bot.instructions("Vouvoie toujours. Les retours se font sous 14 jours.")

@bot.tool
def etat_commande(numero: str) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {"numero": numero, "etat": "en préparation"}

handle = bot.handle
```

Avec `Calls.AI` :

- Le bot a au moins un outil ou `bot.instructions(…)`, les 8 mêmes outils au plus qu'à l'écrit (la
  voix y ajoute notre passage à votre équipe) et pas de `@bot.on_call_speech` : c'est notre IA qui
  répond. `technas check` refuse le premier et le dernier cas. `@bot.on_call_start` (votre
  accueil), `@bot.on_call_keys` (votre code répond aux touches, notre IA dit ce qu'il rend) et
  `@bot.on_call_end` restent facultatifs.
- Un appel se paie en crédits IA du compte, comme l'écrit, sous le même plafond du jour. Quand l'IA
  du compte est éteinte ou ses crédits épuisés, la voix dit le `fallback` du bot et raccroche, et
  votre équipe est prévenue comme pour une panne.
- Vos consignes sont AJOUTÉES à celles de Technas, jamais à leur place, comme à l'écrit.
- `@bot.on_tool_call` garde chaque outil comme à l'écrit ; pendant un appel `call.text` est ce que
  la personne vient de dire.
- Les liens d'un `ToolResult` partent sur WhatsApp pendant l'appel.
- Notre IA passe d'elle-même la personne à votre équipe quand elle ne peut pas aider. 40 appels
  d'outil par appel au plus.
- Sur votre machine un outil se joue comme toujours (`technas run . --tool etat_commande --arg numero=42`,
  `bot.test_tool(…)`). La voix elle-même n'est pas simulée.

Quand le bot échoue pendant un appel, c'est Technas qui décide, jamais l'appelant :

| Ce qui échoue | Ce que reçoit l'appelant |
|---|---|
| `@bot.on_call_start` plante, traîne ou répond mal | L'accueil par défaut de Technas, et l'appel continue |
| `@bot.on_call_speech` ou `@bot.on_call_keys` plante, traîne ou répond mal | La voix dit le `fallback` du bot, et l'appel continue |
| `@bot.on_call_speech` ou `@bot.on_call_keys` échoue deux fois de suite | La voix dit le `fallback` et raccroche ; `@bot.on_call_end` reçoit la raison `error` |
| `@bot.on_call_end` plante ou traîne | Rien n'est envoyé : l'appel est déjà fini |

#### Appels au téléphone

Un bot peut aussi décrocher sur un vrai numéro de téléphone. L'appel arrive dans les quatre mêmes fonctions, et
`call.channel` dit où il a lieu :

```python
@bot.on_call_start
def accueil(call: CallStart, ctx: Context) -> Say:
    if call.channel is Channel.PHONE:              # Channel.WHATSAPP, Channel.TECHNAS_CHAT
        return Say("Bonjour, vous êtes bien chez Awa Couture.")
    return Say("Bonjour !")
```

- `channel` existe sur `CallStart`, `CallTurn`, `CallKeys` et `CallEnd`. Un Technas plus ancien ne le dit pas : `Channel.WHATSAPP`.
- Rien à déclarer : `Bot(channels=[Channel.PHONE])` est refusé, `channels` liste les canaux où l'on ÉCRIT.
- Rien ne peut être écrit à la personne pendant un appel au téléphone : ni texte, ni lien, ni fichier. Dites-le à la
  voix, ou écrivez après l'appel si vous connaissez la personne ailleurs.
- `call.sender` est le numéro de l'appelant, en chiffres, ou `tel-anonyme-…` (suivi d'une empreinte) quand le numéro est masqué.
- Après votre accueil, Technas dit lui-même qu'un assistant automatique parle.
- Les numéros de votre compte : `t.phone.numbers.list().numbers` (chacun a `.number`, `"+33189310788"`, et `.mode`,
  `NumberMode.SHARED` pour un numéro prêté par Technas ou `NumberMode.OWN` pour le vôtre ; `from technas.phone import NumberMode`),
  ou `technas phone` (`--json` pour la réponse brute). Un Technas qui ne sert pas encore les numéros lève `PhoneError`
  (`not_found`).
- C'est Technas qui attribue un numéro à un compte pour l'instant : aucun appel ne permet d'en demander un. Sans numéro,
  la liste est vide.
- Essai : `bot.test_call_start(channel=Channel.PHONE)`, pareil sur `test_call_speech`, `test_call_keys` et
  `test_call_end` ; `call_start_event(channel=Channel.PHONE)` pour `invoke`.

### Répondre tout de suite, revenir plus tard

Certains travaux prennent plus de temps qu'une réponse n'en a (un bilan, une vérification chez un
partenaire). Le bot répond tout de suite et demande à Technas de le rappeler : `ctx.later(after=…,
data=…)` dans une fonction des messages écrits, puis `@bot.on_due`. Votre serveur sait prévenir quand
il a fini ? Préférez `ctx.callback`, plus bas.

```python
from datetime import timedelta
from typing import Optional

from technas.bot import Bot, Context, Due, Message, Reply

bot = Bot("bilan", fallback="Un conseiller vous répond dans un instant.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    job = start_report(message.sender)                       # votre serveur lance le travail et donne son identifiant
    ctx.later(after=timedelta(seconds=30), data={"job": job}, key="bilan")   # rappel dans 30 s, avec ces données
    return Reply.text("Je m'en occupe, je vous écris dès que c'est prêt.")


@bot.on_due
def report_due(due: Due, ctx: Context) -> Optional[Reply]:
    result = read_report(due.data["job"])                    # due.data : ce que ctx.later a donné
    if result is None:                                       # pas prêt : regarder de nouveau plus tard
        ctx.later(after=30, data=due.data, key="bilan")      # la même clé : ctx.cancel("bilan") marche encore
        return None                                          # None : rien n'est envoyé
    if not due.can_reply:                                    # rien ne peut partir maintenant
        ctx.state["report"] = result                         # la mémoire est gardée : le donner au prochain message
        return None
    return Reply.text(f"Votre bilan est prêt : {result}")
```

- **`ctx.later(after, data=None, key=None)`** : `after` est un `timedelta` ou un nombre de secondes, entier, de 5
  secondes à 24 heures. `data` est un dict, une liste, un texte, ou une dataclass à vous, dépliée comme
  dans `ToolResult` : 4 096 octets de JSON au plus. 3 appels par réponse. Il marche dans
  `@bot.on_message`, `@bot.on_media`, `@bot.on_choice`, les tours d'un appel (`@bot.on_call_start`,
  `@bot.on_call_speech`, `@bot.on_call_keys`), `@bot.on_due` et `@bot.on_callback`. Une erreur lève à
  l'appel, jamais au départ de la réponse ; de même `ctx.later` dans un bot sans `@bot.on_due`.
- **Une clé le nomme** : un texte court ou un membre de votre `Enum`, de 1 à 64 signes parmi
  `A-Z a-z 0-9 _ . : -`. Un nouveau rappel sous la même clé REMPLACE celui qui attend pour cette personne.
  `ctx.cancel("bilan")` annule ce qui attend sous cette clé, `ctx.cancel()` tout ce qui attend pour cette
  personne (rappels et retours, ce bot seulement, 20 clés par réponse). Il marche là où marche
  `ctx.later` ; l'annulation est lue d'abord, un `ctx.later` de la même réponse est donc gardé.
- **`@bot.on_due` reçoit un `Due`** : `.data`, `.key`, `.attempt` (1 pour le rappel demandé par un message,
  puis 2, 3…), `.retry`, `.task`, `.can_reply`, `.blocked` (`Blocked.WINDOW_CLOSED`,
  `Blocked.HANDED_OVER` ou `None`), `.reply_window` et `.late` (`timedelta`), `.origin` (le message qui l'a
  lancé : `.quote(due.origin)` montre la réponse dessous), la personne (`.sender`, `.name`, `.country`), et
  `ctx.state` comme pour un message. Il répond comme `@bot.on_message` : textes, fichiers, choix, passage
  de main, ou `None` pour ne rien envoyer. Il peut rappeler `ctx.later`.
- **Si le code échoue, Technas le rejoue 2 fois au plus**, après 30 secondes puis 2 minutes (`due.retry`
  vaut 1 puis 2), et seulement si rien n'est parti : jamais deux fois le même message. Après 3 pannes, le
  rappel est perdu. Écrivez le travail pour qu'on puisse le refaire sans dommage.
- **Une chaîne** (un rappel qui en demande un autre) vit 24 heures et 100 rappels au plus depuis le
  message d'origine. Le délai minimal grandit : 5 secondes jusqu'au 10e, 30 secondes jusqu'au 30e, 60
  secondes ensuite (Technas repousse un délai plus court). Pour abandonner, comptez le temps : gardez
  l'heure de départ dans `data`.
- **Rien ne part quand les 24 heures de WhatsApp sont passées ou que votre équipe a la conversation**
  (`due.can_reply` vaut `False`, `due.blocked` dit lequel). Le bot tourne quand même, et `ctx.state` est
  gardé : gardez-y le résultat et donnez-le au prochain message.
- **Pendant un appel vocal aussi** : voir [Garder la personne en ligne](#garder-la-personne-en-ligne).
  Pas dans un outil, `@bot.on_call_end` ni une reprise sur l'IA.
- 3 rappels attendent en même temps par personne et 20 par compte (réglable par Technas pour votre
  compte). Au-delà, le nouveau est refusé, le
  journal du bot le dit, et les messages de la réponse partent quand même.
- Jamais d'attente avec `time.sleep` : une exécution a 30 secondes au plus.

Essai sans attendre : `turn = bot.test_message("bilan")` donne `turn.later` (ce qui a été demandé), puis
`bot.test_due(turn.later[0].data)` le joue (`attempt=2`, `key="bilan"`, `retry=1`, `can_reply=False`,
`blocked=Blocked.HANDED_OVER`, `state=…`, `now=…`) et rend `.reply`, `.sent`, `.state`, `.later`,
`.cancelled`. Au
terminal : `technas run . --message "bilan"` affiche le rappel demandé et la ligne qui le joue,
`technas run . --due '{"job": "a1"}' [--attempt 2] [--key bilan]` (aussi sur `technas invoke`, où un rappel demandé
pendant un essai n'est pas gardé). Dans `technas chat`, un rappel se joue tout seul après son délai, et
`/due` le joue tout de suite. `technas init --more` montre un long travail, son annulation, et leurs essais.

### Un serveur qui prévient quand il a fini

Certains serveurs savent prévenir quand leur travail est fini (un document écrit par un partenaire, une
vérification de quelques minutes). Le bot leur donne une adresse de retour avec
`ctx.callback(expires=…, data=…)`, répond tout de suite, et `@bot.on_callback` reçoit le résultat.
Choisissez `ctx.later` quand votre serveur ne sait pas prévenir (le bot va voir lui-même),
`ctx.callback` quand il sait.

```python
from datetime import timedelta
from typing import Optional

from technas.bot import Bot, CallbackResult, Context, Message, Reply

bot = Bot("document", fallback="Un conseiller vous répond dans un instant.", network=["api.example.com"])


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    job = ctx.callback(expires=timedelta(hours=1), data={"modele": "attestation"}, key="document")
    order_document(job.url)                                  # dans le corps de votre requête, jamais dans une adresse
    return Reply.text("Je m'en occupe, je vous envoie votre document dès qu'il est prêt.")


@bot.on_callback
def document_ready(result: CallbackResult, ctx: Context) -> Optional[Reply]:
    if result.expired:                                       # personne n'a appelé l'adresse à temps
        return Reply.text("Cela n'a pas abouti. Réessayez plus tard.")
    if not result.can_reply:                                 # rien ne peut partir : le garder pour le prochain message
        ctx.state["document"] = result.body["lien"]
        return None
    return Reply.text(f"Votre document est prêt : {result.body['lien']}")
```

Ce que le serveur de votre partenaire envoie, une fois, avant que l'adresse expire :

```
POST https://bot.technas.fr/fonctions/retours/hUE_…        (job.url)
Content-Type: application/json

{"lien": "https://example.com/d.pdf"}
```

| Technas répond | Quand |
|---|---|
| `202` `{"ok": true}` | pris : `@bot.on_callback` est appelé avec ce corps |
| `400` | le corps n'est pas du JSON : l'adresse attend toujours |
| `401` | une adresse signée (`signed=True`) sans sa bonne signature |
| `403` | l'appel n'est pas arrivé jusqu'à Technas : Cloudflare refuse `urllib` de Python sans `User-Agent` à lui. Envoyez un nom à vous |
| `404` | adresse inconnue, expirée, annulée ou déjà servie (la même réponse dans tous les cas) : ne pas réessayer |
| `413` | le corps pèse plus de 16 Ko |
| `429` | trop d'appels (10 par minute et par adresse) : attendre `Retry-After` |
| `503` | Technas ne peut pas le prendre maintenant : attendre `Retry-After` |

Gardez `job.url` comme un secret : qui le connaît peut déposer un résultat, une seule fois, jusqu'à son
expiration, et seulement au code de ce bot (jamais à la personne).

En option, le corps peut être signé : `ctx.callback(…, signed=True)` donne aussi `job.secret`, et le
serveur de votre partenaire ajoute `X-Technas-Signature: sha256=<hex du HMAC-SHA256 du corps brut, clé
job.secret>`. En Python :

```python
import hashlib, hmac, json, urllib.request

body = json.dumps({"lien": "https://example.com/d.pdf"}).encode()
signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST", headers={
    "Content-Type": "application/json", "X-Technas-Signature": signature,
    "User-Agent": "my-server/1.0"}))
```

En Node :

```js
import { createHmac } from "node:crypto";

const body = JSON.stringify({ lien: "https://example.com/d.pdf" });
const signature = "sha256=" + createHmac("sha256", secret).update(body).digest("hex");
await fetch(url, { method: "POST", body, headers: { "Content-Type": "application/json", "X-Technas-Signature": signature } });
```

`callback_signature(job.secret, body)` (dans `technas.bot`) donne la même valeur, pour vos essais.

- **`ctx.callback(expires=timedelta(hours=1), data=None, key=None, signed=False)`** rend un `Callback` :
  `.url`, `.expires`, `.data`, `.key`, `.signed`, `.secret` (`None` sans signature). `expires` est un `timedelta` ou des secondes entières, de 30
  secondes à 24 heures ; `data` pèse 4 096 octets de JSON au plus, rendu dans `result.data`. 2 appels par
  réponse. Il marche dans `@bot.on_message`, `@bot.on_media`, `@bot.on_choice`, les tours d'un appel,
  `@bot.on_due` et `@bot.on_callback`. Une erreur lève à l'appel ; de même `ctx.callback` dans un bot sans
  `@bot.on_callback`.
- **L'adresse est le secret** : dans un corps, jamais dans une adresse. `repr(job)` et `ctx.log` l'écrivent
  `…/***`, et ne montrent jamais `job.secret`. `key` marche comme pour `ctx.later` : une nouvelle adresse
  sous la même clé remplace l'ancienne (qui rend alors `404`), `ctx.cancel(key)` l'annule.
- **Un seul appel par adresse.** Un second reçoit `404`. Personne n'a appelé avant l'expiration :
  `@bot.on_callback` est appelé une fois avec `result.expired` (`result.body` vaut `None`).
- **`@bot.on_callback` reçoit un `CallbackResult`** : `.body` (le JSON reçu, ou `None`), `.data`,
  `.key`, `.expired`, `.received`, `.expires`, `.attempt`, `.retry`, `.can_reply`, `.blocked`, `.reply_window`, `.origin`,
  la personne, et `ctx.state`. Il répond comme `@bot.on_due`, ou `None` pour ne rien envoyer, et peut
  rappeler `ctx.later`, `ctx.callback` et `ctx.cancel`. Si le code échoue, il est rejoué comme un rappel
  (`result.retry`, le corps reçu est gardé).
- **Rien ne part quand les 24 heures de WhatsApp sont passées ou que votre équipe a la conversation**
  (`result.can_reply` vaut `False`) : `ctx.state` est gardé.
- 3 adresses attendent en même temps par personne et 20 par compte (réglable par Technas pour votre
  compte) ; l'adresse expire dans les 24 heures de sa chaîne. Au-delà, la nouvelle est refusée, le
  journal du bot le dit, et les messages de la réponse partent quand même.

Essai sans serveur : `turn = bot.test_message("document")` donne `turn.callbacks` (sur cette machine,
l'adresse est sur `example.com`), puis `bot.test_callback({"lien": "…"}, data=turn.callbacks[0].data)` joue
l'appel (`expired=True`, `key=…`, `retry=…`, `can_reply=False`, `state=…`) et rend `.reply`, `.sent`, `.state`, `.later`,
`.callbacks`. Au terminal : `technas run . --callback '{"lien": "…"}' --data '{"modele": "attestation"}'`,
ou `--callback --expired` (aussi sur `technas invoke`). Dans `technas chat`, `/callback CORPS_JSON` joue
l'appel et `/callback` seul l'expiration.

### Savoir ce qu'est devenu un message : `.track`, `@bot.on_status`

Meta dit si un message est parti, arrivé, lu ou en échec. Demandez-le sur les réponses qui comptent :
`.track(cle)`, et `@bot.on_status` apprend ce qu'est devenu le DERNIER message de cette réponse.

```python
from technas.bot import Bot, Context, Message, Reply, Status, StatusKind

bot = Bot("quiz", fallback="Un souci, réessayez.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    return Reply.text("Question 1 : combien font 3 × 4 ?").track("q1")


@bot.on_status(StatusKind.READ, StatusKind.FAILED)           # ceux-là seulement : moins d'appels
def heard(status: Status, ctx: Context) -> None:
    if status.read:
        ctx.state["lu_a"] = status.at.timestamp()             # le temps de réflexion part d'ici, quand il vient
    elif status.failed:
        ctx.log("q1 n'est pas arrivée :", status.error_code)


handle = bot.handle
```

- **`read` peut ne jamais venir** : une personne qui a coupé les confirmations de lecture envoie
  `delivered`, jamais `read`. Ne l'attendez jamais, n'en faites jamais une condition : mesurez depuis
  `status.sent_at` quand il manque.
- **`Status`** : `.kind` (`StatusKind.SENT`, `DELIVERED`, `READ`, `FAILED`), `.key`, `.message_id`,
  `.at` (quand Meta l'a vu), `.sent_at`, `.error_code` et `.error_title` (sur `FAILED`), `.read`,
  `.failed`, la personne. Chaque statut vient une fois, dans l'ordre où Meta les envoie (pas
  toujours parti, arrivé, lu).
- **Il ne répond rien** : la fonction rend `None` et ne peut que changer `ctx.state`.
- `.track(cle)` marche sur les réponses de `@bot.on_message`, `@bot.on_due` et `@bot.on_callback` ;
  une clé fait 1 à 64 signes parmi `A-Z a-z 0-9 _ . : -`. Sans `@bot.on_status`, `.track` lève.
  `@bot.on_status` demande `@bot.on_message`. Sans statut nommé, les quatre viennent.
- **`ctx.reply_window_until`** : dans un message, un rappel, un retour ou un statut, jusqu'à quand un
  message libre peut encore partir vers cette personne (un `datetime` avec fuseau, celui du bot),
  `None` une fois fermée. `due.reply_window` dit toujours le temps qui reste.

L'essayer sans réseau : `bot.test_message("…").reply.tracked` est la clé, puis
`bot.test_status(StatusKind.READ, key="q1")` joue un statut (`at=…`, `sent_at=…`, `error_code=…`,
`state=…`) et rend `.state` et `.logs`. Au terminal : `technas run . --status read --key q1`
(aussi sur `technas invoke`).

### Des réglages changés sans redéployer : `Setting`, `ctx.settings`

Une valeur que le propriétaire change depuis le terminal ou la Console, lue par le code à chaque
événement : ni nouvelle version, ni déploiement.

```python
from technas.bot import Bot, Context, Message, Reply, Setting

bot = Bot("anglais", settings=[
    Setting("images", choices=["noir_et_blanc", "couleur"], default="noir_et_blanc",
            description="Les images du test"),
    Setting("questions", default=20),                     # un nombre : son type est celui du défaut
])


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    couleur = ctx.settings["images"] == "couleur"         # toujours la valeur posée, sinon le défaut
    nombre = ctx.settings.get("questions", 20)
    style = ctx.settings.get("images", "noir_et_blanc")     # .get aussi, avec sa valeur de repli
    return Reply.text(f"{nombre} questions, images {'en couleur' if couleur else 'en noir et blanc'}.")


handle = bot.handle
```

```bash
technas settings list anglais                 # chaque réglage : type, choix, défaut, valeur actuelle
technas settings set anglais images couleur   # l'événement suivant la porte
technas settings unset anglais images         # retour au défaut
```

- **Déclaré, puis posé** : `Setting(nom, default=…, choices=[…], description=…)`. Le type est celui
  du défaut (un texte, un nombre, `True`/`False`) ; `choices` liste les valeurs permises. Technas
  vérifie chaque valeur contre la version en service : un réglage inconnu ou une valeur hors liste est
  refusé (`invalid_function`) et rien ne change. Une valeur qu'une nouvelle version ne permet plus rend
  le défaut.
- **Chaque événement les porte** : messages, choix, fichiers, outils, appels, reprises de l'IA,
  rappels, retours, accusés. `ctx.settings` se lit seulement ; `ctx.settings["x"]` pour un `x` non
  déclaré lève une `KeyError` qui nomme les réglages déclarés.
- **Ce n'est pas un secret** : un réglage se voit dans la Console et dans `technas settings list`.
  Une clé va dans `technas secrets set`.
- Depuis le code : `t.functions.settings.list(nom)`, `.set(nom, "images", "couleur")`,
  `.unset(nom, "images")`, `.put(nom, {"images": "couleur", "questions": None})` (`None` : le défaut),
  qui rendent des `FunctionSetting` (`name`, `type`, `choices`, `default`, `value`, `is_set`). Dans la
  Console : une ligne par réglage de chaque bot hébergé.
- 20 réglages par bot, 20 choix chacun, un texte de 500 signes au plus.

Essai sans réseau : `bot.test_message("…", settings={"images": "couleur"})` (chaque `bot.test_…`
prend `settings=` ; un réglage inconnu ou une valeur hors liste lève `SettingError`). En commande :
`technas run . --message "…" --setting images=couleur` (aussi sur `technas chat`).

### Ce que le bot garde d'une personne : `ctx.profile`

`ctx.state` est la mémoire d'une conversation, oubliée un jour après le dernier message. `ctx.profile` est
ce qui doit rester : le niveau d'un élève, sa langue, son choix de rappel. Un dict par personne et par bot,
sans date de fin, que le code change sur place.

```python
@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    langue = ctx.profile.get("langue", "fr")              # ce que le bot a gardé de CETTE personne
    if message.text == "B1":
        ctx.profile["niveau"] = "B1"                      # gardé dès que le handler rend sa réponse
    if message.text == "oublie-moi":
        ctx.profile.clear()                               # effacé
    return Reply.text(f"Niveau {ctx.profile.get('niveau', 'à tester')}, en {langue}.")
```

- **Gardé seulement s'il a changé**, à la fin du handler. 4 096 octets de JSON au plus : au-delà,
  `ProfileError` dit la taille et la limite. Chaque événement qui a une personne le porte (messages, choix,
  fichiers, outils, appels, reprises de l'IA, rappels, retours, accusés) ; une requête web n'en a pas.
- **Pas pour des données sensibles** : ni santé, ni mot de passe, ni numéro de carte. Un niveau, une
  langue, un choix ; le reste dans votre propre base.
- **Ce que la personne peut demander** : ce que vous gardez d'elle, et l'oubli. Par numéro, jamais une
  liste de tout le monde :

```bash
technas profile get anglais +22890000000      # ce que ce bot garde de cette personne
technas profile delete anglais +22890000000   # l'oublier dans ce bot
technas profile export +22890000000           # ce que CHAQUE bot de l'app garde d'elle
technas profile erase +22890000000            # l'oublier partout
```

- Depuis le code : `t.functions.profiles.get(nom, numero)`, `.delete(nom, numero)`, `.export(numero)`
  (`{bot: profil}`), `.erase(numero)` (les bots qui gardaient quelque chose). Dans la Console : la même
  recherche par numéro. Le profil part aussi avec le bot (`technas remove`).

Essai sans réseau : `turn = bot.test_message("B1", profile={"langue": "en"})`, puis `turn.profile` (chaque
`bot.test_…` prend `profile=` et son résultat porte `.profile`). En commande : `technas run . --message "B1"
--profile '{"langue": "en"}'` ; le profil est gardé dans `.technas/profile.json` pour le run suivant
(`--profile '{}'` repart de zéro).

### Les documents d'un bot : `ctx.db`

`ctx.profile` garde quelques valeurs courtes par personne. Pour une liste qui grandit (chaque test d'un élève,
chaque réponse, chaque commande), le bot garde des documents dans sa propre base, tenue par Technas :

```python
from technas.bot import Bot, Context, Message, Reply
from technas.db import Desc, Gte, Push, Set, Where

@bot.on_message
def repondre(message: Message, ctx: Context) -> Reply:
    seances = ctx.db.collection("seances")
    seances.insert({"eleve": message.sender, "type": "test", "note": 15}, ttl_days=7)   # partie après 7 jours
    les_miennes = seances.find(Where(eleve=message.sender), sort=Desc("created_at"), limit=20)
    reussies = seances.count(Where(eleve=message.sender, note=Gte(10)))
    seances.update(Where(id=les_miennes[0].id), Set(revue=True), Push(notes="revu"))
    return Reply.text(f"{len(les_miennes)} séances, {reussies} réussies.")
```

- **Des objets, pas des opérateurs** : `Where(champ=valeur)`, `Gt`, `Gte`, `Lt`, `Lte`, `Ne`, `In`, `NotIn`,
  `Exists`, `Or(…)` ; `niveau__nom="B1"` désigne un champ dans un champ ; `Where(id=doc.id)` un document ;
  `sort=Asc(…)` ou `Desc(…)` (`"created_at"` : l'ordre où ils ont été gardés) ; `limit` (100 au plus), `skip` ;
  `Set`, `Unset`, `Inc`, `Push`. `find`, `first`, `get`, `count`, `update`, `delete` (`Where()` : tous), `drop` ;
  `ctx.db.collections()`.
- **Synchrone** : chaque appel est un aller-retour rapide vers Technas, sans `await`.
- **Un document** est un dict ou une dataclass à vous (`doc.to(Seance)` la rend), 32 Ko de JSON au plus ;
  `id` est la seule clé interdite. `ttl_days` lui donne une durée de vie ; sans, il reste jusqu'à son effacement.
- **Bornes** : 20 collections par bot, 10 000 documents par collection, et le quota du compte (octets gardés et
  opérations du jour). Une faute lève `QueryError` avant tout appel ; `DocumentTooLarge`, `LimitReached`,
  `QuotaExceeded`, `DatabaseUnavailable` disent ce qui s'est passé.
- **Cloisonnée** : le bot ne voit jamais l'adresse ni le mot de passe de la base, et aucun autre bot ne lit ses
  documents. Chaque document écrit pendant le tour d'une personne lui est rattaché : `ctx.db.forget_person()`
  efface tout ce qu'elle a laissé dans le bot, en un appel. Retirer le bot retire ses documents.

`technas run` et `technas chat` donnent au bot une base sur cette machine, gardée d'un essai à l'autre dans
`.technas/` (`rm .technas/db.*` repart de zéro). Dans vos tests : tous les `bot.test_…` partagent `bot.test_db`, une base en mémoire aux mêmes règles
(`bot.test_db.collection("seances").count()`, `bot.test_db.clear()`, `bot.test_db.now` avance son horloge). Un bot
déployé avant 0.20.0 se redéploie pour se servir de `ctx.db`.


### La fiche du bot : `technas.listing` (0.47.0)

Ce qu'un magasin de bots montre du vôtre, déclaré en objets.
`from technas.listing import Listing, Texts, Price, PriceUnit, Category, Publisher`, puis
`bot.listing(Listing(slug="mon-bot", name="Mon bot", icon="https://example.com/icone.png", tagline=Texts(fr=…, en=…, pt=…, es=…, de=…, it=…), description=Texts(…), category=Category.EDUCATION, prices=[Price(500, "XOF", per=PriceUnit.MONTH, countries=[Country.TG])], countries=[Country.TG], publisher=Publisher("Ma société", website="https://example.com")))`.
`slug` est le nom public du bot dans son adresse, unique chez Technas. `tagline` (10 à 80 signes) et
`description` (40 à 1 500) prennent les six langues (`Texts.same("Pack")` écrit le même mot partout). `icon` et
`screenshots` (8 au plus) sont des images en https. Aucun prix : le bot est gratuit. Une erreur lève
`ListingError` dès la construction, avec `error.field` et quoi écrire. `technas deploy` l'envoie ; `technas list`
montre le lien `wa.me` du bot et le QR code du lien (`qr_text` dessine `listing.qr`). Sans redéployer :
`t.functions.listing.get(name)` (un `ListingState`), `.put(name, listing)`, `.remove(name)` ; chaque `Function`
de `t.functions.list()` porte un `ListingSummary`. Un déploiement ne remplace la fiche gardée par Technas que si
celle du code a changé : une retouche faite dans la Console tient. Une fiche naît en brouillon
(`ListingStatus.DRAFT`) et rien dans le SDK ne la publie : le statut ne se déclare jamais, et le magasin n'est
pas encore ouvert au public. En français : `bot.fiche(Fiche(…))`, `Textes`, `Prix`, `Unite`, `Categorie`, `Editeur`.

### Un cache et une base SQL : `ctx.db.cache`, `ctx.db.sql` (0.42.0)

```python
if ctx.db.cache.incr(f"minute:{message.sender}", ttl=60) > 5:     # 5 messages par minute
    return Reply.text("Un instant, s'il te plaît.")

sql = ctx.db.sql
sql.execute("create table if not exists commandes (client text, total int)")
sql.execute("insert into commandes (client, total) values (:client, :total)", client=message.sender, total=12)
top = sql.query("select client, sum(total) as t from commandes group by client order by t desc", limit=10)
```

- `ctx.db.cache` (`Cache`) : `get`, `set(…, ttl=, only_if_absent=)`, `delete`, `incr`, `lock`, `unlock`, `ttl`. Tout
  expire (un jour par défaut, 30 au plus) ; 64 Ko par valeur, 10 000 clés vivantes par bot.
- `ctx.db.sql` (`Sql`) : PostgreSQL, un schéma et un rôle par bot, que personne d'autre ne lit. `query` rend des
  `Rows`, `execute` le nombre de lignes changées, `transaction()` tout ou rien, `tables()`. Valeurs en paramètres
  (`:nom`), une instruction par appel, 2 s et 1 000 lignes au plus, 50 tables ; place et requêtes du jour comptées
  sur le compte, visibles dans la Console. Ouvert compte par compte.
- Essais : `bot.test_db.cache` et `bot.test_db.sql` (SQLite en mémoire).

### La conversation : `ctx.history` (0.81.0)

```python
from technas.db import Author, Entry

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    avant = ctx.history.read(limit=20)                     # des Entry, la plus ancienne d'abord
    texte = mon_modele(avant, message.text)
    ctx.history.add(Entry.user(message.text), Entry.assistant(texte))
    return Reply.text(texte)
```

- `ctx.history` (`History`) garde ce que la personne et le bot se sont dit, pour CETTE personne et CE bot : un autre
  bot ne le lit pas, et le bot ne lit pas la conversation d'une autre personne. Pour un bot qui parle à son propre
  modèle, ou qui a besoin de ce qui s'est dit avant (`ctx.history.last(Author.ASSISTANT)`, `if not ctx.history:` pour
  une personne qu'il n'a jamais vue).
- `read(limit=)`, `last(author)`, `add(*entries, keep=, ttl=)` (un seul appel : deux messages arrivés ensemble ne
  perdent rien), `replace(entries)` (un résumé à la place d'un long échange), `clear()`. Une `Entry` a `author`
  (`Author.USER`, `Author.ASSISTANT`), `text` et `at`.
- Une fenêtre glissante, pas une archive : les 50 dernières entrées restent (`keep` : 200 au plus), 7 jours après la
  dernière écriture (`ttl` : 30 jours au plus). Une entrée fait 16 000 signes au plus, un appel 50 entrées au plus :
  au-delà l'appel est refusé (`DocumentTooLarge`, `QueryError`), rien n'est coupé. Un tour que personne n'a écrit
  (`@bot.on_schedule`) n'en a pas : `NoConversation`.
- Le cache gagne ce qui va avec : `with ctx.db.cache.acquire("rapport", ttl=15) as lock:` rend un `Lock` que seul son
  propriétaire rend (`lock.acquired`, `lock.release()`, `lock.keep()`), `incr(cle, ttl=60, renew=True)` fait repartir
  la durée d'un compteur à chaque appel, `ctx.db.cache.scoped(f"personne:{message.sender}:")` range chaque clé sous
  un préfixe.
- Essais : `bot.test_db.history_of("22890000000").read()`. Un bot déployé avant 0.81.0 se redéploie pour s'en servir.

### Un graphe : `ctx.db.graph` (0.43.0)

Un graphe par bot, dans la même base PostgreSQL que `ctx.db.sql` et sous le rôle du bot, ouvert avec elle.

```python
g = ctx.db.graph
g.merge_node("Eleve", ctx.user.id, niveau="B1")
g.merge_edge(("Eleve", ctx.user.id), "A_REVISE", ("Mot", "breakfast"), inc={"fois": 1})
amis = g.neighbors(("Eleve", ctx.user.id), "CONNAIT", depth=2)         # Node : .key, .props, .depth
route = g.shortest_path(("Lieu", "Lomé"), ("Lieu", "Kara"), "ROUTE")    # Path de Node, .edges
```

Pas de langage de requête : profondeur 6, 1 000 nœuds rendus, 100 000 nœuds et 500 000 liens par bot. En essai,
`bot.test_db.graph` tourne en mémoire avec les mêmes bornes.

### Un fichier que le bot fabrique : `ctx.media.put`

Un bot n'envoie un fichier que par une adresse `https://`, et un audio synthétisé n'est que des octets.
`ctx.media.put` garde le fichier quelques jours et rend son lien :

```python
from technas import Speech
from technas.bot import Bot, Context, Message, Reply
from technas.files import FileType

bot = Bot("ecoute")

@bot.on_message
def repondre(message: Message, ctx: Context) -> Reply:
    audio = Speech().synthesize("Écoute bien : le passé composé.")
    lien = ctx.media.put(audio.audio, content_type=FileType.MP3, ttl_days=3)
    ctx.log("gardé", lien.size, "octets pour", lien.credits_charged, "crédits")    # jamais le lien lui-même
    return Reply.audio(lien)

handle = bot.handle
```

- Le lien **est** l'adresse (un `str`) : il se donne à `Reply.audio(…)`, `Reply.image(…)`, `Say(…).audio(…)`.
  Il dit aussi `lien.expires_at`, `lien.size`, `lien.content_type` et `lien.credits_charged`.
- **Borné** : 5 Mo par fichier ; `FileType.MP3`, `OGG`, `PNG` ou `JPEG`, vérifié sur le contenu lui-même ;
  1 à 7 jours (3 par défaut), après quoi le fichier et son lien disparaissent ; un quota de fichiers par bot et
  par jour.
- **Payé** en crédits d'IA du compte, comme `llm` et la voix. Sans crédits : `NoCreditsForFile`, et rien n'est
  gardé.
- Erreurs : `FileTooLarge`, `UnsupportedFileType`, `FileQuotaExceeded`, `NoCreditsForFile`, `FilesUnavailable`,
  `FilesNotAvailable`. Chaque appel est synchrone : pas de `await`.
- Le lien ouvre le fichier sans clé : ne l'écrivez jamais dans un journal.

Dans vos essais rien ne sort de la machine : `bot.test_files.stored` liste ce que les tours ont gardé, et
`bot.test_files.data_of(lien)` rend les octets. Un bot déployé avant 0.24.0 se redéploie pour se servir de
`ctx.media`.

### Garder la personne en ligne

Une vérification prend quelques secondes chez votre serveur, et la personne est au téléphone. Demandez
`ctx.later` (ou `ctx.callback`) dans `@bot.on_call_start`, `@bot.on_call_speech` ou `@bot.on_call_keys`,
et dites que vous regardez : la personne attend en ligne, et la voix dit le résultat.

```python
from technas.bot import CallKeys, Context, Due, Reply, Say


@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:
    ctx.later(after=5, data={"commande": entry.digits})     # rappel dans 5 s
    return Say("Je regarde votre commande, restez en ligne.")  # la voix le dit : rien d'autre ne le dira


@bot.on_due
def order_checked(due: Due, ctx: Context) -> Reply:
    state = read_order(due.data["commande"])
    # La même Reply pour les deux cas. Encore en ligne (due.on_call) : la voix dit le texte, et le lien
    # part par message. L'appel est fini : les deux sont écrits.
    return (Reply.text(f"Votre commande {due.data['commande']} est {state}. Je vous envoie le suivi par message.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{due.data['commande']}"))
```

La règle exacte :

- **L'appel est encore ouvert** à l'échéance : `due.on_call` vaut `True` (`due.channel is Channel.CALL`,
  `due.call_id` est l'`id` de l'appel). La voix DIT les textes de ce que vous rendez (600 signes au
  plus, en une phrase) ; ses liens, fichiers et choix partent par message, si les 24 heures de WhatsApp
  sont ouvertes. Un passage de main à la fin (`Reply.handoff(…)`, `Say(…).handoff()`) finit l'appel et
  prévient votre équipe ; `Say(…).hangup()` raccroche après la phrase. Un `Say` marche aussi, avec ses
  `.text(…)`, `.link(…)` et fichiers.
- **L'appel est fini, ou la voix ne peut pas le dire** : la même réponse part par écrit sur WhatsApp, si
  les 24 heures sont ouvertes (c'est le dernier message de la personne qui les ouvre, pas l'appel) ;
  sinon rien ne part, et `ctx.state` est gardé. `due.on_call` vaut alors `False` : un `Say` est refusé,
  rendez une `Reply`.
- **Votre code est appelé UNE fois**, où que parte la réponse (sauf panne : il est alors rejoué, voir plus haut).
- **Rien ne dit à la personne d'attendre** : dites-le vous-même dans le tour qui demande le rappel
  (`Say("Je regarde, restez en ligne.")`), et gardez un délai court (quelques secondes).
- `@bot.on_callback` suit la même règle (`result.on_call`).

Pour l'essayer : `bot.test_due({"commande": "42"}, channel=Channel.CALL)` rend `.say` (ce que dit la voix)
et `.reply` (ce qui part par message) ; `bot.test_call_keys("42")` rend `.later`. Au terminal :
`technas run . --due '{"commande": "42"}' --channel call` (sur cette machine seulement : un essai chez
Technas part toujours par écrit).

### Points de reprise sur notre IA

Dans une étape de parcours faite avec `ai_with_functions(bot)`, c'est l'IA de Technas qui répond.
Votre bot reprend la main à quatre moments, et ajoute ses propres consignes :

```python
from typing import Optional

from technas.bot import AiReply, Bot, Context, Decision, Message, Reply, ToolCall

bot = Bot("garde", fallback="Un conseiller vous répond dans un instant.")
bot.instructions("Vouvoie toujours. Ne parle jamais de la concurrence.")   # AJOUTÉES aux règles de Technas

@bot.before_reply
def before(message: Message, ctx: Context) -> Optional[Reply]:            # avant que l'IA réponde
    if message.text.strip().lower() == "horaires":
        return Reply.text("Ouvert de 8 h à 18 h.")                         # l'IA n'est pas appelée
    return None

@bot.on_tool_call
def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:            # avant chaque outil que l'IA appelle
    if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
        return call.deny("Un remboursement de plus de 100 est fait par une personne.")
    return call.allow()                       # ou call.replace(montant=50) : les autres arguments restent ; None permet

@bot.after_reply
def sign(reply: AiReply, ctx: Context) -> Optional[str]:                  # avant l'envoi ; None : inchangée
    return reply.text + "\n\nBoutique Awa"

@bot.on_unknown
def unknown(message: Message, ctx: Context) -> Optional[Reply]:           # l'IA ne répond pas ; None : notre renvoi
    return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit.")

handle = bot.handle
```

| Fonction | Reçoit | Si elle rend `None` | Si elle rend quelque chose |
|---|---|---|---|
| `@bot.before_reply` | `Message` | L'IA répond | Un `Reply` ou un `str` : le bot répond, l'IA n'est pas appelée, aucun crédit IA n'est dépensé |
| `@bot.on_tool_call` | `ToolCall` : `.tool`, `.arguments` (en lecture), `.text` (la question) | L'outil est appelé | `call.allow()` ; `call.deny("pourquoi")` : l'outil n'est pas appelé et l'IA lit la raison (300 signes au plus) ; `call.replace(montant=50)` ou `call.replace({"montant": 50})` : les deux se posent par-dessus les arguments choisis par l'IA, l'outil est donc appelé avec cet argument changé et tous les autres tels que l'IA les a écrits |
| `@bot.after_reply` | `AiReply` : `.text` (la réponse), `.question`, `.tools` (les outils appelés) | La réponse part telle quelle | Un `Reply` ou un `str` part à sa place |
| `@bot.on_unknown` | `Message`, avec `.reason` : `unknown`, `unavailable`, `no_credits` ou `off` | Le renvoi à l'équipe de Technas part | Un `Reply` ou un `str` : le bot prend la suite |

- Ce que rendent ces fonctions : 1 à 5 textes, liens et un passage de main. Pas de choix.
- `call.tool` est le nom de votre outil sans préfixe (`etat_commande`), ou le nom complet d'un outil
  d'un connecteur de Technas (`agenda__creer`).
- Le bot qui reprend la main est le **premier** nommé dans `ai_with_functions(…)` qui déclare une
  de ces fonctions. Il peut n'avoir aucun outil.
- Chaque reprise est une exécution de votre bot : elle compte dans les appels de votre compte (60
  par minute, 2 000 par jour). Aucune reprise ne dépense de crédit IA par elle-même.

`bot.instructions("…")` (une fois, 1 à 2 000 signes) **ajoute** vos consignes après les règles de
Technas, comme consignes de votre entreprise. Elles ne les remplacent jamais, et ces règles ne se
lisent pas et ne se changent pas. Les vôtres sont gardées aussi secrètes que les nôtres : une
réponse qui en reprend sept mots de suite est retenue, et l'API dit seulement si un bot a des
consignes (`Function.instructions`), jamais leur texte.

Essayez les quatre reprises sans appeler de modèle :

```python
from bot import bot
from technas.bot import UnknownReason

assert bot.test_before_reply("horaires").reply.texts == ("Ouvert de 8 h à 18 h.",)
assert bot.test_before_reply("Où est ma commande ?").passed                          # l'IA répond
decision = bot.test_tool_call("rembourser", montant=150).decision                    # l'outil n'est pas lancé
assert decision.denied and decision.reason.startswith("Un remboursement")
assert bot.test_after_reply("Elle part demain.", question="Où est ma commande ?").reply.texts[0].endswith("Boutique Awa")
assert bot.test_unknown("Vous livrez sur Mars ?", reason=UnknownReason.UNKNOWN).reply.hands_off
```

Quand une reprise échoue, c'est Technas qui décide :

| Ce qui échoue | Ce qui se passe |
|---|---|
| `@bot.before_reply` plante ou traîne | L'IA répond |
| `@bot.on_tool_call` plante ou traîne | L'outil n'est **pas** appelé, et l'IA apprend que le service ne répond pas : une garde qui tombe ne laisse pas passer ce qu'elle devait arrêter |
| `@bot.after_reply` plante ou traîne | La réponse de l'IA part telle quelle |
| `@bot.on_unknown` plante ou traîne | Le renvoi à l'équipe de Technas part |

### Limites

- L'archive : 10 Mo zippée, 50 Mo dépliée et 5 000 fichiers au plus, paquets compris, vérifiés
  avant tout envoi. Laissés de côté : `.git`, `__pycache__`, `.venv`, `venv`, `.technas`,
  `.pytest_cache`, `.env*`, `*.pyc`, `.DS_Store` et les liens. `node_modules` est **inclus**.
- 5 bots par compte, 10 versions gardées par bot, 20 secrets de 4 Ko chacun.
- Une exécution : 1 à 30 secondes (`timeout`, 3 par défaut), 6 au plus pour un bot qui a des
  outils, des fonctions d'appel ou des points de reprise ; 128 Mo ; une réponse de 64 Ko au plus.
- Une réponse : 5 actions au plus ; un texte de 3 500 signes ; 2 liens (`https://`, un bouton de 20
  signes) ; 3 fichiers (une adresse `https://` de 2 000 signes, une légende de 1 000) ; une citation ;
  1 à 10 choix (un titre de 20 signes), qui terminent la réponse : jusqu'à 3, des boutons ; au-delà,
  une liste WhatsApp (une ligne tient 24 unités UTF-16, un émoji compte 2) ; le choix revient pareil.
  Un choix peut porter une description, `Choice("solde", "Mon solde", "Messages et date de fin")` (72 unités) : seule
  une liste la montre, les choix partent donc en liste même à 3 ou moins. `list_button="Voir les raccourcis"`
  (20 unités) nomme le bouton qui ouvre la liste.
- Un fichier reçu : 16 Mo au plus, gardé 24 heures, lu par un lien qui vit 15 minutes ; seulement
  pour un bot qui a `@bot.on_media` ou `Bot(…, media=True)`.
- `ctx.state` : 4 096 octets de JSON, gardés un jour après le dernier message.
- Outils : 8 par bot, une description de 10 à 600 signes.
- Un appel : un accueil de 3 à 400 signes ; 1 à 600 signes dits par tour de parole ; 3 messages
  WhatsApp (textes, liens et fichiers) par tour et après l'appel ; un seul bot par compte. Une
  saisie au clavier : 32 touches, finie par `#` ou 3 secondes sans touche. Avec `calls=Calls.AI` :
  les 8 mêmes outils qu'à l'écrit, 40 appels d'outil par appel (une saisie au clavier compte pour un).
- Un point de reprise : 1 à 5 textes, liens, fichiers et un passage de main, pas de choix ; une raison de
  refus de 300 signes ; des consignes de 1 à 2 000 signes, une fois par bot.
- Depuis le code : texte, lien, fichiers par leur adresse `https://`, choix et passage de main. Un
  fichier que le bot fabriquerait lui-même (des octets) ne s'envoie pas encore ; le paiement reste
  dans le parcours.
- Le réseau sortant est ouvert (*outbound network is open*) : nommez chaque hôte que le code
  appelle dans `Bot(network=["api.example.com"])`.

### Depuis le terminal, depuis le code, depuis un agent

| Commande | Ce qu'elle fait |
|---|---|
| `technas guide` | Tout le guide, sans réseau. `--json` pour un programme |
| `technas init [dossier] [--runtime python\|node] [--more\|--menu]` | Crée `technas.json` et un bot de départ. Ne remplace jamais un fichier. `--name` fixe le nom (par défaut : celui du dossier). `--menu` : un menu avec un sous-menu, un numéro gardé dans `ctx.db`, et ses essais, le départ le plus court. `--more` : le modèle complet, commenté, avec ses tests et un second fichier ; `technas init --more` seul crée `mon_bot_exhaustif`. `technas init` seul, dans un terminal, demande le nom, le langage et le modèle |
| `technas run [dossier] --message "42"` | Joue le bot sur votre machine : ni clé, ni déploiement. Aussi `--choice oui`, `--state '{…}'`, `--tool etat_commande --arg numero=42`, `--secret CLE_API=test`. Un fichier qu'une personne envoie : `--media ./photo.jpg` (`--message` porte alors sa légende) ; un message auquel elle répond : `--reply-to ID` ; une position : `--location 6.13,1.22`. Un appel : `--call-start`, `--call-speech "…"`, `--call-keys 1234 [--keys-end timeout]` (les touches tapées, sans le `#` final), `--call-end [--reason silence]`. Un point de reprise : `--before-reply "…"`, `--tool-call rembourser --arg montant=150`, `--after-reply "réponse" [--message "question"]`, `--unknown "…" [--reason no_credits]`. Aucun appel n'est passé, aucun modèle n'est appelé. La mémoire de la conversation est gardée entre deux lancements dans `.technas/state.json`. `--raw` : la réponse du code seule, en JSON |
| `technas chat [dossier]` | Converse avec le bot sur votre machine, dans un terminal : vous écrivez, vous choisissez un bouton aux flèches, la mémoire et le journal paraissent dans la marge, jusqu'à Ctrl-C. `/media ./photo.jpg légende` envoie un fichier, `/reset` oublie la conversation. Après un passage de main le bot se tait, comme en production : `/handback` lui rend la conversation. Hors terminal : une erreur qui renvoie à `run` |
| `technas check [dossier]` | Tout ce que `deploy` vérifie (le bot se charge, manifeste, limites, paquets, archive), et rien n'est envoyé |
| `technas deploy [dossier]` | Vérifie, installe les paquets, met une nouvelle version en service. `--no-cache`, `--no-key`, `--note "…"` (ce que cette version change), `--track internal` ou `external` (cette version pour les personnes d'un test seulement) |
| `technas list` | Vos bots ; sous un bot qui a une fiche : sa fiche, son lien `wa.me` et le QR code du lien |
| `technas versions <nom>` | Les versions gardées, et celle en service |
| `technas tracks <nom> [--add NUMERO]` | Les tests d'un bot et sa production : versions, testeurs, lien à partager, avis des testeurs |
| `technas promote <nom> --from internal\|external [--to production]` | Fait monter une version testée, sans nouveau déploiement. Par défaut : d'un cran |
| `technas rollback <nom> [version]` | Retour à la version précédente, ou à celle que vous nommez |
| `technas secrets set <nom> <CLE>` | Pose un secret. La valeur est lue sur l'entrée standard, ou demandée sans écho dans un terminal. **Jamais en argument** |
| `technas secrets unset <nom> <CLE>` / `technas secrets list <nom>` | Retire un secret / liste les noms (les valeurs ne reviennent jamais) |
| `technas settings set <nom> <réglage> <valeur>` | Change un réglage du bot (`ctx.settings`) sans redéployer : l'événement suivant le porte |
| `technas settings unset <nom> <réglage>` / `technas settings list <nom>` | Retour au défaut / chaque réglage avec son type, ses choix, son défaut et sa valeur actuelle |
| `technas channels connect <nom> <instagram\|messenger\|whatsapp> --return-url URL [--expires-in N] [--reference ID] [--quiet-after-team-reply MINUTES]` | Un lien qui connecte un compte Instagram, une page Facebook ou un numéro WhatsApp au bot : son propriétaire l'ouvre. Écrit le lien, sa durée, et ce que la page de retour reçoit |
| `technas channels disconnect <nom> <canal> <compte>` | Le bot ne répond plus rien sur ce compte |
| `technas channels list <nom>` | Les comptes connectés : canal, nom, ouvert ou non, minutes de silence après une réponse de l'équipe |
| `technas logs <nom> [-n 20] [--follow]` | Les dernières exécutions : issue, durée, ce que `ctx.log` a écrit. `--follow` relève toutes les 2 secondes et écrit les nouvelles exécutions, jusqu'à Ctrl-C |
| `technas invoke <nom> --message "42"` | Lance une fois la version en service. Aussi `--choice`, `--state`, `--tool … --arg cle=valeur`, `--raw`, `--media https://…` (une adresse que le bot hébergé lit), `--reply-to`, `--location`, les options d'appel et de reprise de `run` (`--call-start`, `--call-speech`, `--call-keys`, `--call-end`, `--before-reply`, `--tool-call`, `--after-reply`, `--unknown`), ou l'événement en JSON. N'envoie rien à personne |
| `technas handoffs` | Qui le bot a remis à votre équipe, le plus récent d'abord : le numéro, quand, par qui (`bot`, `AI`, `call`, `failure`), ce que la personne a écrit, et si le bot se tait encore pour elle. `--json` : la réponse de l'API |
| `technas phone` | Les numéros de téléphone où votre bot décroche, un par ligne : le numéro, puis `shared` (prêté par Technas) ou `own` (le vôtre). `--json` pour la réponse brute |
| `technas handback <numéro>` / `technas handback --all` | Rend une conversation au bot : il répond de nouveau à cette personne, tout de suite (`--all` : toutes celles qui sont avec votre équipe) |
| `technas remove <nom>` | Supprime le bot, ses versions et ses secrets |
| `technas upgrade [--check]` | Installe la dernière version de `technas` avec le Python qui lance la commande. `--check` dit seulement s'il y en a une |
| `technas mcp` | Les mêmes commandes pour un agent de code, en serveur MCP sur l'entrée et la sortie standard |

Dans un terminal la commande dessine : des couleurs, chaque étape de `check` et de `deploy` en
direct, une conversation pour `run` et `invoke` (la personne, chaque message du bot,
`[Bouton] https://…` pour un lien, `[ Oui ]  [ Non ]` pour des choix, `[image photo.jpg · 120.4 KB]` pour un fichier reçu,
`[image] https://…` pour un fichier envoyé, `replying to <id>` sous un message qui en cite un autre, la mémoire gardée, puis
`ok · v3 · 41 ms` et le journal). Les couleurs sont coupées par `--json` (toujours : sa sortie est
de la donnée, la même dans un terminal et ailleurs), `TECHNAS_PLAIN=1` (plus rien ne bouge non plus,
pas de phrase de fin), `--no-color`, `NO_COLOR`, `TERM=dumb`, `CI`, et quand la sortie n'est pas un
terminal ; `FORCE_COLOR=1` les force. Hors terminal rien n'est demandé et rien ne bouge, et le
serveur MCP n'écrit jamais un caractère de contrôle.

Un appel vocal et les points de reprise sur l'IA se dessinent de la même façon, avec devant chaque
ligne celui qui parle (la sortie de la commande est en anglais) :

```text
$ technas run suivi_commande --call-speech "Où est ma commande 42 ?"
Caller › Où est ma commande 42 ?
Bot (voice) › Votre commande est expédiée. Je vous envoie le suivi sur WhatsApp.
Bot › Le suivi de la commande 42 :
Bot › Suivre ma commande
      [Ouvrir] https://example.com/c/42
memory · called_about=42
ok · local · 6 ms

$ technas run suivi_commande --tool-call frais_livraison --arg colis=12
AI › frais_livraison(colis=12)
✗ denied · Au-delà de 10 colis, un conseiller établit le devis.
ok · local · 1 ms
```

| Vous jouez | Ce qui est dessiné |
|---|---|
| `--call-start` | `Bot (voice) › …` : l'accueil |
| `--call-speech "…"` | `Caller › …`, `Bot (voice) › …`, chaque message WhatsApp demandé en `Bot › …`, puis `hangs up` (la voix raccroche) ou `handed over to a person of your team` quand l'appel s'arrête là |
| `--call-keys 1234` | `Caller › keys 1234 #` (ou `(then 3 s without a key)`, `(32 keys, the most)` avec `--keys-end`), puis comme `--call-speech` |
| `--call-end` | `Call ended · <raison> · <n> s · <n> turns`, puis les messages envoyés en `Bot › …`, ou `nothing sent` |
| `--before-reply "…"` | `Test › …`, puis `Bot › …`, ou `left to the Technas AI` (l'IA répond) |
| `--tool-call nom --arg cle=valeur` | `AI › nom(cle=valeur)`, puis `✓ allowed`, `✗ denied · <raison>` ou `! replaced · cle=valeur, …` |
| `--after-reply "…"` | `AI › …`, puis `Bot › …` (ce qui la remplace), ou `sent as it is` |
| `--unknown "…"` | `Test › …`, `AI › does not know (<raison>)`, puis `Bot › …`, ou `the Technas handover is sent` |

Pour un tel bot, `technas check` ajoute des lignes à son tableau : `calls` (avec `@bot.on_call_keys`, elle ajoute `the keys pressed`), `ai` (les reprises
que prend votre code) et `instructions` (`yes` : qu'il y en a, jamais leur texte).

Chaque commande accepte `--json` et sort avec 0 quand tout s'est bien passé, 1 sur une erreur, 2 sur
une ligne de commande fausse. Une erreur affiche `error: <code>: <message>`, un défaut par ligne,
puis `fix:` et quoi faire. Ni votre secret Technas ni la valeur d'un secret du bot ne sont jamais
affichés.

Comme `git` ou `gh`, la commande dit quand une version plus récente existe : après une commande, au
plus une fois par jour, deux lignes sur la sortie d'erreur (`technas X.Y.Z is available (you have
A.B.C).`, puis `Update: technas upgrade`). Jamais avec `--json`, jamais quand la sortie d'erreur
n'est pas un terminal, jamais pour `mcp` et `guide` ; `TECHNAS_NO_UPDATE_CHECK=1` (ou `CI`) la
désactive. La vérification est un seul GET sur les étiquettes publiques de ce dépôt : rien sur vous
n'est envoyé, et un échec reste silencieux.

Pour un agent, ajoutez le serveur à sa configuration MCP :

```json
{ "mcpServers": { "technas": { "command": "technas", "args": ["mcp"], "env": { "TECHNAS_SECRET": "tps_test_…" } } } }
```

Ses outils sont `technas_guide`, `technas_init`, `technas_check`, `technas_run`, `technas_deploy`,
`technas_list`, `technas_versions`, `technas_tracks`, `technas_promote`, `technas_rollback`, `technas_logs`, `technas_invoke`,
`technas_remove` et `technas_secrets_list`. Aucun outil ne pose un secret : sa valeur ne doit jamais
passer par un agent, qui vous donne donc la commande `technas secrets set <nom> <CLE>` à lancer.
`technas_run` et `technas_invoke` jouent aussi un appel (`call_start`, `call_speech`, `call_keys` avec
`keys_end`, `call_end`, `reason`) et un point de reprise (`before_reply`, `tool_call` avec `arguments`, `after_reply`,
`unknown`).

`t.functions` fait ce que fait la commande :

```python
from technas import Technas
from technas.functions import (Country, FunctionsError, call_speech_event, check, message_event, run_local, tool_call_event,
                               tool_event)

run = run_local("./suivi_commande", message_event("42"))     # sur cette machine : Invocation(ok, outcome, ms, response, logs)
run_local("./accueil", call_speech_event("Où est ma commande ?"))        # un tour de parole ; aucun appel n'est passé
run_local("./accueil", tool_call_event("rembourser", {"montant": 150}))  # ce que décide la garde ; l'outil n'est pas lancé
check("./suivi_commande")                                    # lève FunctionsError avec .defects quand quelque chose ne va pas

t = Technas()
try:
    fn = t.functions.deploy("./suivi_commande")          # Function : name, version, events, tools, versions, secrets, instructions…
except FunctionsError as e:
    raise SystemExit("\n".join([e.code, *e.defects]))    # invalid_function : quoi corriger, une phrase par défaut
t.functions.secrets.put(fn.name, {"CLE_API": "…", "ANCIENNE": None})   # None retire ; seuls les noms reviennent
t.functions.settings.set(fn.name, "images", "couleur")   # ctx.settings, sans redéployer ; .unset, .list, .put
t.functions.channels.list(fn.name)                       # les comptes Instagram et pages Facebook connectés ; .link, .disconnect
run = t.functions.invoke(fn.name, tool_event("etat_commande", {"numero": "42"}))
for log in t.functions.logs(fn.name, limit=20):          # Log : at, version, event, outcome, ms, lines
    print(log.outcome, log.ms, log.lines)
t.functions.rollback(fn.name)                            # ou rollback(fn.name, 2)

# Tester avant la production (ouvert bot par bot) : l'équipe, puis des personnes invitées, puis tout le monde
from technas.bot import Track

t.functions.deploy("suivi_commande", track=Track.INTERNAL)
t.functions.add_testers(fn.name, ["22890000000"])
tests = t.functions.promote(fn.name, Track.INTERNAL, Track.EXTERNAL)
print(tests.external.link, tests.feedback)               # le lien à partager, les avis reçus
t.functions.promote(fn.name, Track.EXTERNAL, Track.PRODUCTION)
t.functions.list(); t.functions.get(fn.name); t.functions.remove(fn.name)
t.functions.handoffs()                                   # qui est avec votre équipe ; hand_back(numéro), hand_back_all()
t.functions.envelope()                                   # messages restants (Envelope) ; set_daily_cap(n) ; set_alerts(Seuil.pourcentage(20)) ; set_auto_top_up(RechargeAuto(…)) ; message_price(country=Country.TG)
```

Les erreurs sont des `FunctionsError` (`from technas.functions import FunctionsError`) : `invalid_function` (lisez `defects` ; levée
avant tout appel quand le dossier lui-même est faux), `not_found`, `unavailable` (l'hébergement est
momentanément arrêté chez Technas), `invalid_request`, `rate_limited`.

Les événements d'un appel et de l'IA ont aussi leurs constructeurs, pour `run_local` et `invoke` :
`call_start_event()`, `call_speech_event("…", turn=1, elapsed=0)`, `call_keys_event("1234", end=KeysEnd.TERMINATOR)`,
`call_end_event(reason=CallEndReason.SILENCE)`,
`before_reply_event("…")`, `tool_call_event("rembourser", {"montant": 150})`,
`after_reply_event("réponse", text="question")`, `unknown_event("…", reason=UnknownReason.UNKNOWN)`.
`Function.instructions` vaut `True` quand le bot ajoute des consignes à l'IA ; leur texte ne
ressort jamais.

**Des objets plutôt que des dictionnaires** : un outil peut rendre une dataclass à vous, et
`ToolResult(order)` comme `Json(booking)` en prennent une aussi. Elle est dépliée en objet JSON à la
construction du résultat, avec tout ce qu'elle contient : une autre dataclass, une liste, une
constante d'un `Enum` (sa valeur), un `datetime` ou une `date` (son texte ISO), un `Decimal` (un
nombre), un `Money` (`{"amount": 5000, "currency": "XOF"}`). Une seule règle pour les deux. Une
valeur qui ne s'écrit pas en JSON est refusée à cet endroit, par une phrase, pas au moment où la
réponse part. Un `dict`, une `list` et un `str` restent acceptés et rendent la même réponse
qu'avant. Ce qui voyage reste du JSON : l'objet est déplié dans votre propre code, et cela ne coûte
rien de mesurable à côté d'un échange sur le réseau.

### Le format du fil (pour référence)

Vous n'écrivez jamais ceci : `Bot`, `Reply`, `Say`, `ToolCall` et `ToolResult` le produisent, et `technas.json` dit
seulement où est le code (`{"runtime": "python", "entree": "bot.py"}`). C'est ce que Technas envoie
et lit, clés en français comme les parcours, et ce qu'utilise encore un bot écrit pour la 0.5.0 (un
`handle(event, ctx)` nu avec un `technas.json` complet) : un tel bot se déploie sans changement.

| Votre code reçoit | Quand | Il rend |
|---|---|---|
| `{"type": "whatsapp.message", "channel": "whatsapp", "text", "from", "name", "id", "choice", "media": {"kind", "mime", "size", "name", "url", "expires"} \| null, "media_refused", "reply_to": {"id"} \| null, "location": {"latitude", "longitude"} \| null, "country", "language", "timezone", "now", "state"}` | une personne écrit dans une étape dont l'action est `{"type": "ia", "fonction": "suivi_commande"}` | `{"actions": […], "etat": {…}}` : 1 à 5 actions parmi `{"type": "texte", "texte"}`, `{"type": "lien", "texte", "bouton", "url"}`, `{"type": "media", "genre": "image" \| "audio" \| "video" \| "document", "url", "legende", "nom"}` (3 au plus), `{"type": "choix", "texte", "options": [{"id", "titre"}]}` et `{"type": "humain", "texte"}` ; `"citer": "<id>"` fait citer ce message par le premier message envoyé ; `etat` remplace la mémoire (`null` l'efface) |
| `{"type": "connector.tool", "outil": "etat_commande", "arguments": {…}, "from": "…"}` | l'IA d'une étape dont l'action est `{"type": "ia", "fonctions": ["suivi_commande"]}` appelle un de vos outils | `{"contenu": …, "liens": […]}` |

| `{"type": "call.start", "call"}` | une personne appelle le numéro | `{"dire": "…"}` : 3 à 400 signes |
| `{"type": "call.speech", "call", "text", "turn", "elapsed"}` | la personne vient de parler | `{"dire": "…", "fin": "raccrocher" \| "humain", "actions": […]}` : `dire` de 1 à 600 signes, obligatoire ; 0 à 3 actions `texte`, `lien` ou `media` |
| `{"type": "call.keys", "call", "keys", "end", "turn", "elapsed"}` | la personne a tapé des touches (`end` : `terminator`, `timeout` ou `max` ; `keys` sans le `#` final) | la réponse de `call.speech` |
| `{"type": "call.end", "call", "reason", "duration", "turns", "transcript": [{"who", "text"}]}` | l'appel est fini | `{"actions": […]}` : 0 à 3 actions `texte`, `lien` ou `media` ; `{}` est valable |
| `{"type": "ai.before_reply", "text"}` | avant que l'IA d'une étape `{"type": "ia", "fonctions": […]}` réponde | `{"passer": true}` ou `{"actions": […]}` : 1 à 5 actions `texte`, `lien`, `media`, `humain` |
| `{"type": "ai.tool_call", "tool", "arguments", "text"}` | avant chaque outil que l'IA appelle | `{"decision": "permettre"}`, `{"decision": "refuser", "raison": "…"}` ou `{"decision": "modifier", "arguments": {…}}` |
| `{"type": "ai.after_reply", "text", "reply", "tools"}` | l'IA a écrit sa réponse | `{"passer": true}` ou `{"actions": […]}` |
| `{"type": "ai.unknown", "text", "reason"}` | l'IA ne répond pas | `{"passer": true}` ou `{"actions": […]}` |

Chaque événement d'appel et d'IA porte aussi `from`, `country`, `language`, `timezone`, `now` et
`state`, et chaque réponse accepte `etat`.

Le manifeste envoyé par `deploy` : `nom`, `runtime`, `entree`, `evenements`, `outils`
(`nom`, `description`, `parametres`), `delai_s`, `reseau`, `repli`, `fuseau`, `langue`, `consignes`
(ce qu'ajoute `bot.instructions(…)`), `medias` (`true` pour un bot qui lit les fichiers que les
personnes envoient : sans lui Technas n'en transmet aucun), `equipe` (`{"email": "…"}` : qui est
prévenu à chaque passage de main, posé par `Bot(…, team=Team(email="…"))`). Un message d'Instagram ou de Messenger vient sous
son propre type (`instagram.message`, `messenger.message`), de la même forme : le bot traite comme un message tout type qui
finit par `.message`.

## Une API JSON, hébergée pour vous (`technas.web`)

> **Pilote.** Le web s'ouvre compte par compte. D'ici là `technas deploy` répond par un
> refus clair, et tout marche sur votre machine.

Une fonction hébergée peut aussi être une petite API JSON : une requête web entre, du JSON sort. Pour
un formulaire de rendez-vous, une liste de tarifs, une page d'état nourrie par votre code. **Du JSON
seulement** : pas de page, pas de HTML, pas de cookie, pas de session, pas de cache, pas de domaine à
vous. Une fonction est soit un bot, soit une app web, jamais les deux : deux dossiers, deux noms, le
même compte.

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

`technas run . --web` sert l'app sur `127.0.0.1` seulement, avec la bibliothèque standard, jusqu'à
Ctrl-C : une ligne par requête (méthode, chemin, statut, durée, puis ce que `ctx.log` a écrit). Il
répond 404, 405, 413, 400 et à la pré-requête comme Technas, sans appeler votre code, et relit le code
à chaque requête. Les limites par minute n'y sont pas jouées. `--put`, `--patch` et `--delete` existent
à côté de `--get` et `--post` ; ce qui suit `?` dans le chemin est la requête (`query`), et
`--origin https://example.com` joue ce qu'envoie le navigateur d'une page de ce site. Ce que Technas
répond seul se lit mot pour mot sur votre machine : `{"error": "not_found", "message": "Not found"}`,
`method_not_allowed` (avec l'en-tête `Allow`), `payload_too_large`, `bad_request`, `unavailable`.

**Les objets** (`from technas.web import …`) :

| | |
|---|---|
| `App(name, origins=[…], timeout=3, timezone=Timezone.AFRICA_LOME, language=Language.FR, network=[…], sdk=False)` | L'app. `@app.get(path)`, `@app.post(path, body=Type)`, `@app.put`, `@app.patch`, `@app.delete` (ou `@app.route(Method.GET, path)`), `app.routes` (chacune une `Route`), `app.manifest()`, `app.handle` |
| `Request` | `.id`, `.method` (`Method.GET`, `Method.POST`, `Method.PUT`, `Method.PATCH`, `Method.DELETE`), `.path`, `.params`, `.query`, `.headers`, `.body`, `.visitor`, `.origin` ; `request.query_as(Type)` lit la requête dans une dataclass |
| `Json(value, status=Status.OK)` | Ce que rend une route : une dataclass, une liste, un dict, un texte, un nombre, `None`, dépliés par la même règle qu'un `ToolResult`. `Json.error(Status.NOT_FOUND, "unknown service")` répond `{"error": "not_found", "message": "unknown service"}` |
| `Status` | `OK`, `CREATED`, `ACCEPTED`, `BAD_REQUEST`, `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `GONE`, `UNPROCESSABLE`, `TOO_MANY_REQUESTS`, `SERVER_ERROR`, `UNAVAILABLE`. Un statut est son nombre (`Status.OK == 200`) ; tout entier de 200 à 599 passe, sauf 204 et 304 |
| `Origin("https://example.com")`, `Origin.local(5173)`, `Origin.ANY` | Les sites dont les pages peuvent lire les réponses depuis un navigateur : 5 au plus, ou `Origin.ANY` seul. Aucun : aucune page d'un autre site ne les lit ; un appel venu d'un serveur passe toujours |
| `Served` | Ce que rendent `app.test_get(path)`, `app.test_post(path, body)`, `app.test_put`, `app.test_patch`, `app.test_delete` et `app.test_request(method, path)` : `.status`, `.json`, `.logs`, `.ok` |
| `WebError`, `Unprocessable` | L'app est mal écrite (levée là où l'objet est construit) / ce qu'a envoyé le visiteur ne va pas (`.fields`) |
| Constantes | `EVENT` (`"web.request"`), `HEADERS`, `MAX_ROUTES` (20), `MAX_ORIGINS` (5), `MAX_PATH` (200), `MAX_BODY_BYTES` (16 Ko), `MAX_RESPONSE_BYTES` (64 Ko), `TEST_REQUEST_ID`, `TEST_VISITOR` |

- **Les chemins sont les seuls textes libres** : rangez-les dans une classe de constantes. Minuscules,
  chiffres, points, tirets et soulignés entre deux `/`, ou un paramètre entre accolades (`{code}`). Une
  partie fixe passe avant un paramètre. Pas de `/` seul, pas de `/` final.
- **Un corps typé** : `body=Booking`, une dataclass. Un champ manquant, un champ que la classe ne nomme
  pas ou un mauvais type répond 422 `{"error": "unprocessable", "message": "The body does not fit:
  `phone` is missing.", "fields": ["phone"]}` et votre fonction n'est pas appelée. Types : `str`, `int`,
  `float`, `bool`, `Optional[…]`, `Literal[…]`, `List[…]`, `Dict[str, …]`, une `Enum` à vous, une autre
  dataclass.
- **Ce que porte la requête** : trois en-têtes seulement (`accept-language`, `content-type`,
  `user-agent`), jamais un cookie, jamais une autorisation. `request.visitor` est un texte opaque, le
  même pour un visiteur pendant une journée, jamais une adresse.
- **Pas de mémoire** : `ctx.state` lève une erreur dans une app web. `ctx.secret`, `ctx.log`,
  `ctx.now()` et `ctx.technas` (avec `sdk=True`) marchent comme dans un bot. Ce qui doit durer vit dans
  votre propre stockage.
- **Pannes** : une route qui lève une exception répond 500 `{"error": "server_error"}` et la trace part
  dans `technas logs`. Un code qui tombe, traîne ou répond de travers : le visiteur reçoit 502.
- **Limites** : 16 Ko reçus, 64 Ko rendus, 20 routes, 5 origines, 20 requêtes par minute et par
  visiteur **pour l'instant**. Le web a ses propres compteurs, à part de ceux des bots (pour l'instant
  1 requête à la fois, 60 par minute et 2 000 par jour et par compte) : une API chargée ne fait jamais
  partir le repli d'un bot.
- **L'adresse publique** porte un identifiant aléatoire, pas le nom de l'app. Ce n'est pas un secret :
  ce qui doit rester privé est vérifié par votre code. `technas deploy` et `technas list` l'affichent ;
  `t.functions.get(name).web.url` la lit depuis le code.

Ses tests n'ont besoin ni du réseau ni d'une clé :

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

Depuis le code : `from technas.functions import web_event`, puis
`t.functions.invoke("garage_api", web_event(Method.GET, "/api/tarifs"))` ou
`run_local("./garage_api", web_event(Method.POST, "/api/rendez-vous", body={…}))`. Pour référence, le
manifeste qu'écrit l'`App` ajoute `"evenements": ["web.request"]` et
`"web": {"routes": [{"method": "GET", "path": "/api/tarifs"}], "origines": ["https://example.com"]}` ;
l'événement est `{"type": "web.request", "id", "method", "path", "query", "headers", "body", "visitor",
"origin"}` et la réponse `{"status": 200, "json": …}`.

## IA : réponses, voix et voix à voix

`t.llm` et `t.speech` appellent l'IA de Technas avec le même secret. Aucune clé de fournisseur, rien
à configurer. Vous payez en crédits IA prépayés (un solde par app et par mode, commun avec l'IA des
parcours WhatsApp) : pour 1 000 jetons de texte, par minute d'audio écoutée, pour 1 000 caractères
dits, pour 1 000 jetons d'un tour de voix à voix. Solde trop bas : `AIError` `insufficient_credits`,
rien n'est appelé ni débité.

```python
from technas import Role, Technas, Model, Voice
from technas.bot import Language
t = Technas()

reponse = t.llm.chat(messages=[{"role": Role.USER, "content": "Bonjour"}])   # sans modèle : Model.FAST
for morceau in t.llm.stream(model=Model.BALANCED, messages=[{"role": Role.USER, "content": "Bonjour"}]):
    print(morceau.content, end="")          # le dernier morceau porte usage et credits_charged

entendu = t.speech.transcribe(open("note.ogg", "rb"), language=Language.FR)    # 25 Mo et 10 minutes au plus
dit = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)    # sans voix : Voice.ALBA

from technas.speech import SpokenPart       # un texte qui mêle des langues : une voix, chaque morceau avec son accent
note = t.speech.synthesize([SpokenPart("Tu as dit :", "fr"), SpokenPart("I go to the market.", "en"),
                            SpokenPart("On dit :", "fr"), SpokenPart("I went to the market.", "en")])
niveau = t.speech.synthesize("Niveau estimé : B1.", language=Language.FR)     # accent français ; « B1 » dit d'un trait
from technas.speech import RecordedPart     # un nom que la voix ne sait pas dire : votre enregistrement, au volume de la voix
intro = t.speech.synthesize([SpokenPart("Voici ton bilan, préparé par", "fr"), RecordedPart.from_file("nom.wav")])
```

**Ce que chaque appel payant a servi à faire.** La Console liste les mouvements de vos crédits IA. Sans libellé,
chaque ligne dit « IA par l'API ». Donnez `label=` à un appel, ou entourez un bloc de `labelled(…)` (`technas.labelled`, qui porte un `CallLabel`) :
chaque mouvement dit alors ce qu'il a fait, pour qui, et les débits d'un même échange sont regroupés. Rien n'en
part au modèle. Dans un bot, Technas remplit seul le bot, la personne (son nom, sinon son numéro, masqué avant
d'être écrit) et le message : n'ajoutez que ce que l'appel a fait.

```python
import technas

correction = t.llm.chat(messages=[...], label="correction d'une réponse")
with technas.labelled("bilan vocal", person=eleve.nom, exchange=lecon.id):   # un technas.CallLabel
    entendu = t.speech.transcribe(audio)
    bilan = t.llm.chat(messages=[...])
```

Les modèles et les voix portent des noms Technas, en constantes. Tout appel passe par Technas et se paie
avec vos crédits IA : vous n'avez jamais besoin de la clé d'un fournisseur. Deux sortes de noms pour un modèle :

- **votre besoin** : `Model.FAST`, `Model.BALANCED`, `Model.EXPERT`. Technas choisit le modèle et peut le remplacer par
  un meilleur, sans toucher à votre code.
- **un modèle précis** : `Model.CLAUDE_SONNET_4_6`. Il répond, ou vous recevez l'erreur `model_unavailable` (rien n'est
  débité). Technas ne met jamais un autre modèle à sa place sans vous le dire.

| Constante | Nom | Pour |
|---|---|---|
| `Model.FAST` (défaut) | `technas-fast` | réponses courtes, tri, extraction |
| `Model.BALANCED` | `technas-balanced` | rédaction, résumés, conversations qui demandent du jugement |
| `Model.EXPERT` | `technas-expert` | raisonnement difficile, travail long et soigné |
| `Model.CLAUDE_HAIKU_4_5` | `technas/claude-haiku-4-5` | Haiku 4.5, et aucun autre |
| `Model.CLAUDE_SONNET_4_6` | `technas/claude-sonnet-4-6` | Sonnet 4.6, et aucun autre |
| `Model.CLAUDE_OPUS_4_7` | `technas/claude-opus-4-7` | Opus 4.7, et aucun autre |
| `Model.CLAUDE_HAIKU_5_5` | `technas/claude-haiku-5-5` | Haiku 5.5, et aucun autre : le moins de crédits |
| `Model.CLAUDE_SONNET_5_6` | `technas/claude-sonnet-5-6` | Sonnet 5.6, et aucun autre |

Haiku 5.5 et Sonnet 5.6 réfléchissent avant de répondre. Technas leur garde de la place : jusqu'à 1 536 jetons en plus de
votre `max_tokens`, débités comme la réponse, seulement s'ils servent. Ils ignorent `temperature`. Au-delà de 100 000 jetons
d'entrée, Haiku 5.5 coûte cinq fois plus de crédits.

**Le modèle de tout un bot.** Un mot, et tous les `ctx.technas.llm.chat` et `stream` du bot l'utilisent. Un `model`
sur un appel l'emporte. Sans lui : `Model.FAST`. Hors d'un bot : `Technas(model=…)`.

```python
from technas import Model
from technas.bot import Bot

bot = Bot("conseil", sdk=True, timeout=15, model=Model.CLAUDE_SONNET_4_6)
```

Pour le changer depuis la Console, sans redéployer, donnez plutôt un `Setting` :

```python
from technas import Model
from technas.bot import Bot, Setting

bot = Bot("conseil", sdk=True, timeout=15,
          model=Setting("modele", default=Model.FAST, choices=[Model.FAST, Model.CLAUDE_SONNET_4_6]))
```

C'est le modèle que VOTRE code appelle. L'IA qui appelle vos outils et la voix des appels restent celles de Technas. Un
bot a 3 secondes pour répondre par défaut, et un modèle plus grand est plus lent : donnez-lui du temps avec `timeout=`.

Voix : `Voice.ALBA` (défaut), `Voice.ELIOTT`, `Voice.FLORE`, `Voice.NINA`, `Voice.OSCAR`, `Voice.SOPHIE` ;
elles valent aussi pour la `voice` d'une session de voix à voix. Le prix en crédits est attaché au nom,
pas au modèle derrière : `t.llm.catalog()` le donne, pour 1 000 jetons lus et pour 1 000 jetons écrits.
Le texte d'une constante marche aussi.

Le voix à voix (appels en direct) parle les événements OpenAI Realtime, tels quels
(`pip install "technas[realtime]"`) : `with t.speech.realtime() as session: …`. Un outil qui parle
déjà OpenAI Realtime (LiveKit, Pipecat…) se branche avec `t.speech.realtime_endpoint()`
(`base_url` et `api_key`). Côté serveur seulement.

## Une limite atteinte : `LimitReached`

Chaque limite qui peut couper un bot ou un appel est dans la Console (Développeurs › Limites) : sa
valeur, l'usage du jour, ce qui se passe quand elle est atteinte. Quand un appel en atteint une, le SDK
lève `LimitReached`, quel que soit le produit, avec la limite en constante. Le titulaire et l'équipe du
compte sont prévenus aussi, une fois par jour et par limite (Console › Messages, et par e-mail).

```python
import time
from technas import Limit, LimitReached, Period
from technas.pay import Currency

try:
    t.pay.payments.create(amount=Money(5000, Currency.XOF), reference="commande-42", customer=client,
                          return_url="https://example.com/merci")
except LimitReached as e:
    if e.limit is Limit.SANDBOX_REQUESTS_PER_DAY:
        ...                                    # la clé de test a fini sa journée : prenez une clé live
    elif e.period is Period.MINUTE:
        time.sleep(e.retry_after or 60)        # en secondes, quand Technas le dit
```

- `e.limit` : une `Limit` (`API_REQUESTS_PER_MINUTE`, `SANDBOX_REQUESTS_PER_DAY`, `AI_TOKENS_PER_DAY`…),
  le code en texte quand cette version ne la connaît pas encore, `None` quand le serveur n'en nomme aucune.
- `e.value`, `e.period` (`Period.MINUTE`, `DAY`, `MONTH`…), `e.retry_after` (secondes ou `None`).
- `LimitReached` est aussi l'erreur de son produit (`TechnasPayError`, `WhatsAppError`,
  `FunctionsError`, `AIError`) : le code qui les attrape déjà continue de marcher.

### Vos propres limites par personne : `PerUser`

Pour facturer vos clients au message, posez une limite à chaque personne qui écrit à votre bot hébergé. Au-delà,
le message va à `@bot.on_limit` (un `PersonLimitReached` : `value`, `period`, `count`, `resets_at`, `first`,
`message`), qui peut répondre par un bouton d'achat ; `ctx.limits.grant(personne, messages=100)` la lève pour une
personne, `ctx.limits.usage(Period.DAY)` lit ce qui est consommé et ce qui reste (un `Usage`).

```python
from technas.bot import Bot, Choice, Context, LimitReached, PerUser, Period, Reply

bot = Bot("coach")
bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(messages=1000, per=Period.MONTH))

@bot.on_limit
def a_la_limite(hit: LimitReached, ctx: Context):
    if hit.first:
        return Reply.choices(f"Tu as utilisé tes {hit.value} messages.", Choice("pack", "Acheter 50 messages"))
```

Chaque limite est aussi un réglage (`messages_per_day`, `messages_per_month`) : `technas settings set` la change
sans redéployer. Sans `bot.limits`, Technas pose quand même 100 messages par jour et 1 500 par mois à chaque
personne ; une limite du jour est bornée à 500 : vous l'ajustez, vous ne la supprimez pas. Un refus s'écrit `limit.reached` dans `technas logs`.

### Limites d'appels : `PerUser(calls=…)`, `PerBot`, `MaxCallDuration`

La même chose pour les appels auxquels un bot répond, dans le même `bot.limits` : des appels ou des minutes d'appel par
personne (`PerUser`, `ParPersonne`) ou pour tout le bot (`PerBot`, `ParBot`), la durée d'un appel (`MaxCallDuration`,
1 à 30 minutes), des alertes avant une limite (`LimitAlert`) et le texte dit et écrit à la limite (`call_message`).

```python
from technas.bot import (AlerteDeLimite, Bot, CallTurn, Channel, Context, DureeMaxDAppel, Langue, LimitNear, MessageDeLimite, ParBot,
                         ParPersonne, Periode, PersonLimitReached, Reply, Say)

bot = Bot("accueil")
bot.limites(ParPersonne(appels=3, par=Periode.DAY), ParPersonne(minutes_d_appel=60, par=Periode.MONTH),
            ParBot(minutes_d_appel=2000, par=Periode.MONTH), DureeMaxDAppel(minutes=10),
            alertes_d_appel=[AlerteDeLimite.pourcentage(80), AlerteDeLimite.pourcentage(95)],
            message_d_appel=MessageDeLimite.par_langue({Langue.FR: "Tu pourras me rappeler {reprise}.",
                                                        Langue.EN: "You can call me again {reprise}."}, fois=1))

@bot.on_call_speech
def parole(tour: CallTurn, ctx: Context):
    return Say("Bonjour !")

@bot.on_limit
def a_la_limite(hit: PersonLimitReached, ctx: Context):
    if hit.channel is Channel.CALL and hit.first:          # hit.scope, hit.calls, hit.call_minutes
        ctx.limits.grant(hit, call_minutes=10)             # ou calls=2, unlimited_calls=True, revoke_calls=True
        return Reply.text("J'ai ajouté 10 minutes : rappelle-moi.")

@bot.on_limite_proche
def bientot(near: LimitNear, ctx: Context):
    ctx.log(f"{near.percent} % : il reste {near.remaining} sur {near.limit}")
```

Vous baissez les plafonds de Technas, vous ne les montez pas : par personne 20 appels par jour, 200 par mois, 120 minutes
par jour, 1 200 par mois ; pour tout le bot 2 000 appels par jour, 30 000 par mois, 6 000 minutes par jour, 100 000 par
mois. Au-delà, l'appel n'est pas mené : la voix dit le texte et raccroche, `@bot.on_limit` le reçoit
(`hit.channel is Channel.CALL`, `hit.scope` vaut `LimitScope.USER` ou `LimitScope.BOT`, `Portee` en français) et le
`Reply` rendu est écrit tant que les 24 heures de WhatsApp sont ouvertes. `@bot.on_limit_near` exige au moins une alerte.
`bot.pays(PrixMaxParMinute(euros=0.08))` refuse les appels d'un pays dont la minute coûte plus. Essais :
`bot.test_call_limit()` (un `LimitTurn`) et `bot.test_limit_near(80)` (un `LimitNearTurn`).

`MessageDeLimite("…")` est dit TEL QUEL à tout le monde : seul `{reprise}` est traduit, pas le reste de votre texte.
Pour `message=` et `message_d_appel=` (pas `message_anti_abus=` ni le message d'un pays refusé), écrivez un texte par
langue de la personne : `MessageDeLimite.par_langue({Langue.FR: "…", Langue.EN: "…"}, defaut=None, fois=1)`, clés parmi
`Langue.FR`, `EN`, `DE`, `ES`, `PT`, `IT`. La langue d'une personne est celle de son profil, sinon celle du pays de son
numéro, sinon celle du bot. Une langue que vous n'avez pas écrite reçoit `defaut`, ou sans lui la phrase de Technas
dans cette langue. En anglais : `LimitMessage.per_language({Language.FR: "…"}, default=None, times=1)`.

Les objets : `PerBot`, `ParBot`, `ParPersonne`, `Periode`, `LimitScope`, `Portee`, `MaxCallDuration`, `DureeMaxDAppel`,
`LimitAlert`, `AlerteDeLimite`, `LimitNear`, `MaxPricePerMinute`, `PrixMaxParMinute`.

### Enveloppe : prix par pays, alertes, recharge automatique

20 messages par mois sont inclus ; au-delà, chaque message coûte le prix de Meta du pays de la personne × 2, débité en crédits. `t.functions.message_price(country=Country.TG)` et `message_prices()` lisent les prix. Les seuils sont des objets : `Seuil.pourcentage(20)` ou `Seuil.messages(100)` (`Threshold.percent(20)` en anglais). `@bot.on_envelope(Seuil.pourcentage(20))` passe une fois par seuil franchi chaque mois et reçoit une `EnvelopeAlert`. `t.functions.set_auto_top_up(RechargeAuto(seuil=Seuil.pourcentage(30), montant=20, plafond_par_mois=60))` (`AutoTopUp(…)`, `TopUpMethod.CARD`) : le plafond du mois est obligatoire, la carte reste chez Stripe, le mobile money n'est jamais débité seul. Le texte envoyé à une limite sans fonction : `bot.limits(PerUser(messages=50, per=Period.DAY), message=MessageDeLimite("À demain.", fois=1))` (`LimitMessage("…", times=1)`).

Les objets : `Seuil`, `Threshold`, `RechargeAuto`, `AutoTopUp`, `TopUpMethod`, `MessageDeLimite`, `LimitMessage`, `EnvelopeAlert`.

### Pays, texte anti-abus, heure de reprise

`bot.pays(Autorises(Pays.TG, Pays.BJ))`, `Interdits(Pays.FR)` ou `PrixMaxParMessage(euros=0.01)` : un message d'un pays refusé n'atteint jamais `@bot.on_message`, il est journalisé (`pays.refuse`) et ne coûte rien ; `message=MessageDeLimite("…", fois=1)` lui répond. `t.functions.set_countries("shop", Allowed(Country.TG))` et `t.functions.countries("shop")` (un `CountryRules`) le changent et le lisent sans redéployer. `bot.limits(message_anti_abus=MessageDeLimite("…"))` : votre texte au plafond anti-abus de Technas, une fois par jour. Dans chaque texte, `{reprise}` devient l'heure de reprise, à l'heure de la personne ; `hit.reprise_locale()` la donne dans `@bot.on_limit`. En anglais : `bot.countries(Allowed(Country.TG))`, `Blocked`, `MaxPricePerMessage(eur=0.01)`, `abuse_message=`.

Les objets : `Pays`, `Country`, `Autorises`, `Allowed`, `Interdits`, `Blocked`, `PrixMaxParMessage`, `MaxPricePerMessage`, `Regroupement`, `BurstGrouping`.

**Rafales.** Une personne qui écrit en trois bulles, ou transfère cinq photos d'un coup, atteint `@bot.on_message` UNE fois : Technas attend 2,5 secondes de calme, puis vous remet `message.texts` (chaque texte, dans l'ordre ; `message.text` les joint par un retour à la ligne) et `message.medias` (chaque fichier ; `message.media` est le premier). Un message seul ne change pas (`texts` porte son texte). `bot.regrouper(Regroupement(attente_s=3))` règle l'attente, de 0 (chaque message tout de suite, comme avant) à 5 secondes ; en anglais `bot.group_bursts(BurstGrouping(wait_s=3))`. Un clic, une position, « stop » ou un mot de paiement n'attend jamais. Le plafond anti-abus n'arrête plus que les robots (plus de 30 messages en 10 secondes) ; un compte entreprise qui a besoin de plus le demande à Technas, qui le relève pour ce compte.

**Pays.** `Pays.depuis_le_numero("+22890000000")` vaut `Pays.TG`, lu sur l'indicatif avec la même table que les prix ; `Pays.BR.nom_en(Language.FR)` vaut `"Brésil"` (français, anglais, allemand, espagnol, portugais, italien), `Pays.TG.fuseaux` vaut `(Timezone.AFRICA_LOME,)`, `Pays.TG.indicatif` vaut `"228"`. Dans un handler, `ctx.user.country` (ou `ctx.utilisateur.pays`) est le pays de la personne qui écrit (`ctx.user.phone` : son numéro ; `ctx.user` vaut `None` quand personne n'a écrit). Une personne d'un pays que `bot.pays(…)` refuse reçoit une excuse qui nomme son pays dans sa langue, une fois par jour (« Désolé, ce service n'est pas encore disponible dans ton pays (Brésil). ») ; la vôtre : `bot.pays(Autorises(Pays.TG), message_de_refus=MessageDePays("Nous ne livrons pas encore {pays}.", fois=1))`, aucune : `MessageDePays.silence()`. Chaque excuse est un message de service, au prix de ce pays. En anglais : `Country.from_phone(…)`, `.name_in(…)`, `.timezones`, `.calling_code`, `bot.countries(Allowed(Country.TG), refusal_message=CountryMessage("…{country}…"))`, `CountryMessage.silent()`.

## Tests

```bash
pip install -e ".[test]" && pytest
```

Licence MIT.
