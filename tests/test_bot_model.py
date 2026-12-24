"""0.75.0: the AI model of a whole bot, ``Bot(…, model=…)``, or of one call. No test reaches a real network."""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any, List

import httpx
import pytest

import technas
from technas import Model
from technas.bot import Bot, BotError, Context, Message, Setting, SettingError

EVENT = {"type": "whatsapp.message", "from": "22890000000", "text": "Bonjour", "id": "wamid.1"}
RAW = SimpleNamespace(secrets={"TECHNAS_SECRET": "tps_test_pk_x.whsec_y"}, function="conseil")
CHOICE = Setting("modele", default=Model.FAST, choices=[Model.FAST, Model.CLAUDE_SONNET_4_6])


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> List[Any]:
    """The model of each request that leaves, with the real SDK in front of a fake network."""
    seen: List[Any] = []
    real = httpx.Client

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content).get("model"))
        return httpx.Response(200, json={"id": "c", "choices": [{"message": {"content": "Oui"}}], "credits_charged": 1})

    monkeypatch.setattr(httpx, "Client", lambda *a, **k: real(transport=httpx.MockTransport(answer)))
    return seen


def _bot(**options: Any) -> Bot:
    bot = Bot("conseil", sdk=True, **options)

    @bot.on_message
    def answer(message: Message, ctx: Context) -> str:
        ask = [{"role": "user", "content": message.text}]
        ctx.technas.llm.chat(messages=ask)
        ctx.technas.llm.chat(messages=ask, model=Model.EXPERT)
        return str(ctx.model)

    return bot


def test_the_model_of_the_bot_is_the_one_of_its_calls_and_a_call_wins(sent: List[Any]) -> None:
    answer = _bot(model=Model.CLAUDE_SONNET_4_6).handle(EVENT, RAW)
    assert sent == ["technas/claude-sonnet-4-6", "technas-expert"]
    assert "technas/claude-sonnet-4-6" in json.dumps(answer)


def test_without_a_model_nothing_changes(sent: List[Any]) -> None:
    bot = _bot()
    bot.handle(EVENT, RAW)
    assert sent == [None, "technas-expert"] and bot.model is None and "reglages" not in bot.manifest()


def test_the_owner_changes_the_model_without_deploying(sent: List[Any]) -> None:
    bot = _bot(model=CHOICE)
    assert bot.manifest()["reglages"] == [CHOICE.to_wire()]
    assert CHOICE.to_wire()["choix"] == ["technas-fast", "technas/claude-sonnet-4-6"]
    bot.handle(EVENT, RAW)
    bot.handle({**EVENT, "settings": {"modele": "technas/claude-sonnet-4-6"}}, RAW)
    bot.handle({**EVENT, "settings": {"modele": "gone"}}, RAW)          # a value the bot no longer allows: the default
    assert sent[::2] == ["technas-fast", "technas/claude-sonnet-4-6", "technas-fast"]


def test_the_same_setting_may_also_be_declared_and_a_trial_reads_it(sent: List[Any]) -> None:
    bot = _bot(model=CHOICE, settings=[CHOICE])
    assert list(bot.settings) == ["modele"]
    fake = SimpleNamespace(llm=SimpleNamespace(chat=lambda **_: None))
    assert bot.test_message("Bonjour", technas=fake).reply.texts == ("technas-fast",)
    turn = bot.test_message("Bonjour", technas=fake, settings={"modele": Model.CLAUDE_SONNET_4_6})
    assert turn.reply.texts == ("technas/claude-sonnet-4-6",) and sent == []


@pytest.mark.parametrize("options, error, said", [
    ({"model": Model.FAST}, BotError, "sdk=True"),
    ({"model": "", "sdk": True}, BotError, "Model.CLAUDE_SONNET_4_6"),
    ({"model": 4, "sdk": True}, BotError, "Model.CLAUDE_SONNET_4_6"),
    ({"model": Setting("modele", default=3), "sdk": True}, SettingError, "Model"),
    ({"model": CHOICE, "sdk": True, "settings": [Setting("modele", default="x")]}, SettingError, "named"),
])
def test_a_wrong_model_is_refused_when_the_bot_is_built(options: Any, error: Any, said: str) -> None:
    with pytest.raises(error, match=said):
        Bot("conseil", **options)


def test_the_client_of_the_bot_keeps_its_other_options() -> None:
    assert repr(technas.Technas("tps_test_pk_x.whsec_y", model=Model.FAST)) == "Technas()"
