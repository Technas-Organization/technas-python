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
pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.3.0"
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
| `t.llm` | `chat`, `stream`, `models`, `catalog`, `balance` (the AI of Technas, paid in AI credits) |
| `t.speech` | `transcribe`, `synthesize`, `voices`, `realtime`, `realtime_endpoint` (speech to text, text to speech, voice to voice) |
| `t.whatsapp.calls` | `get`, `put`, `remove`, `keys_pressed` (the voice that answers a number's WhatsApp calls, and its keypad) |
| `Model` / `Voice` / `Key` | The names of the models, of the voices and of the twelve keys of a keypad, as constants |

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
- **Errors** are `WhatsAppError` (`code`, `message`, `status`, `retryable`): `not_found` (the
  number is not your app's, or nothing stored for `remove`), `line_taken`, `too_large` (over
  192 KB), `invalid_flow` (read `defects`), `invalid_request` (read `errors`), `rate_limited`,
  `unavailable`. A `phone_number_id` that is not 5 to 30 digits raises `not_found` before any call.

## WhatsApp calls: the voice that answers, and the keypad

A number can answer its WhatsApp calls with a voice. You give it its instructions, its first
sentence and a `Voice`. During the call, the caller can open the keypad of the phone: `keypad`
says what happens to the keys, one of three choices.

```python
from technas import Technas, Key, Voice
from technas.whatsapp import Keypad

t = Technas()
t.whatsapp.calls.put(
    "1234567890",
    instructions="You answer for Salon Awa. Key 1: opening hours (Mon-Sat, 8 am to 7 pm). Key 2: the address.",
    greeting="Salon Awa, bonjour !",
    voice=Voice.NINA,
    keypad=Keypad.to_voice(accept=[Key.ONE, Key.TWO]),
)
```

| Choice | The voice | Your server |
|---|---|---|
| `Keypad.to_voice()` | learns each key and answers it, following `instructions` | receives nothing |
| `Keypad.to_voice_and_app(url)` | learns the keys, with what your server answered | receives the keys |
| `Keypad.to_app(url)` | never sees the keys: the choice for a code | receives the keys |

`accept` keeps some keys only (`Key.ZERO` to `Key.NINE`, `Key.STAR`, `Key.HASH`; the twelve by
default). Without `keypad`, keys are ignored. Keys entered in one go (a code, then `#`) arrive together.

Your server receives the keys as a signed POST on `url` (HTTPS). Read it with the RAW body:

```python
@app.post("/technas/keys")
async def keys(request):
    try:
        event = t.whatsapp.calls.keys_pressed(await request.body(), request.headers.get("X-Technas-Signature"))
    except WhatsAppError:
        return JSONResponse({}, status_code=400)
    order = find_order(event.digits)             # "42#": never log it, it can be a code
    return JSONResponse(KeysPressed.reply(f"Order {order.number} is ready." if order else "No order under this number."))
```

`reply(note)` is what the voice should know about these keys (ignored with `Keypad.to_app`).
`calls.get(line)` reads the setting, `calls.remove(line)` stops answering. Calls are opened number
by number by Technas: until then the server answers `calls_not_available`.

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
