"""``Timezone`` and ``Language``: constants in place of strings, and a typo refused with the closest constant."""

from __future__ import annotations

import io
import json
import zoneinfo
from datetime import timedelta
from enum import Enum
from pathlib import Path

import pytest

from technas import _guide
from technas import bot as module
from technas.bot import Bot, BotError, Choice, Language, Message, Reply, Timezone
from technas.cli import main
from technas.functions import FunctionsError, check, read_manifest

NOW = 1797249600          # 2026-12-14 12:00 UTC


def _manifest(bot: Bot) -> dict:
    bot.on_message(lambda message: "ok")
    return bot.manifest()


def _clock(bot: Bot) -> str:
    bot.on_message(lambda message, ctx: f"{ctx.now():%H:%M} {ctx.now().utcoffset() // timedelta(minutes=1)} {ctx.timezone}")
    return bot.test_message("heure", now=NOW).reply.texts[0]


# ── Timezone ─────────────────────────────────────────────────────────────────────────────────

def test_a_constant_is_its_iana_name():
    assert Timezone.AFRICA_LOME == "Africa/Lome" and Timezone.EUROPE_PARIS.value == "Europe/Paris" and Timezone.UTC == "UTC"
    assert Timezone.AMERICA_ARGENTINA_BUENOS_AIRES == "America/Argentina/Buenos_Aires" and Timezone.AMERICA_PORT_AU_PRINCE == "America/Port-au-Prince"
    assert (str(Timezone.AFRICA_LOME), f"{Timezone.AFRICA_LOME}", repr(Timezone.AFRICA_LOME)) == ("Africa/Lome", "Africa/Lome", "Timezone.AFRICA_LOME")
    assert json.dumps({"fuseau": Timezone.AFRICA_LOME}) == '{"fuseau": "Africa/Lome"}'


def test_every_timezone_constant_is_accepted_and_is_a_zone_iana_knows():
    known = zoneinfo.available_timezones()
    assert len(Timezone) > 400
    for zone in Timezone:
        bot = Bot("heure_bot", timezone=zone)
        assert bot.timezone == zone.value and type(bot.timezone) is str and _manifest(bot)["fuseau"] == zone.value
    # The list holds the zones of today, not the old spellings a recent machine no longer ships ("Africa/Asmera").
    # A machine with older zone data may miss the newest few: that is its data, not the list.
    if known:
        assert len([zone for zone in Timezone if zone.value not in known]) <= 5
    assert not {"Africa/Asmera", "Asia/Calcutta", "America/Buenos_Aires"} & {zone.value for zone in Timezone}


def test_the_list_is_written_in_the_file_that_travels_alone():
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert "available_timezones" not in source and 'AFRICA_LOME = "Africa/Lome"' in source
    # Not one import outside the standard library: the file is copied alone into the archive.
    imported = {line.split()[1].split(".")[0] for line in source.splitlines() if line.startswith(("import ", "from "))}
    assert imported <= {"__future__", "asyncio", "functools", "inspect", "json", "re", "time", "types", "typing", "dataclasses",
                        "datetime", "enum", "sys", "unicodedata", "base64", "os", "warnings"}


def test_the_default_of_a_bot_is_a_constant_and_none_follows_the_number():
    assert Bot("defaut_bot").timezone == Timezone.AFRICA_LOME and Bot("defaut_bot").language == Language.FR
    free = _manifest(Bot("libre_bot", timezone=None, language=None))
    assert "fuseau" not in free and "langue" not in free


def test_offset_hides_the_sign_of_the_standard():
    ahead = Timezone.offset(hours=1)
    assert ahead is Timezone.UTC_PLUS_1 and ahead.value == "Etc/GMT-1"            # one hour AHEAD is written minus
    assert Timezone.offset(hours=-5).value == "Etc/GMT+5" and Timezone.offset(0) is Timezone.UTC
    assert _clock(Bot("plus_un", timezone=Timezone.offset(hours=1))) == "13:00 60 Etc/GMT-1"
    assert _clock(Bot("moins_cinq", timezone=Timezone.offset(hours=-5))) == "07:00 -300 Etc/GMT+5"
    assert _clock(Bot("lome", timezone=Timezone.AFRICA_LOME)) == "12:00 0 Africa/Lome"
    assert _clock(Bot("paris", timezone=Timezone.EUROPE_PARIS)) == "13:00 60 Europe/Paris"


def test_offset_takes_whole_hours_from_minus_12_to_plus_14():
    assert (Timezone.offset(-12).value, Timezone.offset(14).value) == ("Etc/GMT+12", "Etc/GMT-14")
    assert (module.MIN_OFFSET, module.MAX_OFFSET) == (-12, 14)
    for wrong in (15, -13, 1.5, "1", True, None):
        with pytest.raises(BotError, match="whole number of hours from -12 to \\+14"):
            Timezone.offset(wrong)       # type: ignore[arg-type]


def test_a_fixed_offset_is_right_even_on_a_machine_without_time_zone_data(monkeypatch):
    def missing(name: str) -> None:
        raise zoneinfo.ZoneInfoNotFoundError(name)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", missing)
    assert _clock(Bot("plus_deux", timezone=Timezone.offset(hours=2))) == "14:00 120 Etc/GMT-2"
    assert _clock(Bot("moins_trois", timezone=Timezone.offset(hours=-3))) == "09:00 -180 Etc/GMT+3"
    assert _clock(Bot("sans_donnees", timezone=Timezone.EUROPE_PARIS)) == "12:00 0 Europe/Paris"     # UTC rather than a crash
    assert Bot("valide", timezone="Europe/Paris").timezone == "Europe/Paris"                          # checked on the list, not the machine


def test_a_zoneinfo_and_a_string_are_accepted_as_in_0_6_0():
    assert Bot("zone_bot", timezone=zoneinfo.ZoneInfo("Europe/Paris")).timezone == "Europe/Paris"
    assert Bot("texte_bot", timezone="Africa/Lome").timezone == "Africa/Lome"
    assert Bot("ancien_bot", timezone="US/Eastern").timezone == "US/Eastern"         # an older name IANA still keeps
    assert Bot("etc_bot", timezone="Etc/GMT-1").timezone == "Etc/GMT-1"
    for wrong in (1, 1.5, ["Europe/Paris"], object()):
        with pytest.raises(BotError, match="Timezone constant"):
            Bot("faux_bot", timezone=wrong)      # type: ignore[arg-type]


@pytest.mark.parametrize("written, constant", [("Africa/Lomee", "Timezone.AFRICA_LOME"), ("africa/lome", "Timezone.AFRICA_LOME"),
                                               ("Lome", "Timezone.AFRICA_LOME"), ("Europe/Pari", "Timezone.EUROPE_PARIS"),
                                               ("paris", "Timezone.EUROPE_PARIS"), ("America/New York", "Timezone.AMERICA_NEW_YORK")])
def test_an_unknown_time_zone_is_refused_with_the_closest_constant(written, constant):
    with pytest.raises(BotError) as refused:
        Bot("faux_bot", timezone=written)
    assert f"timezone: {written!r} is not a time zone. The closest is {constant}" in str(refused.value)
    assert f"write timezone={constant} (from technas.bot import Timezone)" in str(refused.value)


def test_a_time_zone_nothing_resembles_is_refused_with_how_to_write_one():
    with pytest.raises(BotError) as refused:
        Bot("faux_bot", timezone="Mars/Phobos")
    assert "closest" not in str(refused.value) and "Timezone.AFRICA_LOME" in str(refused.value) and "Timezone.offset(hours=1)" in str(refused.value)


# ── Language ─────────────────────────────────────────────────────────────────────────────────

def test_every_language_constant_is_accepted():
    assert (Language.FR, Language.EN, Language.FR_FR, Language.PT_BR, Language.EE) == ("fr", "en", "fr-FR", "pt-BR", "ee")
    assert (str(Language.FR_FR), repr(Language.FR)) == ("fr-FR", "Language.FR") and len(Language) > 200
    for language in Language:
        bot = Bot("langue_bot", language=language)
        assert bot.language == language.value and type(bot.language) is str and _manifest(bot)["langue"] == language.value
    seen = []
    bot = Bot("langue_bot", language=Language.EN_GB)
    bot.on_message(lambda message: seen.append(message.language) or "ok")
    bot.test_message("hello")
    assert seen == ["en-GB"]


def test_a_language_as_text_is_still_accepted_and_a_country_without_constant_too():
    assert Bot("texte_bot", language="fr").language == "fr" and Bot("texte_bot", language="fr-LU").language == "fr-LU"


@pytest.mark.parametrize("written, said", [("FR", "The closest is Language.FR (\"fr\"): write language=Language.FR"),
                                           ("fr_FR", "The closest is Language.FR_FR"), ("fr-fr", "The closest is Language.FR_FR"),
                                           ("french", "Write a constant, e.g. language=Language.FR"), ("xx", "Write a constant"),
                                           ("xx-FR", "is not a language"), (12, "is not a language")])
def test_an_unknown_language_is_refused_with_the_closest_constant(written, said):
    with pytest.raises(BotError) as refused:
        Bot("faux_bot", language=written)
    assert str(refused.value).startswith(f"language: {written!r} is not a language.") and said in str(refused.value)


# ── check refuses, with the suggestion ───────────────────────────────────────────────────────

class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


def _folder(tmp_path: Path, arguments: str) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(f"from technas.bot import Bot, Language, Timezone\nbot = Bot('fuseau_bot', {arguments})\n\n"
                                 "@bot.on_message\ndef answer(message):\n    return 'ok'\n\nhandle = bot.handle\n", encoding="utf-8")
    return root


def test_check_refuses_an_unknown_zone_and_names_the_constant_to_write(tmp_path):
    root = _folder(tmp_path, "timezone='Africa/Lomé'")
    stdout, stderr = Piped(), Piped()
    assert main(["check", str(root)], stdin=Piped(""), stdout=stdout, stderr=stderr) == 1
    err = stderr.getvalue()
    assert stdout.getvalue() == "" and "error: invalid_function:" in err and "'Africa/Lomé' is not a time zone" in err
    assert "write timezone=Timezone.AFRICA_LOME (from technas.bot import Timezone)" in err
    (tmp_path / "langue").mkdir()
    with pytest.raises(FunctionsError) as refused:
        check(_folder(tmp_path / "langue", "language='FR'"))
    assert "write language=Language.FR (from technas.bot import Language)" in refused.value.defects[0]


def test_check_accepts_the_constants_and_sends_their_text(tmp_path):
    root = _folder(tmp_path, "timezone=Timezone.offset(hours=1), language=Language.FR_FR")
    manifest = read_manifest(root)
    assert (manifest["fuseau"], manifest["langue"]) == ("Etc/GMT-1", "fr-FR")
    stdout = Piped()
    assert main(["check", str(root)], stdin=Piped(""), stdout=stdout, stderr=Piped()) == 0
    assert "  clock     Etc/GMT-1, language fr-FR" in stdout.getvalue().splitlines()


def test_a_manifest_written_by_hand_gets_the_same_refusal(tmp_path):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "bot.py").write_text("def handle(event, ctx):\n    return {'actions': []}\n", encoding="utf-8")
    written = {"nom": "ancien_bot", "runtime": "python", "entree": "bot.py", "fuseau": "Europe/Pariss", "langue": "zz"}
    (root / "technas.json").write_text(json.dumps(written), encoding="utf-8")
    with pytest.raises(FunctionsError) as refused:
        read_manifest(root)
    assert len(refused.value.defects) == 2 and "`fuseau`: 'Europe/Pariss' is not a time zone. The closest is Timezone.EUROPE_PARIS" in refused.value.defects[0]
    assert refused.value.defects[1].startswith("`langue`: 'zz' is not a language.")
    (root / "technas.json").write_text(json.dumps({**written, "fuseau": "Europe/Paris", "langue": "fr-FR"}), encoding="utf-8")
    assert read_manifest(root)["fuseau"] == "Europe/Paris"


# ── The developer's own constants ────────────────────────────────────────────────────────────

class Pick(str, Enum):
    YES = "oui"
    NO = "non"


class Name:
    API_KEY = "CLE_API"


def test_the_ids_of_choices_and_the_names_of_secrets_can_be_constants_of_the_developer():
    bot = Bot("constantes_bot")

    @bot.on_message
    def ask(message: Message, ctx) -> Reply:
        return Reply.choices("On vous livre ?", Choice(Pick.YES, "Oui"), Choice(Pick.NO, "Non"))

    @bot.on_choice(Pick.YES)
    def yes(message: Message, ctx) -> Reply:
        return Reply.text(f"clé {ctx.secret(Name.API_KEY)} choix {message.choice}")

    turn = bot.test_message("livraison")
    assert turn.wire["actions"][0]["options"] == [{"id": "oui", "titre": "Oui"}, {"id": "non", "titre": "Non"}]
    assert json.loads(json.dumps(turn.wire)) == turn.wire and type(turn.reply.offered[0].id) is str
    assert bot.test_message("Oui", choice=Pick.YES, secrets={"CLE_API": "k"}).reply.texts == ("clé k choix oui",)
    assert bot.test_message("Oui", choice="oui", secrets={"CLE_API": "k"}).reply.texts == ("clé k choix oui",)


def test_the_guide_shows_the_constants_not_their_text():
    constructor = _guide._class("Bot")["constructor"]
    assert "= Timezone.AFRICA_LOME" in constructor and "= Language.FR" in constructor and "'Africa/Lome'" not in constructor
