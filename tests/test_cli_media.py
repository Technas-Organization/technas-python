"""0.8.0 at the command line: a file, a quote and a place are played and drawn, on this machine and at Technas."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import pytest

import technas
from technas import _tui, mcp
from technas import bot as bot_module
from technas.cli import main
from technas.functions import Functions, FunctionsError, check, message_event, read_manifest, run_local

SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "accueil"
INVOKED = {"ok": True, "outcome": "ok", "version": 3, "ms": 12, "logs": "",
           "response": {"actions": [{"type": "media", "genre": "image", "url": "https://example.com/menu.jpg", "legende": "Le menu"}],
                        "citer": "wamid.A1"}}
BOT = '''from technas.bot import Bot, Context, MediaRefused, Message, Reply

bot = Bot("accueil", fallback="Un instant."{options})
MENU = "https://example.com/menu.jpg"
PRICES = "https://example.com/tarifs.pdf"
{on_media}

@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    if message.media is not None:
        return Reply.text(f"Dans on_message : {{message.media.kind}}")
    if message.media_refused == MediaRefused.TOO_LARGE:
        return Reply.text("Trop lourd.")
    if message.location:
        return Reply.text(f"Noté : {{message.location.latitude}}, {{message.location.longitude}}.")
    if message.text == "catalogue":
        reply = Reply.image(MENU, caption="Le menu").document(PRICES, name="tarifs.pdf", caption="Les tarifs")
        reply = reply.audio("https://example.com/a.mp3")
        return reply.quote(message.reply_to) if message.reply_to else reply
    if message.reply_to:
        return Reply.text(f"Vous répondez à {{message.reply_to.id}}.").quote(message.reply_to)
    return Reply.text(f"Écrit : {{message.text}}")


handle = bot.handle
'''
ON_MEDIA = '''

@bot.on_media
def received(message: Message, ctx: Context) -> Reply:
    data = message.media.download()
    ctx.log("file", message.media.kind, message.media.mime, len(data))
    return Reply.text(f"Bien reçu : {message.media.name}, {len(data)} octets. {message.text}".strip()).quote(message)
'''


class Piped(io.StringIO):
    def isatty(self) -> bool:
        return False


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


def _run(argv: List[str], *, terminal: bool = False, typed: str = "", **options: Any) -> Tuple[int, str, str, List[httpx.Request]]:
    seen: List[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=INVOKED)

    functions = Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    stdout, stderr = (Terminal(), Terminal()) if terminal else (Piped(), Piped())
    code = main(argv, functions=functions, stdin=(Terminal if terminal else Piped)(typed), stdout=stdout, stderr=stderr, **options)
    return code, stdout.getvalue(), stderr.getvalue(), seen


@pytest.fixture(autouse=True)
def a_plain_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    # The same machine everywhere: a CI variable, or NO_COLOR, would cut the colours of a test that plays a terminal.
    for name in ("NO_COLOR", "FORCE_COLOR", "CI", "TECHNAS_PLAIN", "TECHNAS_SECRET", "TECHNAS_PAY_SECRET"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TERM", "xterm-256color")


def _folder(tmp_path: Path, options: str = "", on_media: str = ON_MEDIA) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(BOT.format(options=options, on_media=on_media), encoding="utf-8")
    return root


def _photo(tmp_path: Path, name: str = "photo.jpg", size: int = 2048) -> Path:
    path = tmp_path / name
    path.write_bytes(bytes(size))
    return path


def _lines(out: str) -> List[str]:
    """What was drawn, without the status line (its duration is the machine's)."""
    lines = out.splitlines()
    status = next(i for i, line in enumerate(lines) if line.startswith("ok · local · "))
    assert lines[status].endswith(" ms")
    return lines[:status] + lines[status + 1:]


# ── technas run: a file, a quote, a place ────────────────────────────────────────────────────

def test_run_plays_a_file_of_this_machine_with_its_caption_and_draws_the_quote(tmp_path):
    root, photo = _folder(tmp_path), _photo(tmp_path)
    code, out, err, seen = _run(["run", str(root), "--media", str(photo), "--message", "Ma facture", "--sender-name", "Awa"])
    assert (code, err, seen) == (0, "", [])
    assert _lines(out) == ["Awa › [image photo.jpg · 2.0 KB] Ma facture", "Bot › Bien reçu : photo.jpg, 2048 octets. Ma facture",
                           "      replying to local", "logs:", "  file image image/jpeg 2048"]
    # Without caption, the file alone.
    out = _run(["run", str(root), "--media", str(photo)])[1]
    assert _lines(out)[:2] == ["Test › [image photo.jpg · 2.0 KB]", "Bot › Bien reçu : photo.jpg, 2048 octets."]
    assert str(tmp_path) not in out and "file:" not in out            # neither the path nor the link of the file


def test_run_draws_the_message_answered_a_place_and_the_files_the_bot_sends(tmp_path):
    root = _folder(tmp_path)
    assert _lines(_run(["run", str(root), "--message", "Celle-ci", "--reply-to", "wamid.Z9"])[1]) == [
        "Test › Celle-ci", "       replying to wamid.Z9", "Bot › Vous répondez à wamid.Z9.", "      replying to wamid.Z9"]
    assert _lines(_run(["run", str(root), "--location", "6.13,1.22"])[1]) == ["Test › [location 6.13, 1.22]", "Bot › Noté : 6.13, 1.22."]
    assert _lines(_run(["run", str(root), "--location", " -33.9 , 18.4 "])[1])[0] == "Test › [location -33.9, 18.4]"
    assert _lines(_run(["run", str(root), "--message", "catalogue", "--reply-to", "wamid.Z9"])[1]) == [
        "Test › catalogue", "       replying to wamid.Z9",
        "Bot › [image] https://example.com/menu.jpg", "      Le menu", "      replying to wamid.Z9",
        "Bot › [document tarifs.pdf] https://example.com/tarifs.pdf", "      Les tarifs",
        "Bot › [audio] https://example.com/a.mp3"]


def test_run_raw_and_json_carry_the_answer_as_the_code_gave_it(tmp_path):
    root, photo = _folder(tmp_path), _photo(tmp_path)
    raw = json.loads(_run(["run", str(root), "--message", "catalogue", "--reply-to", "wamid.Z9", "--raw"])[1])
    assert raw == {"actions": [
        {"type": "media", "genre": "image", "url": "https://example.com/menu.jpg", "legende": "Le menu"},
        {"type": "media", "genre": "document", "url": "https://example.com/tarifs.pdf", "legende": "Les tarifs", "nom": "tarifs.pdf"},
        {"type": "media", "genre": "audio", "url": "https://example.com/a.mp3"}], "citer": "wamid.Z9"}
    code, out, err, _ = _run(["run", str(root), "--media", str(photo), "--json"])
    played = json.loads(out)
    assert (code, err, played["outcome"]) == (0, "", "ok") and "\x1b" not in out
    assert played["response"] == {"actions": [{"type": "texte", "texte": "Bien reçu : photo.jpg, 2048 octets."}], "citer": "local"}
    # In a terminal, the same conversation with colours, and the same text without them.
    coloured = _run(["run", str(root), "--message", "catalogue", "--reply-to", "wamid.Z9"], terminal=True)[1]
    assert "\x1b[" in coloured and _lines(_tui.strip(coloured))[2:5] == [
        "Bot › [image] https://example.com/menu.jpg", "      Le menu", "      replying to wamid.Z9"]


def test_a_file_too_heavy_arrives_without_the_file_and_a_bot_that_asks_for_none_receives_none(tmp_path, monkeypatch):
    root, photo = _folder(tmp_path), _photo(tmp_path)
    monkeypatch.setattr(bot_module, "MAX_MEDIA_BYTES", 1024)
    assert _lines(_run(["run", str(root), "--media", str(photo)])[1]) == ["Test › [file refused · too_large]", "Bot › Trop lourd."]
    monkeypatch.undo()
    plain = _folder(tmp_path / "sans", on_media="") if (tmp_path / "sans").mkdir() is None else None
    code, out, err, _ = _run(["run", str(plain), "--media", str(photo)])
    assert code == 1 and out == ""
    assert "this bot does not receive files: add @bot.on_media above a function, or create it with Bot(…, media=True)" in err
    asked = _folder(tmp_path / "avec", options=", media=True", on_media="") if (tmp_path / "avec").mkdir() is None else None
    assert _lines(_run(["run", str(asked), "--media", str(photo)])[1])[1] == "Bot › Dans on_message : image"


@pytest.mark.parametrize("argv,code,said", [
    (["--media", "absent.jpg"], 1, "absent.jpg is not a file of this machine: give the path of a photo"),
    (["--media", "https://example.com/a.jpg"], 2, "with run, --media is a file of this machine: --media ./photo.jpg"),
    (["--location", "ici"], 2, "--location is a latitude, a comma, a longitude: --location 6.13,1.22"),
    (["--location", "6.13"], 2, "--location is a latitude, a comma, a longitude: --location 6.13,1.22"),
    (["--location", "95,1"], 1, "A location is a latitude (-90 to 90) then a longitude (-180 to 180)"),
    (["--tool", "x", "--reply-to", "wamid.1"], 2, '--reply-to goes with a message a person sends: --message "text" --reply-to …'),
    (["--call-start", "--media", "photo.jpg"], 2, "say what to play, one of: --message"),
    (["--reply-to", "wamid.1"], 2, "(and/or --choice id, --media file, --location lat,lon)"),
])
def test_run_says_what_to_write_when_a_file_a_quote_or_a_place_is_wrong(tmp_path, argv, code, said):
    got, out, err, seen = _run(["run", str(_folder(tmp_path)), *argv])
    assert (got, out, seen) == (code, "", []) and said in err, err


# ── technas invoke, check, chat, help ────────────────────────────────────────────────────────

def test_invoke_sends_the_address_of_the_file_and_draws_what_the_hosted_bot_answers():
    code, out, err, seen = _run(["invoke", NAME, "--media", "https://example.com/photo.jpg", "--message", "Ma facture",
                                 "--reply-to", "wamid.A1", "--location", "6.13,1.22"])
    assert (code, err) == (0, "") and len(seen) == 1
    event = json.loads(seen[0].content)["event"]
    media = event.pop("media")
    assert event == {"type": "whatsapp.message", "text": "Ma facture", "from": "22890000000", "name": "Test",
                     "reply_to": {"id": "wamid.A1"}, "location": {"latitude": 6.13, "longitude": 1.22}}
    assert (media["kind"], media["mime"], media["name"], media["url"]) == ("image", "image/jpeg", "photo.jpg", "https://example.com/photo.jpg")
    assert out.splitlines()[:5] == ["Test › [image photo.jpg] [location 6.13, 1.22] Ma facture", "       replying to wamid.A1",
                                    "Bot › [image] https://example.com/menu.jpg", "      Le menu", "      replying to wamid.A1"]
    code, out, err, seen = _run(["invoke", NAME, "--media", "photo.jpg"])
    assert (code, out, seen) == (2, "", [])
    assert "with invoke, --media is an address that starts with https://, which the hosted bot reads" in err


def test_check_says_the_bot_receives_files_and_how_long_they_are_kept(tmp_path):
    root = _folder(tmp_path)
    code, out, err, seen = _run(["check", str(root)])
    rows = out.splitlines()
    assert (code, err, seen) == (0, "", [])
    assert "  media     received (kept 24 h, link valid 15 min)" in rows
    assert rows.index("  media     received (kept 24 h, link valid 15 min)") == rows.index("  fallback  Un instant.") + 1
    manifest = json.loads(_run(["check", str(root), "--json"])[1])["manifest"]
    assert manifest["medias"] is True and manifest == read_manifest(root) == check(root).manifest
    (tmp_path / "sans").mkdir()
    plain = _folder(tmp_path / "sans", on_media="")
    assert "  media " not in _run(["check", str(plain)])[1] and "medias" not in read_manifest(plain)
    # Written by hand, the key is true or false.
    (plain / "technas.json").write_text('{"runtime": "python", "entree": "bot.py", "nom": "accueil", "medias": "oui"}', encoding="utf-8")
    code, _, err, _ = _run(["check", str(plain)])
    assert code == 1 and "`medias` is true or false" in err


def test_chat_sends_a_file_with_the_media_line(tmp_path):
    root, photo = _folder(tmp_path), _photo(tmp_path, "ma photo.jpg")
    typed = f'/media "{photo}" Ma facture\n/media\n/media {tmp_path / "absent.jpg"}\nBonjour\n'
    code, out, err, seen = _run(["chat", str(root), "--sender-name", "Awa"], terminal=True, typed=typed, keys=[])
    plain = _tui.strip(out).replace("\r", "\n")
    assert (code, err, seen) == (0, "", [])
    for said in ("Write a message and press enter. /media FILE sends a file, /reset forgets the memory, Ctrl-C leaves.",
                 "[image ma photo.jpg · 2.0 KB] Ma facture", "Bot › Bien reçu : ma photo.jpg, 2048 octets. Ma facture",
                 "/media is followed by the path of a file, then its caption if it has one: /media ./photo.jpg Ma facture",
                 "absent.jpg is not a file of this machine", "Bot › Écrit : Bonjour"):
        assert said in plain, said


def test_the_help_of_run_and_invoke_names_the_three_options():
    for command, said in (("run", "a person sends this file of your machine"), ("invoke", "the hosted bot reads it from there")):
        with pytest.raises(SystemExit):
            _run([command, "--help"])
    code, out, _, _ = _run(["--help"])
    assert '--media FILE [--message "CAPTION"], --reply-to ID, --location LAT,LON' in out and "/media FILE" in out


# ── The same from the code, from an agent and in the guide ───────────────────────────────────

def test_message_event_builds_the_file_the_quote_and_the_place(tmp_path):
    photo = _photo(tmp_path)
    event = message_event("Ma facture", media=str(photo), reply_to="wamid.A1", location=(6.13, 1.22))
    assert event["reply_to"] == {"id": "wamid.A1"} and event["location"] == {"latitude": 6.13, "longitude": 1.22}
    assert (event["media"]["kind"], event["media"]["size"], event["media"]["name"]) == ("image", 2048, "photo.jpg")
    assert message_event(media=bot_module.Media.from_file(photo))["media"] == event["media"] | {"expires": message_event(media=bot_module.Media.from_file(photo))["media"]["expires"]}
    assert message_event(media={"kind": "audio", "url": "https://example.com/a.ogg"})["media"] == {"kind": "audio", "url": "https://example.com/a.ogg"}
    assert message_event("42") == {"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Test"}     # as in 0.7.0
    for wrong, said in (({"media": "http://example.com/a.jpg"}, "starts with https://"),
                        ({"media": str(tmp_path / "absent.jpg")}, "is not a file of this machine"),
                        ({"reply_to": ""}, "reply_to is the id of the message the person answers to"),
                        ({"reply_to": "x" * 201}, "200 characters at most"), ({"location": "ici"}, "Location(6.13, 1.22)")):
        with pytest.raises(FunctionsError) as caught:
            message_event("x", **wrong)
        assert caught.value.code == "invalid_request" and said in str(caught.value)


def test_run_local_gives_the_message_its_id_its_channel_and_empty_fields(tmp_path):
    root = _folder(tmp_path)
    (root / "bot.py").write_text("import json\n\n\ndef handle(event, ctx):\n"
                                 "    return {'actions': [{'type': 'texte', 'texte': json.dumps(event, sort_keys=True)}]}\n", encoding="utf-8")
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py", "nom": "accueil", "medias": true}', encoding="utf-8")
    seen = json.loads(run_local(root, message_event("42")).response["actions"][0]["texte"])
    assert (seen["id"], seen["channel"], seen["media"], seen["reply_to"], seen["location"]) == ("local", "whatsapp", None, None, None)
    seen = json.loads(run_local(root, message_event("42", media=str(_photo(tmp_path)))).response["actions"][0]["texte"])
    assert seen["media"]["url"].startswith("file:") and set(seen["media"]) == {"kind", "mime", "size", "name", "url", "expires"}


def test_an_agent_plays_a_file_a_quote_and_a_place_through_mcp(tmp_path):
    root, photo = _folder(tmp_path), _photo(tmp_path)

    def call(name: str, arguments: Dict[str, Any]) -> Tuple[str, bool]:
        stdin = io.StringIO(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                        "params": {"name": name, "arguments": arguments}}) + "\n")
        stdout = io.StringIO()
        assert mcp.serve(stdin, stdout) == 0
        result = json.loads(stdout.getvalue())["result"]
        return result["content"][0]["text"], bool(result.get("isError"))

    text, failed = call("technas_run", {"directory": str(root), "media": str(photo), "message": "Ma facture"})
    assert not failed and json.loads(text)["response"]["citer"] == "local" and "\x1b" not in text
    text, failed = call("technas_run", {"directory": str(root), "message": "Celle-ci", "reply_to": "wamid.Z9"})
    assert not failed and json.loads(text)["response"]["actions"][0]["texte"] == "Vous répondez à wamid.Z9."
    text, failed = call("technas_run", {"directory": str(root), "location": "6.13,1.22"})
    assert not failed and json.loads(text)["response"]["actions"][0]["texte"] == "Noté : 6.13, 1.22."
    text, failed = call("technas_run", {"directory": str(root), "location": "ici"})
    assert failed and "--location is a latitude, a comma, a longitude" in text


def test_the_guide_tells_files_quotes_places_and_the_channel():
    out = _run(["guide"])[1]
    for said in ("@bot.on_media", "Bot(…, media=True)", "message.media_refused", ".quote(message)", "message.reply_to",
                 "message.location", "Channel.WHATSAPP", "--media", "--reply-to", "--location", "/media", "MediaError",
                 "15 minutes", "24 hours", "16 MB", "[image photo.jpg ·", "replying to"):
        assert said in out, said
    data = json.loads(_run(["guide", "--json"])[1])
    assert data["version"] == technas.__version__
    limits = {limit["name"]: limit["value"] for limit in data["limits"]}
    assert (limits["attachments"], limits["caption"], limits["quote"]) == (3, 1000, 200)
    members = {c["name"]: [m["name"] for m in c["members"]] for c in data["classes"]}
    assert {"on_media", "media", "test_media"} <= set(members["Bot"])
    assert {"channel", "media", "media_refused", "reply_to", "location"} <= set(members["Message"])
    assert {"image", "document", "audio", "video", "quote", "attachments", "quoted"} <= set(members["Reply"])
    assert {"kind", "mime", "size", "name", "expires_at", "expired", "download"} <= set(members["Media"])
    assert {"image", "document", "audio", "video", "attachments"} <= set(members["Say"]) and "quote" not in members["Say"]


def test_the_complete_model_reads_a_file_and_sends_two(tmp_path):
    root = tmp_path / "essai"
    assert _run(["init", str(root), "--more"])[0] == 0
    source = (root / "bot.py").read_text(encoding="utf-8")
    for shown in ("@bot.on_media", "media.download(", "except MediaError", ".quote(message)", "Reply.image(CATALOGUE_PICTURE",
                  ".document(PRICES_FILE, name=PRICES_NAME", "MediaRefused.TOO_LARGE", "message.location", "MediaKind.AUDIO",
                  "technas run . --media", "technas run . --location"):
        assert shown in source, shown
    assert "never media.url: it opens the file" in source and "(media.url" not in source and "—" not in source
    tests = (root / "test_bot.py").read_text(encoding="utf-8")
    for shown in ("bot.test_media(", "reply_to=", "location=(", "reply.attachments", ".reply.quoted"):
        assert shown in tests, shown
    photo = _photo(tmp_path)
    assert _lines(_run(["run", str(root), "--media", str(photo), "--message", "Ma facture"])[1])[:3] == [
        "Test › [image photo.jpg · 2.0 KB] Ma facture",
        # 0.13.0: a photo is a receipt the bot keeps at its own API; without CLE_API here, the person still gets an answer.
        "Bot › Je n'arrive pas à garder ce reçu pour le moment. Pouvez-vous le renvoyer dans un instant ?", "      replying to local"]


@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_0_8_0(name):
    text = (Path(__file__).resolve().parent.parent / name).read_text(encoding="utf-8")
    for said in ("@v0.13.0", "@bot.on_media", "media=True", "MediaKind.IMAGE", "MediaRefused.TOO_LARGE", "MediaError", ".quote(message)",
                 "message.reply_to", "message.location", "Channel.WHATSAPP", "bot.test_media(", "--media", "--reply-to",
                 "--location 6.13,1.22", "/media", "medias", "pip install technas"):
        assert said in text, f"{name}: {said}"
    for gone in ("—", "AWS", "Lambda", "Amazon"):
        assert gone not in text, f"{name}: {gone}"
