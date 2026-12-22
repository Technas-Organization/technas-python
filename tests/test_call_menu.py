"""0.53.0: the menu of a call, as an object.

A caller (22/12/2026): "whether it is the keypad or the voice, it must announce the choice made before going on";
one menu announced the choice, another did not and left a long silence. ``Menu`` carries the choices to Technas,
which announces the choice at once, says a waiting sentence, reads the menu again on an unknown entry, and hears
a choice said aloud. The bot cannot forget a step."""

from __future__ import annotations

import pytest

from technas.bot import (Bot, BotError, CallKeys, CallStart, CallTurn, Context, KeysEnd, Language, Menu, MenuChoice,
                         MenuPhrases, ReplyError, Say)

MENU = Menu(
    "Bienvenue chez Dodokpo.",
    MenuChoice("1", "le test de niveau"),
    MenuChoice("2", "la révision", words=("réviser",)),
    MenuChoice("3", "la conversation en direct", words=("conversation", "parler")),
    repeat="9", language=Language.FR)


def _bot(menu: Menu = MENU, keys: bool = True) -> Bot:
    bot = Bot("menu_bot")

    @bot.on_call_start
    def start(call: CallStart, ctx: Context) -> Say:
        return menu.say()

    @bot.on_call_speech
    def speech(said: CallTurn, ctx: Context) -> Say:
        return menu.say("Je n'ai pas compris.")

    if keys:
        @bot.on_call_keys
        def chosen(entry: CallKeys, ctx: Context) -> Say:
            choice = menu.choice(entry)
            if choice is None:
                return menu.say()
            return Say(f"{choice.label}, {'dit' if entry.spoken else 'tapé'}.")

    return bot


# ── what the voice reads, and what Technas receives ─────────────────────────────

def test_the_menu_reads_the_intro_each_choice_and_the_key_that_repeats():
    assert MENU.sentence == ("Bienvenue chez Dodokpo. Pour le test de niveau, faites le 1. Pour la révision, faites "
                             "le 2. Pour la conversation en direct, faites le 3. Pour réécouter, faites le 9.")
    assert MENU.say().sentence == MENU.sentence
    assert MENU.say("Test fini : 8 sur 10.").sentence == "Test fini : 8 sur 10. " + MENU.sentence


def test_the_say_carries_the_menu_on_the_wire():
    assert _bot().test_call_start().wire == {"dire": MENU.sentence, "menu": {
        "choix": [
            {"touche": "1", "annonce": "Choix 1 : le test de niveau.", "mots": ["le test de niveau"]},
            {"touche": "2", "annonce": "Choix 2 : la révision.", "mots": ["la révision", "réviser"]},
            {"touche": "3", "annonce": "Choix 3 : la conversation en direct.",
             "mots": ["la conversation en direct", "conversation", "parler"]}],
        "attente": "Un instant.", "inconnu": "Je n'ai pas compris votre choix.", "langue": "fr", "relire": "9"}}


def test_a_say_without_a_menu_has_no_menu_on_the_wire():
    assert "menu" not in Say("Bonjour.").to_wire()


def test_the_menu_survives_a_chain_and_goes_with_without_sounds():
    say = MENU.say().without_sounds().text("Le menu, par écrit.")
    assert say.menu is MENU and say.to_wire()["menu"] == MENU.to_wire() and say.to_wire()["sans_sons"] is True


@pytest.mark.parametrize("language, sentence, announce, wait, unknown", [
    (Language.FR, "Pour le test, faites le 1. Pour réécouter, faites l'étoile.", "Choix 1 : le test.",
     "Un instant.", "Je n'ai pas compris votre choix."),
    (Language.EN, "For le test, press 1. To hear this again, press star.", "Choice 1: le test.", "One moment.",
     "I did not get your choice."),
    (Language.DE, "Für le test drücken Sie die 1. Zum Wiederholen drücken Sie die Sterntaste.", "Auswahl 1: le test.",
     "Einen Moment.", "Ich habe Ihre Auswahl nicht verstanden."),
    (Language.ES, "Para le test, pulse 1. Para volver a escuchar, pulse asterisco.", "Opción 1: le test.",
     "Un momento.", "No he entendido su opción."),
])
def test_the_ready_sentences_exist_in_four_languages(language, sentence, announce, wait, unknown):
    menu = Menu(MenuChoice("1", "le test"), repeat="*", language=language)
    wire = menu.to_wire()
    assert menu.sentence == sentence and wire["choix"][0]["annonce"] == announce
    assert (wire["attente"], wire["inconnu"], wire["langue"], wire["relire"]) == (wait, unknown, language.value, "*")


def test_a_regional_language_takes_the_sentences_of_its_language():
    assert Menu(MenuChoice("1", "the test"), language=Language.EN_GB).to_wire()["langue"] == "en"
    assert Menu(MenuChoice("1", "the test"), language=Language.EN_GB).sentence == "For the test, press 1."


def test_phrases_change_the_sentences_and_keep_the_others():
    tu = Menu("Salut.", MenuChoice("1", "le test"), repeat="9",
              phrases=MenuPhrases(option="Pour {label}, fais le {key}.", unknown="Je n'ai pas compris ton choix."))
    assert tu.sentence == "Salut. Pour le test, fais le 1. Pour réécouter, faites le 9."
    wire = tu.to_wire()
    assert wire["inconnu"] == "Je n'ai pas compris ton choix." and wire["attente"] == "Un instant."
    assert wire["choix"][0]["annonce"] == "Choix 1 : le test."


def test_another_language_needs_its_sentences():
    with pytest.raises(ReplyError, match="fr, en, de and es"):
        Menu(MenuChoice("1", "o teste"), language=Language.PT)
    pt = Menu(MenuChoice("1", "o teste"), language=Language.PT, phrases=MenuPhrases(
        option="Para {label}, prima {key}.", announce="Opção {key}: {label}.", wait="Um momento.",
        unknown="Não percebi a sua escolha."))
    assert pt.sentence == "Para o teste, prima 1." and pt.to_wire()["langue"] == "pt"
    with pytest.raises(ReplyError, match="repeat="):             # the key that repeats needs its sentence too
        Menu(MenuChoice("1", "o teste"), repeat="9", language=Language.PT, phrases=pt.phrases)


def test_keys_only_is_said_on_the_wire_and_the_voice_is_the_default():
    assert Menu(MenuChoice("1", "le test"), voice=False).to_wire()["voix"] is False
    assert "voix" not in MENU.to_wire()


def test_a_long_label_is_not_a_word_to_say_but_stays_announced():
    long = "la conversation en direct avec votre professeur particulier de ce soir"
    wire = Menu(MenuChoice("1", long, words=("conversation",))).to_wire()
    assert wire["choix"][0]["mots"] == ["conversation"] and long in wire["choix"][0]["annonce"]
    assert "mots" not in Menu(MenuChoice("1", long)).to_wire()["choix"][0]


# ── the choice, pressed or said ─────────────────────────────────────────────────

def test_the_choice_is_read_from_the_entry_pressed_or_said():
    bot = _bot()
    assert bot.test_call_keys("3", end=KeysEnd.MAX).say.sentence == "la conversation en direct, tapé."
    assert bot.test_call_keys("3", end=KeysEnd.MAX, spoken=True).say.sentence == "la conversation en direct, dit."
    assert MENU.choice(CallKeys(keys="2")).label == "la révision" and MENU.choice("2").key == "2"
    assert MENU.choice(CallKeys(keys="7")) is None and MENU.choice(CallKeys(keys="12")) is None
    assert MENU.choice(CallKeys(keys="9")) is None               # the key that repeats is no choice


def test_spoken_comes_from_the_event_and_is_false_without_it():
    bot = _bot()
    event = {"type": "call.keys", "keys": "2", "end": "max", "call": "c1", "from": "22890000000"}
    assert bot.handle({**event, "spoken": True})["dire"] == "la révision, dit."
    assert bot.handle(event)["dire"] == "la révision, tapé."
    assert bot.handle({**event, "spoken": "yes"})["dire"] == "la révision, tapé."
    assert CallKeys(keys="1").spoken is False


def test_spoken_in_a_local_test_is_one_key():
    with pytest.raises(BotError, match="one key"):
        _bot().test_call_keys("12", spoken=True)


# ── what cannot be written ──────────────────────────────────────────────────────

def test_a_menu_needs_on_call_keys():
    with pytest.raises(ReplyError, match="on_call_keys"):
        _bot(keys=False).test_call_start()
    with pytest.raises(ReplyError, match="on_call_keys"):
        _bot(keys=False).test_call_speech("Allô ?")


@pytest.mark.parametrize("build, match", [
    (lambda: Menu("Bienvenue."), "from 1 to 12 choices"),
    (lambda: Menu("x", *[MenuChoice(k, "un choix") for k in "0123456789*"], MenuChoice("1", "encore"),
                  MenuChoice("2", "encore")), "from 1 to 12 choices"),
    (lambda: Menu(MenuChoice("1", "a"), MenuChoice("1", "b")), "one key, one choice"),
    (lambda: Menu(MenuChoice("1", "a"), repeat="1"), "already the key of a choice"),
    (lambda: Menu(MenuChoice("1", "a"), repeat="#"), "never a choice"),
    (lambda: MenuChoice("#", "retour"), "never a choice"),
    (lambda: MenuChoice("12", "douze"), "one key"),
    (lambda: MenuChoice("1", ""), "empty"),
    (lambda: MenuChoice("1", "x" * 121), "120 at most"),
    (lambda: MenuChoice("1", "a", words="conversation"), "tuple"),
    (lambda: MenuChoice("1", "a", words=tuple("abcdefgh")), "7 words at most"),
    (lambda: MenuChoice("1", "a", words=("…",)), "nobody can say it"),
    (lambda: Menu("x", "1"), "MenuChoice objects"),
    (lambda: Menu(MenuChoice("1", "a"), language=3), "Language"),
    (lambda: Menu(MenuChoice("1", "a"), voice="yes"), "True"),
    (lambda: Menu(MenuChoice("1", "a"), phrases="Pour {label}"), "MenuPhrases"),
    (lambda: MenuPhrases(option="Faites le {key}."), "{label}"),
    (lambda: MenuPhrases(option="Pour {label}."), "{key}"),
    (lambda: MenuPhrases(announce="Choix fait."), "{label}"),
    (lambda: MenuPhrases(repeat="Pour réécouter."), "{key}"),
    (lambda: MenuPhrases(wait="x" * 201), "200 at most"),
    (lambda: Menu(MenuChoice("1", "x" * 100), phrases=MenuPhrases(announce="y" * 110 + " {label}")), "announcement"),
])
def test_a_menu_of_travers_is_refused_with_how_to_write_it(build, match):
    with pytest.raises(ReplyError, match=match):
        build()


def test_a_key_may_be_a_digit_and_the_intro_may_be_left_out():
    assert MenuChoice(3, "la conversation").key == "3"
    assert Menu(MenuChoice("1", "le test")).sentence == "Pour le test, faites le 1."


@pytest.mark.parametrize("finish", [lambda say: say.hangup(), lambda say: say.handoff(),
                                    lambda say: say.live("You chat in English."), lambda say: say.end_live()])
def test_a_menu_waits_for_a_choice_so_it_ends_nothing(finish):
    with pytest.raises(ReplyError, match="waits for a choice"):
        finish(MENU.say())


def test_a_say_takes_a_menu_only_from_a_menu():
    with pytest.raises(ReplyError, match="MENU.say"):
        Say("Faites le 1.", menu={"choix": []})


def test_a_menu_too_long_for_a_greeting_is_refused_like_any_say():
    huge = Menu("x" * 300, *[MenuChoice(k, "un choix assez long pour remplir") for k in "123456"])
    assert len(huge.sentence) > 400
    with pytest.raises(ReplyError):
        _bot(huge).test_call_start()


def test_two_menus_with_the_same_content_are_equal():
    again = Menu("Bienvenue chez Dodokpo.", MenuChoice("1", "le test de niveau"),
                 MenuChoice("2", "la révision", words=("réviser",)),
                 MenuChoice("3", "la conversation en direct", words=("conversation", "parler")), repeat="9")
    assert again == MENU and hash(again) == hash(MENU) and again != Menu(MenuChoice("1", "le test"))
    assert "MenuChoice" in repr(MENU)


def test_a_recorded_menu_is_played_and_carried():
    url = "https://media.example.org/menu_fr.mp3"
    menu = Menu("Bienvenue.", MenuChoice("1", "le test"), repeat="9", audio=url)
    say = menu.say()
    assert say.sentence == "" and [play.url for play in say.plays] == [url] and say.menu is menu
    wire = say.to_wire()
    assert wire["menu"] == menu.to_wire() and wire["jouer"][0]["url"] == url and wire["dire"] == ""
    before = menu.say("Test fini.")
    assert before.sentence == "Test fini." and [play.url for play in before.plays] == [url]


def test_a_recorded_menu_needs_a_public_https_address():
    with pytest.raises(ReplyError):
        Menu(MenuChoice("1", "le test"), audio="http://media.example.org/menu.mp3")


def test_each_event_of_a_call_says_what_the_voice_has_used_so_far():
    from technas.bot import CallEnd, CallTurn, CallUsage
    raw = {"jetons": {"audio_out": 1500, "text_in": 40, "bad": -1, "flag": True}, "modele": "m"}
    keys = CallKeys.from_event({"keys": "3", "end": "max", "usage": raw})
    assert keys.usage == CallUsage(tokens={"audio_out": 1500, "text_in": 40}, model="m") and keys.usage.total == 1540
    assert CallTurn.from_event({"text": "hi", "usage": raw}).usage.total == 1540
    assert CallEnd.from_event({"usage": raw}).usage.tokens["audio_out"] == 1500
    for nothing in (None, {}, {"jetons": {}}, {"jetons": "x"}, "x"):
        assert CallKeys.from_event({"keys": "3", "usage": nothing}).usage is None
