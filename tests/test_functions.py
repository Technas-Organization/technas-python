"""``t.functions``: exact routes and verbs, the key, the bodies, the archive, and the errors the server returns."""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Callable, List

import httpx
import pytest

from technas import Technas
from technas.functions import (Function, Functions, FunctionsError, FunctionVersion, Invocation, Log, message_event,
                               pack, read_manifest)
from technas import functions as functions_module
from technas.whatsapp import ai_with_functions, reply_with_function

SECRET = "tps_test_pk_demo12345678.whsec_demo"
NAME = "suivi_commande"
MANIFEST = {
    "nom": NAME, "runtime": "python", "entree": "bot.py",
    "evenements": ["whatsapp.message", "connector.tool"],
    "outils": [{"nom": "etat_commande", "description": "L'état d'une commande.",
                "parametres": {"type": "object", "properties": {"numero": {"type": "string"}}}}],
    "delai_s": 3, "memoire_mo": 128, "reseau": ["api.exemple.com"], "repli": "Un instant, je reviens vers vous.",
}
FUNCTION = {
    "name": NAME, "runtime": "python", "version": 3, "events": ["whatsapp.message", "connector.tool"],
    "tools": ["etat_commande"], "timeout_s": 3, "memory_mb": 128, "fallback": "Un instant, je reviens vers vous.",
    "updated_at": 1797000000,
    "versions": [{"version": 3, "digest": "abc123", "created_at": 1797000000, "active": True},
                 {"version": 2, "digest": "def456", "created_at": 1796000000, "active": False}],
    "secrets": ["CLE_API"], "a_field_from_the_future": True,
}


def _client(answer: Callable[[httpx.Request], httpx.Response], seen: List[httpx.Request]) -> Technas:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)
    return Technas(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def _ok(payload: Any) -> Callable[[httpx.Request], httpx.Response]:
    return lambda _request: httpx.Response(200, json=payload)


def _body(request: httpx.Request) -> Any:
    return json.loads(request.content)


def _folder(tmp_path: Path, manifest: Any = MANIFEST, **files: str) -> Path:
    root = tmp_path / "bot"
    root.mkdir()
    (root / "technas.json").write_text(json.dumps(manifest), encoding="utf-8")
    (root / "bot.py").write_text("def handle(event, ctx):\n    return {'actions': []}\n", encoding="utf-8")
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def _names(archive: bytes) -> List[str]:
    return zipfile.ZipFile(io.BytesIO(archive)).namelist()


# ── deploy: the manifest, the archive, the call ──────────────────────────────────────────────

def test_deploy_puts_the_manifest_as_written_and_the_zip_in_base64(tmp_path):
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    root = _folder(tmp_path, **{"lib/util.py": "X = 1\n"})
    fn = t.functions.deploy(root)
    assert isinstance(fn, Function)
    assert (fn.name, fn.runtime, fn.version, fn.tools, fn.timeout_s, fn.memory_mb) == (NAME, "python", 3, ["etat_commande"], 3, 128)
    assert fn.fallback == "Un instant, je reviens vers vous." and fn.updated_at == 1797000000 and fn.secrets == ["CLE_API"]
    assert fn.versions == [FunctionVersion(3, "abc123", 1797000000, True), FunctionVersion(2, "def456", 1796000000, False)]
    (request,) = seen
    assert (request.method, request.url.path) == ("PUT", f"/v1/functions/{NAME}")
    assert str(request.url).startswith("https://pay-api.technas.fr/")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"
    assert request.headers["content-type"] == "application/json"
    body = _body(request)
    assert set(body) == {"manifest", "archive"} and body["manifest"] == MANIFEST
    archive = zipfile.ZipFile(io.BytesIO(base64.b64decode(body["archive"])))
    assert archive.namelist() == ["bot.py", "lib/util.py", "technas.json"]
    assert archive.read("lib/util.py") == b"X = 1\n"


def test_deploy_waits_sixty_seconds_and_the_other_calls_do_not(tmp_path):
    waits = []

    class Recorder(httpx.Client):
        def request(self, method, url, **kwargs):  # type: ignore[override]
            waits.append((method, kwargs.get("timeout")))
            return httpx.Response(200, json=FUNCTION, request=httpx.Request(method, url))

    functions = Functions(SECRET, http_client=Recorder())
    functions.deploy(_folder(tmp_path))
    functions.get(NAME)
    assert waits == [("PUT", 60.0), ("GET", None)]


def test_the_archive_leaves_out_what_must_not_leave_and_keeps_node_modules(tmp_path):
    root = _folder(tmp_path, **{
        ".git/config": "x", ".git/objects/ab/cd": "x", "__pycache__/bot.cpython-312.pyc": "x", "lib/__pycache__/u.pyc": "x",
        ".venv/lib/site.py": "x", "venv/bin/python": "x", ".env": "CLE=secret", ".env.local": "CLE=secret",
        "conf/.env.production": "CLE=secret", "old.pyc": "x", ".DS_Store": "x", "lib/.DS_Store": "x",
        "node_modules/left-pad/index.js": "module.exports = 1;\n", "lib/util.py": "X = 1\n", "environment.py": "Y = 2\n",
    })
    os.symlink(root / ".env", root / "link_to_env")
    names = _names(pack(root))
    assert names == ["bot.py", "environment.py", "lib/util.py", "node_modules/left-pad/index.js", "technas.json"]
    assert b"CLE=secret" not in pack(root)


def test_the_same_folder_always_gives_the_same_archive(tmp_path):
    root = _folder(tmp_path, **{"lib/util.py": "X = 1\n"})
    first = pack(root)
    os.utime(root / "bot.py", (1, 1))
    assert pack(root) == first


@pytest.mark.parametrize("change, expected", [
    ({"nom": "Suivi-Commande"}, "`nom`"),
    ({"nom": "x"}, "`nom`"),
    ({"runtime": "ruby"}, "`runtime`"),
    ({"entree": ""}, "`entree`"),
    ({"entree": "../bot.py"}, "`entree`"),
    ({"entree": "absent.py"}, "absent.py is not in the folder"),
    ({"evenements": ["sms.message"]}, "`evenements`"),
    ({"evenements": []}, "`evenements`"),
    ({"outils": [{"nom": "Etat", "description": "x"}]}, "`outils[0].nom`"),
    ({"outils": [{"nom": "etat", "description": ""}]}, "`outils[0].description`"),
    ({"outils": [{"nom": "etat", "description": "x", "parametres": []}]}, "`outils[0].parametres`"),
    ({"delai_s": 7}, "`delai_s`"),
    ({"delai_s": 0}, "`delai_s`"),
    ({"memoire_mo": 256}, "`memoire_mo`"),
    ({"reseau": ["https://api.exemple.com/v1"]}, "`reseau`"),
    ({"repli": 3}, "`repli`"),
])
def test_a_wrong_manifest_is_refused_before_any_call(tmp_path, change, expected):
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    root = _folder(tmp_path, {**MANIFEST, **change})
    with pytest.raises(FunctionsError) as caught:
        t.functions.deploy(root)
    error = caught.value
    assert (error.code, error.status) == ("invalid_function", 0)
    assert any(expected in d for d in error.defects), error.defects
    assert seen == []


def test_every_defect_of_the_manifest_is_listed_at_once(tmp_path):
    root = _folder(tmp_path, {"nom": "X", "runtime": "php", "delai_s": 60})
    with pytest.raises(FunctionsError) as caught:
        read_manifest(root)
    assert len(caught.value.defects) == 4


def test_the_defaults_are_left_to_the_server(tmp_path):
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    short = {"nom": NAME, "runtime": "python", "entree": "bot.py"}
    t.functions.deploy(_folder(tmp_path, short))
    assert _body(seen[0])["manifest"] == short


def test_a_missing_or_unreadable_manifest_is_refused_before_any_call(tmp_path):
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    (tmp_path / "empty").mkdir()
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "technas.json").write_text("{nom:", encoding="utf-8")
    (tmp_path / "list").mkdir()
    (tmp_path / "list" / "technas.json").write_text("[]", encoding="utf-8")
    for folder, word in (("empty", "missing"), ("broken", "not valid JSON"), ("list", "JSON object"), ("nowhere", "not a folder")):
        with pytest.raises(FunctionsError) as caught:
            t.functions.deploy(tmp_path / folder)
        assert caught.value.code == "invalid_function" and word in caught.value.defects[0]
    assert seen == []


def test_more_than_5000_files_is_refused_before_any_call(tmp_path, monkeypatch):
    assert functions_module.MAX_FILES == 5000
    monkeypatch.setattr(functions_module, "MAX_FILES", 200)     # the same rule, without writing 5,000 files
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    root = _folder(tmp_path, **{f"data/f{i}.txt": "x" for i in range(199)})   # 199 + technas.json + bot.py = 201
    with pytest.raises(FunctionsError) as caught:
        t.functions.deploy(root)
    assert caught.value.code == "invalid_function" and "201 files, 200 at most" in caught.value.defects[0]
    assert seen == []
    (root / "data" / "f0.txt").unlink()
    assert len(_names(pack(root))) == 200


def test_an_archive_over_10_mb_is_refused_before_any_call(tmp_path):
    assert functions_module.MAX_ARCHIVE_BYTES == 10 * 1024 * 1024
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    root = _folder(tmp_path)
    (root / "model.bin").write_bytes(os.urandom(10 * 1024 * 1024 + 1))   # random bytes do not compress
    with pytest.raises(FunctionsError) as caught:
        t.functions.deploy(root)
    assert caught.value.code == "invalid_function" and "10 MB at most" in caught.value.defects[0]
    assert seen == []


def test_more_than_50_mb_once_unzipped_is_refused_before_any_call(tmp_path, monkeypatch):
    assert functions_module.MAX_UNPACKED_BYTES == 50 * 1024 * 1024
    monkeypatch.setattr(functions_module, "MAX_UNPACKED_BYTES", 1024 * 1024)
    root = _folder(tmp_path, **{"zeros.txt": "0" * (1024 * 1024 + 1)})   # compresses to almost nothing
    with pytest.raises(FunctionsError) as caught:
        pack(root)
    assert "once unzipped" in caught.value.defects[0]


def test_a_function_refused_by_the_server_exposes_its_defects(tmp_path):
    defects = ["`entree` : `bot.py` n'exporte pas `handle`", "5 fonctions au plus par compte"]
    t = _client(lambda _r: httpx.Response(422, json={"code": "invalid_function", "message": "Function refused", "defects": defects}), [])
    with pytest.raises(FunctionsError) as caught:
        t.functions.deploy(_folder(tmp_path))
    error = caught.value
    assert (error.code, error.status, error.defects, error.retryable) == ("invalid_function", 422, defects, False)


# ── The other calls ──────────────────────────────────────────────────────────────────────────

def test_list_reads_the_functions():
    seen: List[httpx.Request] = []
    t = _client(_ok({"functions": [FUNCTION, {"name": "autre"}]}), seen)
    found = t.functions.list()
    assert [f.name for f in found] == [NAME, "autre"] and found[1] == Function(name="autre")
    (request,) = seen
    assert (request.method, request.url.path, request.content) == ("GET", "/v1/functions", b"")
    assert request.headers["authorization"] == "Bearer pk_demo12345678"


def test_get_reads_one_function():
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    assert t.functions.get(NAME).versions[0].active is True
    assert (seen[0].method, seen[0].url.path) == ("GET", f"/v1/functions/{NAME}")


def test_rollback_without_version_goes_to_the_previous_one_and_with_a_version_names_it():
    seen: List[httpx.Request] = []
    t = _client(_ok({**FUNCTION, "version": 2}), seen)
    assert t.functions.rollback(NAME).version == 2
    t.functions.rollback(NAME, 2)
    assert [(r.method, r.url.path) for r in seen] == [("POST", f"/v1/functions/{NAME}/rollback")] * 2
    assert [_body(r) for r in seen] == [{}, {"version": 2}]
    with pytest.raises(FunctionsError) as caught:
        t.functions.rollback(NAME, 0)
    assert caught.value.code == "invalid_request" and len(seen) == 2


def test_remove_deletes_the_function():
    seen: List[httpx.Request] = []
    t = _client(_ok({"removed": True}), seen)
    assert t.functions.remove(NAME) is True
    assert (seen[0].method, seen[0].url.path, seen[0].content) == ("DELETE", f"/v1/functions/{NAME}", b"")


def test_secrets_put_sets_and_removes_and_only_names_come_back():
    seen: List[httpx.Request] = []
    t = _client(_ok({"secrets": ["CLE_API"]}), seen)
    assert t.functions.secrets.put(NAME, {"CLE_API": "sk_tres_secret", "ANCIENNE": None}) == ["CLE_API"]
    (request,) = seen
    assert (request.method, request.url.path) == ("PUT", f"/v1/functions/{NAME}/secrets")
    assert _body(request) == {"values": {"CLE_API": "sk_tres_secret", "ANCIENNE": None}}


@pytest.mark.parametrize("values", [{}, {"CLE": 3}, {"": "x"}, "CLE=x"])
def test_secrets_put_refuses_wrong_values_without_quoting_them(values):
    seen: List[httpx.Request] = []
    t = _client(_ok({"secrets": []}), seen)
    with pytest.raises(FunctionsError) as caught:
        t.functions.secrets.put(NAME, values)
    assert (caught.value.code, caught.value.status) == ("invalid_request", 0) and seen == []


def test_logs_reads_the_last_runs():
    seen: List[httpx.Request] = []
    line = {"at": 1797000100, "version": 3, "event": "whatsapp.message", "outcome": "timeout", "ms": 3000, "lines": "message 42\n"}
    t = _client(_ok({"logs": [line]}), seen)
    assert t.functions.logs(NAME) == [Log(1797000100, 3, "whatsapp.message", "timeout", 3000, "message 42\n")]
    t.functions.logs(NAME, limit=5)
    assert [(r.method, r.url.path, r.url.query) for r in seen] == [
        ("GET", f"/v1/functions/{NAME}/logs", b"limit=20"), ("GET", f"/v1/functions/{NAME}/logs", b"limit=5")]
    with pytest.raises(FunctionsError):
        t.functions.logs(NAME, limit=0)
    assert len(seen) == 2


def test_invoke_sends_the_event_and_reads_the_answer_even_when_the_code_fails():
    seen: List[httpx.Request] = []
    answer = {"actions": [{"type": "texte", "texte": "Commande 42 : en préparation."}]}
    t = _client(_ok({"ok": True, "outcome": "ok", "version": 3, "ms": 41, "response": answer, "logs": "message 42\n"}), seen)
    run = t.functions.invoke(NAME, message_event("42"))
    assert run == Invocation(True, "ok", 3, 41, answer, "message 42\n")
    (request,) = seen
    assert (request.method, request.url.path) == ("POST", f"/v1/functions/{NAME}/invoke")
    assert _body(request) == {"event": {"type": "whatsapp.message", "text": "42", "from": "22890000000", "name": "Test"}}

    crashed = _client(_ok({"ok": False, "outcome": "crash", "version": 3, "ms": 12, "response": None, "logs": "KeyError"}), [])
    run = crashed.functions.invoke(NAME, {"type": "connector.tool", "outil": "etat_commande", "arguments": {}, "from": "228"})
    assert (run.ok, run.outcome, run.response, run.logs) == (False, "crash", None, "KeyError")
    with pytest.raises(FunctionsError):
        t.functions.invoke(NAME, {"text": "no type"})   # type: ignore[arg-type]
    assert len(seen) == 1


@pytest.mark.parametrize("name", ["Suivi", "a", "suivi-commande", "../lines", "x" * 33, "", None, 42])
def test_a_wrong_name_never_reaches_a_url(name):
    seen: List[httpx.Request] = []
    t = _client(_ok(FUNCTION), seen)
    for call in (lambda: t.functions.get(name), lambda: t.functions.rollback(name), lambda: t.functions.remove(name),
                 lambda: t.functions.logs(name), lambda: t.functions.invoke(name, message_event("x")),
                 lambda: t.functions.secrets.put(name, {"A": "b"})):
        with pytest.raises(FunctionsError) as caught:
            call()
        assert (caught.value.code, caught.value.status) == ("not_found", 0)
    assert seen == []


@pytest.mark.parametrize("status, code, retryable", [
    (404, "not_found", False), (503, "unavailable", True), (422, "invalid_request", False), (429, "rate_limited", True),
    (401, "invalid_api_key", False),
])
def test_the_errors_of_the_server_keep_their_code(status, code, retryable):
    t = _client(lambda _r: httpx.Response(status, json={"code": code, "message": "No"}), [])
    with pytest.raises(FunctionsError) as caught:
        t.functions.get(NAME)
    assert (caught.value.code, caught.value.status, caught.value.retryable) == (code, status, retryable)


def test_an_answer_that_is_not_ours_and_a_network_failure():
    t = _client(lambda _r: httpx.Response(502, text="<html>Bad gateway</html>"), [])
    with pytest.raises(FunctionsError) as caught:
        t.functions.list()
    assert (caught.value.code, caught.value.status, caught.value.retryable) == ("unavailable", 502, True)

    def down(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")
    with pytest.raises(FunctionsError) as caught:
        _client(down, []).functions.list()
    assert (caught.value.code, caught.value.status) == ("unavailable", 0)


def test_the_secret_is_read_from_the_environment_and_never_quoted(monkeypatch):
    seen: List[httpx.Request] = []
    http = httpx.Client(transport=httpx.MockTransport(lambda r: (seen.append(r), httpx.Response(200, json={"functions": []}))[1]))
    monkeypatch.delenv("TECHNAS_PAY_SECRET", raising=False)
    monkeypatch.setenv("TECHNAS_SECRET", SECRET)
    functions = Functions(http_client=http)
    assert functions.list() == [] and functions.test_mode is True
    assert seen[0].headers["authorization"] == "Bearer pk_demo12345678"
    monkeypatch.setenv("TECHNAS_SECRET", "not-a-secret-value")
    with pytest.raises(FunctionsError) as caught:
        Functions(http_client=http).list()
    assert caught.value.code == "invalid_secret" and "not-a-secret-value" not in str(caught.value)
    assert SECRET not in repr(functions) and "demo" not in repr(Technas(SECRET).functions)


def test_functions_alone_loads_no_other_product():
    code = ("import sys; from technas import Technas; t = Technas('tps_test_pk_x.whsec_y'); t.functions; "
            "print(sorted(m for m in sys.modules if m.startswith('technas')))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert "technas.functions" in out
    for other in ("technas_pay", "technas_accounts", "technas.whatsapp", "technas.llm", "technas.speech"):
        assert f"'{other}'" not in out


# ── The two actions to put in a flow ─────────────────────────────────────────────────────────

def test_the_two_flow_actions():
    assert reply_with_function(NAME) == {"type": "ia", "fonction": NAME}
    assert ai_with_functions(NAME, "stock") == {"type": "ia", "fonctions": [NAME, "stock"]}


# ── the note of a version ────────────────────────────────────────────────────────────────────

def test_deploy_sends_the_note_and_a_version_gives_it_back(tmp_path):
    noted = {**FUNCTION, "versions": [{**FUNCTION["versions"][0], "note": "Fixes the price."}, *FUNCTION["versions"][1:]]}
    seen: List[httpx.Request] = []
    fn = _client(_ok(noted), seen).functions.deploy(_folder(tmp_path), note="  Fixes the price. ")
    assert _body(seen[0])["note"] == "Fixes the price."
    assert [v.note for v in fn.versions] == ["Fixes the price.", None]


@pytest.mark.parametrize("note", ["x" * 501, 5, "a\x00b"])
def test_a_wrong_note_is_refused_before_anything_is_sent(tmp_path, note):
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError) as refused:
        _client(_ok(FUNCTION), seen).functions.deploy(_folder(tmp_path), note=note)
    assert refused.value.code == "invalid_request" and "500" in str(refused.value) and not seen


def test_a_blank_note_is_not_sent(tmp_path):
    seen: List[httpx.Request] = []
    _client(_ok(FUNCTION), seen).functions.deploy(_folder(tmp_path), note="   ")
    assert "note" not in _body(seen[0])
