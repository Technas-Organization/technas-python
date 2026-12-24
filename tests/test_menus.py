"""``technas.menus``: a menu with sub-menus, declared once, for writing and for calls."""

import json
from pathlib import Path

import pytest

from technas.bot import (Bot, BotError, Calls, Channel, KeysEnd, Language, MenuPhrases, Menu, MenuChoice, Reply, ReplyError,
                         Say)
from technas.menus import CallSettings, MenuTree, Option, Recordings

SEEN = []


def hours(pick, ctx):
    SEEN.append(pick)
    return "Nous ouvrons de 8 h à 18 h."


def order(pick):
    SEEN.append(pick)
    return f"La commande {pick.option.value} part demain."


def both(pick, ctx):
    return Say("Au revoir.").hangup() if pick.on_call else Reply.text("Au revoir.")


ORDERS = MenuTree("Quelle commande ?", Option("La dernière", order, value="42", after_silence=5),
                  Option("La précédente", order, value="41"))
TREE = MenuTree("Que voulez-vous faire ?", Option("Nos horaires", hours, said="nos horaires", words=("ouverture",)),
                Option("Mes commandes", ORDERS), Option("Finir", both), Option("Rien", lambda pick: None),
                welcome="Bienvenue à la boutique.")
HOME = ("Pour nos horaires, faites le 1. Pour Mes commandes, faites le 2. Pour Finir, faites le 3. Pour Rien, faites le 4. "
        "Pour réécouter, faites l'étoile.")


@pytest.fixture(autouse=True)
def _seen():
    SEEN.clear()


def shop(tree=TREE, **given):
    bot = Bot("boutique", language="fr")
    bot.menu(tree, **{"calls": True, **given})
    return bot


def press(bot, key, state, **more):
    return bot.test_call_keys(key, end=KeysEnd.MAX, state=state, **more)


def titles(turn):
    return [choice.title for choice in turn.reply.offered]


def tap(bot, turn, title):
    chosen = next(choice for choice in turn.reply.offered if choice.title == title)
    return bot.test_message(title, choice=chosen.id, state=turn.state)


# ── In writing ───────────────────────────────────────────────────────────────

def test_any_message_opens_the_menu_and_a_tap_goes_down_then_back():
    bot = shop()
    home = bot.test_message("bonjour")
    assert home.reply.texts == ("Bienvenue à la boutique.\n\nQue voulez-vous faire ?",)
    assert titles(home) == ["Nos horaires", "Mes commandes", "Finir", "Rien"]
    sub = tap(bot, home, "Mes commandes")
    assert sub.reply.texts == ("Quelle commande ?",) and titles(sub) == ["La dernière", "La précédente", "Menu précédent"]
    assert tap(bot, sub, "Menu précédent").reply.texts == ("Que voulez-vous faire ?",)        # no second welcome
    done = tap(bot, sub, "La précédente")
    assert done.reply.texts == ("La commande 41 part demain.",) and titles(done) == ["Menu précédent"]
    assert tap(bot, done, "Menu précédent").reply.texts == ("Quelle commande ?",)
    pick = SEEN[-1]
    assert not pick.on_call and pick.message.choice and [o.id for o in pick.path] == ["mes_commandes", "la_precedente"]


def test_a_function_returns_a_reply_nothing_or_a_menu():
    bot = shop(MenuTree("Quoi ?", Option("Finir", both), Option("Rien", lambda pick: None),
                        Option("Commandes", lambda pick: ORDERS.after("D'abord ceci.")), Option("Les voir", ORDERS)))
    home = bot.test_message("x")
    assert tap(bot, home, "Finir").reply.texts == ("Au revoir.",) and not tap(bot, home, "Finir").reply.offered
    assert tap(bot, home, "Rien").reply.texts == ("Quoi ?",)
    assert tap(bot, home, "Commandes").reply.texts == ("D'abord ceci.", "Quelle commande ?")


def test_your_own_handlers_keep_their_messages_and_the_word_menu_opens_it():
    bot = shop(calls=False)

    @bot.on_message
    def talk(message, ctx):
        return TREE if message.text == "aide" else "Je réponds."

    @bot.on_choice("oui")
    def yes(message, ctx):
        return "Oui !"

    assert bot.test_message("bonjour").reply.texts == ("Je réponds.",)
    assert bot.test_message("oui", choice="oui").reply.texts == ("Oui !",)
    assert bot.test_message("x", choice="autre").reply.texts == ("Je réponds.",)
    assert titles(bot.test_message(" MENU "))[0] == "Nos horaires"
    assert bot.test_message("aide").reply.texts == ("Que voulez-vous faire ?",)


def test_your_own_choice_is_yours_even_when_the_menu_answers_everything_else():
    bot = shop()

    @bot.on_choice("oui")
    def yes(message, ctx):
        return "Oui !"

    assert bot.test_message("oui", choice="oui").reply.texts == ("Oui !",)


def test_an_old_button_whose_option_is_gone_opens_the_first_menu():
    assert shop().test_message("Ancien", choice="menu_0123456789ab").reply.texts == ("Que voulez-vous faire ?",)


def test_an_id_keeps_the_buttons_when_the_title_changes():
    def button(title):
        return shop(MenuTree("Quoi ?", Option(title, hours, id="hours"))).test_message("x").reply.offered[0].id
    assert button("Nos horaires") == button("Horaires")


def test_the_same_question_goes_to_every_written_channel():
    bot = Bot("boutique", language="fr", channels=[Channel.WHATSAPP, Channel.INSTAGRAM, Channel.MESSENGER])
    bot.menu(TREE)
    for channel in (Channel.INSTAGRAM, Channel.MESSENGER):
        assert len(bot.test_message("x", channel=channel).reply.offered) == 4
    assert bot.manifest()["evenements"] == ["whatsapp.message", "instagram.message", "messenger.message"]


# ── On a call ────────────────────────────────────────────────────────────────

def test_a_call_reads_the_menu_with_everything_a_menu_needs():
    bot = shop()
    start = bot.test_call_start()
    assert start.say.sentence == f"Bienvenue à la boutique. Que voulez-vous faire ? {HOME}"
    wire = start.wire["menu"]
    assert [c["touche"] for c in wire["choix"]] == ["1", "2", "3", "4"] and wire["relire"] == "*"
    assert wire["choix"][0]["annonce"] == "Choix 1 : nos horaires." and wire["voix"] is False
    assert (wire["silence_s"], wire["lectures_max"]) == (20, 3) and wire["au_revoir"] and "defaut" not in wire
    assert set(bot.manifest()["evenements"]) == {"whatsapp.message", "call.start", "call.speech", "call.keys"}


def test_keys_go_down_and_back_and_a_silence_takes_the_default_option():
    bot = shop()
    sub = press(bot, "2", bot.test_call_start().state)
    assert sub.say.sentence == ("Quelle commande ? Pour La dernière, faites le 1. Pour La précédente, faites le 2. "
                                "Pour le menu précédent, faites le 0. Pour réécouter, faites l'étoile.")
    assert (sub.wire["menu"]["silence_s"], sub.wire["menu"]["defaut"]) == (5, "1")
    assert press(bot, "0", sub.state).say.sentence == f"Que voulez-vous faire ? {HOME}"
    done = press(bot, "1", sub.state, silent=True)
    assert SEEN[-1].silent and SEEN[-1].on_call and not SEEN[-1].spoken
    assert done.say.sentence == ("La commande 42 part demain. Pour le menu précédent, faites le 0. "
                                 "Pour réécouter, faites l'étoile.")
    assert done.wire["menu"]["silence_s"] == 20 and "defaut" not in done.wire["menu"]
    assert press(bot, "0", done.state).say.sentence.startswith("Quelle commande ?")


def test_the_event_of_technas_says_that_nobody_answered():
    bot = shop()
    at = press(bot, "2", bot.test_call_start().state).state
    bot.handle({"type": "call.keys", "keys": "1", "end": "max", "from": "22890000000", "silent": True, "state": at})
    assert SEEN[-1].silent and SEEN[-1].sender == "22890000000"
    bot.handle({"type": "call.keys", "keys": "1", "end": "max", "from": "22890000000", "state": at})
    assert not SEEN[-1].silent


def test_a_say_leaves_the_menu_and_nothing_reads_it_again():
    bot = shop()
    home = bot.test_call_start().state
    bye = press(bot, "3", home)
    assert bye.say.hangs_up and "_menu" not in bye.state
    assert press(bot, "4", home).say.sentence.startswith("Que voulez-vous faire ?")


def test_words_that_are_no_choice_read_the_menu_again_then_the_call_ends():
    bot = shop()
    state = bot.test_call_start().state
    for _ in range(2):
        turn = bot.test_call_speech("euh", state=state)
        assert turn.say.sentence.startswith("Je n'ai pas compris votre choix. Que voulez-vous faire ?")
        state = turn.state
    end = bot.test_call_speech("euh", state=state)
    assert end.say.hangs_up and end.say.sentence == "Je n'ai pas eu de réponse. À bientôt."


def test_every_setting_of_a_call_can_be_changed_or_turned_off():
    off = shop(calls=CallSettings(silence=None, readings=None, repeat=None, back=None, sounds=False, voice_line=False))
    start = off.test_call_start()
    assert not {"silence_s", "lectures_max", "relire", "au_revoir"} & set(start.wire["menu"])
    assert start.say.no_sounds and start.say.no_voice_line
    assert "menu précédent" not in press(off, "2", start.state).say.sentence
    on = shop(calls=CallSettings(spoken=True, second_listen=True, silence=9, readings=5, repeat="0", back="*",
                                 phrases=MenuPhrases(option="Pour {label}, tape {key}.")))
    wire = on.test_call_start().wire["menu"]
    assert "voix" not in wire and wire["seconde_ecoute"] and (wire["silence_s"], wire["lectures_max"]) == (9, 5)
    assert wire["relire"] == "0" and wire["choix"][0]["mots"] == ["nos horaires", "Nos horaires", "ouverture"]
    assert "Pour nos horaires, tape 1." in on.test_call_start().say.sentence


def test_your_own_call_handlers_lead_and_return_the_menu():
    bot = shop()

    @bot.on_call_start
    def greet(call, ctx):
        return Say("Bonjour. Que puis-je faire ?")

    @bot.on_call_speech
    def listen(turn, ctx):
        return TREE.after("Voici le menu.")

    @bot.on_call_keys
    def typed(entry, ctx):
        return f"Code {len(entry.keys)}."

    assert bot.test_call_start().say.menu is None
    assert bot.test_call_keys("1", state={}).say.sentence == "Code 1."            # no menu is being read
    opened = bot.test_call_speech("le menu")
    assert opened.say.sentence.startswith("Voici le menu. Que voulez-vous faire ?")
    assert press(bot, "1", opened.state).say.sentence.startswith("Nous ouvrons")
    assert bot.test_call_keys("77", state=opened.state).say.sentence == "Code 2."


def test_a_menu_for_calls_only_or_for_writing_only():
    calls = shop(written=False)
    assert "whatsapp.message" not in calls.manifest()["evenements"]
    assert shop(calls=False).manifest()["evenements"] == ["whatsapp.message"]
    with pytest.raises(BotError, match="has no @bot.on_message"):
        calls.test_message("x")


# ── One person at a time: languages, options from a function ─────────────────

def test_the_menu_speaks_the_language_of_the_person():
    tree = MenuTree({Language.FR: "Que faire ?", Language.EN: "What now?"},
                    Option({Language.FR: "Nos horaires", Language.EN: "Opening hours"}, hours))
    bot = shop(tree)
    assert titles(bot.test_message("x")) == ["Nos horaires"]
    english = bot.test_message("x", profile={"langue": "en"})
    assert english.reply.texts == ("What now?",) and titles(english) == ["Opening hours"]
    assert bot.test_call_start(profile={"language": "en"}).say.sentence.startswith(
        "What now? For Opening hours, press 1.")
    assert titles(bot.test_message("x", profile={"langue": "de"})) == ["Nos horaires"]      # not written in German
    assert tap(bot, english, "Opening hours")


def test_a_function_gives_the_options_of_this_person():
    def themes(ctx):
        return [Option(name, order, value=name) for name in ctx.profile.get("themes", ["Voyage"])]

    bot = shop(MenuTree("Quoi ?", Option("Un thème", MenuTree("Lequel ?", options=themes))))
    profile = {"themes": ["Cuisine", "Sport"]}
    home = bot.test_message("x", profile=profile)
    sub = bot.test_message("x", choice=home.reply.offered[0].id, profile=profile)
    assert titles(sub) == ["Cuisine", "Sport", "Menu précédent"]
    assert bot.test_message("x", choice=sub.reply.offered[1].id, profile=profile).reply.texts == (
        "La commande Sport part demain.",)
    call = press(bot, "1", bot.test_call_start().state, profile=profile)
    assert press(bot, "2", call.state, profile=profile).say.sentence.startswith("La commande Sport")


# ── Recordings ───────────────────────────────────────────────────────────────

def test_a_recorded_menu_is_played_and_a_changed_one_is_read(tmp_path):
    whole = f"Bienvenue à la boutique. Que voulez-vous faire ? {HOME}"
    path = tmp_path / "menus.json"
    assert Recordings.load(path).url(whole) is None                               # nothing recorded yet
    path.write_text(json.dumps({"base_url": "https://media.example.com/m/", "voice": "marin",
                                "files": {Recordings.name_of(whole): "a.mp3"}}))
    bot = shop(calls=CallSettings(recordings=Recordings.load(path)))
    start = bot.test_call_start()
    assert start.wire["dire"] == "" and start.wire["jouer"][0]["url"] == "https://media.example.com/m/a.mp3"
    assert press(bot, "2", start.state).say.sentence.startswith("Quelle commande ?")
    assert ("fr", whole) in bot._tree.sentences() and len(bot._tree.sentences()) == 3


# ── Mistakes are told when the file loads ────────────────────────────────────

@pytest.mark.parametrize("wrong, says", [
    (lambda: Option("Horaires", hours(type("P", (), {})(), None)), "without parentheses"),
    (lambda: MenuTree("Quoi ?"), "options"),
    (lambda: MenuTree("Quoi ?", *(Option(f"N {i}", hours) for i in range(10))), "1 to 9 options"),
    (lambda: MenuTree("Quoi ?", Option("A", hours), Option("A", hours)), "the id 'a'"),
    (lambda: MenuTree("Quoi ?", Option("A", hours, key="1"), Option("B", hours, key="1")), "the key '1'"),
    (lambda: MenuTree("Quoi ?", Option("A", hours, after_silence=4), Option("B", hours, after_silence=4)), "One option"),
    (lambda: Option("A", hours, after_silence=2), "from 3 to 120"),
    (lambda: Option("A", hours, key="0"), "\"1\" to \"9\""),
    (lambda: shop(MenuTree("Quoi ?", Option("Un titre bien trop long pour un bouton", hours))), "20"),
    (lambda: shop(MenuTree("Quoi ? " * 60, Option("A", hours))), "400 at most"),
    (lambda: shop(MenuTree("Quoi ?", Option("A", lambda: "x"))), "takes the pick"),
    (lambda: shop(MenuTree("Q", Option("A", MenuTree("R", Option("B", hours), welcome="W")))), "first menu only"),
    (lambda: shop(written=False, calls=False), "calls=True"),
    (lambda: CallSettings(second_listen=True), "spoken=True"),
    (lambda: CallSettings(repeat="0"), "two different keys"),
    (lambda: Recordings("http://x", {"a": "b"}), "https"),
])
def test_a_mistake_is_told_at_once(wrong, says):
    with pytest.raises((BotError, ReplyError)) as error:
        wrong()
    assert says in str(error.value)


def test_one_menu_per_bot_not_with_our_ai_and_not_a_stranger():
    bot = shop()
    with pytest.raises(BotError, match="called once"):
        bot.menu(TREE)
    with pytest.raises(BotError, match="Calls.AI"):
        Bot("essai", calls=Calls.AI).menu(TREE, calls=True)
    with pytest.raises(BotError, match="not in the menu"):
        shop(MenuTree("Quoi ?", Option("A", lambda pick: ORDERS))).test_message(
            "x", choice=shop(MenuTree("Quoi ?", Option("A", hours))).test_message("x").reply.offered[0].id)


# ── ``Menu`` itself ──────────────────────────────────────────────────────────

def test_a_menu_counts_its_silence_and_its_readings():
    one = MenuChoice("1", "le test")
    assert not {"silence_s", "defaut", "au_revoir", "lectures_max"} & set(Menu("Bonjour.", one).to_wire())
    wire = Menu("Bonjour.", one, silence=4, default="1", max_readings=2, goodbye="Salut.").to_wire()
    assert (wire["silence_s"], wire["defaut"], wire["lectures_max"], wire["au_revoir"]) == (4, "1", 2, "Salut.")
    assert Menu("Hi.", one, silence=20, language="en").to_wire()["au_revoir"] == "I did not get an answer. Goodbye."
    for wrong in ({"silence": 2}, {"silence": 121}, {"silence": True}, {"default": "1"}, {"silence": 4, "default": "2"},
                  {"max_readings": 0}, {"max_readings": 11}, {"silence": 4, "goodbye": " "}):
        with pytest.raises(ReplyError):
            Menu("Bonjour.", one, **wrong)
    with pytest.raises(ReplyError, match="goodbye"):
        Menu("Woezɔ.", one, language="ee", silence=20, phrases=MenuPhrases("{label} {key}", "{label}", "…", "?"))


# ── The guides ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["AGENTS.md", "README.md", "README.fr.md"])
def test_the_ten_lines_of_the_guides_are_a_whole_bot(name):
    import re
    import textwrap
    from pathlib import Path
    text = (Path(__file__).resolve().parents[1] / name).read_text(encoding="utf-8")
    code = next(block for block in re.findall(r"^ *```python\n(.*?)^ *```", text, flags=re.S | re.M) if "bot.menu(" in block)
    made = {}
    exec(textwrap.dedent(code), made)                                             # noqa: S102 - our own guide
    bot = made["bot"]
    assert titles(bot.test_message("bonjour")) == ["Nos horaires", "Mes commandes"]
    sub = press(bot, "2", bot.test_call_start().state)
    assert sub.wire["menu"]["defaut"] == "1" and press(bot, "2", sub.state).say.sentence.startswith("Elle est livrée.")


ROOT = Path(__file__).resolve().parents[1]


def _play(bot):
    opened = bot.test_message("bonjour")
    assert [c.title for c in opened.reply.actions[0].choices] == ["Test de niveau", "Conversation"]
    start = bot.test_call_start()
    themes = bot.test_call_keys("2", end=KeysEnd.MAX, state=start.state)
    assert themes.wire["menu"]["defaut"] == "1" and themes.wire["menu"]["silence_s"] == 5
    chosen = bot.test_call_keys("1", end=KeysEnd.MAX, state=themes.state, silent=True)
    assert "où est la gare" in chosen.wire["dire"]
    return start, themes


def test_the_guide_in_ten_lines_is_a_whole_bot():
    text = (ROOT / "docs/un-menu-en-10-lignes.md").read_text(encoding="utf-8")
    scope = {}
    exec(text.split("```python\n")[1].split("```")[0], scope)
    start, themes = _play(scope["bot"])
    assert start.wire["dire"].startswith("Que veux-tu faire ? Pour Test de niveau, faites le 1. Pour Conversation, faites le 2.")


def test_the_example_plays_its_own_recordings():
    folder = ROOT / "examples/dodokpo_menu"
    scope = {"__file__": str(folder / "bot.py")}
    exec((folder / "bot.py").read_text(encoding="utf-8"), scope)
    start, themes = _play(scope["bot"])
    for turn in (start, themes):
        name = turn.wire["jouer"][0]["url"].rsplit("/", 1)[1]
        assert turn.wire["dire"] == "" and (folder / "menus" / name).stat().st_size > 50_000


# ── The menu that invites the caller to say the name of a choice (0.71.0) ─────


def test_a_menu_invites_the_caller_to_say_the_name_only_when_told():
    choices = (MenuChoice("1", "le test"), MenuChoice("2", "le bilan"))
    off, on = Menu("Bienvenue.", *choices, repeat="9"), Menu("Bienvenue.", *choices, repeat="9", say_labels=True)
    assert off.sentence == "Bienvenue. Pour le test, faites le 1. Pour le bilan, faites le 2. Pour réécouter, faites le 9."
    assert on.sentence == ("Bienvenue. Dites « le test », ou faites le 1. Dites « le bilan », ou faites le 2. "
                           "Pour réécouter, faites le 9.")
    assert off.to_wire() == on.to_wire()          # only the sentence changes: keys, numbers and words are the same


@pytest.mark.parametrize("language, sentence", [
    ("en", "Say \"the test\", or press 1."), ("de", "Sagen Sie „the test“ oder drücken Sie die 1."),
    ("es", "Diga «the test» o pulse 1.")])
def test_the_invitation_is_ready_in_the_four_languages(language, sentence):
    assert Menu("", MenuChoice("1", "the test"), language=language, say_labels=True).sentence == sentence


def test_the_invitation_is_yours_to_write():
    phrases = MenuPhrases(say_option="Dis « {label} », ou tape {key}.")
    assert Menu("", MenuChoice("*", "le test"), phrases=phrases, say_labels=True).sentence == "Dis « le test », ou tape étoile."
    with pytest.raises(ReplyError, match="say_option"):
        MenuPhrases(say_option="Dis « {label} ».")
    with pytest.raises(ReplyError, match="say_option"):
        Menu("", MenuChoice("1", "o teste"), language="pt", say_labels=True,
             phrases=MenuPhrases(option="{label}: {key}.", announce="{label}.", wait="…a", unknown="Não."))


@pytest.mark.parametrize("wrong", [{"say_labels": "yes"}, {"say_labels": True, "voice": False}])
def test_an_invitation_to_say_needs_a_menu_that_listens(wrong):
    with pytest.raises(ReplyError, match="say_labels"):
        Menu("", MenuChoice("1", "le test"), **wrong)


def test_the_tree_invites_too_and_only_with_spoken():
    said = shop(calls=CallSettings(spoken=True, say_labels=True)).test_call_start().say.sentence
    assert "Dites « nos horaires », ou faites le 1." in said and "Pour nos horaires" not in said
    assert "Dites «" not in shop(calls=CallSettings(spoken=True)).test_call_start().say.sentence
    with pytest.raises(BotError, match="spoken=True"):
        CallSettings(say_labels=True)
