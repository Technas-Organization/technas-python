# Technas for Python

Payments, user accounts, WhatsApp flows, AI and voice behind **one client and one secret**.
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
pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.4.0"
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
