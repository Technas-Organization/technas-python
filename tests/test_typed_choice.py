"""A choice typed instead of tapped (« changer langue » for « Changer de langue »): the rule of the Technas hub,
played the same way here. The table of cases is a copy of the hub's, kept as it is: same rule, same answers."""

import json
from pathlib import Path

import pytest

from technas.bot import Bot, Choice, Reply
from technas._typed_choice import Option, match
from technas.functions import message_event

_TABLE = json.loads(Path(__file__).with_name("typed_choice_cases.json").read_text(encoding="utf-8"))
_LISTS = {name: [Option(i, t) for i, t in options] for name, options in _TABLE["listes"].items()}
#: The hub names its steps in French; the same steps here.
_HOW = {"egal": "equal", "repere": "mark", "contenu": "inside", "debut": "start", "proche": "close"}


@pytest.mark.parametrize("case", _TABLE["cas"], ids=lambda c: f"{c['liste']}:{c['texte']}{':quoted' if c.get('cite') else ''}")
def test_the_table_of_cases(case):
    found = match(case["texte"], _LISTS[case["liste"]], quoted=bool(case.get("cite")))
    assert (found.option.id if found else None) == case["attendu"]
    if found and case.get("comment") in _HOW:
        assert found.how == _HOW[case["comment"]]


def _bot():
    bot = Bot("langues")

    @bot.on_message
    def menu(message, ctx):
        return Reply.choices("Ton choix ?", Choice("revision", "Révision du jour"), Choice("langue", "🌍 Changer de langue"))

    @bot.on_choice("langue")
    def langue(message, ctx):
        return Reply.text(f"choice={message.choice} text={message.text} typed={message.choice_typed}")

    return bot


def test_test_message_after_a_turn_reads_the_typed_title_as_the_tap():
    bot = _bot()
    turn = bot.test_message("menu")
    turn = bot.test_message("changer langue", state=turn.state, after=turn)
    assert turn.reply.texts == ("choice=langue text=🌍 Changer de langue typed=changer langue",)


def test_without_after_or_with_a_sentence_the_text_arrives_as_it_is():
    bot = _bot()
    turn = bot.test_message("menu")
    assert bot.test_message("changer langue", state=turn.state).reply.offered      # no `after`: a text, the menu again
    assert bot.test_message("hello there", after=turn).reply.offered


def test_free_text_is_never_read_as_a_button():
    bot = Bot("dictee")

    @bot.on_message
    def dictee(message, ctx):
        if message.choice == "terminer":
            return Reply.text("fini")
        return Reply.text(f"reçu : {message.text}").choices("Écris la phrase, ou :", Choice("terminer", "Terminer"),
                                                             free_text=True)

    turn = bot.test_message("go")
    assert turn.wire["actions"][-1]["libre"] is True and turn.reply.free_text
    assert bot.test_message("terminer", after=turn).reply.texts[0] == "reçu : terminer"
    assert "libre" not in Reply.choices("x", a="A").to_wire()["actions"][-1]


def test_free_text_is_true_or_false():
    with pytest.raises(Exception):
        Reply.choices("x", Choice("a", "A"), free_text="yes")


def test_the_event_says_what_was_typed():
    event = message_event("🌍 Changer de langue", choice="langue", choice_typed="changer langue")
    assert event["choice"] == "langue" and event["choice_typed"] == "changer langue"
    assert "choice_typed" not in message_event("x", choice_typed="ignored without a choice")
