"""``technas menus record``: said once, listened to again, never a wrong key."""

import io
import json
from types import SimpleNamespace

import pytest

from technas import _menus_record, cli
from technas.functions import FunctionsError

MENU = "Bonjour. Pour nos horaires, faites le 1. Pour réécouter, faites l'étoile."
BOT = '''from pathlib import Path
from technas.bot import Bot
from technas.menus import CallSettings, MenuTree, Option, Recordings
bot = Bot("boutique", language="fr")
bot.menu(MenuTree("Bonjour.", Option("Horaires", lambda pick: "8 h.", said="nos horaires")),
         calls=CallSettings(recordings=Recordings.load(Path(__file__).with_name("menus.json"))))
handle = bot.handle
'''


class Speech:
    def __init__(self, *heard):
        self.heard, self.said = list(heard), []

    def synthesize(self, text, **given):
        self.said.append((text, given["voice"], given["language"]))
        return SimpleNamespace(audio=b"ID3" + text.encode(), credits_charged=5)

    def transcribe(self, audio, **given):
        text = self.heard.pop(0) if self.heard else audio[3:].decode()
        return SimpleNamespace(text=text, credits_charged=1)


@pytest.fixture
def shop(tmp_path):
    folder = tmp_path / "shop"
    folder.mkdir()
    (folder / "bot.py").write_text(BOT)
    (folder / "technas.json").write_text(json.dumps({"runtime": "python", "entree": "bot.py"}))
    return folder


def run(shop, speech, monkeypatch, *more):
    import technas.speech
    monkeypatch.setattr(technas.speech, "Speech", lambda: speech)
    out, err = io.StringIO(), io.StringIO()
    code = cli.main(["menus", "record", str(shop), "--out", str(shop.parent / "audio"), *more], stdout=out, stderr=err, plain=True)
    return code, out.getvalue(), err.getvalue()


URL = ("--base-url", "https://media.example.com/m")


@pytest.mark.parametrize("heard, good", [
    (MENU, True), ("Bonjour, pour nos horaires faites le un. Pour réécouter, faites *", True),
    (MENU.replace("le 1", "le 2"), False), ("D'accord, je lis. " + MENU, False), ("Bonjour. Pour nos horaires, faites le 1.", False)])
def test_a_recording_must_say_the_menu(heard, good):
    assert _menus_record.faithful(MENU, heard, "fr") is good


def test_a_menu_is_recorded_once_then_played(shop, monkeypatch):
    speech = Speech()
    code, said, _ = run(shop, speech, monkeypatch, "--dry-run")
    assert code == 0 and MENU in said and not speech.said and not (shop / "menus.json").exists()
    code, said, _ = run(shop, speech, monkeypatch, *URL)
    assert code == 0 and speech.said == [(MENU, "marin", "fr")] and "6 AI credits" in said
    written = json.loads((shop / "menus.json").read_text())
    file = next(iter(written["files"].values()))
    assert (shop.parent / "audio" / file).read_bytes().startswith(b"ID3")
    assert run(shop, speech, monkeypatch, *URL)[0] == 0 and len(speech.said) == 1                 # nothing left to do
    from technas import functions
    answer = functions.run_local(shop, {"type": "call.start", "from": "22890000000"})
    assert json.dumps(answer.response).count(file) == 1
    assert run(shop, speech, monkeypatch, "--voice", "cedar", *URL)[0] == 0 and speech.said[-1][1] == "cedar"


def test_a_wrong_reading_is_made_again_then_everything_stops(shop, monkeypatch):
    speech = Speech(MENU.replace("le 1", "le 2"))
    assert run(shop, speech, monkeypatch, *URL)[0] == 0 and len(speech.said) == 2
    (shop / "menus.json").unlink()
    speech = Speech(*["autre chose"] * 3)
    code, _, wrong = run(shop, speech, monkeypatch, *URL)
    assert code == 1 and len(speech.said) == 3 and "faithfully" in wrong
    assert json.loads((shop / "menus.json").read_text())["files"] == {}


def test_the_spending_is_capped_and_the_address_is_asked(shop, monkeypatch):
    speech = Speech(*["autre chose"] * 3)
    code, _, wrong = run(shop, speech, monkeypatch, "--max-credits", "6", *URL)
    assert code == 1 and len(speech.said) == 1 and "--max-credits 6" in wrong
    code, _, wrong = run(shop, Speech(), monkeypatch)
    assert code == 2 and "--base-url" in wrong


def test_a_bot_without_a_menu_on_calls_is_told(shop, monkeypatch):
    (shop / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('boutique')\n@bot.on_message\ndef a(message): return 'x'\n"
                                 "handle = bot.handle\n")
    code, _, wrong = run(shop, Speech(), monkeypatch, "--dry-run")
    assert code == 1 and "calls=True" in wrong


def test_the_archive_carries_the_module_only_when_the_bot_uses_it(shop):
    import zipfile
    from technas import functions
    names = zipfile.ZipFile(io.BytesIO(functions.pack(shop))).namelist()
    assert "technas/menus.py" in names and "technas/_menus_record.py" not in names
    (shop / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('boutique')\n@bot.on_message\ndef a(message): return 'x'\n"
                                 "handle = bot.handle\n")
    assert "technas/menus.py" not in zipfile.ZipFile(io.BytesIO(functions.pack(shop))).namelist()
