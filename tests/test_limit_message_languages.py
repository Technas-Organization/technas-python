"""The text at a limit, one per language of the person: LimitMessage.per_language (0.38.0)."""

import json

import pytest

from technas.bot import (Allowed, Bot, BotError, Country, Language, Langue, LimitMessage, MessageDeLimite, PerUser,
                         Period, Say)
from technas.functions import FunctionsError, read_manifest
from technas.limits import LIMIT_MESSAGE_LANGUAGES, MAX_LIMIT_MESSAGE, countries_to_wire
from tests.test_call_limits import _folder


def test_the_plain_form_is_unchanged():
    message = LimitMessage("  You can call me again {reprise}.  ", times=2)
    assert message.to_wire() == {"texte": "You can call me again {reprise}.", "fois": 2}
    assert list(message.to_wire()) == ["texte", "fois"]
    assert (message.text, message.times, message.texts, message.is_per_language) == (
        "You can call me again {reprise}.", 2, None, False)
    assert repr(message) == "LimitMessage('You can call me again {reprise}.', times=2)"
    assert message.text_for(Language.DE) == message.text_for(Language.FR) == message.text    # as written, to everyone
    assert MessageDeLimite("À demain !", fois=3).to_wire() == {"texte": "À demain !", "fois": 3}
    for wrong in ("", "   ", "x" * (MAX_LIMIT_MESSAGE + 1), 3, None):
        with pytest.raises(ValueError, match="1 to 1000 characters"):
            LimitMessage(wrong)
    for wrong in (0, 6, True, "1"):
        with pytest.raises(ValueError, match="from 1 to 5"):
            LimitMessage("À demain.", times=wrong)


def test_a_text_per_language_goes_to_the_wire_by_its_two_letters():
    message = LimitMessage.per_language({Language.FR: " Tu pourras me rappeler {reprise}. ",
                                         Language.EN: "You can call me again {reprise}."})
    assert message.to_wire() == {"textes": {"en": "You can call me again {reprise}.",
                                            "fr": "Tu pourras me rappeler {reprise}."}, "fois": 1}
    assert "texte" not in message.to_wire() and message.is_per_language and message.text is None
    assert message.text_for(Language.FR) == message.text_for(Language.FR_TG) == "Tu pourras me rappeler {reprise}."
    assert message.text_for(Language.DE) is None                     # the sentence of Technas, in German
    assert repr(message) == ("LimitMessage.per_language({Language.FR: 'Tu pourras me rappeler {reprise}.', "
                             "Language.EN: 'You can call me again {reprise}.'}, default=None, times=1)")
    with pytest.raises(TypeError):
        message.texts[Language.DE] = "…"                             # what was checked stays what is sent


def test_the_default_is_the_text_of_the_languages_not_written():
    message = LimitMessage.per_language({Language.DE: "Bis {reprise}."}, default=" See you {reprise}. ", times=3)
    assert message.to_wire() == {"textes": {"de": "Bis {reprise}."}, "fois": 3, "texte": "See you {reprise}."}
    assert message.text_for(Language.DE) == "Bis {reprise}." and message.text_for(Language.IT) == "See you {reprise}."
    every = LimitMessage.per_language({Language(code): code for code in LIMIT_MESSAGE_LANGUAGES})
    assert sorted(every.to_wire()["textes"]) == sorted(LIMIT_MESSAGE_LANGUAGES) == ["de", "en", "es", "fr", "it", "pt"]


def test_in_french_it_is_the_same_object():
    assert Langue is Language
    french = MessageDeLimite.par_langue({Langue.FR: "À demain.", Langue.PT: "Até amanhã."}, defaut="See you.", fois=2)
    english = LimitMessage.per_language({Language.FR: "À demain.", Language.PT: "Até amanhã."}, default="See you.",
                                        times=2)
    assert isinstance(french, MessageDeLimite) and french.to_wire() == english.to_wire() == {
        "textes": {"fr": "À demain.", "pt": "Até amanhã."}, "fois": 2, "texte": "See you."}


@pytest.mark.parametrize("texts, said", [
    ({}, "at least one text"),
    (None, "at least one text"),
    ([("fr", "À demain.")], "at least one text"),
    ({"fr": "À demain."}, "never a bare text"),                      # an object, not two letters
    ({Language.NL: "Tot morgen."}, "Language.NL"),                   # Technas does not write Dutch
    ({Language.FR_FR: "À demain."}, "Language.FR, Language.EN"),     # a language, not a language and a country
    ({Country.FR: "À demain."}, "not a language"),
    ({Language.FR: ""}, "the text of Language.FR is a text of 1 to 1000"),
    ({Language.FR: "   "}, "the text of Language.FR"),
    ({Language.FR: "x" * (MAX_LIMIT_MESSAGE + 1)}, "1 to 1000 characters"),
    ({Language.FR: None}, "the text of Language.FR"),
])
def test_what_per_language_refuses(texts, said):
    with pytest.raises(ValueError) as refused:
        LimitMessage.per_language(texts)
    assert said in str(refused.value)


def test_per_language_refuses_a_wrong_default_and_wrong_times():
    for wrong in ("", "  ", "x" * (MAX_LIMIT_MESSAGE + 1), 3):
        with pytest.raises(ValueError, match="default=…"):
            LimitMessage.per_language({Language.FR: "À demain."}, default=wrong)
    for wrong in (0, 6, True):
        with pytest.raises(ValueError, match="from 1 to 5"):
            LimitMessage.per_language({Language.FR: "À demain."}, times=wrong)
    with pytest.raises(ValueError, match="never a bare text"):
        LimitMessage("À demain.").text_for("fr")


def _answers(bot: Bot) -> Bot:
    @bot.on_message
    def answer(message):
        return None

    @bot.on_call_speech
    def speech(turn):
        return Say("Bonjour.")
    return bot


def test_the_manifest_carries_the_texts_for_messages_and_for_calls():
    bot = _answers(Bot("accueil"))
    written = MessageDeLimite.par_langue({Langue.FR: "Reviens {reprise}.", Langue.EN: "Come back {reprise}."})
    spoken = LimitMessage.per_language({Language.DE: "Ruf {reprise} an."}, default="Call again {reprise}.", times=2)
    bot.limits(PerUser(messages=50, per=Period.DAY), PerUser(calls=3, per=Period.DAY), message=written,
               call_message=spoken)
    manifest = json.loads(json.dumps(bot.manifest()))
    assert manifest["mot_de_limite"] == {"textes": {"en": "Come back {reprise}.", "fr": "Reviens {reprise}."},
                                         "fois": 1}
    assert manifest["limites_d_appel"]["mot"] == {"textes": {"de": "Ruf {reprise} an."}, "fois": 2,
                                                  "texte": "Call again {reprise}."}


def test_the_anti_abuse_text_and_a_refused_country_take_one_text_for_everyone():
    per_language = LimitMessage.per_language({Language.FR: "Trop, {reprise}."}, default="Too many, {reprise}.")
    for option in ("abuse_message", "message_anti_abus"):
        bot = _answers(Bot("accueil"))
        with pytest.raises(BotError, match="ONE text for everyone") as refused:
            bot.limits(**{option: per_language})
        assert "LimitMessage.per_language" in str(refused.value) and "mot_anti_abus" not in bot.manifest()
    bot = _answers(Bot("accueil"))
    with pytest.raises(BotError, match="refused country takes ONE text for everyone"):
        bot.countries(Allowed(Country.TG), message=per_language)
    assert "pays" not in bot.manifest()
    with pytest.raises(ValueError, match="ONE text for everyone"):
        countries_to_wire((Allowed(Country.TG),), per_language)       # what t.functions.set_countries writes
    # The plain form is still taken at both places.
    bot.limits(abuse_message=LimitMessage("Trop, {reprise}."))
    bot.countries(Allowed(Country.TG), message=LimitMessage("Togo only."))
    assert bot.manifest()["mot_anti_abus"] == {"texte": "Trop, {reprise}.", "fois": 1}
    assert bot.manifest()["pays"]["mot"] == {"texte": "Togo only.", "fois": 1}


def _written(word):
    return {"nom": "accueil", "runtime": "python", "entree": "bot.py", "evenements": ["call.speech", "limit.reached"],
            "limites_d_appel": {"limites": [{"appels": 3, "periode": "jour"}], "mot": word}}


@pytest.mark.parametrize("word", [
    {"texte": "À bientôt {reprise}", "fois": 1},
    {"textes": {"fr": "À bientôt {reprise}", "en": "See you {reprise}"}, "fois": 5},
    {"textes": {"de": "Bis {reprise}"}, "texte": "See you {reprise}"},
    LimitMessage.per_language({Language.IT: "A {reprise}."}, default="See you.", times=2).to_wire(),
])
def test_check_accepts_the_word_of_calls_per_language(tmp_path, word):
    root = _folder(tmp_path, "def handle(event, ctx):\n    return {}\n", json.dumps(_written(word)))
    assert read_manifest(root)["limites_d_appel"]["mot"] == word


@pytest.mark.parametrize("word", [
    {"fois": 1},                                                     # neither texte nor textes
    {"textes": {}, "fois": 1},
    {"textes": {}, "texte": "See you.", "fois": 1},
    {"textes": {"nl": "Tot morgen."}},
    {"textes": {"fr-FR": "À demain."}},
    {"textes": {"fr": ""}},
    {"textes": {"fr": "x" * (MAX_LIMIT_MESSAGE + 1)}},
    {"textes": ["À demain."]},
    {"textes": {"fr": "À demain."}, "texte": "  "},
    {"textes": {"fr": "À demain."}, "fois": 6},
    {"textes": {"fr": "À demain."}, "langue": "fr"},
])
def test_check_refuses_a_wrong_word_of_calls_per_language(tmp_path, word):
    root = _folder(tmp_path, "def handle(event, ctx):\n    return {}\n", json.dumps(_written(word)))
    with pytest.raises(FunctionsError) as refused:
        read_manifest(root)
    assert any("`limites_d_appel.mot`" in defect and "textes" in defect for defect in refused.value.defects)
