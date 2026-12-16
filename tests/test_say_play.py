"""0.17.0: ``Say.play(url)`` plays an audio file AS IT IS in the call, without the voice model. ``Say.play(url)``
alone is a turn without any AI; ``Say("Question 3.").play(url)`` says the sentence, then plays the file."""

from __future__ import annotations

import pytest

from technas.bot import (MAX_PLAY_URL, MAX_PLAYS, Bot, CallKeys, CallStart, Context, Play, ReplyError, Say)

URL = "https://minio.example/technas-bot-prive/anglais/audio/q3.mp3?X-Amz-Signature=abc"


def test_only_a_file_is_a_turn_without_a_sentence():
    say = Say.play(URL)
    assert say.sentence == "" and say.plays == (Play(URL),)
    assert say.to_wire() == {"dire": "", "jouer": [{"url": URL}]}


def test_the_sentence_then_the_file_then_the_after_sentence():
    say = Say("Question 3.").play(URL, after="Tapez 1, 2, 3 ou 4.").text("La question 3.")
    assert say.to_wire() == {"dire": "Question 3.",
                             "actions": [{"type": "texte", "texte": "La question 3."}],
                             "jouer": [{"url": URL, "apres": "Tapez 1, 2, 3 ou 4."}]}


def test_files_then_hangup_keep_the_files():
    wire = Say.play(URL).play(URL).hangup().to_wire()
    assert wire["fin"] == "raccrocher" and len(wire["jouer"]) == 2


@pytest.mark.parametrize("url", ["http://example.com/a.mp3", "ftp://x", "https://x/a b.mp3", "q3.mp3",
                                 "https://x/" + "a" * MAX_PLAY_URL])
def test_https_only_and_a_clear_error(url):
    with pytest.raises(ReplyError, match="Say.play"):
        Say.play(url)


def test_three_files_at_most_and_nothing_after_hangup():
    say = Say.play(URL)
    for _ in range(MAX_PLAYS - 1):
        say = say.play(URL)
    with pytest.raises(ReplyError, match=f"{MAX_PLAYS} files at most"):
        say.play(URL)
    with pytest.raises(ReplyError, match="Nothing can follow"):
        Say("Au revoir.").hangup().play(URL)
    with pytest.raises(ReplyError, match="after"):
        Say.play(URL, after="   ")


def test_an_empty_say_without_a_file_is_still_refused():
    with pytest.raises(ReplyError, match="never silent"):
        Say("")
    with pytest.raises(ReplyError):
        Say()


def test_a_greeting_and_keys_may_be_only_files():
    bot = Bot("ecoute")

    @bot.on_call_start
    def start(call: CallStart, ctx: Context) -> Say:
        return Say.play(URL)

    @bot.on_call_keys
    def keys(entry: CallKeys, ctx: Context) -> Say:
        return Say.play(URL) if entry.keys == "*" else Say("Bonne réponse.").play(URL)

    assert bot.test_call_start().wire["jouer"] == [{"url": URL}]
    assert bot.test_call_keys("*").wire == {"dire": "", "jouer": [{"url": URL}]}
    assert bot.test_call_keys("1").wire["dire"] == "Bonne réponse."
