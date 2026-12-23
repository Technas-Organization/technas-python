"""0.55.0: personas. A bot declares personalities (tone, voice, pace, warmth) and the person picks one; Technas
applies it (the tone before the instructions, the voice of the call) and keeps the pick in the profile."""

from __future__ import annotations

import pytest

from technas.bot import (MAX_PERSONAS, Bot, BotError, Context, Menu, Persona, ProfileError, Reply, Warmth)
from technas.names import Voice

CAMILLE = Persona("camille", "Camille", tone="Warm and patient.", voice=Voice.CEDAR, pace=0.8, warmth=Warmth.WARM)
MAX = Persona("max", "Max", tone="Direct.", pace=1.1, warmth=Warmth.LIVELY)


def _bot(name: str = "persona_bot", **kwargs) -> Bot:
    bot = Bot(name)

    @bot.on_message
    def answer(message, ctx: Context) -> Reply:
        return Reply.text("Bonjour.")

    if kwargs.get("default", True) is not None:
        bot.personas(CAMILLE, MAX, **{k: v for k, v in kwargs.items() if k != "plain"})
    return bot


def test_the_personas_go_in_the_manifest_as_the_hub_reads_them():
    assert _bot(default="max").manifest()["personas"] == {"defaut": "max", "liste": [
        {"id": "camille", "nom": "Camille", "ton": "Warm and patient.", "voix": "cedar", "debit": 0.8,
         "chaleur": "warm"},
        {"id": "max", "nom": "Max", "ton": "Direct.", "voix": "marin", "debit": 1.1, "chaleur": "lively"}]}
    assert _bot().manifest()["personas"]["defaut"] == "camille"
    plain = Bot("plain")

    @plain.on_message
    def answer(message, ctx: Context) -> Reply:
        return Reply.text("Bonjour.")

    assert "personas" not in plain.manifest()


@pytest.mark.parametrize("kwargs", [{"id": "Camille"}, {"id": "a-b"}, {"name": ""}, {"name": "x" * 21},
                                    {"tone": "x" * 601}, {"voice": "cedar"}, {"pace": 0.4}, {"pace": True},
                                    {"warmth": "warm"}])
def test_a_wrong_persona_is_refused_with_its_reason(kwargs):
    args = {"id": "camille", "name": "Camille", **kwargs}
    with pytest.raises(ValueError):
        Persona(args.pop("id"), args.pop("name"), **args)


def test_the_list_is_checked_when_declared():
    bot = Bot("list_bot")
    with pytest.raises(BotError):
        bot.personas()
    with pytest.raises(BotError):
        bot.personas(CAMILLE, CAMILLE)
    with pytest.raises(BotError):
        bot.personas(CAMILLE, default="max")
    with pytest.raises(BotError):
        bot.personas(*(Persona(f"p{i}", f"P{i}") for i in range(MAX_PERSONAS + 1)))
    bot.personas(CAMILLE, default=CAMILLE)
    with pytest.raises(BotError):
        bot.personas(MAX)


def test_ctx_persona_is_the_pick_of_the_profile_else_what_technas_sent():
    bot = _bot()
    assert Context(event={"persona": "max", "profile": {}}).persona == "max"
    assert Context(event={"persona": "camille", "profile": {"_persona": "max"}}).persona == "max"
    assert bot.persona_of(Context(event={"persona": "max", "profile": {}})) is MAX
    assert bot.persona_of(Context(event={"profile": {"_persona": "gone"}})) is CAMILLE
    assert Bot("plain").persona_of(Context(event={})) is None


def test_a_pick_is_kept_in_the_profile_and_can_be_forgotten():
    ctx = Context(event={"profile": {}})
    ctx.persona = MAX
    assert ctx.profile == {"_persona": "max"} and ctx.persona == "max"
    ctx.persona = None
    assert ctx.profile == {} and ctx.persona is None
    with pytest.raises(ProfileError):
        ctx.persona = "Not An Id"


def test_the_question_offers_one_button_per_persona_and_the_pick_is_kept():
    reply = _bot().persona_question("Who should talk with you?")
    assert isinstance(reply, Reply)
    wire = reply.to_wire()["actions"][0]
    assert [c["id"] for c in wire["options"]] == ["persona_camille", "persona_max"]
    ctx = Context(event={"profile": {}})
    assert ctx.choose_persona("persona_max") is True and ctx.persona == "max"
    assert ctx.choose_persona("oui") is False and ctx.persona == "max"


def test_the_call_menu_has_one_key_per_persona():
    bot = _bot()
    menu = bot.persona_menu("Who should talk with you?")
    assert isinstance(menu, Menu)
    assert [c["touche"] for c in menu.to_wire()["choix"]] == ["1", "2"]
    assert bot.persona_for_key("2") is MAX and bot.persona_for_key("3") is None and bot.persona_for_key("") is None


def test_offering_the_list_without_personas_says_what_to_do():
    with pytest.raises(BotError):
        Bot("plain").persona_question("?")
    with pytest.raises(BotError):
        Bot("plain").persona_menu("?")


PERSONA_BOT = '''
from technas.bot import Bot, Context, Message, Persona, Reply, Warmth
from technas.names import Voice

bot = Bot("persona_bot")
bot.personas(Persona("camille", "Camille", tone="Warm.", voice=Voice.CEDAR, warmth=Warmth.WARM),
             Persona("max", "Max"), default="camille")


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if ctx.choose_persona(message.choice):
        return Reply.text("Noted.")
    return bot.persona_question("Who should talk with you?")


handle = bot.handle
'''


def test_check_and_deploy_accept_the_personas(tmp_path):
    """``manifest()`` writes ``personas``: ``check`` must know it (as it had to learn ``clavier``)."""
    from technas.functions import check, read_manifest
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(PERSONA_BOT, encoding="utf-8")
    manifest = check(root).manifest
    assert [p["id"] for p in manifest["personas"]["liste"]] == ["camille", "max"] and manifest == read_manifest(root)


# ── 0.57.0: a manner in your own words, a pick that counts during the call, preload, second listen ─────────────

def test_the_manner_of_a_persona_goes_in_the_manifest_only_when_given():
    tome = Persona("tome", "Tome", voice=Voice.CEDAR, manner="Icy and polite.  A pause before each punchline.")
    assert tome.to_wire()["maniere"] == "Icy and polite. A pause before each punchline."
    assert "maniere" not in CAMILLE.to_wire()
    with pytest.raises(ValueError):
        Persona("tome", "Tome", manner="x" * 301)
    with pytest.raises(ValueError):
        Persona("tome", "Tome", manner=3)


def test_live_is_a_switch_off_by_default():
    assert "en_appel" not in _bot().manifest()["personas"]
    assert _bot(live=True).manifest()["personas"]["en_appel"] is True
    with pytest.raises(BotError):
        _bot("other_bot", live="yes")


def test_preload_goes_in_the_manifest_and_is_checked():
    from technas.bot import MAX_PRELOADS, Preload
    bot = _bot()
    bot.preload(Preload("memory", by="student"))
    assert bot.manifest()["precharge"] == [{"collection": "memory", "champ": "student"}]
    assert "precharge" not in _bot("other_bot").manifest()
    with pytest.raises(BotError):
        bot.preload(Preload("notes", by="student"))                       # once
    for wrong in ((), (Preload("a", by="x"), Preload("a", by="y")), ("memory",),
                  tuple(Preload(f"c{i}", by="x") for i in range(MAX_PRELOADS + 1))):
        with pytest.raises(BotError):
            _bot("third_bot").preload(*wrong)
    for collection, by in (("Memory", "student"), ("memory", "$where"), ("memory", "")):
        with pytest.raises(ValueError):
            Preload(collection, by=by)


def test_ctx_preloaded_gives_documents_or_none():
    ctx = Context(event={"preloaded": {"memory": [{"id": "d1", "document": {"p": "Likes football."}}], "empty": []}})
    (doc,) = ctx.preloaded("memory")
    assert doc.id == "d1" and doc["p"] == "Likes football."
    assert ctx.preloaded("empty") == [] and ctx.preloaded("other") is None
    assert Context(event={}).preloaded("memory") is None and Context(event={"preloaded": "x"}).preloaded("m") is None


def test_a_menu_asks_for_a_second_listen_only_when_told():
    from technas.bot import MenuChoice, ReplyError
    assert Menu("Bienvenue.", MenuChoice("1", "le test"), second_listen=True).to_wire()["seconde_ecoute"] is True
    assert "seconde_ecoute" not in Menu("Bienvenue.", MenuChoice("1", "le test")).to_wire()
    with pytest.raises(ReplyError):
        Menu("Bienvenue.", MenuChoice("1", "le test"), second_listen="yes")


def test_check_accepts_a_bot_with_preload_and_live_personas(tmp_path):
    from technas.functions import check, read_manifest
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    source = PERSONA_BOT.replace('default="camille")', 'default="camille", live=True)\n'
                                 'from technas.bot import Preload\nbot.preload(Preload("memory", by="student"))')
    (root / "bot.py").write_text(source, encoding="utf-8")
    manifest = check(root).manifest
    assert manifest["precharge"] and manifest["personas"]["en_appel"] is True and manifest == read_manifest(root)
