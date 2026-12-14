"""What ``technas init`` writes. ``{name}`` is the name of the bot; nothing else is filled in."""

from __future__ import annotations

from typing import Dict, List, Tuple

FALLBACK = "Désolé, je n'arrive pas à répondre pour le moment. Réessayez dans un instant."

GITIGNORE = """# What the technas command may rebuild: installed packages, the memory of local runs.
.technas/
__pycache__/
.env
"""

# ── python ───────────────────────────────────────────────────────────────────────────────────

PYTHON = '''"""Your WhatsApp bot, hosted by Technas.

Try it here:    technas run . --message "42"
Check it:       technas check .
Put it online:  technas deploy .
Everything:     technas guide
"""

from technas.bot import Bot, Context, Message, Reply

bot = Bot("{name}", fallback="{fallback}", timeout=3)


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    """A person wrote to the bot."""
    number = message.text.strip()
    if not number.isdigit():
        return Reply.text("Bonjour ! Écrivez votre numéro de commande.")
    return (Reply.text(f"Commande {{number}} : {{order_state(number)}}.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{{number}}"))


@bot.tool
def etat_commande(numero: str, ctx: Context) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {{"numero": numero, "etat": order_state(numero)}}


def order_state(number: str) -> str:
    # Replace with your own logic: a call to your API (name its host in Bot(network=[…])), a computation…
    return "en préparation"


# Technas calls handle(event, ctx): keep this line.
handle = bot.handle
'''

PYTHON_MORE = '''"""Your WhatsApp bot, hosted by Technas: every case, commented. Keep what you need.

Try it here:    technas run . --message "Bonjour"
                technas run . --message "42" --secret CLE_API=test
                technas run . --choice oui          (the memory of the conversation is kept between two runs)
                technas run . --message "payer"     (ctx.technas uses the TECHNAS_SECRET of your terminal: a tps_test_… key)
                technas run . --tool chercher_produits --arg categorie=sacs --arg prix_max=20000
Its own tests:  python test_bot.py
Check it:       technas check .
Put it online:  technas deploy .   then   technas secrets set {name} CLE_API
Everything:     technas guide

On the server: Python 3.13, the standard library, plus the packages of requirements.txt
(`technas deploy` installs them into the archive). The clock is UTC, except ctx.now().
"""

import json
import urllib.error
import urllib.request
from typing import Literal, Optional

from technas import Model                    # the whole SDK is here because of sdk=True below
from technas.bot import Bot, Context, Link, Message, Reply, ToolResult

API = "https://api.example.com"

bot = Bot(
    "{name}",
    fallback="{fallback}",   # sent when the code crashes, is too slow or answers wrong
    timeout=5,                       # seconds per run: 1 to 30, 6 at most with tools
    timezone="Africa/Lome",          # the time zone of ctx.now()
    language="fr",                   # handed back in message.language
    network=["api.example.com"],     # every host the code calls
    sdk=True,                        # the whole Technas SDK travels with the code: ctx.technas (payments, AI…).
                                     # `technas deploy` then stores TECHNAS_SECRET as a secret of the bot.
                                     # Remove this line (and what uses ctx.technas) for a lighter archive.
)


class OrderNotFound(Exception):
    pass


# ── Messages ─────────────────────────────────────────────────────────────────────────────────

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    """Every message a person types arrives here (and every choice without its own handler)."""
    text = message.text.strip()
    ctx.log("message from", message.name or "someone")      # shown by `technas logs`; never log a secret

    # A conversation in two steps. Step 2: the bot asked for an address, this message is the answer.
    # ctx.state is the memory of THIS conversation: change it in place, it is kept for the next message.
    if ctx.state.get("step") == "address":
        ctx.state.clear()                                   # the conversation is over: forget everything
        return Reply.text(f"Merci {{message.name}} ! Livraison prévue à l'adresse : {{text}}.")

    # ctx.technas is the Technas SDK, already connected with the key of the bot: the same client as on
    # your machine. Each call counts as a call of your account (same quotas, same credits).
    # Here: a payment link, in two steps too (the e-mail first, then the link as a button).
    if text.lower() == "payer":
        ctx.state["step"] = "email"
        return Reply.text("À quelle adresse e-mail envoyer le reçu ?")
    if ctx.state.get("step") == "email":
        ctx.state.clear()
        payment = ctx.technas.pay.payments.create(
            amount=5000, reference=f"commande-{{message.sender}}-{{int(ctx.now().timestamp())}}",
            customer={{"email": text, "name": message.name, "phone": "+" + message.sender}},
            return_url="https://example.com/merci")
        return Reply.text("Voici votre lien de paiement.").link("Payer 5 000 F", button="Payer", url=payment.checkout_url)

    # A question: the AI of Technas writes the answer (paid in AI credits).
    if text.endswith("?"):
        answer = ctx.technas.llm.chat(model=Model.FAST, max_tokens=200, messages=[
            {{"role": "system", "content": "Tu réponds en une phrase aux clients d'une boutique de Lomé."}},
            {{"role": "user", "content": text}}])
        return Reply.text(answer.content)

    # One text. ctx.now() is the time it is for the person (the time zone of the bot).
    if text.lower() in ("bonjour", "salut", "hello"):
        moment = "Bonsoir" if ctx.now().hour >= 18 else "Bonjour"
        return Reply.text(f"{{moment}} {{message.name}} ! Écrivez votre numéro de commande.")

    # Hand over to a person of your team: this ends the reply.
    if text.lower() in ("conseiller", "humain"):
        return Reply.handoff("Je vous mets en relation avec un conseiller.")

    # Returning a str is the same as Reply.text(str).
    if not text.isdigit():
        return "Je n'ai pas compris. Écrivez votre numéro de commande, ou « conseiller »."

    # An outbound call with a secret, and an error caught: YOU choose what the person reads.
    # (An error you do not catch sends the fallback of the bot.)
    try:
        order = fetch_order(text, ctx)
    except OrderNotFound:
        return Reply.text(f"Je ne trouve pas la commande {{text}}. Vérifiez le numéro.")
    except OSError as error:
        ctx.log("order API failed:", type(error).__name__)
        return Reply.text("Notre service de commandes ne répond pas.").handoff("Je préviens un conseiller.")

    # Several messages, a link, then a question with buttons. The buttons end the reply.
    # oui="Oui" is short for Choice("oui", "Oui") (from technas.bot): the id your code receives, then the title.
    ctx.state["order"] = text                               # remembered for the answer to the question
    return (Reply.text(f"Commande {{text}} : {{order['etat']}}.")
            .text("Elle est prête à partir.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{{text}}")
            .choices("On vous la livre à domicile ?", oui="Oui", non="Non"))


@bot.on_choice("oui")
def delivery_wanted(message: Message, ctx: Context) -> Reply:
    """The person picked « Oui ». Step 1 of the two-step conversation: ask, and remember what we wait for."""
    ctx.state["step"] = "address"
    return Reply.text(f"Très bien. À quelle adresse livrer la commande {{ctx.state.get('order', '')}} ?")


@bot.on_choice("non")
def delivery_refused(message: Message, ctx: Context) -> Reply:
    ctx.state.clear()
    return Reply.text("Entendu, elle vous attend en boutique.")


def fetch_order(number: str, ctx: Context) -> dict:
    """An outbound call with the standard library. The secret is read at the last moment."""
    request = urllib.request.Request(f"{{API}}/orders/{{number}}",
                                     headers={{"Authorization": f"Bearer {{ctx.secret('CLE_API')}}"}})
    try:
        # Never wait longer than what is left of the run.
        with urllib.request.urlopen(request, timeout=max(0.5, ctx.remaining() - 0.5)) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise OrderNotFound(number) from None
        raise


# ── Tools: what the AI of a flow may call ────────────────────────────────────────────────────
# The signature IS the declaration: the name of the function, the first line of the docstring
# (10 to 600 characters), the type of each parameter, and one `name: text` line per parameter.

@bot.tool
def etat_commande(numero: str, ctx: Context) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    try:
        return {{"numero": numero, "etat": fetch_order(numero, ctx)["etat"]}}
    except OrderNotFound:
        return {{"numero": numero, "erreur": "commande introuvable"}}


@bot.tool
def chercher_produits(categorie: Literal["robes", "chaussures", "sacs"], prix_max: Optional[int] = None,
                      en_stock: bool = True) -> ToolResult:
    """Les produits de la boutique dans une catégorie, avec leur prix en francs CFA.

    categorie: La catégorie demandée
    prix_max: Le prix maximum, en francs CFA
    en_stock: Ne garder que les produits disponibles
    """
    products = [p for p in CATALOGUE if p["categorie"] == categorie and (prix_max is None or p["prix"] <= prix_max)
                and (p["stock"] > 0 or not en_stock)]
    # ToolResult: what the AI reads, plus up to 2 links sent as buttons.
    return ToolResult({{"produits": products}},
                      links=[Link("Toute la boutique", button="Voir", url=f"https://example.com/boutique/{{categorie}}")])


CATALOGUE = [
    {{"nom": "Sac wax", "categorie": "sacs", "prix": 15000, "stock": 4}},
    {{"nom": "Sac cuir", "categorie": "sacs", "prix": 45000, "stock": 0}},
    {{"nom": "Robe bogolan", "categorie": "robes", "prix": 30000, "stock": 2}},
]


# Technas calls handle(event, ctx): keep this line.
handle = bot.handle
'''

PYTHON_TEST = '''"""The tests of the bot: no key, no network.   python test_bot.py   (or: python -m pytest test_bot.py)"""

from types import SimpleNamespace

import bot as code
from bot import bot
from technas.bot import MissingSecret, ToolError

SECRETS = {{"CLE_API": "test"}}

# A stand-in for ctx.technas: the tests call no real service and spend nothing.
FAKE_TECHNAS = SimpleNamespace(
    pay=SimpleNamespace(payments=SimpleNamespace(
        create=lambda **asked: SimpleNamespace(checkout_url=f"https://pay.example.com/{{asked['reference']}}"))),
    llm=SimpleNamespace(chat=lambda **asked: SimpleNamespace(content="Nous livrons sous 48 heures.")))


def fake_order(number, ctx):
    ctx.secret("CLE_API")                      # the real function reads it too
    if number == "404":
        raise code.OrderNotFound(number)
    return {{"numero": number, "etat": "expédiée"}}


code.fetch_order = fake_order                  # the tests never call the real API


def test_a_greeting():
    turn = bot.test_message("Bonjour", name="Awa")
    assert "Awa" in turn.reply.texts[0]


def test_an_order_then_a_delivery_in_two_steps():
    turn = bot.test_message("42", secrets=SECRETS)
    assert "expédiée" in turn.reply.texts[0]
    assert turn.reply.links[0].url == "https://example.com/c/42"
    assert [choice.id for choice in turn.reply.offered] == ["oui", "non"]
    assert turn.state == {{"order": "42"}}

    turn = bot.test_message("Oui", choice="oui", state=turn.state)      # the same person picks « Oui »
    assert "adresse" in turn.reply.texts[0] and turn.state["step"] == "address"

    turn = bot.test_message("12 rue du Commerce, Lomé", state=turn.state)
    assert "12 rue du Commerce" in turn.reply.texts[0]
    assert turn.state == {{}}                                             # the bot forgot the conversation


def test_an_unknown_order_and_a_hand_over():
    assert "ne trouve pas" in bot.test_message("404", secrets=SECRETS).reply.texts[0]
    assert bot.test_message("conseiller").reply.hands_off


def test_a_payment_link_and_an_answer_written_by_the_ai():
    turn = bot.test_message("payer")
    assert turn.state == {{"step": "email"}}
    turn = bot.test_message("awa@example.com", state=turn.state, sender="22890000000", technas=FAKE_TECHNAS)
    assert turn.reply.links[0].url.startswith("https://pay.example.com/commande-22890000000-") and turn.state == {{}}
    assert bot.test_message("Vous livrez ?", technas=FAKE_TECHNAS).reply.texts == ("Nous livrons sous 48 heures.",)


def test_a_missing_secret_says_what_to_run():
    try:
        bot.test_message("42")
    except MissingSecret as error:
        assert "technas secrets set {name} CLE_API" in str(error)
    else:
        raise AssertionError("the secret was expected to be missing")


def test_the_tools():
    result = bot.test_tool("etat_commande", numero="42", secrets=SECRETS)
    assert result.content == {{"numero": "42", "etat": "expédiée"}}
    result = bot.test_tool("chercher_produits", categorie="sacs", prix_max=20000)
    assert [p["nom"] for p in result.content["produits"]] == ["Sac wax"] and len(result.links) == 1
    try:
        bot.test_tool("chercher_produits", categorie="chapeaux")
    except ToolError as error:
        assert "categorie" in str(error)
    else:
        raise AssertionError("a wrong category was expected to be refused")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"{{len(tests)}} tests passed")
'''

REQUIREMENTS = """# The packages your bot needs, one per line, e.g.:
#   requests==2.32.3
# `technas deploy` installs them INTO the archive, built for the server (Linux x86_64, Python 3.13).
# Only packages that publish ready-made wheels; the standard library needs nothing here.
# `technas run` uses the packages of your own environment: pip install -r requirements.txt
"""

# ── node ─────────────────────────────────────────────────────────────────────────────────────

NODE = '''// Your WhatsApp bot, hosted by Technas.
//
// First, in this folder:  npm install technas
// Try it here:    technas run . --message "42"
// Check it:       technas check .
// Put it online:  technas deploy .
// Everything:     technas guide

import {{ Bot, Reply, t }} from "technas/bot";

const bot = new Bot("{name}", {{ fallback: "{fallback}", timeout: 3 }});

bot.onMessage((message, ctx) =>
  /^\\d+$/.test(message.text.trim())
    ? Reply.text(`Commande ${{message.text.trim()}} : ${{orderState(message.text.trim())}}.`)
        .link("Suivre ma commande", {{ button: "Ouvrir", url: `https://example.com/c/${{message.text.trim()}}` }})
    : Reply.text("Bonjour ! Écrivez votre numéro de commande."));

bot.tool("etat_commande", {{
  description: "L'état d'une commande, par son numéro.",
  params: {{ numero: t.string("Le numéro de la commande") }},
}}, ({{ numero }}, ctx) => ({{ numero, etat: orderState(numero) }}));

function orderState(number) {{
  // Replace with your own logic: a call to your API (name its host in network: […]), a computation…
  return "en préparation";
}}

// Technas calls handle(event, ctx): keep this line.
export const handle = bot.handle;
'''

NODE_MORE = '''// Your WhatsApp bot, hosted by Technas: every case, commented. Keep what you need.
//
// First, in this folder:  npm install technas
// Try it here:    technas run . --message "Bonjour"
//                 technas run . --message "42" --secret CLE_API=test
//                 technas run . --choice oui        (the memory of the conversation is kept between two runs)
//                 technas run . --tool chercher_produits --arg categorie=sacs --arg prix_max=20000
// Its own tests:  node --test
// Check it:       technas check .
// Put it online:  technas deploy .   then   technas secrets set {name} CLE_API
// Everything:     technas guide
//
// On the server: Node 22. The clock is UTC, except ctx.now().

import {{ Bot, Link, Reply, ToolResult, t }} from "technas/bot";

const API = "https://api.example.com";

export const bot = new Bot("{name}", {{
  fallback: "{fallback}",   // sent when the code crashes, is too slow or answers wrong
  timeout: 5,                       // seconds per run: 1 to 30, 6 at most with tools
  timezone: "Africa/Lome",          // the time zone of ctx.now()
  language: "fr",                   // handed back in message.language
  network: ["api.example.com"],     // every host the code calls
}});

export class OrderNotFound extends Error {{}}

// The tests replace this function: they never call the real API.
export const api = {{
  async fetchOrder(number, ctx) {{
    const response = await fetch(`${{API}}/orders/${{number}}`, {{
      headers: {{ Authorization: `Bearer ${{ctx.secret("CLE_API")}}` }},          // read at the last moment
      signal: AbortSignal.timeout(Math.max(500, (ctx.remaining() - 0.5) * 1000)),  // never longer than what is left
    }});
    if (response.status === 404) throw new OrderNotFound(number);
    if (!response.ok) throw new Error(`order API answered ${{response.status}}`);
    return response.json();
  }},
}};

// ── Messages ────────────────────────────────────────────────────────────────────────────────

bot.onMessage(async (message, ctx) => {{
  const text = message.text.trim();
  ctx.log("message from", message.name || "someone");      // shown by `technas logs`; never log a secret

  // A conversation in two steps. Step 2: the bot asked for an address, this message is the answer.
  // ctx.state is the memory of THIS conversation: change it in place, it is kept for the next message.
  if (ctx.state.step === "address") {{
    for (const key of Object.keys(ctx.state)) delete ctx.state[key];   // the conversation is over: forget everything
    return Reply.text(`Merci ${{message.name}} ! Livraison prévue à l'adresse : ${{text}}.`);
  }}

  // One text. ctx.now() is the time it is for the person (the time zone of the bot).
  if (["bonjour", "salut", "hello"].includes(text.toLowerCase())) {{
    const hour = Number(ctx.now().format({{ hour: "numeric", hour12: false }}));
    return Reply.text(`${{hour >= 18 ? "Bonsoir" : "Bonjour"}} ${{message.name}} ! Écrivez votre numéro de commande.`);
  }}

  // Hand over to a person of your team: this ends the reply.
  if (["conseiller", "humain"].includes(text.toLowerCase())) {{
    return Reply.handoff("Je vous mets en relation avec un conseiller.");
  }}

  // Returning a string is the same as Reply.text(string).
  if (!/^\\d+$/.test(text)) return "Je n'ai pas compris. Écrivez votre numéro de commande, ou « conseiller ».";

  // An outbound call with a secret, and an error caught: YOU choose what the person reads.
  let order;
  try {{
    order = await api.fetchOrder(text, ctx);
  }} catch (error) {{
    if (error instanceof OrderNotFound) return Reply.text(`Je ne trouve pas la commande ${{text}}. Vérifiez le numéro.`);
    ctx.log("order API failed:", error.name);
    return Reply.text("Notre service de commandes ne répond pas.").handoff("Je préviens un conseiller.");
  }}

  // Several messages, a link, then a question with buttons. The buttons end the reply.
  ctx.state.order = text;                                   // remembered for the answer to the question
  return Reply.text(`Commande ${{text}} : ${{order.etat}}.`)
    .link("Suivre ma commande", {{ button: "Ouvrir", url: `https://example.com/c/${{text}}` }})
    .choices("On vous la livre à domicile ?", {{ oui: "Oui", non: "Non" }});
}});

// Step 1 of the two-step conversation: ask, and remember what we wait for.
bot.onChoice("oui", (message, ctx) => {{
  ctx.state.step = "address";
  return Reply.text(`Très bien. À quelle adresse livrer la commande ${{ctx.state.order ?? ""}} ?`);
}});

bot.onChoice("non", (message, ctx) => {{
  for (const key of Object.keys(ctx.state)) delete ctx.state[key];
  return Reply.text("Entendu, elle vous attend en boutique.");
}});

// ── Tools: what the AI of a flow may call ───────────────────────────────────────────────────

bot.tool("etat_commande", {{
  description: "L'état d'une commande, par son numéro.",
  params: {{ numero: t.string("Le numéro de la commande") }},
}}, async ({{ numero }}, ctx) => {{
  try {{
    return {{ numero, etat: (await api.fetchOrder(numero, ctx)).etat }};
  }} catch (error) {{
    if (error instanceof OrderNotFound) return {{ numero, erreur: "commande introuvable" }};
    throw error;
  }}
}});

const CATALOGUE = [
  {{ nom: "Sac wax", categorie: "sacs", prix: 15000, stock: 4 }},
  {{ nom: "Sac cuir", categorie: "sacs", prix: 45000, stock: 0 }},
  {{ nom: "Robe bogolan", categorie: "robes", prix: 30000, stock: 2 }},
];

bot.tool("chercher_produits", {{
  description: "Les produits de la boutique dans une catégorie, avec leur prix en francs CFA.",
  params: {{
    categorie: t.enum(["robes", "chaussures", "sacs"], "La catégorie demandée"),
    prix_max: t.integer("Le prix maximum, en francs CFA").optional(),
    en_stock: t.boolean("Ne garder que les produits disponibles").optional(),
  }},
}}, ({{ categorie, prix_max, en_stock = true }}) => {{
  const produits = CATALOGUE.filter((p) => p.categorie === categorie && (prix_max == null || p.prix <= prix_max)
    && (p.stock > 0 || !en_stock));
  // ToolResult: what the AI reads, plus up to 2 links sent as buttons.
  return new ToolResult({{ produits }}, {{
    links: [new Link("Toute la boutique", {{ button: "Voir", url: `https://example.com/boutique/${{categorie}}` }})],
  }});
}});

// Technas calls handle(event, ctx): keep this line.
export const handle = bot.handle;
'''

NODE_TEST = '''// The tests of the bot: no key, no network.   node --test

import assert from "node:assert/strict";
import {{ test }} from "node:test";

import {{ api, bot, OrderNotFound }} from "./bot.mjs";

const secrets = {{ CLE_API: "test" }};

api.fetchOrder = async (number, ctx) => {{      // the tests never call the real API
  ctx.secret("CLE_API");
  if (number === "404") throw new OrderNotFound(number);
  return {{ numero: number, etat: "expédiée" }};
}};

test("a greeting", async () => {{
  const turn = await bot.testMessage("Bonjour", {{ name: "Awa" }});
  assert.match(turn.reply.texts[0], /Awa/);
}});

test("an order, then a delivery in two steps", async () => {{
  let turn = await bot.testMessage("42", {{ secrets }});
  assert.match(turn.reply.texts[0], /expédiée/);
  assert.deepEqual(turn.state, {{ order: "42" }});

  turn = await bot.testMessage("Oui", {{ choice: "oui", state: turn.state }});   // the same person picks « Oui »
  assert.equal(turn.state.step, "address");

  turn = await bot.testMessage("12 rue du Commerce, Lomé", {{ state: turn.state }});
  assert.match(turn.reply.texts[0], /12 rue du Commerce/);
  assert.deepEqual(turn.state, {{}});                                            // the bot forgot the conversation
}});

test("the tools", async () => {{
  const result = await bot.testTool("chercher_produits", {{ categorie: "sacs", prix_max: 20000 }});
  assert.deepEqual(result.content.produits.map((p) => p.nom), ["Sac wax"]);
}});
'''

PACKAGE_JSON = """{{
  "name": "{name}",
  "private": true,
  "type": "module",
  "dependencies": {{
    "technas": "^0.6.0"
  }}
}}
"""


def files(runtime: str, name: str, more: bool) -> Tuple[str, List[Tuple[str, str]]]:
    """(the entry file, every file to write as (name, content)) for one runtime."""
    fill: Dict[str, str] = {"name": name, "fallback": FALLBACK}
    if runtime == "python":
        written = [("bot.py", (PYTHON_MORE if more else PYTHON).format(**fill))]
        if more:
            written += [("test_bot.py", PYTHON_TEST.format(**fill)), ("requirements.txt", REQUIREMENTS)]
        return "bot.py", written + [(".gitignore", GITIGNORE)]
    written = [("bot.mjs", (NODE_MORE if more else NODE).format(**fill))]
    if more:
        written += [("bot.test.mjs", NODE_TEST.format(**fill)), ("package.json", PACKAGE_JSON.format(**fill))]
    return "bot.mjs", written + [(".gitignore", GITIGNORE + "node_modules/\n")]
