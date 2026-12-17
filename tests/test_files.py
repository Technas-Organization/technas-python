"""ctx.media.put (0.24.0): a file the bot makes, kept by Technas, and its https link."""

import ast
import io
import json
import threading
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from technas.bot import Bot, Context, Message, Reply, Say
from technas.files import (DEFAULT_TTL_DAYS, MAX_FILE_BYTES, MAX_TTL_DAYS, FileError, FileQuotaExceeded, Files,
                           FilesNotAvailable, FilesUnavailable, FileTooLarge, FileType, MemoryFiles, NoCreditsForFile,
                           StoredFile, UnsupportedFileType, _from_context)
from technas.functions import pack

MP3 = b"ID3\x04\x00" + b"\x00" * 100
OGG = b"OggS" + b"\x00" * 100
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 20
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 20


def test_put_gives_a_link_that_is_the_address():
    files = MemoryFiles(now=1_800_000_000)
    link = files.put(MP3, content_type=FileType.MP3)
    assert isinstance(link, str) and link.startswith("https://") and link.url == link
    assert link.size == len(MP3) and link.content_type == "audio/mpeg" and link.credits_charged == 2
    assert link.expires_at == datetime.fromtimestamp(1_800_000_000 + DEFAULT_TTL_DAYS * 86400, timezone.utc)
    assert files.stored == [link] and files.data_of(link) == MP3
    assert str(link) not in repr(link)                                # the link never shows in a log
    assert json.dumps({"url": link}) == json.dumps({"url": str(link)})


def test_the_link_goes_into_a_reply_and_a_say():
    link = MemoryFiles().put(MP3, content_type=FileType.MP3, ttl_days=7)
    assert Reply.audio(link).to_wire()["actions"][0]["url"] == str(link)
    assert Reply.image(MemoryFiles().put(PNG, content_type="image/png")).to_wire()["actions"][0]["genre"] == "image"
    assert Say("Voici l'écoute.").audio(link).to_wire()


@pytest.mark.parametrize("data, kind", [(MP3, FileType.MP3), (b"\xff\xfb\x90\x00" * 10, "audio/mpeg"), (OGG, FileType.OGG),
                                        (OGG, "audio/ogg; codecs=opus"), (PNG, FileType.PNG), (JPEG, FileType.JPEG),
                                        (bytearray(MP3), FileType.MP3), (memoryview(MP3), FileType.MP3)])
def test_the_types_taken(data, kind):
    assert MemoryFiles().put(data, content_type=kind).size == len(bytes(data))


@pytest.mark.parametrize("data, kind, error", [
    (MP3, "application/pdf", UnsupportedFileType), (MP3, "video/mp4", UnsupportedFileType), (MP3, None, UnsupportedFileType),
    (b"MZ\x90\x00" * 10, FileType.MP3, UnsupportedFileType), (PNG, FileType.JPEG, UnsupportedFileType),
    (b"", FileType.MP3, FileError), ("texte", FileType.MP3, FileError),
    (b"ID3" + b"\x00" * MAX_FILE_BYTES, FileType.MP3, FileTooLarge)])
def test_what_is_refused_before_the_network(data, kind, error):
    files = MemoryFiles()
    with pytest.raises(error):
        files.put(data, content_type=kind)
    assert files.stored == []


@pytest.mark.parametrize("days", [0, MAX_TTL_DAYS + 1, -1, 1.5, "3", True, None])
def test_a_wrong_lifetime_is_refused(days):
    with pytest.raises(FileError):
        MemoryFiles().put(MP3, content_type=FileType.MP3, ttl_days=days)


def test_the_closed_list_and_the_bounds():
    assert [t.value for t in FileType] == ["audio/mpeg", "audio/ogg", "image/png", "image/jpeg"]
    assert (MAX_FILE_BYTES, MAX_TTL_DAYS, DEFAULT_TTL_DAYS) == (5 * 1024 * 1024, 7, 3)
    big = MemoryFiles().put(b"ID3" + b"\x00" * (1024 * 1024), content_type=FileType.MP3)
    assert big.credits_charged == 4                                   # two credits a started megabyte


def test_outside_a_hosted_turn_ctx_media_says_so():
    files = _from_context(None)
    with pytest.raises(FilesNotAvailable) as said:
        files.put(MP3, content_type=FileType.MP3)
    assert "bot.test_files" in str(said.value)
    assert isinstance(_from_context({"url": "https://x", "jeton": 3}), Files)
    with pytest.raises(FilesNotAvailable):
        _from_context({"url": "https://x", "jeton": 3}).put(MP3, content_type=FileType.MP3)


def test_the_turns_played_here_share_the_files():
    bot = Bot("ecoute")

    @bot.on_message
    def answer(message: Message, ctx: Context) -> Reply:
        link = ctx.media.put(MP3, content_type=FileType.MP3, ttl_days=2)
        ctx.log("kept", link.size, link.credits_charged)       # never the link itself: it opens the file
        return Reply.audio(link)

    first, second = bot.test_message("a"), bot.test_message("b")
    assert [a.url for a in first.reply.attachments] == [bot.test_files.stored[0]]
    assert len(bot.test_files.stored) == 2 and second.reply.attachments[0].url != first.reply.attachments[0].url
    assert bot.test_files.data_of(bot.test_files.stored[1]) == MP3
    assert "https://" not in repr(bot.test_files.stored[0])
    bot.test_files.clear()
    assert bot.test_files.stored == []


class _Technas(BaseHTTPRequestHandler):
    seen = []
    answer = (200, {"url": "https://media.technas.fr/x/y?sig=1", "expires": "2026-12-20T10:00:00+00:00", "bytes": 105,
                    "content_type": "audio/mpeg", "credits_charged": 2})

    def do_POST(self):
        body = self.rfile.read(int(self.headers["content-length"]))
        type(self).seen.append((self.path, dict(self.headers), body))
        status, said = type(self).answer
        out = json.dumps(said).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@pytest.fixture
def technas():
    _Technas.seen = []
    server = HTTPServer(("127.0.0.1", 0), _Technas)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/fonctions/fichiers"
    server.shutdown()


def test_over_the_network_the_token_is_a_header_and_the_body_is_the_file(technas, monkeypatch):
    monkeypatch.setattr(_Technas, "answer", _Technas.answer)
    link = _from_context({"url": technas, "jeton": "le.jeton"}).put(MP3, content_type=FileType.MP3, ttl_days=5)
    (path, headers, body), = _Technas.seen
    assert path == "/fonctions/fichiers" and "jeton" not in path       # never in the address
    assert headers["Authorization"] == "Bearer le.jeton" and headers["Content-Type"] == "audio/mpeg"
    assert headers["X-Ttl-Days"] == "5" and body == MP3
    assert link == "https://media.technas.fr/x/y?sig=1" and link.credits_charged == 2
    assert link.expires_at == datetime(2026, 12, 20, 10, tzinfo=timezone.utc)


@pytest.mark.parametrize("status, code, error", [
    (402, "no_credits", NoCreditsForFile), (413, "file_too_large", FileTooLarge), (415, "unsupported_type", UnsupportedFileType),
    (429, "quota_exceeded", FileQuotaExceeded), (503, "unavailable", FilesUnavailable), (401, "unauthorized", FilesNotAvailable),
    (404, "not_found", FilesNotAvailable), (500, "", FilesUnavailable), (422, "invalid_request", FileError)])
def test_each_refusal_of_technas_is_its_own_error(technas, monkeypatch, status, code, error):
    monkeypatch.setattr(_Technas, "answer", (status, {"error": code, "message": "why"}))
    with pytest.raises(error) as said:
        _from_context({"url": technas, "jeton": "j"}).put(MP3, content_type=FileType.MP3)
    assert type(said.value) is error and (not code or said.value.code == code)


def test_an_answer_without_a_link_or_no_technas_at_all(technas, monkeypatch):
    monkeypatch.setattr(_Technas, "answer", (200, {"url": "http://pas-https"}))
    with pytest.raises(FilesUnavailable):
        _from_context({"url": technas, "jeton": "j"}).put(MP3, content_type=FileType.MP3)
    with pytest.raises(FilesUnavailable):
        _from_context({"url": "http://127.0.0.1:1/x", "jeton": "j"}).put(MP3, content_type=FileType.MP3)


def test_the_module_travels_with_the_bot_and_uses_the_standard_library_only(tmp_path):
    (tmp_path / "bot.py").write_text("from technas.bot import Bot\nbot = Bot('essai')\n@bot.on_message\n"
                                     "def a(message, ctx):\n    return 'ok'\nhandle = bot.handle\n")
    (tmp_path / "technas.json").write_text(json.dumps({"nom": "essai", "runtime": "python", "entree": "bot.py"}))
    assert "technas/files.py" in zipfile.ZipFile(io.BytesIO(pack(tmp_path, cache=False))).namelist()
    import importlib.util
    import technas.files
    tree = ast.parse(open(technas.files.__file__).read())
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and not n.level}

    def stdlib(name):
        origin = getattr(importlib.util.find_spec(name), "origin", None) or ""
        return "site-packages" not in origin and "technas" not in origin
    assert all(stdlib(n) for n in imported), imported


def test_a_stored_file_is_a_plain_str_for_everything_else():
    link = StoredFile("https://a/b", size=3, content_type="audio/mpeg", credits_charged=1)
    assert link == "https://a/b" and link.startswith("https://") and {link: 1}["https://a/b"] == 1
