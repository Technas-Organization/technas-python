# Technas for Python

Payments and user accounts behind **one client and one secret**. [Lire en français](README.fr.md).

```python
from technas import Technas

t = Technas()                                    # reads TECHNAS_SECRET

payment = t.pay.payments.create(
    amount=5000, reference="order-42",
    customer={"email": "awa@example.com", "name": "Awa Mensah"},
    return_url="https://shop.example/thanks",
)
print(payment.checkout_url)

user = t.accounts.users.resolve(phone="+22890123456", proof="verified")
check = t.accounts.tokens.verify(access_token)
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
pip install "technas @ git+https://github.com/Technas-Organization/technas-python@v0.1.0"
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
print(f"On WhatsApp, write  test {lines.pilot_join_code}  to {line.display_number}, then  menu")
```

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

## Tests

```bash
pip install -e ".[test]" && pytest
```

MIT licence.
