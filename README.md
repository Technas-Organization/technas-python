# Technas for Python

Payments, user accounts, WhatsApp flows, your bot's code hosted for you, AI and voice behind **one client and one secret**.
[Lire en français](README.fr.md). What people build with it: [technas.fr/sdk](https://technas.fr/sdk).

```python
from technas import Role, Technas, Model, Voice
from technas.pay import Currency, Customer, Money

t = Technas()                                    # reads TECHNAS_SECRET

payment = t.pay.payments.create(
    amount=Money(5000, Currency.XOF),            # 5 000 CFA francs: the main unit, never multiplied by 100
    reference="order-42",
    customer=Customer(email="awa@example.com", name="Awa Mensah"),
    return_url="https://example.com/thanks",
)
print(payment.checkout_url)

user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
check = t.accounts.tokens.verify(access_token)

t.whatsapp.flows.put(t.whatsapp.lines.list().lines[0].phone_number_id, flow)   # the conversation a WhatsApp number plays

t.functions.deploy("./suivi_commande")           # your own code behind the bot, hosted by Technas

answer = t.llm.chat(model=Model.FAST, messages=[{"role": Role.USER, "content": "Bonjour"}])
heard = t.speech.transcribe(open("note.ogg", "rb"))                      # speech to text
said = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)    # text to speech
t.images.generate("A red bicycle against a blue wall").save("velo.png")  # an image, by FLUX
link = t.identity.start(person="user-42", declared_name="Awa Mensah")   # does a name match an ID document?
insta = t.social.account("user-42").connect(return_url="https://example.com/profile")   # their Instagram, once they agree
numbers = t.phone.numbers.list().numbers         # the real phone numbers your bot answers calls on
```

## Pick your package

Like a toolkit that ships in several builds, Technas comes in variants. Same code, different cuts:

| You want | Install | Import |
|---|---|---|
| Everything | `technas` (this package) | `from technas import Technas` |
| Payments only | [`technas-pay`](https://github.com/Technas-Organization/technas-pay-python) | `from technas_pay import TechnasPay` |
| User accounts only | [`technas-accounts`](https://github.com/Technas-Organization/technas-accounts-python) | `from technas_accounts import TechnasAccounts` |

The full package depends on the thin ones, never the reverse: a thin package pulls in nothing from
another product. Inside `technas`, a product is imported the first time you touch it (`t.accounts`
alone never loads the payment code).

## Install

```bash
pip install technas
```

Python 3.9+. This brings the library and the `technas` command. If you only want the command, any
of these works too:

```bash
brew install technas-organization/tap/technas     # macOS and Linux, with Homebrew
pipx install technas                              # its own virtualenv
curl -fsSL https://raw.githubusercontent.com/Technas-Organization/technas-python/main/install.sh | sh
npm install -g technas                            # the same command, from the Node package
```

The script needs no root and sends nothing: it uses pipx when you have it, otherwise it creates a
virtualenv in `~/.technas` and links the command in `~/.local/bin`. [Read it first](install.sh) if
you like; run it again to update. A given version: `pip install technas==X.Y.Z`, or the tag
(`pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.102.0"`).

Your secret comes from the [console](https://console.technas.fr) (**Developers ›
Keys**): `tps_test_…` for the sandbox (no real money, sandbox users), `tps_live_…` for production.
Put it in `TECHNAS_SECRET` on a server or in a CI.

On your own machine, you do not copy the secret at all. The same page shows one line, `technas login
4821-7391-0264`, whose code changes every 30 seconds: copy it, paste it in your terminal. The code is not
your secret, lasts less than a minute and works once. `technas` exchanges it for a new key, named after
your machine, and keeps it in `~/.technas/credentials.json`, readable by you alone (mode 600). `deploy`,
`logs`, `secrets` and `Technas()` in a local script then read it by themselves. `TECHNAS_SECRET` always
wins when it is set. `technas logout` revokes that key and forgets it; you also see it, with the name of
the machine, in the Console.

## What is inside

| | |
|---|---|
| `t.phone.numbers` | `list` (the real phone numbers your bot answers calls on: `.number`, `.mode`). See [Phone calls](#phone-calls) |
| `t.social` | `account(name)`: `connect` (a link where the person agrees on Instagram or TikTok), `status`, `profile` (bio and posts), `disconnect`. Read only. |
| `t.identity` | `start` (a link where the person shows an ID document), `status` (`IdentityStatus`: verified, name read on the document, date). In a hosted bot: `ctx.identity.start(declared_name)`, `ctx.identity.status()` |
| Verifiable documents (bots) | `Reply.card(…, verifiable=True)`, `Reply.report(…)` (a level PDF). `run=TestRun(TestMode.WRITTEN, 20, total_seconds=540, skills=[SkillScore("Écoute", 7, 10)], read_receipts=True)` joins how the test went: the verification page shows the mode, the number of questions, the total time, the score per skill and whether WhatsApp read receipts were on (time counted from reading when they are, from sending otherwise). Never a question or an answer |
| `t.pay.payments` | `create`, `get`, `get_by_reference`, `cancel`, `refund`, `list` |
| `t.pay.refunds` / `t.pay.balance` | `get` / `get`, `top_up` |
| `t.pay.webhooks` | `verify`, `handle` (signed webhooks) |
| `t.pay.client` | The whole thin `technas-pay` client, for everything else (payout destination, card account, currency rules, ready-made app routes…) |
| `t.accounts.users` | `resolve`, `get`, `list`, `set_roles`, `disable`, `enable`, `revoke_sessions` |
| `t.accounts.roles` / `t.accounts.tokens` | `list`, `declare` / `verify` |
| `t.accounts.config()` | What your app plugs in to sign users in |
| `t.whatsapp.lines` / `t.whatsapp.flows` | `list` / `validate`, `get`, `put`, `remove` (the conversation each WhatsApp number plays) |
| `t.whatsapp.connectors` / `t.whatsapp.salon_bot` | `catalog`, `list`, `put`, `remove` (what the AI step can read elsewhere) / a ready-made salon bot |
| `t.functions` | `deploy`, `list`, `get`, `tracks`, `promote`, `add_testers`, `rollback`, `remove`, `logs`, `invoke`, `secrets.put`, `settings.set`, `channels.link`, `channels.list`, `channels.disconnect`, `handoffs`, `hand_back`, `hand_back_all`, `envelope`, `countries`, `set_countries`, `set_daily_cap`, `set_alerts`, `set_auto_top_up`, `message_price`, `message_prices`, `buy_pack` (the code of your WhatsApp bot, hosted by Technas; also the `technas` command) |
| `technas.web` | `App`, `Request`, `Json`, `Origin`, `Status`, `Method`: a small JSON API hosted by Technas ([below](#a-json-api-hosted-for-you-technasweb)) |
| `t.llm` | `chat`, `stream`, `models`, `catalog`, `balance` (the AI of Technas, paid in AI credits) |
| `t.speech` | `transcribe`, `synthesize`, `voices`, `realtime`, `realtime_endpoint` (speech to text, text to speech, voice to voice) |
| `t.images` | `generate`, `providers` (images paid in AI credits; today `ImageProvider.FLUX` only, on Technas' own graphics card, open by default; others will be opened per environment in the Console). FLUX renders text poorly and draws hands badly, and a negative instruction makes the thing appear ("no bicycle" draws one): describe what you want to see. One image at a time per environment, a daily cap (`Limit.IMAGES_PER_DAY`); the URL expires: `save` it |
| `Model` / `Voice` / `ImageProvider` | The names of the models, of the voices and of the image providers, as constants |
| `technas.pay` | `Money`, `Currency`, `Customer`, `Country`, `PaymentMethod`: an amount with its currency, and who pays |

Each product keeps its own documentation: [payments](https://github.com/Technas-Organization/technas-pay-python#readme),
[accounts](https://github.com/Technas-Organization/technas-accounts-python#readme). The full API
reference lives in the console (**Developers › Reference**).

### Which currency applies

```python
from technas.pay import Country, Currency, Customer, Money, PaymentMethod

Money(5000, Currency.XOF)        # 5 000 CFA francs: the currency is written
Money(12.5, Currency.EUR)        # 12.50 euros, for a card payment (method=PaymentMethod.CARD)
Money.cfa(5000)                  # CFA francs, XOF or XAF: the country of the customer decides
Customer(email="awa@example.com", name="Awa Mensah", phone="+22890000000", country=Country.TG)
```

In this order:

1. **The currency written**: `Money(5000, Currency.XOF)` (or the option `currency=`).
2. **Otherwise the country of the customer**, when it is in the CFA franc zone: `Country.TG` gives XOF,
   `Country.CM` gives XAF (`Country.TG.currency`). A country outside the zone with no currency written
   is refused (`currency_conversion_unavailable`), unless payments outside the zone are open on your account.
3. **Otherwise the payer chooses** their country on the payment page: that is `Money.cfa(5000)` with no country.
4. **By card, the currency is always written**: without it, `currency_required`.

The amount is in the main unit, **never multiplied by 100**: `5000` is 5 000 CFA francs, `12.5` is 12.50 euros.
In CFA francs, and for every mobile money payment, it is a whole number; by card it may have the decimals of its
currency (`Currency.EUR.decimals` is 2, `Currency.XOF.decimals` is 0, `Currency.TND.decimals` is 3). XOF and XAF
are at a fixed parity: the same amount in both. `Money` and `Customer` refuse a wrong value when they are built,
with a sentence that says what to write. `str(Money(5000, Currency.XOF))` reads `5 000 FCFA` (`Currency.XOF.label`; the code stays in `.currency`). A bare number
(`amount=5000`, the same as `Money.cfa(5000)`) and a `dict` customer are still accepted.

## Constants, not strings

Wherever the SDK expects one value of a closed list, there is a constant for it: your editor completes it, and a typo is seen
at once. The names are the same in Python and in Node.

```python
from technas import ErrorCode, Model, ResponseFormat, Role, Technas
from technas.llm import AIError

t = Technas()
try:
    order = t.llm.chat(model=Model.FAST, response_format=ResponseFormat.JSON,
                       messages=[{"role": Role.USER, "content": "Return JSON with item and quantity: two loaves of bread"}]).content
except AIError as error:
    if error.code == ErrorCode.INSUFFICIENT_CREDITS:
        order = None
```

| Import from | Constants |
|---|---|
| `technas` | `ResponseFormat.JSON`, `Role.USER`, `FinishReason.LENGTH`, `AudioFormat.MP3`, `ErrorCode.INSUFFICIENT_CREDITS`, `Model`, `Voice`, `ImageProvider`, `Limit`, `Period` |
| `technas.bot` | `Language`, `Timezone`, `Channel`, `Calls`, `Bubbles`, `Track`, `Notify`, `Weekday`, `MediaKind`, `MediaRefused`, `StatusKind`, `Blocked`, `KeysEnd`, `KeySound`, `Warmth`, `TestMode`, `CallEndReason`, `UnknownReason`, `Speaker`, `DecisionKind`, `CardModel`, `CardStyle`, `CardFormat`, `CardFamily`, `AccountChangeKind` |
| `technas.functions` | `EventType`, `FunctionOutcome`, `Runtime`, `SettingType`, `MessageCategory`, `HandoffBy`, `ChannelLinkResult`, `ListingStatus`, `ListingSource`, `AlertSource`, `StarSaleStatus`, `StarSaleHolder` |
| `technas.pay` | `Currency`, `Country`, `PaymentMethod`, `PaymentStatus` |
| `technas.whatsapp` | `ActionType` |
| `technas.db` | `Direction` |
| `technas.web` | `Method`, `Status` |

- A constant **is** its text: `Role.USER == "user"`. The strings you already wrote keep working.
- Technas may answer with a value newer than your SDK (`error.code`, `finish_reason`, `outcome`…): it stays a text and breaks nothing.
  Always keep a last case for what you do not know.
- Stay strings: what people read, the names and ids you choose, addresses and file types.

## WhatsApp: the conversation your number plays

A flow is plain JSON (keys in French, the same document the console edits): steps, the
`actions` each one sends, and where an answer leads (`suite`; `"*"` = any text). This one
greets with a menu, gives the opening hours, and lets the AI answer free questions
(`{"type": "ia"}`, from the information you set in the console; when it does not know, a
person takes over). Writing `menu` brings anyone back to the start.

```python
from technas import Technas
from technas.whatsapp import ActionType, Flow, WhatsAppError

t = Technas()                                    # reads TECHNAS_SECRET

welcome: Flow = {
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

check = t.whatsapp.flows.validate(welcome)       # stores nothing
if not check.valid:
    raise SystemExit("\n".join(check.defects))

lines = t.whatsapp.lines.list()
line = next(n for n in lines.lines if n.pilot)   # test mode: the shared Technas pilot number
try:
    t.whatsapp.flows.put(line.phone_number_id, welcome, not_understood="Tapez menu pour revenir au début.")
except WhatsAppError as e:
    print(e.code, e.defects)                     # invalid_flow: what to fix
print(f"On WhatsApp, write  test {lines.pilot_join_code}  to {line.display_number}")
```

> On the shared pilot number, `menu`, `retour`, `quitter`, `sortir` and `recommencer` belong to Technas's front desk: they take the tester out of your flow (send `test <code>` again to come back). While testing, use another word for your way back (`debut`); on your own number, these words are yours.

- **Test it on the pilot number.** With a `tps_test_` secret, `lines.list()` also returns the
  shared Technas pilot number (`pilot=True`). Each app stores its own flow there: from your
  phone, write `test <pilot_join_code>` to that number and, for 24 hours, it plays YOUR flow.
- **Actions**: `texte`, `choix`, `media`, `lien`, `paiement`, `humain` and `ia`
  (`{"type": "ia", "consigne": "Réponds en deux phrases."}`, `consigne` optional, 500 characters
  at most). An `ia` only goes in a step that waits for free text, never the starting one. With AI
  off or out of credits, the hand-off message is sent: never silence. `modele` (a WhatsApp
  template billed by Meta) is refused to API keys.
- **Connectors** let an `ia` action read live data. `t.whatsapp.connectors.catalog()` lists them;
  `t.whatsapp.connectors.put(phone_number_id, "beautygo", {"cle": "bgo_pk_…"})` links one to a
  number (checked at once, secret fields never come back from `t.whatsapp.connectors.list(phone_number_id)`);
  `t.whatsapp.connectors.remove(phone_number_id, name)` unlinks it. The action names what it uses:
  `{"type": "ia", "connecteurs": ["beautygo"]}`, and `t.whatsapp.flows.validate(flow, phone_number_id)`
  refuses a connector that is unknown or not linked to that number.
- **Ready-made salon bot**: with the public key of a BeautyGo linked site,
  `flow = t.whatsapp.salon_bot(phone_number_id, beautygo_key, salon_name="Studio Azur")` links the
  `beautygo` connector and returns a full flow (welcome, services and prices, free slots, booking
  link, hand-off to the team). It stores nothing: edit it, then `flows.put`. The bot reads real
  services, prices and slots, then sends a button that opens the booking in BeautyGo; it never
  books by itself. `from technas.whatsapp import salon_flow` gives the same flow with no call.
- **Can a free message still go?** `window = t.whatsapp.reply_window("+22890123456")` gives
  `window.open` and `window.until` (UTC): WhatsApp lets a free message go for 24 hours after the
  person's last message, and Technas keeps 15 minutes of margin. Past it, only an approved template
  goes. Only a person who wrote to a number of THIS app has a window: any other number reads as
  closed, the same answer, so a key never learns whether a number exists. The number travels in the
  body, never in the address.
- **Errors** are `WhatsAppError` (`code`, `message`, `status`, `retryable`): `not_found` (the
  number is not your app's, or nothing stored for `remove`), `line_taken`, `too_large` (over
  192 KB), `invalid_flow` and `invalid_connector` (read `defects`), `invalid_request` (read `errors`), `rate_limited`,
  `unavailable`. A `phone_number_id` that is not 5 to 30 digits raises `not_found` before any call.

## Host your bot's code

> **Open to every account.** Nothing to ask Technas: create your account in the Console and
> deploy. A call that answers `unavailable` means hosting is stopped for the moment.

A flow is data. When the bot needs YOUR logic (look up an order, compute a quote, call your own
API), write a bot: Technas hosts it and runs it on each message. No server to keep up, no webhook
to receive. You write objects, never JSON:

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
    ctx.state["order"] = message.text                       # remembered for the next message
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


handle = bot.handle      # Technas calls handle(event, ctx): keep this line
```

From an empty folder to a bot that answers:

```bash
technas init suivi_commande                            # technas.json and bot.py; never replaces a file. --more: every case, commented, with tests
technas run suivi_commande --message "42"              # plays it on YOUR machine: no key, no deploy
technas check suivi_commande                           # everything deploy verifies, and nothing is sent
technas login 4821-7391-0264                           # the line shown in the Console (Developers › Keys); in a CI: export TECHNAS_SECRET=tps_test_…
technas deploy suivi_commande                          # puts version 1 in service
technas secrets set suivi_commande CLE_API < cle.txt   # the value comes on standard input, never as an argument
technas invoke suivi_commande --message "42"           # runs the version in service once, as WhatsApp would
```

`pip install` puts the `technas` command on your PATH (`python -m technas` works too).
**`technas guide` prints the whole guide in the terminal, offline** (`technas guide --json` gives
the same as data): every class, every command, every limit, every error and what to do about it.
`technas init --runtime node` writes the same bot for Node. `technas init my_menu --menu` starts from a menu.

Then put the bot in a flow, in a step that waits for free text:

```python
from technas import Technas
from technas.whatsapp import ActionType, reply_with_function

from bot import bot                                       # or its name: reply_with_function("suivi_commande")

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
pilot = next(n for n in lines.lines if n.pilot)          # test mode: the shared pilot number
t.whatsapp.flows.put(pilot.phone_number_id, flow)
```

Watch it, and go back when a version misbehaves:

```bash
technas logs suivi_commande -n 20   # the last runs: outcome, duration, what ctx.log wrote
technas versions suivi_commande
technas rollback suivi_commande     # the previous version (or: rollback suivi_commande 2)
technas deploy --track internal     # a version for your team only; then: technas promote suivi_commande --from internal
```

### The objects

| Object | What it is for |
|---|---|
| `Bot(name, fallback=…, timeout=3, timezone=Timezone.AFRICA_LOME, language=Language.FR, network=[…], sdk=False, media=False, team=Team(email="…"))` | The bot. `@bot.on_message` answers what a person writes, `@bot.on_choice("oui")` answers a button, `@bot.on_media` answers a file a person sends, `@bot.tool` is a function the AI may call. `handle = bot.handle` ends the file |
| `Message` | `.text`, `.sender` (the number), `.name`, `.choice` (the id of the button picked, or `None`), `.id`, `.country`, `.language`, `.channel` (`Channel.WHATSAPP`), `.media` (a `Media`, or `None`), `.media_refused`, `.reply_to` (the message answered: `.id`), `.location` (`.latitude`, `.longitude`) |
| `Reply` | `Reply.text("…")`, then chain `.text(…)`, `.link(text, button=…, url=…)`, `.choices(question, Choice(YES, "Oui"), Choice(NO, "Non"))` (or, shorter, `oui="Oui", non="Non"`), `.handoff("…")` (hands over to your team, which is told by e-mail, and the bot stays silent for this person: see "The hand-off" below); files by their address: `.image(url, caption=…)`, `.document(url, name=…, caption=…)`, `.audio(url)`, `.video(url, caption=…)`; `.quote(message)` answers one message in particular. A handler may also return a plain `str` |
| `Context` | `ctx.secret("CLE_API")`, `ctx.state` (the memory of the conversation: a dict you change in place, kept one day), `ctx.now()` (the time it is for the person; everything else on the server is UTC), `ctx.timezone`, `ctx.log(…)`, `ctx.remaining()`, `ctx.technas` |
| `ToolResult(content, links=(Link(…),))` | What a tool returns when it also sends buttons. `content`: a dataclass of yours, a `dict`, a `list` or a `str`. Otherwise a tool returns one of those directly |

A tool is declared by its signature: the name of the function is the name of the tool, the first
line of the docstring is its description, each parameter is typed (`str`, `int`, `float`, `bool`,
`Optional[…]`, `Literal["a", "b"]`; a default makes it optional) and described by a `name: text`
line of the docstring. Limits are checked when you build the object, with a sentence that says
what to do: `ReplyError`, `ToolError`, `StateError`, `MissingSecret`, `MediaError` (all `BotError`).

Five things to know before you write:

- **The name** (`Bot("suivi_commande")`) is how the bot is called on your account: the name you give
  to `technas deploy`, `invoke`, `logs` and `remove`, and the one a flow names (`"fonction": "<name>"`,
  `"fonctions": [...]`). The people who write to the bot never see it. A bot, its secrets and its
  memory are kept under your account and this name: change it and deploy, and you create ANOTHER
  bot, while the old one stays in service with its secrets and its memory.
- **`timeout`** is how long one answer may take, in seconds: you choose, from 1 to 30. Past it, the
  person gets the fallback. If the bot has at least one tool called by our AI (`@bot.tool`), the most
  you can choose is 6, for the whole bot (messages included): the AI is waiting for the tool during
  a live conversation. `technas check` refuses a greater value and says the one to write.
- **Constants, not strings**: `from technas.bot import Timezone, Language`, then
  `Timezone.AFRICA_LOME`, `Timezone.EUROPE_PARIS` (every IANA zone), `Timezone.UTC`, `Language.FR`,
  `Language.FR_FR`. Prefer a city, it follows summer time; `Timezone.offset(hours=1)` is a fixed
  distance from universal time (whole hours, -12 to +14) and never moves. A `zoneinfo.ZoneInfo`
  works too. A string is still accepted, and an unknown one is refused by `technas check` with the
  closest constant. Do the same with your own words: the steps of the memory, the ids of the
  buttons, the names of the secrets, `Model.FAST` for the AI model, and, with calls and the AI, why a
  call ended (`call.reason`), why the AI did not answer (`message.reason`) and the names of the tools
  you guard: `technas init --more` writes them as `CallEndReason.SILENCE`, `UnknownReason.UNKNOWN`,
  `Tools.ORDER_STATE`.
- **The texts of a reply reach the person in ONE message**, in the order written, a blank line between them:
  `Reply.text("A").text("B")` sends one message. For one message per text, ask for it:
  `Reply.text("A").text("B").with_bubbles(Bubbles.PER_TEXT)` sends two, each one billed by Meta and counted in
  your envelope. For two lines without a blank one, write one text with a line break: `Reply.text("A\nB")`. A `Reply` never changes: each call gives back a new one.
- **A bot can be several files and folders**: the whole folder is packed. Put a folder next to
  `bot.py` and import it (`from boutique.livraison import delivery_fees`); for Node, import your files
  with a relative path (`import { deliveryFees } from "./boutique/livraison.mjs"`). `technas init --more` shows it,
  in a bot named `mon_bot_exhaustif`.

Tests need no key and no network:

```python
from bot import bot

turn = bot.test_message("42")                                   # .reply, .state, .logs
assert turn.reply.texts[0] == "Commande 42 : en préparation." and turn.state == {"order": "42"}
turn = bot.test_message(choice="oui", state=turn.state)          # the next message of the same person
assert bot.test_tool("etat_commande", numero="42").content["etat"] == "en préparation"
```

### Files, a reply to one message, a place

A photo, a voice note, a video, a document or a sticker a person sends arrives in `@bot.on_media`.
The bot sends files too, answers one message in particular, and reads the place a person shares:

```python
from technas.bot import Bot, Context, MediaKind, Message, Reply

bot = Bot("accueil")
MENU, PRICES = "https://example.com/menu.jpg", "https://example.com/tarifs.pdf"


@bot.on_media                                             # a photo, a voice note, a video, a document
def received(message: Message, ctx: Context) -> Reply:
    media = message.media                                 # .kind, .mime, .size, .name, .expires_at
    if media.kind == MediaKind.AUDIO:
        return Reply.text("Pouvez-vous me l'écrire ?").quote(message)
    data = media.download(timeout=ctx.remaining())        # its bytes, as long as its link lives (15 minutes)
    return Reply.text(f"Bien reçu : {len(data) // 1024} Ko.").quote(message)      # answers that very message


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.location:                                  # the person shared a place
        return Reply.text(f"Noté : {message.location.latitude}, {message.location.longitude}.")
    reply = Reply.image(MENU, caption="Le menu").document(PRICES, name="tarifs.pdf")
    return reply.quote(message.reply_to) if message.reply_to else reply    # the message the person answered


handle = bot.handle
```

- **Receiving.** `message.media` is a `Media`: `.kind` (`MediaKind.IMAGE`, `AUDIO`, `VIDEO`,
  `DOCUMENT`, `STICKER`), `.mime`, `.size` (bytes), `.name` (a document), `.expires_at`, and
  `.download()`, which gives the bytes. `message.text` is the caption. Technas keeps a received file
  24 hours, and its link lives 15 minutes: download it when the message arrives; later, `download()`
  raises `MediaError`. Never log `media.url`: the link opens the file. A file heavier than 16 MB does
  not arrive: the message does, in `@bot.on_message`, with `message.media` at `None` and
  `message.media_refused` at `MediaRefused.TOO_LARGE` (`MediaRefused.UNAVAILABLE` when it could not be
  read or stored).
- **Only if you ask.** Files reach a bot that has an `@bot.on_media`, or that was created with
  `Bot(…, media=True)` (they then arrive in `@bot.on_message`). Without either, nothing changes:
  Technas does not keep the files people send to a bot that does not read them.
- **Sending.** `Reply.image(url, caption=…)`, `.document(url, name=…, caption=…)`, `.audio(url)`,
  `.video(url, caption=…)`: the address is `https://`, 3 files at most in a reply, a caption of 1,000
  characters at most (none for an audio). `Say(…)` takes the same four during a call.
  `.sticker(url)` sends a WebP file of 512 × 512 (100 KB at most, 500 KB when it moves), without caption;
  it is opened account by account, and leaves as an image on Instagram and Messenger. A file the bot
  would build itself (bytes, not an address) cannot be sent yet: put it online first.
- **Answering one message.** `Reply.text("…").quote(message)` shows the first message of the reply
  as an answer to that message; `quote` also takes `message.reply_to` or an id you kept. One quote per
  reply. `message.reply_to.id` is the message the person answered, when they answered one.
- **The channel.** `message.channel` says where the person wrote: `Channel.WHATSAPP` unless the bot
  declares others. See "Instagram and Messenger" below.

#### Instagram and Messenger

```python
bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER])
```

That line is the whole change: the direct messages of the Instagram account and of the Facebook page reach the
same `@bot.on_message`, `@bot.on_media` and `@bot.on_choice`, and the same `Reply` answers them. Technas opens
these channels account by account; until then `technas deploy` refuses the manifest and says so.

What a channel does not have is replaced, never dropped. `turn.fallbacks` lists it before anyone sees it:

```python
turn = bot.test_message("menu", channel=Channel.INSTAGRAM)
print(turn.fallbacks)      # ("Instagram has no list: the 5 choices are quick replies, also written in the text…",)
```

or `technas run . --message menu --channel instagram`.

| In your `Reply` | WhatsApp | Instagram | Messenger | Telegram (not open yet) |
|---|---|---|---| --- |
| a long text | one message | several, 1,000 bytes each | several, 2,000 characters each | several, 4,096 characters each |
| `*bold*`, `_italic_` | shown | marks removed | marks removed | shown |
| 1 to 3 choices | buttons | buttons | buttons | buttons |
| 4 to 10 choices | a list | quick replies, also written in the text | quick replies | buttons, one a line |
| a link | a button | a button | a button | a button |
| a caption | under the file | a message right after | a message right after | under the file up to 1,024 characters |
| a document | any | PDF; else its address in a text | any | any |
| `.quote(message)` | yes | yes | sent without the quote | yes |

There, `message.sender` is an id (`instagram-…`, `messenger-…`), never a phone number, and `message.country` is
`None`. Not available there: voice calls, `@bot.on_status`, referral links and limits by country.
`technas handback` and `technas profile` take that id. As on WhatsApp, nothing leaves after the 24 hours that follow the
last message of the person.

##### Technas Chat

```python
bot = Bot("accueil", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
```

The same bot answers on Technas Chat (chat.technas.fr): same `@bot.on_message`, `@bot.on_media` and `@bot.on_choice`,
same `Reply`. `message.channel` is `Channel.TECHNAS_CHAT`, the event `EventType.TECHNAS_CHAT_MESSAGE`
(`technas_chat.message`).

- A person there is their account: `message.sender` is `tc-` then a UUID (`tc-0b6e4f1a-2c3d-4e5f-8a9b-0c1d2e3f4a5b`),
  never a phone number, and `message.country` is `None`. Ask for the number or the country when you need it.
- A text takes 4,000 characters, bold and italic are shown, up to 10 buttons, a list up to 30 choices, a caption up to
  1,000 characters, any document, quotes. A sticker leaves as an image.
- No 24-hour window. Not available there: `@bot.on_status`, voice calls, Telegram Stars.
- Try it: `bot.test_message("menu", channel=Channel.TECHNAS_CHAT).fallbacks`, or
  `technas run . --message menu --channel technas_chat`.

###### Groups (0.91.0)

```python
from typing import Optional

from technas.bot import Addressed, Bot, Channel, Context, GroupChat, Message, Reply

bot: Bot = Bot("dodokpo", channels=[Channel.WHATSAPP, Channel.TECHNAS_CHAT])
bot.group_chats()                      # once: this bot also answers in the groups of Technas Chat


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    group: Optional[GroupChat] = message.group
    if group is None:                  # a private conversation, as before
        return Reply.text("Bonjour !")
    if group.addressed is Addressed.MENTION:
        return Reply.text(f"{message.name}, voici le défi de « {group.name} » ({group.size} personnes).")
    return Reply.text("Bien noté.")
```

Off unless the bot writes `bot.group_chats()`: the manifest then lists `EventType.TECHNAS_CHAT_GROUPS`
(`technas_chat.groups`, asked for, never received). On Technas Chat only; the other channels do not offer groups to
bots, and nothing changes there.

- In a group the bot receives ONLY what is written to it: a message that names it (`Addressed.MENTION`), an answer
  to one of its messages (`Addressed.REPLY`), a tap on one of its buttons (`Addressed.CHOICE`). The rest of the
  conversation never reaches it.
- `message.group` is a `GroupChat`: `.id` (`tcg-` then a UUID), `.name`, `.size` (people, the bot aside),
  `.addressed`. `None` in a private conversation. `message.sender` and `message.name` are the person who wrote.
- The answer goes to the group, quoting the message of that person. `ctx.state` is the state of the GROUP, shared by
  its members, one turn at a time; the profile and the limits are those of the person who wrote. Technas says who
  wrote and where: the code never does.
- Try it:
  `bot.test_message("@dodokpo défi", channel=Channel.TECHNAS_CHAT, group=GroupChat(name="Classe B1", size=12))`.
  Not open on every Technas yet: where it is not, a bot that declares it is refused at deploy.

###### In a group: a private answer, silent buttons, a message replaced (0.94.0)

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
        return sent                                   # already private: nothing changes
    return sent.privately(notice=f"{message.name}, ton attestation t'attend en privé.")


@bot.on_choice("start")
def start(message: Message, ctx: Context) -> Reply:
    group: Optional[GroupChat] = message.group
    if group is not None and not group.sender_is_admin:
        return Reply.text("Demande à un admin du groupe.")
    question: Reply = Reply.choices("Question 3 : « marché » ?", a="market", b="shop", silent=True)
    return question.keep(QUESTION).close_group()      # only the bot writes until .open_group()


@bot.on_choice("a")
def answered(message: Message, ctx: Context) -> Optional[Reply]:
    ctx.state["answers"] = int(ctx.state.get("answers", 0)) + 1
    if not ctx.can_update:                            # WhatsApp, Telegram: a message cannot be replaced
        return Reply.text("Noté.")
    ctx.update(QUESTION, Reply.text(f"Question 3 : {ctx.state['answers']} ont répondu."))
    return None                                       # the update is the whole answer
```

- **A private answer.** `reply.privately(notice="…")` sends what the reply holds SO FAR to the person who just
  wrote, in their private conversation with the bot, and to them only; what you chain after it goes to the group
  (`Reply.text("Tes erreurs : 3, 7.").privately().text("Podium : Awa, Koffi.")`). `notice` (200 characters) is the
  sentence the group reads in its place; without it Technas writes a short one, never a silent private message.
  You say WHERE, Technas knows WHO: nothing takes a person, a number or a group. `reply.audiences` holds one
  `Audience.GROUP` or `Audience.PRIVATE` per part. `message.group.can_reach_privately` says whether that person
  already has a private conversation with the bot; when not, Technas first shows them, in the group, a button only
  they can tap (« Recevoir en privé », valid for 24 hours): the content arrives only then. So write a `notice` that
  says the content is WAITING ("your answer is waiting for you in private"), never that it has already been sent
  ("I sent it to you"): the sentence is then true in both cases.
- **An answer only the person sees, in the group** (0.97.0). `reply.only_to_sender()` shows what the reply holds SO
  FAR at its place in the conversation of the group, to the person who just wrote, marked « Visible par toi seul ».
  The other members do not receive it. What you chain after it goes to the group. Its buttons are silent, it sends no
  notification and cannot be kept: for a certificate or a receipt, prefer `.privately()`. Where it cannot be shown
  (`message.group.can_show_to_sender` is not `True`), it leaves in private, never to the group; `notice="…"` is the
  sentence the group reads in that case. In a try: `GroupChat(…, can_show_to_sender=True)`, `turn.reply.to_sender`.

  ```python
  from technas.bot import Bot, Channel, Context, Message, Reply

  bot: Bot = Bot("quiz", channels=[Channel.TECHNAS_CHAT])
  bot.group_chats()


  @bot.on_message
  def answer(message: Message, ctx: Context) -> Reply:
      mark: Reply = Reply.text("14 sur 20. Revois le passé simple.")
      return mark.only_to_sender()
  ```
- **Who may start.** `message.group.sender_is_admin`: said by Technas, never guessed.
- **A silent button.** `Reply.choices("…", a="A", b="B", silent=True)`: a tap reaches the bot
  (`Addressed.CHOICE`) and writes nothing in the group.
- **The group closed.** `Reply.close_group()` and `Reply.open_group()`, alone or chained: the bot alone writes in
  between. Only in a turn whose author is an admin; elsewhere nothing is closed and `technas logs` says so.
- **A message replaced.** `reply.keep(Handle("question-3"))` names the first message of a reply;
  `ctx.update(Handle("question-3"), Reply.text("…"))` replaces it later with ONE text or one question (5 per turn;
  Technas keeps 20 handles per conversation, 24 hours). `ctx.can_update` is `True` on Technas Chat only: elsewhere
  a try refuses `ctx.update` with a sentence, and in service nothing is sent, one line is logged, the turn goes on.
- **The same code everywhere.** Outside a group (a private conversation, WhatsApp, Telegram…) `.privately()`
  changes nothing, a silent button is an ordinary one, nothing is closed, nothing is kept: no exception, nothing
  to branch on but `ctx.can_update`.
- **Try it:** `turn = bot.test_message("@dodokpo attestation", channel=Channel.TECHNAS_CHAT,
  group=GroupChat(name="Classe B1", size=12, sender_is_admin=True, can_reach_privately=True))`, then
  `turn.reply.private` and `turn.reply.group` (each a `Reply`), `turn.reply.notice`, `turn.reply.silent`,
  `turn.reply.closes_group`, `turn.reply.kept`, `turn.updates`.
- A group answers 30 turns per hour: `Limit.GROUP_TURNS_PER_HOUR`.
- Silent buttons have limits of their own: 60 per hour and per person (`Limit.GROUP_TAPS_PER_PERSON_HOUR`), 20,000 per day
  for your account (`Limit.GROUP_TAPS_PER_DAY`), fewer if the code of your bot is slow. They do not count as messages.

###### The call of a group: who is there, who speaks, whose turn it is (0.95.0)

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

Technas says who is in the call (`call.participants`) and who just spoke or typed (`turn.speaker`): the code never
does. The bot hears ONE person at a time: the admin who invited it first, then whoever `Say(…).listen_to(participant)`
names; `Say(…).listen_to_nobody()` hears nobody, and the keys of everyone always reach `@bot.on_call_keys`.
No camera leaves a group call, not even the one of the admin who invited the bot: `Participant.camera` is `False`,
`@bot.on_call_video` receives nothing, and `bot.call_stream` gives the sound of that admin only, never of the others.
`CallEnd.participants` carries the `turns` of each person. In a call with one person and on every other channel,
`group` is `None`, `participants` is empty, `speaker` is `None` and `.listen_to(…)` is ignored: the same code serves
everywhere. Off unless the bot writes `bot.group_calls()` (with `bot.group_chats()` and `@bot.on_call_speech`): the
manifest then lists `EventType.TECHNAS_CHAT_GROUP_CALLS`. Not open on every Technas yet: where it is not, a bot
that declares it is refused at deploy.

Each person pays for their own turns. In a turn of a group call (`@bot.on_call_speech`, `@bot.on_call_keys`),
`ctx.credits` and the limits are those of `turn.speaker`, not of the admin who invited the bot: a
`ctx.credits.charge(…)` spends the speaker's free uses and balance, and `ctx.credits.packs_reply()` offers packs to
that person. What the turn writes (`Say(…).text(…)`, `.link(…)`) goes to the speaker, in their private chat with the
bot, never to the group. A speaker who has no private chat with the bot yet gets a « Recevoir en privé » button in the
group, for them only (valid for 24 hours): the content arrives when they tap it. `@bot.on_call_start` and
`@bot.on_call_end` have no speaker: there, credits and writings are those of the admin who invited the bot. When a
person has no credit left, say it aloud and hand over: `Say("…").text(how_to_top_up).listen_to(turn.next_participant())`.

##### Connect an account with a link

The owner of an Instagram account, of a Facebook page or of a WhatsApp number opens a link, accepts on the page of
Meta, and the bot answers the messages of that account. You ask for the link, they open it:

```python
from technas.bot import Channel
from technas.functions import ChannelLinkResult, parse_channel_return

link = t.functions.channels.link("accueil", Channel.INSTAGRAM, return_url="https://example.com/connected")
print(link.url, link.expires_in)                     # send link.url to the owner of the account

channel, result = parse_channel_return(request_url)  # on your return page: ?channel=instagram&result=connected
if result is ChannelLinkResult.CONNECTED:
    accounts = t.functions.channels.list("accueil")  # ConnectedAccount: channel, account, name, open, connected_at…
```

or `technas channels connect accueil instagram --return-url https://example.com/connected`, then `technas channels
list accueil`.

- `return_url` is a page of yours, in `https://` (`http://` for localhost only), with no query and no fragment. It
  must be on the list of your app in the Technas Console (app › API access › return URLs); otherwise the call
  raises `FunctionsError` `return_url_not_allowed`. `expires_in`: 300 to 86,400 seconds.
- The return page receives `?channel=<instagram|messenger|whatsapp>&result=<…>`. Anyone can open that address: it proves
  nothing. `t.functions.channels.list(name)` says what is really connected.

| `result` | What happened |
|---|---|
| `connected` | The account is connected: the bot answers its messages |
| `refused` | The person said no on the page of Meta |
| `missing_permission` | The person left out a permission the bot needs: they open a new link and leave every permission on |
| `choose_one_page` | The person ticked several Facebook pages: they start again with a new link and tick only one |
| `choose_one_number` | WhatsApp: the person has several numbers and none was chosen: they open a new link and choose one |
| `already_has_number` | WhatsApp: this app already has a number of its own: disconnect it first |
| `two_step_pin` | WhatsApp: the number has a two-step verification code: the person turns it off in WhatsApp Manager, then opens a new link |
| `taken` | This account already answers for another customer, or with another `reference` |
| `error` | The connection failed on the way: the person opens a new link |

The bot can hear it. Nobody wrote, so the handler returns `None` and nothing is sent to anyone:

```python
@bot.on_channel_connected
def connected(connected: ChannelConnected, ctx: Context) -> None:
    ctx.log(f"connected on {connected.channel}: {connected.account_name} ({connected.account_id})")
```

Try it here with `bot.test_channel_connected(Channel.INSTAGRAM, account_id="17841400000000001",
account_name="salon.awa")`, or `technas run . --channel-connected instagram`. The bot needs `Channel.WHATSAPP`,
`Channel.INSTAGRAM` or `Channel.MESSENGER` in its `channels`, and one `@bot.on_channel_connected` at most.

Connecting with a link opens account by account: `FunctionsError` `channel_link_unavailable` means it is not open
yet for this channel. Until Meta has approved it, only the accounts that have a role on the app can accept the link.

**One bot, one account per customer** (0.98.0). Give each link the id of your customer, and one bot answers for all of
them without ever mixing two:

```python
link = t.functions.channels.link("accueil", Channel.INSTAGRAM, return_url="https://example.com/connected",
                                 reference="pro-42")

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.receiver is None or is_paused(message.receiver.reference):   # "pro-42"
        return Reply.silence()                                              # nothing is sent, on purpose
    return Reply.text(answer_of(message.receiver.reference, message.text))
```

- `reference`: 1 to 64 characters among `A-Z a-z 0-9 _ -`, an id of yours, never a name or a phone number. It comes back
  in `message.receiver.reference`, `connected.reference` and `ConnectedAccount.reference`, never in an address.
  `message.receiver.id` is the account at Meta. Instagram and Messenger only: elsewhere `message.receiver` is `None`.
- The memory (`ctx.state`, `ctx.profile`) and the silence after a reply of the team belong to one account.
- `quiet_after_team_reply=timedelta(minutes=60)` (0.99.0): when the owner answers a person themselves, on Instagram or
  Facebook, the bot stays silent for that person this long (0 to 24 h). Without it, a new account has 0: the bot is never
  silent. On an account already connected: `t.functions.channels.set_quiet_after_team_reply("accueil",
  Channel.INSTAGRAM, account, timedelta(minutes=60))`. In a terminal: `--quiet-after-team-reply 60`.
- An account already connected with another reference is refused (`TAKEN`), nothing changes. `t.functions.channels.disconnect(
  "accueil", Channel.INSTAGRAM, account)` first: `True` when it was connected to this bot. In a terminal: `--reference`, and
  `technas channels disconnect accueil instagram <account>`. Connected again with another reference, it starts from nothing.
- `Reply.silence()`: the person receives nothing, not even the `fallback`, and in a private conversation the message is not
  counted in your envelope (the compute of the run is). Returning `None` by mistake is still an error.
- Try it: `bot.test_message("Bonjour", channel=Channel.INSTAGRAM, receiver=Receiver("17841400000000001", reference="pro-42"))`.

**A WhatsApp number of the customer** (0.96.0). `Channel.WHATSAPP` in the same call: the owner chooses their business
and their number in the window of Meta, and your bot answers there. The number, the WhatsApp account and the card are
theirs: Meta bills them, so these messages are not counted in your credits or in your envelope. Compute and AI are, as
usual. One number per app: for several customers, one app each. A number still used in the WhatsApp Business app on a
phone, and voice calls on that number, do not work yet. When the owner disconnects it, the bot goes silent there and nothing leaves from another number.

Two common cases, with what already exists. A photo of a receipt, kept at your own API, then
acknowledged under the person's message; a voice note, written down by our AI and answered by
`answer` above as if it had been written (`ctx.technas` needs `Bot(…, sdk=True)`; the transcription
is paid with your AI credits):

```python
import dataclasses

from technas.bot import Context, Language, MediaError, MediaKind, Message, Reply

# the bot above, created with Bot("accueil", sdk=True, network=["api.example.com"])
@bot.on_media
def received(message: Message, ctx: Context) -> Reply:
    media = message.media
    try:
        data = media.download(timeout=max(0.2, ctx.remaining() - 0.5))
    except MediaError:
        return Reply.text("Je n'arrive pas à lire ce fichier. Pouvez-vous le renvoyer ?").quote(message)
    if media.kind == MediaKind.IMAGE:                     # a receipt: Technas erases it after 24 hours, keep it
        number = keep_receipt(data, media.mime, ctx)      # your own API (urllib, httpx…), with ctx.secret("…")
        return Reply.text(f"Reçu enregistré (n° {number}). Merci, nous le vérifions.").quote(message)
    if media.kind == MediaKind.AUDIO:                     # a voice note: written down, then answered as a text
        heard = ctx.technas.speech.transcribe(data, filename=media.name or "note.ogg", content_type=media.mime,
                                              language=Language.FR)
        return answer(dataclasses.replace(message, text=heard.text, media=None), ctx)
    return Reply.text("Bien reçu.").quote(message)
```

`technas init --more` shows both, with what to answer when the API or the transcription fails, and
their tests (a stand-in for the API and for `ctx.technas`: nothing leaves your machine). Never log what
a voice note says: it is the person's message.

Try it with a file of your machine, which never leaves it:

```python
turn = bot.test_media("photo.jpg", "Ma facture")                 # the second value is the caption
assert turn.reply.quoted == "essai"                               # the id test_media gives the message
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

`technas invoke` takes the same options; its `--media` is an `https://` address the hosted bot can
read. In `technas chat`, `/media ./photo.jpg Ma facture` sends a file. `technas check` adds the row
`media        received (kept 24 h, link valid 15 min)`.

### Take a payment in a bot, whatever the channel: `technas.sales` (0.69.0)

Say what you sell and whether it is digital. The SDK and Technas choose the means, or refuse with a reason: the same
answer on your machine, in production, in Python and in Node.

| What you sell | Telegram | WhatsApp | Instagram, Messenger |
|---|---|---|---|
| Digital (`Kind.DIGITAL`): credits, a lesson, a file | Telegram Stars | refused | refused |
| An object (`Kind.OBJECT`) or an appointment (`Kind.APPOINTMENT`) | Technas Pay | Technas Pay | Technas Pay |

**A digital product, in Telegram Stars.** `@bot.on_paid` runs once per payment: deliver there.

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

**On a channel that refuses**, `.reply` is a short sentence without a price, and `.reason` says why
(`RefusalReason.DIGITAL_NOT_ALLOWED`, `STARS_OFF`, `SHARED_BOT`, `NO_STAR_PRICE`, `NO_PAYMENT_PAGE`, `UNKNOWN_PRODUCT`).
`ctx.sales.products` lists only what this person can pay for here.

**An object or an appointment**, with the page of Technas Pay (card, mobile money):

```python
def order(ctx: Context, customer) -> Reply:
    payment = ctx.technas.pay.payments.create(amount=5000, currency=Currency.XOF, reference="order-42", customer=customer)
    return ctx.sales.request("book", payment=payment, button="Pay").reply
```

**Credits**: give the pack a price in Stars, `Pack(100, cfa=500, eur=0.99, stars=77)`. On Telegram the
packs, the invoice and the credit are then handled for you, once per payment, and a refund takes the pack back.

**Credits, in Technas Chat (chat.technas.fr).** The same packs, with their `cfa` (mobile money) and `eur` (card) prices:
nothing to add when the bot declares `Channel.TECHNAS_CHAT`. The person opens « Top up » in their private conversation with the bot,
picks a pack and pays on Technas Pay; the money goes to your Technas Pay account. Technas credits the pack once the payment
is confirmed, once per payment, and a full refund takes it back. `@bot.on_paid` receives the sale (`sale.amount`,
`sale.currency`; `sale.stars` is 0). Technas opens this account by account: until then `ctx.credits.checkout` gives a payment link,
as before. Cards are not open to outside developers there yet: give every pack a `cfa` price, a pack with only `eur` is not
shown. The buyer stays anonymous to you: the Console shows a buyer reference, with no name or e-mail. On the web only for now:
the mobile app shows no payment. **Real payments are not open yet.** Until then your testers alone see the button, no money moves, and
`ctx.sales.test` is true: a bot in trial receives the sale with `sale.test`, a bot open to everyone receives nothing, so a test
never gives real credits. Try it: `bot.test_paid("credits_pack_100", sender="tc-…")`.

**Outside the bot**: the switch, the history, the receipt (a PDF), the refund.

```python
from technas import Technas

t = Technas()
t.functions.sales.open("tutor")                      # selling in Stars is off until you say so; close() stops it
page = t.functions.sales.history(bot="tutor")        # page.items, page.next_cursor
pdf = t.functions.sales.receipt(page.items[0].id)
t.functions.sales.refund("tutor", page.items[0].reference)      # @bot.on_refunded runs
```

**Without money**, on your machine: `bot.test_message("exam", channel=Channel.TELEGRAM)`, `bot.test_paid("exam")`, `bot.test_refunded("exam")`.

- Stars are not euros received. They stay on the balance of **your** Telegram bot, and leave through Fragment. Technas Pay
  lists them apart (currency `XTR`) and never adds them to your balance.
- Technas opens Stars account by account: until then `open` answers `stars_not_available` and the bot refuses politely.
  A bot reached through the shared Telegram bot of Technas cannot sell in Stars: connect your own Telegram bot.
- Technas checks again when the reply leaves: code that builds the answer by hand gets the same refusal.
- Telegram requires a contact for payments and terms of sale: Technas answers `/paysupport` and `/terms` with yours.

### One person, one account on every channel: `bot.link_accounts`, `ctx.account` (0.68.0)

A person who writes on WhatsApp and on Telegram is two people for your code, until they link the two themselves. Your bot
proposes it, Technas does the rest: a code here, written to the same bot on the other channel, confirmed there; every
channel of the account is told and can cancel for 24 hours. Your code never sees the link code.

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

`ctx.account.id` (`acc_…`) is the same on every linked channel: use it as a key in your own database. Technas opens linking bot by
bot: until then `ctx.account.available` is `False` and `propose_link()` answers `False`. That is not the same as « not linked ».

The code works once, for 10 minutes, on another channel, five tries an hour. A channel belongs to one account at a time.
A channel linked less than 24 hours ago can only remove itself. « It wasn't me » also removes what came in through the channel it
cancels. After 90 days without a word from a channel, its link sleeps until a new code. What you keep under `ctx.account.id` is
shared with every channel of the account, the newest one included: keep nothing sensitive there during the first 24 hours.
The link is yours alone: another customer's bot sees another id. Technas never gives your bot the number or the id of the
other channel; if you store `ctx.account.id` next to each sender, you can match them yourself, so tell the person.

`ctx.profile` and `ctx.state` stay those of each channel; the credits of `bot.credits` become one balance 24 hours after the link (0.92.0, see Credits). The whole journey, on your machine:

```python
from technas.linking import LinkAnswer
from technas.bot import Channel

play = bot.test_linking()
code = play.write("link my accounts", on=Channel.WHATSAPP).code
assert play.write(code, on=Channel.TELEGRAM).answer is LinkAnswer.ASKED
assert play.confirm(on=Channel.TELEGRAM).answer is LinkAnswer.LINKED
assert play.account(on=Channel.WHATSAPP).id == play.account(on=Channel.TELEGRAM).id
```

**Manage everything in one line** (0.70.0). `ctx.account.manage()` opens the screen of Technas: the linked channels, « link another »,
« unlink » for each, within the buttons each channel allows.

```python
from technas.bot import AccountChange, AccountChangeKind

@bot.on_choice("accounts")
def accounts(message: Message, ctx: Context) -> Reply:
    return Reply.text("Your accounts:" if ctx.account.manage() else "Not open yet.")

@bot.on_account_change
def changed(change: AccountChange, ctx: Context) -> None:
    ctx.profile["account"] = change.account_id if change.kind is AccountChangeKind.LINKED else None
```

`ctx.account.unlink(Channel.TELEGRAM)` removes another channel (a lost phone), `ctx.account.unlink_all()` all the others: Technas asks to confirm,
then tells the channel that left when a free message may still reach it. The channel where the person writes keeps the account.
`@bot.on_account_change` receives each conversation that joined or left an account, once, and a second time when your code fails. Nothing is
sent. In a test: `play.unlink(Channel.TELEGRAM, on=…)`, then `play.confirm(on=…).changes`.

### Packages, and the whole SDK in the bot

On the server: Python 3.13 (Node 22), Linux x86_64, 128 MB. The server installs nothing:
`technas deploy` (and `check`) install your `requirements.txt` INTO the archive, as ready-made
wheels for the server, whatever your own machine is. The result is kept in `.technas/deps/` until
the file changes (`--no-cache` installs again); your folder is never modified. A package with no
wheel for Linux x86_64 and Python 3.13 is refused with its name. If a private index named in the pip
configuration of your machine does not answer, run `PIP_CONFIG_FILE=/dev/null technas deploy …`. `technas run` uses the packages of
your own environment. For a Node bot, `node_modules` leaves with the code.

`Bot(…, sdk=True)` puts the whole `technas` package in the archive, and `ctx.technas` is the SDK
already connected:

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

`technas deploy` then stores the key it deploys with as the secret `TECHNAS_SECRET` of the bot and
says so in one line (`--no-key` leaves it to you; the value is never shown). Each call to a Technas
service from the bot counts as a call of your account: same quotas, same credits. Locally,
`technas run` gives `ctx.technas` the `TECHNAS_SECRET` of your terminal (use a `tps_test_…` key), and
a test gives a stand-in: `bot.test_message("payer", technas=fake)`.

### Two ways to use it in a flow

- **Your code answers**: `reply_with_function(bot)`. No model is called and no AI credit is spent.
- **The AI answers and calls your tools**: `ai_with_functions(bot)`. The model sees each `@bot.tool`
  as `fn__<tool>` (here `fn__etat_commande`).

### The fallback: never silent

If the code crashes, takes too long or answers wrong, the person receives the `fallback` of the bot
(Technas has a default sentence), and the run shows in `logs` with its outcome (`crash`, `timeout`,
`memory`, `invalid_response`). The bot does not stay mute.

### The hand-off: your team takes over

`Reply.handoff("…")` gives the conversation to your team. So do `Say("…").handoff()` during a call,
a `humain` action of a flow, and the Technas AI when it does not know what to answer. Then, exactly:

1. **The person receives the sentence** of the hand-off.
2. **Your team is told**, by e-mail and/or on WhatsApp, at the contacts the bot declares:
   `Bot(…, team=Team(email="team@example.com", whatsapp="+22890000000"))`. The notice gives the
   first name and the number of the person, what they wrote, a link to answer them on WhatsApp, and
   how to give the conversation back. 30 e-mails an hour per account at most. **Without `team`, the
   e-mail goes to the owner of the account**: the address they use to sign in to the Technas Console
   (later, the chat of the Console too). Declare `team` anyway, with a mailbox your team reads: the
   owner is not always the one who answers your customers. The hand-offs are also listed by
   `technas handoffs`.
3. **The bot stays silent for THIS person** (the others are not touched) for `silence`
   (2 hours by default; `timedelta(0)`: never silent), or until your team gives the conversation back. What the
   person writes meanwhile is kept (20 messages) and sent to your team by e-mail.
   Right after the hand-off the person receives a "Continuer ici" button, in their language (the
   `langue` of their profile, else the `langue` of the bot): it gives the conversation back to the
   bot at once, and your team stays told. 
4. **The bot answers again** when your team gives the conversation back
   (`technas handback +22890000001`), when the person picks "Continuer ici", or by itself after
   `silence`.

`Team` takes one contact or two, at least one: `email`, `whatsapp` (digits only, 8 to 15, a `+` in
front if you like; checked when the object is built, `BotError` otherwise), and
`notify=Notify.BOTH` (the default: both ways) or `notify=Notify.FIRST` (the first that works:
WhatsApp first, else the e-mail). `silence` sets how long the bot stays silent after a hand-off:
a `datetime.timedelta` from 0 to 24 hours, to the minute (`silence=timedelta(minutes=30)`). A
number or a text is refused (`BotError`), and so are extra seconds. Left out: the default of
Technas, 2 hours. `timedelta(0)`: your team is told, but the bot is never silent for this person.

- **WhatsApp only goes out when its 24 h window is open** between the number of your team and the
  line of the bot. Otherwise the notice goes by e-mail. Each day the bot sends the number of your
  team a summary of the hand-offs and asks for an answer (one word is enough) to keep the window open.
- **Your team answers where it is told.** It answers the e-mail of the notice, or quotes the notice
  on WhatsApp: the bot sends the answer to the person ("Réponse de l'équipe : …") and takes the
  conversation back. The wa.me link of the notice also lets your team write to the person from its
  own number.

When nobody can be told (no `team` and no owner to write to), there is no hand-off. The Technas AI
does not say it passes the question on: it says it does not have the answer, and the person can ask
something else. A `Reply.handoff` of your code still sends its sentence as it is, but the bot does
not go silent.

A failure is not a hand-off. When the code crashes or is too slow, the person receives the
`fallback` and your team is told by the same e-mail (it says "a failure"), but the bot does not go
silent: the next message is played again. Voice calls are still answered during the silence: only
written messages wait for your team.

```python
from datetime import timedelta

from technas.bot import Bot, Notify, Team

bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.",
          team=Team(email="team@example.com",        # one address; a shared mailbox reaches several people
                    whatsapp="+22890000000",         # told on WhatsApp when its 24 h window is open
                    notify=Notify.BOTH,              # or Notify.FIRST: WhatsApp first, else the e-mail
                    silence=timedelta(minutes=30)))  # silent 30 min after a hand-off (timedelta(0): never)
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

`technas check` and `technas deploy` say who is told (the row `team`: the address, or, in yellow,
`none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads`;
with a number: `team@example.com · +22890000000 (WhatsApp when its 24 h window is open), both`; then
`, silent 30 min` or `, never silent` when `silence` is declared). `technas run` and
`technas invoke` say, under a hand-off, what happens next in production, and `technas chat` plays
it: after a hand-off the bot is silent, and `/handback` gives the conversation back to it. From code:

```python
from technas import Technas
from technas.functions import HandoffBy

t = Technas()
handoffs = t.functions.handoffs()            # one Handoff per person, the most recent first
handoffs.team                                # True when someone is told: the team address, or else the account owner
handoffs.pause                               # seconds the bot stays silent after a hand-off
for handoff in handoffs:                     # .number, .at (a datetime), .by, .said, .silent_for, .waiting, .since
    if handoff.waiting and handoff.by == HandoffBy.BOT:      # HandoffBy.BOT, .AI, .CALL, .FAILURE
        t.functions.hand_back(handoff.number)                # True; False when the bot was already answering
t.functions.hand_back_all()                  # how many people were given back to the bot
```

### Voice calls

> **Opened account by account.** Technas opens voice calls on a number on request. Until yours is
> open, no call reaches the bot: write the handlers and try them on your machine, as below.

The same bot answers the calls placed to your WhatsApp number. Your code returns what the voice
says, as a `Say`:

```python
from typing import Optional

from technas.bot import Bot, CallEnd, CallKeys, CallStart, CallTurn, Context, Reply, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_start
def pick_up(call: CallStart, ctx: Context) -> Say:
    return Say("Bonjour, vous êtes bien à la boutique. Je vous écoute.")              # the greeting: 3 to 400 characters

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:                        # turn.text: what the caller just said
    if "conseiller" in turn.text.lower():
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()  # ends the call, tells your team
    if "au revoir" in turn.text.lower():
        return Say("Merci, à bientôt.").hangup()                         # says it, then hangs up
    return (Say("Votre commande part demain.")                           # 600 characters at most, never empty
            .text("Le suivi de votre commande :")                        # sent on WhatsApp during the call
            .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))

@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:                   # the caller typed keys on the keypad
    if entry.keys == "0":                                               # entry.keys: "1234", without the ending #
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()
    if not entry.digits:
        return Say("Pour une commande, le 1 ; ou votre numéro de commande, puis dièse.")   # the keypad prompt
    return Say(f"La commande {entry.digits} part demain.")              # the same Say as on_call_speech

@bot.on_call_end
def after_call(call: CallEnd, ctx: Context) -> Optional[Reply]:         # call.reason, .duration, .turns, .transcript
    return Reply.text(f"Merci pour votre appel ({call.duration} s).")    # sent on WhatsApp; None sends nothing

handle = bot.handle
```

| Object | What it is for |
|---|---|
| `Say("…")` | What the voice says in one turn. `Say.play(url)` plays a recording as it is, with no AI (`Say("…").play(url)`: the sentence first). `.text(…)` and `.link(text, button=…, url=…)` send WhatsApp messages to the caller during the call (3 at most, 2 links). `.hangup()` says the sentence then hangs up; `.handoff()` says it, ends the call and tells your team. Nothing follows them. A handler may return a plain `str` |
| `CallStart` | `.id` (the call), `.sender`, `.country`, `.language` |
| `CallTurn` | `.text` (what the caller said), `.turn` (from 1), `.elapsed` (seconds since the start), `.id`, `.sender`, `.country`, `.language` |
| `CallKeys` | `.keys` (the keys typed, `0-9` and `*`, in order, 32 at most, without the `#` that ended the entry: a `#` alone gives `""`), `.end` (`KeysEnd.TERMINATOR`: the caller typed `#`; `KeysEnd.TIMEOUT`: 3 seconds without a key; `KeysEnd.MAX`: 32 keys), `.digits` (the digits only), `.turn` (counted with the turns of speech), `.elapsed`, `.id`, `.sender`, `.country`, `.language` |
| `CallEnd` | `.reason` (`hangup`, `silence`, `bot`, `handoff`, `limit`, `error`), `.duration` (seconds), `.turns`, `.transcript` (the last 40 `Line(who, text)`, `who` being `"caller"` or `"bot"`), `.id`, `.sender` |

`ctx.state` is the same memory as for written messages, and `ctx.secret`, `ctx.now()`,
`ctx.technas` work as in `@bot.on_message`. Try a call with no call placed:

```python
from bot import bot
from technas.bot import Speaker, CallEndReason, KeysEnd

assert bot.test_call_start().say.sentence.startswith("Bonjour")                      # .say, .state, .logs
spoken = bot.test_call_speech("au revoir", turn=2, elapsed=30)
assert spoken.say.hangs_up and spoken.say.sentence == "Merci, à bientôt."
assert bot.test_call_keys("42").say.sentence == "La commande 42 part demain."        # 4, 2, then #
assert bot.test_call_keys("", end=KeysEnd.TIMEOUT).say.sentence.startswith("Pour une commande")
after = bot.test_call_end(reason=CallEndReason.SILENCE, duration=95, transcript=[(Speaker.CALLER, "Allô ?"), (Speaker.BOT, "Bonjour.")])
assert after.reply.texts == ("Merci pour votre appel (95 s).",)                      # .reply is None when nothing is sent
```

What is true today, said plainly:

- **The voice is a model that says what you return.** It may rephrase a word. For an exact
  recording, play a file: `Say.play("https://…/q3.mp3")` plays it AS IT IS, without the model, and
  a turn made only of files spends no AI. `Say("Question 3.").play(url, after="Tapez 1 à 4.")`: the
  sentence, the file, then `after`. `https://` only, mp3, wav, flac or ogg, 3 files per `Say`,
  180 s each at most (cut beyond), 10 MB (not played beyond); a key of the keypad stops the file.
  `.audio(…)` is different: it sends the file on WhatsApp.
- **No transfer to a phone.** `.handoff()` says the sentence, ends the call and tells your team, as
  a written hand-over does (the e-mail to `team`, then the bot silent in writing for this person:
  see "The hand-off"). Say in the sentence that someone calls or writes back.
- **Silence arrives at the end.** There is no silence event during a call: a long silence ends the
  call, and `@bot.on_call_end` receives the reason `silence`.
- **One bot per account answers calls.** A second bot with a call handler is refused at deploy.
  `@bot.on_call_start`, `@bot.on_call_keys`, `@bot.on_call_video`, `@bot.on_call_camera`, `@bot.on_call_microphone`, `@bot.on_call_interrupted`, `@bot.on_call_stream` or `@bot.on_call_end` without
  `@bot.on_call_speech` is refused too: nobody would answer the caller (except with `calls=Calls.AI`, below).
- **The camera, in a video call** (0.79.0). `@bot.on_call_video(every=5)` (`from technas.bot import CallVideo`)
  gives your code an image of the camera of the caller every 5 seconds (`every`: 1 to 60; `@bot.on_call_video`
  alone: 5): `def watch(image: CallVideo, ctx: Context) -> Optional[Say]`, with `image.data` (the bytes of a
  JPEG), `image.width`, `image.height` and `image.at` (seconds since the call started). It comes in a video
  call only, never an audio one, on a channel that carries the camera (Technas Chat today), and only when the
  person agreed before the call that the bot sees their camera. One image at a time: the next one is skipped
  while your function has not returned. Return `None` (the usual case: most images need no reaction), a `Say`
  (the voice says it) or `Say("…").hangup()`; nothing else is accepted there. The image is personal data: never
  log it, never keep it in `ctx.state`, and do not keep it longer than you need; `repr(image)` never shows it.
  Try it: `bot.test_call_video(Path("face.jpg").read_bytes(), at=12.5)` returns a `Watched` (`.say` is `None`
  when the bot only looked), and `technas run . --call-video face.jpg --video-at 12.5` plays a file.
- **The camera turned off, or back on** (0.82.0). `@bot.on_call_camera` (`from technas.bot import CallCamera`) tells
  your code when the caller turns the camera off or back on during a video call:
  `def camera_changed(camera: CallCamera, ctx: Context) -> Optional[Say]`, with `camera.on` (`False`: turned
  off; `True`: back on) and `camera.at` (seconds since the call started). It is not a turn of the conversation.
  Return `None`, a `Say` (the voice says it) or `Say("…").hangup()`; nothing else is accepted there. It needs
  `@bot.on_call_speech` or `calls=Calls.AI`, and it does not need `@bot.on_call_video`. Try it:
  `bot.test_call_camera(on=False, at=12.5)` returns a `Watched`, and
  `technas run . --call-camera off --camera-at 12.5` plays it.
- **The microphone muted, or opened again** (0.88.0). `@bot.on_call_microphone` (`from technas.bot import CallMicrophone`)
  tells your code when the caller mutes the microphone or opens it again, in any call, audio or video:
  `def microphone_changed(microphone: CallMicrophone, ctx: Context) -> Optional[Say]`, with `microphone.on`
  (`False`: muted; `True`: open again) and `microphone.at` (seconds since the call started). It is not a turn of
  the conversation. Return `None`, a `Say` (the voice says it) or `Say("…").hangup()`; nothing else is accepted
  there. It needs `@bot.on_call_speech` or `calls=Calls.AI`, and nothing of the camera: neither
  `@bot.on_call_video` nor `@bot.on_call_camera`. While the microphone is muted the caller says nothing, so no
  `@bot.on_call_speech` comes. Try it: `bot.test_call_microphone(on=False, at=12.5)` returns a `Watched`, and
  `technas run . --call-microphone off --microphone-at 12.5` plays it.
- **An image in the video of the call, shown by the bot** (0.90.0). No server and no stream: write
  `bot.call_show()` once, then return `Say("Voici la question 3.").show(url)` from any call handler
  (`from technas.bot import Say`). Technas fetches the image and shows it in place of the face of the assistant.
  It STAYS until another `.show(url)` replaces it, `.show(None)` takes it away, or the call ends;
  `.show(url, seconds=20)` takes it away by itself after 20 seconds (1 to 600). `Say.show(url)` alone shows the
  image and says nothing. Each event of a call says `can_show` (`call.can_show`, `turn.can_show`, …): `True` in a
  video call on Technas Chat, `False` in an audio call, on WhatsApp and on a phone number, where `.show(…)` is
  ignored without an error. `url`: a public `https://` address (JPEG, PNG, WebP or GIF, 10 MB at most); the link
  `ctx.media.put` returns works, and the address is never written in a log. Try it:
  `bot.test_call_speech("…", can_show=True).say.shown`, and `technas run . --call-speech "…" --can-show`.
- **The canvas: the screen of a call, drawn from your code** (0.93.0). Give `.show(…)` a `Canvas` in place of an
  address: you describe the screen in typed objects (`from technas.canvas import …`) and Technas draws it. No
  picture to make, no font to carry, no server. It needs `bot.call_show()`, like an image, and `can_show` says
  where it works.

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

  `ExamQuestion` and `ExamPanel` are screens already laid out. `seconds=20` draws the time to answer: a clock in
  seconds under « Il reste » and a bar that empties, both in alert under 7 seconds. `elapsed=95` draws the clock
  since the start of the exam. Leave one out and it is not drawn. `Shown.TEXT` writes the question and each
  answer next to its key; `Shown.LISTEN` writes NOTHING of the question nor of the answers, only the keys (the
  voice says them); `Shown.PICTURE` shows `picture=` (an `https://` address or an `Image`) and the keys, and the
  answers under it with `write_choices=True`. The words: `ExamLabels.FRENCH`, `ExamLabels.ENGLISH`, or your own
  `ExamLabels(number="Question {number} / {total}", …)`. The colors: `ExamStyle(…)`.

  Your own screen, object by object:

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

  `Canvas(width, height, background=…, items=[…])`: 720 × 720 by default, each side even, from 240 to 720; 1
  to 80 objects (a circle has a radius of 1 at least), of which 4 images and 6 clocks and bars at most; 16,000 bytes once written. The objects: `Text`, `Box`,
  `Circle`, `Image`, `Clock.remaining(seconds, …)`, `Clock.elapsed(start=…)`, `Bar.remaining(seconds, …)`,
  `Bar.elapsed(seconds, …)`. A clock and a bar MOVE by themselves, second after second: nothing to send again.
  `ClockFormat.MINUTES` writes `00:05`, `ClockFormat.SECONDS` writes `5 s` (Technas draws the unit),
  `ClockFormat.NUMBER` writes `5` alone; `alert_below=7, alert_color="#F26D5B"` changes the color under 7
  seconds. A text that may be long takes `width=`, `max_lines=` and `min_size=`: Technas wraps it, shrinks it down
  to `min_size`, then cuts it. Never place two texts side by side by guessing where the first one ends: give
  each its `width`, or anchor one `Align.LEFT` and the other `Align.RIGHT`. Only objects and constants (`Align`,
  `Weight`, `Fit`, `ClockFormat`, `Shown`): a dict or a free string raises a `ReplyError` that says what to
  write. `.canvas()` gives the `Canvas` of a template, to copy its `items` into yours. Try it:
  `bot.test_call_speech("…", can_show=True).say.shown.canvas`; `technas run . --call-speech "…" --can-show`
  prints the size of the canvas and how many objects it holds, never its texts.
- **The assistant cut off by the caller** (0.89.0). `@bot.on_call_interrupted` (`from technas.bot import CallInterrupted`)
  tells your code when the caller cuts the assistant off, by speaking over it or with a key, in any call:
  `def cut_off(interrupted: CallInterrupted, ctx: Context) -> Optional[Say]`, with `interrupted.at` (seconds
  since the call started). It is a moment, not a state, and not a turn of the conversation: what the caller says
  comes after, in `@bot.on_call_speech`. Return `None` (the usual case), a `Say` (the voice says it) or
  `Say("…").hangup()`; nothing else is accepted there. It needs `@bot.on_call_speech` or `calls=Calls.AI`, and
  neither the camera nor `bot.call_stream`. Try it: `bot.test_call_interrupted(at=12.5)` returns a `Watched`,
  and `technas run . --call-interrupted --interrupted-at 12.5` plays it.
- **The live stream of a call, read by your server** (0.84.0). `bot.call_stream(audio=True, video=False, fps=5,
  announce=None)` asks for the sound of the caller and, in a video call, the images of the camera, as bytes, while
  the call is on: a server of yours that transcribes, scores or records what is said. When a call is answered,
  `@bot.on_call_start` receives `call.stream` (`url`, `secret`, `audio`, `video`, `fps`; `None` for a bot that
  declares no stream), and your code gives `url` and `secret` to your server, in the body of a request:

  ```python
  bot.call_stream(audio=True, video=True, fps=5)

  @bot.on_call_start
  def greet(call: CallStart, ctx: Context) -> Say:
      if call.stream is not None:
          httpx.post("https://api.example.com/calls", json={"url": call.stream.url, "secret": call.stream.secret}, timeout=2)
      return Say("Bonjour, je vous écoute.")
  ```

  Your server (not the hosted bot) reads the stream with `technas.stream` (`pip install "technas[stream]"`):

  ```python
  from technas.stream import Audio, Camera, Video, connect

  async def follow(url: str, secret: str) -> None:
      seconds, images = 0.0, 0
      async with connect(url, secret) as stream:            # the secret goes in Authorization: Bearer
          async for frame in stream:
              if isinstance(frame, Audio):
                  seconds += len(frame.pcm) / 2 / stream.format.audio.rate     # 16-bit PCM, mono, 16 kHz, 20 ms
              elif isinstance(frame, Video):
                  images += 1                               # frame.jpeg: one whole JPEG
              elif isinstance(frame, Camera):
                  print("camera on" if frame.on else "camera off", frame.at_ms)
      print(f"call over: {seconds:.1f} s of sound, {images} images")
  ```

  - **The caller is always told, by Technas.** When your server really connects, the caller hears a short sound, then
    a sentence of Technas, in the language of the call: the sound (or the image) of this call is sent live to an
    outside service used by your bot. No byte leaves before the end of that sentence, nothing is said for a stream
    nobody reads, and another sound says when your server leaves. `announce="…"` is
    obsolete: accepted with a warning, never said; your bot can speak in its greeting. In Technas Chat, a red band stays on the screen of everyone in the call, with
    a button that stops the stream without ending the call. In short, the announcement is mandatory: if it cannot be said, nothing is streamed.
  - **One client per call.** The first one that shows the secret keeps the place; any other is refused
    (`StreamTaken`), even after the first left. After a cut, call `connect(url, secret)` again from the same process:
    the package shows the resume token it received (`stream.resume_token`; `connect(url, secret, resume=token)` from
    another process), and the caller is not told twice. When a person stops the stream, the loop ends,
    `stream.stopped` is `True` (`stream.stopped_by`: `"person"` or `"bot"`), and connecting again raises
    `StreamStopped`.
  - **Your bot is told too.** `@bot.on_call_stream` receives a `CallStreamChange`: `change.state`
    (`CallStreamState.CONNECTED`, `DISCONNECTED`, `REFUSED`, `STOPPED`), `change.reason` (`CallStreamEnd`),
    `change.duration`, `change.resumed`. What it returns is said after the sentence of Technas, and neither replaces
    nor delays it. `change.stream.close()`, like `call.stream.close()` and `turn.stream.close()`, ends the stream:

    ```python
    from technas.bot import CallStreamChange, CallStreamState

    @bot.on_call_stream
    def stream_changed(change: CallStreamChange, ctx: Context) -> Optional[Say]:
        if change.state == CallStreamState.REFUSED:         # someone else has the secret
            change.stream.close()
        if change.state == CallStreamState.STOPPED:
            return Say("D'accord, je continue sans transmettre l'appel.")
        return None
    ```

    Try it: `bot.test_call_stream(CallStreamState.STOPPED, duration=12)`, or `technas run . --call-stream-state stopped`.
  - At least one of `audio` and `video` (or of `send_audio` and `send_video`, below); `fps` is the images a second, 1 to 15. `call.stream.video` is `True`
    only in a video call on Technas Chat whose caller agreed that the bot sees the camera; otherwise no image is
    sent. Needs `@bot.on_call_start`, and `@bot.on_call_speech` or `calls=Calls.AI`. Not open on every Technas
    yet: where it is not, the deploy is refused.
  - The secret is never shown: `repr`, `str` and `ctx.log` write `***`, and `technas run` hides it. It travels in
    the header `Authorization: Bearer` of the WebSocket, followed by the secret, never in an address; `connect(url, secret)`
    refuses an address that holds it, and an address that is not `wss://`.
  - `connect(url, secret)` yields `Audio(pcm, at_ms)`, `Video(jpeg, at_ms)`, `Camera(on, at_ms)` and `Microphone(on, at_ms)`
    (0.88.0) until the call ends. `Microphone` says the microphone of the caller: its current state to each reader that
    connects, then one frame for each change (`on` is `False`: muted). While it is muted Technas sends no sound at
    all, no `Audio` frame comes until `Microphone(on=True)`: that silence is the caller's, not a stream that broke.
    In a test, `replay(microphone_off=(2, 3))` mutes it from 2 s to 3 s. `Interrupted(at_ms)` (0.89.0) says that the
    caller cut the assistant off, by speaking over it or with a key: one frame each time, whether the stream carries
    the sound of the caller or not, never during the announcement, and never said again to a reader that connects
    later. When it arrives, Technas has already dropped the sound your server sent that was not played yet: stop
    sending the rest of your sentence. In a test, `replay(interrupted_at=2.5)` sends one at 2.5 s; `stream.format` is the first message of the stream (`audio.rate`, `audio.frame_ms`, `video.fps`);
    `StreamRefused` means an unknown or finished stream or a wrong secret. On a real call: `call.stream` can be
    `None` even for a bot that declares a stream; the sound starts after the announcement (its first instant is
    above 0); a `Camera` frame says the current state, said again to each new reader; nothing is kept for a reader
    that connects late; a refused connection means no stream for this call, never retry it in a loop. One client
    per call, the first one. A reader too slow loses frames, the images first. `decode(frame)`
    reads one frame with
    no network (5 bytes: the type, then the milliseconds since the call started, big-endian; then the payload),
    `encode(frame)` writes one.
  - The sound and the images show a person: never log them, keep them no longer than you need.
  - Try it without a call: `technas run . --call-stream` plays `@bot.on_call_start` with a stream served on this
    machine, in the very format of Technas (`--stream-audio hello.wav` replays a WAV file, 16-bit PCM, mono,
    16,000 Hz, else silence; `--stream-video face.jpg` repeats a JPEG; `--stream-seconds 10`; `--stream-port
    8788`). In a test, `async with replay(audio="hello.wav", video=True, seconds=2) as played:` serves the same
    and gives `played.url` and `played.secret`; `bot.test_call_start()` offers an address that nothing serves.
  - **Your server may also talk and show images in the call** (0.87.0), on the same connection.
    `bot.call_stream(send_audio=True)`: the sound your server sends is played as the voice of the assistant.
    `bot.call_stream(send_video=True)`: its images are shown as the video of the assistant, in a video call on
    Technas Chat only. `call.stream.send` (`.audio`, `.video`) says what Technas grants for each call, and
    `stream.format.send` says it again on the connection (`None` for what is not taken); both are `False` for a
    bot that declares neither.

    ```python
    bot.call_stream(send_audio=True)                    # your server listens AND talks
    bot.call_stream(audio=False, send_audio=True)       # your server only talks: audio=False, in full
    ```

    ```python
    async with connect(url, secret) as stream:
        await stream.send_audio(pcm)                    # 16-bit PCM, mono, 16,000 Hz, any length from 20 ms
        await stream.send_video(jpeg)                   # one whole JPEG, 300,000 bytes at most
        await stream.flush()                            # drop the sound sent and not played yet
    ```

    - **`audio` is `True` when you leave it out**, with `send_audio` too: the bot then listens to the caller, and
      the call opens with the announcement. A bot whose server only talks writes `audio=False` in full: nothing
      is listened to, nothing is announced, and `call.stream` is `None` on a call where nothing is granted.
    - `stream.send_audio(pcm)`: 640 bytes (20 ms) at least, an even number of bytes, as long as you like. A longer
      buffer is cut for you in frames of 20 ms (the last one carries what is left) and sent at the pace of a
      call, one second ahead at most: Technas drops, without a word, what comes faster than 1.5 times the pace
      of a call with 3 seconds ahead. One `send_audio` at a time.
    - `stream.send_video(jpeg)`: one whole JPEG (it starts with `FF D8`), 300,000 bytes at most, 15 a second at
      most; Technas brings it down to 640 pixels. Two seconds without an image and the face of the assistant
      comes back.
    - `stream.flush()` drops the sound sent and not played yet. It stops a `send_audio` in progress and takes
      with it the sound that waits at Technas: sound sent right before a flush may never be played.
    - When the caller cuts in, Technas drops the sound you sent that was not played yet and sends an `Interrupted`
      frame: your server stops sending the rest of its sentence, no flush is needed.
      `bot.call_stream(send_audio=True, interruptible=False)` (0.89.0) keeps your sound playing instead: the
      `Interrupted` frame still comes, your server decides, and `stream.flush()` still drops it.
      `interruptible=False` without `send_audio=True` is refused.
    - What Technas would not take is refused on your server, before anything is sent, with a `StreamError`:
      `not_granted` (this stream does not take it for this call), `invalid_frame` (half a sample, less than
      20 ms, not a JPEG, an image too big), `closed`.
    - What you cannot count on: the very first frames can be lost (nothing is kept before the voice of the call
      is there, nor while your own connection comes back); sound sent while the assistant says something else
      waits for the end of its sentence, 3 seconds at most; the sound stops when the caller cuts in. Technas
      tells your server none of this.
    - Try it without a call: for a bot that declares `send_audio` or `send_video`, `technas run . --call-stream`
      takes what your server sends with the bounds of Technas, plays none of it and counts it (`received`:
      seconds of sound, images, flushes, ignored, sent too fast). In a test,
      `replay(send_audio=True, send_video=True)` then `played.received_audio_frames`, `played.received_images`,
      `played.received_flushes`, `played.received_ignored` and `played.received_dropped`.
  - **A Python without certificates** (0.87.0). On the Python of python.org on macOS, `connect` used to fail with
    `unavailable`, as if Technas were down. `pip install "technas[stream]"` now brings `certifi`, which `connect`
    uses; when the certificate still cannot be checked, the `StreamError` has the code `certificates` and its
    message says what to install.
- **The keypad only if you ask.** Without `@bot.on_call_keys`, the keys a caller types reach nobody.
  With it, an entry ends on `#`, after 3 seconds without a key, or at 32 keys. A key may be a code or
  a card number: never log `entry.keys` (log `len(entry.keys)`); Technas logs how many, never which.
- **One key, at once.** `bot.keypad(Keypad(max_keys=1))` (`from technas.bot import Keypad, KeySound`):
  the entry reaches `@bot.on_call_keys` as soon as this key is typed, for a menu or a quiz.
- **A key is confirmed by a sound.** As soon as a key is taken, Technas plays a short sound, before
  your code is called. Choose it with `Keypad(max_keys=1, sound=KeySound.SOFT)`: `KeySound.CLICK`
  (the default), `KeySound.SOFT`, `KeySound.RISING`, or `KeySound.NONE` for no sound.
- **No jingle if you say so.** A call starts with a short jingle (2.5 seconds at least), and a soft
  music covers a turn of your code that lasts. `Say("Bonjour, c'est Dodokpo.").without_sounds()`,
  returned by `@bot.on_call_start`, removes both for this call: it starts with your sentence, about
  1.5 seconds sooner. A slow turn is then silent: say a waiting sentence yourself.
- **A menu with sub-menus, written once** ([guide in French](https://github.com/Technas-Organization/technas-python/blob/main/docs/un-menu-en-10-lignes.md), [example](https://github.com/Technas-Organization/technas-python/tree/main/examples/dodokpo_menu)). You write the tree and what each choice does; the same tree
  answers messages (buttons, or a list beyond 3 choices, on every channel) and calls:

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

  On a call: each choice announced as soon as the key is pressed, `*` to hear the menu again, `0` to go
  back, a key stops the voice, a goodbye when nobody answers. `after_silence=5`: that option is chosen by
  itself after 5 seconds. Your function returns a `str` (then the way back to the menu), nothing (the same
  menu), a `MenuTree`, a `Reply` or a `Say`. In a test, pick a button by its title:
  `turn = bot.test_message("Mes commandes", state=turn.state, after=turn)`. Every rule is a setting: `calls=CallSettings(spoken=True,
  silence=15, readings=3, repeat="*", back="0", phrases=MenuPhrases(…))`; `None` turns a rule off, and
  saying the choice (`spoken`) is off until you ask. Texts per language, options per person
  (`MenuTree("…", options=themes)`), your own handlers beside it. `technas menus record . --voice marin
  --base-url https://media.example.com/menus` records the menus once, listens to each file again, and
  writes `menus.json` for `Recordings.load(…)`: no AI is spent to read them.
- **A menu, as an object.** `MENU = Menu("Bienvenue.", MenuChoice("1", "le test de niveau"),
  MenuChoice("3", "la conversation en direct", words=("conversation",)), repeat="9")`
  (`from technas.bot import Menu, MenuChoice`). `return MENU.say()` reads the menu; in
  `@bot.on_call_keys`, `MENU.choice(entry)` is the choice. Technas then guarantees every step: the
  reading stops as soon as a choice arrives, the choice is announced at once ("Choix 3 : la
  conversation en direct.") while your code works, a waiting sentence follows if your code is still
  working, and a key that is no choice reads the menu again without calling your code.
- **The caller may say the choice.** Its number ("trois", "three", "drei", "tres"), its label or one
  of its `words`: it reaches `@bot.on_call_keys` like the key, with `entry.spoken` true. Anything else
  said during the reading is ignored. It uses the transcription the call already makes: no cost is
  added. Ready sentences in French, English, German and Spanish; `phrases=MenuPhrases(…)` changes
  them; `voice=False` keeps keys only.
- **Personas: the person picks who talks.** `bot.personas(Persona("camille", "Camille", tone="Warm and
  patient.", voice=Voice.CEDAR, pace=0.8, warmth=Warmth.WARM), Persona("max", "Max", tone="Direct."),
  default="camille")` (`from technas.bot import Persona, Warmth`). Technas applies the persona of each
  person by itself: its tone is added after the instructions of the AI (in writing, on a call, in
  `Say.live`), its voice, pace and warmth are the voice of the call. `return bot.persona_question("Who
  should talk with you?")` offers one button per persona; `ctx.choose_persona(message.choice)` keeps the
  pick in the profile. On a call, `bot.persona_menu("…").say()` and `bot.persona_for_key(entry.keys)`.
  `ctx.persona` is the id, `bot.persona_of(ctx)` the `Persona`. The voice is chosen when the call is
  answered: a pick made during a call counts from the next one. No AI call is added: the tone is an
  instruction, billed with the rest. `Persona(…, manner="Icy and polite. A pause before each punchline.")`
  writes the way of speaking in your own words, in place of `warmth`. `bot.personas(…, live=True)`: a pick
  made during a call changes the way of speaking at once (the voice and the pace stay).
- **The memory of the bot, read while the call opens.** `bot.preload(Preload("memory", by="student"))`
  (`by`: the field that holds the phone of the person). In a call handler, `ctx.preloaded("memory")` is the
  list of the caller's documents, or None (then read `ctx.db` as before): one request less during the call.
- **Invite the caller to say the name of a choice.** `Menu(…, say_labels=True)` reads « Dites « le bilan », ou
  faites le 2. » instead of « Pour le bilan, faites le 2. ». On the phone a word of one syllable ("un") is
  often misheard; a name rarely is. Keys and numbers are accepted as before. Put in `words` what a caller
  really says: `MenuChoice("1", "le test à l'oreille", words=("à l'oreille",))`,
  `MenuChoice("3", "les deux", words=("les deux ensemble",))`. `MenuPhrases(say_option="Dis « {label} », ou
  tape {key}.")` writes the invitation your way. With a `MenuTree`: `CallSettings(spoken=True,
  say_labels=True)`. Off by default.
- **A second listen for a short word.** `Menu(…, second_listen=True)`: a short word that matched no choice
  is transcribed once more, in the language of the menu. One more transcription for those words only.
- Technas ends a call that lasts too long, with the reason `limit`.

**Two ways to answer the phone.** The bot above answers each turn in its own code
(`@bot.on_call_speech`): that is `calls=Calls.CODE`, and what a bot does when it writes nothing.
Choose it when the call follows a path you write: a menu, a number to read out, a script.
`Bot("accueil", calls=Calls.AI)` lets our AI lead the call: it talks with the caller and calls the
tools of the bot, the very ones declared with `@bot.tool`. Tools are declared once, for writing and
for the voice. Choose it when callers ask open questions that your tools and your instructions
answer.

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

With `Calls.AI`:

- The bot has at least one tool or `bot.instructions(…)`, the same 8 tools at most as in writing
  (the voice adds our hand-off to your team) and no `@bot.on_call_speech`: our AI answers the
  caller. `technas check` refuses the first and the last. `@bot.on_call_start` (your greeting),
  `@bot.on_call_keys` (your code answers the keys, our AI says what it returns) and
  `@bot.on_call_end` stay optional.
- **Joined bubbles** (0.40.0): Meta bills every bubble sent. All the texts of a reply already leave as ONE bubble;
  with `Bubbles.JOINED` they go INSIDE the bubble of the buttons or link that follows:
  `Reply.text("Bravo !").choices("Question 2 ?", a="A", b="B")` makes one bubble instead of two, same words. For the
  whole bot (`Bot(…, bubbles=Bubbles.JOINED)`), one run (`ctx.bubbles = Bubbles(ctx.settings["bulles"])`, to change
  it without redeploying) or one reply (`reply.with_bubbles(Bubbles.SEPARATE)`); the reply wins over the run, the run
  over the bot. An image, video or document without a caption takes the texts as its caption. Over 1,000 characters, or before an audio, a card or a captioned file, Technas sends separate bubbles and logs it.
  `turn.bubbles_sent` counts the bubbles of a test exchange.
- **One bubble per text** (0.86.0): `Bubbles.PER_TEXT` sends each text of a reply as its own message, in the order
  written, then the links, files and question: `Reply.text("Here is your link.").text("Forward this message: …")
  .with_bubbles(Bubbles.PER_TEXT)` is two messages, the second one ready to forward. Same three places (bot, run,
  reply). Each message is billed by Meta and counts in your account's envelope; a hand-off stays one message.
- **Listing** (0.47.0, `technas.listing`): what a bot store shows of your bot, declared as objects.
  `from technas.listing import Listing, Texts, Price, PriceUnit, Category, Publisher`, then
  `bot.listing(Listing(slug="my-bot", name="My bot", icon="https://example.com/icon.png", tagline=Texts(fr=…, en=…, pt=…, es=…, de=…, it=…), description=Texts(…), category=Category.EDUCATION, prices=[Price(500, "XOF", per=PriceUnit.MONTH, countries=[Country.TG])], countries=[Country.TG], publisher=Publisher("My company", website="https://example.com")))`.
  `slug` is the public name of the bot in its address, unique at Technas. `tagline` (10 to 80 characters) and
  `description` (40 to 1500) take the six languages (`Texts.same("Pack")` writes one word everywhere). `icon` and
  `screenshots` (8 at most) are https images. No price: the bot is free. A mistake raises `ListingError` when the
  object is built, with `error.field` and what to write. `technas deploy` sends it; `technas list` shows the
  `wa.me` link of the bot and the QR code of the link (`qr_text` draws `listing.qr`). Without deploying:
  `t.functions.listing.get(name)` (a `ListingState`), `.put(name, listing)`, `.remove(name)`; each `Function` of
  `t.functions.list()` carries a `ListingSummary`. A deploy replaces the listing kept by Technas only when the one
  of the code changed: an edit made in the Console stays. A listing is born a draft (`ListingStatus.DRAFT`) and
  nothing in the SDK publishes it: the status is never declared, and the store is not open to the public yet.
- **One balance for the linked channels** (0.92.0): with `bot.link_accounts()`, a person who linked WhatsApp, Telegram… has ONE balance on all of them, with nothing to change in your code. For 24 hours after the link (the time Technas leaves to say « it wasn't me »), each channel keeps its own balance; then it pours it into the account (`ctx.db`, collection `credits_accounts`, one document per account, atomic updates) and every channel reads and spends the same credits. A channel that leaves the account starts again from zero: what it poured stays with the account. When the database does not answer, nothing is lost: the difference waits in the profile. Free uses, the ledger and payment links stay those of each channel. Read `ctx.credits.shared` and `ctx.credits.shared_from`; `balance_text()` tells the person. In `@bot.on_account_change`, `ctx.credits.account_changed(change)` starts the 24 hours when the channel joined (optional). `Credits(shared=False)` keeps one balance per channel. A bot that keeps its own balance uses the same piece: `AccountBalance("my_collection")` (`follow`, `gather`, `settle`, see its docstring).
- **Credits** (0.42.0, `technas.credits`): sell and spend credits in a few lines.
  `bot.credits(Credits(prices={"lesson": 5, "exam": 60}, packs=[Pack(100, cfa=500, eur=0.99)], free=[Free.daily("lesson")]))`,
  then `charge = ctx.credits.charge("exam")` before the activity: `charge.ok` false means nothing was taken and
  `charge.reply` is ready to send; `charge.refund()` gives back once. With `messages=` the price is raised in the
  person's country to cover its WhatsApp messages. Packs in CFA francs or euros, `checkout(…)` then `settle(…)`.
  A free trial (0.60.0): `free=[Free.first("message", 20)]` makes the first 20 uses free for each person, then
  the price applies; `ctx.credits.free_left("message")` says how many are left.
- **A live part in a call led by your code** (0.39.0): return
  `Say("C'est parti.").live("You chat in English with a B1 learner…", tools=[topics])` from
  `@bot.on_call_speech` or `@bot.on_call_keys`, and the voice leads from there on its own: it answers
  in about half a second and `@bot.on_call_speech` is not called meanwhile. The instructions (4,000
  characters at most) are added to ours; `tools` names the `@bot.tool` functions the voice may call
  (all of them when left out). `max_seconds=120, goodbye="Your time is up."` (0.74.0): after that time, counted
  from the start of the live part (15 to 3600), the voice says the sentence and hangs up by itself, without asking
  your code. The keypad still reaches `@bot.on_call_keys`:
  `Say("Merci.").end_live()` gives the call back to your code. If the account cannot pay for the
  voice, the request is ignored and `@bot.on_call_speech` is called as before.
- A call is paid from the AI credits of the account, as in writing, under the same daily ceiling.
  When the AI of the account is off or its credits are spent, the voice says the `fallback` of the
  bot and hangs up, and your team is told as for a failure.
- Your instructions are ADDED to those of Technas, never in their place, as in writing.
- `@bot.on_tool_call` guards each tool as in writing; during a call `call.text` is what the caller
  just said.
- The links of a `ToolResult` leave on WhatsApp during the call.
- Our AI hands the caller over to your team by itself when it cannot help. 40 tool calls per call
  at most.
- On your machine a tool is played as always (`technas run . --tool etat_commande --arg numero=42`,
  `bot.test_tool(…)`). The voice itself is not simulated.

When the bot fails during a call, Technas decides, never the caller:

| What fails | What the caller gets |
|---|---|
| `@bot.on_call_start` crashes, is too slow or answers wrong | The default greeting of Technas, and the call goes on |
| `@bot.on_call_speech` or `@bot.on_call_keys` crashes, is too slow or answers wrong | The voice says the `fallback` of the bot, and the call goes on |
| `@bot.on_call_speech` or `@bot.on_call_keys` fails twice in a row | The voice says the `fallback` and hangs up; `@bot.on_call_end` receives the reason `error` |
| `@bot.on_call_end` crashes or is too slow | Nothing is sent: the call is already over |

#### Phone calls

A bot can also pick up on a real phone number. The call reaches the same four handlers, and `call.channel` says where it
takes place:

```python
@bot.on_call_start
def greet(call: CallStart, ctx: Context) -> Say:
    if call.channel is Channel.PHONE:              # Channel.WHATSAPP, Channel.TECHNAS_CHAT
        return Say("Bonjour, vous êtes bien chez Awa Couture.")
    return Say("Bonjour !")
```

- `channel` is on `CallStart`, `CallTurn`, `CallKeys` and `CallEnd`. An older Technas does not say it: `Channel.WHATSAPP`.
- Nothing to declare: `Bot(channels=[Channel.PHONE])` is refused, `channels` lists where people WRITE.
- Nothing can be written to the person during a phone call: no text, link or file. Say it, or write after the call
  when you know the person elsewhere.
- `call.sender` is the number of the caller, digits only, or `tel-anonyme-…` (then a fingerprint) when the number is hidden.
- After your greeting, Technas itself says that an automatic assistant is speaking.
- The numbers of your account: `t.phone.numbers.list().numbers` (each has `.number`, `"+33189310788"`, and `.mode`,
  `NumberMode.SHARED` for a number lent by Technas or `NumberMode.OWN` for yours; `from technas.phone import NumberMode`),
  or `technas phone` (`--json` for the raw answer). A Technas that does not serve phone numbers yet raises `PhoneError`
  (`not_found`).
- Technas gives a number to an account for now: there is no call to ask for one. Without a number, the list is empty.
- Try it: `bot.test_call_start(channel=Channel.PHONE)`, the same on `test_call_speech`, `test_call_keys` and
  `test_call_end`; `call_start_event(channel=Channel.PHONE)` for `invoke`.

### Answer now, come back later

Some work takes longer than one answer may (a report, a check at a partner). The bot answers at once,
and asks Technas to call it back: `ctx.later(after=…, data=…)` in a handler of written messages, then
`@bot.on_due`. Your server knows how to call back when it is done? Prefer `ctx.callback`, below.

```python
from datetime import timedelta
from typing import Optional

from technas.bot import Bot, Context, Due, Message, Reply

bot = Bot("bilan", fallback="Un conseiller vous répond dans un instant.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    job = start_report(message.sender)                       # your server starts the job and gives its id
    ctx.later(after=timedelta(seconds=30), data={"job": job}, key="bilan")   # call back in 30 s, with this data
    return Reply.text("Je m'en occupe, je vous écris dès que c'est prêt.")


@bot.on_due
def report_due(due: Due, ctx: Context) -> Optional[Reply]:
    result = read_report(due.data["job"])                    # due.data: what ctx.later gave
    if result is None:                                       # not ready: look again later
        ctx.later(after=30, data=due.data, key="bilan")      # the same key: ctx.cancel("bilan") still works
        return None                                          # None: nothing is sent
    if not due.can_reply:                                    # nothing can leave now
        ctx.state["report"] = result                         # the memory is kept: give it at the next message
        return None
    return Reply.text(f"Votre bilan est prêt : {result}")
```

- **`ctx.later(after, data=None, key=None)`**: `after` is a `timedelta` or a number of seconds, whole, from 5
  seconds to 24 hours. `data` is a dict, a list, a text, or a dataclass of yours, unfolded as in
  `ToolResult`: 4,096 bytes of JSON at most. 3 calls per answer. It works in `@bot.on_message`,
  `@bot.on_media`, `@bot.on_choice`, the turns of a call (`@bot.on_call_start`, `@bot.on_call_speech`,
  `@bot.on_call_keys`), `@bot.on_due` and `@bot.on_callback`. A mistake raises at the call, never when the
  answer leaves; so does `ctx.later` in a bot without `@bot.on_due`.
- **A key names it**: a short text or a member of your `Enum`, 1 to 64 characters among
  `A-Z a-z 0-9 _ . : -`. A new reminder under the same key REPLACES the one waiting for this person.
  `ctx.cancel("bilan")` cancels what waits under that key, `ctx.cancel()` everything that waits for
  this person (reminders and return addresses, this bot only, 20 keys per answer). It works where
  `ctx.later` works; the cancellation is read first, so a `ctx.later` of the same answer is kept.
- **`@bot.on_due` receives a `Due`**: `.data`, `.key`, `.attempt` (1 for the reminder a message asked, then
  2, 3…), `.retry`, `.task`, `.can_reply`, `.blocked` (`Blocked.WINDOW_CLOSED`,
  `Blocked.HANDED_OVER` or `None`), `.reply_window` and `.late` (`timedelta`), `.origin` (the message
  that started it: `.quote(due.origin)` shows the answer under it), the person (`.sender`, `.name`,
  `.country`), and `ctx.state` as for a message. It answers like `@bot.on_message`: texts, files,
  choices, a hand-off, or `None` to send nothing. It may call `ctx.later` again.
- **When the code fails, Technas plays it again, 2 times at most**, after 30 seconds then 2 minutes
  (`due.retry` is 1, then 2), and only when nothing left: never the same message twice. After 3
  failures, the reminder is lost. Write the work so that doing it again does no harm.
- **A chain** (a reminder that asks another) lives 24 hours and 100 reminders at most from the message
  that started it. The shortest delay grows: 5 seconds up to the 10th, 30 seconds up to the 30th, 60
  seconds after (Technas pushes a shorter one back). To give up, count the time: keep when the job
  started in `data`.
- **Nothing is sent when WhatsApp's 24 hours are over or your team has the conversation**
  (`due.can_reply` is `False`, `due.blocked` says which). The bot still runs, and `ctx.state` is kept:
  keep the result there and give it at the next message.
- **During a voice call too**: see [Keep the caller on the line](#keep-the-caller-on-the-line). Not in
  a tool, `@bot.on_call_end` or a step into the AI.
- 3 reminders wait at the same time per person and 20 per account (adjustable by Technas for your
  account). Past them, the new one is refused, the journal of the bot says so, and the messages of the
  answer still leave.
- Never wait with `time.sleep`: one run has 30 seconds at most.

Try it with no wait: `turn = bot.test_message("bilan")` gives `turn.later` (what was asked), then
`bot.test_due(turn.later[0].data)` plays it (`attempt=2`, `key="bilan"`, `retry=1`, `can_reply=False`,
`blocked=Blocked.HANDED_OVER`, `state=…`, `now=…`) and gives `.reply`, `.sent`, `.state`, `.later`,
`.cancelled`. In
the terminal: `technas run . --message "bilan"` prints the reminder asked and the line that plays it,
`technas run . --due '{"job": "a1"}' [--attempt 2] [--key bilan]` (also on `technas invoke`, where a reminder asked
during a try is not kept). In `technas chat`, a reminder plays by itself after its delay, and `/due`
plays it at once. `technas init --more` shows a long job, its cancellation, and their tests.

### A server that calls back

Some servers know how to call back when their work is done (a document written by a partner, a check
that takes minutes). The bot hands them a return address with `ctx.callback(expires=…, data=…)`,
answers at once, and `@bot.on_callback` receives the result. Choose `ctx.later` when your server cannot
call back (the bot goes and looks itself), `ctx.callback` when it can.

```python
from datetime import timedelta
from typing import Optional

from technas.bot import Bot, CallbackResult, Context, Message, Reply

bot = Bot("document", fallback="Un conseiller vous répond dans un instant.", network=["api.example.com"])


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    job = ctx.callback(expires=timedelta(hours=1), data={"modele": "attestation"}, key="document")
    order_document(job.url)                                  # in the body of your request, never in an address
    return Reply.text("Je m'en occupe, je vous envoie votre document dès qu'il est prêt.")


@bot.on_callback
def document_ready(result: CallbackResult, ctx: Context) -> Optional[Reply]:
    if result.expired:                                       # nobody called the address in time
        return Reply.text("Cela n'a pas abouti. Réessayez plus tard.")
    if not result.can_reply:                                 # nothing can leave now: keep it for the next message
        ctx.state["document"] = result.body["lien"]
        return None
    return Reply.text(f"Votre document est prêt : {result.body['lien']}")
```

What the server of your partner sends, once, before the address expires:

```
POST https://bot.technas.fr/fonctions/retours/hUE_…        (job.url)
Content-Type: application/json

{"lien": "https://example.com/d.pdf"}
```

| Technas answers | When |
|---|---|
| `202` `{"ok": true}` | taken: `@bot.on_callback` is called with this body |
| `400` | the body is not JSON: the address still waits |
| `401` | a signed address (`signed=True`) without its right signature |
| `403` | the call never reached Technas: Cloudflare refuses `urllib` of Python without its own `User-Agent`. Send any name of yours |
| `404` | the address is unknown, expired, cancelled or already used (the same answer for all): do not try again |
| `413` | the body weighs more than 16 KB |
| `429` | too many calls (10 a minute per address): wait for `Retry-After` |
| `503` | Technas cannot take it right now: wait for `Retry-After` |

Keep `job.url` like a secret: whoever knows it can hand in a result, once, until it expires, and only to
the code of this bot (never to the person).

As an option, the body can be signed: `ctx.callback(…, signed=True)` also gives `job.secret`, and the
server of your partner adds `X-Technas-Signature: sha256=<hex of the HMAC-SHA256 of the raw body, keyed
with job.secret>`. In Python:

```python
import hashlib, hmac, json, urllib.request

body = json.dumps({"lien": "https://example.com/d.pdf"}).encode()
signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
urllib.request.urlopen(urllib.request.Request(url, data=body, method="POST", headers={
    "Content-Type": "application/json", "X-Technas-Signature": signature,
    "User-Agent": "my-server/1.0"}))
```

In Node:

```js
import { createHmac } from "node:crypto";

const body = JSON.stringify({ lien: "https://example.com/d.pdf" });
const signature = "sha256=" + createHmac("sha256", secret).update(body).digest("hex");
await fetch(url, { method: "POST", body, headers: { "Content-Type": "application/json", "X-Technas-Signature": signature } });
```

`callback_signature(job.secret, body)` (in `technas.bot`) gives the same value, for your tests.

- **`ctx.callback(expires=timedelta(hours=1), data=None, key=None, signed=False)`** gives a `Callback`:
  `.url`, `.expires`, `.data`, `.key`, `.signed`, `.secret` (`None` unless signed). `expires` is a `timedelta` or whole seconds, from 30 seconds to
  24 hours; `data` is 4,096 bytes of JSON at most, given back in `result.data`. 2 calls per answer. It
  works in `@bot.on_message`, `@bot.on_media`, `@bot.on_choice`, the turns of a call, `@bot.on_due` and
  `@bot.on_callback`. A mistake raises at the call; so does `ctx.callback` in a bot without `@bot.on_callback`.
- **The address is the secret**: put it in a body, never in an address. `repr(job)` and `ctx.log` write
  it `…/***`, and never show `job.secret`. `key` works as for `ctx.later`: a new address under the same
  key replaces the old one (which then answers `404`), `ctx.cancel(key)` cancels it.
- **One call per address.** A second call gets `404`. Nobody called before it expires:
  `@bot.on_callback` is called once with `result.expired` (`result.body` is `None`).
- **`@bot.on_callback` receives a `CallbackResult`**: `.body` (the JSON received, or `None`), `.data`,
  `.key`, `.expired`, `.received`, `.expires`, `.attempt`, `.retry`, `.can_reply`, `.blocked`, `.reply_window`, `.origin`,
  the person, and `ctx.state`. It answers like `@bot.on_due`, or `None` to send nothing, and may call
  `ctx.later`, `ctx.callback` and `ctx.cancel` again. When the code fails, it is played again as a
  reminder is (`result.retry`, the body received is kept).
- **Nothing is sent when WhatsApp's 24 hours are over or your team has the conversation**
  (`result.can_reply` is `False`): `ctx.state` is kept.
- 3 addresses wait at the same time per person and 20 per account (adjustable by Technas for your
  account); the address expires within the 24 hours of its chain. Past them, the new one is refused,
  the journal of the bot says so, and the messages of the answer still leave.

Try it with no server: `turn = bot.test_message("document")` gives `turn.callbacks` (on this machine the
address is on `example.com`), then `bot.test_callback({"lien": "…"}, data=turn.callbacks[0].data)` plays the
call (`expired=True`, `key=…`, `retry=…`, `can_reply=False`, `state=…`) and gives `.reply`, `.sent`, `.state`, `.later`,
`.callbacks`. In the terminal: `technas run . --callback '{"lien": "…"}' --data '{"modele": "attestation"}'`,
or `--callback --expired` (also on `technas invoke`). In `technas chat`, `/callback BODY_JSON` plays the
call and `/callback` alone the expiry.

### Hear what became of a message: `.track`, `@bot.on_status`

Meta tells whether a message was sent, delivered, read, or failed. Ask for it on the replies that
matter: `.track(key)`, and `@bot.on_status` hears what became of the LAST message of that reply.

```python
from technas.bot import Bot, Context, Message, Reply, Status, StatusKind

bot = Bot("quiz", fallback="Un souci, réessayez.")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    return Reply.text("Question 1 : combien font 3 × 4 ?").track("q1")


@bot.on_status(StatusKind.READ, StatusKind.FAILED)           # only these: fewer calls
def heard(status: Status, ctx: Context) -> None:
    if status.read:
        ctx.state["read_at"] = status.at.timestamp()          # thinking time starts here, when it comes
    elif status.failed:
        ctx.log("q1 did not arrive:", status.error_code)


handle = bot.handle
```

- **`read` may never come**: a person who turned read receipts off sends `delivered`, never `read`.
  Never wait for it, never make it a condition: measure from `status.sent_at` when it is missing.
- **`Status`**: `.kind` (`StatusKind.SENT`, `DELIVERED`, `READ`, `FAILED`), `.key`, `.message_id`,
  `.at` (when Meta saw it), `.sent_at`, `.error_code` and `.error_title` (on `FAILED`), `.read`,
  `.failed`, the person. Each status comes once, in the order Meta sends them (not always sent,
  delivered, read).
- **It answers nothing**: the function returns `None` and may only change `ctx.state`.
- `.track(key)` works on the replies of `@bot.on_message`, `@bot.on_due` and `@bot.on_callback`; a
  `key` is 1 to 64 characters among `A-Z a-z 0-9 _ . : -`. Without `@bot.on_status`, `.track` raises.
  `@bot.on_status` needs `@bot.on_message`. With no kind listed, the four come.
- **`ctx.reply_window_until`**: in a message, a reminder, a return address or a status, until when a
  free message may still go to this person (an aware `datetime` in the bot's time zone), `None` once
  closed. `due.reply_window` still says how long is left.

Try it with no network: `bot.test_message("…").reply.tracked` is the key, then
`bot.test_status(StatusKind.READ, key="q1")` plays a status (`at=…`, `sent_at=…`, `error_code=…`,
`state=…`) and gives `.state` and `.logs`. In the terminal: `technas run . --status read --key q1`
(also on `technas invoke`).

### Settings changed without deploying: `Setting`, `ctx.settings`

A value the owner changes from the terminal or the Console, read by the code at each event: no new
version, no deploy.

```python
from technas.bot import Bot, Context, Message, Reply, Setting

bot = Bot("anglais", settings=[
    Setting("images", choices=["noir_et_blanc", "couleur"], default="noir_et_blanc",
            description="The images of the test"),
    Setting("questions", default=20),                     # a number: its type is the one of default
])


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    colour = ctx.settings["images"] == "couleur"          # always the value set now, else the default
    count = ctx.settings.get("questions", 20)
    style = ctx.settings.get("images", "noir_et_blanc")     # .get works too, with its fallback
    return Reply.text(f"{count} questions, images {'en couleur' if colour else 'en noir et blanc'}.")


handle = bot.handle
```

```bash
technas settings list anglais                 # each setting: type, choices, default, value now
technas settings set anglais images couleur   # the next event carries it
technas settings unset anglais images         # back to the default
```

- **Declared, then set**: `Setting(name, default=…, choices=[…], description=…)`. The type is the one
  of `default` (a text, a number, `True`/`False`); `choices` lists the values allowed. Technas checks
  every value against the version in service: an unknown setting or a value not allowed is refused
  (`invalid_function`), and nothing changes. A value a new version no longer allows gives the default.
- **Every event carries them**: messages, choices, files, tools, calls, AI steps, reminders, return
  addresses, statuses. `ctx.settings` is read-only; `ctx.settings["x"]` for an undeclared `x` raises
  `KeyError` that names the declared ones.
- **Not a secret**: a setting is shown in the Console and in `technas settings list`. A key goes in
  `technas secrets set`.
- From code: `t.functions.settings.list(name)`, `.set(name, "images", "couleur")`, `.unset(name,
  "images")`, `.put(name, {"images": "couleur", "questions": None})` (`None`: the default), each
  returning `FunctionSetting`s (`name`, `type`, `choices`, `default`, `value`, `is_set`). In the
  Console: one line per setting of each hosted bot.
- 20 settings per bot, 20 choices each, a text of 500 characters at most.

Try it with no network: `bot.test_message("…", settings={"images": "couleur"})` (every `bot.test_…`
takes `settings=`; an unknown setting or a value not allowed raises `SettingError`). In the terminal:
`technas run . --message "…" --setting images=couleur` (also on `technas chat`).

### What the bot keeps of a person: `ctx.profile`

`ctx.state` is the memory of a conversation, forgotten a day after the last message. `ctx.profile` is what
must stay: the level of a student, their language, their reminder choice. One dict per person and per bot,
with no end date, that the code changes in place.

```python
@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    language = ctx.profile.get("language", "fr")          # what the bot kept of THIS person
    if message.text == "B1":
        ctx.profile["level"] = "B1"                       # kept as soon as the handler returns
    if message.text == "forget me":
        ctx.profile.clear()                               # erased
    return Reply.text(f"Level {ctx.profile.get('level', 'to test')}, in {language}.")
```

- **Kept only when it changed**, when the handler returns. 4,096 bytes of JSON at most: beyond,
  `ProfileError` gives the size and the limit. Every event with a person carries it (messages, choices,
  files, tools, calls, AI steps, reminders, callbacks, statuses); a web request has none.
- **Not for sensitive data**: no health, no password, no card number. A level, a language, a choice;
  the rest in your own database.
- **What the person may ask**: what you keep of them, and to be forgotten. By number, never a list of
  everyone:

```bash
technas profile get anglais +22890000000      # what this bot keeps of this person
technas profile delete anglais +22890000000   # forget it in this bot
technas profile export +22890000000           # what EACH bot of the app keeps of them
technas profile erase +22890000000            # forget them everywhere
```

- From code: `t.functions.profiles.get(name, number)`, `.delete(name, number)`, `.export(number)`
  (`{bot: profile}`), `.erase(number)` (the bots that kept something). In the Console: the same search by
  number. The profile also goes with the bot (`technas remove`).

Try it with no network: `turn = bot.test_message("B1", profile={"language": "en"})`, then `turn.profile`
(every `bot.test_…` takes `profile=` and its result has `.profile`). In the terminal: `technas run .
--message "B1" --profile '{"language": "en"}'`; the profile is kept in `.technas/profile.json` for the next
run (`--profile '{}'` starts over).

### The documents of a bot: `ctx.db`

`ctx.profile` holds a few short values per person. For a list that grows (every test of a student, every answer,
every order), the bot keeps documents in its own database, kept by Technas:

```python
from technas.bot import Bot, Context, Message, Reply
from technas.db import Desc, Gte, Push, Set, Where

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    sessions = ctx.db.collection("sessions")
    sessions.insert({"student": message.sender, "kind": "test", "score": 15}, ttl_days=7)   # gone after 7 days
    mine = sessions.find(Where(student=message.sender), sort=Desc("created_at"), limit=20)
    good = sessions.count(Where(student=message.sender, score=Gte(10)))
    sessions.update(Where(id=mine[0].id), Set(reviewed=True), Push(notes="revu"))
    return Reply.text(f"{len(mine)} sessions, {good} passed.")
```

- **Objects, not operators**: `Where(field=value)`, `Gt`, `Gte`, `Lt`, `Lte`, `Ne`, `In`, `NotIn`, `Exists`, `Or(…)`;
  `level__name="B1"` names a field inside a field; `Where(id=doc.id)` one document; `sort=Asc(…)` or `Desc(…)`
  (`"created_at"`: the order they were kept); `limit` (100 at most), `skip`; `Set`, `Unset`, `Inc`, `Push`.
  `find`, `first`, `get`, `count`, `update`, `delete` (`Where()`: all of them), `drop`; `ctx.db.collections()`.
- **Synchronous**: each call is one quick round trip to Technas, no `await`.
- **A document** is a dict or a dataclass of yours (`doc.to(Session)` gives it back), 32 KB of JSON at most;
  `id` is the one key you cannot use. `ttl_days` gives it a lifetime; without it, it stays until deleted.
- **Limits**: 20 collections per bot, 10,000 documents per collection, and the quota of the account (bytes kept and
  operations of the day). A mistake raises `QueryError` before any call; `DocumentTooLarge`, `LimitReached`,
  `QuotaExceeded`, `DatabaseUnavailable` say what happened.
- **Walled**: the bot never sees the address nor the password of the database, and no other bot can read its
  documents. Every document written during the turn of a person is tied to them: `ctx.db.forget_person()` deletes
  everything they left in the bot, in one call. Removing the bot removes its documents.

`technas run` and `technas chat` give the bot a database of this machine, kept from one run to the next in
`.technas/` (`rm .technas/db.*` starts over). In your tests: every `bot.test_…` shares `bot.test_db`, a database in memory with the same rules
(`bot.test_db.collection("sessions").count()`, `bot.test_db.clear()`, `bot.test_db.now` moves its clock). A bot
deployed before 0.20.0 must be deployed again to use `ctx.db`.

### A cache and a SQL database: `ctx.db.cache`, `ctx.db.sql` (0.42.0)

```python
if ctx.db.cache.incr(f"minute:{message.sender}", ttl=60) > 5:     # 5 messages a minute
    return Reply.text("One moment, please.")

sql = ctx.db.sql
sql.execute("create table if not exists orders (client text, total int)")
sql.execute("insert into orders (client, total) values (:client, :total)", client=message.sender, total=12)
top = sql.query("select client, sum(total) as t from orders group by client order by t desc", limit=10)
with sql.transaction() as tx:                                     # all or nothing
    tx.execute("update stock set n = n - 1 where item = :item and n > 0", item="tee")
    tx.execute("insert into orders (client, total) values (:c, :t)", c=message.sender, t=15)
```

- `ctx.db.cache` (`Cache`): `get`, `set(…, ttl=, only_if_absent=)`, `delete`, `incr`, `lock`, `unlock`, `ttl`.
  Everything expires (one day by default, 30 at most); 64 KB a value, 10,000 live keys per bot.
- `ctx.db.sql` (`Sql`): PostgreSQL, a schema and a role of its own per bot; nothing else can read it. `query` returns
  `Rows` (dicts, `.columns`, `.truncated`, `.first()`, `.scalar()`), `execute` the rows changed, `transaction()` a
  `Transaction`, `tables()` the tables. Values in parameters (`:name`), one statement per call (SELECT, WITH,
  INSERT, UPDATE, DELETE, CREATE/ALTER/DROP TABLE, INDEX, VIEW), 2 s and 1,000 rows at most, 50 tables; space and
  queries per day are counted on the account and shown in the Console. Opened account by account.
- Tests: `bot.test_db.cache` and `bot.test_db.sql` (SQLite in memory: PostgreSQL-only syntax is tried on Technas).

### The conversation: `ctx.history` (0.81.0)

```python
from technas.db import Author, Entry

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    before = ctx.history.read(limit=20)                    # Entry objects, the oldest first
    text = my_model(before, message.text)
    ctx.history.add(Entry.user(message.text), Entry.assistant(text))
    return Reply.text(text)
```

- `ctx.history` (`History`) keeps what the person and the bot said, for THIS person and THIS bot: another bot cannot
  read it, and the bot cannot read the conversation of another person. For a bot that talks to its own model, or that
  needs what was said before (`ctx.history.last(Author.ASSISTANT)`, `if not ctx.history:` for a person it has not met).
- `read(limit=)`, `last(author)`, `add(*entries, keep=, ttl=)` (one call: two messages at once lose nothing),
  `replace(entries)` (a summary in place of a long exchange), `clear()`. An `Entry` has `author` (`Author.USER`,
  `Author.ASSISTANT`), `text` and `at`.
- A sliding window, not an archive: the 50 last entries stay (`keep`: 200 at most), 7 days after the last write (`ttl`:
  30 days at most). An entry is 16,000 characters at most, a call 50 entries at most: past that the call is refused
  (`DocumentTooLarge`, `QueryError`), nothing is cut. A turn nobody wrote (`@bot.on_schedule`) has none: `NoConversation`.
- The cache gained what goes with it: `with ctx.db.cache.acquire("report", ttl=15) as lock:` gives a `Lock` only its owner
  releases (`lock.acquired`, `lock.release()`, `lock.keep()`), `incr(key, ttl=60, renew=True)` starts the life of a
  counter again at each call, `ctx.db.cache.scoped(f"person:{message.sender}:")` puts every key under a prefix.
- Tests: `bot.test_db.history_of("22890000000").read()`. A bot deployed before 0.81.0 is deployed again to use it.

### A graph: `ctx.db.graph` (0.43.0)

A graph per bot, in the same PostgreSQL as `ctx.db.sql` and under the bot's own role, opened with it.

```python
g = ctx.db.graph
g.merge_node("Student", ctx.user.id, level="B1")
g.merge_edge(("Student", ctx.user.id), "REVISED", ("Word", "breakfast"), inc={"times": 1})
friends = g.neighbors(("Student", ctx.user.id), "KNOWS", depth=2)      # Node: .key, .props, .depth
route = g.shortest_path(("Place", "Lomé"), ("Place", "Kara"), "ROAD")  # Path of Node, .edges
```

No query language: depth 6, 1,000 nodes returned, 100,000 nodes and 500,000 links per bot. In tests,
`bot.test_db.graph` runs in memory with the same bounds.

### A file the bot makes: `ctx.media.put`

A bot sends a file by an `https://` address only, and a synthesized audio is bytes. `ctx.media.put` keeps the
file for a few days and gives its link:

```python
from technas import Speech
from technas.bot import Bot, Context, Message, Reply
from technas.files import FileType

bot = Bot("listening")

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    audio = Speech().synthesize("Listen: the present perfect.")
    link = ctx.media.put(audio.audio, content_type=FileType.MP3, ttl_days=3)
    ctx.log("kept", link.size, "bytes for", link.credits_charged, "credits")     # never log the link itself
    return Reply.audio(link)

handle = bot.handle
```

- The link **is** the address (a `str`): give it to `Reply.audio(…)`, `Reply.image(…)`, `Say(…).audio(…)`. It
  also says `link.expires_at`, `link.size`, `link.content_type` and `link.credits_charged`.
- **Bounded**: 5 MB a file; `FileType.MP3`, `OGG`, `PNG` or `JPEG`, checked on the content itself; 1 to 7 days
  (3 by default), after which the file and its link are gone; a quota of files per bot and per day.
- **Charged** in the AI credits of the account, as `llm` and the voice. Without credits: `NoCreditsForFile`, and
  nothing is kept.
- Errors: `FileTooLarge`, `UnsupportedFileType`, `FileQuotaExceeded`, `NoCreditsForFile`, `FilesUnavailable`,
  `FilesNotAvailable`. Each call is synchronous: no `await`.
- The link opens the file without a key: never write it in a log.

In your tests nothing leaves the machine: `bot.test_files.stored` lists what the turns kept, and
`bot.test_files.data_of(link)` gives the bytes. A bot deployed before 0.24.0 must be deployed again to use
`ctx.media`.

### Keep the caller on the line

A check takes a few seconds at your server, and the person is on the phone. Ask `ctx.later` (or
`ctx.callback`) in `@bot.on_call_start`, `@bot.on_call_speech` or `@bot.on_call_keys`, and say that you
are looking: the person waits on the line, and the voice says the result.

```python
from technas.bot import CallKeys, Context, Due, Reply, Say


@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:
    ctx.later(after=5, data={"commande": entry.digits})     # call back in 5 s
    return Say("Je regarde votre commande, restez en ligne.")  # the voice says it: nothing else will


@bot.on_due
def order_checked(due: Due, ctx: Context) -> Reply:
    state = read_order(due.data["commande"])
    # The same Reply for both cases. Still on the call (due.on_call): the voice says the text, and the
    # link leaves by message. The call is over: both are written.
    return (Reply.text(f"Votre commande {due.data['commande']} est {state}. Je vous envoie le suivi par message.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{due.data['commande']}"))
```

The exact rule:

- **The call is still going on** when the reminder is due: `due.on_call` is `True`
  (`due.channel is Channel.CALL`, `due.call_id` is the `id` of the call). The voice SAYS the texts of
  what you return (600 characters at most, as one sentence); its links, files and choices leave by
  message, if WhatsApp's 24 hours are open. A hand-off at the end (`Reply.handoff(…)`,
  `Say(…).handoff()`) ends the call and tells your team; `Say(…).hangup()` hangs up after the sentence.
  A `Say` works too, with its `.text(…)`, `.link(…)` and files.
- **The call is over, or the voice cannot say it**: the same answer is written on WhatsApp, if the 24
  hours are open (the last message of the person, not the call, opens them); else nothing leaves, and
  `ctx.state` is kept. `due.on_call` is `False`: a `Say` is refused then, return a `Reply`.
- **Your code is called ONCE**, wherever the answer goes (unless it fails: then it is played again, see above).
- **Nothing tells the person to wait**: say it yourself in the turn that asks the reminder
  (`Say("Je regarde, restez en ligne.")`), and keep the delay short (a few seconds).
- `@bot.on_callback` follows the same rule (`result.on_call`).

Try it: `bot.test_due({"commande": "42"}, channel=Channel.CALL)` gives `.say` (what the voice says) and
`.reply` (what leaves by message); `bot.test_call_keys("42")` gives `.later`. In the terminal:
`technas run . --due '{"commande": "42"}' --channel call` (on this machine only: a try at Technas is
always written).

### Step into the Technas AI

In a flow step built with `ai_with_functions(bot)`, the AI of Technas answers. Your bot steps in at
four moments, and adds its own instructions:

```python
from typing import Optional

from technas.bot import AiReply, Bot, Context, Decision, Message, Reply, ToolCall

bot = Bot("garde", fallback="Un conseiller vous répond dans un instant.")
bot.instructions("Vouvoie toujours. Ne parle jamais de la concurrence.")   # ADDED to the rules of Technas

@bot.before_reply
def before(message: Message, ctx: Context) -> Optional[Reply]:            # before the AI answers
    if message.text.strip().lower() == "horaires":
        return Reply.text("Ouvert de 8 h à 18 h.")                         # the AI is not called
    return None

@bot.on_tool_call
def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:            # before each tool the AI calls
    if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
        return call.deny("Un remboursement de plus de 100 est fait par une personne.")
    return call.allow()                              # or call.replace(montant=50): the other arguments stay; None allows

@bot.after_reply
def sign(reply: AiReply, ctx: Context) -> Optional[str]:                  # before the answer is sent; None: unchanged
    return reply.text + "\n\nBoutique Awa"

@bot.on_unknown
def unknown(message: Message, ctx: Context) -> Optional[Reply]:           # the AI does not answer; None: our hand-over
    return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit.")

handle = bot.handle
```

| Handler | Receives | Returning `None` | Returning something |
|---|---|---|---|
| `@bot.before_reply` | `Message` | The AI answers | A `Reply` or a `str`: the bot answers, the AI is not called and no AI credit is spent |
| `@bot.on_tool_call` | `ToolCall`: `.tool`, `.arguments` (read-only), `.text` (the question) | The tool is called | `call.allow()`; `call.deny("why")`: the tool is not called and the AI reads the reason (300 characters at most); `call.replace(montant=50)` or `call.replace({"montant": 50})`: both are laid over the arguments the AI chose, so the tool is called with that argument changed and every other one as the AI wrote it |
| `@bot.after_reply` | `AiReply`: `.text` (the answer), `.question`, `.tools` (the tools called) | The answer leaves unchanged | A `Reply` or a `str` is sent in its place |
| `@bot.on_unknown` | `Message`, with `.reason`: `unknown`, `unavailable`, `no_credits` or `off` | The hand-over of Technas is sent | A `Reply` or a `str`: the bot takes over |

- What these handlers return has 1 to 5 texts, links and a hand-over. No choices.
- `call.tool` is the name of your tool without prefix (`etat_commande`), or the full name of a tool
  of a Technas connector (`agenda__creer`).
- The bot that steps in is the **first** one named in `ai_with_functions(…)` that has one of these
  handlers. It may have no tool at all.
- Each step is one run of your bot: it counts in the calls of your account (60 a minute, 2,000 a
  day). No step spends an AI credit by itself.

`bot.instructions("…")` (once, 1 to 2,000 characters) **adds** your instructions after the rules
of Technas, as the instructions of your company. It never replaces those rules, which cannot be
read or changed. Yours are kept as secret as ours: an answer that repeats seven words in a row of
them is held back, and the API only says whether a bot has instructions (`Function.instructions`),
never their text.

Try the four steps with no model called:

```python
from bot import bot
from technas.bot import UnknownReason

assert bot.test_before_reply("horaires").reply.texts == ("Ouvert de 8 h à 18 h.",)
assert bot.test_before_reply("Où est ma commande ?").passed                          # the AI answers
decision = bot.test_tool_call("rembourser", montant=150).decision                    # the tool is not run
assert decision.denied and decision.reason.startswith("Un remboursement")
assert bot.test_after_reply("Elle part demain.", question="Où est ma commande ?").reply.texts[0].endswith("Boutique Awa")
assert bot.test_unknown("Vous livrez sur Mars ?", reason=UnknownReason.UNKNOWN).reply.hands_off
```

When a step fails, Technas decides:

| What fails | What happens |
|---|---|
| `@bot.before_reply` crashes or is too slow | The AI answers |
| `@bot.on_tool_call` crashes or is too slow | The tool is **not** called, and the AI is told the service does not answer: a guard that falls never lets through what it had to stop |
| `@bot.after_reply` crashes or is too slow | The answer of the AI leaves unchanged |
| `@bot.on_unknown` crashes or is too slow | The hand-over of Technas is sent |

### Limits

- The archive: 10 MB zipped, 50 MB unzipped and 5,000 files at most, packages included, checked
  before anything is sent. Left out: `.git`, `__pycache__`, `.venv`, `venv`, `.technas`,
  `.pytest_cache`, `.env*`, `*.pyc`, `.DS_Store` and links. `node_modules` is **included**.
- 5 bots per account, 10 versions kept per bot, 20 secrets of 4 KB each.
- A run: 1 to 30 seconds (`timeout`, 3 by default), 6 at most for a bot with tools, call handlers
  or steps into the AI; 128 MB; an answer of 64 KB at most.
- A reply: 5 actions at most; a text of 3,500 characters; 2 links (`https://`, a button of 20
  characters); 3 files (an `https://` address of 2,000 characters, a caption of 1,000); one quote;
  1 to 10 choices (a title of 20 characters), which end the reply: up to 3 they are buttons, beyond
  that a WhatsApp list (a line holds 24 UTF-16 units, an emoji counts 2); a pick comes back the same way.
  A choice may carry a description, `Choice("solde", "Mon solde", "Messages et date de fin")` (72 units): only a list
  shows it, so the choices are then a list even at 3 or fewer. `list_button="Voir les raccourcis"` (20 units) names the
  button that opens the list.
- A file received: 16 MB at most, kept 24 hours, read through a link that lives 15 minutes; only
  for a bot with `@bot.on_media` or `Bot(…, media=True)`.
- `ctx.state`: 4,096 bytes of JSON, kept one day after the last message.
- Tools: 8 per bot, a description of 10 to 600 characters.
- A call: a greeting of 3 to 400 characters; 1 to 600 characters said per turn; 3 WhatsApp messages
  (texts, links and files) per turn and after the call; one bot per account. An entry on the keypad:
  32 keys, ended by `#` or 3 seconds without a key. With `calls=Calls.AI`: the same 8 tools as in
  writing, 40 tool calls per call (an entry on the keypad counts as one).
- A step into the AI: 1 to 5 texts, links, files and a hand-over, no choices; a deny reason of 300
  characters; instructions of 1 to 2,000 characters, once per bot.
- From code: text, link, files by their `https://` address, choices and hand-over. A file the bot
  would build itself (bytes) cannot be sent yet; payment steps stay in the flow.
- Outbound network is open: name each host your code calls in `Bot(network=["api.example.com"])`.

### From the terminal, from code, from an agent

| Command | What it does |
|---|---|
| `technas guide` | The whole guide, offline. `--json` for a program |
| `technas init [directory] [--runtime python\|node] [--more\|--menu]` | Creates `technas.json` and a bot to start from. Never replaces a file. `--name` sets the name (default: the folder's). `--menu`: a menu with a sub-menu, a number kept in `ctx.db`, and its tests, the shortest start. `--more`: the complete, commented model with its tests and a second file; `technas init --more` alone creates `mon_bot_exhaustif`. `technas init` alone, in a terminal, asks the name, the language and the model |
| `technas run [directory] --message "42"` | Plays the bot on your machine: no key, no deploy. Also `--choice oui`, `--state '{…}'`, `--tool etat_commande --arg numero=42`, `--secret CLE_API=test`. A file a person sends: `--media ./photo.jpg` (`--message` is then its caption); a message answered: `--reply-to ID`; a place: `--location 6.13,1.22`. A call: `--call-start`, `--call-speech "…"`, `--call-keys 1234 [--keys-end timeout]` (the keys typed, without the ending `#`), `--call-end [--reason silence]`. A step into the AI: `--before-reply "…"`, `--tool-call rembourser --arg montant=150`, `--after-reply "answer" [--message "question"]`, `--unknown "…" [--reason no_credits]`. No call is placed and no model is called. The memory of the conversation is kept between two runs in `.technas/state.json`. `--raw`: the answer of the code alone, as JSON |
| `technas chat [directory]` | Talks with the bot on your machine, in a terminal: you write, you pick a button with the arrows, the memory and the logs show in the margin, until Ctrl-C. `/media ./photo.jpg caption` sends a file, `/reset` forgets the conversation. After a hand-off the bot is silent, as in production: `/handback` gives the conversation back to it. Out of a terminal: an error that says to use `run` |
| `technas check [directory]` | Everything `deploy` verifies (the bot loads, manifest, limits, packages, archive), and nothing is sent |
| `technas deploy [directory]` | Checks, installs the packages, puts a new version in service. `--no-cache`, `--no-key`, `--note "…"` (what this version changes), `--track internal` or `external` (this version for the people of a test only) |
| `technas list` | Your bots; under a bot with a listing: its listing, its `wa.me` link and the QR code of the link |
| `technas versions <name>` | The versions kept, and the one in service |
| `technas tracks <name> [--add NUMBER]` | The tests of a bot and its production: versions, testers, the link to share, what the testers wrote |
| `technas promote <name> --from internal\|external [--to production]` | Moves a tested version up, without a new deploy. Default: one step up |
| `technas rollback <name> [version]` | Back to the previous version, or to the one you name |
| `technas secrets set <name> <KEY>` | Sets a secret. The value is read on standard input, or asked without echo on a terminal. **Never an argument** |
| `technas secrets unset <name> <KEY>` / `technas secrets list <name>` | Removes a secret / lists the names (values never come back) |
| `technas settings set <name> <setting> <value>` | Changes a setting of the bot (`ctx.settings`), without deploying: the next event carries it |
| `technas settings unset <name> <setting>` / `technas settings list <name>` | Back to the default / each setting with its type, choices, default and value now |
| `technas channels connect <name> <instagram\|messenger\|whatsapp> --return-url URL [--expires-in N] [--reference ID] [--quiet-after-team-reply MINUTES]` | A link that connects an Instagram account, a Facebook page or a WhatsApp number to the bot: its owner opens it. Prints the link, how long it is valid, and what the return page receives |
| `technas channels disconnect <name> <channel> <account>` | The bot answers nothing on this account any more |
| `technas channels list <name>` | The accounts connected: channel, name, open or not, minutes of silence after a reply of the team |
| `technas logs <name> [-n 20] [--follow]` | The last runs: outcome, duration, what `ctx.log` wrote. `--follow` looks every 2 seconds and prints the new runs, until Ctrl-C |
| `technas invoke <name> --message "42"` | Runs the version in service once. Also `--choice`, `--state`, `--tool … --arg key=value`, `--raw`, `--media https://…` (an address the hosted bot reads), `--reply-to`, `--location`, the call and AI options of `run` (`--call-start`, `--call-speech`, `--call-keys`, `--call-end`, `--before-reply`, `--tool-call`, `--after-reply`, `--unknown`), or the event as JSON. Sends nothing to anyone |
| `technas handoffs` | Who the bot handed over to your team, the most recent first: the number, when, what handed over (`bot`, `AI`, `call`, `failure`), what the person wrote, and whether the bot is still silent for them. `--json`: the answer of the API |
| `technas phone` | The phone numbers your bot answers calls on, one per line: the number, then `shared` (lent by Technas) or `own` (yours). `--json` for the raw answer |
| `technas handback <number>` / `technas handback --all` | Gives a conversation back to the bot: it answers this person again, now (`--all`: everyone who is with your team) |
| `technas remove <name>` | Deletes the bot, its versions and its secrets |
| `technas upgrade [--check]` | Installs the latest version of `technas` with the Python that runs the command. `--check` only says whether there is one |
| `technas mcp` | The same commands for a coding agent, as an MCP server on standard input and output |

In a terminal the command draws: colours, each step of `check` and `deploy` live, a conversation
for `run` and `invoke` (the person, each message of the bot, `[Button] https://…` for a link,
`[ Yes ]  [ No ]` for choices, `[image photo.jpg · 120.4 KB]` for a file received, `[image] https://…` for a file
sent, `replying to <id>` under a message that quotes, the memory kept, then `ok · v3 · 41 ms` and the logs). Colours are
cut by `--json` (always: its output is data, the same in a terminal and out of one), `TECHNAS_PLAIN=1`
(also nothing that moves, no closing joke), `--no-color`, `NO_COLOR`, `TERM=dumb`, `CI`, and when the
output is not a terminal; `FORCE_COLOR=1` forces them. Nothing is asked and nothing moves out of a
terminal, and the MCP server never writes a control character.

A voice call and the steps into the AI are drawn the same way, with who speaks in front:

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

| You play | What is drawn |
|---|---|
| `--call-start` | `Bot (voice) › …`: the greeting |
| `--call-speech "…"` | `Caller › …`, `Bot (voice) › …`, each WhatsApp message asked for as `Bot › …`, then `hangs up` or `handed over to a person of your team` when the call ends there |
| `--call-keys 1234` | `Caller › keys 1234 #` (or `(then 3 s without a key)`, `(32 keys, the most)` with `--keys-end`), then as `--call-speech` |
| `--call-end` | `Call ended · <reason> · <n> s · <n> turns`, then the messages sent as `Bot › …`, or `nothing sent` |
| `--before-reply "…"` | `Test › …`, then `Bot › …`, or `left to the Technas AI` |
| `--tool-call name --arg key=value` | `AI › name(key=value)`, then `✓ allowed`, `✗ denied · <reason>` or `! replaced · key=value, …` |
| `--after-reply "…"` | `AI › …`, then `Bot › …` (what replaces it), or `sent as it is` |
| `--unknown "…"` | `Test › …`, `AI › does not know (<reason>)`, then `Bot › …`, or `the Technas handover is sent` |

`technas check` adds rows to its table for such a bot: `calls` (with `@bot.on_call_keys`, it adds `the keys pressed`), `ai` (the steps your code
takes) and `instructions` (`yes`: that there are some, never their text).

Every command takes `--json` and exits 0 when it worked, 1 on an error, 2 on a wrong command line.
An error prints `error: <code>: <message>`, one defect per line, then `fix:` and what to do. Neither
your Technas secret nor the value of a secret of the bot is ever printed.

Like `git` or `gh`, the command says when a newer version exists: after a command, at most once a
day, two lines on standard error (`technas X.Y.Z is available (you have A.B.C).`, then
`Update: technas upgrade`). Never with `--json`, never when standard error is not a terminal, never
for `mcp` and `guide`; `TECHNAS_NO_UPDATE_CHECK=1` (or `CI`) turns it off. The look is one GET on the
public tags of this repository: nothing about you is sent, and a failure is silent.

For an agent, add the server to its MCP configuration:

```json
{ "mcpServers": { "technas": { "command": "technas", "args": ["mcp"], "env": { "TECHNAS_SECRET": "tps_test_…" } } } }
```

Its tools are `technas_guide`, `technas_init`, `technas_check`, `technas_run`, `technas_deploy`,
`technas_list`, `technas_versions`, `technas_tracks`, `technas_promote`, `technas_rollback`, `technas_logs`, `technas_invoke`,
`technas_remove` and `technas_secrets_list`. No tool sets a secret: its value must never pass
through an agent, so the agent gives you the command `technas secrets set <name> <KEY>` to run.
`technas_run` and `technas_invoke` also play a call (`call_start`, `call_speech`, `call_keys` with
`keys_end`, `call_end`, `reason`) and a step into the AI (`before_reply`, `tool_call` with `arguments`, `after_reply`,
`unknown`).

`t.functions` does what the command does:

```python
from technas import Technas
from technas.functions import (Country, FunctionsError, call_speech_event, check, message_event, run_local, tool_call_event,
                               tool_event)

run = run_local("./suivi_commande", message_event("42"))     # on this machine: Invocation(ok, outcome, ms, response, logs)
run_local("./accueil", call_speech_event("Où est ma commande ?"))        # one turn of a call; no call is placed
run_local("./accueil", tool_call_event("rembourser", {"montant": 150}))  # what the guard decides; the tool is not run
check("./suivi_commande")                                    # raises FunctionsError with .defects when something is wrong

t = Technas()
try:
    fn = t.functions.deploy("./suivi_commande")          # Function: name, version, events, tools, versions, secrets, instructions…
except FunctionsError as e:
    raise SystemExit("\n".join([e.code, *e.defects]))    # invalid_function: what to fix, one sentence each
t.functions.secrets.put(fn.name, {"CLE_API": "…", "ANCIENNE": None})   # None removes; only the names come back
t.functions.settings.set(fn.name, "images", "couleur")   # ctx.settings, no deploy; .unset, .list, .put
t.functions.channels.list(fn.name)                       # the Instagram accounts and Facebook pages connected; .link, .disconnect
run = t.functions.invoke(fn.name, tool_event("etat_commande", {"numero": "42"}))
for log in t.functions.logs(fn.name, limit=20):          # Log: at, version, event, outcome, ms, lines
    print(log.outcome, log.ms, log.lines)
t.functions.rollback(fn.name)                            # or rollback(fn.name, 2)

# Test before production (opened bot by bot): your team, then the people you invite, then everyone
from technas.bot import Track

t.functions.deploy("suivi_commande", track=Track.INTERNAL)
t.functions.add_testers(fn.name, ["22890000000"])
tests = t.functions.promote(fn.name, Track.INTERNAL, Track.EXTERNAL)
print(tests.external.link, tests.feedback)               # the link to share, what the testers wrote
t.functions.promote(fn.name, Track.EXTERNAL, Track.PRODUCTION)
t.functions.list(); t.functions.get(fn.name); t.functions.remove(fn.name)
t.functions.handoffs()                                   # who is with your team; hand_back(number), hand_back_all()
t.functions.envelope()                                   # messages left today and this month (Envelope); set_daily_cap(n); set_alerts(Threshold.percent(20)); set_auto_top_up(AutoTopUp(…)); message_price(country=Country.TG)
```

Errors are `FunctionsError` (`from technas.functions import FunctionsError`): `invalid_function` (read `defects`; raised before any call
when the folder itself is wrong), `not_found`, `unavailable` (hosting is stopped for the moment at Technas),
`invalid_request`, `rate_limited`.

The events of a call and of the AI have their builders too, for `run_local` and `invoke`:
`call_start_event()`, `call_speech_event("…", turn=1, elapsed=0)`, `call_keys_event("1234", end=KeysEnd.TERMINATOR)`,
`call_end_event(reason=CallEndReason.SILENCE)`,
`before_reply_event("…")`, `tool_call_event("rembourser", {"montant": 150})`,
`after_reply_event("answer", text="question")`, `unknown_event("…", reason=UnknownReason.UNKNOWN)`.
`Function.instructions` is `True` when the bot adds instructions to the AI; their text never comes
back.

**Objects instead of dicts**: a tool may return a dataclass of yours, and `ToolResult(order)` and
`Json(booking)` take one too. It is unfolded into a JSON object when the result is built, with
everything inside it: another dataclass, a list, a constant of an `Enum` (its value), a `datetime`
or a `date` (its ISO text), a `Decimal` (a number), a `Money`
(`{"amount": 5000, "currency": "XOF"}`). One rule for both. A value that cannot be written as JSON is
refused right there, with a sentence, not when the answer leaves. A `dict`, a `list` and a `str` are
still accepted and give the same answer as before. What travels stays JSON: the object is unfolded
in your own code, and that costs nothing you can measure next to one exchange on the network.

### The wire format (for reference)

You never write this: `Bot`, `Reply`, `Say`, `ToolCall` and `ToolResult` produce it, and `technas.json` only says
where the code is (`{"runtime": "python", "entree": "bot.py"}`). It is what Technas sends and reads,
keys in French like the flows, and what a bot written for 0.5.0 (a bare `handle(event, ctx)` with a
full `technas.json`) still uses: such a bot deploys unchanged.

| Your code receives | When | It returns |
|---|---|---|
| `{"type": "whatsapp.message", "channel": "whatsapp", "text", "from", "name", "id", "choice", "media": {"kind", "mime", "size", "name", "url", "expires"} \| null, "media_refused", "reply_to": {"id"} \| null, "location": {"latitude", "longitude"} \| null, "country", "language", "timezone", "now", "state"}` | a person writes in a step whose action is `{"type": "ia", "fonction": "suivi_commande"}` | `{"actions": […], "etat": {…}}`: 1 to 5 actions among `{"type": "texte", "texte"}`, `{"type": "lien", "texte", "bouton", "url"}`, `{"type": "media", "genre": "image" \| "audio" \| "video" \| "document", "url", "legende", "nom"}` (3 at most), `{"type": "choix", "texte", "options": [{"id", "titre"}]}` and `{"type": "humain", "texte"}`; `"citer": "<id>"` makes the first message quote that one; `etat` replaces the memory (`null` erases it) |
| `{"type": "connector.tool", "outil": "etat_commande", "arguments": {…}, "from": "…"}` | the AI of a step whose action is `{"type": "ia", "fonctions": ["suivi_commande"]}` calls one of your tools | `{"contenu": …, "liens": […]}` |

| `{"type": "call.start", "call"}` | a person calls the number | `{"dire": "…"}`: 3 to 400 characters |
| `{"type": "call.speech", "call", "text", "turn", "elapsed"}` | the caller just spoke | `{"dire": "…", "fin": "raccrocher" \| "humain", "actions": […]}`: `dire` of 1 to 600 characters, required; 0 to 3 actions `texte`, `lien` or `media` |
| `{"type": "call.keys", "call", "keys", "end", "turn", "elapsed"}` | the caller typed keys (`end`: `terminator`, `timeout` or `max`; `keys` without the ending `#`) | the answer of `call.speech` |
| `{"type": "call.end", "call", "reason", "duration", "turns", "transcript": [{"who", "text"}]}` | the call is over | `{"actions": […]}`: 0 to 3 actions `texte`, `lien` or `media`; `{}` is valid |
| `{"type": "ai.before_reply", "text"}` | before the AI of an `{"type": "ia", "fonctions": […]}` step answers | `{"passer": true}` or `{"actions": […]}`: 1 to 5 actions `texte`, `lien`, `media`, `humain` |
| `{"type": "ai.tool_call", "tool", "arguments", "text"}` | before each tool the AI calls | `{"decision": "permettre"}`, `{"decision": "refuser", "raison": "…"}` or `{"decision": "modifier", "arguments": {…}}` |
| `{"type": "ai.after_reply", "text", "reply", "tools"}` | the AI wrote its answer | `{"passer": true}` or `{"actions": […]}` |
| `{"type": "ai.unknown", "text", "reason"}` | the AI does not answer | `{"passer": true}` or `{"actions": […]}` |

Every call and AI event also carries `from`, `country`, `language`, `timezone`, `now` and `state`,
and every answer accepts `etat`.

The manifest sent by `deploy`: `nom`, `runtime`, `entree`, `evenements`, `outils`
(`nom`, `description`, `parametres`), `delai_s`, `reseau`, `repli`, `fuseau`, `langue`, `consignes`
(what `bot.instructions(…)` adds), `medias` (`true` for a bot that reads the files people send:
without it Technas hands over none), `equipe` (`{"email": "…"}`: who is told at each hand-off, set by
`Bot(…, team=Team(email="…"))`). A message of Instagram or Messenger comes under its own type
(`instagram.message`, `messenger.message`) with the same shape: the bot treats every type that ends in `.message` as a message.

## A JSON API, hosted for you (`technas.web`)

> **Pilot.** The web opens account by account. Until then `technas deploy` answers
> with a clear refusal, and everything on your machine works.

A hosted function can also be a small JSON API: a web request comes in, JSON goes out. For a booking
form, a price list, a status page fed by your code. **JSON only**: no page, no HTML, no cookie, no
session, no cache, no domain of your own. A function is either a bot or a web app, never both: two
folders, two names, the same account.

```python
# web.py
from dataclasses import dataclass

from technas.bot import Context
from technas.web import App, Json, Origin, Request, Status


class Path:                                    # the addresses, written once
    PRICES = "/api/tarifs"
    PRICE = "/api/tarifs/{code}"               # request.params["code"]
    BOOKINGS = "/api/rendez-vous"


@dataclass(frozen=True)
class Booking:                                 # what POST /api/rendez-vous expects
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


@app.post(Path.BOOKINGS, body=Booking)         # a body that does not fit: 422, book() is not called
def book(request: Request, ctx: Context) -> Json:
    booking = request.body                     # a Booking
    ctx.log("booking", booking.service, booking.day)
    return Json({"number": request.id}, status=Status.CREATED)


handle = app.handle                            # Technas calls handle(event, ctx): keep this line
```

```bash
technas init my_api --web                      # web.py, test_web.py, technas.json
technas run my_api --web                       # http://127.0.0.1:8787 (--port 8080 changes the port)
curl http://127.0.0.1:8787/api/tarifs          # in another terminal
technas run my_api --get /api/tarifs           # one request, without a server
technas run my_api --post /api/rendez-vous --data '{"service": "vidange", "day": "2026-12-20", "phone": "+22890000000"}'
technas check my_api                           # everything deploy verifies; nothing is sent
technas deploy my_api                          # prints the public address
technas invoke my_api --get /api/tarifs        # one request on the version in service
technas logs my_api                            # method, declared path, status
```

`technas run . --web` serves the app on `127.0.0.1` only, with the standard library, until Ctrl-C: one
line per request (method, path, status, duration, then what `ctx.log` wrote). It answers 404, 405, 413,
400 and the preflight as Technas does, without calling your code, and reads the code again at each
request. The limits per minute are not played there. `--put`, `--patch` and `--delete` exist next to
`--get` and `--post`; what follows `?` in the path is the query, and `--origin https://example.com` plays
what the browser of a page of that site sends. What Technas answers alone reads word for word on your
machine: `{"error": "not_found", "message": "Not found"}`, `method_not_allowed` (with the `Allow`
header), `payload_too_large`, `bad_request`, `unavailable`.

**The objects** (`from technas.web import …`):

| | |
|---|---|
| `App(name, origins=[…], timeout=3, timezone=Timezone.AFRICA_LOME, language=Language.FR, network=[…], sdk=False)` | The app. `@app.get(path)`, `@app.post(path, body=Type)`, `@app.put`, `@app.patch`, `@app.delete` (or `@app.route(Method.GET, path)`), `app.routes` (each one a `Route`), `app.manifest()`, `app.handle` |
| `Request` | `.id`, `.method` (`Method.GET`, `Method.POST`, `Method.PUT`, `Method.PATCH`, `Method.DELETE`), `.path`, `.params`, `.query`, `.headers`, `.body`, `.visitor`, `.origin`; `request.query_as(Type)` reads the query into a dataclass |
| `Json(value, status=Status.OK)` | What a route returns: a dataclass, a list, a dict, a text, a number, `None`, unfolded by the same rule as a `ToolResult`. `Json.error(Status.NOT_FOUND, "unknown service")` answers `{"error": "not_found", "message": "unknown service"}` |
| `Status` | `OK`, `CREATED`, `ACCEPTED`, `BAD_REQUEST`, `UNAUTHORIZED`, `FORBIDDEN`, `NOT_FOUND`, `CONFLICT`, `GONE`, `UNPROCESSABLE`, `TOO_MANY_REQUESTS`, `SERVER_ERROR`, `UNAVAILABLE`. A status is its number (`Status.OK == 200`); any whole number from 200 to 599 is accepted, except 204 and 304 |
| `Origin("https://example.com")`, `Origin.local(5173)`, `Origin.ANY` | The sites whose pages may read the answers from a browser: 5 at most, or `Origin.ANY` alone. None: no page of another site reads them; a call from a server always passes |
| `Served` | What `app.test_get(path)`, `app.test_post(path, body)`, `app.test_put`, `app.test_patch`, `app.test_delete` and `app.test_request(method, path)` return: `.status`, `.json`, `.logs`, `.ok` |
| `WebError`, `Unprocessable` | The app is written wrong (raised where the object is built) / what the visitor sent does not fit (`.fields`) |
| Constants | `EVENT` (`"web.request"`), `HEADERS`, `MAX_ROUTES` (20), `MAX_ORIGINS` (5), `MAX_PATH` (200), `MAX_BODY_BYTES` (16 KB), `MAX_RESPONSE_BYTES` (64 KB), `TEST_REQUEST_ID`, `TEST_VISITOR` |

- **Paths are the only free texts**: keep them in one class of constants. Lowercase letters, digits,
  dots, hyphens and underscores between two `/`, or one parameter between braces (`{code}`). A fixed
  part wins over a parameter. No `/` alone, no final `/`.
- **A typed body**: `body=Booking`, a dataclass. A missing field, a field the class does not name or a
  wrong type answers 422 `{"error": "unprocessable", "message": "The body does not fit: `phone` is
  missing.", "fields": ["phone"]}` and your function is not called. Types: `str`, `int`, `float`,
  `bool`, `Optional[…]`, `Literal[…]`, `List[…]`, `Dict[str, …]`, an `Enum` of yours, another dataclass.
- **What the request carries**: three headers only (`accept-language`, `content-type`, `user-agent`),
  never a cookie, never an authorization. `request.visitor` is an opaque text, the same for one visitor
  during one day, never an address.
- **No memory**: `ctx.state` raises in a web app. `ctx.secret`, `ctx.log`, `ctx.now()` and
  `ctx.technas` (with `sdk=True`) work as in a bot. Keep what must last in your own storage.
- **Failures**: a route that raises answers 500 `{"error": "server_error"}` and the trace goes to
  `technas logs`. A code that crashes, is too slow or answers wrong: the visitor receives 502.
- **Limits**: 16 KB received, 64 KB answered, 20 routes, 5 origins, 20 requests a minute per visitor
  **for now**. The web has its own counters, apart from those of the bots (for now 1 request at a
  time, 60 a minute and 2,000 a day per account): a busy API never makes a bot send its fallback.
- **The public address** carries a random id, not the name of the app. It is not a secret: what must
  stay private is checked by your code. `technas deploy` and `technas list` print it;
  `t.functions.get(name).web.url` reads it from code.

Its tests need no network and no key:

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

From code: `from technas.functions import web_event`, then
`t.functions.invoke("garage_api", web_event(Method.GET, "/api/tarifs"))` or
`run_local("./garage_api", web_event(Method.POST, "/api/rendez-vous", body={…}))`. For reference, the
manifest the `App` writes adds `"evenements": ["web.request"]` and
`"web": {"routes": [{"method": "GET", "path": "/api/tarifs"}], "origines": ["https://example.com"]}`;
the event is `{"type": "web.request", "id", "method", "path", "query", "headers", "body", "visitor",
"origin"}` and the answer `{"status": 200, "json": …}`.

## AI: answers, speech and voice to voice

`t.llm` and `t.speech` call the AI of Technas with the same secret. No provider key, nothing to
configure. You pay in prepaid AI credits (one balance per app and per mode, shared with the AI of
WhatsApp flows): per 1,000 tokens of text, per minute of audio heard, per 1,000 characters said, per
1,000 tokens of a voice-to-voice turn. Too few credits: `AIError` `insufficient_credits`, nothing is
called nor charged.

```python
from technas import AudioFormat, Role, Technas, Model, Voice
from technas.bot import Language
t = Technas()

answer = t.llm.chat(messages=[{"role": Role.USER, "content": "Bonjour"}])   # no model: Model.FAST
print(answer.content, answer.credits_charged, t.llm.balance().balance)

for chunk in t.llm.stream(model=Model.BALANCED, messages=[{"role": Role.USER, "content": "Bonjour"}]):
    print(chunk.content, end="")            # the last chunk has usage and credits_charged

heard = t.speech.transcribe(open("note.ogg", "rb"), language=Language.FR)      # 25 MB, 10 minutes at most
said = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA, format=AudioFormat.MP3)   # no voice: Voice.ALBA
open("bonjour.mp3", "wb").write(said.audio)

from technas.speech import SpokenPart       # a text that mixes languages: one voice, each part with its own accent
note = t.speech.synthesize([SpokenPart("Tu as dit :", "fr"), SpokenPart("I go to the market.", "en"),
                            SpokenPart("On dit :", "fr"), SpokenPart("I went to the market.", "en")])
level = t.speech.synthesize("Niveau estimé : B1.", language=Language.FR)      # French accent; « B1 » said as one word
from technas.speech import RecordedPart     # a name the voice cannot say: your recording, put in at the voice's loudness
intro = t.speech.synthesize([SpokenPart("Voici ton bilan, préparé par", "fr"), RecordedPart.from_file("nom.wav")])
```

**What each paid call was for.** The Console lists the movements of your AI credits. Without a label, each line
says "AI by the API". Give `label=` to a call, or wrap a block in `labelled(…)` (`technas.labelled`, which holds a `CallLabel`): each movement then says
what it did, for whom, and the debits of one exchange are grouped. Nothing of it reaches the model. In a bot,
Technas fills in the bot, the person (their name, otherwise their number, masked before it is written) and the
message by itself: add only what the call did.

```python
import technas

fix = t.llm.chat(messages=[...], label="answer correction")
with technas.labelled("oral review", person=student.name, exchange=lesson.id):   # a technas.CallLabel
    heard = t.speech.transcribe(audio)
    review = t.llm.chat(messages=[...])
```

Models and voices have Technas names, as constants. Every call goes through Technas and is
paid with your AI credits: you never need a provider's key. Two kinds of names for a model:

- **what you need**: `Model.FAST`, `Model.BALANCED`, `Model.EXPERT`. Technas picks the model and may change it for a
  better one, without a change in your code.
- **one exact model**: `Model.CLAUDE_SONNET_4_6`. It answers, or you get the error `model_unavailable` (nothing is
  charged). Technas never puts another model in its place without telling you.

| Constant | Name | For |
|---|---|---|
| `Model.FAST` (default) | `technas-fast` | short answers, classification, extraction |
| `Model.BALANCED` | `technas-balanced` | writing, summaries, conversations that need judgement |
| `Model.EXPERT` | `technas-expert` | hard reasoning, long and careful work |
| `Model.CLAUDE_HAIKU_4_5` | `technas/claude-haiku-4-5` | Haiku 4.5, and no other |
| `Model.CLAUDE_SONNET_4_6` | `technas/claude-sonnet-4-6` | Sonnet 4.6, and no other |
| `Model.CLAUDE_OPUS_4_7` | `technas/claude-opus-4-7` | Opus 4.7, and no other |
| `Model.CLAUDE_HAIKU_5_5` | `technas/claude-haiku-5-5` | Haiku 5.5, and no other: the fewest credits |
| `Model.CLAUDE_SONNET_5_6` | `technas/claude-sonnet-5-6` | Sonnet 5.6, and no other |

Haiku 5.5 and Sonnet 5.6 think before they answer. Technas keeps room for it: up to 1,536 tokens on top of your `max_tokens`,
charged like the answer, only when they are used. They ignore `temperature`. Beyond 100,000 tokens of prompt, Haiku 5.5
costs five times more credits.

**The model of a whole bot.** One word, and every `ctx.technas.llm.chat` and `stream` of the bot uses it. A `model` on
one call wins. Without it: `Model.FAST`. Outside a bot: `Technas(model=…)`.

```python
from technas import Model
from technas.bot import Bot

bot = Bot("conseil", sdk=True, timeout=15, model=Model.CLAUDE_SONNET_4_6)
```

To change it from the Console, without deploying, give a `Setting` instead:

```python
from technas import Model
from technas.bot import Bot, Setting

bot = Bot("conseil", sdk=True, timeout=15,
          model=Setting("modele", default=Model.FAST, choices=[Model.FAST, Model.CLAUDE_SONNET_4_6]))
```

It is the model YOUR code calls. The AI that calls your tools and the voice of the calls stay the ones of Technas. A bot
has 3 seconds to answer by default, and a larger model is slower: give it time with `timeout=`.

Voices: `Voice.ALBA` (default), `Voice.ELIOTT`, `Voice.FLORE`, `Voice.NINA`, `Voice.OSCAR`, `Voice.SOPHIE`;
they also work in the `voice` of a voice-to-voice session. The price in credits belongs to the name,
not to the model behind it: `t.llm.catalog()` gives it, per 1,000 tokens read and per 1,000 tokens
written. The text of a constant works too.

Voice to voice (live calls) speaks the OpenAI Realtime events, unchanged. Install the extra:
`pip install "technas[realtime]"`.

```python
with t.speech.realtime() as session:
    session.send({"type": "session.update", "session": {"instructions": "Sois bref."}})
    for event in session:                   # each turn is charged when response.done arrives
        ...
```

A tool that already speaks OpenAI Realtime (LiveKit, Pipecat…) connects with
`t.speech.realtime_endpoint()`: give it `base_url` and `api_key`. Server side only.

## A limit reached: `LimitReached`

Every limit that can stop a bot or a call is in the Console (Developers › Limits): its value, today's
usage, what happens when it is reached. When a call hits one, the SDK raises `LimitReached`, whatever
the product, with the limit as a constant. The owner and the team of the account are told too, once a
day per limit (Console › Messages, and by e-mail).

```python
import time
from technas import Limit, LimitReached, Period
from technas.pay import Currency

try:
    t.pay.payments.create(amount=Money(5000, Currency.XOF), reference="order-42", customer=customer,
                          return_url="https://example.com/thanks")
except LimitReached as e:
    if e.limit is Limit.SANDBOX_REQUESTS_PER_DAY:
        ...                                    # a test key is done for today: use a live key
    elif e.period is Period.MINUTE:
        time.sleep(e.retry_after or 60)        # seconds, when Technas says it
```

- `e.limit`: a `Limit` (`API_REQUESTS_PER_MINUTE`, `SANDBOX_REQUESTS_PER_DAY`, `AI_TOKENS_PER_DAY`…),
  the code as a text when this version does not know it yet, `None` when the server named none.
- `e.value`, `e.period` (`Period.MINUTE`, `DAY`, `MONTH`…), `e.retry_after` (seconds or `None`).
- `LimitReached` is also the error of its product (`TechnasPayError`, `WhatsAppError`,
  `FunctionsError`, `AIError`): code that already catches those keeps working.

### Your own limits per person: `PerUser`

To bill your clients by the message, put a limit on each person who writes to your hosted bot. Past it,
the message goes to `@bot.on_limit` (a `PersonLimitReached`: `value`, `period`, `count`, `resets_at`,
`first`, `message`), which can answer with a button to buy more; `ctx.limits.grant(person, messages=100)`
lifts it for one person, `ctx.limits.usage(Period.DAY)` reads what is used and left (a `Usage`).

```python
from technas.bot import Bot, Choice, Context, LimitReached, PerUser, Period, Reply

bot = Bot("coach")
bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(messages=1000, per=Period.MONTH))

@bot.on_limit
def at_the_limit(hit: LimitReached, ctx: Context):
    if hit.first:
        return Reply.choices(f"You used your {hit.value} messages.", Choice("pack", "Buy 50 messages"))
```

Each limit is also a setting (`messages_per_day`, `messages_per_month`): `technas settings set` changes it
without deploying. Without `bot.limits`, Technas still puts 100 messages a day and 1,500 a month on each person;
a daily limit is held to 500 at most: you adjust it, you never remove it. A refusal is written `limit.reached` in `technas logs`.

### Limits of calls: `PerUser(calls=…)`, `PerBot`, `MaxCallDuration`

The same for the calls a bot answers, in the same `bot.limits`: calls or call minutes per person (`PerUser`) or for the
whole bot (`PerBot`), the longest call (`MaxCallDuration`, 1 to 30 minutes), alerts before a limit (`LimitAlert`) and
the text said and written at a limit (`call_message`).

```python
from technas.bot import (Bot, CallTurn, Channel, Context, Language, LimitAlert, LimitMessage, LimitNear, MaxCallDuration, PerBot, PerUser,
                         Period, PersonLimitReached, Reply, Say)

bot = Bot("accueil")
bot.limits(PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, per=Period.MONTH),
           PerBot(call_minutes=2000, per=Period.MONTH), MaxCallDuration(minutes=10),
           call_alerts=[LimitAlert.percent(80), LimitAlert.percent(95)],
           call_message=LimitMessage.per_language({Language.EN: "You can call me again {reprise}.",
                                                   Language.FR: "Tu pourras me rappeler {reprise}."}, times=1))

@bot.on_call_speech
def speech(turn: CallTurn, ctx: Context):
    return Say("Hello!")

@bot.on_limit
def at_the_limit(hit: PersonLimitReached, ctx: Context):
    if hit.channel is Channel.CALL and hit.first:          # hit.scope, hit.calls, hit.call_minutes
        ctx.limits.grant(hit, call_minutes=10)             # or calls=2, unlimited_calls=True, revoke_calls=True
        return Reply.text("I added 10 minutes: call me back.")

@bot.on_limit_near
def nearly(near: LimitNear, ctx: Context):
    ctx.log(f"{near.percent} %: {near.remaining} left of {near.limit}")
```

You lower the caps of Technas, never raise them: per person 20 calls a day, 200 a month, 120 minutes a day, 1,200 a
month; for the whole bot 2,000 calls a day, 30,000 a month, 6,000 minutes a day, 100,000 a month. Past a limit the
call is not taken: the voice says the text and hangs up, `@bot.on_limit` receives it (`hit.channel is Channel.CALL`,
`hit.scope` is `LimitScope.USER` or `LimitScope.BOT`) and the `Reply` it returns is written while the 24 hours of
WhatsApp are open. `@bot.on_limit_near` needs at least one alert. `bot.countries(MaxPricePerMinute(eur=0.08))` refuses
the calls of a country whose minute costs more. Tests: `bot.test_call_limit()` (a `LimitTurn`) and
`bot.test_limit_near(80)` (a `LimitNearTurn`).

`LimitMessage("…")` is said AS WRITTEN to everyone: only `{reprise}` is translated, the rest of your text is not. For
`message=` and `call_message=` (not `abuse_message=` nor the message of a refused country), write one text per language
of the person: `LimitMessage.per_language({Language.FR: "…", Language.EN: "…"}, default=None, times=1)`, keys among
`Language.FR`, `EN`, `DE`, `ES`, `PT`, `IT`. The language of a person is the one of their profile, else of the country
of their number, else of the bot. A language you did not write gets `default`, or without it the sentence of Technas
in that language. In French: `MessageDeLimite.par_langue({Langue.FR: "…"}, defaut=None, fois=1)`.

The objects: `PerBot`, `ParBot`, `ParPersonne`, `Periode`, `LimitScope`, `Portee`, `MaxCallDuration`, `DureeMaxDAppel`,
`LimitAlert`, `AlerteDeLimite`, `LimitNear`, `MaxPricePerMinute`, `PrixMaxParMinute`.

### Envelope: price by country, alerts, automatic top-up

20 messages a month are included; past them each message costs Meta's price for the country of the person × 2, debited in credits. `t.functions.message_price(country=Country.TG)` and `message_prices()` read the prices. Thresholds are objects: `Threshold.percent(20)` or `Threshold.messages(100)` (`Seuil.pourcentage(20)` in French). `@bot.on_envelope(Threshold.percent(20))` runs once per threshold crossed each month and receives an `EnvelopeAlert`. `t.functions.set_auto_top_up(AutoTopUp(threshold=Threshold.percent(30), amount_eur=20, monthly_cap_eur=60, method=TopUpMethod.CARD))` (`RechargeAuto(seuil=…, montant=…, plafond_par_mois=…)`): the monthly cap is required, the card stays at Stripe, mobile money is never debited alone. The text sent at a limit without a function: `bot.limits(PerUser(messages=50, per=Period.DAY), message=LimitMessage("See you tomorrow.", times=1))` (`MessageDeLimite("…", fois=1)`).

The objects: `Threshold`, `Seuil`, `AutoTopUp`, `RechargeAuto`, `TopUpMethod`, `LimitMessage`, `MessageDeLimite`, `EnvelopeAlert`.

### Countries, anti-abuse text, local time of the reset

`bot.countries(Allowed(Country.TG, Country.BJ))`, `Blocked(Country.FR)` or `MaxPricePerMessage(eur=0.01)`: a message from a country refused never reaches `@bot.on_message`, is logged (`pays.refuse`) and costs nothing; `message=LimitMessage("…", times=1)` answers it. `t.functions.set_countries("shop", Allowed(Country.TG))` and `t.functions.countries("shop")` (a `CountryRules`) change and read it without deploying. `bot.limits(abuse_message=LimitMessage("…"))`: your text at the anti-abuse cap of Technas, once a day. In every text, `{reprise}` becomes the time the conversation starts again, at the time of the person; `hit.reprise_locale()` (`hit.local_resume()`) gives it in `@bot.on_limit`. In French: `bot.pays(Autorises(Pays.TG))`, `Interdits`, `PrixMaxParMessage(euros=0.01)`, `message_anti_abus=`.

The objects: `Country`, `Pays`, `Allowed`, `Autorises`, `Blocked`, `Interdits`, `MaxPricePerMessage`, `PrixMaxParMessage`, `BurstGrouping`, `Regroupement`.

**Bursts.** A person who writes in three bubbles, or forwards five photos at once, reaches `@bot.on_message` ONCE: Technas waits 2.5 seconds of calm, then hands you `message.texts` (every text, in order; `message.text` joins them with a new line) and `message.medias` (every file; `message.media` is the first). A message alone is unchanged (`texts` holds its one text). `bot.group_bursts(BurstGrouping(wait_s=3))` sets the wait, from 0 (each message at once, as before) to 5 seconds; in French `bot.regrouper(Regroupement(attente_s=3))`. A tap, a shared place, « stop » or a payment word never waits. The anti-abuse cap only stops robots (more than 30 messages in 10 seconds); a business account that needs more asks Technas, who raises it for that account.

**Countries.** `Country.from_phone("+22890000000")` is `Country.TG`, read on the calling code with the same table as the prices; `Country.BR.name_in(Language.FR)` is `"Brésil"` (French, English, German, Spanish, Portuguese, Italian), `Country.TG.timezones` is `(Timezone.AFRICA_LOME,)`, `Country.TG.calling_code` is `"228"`. In a handler, `ctx.user.country` is the country of the person who wrote (`ctx.user.phone`: their number; `ctx.user` is `None` when nobody wrote). A person of a country that `bot.countries(…)` refuses gets an apology that names their country in their language, once a day (« Sorry, this service is not available in your country (Brazil) yet. »); write your own with `bot.countries(Allowed(Country.TG), refusal_message=CountryMessage("We only deliver in Togo, not in {country}.", times=1))`, or none with `CountryMessage.silent()`. Each apology is a service message, at the price of that country. In French: `Pays.depuis_le_numero(…)`, `.nom_en(Language.FR)`, `.fuseaux`, `.indicatif`, `bot.pays(Autorises(Pays.TG), message_de_refus=MessageDePays("Nous ne livrons pas encore {pays}."))`, `MessageDePays.silence()`.

## Tests

```bash
pip install -e ".[test]" && pytest
```

MIT licence.
