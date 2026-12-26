"""0.13.0: a reminder (``ctx.later``) or a return address (``ctx.callback``) asked during a voice call. While the
person is still on the line, Technas plays it on the call channel (``due.on_call``): the voice says the texts
returned, the links and files leave by message. Otherwise the same answer is written."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from technas import _tui
from technas.bot import Bot, BotError, CallbackResult, Channel, Due, Reply, ReplyError, Say
from technas.functions import FunctionsError, callback_event, due_event
from tests.test_cli_calls import _call, _run

ORDER_BOT = '''from technas.bot import Bot, Reply, Say

bot = Bot("commandes")


@bot.on_message
def hello(message):
    return "Bonjour"


@bot.on_call_speech
def speech(turn):
    return Say("Donnez votre numéro.")


@bot.on_call_keys
def keys(entry, ctx):
    ctx.later(after=5, data={"commande": entry.digits})
    return Say("Je regarde votre commande, restez en ligne.")


@bot.on_due
def checked(due):
    return (Reply.text(f"Votre commande {due.data['commande']} est expédiée.")
            .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))


handle = bot.handle
'''


def _order_bot() -> Bot:
    bot = Bot("commandes")
    bot.on_message(lambda message: "Bonjour")
    bot.on_call_speech(lambda turn: Say("Donnez votre numéro."))

    @bot.on_call_keys
    def keys(entry, ctx):
        ctx.later(after=5, data={"commande": entry.digits})
        return Say("Je regarde votre commande, restez en ligne.")

    bot.on_due(lambda due: Reply.text(f"Votre commande {due.data['commande']} est expédiée.")
               .link("Suivre", button="Ouvrir", url="https://example.com/c/42"))
    return bot


def _folder(tmp_path: Path) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(ORDER_BOT, encoding="utf-8")
    return root


def test_channel_call_on_call_and_call_id():
    assert Channel.CALL == "call"
    on_call = Due.from_event({"type": "task.due", "channel": "call", "call": "abc"})
    assert on_call.on_call and on_call.call_id == "abc" and on_call.channel is Channel.CALL
    written = Due.from_event({"type": "task.due", "call": "abc"})
    assert not written.on_call and written.call_id is None and written.channel is Channel.WHATSAPP
    result = CallbackResult.from_event({"type": "task.callback", "channel": "call", "call": "abc"})
    assert result.on_call and result.call_id == "abc"


def test_a_turn_of_a_call_asks_a_reminder():
    bot = _order_bot()
    spoken = bot.test_call_keys("42")
    assert spoken.say.sentence == "Je regarde votre commande, restez en ligne."
    assert [one.data for one in spoken.later] == [{"commande": "42"}]
    wire = bot.handle({"type": "call.keys", "keys": "42#", "end": "terminator", "call": "c1", "from": "1"})
    assert wire["plus_tard"] == [{"dans_s": 5, "data": {"commande": "42"}}]
    assert wire["dire"] == "Je regarde votre commande, restez en ligne."


def test_a_turn_of_a_call_without_on_due_says_what_is_missing():
    bot = Bot("sans_rappel")
    bot.on_message(lambda message: "ok")
    bot.on_call_speech(lambda turn, ctx: (ctx.later(after=5), Say("x"))[1])
    with pytest.raises(BotError, match="has none: add @bot.on_due"):
        bot.test_call_speech("x")


def test_on_the_call_the_voice_says_the_texts_and_the_link_leaves_by_message():
    bot = _order_bot()
    said = bot.test_due({"commande": "42"}, channel=Channel.CALL)
    assert said.say.sentence == "Votre commande 42 est expédiée."
    assert [one.url for one in said.reply.links] == ["https://example.com/c/42"] and said.sent
    written = bot.test_due({"commande": "42"})
    assert written.say is None and written.reply.texts[0] == "Votre commande 42 est expédiée."
    wire = bot.handle({"type": "task.due", "channel": "call", "call": "c1", "data": {"commande": "42"}, "from": "1"})
    assert wire == {"dire": "Votre commande 42 est expédiée.",
                    "actions": [{"type": "lien", "texte": "Suivre", "bouton": "Ouvrir", "url": "https://example.com/c/42"}]}


def test_on_the_call_a_say_a_handoff_a_string_or_nothing():
    bot = Bot("voix")
    bot.on_message(lambda message: "ok")

    @bot.on_due
    def back(due):
        if due.data == "say":
            return Say("C'est prêt.").document("https://example.com/a.pdf", name="a.pdf").hangup()
        if due.data == "handoff":
            return Reply.text("Je ne trouve pas.").handoff("Je vous passe un conseiller.")
        if due.data == "string":
            return "Rien de neuf."
        return None

    say = bot.test_due("say", channel=Channel.CALL)
    assert say.say.hangs_up and say.reply.attachments[0].name == "a.pdf"
    handed = bot.test_due("handoff", channel=Channel.CALL)
    assert handed.say.hands_off and handed.say.sentence == "Je ne trouve pas. Je vous passe un conseiller." and handed.reply is None
    assert bot.test_due("string", channel=Channel.CALL).say.sentence == "Rien de neuf."
    nothing = bot.test_due(None, channel=Channel.CALL)
    assert nothing.say is None and nothing.reply is None and not nothing.sent
    assert bot.handle({"type": "task.due", "channel": "call", "call": "c1", "data": None, "from": "1"}) == {"actions": []}
    wire = bot.handle({"type": "task.due", "channel": "call", "call": "c1", "data": "handoff", "from": "1"})
    assert wire == {"dire": "Je ne trouve pas. Je vous passe un conseiller.", "fin": "humain"}


def test_the_wrong_type_for_the_channel_is_a_clear_error():
    bot = Bot("erreurs")
    bot.on_message(lambda message: "ok")
    bot.on_due(lambda due: Reply.text("x" * 400).text("y" * 400) if due.data == "long" else Say("Seulement à la voix."))
    with pytest.raises(ReplyError, match="returned a Say.*on_call is False.*Return a Reply"):
        bot.test_due("say")
    with pytest.raises(ReplyError, match="the voice says them, 600 characters at most"):
        bot.test_due("long", channel=Channel.CALL)
    other = Bot("autre")
    other.on_message(lambda message: "ok")
    other.on_due(lambda due: 42)
    with pytest.raises(ReplyError, match="still on the call"):
        other.test_due(None, channel=Channel.CALL)
    with pytest.raises(BotError, match="Channel.CALL"):
        other.test_due(None, channel="sms")


def test_a_return_address_asked_during_a_call_played_on_the_call():
    bot = Bot("document")
    bot.on_message(lambda message: "ok")
    bot.on_call_speech(lambda turn, ctx: (ctx.callback(expires=60, data={"doc": "a1"}), Say("Je le demande, restez en ligne."))[1])
    bot.on_callback(lambda result: Reply.text("Votre document arrive par message." if result.on_call else "Votre document.")
                    .document("https://example.com/d.pdf", name="d.pdf"))
    assert len(bot.test_call_speech("le document").callbacks) == 1
    offer = {"id": "a" * 32, "url": f"https://bot.technas.fr/fonctions/retours/{'a' * 32}", "token": "t" * 43}
    wire = bot.handle({"type": "call.speech", "text": "x", "call": "c1", "from": "1", "callbacks": [offer]})
    assert wire["retours"] == [{"id": "a" * 32, "expire_s": 60, "data": {"doc": "a1"}}]
    said = bot.test_callback({"ok": True}, data={"doc": "a1"}, channel=Channel.CALL)
    assert said.say.sentence == "Votre document arrive par message."
    assert said.reply.attachments[0].url == "https://example.com/d.pdf"
    assert bot.test_callback({"ok": True}, data={"doc": "a1"}).reply.texts[0] == "Votre document."


def test_the_events_of_a_try_on_the_call():
    assert (due_event(None, channel="call")["channel"], due_event(None, channel="call")["call"]) == ("call", "essai")
    assert "channel" not in due_event(None)
    assert callback_event(None, channel="call")["channel"] == "call"
    with pytest.raises(FunctionsError, match='"telegram", "technas_chat" or "call"'):
        due_event(None, channel="sms")


def test_the_terminal_plays_the_reminder_on_the_call(tmp_path):
    root = _folder(tmp_path)
    code, out, err, _ = _run(["run", str(root), "--call-keys", "42", "--state", "{}", "--no-color"])
    assert code == 0, err
    assert "--due '{\"commande\": \"42\"}' --channel call" in out or "--due '{\"commande\":\"42\"}' --channel call" in out, out
    code, out, err, _ = _run(["run", str(root), "--due", '{"commande": "42"}', "--channel", "call", "--state", "{}", "--no-color"])
    assert code == 0, err
    assert "on the call" in out and "Votre commande 42 est expédiée." in out, out
    code, _, err, _ = _run(["run", str(root), "--message", "x", "--channel", "call"])
    assert code == 2 and "--channel call goes with --due or --callback" in err
    code, _, err, _ = _run(["invoke", "commandes", "--due", "{}", "--channel", "call"])
    assert code == 2 and "--channel call is played on this machine only" in err
    text, failed = _call("technas_run", {"directory": str(root), "due": {"commande": "42"}, "channel": "call", "state": {}})
    assert not failed and json.loads(text)["response"]["dire"] == "Votre commande 42 est expédiée.", text
    lines = _tui.asked_later(_tui.Style(), {"plus_tard": [{"dans_s": 5, "data": {"a": 1}}]}, "technas run .", 1, True)
    assert lines and lines[0].endswith("--channel call)")
    assert any("hangs up" in line for line in _tui.answer(_tui.Style(), {"dire": "Bonjour", "fin": "raccrocher"}, {"type": "task.due"}))
