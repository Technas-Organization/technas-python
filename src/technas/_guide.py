"""``technas guide``: everything about hosted bots, offline, as text for a person and as data for a program.

Nothing here is written twice: the commands are read from the command line itself, the classes from
``technas.bot``, the limits from the constants the code checks.
"""

from __future__ import annotations

import argparse
import dataclasses
import enum
import inspect
from typing import Any, Dict, List, Optional

from . import bot as _bot
from . import canvas as _canvas
from . import functions as _functions
from . import web as _web
from ._serve import DEFAULT_PORT as _PORT, HOST as _HOST
from ._version import __version__

#: The classes of ``technas.bot``, in the order a newcomer meets them.
_CLASSES = ("Bot", "Team", "Notify", "Message", "Media", "Location", "Quoted", "Receiver", "Context", "Reply", "Choice", "Link", "Attachment",
            "ToolResult", "Turn", "Tool", "Parameter",
            "Say", "CallStart", "CallTurn", "CallKeys", "KeysEnd", "CallVideo", "CallCamera", "CallMicrophone", "CallInterrupted", "Show", "CallStream", "CallStreamLink", "CallStreamChange", "CallStreamState", "CallStreamEnd", "CallStreamSend", "CallEnd", "Line", "Spoken", "Watched", "AfterCall",
            "ToolCall", "Decision", "AiReply", "Hooked", "Guarded", "Later", "Due", "Blocked", "DueTurn", "Callback",
            "CallbackResult", "CallbackTurn", "Setting", "Settings", "PerUser", "PersonLimitReached", "Limits", "LimitTurn",
            "PerBot", "MaxCallDuration", "LimitAlert", "LimitNear", "LimitNearTurn")
_EXCEPTIONS = ("BotError", "ReplyError", "ToolError", "StateError", "ProfileError", "MissingSecret", "MediaError", "SettingError")

MCP_CONFIG = {"mcpServers": {"technas": {"command": "technas", "args": ["mcp"], "env": {"TECHNAS_SECRET": "tps_test_…"}}}}

SERVER = {
    "python": "3.13", "node": "22", "architecture": "Linux x86_64", "memory_mb": _functions.MAX_MEMORY_MB,
    "clock": "UTC everywhere, except ctx.now() which is the time of the person",
    "packages": "The server installs nothing. `technas deploy` installs requirements.txt INTO the archive, as "
                "ready-made wheels for Linux x86_64 and Python 3.13 (kept in .technas/deps until the file changes; "
                "--no-cache installs again). A pure module copied into the folder works too. `technas run` uses the "
                "packages of your own environment. For a node bot, node_modules leaves with the code.",
    "module": "The hosted function has no SDK installed: `technas deploy` copies technas/bot.py (standard library "
              "only) into the archive, and technas/web.py next to it for a web app. With Bot(…, sdk=True) the whole "
              "technas package and what it needs go in instead.",
    "sdk": "Bot(…, sdk=True) gives ctx.technas: the Technas SDK already connected (ctx.technas.pay, ctx.technas.llm, "
           "ctx.technas.whatsapp…), the same client as on your machine, created the first time you read it. It "
           "connects with the secret TECHNAS_SECRET of the bot, which `technas deploy` stores by itself (--no-key "
           "leaves it to you; the value is never shown). Each call to a Technas service from the bot counts as a call "
           "of your account: same quotas, same credits. Its network timeout is what is left of the run, and a run has "
           "30 seconds at most (6 with tools, calls or steps into the AI). On your machine, `technas run` gives ctx.technas the TECHNAS_SECRET of your terminal "
           "(use a tps_test_… key), and a test gives a stand-in: bot.test_message(…, technas=fake).",
    "payment": "A payment from the bot: from technas.pay import Country, Currency, Customer, Money, PaymentMethod, then "
               "ctx.technas.pay.payments.create(amount=Money(5000, Currency.XOF), reference=\"order-42\", "
               "customer=Customer(email=\"awa@example.com\", name=\"Awa\", phone=\"+22890000000\", country=Country.TG), "
               "return_url=\"https://example.com/thanks\") gives payment.checkout_url. "
               "Which currency applies, in this order: the one written (Money(5000, Currency.XOF), or currency=); "
               "otherwise the country of the customer when it is in the CFA franc zone (Country.TG gives XOF, Country.CM "
               "gives XAF); otherwise the payer chooses their country on the payment page (Money.cfa(5000) with no "
               "country, which is what a bare number does). By card (method=PaymentMethod.CARD) the currency is always "
               "written. The amount is in the main unit, never multiplied by 100: 5000 is 5 000 CFA francs, 12.5 is "
               "12.50 euros; a whole number in CFA francs and for every mobile money payment, the decimals of the "
               "currency by card (Currency.EUR.decimals is 2). XOF and XAF: the same amount in both. Money and Customer "
               "refuse a wrong value when they are built; str(Money(5000, Currency.XOF)) reads 5 000 FCFA (Currency.XOF.label; the ISO code stays in money.currency).",
}

UPDATE = {
    "command": "technas upgrade", "check": "technas upgrade --check", "disable_env": ["TECHNAS_NO_UPDATE_CHECK", "CI"],
    "source": "https://api.github.com/repos/Technas-Organization/technas-python/tags", "every_hours": 24,
    "cache": "~/.technas/update.json",
    "note": "After a command, at most once a day, technas looks whether a newer version exists and says so in two lines "
            "on standard error: `technas X.Y.Z is available (you have A.B.C).` then `Update: technas upgrade`. Never with "
            "--json, never when standard error is not a terminal, never for mcp and guide, never when "
            "TECHNAS_NO_UPDATE_CHECK=1 or CI is set. The look is one GET on the public tags of the repository: nothing "
            "about you is sent, and a failure is silent. `technas upgrade` installs the latest version with the Python "
            "that runs the command (pip install --upgrade technas==X.Y.Z, from PyPI)"
            "; `technas upgrade --check` only says whether there is one.",
}

#: What a newcomer must know before writing: the name, the timeout, constants, several messages, several files.
WRITING = {
    "name": "The name of a bot (the first argument of Bot) is how it is called on your account: a lowercase letter, then "
            "1 to 31 lowercase letters, digits or underscores. It is the name you give to technas deploy, invoke, logs "
            "and remove, and the one you write in a flow (\"fonction\": \"<name>\", or \"fonctions\": [\"<name>\"]). The "
            "people who write to the bot never see it. A bot, its secrets and its memory are kept under your account and "
            "this name: change the name and deploy, and you create ANOTHER bot, while the old one stays in service with "
            "its secrets and its memory (remove it with technas remove <old name>).",
    "timeout": f"timeout is how long one answer may take, in seconds: you choose, from {_bot.MIN_TIMEOUT} to "
               f"{_bot.MAX_TIMEOUT}. Past it, the person gets the fallback. If this bot has at least one tool called by "
               f"our AI (@bot.tool), the most you can choose is {_bot.MAX_TOOL_TIMEOUT}, for the whole bot (messages "
               "included): the AI is waiting for the tool during a live conversation. The same "
               f"{_bot.MAX_HOOK_TIMEOUT} holds for a bot that answers voice calls or steps into the AI: a caller, or the "
               "AI, is waiting too. It is ONE value per bot; technas check refuses a greater one and says the value to "
               "write.",
    "constants": "Write constants, not strings: from technas.bot import Timezone, Language. Timezone.AFRICA_LOME, "
                 "Timezone.EUROPE_PARIS… (every IANA zone), Timezone.UTC, Language.FR, Language.EN, Language.FR_FR… "
                 "Prefer a city: Timezone.EUROPE_PARIS follows summer time by itself, while Timezone.offset(hours=1) is a "
                 f"fixed distance from universal time (whole hours, {_bot.MIN_OFFSET} to +{_bot.MAX_OFFSET}) and never moves. "
                 "Bot(timezone=…) also takes a zoneinfo.ZoneInfo. A string still works, and an unknown one is refused by "
                 "technas check with the closest constant. Do the same for your own words: the steps of the memory, the "
                 "ids of the buttons (the same constant in Choice(…) and @bot.on_choice(…)), the names of the secrets, "
                 "Model.FAST for the AI model, why a call ended (call.reason), why the AI did not answer "
                 "(message.reason) and the names of the tools you guard: technas init --more writes them as "
                 "CallEndReason.SILENCE, UnknownReason.UNKNOWN, Tools.ORDER_STATE. Only the texts people read and the hosts of network stay strings.",
    "objects": "Return objects, not dicts: a tool may return a dataclass of yours, and ToolResult(order) and "
               "Json(booking) take one too. It is unfolded into a JSON object when the result is built, with everything "
               "inside it: another dataclass, a list, a constant of an Enum (its value), a datetime or a date (its ISO "
               "text), a Decimal (a number), a Money ({\"amount\": 5000, \"currency\": \"XOF\"}). One rule for both. A "
               "value that cannot be written as JSON is refused right there, with a sentence, not when the answer "
               "leaves. A dict, a list and a str are still accepted and give the same answer as before. What travels "
               "stays JSON: the object is unfolded in your own code, and that costs nothing you can measure next to "
               "one exchange on the network.",
    "messages": "The texts of a reply reach the person in ONE message, in the order written, a blank line between "
                "them: Reply.text(\"A\").text(\"B\") sends one message. For one message PER text, ask for it: "
                "Reply.text(\"A\").text(\"B\").with_bubbles(Bubbles.PER_TEXT) sends two, each one billed. For two "
                "lines without a blank one, write one text with a line break: Reply.text(\"A\\nB\"). A Reply never "
                "changes: each call (.text, .link, .choices, .handoff) gives back a NEW Reply, so keep what the call "
                "returns.",
    "media": "A photo, a voice note, a video, a document or a sticker a person sends arrives in @bot.on_media: "
             "message.media is a Media (.kind, a constant of MediaKind: IMAGE, AUDIO, VIDEO, DOCUMENT, STICKER; .mime; "
             ".size in bytes; .name for a document; .expires_at), message.text is its caption, and "
             "message.media.download() gives its bytes. Without @bot.on_media, a file reaches @bot.on_message only for "
             "a bot created with Bot(…, media=True). Without either, nothing changes: Technas does not keep the files "
             f"people send to a bot that does not read them. A received file is kept {_bot.MEDIA_KEPT_HOURS} hours, and "
             f"its link lives {_bot.MEDIA_LINK_MINUTES} minutes: download it when the message arrives (past it, "
             "download() raises MediaError). Never log media.url: the link opens the file. A file heavier than "
             f"{_bot.MAX_MEDIA_BYTES // (1024 * 1024)} MB does not arrive: the message does, with message.media None and "
             "message.media_refused MediaRefused.TOO_LARGE (MediaRefused.UNAVAILABLE when the file could not be read "
             "or stored). To send a file, give its https:// address: Reply.image(url, caption=…), "
             ".document(url, name=…, caption=…), .audio(url), .video(url, caption=…), "
             ".sticker(url) (a WebP of 512 × 512, 100 KB at most, 500 KB when it moves; no caption; opened account by "
             "account), "
             f"{_bot.MAX_ATTACHMENTS} at most in a reply; a Say takes the first four during a call. A file the bot would "
             "build itself (bytes, not an address) cannot be sent yet: put it online first.",
    "quote": "Reply.text(\"…\").quote(message) answers ONE message in particular: the first message of the reply is "
             "shown as an answer to it. quote takes the message received, message.reply_to, or an id you kept; one "
             "quote per reply. When the person answers one message in particular, message.reply_to.id is its id "
             "(None otherwise). message.location is the place a person shares (.latitude, .longitude).",
    "handoff": "Reply.handoff(\"…\") gives the conversation to your team (so do Say(\"…\").handoff() during a call, a "
               "humain action of a flow, and the Technas AI when it does not know). Then, exactly: (1) the person "
               "receives the sentence; (2) your team is told by e-mail and/or on WhatsApp, at the contacts the bot "
               "declares with Bot(…, team=Team(email=\"team@example.com\", whatsapp=\"+22890000000\", "
               "notify=Notify.BOTH)) (one contact at least; whatsapp: digits only, 8 to 15, a + in front if you like; "
               "Notify.BOTH, the default, both ways, or Notify.FIRST, the first that works: WhatsApp first, else the "
               "e-mail). WhatsApp only goes out when the 24 h window is open between the number of the team and the "
               "line of the bot, else the notice goes by e-mail; each day the bot sends that number a summary of the "
               "hand-offs and asks for an answer (one word is enough) to keep the window open. Your team answers the "
               "e-mail of the notice, or quotes the notice on WhatsApp: the bot sends the answer to the person "
               "(\"Réponse de l'équipe : …\") and takes the conversation back; the wa.me link also lets the team write "
               "from its own number. The notice gives the first name and the number of the person, what they "
               "wrote, a link to answer them on WhatsApp, how to give the conversation back (30 e-mails an hour per "
               "account at most); without team, the e-mail goes to the owner of the account (the address they sign in to "
               "the Technas Console with), and technas check says so: declare team anyway, with a mailbox your team reads; "
               "when nobody can be told (no team, no owner to write to), there is no hand-off: the Technas AI says it does "
               "not have the answer, and a Reply.handoff sends its sentence but the bot does not go silent; (3) the bot stays silent for "
               "THIS person, and only this one, for silence (2 hours by default; timedelta(0): never silent; "
               "Team(…, silence=timedelta(minutes=30)), a datetime.timedelta from 0 to 24 h to the minute, sent as "
               "equipe.silence_min in minutes), or until your "
               "team gives the conversation back, or until the person picks the \"Continuer ici\" button sent right "
               "after the hand-off in their language (the langue of their profile, else of the bot; your team stays "
               "told): what the "
               "person writes meanwhile is kept (20 messages) and sent to your team by e-mail; (4) the bot answers "
               "again when your team gives the conversation back (technas handback <number>, or --all), or by itself "
               "after silence. technas handoffs lists who is with your team. A failure is not a hand-off: when the "
               "code crashes or is too slow, the person receives the fallback and your team is told by the same e-mail "
               "(it says \"a failure\"), but the bot does not go silent: the next message is played again. Voice calls "
               "are still answered during the silence: only written messages wait. From code: "
               "t.functions.handoffs() gives one Handoff per person (.number, .at, .by among HandoffBy.BOT, AI, CALL, "
               "FAILURE, .said, .silent_for in seconds, .waiting, .since), with .pause (the length of the silence, in "
               "seconds) and .team (whether someone is told: the team, or else the account owner); t.functions.hand_back(number) and "
               "t.functions.hand_back_all() give conversations back. On your machine, technas run says under a "
               "hand-off what happens next in production, and technas chat plays it: the bot is silent until "
               "/handback.",
    "limits": "Your own limits, to bill your clients by the message: bot.limits(PerUser(messages=50, per=Period.DAY), "
              "PerUser(messages=1000, per=Period.MONTH)) (from technas.bot import PerUser, Period; one per period). The day "
              "and the month are those of the conversation (the time zone of the bot). Past a limit, the message does not "
              "reach @bot.on_message: @bot.on_limit receives a PersonLimitReached (a technas.LimitReached: .limit is "
              "Limit.BOT_MESSAGES_PER_USER_DAY or _MONTH, .value, .period; plus .count, .resets_at, an aware datetime, "
              ".first, True for the first refusal of the period, .message, what the person wrote, and .sender) and returns "
              "a Reply (texts, Reply.text(…).link(…, url=<your Technas Pay link>), Reply.choices(…)) or None to send "
              "nothing. It is called at EACH message past the limit: stay quiet when hit.first is False if you like. "
              "Without @bot.on_limit, the person gets a short sentence in the language of the bot, once per period. "
              "Each limit is a setting (messages_per_day, messages_per_month, or PerUser(…, setting=\"…\")): technas "
              "settings set <bot> messages_per_day 100 changes it without deploying. Lift it for one person from any "
              "handler of the conversation: ctx.limits.grant(message.sender, messages=100) (used past the limit, one per "
              "message, kept 400 days), ctx.limits.grant(person, unlimited=True), ctx.limits.revoke(person); not in a "
              "tool. Read what the person used, this message included: ctx.limits.usage(Period.DAY) gives a Usage (.used, .limit, "
              ".remaining, .resets_at) or None. Technas also puts a default limit per person when you declare none, and "
              "caps the value you set: you adjust it, you cannot remove it. The anti-abuse cap of Technas (500 messages a day per person) stays above and comes first. Each "
              "refusal is written in technas logs (event limit.reached; outcome ok when @bot.on_limit answered, "
              "mot_par_defaut or silence without it). Test: bot.test_limit(\"…\", choice=, first=, settings=) returns a "
              "LimitTurn (.reply, .sent, .state, .granted, .wire). "
              "The same for CALLS, in the same bot.limits: PerUser(calls=3, per=Period.DAY), PerUser(call_minutes=60, "
              "per=Period.MONTH) per person, PerBot(calls=… | call_minutes=…, per=…) for the whole bot, "
              "MaxCallDuration(minutes=10) for one call (1 to 30), call_alerts=[LimitAlert.percent(80), "
              "LimitAlert.percent(95)] (five at most) and call_message=LimitMessage(\"… {reprise}\", times=1). LimitMessage(\"…\") is "
              "sent AS WRITTEN to everyone (only {reprise} is translated); for message= and call_message= only, one "
              "text per language of the person: LimitMessage.per_language({Language.FR: \"…\", Language.EN: \"…\"}, "
              "default=None, times=1), keys among Language.FR, EN, DE, ES, PT, IT. You lower "
              "the caps of Technas, never raise them: per person 20 calls a day, 200 a month, 120 minutes a day, 1,200 a "
              "month; for the bot 2,000 calls a day, 30,000 a month, 6,000 minutes a day, 100,000 a month. Past a limit "
              "the call is not taken: the voice says the text and hangs up, and @bot.on_limit receives the same "
              "PersonLimitReached with .channel (Channel.CALL, Channel.WHATSAPP for a message), .scope (LimitScope.USER "
              "or LimitScope.BOT), .calls or .call_minutes (None when it is not the measure; .messages for a message) "
              "and .call_id; the Reply it returns is WRITTEN, only while the 24 hours of WhatsApp are open. "
              "@bot.on_limit_near receives a LimitNear at each alert (.limit, .percent, .used, .remaining, .resets_at, "
              ".channel, .scope, .period, .calls or .call_minutes, .sender); it needs at least one alert. Lift the "
              "limits of calls of one person: ctx.limits.grant(person, calls=2), call_minutes=30, unlimited_calls=True "
              "or revoke_calls=True (one per grant; a PerBot is never lifted). Countries: "
              "bot.countries(MaxPricePerMinute(eur=0.08)) refuses the calls of a country whose minute costs more. "
              "Test: bot.test_call_limit(calls=, call_minutes=, per=, scope=, window=) returns a LimitTurn, "
              "bot.test_limit_near(percent, per=, scope=) a LimitNearTurn. In French: ParPersonne, ParBot, Periode, "
              "Portee, DureeMaxDAppel, AlerteDeLimite.pourcentage(80), PrixMaxParMinute(euros=…), bot.limites(…, "
              "alertes_d_appel=, message_d_appel=), @bot.on_limite_proche.",
    "later": "A long job: answer now, come back later. In @bot.on_message (or @bot.on_media, @bot.on_choice), "
             "ctx.later(after=timedelta(minutes=5), data={\"job\": job_id}) asks Technas to call @bot.on_due back after "
             f"that delay ({_bot.MIN_LATER} seconds to 24 hours; after=30 is 30 seconds), with that data "
             f"({_bot.MAX_LATER_DATA:,} bytes of JSON at most: a dict, a list, or a dataclass of yours, unfolded as in "
             f"ToolResult; {_bot.MAX_LATER_PER_REPLY} calls per answer). A mistake raises at the call, not when the answer "
             "leaves; so does ctx.later in a bot without @bot.on_due. @bot.on_due receives a Due (.data, .attempt from 1, "
             ".task, .can_reply, .blocked: Blocked.WINDOW_CLOSED or Blocked.HANDED_OVER or None, .reply_window and .late "
             "as timedelta, .origin, the person as for a message) and answers like @bot.on_message: texts, files, "
             "choices, a hand-off, or None to send nothing; it may call ctx.later again. A chain (reminders and "
             f"return addresses asked one after the other from one message) lasts {_bot.MAX_LATER_CHAIN_TIME // 3600} "
             f"hours and {_bot.MAX_LATER_CHAIN} at most; the shortest delay grows with it: 5 seconds up to the 10th, "
             "30 seconds up to the 30th, 60 seconds after (Technas pushes a shorter one back). To give up, count "
             "the time: keep when the job started in data, and stop after a duration you choose. A key "
             "(ctx.later(…, key=\"report\"), a text or a member of your Enum, 1 to 64 characters among A-Z a-z 0-9 _ . : -) "
             "names the reminder: a new one under the same key replaces the one waiting for this person, due.key "
             "gives it back, ctx.cancel(\"report\") cancels it and ctx.cancel() cancels everything that waits for "
             "this person (reminders and return addresses, this bot only; 20 keys per answer). What is true: a reminder is played "
             "once; when the code fails at that moment (an error, too late, an answer refused), Technas plays it again 2 times "
             "at most, after 30 seconds then 2 minutes (due.retry is 1, then 2), only when nothing left: never the same "
             "message twice, and after 3 failures it is lost, so write the work so that doing it again does no harm; "
             "nothing is sent when WhatsApp's 24 hours "
             "are over or your team has the conversation (due.can_reply is False), but ctx.state is kept: keep the "
             f"result there and give it at the next message; {_bot.MAX_LATER_PER_PERSON} reminders wait at the same "
             f"time per person and {_bot.MAX_LATER_PER_ACCOUNT} per account (adjustable by Technas for your account), "
             "past them the new one is refused (the journal says so, the messages still leave). During a voice call too: ctx.later in @bot.on_call_start, "
             "@bot.on_call_speech or @bot.on_call_keys keeps the person on the line while your server works. If the "
             "call is still going on when the reminder is due, due.on_call is True (due.channel is Channel.CALL, "
             "due.call_id the call): the voice says the texts returned (a Say works too, with .hangup() or "
             ".handoff()), the links, files and choices leave by message. The call is over, or the voice cannot say "
             "it: the same answer is written, if WhatsApp's 24 hours are open, else nothing leaves. The code is "
             "called once either way. The voice does not tell the person to wait: say it yourself, e.g. "
             "Say(\"Je regarde, restez en ligne.\"). Never sleep in "
             f"the code to wait: one run has {_bot.MAX_TIMEOUT} seconds at most. Your server knows how to call back "
             "when it is done? Prefer ctx.callback. Try it: "
             "bot.test_due({\"job\": \"a1\"}), bot.test_due(…, attempt=2, can_reply=False), technas run my_bot --due "
             "'{\"job\": \"a1\"}' (--channel call: the person still on the call); bot.test_due(…, channel=Channel.CALL) "
             "gives .say (what the voice says) and .reply (what leaves by message); in technas chat a reminder plays "
             "after its delay, /due plays it now.",
    "schedule": "A task that runs on a schedule, with nobody behind it (a report, cleaning ctx.db, a message to the "
                "people who wrote today): @bot.on_schedule(Schedule.daily(at=time(8), timezone=Timezone.AFRICA_LOME)) "
                "above def morning(run: ScheduledRun, ctx: Context) -> None. Other schedules: Schedule.weekly("
                "Weekday.MONDAY, at=time(9)), Schedule.monthly(1, at=time(7)), Schedule.hourly(minute=30), "
                "Schedule.cron(\"0 8 * * 1-5\", timezone=…) (five fields, numbers only, 0 or 7 = Sunday). No timezone: "
                "the one of the bot, else UTC. ScheduledRun: .name, .scheduled (aware, in the task's time zone), .late, "
                ".retry (0, then 1 and 2 when Technas plays it again after a failure), .id (the same for the tries of one "
                "run: do the work once). The handler returns None; ctx.db, ctx.settings and secrets work, ctx.state does "
                "not (nobody). ctx.send(number, Reply…) writes to someone: WhatsApp forbids a free message outside the "
                "24 hours after the person's last message, so Technas sends it ONLY to a person who wrote to this "
                "account less than 24 hours ago, from the number they wrote to; the others receive nothing (that needs a "
                "template approved by Meta, which hosted bots do not send yet) and technas logs counts them. Technas "
                "plays each run ONCE whatever the number of its servers, does not catch up a run missed by more than an "
                "hour, and writes each run in technas logs (schedule.run: when it was due, how late, how many messages "
                f"left). Limits: {_bot.MAX_SCHEDULES} tasks per bot, 15 minutes between two runs of a task at least, "
                f"{_bot.MAX_SENDS_PER_RUN} people per run (Limit.SCHEDULED_SENDS_PER_RUN: past it nothing more leaves "
                "and the account is told). A run is a call of the bot, counted and charged like any other. Something "
                "to do after a message of one person? ctx.later. Try it: bot.test_schedule(\"morning\") gives .sends, "
                ".logs, .wire; technas invoke my_bot --schedule morning plays it in production now.",
    "callback": "A long job at a server that knows how to call back when it is done: job = ctx.callback(expires="
                "timedelta(hours=1), data={\"job\": job_id}) in @bot.on_message (or @bot.on_media, @bot.on_choice, "
                "@bot.on_due, @bot.on_callback) gives a Callback: job.url, to hand to that server in the body of a "
                "request, never in an address. The server then sends POST job.url with a JSON body of "
                f"{_bot.MAX_CALLBACK_BODY // 1024} KB at most, once, and no other header. Keep job.url like a secret: "
                "whoever knows it can hand in a result, once, until it expires, and only to the code of this bot. "
                "Technas answers 202 "
                "(taken), 404 (unknown, expired, cancelled or already used: the same answer for all; do not try again), "
                "413 (body too large), 429 and 503 (try again after Retry-After), 400 (not JSON: the address still "
                "waits), 401 (a signed address without its right signature). Signature, as an option: "
                "ctx.callback(…, signed=True) also gives job.secret, and the server sends X-Technas-Signature: "
                "sha256=<hex of the HMAC-SHA256 of the raw body, keyed with job.secret>; callback_signature(job.secret, "
                "body) computes it. Then Technas calls @bot.on_callback with a CallbackResult: .body (the JSON received, "
                "or None), .data, .key, .expired, .can_reply, .blocked, .reply_window, .attempt, .retry (played again as a reminder is, the body kept), .origin, the person; "
                "ctx.state as for a message. "
                "It answers like @bot.on_due: texts, files, choices, a hand-off, or None to send nothing; it may call "
                f"ctx.later, ctx.callback and ctx.cancel again. Limits: expires from {_bot.MIN_CALLBACK} seconds to 24 hours (a "
                f"timedelta or whole seconds), within the 24 hours of its chain, data {_bot.MAX_CALLBACK_DATA:,} bytes of "
                f"JSON, {_bot.MAX_CALLBACK_PER_REPLY} calls per answer, {_bot.MAX_CALLBACK_PER_PERSON} addresses waiting "
                f"per person and {_bot.MAX_CALLBACK_PER_ACCOUNT} per account (adjustable by Technas for your account). "
                "key=… works as for ctx.later: a new address under the same key replaces the old one (which answers "
                "404), ctx.cancel(key) cancels it. What is true: an address takes ONE call; nobody called "
                "before it expires, @bot.on_callback is called once with result.expired (body None); nothing is sent when "
                "WhatsApp's 24 hours are over or your team has the conversation, ctx.state is kept; repr(job) and ctx.log "
                "write the address …/*** and never show the secret. Choose ctx.later when your server cannot call back (the bot looks itself), "
                "ctx.callback when it can. Asked during a call (@bot.on_call_start, @bot.on_call_speech, "
                "@bot.on_call_keys), the answer is said while the person is on the line (result.on_call), as for "
                "ctx.later. Try it: bot.test_callback({\"ok\": True}, data=job.data), "
                "bot.test_callback(data=…, expired=True), technas run my_bot --callback '{\"ok\": true}' --data "
                "'{\"job\": \"a1\"}'; in technas chat the address is on example.com, /callback BODY_JSON plays the "
                "call, /callback alone its expiry.",
    "channel": "A bot answers on WhatsApp. Instagram and Messenger: Bot(…, channels=[Channel.WHATSAPP, Channel.INSTAGRAM, "
               "Channel.MESSENGER]), and nothing else changes: the same @bot.on_message, @bot.on_media and "
               "@bot.on_choice, the same Reply. Technas opens these two channels account by account: until then, technas "
               "deploy refuses instagram.message in evenements. message.channel says where the person wrote; message.sender "
               "is then an id (instagram-…, messenger-…), never a phone number, and message.country is None. What the "
               "channel does not have is replaced, never dropped: a list becomes quick replies, a caption a message of its "
               "own, *bold* plain text, a long text several messages, a file Instagram does not take its address. "
               "bot.test_message(\"menu\", channel=Channel.INSTAGRAM).fallbacks and technas run . --message menu --channel "
               "instagram list what changes for one reply. Not there: voice calls, @bot.on_status, referral links, "
               "the limits by country. Telegram only allows its own Stars for digital goods: never write a price or a payment link "
               "by hand there (bot.test_message refuses the reply, Technas hides the link); see sales. technas handback and technas profile take that id. Nothing leaves after the 24 hours that follow the last "
               "message of the person, as on WhatsApp. Technas Chat: Channel.TECHNAS_CHAT in channels, same code; message.sender "
               "is the account of the person (tc- then a UUID), message.country is None, no 24-hour window, no @bot.on_status, "
               "no calls. Groups there: bot.group_chats() once, then message.group (a GroupChat: id, name, size, addressed) "
               "says where a message was written; the bot receives only what names it (Addressed.MENTION), answers one of "
               "its messages (Addressed.REPLY) or taps one of its buttons (Addressed.CHOICE); None in private. In a group "
               "(0.94.0): message.group.sender_is_admin and message.group.can_reach_privately are said by Technas; "
               "reply.privately(notice=\"…\") sends what the reply holds so far in private to the person who just wrote "
               "(the code never names anyone; what is chained after it goes to the group; reply.audiences holds "
               "Audience.GROUP, Audience.PRIVATE or Audience.SENDER per part); reply.only_to_sender() (0.97.0) shows it IN "
               "the group to that person only, nobody else receives it (it leaves in private when "
               "message.group.can_show_to_sender is not True); Reply.choices(\"…\", a=\"A\", silent=True) makes silent "
               "buttons: choosing one writes nothing in the group; Reply.close_group() and Reply.open_group() (an admin's turn) let "
               "the bot alone write in between; reply.keep(Handle(\"question-3\")) then ctx.update(Handle(\"question-3\"), "
               "Reply.text(\"…\")) replaces a posted message when ctx.can_update (Technas Chat only: refused in a try "
               "elsewhere, ignored in service), and the handler may then return None. Outside a group all of it is ignored "
               "without an exception: the same code serves WhatsApp. Try: bot.test_message(\"@bot\", "
               "channel=Channel.TECHNAS_CHAT, group=GroupChat(name=\"Classe B1\", size=12, sender_is_admin=True, "
               "can_reach_privately=True)), then turn.reply.private, turn.reply.group, turn.updates. Channel.CALL is "
               "never the channel of a message: it is the one of a reminder (due.channel) or a return address "
               "(result.channel) played while the person is still on the call that asked it.",
    "sales": "Take a payment (technas.sales): bot.sell(Product(\"exam\", \"Mock exam\", stars=77), Product(\"book\", \"Workbook\", "
             "kind=Kind.OBJECT), support=\"help@example.com\", terms=\"https://example.com/terms\"), then return "
             "ctx.sales.request(\"exam\", data={…}).reply. Digital: Telegram Stars on Telegram, refused on WhatsApp, Instagram and "
             "Messenger. Object or appointment: Technas Pay everywhere, with payment=ctx.technas.pay.payments.create(…). .ok False: "
             ".reason is a RefusalReason and .reply a sentence without a price; never work around it with a link, never declare a "
             "digital product as an object. @bot.on_paid receives a Sale once per payment in Stars (.id, .product, .title, .stars, "
             ".data): deliver there; @bot.on_refunded when it is given back. Pack(100, cfa=500, stars=77) sells credits there. "
             "Test: bot.test_message(\"buy\", channel=Channel.TELEGRAM), bot.test_paid(\"exam\"), bot.test_refunded(\"exam\"). Outside: "
             "t.functions.sales.get, open, close, history, receipt, refund. Off until Technas opens Stars for the account and the "
             "owner calls open. Stars (XTR) are never euros received.",
    "account": "One person on several channels: bot.link_accounts() (two channels at least), then ctx.account.propose_link() in an "
               "answer to a written message. Technas sends the code, checks it on the other channel, asks to confirm and tells the "
               "first one: never write a code yourself. Read ctx.account.linked and ctx.account.id (acc_..., the same on every linked "
               "channel, a key for your database); ctx.account.manage() shows the screen of Technas (linked channels, link "
               "another, unlink each): one line, prefer it. ctx.account.unlink() leaves now; unlink(Channel.TELEGRAM) removes "
               "another channel and unlink_all() all the others, after a confirmation. @bot.on_account_change receives "
               "AccountChange (.kind linked, unlinked or cancelled, .channel, .account_id, .sender), once per conversation: "
               "update your database, return None. ctx.account.available False means not opened by "
               "Technas, or not readable now, never not linked: say nothing about accounts. Profile and state stay those "
               "of each channel; the credits of bot.credits become ONE balance 24 hours after the link (ctx.credits.shared, "
               "Credits(shared=False) to keep one per channel; your own balance: technas.credits.AccountBalance). bot.test_linking() plays the whole journey here (technas.linking, for tests only).",
    "files": "A bot can be several files and folders: the whole folder is packed, and technas run finds them the same "
             "way. Python: put a folder next to bot.py and import it (from boutique.livraison import delivery_fees). "
             "Node: import your files with a relative path (import { x } from \"./boutique/livraison.mjs\"). "
             "technas init --more shows it.",
    "terminal": "In a terminal the command draws: colours, live steps, a conversation for run and invoke (a "
                "message: Test › … then Bot › …; a file received: Test › [image photo.jpg · 120.4 KB] caption; a file "
                "sent: Bot › [image] https://… with its caption under it; a place: Test › [location 6.13, 1.22]; "
                "`replying to <id>` under a message that quotes another one; a call: Caller › … then Bot (voice) › … (keys typed: Caller › keys 1234 #), the WhatsApp messages asked for "
                "as Bot › …, then `hangs up` or the hand-off, and its end: Call ended · reason · 95 s · 6 turns; a step "
                "into the AI: AI › name(key=value) then ✓ allowed, ✗ denied · reason or ! replaced · key=value, and "
                "`left to the Technas AI`, `sent as it is` or `the Technas handover is sent` when the bot lets Technas "
                "do; under a hand-off, `handed to your team · in production the bot then stays silent for this person "
                "for 2 hours (or the silence of the team), or until: technas handback +<number>`, then `no team declared: the account owner is told by e-mail` for a bot "
                "without team). technas check ends on a table, with the rows calls, ai, instructions (yes, never the text) "
                "and media for a bot that has them, and the row team (the address told at each hand-off, or `none declared: the account owner is told by e-mail "
                "at each hand-off; declare Team(email=…) for the box your team reads`). Colours are cut "
                "by --json (always), TECHNAS_PLAIN=1 (also nothing that moves and no closing joke), --no-color, NO_COLOR, "
                "TERM=dumb, CI, and when the output is not a terminal; FORCE_COLOR=1 forces them. run and invoke take "
                "--raw: the answer of the code alone, as JSON.",
}

STEPS = [
    {"do": "Create the bot (never replaces a file; alone in a terminal it asks the name, the language and the model; "
           "--more writes every case, commented, with its tests: `technas init --more` creates mon_bot_exhaustif; "
           "--menu writes a menu with a sub-menu and its tests)",
     "command": "technas init suivi_commande"},
    {"do": "Write your logic in bot.py with Bot, Reply, @bot.on_message, @bot.tool (and, when you need them, the voice "
           "calls and the steps into the Technas AI: sections 5 and 6)", "command": None},
    {"do": "Play it on your machine: no key, no deploy (a file: --media ./photo.jpg; a quote: --reply-to ID; a "
           "place: --location 6.13,1.22)", "command": "technas run suivi_commande --message \"42\""},
    {"do": "Or talk with it in the terminal, as on WhatsApp, until Ctrl-C", "command": "technas chat suivi_commande"},
    {"do": "Verify everything deploy verifies, without sending anything", "command": "technas check suivi_commande"},
    {"do": "Connect this machine to your app: in the Console (Developers › Keys), copy the line shown and paste it. "
           "Its code changes every 30 seconds and works once; it is not your secret. A new key, named after this "
           "machine, is kept in ~/.technas/credentials.json, readable by you alone (technas logout revokes it). "
           "In a CI or on a server, set the variable instead, and it always wins: export TECHNAS_SECRET=tps_test_…",
     "command": "technas login 4821-7391-0264"},
    {"do": "Put it in service, as a new version", "command": "technas deploy suivi_commande"},
    {"do": "Set the secrets the code reads with ctx.secret (the value on standard input, never an argument)",
     "command": "technas secrets set suivi_commande CLE_API < cle.txt"},
    {"do": "Run the version in service once, as if a person wrote to it", "command": "technas invoke suivi_commande --message \"42\""},
    {"do": "Put the bot in a WhatsApp flow, in a step that waits for free text: reply_with_function(\"suivi_commande\") "
           "(your code answers) or ai_with_functions(\"suivi_commande\") (the AI calls your tools)", "command": None},
    {"do": "Watch the last runs (--follow: as they come, a look every 2 seconds)", "command": "technas logs suivi_commande -n 20"},
    {"do": "Give a version to your team first, production not moving (then: technas promote suivi_commande --from internal)",
     "command": "technas deploy suivi_commande --track internal"},
    {"do": "Go back when a version misbehaves", "command": "technas rollback suivi_commande"},
    {"do": "See who the bot handed over to your team (then give a conversation back: technas handback <number>)",
     "command": "technas handoffs"},
    {"do": "See the phone numbers your bot answers calls on", "command": "technas phone"},
]

EXAMPLE = '''from technas.bot import Bot, Choice, Context, Language, Message, Reply, Timezone

bot = Bot("suivi_commande", fallback="Un conseiller vous répond dans un instant.", timeout=3,
          timezone=Timezone.AFRICA_LOME, language=Language.FR)
YES, NO, ORDER = "oui", "non", "order"                      # the ids of the buttons and a name of the memory, written once

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if not message.text.isdigit():
        return Reply.text("Bonjour ! Écrivez votre numéro de commande.")
    ctx.state[ORDER] = message.text                         # remembered for the next message
    return (Reply.text(f"Commande {message.text} : en préparation.")
            .link("Suivre ma commande", button="Ouvrir", url=f"https://example.com/c/{message.text}")
            .choices("On vous la livre ?", Choice(YES, "Oui"), Choice(NO, "Non")))

@bot.on_choice(YES)
def delivery(message: Message, ctx: Context) -> Reply:
    return Reply.text(f"C'est noté pour la commande {ctx.state.get(ORDER)}.")

@bot.on_media                                               # a photo, a voice note, a video, a document
def received(message: Message, ctx: Context) -> Reply:
    data = message.media.download()                         # its bytes, as long as its link lives (15 minutes)
    return Reply.text(f"Bien reçu : {len(data) // 1024} Ko.").quote(message)   # answers that very message

@bot.tool
def etat_commande(numero: str, ctx: Context) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {"numero": numero, "etat": "en préparation"}

handle = bot.handle      # Technas calls handle(event, ctx): keep this line
'''

EXAMPLE_CALLS = '''from typing import Optional

from technas.bot import (AiReply, Bot, CallEnd, CallKeys, CallStart, CallTurn, Context, Decision, Message, Reply, Say,
                         ToolCall)

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")
bot.instructions("Vouvoie toujours. Ne parle jamais de la concurrence.")    # ADDED to the rules of the Technas AI

@bot.on_call_start
def pick_up(call: CallStart, ctx: Context) -> Say:
    return Say("Bonjour, ici la boutique. Je vous écoute.")

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    if "conseiller" in turn.text.lower():
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()
    if "au revoir" in turn.text.lower():
        return Say("Merci, à bientôt.").hangup()
    return (Say("Votre commande part demain.").text("Le suivi de votre commande :")
            .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))

@bot.on_call_keys
def keys_typed(entry: CallKeys, ctx: Context) -> Say:          # entry.keys: "1234", without the # that ended it
    if entry.keys == "0":
        return Say("Je préviens l'équipe, on vous rappelle.").handoff()
    return Say(f"La commande {entry.digits} part demain.")

@bot.on_call_end
def after_call(call: CallEnd, ctx: Context) -> Optional[Reply]:
    return Reply.text(f"Merci pour votre appel ({call.duration} s).")

@bot.before_reply
def before(message: Message, ctx: Context) -> Optional[Reply]:      # None: the Technas AI answers
    if message.text.strip().lower() == "horaires":
        return Reply.text("Ouvert de 8 h à 18 h.")
    return None

@bot.on_tool_call
def guard(call: ToolCall, ctx: Context) -> Optional[Decision]:
    if call.tool == "rembourser" and call.arguments.get("montant", 0) > 100:
        return call.deny("Un remboursement de plus de 100 est fait par une personne.")
    return call.allow()                  # or call.replace(montant=50): laid over what the AI chose; None allows

@bot.after_reply
def sign(reply: AiReply, ctx: Context) -> Optional[str]:            # None: sent unchanged
    return reply.text + "\\n\\nBoutique Awa"

@bot.on_unknown
def unknown(message: Message, ctx: Context) -> Optional[Reply]:     # None: the hand-off of Technas
    return Reply.text("Je note votre question.").handoff("Un conseiller vous écrit.")

handle = bot.handle
'''

EXAMPLE_CALLS_AI = '''from technas.bot import Bot, Calls

bot = Bot("accueil", calls=Calls.AI, timeout=5)
bot.instructions("Vouvoie toujours. Ne promets jamais une date de livraison.")


@bot.tool
def etat_commande(numero: str) -> dict:
    """L'état d'une commande, par son numéro.

    numero: Le numéro de la commande
    """
    return {"numero": numero, "etat": "expédiée"}


handle = bot.handle
'''

EXAMPLE_CALL_VIDEO = '''from typing import Optional

from technas.bot import Bot, CallTurn, CallVideo, Context, Say

bot = Bot("surveillant", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Le test continue. Répondez à la question à l'écran.")

@bot.on_call_video(every=5)                      # an image of the camera every 5 seconds, in a video call only
def watch(image: CallVideo, ctx: Context) -> Optional[Say]:
    looking = candidate_looks_at_the_screen(image.data)       # image.data: the bytes of a JPEG; your own check
    ctx.state["away"] = 0 if looking else ctx.state.get("away", 0) + 1
    ctx.log("call", image.id, "image at", image.at, "looking:", looking)     # never the image itself
    if ctx.state["away"] >= 3:
        return Say("Vous avez quitté l'écran trop longtemps. Le test s'arrête ici.").hangup()
    if not looking:
        return Say("Merci de regarder votre écran pendant le test.")
    return None                                  # the usual case: nothing to say, the call goes on

def candidate_looks_at_the_screen(jpeg: bytes) -> bool:
    return bool(jpeg)                            # put your own detection here

handle = bot.handle
'''

EXAMPLE_CALL_CAMERA = '''from typing import Optional

from technas.bot import Bot, CallCamera, CallTurn, Context, Say

bot = Bot("surveillant", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Le test continue. Répondez à la question à l'écran.")

@bot.on_call_camera                              # the caller turned the camera off, or back on
def camera_changed(camera: CallCamera, ctx: Context) -> Optional[Say]:
    ctx.log("call", camera.id, "camera on:", camera.on, "at", camera.at)
    if not camera.on:
        return Say("Merci de rallumer votre caméra pour continuer le test.")
    return None                                  # back on: nothing to say, the call goes on

handle = bot.handle
'''

EXAMPLE_CALL_MICROPHONE = '''from typing import Optional

from technas.bot import Bot, CallMicrophone, CallTurn, Context, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Je note. Autre chose ?")

@bot.on_call_microphone                          # the caller muted the microphone, or opened it again
def microphone_changed(microphone: CallMicrophone, ctx: Context) -> Optional[Say]:
    ctx.log("call", microphone.id, "microphone open:", microphone.on, "at", microphone.at)
    if not microphone.on:
        return Say("Je ne vous entends plus : rouvrez votre micro quand vous voulez.")
    return None                                  # open again: nothing to say, the call goes on

handle = bot.handle
'''

EXAMPLE_CALL_INTERRUPTED = '''from typing import Optional

from technas.bot import Bot, CallInterrupted, CallTurn, Context, Say

bot = Bot("accueil", fallback="Un instant, je vous passe quelqu'un.")

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    if ctx.state.get("cut_off", 0) >= 3:         # cut off three times: say less
        return Say("Je note.")
    return Say("Je note votre demande et je vous rappelle les horaires. Autre chose ?")

@bot.on_call_interrupted                         # the caller cut the assistant off, by speaking or with a key
def cut_off(interrupted: CallInterrupted, ctx: Context) -> Optional[Say]:
    ctx.log("call", interrupted.id, "cut off at", interrupted.at)
    ctx.state["cut_off"] = ctx.state.get("cut_off", 0) + 1
    return None                                  # the caller speaks: what they say comes in on_call_speech

handle = bot.handle
'''

EXAMPLE_CALL_SHOW = '''from technas.bot import Bot, CallTurn, Context, Say

bot = Bot("quiz", fallback="Un instant, je vous passe quelqu'un.")
bot.call_show()                                  # this bot shows images in its video calls

QUESTION = "https://example.com/quiz/question-3.png"

@bot.on_call_speech
def answer(turn: CallTurn, ctx: Context) -> Say:
    if not turn.can_show:                        # an audio call, WhatsApp, a phone number: say it instead
        return Say("Question 3 : quelle est la capitale du Togo ?")
    if "lomé" in turn.text.lower():
        return Say("Bravo, c'est Lomé.").show(None)                  # the face of the assistant comes back
    return Say("Regardez la question 3.").show(QUESTION, seconds=60)  # stays 60 seconds, or until the next one

handle = bot.handle
'''

EXAMPLE_CALL_CANVAS = '''from technas.bot import Bot, CallTurn, Context, Say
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
'''

EXAMPLE_CANVAS = '''from technas.bot import Say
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
'''

EXAMPLE_CALL_STREAM = '''import json
import urllib.request

from technas.bot import Bot, CallStart, CallTurn, Context, Say

bot = Bot("ecoute", fallback="Un instant, je vous passe quelqu'un.", network=["api.example.com"])
bot.call_stream(audio=True, video=True, fps=5)   # announce="…" is added after the sentence of Technas

@bot.on_call_start
def greet(call: CallStart, ctx: Context) -> Say:
    if call.stream is not None:                  # url, secret, audio, video, fps: for YOUR server
        handed = json.dumps({"call": call.id, "url": call.stream.url, "secret": call.stream.secret}).encode()
        request = urllib.request.Request("https://api.example.com/calls", handed,
                                         {"Content-Type": "application/json", "Authorization": "Bearer " + ctx.secret("API_KEY")})
        urllib.request.urlopen(request, timeout=2).close()
    return Say("Bonjour, je vous écoute.")

@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("Je note. Autre chose ?")

handle = bot.handle
'''

EXAMPLE_STREAM_READER = '''import asyncio

from technas.stream import Audio, Camera, Interrupted, Microphone, Video, connect      # pip install "technas[stream]"


async def follow(url: str, secret: str) -> None:              # what your bot handed over, for one call
    seconds, images = 0.0, 0
    async with connect(url, secret) as stream:                # the secret goes in Authorization: Bearer
        rate = stream.format.audio.rate if stream.format.audio else 16000
        async for frame in stream:
            if isinstance(frame, Audio):
                seconds += len(frame.pcm) / 2 / rate          # frame.pcm: 16-bit PCM, mono, 16 kHz, 20 ms
            elif isinstance(frame, Video):
                images += 1                                   # frame.jpeg: one whole JPEG
            elif isinstance(frame, Camera):
                print("camera on" if frame.on else "camera off", "at", frame.at_ms, "ms")
            elif isinstance(frame, Microphone):          # muted: no sound comes until it is open again
                print("microphone open" if frame.on else "microphone muted", "at", frame.at_ms, "ms")
            elif isinstance(frame, Interrupted):         # the caller cut the assistant off: stop what you send
                print("cut off at", frame.at_ms, "ms")
    print(f"call over: {seconds:.1f} s of sound, {images} images")
'''

EXAMPLE_STREAM_SENDER = '''import asyncio

from technas.stream import StreamError, connect               # pip install "technas[stream]"


async def talk(url: str, secret: str, pcm: bytes) -> None:    # pcm: 16-bit PCM, mono, 16 kHz, any length
    async with connect(url, secret) as stream:
        if stream.format.send.audio is None:                  # not declared by the bot, or not granted for this call
            return
        try:
            await stream.send_audio(pcm)                      # cut in frames of 20 ms, sent at the pace of a call
        except StreamError as error:                          # error.code: not_granted, invalid_frame, closed
            print("not sent:", error.code)
        # The caller cuts in: the task that reads receives an Interrupted frame, and Technas has already dropped
        # the sound not played yet. Cancel this send_audio there. With interruptible=False the sound keeps
        # playing, and `await stream.flush()` from that task drops it.
'''

CALLS = {
    "summary": "The same bot answers the voice calls placed to your WhatsApp numbers: it returns what the voice says.",
    "status": "Voice calls are opened account by account by Technas. Until yours is open, no call reaches the bot: "
              "write and try the handlers with bot.test_call_…, `technas run --call-speech` and `technas invoke`, "
              "then ask Technas to open calls on your number.",
    "modes": {
        "summary": "Two ways to answer the phone. Bot(name, calls=Calls.CODE), or nothing: your code answers each turn, "
                   "with @bot.on_call_speech. Bot(name, calls=Calls.AI): our AI leads the call with the tools of the bot "
                   "(@bot.tool) and its instructions (bot.instructions).",
        "choose": [
            {"mode": "Calls.CODE", "when": "every sentence must be yours: a script, a menu, a fixed path"},
            {"mode": "Calls.AI", "when": "the caller asks freely and the answer is in your tools: an order, a price, a slot"},
        ],
        "example": EXAMPLE_CALLS_AI,
        "rules": [
            "The tools are declared once, for writing and for voice: the same @bot.tool, called with the same checked "
            "arguments.",
            "The same guard runs: @bot.on_tool_call decides before each tool call. During a call, call.text is what the "
            "caller just said.",
            "bot.instructions are ADDED to the instructions of Technas for the voice, as in writing. They never replace them.",
            "A link a tool returns leaves on WhatsApp during the call.",
            "Our AI hands the caller to your team by itself when it cannot help.",
            "@bot.on_call_start (your greeting) and @bot.on_call_end stay possible. @bot.on_call_speech is refused with "
            "Calls.AI: nobody would call it.",
            "A call is paid from the AI credits of the account, as in writing, and stops at the same daily ceiling. When "
            "the AI of the account is off or its credits are spent, the voice says the fallback of the bot and hangs up, "
            "and your team is told as for a failure.",
            "@bot.on_call_keys stays possible: your code answers the keys the caller presses, and our AI says your sentence.",
            "@bot.on_call_video stays possible too: in a video call your code sees the images of the camera.",
            "@bot.on_call_camera too: your code is told when the caller turns the camera off or back on.",
            "@bot.on_call_microphone too: your code is told when the caller mutes the microphone or opens it again.",
            "@bot.on_call_interrupted too: your code is told when the caller cuts the assistant off.",
            f"The same {_bot.MAX_CALL_TOOLS} tools at most as in writing (plus our hand-off to your team), at least one "
            "tool or instructions, "
            f"{_bot.MAX_TOOL_TIMEOUT} seconds per tool, {_bot.MAX_CALL_TOOL_CALLS} tool calls per call (past it, our AI "
            "answers with what it has).",
            "On your machine a tool is played with `technas run . --tool NAME --arg KEY=VALUE`, or bot.test_tool(name, "
            "…). The voice itself is not simulated.",
            "`technas check` and `technas deploy` say who answers, in the row `calls`.",
        ],
    },
    "handlers": [
        {"decorator": "@bot.on_call_start", "receives": "a CallStart", "returns": "a Say or a str",
         "note": f"The greeting: one sentence of {_bot.MIN_GREETING} to {_bot.MAX_GREETING} characters. Optional: without "
                 "it, Technas says a default greeting."},
        {"decorator": "@bot.on_call_speech", "receives": "a CallTurn", "returns": "a Say or a str",
         "note": f"What the voice answers to what the caller just said: 1 to {_bot.MAX_SAY} characters, never nothing. "
                 f".text(…), .link(…), .image(…), .document(…), .audio(…) and .video(…) send up to {_bot.MAX_CALL_MESSAGES} WhatsApp messages to the caller during the "
                 "call; .hangup() and .handoff() end the call."},
        {"decorator": "@bot.on_call_keys", "receives": "a CallKeys", "returns": "a Say or a str",
         "note": f"What the voice answers to the keys the caller typed: entry.keys (0-9 and *, in order, without the # "
                 f"that ended the entry), entry.end (KeysEnd.TERMINATOR for #, KeysEnd.TIMEOUT after {_bot.KEYS_TIMEOUT} "
                 f"seconds without a key, KeysEnd.MAX at {_bot.MAX_KEYS} keys) and entry.digits. The same Say as "
                 "@bot.on_call_speech. Needs @bot.on_call_speech, or calls=Calls.AI. Without it, the keys reach nobody. "
                 "Never log entry.keys: it may be a code."},
        {"decorator": "@bot.on_call_video", "receives": "a CallVideo", "returns": "None, a Say or a str",
         "note": "An image of the camera of the caller, in a VIDEO call only (never an audio one), on a channel that "
                 "carries the camera: Technas Chat today. The person agreed before the call that the bot sees their "
                 "camera. image.data (the bytes of a JPEG), image.width, image.height, image.at (seconds since the call "
                 f"started). @bot.on_call_video(every={_bot.VIDEO_EVERY}): seconds between two images, "
                 f"{_bot.MIN_VIDEO_EVERY} to {_bot.MAX_VIDEO_EVERY} ({_bot.VIDEO_EVERY} when you set nothing). One image "
                 "at a time: while your function has not returned, the next image is skipped. Return None (the usual "
                 "case), a Say (the voice says the sentence) or Say(…).hangup(); nothing else (no hand-off, menu, live "
                 "talk, file or written message). Needs @bot.on_call_speech, or calls=Calls.AI. The image is personal "
                 "data: never log it, never keep it in ctx.state, do not keep it longer than you need."},
        {"decorator": "@bot.on_call_camera", "receives": "a CallCamera", "returns": "None, a Say or a str",
         "note": "The caller turned the camera off, or back on, in a VIDEO call: camera.on (True: back on; False: "
                 "turned off) and camera.at (seconds since the call started). It is not a turn of the conversation. "
                 "Return None, a Say (the voice says the sentence) or Say(…).hangup(); nothing else (no hand-off, "
                 "menu, live talk, file or written message). Needs @bot.on_call_speech, or calls=Calls.AI; it does "
                 "not need @bot.on_call_video."},
        {"decorator": "@bot.on_call_microphone", "receives": "a CallMicrophone", "returns": "None, a Say or a str",
         "note": "The caller muted the microphone, or opened it again, in any call, audio or video: microphone.on "
                 "(True: open again; False: muted) and microphone.at (seconds since the call started). It is not a "
                 "turn of the conversation. Return None, a Say (the voice says the sentence) or Say(…).hangup(); "
                 "nothing else (no hand-off, menu, live talk, file or written message). Needs @bot.on_call_speech, "
                 "or calls=Calls.AI; it needs nothing of the camera."},
        {"decorator": "@bot.on_call_interrupted", "receives": "a CallInterrupted", "returns": "None, a Say or a str",
         "note": "The caller cut the assistant off, by speaking over it or with a key, in any call: interrupted.at "
                 "(seconds since the call started). It is a moment, not a state, and not a turn of the "
                 "conversation: what the caller says comes after, in @bot.on_call_speech. Return None (the usual "
                 "case), a Say (the voice says the sentence) or Say(…).hangup(); nothing else (no hand-off, menu, "
                 "live talk, file or written message). Needs @bot.on_call_speech, or calls=Calls.AI; it needs "
                 "neither the camera nor bot.call_stream."},
        {"decorator": "@bot.on_call_stream", "receives": "a CallStreamChange", "returns": "None, a Say or a str",
         "note": "Your server connected to the live stream of the call, left it, another client was refused, or a "
                 "person of the call stopped it: change.state (CallStreamState), change.reason (CallStreamEnd), "
                 "change.duration, change.resumed. Technas ALWAYS tells the caller first, with its own sentence; what "
                 "you return comes after. change.stream.close() ends the stream; so do call.stream.close() and "
                 "turn.stream.close() in the other handlers of a call. Needs bot.call_stream(…)."},
        {"decorator": "@bot.on_call_end", "receives": "a CallEnd", "returns": "a Reply, a str or None",
         "note": f"After the call: up to {_bot.MAX_CALL_MESSAGES} texts, links and files sent to the caller on WhatsApp, or "
                 "nothing. No choices, no hand-off."},
    ],
    "honest": [
        "The voice is a model that says what the bot returns: it may rephrase a word. There is no word-for-word mode.",
        "There is no transfer of the call to a phone. Say(…).handoff() says the sentence, ends the call, and tells your "
        "team as a written hand-off does (the e-mail to Team(email=…), then the bot silent in writing for this "
        "person: see Handoff in section 2): say in the sentence that someone calls or writes back.",
        "There is no silence event during a call. A long silence ends the call, and arrives in @bot.on_call_end with "
        "the reason \"silence\".",
        "One bot per account answers calls: a second bot with a call handler is refused at deploy.",
        "@bot.on_call_start, @bot.on_call_keys, @bot.on_call_video, @bot.on_call_camera or @bot.on_call_end without @bot.on_call_speech is refused: nobody would "
        "answer the caller "
        "(except with calls=Calls.AI: our AI answers).",
        "ctx.state is the same memory as for written messages (same person, same 4,096 bytes, one day). A call opens "
        "the 24 hours in which the bot may write to the caller on WhatsApp.",
        "Technas ends a call that lasts too long, with the reason \"limit\".",
        "A call on a real phone number reaches the same four handlers: call.channel is Channel.PHONE (Channel.WHATSAPP "
        "for a WhatsApp call, Channel.TECHNAS_CHAT for a call in Technas Chat). Nothing is declared in "
        "Bot(channels=[…]). There, call.sender is the number of the caller, digits only, or tel-anonyme-… when the "
        "number is hidden; nothing can be written to the person during the call (no text, link or file); Technas "
        "itself says that an automatic assistant is speaking, after your greeting. t.phone.numbers.list() and "
        "technas phone give the numbers of the account (Technas gives a number to an account for now). Try it: "
        "bot.test_call_start(channel=Channel.PHONE).",
        "A key is confirmed by a short sound as soon as it is taken, before your code is called: "
        "bot.keypad(Keypad(max_keys=1, sound=KeySound.SOFT)) chooses it (KeySound.CLICK by default, SOFT, RISING, "
        "NONE for no sound). Keypad(max_keys=1): the entry reaches @bot.on_call_keys at the first key.",
        "A call starts with a short jingle (2.5 seconds at least) and a soft music covers a slow turn. "
        "Say(\"…\").without_sounds() in @bot.on_call_start removes both for this call: it starts with your "
        "sentence, about 1.5 seconds sooner, and a slow turn is silent (say a waiting sentence yourself).",
        "A menu with sub-menus is declared once, for writing and for calls: from technas.menus import MenuTree, Option; "
        "bot.menu(MenuTree(\"Que faire ?\", Option(\"Nos horaires\", hours), Option(\"Mes commandes\", MenuTree(\"Laquelle ?\", "
        "Option(\"La dernière\", last, after_silence=5), Option(\"Une autre\", other)))), calls=True). Settings: "
        "calls=CallSettings(spoken=True, silence=15). Record the menus in a voice: technas menus record . --dry-run.",
        "A menu is an object: MENU = Menu(\"Bienvenue.\", MenuChoice(\"1\", \"le test\"), MenuChoice(\"3\", "
        "\"la conversation\", words=(\"parler\",)), repeat=\"9\"). Return MENU.say(); read the choice with "
        "MENU.choice(entry) in @bot.on_call_keys. Technas announces the choice at once, says a waiting sentence if "
        "your code is still working, and reads the menu again on a key that is no choice, without calling your code.",
        "The caller may SAY a choice of a Menu (its number in French, English, German or Spanish, its label, or one "
        "of its words): it reaches @bot.on_call_keys like the key, with entry.spoken true. Anything else said during "
        "the reading is ignored. The menu ends with the next thing the bot says: return MENU.say() again to stay in it.",
        "Personas: bot.personas(Persona(\"camille\", \"Camille\", tone=\"Warm.\", voice=Voice.CEDAR, pace=0.8, "
        "warmth=Warmth.WARM), …, default=\"camille\"). Technas adds the tone of the person's persona after the "
        "instructions and uses its voice, pace and warmth for the call, chosen when the call is answered. "
        "bot.persona_menu(\"…\").say() offers them on a call, bot.persona_for_key(entry.keys) reads the key, "
        "ctx.persona = persona.id keeps the pick (it counts from the next call; bot.personas(…, live=True) changes "
        "the way of speaking at once). Persona(…, manner=\"…\") writes the way of speaking in your words.",
        "bot.preload(Preload(\"memory\", by=\"student\")): Technas reads the caller's documents while the call "
        "opens; ctx.preloaded(\"memory\") gives them in a call handler, or None (then read ctx.db).",
        "Menu(…, say_labels=True): the menu invites the caller to SAY the name of a choice (« Dites « le bilan », ou "
        "faites le 2. »), better heard on the phone than \"un\". Put the short ways to say it in "
        "MenuChoice(…, words=(\"bilan\",)). Keys and numbers are accepted as before. Off by default.",
        "Menu(…, second_listen=True): a short word that matched no choice is heard once more, in the language of "
        "the menu.",
    ],
    "reasons": {"hangup": "the caller hung up", "silence": "nobody spoke for a long time", "bot": "Say(…).hangup()",
                "handoff": "Say(…).handoff()", "limit": "the longest call was reached", "error": "the bot failed twice in a row"},
    "fallbacks": [
        {"when": "@bot.on_call_start crashes, is too slow or answers wrong", "then": "the voice says the default greeting "
         "of Technas (\"Bonjour, je vous écoute.\", or its English version for the dialling code), and the call goes on"},
        {"when": "@bot.on_call_speech or @bot.on_call_keys crashes, is too slow or answers wrong",
         "then": "the voice says the fallback of the bot (Bot(fallback=…)), and the call goes on"},
        {"when": "@bot.on_call_speech or @bot.on_call_keys fails twice in a row",
         "then": "the voice says the fallback and hangs up; @bot.on_call_end receives the reason \"error\""},
        {"when": "@bot.on_call_end crashes or is too slow", "then": "nothing is sent: the call is already over"},
    ],
    "video": {
        "summary": "In a video call, @bot.on_call_video gives your code an image of the camera of the caller at a "
                   "regular interval: a bot that checks a candidate stays in front of the screen during a test.",
        "example": EXAMPLE_CALL_VIDEO,
        "manifest": {"evenements": ["call.speech", "call.video"], "camera": {"intervalle_s": 5}},
        "rules": [
            "A video call only, on Technas Chat today; the person agreed before the call that the bot sees their camera.",
            "One image at a time: the next one is skipped while your function has not returned.",
            "The image is personal data: read it, decide, let it go. repr(image) never shows it.",
            "camera is absent from the manifest when you write @bot.on_call_video without every: an image every "
            f"{_bot.VIDEO_EVERY} seconds.",
        ],
    },
    "camera": {
        "summary": "In a video call, @bot.on_call_camera tells your code when the caller turns the camera off, or "
                   "back on: a bot that asks a candidate to turn the camera back on during a test.",
        "example": EXAMPLE_CALL_CAMERA,
        "manifest": {"evenements": ["call.speech", "call.camera"]},
        "rules": [
            "A video call only. camera.on is False when the caller turns the camera off, True when it is back on.",
            "It is not a turn of the conversation: nobody spoke. Most of the time the bot returns None.",
            "The manifest lists call.camera and carries nothing else for it; without it the event is not sent.",
        ],
    },
    "microphone": {
        "summary": "In any call, @bot.on_call_microphone tells your code when the caller mutes the microphone, or "
                   "opens it again: a bot that says it no longer hears the caller, or that waits without counting "
                   "the silence against them.",
        "example": EXAMPLE_CALL_MICROPHONE,
        "manifest": {"evenements": ["call.speech", "call.microphone"]},
        "rules": [
            "An audio call as well as a video call: it does not depend on call.video nor on call.camera. "
            "microphone.on is False when the caller mutes the microphone, True when it is open again.",
            "It is not a turn of the conversation: nobody spoke. Most of the time the bot returns None.",
            "While the microphone is muted the caller says nothing: no call.speech comes, and the live stream of "
            "the call carries no sound.",
            "The manifest lists call.microphone and carries nothing else for it; without it the event is not sent.",
        ],
    },
    "interrupted": {
        "summary": "In any call, @bot.on_call_interrupted tells your code when the caller cuts the assistant off, by "
                   "speaking over it or with a key: a bot that counts it, and says less to a caller in a hurry.",
        "example": EXAMPLE_CALL_INTERRUPTED,
        "manifest": {"evenements": ["call.speech", "call.interrupted"]},
        "rules": [
            "Each time the caller cuts off what the assistant was saying: its voice, a sentence of your bot, or "
            "the sound your server sends on the live stream. Never during the announcement of a call that is "
            "listened to.",
            "It is a moment, not a state: interrupted.at says when, and nothing else. It is not a turn of the "
            "conversation: what the caller says comes after, in call.speech. Most of the time the bot returns None.",
            "It depends neither on the camera nor on the live stream of the call. A server that reads that stream "
            "receives the same moment as an Interrupted frame.",
            "The manifest lists call.interrupted and carries nothing else for it; without it the event is not sent.",
        ],
    },
    "show": {
        "summary": "bot.call_show() lets the bot show an image in the video of a call, with what it answers: "
                   "Say(\"…\").show(url). No server and no stream: Technas fetches the image and shows it in place of "
                   "the face of the assistant. A quiz that shows its question, a shop that shows a product.",
        "status": "Not open on every Technas yet: where it is not, a bot that declares it is refused at deploy.",
        "example": EXAMPLE_CALL_SHOW,
        "manifest": {"evenements": ["call.speech", "call.show"]},
        "rules": [
            "bot.call_show(), once. Technas then says can_show in each event of a call (call.can_show, "
            "turn.can_show, entry.can_show, and on an image, the camera, the microphone, an interruption, a "
            "reminder played in the call): True in a video call on Technas Chat, False in an audio call, on "
            "WhatsApp and on a phone number.",
            "Say(\"…\").show(url) on any answer of a call but @bot.on_call_end: the image takes the place of the "
            "face of the assistant and STAYS until another .show(url) replaces it, .show(None) takes it away, "
            "or the call ends. Say.show(url) alone shows the image and says nothing.",
            f".show(url, seconds=n), a whole number from {_bot.MIN_SHOW_SECONDS} to {_bot.MAX_SHOW_SECONDS}: the "
            "image goes away by itself after n seconds and the face comes back. A new .show before that cancels "
            "the count. There is no pile: to bring an image back, show it again.",
            "url: a public https:// address, a domain name, port 443 (JPEG, PNG, WebP or GIF, 10 MB at most). The "
            "link ctx.media.put returns works. Technas fetches it (no redirect is followed), resizes it and shows "
            "it a moment after the sentence starts; an address it cannot read shows nothing, the call goes on, "
            "and the log of the bot says so. The address is never written in a log.",
            "Where can_show is False, .show(…) is ignored, without an error: the log of the bot says so. Test "
            "can_show to say the same thing in words, or to send the image by message instead.",
            "A bot whose server also sends images (bot.call_stream(send_video=True)): the images of the server "
            "come first while they arrive, the image shown comes back when they stop.",
            "Try it: bot.test_call_speech(\"…\", can_show=True).say.shown is the Show (url, seconds), False after "
            ".show(None), None when the answer changes nothing; the wire carries montrer.",
        ],
    },
    "canvas": {
        "summary": "The canvas: the bot describes the screen of a video call in typed objects and Technas draws it. "
                   "Say(\"…\").show(canvas) in place of an address. No picture to make, no font, no server: a "
                   "Canvas holds Text, Box, Circle, Image, Clock and Bar. A clock and a bar MOVE by themselves, "
                   "second after second, with nothing sent again.",
        "status": "Needs bot.call_show(), like an image. Not open on every Technas yet.",
        "example": EXAMPLE_CALL_CANVAS,
        "own": EXAMPLE_CANVAS,
        "rules": [
            "from technas.canvas import Canvas, Text, Box, Circle, Image, Clock, Bar, and the constants Align, "
            "Weight, Fit, ClockFormat, Shown. Objects and constants only: a dict or a free string is refused "
            "with what to write (ReplyError). An object is checked when it is built, a position when its Canvas "
            "is built.",
            f"Canvas(width, height, background=\"#000000\", items=[…]): {_canvas.MAX_CANVAS_SIDE} × "
            f"{_canvas.MAX_CANVAS_SIDE} by default, each side even, from {_canvas.MIN_CANVAS_SIDE} to "
            f"{_canvas.MAX_CANVAS_SIDE}. The objects are drawn in the order of the list, the last one on top. "
            f"At least {_canvas.MIN_CANVAS_ITEMS} object (for a plain screen, one Box of the size of the canvas), "
            f"{_canvas.MAX_CANVAS_ITEMS} objects at most, {_canvas.MAX_CANVAS_IMAGES} images, "
            f"{_canvas.MAX_CANVAS_MOVING} clocks and bars, {_canvas.MAX_CANVAS_BYTES} bytes once written. "
            "x and y are whole numbers of points from the top left corner; a color is \"#RRGGBB\".",
            f"Text(text, x=, y=, size=32, color=\"#FFFFFF\", weight=Weight.SEMIBOLD, align=Align.LEFT, width=None, "
            f"max_lines=1, min_size=None): {_canvas.MAX_CANVAS_TEXT} signs at most. A text that may be long takes "
            "width= (its room), max_lines= and min_size=: Technas wraps it, shrinks it down to min_size, then cuts "
            "it with an ellipsis. Never place two texts side by side by guessing where the first one ends: give "
            "each its width, or anchor one LEFT and the other RIGHT. align says which point x is: the left edge, "
            "the center or the right edge of the text.",
            "Box(x=, y=, width=, height=, color=, radius=0), Circle(x=, y=, radius=, color=) with x and y its "
            f"center and a radius from {_canvas.MIN_CIRCLE_RADIUS} to {_canvas.MAX_RADIUS}, Image(url, x=, y=, width=, height=, fit=Fit.CONTAIN, radius=0) with the same address rules "
            "as .show(url).",
            "Clock.remaining(seconds, x=, y=, …) counts down from seconds (1 to 3600) and stops at zero; "
            "Clock.elapsed(start=0, x=, y=, …) counts up from start. format=ClockFormat.MINUTES writes 00:05, "
            "ClockFormat.SECONDS writes 5 s (Technas draws the unit next to the number), ClockFormat.NUMBER "
            "writes 5 alone. Put the label in its own Text, never in the clock.",
            "Bar.remaining(seconds, x=, y=, width=, height=, color=, track=, radius=0, elapsed=0) empties in "
            "seconds; Bar.elapsed(…) fills. alert_below=7, alert_color=\"#F26D5B\" (both, or neither), on a clock "
            "or a bar: the color changes under 7 seconds.",
            "The clocks and bars start when Technas shows the canvas. Say(\"…\").show(canvas, seconds=n) takes the "
            "whole canvas away after n seconds, like an image; .show(None) too.",
            "ExamQuestion(number=, total=, text=, choices=[2 to 4 answers], shown=Shown.TEXT, seconds=None, "
            "elapsed=None, picture=None, write_choices=False, style=ExamStyle(), labels=ExamLabels.FRENCH) and "
            "ExamPanel(title, lines) are screens already laid out: give one to .show(…). seconds: the time to "
            "answer (a clock in seconds under « Il reste » and a bar, in alert under 7 s), None for none. elapsed: "
            "the seconds since the start of the exam (a clock that goes on), None for none.",
            "Shown.TEXT writes the question and each answer next to its key. Shown.LISTEN writes NOTHING of the "
            "question nor of the answers, only the keys: the voice says them. Shown.PICTURE shows picture= (an "
            "https address or an Image) and the keys, and the answers under it with write_choices=True.",
            "ExamLabels.FRENCH or ExamLabels.ENGLISH, or ExamLabels(number=\"Question {number} / {total}\", …) for "
            "your own words; ExamStyle(background=, card=, ink=, soft=, accent=, alert=) for your colors. "
            ".canvas() gives the Canvas of a template: read its items, add yours, build a new Canvas.",
            "Try it: bot.test_call_speech(\"…\", can_show=True).say.shown.canvas is the Canvas; the wire carries "
            "montrer: {\"canevas\": {…}}, never with url. A bot that imports technas.canvas carries the module in "
            "its archive.",
        ],
    },
    "stream": {
        "summary": "bot.call_stream(…) asks for the live stream of each call: the sound of the caller and, in a "
                   "video call, the images of the camera, as bytes, read by YOUR server while the call is on. A "
                   "server that transcribes, scores or records what is said.",
        "status": "Not open on every Technas yet: where it is not, a bot that declares a stream is refused at "
                  "deploy.",
        "example": EXAMPLE_CALL_STREAM,
        "reader": EXAMPLE_STREAM_READER,
        "sender": EXAMPLE_STREAM_SENDER,
        "manifest": {"evenements": ["call.start", "call.speech", "call.stream"],
                     "flux": {"audio": True, "video": True, "images_par_s": 5}},
        "rules": [
            f"bot.call_stream(audio=True, video=False, fps={_bot.STREAM_FPS}, announce=None, send_audio=False, "
            "send_video=False, interruptible=True): at least one of audio, video, send_audio and send_video; "
            f"fps is the images a second, {_bot.MIN_STREAM_FPS} to {_bot.MAX_STREAM_FPS}. Called once. "
            "Needs @bot.on_call_start, and @bot.on_call_speech or calls=Calls.AI.",
            "The caller is always told, by Technas. When your server really connects: a short sound, then a sentence "
            "of Technas in the language of the call (this call is sent live to an outside service used by your bot). "
            "No byte leaves before its end; nothing is said for a stream nobody reads; another sound says when your "
            f"server leaves. announce=\"…\" ({_bot.MIN_STREAM_ANNOUNCE} to {_bot.MAX_STREAM_ANNOUNCE} characters) is "
            "ADDED after that sentence and never replaces it: the announcement is not optional. In Technas Chat a band "
            "stays on the screen of everyone, with a button that stops the stream without ending the call.",
            "@bot.on_call_stream receives a CallStreamChange: change.state (CallStreamState.CONNECTED, DISCONNECTED, "
            "REFUSED, STOPPED), change.reason, change.duration, change.resumed. What it returns is said after the "
            "sentence of Technas. change.stream.close(), call.stream.close() and turn.stream.close() end the stream; "
            "the call goes on.",
            "When a call is answered, @bot.on_call_start receives call.stream (None for a bot without "
            "bot.call_stream): url, secret, audio, video, fps. Your code gives url and secret to your server by "
            "its own means, in the body of a request.",
            "call.stream.video is True only in a video call on Technas Chat whose caller agreed that the bot sees "
            "the camera. Otherwise no image is sent. The sound is streamed on every channel of calls.",
            "The secret is never shown: repr, str and ctx.log write ***. It goes in the header Authorization: "
            "Bearer <secret> of the WebSocket, never in an address.",
            "Your server reads the stream with technas.stream.connect(url, secret) (pip install "
            "\"technas[stream]\"): Audio(pcm, at_ms), Video(jpeg, at_ms), Camera(on, at_ms), Microphone(on, at_ms), Interrupted(at_ms), until the call ends. "
            "stream.format says what the frames carry. decode(frame) reads one frame with no network.",
            "The sound is 16-bit signed little-endian PCM, mono, 16,000 Hz, 20 ms a frame (640 bytes); an image "
            "is one whole JPEG, 640 pixels at most on its long side.",
            "The stream lives as long as the call. One client per call: the first that shows the secret keeps the "
            "place, any other is refused (StreamTaken), even after it left. After a cut, connect(url, secret) again "
            "from the same process; from another one, connect(url, secret, resume=stream.resume_token). When a "
            "person stops the stream the loop ends, stream.stopped is True, and connecting raises StreamStopped. "
            "A reader too slow loses frames, the images first: Technas never holds the call for it. Nothing is kept "
            "for a reader that connects late.",
            "On a real call: call.stream can be None even for a bot that declares a stream; the sound starts after "
            "the announcement, so its first instant is above 0; a Camera frame says the current state, said again to "
            "each new reader; a Microphone frame does the same for the microphone of the caller, and while it is "
            "muted no sound is sent at all (no Audio frame until Microphone(on=True)): that silence is the caller's, "
            "not a broken stream; StreamRefused means no stream for this call, never retry it in a loop.",
            "The sound and the images show a person: never log them, keep them no longer than you need.",
            "Try it without a call: technas run my_bot --call-stream serves the same stream on this machine "
            "(silence or a WAV file, a JPEG repeated), and your @bot.on_call_start receives its url and secret; "
            "in a test, technas.stream.replay(…).",
            "Your server may also SEND into the call, on the same connection. send_audio=True: its sound is played "
            "as the voice of the assistant. send_video=True: its images are shown as the video of the assistant, in "
            "a video call on Technas Chat only. call.stream.send (.audio, .video) says what Technas grants for each "
            "call, stream.format.send says it again on the connection (None for what is not taken); both are "
            "False when the event says nothing.",
            "audio is True when you leave it out, with send_audio too: the bot then listens and the caller hears "
            "the announcement. A bot whose server only talks writes audio=False in full: "
            "bot.call_stream(audio=False, send_audio=True). Nothing is listened to, nothing is announced, and "
            "call.stream is None on a call where nothing is granted.",
            "await stream.send_audio(pcm): 16-bit signed little-endian PCM, mono, 16,000 Hz, 640 bytes (20 ms) at "
            "least, an even number of bytes, as long as you like. A longer buffer is cut for you in frames of 20 ms "
            "and sent at the pace of a call, one second ahead at most: Technas drops, without a word, what comes "
            "faster than 1.5 times the pace of a call with 3 seconds ahead. One send_audio at a time.",
            "await stream.send_video(jpeg): one whole JPEG (it starts with FF D8), 300,000 bytes at most, 15 a "
            "second at most; Technas brings it down to 640 pixels. Two seconds without an image and the face of "
            "the assistant comes back.",
            "The caller cuts the assistant off (by speaking over it, or with a key): your server receives an "
            "Interrupted(at_ms) frame, each time, whether the stream carries the sound of the caller or not, and "
            "never during the announcement. It is a moment, not a state: it is not said again to a reader that "
            "connects later. When it arrives, Technas has already dropped the sound your server sent that was not "
            "played yet: stop sending the rest of your sentence.",
            "bot.call_stream(send_audio=True, interruptible=False): the caller speaking no longer drops the sound "
            "your server sent, it keeps playing. The Interrupted frame still comes, your server decides, and "
            "stream.flush() still drops it. interruptible=False without send_audio=True is refused. The manifest "
            "then carries flux.entrant.coupure: false, and nothing when interruptible is True.",
            "await stream.flush(): drop the sound sent and not played yet. It stops a "
            "send_audio in progress, and takes with it the sound that waits at Technas: sound sent right before a "
            "flush may never be played.",
            "What is refused is refused on your server, before anything is sent, with a StreamError: not_granted "
            "(this stream does not take it for this call), invalid_frame (half a sample, less than 20 ms, not a "
            "JPEG, an image too big), closed.",
            "What you cannot count on when you send. The very first frames can be lost: nothing is kept before the "
            "voice of the call is there, nor while your own connection comes back. Sound sent while the assistant "
            "says something else waits for the end of its sentence, 3 seconds at most. The sound stops when the "
            "caller cuts in, and an Interrupted frame says so (interruptible=False keeps it playing). Technas "
            "tells your server nothing of the first two.",
            "Try what you send without a call: for a bot that declares send_audio or send_video, technas run "
            "my_bot --call-stream takes what your server sends with the bounds of Technas, plays none of it and "
            "counts it (received: seconds of sound, images, flushes, ignored, sent too fast); in a test, "
            "replay(send_audio=True, send_video=True) and played.received_audio_frames, played.received_images, "
            "played.received_flushes, played.received_ignored, played.received_dropped.",
            "StreamError code certificates: this Python could not check the certificate of the address (the Python "
            "of python.org on macOS has no certificates of its own). Nothing is wrong at Technas. pip install "
            "\"technas[stream]\" brings certifi, which connect then uses.",
        ],
        "frame": "5 bytes then the payload: the type (1 the sound, 2 an image, 3 the camera turned on (1) or off "
                 "(0), 5 the microphone of the caller open (1) or muted (0), 6 the caller cut the assistant off (no payload), 0 the end), then the milliseconds since the call started (4 bytes, unsigned, big-endian). "
                 "What your server sends has the same shape: 1 the sound, 2 an image, 4 a flush (no payload).",
    },
    "try": ["bot.test_call_start()", "bot.test_call_speech(\"au revoir\")",
            "technas run my_bot --call-stream --stream-audio hello.wav --stream-video face.jpg", "bot.test_call_keys(\"1234\")",
            "bot.test_call_video(Path(\"face.jpg\").read_bytes(), at=12.5)",
            "technas run my_bot --call-video face.jpg --video-at 12.5",
            "bot.test_call_camera(on=False, at=12.5)",
            "technas run my_bot --call-camera off --camera-at 12.5",
            "bot.test_call_microphone(on=False, at=12.5)",
            "technas run my_bot --call-microphone off --microphone-at 12.5",
            "bot.test_call_interrupted(at=12.5)",
            "bot.test_call_speech(\"la question\", can_show=True).say.shown",
            "technas run my_bot --call-interrupted --interrupted-at 12.5",
            "bot.test_call_keys(\"1\", end=KeysEnd.TIMEOUT)", "bot.test_call_end(reason=CallEndReason.SILENCE, duration=95)",
            "technas run my_bot --call-start", "technas run my_bot --call-speech \"Où est ma commande ?\"",
            "technas run my_bot --call-keys 1234", "technas run my_bot --call-keys 1 --keys-end timeout",
            "technas run my_bot --call-end --reason silence", "technas invoke my_bot --call-speech \"Où est ma commande ?\"",
            "technas invoke my_bot --call-keys 1234"],
}

AI = {
    "summary": "In a flow step built with ai_with_functions(bot), the Technas AI answers. Your bot steps in at four "
               "moments, and adds its own instructions.",
    "who": "The bot that steps in is the FIRST one named in ai_with_functions(…) that declares one of the four "
           "handlers. It may have no tool at all. The instructions are those of the first bot named that has some.",
    "handlers": [
        {"decorator": "@bot.before_reply", "receives": "a Message", "returns": "a Reply, a str or None",
         "none": "the AI answers", "else": "the bot answers; the AI is not called and no AI credit is spent"},
        {"decorator": "@bot.on_tool_call", "receives": "a ToolCall",
         "returns": "call.allow(), call.deny(reason), call.replace(…) or None",
         "none": "the tool is called as the AI asked",
         "else": f"deny: the tool is not called and the AI reads the reason ({_bot.MAX_DENY_REASON} characters at most); "
                 "replace: what you give is laid over the arguments the AI chose (an argument you name changes or is "
                 "added, the others stay), written call.replace(montant=50) or call.replace({\"montant\": 50}): both do "
                 "the same. call.tool is the name of your tool without "
                 "prefix (etat_commande), or the full name of a tool of a Technas connector (agenda__creer)"},
        {"decorator": "@bot.after_reply", "receives": "an AiReply", "returns": "a Reply, a str or None",
         "none": "the answer of the AI leaves unchanged", "else": "what you return is sent in its place"},
        {"decorator": "@bot.on_unknown", "receives": "a Message (with .reason)", "returns": "a Reply, a str or None",
         "none": "the hand-off of Technas is sent", "else": "the bot takes over"},
    ],
    "replies": f"What these handlers return: 1 to {_bot.MAX_ACTIONS} texts, links, files and a hand-off. No choices.",
    "instructions": f"bot.instructions(\"…\"), once, 1 to {_bot.MAX_INSTRUCTIONS:,} characters. Your text is ADDED after "
                    "the rules of Technas, as the instructions of your company. It never replaces them, and the rules of "
                    "Technas cannot be read or changed. Yours are kept as secret as ours: an answer that repeats seven "
                    "words in a row of them is held back. The API only says whether a bot has instructions "
                    "(Function.instructions), never their text.",
    "cost": "Each step is one run of your bot: it counts in the calls of your account (60 a minute, 2,000 a day). No "
            "step spends an AI credit by itself.",
    "unknown_reasons": {"unknown": "the AI does not know", "unavailable": "the AI could not be reached",
                        "no_credits": "the account has no AI credit left", "off": "the AI is switched off for the account"},
    "fallbacks": [
        {"when": "@bot.before_reply crashes or is too slow", "then": "the AI answers"},
        {"when": "@bot.on_tool_call crashes or is too slow",
         "then": "the tool is NOT called, and the AI is told the service does not answer: a guard that falls never "
                 "lets through what it had to stop"},
        {"when": "@bot.after_reply crashes or is too slow", "then": "the answer of the AI leaves unchanged"},
        {"when": "@bot.on_unknown crashes or is too slow", "then": "the hand-off of Technas is sent"},
    ],
    "try": ["bot.test_before_reply(\"horaires\")", "bot.test_tool_call(\"rembourser\", montant=150)",
            "bot.test_after_reply(\"Votre commande part demain.\", question=\"Où est ma commande ?\")",
            "bot.test_unknown(\"Vous livrez sur Mars ?\", reason=UnknownReason.UNKNOWN)",
            "technas run my_bot --before-reply \"horaires\"", "technas run my_bot --tool-call rembourser --arg montant=150",
            "technas run my_bot --after-reply \"Votre commande part demain.\" --message \"Où est ma commande ?\"",
            "technas run my_bot --unknown \"Vous livrez sur Mars ?\""],
}

FLOW = [
    {"want": "Your code answers the message", "python": "reply_with_function(bot)  # or the name",
     "action": {"type": "ia", "fonction": "suivi_commande"}, "note": "No model is called, no AI credit is spent."},
    {"want": "The AI answers and calls your tools", "python": "ai_with_functions(bot)  # or names",
     "action": {"type": "ia", "fonctions": ["suivi_commande"]},
     "note": "The model sees each tool as fn__<tool>, e.g. fn__etat_commande. This is also where @bot.before_reply, "
             "@bot.on_tool_call, @bot.after_reply, @bot.on_unknown and bot.instructions(…) apply."},
]

_COMMON = {"from": "22890000000", "country": "TG", "language": "fr", "timezone": "Africa/Lome", "now": 1797000000,
           "state": {}}

WIRE = {
    "note": "What travels between Technas and your code. The objects of technas.bot write and read it for you; "
            "you only need it for a bare handle(event, ctx).",
    "technas.json": {"runtime": "python | node", "entree": "bot.py | bot.mjs"},
    "manifest": {"nom": "suivi_commande", "runtime": "python", "entree": "bot.py",
                 "evenements": ["whatsapp.message", "instagram.message", "messenger.message", "telegram.message",
                                "technas_chat.message", "technas_chat.groups", "connector.tool", "call.start", "call.speech", "call.keys", "call.video", "call.camera", "call.microphone", "call.interrupted",
                                "call.stream", "call.show", "call.end", "ai.before_reply", "ai.tool_call", "ai.after_reply", "ai.unknown", "task.due",
                                "task.callback", "whatsapp.status", "channel.connected"],
                 "statuts": ["delivered", "read", "failed"],
                 "outils": [{"nom": "etat_commande", "description": "…", "parametres": {"type": "object", "properties": {}}}],
                 "delai_s": 3, "reseau": ["api.example.com"], "repli": "…", "fuseau": "Africa/Lome", "langue": "fr",
                 "consignes": "…", "medias": True, "camera": {"intervalle_s": 5},
                 "flux": {"audio": True, "video": True, "images_par_s": 5, "annonce": "…"}, "equipe": {"email": "team@example.com", "whatsapp": "22890000000", "avis": "le_premier"},
                 "reglages": [{"nom": "images", "type": "texte | nombre | booleen", "choix": ["noir_et_blanc", "couleur"],
                               "defaut": "noir_et_blanc", "description": "…"}]},
    "limits": "The manifest may declare limites: [{\"messages\": 50, \"periode\": \"jour | mois\", \"reglage\": "
              "\"messages_per_day\"}] (one per period; reglage names a setting of type nombre whose value replaces "
              "messages). Past a limit Technas sends {\"type\": \"limit.reached\", …the whatsapp.message fields, "
              "\"limit\": {\"messages\": 50, \"period\": \"day | month\"}, \"count\": 50, \"resets_at\": <epoch>, "
              "\"first\": true} to a bot that lists limit.reached in evenements; it answers like task.due (actions, "
              "possibly empty). Any answer of a conversation may carry accorder: [{\"de\": \"<number>\", \"messages\": 100} "
              "| {\"de\": …, \"illimite\": true | false} | {\"de\": …, \"retirer\": true}] (20 at most). "
              "Calls: limites_d_appel: {\"limites\": [{\"appels\" | \"minutes\": n, \"periode\": \"jour | mois\", "
              "\"portee\": \"personne | bot\"}], \"duree_max_min\": 1 to 30, \"alertes\": [80, 95], \"mot\": {\"texte\", "
              "\"fois\"}}, and pays may carry prix_max_minute_ueur (micro-euros). A call refused sends limit.reached "
              "with \"channel\": \"call\", \"call\", \"limit\": {\"calls\" | \"call_minutes\": n, \"period\", \"scope\": "
              "\"user | bot\"} and reprise; an alert sends {\"type\": \"limit.near\", \"limit\": {…}, \"percent\": 80, "
              "\"used\", \"remaining\", \"resets_at\", \"channel\": \"call\"} to a bot that lists limit.near (it needs "
              "alertes); its answer is sent to nobody. accorder also takes {\"de\": …, \"appels\": n} | "
              "{\"de\": …, \"minutes_d_appel\": n} | {\"de\": …, \"appels_illimites\": true | false} | "
              "{\"de\": …, \"retirer_appels\": true}, one key per grant.",
    "settings": "EVERY event carries settings: {\"images\": \"couleur\"}, each setting the manifest declares in reglages "
                "with the value set now (technas settings set, the Console), else its default. A value the version in "
                "service no longer allows gives the default. Read-only for the code: ctx.settings.",
    "profile": "EVERY event with a person carries profile: what this bot keeps of THIS person, {} when nothing, null "
               "without a person (web). The answer may carry profil: an object replaces it (only the keys this run "
               "changed are applied), null or {} erases it, absent leaves it. 4096 bytes of JSON at most, no end date. "
               "The code uses ctx.profile, a dict changed in place: the SDK sends profil only when it changed.",
    "events": [
        {"event": {"type": "whatsapp.message", "channel": "whatsapp", "id": "wamid.…", "text": "42", "choice": None,
                   "media": {"kind": "image | audio | video | document | sticker", "mime": "image/jpeg", "size": 123456,
                             "name": None, "url": "https://…", "expires": 1797000900},
                   "media_refused": "too_large | unavailable", "reply_to": {"id": "wamid.…"},
                   "choice_typed": "changer langue",
                   "location": {"latitude": 6.13, "longitude": 1.22}, "from": "22890000000",
                   "name": "Awa", "country": "TG", "language": "fr", "timezone": "Africa/Lome", "now": 1797000000,
                   "state": {}},
         "answer": {"actions": [{"type": "texte", "texte": "…"},
                                {"type": "lien", "texte": "…", "bouton": "Ouvrir", "url": "https://…"},
                                {"type": "media", "genre": "image | audio | video | document", "url": "https://…",
                                 "legende": "…", "nom": "facture.pdf"},
                                {"type": "choix", "texte": "…", "options": [{"id": "oui", "titre": "Oui"}],
                                 "libre": False},
                                {"type": "humain", "texte": "…"}],
                    "citer": "wamid.…", "etat": {"order": "42"}},
         "rules": "1 to 5 actions; 2 links and 3 media at most; choix and humain are last; etat: an object replaces "
                  "the memory, null erases it, absent leaves it. A message of another channel has the same shape, under "
                  "its own type (<channel>.message) and channel. media, reply_to and location are null when there is "
                  "none; media is sent only to a bot whose manifest says medias: true, with text as its caption; its "
                  "url is a signed link that lives 15 minutes; media_refused is there only when a file was sent and "
                  "could not be handed over. In a media action: legende has 1,000 characters at most and not for "
                  "audio, nom is for document, url is https and has 2,000 characters at most. citer: the first message "
                  "sent quotes this id (200 characters at most); accepted wherever actions are, except during a call. "
                  "A choice WRITTEN instead of picked (the person writes « changer langue » under the button « Changer "
                  "de langue ») arrives as the pick: choice is that id, text its title, and choice_typed what was "
                  "written (absent for a pick and any other message). Matched without AI on the last buttons or list "
                  "sent: whole title, its first words, a typo; never a long text, a negation, two options as close, "
                  "nor a payment or purchase choice unless its title is written exactly. libre: true on a choix (Reply."
                  "choices(…, free_text=True)) turns it off for that question: a conversation, a dictation."},
        *({"event": {"type": f"{where}.message", "channel": where, "text": "42", "from": f"{where}-1784…", "name": "Awa",
                     "country": None, "timezone": "UTC"},
           "answer": {"actions": [{"type": "texte", "texte": "…"}]},
           "rules": "Only for a function whose manifest lists it, on an account where Technas opened the channel. The same "
                    "event and the same answer as whatsapp.message; from is an id, never a phone number. suivre does "
                    "nothing here."} for where in ("instagram", "messenger", "telegram")),
        {"event": {"type": "technas_chat.message", "channel": "technas_chat", "text": "42",
                   "from": "tc-0b6e4f1a-2c3d-4e5f-8a9b-0c1d2e3f4a5b", "name": "Awa", "country": None, "timezone": "UTC"},
         "answer": {"actions": [{"type": "texte", "texte": "…"}]},
         "rules": "A message of Technas Chat. A function whose manifest lists technas_chat.message receives it under this "
                  "type; another one under whatsapp.message, channel being technas_chat either way. from is the account "
                  "of the person (tc- then a UUID), never a phone number; country is null. No 24-hour window, no status "
                  "(suivre does nothing here), no calls. A function whose manifest also lists technas_chat.groups "
                  "receives the messages written to the bot in a group, with group: {id: tcg- then a UUID, name, size, "
                  "addressed: mention | reply | choice}; from and name are then the person who wrote, the answer goes "
                  "to the group, state is the state of the group."},
        {"event": {"type": "connector.tool", "outil": "etat_commande", "arguments": {"numero": "42"}, "from": "22890000000"},
         "answer": {"contenu": {"numero": "42", "etat": "…"}, "liens": [{"texte": "…", "bouton": "Ouvrir", "url": "https://…"}]},
         "rules": "contenu: a text, an object or a list the AI reads; liens: optional, 2 at most."},
        {"event": {"type": "call.start", "call": "k3J9xQ2mLp", "channel": "whatsapp | phone | technas_chat", **_COMMON},
         "answer": {"dire": "…", "etat": {}},
         "rules": "dire: 3 to 400 characters, required. channel, in the four call events: where the call takes place "
                  "(left out by an older Technas: whatsapp). On phone, from is the number of the caller in digits, or "
                  "tel-anonyme-… when it is hidden, and the actions of an answer are not delivered: nothing can be "
                  "written during a phone call. For a bot whose manifest lists call.stream (with flux: {audio, video, "
                  "images_par_s: 1 to 15, annonce: 10 to 300 characters, optional}), the event also carries stream: "
                  "{id, url: \"wss://bot.technas.fr/fonctions/flux/<id>\", secret, audio, video, images_par_s}: the "
                  "live stream of the call, read by a WebSocket that sends the secret in its Authorization header. call.stream "
                  "is never sent as an event. When flux carries entrant: {audio, video} (what the server of the bot "
                  "may send into the call), stream also carries send: {audio, video}, what is granted for this call."},
        {"event": {"type": "call.speech", "call": "k3J9xQ2mLp", "text": "…", "turn": 3, "elapsed": 42, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher | humain", "actions": [{"type": "texte", "texte": "…"}], "etat": {}},
         "rules": "dire: 1 to 600 characters, required; fin: optional; actions: 0 to 3, texte, lien and media only. "
                  "With call.show in the manifest, every event of a call carries can_show (true or false), and "
                  "every answer of a call but the one of call.end may carry montrer: {\"url\": \"https://…\", "
                  "\"secondes\": 1 to 600, optional} to show an image in the video of the call, or montrer: false "
                  "to take it away; montrer alone (no dire) is an answer where nothing has to be said. In place of "
                  "url, montrer: {\"canevas\": {\"largeur\", \"hauteur\", \"fond\", \"elements\": […]}, \"secondes\"} "
                  "shows a canvas that Technas draws (technas.canvas writes it); never url and canevas together."},
        {"event": {"type": "call.keys", "call": "k3J9xQ2mLp", "keys": "1234", "end": "terminator | timeout | max", "turn": 4,
                   "elapsed": 50, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher | humain", "actions": [{"type": "texte", "texte": "…"}], "etat": {}},
         "rules": "keys: 0-9, * and # in order, 32 at most, without the # that ended the entry (a # alone: \"\"); turn: "
                  "counted with the turns of speech. The answer is the one of call.speech."},
        {"event": {"type": "call.video", "call": "k3J9xQ2mLp", "image": {"data": "<JPEG, base64>", "mime": "image/jpeg",
                                                                          "width": 640, "height": 480},
                   "at": 12.4, "turn": 4, "elapsed": 12, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher", "etat": {}},
         "rules": "A video call only. image: one JPEG of the camera of the caller; at: seconds since the call started. "
                  "The answer is usually {} (nothing to say); dire: 1 to 600 characters, said by the voice; fin: "
                  "optional, raccrocher only. The manifest lists call.video, and may carry camera: {intervalle_s: 1 to "
                  "60}, the seconds between two images (5 when absent). One image at a time: the next is skipped "
                  "while the code has not answered."},
        {"event": {"type": "call.camera", "call": "k3J9xQ2mLp", "camera": {"on": False}, "at": 12.4, "turn": 4,
                   "elapsed": 12, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher", "etat": {}},
         "rules": "A video call only. camera.on: false when the caller turned the camera off, true when it is back "
                  "on; at: seconds since the call started. Sent only when the manifest lists call.camera. It is not a "
                  "turn of the conversation. The answer is the one of call.video: usually {}; dire: 1 to 600 "
                  "characters, said by the voice; fin: optional, raccrocher only."},
        {"event": {"type": "call.microphone", "call": "k3J9xQ2mLp", "microphone": {"on": False}, "at": 12.4, "turn": 4,
                   "elapsed": 12, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher", "etat": {}},
         "rules": "Any call, audio or video. microphone.on: false when the caller muted the microphone, true when "
                  "it is open again; at: seconds since the call started. Sent only when the manifest lists "
                  "call.microphone, which needs neither call.video nor call.camera. It is not a turn of the "
                  "conversation. The answer is the one of call.camera: usually {}; dire: 1 to 600 characters, said "
                  "by the voice; fin: optional, raccrocher only."},
        {"event": {"type": "call.interrupted", "call": "k3J9xQ2mLp", "at": 12.4, "turn": 4, "elapsed": 12, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher", "etat": {}},
         "rules": "Any call. The caller cut the assistant off, by speaking over it or with a key; at: seconds since "
                  "the call started. Sent only when the manifest lists call.interrupted, which needs neither "
                  "call.stream nor call.video. It is not a turn of the conversation. The answer is the one of "
                  "call.microphone: usually {}; dire: 1 to 600 characters, said by the voice; fin: optional, "
                  "raccrocher only."},
        {"event": {"type": "call.stream_state", "call": "k3J9xQ2mLp",
                   "stream": {"state": "connected | disconnected | refused | stopped", "resumed": False,
                              "reason": "closed | lost | too_large | stopped | closed_by_bot", "duration": 42},
                   "turn": 4, "elapsed": 31, **_COMMON},
         "answer": {"dire": "…", "fin": "raccrocher", "flux": "fermer", "etat": {}},
         "rules": "What becomes of the live stream of the call. resumed comes with connected; reason and duration "
                  "(seconds read) with disconnected and stopped. Sent only when the manifest lists "
                  "call.stream_state, which needs call.stream. Technas has already told the caller; dire comes "
                  "after. flux: fermer, optional, ends the stream; the same key works in the answer of every other "
                  "event of a call but call.end. fin: optional, raccrocher only."},
        {"event": {"type": "call.end", "call": "k3J9xQ2mLp", "reason": "hangup | silence | bot | handoff | limit | error",
                   "duration": 95, "turns": 6, "transcript": [{"who": "caller | bot", "text": "…"}], **_COMMON},
         "answer": {"actions": [{"type": "texte", "texte": "…"}], "etat": {}},
         "rules": "actions: 0 to 3, texte, lien and media only; an empty object is valid. transcript: the last 40 lines, 300 "
                  "characters each."},
        {"event": {"type": "ai.before_reply", "text": "…", **_COMMON},
         "answer": {"passer": True}, "or": {"actions": [{"type": "texte", "texte": "…"}]},
         "rules": "passer: the AI answers; actions: 1 to 5, texte, lien, media and humain, sent in place of the AI."},
        {"event": {"type": "ai.tool_call", "tool": "etat_commande", "arguments": {"numero": "42"}, "text": "…", **_COMMON},
         "answer": {"decision": "permettre"},
         "or": [{"decision": "refuser", "raison": "…"}, {"decision": "modifier", "arguments": {"numero": "42"}}],
         "rules": "raison: 300 characters at most, given to the AI."},
        {"event": {"type": "ai.after_reply", "text": "…", "reply": "…", "tools": ["etat_commande"], **_COMMON},
         "answer": {"passer": True}, "or": {"actions": [{"type": "texte", "texte": "…"}]},
         "rules": "passer: the answer leaves unchanged; actions: 1 to 5, texte, lien, media and humain, sent in its place."},
        {"event": {"type": "ai.unknown", "text": "…", "reason": "unknown | unavailable | no_credits | off", **_COMMON},
         "answer": {"passer": True}, "or": {"actions": [{"type": "humain", "texte": "…"}]},
         "rules": "passer: the hand-off of Technas is sent; actions: 1 to 5, texte, lien, media and humain. etat is accepted in "
                  "every answer."},
        {"event": {"type": "task.due", "channel": "whatsapp", "task": "tsk_…", "data": {"job": "a1"}, "key": "report", "attempt": 1, "retry": 0,
                   "scheduled": 1797000000, "due": 1797000300, "late": 2, "can_reply": True, "reply_window_s": 85000,
                   "blocked": "window_closed | handed_over | null", "origin_id": "wamid.…", "name": "Awa", **_COMMON},
         "answer": {"actions": [{"type": "texte", "texte": "…"}], "citer": "wamid.…", "etat": {},
                    "plus_tard": [{"dans_s": 60, "data": {"job": "a1"}, "cle": "report"}],
                    "annuler": {"rappels": ["report"], "retours": True}},
         "rules": "A reminder asked with plus_tard in the answer to a written message (or to task.due): 1 to 3 "
                  "{dans_s: 5 to 86400, data: any JSON of 4,096 bytes at most}, nothing else. The answer to task.due is "
                  "the one of whatsapp.message, except that actions may be empty: nothing is sent. etat is kept even "
                  "when can_reply is false. attempt: 1 to 100 in a chain of 24 hours at most; the shortest dans_s is "
                  "5 up to the 10th, 30 up to the 30th, 60 after (a shorter one is pushed back). cle: optional, 1 to 64 "
                  "characters among A-Z a-z 0-9 _ . : -, once per list; a new request under a cle that waits for the "
                  "same person replaces it; the event gives it back in key. annuler: {rappels: true or 1 to 20 cle, "
                  "retours: true or 1 to 20 cle}, read before plus_tard and retours, for the person of the event and "
                  "this function only. retry: 0, then 1 and 2 when the code failed (error, timeout, answer refused) and "
                  "nothing left: played again after 30 s then 120 s, the same event otherwise. plus_tard is also read "
                  "in the answers to call.start, call.speech and call.keys, never in call.end, ai.* and connector.tool. "
                  "A reminder asked during a call that is still going on comes with channel \"call\" and call (the id "
                  "of the call): its answer is a turn of the voice, {dire: 600 characters at most, fin: absent, "
                  "raccrocher or humain (with a dire), actions: written messages that leave by message if the 24 hours "
                  "are open, etat, citer, plus_tard, retours}. The voice cannot say it, or the call is over: the "
                  "dire is written, under the same 24 hours."},
        {"event": {"type": "task.callback", "channel": "whatsapp", "task": "9b1e0c47aa21f3d0", "data": {"job": "a1"}, "key": "document",
                   "body": {"ok": True}, "expired": False, "expires": 1797003600, "received": 1797001234, "attempt": 1, "retry": 0,
                   "scheduled": 1797000000, "can_reply": True, "reply_window_s": 85000,
                   "blocked": "window_closed | handed_over | null", "origin_id": "wamid.…", "name": "Awa",
                   "callbacks": [{"id": "hUE_…", "url": "https://bot.technas.fr/fonctions/retours/hUE_…", "secret": "…"}],
                   **_COMMON},
         "answer": {"actions": [{"type": "texte", "texte": "…"}], "etat": {},
                    "retours": [{"id": "hUE_…", "expire_s": 3600, "data": {"job": "a1"}, "cle": "document", "signe": False}]},
         "rules": "callbacks: 2 return addresses Technas prepares in whatsapp.message, call.start, call.speech, "
                  "call.keys, task.due and task.callback, when "
                  "the manifest lists task.callback. They are worth nothing until the answer claims them in retours: 1 "
                  "or 2 {id: one of the callbacks of THIS event, once each, expire_s: 30 to 86400, data: any JSON of 4,096 "
                  "bytes at most, cle: optional, signe: true or false}, nothing else. The server then sends POST url with "
                  "a JSON body (16 KB at most) and no other header; the url is the secret (keep it like one). With signe "
                  "true it also sends X-Technas-Signature: sha256=<hex of the HMAC-SHA256 of the raw body, keyed with the "
                  "secret of the callback> (401 otherwise). task is an opaque mark, never the id. task.callback is the event of task.due without due nor late, with body, expired "
                  "(true: body and received are null), expires and received. Its answer is the one of task.due, on "
                  "the call too (channel \"call\"). The events call.start, call.speech and call.keys also carry "
                  "callbacks."},
        {"event": {"type": "whatsapp.status", "channel": "whatsapp", "id": "wamid.…", "key": "q1",
                   "status": "sent | delivered | read | failed", "at": 1797000060, "sent_at": 1797000000,
                   "error": {"code": 131047, "title": "Re-engagement message"}, "reply_window_until": 1797085500,
                   "name": "Awa", **_COMMON},
         "answer": {"etat": {}},
         "rules": "Only for a function whose manifest lists whatsapp.status (with whatsapp.message), and only for a reply "
                  "that asked for it with suivre: \"<key>\" (1 to 64 characters among A-Z a-z 0-9 _ . : -) in its answer "
                  "to whatsapp.message, task.due or task.callback. Meta then tells how the LAST message of that reply "
                  "went: sent, delivered, read, failed (error: its code and title; null otherwise). statuts in the "
                  "manifest keeps only some (none: the four). Each status comes once, in the order Meta sends them, which "
                  "is not always sent then delivered then read. read NEVER comes when the person turned read receipts "
                  "off: never wait for it, never make it a condition. The answer sends nothing: {} or {etat}. "
                  "reply_window_until (also in whatsapp.message, task.due and task.callback): until when a free message "
                  "may still go, in seconds since 1970, null once closed."},
        {"event": {"type": "channel.connected", "channel": "instagram | messenger | whatsapp",
                   "account": {"id": "17841400000000001", "name": "salon.awa"}},
         "answer": {},
         "rules": "Only for a function whose manifest lists channel.connected (with instagram.message, "
                  "messenger.message or whatsapp.message): an Instagram account, a Facebook page or a WhatsApp number was just connected to it with a link "
                  "(POST /v1/functions/{name}/channels/{channel}/link gives the link, its owner opens it). Nobody "
                  "wrote: the answer sends nothing to anyone."},
        {"event": {"type": "limit.reached", "text": "one more question", "choice": None,
                   "limit": {"messages": 3, "period": "day"}, "count": 3, "resets_at": 1797033600, "first": True,
                   "name": "Awa", **_COMMON},
         "answer": {"actions": [{"type": "choix", "texte": "You used your 3 messages today.",
                                 "options": [{"id": "pack", "titre": "Buy 50 messages"}]}]},
         "rules": "Only for a function whose manifest lists limites (one per period: jour, mois) and limit.reached "
                  "(with whatsapp.message). A message past a limit does not reach whatsapp.message: this event "
                  "replaces it, each time, with first true only for the first refusal of the period. Its answer is "
                  "the one of whatsapp.message; {\"actions\": []} sends nothing. Without limit.reached, Technas sends a "
                  "short sentence once per period. accorder in any answer of a conversation lifts the limits for one "
                  "person: {\"de\": \"<number>\", \"messages\": 1 to 1000000} or {\"de\", \"illimite\": true|false} "
                  "or {\"de\", \"retirer\": true}. whatsapp.message carries usage: {day|month: {used, limit, "
                  "remaining, resets_at}}."},
        {"event": {"type": "schedule.run", "schedule": "morning", "run": "morning-1797321600", "scheduled": 1797321600,
                   "cron": "0 8 * * *", "late": 2, "retry": 0, "timezone": "Africa/Lome", "language": "fr",
                   "now": 1797321602},
         "answer": {"envois": [{"a": "22890000001", "actions": [{"type": "texte", "texte": "Good morning Awa."}]}]},
         "rules": "Only for a function whose manifest lists planifiees (1 to 5 tasks {nom, cron, fuseau}, 15 minutes "
                  "apart at least) and schedule.run. Nobody wrote: no text, no state, no profile. The answer is {} "
                  "(nothing to send) or {\"envois\": [{\"a\": \"<number>\", \"actions\": […]}]}: 50 people at most, "
                  "each once, the actions of whatsapp.message without humain. A send goes only to a person whose 24 "
                  "hours of WhatsApp are open with this account; the others are counted in technas logs, never sent. "
                  "run is the same for the tries of one run (retry 0, then 1 and 2 after a failure); a run more than "
                  "1 hour late is skipped, not caught up."},
        {"event": {"type": "envelope.threshold", "threshold": {"percent": 20}, "remaining": 4, "total": 20,
                   "credits": 1200, "period": "2026-12", "language": "fr", "now": 1797321602},
         "answer": {"actions": []},
         "rules": "Only for a function whose manifest lists enveloppe (seuils: 1 to 5 thresholds, {pourcentage} or "
                  "{messages}) and envelope.threshold (with whatsapp.message). Comes once per threshold crossed per "
                  "month, when the messages left in the envelope of the account (included ones, then what the credits "
                  "pay at the price of the country) reach it; a top-up opens them again. The answer sends nothing."},
        {"event": {"type": "limit.near", "call": "wacid.1", "channel": "call",
                   "limit": {"call_minutes": 60, "period": "month", "scope": "user"}, "percent": 80, "used": 48,
                   "remaining": 12, "resets_at": 1798761600, **_COMMON},
         "answer": {"actions": []},
         "rules": "Only for a function whose manifest lists limit.near and limites_d_appel with at least one alert "
                  "(alertes: 1 to 5 percentages, 1 to 99). Comes once per alert, per limit of calls and per period, "
                  "when the calls or the minutes counted reach that share of the limit (limit holds calls or "
                  "call_minutes, period day | month, scope user | bot). The answer sends nothing. A call refused at "
                  "the limit comes as limit.reached with channel call and the same limit."},
        *({"event": {"type": kind, "channel": "telegram", "payment": {
                "id": "9f…32 hex", "product": "exam", "title": "Mock exam", "amount": 77, "currency": "XTR",
                "method": "telegram_stars", "data": {"level": "B1"}, "charge_id": "…", "test": False,
                "paid_at": 1797321602, "refunded_at": back}, **_COMMON},
           "answer": {"actions": [{"type": "texte", "texte": "…"}]},
           "rules": "Only for a function whose manifest lists ventes (produits: 1 to 50 {id, titre, description, nature: "
                    "numerique | objet | rendez_vous, etoiles?, photo?}, aide, conditions). " + when + " Any answer of a "
                    "conversation may ask a payment: {\"type\": \"paiement\", \"produit\", \"donnees\"?, \"texte\"?, \"bouton\"?, "
                    "\"url\"? (a page of Technas Pay, for an object or an appointment)}."}
          for kind, back, when in (
              ("sale.paid", None, "Comes once per payment in Telegram Stars, again only when the code failed: deliver, once per payment.id."),
              ("sale.refunded", 1797325202, "Comes when the Stars were given back: take back what was delivered."))),
        {"event": {"type": "account.changed", "change": "linked | unlinked | cancelled", "channel": "telegram",
                   "account_id": "acc_0123456789abcdef01234567",
                   "account": {"id": "acc_0123456789abcdef01234567", "linked": True, "channels": ["whatsapp", "telegram"]},
                   **_COMMON, "from": "telegram-5550001234"},
         "answer": {},
         "rules": "Only for a function whose manifest has liaison: true and lists account.changed. One call per conversation "
                  "(from) that joined or left account_id, once more when the code failed; account is what it has now. "
                  "The answer sends nothing: {} or {etat, profil}. In the answer to a written message, liaison is proposer "
                  "(send a code), gerer (the screen of Technas), delier (this channel leaves), delier:<channel> or "
                  "delier_tout (Technas asks to confirm)."},
    ],
    "ctx": ["secrets", "settings", "profile", "log(...)", "deadline", "function", "version"],
}


# ── A JSON API: technas.web ──────────────────────────────────────────────────────────────────

#: The classes of ``technas.web``, in the order a newcomer meets them.
_CANVAS_CLASSES = ("Canvas", "Text", "Box", "Circle", "Image", "Clock", "Bar", "Align", "Weight", "Fit", "ClockFormat", "Shown",
                   "ExamQuestion", "ExamPanel", "ExamStyle", "ExamLabels")
#: A clock and a bar are built by what they do, never by their own name.
_CANVAS_BUILT = {
    "Clock": {"constructor": "Clock.remaining(seconds, *, x, y, size=32, color=\"#FFFFFF\", weight=Weight.SEMIBOLD, "
                             "align=Align.LEFT, format=ClockFormat.MINUTES, alert_below=None, alert_color=None) or "
                             "Clock.elapsed(start=0, *, x, y, …the same)"},
    "Bar": {"constructor": "Bar.remaining(seconds, *, x, y, width, height, color, track, radius=0, elapsed=0, "
                           "alert_below=None, alert_color=None) or Bar.elapsed(seconds, …the same)"},
}
_WEB_CLASSES = ("App", "Route", "Request", "Json", "Served", "Origin", "Status", "Method")
_WEB_EXCEPTIONS = ("WebError", "Unprocessable")

EXAMPLE_WEB = '''from dataclasses import dataclass

from technas.bot import Context
from technas.web import App, Json, Origin, Request, Status


class Path:                                    # the addresses, written once
    PRICES = "/api/tarifs"
    PRICE = "/api/tarifs/{code}"               # {code} is a parameter: request.params["code"]
    BOOKINGS = "/api/rendez-vous"


@dataclass(frozen=True)
class Booking:                                 # the body POST /api/rendez-vous expects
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


@app.post(Path.BOOKINGS, body=Booking)         # a body that does not fit: 422, and book() is not called
def book(request: Request, ctx: Context) -> Json:
    booking = request.body                     # a Booking
    ctx.log("booking", booking.service, booking.day)
    return Json({"number": request.id}, status=Status.CREATED)


handle = app.handle      # Technas calls handle(event, ctx): keep this line
'''

WEB = {
    "summary": "A hosted function can also be a small JSON API: a web request comes in, JSON goes out. Write it with "
               "technas.web (App, Request, Json), serve it on your machine with technas run . --web, deploy it with "
               "the same technas deploy: the command prints its public address. JSON only: no page, no HTML, no "
               "cookie, no session, no cache, no domain of your own.",
    "status": "A pilot: the web is opened account by account by Technas. Until then technas deploy "
              "answers with a clear refusal, and everything on your machine works.",
    "either": "A function is EITHER a bot OR a web app: web.request does not mix with messages, tools, calls or steps "
              "into the AI. A bot and a web app are two folders, deployed under two names, on the same account. The "
              "web has its own counters, apart from those of the bots: a busy API never makes a bot send its fallback.",
    "writing": {
        "app": "App(name, origins=[…], timeout=3, timezone=Timezone.AFRICA_LOME, language=Language.FR, network=[…], sdk=False). The name "
               "follows the rule of a bot. Visitors never see it: the public address carries a random id, given at "
               "the first deploy, kept at the next ones, forgotten by technas remove. The address is not a secret: "
               "what must stay private is checked by your code.",
        "routes": f"@app.get(path), @app.post(path, body=Type), @app.put, @app.patch, @app.delete: {_web.MAX_ROUTES} "
                  f"routes at most. A path starts with /, has {_web.MAX_PATH} characters at most, and between two / "
                  "lowercase letters, digits, dots, hyphens and underscores, or one parameter between braces "
                  "({code}: a lowercase letter, then lowercase letters, digits or underscores). Keep the paths in "
                  "one class of constants (class Path: PRICES = \"/api/tarifs\"): they are the only free texts. A "
                  "fixed part wins over a parameter: /api/tarifs/tous is served before /api/tarifs/{code}. Two "
                  "routes with the same method and the same shape are refused where they are written.",
        "request": "A route receives a Request: .id, .method (a constant of Method), .path, .params (the parameters "
                   "of the path), .query (read-only, every value a text, the last one when a key comes twice), "
                   ".headers (accept-language, content-type and user-agent only: never a cookie, never an "
                   "authorization), .body, .visitor (an opaque text, the same for one visitor during one day, never "
                   "an address) and .origin (the site of the page that asks when it is one of origins, else None). "
                   "request.query_as(Type) reads the query into a dataclass: \"12\" becomes 12 for an int, \"true\" "
                   "True for a bool; a key the type does not name is left aside.",
        "body": "body=Type, a dataclass: the JSON received is read into it before your code. A missing field, a "
                "field the class does not name or a wrong type answers 422 {\"error\": \"unprocessable\", "
                "\"message\": …, \"fields\": […]} and the function is not called. Fields are typed with str, int, "
                "float, bool, Optional[…], Literal[…], List[…], Dict[str, …], an Enum of yours or another "
                "dataclass; a default makes a field optional. Without body=, request.body is the JSON read (a "
                "dict, a list) or None. A GET or a DELETE carries no body.",
        "answer": "Return a Json: Json(value, status=Status.OK). The value is a dataclass (unfolded into an "
                  "object), a list, a dict, a text, a number, True, False or None; a constant gives its value, a "
                  "date its ISO text, a Decimal a number, a Money its amount and its currency: the rule of a ToolResult. Json.error(Status.NOT_FOUND, \"unknown service\") answers {\"error\": "
                  "\"not_found\", \"message\": \"unknown service\"}: the error is the name of the constant, in "
                  "lowercase. A status is a constant of Status, or a whole number from 200 to 599 except 204 and "
                  f"304. {_web.MAX_RESPONSE_BYTES // 1024} KB of JSON at most. No header of yours, no cookie.",
        "origins": f"origins names the sites whose pages may read the answers from a browser, {_web.MAX_ORIGINS} at "
                   "most: Origin(\"https://example.com\") (https, the host, nothing after it), Origin.local(5173) "
                   "for a site on your machine, or Origin.ANY alone for a public API. Empty: no page of another "
                   "site reads the answers; a call from a server always passes. Technas answers the preflight "
                   "(OPTIONS) itself and never sends Access-Control-Allow-Credentials.",
        "context": "ctx is the Context of a bot: ctx.secret(\"KEY\"), ctx.log(…), ctx.now(), ctx.remaining(), and "
                   "ctx.technas with App(…, sdk=True). It has NO ctx.state: a web request has no conversation, and "
                   "reading ctx.state raises. Keep what must last in your own storage.",
        "failures": "A route that raises answers 500 {\"error\": \"server_error\"}: the trace goes to the logs "
                    "(technas logs), never to the visitor. A code that crashes at import, is too slow or answers "
                    "something else than a status and JSON: the visitor receives 502 {\"error\": \"unavailable\"}.",
    },
    "alone": [
        {"status": 204, "when": "a preflight (OPTIONS): with the CORS headers when the origin is one of the app, without them otherwise"},
        {"status": 404, "error": "not_found", "message": "Not found",
         "when": "the address is not a route of the app (or the app is not in service)"},
        {"status": 405, "error": "method_not_allowed", "message": "Method not allowed",
         "when": "the address answers another method (the header Allow names them)"},
        {"status": 413, "error": "payload_too_large", "message": "The body is too large (16 KB at most)",
         "when": f"the body weighs more than {_web.MAX_BODY_BYTES // 1024} KB, on any method"},
        {"status": 400, "error": "bad_request", "message": "The request is not valid",
         "when": "the body of a POST, a PUT or a PATCH is not a JSON object or a list, or the query is too heavy "
                 "(50 keys, 100 characters a key, 2,000 a value)"},
        {"status": 429, "error": "rate_limited", "message": "Too many requests",
         "when": "a visitor or the account passed a limit (Retry-After says when to come back)"},
        {"status": 503, "error": "busy", "message": "The service is busy, try again in a moment",
         "when": "too many requests at the same time (Retry-After: 1)"},
        {"status": 502, "error": "unavailable", "message": "The service is temporarily unavailable",
         "when": "the code failed, was too slow or answered wrong"},
    ],
    "headers": ["Content-Type: application/json; charset=utf-8", "Cache-Control: no-store", "X-Content-Type-Options: nosniff",
                "Access-Control-Allow-Origin (the origin when it is one of the app, or * for a public API)",
                "Vary: Origin (except for a public API)"],
    "try": ["technas init my_api --web", "technas run my_api --web", "technas run my_api --web --port 8080",
            "curl http://127.0.0.1:8787/api/tarifs", "technas run my_api --get \"/api/tarifs?jour=2026-12-20\"",
            "technas run my_api --post /api/rendez-vous --data '{\"service\": \"vidange\"}'",
            "technas check my_api", "technas deploy my_api", "technas invoke my_api --get /api/tarifs",
            "technas logs my_api"],
    "local": f"technas run . --web serves the app on {_HOST}, port {_PORT} (--port changes it), until Ctrl-C: one line "
             "per request (method, path, status, duration, then what ctx.log wrote). It answers 404, 405, 413, 400 "
             "and the preflight as Technas does, without calling your code, and reads the code again at each "
             "request. Not played here: the limits per minute. technas run . --get PATH (or --post PATH --data "
             "JSON, --put, --patch, --delete, and --origin SITE for what a browser sends) plays one request without a server; technas invoke NAME --get PATH "
             "plays it on the version in service, with your key. In a test: app.test_get(path), app.test_post(path, "
             "body), app.test_put, app.test_patch, app.test_delete give a Served (.status, .json, .logs); "
             "technas.functions.web_event(Method.GET, path) builds the event for run_local and t.functions.invoke.",
    "logs": "technas logs shows, for a web request, the method, the path as DECLARED (/api/tarifs/{code}, never the "
            "value asked for) and the status. Technas logs neither the address of the visitor, nor the query, nor "
            "the body.",
    "manifest": {"nom": "garage_api", "runtime": "python", "entree": "web.py", "evenements": ["web.request"], "delai_s": 3,
                 "reseau": [], "fuseau": "Africa/Lome", "langue": "fr",
                 "web": {"routes": [{"method": "GET", "path": "/api/tarifs"}, {"method": "GET", "path": "/api/tarifs/{code}"},
                                    {"method": "POST", "path": "/api/rendez-vous"}],
                         "origines": ["https://example.com"]}},
    "event": {"type": "web.request", "id": "…", "method": "GET", "path": "/api/tarifs/vidange", "query": {"jour": "2026-12-20"},
              "headers": {"accept-language": "fr", "content-type": "application/json", "user-agent": "…"}, "body": None,
              "visitor": "v_3f9a…", "origin": "https://example.com", "language": "fr", "timezone": "Africa/Lome", "now": 1797000000},
    "answer": {"status": 200, "json": "…"},
    "rules": "status: a whole number from 200 to 599, except 204 and 304; json: required, null allowed, 64 KB at most; "
             "nothing else (no etat, no header).",
}


def web_limits() -> List[Dict[str, Any]]:
    w = _web
    return [
        {"name": "web_routes", "value": w.MAX_ROUTES, "unit": "per app", "text": f"A web app: {w.MAX_ROUTES} routes at most."},
        {"name": "web_origins", "value": w.MAX_ORIGINS, "unit": "per app",
         "text": f"{w.MAX_ORIGINS} origins at most, or Origin.ANY alone."},
        {"name": "web_path", "value": w.MAX_PATH, "unit": "characters", "text": f"The path of a route: {w.MAX_PATH} characters at most."},
        {"name": "web_body", "value": w.MAX_BODY_BYTES // 1024, "unit": "KB",
         "text": f"A request: {w.MAX_BODY_BYTES // 1024} KB of body at most (heavier: 413), JSON only for POST, PUT and PATCH."},
        {"name": "web_answer", "value": w.MAX_RESPONSE_BYTES // 1024, "unit": "KB",
         "text": f"An answer: {w.MAX_RESPONSE_BYTES // 1024} KB of JSON at most, and JSON only: no page, no cookie, no session."},
        {"name": "web_visitor", "value": 20, "unit": "requests a minute per visitor",
         "text": "One visitor: 20 requests a minute, for now. Beyond: 429, with Retry-After."},
        {"name": "web_calls", "value": {"at_once": 1, "per_minute": 60, "per_day": 2000}, "unit": "per account",
         "text": "The web has its own counters, apart from those of the bots, for now: 1 request at the same time, 60 a "
                 "minute and 2,000 a day per account. Beyond: 429 or 503, with Retry-After. A full web counter never "
                 "stops a WhatsApp message."},
    ]


def limits() -> List[Dict[str, Any]]:
    b, f = _bot, _functions
    mb = 1024 * 1024
    return [
        {"name": "archive", "value": f.MAX_ARCHIVE_BYTES // mb, "unit": "MB",
         "text": f"The archive: {f.MAX_ARCHIVE_BYTES // mb} MB zipped, {f.MAX_UNPACKED_BYTES // mb} MB unzipped and "
                 f"{f.MAX_FILES:,} files at most, packages included. Left out: .git, __pycache__, .venv, venv, "
                 ".technas, .pytest_cache, .env*, *.pyc, .DS_Store and links."},
        {"name": "archive_unzipped", "value": f.MAX_UNPACKED_BYTES // mb, "unit": "MB", "text": "The archive once unzipped."},
        {"name": "archive_files", "value": f.MAX_FILES, "unit": "files", "text": "Files in the archive."},
        {"name": "functions", "value": 5, "unit": "per account", "text": "5 hosted bots per account."},
        {"name": "versions", "value": 10, "unit": "kept", "text": "10 versions kept per bot, for rollback."},
        {"name": "timeout", "value": [b.MIN_TIMEOUT, b.MAX_TIMEOUT], "unit": "seconds",
         "text": f"One answer: {b.MIN_TIMEOUT} to {b.MAX_TIMEOUT} seconds, you choose (Bot(timeout=…), 3 by default); "
                 f"{b.MAX_TOOL_TIMEOUT} at most for the whole bot when it has a tool called by our AI (@bot.tool), answers "
                 "calls (@bot.on_call_…) or steps into the AI (@bot.before_reply, @bot.on_tool_call, @bot.after_reply, "
                 "@bot.on_unknown)."},
        {"name": "timeout_with_tools", "value": b.MAX_TOOL_TIMEOUT, "unit": "seconds",
         "text": "The longest timeout of a bot that has tools."},
        {"name": "timeout_with_calls_or_ai", "value": b.MAX_HOOK_TIMEOUT, "unit": "seconds",
         "text": "The longest timeout of a bot that answers calls or steps into the AI."},
        {"name": "call_tools", "value": b.MAX_CALL_TOOLS, "unit": "per bot",
         "text": f"With calls=Calls.AI: the same {b.MAX_CALL_TOOLS} tools at most as in writing, plus our hand-off to "
                 "your team."},
        {"name": "call_tool_calls", "value": b.MAX_CALL_TOOL_CALLS, "unit": "per call",
         "text": f"With calls=Calls.AI: {b.MAX_CALL_TOOL_CALLS} tool calls during one call at most (an entry on the "
                 "keypad counts as one)."},
        {"name": "call_keys", "value": b.MAX_KEYS, "unit": "keys",
         "text": f"Keys pressed during a call (@bot.on_call_keys): {b.MAX_KEYS} at most among 0-9 and *. They end on #, "
                 f"after {b.KEYS_TIMEOUT} seconds without a key, or at {b.MAX_KEYS} keys (entry.end says which). The "
                 f"voice answers with 1 to {b.MAX_SAY} characters, as for a spoken turn."},
        {"name": "call_keys_silence", "value": b.KEYS_TIMEOUT, "unit": "seconds",
         "text": "Seconds without a key that end the keys a caller presses."},
        {"name": "call_video_every", "value": [b.MIN_VIDEO_EVERY, b.MAX_VIDEO_EVERY], "unit": "seconds",
         "text": f"@bot.on_call_video(every=…): {b.MIN_VIDEO_EVERY} to {b.MAX_VIDEO_EVERY} whole seconds between two "
                 f"images of the camera in a video call, {b.VIDEO_EVERY} when you set nothing."},
        {"name": "call_stream_fps", "value": [b.MIN_STREAM_FPS, b.MAX_STREAM_FPS], "unit": "images a second",
         "text": f"bot.call_stream(fps=…): {b.MIN_STREAM_FPS} to {b.MAX_STREAM_FPS} images a second in the live stream "
                 f"of a video call, {b.STREAM_FPS} when you set nothing."},
        {"name": "call_stream_announce", "value": [b.MIN_STREAM_ANNOUNCE, b.MAX_STREAM_ANNOUNCE], "unit": "characters",
         "text": f"bot.call_stream(announce=…): {b.MIN_STREAM_ANNOUNCE} to {b.MAX_STREAM_ANNOUNCE} characters, said "
                 "after the sentence of Technas that tells the caller the call is sent out. That sentence is "
                 "mandatory, and always said."},
        {"name": "call_stream_send_audio", "value": [640, 3200], "unit": "bytes",
         "text": "stream.send_audio(pcm): one frame of sound Technas takes is 20 to 100 ms of 16-bit PCM, mono, "
                 "16,000 Hz (640 to 3,200 bytes); a longer buffer is cut for you, a shorter one is refused."},
        {"name": "call_stream_send_image", "value": 300000, "unit": "bytes",
         "text": "stream.send_video(jpeg): one JPEG of 300,000 bytes at most, 15 a second at most."},
        {"name": "later_delay", "value": [b.MIN_LATER, b.MAX_LATER], "unit": "seconds",
         "text": f"ctx.later(after=…): {b.MIN_LATER} seconds to 24 hours, whole seconds."},
        {"name": "later_data", "value": b.MAX_LATER_DATA, "unit": "bytes",
         "text": f"ctx.later(data=…): {b.MAX_LATER_DATA:,} bytes of JSON at most, given back in due.data."},
        {"name": "later_per_reply", "value": b.MAX_LATER_PER_REPLY, "unit": "per answer",
         "text": f"ctx.later: {b.MAX_LATER_PER_REPLY} calls in one answer at most."},
        {"name": "later_chain", "value": b.MAX_LATER_CHAIN, "unit": "per chain",
         "text": f"Reminders and return addresses in one chain from one message: {b.MAX_LATER_CHAIN} at most "
                 "(due.attempt counts them)."},
        {"name": "later_chain_time", "value": b.MAX_LATER_CHAIN_TIME // 3600, "unit": "hours",
         "text": f"A chain lives {b.MAX_LATER_CHAIN_TIME // 3600} hours from the first one asked."},
        {"name": "later_interval", "value": [list(step) for step in b.LATER_INTERVALS], "unit": "seconds",
         "text": "The shortest delay of a reminder in a chain: 5 seconds up to the 10th, 30 seconds up to the 30th, "
                 "60 seconds after. Technas pushes a shorter one back."},
        {"name": "later_per_person", "value": b.MAX_LATER_PER_PERSON, "unit": "waiting",
         "text": f"Reminders waiting at the same time: {b.MAX_LATER_PER_PERSON} per person and "
                 f"{b.MAX_LATER_PER_ACCOUNT} per account; past them the new one is refused."},
        {"name": "later_per_account", "value": b.MAX_LATER_PER_ACCOUNT, "unit": "waiting",
         "text": "Reminders waiting at the same time for the whole account, by default: adjustable by Technas for "
                 "your account."},
        {"name": "schedules", "value": b.MAX_SCHEDULES, "unit": "per bot",
         "text": f"@bot.on_schedule: {b.MAX_SCHEDULES} scheduled tasks per bot at most."},
        {"name": "schedule_gap", "value": int(b.MIN_SCHEDULE_GAP.total_seconds() // 60), "unit": "minutes",
         "text": "Two runs of one scheduled task are 15 minutes apart at least."},
        {"name": "schedule_sends", "value": b.MAX_SENDS_PER_RUN, "unit": "per run",
         "text": f"ctx.send in a scheduled task: {b.MAX_SENDS_PER_RUN} people per run, one message each, only those "
                 "whose 24 hours of WhatsApp are open."},
        {"name": "schedule_late", "value": int(b.MAX_SCHEDULE_LATE.total_seconds() // 60), "unit": "minutes",
         "text": "A run missed by more than this (Technas stopped) is not caught up: the next one plays."},
        {"name": "callback_expires", "value": [b.MIN_CALLBACK, b.MAX_CALLBACK], "unit": "seconds",
         "text": f"ctx.callback(expires=…): {b.MIN_CALLBACK} seconds to 24 hours, whole seconds."},
        {"name": "callback_data", "value": b.MAX_CALLBACK_DATA, "unit": "bytes",
         "text": f"ctx.callback(data=…): {b.MAX_CALLBACK_DATA:,} bytes of JSON at most, given back in result.data."},
        {"name": "callback_body", "value": b.MAX_CALLBACK_BODY // 1024, "unit": "KB",
         "text": f"The JSON body a server sends to a return address: {b.MAX_CALLBACK_BODY // 1024} KB at most (413 above)."},
        {"name": "callback_per_reply", "value": b.MAX_CALLBACK_PER_REPLY, "unit": "per answer",
         "text": f"ctx.callback: {b.MAX_CALLBACK_PER_REPLY} calls in one answer at most."},
        {"name": "callback_per_person", "value": b.MAX_CALLBACK_PER_PERSON, "unit": "waiting",
         "text": f"Return addresses waiting at the same time: {b.MAX_CALLBACK_PER_PERSON} per person and "
                 f"{b.MAX_CALLBACK_PER_ACCOUNT} per account; past them the new one is refused."},
        {"name": "callback_per_account", "value": b.MAX_CALLBACK_PER_ACCOUNT, "unit": "waiting",
         "text": "Return addresses waiting at the same time for the whole account, by default: adjustable by Technas "
                 "for your account."},
        {"name": "key", "value": b.MAX_KEY, "unit": "characters",
         "text": f"A key of ctx.later or ctx.callback: 1 to {b.MAX_KEY} characters among A-Z a-z 0-9 _ . : -"},
        {"name": "cancel_keys", "value": b.MAX_CANCEL_KEYS, "unit": "per answer",
         "text": f"ctx.cancel: {b.MAX_CANCEL_KEYS} keys in one answer at most; ctx.cancel() cancels everything."},
        {"name": "memory", "value": f.MAX_MEMORY_MB, "unit": "MB", "text": f"Memory: {f.MAX_MEMORY_MB} MB, fixed."},
        {"name": "answer", "value": b.MAX_RESPONSE_BYTES // 1024, "unit": "KB",
         "text": f"One answer: {b.MAX_RESPONSE_BYTES // 1024} KB of JSON at most."},
        {"name": "actions", "value": b.MAX_ACTIONS, "unit": "per reply",
         "text": f"A reply: {b.MAX_ACTIONS} actions at most (texts, links, files, choices and hand-off together), with at "
                 "least one text, file, question or hand-off."},
        {"name": "attachments", "value": b.MAX_ATTACHMENTS, "unit": "per reply",
         "text": f"Files sent: {b.MAX_ATTACHMENTS} per reply (images, documents, audios and videos together), each by an "
                 f"https:// address of {b.MAX_MEDIA_URL:,} characters at most; a caption of {b.MAX_CAPTION:,} characters "
                 f"at most (none for an audio); a name for a document only, {b.MAX_MEDIA_NAME} characters at most."},
        {"name": "caption", "value": b.MAX_CAPTION, "unit": "characters", "text": "The caption of a file sent."},
        {"name": "media_received", "value": b.MAX_MEDIA_BYTES // mb, "unit": "MB",
         "text": f"Files received: {b.MAX_MEDIA_BYTES // mb} MB at most each (heavier: message.media_refused), kept "
                 f"{b.MEDIA_KEPT_HOURS} hours, read through a link that lives {b.MEDIA_LINK_MINUTES} minutes. Only for a "
                 "bot with @bot.on_media or Bot(…, media=True)."},
        {"name": "media_link", "value": b.MEDIA_LINK_MINUTES, "unit": "minutes", "text": "The link of a file received."},
        {"name": "quote", "value": b.MAX_QUOTE, "unit": "characters",
         "text": f"A quote: one per reply, the id of a message, {b.MAX_QUOTE} characters at most."},
        {"name": "text", "value": b.MAX_TEXT, "unit": "characters", "text": f"One text: {b.MAX_TEXT:,} characters at most."},
        {"name": "links", "value": b.MAX_LINKS, "unit": "per reply",
         "text": f"Links: {b.MAX_LINKS} per reply or tool result, a button of {b.MAX_BUTTON} characters at most, https:// only."},
        {"name": "button", "value": b.MAX_BUTTON, "unit": "characters", "text": "The button of a link."},
        {"name": "choices", "value": b.MAX_CHOICES, "unit": "per question",
         "text": f"Choices: 1 to {b.MAX_CHOICES}; up to {b.MAX_BUTTONS} they are buttons, beyond that a WhatsApp list "
                 f"(its lines: {b.MAX_LIST_ROW} UTF-16 units, an emoji counts 2) whose pick comes back like a button; "
                 f"a choice may have a description ({b.MAX_LIST_DESCRIPTION} units), which makes the choices a list "
                 f"even at {b.MAX_BUTTONS} or fewer, and list_button= names the button that opens it "
                 f"({b.MAX_LIST_BUTTON} units); "
                 f"a title of {b.MAX_CHOICE_TITLE} characters at most, a question "
                 f"of {b.MAX_CHOICE_TEXT:,} characters at most, an id of 1 to 40 lowercase letters, digits or "
                 "underscores, each id once. Choices end the reply."},
        {"name": "state", "value": b.MAX_STATE_BYTES, "unit": "bytes",
         "text": f"ctx.state: {b.MAX_STATE_BYTES:,} bytes of JSON at most, kept one day after the last message."},
        {"name": "tools", "value": b.MAX_TOOLS, "unit": "per bot",
         "text": f"Tools: {b.MAX_TOOLS} per bot, a description of {b.MIN_DESCRIPTION} to {b.MAX_DESCRIPTION} characters, "
                 f"parameters of {b.MAX_SCHEMA:,} characters of JSON at most."},
        {"name": "say", "value": b.MAX_SAY, "unit": "characters",
         "text": f"A voice call: what the voice says in one turn has 1 to {b.MAX_SAY} characters; the greeting "
                 f"{b.MIN_GREETING} to {b.MAX_GREETING}; {b.MAX_CALL_MESSAGES} WhatsApp messages (texts, links and files, "
                 f"{b.MAX_LINKS} links) during a turn or after the call; no choices and no written hand-off there."},
        {"name": "greeting", "value": [b.MIN_GREETING, b.MAX_GREETING], "unit": "characters", "text": "The greeting of a call."},
        {"name": "call_messages", "value": b.MAX_CALL_MESSAGES, "unit": "per turn",
         "text": "WhatsApp messages sent during a call turn, or after the call."},
        {"name": "call_bots", "value": 1, "unit": "per account", "text": "One bot per account answers voice calls."},
        {"name": "ai_reply", "value": b.MAX_ACTIONS, "unit": "per reply",
         "text": f"A step into the AI (before_reply, after_reply, on_unknown) returns 1 to {b.MAX_ACTIONS} texts, links, "
                 "files and a hand-off: no choices."},
        {"name": "deny_reason", "value": b.MAX_DENY_REASON, "unit": "characters",
         "text": f"The reason of call.deny(…): {b.MAX_DENY_REASON} characters at most."},
        {"name": "instructions", "value": b.MAX_INSTRUCTIONS, "unit": "characters",
         "text": f"bot.instructions(…): once per bot, 1 to {b.MAX_INSTRUCTIONS:,} characters, added after the rules of Technas."},
        {"name": "fallback", "value": b.MAX_FALLBACK, "unit": "characters",
         "text": f"The fallback sentence: {b.MAX_FALLBACK} characters at most."},
        {"name": "team_email", "value": b.MAX_TEAM_EMAIL, "unit": "characters",
         "text": f"Team(email=…, whatsapp=…): one address, {b.MAX_TEAM_EMAIL} characters at most; one number, 8 to 15 digits. At most 30 e-mails an hour per "
                 "account tell the team; 20 messages are kept per person while the bot is silent."},
        {"name": "network", "value": b.MAX_HOSTS, "unit": "hosts",
         "text": f"Outbound network is open: name each host your code calls in Bot(network=[…]), {b.MAX_HOSTS} at most. "
                 "10 MB sent on the network per run at most."},
        {"name": "network_sent", "value": 10, "unit": "MB per run", "text": "Bytes sent on the network in one run."},
        {"name": "settings", "value": b.MAX_SETTINGS, "unit": "per bot",
         "text": f"Settings: {b.MAX_SETTINGS} per bot, {b.MAX_SETTING_CHOICES} choices each, a text value of "
                 f"{b.MAX_SETTING_TEXT} characters at most; a name is lowercase letters, digits and underscores. Changed "
                 "with technas settings set, no deploy: the next event carries it."},
        {"name": "profile", "value": b.MAX_PROFILE_BYTES, "unit": "bytes per person and bot",
         "text": f"ctx.profile: {b.MAX_PROFILE_BYTES} bytes of JSON per person and per bot, with no end date "
                 "(ProfileError beyond). Not for sensitive data. technas profile export|erase <number> answers the "
                 "person who asks what you keep of them, or to be forgotten."},
        {"name": "secrets", "value": 20, "unit": "per bot",
         "text": "Secrets: 20 per bot, 4 KB each; a name is capital letters, digits and underscores."},
        {"name": "calls", "value": {"at_once": 2, "per_minute": 60, "per_day": 2000}, "unit": "per account",
         "text": "Calls: 2 at the same time, 60 a minute, 2,000 a day per account. Beyond: the fallback is sent."},
        {"name": "not_from_code", "value": None, "unit": None,
         "text": "From code: text, link, files by their https:// address, choices and hand-off. A file the bot would "
                 "build itself (bytes, not an address) cannot be sent yet. Payment stays in the flow."},
    ]


ERRORS = [
    {"code": "usage", "where": "command", "meaning": "The command line is wrong (exit code 2).",
     "fix": "Read the examples: technas <command> --help"},
    {"code": "invalid_secret", "where": "command, SDK",
     "meaning": "No secret on this machine: nobody ran technas login, and TECHNAS_SECRET is missing or malformed.",
     "fix": "Run: technas login <code> (copy the line from the Console: Developers › Keys). In a CI: export "
            "TECHNAS_SECRET=tps_test_…"},
    {"code": "invalid_code", "where": "technas login",
     "meaning": "The login code is wrong, older than 30 seconds, or already used (it works once).",
     "fix": "Copy a new line from the Console (Developers › Keys) and paste it right away"},
    {"code": "invalid_function", "where": "command, SDK, server",
     "meaning": "The folder cannot be deployed: read each defect (bot that does not load, manifest, limits, packages).",
     "fix": "Fix each line listed, then run: technas check"},
    {"code": "runtime_missing", "where": "command", "meaning": "The runtime of the bot (node) is not installed on this machine.",
     "fix": "Install Node.js 22 (https://nodejs.org), then run the same command again"},
    {"code": "not_found", "where": "server", "meaning": "No bot of that name on this account and in this mode (test or live), or a malformed name.",
     "fix": "See the names: technas list"},
    {"code": "unavailable", "where": "server",
     "meaning": "Not available for now: hosting is stopped at Technas, or the message names something opened account by account; with status 0, Technas could not be reached.",
     "fix": "If the message names something to open for your account, ask Technas; otherwise run the same command again later"},
    {"code": "invalid_request", "where": "server, SDK", "meaning": "An argument is wrong.", "fix": "Fix the field named in the message"},
    {"code": "return_url_not_allowed", "where": "server",
     "meaning": "The return URL of a link that connects an account is not on the list of the app.",
     "fix": "Add this return URL in the Technas Console: app › API access › return URLs, then run the same command again"},
    {"code": "channel_link_unavailable", "where": "server",
     "meaning": "Connecting an account with a link is not open yet for this channel: Technas opens it account by account.",
     "fix": "Nothing to change in the command: ask Technas to open it for your account"},
    {"code": "rate_limited", "where": "server", "meaning": "Too many calls.", "fix": "Wait a minute, then run the same command again"},
    {"code": "io", "where": "command", "meaning": "A file or a folder could not be read or written.", "fix": "Check the path and its permissions"},
]

OUTCOMES = [
    {"outcome": "ok", "meaning": "The code answered.", "fix": None},
    {"outcome": "crash", "meaning": "The code raised. The person received the fallback.",
     "fix": "Read the lines: technas logs <name>. Reproduce here: technas run <folder> --message \"…\""},
    {"outcome": "timeout", "meaning": "The run took longer than Bot(timeout=…). The person received the fallback.",
     "fix": "Give outbound calls a timeout of ctx.remaining(), or raise timeout (6 at most)"},
    {"outcome": "memory", "meaning": "The run needed more than 128 MB.", "fix": "Load less at once"},
    {"outcome": "invalid_response", "meaning": "The code returned something Technas cannot send.",
     "fix": "Return a Reply (messages), a Say (calls), call.allow() / call.deny(…) / call.replace(…) (tool guard) or a "
            "dataclass, dict, list, str or ToolResult (tools): they are checked when built"},
    {"outcome": "suspended", "meaning": "Three failures in a row: the bot rests 30 seconds, the fallback is sent meanwhile.",
     "fix": "Fix the failure shown by technas logs, or go back: technas rollback <name>"},
    {"outcome": "unavailable", "meaning": "A call limit of the account was reached, or the host did not answer.",
     "fix": "Nothing to change in the code; the fallback was sent"},
]


def remedy(code: str, status: int = 0) -> Optional[str]:
    """What to do about an error code, in one sentence."""
    if code == "unavailable":
        return ("Not available for now. If the message names something to open for your account (the web, calls, handoffs), ask Technas; otherwise run the same command again later." if status
                else "Check your connection, then run the same command again.")
    return next((error["fix"] + "." for error in ERRORS if error["code"] == code), None)


# ── Read from the code ───────────────────────────────────────────────────────────────────────

def _first(doc: Optional[str]) -> str:
    lines: List[str] = []
    for line in (inspect.cleandoc(doc) if doc else "").splitlines():
        if not line.strip():
            break
        lines.append(line.strip())
    return " ".join(lines).replace("``", "`")


def _signature(function: Any, drop_self: bool = True) -> str:
    try:
        signature = inspect.signature(function)
    except (TypeError, ValueError):
        return "()"
    parameters = list(signature.parameters.values())
    if drop_self and parameters and parameters[0].name in ("self", "cls"):
        parameters = parameters[1:]
    text = str(signature.replace(parameters=parameters))
    return text.replace("technas.bot.", "").replace("technas.web.", "").replace("typing.", "").replace("'", "")


def _class(name: str, module: Any = _bot) -> Dict[str, Any]:
    cls = getattr(module, name)
    members: List[Dict[str, str]] = []
    if isinstance(cls, type) and issubclass(cls, enum.Enum):
        # Constants: the list is the whole class.
        return {"name": name, "summary": _first(cls.__doc__), "members": [],
                "constructor": ", ".join(f"{name}.{member.name}" for member in cls)}
    if dataclasses.is_dataclass(cls):
        for item in dataclasses.fields(cls):
            if not item.name.startswith("_"):
                members.append({"name": item.name, "kind": "attribute", "signature": f"{item.name}: {item.type}", "summary": ""})
    for member, value in vars(cls).items():
        if member.startswith("_"):
            continue
        if isinstance(value, _bot._Starts):
            signature = _signature(value._method)
            members.append({"name": member, "kind": "method", "summary": _first(value.__doc__),
                            "signature": f"{name}.{member}{signature} or reply.{member}{signature}"})
        elif isinstance(value, property):
            members.append({"name": member, "kind": "attribute", "signature": member, "summary": _first(value.__doc__)})
        elif isinstance(value, (staticmethod, classmethod)):
            members.append({"name": member, "kind": "method", "signature": f"{name}.{member}{_signature(value.__func__)}",
                            "summary": _first(value.__func__.__doc__)})
        elif inspect.isfunction(value):
            members.append({"name": member, "kind": "method", "signature": f"{member}{_signature(value)}",
                            "summary": _first(value.__doc__)})
    if name == "Context":
        members.insert(0, {"name": "state", "kind": "attribute", "signature": "state: dict",
                           "summary": "The memory of this conversation: change it in place (ctx.state[\"step\"] = \"address\"); "
                                      "what it holds when the handler returns is kept for the next message of the same "
                                      "person. ctx.state.clear() forgets everything."})
    return {"name": name, "summary": _first(cls.__doc__), "constructor": f"{name}{_signature(cls, drop_self=False)}",
            "members": members}


#: The commands that work with no key: everything on your machine. (The tools of `mcp` that call Technas need one.)
NO_SECRET = ("guide", "init", "run", "chat", "check", "upgrade", "mcp", "login", "logout")


def commands(parser: argparse.ArgumentParser, prefix: str = "") -> List[Dict[str, Any]]:
    """Every command of the parser, with its arguments, options and examples."""
    found: List[Dict[str, Any]] = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for name, sub in action.choices.items():
            nested = commands(sub, f"{prefix}{name} ")
            if nested:
                found += nested
                continue
            arguments, options = [], []
            for item in sub._actions:
                if isinstance(item, argparse._HelpAction):
                    continue
                if item.option_strings:
                    option: Dict[str, Any] = {"flags": list(item.option_strings), "help": item.help or "",
                                              "takes_value": item.nargs != 0, "repeatable": isinstance(item, argparse._AppendAction)}
                    if item.choices:
                        option["choices"] = list(item.choices)
                    options.append(option)
                else:
                    arguments.append({"name": item.dest, "help": item.help or "", "required": item.nargs not in ("?", "*")})
            found.append({"name": f"{prefix}{name}", "summary": sub.description or "",
                          "usage": " ".join(sub.format_usage().split()[1:]), "arguments": arguments, "options": options,
                          "examples": list(getattr(sub, "examples", [])),
                          # False: the command works with no key and no network.
                          "needs_secret": f"{prefix}{name}".split()[0] not in NO_SECRET})
    return found


def data(parser: argparse.ArgumentParser) -> Dict[str, Any]:
    """The whole guide as data: what ``technas guide --json`` prints."""
    return {
        "version": __version__,
        "summary": "Host the code of your bot at Technas: write it with objects (technas.bot), try it on your "
                   "machine, deploy it with one command. The same bot answers written messages, the files people send "
                   "(photos, voice notes, documents), voice calls (opened account by account) and steps into the "
                   "Technas AI. Open to every account.",
        "steps": STEPS,
        "example": EXAMPLE,
        "writing": WRITING,
        "commands": commands(parser),
        "exit_codes": {"0": "it worked", "1": "an error (error: <code>: <message>, one defect per line, then what to do)",
                       "2": "a wrong command line"},
        "classes": [_class(name) for name in _CLASSES],
        "exceptions": [{"name": name, "summary": _first(getattr(_bot, name).__doc__)} for name in _EXCEPTIONS],
        "tool_parameters": {"types": {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
                                      "Optional[…]": "not required", "Literal[…]": "one of these values"},
                            "rule": "The name of the function is the name of the tool; the first line of the docstring "
                                    "is its description; a `name: text` line of the docstring describes a parameter; a "
                                    "default value makes it optional; ctx, when wanted, comes last."},
        "flow": FLOW,
        "calls": {**CALLS, "example": EXAMPLE_CALLS,
                  "canvas": {**CALLS["canvas"], "classes": [{**_class(name, _canvas), **_CANVAS_BUILT.get(name, {})}
                                                              for name in _CANVAS_CLASSES]}},
        "ai": AI,
        "server": SERVER,
        "limits": limits(),
        "errors": ERRORS,
        "outcomes": OUTCOMES,
        "wire": WIRE,
        "web": {**WEB, "example": EXAMPLE_WEB, "classes": [_class(name, _web) for name in _WEB_CLASSES],
                "exceptions": [{"name": name, "summary": _first(getattr(_web, name).__doc__)} for name in _WEB_EXCEPTIONS],
                "limits": web_limits()},
        "update": UPDATE,
        "mcp": {"command": "technas mcp", "config": MCP_CONFIG,
                "note": "No MCP tool sets a secret: its value never passes through an agent. The agent gives the person "
                        "the command to run: technas secrets set <name> <KEY>."},
    }


def text(parser: argparse.ArgumentParser) -> str:
    """The whole guide as text: what ``technas guide`` prints."""
    guide = data(parser)
    out: List[str] = [f"TECHNAS HOSTED BOTS, THE GUIDE (technas {guide['version']})", "", guide["summary"], ""]

    def title(name: str) -> None:
        out.extend(["", name.upper(), "=" * len(name)])

    title("1. From the empty folder to the rollback")
    for number, step in enumerate(guide["steps"], 1):
        out.append(f"{number:>2}. {step['do']}")
        if step["command"]:
            out.append(f"      {step['command']}")

    title("2. The bot you write")
    out += ["", *("    " + line for line in guide["example"].splitlines()), ""]
    out += [f"{topic.capitalize()}. {text}" for topic, text in guide["writing"].items()] + [""]
    out.append(guide["tool_parameters"]["rule"])
    out.append("Types: " + ", ".join(f"{py} ({js})" for py, js in guide["tool_parameters"]["types"].items()) + ".")
    for cls in guide["classes"]:
        out += ["", f"{cls['constructor']}", f"    {cls['summary']}"]
        for member in cls["members"]:
            out.append(f"  .{member['signature']}" + (f"\n        {member['summary']}" if member["summary"] else ""))
    out += ["", "Exceptions (each message says what is wrong and what to do):"]
    out += [f"  {e['name']}: {e['summary']}" for e in guide["exceptions"]]

    title("3. The commands")
    out.append("Every command takes --json (the result as data) and exits with 0 (worked), 1 (error) or 2 (wrong command line).")
    for command in guide["commands"]:
        out += ["", f"technas {command['usage'].split(' ', 1)[1] if ' ' in command['usage'] else command['name']}",
                f"    {command['summary']}"]
        for option in command["options"]:
            if option["flags"] not in (["--json"], ["--no-color"]):
                out.append(f"    {', '.join(option['flags'])}: {option['help']}")
        out += [f"    $ {example}" for example in command["examples"]]

    title("4. In a WhatsApp flow")
    out.append("from technas.whatsapp import reply_with_function, ai_with_functions   (in a step that waits for free text)")
    for way in guide["flow"]:
        out.append(f"  {way['want']}: {way['python']}. {way['note']}")

    title("5. Voice calls")
    calls = guide["calls"]
    out += [calls["summary"], calls["status"], "", *("    " + line for line in calls["example"].splitlines()), ""]
    out += [f"  {h['decorator']} receives {h['receives']}, returns {h['returns']}. {h['note']}" for h in calls["handlers"]]
    modes = calls["modes"]
    out += ["", "Your code, or our AI with your tools", modes["summary"]]
    out += [f"  {one['mode']}: choose it when {one['when']}." for one in modes["choose"]]
    out += ["", *("    " + line if line else "" for line in modes["example"].splitlines())]
    out += [f"  - {rule}" for rule in modes["rules"]]
    out += ["", "What is true today:"] + [f"- {line}" for line in calls["honest"]]
    out.append("Why a call ended (call.reason): " + "; ".join(f"{k} ({v})" for k, v in calls["reasons"].items()) + ".")
    out += ["", "When the bot fails during a call (Technas decides, never the caller):"]
    out += [f"- {f['when']}: {f['then']}." for f in calls["fallbacks"]]
    stream = calls["stream"]
    out += ["", "The live stream of a call, read by your server", stream["summary"], stream["status"], "",
            *("    " + line if line else "" for line in stream["example"].splitlines()), "",
            "Your server (not the hosted bot):", "",
            *("    " + line if line else "" for line in stream["reader"].splitlines()), "",
            "Your server talks in the call (bot.call_stream(send_audio=True)):", "",
            *("    " + line if line else "" for line in stream["sender"].splitlines()), ""]
    out += [f"  - {rule}" for rule in stream["rules"]] + [f"  - A frame: {stream['frame']}"]
    show = calls["show"]
    out += ["", "An image in the video of a call, shown by the bot itself", show["summary"], show["status"], "",
            *("    " + line if line else "" for line in show["example"].splitlines()), ""]
    out += [f"  - {rule}" for rule in show["rules"]]
    canvas = calls["canvas"]
    out += ["", "The canvas: the screen of a call, drawn from your code", canvas["summary"], canvas["status"], "",
            *("    " + line if line else "" for line in canvas["example"].splitlines()), "",
            "Your own screen, object by object:", "",
            *("    " + line if line else "" for line in canvas["own"].splitlines()), ""]
    out += [f"  - {rule}" for rule in canvas["rules"]]
    out += ["", "The objects of technas.canvas:"] + [f"  {cls['name']}: {cls['constructor']}" for cls in canvas["classes"]]
    out += ["", "Try it, with no call placed:"] + [f"    {line}" for line in calls["try"]]

    title("6. Steps into the Technas AI")
    ai = guide["ai"]
    out += [ai["summary"], ai["who"], ""]
    out += [f"  {h['decorator']} receives {h['receives']}, returns {h['returns']}. None: {h['none']}. Otherwise: {h['else']}."
            for h in ai["handlers"]]
    out += [ai["replies"], "", ai["instructions"], ai["cost"],
            "Why the AI did not answer (message.reason): " + "; ".join(f"{k} ({v})" for k, v in ai["unknown_reasons"].items()) + ".",
            "", "When the bot fails in a step (Technas decides):"]
    out += [f"- {f['when']}: {f['then']}." for f in ai["fallbacks"]]
    out += ["", "Try it, with no model called:"] + [f"    {line}" for line in ai["try"]]

    title("7. On the server")
    server = guide["server"]
    out += [f"Python {server['python']} or Node {server['node']}, {server['architecture']}, {server['memory_mb']} MB.",
            f"The clock: {server['clock']}.", server["packages"], server["module"], server["sdk"], server["payment"],
            "When the code crashes, is too slow or answers wrong, the person receives the fallback of the bot: never silence."]

    title("8. The limits")
    out += [f"- {limit['text']}" for limit in guide["limits"] if limit["text"].count(" ") > 4]

    title("9. Errors and what to do")
    out += [f"- {error['code']} ({error['where']}): {error['meaning']} Do: {error['fix']}." for error in guide["errors"]]
    out += ["", "The outcome of a run (technas logs, technas invoke):"]
    out += [f"- {o['outcome']}: {o['meaning']}" + (f" Do: {o['fix']}." if o["fix"] else "") for o in guide["outcomes"]]

    title("10. From an agent (MCP)")
    import json
    out += ["technas mcp   is an MCP server on standard input and output. Configuration:",
            "    " + json.dumps(guide["mcp"]["config"], ensure_ascii=False), guide["mcp"]["note"]]

    title("11. Staying up to date")
    out.append(guide["update"]["note"])

    title("12. The wire format")
    wire = guide["wire"]
    out += [wire["note"], "technas.json: " + json.dumps(wire["technas.json"]),
            "The manifest sent (written by the Bot): " + json.dumps(wire["manifest"], ensure_ascii=False)]
    for exchange in wire["events"]:
        others = exchange.get("or")
        out += ["Receives: " + json.dumps(exchange["event"], ensure_ascii=False),
                "Answers:  " + json.dumps(exchange["answer"], ensure_ascii=False)]
        out += ["      or: " + json.dumps(other, ensure_ascii=False)
                for other in (others if isinstance(others, list) else [others] if others else [])]
        out.append("          " + exchange["rules"])
    out.append("A bare handle receives ctx with: " + ", ".join(wire["ctx"]) + ".")

    title("13. A JSON API (technas.web)")
    web = guide["web"]
    out += [web["summary"], web["status"], web["either"], "", *("    " + line for line in web["example"].splitlines()), ""]
    out += [f"{topic.capitalize()}. {text}" for topic, text in web["writing"].items()]
    for cls in web["classes"]:
        out += ["", f"{cls['constructor']}", f"    {cls['summary']}"]
        for member in cls["members"]:
            out.append(f"  .{member['signature']}" + (f"\n        {member['summary']}" if member["summary"] else ""))
    out += ["", "Exceptions:"] + [f"  {e['name']}: {e['summary']}" for e in web["exceptions"]]
    out += ["", "What Technas answers by itself, without calling your code:"]
    out += [f"- {alone['status']}" + (f" {{\"error\": \"{alone['error']}\", \"message\": \"{alone['message']}\"}}" if "error" in alone else "")
            + f": {alone['when']}." for alone in web["alone"]]
    out.append("Its own errors are {\"error\": \"<code>\", \"message\": \"<a sentence>\"}. Every answer carries: "
               + "; ".join(web["headers"]) + ".")
    out += ["", "The limits of the web:"] + [f"- {limit['text']}" for limit in web["limits"]]
    out += ["", web["local"], web["logs"], "", "Try it:"] + [f"    {line}" for line in web["try"]]
    out += ["", "The manifest sent (written by the App): " + json.dumps(web["manifest"], ensure_ascii=False),
            "Receives: " + json.dumps(web["event"], ensure_ascii=False),
            "Answers:  " + json.dumps(web["answer"], ensure_ascii=False), "          " + web["rules"]]
    return "\n".join(out) + "\n"
