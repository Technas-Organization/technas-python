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

    python test_bot.py                        check, on this machine, that the bot still answers right
    technas chat .                            talk with it here, as on WhatsApp
    technas run . --message "livraison"       play one message; the bot remembers the conversation for the next one
    technas run . --choice oui                play a button
    technas run . --tool etat_commande --arg numero=42 --secret CLE_API=test
    technas run . --message "payer"           uses ctx.technas with the TECHNAS_SECRET of this machine (a tps_test_ one)
    technas run . --call-speech "au revoir"   one turn of a voice call (no call is placed); also --call-start, --call-end
    technas run . --tool-call frais_livraison --arg colis=12      what the guard decides before the AI calls a tool
    technas run . --before-reply "horaires"   a step into the Technas AI; also --after-reply "…", --unknown "…"
    technas check .                           everything deploy verifies, and nothing is sent
    technas deploy .                          put it online
    technas guide                             every class, command, limit and error

A bot can be several files and folders: this one imports boutique/livraison.py, next to it.
`technas deploy` sends the whole folder.

On the server: Python 3.13, the standard library, plus the packages of requirements.txt
(`technas deploy` installs them into what it sends). The clock is universal time, except ctx.now().
"""

import json
import urllib.parse
import urllib.request
from typing import Literal, Optional

from technas import Model                                    # the names of the AI models of Technas
from technas.bot import (AiReply, Bot, CallEnd, CallStart, CallTurn, Choice, Context, Decision, Language, Message,
                         MissingSecret, Reply, Say, Timezone, ToolCall, ToolResult)

from boutique.livraison import CLOSES, OPENS, delivery_fees, is_open   # your own code, in a second file

bot = Bot(
    # name: how this bot is called on your account. It is the name you give to `technas deploy`,
    # `technas invoke`, `technas logs` and `technas remove`, and the one you write in a WhatsApp flow
    # ("fonction": "__NAME__", or "fonctions": ["__NAME__"]). The people who write to the bot never see
    # it. If you change it and deploy, you create ANOTHER bot: the old one stays online, with its
    # secrets and its memory.
    "__NAME__",
    # fallback: the sentence the person receives when this code fails or answers too late.
    fallback="Un conseiller vous répond dans un instant.",
    # timeout: how long one answer may take, in seconds: you choose, from 1 to 30. Past it, the person
    # gets the fallback. If this bot has at least one tool called by our AI (@bot.tool), the most you
    # can choose is 6, for the whole bot (messages included): the AI is waiting for the tool during a
    # live conversation. The same 6 holds for a bot that answers voice calls (@bot.on_call_speech) or
    # steps in when our AI answers (@bot.before_reply and the three after it): someone is waiting too.
    timeout=5,
    # timezone: the clock ctx.now() reads. Prefer a city (Timezone.EUROPE_PARIS): it follows summer
    # time by itself. Timezone.offset(hours=1) is a fixed distance from universal time: it never moves.
    timezone=Timezone.AFRICA_LOME,
    # language: the language of the bot. Your code finds it again in message.language.
    language=Language.FR,
    # network: every address this code calls on the internet, without https:// and without a path.
    network=["api.example.com"],
    # sdk: True sends the whole Technas SDK with your code, so that ctx.technas works (payments, AI,
    # WhatsApp). False keeps what is sent small.
    sdk=True,
)


# Your own instructions for our AI, when it answers in a WhatsApp flow with this bot (see "Our AI
# answers" further down). They are ADDED after the rules of Technas, never in their place, and the
# person never sees them. Written once, 2 000 characters at most.
bot.instructions("Vouvoie toujours. Réponds en deux phrases au plus. Ne parle jamais de la concurrence.")


# ---- The words of this bot, written once ------------------------------------------------------------
# A constant instead of the same text in two places: the editor completes it, and a typing mistake
# is an error you see at once, not a button that silently does nothing.

class Step:
    """Where a conversation is. Kept in ctx.state, found again at the next message of the same person."""

    WAITING_NUMBER = "waiting_number"
    WAITING_CONFIRMATION = "waiting_confirmation"


class Kept:
    """The names under which this bot keeps things in ctx.state."""

    STEP = "step"
    ORDER = "order"
    CALLED_ABOUT = "called_about"                            # the order a caller asked about, during a voice call


class Pick:
    """The buttons. The same constant shows the button (Choice) and receives the answer (@bot.on_choice)."""

    YES = "oui"
    NO = "non"


class Secret:
    """The names of the secrets this code reads. Their values are set with `technas secrets set`."""

    API_KEY = "CLE_API"


class Word:
    """What a person may write to this bot, or say to it during a call."""

    GREETINGS = ("bonjour", "salut", "hello")
    DELIVERY = "livraison"
    HOURS = "horaires"
    PAY = "payer"
    ADVISER = "conseiller"
    QUESTION = "question "
    GOODBYE = "au revoir"


class Tools:
    """The names of the tools of this bot, as our AI calls them: the names of the functions under @bot.tool."""

    ORDER_STATE = "etat_commande"
    DELIVERY_FEES = "frais_livraison"


class Argument:
    """The values of those tools this code looks at before our AI calls them (@bot.on_tool_call)."""

    DETAIL = "detail"
    PARCELS = "colis"


class CallReason:
    """Why a voice call ended: what call.reason holds in @bot.on_call_end. These six are set by Technas."""

    HANGUP = "hangup"                                        # the caller hung up
    SILENCE = "silence"                                      # nobody spoke for a long time
    BOT = "bot"                                              # this code ended the call: Say(…).hangup()
    HANDOFF = "handoff"                                      # this code handed over to your team: Say(…).handoff()
    LIMIT = "limit"                                          # the call reached the longest time allowed
    ERROR = "error"                                          # this code failed twice in a row


class NoAnswer:
    """Why our AI did not answer: what message.reason holds in @bot.on_unknown. These four are set by Technas."""

    UNKNOWN = "unknown"                                      # it does not know
    UNAVAILABLE = "unavailable"                              # it could not be reached
    NO_CREDITS = "no_credits"                                # your account has no AI credit left
    OFF = "off"                                              # the AI of your account is switched off


Detail = Literal["court", "complet"]                         # the values the AI may give to `detail` below
SHORT: Detail = "court"
FULL: Detail = "complet"

PRICE = 5000                                                 # 5 000 FCFA
MOST_PARCELS = 10                                             # above it, a person of the team writes the quote
MENU = (f"Écrivez votre numéro de commande, « {Word.DELIVERY} », « {Word.HOURS} », « {Word.PAY} » "
        f"ou « {Word.ADVISER} ».")
OPENING = f"Nous ouvrons du lundi au samedi, de {OPENS} h à {CLOSES} h."
SORRY = "Je n'y arrive pas pour le moment."
HANDED = "Un conseiller prend le relais."
GREETING = "Bonjour, ici la boutique. Dites-moi le numéro de votre commande, ou demandez un conseiller."
NOT_HEARD = "Je n'ai pas compris. Dites le numéro de votre commande, ou demandez un conseiller."
SIGNATURE = "Boutique Awa, service commandes"


# ---- A person wrote ---------------------------------------------------------------------------------
# Give back a Reply, or a str (the same as Reply.text). If this function raises an error, the person
# receives the fallback.

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    text = message.text.strip()
    word = text.lower()
    ctx.log("message from", message.sender, text)            # a line you read with `technas logs`. Never log a secret.

    # A conversation in two messages. First message below (Word.DELIVERY): the bot asks a question and
    # REMEMBERS where it is. Second message here: the same person answers, and ctx.state is as it was left.
    if ctx.state.get(Kept.STEP) == Step.WAITING_NUMBER:
        if not text.isdigit():
            return Reply.text("Je n'ai pas reconnu ce numéro. Écrivez seulement les chiffres de la commande.")
        ctx.state.update({Kept.STEP: Step.WAITING_CONFIRMATION, Kept.ORDER: text})
        # Buttons: 1 to 3, always the last thing of a reply. The answer arrives in @bot.on_choice below.
        return Reply.choices(f"On vous livre la commande {text} ?",
                             Choice(Pick.YES, "Oui, livrez-moi"), Choice(Pick.NO, "Non merci"))

    # One message.
    if word in Word.GREETINGS:
        return Reply.text(f"Bonjour {message.name} ! {MENU}")

    # First message of the conversation in two messages: ask, and remember where we are.
    if word == Word.DELIVERY:
        ctx.state[Kept.STEP] = Step.WAITING_NUMBER
        return Reply.text("Quel est le numéro de la commande à livrer ?")

    # The time it is for the person (the clock of the server is universal time).
    if word == Word.HOURS:
        now = ctx.now()                                      # a date and a time: .hour, .minute, .isoweekday()
        # TWO WhatsApp messages: each .text(…) is a separate message, and they are sent in this order.
        # (Each call gives back a new Reply; the one before is never changed.)
        # For ONE message on two lines, write one text with a line break: Reply.text("first line\\nsecond line").
        return (Reply.text(f"Il est {now:%H:%M}. La boutique est {'ouverte' if is_open(now) else 'fermée'}.")
                .text(OPENING))

    # Hand the conversation over to a person of your team. Nothing can follow it in the reply.
    if word == Word.ADVISER:
        return Reply.handoff("Je préviens l'équipe : un conseiller vous répond ici.")

    try:
        # The Technas SDK inside the bot: ctx.technas is the client Technas(), already connected
        # (because of sdk=True above; `technas deploy` stores the key). Here, a payment link…
        if word == Word.PAY:
            payment = ctx.technas.pay.payments.create(
                amount=PRICE,
                reference=f"commande-{message.sender}-{ctx.now():%Y-%m-%d}",
                customer={"email": "client@example.com", "name": message.name or "Client", "phone": f"+{message.sender}"},
                return_url="https://example.com/merci",
            )
            return Reply.text("Votre commande : 5 000 FCFA.").link("Régler en ligne", button="Payer", url=payment.checkout_url)

        # … and an answer written by the AI of Technas (paid with your AI credits, like any call of your account).
        if word.startswith(Word.QUESTION):
            written = ctx.technas.llm.chat(model=Model.FAST, messages=[
                {"role": "system", "content": "Tu réponds en une phrase, en français, aux questions sur une boutique en ligne."},
                {"role": "user", "content": text[len(Word.QUESTION):]},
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
        return Reply.text(SORRY).handoff(HANDED)
    except Exception as failure:  # the API is down, the SDK refused: the person still gets an answer
        ctx.log("a call failed:", failure)
        return Reply.text(SORRY).handoff(HANDED)

    return Reply.text(MENU)


# ---- The person picked a button ---------------------------------------------------------------------
# One function per button: no `if` on message.choice. A button without its function arrives in
# @bot.on_message above.

@bot.on_choice(Pick.YES)
def delivery_wanted(message: Message, ctx: Context) -> Reply:
    order = ctx.state.get(Kept.ORDER)
    ctx.state.clear()                                        # the conversation is over: forget it
    if not order:
        return Reply.text(f"Quelle commande ? Écrivez « {Word.DELIVERY} ».")
    return Reply.text(f"C'est noté : la commande {order} part en livraison.")


@bot.on_choice(Pick.NO)
def delivery_refused(message: Message, ctx: Context) -> Reply:
    ctx.state.clear()
    return Reply.text("Très bien, la commande vous attend en boutique.")


# ---- What our AI may ask your code --------------------------------------------------------------------
# In a WhatsApp flow where our AI answers, it can call these functions to get facts (a "tool").
# The function says everything: its name is the name the AI uses, the first line of its text is what
# the AI reads to decide when to call it, a `name: text` line explains one value, and the types say
# what the AI must give. Give back a str, a dict, a list, or a ToolResult.

@bot.tool
def etat_commande(numero: str, detail: Detail = SHORT, *, ctx: Context) -> ToolResult:
    """L'état d'une commande, par son numéro. À appeler dès qu'une personne demande où en est sa commande.

    numero: Le numéro de la commande, en chiffres
    detail: Le niveau de détail attendu
    """
    try:
        order = fetch_order(numero, ctx)
    except Exception as failure:  # a missing secret too: the AI gets a sentence it can act on, never a crash
        ctx.log("order lookup failed:", failure)
        return ToolResult({"erreur": "La commande est illisible pour le moment : proposer un conseiller."})
    content = order if detail == FULL else {"numero": order["numero"], "etat": order["etat"]}
    # A ToolResult adds links, sent to the person as buttons under the answer of the AI.
    return ToolResult(content).link("Suivre ma commande", button="Ouvrir", url=order["url"])


@bot.tool
def frais_livraison(ville: str, express: Optional[bool] = None, colis: int = 1) -> dict:
    """Les frais de livraison vers une ville, en francs CFA.

    ville: La ville de livraison
    express: Livraison dans la journée
    colis: Le nombre de colis
    """
    return delivery_fees(ville, express=bool(express), parcels=colis)


# ---- A person calls the number: a voice call ----------------------------------------------------------
# Voice calls are opened account by account by Technas: until yours is open, these three functions run
# in your tests and with `technas run . --call-speech "…"` only. A voice of Technas speaks for the bot:
# it says the sentence you give back, and may rephrase a word. One bot per account answers the calls.
# ctx.state is the same memory as for written messages. If this code fails or is too slow, the voice
# says the fallback of the bot; twice in a row, it says it and hangs up.

@bot.on_call_start
def pick_up(call: CallStart, ctx: Context) -> Say:
    # The call begins: give back the first sentence the caller hears (3 to 400 characters). Without this
    # function, Technas says a greeting of its own.
    return Say(GREETING)


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    # The caller just said something: give back the sentence the voice answers. Always one, never nothing.
    said = turn.text.lower()                                 # what the caller said, as the voice heard it
    ctx.log("call", turn.id, "turn", turn.turn, "after", turn.elapsed, "s")

    # .handoff(): the voice says the sentence, the call ends and your team is told. Nobody is put through
    # to a phone: say that someone calls back.
    if Word.ADVISER in said:
        return Say("Je préviens l'équipe, un conseiller vous rappelle.").handoff()

    # .hangup(): the voice says the sentence, then ends the call.
    if Word.GOODBYE in said:
        return Say("Merci de votre appel, à bientôt.").hangup()

    number = "".join(letter for letter in turn.text if letter.isdigit())
    if not number:
        return Say(NOT_HEARD)
    try:
        order = fetch_order(number, ctx)
    except Exception as failure:  # the API is down, a secret is missing: the caller still hears an answer
        ctx.log("order lookup failed during a call:", failure)
        return Say("Je n'arrive pas à lire cette commande. Un conseiller vous rappelle.").handoff()
    ctx.state[Kept.CALLED_ABOUT] = number                    # read again when the call ends
    # One sentence said (600 characters at most), and WhatsApp messages sent to the caller while the call
    # goes on: .text(…) and .link(…), 3 at most.
    return (Say(f"Votre commande est {order['etat']}. Je vous envoie le suivi sur WhatsApp.")
            .text(f"Le suivi de la commande {number} :")
            .link("Suivre ma commande", button="Ouvrir", url=order["url"]))


@bot.on_call_end
def after_call(call: CallEnd, ctx: Context) -> Optional[Reply]:
    # The call is over: give back the WhatsApp messages to send to the caller (3 texts and links at most),
    # or None to send nothing. call.reason says why it ended: one of the constants of CallReason, above.
    ctx.log("call ended:", call.reason, call.duration, "s,", call.turns, "turns,", len(call.transcript), "lines")
    number = ctx.state.pop(Kept.CALLED_ABOUT, None)
    if call.reason == CallReason.SILENCE:                    # nobody spoke: the call ended by itself and arrives HERE
        return Reply.text("Nous ne vous avons pas entendu. Écrivez-nous ici, nous répondons.")
    if number:
        return Reply.text(f"Merci pour votre appel. Pour toute question sur la commande {number}, écrivez-nous ici.")
    return None


# ---- Our AI answers: where your code steps in ---------------------------------------------------------
# These four functions run when this bot is named in a WhatsApp flow where our AI answers (a step built
# with ai_with_functions(bot)). Giving back None lets the AI go on as if the function was not there.
# Each one counts as one run of your bot; none of them spends an AI credit by itself.

@bot.before_reply
def before_ai(message: Message, ctx: Context) -> Optional[Reply]:
    # A message is about to go to the AI: give back a Reply to answer it yourself (the AI is not called,
    # no AI credit is spent), or None to let the AI answer.
    if message.text.strip().lower() == Word.HOURS:
        return Reply.text(OPENING)
    return None


@bot.on_tool_call
def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:
    # The AI is about to call a tool: let it, stop it, or change what it sends. If this function fails
    # or is too slow, the tool is NOT called.
    if call.tool == Tools.DELIVERY_FEES and call.arguments.get(Argument.PARCELS, 1) > MOST_PARCELS:
        # deny: the tool is not called. The AI reads your reason (300 characters at most) and answers the person.
        return call.deny(f"Au-delà de {MOST_PARCELS} colis, un conseiller établit le devis.")
    if call.tool == Tools.ORDER_STATE and call.arguments.get(Argument.DETAIL) == FULL:
        # replace: what you give is laid over what the AI chose. Here `detail` changes and `numero` stays.
        # Written with the name itself, it does the same: call.replace(detail=SHORT).
        return call.replace({Argument.DETAIL: SHORT})
    return call.allow()                                      # the tool is called as the AI asked; None does the same


@bot.after_reply
def sign(reply: AiReply, ctx: Context) -> Optional[str]:
    # The AI wrote its answer: give back a str or a Reply to send something else in its place, or None
    # to send it as it is.
    if Tools.ORDER_STATE in reply.tools:                     # reply.tools: the tools the AI called to answer
        return f"{reply.text}\\n\\n{SIGNATURE}"
    return None


@bot.on_unknown
def not_answered(message: Message, ctx: Context) -> Optional[Reply]:
    # The AI has no answer: give back a Reply to take over, or None to let Technas hand the person to
    # your team. message.reason says why: one of the constants of NoAnswer, above.
    if message.reason == NoAnswer.UNKNOWN:
        return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit ici.")
    return None


# ---- Your own API -----------------------------------------------------------------------------------

def fetch_order(number: str, ctx: Context) -> dict:
    key = ctx.secret(Secret.API_KEY)                         # set by `technas secrets set`; not set: MissingSecret
    request = urllib.request.Request(f"https://api.example.com/orders/{urllib.parse.quote(number, safe='')}",
                                     headers={"Authorization": f"Bearer {key}"})
    # Stop a little before Technas does: the person then reads YOUR sentence, not the fallback.
    with urllib.request.urlopen(request, timeout=max(0.2, ctx.remaining() - 0.5)) as response:
        order = json.load(response)
    return {"numero": number, "etat": str(order["etat"]), "url": f"https://example.com/c/{urllib.parse.quote(number, safe='')}"}


# The one line Technas looks for. Keep it last.
handle = bot.handle
'''

PYTHON_SHOP_INIT = '''"""Your own code next to bot.py. This empty file makes the folder importable: from boutique.livraison import …"""
'''

PYTHON_SHOP = '''"""A second file of the bot. The whole folder travels when you deploy: split your code as you like,
in files and in folders, and import them from bot.py:

    from boutique.livraison import delivery_fees

Nothing here knows about Technas: plain functions, easy to test alone.
"""

from datetime import datetime

OPENS = 8                # the hours of the shop, from Monday to Saturday
CLOSES = 18
SATURDAY = 6

CURRENCY = "XOF"         # the currency the fees are counted in
STANDARD = 1000
EXPRESS = 2000


def is_open(now: datetime) -> bool:
    """Is the shop open at this moment? `now` is what ctx.now() gives: the time it is for your customers."""
    return now.isoweekday() <= SATURDAY and OPENS <= now.hour < CLOSES


def delivery_fees(city: str, express: bool = False, parcels: int = 1) -> dict:
    """The delivery fees to a city."""
    return {"ville": city, "frais": (EXPRESS if express else STANDARD) * parcels, "devise": CURRENCY}
'''

PYTHON_TEST = '''"""The tests of the bot, on this machine: no network, no key, nothing sent.

    python test_bot.py        (or: python -m pytest test_bot.py)
"""

from types import SimpleNamespace

import bot as code
from bot import Argument, CallReason, Kept, NoAnswer, Pick, Secret, Step, Tools, Word, bot
from technas import Model
from technas.bot import ToolError

SECRETS = {Secret.API_KEY: "test"}
MONDAY_NOON = 1797249600         # 2026-12-14 12:00 in Lomé
MONDAY_NIGHT = 1797289200        # 2026-12-14 23:00 in Lomé
CALLER, VOICE = "caller", "bot"   # who speaks, in the lines of a call that is over (call.transcript)

# The bot calls an API: the tests answer in its place.
real_fetch_order = code.fetch_order


def api(state=None):
    def fake(number, ctx):
        ctx.secret(Secret.API_KEY)             # the real function reads it too
        if state is None:
            raise OSError("the API answered 500")
        return {"numero": number, "etat": state, "url": f"https://example.com/c/{number}"}
    code.fetch_order = fake


def test_a_greeting_is_answered_with_one_text():
    reply = bot.test_message("Bonjour", name="Awa").reply
    assert len(reply.texts) == 1 and reply.texts[0].startswith("Bonjour Awa")


def test_a_conversation_in_two_turns_then_a_button():
    turn = bot.test_message(Word.DELIVERY)
    assert turn.state == {Kept.STEP: Step.WAITING_NUMBER}

    turn = bot.test_message("42", state=turn.state)                    # the memory of the first turn
    assert [choice.id for choice in turn.reply.offered] == [Pick.YES, Pick.NO]
    assert turn.state == {Kept.STEP: Step.WAITING_CONFIRMATION, Kept.ORDER: "42"}

    turn = bot.test_message("Oui, livrez-moi", choice=Pick.YES, state=turn.state)
    assert turn.reply.texts[0] == "C'est noté : la commande 42 part en livraison."
    assert turn.state == {}                                            # forgotten


def test_the_opening_hours_follow_the_local_time_in_two_messages():
    noon = bot.test_message(Word.HOURS, now=MONDAY_NOON)
    assert noon.reply.texts[0] == "Il est 12:00. La boutique est ouverte."
    night = bot.test_message(Word.HOURS, now=MONDAY_NIGHT)
    assert night.reply.texts[0].endswith("La boutique est fermée.") and len(night.reply.texts) == 2   # two .text: two messages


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
        llm=SimpleNamespace(chat=lambda model, messages: SimpleNamespace(content=f"{model} répond à : {messages[-1]['content']}")))
    paid = bot.test_message(Word.PAY, technas=technas, name="Awa")
    assert paid.reply.links[0].url == "https://pay.example.com/p/1"
    assert (asked[0]["amount"], asked[0]["customer"]["name"], asked[0]["customer"]["phone"]) == (code.PRICE, "Awa", "+22890000000")

    answered = bot.test_message(Word.QUESTION + "Livrez-vous à Kpalimé ?", technas=technas)
    assert answered.reply.texts == (f"{Model.FAST} répond à : Livrez-vous à Kpalimé ?",)


def test_the_adviser_word_hands_over():
    assert bot.test_message(Word.ADVISER).reply.hands_off


def test_the_tools():
    api("expédiée")
    state = bot.test_tool(Tools.ORDER_STATE, numero="42", secrets=SECRETS)
    assert state.content == {"numero": "42", "etat": "expédiée"} and len(state.links) == 1
    code.fetch_order = real_fetch_order
    unreadable = bot.test_tool(Tools.ORDER_STATE, numero="42")         # no secret: a sentence for the AI, never a crash
    assert unreadable.content == {"erreur": "La commande est illisible pour le moment : proposer un conseiller."}

    fees = bot.test_tool(Tools.DELIVERY_FEES, ville="Lomé", express=True, colis=2)
    assert fees.content == {"ville": "Lomé", "frais": 4000, "devise": "XOF"}
    try:
        bot.test_tool(Tools.DELIVERY_FEES)
    except ToolError as error:
        assert "`ville` is required" in str(error)
    else:
        raise AssertionError("a missing city was expected to be refused")


def test_a_voice_call_from_the_greeting_to_the_message_after_it():
    # No call is placed: each line plays one moment of a call, as Technas would send it.
    assert bot.test_call_start().say.sentence == code.GREETING

    api("expédiée")
    spoken = bot.test_call_speech("C'est pour la commande 42", secrets=SECRETS)
    assert spoken.say.sentence == "Votre commande est expédiée. Je vous envoie le suivi sur WhatsApp."
    assert spoken.say.texts == ("Le suivi de la commande 42 :",)       # sent on WhatsApp during the call
    assert spoken.say.links[0].url == "https://example.com/c/42"
    assert spoken.state == {Kept.CALLED_ABOUT: "42"}
    assert not spoken.say.hangs_up and not spoken.say.hands_off        # the call goes on

    assert bot.test_call_speech(f"Merci, {Word.GOODBYE}", turn=2, elapsed=20, state=spoken.state).say.hangs_up
    assert bot.test_call_speech(f"Je veux un {Word.ADVISER}").say.hands_off
    assert bot.test_call_speech("Allô ?").say.sentence == code.NOT_HEARD

    api(None)                                                          # the API is down: the caller still hears an answer
    assert bot.test_call_speech("la commande 42", secrets=SECRETS).say.hands_off
    code.fetch_order = real_fetch_order
    assert bot.test_call_speech("la commande 42").say.hands_off        # no secret: the same


def test_after_a_call_a_message_is_sent_or_not():
    after = bot.test_call_end(reason=CallReason.HANGUP, duration=42, turns=2, state={Kept.CALLED_ABOUT: "42"},
                              transcript=[(CALLER, "C'est pour la commande 42"), (VOICE, "Votre commande est expédiée.")])
    assert "la commande 42" in after.reply.texts[0] and after.state == {}                 # forgotten
    assert "lines" in after.logs[-1] and " 2 lines" in after.logs[-1].replace(",", "")    # the bot read what was said
    assert bot.test_call_end(reason=CallReason.SILENCE).reply.texts[0].startswith("Nous ne vous avons pas entendu")
    for reason in (CallReason.HANGUP, CallReason.BOT, CallReason.HANDOFF, CallReason.LIMIT, CallReason.ERROR):
        assert bot.test_call_end(reason=reason).reply is None          # nothing to say: nothing is sent


def test_before_our_ai_answers_the_bot_may_answer_itself():
    # No model is called: each test plays what the AI would hand to the bot.
    assert bot.test_before_reply(Word.HOURS).reply.texts == (code.OPENING,)
    assert bot.test_before_reply("Où est ma commande ?").passed        # the AI answers


def test_the_guard_allows_stops_or_changes_a_tool_call():
    refused = bot.test_tool_call(Tools.DELIVERY_FEES, ville="Lomé", colis=code.MOST_PARCELS + 1).decision
    assert refused.denied and refused.reason.startswith(f"Au-delà de {code.MOST_PARCELS} colis")
    assert bot.test_tool_call(Tools.DELIVERY_FEES, ville="Lomé", colis=code.MOST_PARCELS).decision.allowed
    assert bot.test_tool_call(Tools.DELIVERY_FEES, ville="Lomé").decision.allowed

    changed = bot.test_tool_call(Tools.ORDER_STATE, numero="42", detail=code.FULL).decision
    # What the guard gave is laid over what the AI chose: `numero` is still there.
    assert changed.replaced and changed.arguments == {"numero": "42", Argument.DETAIL: code.SHORT}
    assert bot.test_tool_call(Tools.ORDER_STATE, numero="42").decision.allowed
    assert bot.test_tool_call("agenda__creer").decision.allowed        # a tool of a Technas connector passes here too


def test_the_answer_of_our_ai_is_signed_when_it_read_an_order():
    signed = bot.test_after_reply("Votre commande part demain.", question="Où est ma commande ?", tools=[Tools.ORDER_STATE])
    assert signed.reply.texts == (f"Votre commande part demain.\\n\\n{code.SIGNATURE}",)
    assert bot.test_after_reply("Bonjour !").passed                    # sent as it is


def test_when_our_ai_has_no_answer_the_bot_takes_over_or_lets_technas_do():
    taken = bot.test_unknown("Vous livrez sur Mars ?", reason=NoAnswer.UNKNOWN).reply
    assert taken.texts[0] == "Je note votre question." and taken.hands_off
    for reason in (NoAnswer.UNAVAILABLE, NoAnswer.NO_CREDITS, NoAnswer.OFF):
        assert bot.test_unknown("Bonjour", reason=reason).passed       # Technas hands the person to your team


def test_the_instructions_are_added_to_the_technas_ai_and_every_moment_is_declared():
    manifest = bot.manifest()
    assert manifest["consignes"].startswith("Vouvoie toujours.")
    assert {"call.start", "call.speech", "call.end", "ai.before_reply", "ai.tool_call", "ai.after_reply", "ai.unknown"} \\
        <= set(manifest["evenements"])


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
// A bot can be several files and folders: import yours with a relative path (import … from "./boutique/x.mjs").
// `technas deploy` sends the whole folder.
//
// On the server: Node 22. The clock is UTC, except ctx.now().

import {{ Bot, Language, Link, Reply, Timezone, ToolResult, t }} from "technas/bot";

const API = "https://api.example.com";

// The words of this bot, written once: the editor completes them, and a typing mistake shows at once.
export const Step = Object.freeze({{ ADDRESS: "address" }});            // where a conversation is (kept in ctx.state)
export const Pick = Object.freeze({{ YES: "oui", NO: "non" }});         // the buttons: shown and received with the same constant
export const Secret = Object.freeze({{ API_KEY: "CLE_API" }});          // the secrets this code reads

// The name ("{name}"): how this bot is called on your account. It is the name you give to
// `technas deploy`, `technas invoke`, `technas logs` and `technas remove`, and the one you write in a
// WhatsApp flow ("fonction": "{name}"). The people who write to the bot never see it. If you change it
// and deploy, you create ANOTHER bot: the old one stays online, with its secrets and its memory.
export const bot = new Bot("{name}", {{
  // fallback: the sentence the person receives when this code fails or answers too late.
  fallback: "{fallback}",
  // timeout: how long one answer may take, in seconds: you choose, from 1 to 30. Past it, the person
  // gets the fallback. If this bot has at least one tool called by our AI (bot.tool), the most you can
  // choose is 6, for the whole bot (messages included): the AI is waiting for the tool during a live
  // conversation.
  timeout: 5,
  // timezone: the clock ctx.now() reads. Prefer a city (Timezone.EuropeParis): it follows summer time
  // by itself. Timezone.offset(1) is a fixed distance from universal time: it never moves.
  timezone: Timezone.AfricaLome,
  // language: the language of the bot. Your code finds it again in message.language.
  language: Language.Fr,
  // network: every address this code calls on the internet, without https:// and without a path.
  network: ["api.example.com"],
}});

export class OrderNotFound extends Error {{}}

// The tests replace this function: they never call the real API.
export const api = {{
  async fetchOrder(number, ctx) {{
    const response = await fetch(`${{API}}/orders/${{number}}`, {{
      headers: {{ Authorization: `Bearer ${{ctx.secret(Secret.API_KEY)}}` }},     // read at the last moment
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
  if (ctx.state.step === Step.ADDRESS) {{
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

  // Several things in one reply: a text, a link, then a question with buttons. The buttons end the reply.
  // Each .text(…) is a separate WhatsApp message, sent in this order (each call gives back a new Reply).
  // For ONE message on two lines, write one text with a line break: Reply.text("first line\\nsecond line").
  ctx.state.order = text;                                   // remembered for the answer to the question
  return Reply.text(`Commande ${{text}} : ${{order.etat}}.`)
    .link("Suivre ma commande", {{ button: "Ouvrir", url: `https://example.com/c/${{text}}` }})
    .choices("On vous la livre à domicile ?", {{ [Pick.YES]: "Oui", [Pick.NO]: "Non" }});
}});

// Step 1 of the two-step conversation: ask, and remember what we wait for.
bot.onChoice(Pick.YES, (message, ctx) => {{
  ctx.state.step = Step.ADDRESS;
  return Reply.text(`Très bien. À quelle adresse livrer la commande ${{ctx.state.order ?? ""}} ?`);
}});

bot.onChoice(Pick.NO, (message, ctx) => {{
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

import {{ api, bot, OrderNotFound, Pick, Secret, Step }} from "./bot.mjs";

const secrets = {{ [Secret.API_KEY]: "test" }};

api.fetchOrder = async (number, ctx) => {{      // the tests never call the real API
  ctx.secret(Secret.API_KEY);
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

  turn = await bot.testMessage("Oui", {{ choice: Pick.YES, state: turn.state }});   // the same person picks « Oui »
  assert.equal(turn.state.step, Step.ADDRESS);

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
    "technas": "^0.6.1"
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
            written += [("boutique/__init__.py", PYTHON_SHOP_INIT), ("boutique/livraison.py", PYTHON_SHOP),
                        ("test_bot.py", PYTHON_TEST), ("requirements.txt", REQUIREMENTS)]
        return "bot.py", written + [(".gitignore", GITIGNORE)]
    written = [("bot.mjs", (NODE_MORE if more else NODE).format(**fill))]
    if more:
        written += [("bot.test.mjs", NODE_TEST.format(**fill)), ("package.json", PACKAGE_JSON.format(**fill))]
    return "bot.mjs", written + [(".gitignore", GITIGNORE + "node_modules/\n")]
