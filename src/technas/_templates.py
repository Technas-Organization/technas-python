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

PYTHON_MORE = '''"""A complete WhatsApp bot hosted by Technas: one example of every case. Keep what you need.

    python test_bot.py                        its tests (test_bot.py), on this machine
    technas run . --message "livraison"       play one message; the memory is kept between two runs
    technas run . --choice oui                play a button
    technas run . --tool etat_commande --arg numero=42 --secret CLE_API=test
    technas run . --message "payer"           uses ctx.technas with the TECHNAS_SECRET of this machine (a tps_test_ one)
    technas check .                           everything deploy checks, nothing sent
    technas deploy .                          put it in service
    technas guide                             every class, command, limit and error

On the server: Python 3.13, the standard library, plus the packages of requirements.txt
(`technas deploy` installs them into the archive). The clock is universal time, except ctx.now().
"""

import json
import urllib.parse
import urllib.request
from typing import Literal, Optional

from technas.bot import Bot, Context, Message, MissingSecret, Reply, ToolResult

bot = Bot(
    "__NAME__",
    fallback="Un conseiller vous répond dans un instant.",   # sent if this code crashes or is too slow
    timeout=5,                                               # seconds for one run: 1 to 30, 6 at most with tools
    timezone="Africa/Lome",                                  # what ctx.now() reads in
    language="fr",
    network=["api.example.com"],                             # the hosts this code calls
    sdk=True,                                                # the Technas SDK travels with the code: ctx.technas
)

OPENS = 8
CLOSES = 18
MENU = "Écrivez votre numéro de commande, « livraison », « horaires », « payer » ou « conseiller »."


# ---- A person wrote ---------------------------------------------------------------------------------
# Return a Reply, or a str (the same as Reply.text). Raising sends the fallback.

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    text = message.text.strip()
    word = text.lower()
    ctx.log("message from", message.sender, text)            # a line in `technas logs`. Never log a secret.

    # A conversation in two turns. First turn below ("livraison"): the bot asks and REMEMBERS where it is.
    # Second turn here: the next message of the same person finds ctx.state as it was left.
    if ctx.state.get("step") == "waiting_number":
        if not text.isdigit():
            return Reply.text("Je n'ai pas reconnu ce numéro. Écrivez seulement les chiffres de la commande.")
        ctx.state.update(step="waiting_confirmation", order=text)
        # Buttons: 1 to 3 choices, always the last action. The pick reaches @bot.on_choice below.
        return Reply.choices(f"On vous livre la commande {text} ?", oui="Oui, livrez-moi", non="Non merci")

    # One text.
    if word in ("bonjour", "salut", "hello"):
        return Reply.text(f"Bonjour {message.name} ! {MENU}")

    # First turn of the conversation: ask, and remember the step.
    if word == "livraison":
        ctx.state["step"] = "waiting_number"
        return Reply.text("Quel est le numéro de la commande à livrer ?")

    # The local time of the conversation (the clock of the server is universal time).
    if word == "horaires":
        now = ctx.now()                                      # an aware datetime: .hour, .minute, .isoweekday()
        is_open = now.isoweekday() <= 6 and OPENS <= now.hour < CLOSES
        return (Reply.text(f"Il est {now:%H:%M}. La boutique est {'ouverte' if is_open else 'fermée'}.")
                .text(f"Nous ouvrons du lundi au samedi, de {OPENS} h à {CLOSES} h."))   # several messages: chain .text

    # Hand the conversation to a person of your team. Ends the reply.
    if word == "conseiller":
        return Reply.handoff("Je préviens l'équipe : un conseiller vous répond ici.")

    try:
        # The Technas SDK inside the bot: ctx.technas is the client Technas(), already connected
        # (the bot is built with sdk=True; `technas deploy` stores the key). Here, a payment link…
        if word == "payer":
            payment = ctx.technas.pay.payments.create(
                amount=5000,                                 # 5 000 FCFA
                reference=f"commande-{message.sender}-{ctx.now():%Y-%m-%d}",
                customer={"email": "client@example.com", "name": message.name or "Client", "phone": f"+{message.sender}"},
                return_url="https://example.com/merci",
            )
            return Reply.text("Votre commande : 5 000 FCFA.").link("Régler en ligne", button="Payer", url=payment.checkout_url)

        # … and an answer written by the Technas AI (paid with your AI credits, like any call of your account).
        if word.startswith("question "):
            written = ctx.technas.llm.chat(messages=[
                {"role": "system", "content": "Tu réponds en une phrase, en français, aux questions sur une boutique en ligne."},
                {"role": "user", "content": text[len("question "):]},
            ])
            return Reply.text(written.content)

        # An order number: read it at your own API, with a secret, in the time that is left.
        if text.isdigit():
            order = fetch_order(text, ctx)
            return (Reply.text(f"Commande {order['numero']} : {order['etat']}.")
                    .link("Suivre ma commande", button="Ouvrir", url=order["url"]))   # 2 links at most, https only
    except MissingSecret as missing:
        # An error you catch lets YOU choose what the person reads, instead of the fallback.
        ctx.log("a secret is missing, run:", missing.command)
        return Reply.text("Je n'y arrive pas pour le moment.").handoff("Un conseiller prend le relais.")
    except Exception as failure:  # the API is down, the SDK refused: the person still gets an answer
        ctx.log("a call failed:", failure)
        return Reply.text("Je n'y arrive pas pour le moment.").handoff("Un conseiller prend le relais.")

    return Reply.text(MENU)


# ---- The person picked a button ---------------------------------------------------------------------
# One handler per choice: no `if` on message.choice. A choice without a handler reaches on_message.

@bot.on_choice("oui")
def delivery_wanted(message: Message, ctx: Context) -> Reply:
    order = ctx.state.get("order")
    ctx.state.clear()                                        # the conversation is over: forget it
    if not order:
        return Reply.text("Quelle commande ? Écrivez « livraison ».")
    return Reply.text(f"C'est noté : la commande {order} part en livraison.")


@bot.on_choice("non")
def delivery_refused(message: Message, ctx: Context) -> Reply:
    ctx.state.clear()
    return Reply.text("Très bien, la commande vous attend en boutique.")


# ---- Tools the AI of a flow may call ----------------------------------------------------------------
# The signature is the declaration: the arguments arrive checked and typed. The first line of the
# docstring is the description the AI reads; a `name: text` line describes a parameter.
# Return a str, a dict, a list, or a ToolResult.

@bot.tool
def etat_commande(numero: str, detail: Literal["court", "complet"] = "court", *, ctx: Context) -> ToolResult:
    """L'état d'une commande, par son numéro. À appeler dès qu'une personne demande où en est sa commande.

    numero: Le numéro de la commande, en chiffres
    detail: Le niveau de détail attendu
    """
    try:
        order = fetch_order(numero, ctx)
    except Exception as failure:  # a missing secret too: the AI gets a sentence it can act on, never a crash
        ctx.log("order lookup failed:", failure)
        return ToolResult({"erreur": "La commande est illisible pour le moment : proposer un conseiller."})
    content = order if detail == "complet" else {"numero": order["numero"], "etat": order["etat"]}
    # A ToolResult adds links, sent to the person as buttons under the AI's answer.
    return ToolResult(content).link("Suivre ma commande", button="Ouvrir", url=order["url"])


@bot.tool
def frais_livraison(ville: str, express: Optional[bool] = None, colis: int = 1) -> dict:
    """Les frais de livraison vers une ville, en francs CFA.

    ville: La ville de livraison
    express: Livraison dans la journée
    colis: Le nombre de colis
    """
    return {"ville": ville, "frais": (2000 if express else 1000) * colis, "devise": "XOF"}


# ---- Your own API -----------------------------------------------------------------------------------

def fetch_order(number: str, ctx: Context) -> dict:
    key = ctx.secret("CLE_API")                              # set by `technas secrets set`; raises MissingSecret otherwise
    request = urllib.request.Request(f"https://api.example.com/orders/{urllib.parse.quote(number, safe='')}",
                                     headers={"Authorization": f"Bearer {key}"})
    # Stop a little before Technas does: the person then reads YOUR sentence, not the fallback.
    with urllib.request.urlopen(request, timeout=max(0.2, ctx.remaining() - 0.5)) as response:
        order = json.load(response)
    return {"numero": number, "etat": str(order["etat"]), "url": f"https://example.com/c/{urllib.parse.quote(number, safe='')}"}


# The one line Technas looks for. Keep it last.
handle = bot.handle
'''

PYTHON_TEST = '''"""The tests of the bot, on this machine: no network, no key, nothing sent.

    python test_bot.py        (or: python -m pytest test_bot.py)
"""

from types import SimpleNamespace

import bot as code
from bot import bot
from technas.bot import ToolError

SECRETS = {"CLE_API": "test"}
MONDAY_NOON = 1797249600         # 2026-12-14 12:00 in Lomé
MONDAY_NIGHT = 1797289200        # 2026-12-14 23:00 in Lomé

# The bot calls an API: the tests answer in its place.
real_fetch_order = code.fetch_order


def api(state=None):
    def fake(number, ctx):
        ctx.secret("CLE_API")                  # the real function reads it too
        if state is None:
            raise OSError("the API answered 500")
        return {"numero": number, "etat": state, "url": f"https://example.com/c/{number}"}
    code.fetch_order = fake


def test_a_greeting_is_answered_with_one_text():
    reply = bot.test_message("Bonjour", name="Awa").reply
    assert len(reply.texts) == 1 and reply.texts[0].startswith("Bonjour Awa")


def test_a_conversation_in_two_turns_then_a_button():
    turn = bot.test_message("livraison")
    assert turn.state == {"step": "waiting_number"}

    turn = bot.test_message("42", state=turn.state)                    # the memory of the first turn
    assert [choice.id for choice in turn.reply.offered] == ["oui", "non"]
    assert turn.state == {"step": "waiting_confirmation", "order": "42"}

    turn = bot.test_message("Oui, livrez-moi", choice="oui", state=turn.state)
    assert turn.reply.texts[0] == "C'est noté : la commande 42 part en livraison."
    assert turn.state == {}                                            # forgotten


def test_the_opening_hours_follow_the_local_time():
    noon = bot.test_message("horaires", now=MONDAY_NOON)
    assert noon.reply.texts[0] == "Il est 12:00. La boutique est ouverte."
    night = bot.test_message("horaires", now=MONDAY_NIGHT)
    assert night.reply.texts[0].endswith("La boutique est fermée.") and len(night.reply.texts) == 2


def test_an_order_number_is_read_at_the_api_and_a_link_follows():
    api("expédiée")
    reply = bot.test_message("42", secrets=SECRETS).reply
    assert reply.texts[0] == "Commande 42 : expédiée."
    assert reply.links[0].url == "https://example.com/c/42"


def test_when_the_api_fails_or_the_secret_is_missing_the_person_is_handed_to_the_team():
    api(None)
    assert bot.test_message("42", secrets=SECRETS).reply.hands_off
    code.fetch_order = real_fetch_order
    turn = bot.test_message("42")                                      # no secret: MissingSecret, caught by the bot
    assert turn.reply.hands_off and "technas secrets set" in turn.logs[-1]


def test_the_technas_sdk_inside_the_bot_a_payment_link_and_an_answer_of_the_ai():
    # A fake client stands for ctx.technas: nothing is called, nothing is charged.
    asked = []
    technas = SimpleNamespace(
        pay=SimpleNamespace(payments=SimpleNamespace(
            create=lambda **given: asked.append(given) or SimpleNamespace(checkout_url="https://pay.example.com/p/1"))),
        llm=SimpleNamespace(chat=lambda messages: SimpleNamespace(content=f"Réponse à : {messages[-1]['content']}")))
    paid = bot.test_message("payer", technas=technas, name="Awa")
    assert paid.reply.links[0].url == "https://pay.example.com/p/1"
    assert (asked[0]["amount"], asked[0]["customer"]["name"], asked[0]["customer"]["phone"]) == (5000, "Awa", "+22890000000")

    answered = bot.test_message("question Livrez-vous à Kpalimé ?", technas=technas)
    assert answered.reply.texts == ("Réponse à : Livrez-vous à Kpalimé ?",)


def test_conseiller_hands_over():
    assert bot.test_message("conseiller").reply.hands_off


def test_the_tools():
    api("expédiée")
    state = bot.test_tool("etat_commande", numero="42", secrets=SECRETS)
    assert state.content == {"numero": "42", "etat": "expédiée"} and len(state.links) == 1
    code.fetch_order = real_fetch_order
    unreadable = bot.test_tool("etat_commande", numero="42")           # no secret: a sentence for the AI, never a crash
    assert unreadable.content == {"erreur": "La commande est illisible pour le moment : proposer un conseiller."}

    fees = bot.test_tool("frais_livraison", ville="Lomé", express=True, colis=2)
    assert fees.content == {"ville": "Lomé", "frais": 4000, "devise": "XOF"}
    try:
        bot.test_tool("frais_livraison")
    except ToolError as error:
        assert "`ville` is required" in str(error)
    else:
        raise AssertionError("a missing city was expected to be refused")


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"{len(tests)} tests passed")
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
        # The complete model is plain python (it is full of braces): only its name is filled in.
        written = [("bot.py", PYTHON_MORE.replace("__NAME__", name) if more else PYTHON.format(**fill))]
        if more:
            written += [("test_bot.py", PYTHON_TEST), ("requirements.txt", REQUIREMENTS)]
        return "bot.py", written + [(".gitignore", GITIGNORE)]
    written = [("bot.mjs", (NODE_MORE if more else NODE).format(**fill))]
    if more:
        written += [("bot.test.mjs", NODE_TEST.format(**fill)), ("package.json", PACKAGE_JSON.format(**fill))]
    return "bot.mjs", written + [(".gitignore", GITIGNORE + "node_modules/\n")]
