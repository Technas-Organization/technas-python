"""The tests of a bot before production: internal, external, production (0.66.0). No network."""
from __future__ import annotations

import json
from typing import List

import httpx
import pytest

from technas import mcp
from technas.bot import Bot, Context, Message, Reply, Track
from technas.functions import Feedback, FunctionsError, FunctionTracks, Tester, Tracks, TrackStats, message_event
from tests.test_cli import _run
from tests.test_functions import FUNCTION, NAME, _body, _client, _folder, _ok

TRACKS = {"enabled": True, "production": {"version": 1},
          "internal": {"version": 3, "max_testers": 20, "credits_per_day": 500,
                       "testers": [{"id": "a", "number": "22890000001", "ends_with": None, "since": 5}],
                       "stats": {"messages": 4, "replies": 3, "failures": 1, "credits": 19, "active_testers": 1}},
          "external": {"version": 2, "max_testers": 100, "credits_per_day": 500, "open": True, "ends_at": 99, "ended": False,
                       "testers": [{"id": "b", "number": None, "ends_with": "42", "since": 6}], "stats": {},
                       "code": "ABCD2345", "link": "https://wa.me/1?text=test"},
          "feedback": [{"at": 8, "track": "internal", "version": 3, "text": "Too long"}], "later": "ignored"}


def test_a_run_knows_its_track():
    assert Context(None, {}).track is Track.PRODUCTION
    assert Context(None, {"track": "internal"}).track is Track.INTERNAL
    assert Context(None, {"track": "beta"}).track == "beta"                # a newer server never breaks the code
    assert Context.local().track is Track.PRODUCTION and Context.local(track="external").track is Track.EXTERNAL
    with pytest.raises(AttributeError):
        Context.local().track = Track.INTERNAL                             # type: ignore[misc]


def test_the_handler_reads_the_track_of_the_event():
    bot = Bot("essai", fallback="Un instant.")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        return Reply.text(str(ctx.track))

    assert "external" in json.dumps(bot.handle({**message_event("a"), "track": "external"}, None))
    assert "production" in json.dumps(bot.handle(message_event("a"), None))


def test_the_tests_come_back_as_objects():
    seen: List[httpx.Request] = []
    tracks = _client(_ok(TRACKS), seen).functions.tracks(NAME)
    assert (seen[0].method, seen[0].url.path) == ("GET", f"/v1/functions/{NAME}/tracks")
    assert tracks.internal.version == 3 and tracks.internal.testers == [Tester("a", "22890000001", None, 5)]
    assert tracks.internal.stats == TrackStats(4, 3, 1, 19, 1) and tracks.internal.link is None and tracks.internal.open is None
    assert tracks.external.testers[0].number is None and tracks.external.testers[0].ends_with == "42"
    assert tracks.external.link == "https://wa.me/1?text=test" and tracks.external.stats == TrackStats()
    assert tracks.production == 1 and tracks.feedback == [Feedback("Too long", Track.INTERNAL, 3, 8)]
    assert Tracks.parse({}) == Tracks() and Tracks().production is None


def test_promote_moves_up_only():
    seen: List[httpx.Request] = []
    f = _client(_ok(TRACKS), seen).functions
    f.promote(NAME, Track.INTERNAL, Track.EXTERNAL)
    f.promote(NAME, "external", "production")
    assert [(r.method, r.url.path) for r in seen] == [("POST", f"/v1/functions/{NAME}/promote")] * 2
    assert [_body(r) for r in seen] == [{"from": "internal", "to": "external"}, {"from": "external", "to": "production"}]
    for wrong in (("production", "external"), ("external", "internal"), ("external", "external"), ("beta", "production")):
        with pytest.raises(FunctionsError) as caught:
            f.promote(NAME, *wrong)
        assert caught.value.code == "invalid_request"
    assert len(seen) == 2


def test_testers_are_added_by_number_and_never_echoed():
    seen: List[httpx.Request] = []
    f = _client(_ok(TRACKS), seen).functions
    f.add_testers(NAME, ["+228 90 00 00 01"])
    f.add_testers(NAME, "22890000002")
    assert [_body(r) for r in seen] == [{"numbers": ["+228 90 00 00 01"]}, {"numbers": ["22890000002"]}]
    for wrong in ([], ["22890000001", "Kofi 90"], ["22890000001"] * 101, [22890000001]):
        with pytest.raises(FunctionsError) as caught:
            f.add_testers(NAME, wrong)                                     # type: ignore[arg-type]
        assert caught.value.code == "invalid_request" and "Kofi" not in caught.value.message
    assert len(seen) == 2


def test_deploy_and_invoke_name_the_track_only_when_asked(tmp_path):
    seen: List[httpx.Request] = []
    folder = _folder(tmp_path)
    f = _client(_ok({**FUNCTION, "tracks": {"internal": 4, "external": None, "production": 3}}), seen).functions
    assert f.deploy(folder, track=Track.INTERNAL).tracks == FunctionTracks(4, None, 3)
    f.deploy(folder)
    assert _body(seen[0])["track"] == "internal" and "track" not in _body(seen[1])
    with pytest.raises(FunctionsError):
        f.deploy(folder, track="beta")
    assert len(seen) == 2
    seen.clear()
    f = _client(_ok({"ok": True, "outcome": "answered", "version": 4, "ms": 1, "logs": []}), seen).functions
    f.invoke(NAME, message_event("a"), track="external")
    f.invoke(NAME, message_event("a"))
    assert _body(seen[0])["track"] == "external" and set(_body(seen[1])) == {"event"}


def test_a_function_without_tests_says_none():
    assert _client(_ok(FUNCTION), []).functions.get(NAME).tracks is None


def test_the_command_promotes_one_step_and_never_straight_to_everyone():
    code, out, _, seen = _run(["promote", NAME, "--from", "interne"], _ok(TRACKS))     # the French words are read too
    assert code == 0 and "external test" in out and _body(seen[0]) == {"from": "internal", "to": "external"}
    code, out, _, seen = _run(["promote", NAME, "--from", "external"], _ok(TRACKS))
    assert code == 0 and "v1 is now in production" in out and _body(seen[0])["to"] == "production"
    for wrong in (["promote", NAME], ["promote", NAME, "--from", "production"], ["deploy", "x", "--track", "beta"]):
        code, _, err, seen = _run(wrong)
        assert code == 2 and err and seen == []


def test_the_command_shows_the_tests_and_adds_a_number():
    code, out, _, _ = _run(["tracks", NAME], _ok(TRACKS))
    assert code == 0 and "v3" in out and "1/20 testers" in out and "https://wa.me/1?text=test" in out and "Too long" in out
    code, out, _, seen = _run(["tracks", NAME, "--add", "22890000001", "--json"], _ok(TRACKS))
    assert code == 0 and json.loads(out)["internal"]["version"] == 3 and _body(seen[0]) == {"numbers": ["22890000001"]}


def test_tests_not_open_yet_say_so():
    code, _, err, _ = _run(["tracks", NAME], lambda _r: httpx.Response(404, json={"code": "tracks_closed", "message": "Tests are not open for this bot yet"}))
    assert code == 1 and "tracks_closed" in err and "technas list" not in err


def test_an_agent_must_say_from_where_to_where():
    tool = {x.name: x for x in mcp.TOOLS}["technas_promote"]
    assert tool.argv({"name": NAME, "from": "external", "to": "production"}) == [
        "promote", NAME, "--from=external", "--to=production"]
    assert tuple(tool.required) == ("name", "from", "to")
