# Technas for Python

Payments, user accounts, WhatsApp flows, your bot's code hosted for you, AI and voice behind **one client and one secret**.
[Lire en français](README.fr.md). What people build with it: [technas.fr/sdk](https://technas.fr/sdk).

```python
from technas import Technas, Model, Voice

t = Technas()                                    # reads TECHNAS_SECRET

payment = t.pay.payments.create(
    amount=5000, reference="order-42",
    customer={"email": "awa@example.com", "name": "Awa Mensah"},
    return_url="https://shop.example/thanks",
)
print(payment.checkout_url)

user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
check = t.accounts.tokens.verify(access_token)

t.whatsapp.flows.put(t.whatsapp.lines.list().lines[0].phone_number_id, flow)   # the conversation a WhatsApp number plays

t.functions.deploy("./suivi_commande")           # your own code behind the bot, hosted by Technas (pilot)

answer = t.llm.chat(model=Model.FAST, messages=[{"role": "user", "content": "Bonjour"}])
heard = t.speech.transcribe(open("note.ogg", "rb"))                      # speech to text
said = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA)    # text to speech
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
pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.5.0"
```

Python 3.9+. Your secret comes from the [console](https://console.technas.fr) (**Developers ›
Keys**): `tps_test_…` for the sandbox (no real money, sandbox users), `tps_live_…` for production.
Put it in `TECHNAS_SECRET`.

## What is inside

| | |
|---|---|
| `t.pay.payments` | `create`, `get`, `get_by_reference`, `cancel`, `refund`, `list` |
| `t.pay.refunds` / `t.pay.balance` | `get` / `get`, `top_up` |
| `t.pay.webhooks` | `verify`, `handle` (signed webhooks) |
| `t.pay.client` | The whole thin `technas-pay` client, for everything else (payout destination, card account, currency rules, ready-made app routes…) |
| `t.accounts.users` | `resolve`, `get`, `list`, `set_roles`, `disable`, `enable`, `revoke_sessions` |
| `t.accounts.roles` / `t.accounts.tokens` | `list`, `declare` / `verify` |
| `t.accounts.config()` | What your app plugs in to sign users in |
| `t.whatsapp.lines` / `t.whatsapp.flows` | `list` / `validate`, `get`, `put`, `remove` (the conversation each WhatsApp number plays) |
| `t.whatsapp.connectors` / `t.whatsapp.salon_bot` | `catalog`, `list`, `put`, `remove` (what the AI step can read elsewhere) / a ready-made salon bot |
| `t.functions` | `deploy`, `list`, `get`, `rollback`, `remove`, `logs`, `invoke`, `secrets.put` (the code of your WhatsApp bot, hosted by Technas; also the `technas` command) |
| `t.llm` | `chat`, `stream`, `models`, `catalog`, `balance` (the AI of Technas, paid in AI credits) |
| `t.speech` | `transcribe`, `synthesize`, `voices`, `realtime`, `realtime_endpoint` (speech to text, text to speech, voice to voice) |
| `Model` / `Voice` | The names of the models and of the voices, as constants |

Each product keeps its own documentation: [payments](https://github.com/Technas-Organization/technas-pay-python#readme),
[accounts](https://github.com/Technas-Organization/technas-accounts-python#readme). The full API
reference lives in the console (**Developers › Reference**).

## WhatsApp: the conversation your number plays

A flow is plain JSON (keys in French, the same document the console edits): steps, the
`actions` each one sends, and where an answer leads (`suite`; `"*"` = any text). This one
greets with a menu, gives the opening hours, and lets the AI answer free questions
(`{"type": "ia"}`, from the information you set in the console; when it does not know, a
person takes over). Writing `menu` brings anyone back to the start.

```python
from technas import Technas
from technas.whatsapp import Flow, WhatsAppError

t = Technas()                                    # reads TECHNAS_SECRET

welcome: Flow = {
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
- **Errors** are `WhatsAppError` (`code`, `message`, `status`, `retryable`): `not_found` (the
  number is not your app's, or nothing stored for `remove`), `line_taken`, `too_large` (over
  192 KB), `invalid_flow` and `invalid_connector` (read `defects`), `invalid_request` (read `errors`), `rate_limited`,
  `unavailable`. A `phone_number_id` that is not 5 to 30 digits raises `not_found` before any call.

## Host your bot's code

> **Pilot.** Hosted functions open on request: ask Technas to add your account. Until then every
> call answers `unavailable`, which means your account is not in the pilot yet.

A flow is data. When the bot needs YOUR logic (look up an order, compute a quote, call your own
API), write a function: Technas hosts it and runs it on each message. No server to keep up, no
webhook to receive. From an empty folder to a bot that answers:

```bash
export TECHNAS_SECRET=tps_test_…                       # the same secret as the rest of the SDK
technas init suivi_commande --runtime python           # technas.json and bot.py; never replaces a file
technas deploy suivi_commande                          # zips the folder, puts version 1 in service
technas secrets set suivi_commande CLE_API < cle.txt   # the value comes on standard input, never as an argument
technas invoke suivi_commande --message "42"           # runs it once, as WhatsApp would: the answer and the logs
```

`pip install` puts the `technas` command on your PATH (`python -m technas` works too). It needs nothing more than the package. `--runtime node` works just as well: the command deploys either.

Then put the action in a flow, in a step that waits for free text (`from technas.whatsapp import reply_with_function, ai_with_functions`):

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
pilot = next(n for n in lines.lines if n.pilot)          # test mode: the shared pilot number
t.whatsapp.flows.put(pilot.phone_number_id, flow)
```

Watch it, and go back when a version misbehaves:

```bash
technas logs suivi_commande -n 20   # the last runs: outcome, duration, what ctx.log wrote
technas versions suivi_commande
technas rollback suivi_commande     # the previous version (or: rollback suivi_commande 2)
```

### What you write

A folder with `technas.json` (the manifest, keys in French like the flows) and your code:

```json
{ "nom": "suivi_commande", "runtime": "python", "entree": "bot.py",
  "evenements": ["whatsapp.message", "connector.tool"],
  "outils": [{ "nom": "etat_commande", "description": "Donne l'état d'une commande à partir de son numéro.",
               "parametres": { "type": "object", "properties": { "numero": { "type": "string" } }, "required": ["numero"] } }],
  "delai_s": 3, "memoire_mo": 128, "reseau": ["api.example.com"],
  "repli": "Un instant, je reviens vers vous." }
```

`nom` (a lowercase letter, then 1 to 31 lowercase letters, digits or underscores), `runtime`
(`python` or `node`) and `entree` are required. The rest has defaults: `evenements`
`["whatsapp.message"]`, `outils` `[]`, `delai_s` 3, `memoire_mo` 128, `reseau` `[]`.

The entry file exports `handle(event, ctx)`:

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

`ctx.secrets` is what `secrets set` stored, `ctx.log(...)` is what `logs` shows; `ctx.deadline`,
`ctx.function` and `ctx.version` are there too.

| Your code receives | When | It returns |
|---|---|---|
| `{"type": "whatsapp.message", "text": "…", "from": "22890000000", "name": "Awa"}` | a person writes in a step whose action is `{"type": "ia", "fonction": "suivi_commande"}` | `{"actions": […]}`: 1 to 5 actions among `{"type": "texte", "texte"}`, `{"type": "lien", "texte", "bouton", "url"}` (2 links at most, a button of 20 characters at most, `https://` only) and `{"type": "humain", "texte"}` (hands over to your team) |
| `{"type": "connector.tool", "outil": "etat_commande", "arguments": {…}, "from": "…"}` | the AI of a step whose action is `{"type": "ia", "fonctions": ["suivi_commande"]}` calls one of your `outils` | `{"contenu": …, "liens": […]}`: `contenu` is a text or an object the AI reads; `liens` (optional) is a list of `{"texte", "bouton", "url"}` sent as buttons |

### Two ways to use it in a flow

- **Your code answers**: `reply_with_function("suivi_commande")` gives `{"type": "ia", "fonction": "suivi_commande"}`. No model
  is called and no AI credit is spent.
- **The AI answers and calls your tools**: `ai_with_functions("suivi_commande")` gives `{"type": "ia", "fonctions": ["suivi_commande"]}`.
  The model sees each of your `outils` as `fn__<tool>` (here `fn__etat_commande`).

### The fallback: never silent

If the code crashes, takes too long or returns something else than the table above, the person
receives the `repli` of the manifest, and the run shows in `logs` with its outcome (`crash`,
`timeout`, `memory`, `invalid_response`). The bot does not stay mute.

### Limits (v1)

- The archive: 1 MB and 200 files at most, checked before anything is sent. Left out: `.git`,
  `__pycache__`, `.venv`, `venv`, `.env*`, `*.pyc`, `.DS_Store` and links. `node_modules` is
  **included** when it exists: dependencies leave with the code.
- 5 functions per account, 10 versions kept per function, 20 secrets of 4 KB each.
- A run: 6 seconds at most (`delai_s`, 3 by default), 128 MB, an answer of 64 KB at most.
- From code: text, link and hand-over. No choices, media or payment yet: keep those in the flow.
- Outbound network is open, declare your hosts in `reseau`.

### From code, and from the terminal

`t.functions` does what the command does.

```python
from technas import Technas
from technas.functions import FunctionsError, message_event

t = Technas()
try:
    fn = t.functions.deploy("./suivi_commande")          # Function: name, version, events, tools, versions, secrets…
except FunctionsError as e:
    raise SystemExit("\n".join([e.code, *e.defects]))    # invalid_function: what to fix, one sentence each
t.functions.secrets.put(fn.name, {"CLE_API": "…", "ANCIENNE": None})   # None removes; only the names come back
run = t.functions.invoke(fn.name, message_event("42"))   # Invocation: ok, outcome, ms, response, logs
for log in t.functions.logs(fn.name, limit=20):          # Log: at, version, event, outcome, ms, lines
    print(log.outcome, log.ms, log.lines)
t.functions.rollback(fn.name)                            # or rollback(fn.name, 2)
t.functions.list(); t.functions.get(fn.name); t.functions.remove(fn.name)
```

| Command | What it does |
|---|---|
| `technas init [directory] --runtime python\|node` | Creates `technas.json` and an example bot that answers both events. Never replaces a file. `--name` sets the name (default: the folder's) |
| `technas deploy [directory]` | Checks the manifest and the limits, zips the folder, puts a new version in service |
| `technas list` | Your functions |
| `technas versions <name>` | The versions kept, and the one in service |
| `technas rollback <name> [version]` | Back to the previous version, or to the one you name |
| `technas secrets set <name> <KEY>` | Sets a secret. The value is read on standard input, or asked without echo on a terminal. **Never an argument** |
| `technas secrets unset <name> <KEY>` / `technas secrets list <name>` | Removes a secret / lists the names (values never come back) |
| `technas logs <name> [-n 20]` | The last runs: outcome, duration, what `ctx.log` wrote |
| `technas invoke <name> '<json>'` / `technas invoke <name> --message "42"` | Runs the function once with this event (or a `whatsapp.message` with this text). Sends nothing to anyone |
| `technas remove <name>` | Deletes the function, its versions and its secrets |

Every command takes `--json` (what the API returned, for a program) and exits 0 when it worked,
1 on an error, 2 on a wrong command line. An error prints `error: <code>: <message>`, then one
defect per line. Neither your Technas secret nor the value of a function secret is ever printed.

Errors are `FunctionsError` (`from technas.functions import FunctionsError`): `invalid_function` (read `defects`; raised before any call
when the folder itself is wrong), `not_found`, `unavailable` (your account is not in the pilot yet),
`invalid_request`, `rate_limited`.

## AI: answers, speech and voice to voice

`t.llm` and `t.speech` call the AI of Technas with the same secret. No provider key, nothing to
configure. You pay in prepaid AI credits (one balance per app and per mode, shared with the AI of
WhatsApp flows): per 1,000 tokens of text, per minute of audio heard, per 1,000 characters said, per
1,000 tokens of a voice-to-voice turn. Too few credits: `AIError` `insufficient_credits`, nothing is
called nor charged.

```python
from technas import Technas, Model, Voice
t = Technas()

answer = t.llm.chat(messages=[{"role": "user", "content": "Bonjour"}])   # no model: Model.FAST
print(answer.content, answer.credits_charged, t.llm.balance().balance)

for chunk in t.llm.stream(model=Model.BALANCED, messages=[{"role": "user", "content": "Bonjour"}]):
    print(chunk.content, end="")            # the last chunk has usage and credits_charged

heard = t.speech.transcribe(open("note.ogg", "rb"), language="fr")      # 25 MB, 10 minutes at most
said = t.speech.synthesize("Bonjour et bienvenue.", voice=Voice.NINA, format="mp3")   # no voice: Voice.ALBA
open("bonjour.mp3", "wb").write(said.audio)
```

Models and voices have Technas names, as constants. You never write a provider's identifier: Technas
resolves the name, so the model behind it can change without a change in your code.

| Constant | Name | For |
|---|---|---|
| `Model.FAST` (default) | `technas-fast` | short answers, classification, extraction |
| `Model.BALANCED` | `technas-balanced` | writing, summaries, conversations that need judgement |
| `Model.EXPERT` | `technas-expert` | hard reasoning, long and careful work |

Voices: `Voice.ALBA` (default), `Voice.ELIOTT`, `Voice.FLORE`, `Voice.NINA`, `Voice.OSCAR`, `Voice.SOPHIE`;
they also work in the `voice` of a voice-to-voice session. The price in credits belongs to the name,
not to the model behind it: `t.llm.catalog()` gives it, per 1,000 tokens read and per 1,000 tokens
written. The plain string (`model="technas-fast"`) works too.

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

## Tests

```bash
pip install -e ".[test]" && pytest
```

MIT licence.
