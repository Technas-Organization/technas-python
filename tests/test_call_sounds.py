"""0.54.0: a bot chooses the sounds of its calls.

``Say("…").without_sounds()`` in ``@bot.on_call_start``: no opening jingle and no waiting music (a caller took the
jingle for "unavailable", 22/12/2026). ``Keypad(sound=KeySound.SOFT)``: the short sound played as soon as a key is
pressed, or none."""

from __future__ import annotations

import pytest

from technas.bot import Bot, CallKeys, CallStart, CallTurn, Clavier, Context, KeySound, Keypad, ReplyError, Say


def _bot(greeting: Say, turn: Say = Say("Oui.")) -> Bot:
    bot = Bot("menu_bot")

    @bot.on_call_start
    def start(call: CallStart, ctx: Context) -> Say:
        return greeting

    @bot.on_call_speech
    def speech(said: CallTurn, ctx: Context) -> Say:
        return turn

    @bot.on_call_keys
    def keys(entry: CallKeys, ctx: Context) -> Say:
        return turn

    return bot


def test_without_sounds_goes_on_the_wire_at_call_start():
    spoken = _bot(Say("Bonjour, c'est Dodokpo.").without_sounds()).test_call_start()
    assert spoken.wire == {"dire": "Bonjour, c'est Dodokpo.", "sans_sons": True}


def test_without_it_nothing_changes():
    assert _bot(Say("Bonjour, c'est Dodokpo.")).test_call_start().wire == {"dire": "Bonjour, c'est Dodokpo."}


def test_it_is_kept_along_the_chain_with_the_other_choices():
    say = Say("Bonjour.").without_sounds().without_voice_line().play("https://example.com/a.mp3")
    assert say.no_sounds and say.no_voice_line
    wire = say.to_wire()
    assert wire["sans_sons"] is True and wire["sans_ligne"] is True and wire["jouer"] == [{"url": "https://example.com/a.mp3"}]
    assert Say("Bonjour.").without_voice_line().without_sounds().play("https://example.com/a.mp3").to_wire() == wire


@pytest.mark.parametrize("event", ["speech", "keys"])
def test_during_the_call_it_is_refused(event):
    bot = _bot(Say("Bonjour, c'est Dodokpo."), Say("Oui.").without_sounds())
    with pytest.raises(ReplyError, match="on_call_start"):
        bot.test_call_speech("allô") if event == "speech" else bot.test_call_keys("1")


def test_every_copy_of_a_say_keeps_every_field():
    """A Say was copied field by field: a new field was lost by .text(), .hangup(), .live()… Each copy keeps all."""
    start = Say("Bonjour.").without_sounds()
    assert start.text("Un mot.").no_sounds
    assert start.link("Suivre", button="Ouvrir", url="https://example.com").no_sounds
    assert start.play("https://example.com/a.mp3").no_sounds
    assert start.without_voice_line().no_sounds
    assert start.live("You chat in English.").no_sounds
    assert start.end_live().no_sounds
    assert start.hangup().no_sounds
    assert start.handoff().no_sounds


def test_the_copies_change_only_what_they_say():
    silent = Say.silence(wait=600)
    assert (silent.silent, silent.wait, silent.sentence) == (True, 600, "")
    assert silent.text("Écris ici.").wait == 600
    assert silent.without_voice_line().wait is None
    said = Say("Au revoir.").text("Merci.")
    assert said.hangup().to_wire() == {"dire": "Au revoir.", "fin": "raccrocher",
                                       "actions": [{"type": "texte", "texte": "Merci."}]}
    assert said.handoff().hands_off and said.handoff().texts == ("Merci.",)


def test_the_key_sound_goes_in_the_manifest():
    bot = _bot(Say("Bonjour, c'est Dodokpo."))
    bot.keypad(Keypad(max_keys=1, sound=KeySound.SOFT))
    assert bot.manifest()["clavier"] == {"saisie_max": 1, "son": "touche_douce"}


@pytest.mark.parametrize("sound, wire", [(KeySound.CLICK, "touche"), (KeySound.SOFT, "touche_douce"),
                                         (KeySound.RISING, "touche_montante"), (KeySound.NONE, "")])
def test_each_key_sound(sound, wire):
    assert Keypad(sound=sound).to_wire() == {"saisie_max": 32, "son": wire}


def test_no_key_sound_named_means_the_default_and_nothing_on_the_wire():
    assert Keypad(max_keys=1).to_wire() == {"saisie_max": 1}
    assert repr(Keypad(max_keys=1)) == "Keypad(max_keys=1)"
    assert repr(Keypad(max_keys=1, sound=KeySound.NONE)) == "Keypad(max_keys=1, sound=KeySound.NONE)"


@pytest.mark.parametrize("bad", ["touche", "", True, 1])
def test_a_key_sound_is_a_keysound_never_a_bare_text(bad):
    with pytest.raises(ValueError, match="KeySound"):
        Keypad(sound=bad)  # type: ignore[arg-type]


def test_in_french():
    assert Clavier(touches_max=1, son=KeySound.RISING).to_wire() == {"saisie_max": 1, "son": "touche_montante"}
