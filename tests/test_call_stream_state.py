"""Who receives the live stream of a call: one client, its resume after a cut, the stop by a person or by the bot, and
``@bot.on_call_stream``. The reader talks to ``replay``, on this machine: no call is placed."""

from __future__ import annotations

import asyncio
from typing import Any, Optional

import pytest

from technas import stream as flux
from technas.bot import (Bot, BotError, CallStreamChange, CallStreamEnd, CallStreamState, CallTurn, ReplyError,
                         Say)
from technas.functions import FunctionsError, call_stream_event
from technas.stream import StreamError, StreamStopped, StreamTaken, connect, replay


def _bot(**options: Any) -> Bot:
    bot = Bot("accueil", language="fr", **options)
    bot.call_stream()
    bot.on_call_start(lambda call: Say("Bonjour."))

    @bot.on_call_speech
    def answer(turn: CallTurn) -> Say:
        if "coupe" in turn.text:
            turn.stream.close()
        return Say("Oui.")
    return bot


def _run(essay: Any) -> Any:
    return asyncio.run(asyncio.wait_for(essay, 20))


# ── the reader ───────────────────────────────────────────────────────────────

def test_attack_a_second_client_with_the_secret_is_refused_and_the_first_goes_on() -> None:
    async def essay() -> None:
        async with replay(seconds=5) as played:
            async with connect(played.url, played.secret) as first:
                await first.__anext__()
                flux._RESUME.clear()                                     # another process: it holds the secret only
                with pytest.raises(StreamTaken) as refused:
                    await connect(played.url, played.secret).open()
                assert refused.value.code == "taken" and played.secret not in str(refused.value)
                assert isinstance(await first.__anext__(), flux.Audio)
            with pytest.raises(StreamTaken):                            # the first left: the secret opens nothing more
                await connect(played.url, played.secret).open()
            assert played.connections == 1 and played.refused == 2
    _run(essay())


def test_after_a_cut_the_same_process_comes_back_by_calling_connect_again() -> None:
    async def essay() -> None:
        async with replay(seconds=5) as played:
            async with connect(played.url, played.secret) as one:
                await one.__anext__()
                await played._current[0].close(1012, "restart")
                with pytest.raises(StreamError) as cut:
                    while True:
                        await one.__anext__()
                assert cut.value.close_code == 1012 and "Connect again" in str(cut.value) and not one.stopped
            async with connect(played.url, played.secret) as two:
                await two.__anext__()
            assert played.connections == 2 and played.refused == 0
    _run(essay())


def test_another_process_comes_back_with_the_token_and_repr_never_shows_it() -> None:
    async def essay() -> None:
        async with replay(seconds=5) as played:
            async with connect(played.url, played.secret) as one:
                token = one.resume_token
                assert token and token not in repr(one) and token not in repr(one.format) and token != played.secret
            flux._RESUME.clear()
            async with connect(played.url, played.secret, resume=token) as two:
                await two.__anext__()
            assert played.connections == 2
    _run(essay())


@pytest.mark.parametrize("by_bot, who, code", [(False, "person", 4003), (True, "bot", 4004)])
def test_a_stop_ends_the_loop_without_an_error_and_nobody_comes_back(by_bot: bool, who: str, code: int) -> None:
    async def essay() -> None:
        async with replay(seconds=5) as played:
            async with connect(played.url, played.secret) as stream:
                await stream.__anext__()
                await played.stop(by_bot=by_bot)
                async for _ in stream:
                    pass
                assert (stream.stopped, stream.stopped_by, stream.ended, stream.close_code) == (True, who, False, code)
                with pytest.raises(StreamError):
                    await stream.send_audio(b"\0" * 640)
            with pytest.raises(StreamStopped) as refused:
                await connect(played.url, played.secret).open()
            assert refused.value.code == "stopped"
    _run(essay())


def test_the_end_of_the_call_is_not_a_stop() -> None:
    async def essay() -> None:
        async with replay(seconds=0.1) as played:
            async with connect(played.url, played.secret) as stream:
                async for _ in stream:
                    pass
                assert stream.ended and not stream.stopped and stream.stopped_by is None
    _run(essay())


def test_the_tokens_kept_are_bounded() -> None:
    async def essay() -> None:
        flux._RESUME.clear()
        flux._RESUME.update({(f"wss://x/{i}", "s"): "t" for i in range(flux._RESUME_MAX)})
        async with replay(seconds=1) as played:
            async with connect(played.url, played.secret):
                pass
            assert len(flux._RESUME) == flux._RESUME_MAX and (played.url, played.secret) in flux._RESUME
        flux._RESUME.clear()
    _run(essay())


# ── the bot ──────────────────────────────────────────────────────────────────

def test_the_handler_receives_typed_states_and_may_say_a_sentence_or_end_the_stream() -> None:
    bot, seen = _bot(), []

    @bot.on_call_stream
    def changed(change: CallStreamChange) -> Optional[Say]:
        seen.append(change)
        if change.state == CallStreamState.STOPPED:
            return Say("D'accord.")
        if change.state == CallStreamState.REFUSED:
            change.stream.close()
        return None

    stopped = bot.test_call_stream(CallStreamState.STOPPED, duration=12)
    assert stopped.say.sentence == "D'accord." and not stopped.closes_stream
    assert seen[0].state is CallStreamState.STOPPED and seen[0].reason is CallStreamEnd.STOPPED and seen[0].duration == 12
    refused = bot.test_call_stream("refused")
    assert refused.say is None and refused.closes_stream and refused.wire == {"flux": "fermer"}
    assert bot.test_call_stream("connected", resumed=True).wire == {} and seen[-1].resumed is True
    assert "call.stream_state" in bot.manifest()["evenements"]


def test_the_event_as_technas_sends_it() -> None:
    bot, seen = _bot(), []
    bot.on_call_stream(lambda change: seen.append(change))
    bot.handle({"type": "call.stream_state", "call": "k3", "from": "22890000000", "turn": 2, "elapsed": 31,
                "stream": {"state": "disconnected", "reason": "lost", "duration": 9}})
    assert (seen[0].state, seen[0].reason, seen[0].duration, seen[0].id) == (
        CallStreamState.DISCONNECTED, CallStreamEnd.LOST, 9, "k3")
    bot.handle({"type": "call.stream_state", "stream": {"state": "paused", "duration": True}})
    assert seen[1].state == "paused" and seen[1].duration is None       # a newer Technas: never an error


def test_any_turn_of_a_call_may_end_the_stream_and_a_bot_without_one_has_none() -> None:
    assert _bot().test_call_speech("coupe").closes_stream and not _bot().test_call_speech("bonjour").closes_stream
    bot, seen = Bot("sans", language="fr"), []

    @bot.on_call_speech
    def answer(turn: CallTurn) -> Say:
        seen.append(turn.stream)
        return Say("Oui.")
    assert bot.test_call_speech("bonjour").wire.get("flux") is None and seen == [None]


def test_the_start_of_a_call_may_refuse_the_stream() -> None:
    bot = Bot("accueil", language="fr")
    bot.call_stream()
    bot.on_call_speech(lambda turn: Say("Oui."))

    @bot.on_call_start
    def start(call: Any) -> Say:
        call.stream.close()
        return Say("Bonjour.")
    assert bot.test_call_start().closes_stream


@pytest.mark.parametrize("answer", [Say("Je passe la main.").handoff(), Say.silence()])
def test_what_does_not_belong_there_is_refused(answer: Say) -> None:
    bot = _bot()
    bot.on_call_stream(lambda change: answer)
    with pytest.raises(ReplyError, match="on_call_stream"):
        bot.test_call_stream("connected")


def test_it_needs_a_stream() -> None:
    bot = Bot("accueil", language="fr")
    bot.on_call_speech(lambda turn: Say("Oui."))
    bot.on_call_stream(lambda change: None)
    with pytest.raises(BotError, match="call_stream"):
        bot.manifest()


@pytest.mark.parametrize("wrong", [dict(state="gone"), dict(state="connected", duration=3),
                                   dict(state="stopped", duration=-1), dict(state="stopped", reason="tired")])
def test_a_wrong_try_says_what_to_write(wrong: Any) -> None:
    bot = _bot()
    bot.on_call_stream(lambda change: None)
    with pytest.raises(BotError):
        bot.test_call_stream(**wrong)
    with pytest.raises(FunctionsError):
        call_stream_event(**wrong)
