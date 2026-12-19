"""0.35.0: ``bot.keypad(Keypad(max_keys=1))`` — a menu or a quiz answered with ONE key: the answer counts at once,
without 3 seconds of silence after each key (Dodokpo's listening test by call, 19/12/2026)."""

from __future__ import annotations

import pytest

from technas.bot import Bot, BotError, CallKeys, CallTurn, Clavier, Context, Keypad, Say


def _bot() -> Bot:
    bot = Bot("quiz_bot")

    @bot.on_call_speech
    def speech(turn: CallTurn, ctx: Context) -> Say:
        return Say("A, B, C ou D ?")

    @bot.on_call_keys
    def keys(entry: CallKeys, ctx: Context) -> Say:
        return Say(f"Réponse {entry.keys}.")

    return bot


def test_one_key_is_the_whole_entry_in_the_manifest():
    bot = _bot()
    bot.keypad(Keypad(max_keys=1))
    assert bot.manifest()["clavier"] == {"saisie_max": 1}


def test_in_french():
    bot = _bot()
    bot.clavier(Clavier(touches_max=4))
    assert bot.manifest()["clavier"] == {"saisie_max": 4}


def test_without_the_call_nothing_changes():
    assert "clavier" not in _bot().manifest()


@pytest.mark.parametrize("bad", [0, 33, True, 1.5, "1"])
def test_a_number_of_keys_from_1_to_32(bad):
    with pytest.raises(ValueError):
        Keypad(max_keys=bad)


def test_an_object_never_a_bare_number_and_once():
    bot = _bot()
    with pytest.raises(BotError):
        bot.keypad(1)  # type: ignore[arg-type]
    bot.keypad(Keypad(max_keys=1))
    with pytest.raises(BotError):
        bot.keypad(Keypad(max_keys=2))


KEYPAD_BOT = '''
from technas.bot import Bot, CallKeys, CallTurn, Context, Keypad, Say

bot = Bot("quiz_bot")
bot.keypad(Keypad(max_keys=1))


@bot.on_call_speech
def speech(turn: CallTurn, ctx: Context) -> Say:
    return Say("A, B, C ou D ?")


@bot.on_call_keys
def keys(entry: CallKeys, ctx: Context) -> Say:
    return Say(f"Réponse {entry.keys}.")


handle = bot.handle
'''


def test_check_and_deploy_accept_the_keypad(tmp_path):
    """0.37.1: ``technas check`` (and so ``deploy``) refused the ``clavier`` key that 0.35.0 writes in the manifest."""
    from technas.functions import check, read_manifest
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(KEYPAD_BOT, encoding="utf-8")
    manifest = check(root).manifest
    assert manifest["clavier"] == {"saisie_max": 1} and manifest == read_manifest(root)


def test_every_key_the_manifest_writes_is_known_to_check():
    """0.37.2: ``manifest()`` wrote ``parrainage``, ``mot_anti_abus``, ``pays`` and ``regroupement``, and ``check``
    refused them (``clavier`` had done the same in 0.35.0). Every key the manifest can write must be a known key."""
    import inspect
    import re
    from technas.bot import Bot
    from technas.functions import _KNOWN_KEYS
    source = inspect.getsource(Bot.manifest)
    written = set(re.findall(r'manifest\["([a-z_]+)"\]', source))
    debut = re.search(r"manifest: Dict\[str, Any\] = \{(.*?)\}\n", source, re.S)
    written |= set(re.findall(r'"([a-z_]+)":', debut.group(1))) if debut else set()
    assert written and written <= set(_KNOWN_KEYS), sorted(written - set(_KNOWN_KEYS))
