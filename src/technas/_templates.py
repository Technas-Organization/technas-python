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

PYTHON = '''"""Your bot, hosted by Technas.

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

PYTHON_MORE = '''"""A complete bot hosted by Technas: one example of every case. Keep what you need.

    python test_bot.py                        check, on this machine, that the bot still answers right
    technas chat .                            talk with it here, as on WhatsApp
    technas run . --message "livraison"       play one message; the bot remembers the conversation for the next one
    technas run . --choice oui                play a button
    technas run . --media photo.jpg --message "Ma facture"        a person sends a file of this machine, with its caption
    technas run . --message "catalogue" --reply-to wamid.1        a person answers one message in particular
    technas run . --location 6.13,1.22        a person shares a place
    technas run . --tool etat_commande --arg numero=42 --secret CLE_API=test
    technas run . --message "payer"           uses ctx.technas with the TECHNAS_SECRET of this machine (a tps_test_ one)
    technas run . --call-speech "au revoir"   one turn of a voice call (no call is placed); also --call-start, --call-end
    technas run . --call-keys 42              the caller presses 4, 2, then # on the phone; also --keys-end timeout
    technas run . --tool-call frais_livraison --arg colis=12      what the guard decides before the AI calls a tool
    technas run . --before-reply "horaires"   a step into the Technas AI; also --after-reply "…", --unknown "…"
    technas run . --message "bilan"           a long job: the bot answers now, and prints how to play its comeback (--due)
    technas run . --message "annuler"         the person cancels that long job while it runs
    technas run . --message "document"        a partner's server calls back when it is done (prints --callback)
    technas run . --call-keys 42              the caller enters an order: the voice asks to stay on the line
    technas run . --due '{"commande": "42"}' --channel call      ... and says the result, the person still on the call
    technas check .                           everything deploy verifies, and nothing is sent
    technas deploy .                          put it online
    technas guide                             every class, command, limit and error

A bot can be several files and folders: this one imports boutique/livraison.py, next to it.
`technas deploy` sends the whole folder.

On the server: Python 3.13, the standard library, plus the packages of requirements.txt
(`technas deploy` installs them into what it sends). The clock is universal time, except ctx.now().
"""

import dataclasses
import json
import urllib.parse
import urllib.request
from datetime import timedelta
from typing import Literal, Optional

from technas import Model                                    # the names of the AI models of Technas
from technas.bot import (AiReply, Bot, CallEnd, CallKeys, Callback, CallbackResult, CallStart, CallTurn, Choice, Context,
                         Decision, Due, KeysEnd, Language, MediaError, MediaKind, MediaRefused, Message, MissingSecret,
                         Reply, Say, Team, Timezone, ToolCall, ToolResult, Status, StatusKind)
from technas.pay import Currency, Customer, Money            # an amount with its currency, and the person who pays

from boutique.livraison import CLOSES, OPENS, Fees, delivery_fees, is_open   # your own code, in a second file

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
    # media: nothing to write here. The files people send (photos, voice notes, documents) reach this
    # bot because it has a function under @bot.on_media, further down. Without one, Bot(…, media=True)
    # hands them to @bot.on_message instead, in message.media.
    # calls: nothing to write here: this bot answers the phone in its own code (@bot.on_call_speech,
    # further down). To let our AI lead the calls with the tools and the instructions of this bot
    # instead, remove that function, import Calls from technas.bot and write:
    # calls=Calls.AI,
    # team: who is told when the bot hands a conversation over: an e-mail with the person's number and
    # what they wrote. Write the address your team reads here (one address: a shared mailbox reaches
    # several people). Without team, the owner of the account is told, at the address they sign in
    # to the Technas Console with: keep this line for the mailbox your team reads. Add
    # whatsapp="+228…" to tell the team on WhatsApp too (when its 24 h window is open), and
    # notify=Notify.FIRST (import Notify) for WhatsApp first, else the e-mail.
    team=Team(email="equipe@example.com"),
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
    REPORT = "report"                                        # a long job that ended when the bot could not write
    DOCUMENT = "document"                                    # a document that came back when the bot could not write
    CHECKING = "commande"                                    # in the data of a reminder: an order checked during a call
    CATALOGUE = "catalogue"                                  # what became of the catalogue sent: delivered, read, failed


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
    CATALOGUE = "catalogue"
    ADVISER = "conseiller"
    QUESTION = "question "
    GOODBYE = "au revoir"
    REPORT = "bilan"
    CANCEL = "annuler"
    DOCUMENT = "document"


class Job:
    """The keys of what this bot asks to come back later: ctx.later(key=…), ctx.callback(key=…), ctx.cancel(…)."""

    REPORT = "bilan"                                         # the long job of "bilan"
    DOCUMENT = "document"                                    # the document of the partner


class Tracked:
    """The keys of the replies whose fate this bot wants to hear: Reply.track(key), then status.key."""

    CATALOGUE = "catalogue"


class Key:
    """What a caller may press on the phone during a call, alone, before #."""

    ORDER = "1"
    ADVISER = "0"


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

# The price, with its currency written HERE: Currency.XOF is the CFA franc of West Africa (Currency.XAF
# the one of Central Africa, Currency.EUR the euro). The amount is in the main unit, never multiplied
# by 100: 5000 is 5 000 CFA francs. In CFA francs it is a whole number; Money refuses anything else.
PRICE = Money(5000, Currency.XOF)
MOST_PARCELS = 10                                             # above it, a person of the team writes the quote
MENU = (f"Écrivez votre numéro de commande, « {Word.DELIVERY} », « {Word.HOURS} », « {Word.PAY} », "
        f"« {Word.CATALOGUE} » ou « {Word.ADVISER} ».")
# The files this bot sends. A bot sends a file by its address, always https://: put yours online first.
CATALOGUE_PICTURE = "https://example.com/catalogue.jpg"
PRICES_FILE = "https://example.com/tarifs.pdf"
PRICES_NAME = "tarifs.pdf"                                   # the name the person sees for the document
TOO_HEAVY = "Ce fichier est trop lourd pour moi (16 Mo au plus). Envoyez-en un plus léger."
NOT_READ = "Je n'arrive pas à lire ce fichier. Pouvez-vous le renvoyer ?"
OPENING = f"Nous ouvrons du lundi au samedi, de {OPENS} h à {CLOSES} h."
SORRY = "Je n'y arrive pas pour le moment."
HANDED = "Un conseiller prend le relais."
GREETING = (f"Bonjour, ici la boutique. Dites-moi le numéro de votre commande. Au clavier : pour une commande, "
            f"le {Key.ORDER} ; ou votre numéro de commande, puis dièse. Pour un conseiller, le {Key.ADVISER}.")
NOT_HEARD = "Je n'ai pas compris. Dites le numéro de votre commande, ou demandez un conseiller."
# What the voice says to ask for keys: the menu of the phone, read again.
KEYPAD = (f"Pour une commande, le {Key.ORDER} ; ou votre numéro de commande, puis dièse. "
          f"Pour un conseiller, le {Key.ADVISER}.")
ORDER_NUMBER = "Votre numéro de commande, puis dièse."
NOT_KEPT = "Je n'ai pas pu enregistrer ce reçu. Pouvez-vous l'envoyer à nouveau ?"
NOT_TRANSCRIBED = "Je n'ai pas pu écouter ce message. Écrivez-moi, je vous réponds."
NOTHING_HEARD = "Je n'ai rien entendu dans ce message. Pouvez-vous l'écrire ?"
SIGNATURE = "Boutique Awa, service commandes"
REPORT_TAKES = 40                                            # seconds the pretend server of "bilan" takes to finish
LOOK_AGAIN = 15                                              # seconds between two looks at it
GIVE_UP = timedelta(minutes=10)                              # no result after this long: the bot stops looking
CHECK_TAKES = 5                                              # seconds your server takes to check an order, during a call
DOCUMENT_NAME = "attestation.pdf"                            # the name the person sees for the document of the partner


# ---- A person wrote ---------------------------------------------------------------------------------
# Give back a Reply, or a str (the same as Reply.text). If this function raises an error, the person
# receives the fallback.

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    text = message.text.strip()
    word = text.lower()
    ctx.log("message from", message.sender, text)            # a line you read with `technas logs`. Never log a secret.
    # A long job ended while the bot could not write (see "A long job", further down): give it now.
    if Kept.REPORT in ctx.state:
        return Reply.text(f"Votre bilan est arrivé : {ctx.state.pop(Kept.REPORT)}").text(MENU)
    if Kept.DOCUMENT in ctx.state:                           # the same for a document (see "A server that calls back")
        return Reply.text(f"Votre document est arrivé : {ctx.state.pop(Kept.DOCUMENT)}").text(MENU)
    # message.channel says where the message comes from. Bot(…, channels=[Channel.WHATSAPP, Channel.INSTAGRAM])
    # also answers on Instagram, here, with the same code (Technas opens it account by account).

    # A file that did not reach the bot: the message arrives without it (message.media is None), and
    # message.media_refused says why. A file that did arrive goes to @bot.on_media, further down.
    if message.media_refused == MediaRefused.TOO_LARGE:
        return Reply.text(TOO_HEAVY)
    if message.media_refused == MediaRefused.UNAVAILABLE:    # Technas could not read or keep it this time
        return Reply.text(NOT_READ)

    # The person shared a place: message.location has .latitude and .longitude (None when they did not).
    if message.location:
        return Reply.text(f"Merci ! Nous livrons bien à cet endroit ({message.location.latitude:.2f}, "
                          f"{message.location.longitude:.2f}).")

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

    # Files sent by the bot: an image with a sentence under it (its caption), then a document with the
    # name the person sees. Also .audio(url) and .video(url, caption=…). 3 files at most in a reply.
    if word == Word.CATALOGUE:
        # .track(key): Meta then tells @bot.on_status (further down) whether it arrived, was read, or failed.
        reply = (Reply.image(CATALOGUE_PICTURE, caption="Notre catalogue du mois.")
                 .document(PRICES_FILE, name=PRICES_NAME, caption="Tous nos tarifs.")
                 .track(Tracked.CATALOGUE))
        # The person answered ONE message in particular: message.reply_to.id is the id of that message.
        # .quote(…) shows this reply as an answer to it. One quote per reply.
        return reply.quote(message.reply_to) if message.reply_to else reply

    # A long job: the bot answers at once and comes back with the result (see "A long job", further down).
    if word == Word.REPORT:
        return start_report(message, ctx)

    # The person changes their mind while that long job runs: the bot stops coming back.
    if word == Word.CANCEL:
        ctx.cancel(Job.REPORT)                               # what was asked with key=Job.REPORT will not come
        return Reply.text("C'est annulé.")                   # ctx.cancel() alone: everything that waits for this person

    # A job at a partner whose server calls back when it is done (see "A server that calls back", further down).
    if word == Word.DOCUMENT:
        return start_document(message, ctx)

    # Hand the conversation over to a person of your team. Nothing can follow it in the reply.
    # The person receives this sentence, your team is told by e-mail (team, at the top of this file),
    # and the bot then stays silent for THIS person for silence (2 hours by default; timedelta(0):
    # never silent), or until your team gives the conversation back: technas handback <number>. Who is with your team: technas handoffs.
    if word == Word.ADVISER:
        return Reply.handoff("Je préviens l'équipe : un conseiller vous répond ici.")

    try:
        # The Technas SDK inside the bot: ctx.technas is the client Technas(), already connected
        # (because of sdk=True above; `technas deploy` stores the key). Here, a payment link…
        if word == Word.PAY:
            payment = ctx.technas.pay.payments.create(
                amount=PRICE,                                # the Money above: the service charges this currency
                reference=f"commande-{message.sender}-{ctx.now():%Y-%m-%d}",
                # Who pays: the e-mail and the name are required (yours come from your own records).
                # Customer(…, country=Country.TG) says the country too, when you know it.
                customer=Customer(email="client@example.com", name=message.name or "Client", phone=f"+{message.sender}"),
                return_url="https://example.com/merci",
            )
            # The sentence reads the same Money: "Votre commande : 5 000 FCFA." The price is written once.
            return Reply.text(f"Votre commande : {PRICE}.").link("Régler en ligne", button="Payer", url=payment.checkout_url)

        # … and an answer written by the AI of Technas (paid with your AI credits, like any call of your account).
        if word.startswith(Word.QUESTION):
            # One exact model: Model.CLAUDE_SONNET_4_6. For every call of the bot: Bot(…, model=…), with a longer timeout.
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


# ---- A person sent a file ---------------------------------------------------------------------------
# A photo, a voice note, a video, a document or a sticker arrives HERE, not in @bot.on_message. Having
# this function is what tells Technas to keep the files people send to this bot: each one is kept
# 24 hours, and the bot reads it through a private link that works for 15 minutes. So read it now.

@bot.on_media
def file_received(message: Message, ctx: Context) -> Reply:
    media = message.media                                    # the file: .kind, .mime, .size (in bytes), .name
    ctx.log("file from", message.sender, media.kind, media.mime, media.size, "bytes")   # never media.url: it opens the file

    try:
        # The file itself, as bytes: store it, send it to your own API, read it. Stop a little before
        # Technas does, as for any call that leaves this code.
        data = media.download(timeout=max(0.2, ctx.remaining() - 0.5))
    except MediaError as failure:                            # the link is too old, or the file cannot be fetched
        ctx.log("the file could not be read:", failure)
        # .quote(message): this reply is shown as an answer to THIS message of the person.
        return Reply.text(NOT_READ).quote(message)

    # A voice note: our AI writes down what was said (paid with your AI credits), and the bot answers it
    # as if the person had written it. Never log what was said: it is the person's message.
    if media.kind == MediaKind.AUDIO:                        # also IMAGE, VIDEO, DOCUMENT, STICKER
        try:
            heard = ctx.technas.speech.transcribe(data, filename=media.name or "note.ogg", content_type=media.mime,
                                                  language=Language.FR)
        except Exception as failure:  # no AI credit left, no TECHNAS_SECRET on this machine: ask for the text
            ctx.log("the voice note could not be written down:", failure)
            return Reply.text(NOT_TRANSCRIBED).quote(message)
        said = heard.text.strip().rstrip(".!?")              # the final dot of a sentence said is dropped
        if not said:
            return Reply.text(NOTHING_HEARD).quote(message)
        return answer(dataclasses.replace(message, text=said, media=None), ctx)

    # A photo, here a receipt: keep it at your own API (Technas erases it after 24 hours), then say so.
    if media.kind == MediaKind.IMAGE:
        try:
            receipt = keep_receipt(data, media.mime, ctx)
        except Exception as failure:  # the API is down, a secret is missing: the person still gets an answer
            ctx.log("the receipt could not be kept:", failure)
            return Reply.text(NOT_KEPT).quote(message)
        return Reply.text(f"Reçu enregistré (n° {receipt}). Merci, nous le vérifions.").quote(message)

    # message.text is the sentence the person wrote under the file (its caption), or "" without one.
    about = f" « {message.text} »" if message.text else ""
    return Reply.text(f"Bien reçu{about} : {media.name or 'votre fichier'}, {len(data) // 1024} Ko.").quote(message)


# ---- What our AI may ask your code --------------------------------------------------------------------
# In a WhatsApp flow where our AI answers, it can call these functions to get facts (a "tool").
# The function says everything: its name is the name the AI uses, the first line of its text is what
# the AI reads to decide when to call it, a `name: text` line explains one value, and the types say
# what the AI must give. Give back a dataclass of yours, a str, a dict, a list, or a ToolResult.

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
def frais_livraison(ville: str, express: Optional[bool] = None, colis: int = 1) -> Fees:
    """Les frais de livraison vers une ville, en francs CFA.

    ville: La ville de livraison
    express: Livraison dans la journée
    colis: Le nombre de colis
    """
    # A Fees is a dataclass (boutique/livraison.py): the AI reads it as {"ville": …, "frais": …, "devise": …}.
    return delivery_fees(ville, express=bool(express), parcels=colis)


# ---- A person calls the number: a voice call ----------------------------------------------------------
# Voice calls are opened account by account by Technas: until yours is open, these four functions run
# in your tests and with `technas run . --call-speech "…"` or `--call-keys 42` only. A voice of Technas speaks for the bot:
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

    # .handoff(): the voice says the sentence, the call ends and your team is told by e-mail, as for a
    # written hand-off (the bot then stays silent in writing for this person). Nobody is put through
    # to a phone: say that someone calls back.
    if Word.ADVISER in said:
        return Say("Je préviens l'équipe, un conseiller vous rappelle.").handoff()

    # .hangup(): the voice says the sentence, then ends the call.
    if Word.GOODBYE in said:
        return Say("Merci de votre appel, à bientôt.").hangup()

    number = "".join(letter for letter in turn.text if letter.isdigit())
    if not number:
        return Say(NOT_HEARD)
    return order_on_the_phone(number, ctx)


# The caller pressed keys on the phone instead of speaking: this function answers them, like listen() answers words.
# entry.keys holds them in order ("1234"), without the # that ends the entry; entry.end says how it ended: KeysEnd.TERMINATOR (#), KeysEnd.TIMEOUT (3 seconds
# without a key) or KeysEnd.MAX (32 keys). A key may be a code: log how many, never which.
@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:
    ctx.log("call", entry.id, "keys:", len(entry.keys), "ended by", entry.end)
    if entry.keys == Key.ADVISER:
        return Say("Je préviens l'équipe, un conseiller vous rappelle.").handoff()
    if entry.keys == Key.ORDER:
        return Say(ORDER_NUMBER)
    if not entry.digits:
        return Say(KEYPAD)                                   # the menu, said again by the voice
    if entry.end is not KeysEnd.TERMINATOR:                  # the caller stopped before #: maybe a digit is missing
        return Say(f"J'ai noté {' '.join(entry.digits)}. Si c'est bien le numéro, composez-le à nouveau, puis dièse.")
    # Here the check takes a few seconds at your server: the person stays on the line meanwhile.
    # ctx.later asks Technas to call the bot back in CHECK_TAKES seconds (see order_checked, further down).
    ctx.later(after=CHECK_TAKES, data={Kept.CHECKING: entry.digits})
    # Say it yourself: nothing else tells the person to wait.
    return Say("Je regarde votre commande, restez en ligne.")


def order_on_the_phone(number: str, ctx: Context) -> Say:
    """What the voice says about an order, whether the caller said its number or typed it."""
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


# ---- A long job: answer now, come back later --------------------------------------------------------
# Some work takes longer than one answer may (a report, a check at a partner). The bot says it is on
# it, and asks Technas to call it back later: ctx.later(after=…, data=…), then @bot.on_due.
# One @bot.on_due per bot: comes_back reads the data to know which job came back.
# key=Job.REPORT names the reminder: a second « bilan » replaces the first, « annuler » cancels it.
# Never wait with time.sleep: a run has 30 seconds at most, and the person would read nothing meanwhile.
# Here: technas chat . then « bilan »: the bot comes back by itself after its delay (/due: at once).

@dataclasses.dataclass(frozen=True)
class Report:
    """What the bot needs to find the job again. It goes in ctx.later(data=…) and comes back in due.data."""

    job: str                                                 # the name of the job at your server
    started: int                                             # when the bot asked for it, in seconds since 1970
    ready_at: int                                            # when the pretend server is done, in seconds since 1970


def start_report(message: Message, ctx: Context) -> Reply:
    # Your server starts the job. Here it pretends: the job is done REPORT_TAKES seconds from now.
    now = int(ctx.now().timestamp())
    report = Report(job=f"bilan-{message.sender}", started=now, ready_at=now + REPORT_TAKES)
    # Technas calls report_due back in LOOK_AGAIN seconds, with this data (a dataclass becomes a dict).
    ctx.later(after=LOOK_AGAIN, data=report, key=Job.REPORT)
    # The person reads this sentence at once.
    return Reply.text("Je m'en occupe : je vous écris dès que votre bilan est prêt.")


@bot.on_due
def comes_back(due: Due, ctx: Context) -> Optional[Reply]:
    if Kept.CHECKING in due.data:                            # an order entered during a call (keys_typed, above)
        return order_checked(due, ctx)
    return report_due(due, ctx)


def report_due(due: Due, ctx: Context) -> Optional[Reply]:
    report = due.data                                        # what ctx.later gave: {"job": …, "started": …, "ready_at": …}
    result = report_result(report, ctx)                      # ask your server: the result, or None
    waited = ctx.now().timestamp() - report["started"]       # seconds since the person asked
    if result is None and waited >= GIVE_UP.total_seconds():   # too long: the bot stops looking
        return Reply.text("Votre bilan prend plus de temps que prévu.").handoff(HANDED)
    if result is None:                                       # not ready yet
        ctx.later(after=LOOK_AGAIN, data=report, key=Job.REPORT)   # look again later: same data, same key
        return None                                          # None: nothing is sent this time
    if not due.can_reply:                                    # 24 hours without a message, or your team has the conversation
        ctx.state[Kept.REPORT] = result                      # the memory is kept: given at the next message
        return None
    # Asked during a call, and the person is still on the line (due.on_call)? The voice SAYS this same
    # sentence. Otherwise it is written. Nothing to change here.
    return Reply.text(f"Votre bilan est prêt : {result}")


def order_checked(due: Due, ctx: Context) -> Reply:
    # The reminder asked by keys_typed: the person may still be on the call, or may have hung up.
    number = due.data[Kept.CHECKING]
    try:
        order = fetch_order(number, ctx)
    except Exception as failure:                             # the API is down: the person still gets an answer
        ctx.log("order lookup failed after a call:", failure)
        return Reply.handoff("Je n'arrive pas à lire cette commande. Un conseiller vous rappelle.")
    ctx.state[Kept.CALLED_ABOUT] = number
    # ONE Reply for both cases. Still on the call (due.on_call): the voice says the text, and the link
    # leaves by message. The call is over: the text and the link are written, as for any message.
    return (Reply.text(f"Votre commande {number} est {order['etat']}. Je vous envoie le suivi par message.")
            .link("Suivre ma commande", button="Ouvrir", url=order["url"]))


# ---- A server that calls back: a document made by a partner -----------------------------------------
# Some servers know how to call back when their work is done: here, a partner writes a document.
# Your server cannot call back? Choose ctx.later (above): the bot goes and looks, again and again.
# It can? Choose ctx.callback: the bot hands it a return address, and Technas wakes the bot when it is called.
# The partner calls it ONCE: POST job.url with a JSON body. Nothing else: the address is enough.
# Keep job.url like a secret: whoever knows it can hand in a result, once, until it expires.
# Here: technas chat . then « document », then /callback {"lien": "https://example.com/d.pdf"}
# (/callback alone: nobody called back in time).

def start_document(message: Message, ctx: Context) -> Reply:
    # A return address, valid one hour. What data holds comes back in result.data.
    # key=Job.DOCUMENT: a second « document » replaces this address, and the old one stops working.
    job = ctx.callback(expires=timedelta(hours=1), data={"modele": "attestation"}, key=Job.DOCUMENT)
    try:
        order_document(job, ctx)                             # the partner starts, and keeps job.url
    except Exception as failure:                             # the partner refused, or the secret is missing
        ctx.log("the partner did not start:", failure)       # ctx.log writes the address of job as …/***
        return Reply.text(SORRY).handoff(HANDED)
    # The person reads this sentence at once.
    return Reply.text("Je m'en occupe : je vous envoie votre document dès qu'il est prêt.")


@bot.on_callback
def document_ready(result: CallbackResult, ctx: Context) -> Optional[Reply]:
    link = (result.body or {}).get("lien") if isinstance(result.body, dict) else None   # the JSON the partner sent
    if result.expired or not link:                           # nobody called back in time, or nothing came
        return Reply.text("Cela n'a pas abouti. Écrivez « document » pour réessayer.")
    if not result.can_reply:                                 # 24 hours without a message, or your team has the conversation
        ctx.state[Kept.DOCUMENT] = link                      # the memory is kept: given at the next message
        return None
    # Asked during a call and the person is still on the line (result.on_call): the voice says the text,
    # and the document leaves by message. Otherwise both are written.
    said = "Votre document est prêt, je vous l'envoie par message." if result.on_call else "Votre document est prêt."
    return Reply.text(said).document(link, name=DOCUMENT_NAME)


# ---- What became of a message: sent, delivered, read, failed -----------------------------------------
# .track(key) on a reply (see the catalogue): Meta then tells how its LAST message went, and this function
# hears it. Here: technas run . --status read --key catalogue
# "read" never comes when the person turned read receipts off: never wait for it, never make it a condition.
# A status answers nothing: return None. Only ctx.state changes. Listing the kinds keeps the calls few.

@bot.on_status(StatusKind.DELIVERED, StatusKind.READ, StatusKind.FAILED)
def catalogue_fate(status: Status, ctx: Context) -> None:
    if status.key != Tracked.CATALOGUE:
        return None
    if status.failed:                                        # status.error_code says why (131047: 24 hours over)
        ctx.log("the catalogue did not arrive:", status.error_code)
    ctx.state[Kept.CATALOGUE] = str(status.kind)
    return None


# ---- Your own API -----------------------------------------------------------------------------------

def report_result(report: dict, ctx: Context) -> Optional[str]:
    """Your server, pretended: the job is done once its time has come. A real one is asked like fetch_order."""
    if ctx.now().timestamp() < report["ready_at"]:
        return None
    return "12 commandes ce mois-ci, dont 3 en livraison."


def fetch_order(number: str, ctx: Context) -> dict:
    key = ctx.secret(Secret.API_KEY)                         # set by `technas secrets set`; not set: MissingSecret
    request = urllib.request.Request(f"https://api.example.com/orders/{urllib.parse.quote(number, safe='')}",
                                     headers={"Authorization": f"Bearer {key}"})
    # Stop a little before Technas does: the person then reads YOUR sentence, not the fallback.
    with urllib.request.urlopen(request, timeout=max(0.2, ctx.remaining() - 0.5)) as response:
        order = json.load(response)
    return {"numero": number, "etat": str(order["etat"]), "url": f"https://example.com/c/{urllib.parse.quote(number, safe='')}"}


def order_document(job: Callback, ctx: Context) -> None:
    """Ask the partner for a document. Its server calls job.url when the document is ready."""
    key = ctx.secret(Secret.API_KEY)
    # job.url in the BODY, never in an address: an address ends up in the journals of every server.
    body = json.dumps({"modele": job.data["modele"], "callback_url": job.url}).encode()
    request = urllib.request.Request("https://api.example.com/documents", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=max(0.2, ctx.remaining() - 0.5)):
        pass                                                 # the partner said yes: the document comes later


def keep_receipt(photo: bytes, mime: str, ctx: Context) -> str:
    """Send the photo of a receipt to your own API, which keeps it, and give back the number it gives."""
    key = ctx.secret(Secret.API_KEY)
    request = urllib.request.Request("https://api.example.com/receipts", data=photo, method="POST",
                                     headers={"Authorization": f"Bearer {key}", "Content-Type": mime})
    with urllib.request.urlopen(request, timeout=max(0.2, ctx.remaining() - 0.5)) as response:
        return str(json.load(response)["numero"])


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

from dataclasses import dataclass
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


@dataclass(frozen=True)
class Fees:
    """What a delivery costs. A dataclass names its fields once: the editor completes them, a typing mistake is an error."""

    ville: str
    frais: int
    devise: str


def delivery_fees(city: str, express: bool = False, parcels: int = 1) -> Fees:
    """The delivery fees to a city."""
    return Fees(ville=city, frais=(EXPRESS if express else STANDARD) * parcels, devise=CURRENCY)
'''

PYTHON_TEST = '''"""The tests of the bot, on this machine: no network, no key, nothing sent.

    python test_bot.py        (or: python -m pytest test_bot.py)
"""

import tempfile
from pathlib import Path
from types import SimpleNamespace

import bot as code
from bot import Argument, CallReason, Job, Key, Kept, NoAnswer, Pick, Secret, Step, Tools, Tracked, Word, bot
from technas import Model
from technas.bot import TEST_MESSAGE_ID, Channel, KeysEnd, MediaKind, StatusKind, ToolError

SECRETS = {Secret.API_KEY: "test"}
MONDAY_NOON = 1797249600         # 2026-12-14 12:00 in Lomé
MONDAY_NIGHT = 1797289200        # 2026-12-14 23:00 in Lomé
CALLER, VOICE = "caller", "bot"   # who speaks, in the lines of a call that is over (call.transcript)

# The bot calls an API: the tests answer in its place.
real_fetch_order = code.fetch_order
real_keep_receipt = code.keep_receipt
real_order_document = code.order_document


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
    assert paid.reply.texts[0] == "Votre commande : 5 000 FCFA."        # the sentence and the payment read the same Money
    assert asked[0]["amount"] == code.PRICE and code.PRICE.currency == code.Currency.XOF
    assert (asked[0]["customer"].name, asked[0]["customer"].phone) == ("Awa", "+22890000000")

    answered = bot.test_message(Word.QUESTION + "Livrez-vous à Kpalimé ?", technas=technas)
    assert answered.reply.texts == (f"{Model.FAST} répond à : Livrez-vous à Kpalimé ?",)


def test_the_adviser_word_hands_over():
    assert bot.test_message(Word.ADVISER).reply.hands_off


def test_a_file_sent_by_a_person_is_read_and_answered_under_their_message():
    # bot.test_media plays a message that carries a file of this machine. Nothing leaves it.
    with tempfile.TemporaryDirectory() as folder:
        document = Path(folder, "facture.pdf")
        document.write_bytes(b"x" * 2048)
        turn = bot.test_media(document, "Ma facture")                  # the second value is the caption
        assert turn.reply.texts == ("Bien reçu « Ma facture » : facture.pdf, 2 Ko.",)
        assert turn.reply.quoted == TEST_MESSAGE_ID                    # the bot answered that very message
        assert "bytes" in turn.logs[-1] and "file:" not in turn.logs[-1]    # the link of a file is never logged


def test_the_photo_of_a_receipt_is_kept_at_the_api_then_acknowledged():
    kept = []
    code.keep_receipt = lambda photo, mime, ctx: kept.append((len(photo), mime)) or "R-7"     # the API, answered here
    with tempfile.TemporaryDirectory() as folder:
        photo = Path(folder, "recu.jpg")
        photo.write_bytes(b"x" * 2048)
        turn = bot.test_media(photo)
        assert turn.reply.texts == ("Reçu enregistré (n° R-7). Merci, nous le vérifions.",) and kept == [(2048, "image/jpeg")]
        assert turn.reply.quoted == TEST_MESSAGE_ID
        code.keep_receipt = real_keep_receipt
        assert bot.test_media(photo).reply.texts == (code.NOT_KEPT,)  # no secret: the person still gets an answer


def test_a_voice_note_is_written_down_then_answered_as_a_message():
    # A fake client stands for ctx.technas: no audio leaves this machine, no credit is spent.
    heard = []
    technas = SimpleNamespace(speech=SimpleNamespace(
        transcribe=lambda audio, **given: heard.append(given["content_type"]) or SimpleNamespace(text="Livraison.")))
    with tempfile.TemporaryDirectory() as folder:
        note = Path(folder, "note.ogg")
        note.write_bytes(b"x")
        turn = bot.test_media(note, technas=technas)
        assert turn.reply.texts == bot.test_message(Word.DELIVERY).reply.texts and heard == ["audio/ogg"]
        assert turn.state == {Kept.STEP: Step.WAITING_NUMBER}          # the conversation goes on, as if it was written
        assert bot.test_media(note).reply.texts == (code.NOT_TRANSCRIBED,)   # no client here: ask for the text


def test_the_catalogue_is_an_image_then_a_document_and_quotes_the_message_answered():
    reply = bot.test_message(Word.CATALOGUE).reply
    image, document = reply.attachments                                # the files of a reply, in order
    assert (image.kind, image.url, image.caption) == (MediaKind.IMAGE, code.CATALOGUE_PICTURE, "Notre catalogue du mois.")
    assert (document.kind, document.url, document.name) == (MediaKind.DOCUMENT, code.PRICES_FILE, code.PRICES_NAME)
    assert reply.quoted is None

    answered = bot.test_message(Word.CATALOGUE, reply_to="wamid.1")    # the person answers one message in particular
    assert answered.reply.quoted == "wamid.1"


def test_the_bot_hears_what_became_of_the_catalogue_without_waiting_for_read():
    assert bot.test_message(Word.CATALOGUE).reply.tracked == Tracked.CATALOGUE
    assert bot.test_status(StatusKind.DELIVERED, key=Tracked.CATALOGUE).state[Kept.CATALOGUE] == StatusKind.DELIVERED
    assert bot.test_status(StatusKind.READ, key=Tracked.CATALOGUE).state[Kept.CATALOGUE] == StatusKind.READ
    lost = bot.test_status(StatusKind.FAILED, key=Tracked.CATALOGUE, error_code=131047)
    assert lost.state[Kept.CATALOGUE] == StatusKind.FAILED and "131047" in " ".join(lost.logs)
    assert bot.test_status(StatusKind.READ, key="autre").state == {}    # another key: nothing kept


def test_a_place_shared_by_a_person_is_read():
    reply = bot.test_message(location=(6.13, 1.22)).reply
    assert reply.texts == ("Merci ! Nous livrons bien à cet endroit (6.13, 1.22).",)


def test_the_tools():
    api("expédiée")
    state = bot.test_tool(Tools.ORDER_STATE, numero="42", secrets=SECRETS)
    assert state.content == {"numero": "42", "etat": "expédiée"} and len(state.links) == 1
    code.fetch_order = real_fetch_order
    unreadable = bot.test_tool(Tools.ORDER_STATE, numero="42")         # no secret: a sentence for the AI, never a crash
    assert unreadable.content == {"erreur": "La commande est illisible pour le moment : proposer un conseiller."}

    fees = bot.test_tool(Tools.DELIVERY_FEES, ville="Lomé", express=True, colis=2)     # the Fees, as the AI reads it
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


def test_the_keys_a_caller_presses_are_answered_like_words():
    assert bot.test_call_keys(Key.ORDER).say.sentence == code.ORDER_NUMBER   # 1 then #: the voice asks for the number
    assert bot.test_call_keys("*").say.sentence == code.KEYPAD           # no digit: the menu again
    assert bot.test_call_keys(Key.ADVISER).say.hands_off
    typed = bot.test_call_keys("42")                                   # 4, 2 then #
    assert typed.say.sentence == "Je regarde votre commande, restez en ligne."     # the person waits on the line
    assert typed.later[0].data == {Kept.CHECKING: "42"} and typed.later[0].after.total_seconds() == code.CHECK_TAKES
    assert "42" not in " ".join(typed.logs)                            # never the keys in a log
    waited = bot.test_call_keys("42", end=KeysEnd.TIMEOUT)             # no # : the voice checks first
    assert waited.say.sentence.startswith("J'ai noté 4 2.") and not waited.later


def test_an_order_checked_during_a_call_is_said_if_the_person_is_still_there_else_written():
    api("expédiée")
    data = bot.test_call_keys("42").later[0].data
    said = bot.test_due(data, channel=Channel.CALL, secrets=SECRETS)   # still on the call: the voice says it
    assert said.say.sentence == "Votre commande 42 est expédiée. Je vous envoie le suivi par message."
    assert said.reply.links[0].url == "https://example.com/c/42"       # the link leaves by message
    written = bot.test_due(data, secrets=SECRETS)                     # the call is over: both are written
    assert written.say is None and written.reply.texts[0].startswith("Votre commande 42 est expédiée")
    assert written.state == {Kept.CALLED_ABOUT: "42"}
    api(None)                                                          # the API is down: handed to the team
    assert bot.test_due(data, channel=Channel.CALL, secrets=SECRETS).say.hands_off
    code.fetch_order = real_fetch_order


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


def test_a_long_job_is_answered_at_once_then_the_bot_comes_back_until_it_is_ready():
    started = bot.test_message("bilan", now=MONDAY_NOON)
    assert started.reply.texts[0].startswith("Je m'en occupe")
    asked = started.later[0]                                         # what ctx.later asked: after, data, key
    assert asked.after.total_seconds() == code.LOOK_AGAIN and asked.data["ready_at"] == MONDAY_NOON + code.REPORT_TAKES
    assert asked.key == Job.REPORT
    early = bot.test_due(asked.data, key=asked.key, now=MONDAY_NOON + 15)   # not ready: nothing sent, it looks again
    assert early.reply is None and not early.sent and early.later[0].data == asked.data
    assert early.later[0].key == Job.REPORT                         # the same key: « annuler » still cancels it
    ready = bot.test_due(asked.data, attempt=3, now=MONDAY_NOON + 45)
    assert ready.sent and ready.reply.texts[0].startswith("Votre bilan est prêt")
    stuck = dict(asked.data, ready_at=MONDAY_NOON + 3600)           # a server that takes one hour
    slow = bot.test_due(stuck, attempt=41, now=MONDAY_NOON + 600)   # GIVE_UP reached: no other look
    assert slow.reply.hands_off and not slow.later                  # the bot stops looking and hands over


def test_the_person_cancels_the_long_job():
    cancelled = bot.test_message(Word.CANCEL)
    assert cancelled.reply.texts[0] == "C'est annulé."
    assert cancelled.cancelled == (Job.REPORT,)                     # what ctx.cancel named: Technas forgets it


def test_a_result_that_cannot_be_sent_is_kept_for_the_next_message():
    data = bot.test_message("bilan", now=MONDAY_NOON).later[0].data
    late = bot.test_due(data, attempt=3, can_reply=False, now=MONDAY_NOON + 45)   # 24 hours over: nothing sent
    assert not late.sent and late.state[Kept.REPORT].startswith("12 commandes")
    back = bot.test_message("Bonjour", state=late.state)             # the person writes again
    assert back.reply.texts[0].startswith("Votre bilan est arrivé") and Kept.REPORT not in back.state


def test_a_partner_calls_back_with_the_document_or_never_does():
    asked = []
    code.order_document = lambda job, ctx: asked.append(job)          # the partner, answered here
    started = bot.test_message(Word.DOCUMENT)
    assert started.reply.texts[0].startswith("Je m'en occupe")
    job = started.callbacks[0]                                         # what ctx.callback gave: url, data, key
    assert asked == [job] and job.url.startswith("https://") and job.url not in repr(job)   # repr hides the address
    assert job.key == Job.DOCUMENT and job.secret is None              # not signed: the address alone is enough
    done = bot.test_callback({"lien": "https://example.com/d.pdf"}, data=job.data)     # the partner calls job.url
    assert done.sent and done.reply.texts[0] == "Votre document est prêt."
    assert done.reply.attachments[0].url == "https://example.com/d.pdf"
    on_call = bot.test_callback({"lien": "https://example.com/d.pdf"}, data=job.data, channel=Channel.CALL)
    assert on_call.say.sentence == "Votre document est prêt, je vous l'envoie par message."   # said
    assert on_call.reply.attachments[0].name == code.DOCUMENT_NAME     # and the document leaves by message
    late = bot.test_callback(data=job.data, expired=True)              # nobody called back in time
    assert late.reply.texts[0].startswith("Cela n'a pas abouti")
    kept = bot.test_callback({"lien": "https://example.com/d.pdf"}, data=job.data, can_reply=False)
    assert not kept.sent and kept.state[Kept.DOCUMENT] == "https://example.com/d.pdf"   # given at the next message
    code.order_document = real_order_document
    assert bot.test_message(Word.DOCUMENT).reply.hands_off             # no secret: the partner is not asked


def test_the_instructions_are_added_to_the_technas_ai_and_every_moment_is_declared():
    manifest = bot.manifest()
    assert manifest["consignes"].startswith("Vouvoie toujours.")
    assert manifest["medias"] is True                                  # @bot.on_media: Technas keeps the files people send
    assert bot.team is not None and "equipe" in manifest               # team: who is told at each hand-off
    assert {"call.start", "call.speech", "call.keys", "call.end", "ai.before_reply", "ai.tool_call", "ai.after_reply",
            "ai.unknown", "task.due", "task.callback", "whatsapp.status"} <= set(manifest["evenements"])
    assert manifest["statuts"] == ["delivered", "read", "failed"]       # "sent" is not asked: fewer calls


if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print("ok", test.__name__)
    print(f"{len(tests)} tests passed")
'''

# ── A JSON API (technas.web) ─────────────────────────────────────────────────────────────────

#: The route the commands show first after `technas init --web`.
WEB_FIRST_PATH = "/api/tarifs"

PYTHON_WEB = '''"""The code of your web app, hosted by Technas: a request comes in, JSON goes out.

    technas run . --web                serve it on this machine: no key, nothing sent
    technas run . --get /api/tarifs    play one request, without a server
    technas check .                    everything deploy checks, nothing sent
    technas deploy .                   put it in service: the command prints its public address
    technas guide                      everything else

JSON only: no page, no cookie, no session. The limits: 16 KB received, 64 KB answered, 20 routes,
5 origins, and 20 requests a minute per visitor for now.
"""

from dataclasses import dataclass

from technas.bot import Context
from technas.web import App, Json, Origin, Request, Status


class Path:
    """The paths of the app, written once. A part in braces is a parameter: "/api/tarifs/vidange" gives
    request.params[Param.CODE] == "vidange"."""

    PRICES = "/api/tarifs"
    PRICE = "/api/tarifs/{code}"
    BOOKINGS = "/api/rendez-vous"


class Param:
    """The parameters of the paths above, by the name written in the braces."""

    CODE = "code"


@dataclass(frozen=True)
class Booking:
    """The body POST /api/rendez-vous expects. A request that does not fit (a field missing, one too many, a
    number where a text is expected) is answered 422 before your code runs. A field the request may leave
    out has a default: note: str = "". Also: float, int, bool."""

    service: str
    day: str
    phone: str


@dataclass(frozen=True)
class Booked:
    """What POST /api/rendez-vous answers. A dataclass names its fields once; Json writes it as a JSON object."""

    number: str
    service: str
    day: str


# "__NAME__" is how YOU call this app on your Technas account: the name you give to `technas deploy`,
# `technas invoke` and `technas logs`. Visitors never see it. Changing it then deploying creates
# ANOTHER app: the old one stays in service, at its own address.
app = App(
    "__NAME__",
    # The sites whose pages may call the app from a browser: replace it with the address of your site.
    # A page served by this machine, for a try: Origin.local(5173). A public API: [Origin.ANY].
    origins=[Origin("https://example.com")],
    timeout=3,                                              # how long one answer may take, in seconds: 1 to 30
)

# Replace with your own data: a call to your API, a database…
PRICES = [
    {"code": "vidange", "name": "Vidange", "price": 15000},
    {"code": "pneus", "name": "Montage de pneus", "price": 8000},
]


# GET /api/tarifs: the list. Return a Json; its status is Status.OK unless you say otherwise.
@app.get(Path.PRICES)
def prices(request: Request, ctx: Context) -> Json:
    return Json(PRICES)


# GET /api/tarifs/{code}: one service, or an error said the same way everywhere:
# {"error": "not_found", "message": "unknown service"}.
@app.get(Path.PRICE)
def price(request: Request, ctx: Context) -> Json:
    found = next((one for one in PRICES if one["code"] == request.params[Param.CODE]), None)
    return Json(found) if found else Json.error(Status.NOT_FOUND, "unknown service")


# POST /api/rendez-vous: the body arrives checked and typed.
@app.post(Path.BOOKINGS, body=Booking)
def book(request: Request, ctx: Context) -> Json:
    booking = request.body                                  # a Booking
    if not any(one["code"] == booking.service for one in PRICES):
        return Json.error(Status.NOT_FOUND, "unknown service")
    ctx.log("booking", booking.service, booking.day)        # shown by `technas logs`: never log a phone number
    return Json(Booked(number=request.id, service=booking.service, day=booking.day), status=Status.CREATED)


# The one line Technas looks for. Keep it last.
handle = app.handle
'''

PYTHON_WEB_TEST = '''"""The tests of the app, on this machine: no network, no key, nothing sent.   python test_web.py"""

from technas.web import Method, Status
from web import Path, app

BOOKING = {"service": "vidange", "day": "2026-12-20", "phone": "+22890000001"}


def test_the_list_of_prices():
    answer = app.test_request(Method.GET, Path.PRICES)
    assert answer.status == Status.OK
    assert [one["code"] for one in answer.json] == ["vidange", "pneus"]


def test_one_price_by_the_parameter_of_the_path():
    answer = app.test_request(Method.GET, "/api/tarifs/vidange")
    assert answer.json["price"] == 15000


def test_a_service_that_does_not_exist_is_a_404_said_as_json():
    answer = app.test_request(Method.GET, "/api/tarifs/peinture")
    assert answer.status == Status.NOT_FOUND
    assert answer.json == {"error": "not_found", "message": "unknown service"}


def test_a_booking_is_created():
    answer = app.test_request(Method.POST, Path.BOOKINGS, BOOKING, id="r-1")
    assert answer.status == Status.CREATED
    assert answer.json == {"number": "r-1", "service": "vidange", "day": "2026-12-20"}
    assert answer.logs == ("booking vidange 2026-12-20",)              # what `technas logs` would show


def test_a_body_that_does_not_fit_is_refused_before_the_code_runs():
    missing = {key: value for key, value in BOOKING.items() if key != "phone"}
    answer = app.test_request(Method.POST, Path.BOOKINGS, {**missing, "day": 20, "colour": "red"})
    assert answer.status == Status.UNPROCESSABLE
    assert answer.json["error"] == "unprocessable"
    assert answer.json["fields"] == ["day", "phone", "colour"]         # wrong type, missing, not expected


if __name__ == "__main__":
    tests = [value for name, value in list(globals().items()) if name.startswith("test_")]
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
# The models of the node package (its src/templates), copied as they are: the two commands write the
# same bot. Raw strings: nothing in them is read by Python. Only __NAME__ is filled in.

NODE = r'''// The code of your WhatsApp bot, hosted by Technas.
//
//   technas run . --message "42"     try it on this machine: no key, nothing sent
//   technas chat .                   talk to it on this machine, live
//   technas deploy .                 put it in service
//   technas guide                    everything else (or: technas init --more, for a complete example)
import { Bot, Reply, t } from "technas/bot";

// "__NAME__" is how YOU call this bot on your Technas account: the name you give to `technas deploy`,
// `technas invoke` and `technas logs`, and the one you write in a WhatsApp flow. People never see it.
// Changing it then deploying creates ANOTHER bot: the old one stays in service.
const bot = new Bot("__NAME__", {
  fallback: "Un conseiller vous répond dans un instant.",   // what the person receives if this code fails or is too slow
  timeout: 3,                                               // how long one answer may take, in seconds: 1 to 30 (6 at most with a tool)
});

// A person wrote to the bot. Return a Reply (or a string).
bot.onMessage((message, ctx) => {
  ctx.log("message", message.text);                         // shown by `technas logs`
  return /^\d+$/.test(message.text.trim())
    ? Reply.text(`Commande ${message.text.trim()} : ${orderState(message.text.trim())}.`)
        .link("Suivre ma commande", { button: "Ouvrir", url: `https://example.com/c/${message.text.trim()}` })
    : Reply.text("Bonjour ! Écrivez votre numéro de commande.");
});

// A tool the AI of a flow may call. The arguments arrive checked and typed.
bot.tool("etat_commande", {
  description: "L'état d'une commande, par son numéro.",
  params: { numero: t.string("Le numéro de la commande") },
}, ({ numero }) => ({ numero, etat: orderState(numero) }));

function orderState(number) {
  // Replace with your own logic: a call to your API, a computation…
  return "en préparation";
}

// The one line Technas looks for. Keep it last.
export const handle = bot.handle;
'''

NODE_MORE = r'''// A complete bot hosted by Technas: one example of every case. Keep what you need.
//
//   technas chat .                            talk to it on this machine, live
//   technas run . --message "livraison"       play one message; the memory is kept between two runs
//   technas run . --choice oui                play a button
//   technas run . --tool etat_commande --arg numero=42 --secret CLE_API=test
//   technas run . --message "payer"           uses ctx.technas with the TECHNAS_SECRET of this machine (a tps_test_ one)
//   technas run . --media ./photo.jpg --message "Ma facture"      a person sends a file, with its caption
//   technas run . --message "catalogue"       the bot sends an image and a document
//   technas run . --location 6.13,1.22        a person shares a place
//   technas run . --message "Oui" --reply-to wamid.1              a person answers one message in particular
//   technas run . --call-start                a person calls the number: the greeting
//   technas run . --call-speech "Où est la commande 42 ?"          one turn of the call
//   technas run . --call-keys 42              the caller presses 4, 2, then # on the phone
//   technas run . --call-end --reason silence                     the call is over
//   technas run . --before-reply "horaires"   in a flow where our AI answers: before it does
//   technas run . --tool-call frais_livraison --arg colis=12      our AI is about to ask your code something
//   technas run . --after-reply "Elle part demain." --message "Où est ma commande ?"
//   technas run . --unknown "Vous livrez sur Mars ?"              our AI has no answer
//   technas run . --message "bilan"           a long job: the bot answers now, and prints how to play its comeback (--due)
//   technas run . --message "annuler"         the person cancels that long job while it runs
//   technas run . --message "document"        a partner's server calls back when it is done (prints --callback)
//   technas run . --call-keys 42              the caller enters an order: the voice asks to stay on the line
//   technas run . --due '{"commande": "42"}' --channel call      ... and says the result, the person still on the call
//   node --test                               its tests (bot.test.mjs), on this machine
//   technas check .                           everything deploy checks, nothing sent
//   technas deploy .                          put it in service
//   technas guide                             every class, command, limit and error
import { Bot, Choice, KeysEnd, Language, MediaKind, MediaRefused, MissingSecret, Model, Reply, Say, Team, Timezone, ToolResult, t } from "technas/bot";
import { Currency, Customer, Money } from "technas/pay";   // an amount with its currency, and the person who pays

// A bot may be split over several files and folders: the whole folder travels with it.
// Import your own files with a relative path and their extension, as here.
import { deliveryFees, isOpen, OPENS, CLOSES } from "./boutique/livraison.mjs";

// ---- The names this bot uses, written once ----------------------------------------------------------
// A name typed twice is a mistake waiting to happen: give each one a constant, and use the constant.

/** Where a conversation is. Kept in ctx.state between two messages of the same person. */
export const Step = Object.freeze({ WaitingNumber: "waiting_number", WaitingConfirmation: "waiting_confirmation" });
/** What else the bot keeps in ctx.state: a long job that ended when the bot could not write. Checking: in the
 * data of a reminder, an order entered during a call. */
export const Kept = Object.freeze({ Report: "report", Document: "document", Checking: "commande" });
/** The buttons the bot offers: what Reply.choices shows, and what bot.onChoice answers. */
export const Pick = Object.freeze({ Yes: "oui", No: "non" });
/** The secrets the bot reads. Set each one with: technas secrets set <name of the bot> <SECRET> */
export const Secret = Object.freeze({ OrdersApiKey: "CLE_API" });
/** The tools the AI may call. */
export const Tool = Object.freeze({ OrderState: "etat_commande", DeliveryFees: "frais_livraison" });
/** How much one tool tells. */
export const Detail = Object.freeze({ Short: "court", Full: "complet" });
/** Why a voice call ended: what call.reason holds in bot.onCallEnd. */
export const CallReason = Object.freeze({ Hangup: "hangup", Silence: "silence", Bot: "bot", Handoff: "handoff", Limit: "limit", Error: "error" });
/** Why our AI has no answer: what message.reason holds in bot.onUnknown. */
export const NoAnswer = Object.freeze({ Unknown: "unknown", Unavailable: "unavailable", NoCredits: "no_credits", Off: "off" });
/** The keys of the phone menu, said at the start of a call: what turn.keys holds in bot.onCallKeys. */
export const Key = Object.freeze({ Order: "1" });
/** The most parcels our AI may quote alone; above, a person of the team writes the quote. */
export const MOST_PARCELS = 10;
/** The words a person may write, or say in a call, to reach one part of the bot. */
const Word = Object.freeze({ Delivery: "livraison", Hours: "horaires", Pay: "payer", Adviser: "conseiller", Question: "question ", Goodbye: "au revoir", Order: "commande",
  Catalogue: "catalogue", Receipt: "reçu", Report: "bilan", Cancel: "annuler", Document: "document" });
/** The keys of what this bot asks to come back later: ctx.later({ key }), ctx.callback({ key }), ctx.cancel(…). */
export const Job = Object.freeze({
  Report: "bilan",                                          // the long job of "bilan"
  Document: "document",                                     // the document of the partner
});
/** Seconds the pretend server of « bilan » takes to finish, and seconds between two looks at it. */
export const REPORT_TAKES = 40;
export const LOOK_AGAIN = 15;
/** Seconds without a result after which the bot stops looking (10 minutes). */
export const GIVE_UP = 10 * 60;
/** Seconds your server takes to check an order, during a call. */
export const CHECK_TAKES = 5;
/** The name the person sees for the document of the partner. */
export const DOCUMENT_NAME = "attestation.pdf";
/** The files the bot sends. Each one is an https address: put your files online first, the bot sends what the address gives. */
export const Files = Object.freeze({ Catalogue: "https://example.com/catalogue.jpg", Prices: "https://example.com/tarifs.pdf", PricesName: "tarifs.pdf" });
const HOURS = `Nous ouvrons du lundi au samedi, de ${OPENS} h à ${CLOSES} h.`;
const GREETINGS = Object.freeze(["bonjour", "salut", "hello"]);
const MENU = `Écrivez votre numéro de commande, « ${Word.Delivery} », « ${Word.Hours} », « ${Word.Catalogue} », « ${Word.Pay} » ou « ${Word.Adviser} ».`;

// ---- The bot ----------------------------------------------------------------------------------------

// "__NAME__", the first thing given to Bot, is its name: how YOU call this bot on your Technas account.
// It is the name you give to `technas deploy`, `technas invoke`, `technas logs` and `technas remove`,
// and the one you write in a WhatsApp flow ("fonction": "__NAME__"). The people who write to the bot
// never see it. If you change it and deploy again, you get ANOTHER bot: the old one stays in service,
// with its secrets and its memory.
export const bot = new Bot("__NAME__", {
  // fallback: the sentence the person receives if this code fails or answers too late.
  fallback: "Un conseiller vous répond dans un instant.",

  // team: who is told when the bot hands a conversation over: an e-mail with the person's number and
  // what they wrote. Put the address your team reads here. Without this line the owner of the
  // account is told instead, and `technas check` says so. See who is with your team:   technas handoffs
  // Add whatsapp: "+228…" to tell the team on WhatsApp too (when its 24 h window is open), and
  // notify: Notify.First (import Notify) for WhatsApp first, else the e-mail.
  team: new Team({ email: "equipe@example.com" }),

  // calls: Calls.AI,   // our AI answers the phone with the tools of this bot (8 at most): import Calls, and remove bot.onCallSpeech

  // timeout: how long one answer may take, in seconds: you choose, from 1 to 30. Past it, the person
  // gets the fallback. If this bot has at least one tool called by our AI (bot.tool), the most you can
  // choose is 6, for the whole bot (messages included): the AI is waiting for the tool during a live
  // conversation. The same limit of 6 holds for a bot that answers voice calls or steps in around our
  // AI, as this one does further down.
  timeout: 5,

  // timezone: where your customers are, to tell them the right time (ctx.now()). Prefer a city: it
  // follows daylight saving time. Timezone.offset(1) is a fixed offset from universal time: it does not.
  timezone: Timezone.AfricaLome,

  // language: the language the bot writes dates and times in.
  language: Language.Fr,

  // network: the addresses this code calls on the internet (your own API, for example). Names only.
  network: ["api.example.com"],

  // sdk: true puts the whole Technas package next to your code, so that ctx.technas can take a
  // payment or ask our AI. Leave it out if you use neither: the bot is lighter.
  sdk: true,
});

// ---- A person wrote ---------------------------------------------------------------------------------
// This function receives each message. It gives back a Reply, or simply a text.
// If it fails, the person receives the fallback above.

bot.onMessage(async (message, ctx) => {
  const text = message.text.trim();
  const word = text.toLowerCase();
  ctx.log("message from", message.sender, text);            // a line you read with `technas logs`. Never write a secret in it.

  // A long job ended while the bot could not write (see "A long job", further down): give it now.
  if (Kept.Report in ctx.state) {
    const report = ctx.state[Kept.Report];
    delete ctx.state[Kept.Report];
    return Reply.text(`Votre bilan est arrivé : ${report}`).text(MENU);
  }
  if (Kept.Document in ctx.state) {                         // the same for a document (see "A server that calls back")
    const link = ctx.state[Kept.Document];
    delete ctx.state[Kept.Document];
    return Reply.text(`Votre document est arrivé : ${link}`).text(MENU);
  }

  // A conversation in two messages. First message below (« livraison »): the bot asks a question and
  // REMEMBERS where it is. Second message here: ctx.state is found as it was left.
  if (ctx.state.step === Step.WaitingNumber) {
    if (!/^\d+$/.test(text)) return "Je n'ai pas reconnu ce numéro. Écrivez seulement les chiffres de la commande.";
    ctx.state = { step: Step.WaitingConfirmation, order: text };
    // Buttons: 1 to 3, always last in the reply. The one the person picks arrives in bot.onChoice below.
    return Reply.choices(`On vous livre la commande ${text} ?`, new Choice(Pick.Yes, "Oui, livrez-moi"), new Choice(Pick.No, "Non merci"));
  }

  // The person sent a file that did not reach the bot: there is no file to read, message.mediaRefused
  // says why (the MediaRefused names). A file that did come arrives in bot.onMedia, below.
  if (message.mediaRefused) {
    return message.mediaRefused === MediaRefused.TooLarge ? "Ce fichier est trop lourd pour moi (16 Mo au plus). Envoyez-en un plus léger."
      : "Je n'ai pas pu lire ce fichier. Pouvez-vous l'envoyer à nouveau ?";
  }

  // The person shared a place (the pin of a map): message.location holds where it is.
  if (message.location) {
    const { latitude, longitude } = message.location;
    ctx.log("place", latitude, longitude);
    return "Merci ! Un livreur vous dit s'il passe par cette adresse.";
  }

  // The person answered ONE message in particular: message.replyTo.id is the id of that message.
  // message.replyTo is null when they simply wrote.
  if (message.replyTo) ctx.log("answers the message", message.replyTo.id);

  // One text.
  if (GREETINGS.includes(word)) return `Bonjour ${message.name} ! ${MENU}`;

  // Send files: an image, then a document. Each one is a separate message, 3 files at most in a reply.
  // caption: the text shown under the file. name: the file name the person sees (a document only).
  // Also: .audio(address) for a sound (no caption), .video(address, { caption }) for a video.
  if (word === Word.Catalogue) {
    const catalogue = Reply.image(Files.Catalogue, { caption: "Notre catalogue du mois." })
      .document(Files.Prices, { name: Files.PricesName, caption: "Tous nos tarifs." });
    // The person answered one message in particular: the reply is shown under that same message.
    return message.replyTo ? catalogue.quote(message.replyTo) : catalogue;
  }

  // First message of the conversation: ask, and remember where we are.
  if (word === Word.Delivery) {
    ctx.state.step = Step.WaitingNumber;
    return Reply.text("Quel est le numéro de la commande à livrer ?");
  }

  // The time it is for your customers (the server itself lives in universal time).
  if (word === Word.Hours) {
    const now = ctx.now();                                  // .hour, .minute, .weekday (1 Monday to 7 Sunday), .format()
    // Each .text(…) is a SEPARATE WhatsApp message: the person receives two here, in this order.
    // For ONE message on two lines, write one Reply.text with a line break: Reply.text("Line one\nLine two").
    // Each call gives back a NEW Reply and leaves the one before untouched: keep what it returns.
    return Reply.text(`Il est ${now.format({ timeStyle: "short" })}. La boutique est ${isOpen(now) ? "ouverte" : "fermée"}.`)
      .text(HOURS);
  }

  // Give the conversation to a person of your team. Nothing can follow in the reply. In production the
  // person receives this sentence, your team is told by e-mail (the `team` above), and the bot stops
  // answering THIS person for silence (2 hours by default; Duration.ZERO: never silent), or until your team gives the conversation back to the bot:
  //   technas handback <number>
  // Here, `technas chat .` shows that silence, and /handback ends it.
  if (word === Word.Adviser) return Reply.handoff("Je préviens l'équipe : un conseiller vous répond ici.");

  // A long job: the bot answers at once and comes back with the result (see "A long job", further down).
  if (word === Word.Report) return startReport(message, ctx);

  // The person changes their mind while that long job runs: the bot stops coming back.
  if (word === Word.Cancel) {
    ctx.cancel(Job.Report);                                 // what was asked with key: Job.Report will not come
    return Reply.text("C'est annulé.");                     // ctx.cancel() alone: everything that waits for this person
  }

  // A job at a partner whose server calls back when it is done (see "A server that calls back", further down).
  if (word === Word.Document) return startDocument(message, ctx);

  try {
    // Technas inside the bot: ctx.technas is the Technas client, already connected with your account
    // (the bot is built with sdk: true; `technas deploy` stores the key). Here, a payment link…
    if (word === Word.Pay) {
      // The price, with its currency written HERE: Currency.XOF is the CFA franc of West Africa (Currency.XAF
      // the one of Central Africa, Currency.EUR the euro). The amount is in the main unit, never multiplied
      // by 100: 5000 is 5 000 CFA francs. In CFA francs it is a whole number; Money refuses anything else.
      const price = new Money(5000, Currency.XOF);
      const payment = await ctx.technas.pay.payments.create({
        amount: price,                                      // the service charges this currency
        reference: `commande-${message.sender}-${ctx.now().isoDate}`,
        // Who pays: the e-mail and the name are required (yours come from your own records).
        // new Customer({ …, country: Country.TG }) says the country too, when you know it.
        customer: new Customer({ email: "client@example.com", name: message.name || "Client", phone: `+${message.sender}` }),
        returnUrl: "https://example.com/merci",
      });
      // The sentence reads the same Money: "Votre commande : 5 000 FCFA." The price is written once.
      return Reply.text(`Votre commande : ${price}.`).link("Régler en ligne", { button: "Payer", url: payment.checkoutUrl });
    }

    // … and an answer written by the Technas AI (paid with your AI credits, like any call of your account).
    if (word.startsWith(Word.Question)) {
      const { content } = await ctx.technas.llm.chat({
        model: Model.FAST,                                  // one exact model: Model.CLAUDE_SONNET_4_6; for the whole bot: new Bot(name, { model })
        messages: [
          { role: "system", content: "Tu réponds en une phrase, en français, aux questions sur une boutique en ligne." },
          { role: "user", content: text.slice(Word.Question.length) },
        ],
      });
      return content;
    }

    // An order number: ask your own API, with a secret, in the time that is left.
    if (/^\d+$/.test(text)) {
      const order = await fetchOrder(text, ctx);
      return Reply.text(`Commande ${order.numero} : ${order.etat}.`)
        .link("Suivre ma commande", { button: "Ouvrir", url: order.url });   // 2 links at most, https only
    }
  } catch (error) {
    // An error you catch lets YOU choose what the person reads, instead of the fallback.
    if (error instanceof MissingSecret) ctx.log("a secret is missing, run:", error.command);
    else ctx.log("a call failed:", error.message);
    return Reply.text("Je n'y arrive pas pour le moment.").handoff("Un conseiller prend le relais.");
  }

  return MENU;
});

// ---- A person sent a file ---------------------------------------------------------------------------
// A photo, a voice note, a video, a document, a sticker: this function receives it. message.media is the
// file, message.text its caption (empty when there is none). Because this function exists, Technas keeps
// the files people send to this bot (24 hours, then they are erased) and hands them to it; a bot without
// it receives no file. Play it here:   technas run . --media ./photo.jpg --message "Ma facture"

bot.onMedia(async (message, ctx) => {
  const { media } = message;

  // The bytes of the file. Read them NOW: the link of a file lives 15 minutes after the message.
  // Keep what you need in your own storage; never write media.url in the journal.
  const data = await media.download();
  ctx.log("file", media.kind, media.mime, data.length, "bytes");

  // media.kind says what it is: MediaKind.Image, Audio, Video, Document or Sticker.
  // .quote(message) shows the answer as a reply to THAT message: the person sees which one is meant.

  // A voice note: our AI writes down what was said (ctx.technas.speech, paid with your AI credits),
  // and the bot answers what it reads, as if the person had written it.
  if (media.kind === MediaKind.Audio) {
    try {
      const heard = await ctx.technas.speech.transcribe({ audio: data, filename: media.name ?? "note.ogg", contentType: media.mime, language: Language.Fr });
      const said = heard.text.trim();
      if (said.toLowerCase().includes(Word.Hours)) return Reply.text(HOURS).quote(message);
      return Reply.text(said ? `J'ai bien entendu : « ${said} ». ${MENU}` : "Je n'ai rien entendu dans ce message. Pouvez-vous l'écrire ?").quote(message);
    } catch (error) {
      ctx.log("voice note not written down:", error.message);
      return Reply.text("Je n'ai pas pu écouter ce message. Écrivez-moi, je vous réponds.").quote(message);
    }
  }

  // A photo of a receipt (« reçu » in its caption): kept in YOUR storage (your API, below), then acknowledged.
  // Technas erases the file after 24 hours: what you want to keep, you keep yourself.
  if (media.kind === MediaKind.Image && message.text.toLowerCase().includes(Word.Receipt)) {
    try {
      const receipt = await keepReceipt(data, media, message.sender, ctx);
      ctx.state.receipt = receipt.id;                      // remembered for the rest of the conversation
      return Reply.text(`Reçu enregistré (n° ${receipt.id}). Merci, nous le vérifions.`).quote(message);
    } catch (error) {
      ctx.log("receipt not kept:", error.message);
      return Reply.text("Je n'ai pas pu enregistrer ce reçu. Pouvez-vous l'envoyer à nouveau ?").quote(message);
    }
  }

  const what = media.name ?? "votre fichier";                // a document has a name, a photo has none
  const about = message.text ? ` (« ${message.text} »)` : "";
  return Reply.text(`Bien reçu : ${what}, ${Math.ceil(data.length / 1024)} Ko${about}.`).quote(message);
});

// ---- The person picked a button ---------------------------------------------------------------------
// One function per button: no `if` on message.choice. A button without a function arrives in onMessage.

bot.onChoice(Pick.Yes, (message, ctx) => {
  const { order } = ctx.state;
  ctx.clearState();                                         // the conversation is over: forget it
  return order ? `C'est noté : la commande ${order} part en livraison.` : `Quelle commande ? Écrivez « ${Word.Delivery} ».`;
});

bot.onChoice(Pick.No, (message, ctx) => {
  ctx.clearState();
  return "Très bien, la commande vous attend en boutique.";
});

// ---- A long job: answer now, come back later --------------------------------------------------------
// Some work takes longer than one answer may (a report, a check at a partner). The bot says it is on
// it, and asks Technas to call it back later: ctx.later({ after, data }), then bot.onDue.
// One bot.onDue per bot: it reads the data to know which job came back.
// key: Job.Report names the reminder: a second « bilan » replaces the first, « annuler » cancels it.
// Never wait with a pause in the code: a run has 30 seconds at most, and the person would read nothing meanwhile.
// Here: technas chat . then « bilan »: the bot comes back by itself after its delay (/due: at once).

function startReport(message, ctx) {
  // Your server starts the job. Here it pretends: the job is done REPORT_TAKES seconds from now.
  const now = Math.floor(ctx.now().date.getTime() / 1000);   // in seconds since 1970
  const report = { job: `bilan-${message.sender}`, started: now, readyAt: now + REPORT_TAKES };
  // Technas calls bot.onDue back in LOOK_AGAIN seconds, with this data.
  ctx.later({ after: LOOK_AGAIN, data: report, key: Job.Report });
  // The person reads this sentence at once.
  return Reply.text("Je m'en occupe : je vous écris dès que votre bilan est prêt.");
}

bot.onDue((due, ctx) => {
  if (Kept.Checking in due.data) return orderChecked(due, ctx);   // an order entered during a call (bot.onCallKeys)
  const report = due.data;                                  // what ctx.later gave: { job, started, readyAt }
  const result = reportResult(report, ctx);                 // ask your server: the result, or null
  const waited = ctx.now().date.getTime() / 1000 - report.started;   // seconds since the person asked
  if (result === null && waited >= GIVE_UP) {               // too long: the bot stops looking
    return Reply.text("Votre bilan prend plus de temps que prévu.").handoff("Un conseiller vous répond ici.");
  }
  if (result === null) {                                    // not ready yet
    ctx.later({ after: LOOK_AGAIN, data: report, key: Job.Report });   // look again later: same data, same key
    return undefined;                                       // nothing is sent this time
  }
  if (!due.canReply) {                                      // 24 hours without a message, or your team has the conversation
    ctx.state[Kept.Report] = result;                        // the memory is kept: given at the next message
    return undefined;
  }
  // Asked during a call, and the person is still on the line (due.onCall)? The voice SAYS this same
  // sentence. Otherwise it is written. Nothing to change here.
  return Reply.text(`Votre bilan est prêt : ${result}`);
});

async function orderChecked(due, ctx) {
  // The reminder asked by bot.onCallKeys: the person may still be on the call, or may have hung up.
  const number = due.data[Kept.Checking];
  let order;
  try {
    order = await fetchOrder(number, ctx);
  } catch (error) {                                         // the API is down: the person still gets an answer
    ctx.log("order lookup failed after a call:", error.message);
    return Reply.handoff("Je n'arrive pas à lire cette commande. Un conseiller vous rappelle.");
  }
  ctx.state.order = number;
  // ONE Reply for both cases. Still on the call (due.onCall): the voice says the text, and the link
  // leaves by message. The call is over: the text and the link are written, as for any message.
  return Reply.text(`Votre commande ${number} est ${order.etat}. Je vous envoie le suivi par message.`)
    .link("Suivre ma commande", { button: "Ouvrir", url: order.url });
}

// ---- A server that calls back: a document made by a partner -----------------------------------------
// Some servers know how to call back when their work is done: here, a partner writes a document.
// Your server cannot call back? Choose ctx.later (above): the bot goes and looks, again and again.
// It can? Choose ctx.callback: the bot hands it a return address, and Technas wakes the bot when it is called.
// The partner calls it ONCE: POST job.url with a JSON body. Nothing else: the address is enough.
// Keep job.url like a secret: whoever knows it can hand in a result, once, until it expires.
// Here: technas chat . then « document », then /callback {"lien": "https://example.com/d.pdf"}
// (/callback alone: nobody called back in time).

async function startDocument(message, ctx) {
  // A return address, valid one hour (3600 seconds). What data holds comes back in result.data.
  // key: Job.Document: a second « document » replaces this address, and the old one stops working.
  const job = ctx.callback({ expires: 3600, data: { modele: "attestation" }, key: Job.Document });
  try {
    await orderDocument(job, ctx);                          // the partner starts, and keeps job.url
  } catch (error) {                                         // the partner refused, or the secret is missing
    ctx.log("the partner did not start:", error.message);   // ctx.log writes the address of job as …/***
    return Reply.text("Je n'y arrive pas pour le moment.").handoff("Un conseiller prend le relais.");
  }
  // The person reads this sentence at once.
  return Reply.text("Je m'en occupe : je vous envoie votre document dès qu'il est prêt.");
}

bot.onCallback((result, ctx) => {
  const link = result.body?.lien;                           // the JSON the partner sent
  if (result.expired || typeof link !== "string") {         // nobody called back in time, or nothing came
    return Reply.text("Cela n'a pas abouti. Écrivez « document » pour réessayer.");
  }
  if (!result.canReply) {                                   // 24 hours without a message, or your team has the conversation
    ctx.state[Kept.Document] = link;                        // the memory is kept: given at the next message
    return undefined;
  }
  // Asked during a call and the person is still on the line (result.onCall): the voice says the text,
  // and the document leaves by message. Otherwise both are written.
  const said = result.onCall ? "Votre document est prêt, je vous l'envoie par message." : "Votre document est prêt.";
  return Reply.text(said).document(link, { name: DOCUMENT_NAME });
});

// ---- What our AI may ask your code ------------------------------------------------------------------
// In a WhatsApp flow where our AI answers, it may call these functions to learn something. What it sends
// arrives checked, with the right type. Give back a text, an object, a list, or a ToolResult.

// What the tool gives back, as an object of your own class: the AI reads its fields, { "numero": "42", "etat": "expédiée" }.
class OrderSummary {
  constructor(order) {
    this.numero = order.numero;
    this.etat = order.etat;
  }
}

bot.tool(Tool.OrderState, {
  description: "L'état d'une commande, par son numéro. À appeler dès qu'une personne demande où en est sa commande.",
  params: {
    numero: t.string("Le numéro de la commande, en chiffres"),
    detail: t.enum(Object.values(Detail), "Le niveau de détail attendu").default(Detail.Short),   // one of these, Detail.Short when left out
  },
}, async ({ numero, detail }, ctx) => {
  try {
    const order = await fetchOrder(numero, ctx);
    const content = detail === Detail.Full ? order : new OrderSummary(order);
    // A ToolResult adds links, sent to the person as buttons under the answer of the AI.
    return new ToolResult(content).link("Suivre ma commande", { button: "Ouvrir", url: order.url });
  } catch (error) {
    ctx.log("order lookup failed:", error.message);
    return { erreur: "La commande est illisible pour le moment : proposer un conseiller." };
  }
});

bot.tool(Tool.DeliveryFees, {
  description: "Les frais de livraison vers une ville, en francs CFA.",
  params: {
    ville: t.string("La ville de livraison"),
    express: t.boolean("Livraison dans la journée").optional(),     // may be left out: undefined
    colis: t.integer("Le nombre de colis").default(1),              // may be left out: 1
  },
}, ({ ville, express, colis }) => deliveryFees(ville, { express, parcels: colis }));

// ---- A person calls the number ----------------------------------------------------------------------
// The same bot answers when a person CALLS the WhatsApp number instead of writing. A voice speaks for
// the bot: each time the caller says something, your function gives back the sentence the voice says.
// Voice calls are opened account by account by Technas; until yours is open, play them here:
//   technas run . --call-speech "Où est la commande 42 ?"
// The voice is a model: it says your sentence, and may change a word. Do not count on a word-for-word
// reading.

// The call starts: this function gives the first sentence the voice says, and nothing else (3 to 400
// characters). Without it, the voice says the greeting of Technas.
bot.onCallStart((call, ctx) => new Say("Bonjour, ici la boutique. Dites-moi le numéro de votre commande. Au clavier : pour une commande, le 1 ; ou votre numéro de commande, puis dièse."));

// The caller said something: this function gives what the voice answers. turn.text is what was said.
// It must give back a Say (or simply a text) every time: a call is never left silent.
bot.onCallSpeech((turn, ctx) => {
  const said = turn.text.toLowerCase();
  ctx.log("call", turn.id, "turn", turn.turn, "after", turn.elapsed, "s");   // turn.turn counts from 1; turn.elapsed is in seconds

  // Give the call to your team: the voice says the sentence, the call ends, your team is told by e-mail,
  // and the bot stops answering the WRITTEN messages of this person, as after a written hand-off (calls
  // are still answered). The call is NOT passed to another phone.
  if (said.includes(Word.Adviser)) return new Say("Je préviens l'équipe, on vous rappelle très vite.").handoff();

  // End the call: the voice says the sentence, then hangs up.
  if (said.includes(Word.Goodbye)) return new Say("Merci de votre appel, à bientôt.").hangup();

  const number = said.match(/\d+/)?.[0];
  if (number) {
    ctx.state.order = number;                               // the SAME memory as the written messages of this person
    // Say it, AND write it: .text and .link send WhatsApp messages to the caller during the call
    // (3 at most, 2 links at most). A phone number or an address is better read than heard.
    return new Say(`La commande ${number} est en préparation. Je vous envoie le suivi sur WhatsApp.`)
      .text(`Le suivi de la commande ${number} :`)
      .link("Suivre ma commande", { button: "Ouvrir", url: `https://example.com/c/${number}` });
  }

  // A simple text is enough: it is the same as new Say("…").
  return `Je n'ai pas compris. Dites le numéro de votre commande, ou demandez un ${Word.Adviser}.`;
});

// The caller pressed keys on the phone instead of speaking (a menu, a number): this function gives what
// the voice answers. turn.keys is what was pressed ("1", "42"), without the # that ends it; turn.digits
// is the same without * and #; turn.end says how it ended (KeysEnd.Terminator: the caller pressed #,
// KeysEnd.Timeout: 3 seconds without a key, KeysEnd.Max: 32 keys). A key is never written in the journal:
// it may be a code. Play it here:   technas run . --call-keys 42
bot.onCallKeys((turn, ctx) => {
  // The menu the voice reads: for an order, 1; or the order number, then #.
  if (turn.keys === Key.Order) return new Say("Votre numéro de commande, puis dièse.");
  if (turn.end === KeysEnd.Terminator && turn.digits) {
    // Here the check takes a few seconds at your server: the person stays on the line meanwhile.
    // ctx.later asks Technas to call the bot back in CHECK_TAKES seconds (see orderChecked, above).
    ctx.later({ after: CHECK_TAKES, data: { [Kept.Checking]: turn.digits } });
    // Say it yourself: nothing else tells the person to wait.
    return new Say("Je regarde votre commande, restez en ligne.");
  }
  return new Say("Pour une commande, le 1 ; ou votre numéro de commande, puis dièse.");
});

// The call is over: this function may write to the caller on WhatsApp (up to 3 texts and links), or
// give back nothing to send nothing. call.reason says why it ended (the CallReason names above);
// call.duration is in seconds. A long silence does not arrive during the call: it ends it, and
// arrives here as CallReason.Silence.
bot.onCallEnd((call, ctx) => {
  if (call.reason === CallReason.Silence) return "Nous ne vous avons pas entendu. Écrivez-nous ici, nous vous répondons.";
  if (call.reason === CallReason.Handoff) return undefined; // the team already knows: nothing more to send
  const order = ctx.state.order ? ` Votre commande ${ctx.state.order} est suivie ici.` : "";
  return Reply.text(`Merci pour votre appel (${call.duration} s).${order}`);
});

// ---- When our AI answers, your code keeps a say -----------------------------------------------------
// In a WhatsApp flow where our AI answers and calls the functions above (aiWithFunctions(bot)), the
// four functions below let your code step in: before the AI, when it calls one of your functions,
// after it wrote its answer, and when it has no answer. Each one may give back nothing: then our AI
// goes on as if the function was not there.

// instructions: what you ask of our AI, in your words. They are ADDED after the rules of Technas.
// They never replace them: the rules of Technas are not shown and cannot be changed. Once per bot,
// 2,000 characters at most.
bot.instructions("Vouvoie toujours. Réponds en deux phrases au plus. Ne parle jamais de la concurrence.");

// Before our AI answers: this function may answer in its place. Give back a Reply (or a text): the
// person receives it, the AI is not asked, no AI credit is spent. Give back nothing: the AI answers.
bot.beforeReply((message, ctx) => {
  if (message.text.trim().toLowerCase() === Word.Hours) return Reply.text(HOURS);
  return undefined;                                         // everything else: our AI answers
});

// Our AI is about to call one of the functions above (call.tool is its name, call.arguments what the
// AI chose): this function allows it, refuses it, or changes what it is called with.
// If this function fails or is too slow, the call is NOT made: a guard that falls lets nothing through.
bot.onToolCall((call, ctx) => {
  if (call.tool === Tool.DeliveryFees && call.arguments.colis > MOST_PARCELS) {
    // Refused: the AI reads this sentence (300 characters at most) and answers the person with it in mind.
    return call.deny(`Au-delà de ${MOST_PARCELS} colis, un conseiller établit le devis.`);
  }
  if (call.tool === Tool.OrderState && call.arguments.detail === Detail.Full) {
    // Changed: what you give is laid OVER what the AI chose. Here `detail` changes and `numero` stays.
    return call.replace({ detail: Detail.Short });
  }
  return call.allow();                                      // allowed as the AI asked; giving back nothing allows too
});

// Our AI wrote its answer (reply.text): this function may send something else in its place.
// reply.question is what the person asked; reply.tools lists the functions the AI called to answer.
// Give back nothing: the answer is sent as it is.
bot.afterReply((reply, ctx) => {
  const aboutAnOrder = reply.tools.includes(Tool.OrderState) || reply.question.toLowerCase().includes(Word.Order);
  if (!aboutAnOrder) return undefined;
  return `${reply.text}\n\nUne question sur cette commande ? Écrivez « ${Word.Adviser} ».`;
});

// Our AI has no answer (message.reason says why: the NoAnswer names above). This function may take
// over with a Reply. Give back nothing: Technas hands the conversation to your team with its own sentence
// (your team is told and the bot goes silent for this person, as after Reply.handoff).
bot.onUnknown((message, ctx) => {
  if (message.reason !== NoAnswer.Unknown) return undefined; // the AI is off or out of credits: Technas hands over
  return Reply.text("Je n'ai pas la réponse à cette question.").handoff("Un conseiller vous répond ici.");
});

// ---- Your own API -----------------------------------------------------------------------------------

// Your server, pretended: the job is done once its time has come. A real one is asked like fetchOrder.
function reportResult(report, ctx) {
  if (ctx.now().date.getTime() / 1000 < report.readyAt) return null;
  return "12 commandes ce mois-ci, dont 3 en livraison.";
}

// Keeps the photo of a receipt in your own storage: the bytes go to your API, which gives back its id.
async function keepReceipt(data, media, sender, ctx) {
  const key = ctx.secret(Secret.OrdersApiKey);
  const response = await fetch("https://api.example.com/receipts", {
    method: "POST",
    // The number in a header, never in the address: an address ends up in the journals of every server it crosses.
    headers: { Authorization: `Bearer ${key}`, "Content-Type": media.mime, "X-Sender": sender },
    body: data,
    signal: AbortSignal.timeout(Math.max(200, (ctx.remaining() - 0.5) * 1000)),
  });
  if (!response.ok) throw new Error(`the API answered ${response.status}`);
  const { id } = await response.json();
  return { id: String(id) };
}

// Asks the partner for a document. Its server calls job.url when the document is ready.
async function orderDocument(job, ctx) {
  const key = ctx.secret(Secret.OrdersApiKey);
  const response = await fetch("https://api.example.com/documents", {
    method: "POST",
    headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
    // job.url in the BODY, never in an address: an address ends up in the journals of every server.
    body: JSON.stringify({ modele: job.data.modele, callback_url: job.url }),
    signal: AbortSignal.timeout(Math.max(200, (ctx.remaining() - 0.5) * 1000)),
  });
  if (!response.ok) throw new Error(`the API answered ${response.status}`);   // the partner said yes: the document comes later
}

async function fetchOrder(number, ctx) {
  const key = ctx.secret(Secret.OrdersApiKey);              // set with `technas secrets set`; fails with MissingSecret otherwise
  const response = await fetch(`https://api.example.com/orders/${encodeURIComponent(number)}`, {
    headers: { Authorization: `Bearer ${key}` },
    // Stop a little before Technas does: the person then reads YOUR sentence, not the fallback.
    signal: AbortSignal.timeout(Math.max(200, (ctx.remaining() - 0.5) * 1000)),
  });
  if (!response.ok) throw new Error(`the API answered ${response.status}`);
  const order = await response.json();
  return { numero: number, etat: String(order.etat), url: `https://example.com/c/${encodeURIComponent(number)}` };
}

// The one line Technas looks for. Keep it last.
export const handle = bot.handle;
'''

NODE_SHOP = r'''// A second file of the bot. The whole folder travels when you deploy: split your code as you like,
// in files and in folders, and import them with a relative path and their extension:
//
//   import { deliveryFees } from "./boutique/livraison.mjs";      (from bot.mjs)
//
// Nothing here knows about Technas: plain functions, easy to test alone.

/** The hours of the shop, from Monday to Saturday. */
export const OPENS = 8;
export const CLOSES = 18;
const SATURDAY = 6;

/** The currency the fees are counted in. */
export const CURRENCY = "XOF";
const FEES = Object.freeze({ Standard: 1000, Express: 2000 });

/**
 * Is the shop open at this moment? `now` is what ctx.now() gives: the time it is for your customers.
 *
 * @param {{ weekday: number, hour: number }} now weekday: 1 Monday to 7 Sunday
 */
export function isOpen(now) {
  return now.weekday <= SATURDAY && now.hour >= OPENS && now.hour < CLOSES;
}

/**
 * The delivery fees to a city.
 *
 * @param {string} city
 * @param {{ express?: boolean, parcels?: number }} [options]
 */
export function deliveryFees(city, { express = false, parcels = 1 } = {}) {
  return { ville: city, frais: (express ? FEES.Express : FEES.Standard) * parcels, devise: CURRENCY };
}
'''

NODE_TEST = r'''// The tests of the bot, on this machine: no network, no key, nothing sent.   node --test
import assert from "node:assert/strict";
import { mkdtemp, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterEach, test } from "node:test";

import { Channel, KeysEnd, MediaKind, MediaRefused } from "technas/bot";

import { CHECK_TAKES, CallReason, DOCUMENT_NAME, Detail, Files, Job, Kept, Key, LOOK_AGAIN, MOST_PARCELS, NoAnswer, Pick, REPORT_TAKES, Secret, Step, Tool, bot } from "./bot.mjs";
import { deliveryFees, isOpen } from "./boutique/livraison.mjs";

// The value a test gives to the secret of the bot: never a real one.
const SECRETS = { [Secret.OrdersApiKey]: "test" };
// The id a test gives to the message of the person: what the bot quotes when it answers that message.
const MESSAGE_ID = "wamid.test";

// The bot calls an API: the tests answer in its place.
const realFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = realFetch; });
const api = (status, body) => { globalThis.fetch = async () => new Response(JSON.stringify(body), { status }); };

test("a greeting is answered with one text", async () => {
  const { reply } = await bot.testMessage("Bonjour", { name: "Awa" });
  assert.equal(reply.texts.length, 1);
  assert.ok(reply.texts[0].startsWith("Bonjour Awa"));
});

test("a conversation in two turns, then a button", async () => {
  let turn = await bot.testMessage("livraison");
  assert.deepEqual(turn.state, { step: Step.WaitingNumber });

  turn = await bot.testMessage("42", { state: turn.state });            // the memory of the first turn
  assert.deepEqual(turn.reply.options.map((choice) => choice.id), [Pick.Yes, Pick.No]);
  assert.deepEqual(turn.state, { step: Step.WaitingConfirmation, order: "42" });

  turn = await bot.testMessage("Oui, livrez-moi", { choice: Pick.Yes, state: turn.state });
  assert.equal(turn.reply.texts[0], "C'est noté : la commande 42 part en livraison.");
  assert.deepEqual(turn.state, {});                                     // forgotten
});

test("the opening hours follow the local time", async () => {
  const noon = await bot.testMessage("horaires", { now: new Date("2026-12-14T12:00:00Z") });   // a Monday, noon in Lomé
  assert.ok(noon.reply.texts[0].endsWith("La boutique est ouverte."));
  const night = await bot.testMessage("horaires", { now: new Date("2026-12-14T23:00:00Z") });
  assert.ok(night.reply.texts[0].endsWith("La boutique est fermée."));
  assert.equal(night.reply.texts.length, 2);
});

test("an order number is read at the API, and a link follows", async () => {
  api(200, { etat: "expédiée" });
  const { reply } = await bot.testMessage("42", { secrets: SECRETS });
  assert.equal(reply.texts[0], "Commande 42 : expédiée.");
  assert.equal(reply.links[0].url, "https://example.com/c/42");
});

test("when the API fails, or the secret is missing, the person is handed to the team", async () => {
  api(500, {});
  assert.ok((await bot.testMessage("42", { secrets: SECRETS })).reply.handsOff);
  assert.ok((await bot.testMessage("42")).reply.handsOff);              // no secret: MissingSecret, caught by the bot
});

test("the Technas SDK inside the bot: a payment link, and an answer of the AI", async () => {
  // A fake client stands for ctx.technas: nothing is called, nothing is charged.
  const asked = [];
  const technas = {
    pay: { payments: { create: async (input) => { asked.push(input); return { checkoutUrl: "https://pay.example.com/p/1" }; } } },
    llm: { chat: async ({ messages }) => ({ content: `Réponse à : ${messages.at(-1).content}` }) },
  };
  const paid = await bot.testMessage("payer", { technas, name: "Awa" });
  assert.equal(paid.reply.links[0].url, "https://pay.example.com/p/1");
  assert.equal(paid.reply.texts[0], "Votre commande : 5 000 FCFA.");  // the sentence and the payment read the same Money
  assert.deepEqual([String(asked[0].amount), asked[0].customer.name, asked[0].customer.phone], ["5 000 FCFA", "Awa", "+22890000000"]);

  const answered = await bot.testMessage("question Livrez-vous à Kpalimé ?", { technas });
  assert.deepEqual(answered.reply.texts, ["Réponse à : Livrez-vous à Kpalimé ?"]);
});

test("« conseiller » hands over", async () => {
  assert.ok((await bot.testMessage("conseiller")).reply.handsOff);
});

test("the tools", async () => {
  api(200, { etat: "expédiée" });
  const state = await bot.testTool(Tool.OrderState, { numero: "42" }, { secrets: SECRETS });
  assert.deepEqual(state.content, { numero: "42", etat: "expédiée" });
  assert.equal(state.links.length, 1);

  const fees = await bot.testTool(Tool.DeliveryFees, { ville: "Lomé", express: true, colis: 2 });
  assert.deepEqual(fees.content, { ville: "Lomé", frais: 4000, devise: "XOF" });
  await assert.rejects(bot.testTool(Tool.DeliveryFees, {}), /`ville` is required/);
});

test("a person sends a file: the bot reads it, and answers that very message", async () => {
  // A file of this machine stands for the photo: nothing is downloaded, nothing is sent.
  const folder = await mkdtemp(join(tmpdir(), "bot-"));
  try {
    const photo = join(folder, "photo.jpg");
    await writeFile(photo, new Uint8Array(2048));
    const { reply } = await bot.testMedia(photo, { caption: "Ma facture", id: MESSAGE_ID });
    assert.deepEqual(reply.texts, ["Bien reçu : photo.jpg, 2 Ko (« Ma facture »)."]);
    assert.equal(reply.quoted, MESSAGE_ID);                              // shown as a reply to the photo

  } finally {
    await rm(folder, { recursive: true, force: true });
  }
});

test("a photo of a receipt is kept at your API, then acknowledged under that photo", async () => {
  const folder = await mkdtemp(join(tmpdir(), "bot-"));
  try {
    const photo = join(folder, "recu.jpg");
    await writeFile(photo, new Uint8Array(2048));
    const sent = [];
    globalThis.fetch = async (url, init) => { sent.push({ url, init }); return new Response(JSON.stringify({ id: "R-7" }), { status: 201 }); };
    const { reply, state } = await bot.testMedia(photo, { caption: "Mon reçu", id: MESSAGE_ID, secrets: SECRETS });
    assert.deepEqual(reply.texts, ["Reçu enregistré (n° R-7). Merci, nous le vérifions."]);
    assert.equal(reply.quoted, MESSAGE_ID);
    assert.deepEqual(state, { receipt: "R-7" });
    assert.deepEqual([sent[0].url, sent[0].init.method, sent[0].init.body.length], ["https://api.example.com/receipts", "POST", 2048]);   // the bytes of the photo

    api(500, {});
    assert.ok((await bot.testMedia(photo, { caption: "Mon reçu", secrets: SECRETS })).reply.texts[0].includes("à nouveau"));
  } finally {
    await rm(folder, { recursive: true, force: true });
  }
});

test("a voice note is written down by our AI, then answered", async () => {
  const folder = await mkdtemp(join(tmpdir(), "bot-"));
  try {
    const voice = join(folder, "note.ogg");
    await writeFile(voice, new Uint8Array(10));
    // A fake client stands for ctx.technas: nothing is sent, no AI credit is spent.
    const heard = (text) => ({ speech: { transcribe: async ({ audio }) => ({ text, language: "fr", durationSeconds: audio.length ? 3 : 0, creditsCharged: 1 }) } });
    assert.deepEqual((await bot.testMedia(voice, { technas: heard("Quels sont vos horaires ?") })).reply.texts,
      ["Nous ouvrons du lundi au samedi, de 8 h à 18 h."]);
    assert.ok((await bot.testMedia(voice, { technas: heard("Je cherche un cadeau") })).reply.texts[0].startsWith("J'ai bien entendu : « Je cherche un cadeau »."));
    const failing = { speech: { transcribe: async () => { throw new Error("no AI credit left"); } } };
    assert.ok((await bot.testMedia(voice, { technas: failing })).reply.texts[0].includes("pas pu écouter"));
  } finally {
    await rm(folder, { recursive: true, force: true });
  }
});

test("a file that could not come is said, with the reason", async () => {
  const heavy = await bot.testMessage("", { mediaRefused: MediaRefused.TooLarge });
  assert.ok(heavy.reply.texts[0].includes("trop lourd"));
  const unread = await bot.testMessage("", { mediaRefused: MediaRefused.Unavailable });
  assert.ok(unread.reply.texts[0].includes("à nouveau"));
});

test("« catalogue » sends an image, then a document with its name", async () => {
  const { reply } = await bot.testMessage("catalogue");
  assert.deepEqual(reply.attachments.map((file) => [file.kind, file.url]), [[MediaKind.Image, Files.Catalogue], [MediaKind.Document, Files.Prices]]);
  assert.equal(reply.attachments[1].name, Files.PricesName);
  assert.equal(reply.quoted, null);
  const answered = await bot.testMessage("catalogue", { replyTo: MESSAGE_ID });   // the person answers one message: the reply quotes it
  assert.equal(answered.reply.quoted, MESSAGE_ID);
});

test("a place the person shares, and an answer to one message in particular", async () => {
  const place = await bot.testMessage("", { location: { latitude: 6.13, longitude: 1.22 } });
  assert.ok(place.reply.texts[0].startsWith("Merci"));
  const lines = [];
  await bot.testMessage("Bonjour", { replyTo: MESSAGE_ID, log: (...parts) => lines.push(parts.join(" ")) });
  assert.ok(lines.includes(`answers the message ${MESSAGE_ID}`));
});

test("the second file of the bot is plain code, tested alone", () => {
  assert.equal(deliveryFees("Kpalimé").frais, 1000);
  assert.ok(isOpen({ weekday: 1, hour: 9 }) && !isOpen({ weekday: 7, hour: 9 }));
});

test("a voice call: the greeting, a turn with a link sent on WhatsApp, a handoff, a hangup", async () => {
  const start = await bot.testCallStart();
  assert.ok(start.say.sentence.startsWith("Bonjour"));

  const turn = await bot.testCallSpeech("Où est la commande 42 ?", { state: start.state });
  assert.ok(turn.say.sentence.includes("La commande 42"));
  assert.equal(turn.say.ending, null);                                  // the call goes on
  assert.equal(turn.say.links[0].url, "https://example.com/c/42");      // sent on WhatsApp during the call
  assert.deepEqual(turn.state, { order: "42" });                        // the same memory as written messages

  assert.ok((await bot.testCallSpeech("Je veux un conseiller")).say.handsOff);
  assert.ok((await bot.testCallSpeech("Merci, au revoir")).say.hangsUp);
  assert.equal((await bot.testCallSpeech("euh")).say.actions.length, 0);    // never silent: a sentence all the same
});

test("keys pressed during a call: the menu, an order number, anything else", async () => {
  assert.ok((await bot.testCallKeys(Key.Order)).say.sentence.includes("puis dièse"));
  const order = await bot.testCallKeys("42", { end: KeysEnd.Terminator });
  assert.equal(order.say.sentence, "Je regarde votre commande, restez en ligne.");   // the person waits on the line
  assert.deepEqual(order.later[0].data, { [Kept.Checking]: "42" });
  assert.equal(order.later[0].after, CHECK_TAKES);
  assert.ok((await bot.testCallKeys("42", { end: KeysEnd.Timeout })).say.sentence.startsWith("Pour une commande"));
});

test("an order checked during a call is said if the person is still there, written otherwise", async () => {
  api(200, { etat: "expédiée" });
  const [asked] = (await bot.testCallKeys("42")).later;
  const said = await bot.testDue(asked.data, { channel: Channel.Call, secrets: SECRETS });   // still on the call
  assert.equal(said.say.sentence, "Votre commande 42 est expédiée. Je vous envoie le suivi par message.");
  assert.equal(said.reply.links[0].url, "https://example.com/c/42");   // the link leaves by message
  const written = await bot.testDue(asked.data, { secrets: SECRETS });   // the call is over: both are written
  assert.ok(written.say === null && written.reply.texts[0].startsWith("Votre commande 42 est expédiée"));
  assert.deepEqual(written.state, { order: "42" });
  api(500, {});                                                         // the API is down: handed to the team
  assert.ok((await bot.testDue(asked.data, { channel: Channel.Call, secrets: SECRETS })).say.handsOff);
});

test("after the call: a message, a word about the silence, or nothing", async () => {
  const ended = await bot.testCallEnd({ reason: CallReason.Hangup, duration: 95, turns: 6, state: { order: "42" } });
  assert.deepEqual(ended.reply.texts, ["Merci pour votre appel (95 s). Votre commande 42 est suivie ici."]);
  const silent = await bot.testCallEnd({ reason: CallReason.Silence, duration: 30 });
  assert.ok(silent.reply.texts[0].startsWith("Nous ne vous avons pas entendu"));
  const handed = await bot.testCallEnd({ reason: CallReason.Handoff, turns: 2 });
  assert.ok(handed.passed && handed.reply === null);                            // nothing is sent
});

test("before our AI answers: the bot answers the hours itself, and leaves the rest to the AI", async () => {
  const before = await bot.testBeforeReply("Horaires");
  assert.deepEqual(before.reply.texts, ["Nous ouvrons du lundi au samedi, de 8 h à 18 h."]);
  assert.ok((await bot.testBeforeReply("Où est ma commande ?")).passed);        // the AI answers
});

test("our AI calls a function: allowed, refused with a reason, or called with something else", async () => {
  const allowed = await bot.testToolCall(Tool.DeliveryFees, { ville: "Lomé", colis: MOST_PARCELS });
  assert.ok(allowed.passed);
  const denied = await bot.testToolCall(Tool.DeliveryFees, { ville: "Lomé", colis: MOST_PARCELS + 2 });
  assert.deepEqual([denied.decision, denied.reason], ["deny", `Au-delà de ${MOST_PARCELS} colis, un conseiller établit le devis.`]);
  // call.replace lays what the bot gives over what the AI chose: `numero` stays, `detail` changes.
  const replaced = await bot.testToolCall(Tool.OrderState, { numero: "42", detail: Detail.Full });
  assert.deepEqual([replaced.decision, replaced.arguments], ["replace", { numero: "42", detail: Detail.Short }]);
});

test("our AI wrote its answer: one line is added when it is about an order, sent as it is otherwise", async () => {
  const looked = await bot.testAfterReply("Elle part demain.", { tools: [Tool.OrderState] });     // the AI read the order
  assert.ok(looked.reply.texts[0].startsWith("Elle part demain.") && looked.reply.texts[0].includes("conseiller"));
  const asked = await bot.testAfterReply("Elle part demain.", { question: "Où est ma commande ?" });   // the person spoke of one
  assert.deepEqual(asked.reply.texts, looked.reply.texts);
  assert.ok((await bot.testAfterReply("Bonjour !")).passed);                    // unchanged
});

test("our AI has no answer: the bot hands over itself, or lets Technas do it", async () => {
  assert.ok((await bot.testUnknown("Vous livrez sur Mars ?")).reply.handsOff);
  assert.ok((await bot.testUnknown("Vous livrez sur Mars ?", { reason: NoAnswer.Unknown })).reply.handsOff);
  for (const reason of [NoAnswer.Unavailable, NoAnswer.NoCredits, NoAnswer.Off]) {
    assert.ok((await bot.testUnknown("Bonjour", { reason })).passed, reason);   // the handoff of Technas is sent
  }
});

// A Monday at noon, as seconds and as a Date: the clock of the pretend server of « bilan ».
const MONDAY_NOON = Date.parse("2026-12-14T12:00:00Z") / 1000;
const at = (seconds) => new Date(seconds * 1000);

test("a long job is answered at once, then the bot comes back until it is ready", async () => {
  const started = await bot.testMessage("bilan", { now: at(MONDAY_NOON) });
  assert.ok(started.reply.texts[0].startsWith("Je m'en occupe"));
  const [asked] = started.later;                                        // what ctx.later asked: after, data, key
  assert.deepEqual([asked.after, asked.data.readyAt, asked.key], [LOOK_AGAIN, MONDAY_NOON + REPORT_TAKES, Job.Report]);
  const early = await bot.testDue(asked.data, { key: asked.key, now: at(MONDAY_NOON + 15) });   // not ready: nothing sent, it looks again
  assert.ok(early.reply === null && !early.sent);
  assert.deepEqual([early.later[0].data, early.later[0].key], [asked.data, Job.Report]);   // the same key: « annuler » still cancels it
  const ready = await bot.testDue(asked.data, { attempt: 3, now: at(MONDAY_NOON + 45) });
  assert.ok(ready.sent && ready.reply.texts[0].startsWith("Votre bilan est prêt"));
  const stuck = { ...asked.data, readyAt: MONDAY_NOON + 3600 };          // a server that takes one hour
  const slow = await bot.testDue(stuck, { attempt: 41, now: at(MONDAY_NOON + 600) });   // GIVE_UP reached: no other look
  assert.ok(slow.reply.handsOff && slow.later.length === 0);           // the bot stops looking and hands over
});

test("the person cancels the long job", async () => {
  const cancelled = await bot.testMessage("annuler");
  assert.equal(cancelled.reply.texts[0], "C'est annulé.");
  assert.deepEqual(cancelled.cancelled, [Job.Report]);                  // what ctx.cancel named: Technas forgets it
});

test("a result that cannot be sent is kept for the next message", async () => {
  const { data } = (await bot.testMessage("bilan", { now: at(MONDAY_NOON) })).later[0];
  const late = await bot.testDue(data, { attempt: 3, canReply: false, now: at(MONDAY_NOON + 45) });   // 24 hours over: nothing sent
  assert.ok(!late.sent && late.state[Kept.Report].startsWith("12 commandes"));
  const back = await bot.testMessage("Bonjour", { state: late.state });   // the person writes again
  assert.ok(back.reply.texts[0].startsWith("Votre bilan est arrivé") && !(Kept.Report in back.state));
});

test("a partner calls back with the document, or never does", async () => {
  const sent = [];
  globalThis.fetch = async (url, options) => {                          // the partner, answered here
    sent.push({ url, body: JSON.parse(options.body) });
    return new Response("{}", { status: 202 });
  };
  const started = await bot.testMessage("document", { secrets: SECRETS });
  assert.ok(started.reply.texts[0].startsWith("Je m'en occupe"));
  const [job] = started.callbacks;                                      // what ctx.callback gave: url, data, key
  assert.ok(job.url.startsWith("https://") && !JSON.stringify(job).includes(job.url));   // JSON.stringify hides the address
  assert.ok(job.key === Job.Document && job.secret === null);           // not signed: the address alone is enough
  assert.deepEqual(sent[0].body, { modele: "attestation", callback_url: job.url });   // in the body, never in the address
  const done = await bot.testCallback({ lien: "https://example.com/d.pdf" }, { data: job.data });   // the partner calls job.url
  assert.ok(done.sent && done.reply.texts[0] === "Votre document est prêt.");
  assert.equal(done.reply.attachments[0].url, "https://example.com/d.pdf");
  const onCall = await bot.testCallback({ lien: "https://example.com/d.pdf" }, { data: job.data, channel: Channel.Call });
  assert.equal(onCall.say.sentence, "Votre document est prêt, je vous l'envoie par message.");   // said
  assert.equal(onCall.reply.attachments[0].name, DOCUMENT_NAME);       // and the document leaves by message
  const late = await bot.testCallback(null, { data: job.data, expired: true });   // nobody called back in time
  assert.ok(late.reply.texts[0].startsWith("Cela n'a pas abouti"));
  const kept = await bot.testCallback({ lien: "https://example.com/d.pdf" }, { data: job.data, canReply: false });
  assert.ok(!kept.sent && kept.state[Kept.Document] === "https://example.com/d.pdf");   // given at the next message
  assert.ok((await bot.testMessage("document")).reply.handsOff);       // no secret: the partner is not asked
});

test("what Technas receives: the events of the handlers, and the instructions", () => {
  const manifest = bot.manifest();
  for (const event of ["call.start", "call.speech", "call.keys", "call.end", "ai.before_reply", "ai.tool_call", "ai.after_reply", "ai.unknown", "task.due", "task.callback"]) {
    assert.ok(manifest.evenements.includes(event), event);
  }
  assert.ok(bot.hasInstructions);
  assert.ok(bot.receivesMedia && manifest.medias);                              // the bot has onMedia: Technas hands it the files
  assert.ok(manifest.delai_s <= 6);                                             // the most for a bot that answers calls
  assert.equal(manifest.equipe.email, bot.team.email);                          // who is told at each hand-off
});
'''

# The node model of `init --web`: the bytes of the node package at its commit 6f148b4
# (src/templates/node-web). `init --runtime node --web` writes what `node bin/technas.js init --web` writes.

NODE_WEB = r'''// The code of your web app, hosted by Technas: a request comes in, JSON goes out.
//
//   technas run . --web                serve it on this machine: no key, nothing sent
//   technas run . --get /api/tarifs    play one request, without a server
//   technas check .                    everything deploy checks, nothing sent
//   technas deploy .                   put it in service: the command prints its public address
//   technas guide                      everything else
//
// JSON only: no page, no cookie, no session. The limits: 16 KB received, 64 KB answered, 20 routes,
// 5 origins, and 20 requests a minute per visitor for now.
import { App, Field, Json, Origin, Status } from "technas/web";

// The paths of the app, written once. A part in braces is a parameter: "/api/tarifs/vidange" gives
// request.params.code === "vidange".
export const Path = Object.freeze({
  Prices: "/api/tarifs",
  Price: "/api/tarifs/{code}",
  Bookings: "/api/rendez-vous",
});

// The body POST /api/rendez-vous expects. A request that does not fit (a field missing, one too many, a
// number where a text is expected) is answered 422 before your code runs. A field the request may leave
// out: Field.text().optional(). Also: Field.number(), Field.integer(), Field.boolean().
export class Booking {
  static fields = {
    service: Field.text(),
    day: Field.text(),
    phone: Field.text(),
  };
}

// What POST /api/rendez-vous answers, as an object of your own class: Json writes its fields, { "number": …, "service": …, "day": … }.
class Booked {
  constructor(number, booking) {
    this.number = number;
    this.service = booking.service;
    this.day = booking.day;
  }
}

// "__NAME__" is how YOU call this app on your Technas account: the name you give to `technas deploy`,
// `technas invoke` and `technas logs`. Visitors never see it. Changing it then deploying creates
// ANOTHER app: the old one stays in service, at its own address.
export const app = new App("__NAME__", {
  // The sites whose pages may call the app from a browser: replace it with the address of your site.
  // A page served by this machine, for a try: Origin.local(5173). A public API: [Origin.Any].
  origins: [new Origin("https://example.com")],
  timeout: 3,                                               // how long one answer may take, in seconds: 1 to 30
});

// Replace with your own data: a call to your API, a database…
const PRICES = [
  { code: "vidange", name: "Vidange", price: 15000 },
  { code: "pneus", name: "Montage de pneus", price: 8000 },
];

// GET /api/tarifs: the list. Return a Json; its status is Status.Ok unless you say otherwise.
app.get(Path.Prices, (request, ctx) => new Json(PRICES));

// GET /api/tarifs/{code}: one service, or an error said the same way everywhere:
// { "error": "not_found", "message": "unknown service" }.
app.get(Path.Price, (request, ctx) => {
  const found = PRICES.find((one) => one.code === request.params.code);
  return found ? new Json(found) : Json.error(Status.NotFound, "unknown service");
});

// POST /api/rendez-vous: the body arrives checked and typed.
app.post(Path.Bookings, { body: Booking }, (request, ctx) => {
  const booking = request.body;                             // a Booking
  if (!PRICES.some((one) => one.code === booking.service)) return Json.error(Status.NotFound, "unknown service");
  ctx.log("booking", booking.service, booking.day);         // shown by `technas logs`: never log a phone number
  return new Json(new Booked(request.id, booking), { status: Status.Created });
});

// The one line Technas looks for. Keep it last.
export const handle = app.handle;
'''

NODE_WEB_TEST = r'''// The tests of the app, on this machine: no network, no key, nothing sent.   node --test
import assert from "node:assert/strict";
import { test } from "node:test";

import { Method, Status } from "technas/web";

import { Path, app } from "./web.mjs";

const BOOKING = { service: "vidange", day: "2026-12-20", phone: "+22890000001" };

test("the list of prices", async () => {
  const answer = await app.testRequest(Method.Get, Path.Prices);
  assert.equal(answer.status, Status.Ok);
  assert.deepEqual(answer.value.map((one) => one.code), ["vidange", "pneus"]);
});

test("one price, by the parameter of the path", async () => {
  const answer = await app.testRequest(Method.Get, "/api/tarifs/vidange");
  assert.equal(answer.value.price, 15000);
});

test("a service that does not exist is a 404, said as JSON", async () => {
  const answer = await app.testRequest(Method.Get, "/api/tarifs/peinture");
  assert.equal(answer.status, Status.NotFound);
  assert.deepEqual(answer.value, { error: "not_found", message: "unknown service" });
});

test("a booking is created", async () => {
  const lines = [];
  const answer = await app.testRequest(Method.Post, Path.Bookings, { body: BOOKING, id: "r-1", log: (...values) => lines.push(values.join(" ")) });
  assert.equal(answer.status, Status.Created);
  assert.deepEqual(answer.value, { number: "r-1", service: "vidange", day: "2026-12-20" });
  assert.deepEqual(lines, ["booking vidange 2026-12-20"]);              // what `technas logs` would show
});

test("a body that does not fit is refused before the code runs", async () => {
  const { phone, ...missing } = BOOKING;
  const answer = await app.testRequest(Method.Post, Path.Bookings, { body: { ...missing, day: 20, colour: "red" } });
  assert.equal(answer.status, Status.Unprocessable);
  assert.equal(answer.value.error, "unprocessable");
  assert.deepEqual(answer.value.fields, ["day", "phone", "colour"]);     // wrong type, missing, not expected
});
'''

PACKAGE_JSON = """{{
  "name": "{name}",
  "private": true,
  "type": "module",
  "scripts": {{
    "test": "node --test"
  }},
  "dependencies": {{}}
}}
"""


# ── The menu (`init --menu`) ─────────────────────────────────────────────────────────────────

PYTHON_MENU = r'''"""A menu, hosted by Technas: the person picks a choice, your function answers.

  technas chat .                   talk to it on this machine, live: nothing is sent
  python test_bot.py               its tests
  technas deploy .                 put it in service
"""
from technas.bot import Bot
from technas.menus import MenuTree, Option

# "__NAME__" is how YOU call this bot on your Technas account. People never see it.
bot = Bot("__NAME__", language="fr", timezone="Europe/Paris",
          fallback="Désolé, je n'arrive pas à répondre pour le moment. Réessayez dans un instant.")


# One function per choice. It returns the answer; the way back to the menu is added for you.
def hours(pick, ctx):
    return "Nous ouvrons du lundi au samedi, de 8 h à 18 h."


def address(pick, ctx):
    return "Nous sommes au 12 rue des Tilleuls."


def price(pick, ctx):
    # pick.option.value is what the choice carries.
    return f"La livraison {pick.option.title.lower()} coûte {pick.option.value} €."


def call_me(pick, ctx):
    # ctx.db keeps data: here, who wants to be called back.
    ctx.db.collection("rappels").insert({"numero": pick.sender})
    return "C'est noté. Nous vous rappelons."


# 1 to 9 choices, 20 characters each. A choice leads to a function, or to another menu.
bot.menu(MenuTree("Que souhaitez-vous ?",
    Option("Nos horaires", hours),
    Option("Notre adresse", address),
    Option("Nos livraisons", MenuTree("Quelle livraison ?",
        Option("En ville", price, value=5),
        Option("Hors de la ville", price, value=12))),
    Option("Être rappelé", call_me),
    welcome="Bienvenue à la boutique."))
# On the phone too, with the keys 1 to 9: bot.menu(MenuTree(…), calls=True). Technas opens calls
# account by account, and one bot per account answers them.

# The one line Technas looks for. Keep it last.
handle = bot.handle
'''

PYTHON_MENU_TEST = r'''"""The tests of the menu, on this machine: no network, no key, nothing sent.   python test_bot.py"""
from bot import bot


def choose(*titles):
    """The person writes « bonjour », then picks these buttons one after the other."""
    bot.test_db.clear()
    turn = bot.test_message("bonjour")
    for title in titles:
        turn = bot.test_message(title, state=turn.state, after=turn)
    return "\n".join(turn.reply.texts)


def test_any_message_opens_the_menu():
    text = choose()
    assert "Bienvenue" in text and "Que souhaitez-vous ?" in text


def test_a_choice_gives_its_answer():
    assert "8 h" in choose("Nos horaires")


def test_a_choice_opens_another_menu():
    assert choose("Nos livraisons", "Hors de la ville") == "La livraison hors de la ville coûte 12 €."


def test_the_number_to_call_back_is_kept():
    choose("Être rappelé")
    assert bot.test_db.collection("rappels").count() == 1


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("ok", name)
'''

# The bytes of the node package (src/templates/node-menu).
NODE_MENU = r'''// A menu, hosted by Technas: the person picks a choice, your function answers.
//
//   technas chat .                   talk to it on this machine, live: nothing is sent
//   node --test                      its tests
//   technas deploy .                 put it in service
import { Bot } from "technas/bot";
import { MenuTree, Option } from "technas/menus";

// "__NAME__" is how YOU call this bot on your Technas account. People never see it.
const bot = new Bot("__NAME__", { language: "fr", timezone: "Europe/Paris",
  fallback: "Désolé, je n'arrive pas à répondre pour le moment. Réessayez dans un instant." });

// One function per choice. It returns the answer; the way back to the menu is added for you.
const hours = () => "Nous ouvrons du lundi au samedi, de 8 h à 18 h.";
const address = () => "Nous sommes au 12 rue des Tilleuls.";

// pick.option.value is what the choice carries.
const price = (pick) => `La livraison ${pick.option.title.toLowerCase()} coûte ${pick.option.value} €.`;

// ctx.db keeps data: here, who wants to be called back.
async function callMe(pick, ctx) {
  await ctx.db.collection("rappels").insert({ numero: pick.sender });
  return "C'est noté. Nous vous rappelons.";
}

// 1 to 9 choices, 20 characters each. A choice leads to a function, or to another menu.
bot.menu(new MenuTree("Que souhaitez-vous ?", [
  new Option("Nos horaires", hours),
  new Option("Notre adresse", address),
  new Option("Nos livraisons", new MenuTree("Quelle livraison ?", [
    new Option("En ville", price, { value: 5 }),
    new Option("Hors de la ville", price, { value: 12 }),
  ])),
  new Option("Être rappelé", callMe),
], { welcome: "Bienvenue à la boutique." }));
// On the phone too, with the keys 1 to 9: bot.menu(new MenuTree(…), { calls: true }). Technas opens
// calls account by account, and one bot per account answers them.

// The one line Technas looks for. Keep it last.
export const handle = bot.handle;
'''

NODE_MENU_TEST = r'''// The tests of the menu, on this machine: no network, no key, nothing sent.   node --test
import assert from "node:assert/strict";
import { beforeEach, test } from "node:test";

import { handle } from "./bot.mjs";

const { bot } = handle;
beforeEach(() => bot.testDb.clear());

/** The person writes « bonjour », then picks these buttons one after the other. */
async function choose(...titles) {
  let turn = await bot.testMessage("bonjour");
  for (const title of titles) turn = await bot.testMessage(title, { state: turn.state, after: turn });
  return turn.reply.texts.join("\n");
}

test("any message opens the menu", async () => {
  const text = await choose();
  assert.ok(text.includes("Bienvenue") && text.includes("Que souhaitez-vous ?"), text);
});

test("a choice gives its answer", async () => {
  assert.ok((await choose("Nos horaires")).includes("8 h"));
});

test("a choice opens another menu", async () => {
  assert.equal(await choose("Nos livraisons", "Hors de la ville"), "La livraison hors de la ville coûte 12 €.");
});

test("the number to call back is kept", async () => {
  await choose("Être rappelé");
  assert.equal(await bot.testDb.collection("rappels").count(), 1);
});
'''


def files(runtime: str, name: str, more: bool, web: bool = False, menu: bool = False) -> Tuple[str, List[Tuple[str, str]]]:
    """(the entry file, every file to write as (name, content)) for one runtime. ``web``: a JSON API
    (``technas.web``) instead of a bot. ``menu``: a bot that is a menu, with its tests."""
    fill: Dict[str, str] = {"name": name, "fallback": FALLBACK}
    if menu and runtime == "python":
        return "bot.py", [("bot.py", PYTHON_MENU.replace("__NAME__", name)), ("test_bot.py", PYTHON_MENU_TEST),
                          (".gitignore", GITIGNORE)]
    if menu:
        return "bot.mjs", [("bot.mjs", NODE_MENU.replace("__NAME__", name)), ("bot.test.mjs", NODE_MENU_TEST),
                           ("package.json", PACKAGE_JSON.format(**fill)), (".gitignore", GITIGNORE + "node_modules/\n")]
    if web and runtime == "python":
        return "web.py", [("web.py", PYTHON_WEB.replace("__NAME__", name)), ("test_web.py", PYTHON_WEB_TEST),
                          (".gitignore", GITIGNORE)]
    if web:
        return "web.mjs", [("web.mjs", NODE_WEB.replace("__NAME__", name)), ("web.test.mjs", NODE_WEB_TEST),
                           ("package.json", PACKAGE_JSON.format(**fill)), (".gitignore", GITIGNORE + "node_modules/\n")]
    if runtime == "python":
        # The complete model is plain python (it is full of braces): only its name is filled in.
        written = [("bot.py", PYTHON_MORE.replace("__NAME__", name) if more else PYTHON.format(**fill))]
        if more:
            written += [("boutique/__init__.py", PYTHON_SHOP_INIT), ("boutique/livraison.py", PYTHON_SHOP),
                        ("test_bot.py", PYTHON_TEST), ("requirements.txt", REQUIREMENTS)]
        return "bot.py", written + [(".gitignore", GITIGNORE)]
    written = [("bot.mjs", (NODE_MORE if more else NODE).replace("__NAME__", name))]
    if more:
        written += [("boutique/livraison.mjs", NODE_SHOP), ("bot.test.mjs", NODE_TEST.replace("__NAME__", name)),
                    ("package.json", PACKAGE_JSON.format(**fill))]
    return "bot.mjs", written + [(".gitignore", GITIGNORE + "node_modules/\n")]
