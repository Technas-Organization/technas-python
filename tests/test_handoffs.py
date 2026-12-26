"""0.9.0: a hand-off does what it says. The bot declares its team, the command and the client list who is with
the team and give a conversation back, and run, invoke and chat say or play the silence that follows."""

from __future__ import annotations

import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import _tui
from technas.bot import MAX_TEAM_EMAIL, Bot, BotError, Notify, Reply, Say, Team
from technas.cli import main
from technas.functions import (Functions, FunctionsError, Handoff, HandoffBy, HandoffMessage, Handoffs, check,
                               read_manifest)

ROOT = Path(__file__).resolve().parent.parent
SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "accueil"
FUNCTION = {"name": NAME, "runtime": "python", "version": 3, "events": ["whatsapp.message"], "tools": [], "timeout_s": 3,
            "memory_mb": 128, "updated_at": 1797000000, "versions": [], "secrets": []}
LISTED = {"handoffs": [{"number": "22890000001", "at": 1765700000, "by": "bot", "said": "Je veux parler\nà quelqu'un",
                        "silent_s": 5400, "since": [{"at": 1765700060, "said": "Vous êtes là ?"}]},
                       {"number": "22890000002", "at": 1765695731, "by": "ai", "said": "Vous livrez à Kara ?", "silent_s": 0,
                        "since": []}],
          "pause_s": 7200, "team": True}
BOT = '''from technas.bot import Bot, Context, Message, Reply, Say, CallTurn{imported}

bot = Bot("accueil", fallback="Un instant."{options})


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.text == "conseiller":
        return Reply.text("Je note.").handoff("Un conseiller vous écrit.")
    return Reply.text(f"Écrit : {{message.text}}")


@bot.on_call_speech
def listen(turn: CallTurn, ctx: Context) -> Say:
    return Say("On vous rappelle.").handoff()


handle = bot.handle
'''
WITH_TEAM = {"imported": ", Team", "options": ', team=Team(email="equipe@example.com")'}
HINT = ("      handed to your team · in production the bot then stays silent for this person for 2 hours, or until: "
        "technas handback +22890000000")


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def a_plain_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # The same machine everywhere: a CI variable, or NO_COLOR, would cut the colours of a test that plays a terminal.
    for name in ("NO_COLOR", "FORCE_COLOR", "CI", "TECHNAS_PLAIN", "TECHNAS_SECRET", "TECHNAS_PAY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: Optional[List[httpx.Request]] = None) -> Functions:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        return answer(request)

    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _run(argv: List[str], answer: Any = None, *, terminal: bool = False, typed: str = "",
         **options: Any) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []
    if not callable(answer):
        body = FUNCTION if answer is None else answer
        answer = lambda _request: httpx.Response(200, json=body)  # noqa: E731
    stdout, stderr = (Terminal(), Terminal()) if terminal else (Piped(), Piped())
    code = main(argv, functions=_client(answer, seen), stdin=(Terminal if terminal else Piped)(typed), stdout=stdout,
                stderr=stderr, **options)
    return code, stdout.getvalue(), stderr.getvalue(), seen


def _folder(tmp_path: Path, team: bool = False) -> Path:
    root = tmp_path / ("avec" if team else "sans")
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(BOT.format(**(WITH_TEAM if team else {"imported": "", "options": ""})), encoding="utf-8")
    return root


# ── Team, and the manifest ───────────────────────────────────────────────────────────────────

def test_a_team_is_one_address_checked_when_it_is_built():
    team = Team(email="  equipe@example.com ")
    assert team.email == "equipe@example.com" and team == Team(email="equipe@example.com") and team.to_wire() == {"email": "equipe@example.com"}
    with pytest.raises(Exception):
        team.email = "autre@example.com"                              # frozen
    assert Team(email="a" * (MAX_TEAM_EMAIL - 6) + "@ex.co").email
    for wrong, said in (("", "is empty"), ("   ", "is empty"), ("equipe", "is ONE address"), ("equipe@exemple", "is ONE address"),
                        ("a@example.com, b@example.com", "is ONE address"), ("Équipe <equipe@example.com>", "is ONE address"),
                        ("a b@example.com", "is ONE address"), ("a" * 250 + "@ex.co", "254 at most"), (42, "is a text"),
                        (["equipe@example.com"], "is a text")):
        with pytest.raises(BotError) as caught:
            Team(email=wrong)
        assert said in str(caught.value) and 'Team(email="team@example.com")' in str(caught.value) or "254" in str(caught.value), wrong
    with pytest.raises(BotError, match="A team needs a contact"):
        Team(email=None)


def test_a_team_is_an_email_a_whatsapp_number_or_both_and_notify_says_how():
    assert [Notify.BOTH.value, Notify.FIRST.value] == ["les_deux", "le_premier"] and Team(email="a@ex.co").notify is Notify.BOTH
    both = Team(email="equipe@example.com", whatsapp=" +22890000000 ")
    assert (both.whatsapp, both.to_wire()) == ("22890000000", {"email": "equipe@example.com", "whatsapp": "22890000000"})
    first = Team(email="equipe@example.com", whatsapp="22890000000", notify=Notify.FIRST)
    assert first.to_wire() == {"email": "equipe@example.com", "whatsapp": "22890000000", "avis": "le_premier"}
    assert Team(whatsapp="+33752956448").to_wire() == {"whatsapp": "33752956448"} and Team(whatsapp="+33752956448").email is None
    assert Team(email="equipe@example.com").to_wire() == {"email": "equipe@example.com"}                 # the old shape, unchanged
    assert Team("equipe@example.com", notify=Notify.BOTH).to_wire() == {"email": "equipe@example.com"}  # avis left out by default
    assert Team(whatsapp="12345678").whatsapp == "12345678" and Team(whatsapp="1" * 15).whatsapp == "1" * 15
    for wrong in ("", "1234567", "1" * 16, "+228 90 00 00 00", "228-90000000", "++22890000000", "abc"):
        with pytest.raises(BotError, match="digits only, 8 to 15"):
            Team(whatsapp=wrong)
    with pytest.raises(BotError, match="is a text"):
        Team(whatsapp=22890000000)  # type: ignore[arg-type]
    for wrong in ("les_deux", "le_premier", "both", 1, {"both": True}):                    # never a raw string nor a dict
        with pytest.raises(BotError, match="notify is a Notify"):
            Team(email="a@ex.co", notify=wrong)  # type: ignore[arg-type]
    with pytest.raises(BotError, match="A team needs a contact"):
        Team(notify=Notify.FIRST)
    with pytest.raises(Exception):
        both.whatsapp = "22890000001"                                                        # frozen
    bot = Bot("accueil", team=first)
    bot.on_message(lambda message, ctx: Reply.handoff("Un conseiller vous écrit."))
    assert bot.manifest()["equipe"] == {"email": "equipe@example.com", "whatsapp": "22890000000", "avis": "le_premier"}


def test_the_silence_of_a_team_is_a_timedelta_from_0_to_24_hours_to_the_minute():
    assert Team(email="a@ex.co").silence is None and "silence_min" not in Team(email="a@ex.co").to_wire()
    assert Team(email="a@ex.co", silence=timedelta(minutes=30)).to_wire() == {"email": "a@ex.co", "silence_min": 30}
    assert Team(email="a@ex.co", silence=timedelta(hours=24)).to_wire()["silence_min"] == 1440
    assert Team(whatsapp="22890000000", silence=timedelta(0)).to_wire() == {"whatsapp": "22890000000", "silence_min": 0}
    for wrong in (30, 30.0, "30", "PT30M", True, None.__class__):
        with pytest.raises(BotError, match="silence is a duration, a datetime.timedelta"):
            Team(email="a@ex.co", silence=wrong)  # type: ignore[arg-type]
    for wrong in (timedelta(hours=24, minutes=1), timedelta(minutes=-1)):
        with pytest.raises(BotError, match="from 0 to 24 hours"):
            Team(email="a@ex.co", silence=wrong)
    for wrong in (timedelta(minutes=30, seconds=1), timedelta(seconds=90)):
        with pytest.raises(BotError, match="to the minute"):
            Team(email="a@ex.co", silence=wrong)


@pytest.mark.parametrize("equipe, valid", [
    ({"email": "equipe@example.com"}, True), ({"whatsapp": "22890000000"}, True),
    ({"email": "a@ex.co", "whatsapp": "22890000000", "avis": "le_premier"}, True), ({"email": "a@ex.co", "avis": "les_deux"}, True),
    ({"avis": "le_premier"}, False), ({"whatsapp": "+22890000000"}, False), ({"whatsapp": "1234567"}, False),
    ({"whatsapp": 22890000000}, False), ({"email": "a@ex.co", "avis": "both"}, False), ({"email": "a@ex.co", "telephone": "228"}, False),
    ({"email": "a@ex.co", "silence_min": 0}, True), ({"email": "a@ex.co", "silence_min": 1440}, True),
    ({"email": "a@ex.co", "silence_min": 1441}, False), ({"email": "a@ex.co", "silence_min": -1}, False),
    ({"email": "a@ex.co", "silence_min": 30.5}, False), ({"email": "a@ex.co", "silence_min": "30"}, False),
    ({"email": "a@ex.co", "silence_min": True}, False),
])
def test_the_manifest_takes_the_new_team_and_the_old_one(tmp_path, equipe, valid):
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps({"runtime": "python", "entree": "bot.py", "nom": "accueil", "equipe": equipe}),
                                       encoding="utf-8")
    (root / "bot.py").write_text("def handle(event, ctx):\n    return {}\n", encoding="utf-8")
    code, _, err, _ = _run(["check", str(root)])
    if valid:
        assert code == 0 and read_manifest(root)["equipe"] == equipe, err
    else:
        assert code == 1 and '`equipe` is {"email"?: "team@example.com", "whatsapp"?: "22890000000"' in err, equipe


def test_the_bot_takes_a_team_or_nothing_and_the_manifest_carries_it():
    def declared(**options: Any) -> Bot:
        bot = Bot("accueil", **options)
        bot.on_message(lambda message, ctx: Reply.handoff("Un conseiller vous écrit."))
        return bot

    with_team = declared(team=Team(email="equipe@example.com"))
    assert with_team.team == Team(email="equipe@example.com") and with_team.manifest()["equipe"] == {"email": "equipe@example.com"}
    without = declared()
    assert without.team is None and "equipe" not in without.manifest()             # the manifest of 0.8.0, to the byte
    assert list(without.manifest()) == ["nom", "runtime", "evenements", "outils", "delai_s", "reseau", "fuseau", "langue"]
    for wrong in ("equipe@example.com", {"email": "equipe@example.com"}, True):
        with pytest.raises(BotError) as caught:
            Bot("accueil", team=wrong)
        assert 'team=Team(email="team@example.com")' in str(caught.value)


def test_the_manifest_read_from_a_folder_carries_the_team_and_a_wrong_one_is_a_defect(tmp_path):
    with_team, without = _folder(tmp_path, team=True), _folder(tmp_path)
    assert read_manifest(with_team)["equipe"] == {"email": "equipe@example.com"} == check(with_team).manifest["equipe"]
    assert "equipe" not in read_manifest(without)
    for wrong in ('"equipe@example.com"', '{"email": "equipe"}', '{"email": "a@example.com", "sms": "228"}', '{}',
                  '{"email": "a@example.com, b@example.com"}', '{"email": "%s@ex.co"}' % ("a" * 250)):
        (without / "technas.json").write_text('{"runtime": "python", "entree": "bot.py", "nom": "accueil", "equipe": %s}' % wrong,
                                              encoding="utf-8")
        (without / "bot.py").write_text("def handle(event, ctx):\n    return {}\n", encoding="utf-8")
        code, _, err, _ = _run(["check", str(without)])
        assert code == 1 and '`equipe` is {"email"?: "team@example.com"' in err, wrong


# ── check and deploy ─────────────────────────────────────────────────────────────────────────

def test_check_says_who_is_told_and_warns_in_yellow_when_nobody_is(tmp_path):
    with_team, without = _folder(tmp_path, team=True), _folder(tmp_path)
    code, out, err, seen = _run(["check", str(with_team)])
    assert (code, err, seen) == (0, "", [])
    assert "  team      equipe@example.com (told by e-mail at each hand-off)" in out.splitlines()
    rows = _run(["check", str(without)])[1].splitlines()
    assert "  team      none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads" in rows
    assert rows.index("  team      none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads") == rows.index("  fallback  Un instant.") + 2  # after calls
    coloured = _run(["check", str(without)], terminal=True)[1]
    assert "\x1b[33mnone declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads\x1b[0m" in coloured
    assert "\x1b[33m" not in _run(["check", str(with_team)], terminal=True)[1]
    # --json: the manifest, and nothing about the team for a bot that declares none.
    data = json.loads(_run(["check", str(without), "--json"])[1])
    assert list(data) == ["ok", "manifest", "archive", "sdk", "warnings"] and "equipe" not in data["manifest"]
    assert json.loads(_run(["check", str(with_team), "--json"])[1])["manifest"]["equipe"] == {"email": "equipe@example.com"}


def test_deploy_sends_the_team_and_shows_the_same_row(tmp_path):
    with_team, without = _folder(tmp_path, team=True), _folder(tmp_path)
    code, out, err, seen = _run(["deploy", str(with_team)])
    assert (code, err) == (0, "") and json.loads(seen[0].content)["manifest"]["equipe"] == {"email": "equipe@example.com"}
    assert "  team      equipe@example.com (told by e-mail at each hand-off)" in out.splitlines()
    code, out, _, seen = _run(["deploy", str(without)])
    assert "equipe" not in json.loads(seen[0].content)["manifest"]
    assert "  team      none declared: the account owner is told by e-mail at each hand-off; declare Team(email=…) for the box your team reads" in out.splitlines()
    assert json.loads(_run(["deploy", str(with_team), "--json"])[1]) == {**FUNCTION, "fallback": None, "instructions": False}


def test_check_and_deploy_say_the_whatsapp_number_its_24_hour_window_and_both_or_first(tmp_path):
    def with_number(fields: str) -> Path:
        root = tmp_path / f"bot{len(list(tmp_path.iterdir()))}"
        root.mkdir()
        (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
        (root / "bot.py").write_text(BOT.format(imported=", Team, Notify", options=f", team=Team({fields})"), encoding="utf-8")
        return root

    both = with_number('email="equipe@example.com", whatsapp="+22890000000"')
    assert ("  team      equipe@example.com · +22890000000 (WhatsApp when its 24 h window is open), both"
            in _run(["check", str(both)])[1].splitlines())
    first = with_number('email="equipe@example.com", whatsapp="+22890000000", notify=Notify.FIRST')
    code, out, _, seen = _run(["deploy", str(first)])
    assert "  team      equipe@example.com · +22890000000 (WhatsApp when its 24 h window is open), first" in out.splitlines()
    assert json.loads(seen[0].content)["manifest"]["equipe"] == {"email": "equipe@example.com", "whatsapp": "22890000000",
                                                                 "avis": "le_premier"}
    quiet = with_number('email="equipe@example.com", whatsapp="+22890000000", silence=timedelta(minutes=30)')
    (quiet / "bot.py").write_text("from datetime import timedelta\n" + (quiet / "bot.py").read_text(encoding="utf-8"), encoding="utf-8")
    code, out, _, seen = _run(["deploy", str(quiet)])
    assert ("  team      equipe@example.com · +22890000000 (WhatsApp when its 24 h window is open), both, silent 30 min"
            in out.splitlines()) and json.loads(seen[0].content)["manifest"]["equipe"]["silence_min"] == 30
    never = with_number('email="equipe@example.com", silence=timedelta(0)')
    (never / "bot.py").write_text("from datetime import timedelta\n" + (never / "bot.py").read_text(encoding="utf-8"), encoding="utf-8")
    assert ("  team      equipe@example.com (told by e-mail at each hand-off), never silent"
            in _run(["check", str(never)])[1].splitlines())
    # run says the silence the folder declares, and chat plays it: never silent with timedelta(0).
    lines = _run(["run", str(quiet), "--message", "conseiller"])[1].splitlines()
    assert HINT.replace("for 2 hours", "for 30 minutes") in lines
    lines = _run(["run", str(never), "--message", "conseiller"])[1].splitlines()
    assert "      handed to your team · in production your team is told, and the bot never goes silent for this person" in lines
    plain = _tui.strip(_run(["chat", str(never)], terminal=True, typed="conseiller\nAllô\n", keys=[])[1])
    assert "Bot › Écrit : Allô" in plain and "the bot stays silent" not in plain
    alone = with_number('whatsapp="+22890000000"')
    assert "  team      +22890000000 (WhatsApp when its 24 h window is open)" in _run(["check", str(alone)])[1].splitlines()
    assert "\x1b[33m" not in _run(["check", str(first)], terminal=True)[1]


# ── The client ───────────────────────────────────────────────────────────────────────────────

def test_handoffs_gives_objects_the_pause_and_whether_a_team_is_declared():
    seen: List[httpx.Request] = []
    found = _client(lambda _r: httpx.Response(200, json=LISTED), seen).handoffs()
    assert (seen[0].method, seen[0].url.path, seen[0].headers["authorization"]) == ("GET", "/v1/handoffs", "Bearer pk_demo12345678")
    assert isinstance(found, Handoffs) and len(found) == 2 and (found.pause, found.team) == (7200, True)
    first, second = found
    assert isinstance(first, Handoff) and first == found[0] and found.waiting == (first,)
    assert (first.number, first.by, first.said, first.silent_for, first.waiting) == (
        "22890000001", HandoffBy.BOT, "Je veux parler\nà quelqu'un", 5400, True)
    assert first.at == datetime(2025, 12, 14, 8, 13, 20, tzinfo=timezone.utc)
    assert first.since == [HandoffMessage(datetime(2025, 12, 14, 8, 14, 20, tzinfo=timezone.utc), "Vous êtes là ?")]
    assert (second.by, second.silent_for, second.waiting, second.since) == (HandoffBy.AI, 0, False, [])
    # The constants are their text, and a word a newer server adds is kept as it came.
    assert [str(by) for by in HandoffBy] == ["bot", "ai", "call", "failure"] and HandoffBy.CALL == "call"
    assert repr(HandoffBy.FAILURE) == "HandoffBy.FAILURE" and f"{HandoffBy.AI}" == "ai"
    later = Handoffs.parse({"handoffs": [{"number": "22890000003", "by": "later", "new": 1}], "extra": True})
    assert (later[0].by, later[0].at, later[0].waiting, later.pause, later.team) == ("later", None, False, 0, False)
    assert len(_client(lambda _r: httpx.Response(200, json={"handoffs": [], "pause_s": 7200, "team": False})).handoffs()) == 0


def test_hand_back_gives_one_person_back_and_hand_back_all_everyone():
    seen: List[httpx.Request] = []
    client = _client(lambda request: httpx.Response(200, json={"returned": 3 if request.url.path == "/v1/handoffs" else True}), seen)
    assert client.hand_back("+228 90 00 00 01") is True and client.hand_back("22890000001") is True
    assert [(r.method, r.url.path) for r in seen] == [("DELETE", "/v1/handoffs/22890000001")] * 2
    assert client.hand_back_all() == 3 and (seen[-1].method, seen[-1].url.path) == ("DELETE", "/v1/handoffs")
    assert _client(lambda _r: httpx.Response(200, json={"returned": False})).hand_back("22890000001") is False
    assert _client(lambda _r: httpx.Response(200, json={"returned": 0})).hand_back_all() == 0


def test_the_client_refuses_a_wrong_number_before_any_call_and_raises_the_errors_of_the_api():
    seen: List[httpx.Request] = []
    client = _client(lambda _r: httpx.Response(200, json={"returned": True}), seen)
    for wrong in ("", "abc", "+228", "22890000001/../functions", "1" * 16, "++22890000001", None, 22890000001):
        with pytest.raises(FunctionsError) as caught:
            client.hand_back(wrong)
        assert caught.value.code == "invalid_request" and "+22890000001" in caught.value.message
    assert seen == []
    off = _client(lambda _r: httpx.Response(503, json={"code": "unavailable", "message": "Hosted functions are not open."}))
    for call in (off.handoffs, off.hand_back_all, lambda: off.hand_back("22890000001")):
        with pytest.raises(FunctionsError) as caught:
            call()
        assert (caught.value.code, caught.value.status) == ("unavailable", 503)
    refused = _client(lambda _r: httpx.Response(422, json={"code": "invalid_request", "message": "number is malformed"}))
    with pytest.raises(FunctionsError) as caught:
        refused.hand_back("22890000001")
    assert (caught.value.code, caught.value.status) == ("invalid_request", 422)

    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    with pytest.raises(FunctionsError) as caught:
        _client(down).handoffs()
    assert (caught.value.code, caught.value.status) == ("unavailable", 0)


def test_technas_functions_is_the_same_client():
    t = technas.Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=LISTED))))
    assert [handoff.number for handoff in t.functions.handoffs()] == ["22890000001", "22890000002"]


# ── technas handoffs, technas handback ───────────────────────────────────────────────────────

def test_handoffs_lists_one_line_per_person_then_how_to_hand_back():
    code, out, err, seen = _run(["handoffs"], LISTED)
    assert (code, err) == (0, "") and [(r.method, r.url.path) for r in seen] == [("GET", "/v1/handoffs")]
    assert out.splitlines() == [
        "+22890000001  2025-12-14 08:13:20Z  bot  Je veux parler à quelqu'un  with your team · bot silent for 1 h 30 more",
        "    2025-12-14 08:14:20Z  Vous êtes là ?",
        "+22890000002  2025-12-14 07:02:11Z  AI  Vous livrez à Kara ?  bot answers",
        "Hand a conversation back: technas handback +22890000001"]
    code, coloured, _, _ = _run(["handoffs"], LISTED, terminal=True)
    assert _tui.strip(coloured) == out
    assert "\x1b[1m+22890000001\x1b[0m" in coloured and "\x1b[33mwith your team · bot silent for 1 h 30 more\x1b[0m" in coloured
    assert "\x1b[2mbot answers\x1b[0m" in coloured
    assert "\x1b[2mHand a conversation back: technas handback +22890000001\x1b[0m" in coloured


def test_handoffs_says_the_call_the_failure_and_how_long_the_bot_stays_silent():
    people = [{"number": "22890000003", "at": 1765700000, "by": "call", "said": "", "silent_s": 7200, "since": []},
              {"number": "22890000004", "at": 1765700000, "by": "failure", "said": "x" * 200, "silent_s": 0, "since": []},
              {"number": "22890000005", "at": None, "by": "later", "said": "Allô", "silent_s": 45, "since": []},
              {"number": "22890000006", "at": 1765700000, "by": "bot", "said": "Allô", "silent_s": 2460, "since": []}]
    lines = _run(["handoffs"], {"handoffs": people, "pause_s": 7200, "team": True})[1].splitlines()
    assert lines[0] == "+22890000003  2025-12-14 08:13:20Z  call  -  with your team · bot silent for 2 h more"
    assert lines[1] == f"+22890000004  2025-12-14 08:13:20Z  failure  {'x' * 119}…  bot answers"
    assert lines[2] == "+22890000005  -  later  Allô  with your team · bot silent for 1 min more"
    assert lines[3] == "+22890000006  2025-12-14 08:13:20Z  bot  Allô  with your team · bot silent for 41 min more"
    assert lines[4] == "Hand a conversation back: technas handback +22890000003" and len(lines) == 5
    assert [_tui.span(seconds) for seconds in (0, 59, 60, 61, 3600, 3660, 5400, 7200, 86400)] == [
        "1 min", "1 min", "1 min", "2 min", "1 h", "1 h 01", "1 h 30", "2 h", "24 h"]


def test_handoffs_with_no_one_and_without_a_team_address():
    empty = {"handoffs": [], "pause_s": 7200, "team": True}
    assert _run(["handoffs"], empty)[1] == "No one is with your team.\n"
    warning = 'Nobody can be told on this account, so the bot does not hand over. Add team=Team(email="…") to your bot.'
    assert _run(["handoffs"], {**empty, "team": False})[1].splitlines() == ["No one is with your team.", warning]
    code, out, _, _ = _run(["handoffs"], {**LISTED, "team": False})
    assert out.splitlines()[-2:] == [warning, "Hand a conversation back: technas handback +22890000001"]
    assert f"\x1b[33m{warning}\x1b[0m" in _run(["handoffs"], {**LISTED, "team": False}, terminal=True)[1]
    # Nobody waits any more: nothing to hand back.
    answered = {**LISTED, "handoffs": [LISTED["handoffs"][1]]}
    assert _run(["handoffs"], answered)[1].splitlines() == ["+22890000002  2025-12-14 07:02:11Z  AI  Vous livrez à Kara ?  bot answers"]


def test_handoffs_json_is_the_answer_of_the_api_as_it_came():
    newer = {**LISTED, "later": {"field": 1}}
    code, out, err, _ = _run(["handoffs", "--json"], newer)
    assert (code, err) == (0, "") and json.loads(out) == newer and out == json.dumps(newer, ensure_ascii=False, indent=2) + "\n"
    assert _run(["handoffs", "--json"], newer, terminal=True)[1] == out


def test_handback_gives_one_person_back_or_everyone():
    code, out, err, seen = _run(["handback", "+22890000001"], {"returned": True})
    assert (code, out, err) == (0, "✓ The bot answers +22890000001 again.\n", "")
    assert [(r.method, r.url.path) for r in seen] == [("DELETE", "/v1/handoffs/22890000001")]
    assert _run(["handback", "22890000001"], {"returned": True})[1] == out
    assert _run(["handback", "22890000001"], {"returned": False})[1] == "The bot was already answering +22890000001.\n"
    assert "\x1b[32m✓\x1b[0m The bot answers +22890000001 again." in _run(["handback", "22890000001"], {"returned": True}, terminal=True)[1]
    code, out, _, seen = _run(["handback", "--all"], {"returned": 3})
    assert (code, out) == (0, "✓ The bot answers 3 people again.\n") and [(r.method, r.url.path) for r in seen] == [("DELETE", "/v1/handoffs")]
    assert _run(["handback", "--all"], {"returned": 1})[1] == "✓ The bot answers 1 person again.\n"
    assert _run(["handback", "--all"], {"returned": 0})[1] == "No one was with your team.\n"
    assert json.loads(_run(["handback", "22890000001", "--json"], {"returned": True})[1]) == {"returned": True}
    assert json.loads(_run(["handback", "22890000001", "--json"], {"returned": False})[1]) == {"returned": False}
    assert json.loads(_run(["handback", "--all", "--json"], {"returned": 3})[1]) == {"returned": 3}


@pytest.mark.parametrize("person", ["tc-3f2a9c1e-7b4d-4e8a-9c2f-5d6e7f8a9b0c", "instagram-17841400000000000",
                                    "messenger-24010000000000009", "telegram-5550001234"])
def test_handback_gives_back_a_person_of_another_channel_without_a_plus(person):
    """0.78.1: `technas handback tc-…` put a "+" in front of the id, and the client then refused its own value."""
    code, out, err, seen = _run(["handback", person], {"returned": True})
    assert (code, out, err) == (0, f"✓ The bot answers {person} again.\n", "")
    assert [(r.method, r.url.path) for r in seen] == [("DELETE", f"/v1/handoffs/{person}")]
    assert _run(["handback", person], {"returned": False})[1] == f"The bot was already answering {person}.\n"


def test_handback_wants_a_number_or_all_and_says_what_is_wrong():
    for argv in (["handback"], ["handback", "22890000001", "--all"]):
        code, out, err, seen = _run(argv, {"returned": True})
        assert (code, out, seen) == (2, "", []) and "technas handback +22890000001, or everyone: technas handback --all" in err
        assert "fix: See the examples: technas handback --help." in err
    code, out, err, seen = _run(["handback", "awa"], {"returned": True})
    assert (code, out, seen) == (1, "", []) and err.startswith("error: invalid_request: a number is 6 to 15 digits")
    code, _, err, _ = _run(["handoffs"], lambda _r: httpx.Response(503, json={"code": "unavailable", "message": "Not open."}))
    assert code == 1 and err.startswith("error: unavailable: Not open.") and "Ask Technas for access" in err
    code, _, err, _ = _run(["handback", "--all", "--json"], lambda _r: httpx.Response(503, json={"code": "unavailable", "message": "Not open."}))
    assert code == 1 and json.loads(err)["error"]["code"] == "unavailable"


# ── run and invoke after a hand-off ──────────────────────────────────────────────────────────

def test_run_says_under_a_hand_off_what_follows_in_production(tmp_path):
    with_team, without = _folder(tmp_path, team=True), _folder(tmp_path)
    code, out, err, seen = _run(["run", str(with_team), "--message", "conseiller"])
    assert (code, err, seen) == (0, "", [])                                        # Technas is not asked
    lines = out.splitlines()
    assert lines[:4] == ["Test › conseiller", "Bot › Je note.", "Bot › Un conseiller vous écrit.",
                         "      handed over to a person of your team"]
    assert lines[4] == HINT and lines[5].startswith("ok · local")
    lines = _run(["run", str(without), "--message", "conseiller", "--sender", "22890000009"])[1].splitlines()
    assert lines[4:6] == [HINT.replace("+22890000000", "+22890000009"), "      no team declared: the account owner is told by e-mail"]
    assert lines[6].startswith("ok · local")
    coloured = _run(["run", str(without), "--message", "conseiller"], terminal=True)[1]
    assert "\x1b[2mhanded to your team · in production" in coloured and "\x1b[33mno team declared: the account owner is told by e-mail\x1b[0m" in coloured
    # A call handed over says the same; a reply that hands nothing over says nothing more.
    assert _run(["run", str(without), "--call-speech", "Allô"])[1].splitlines()[:5] == [
        "Caller › Allô", "Bot (voice) › On vous rappelle.", "      handed over to a person of your team", HINT,
        "      no team declared: the account owner is told by e-mail"]
    plain = _run(["run", str(without), "--message", "Bonjour"])[1]
    assert "handed" not in plain and "no team" not in plain
    # --json and --raw are data: unchanged.
    data = json.loads(_run(["run", str(without), "--message", "conseiller", "--json"])[1])
    assert list(data) == ["ok", "outcome", "version", "ms", "response", "logs"]
    assert json.loads(_run(["run", str(without), "--message", "conseiller", "--raw"])[1])["actions"][-1]["type"] == "humain"
    assert not list(without.rglob("__pycache__"))


def test_invoke_says_the_same_and_nothing_about_a_team_it_does_not_know():
    handed = {"ok": True, "outcome": "ok", "version": 3, "ms": 12, "logs": "",
              "response": {"actions": [{"type": "humain", "texte": "Un conseiller vous écrit."}]}}
    code, out, err, seen = _run(["invoke", NAME, "--message", "conseiller"], handed)
    assert (code, err, len(seen)) == (0, "", 1)                                    # one call: the run, nothing else is asked
    assert out.splitlines() == ["Test › conseiller", "Bot › Un conseiller vous écrit.", "      handed over to a person of your team",
                                HINT, "ok · v3 · 12 ms"]
    raw = '{"type": "whatsapp.message", "text": "conseiller"}'
    assert _run(["invoke", NAME, raw], handed)[1].splitlines()[3].endswith("or until: technas handback <number>")


# ── chat: the silence is played ──────────────────────────────────────────────────────────────

def test_chat_plays_the_silence_after_a_hand_off_until_handback(tmp_path):
    root = _folder(tmp_path)
    typed = "Bonjour\nconseiller\nVous êtes là ?\nAllô\n/handback\nMerci\n/handback\n"
    code, out, err, seen = _run(["chat", str(root), "--sender-name", "Awa"], terminal=True, typed=typed, keys=[])
    plain = _tui.strip(out).replace("\r", "\n")
    assert (code, err, seen) == (0, "", [])
    lines = [line for line in plain.splitlines() if line and not line.endswith(" Bot is writing")]
    start = lines.index("Bot › Un conseiller vous écrit.")
    assert lines[start + 1] == "      handed over to a person of your team"
    assert lines[start + 2].startswith("  │ ok · ") and lines[start + 2].endswith(" ms · with your team")
    assert lines[start + 3] == "  │ no team declared: the account owner is told by e-mail"
    # What is typed is not echoed here (a real terminal writes it): the margin follows the prompt on its line.
    silent = "Awa ›   │ with your team: the bot stays silent  (/handback gives it back)"
    assert lines[start + 4:start + 7] == [silent, silent, "Awa ›   │ handed back · the bot answers again"]
    assert lines[start + 7:start + 9] == ["Awa › ", "Bot › Écrit : Merci"] and plain.count("Bot › Écrit : ") == 2   # Bonjour, then Merci
    assert lines[-3:] == ["Awa ›   │ no one is with your team: the bot answers", "Awa › ",
                          f"Conversation over · 3 messages · next: technas check {root}"]
    assert "\x1b[33mwith your team\x1b[0m" in out and "\x1b[33mno team declared: the account owner is told by e-mail\x1b[0m" in out
    assert not list(root.rglob("__pycache__"))


def test_chat_with_a_team_says_nothing_about_nobody_being_told(tmp_path):
    root = _folder(tmp_path, team=True)
    code, out, _, _ = _run(["chat", str(root)], terminal=True, typed="conseiller\nAllô\n", keys=[])
    plain = _tui.strip(out)
    assert code == 0 and "with your team: the bot stays silent  (/handback gives it back)" in plain
    assert "no team declared" not in plain and "Conversation over · 1 message · " in plain


# ── The help, the guide, the model, the docs ─────────────────────────────────────────────────

def test_the_help_and_the_guide_have_the_two_commands():
    code, out, _, _ = _run(["--help"])
    lines = out.splitlines()
    assert "  handoffs                        who the bot handed over to your team, and whether it is silent for them" in lines
    assert "  handback <number> | --all       give a conversation back to the bot: it answers this person again" in lines
    assert lines.index("Watch  at Technas, with TECHNAS_SECRET") < lines.index(
        "  handoffs                        who the bot handed over to your team, and whether it is silent for them")
    alone = _run([])[2]
    assert "  handoffs " in alone and "  handback <number> | --all " in alone
    guide = _run(["guide"])[1]
    for said in ("technas handoffs", "technas handback [-h] [--json] [--no-color] [--all] [number]", "$ technas handback --all",
                 "Team(email: Optional[str] = None, whatsapp: Optional[str] = None, notify: Notify = Notify.BOTH, silence: Optional[timedelta] = None)", 'team=Team(email=\\"team@example.com\\", whatsapp='.replace("\\", ""), "stays silent for THIS person",
                 "for 2 hours", "without team, the e-mail goes to the owner of the account", "Notify.FIRST", "24 h window", "A failure is not a hand-off", "Voice calls are still answered",
                 "t.functions.handoffs()", "HandoffBy.BOT", "/handback",
                 '"equipe": {"email": "team@example.com", "whatsapp": "22890000000", "avis": "le_premier"}',
                 "no team declared: the account owner is told by e-mail", f"(technas {technas.__version__})"):
        assert said in guide, said
    data = json.loads(_run(["guide", "--json"])[1])
    commands = {command["name"]: command for command in data["commands"]}
    assert commands["handoffs"]["needs_secret"] is True and commands["handback"]["needs_secret"] is True
    assert {flag for option in commands["handback"]["options"] for flag in option["flags"]} >= {"--all", "--json"}
    assert "handoff" in data["writing"] and data["wire"]["manifest"]["equipe"] == {"email": "team@example.com", "whatsapp": "22890000000",
                                                                                 "avis": "le_premier"}
    assert next(limit for limit in data["limits"] if limit["name"] == "team_email")["value"] == 254
    assert "—" not in guide and technas.__version__ == "0.78.1"


def test_the_docstrings_say_exactly_what_a_hand_off_does():
    written, spoken = Reply._add_handoff.__doc__ or "", Say.handoff.__doc__ or ""
    for said in ("the person receives the sentence", "told by e-mail", "without ``team``, the owner of the account is told", "2 hours by default",
                 "``timedelta(0)``: never silent", "Continuer ici",
                 "20 messages", "technas handback <number>", "technas handoffs", "Voice calls are still answered",
                 "A failure is not a hand-off", "does not go silent"):
        assert said in " ".join(written.split()), said
    for said in ("told by e-mail", "without ``team``, the owner of the account is told", "2 hours by default", "technas handback <number>",
                 "Continuer ici",
                 "is still answered"):
        assert said in " ".join(spoken.split()), said


def test_the_complete_models_declare_a_team_and_explain_the_hand_off(tmp_path):
    python, node = tmp_path / "py", tmp_path / "js"
    assert _run(["init", str(python), "--more"])[0] == 0 and _run(["init", str(node), "--more", "--runtime", "node"])[0] == 0
    source = (python / "bot.py").read_text(encoding="utf-8")
    for said in ("Say, Team, Timezone", "# team: who is told when the bot hands a conversation over: an e-mail with the person's number and",
                 '    team=Team(email="equipe@example.com"),', "stays silent for THIS person for silence (2 hours by default",
                 "technas handback <number>", "technas handoffs"):
        assert said in source, said
    assert "assert bot.team is not None" in (python / "test_bot.py").read_text(encoding="utf-8")
    assert read_manifest(python)["equipe"] == {"email": "equipe@example.com"}
    lines = _run(["run", str(python), "--message", "conseiller"])[1].splitlines()
    assert HINT in lines and "      no team declared: the account owner is told by e-mail" not in lines
    source = (node / "bot.mjs").read_text(encoding="utf-8")
    for said in ("Say, Team, Timezone", "// team: who is told when the bot hands a conversation over: an e-mail with the person's number and",
                 '  team: new Team({ email: "equipe@example.com" }),', "answering THIS person for silence (2 hours by default",
                 "technas handback <number>", "technas handoffs"):
        assert said in source, said
    assert json.loads((node / "package.json").read_text(encoding="utf-8"))["dependencies"] == {}            # as the node command writes it
    assert "assert.equal(manifest.equipe.email, bot.team.email);" in (node / "bot.test.mjs").read_text(encoding="utf-8")
    # The simple model hands nothing over: nothing is added to it.
    simple = tmp_path / "simple"
    assert _run(["init", str(simple)])[0] == 0 and "Team" not in (simple / "bot.py").read_text(encoding="utf-8")
    assert not list(python.rglob("__pycache__"))


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_say_what_a_hand_off_does(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("Team(email=", "technas handoffs", "technas handback", "t.functions.handoffs()", "hand_back(", "hand_back_all()",
                 "HandoffBy.BOT", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    english = name == "README.md"
    for said in (("2 hours by default", "2 heures par défaut"), ("Continuer ici", "Continuer ici"),
                 ("silence=timedelta(minutes=30)", "silence=timedelta(minutes=30)"), ("goes to the owner of the account", "titulaire du compte"),
                 ("A failure is not a hand-off", "panne"), ("Voice calls are still answered", "appels vocaux restent décrochés")):
        assert said[0 if english else 1] in text, f"{name}: {said}"
    assert "—" not in text and [word for word in ("AWS", "Lambda", "Amazon") if word in text] == []
