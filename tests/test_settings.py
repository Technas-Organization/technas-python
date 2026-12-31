"""0.16.0: settings changed without deploying.

``Bot(…, settings=[Setting(…)])`` declares them in the manifest (``reglages``); Technas sends ``settings`` with
EVERY event; the code reads ``ctx.settings["images"]`` or ``ctx.settings.get("images", "noir_et_blanc")``. They
are written with ``technas settings set``, ``t.functions.settings``, ``PUT /v1/functions/{name}/settings`` and the
Console. A test on this machine takes ``settings=`` (``bot.test_message``) or ``--setting`` (``technas run``). No
test reaches a real network."""
from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any, List

import httpx
import pytest

import technas
from technas.bot import Bot, Context, Reply, Setting, SettingError, Settings
from technas.cli import main
from technas.functions import Function, FunctionSetting, Functions, FunctionsError, message_event, run_local

ROOT = Path(__file__).resolve().parents[1]
SECRET = "tps_test_pk_x.whsec_y"
IMAGES = Setting("images", choices=["noir_et_blanc", "couleur"], default="noir_et_blanc", description="Les images")

SETTINGS_BOT = '''from technas.bot import Bot, Context, Message, Reply, Setting

bot = Bot("anglais", settings=[Setting("images", choices=["noir_et_blanc", "couleur"], default="noir_et_blanc"),
                              Setting("questions", default=20), Setting("rappels", default=True)])


@bot.on_message
def answer(message: Message, ctx: Context) -> Reply:
    return Reply.text(f"{ctx.settings['images']} {ctx.settings.get('questions', 0)} {ctx.settings['rappels']}")


handle = bot.handle
'''


def _bot() -> Bot:
    bot = Bot("anglais", settings=[IMAGES, Setting("questions", default=20), Setting("rappels", default=True)])
    bot.on_message(lambda message, ctx: Reply.text(json.dumps(dict(ctx.settings), sort_keys=True)))
    bot.tool(etat_commande)
    return bot


def etat_commande(numero: str, ctx: Context) -> str:
    """L'état d'une commande, par son numéro."""
    return f"{numero}:{ctx.settings['images']}"


def _said(turn: Any) -> dict:
    return json.loads(turn.reply.texts[0])


# ── Declared ─────────────────────────────────────────────────────────────────────────────────

def test_the_manifest_carries_each_setting_in_the_words_of_technas():
    assert _bot().manifest()["reglages"] == [
        {"nom": "images", "type": "texte", "defaut": "noir_et_blanc", "choix": ["noir_et_blanc", "couleur"],
         "description": "Les images"},
        {"nom": "questions", "type": "nombre", "defaut": 20},
        {"nom": "rappels", "type": "booleen", "defaut": True}]
    plain = Bot("xx")
    plain.on_message(lambda message, ctx: "ok")
    assert "reglages" not in plain.manifest()


@pytest.mark.parametrize("build, said", [
    (lambda: Setting("Images", default="a"), "lowercase"),
    (lambda: Setting("images", default=["a"]), "default"),
    (lambda: Setting("images", default="sepia", choices=["a", "b"]), "not among its choices"),
    (lambda: Setting("images", default="a", choices="ab"), "is a list"),
    (lambda: Setting("images", default=True, choices=[True]), "True or False"),
    (lambda: Setting("images", default="a", choices=["a", 2]), "not a string"),
    (lambda: Setting("images", default="a", choices=["a", "a"]), "twice"),
    (lambda: Setting("images", default="a", choices=[]), "1 to"),
    (lambda: Setting("images", default="x" * 501), "default"),
    (lambda: Bot("bo", settings=[IMAGES, IMAGES]), "Two settings"),
    (lambda: Bot("bo", settings=IMAGES), "is a list"),
    (lambda: Bot("bo", settings=["images"]), "holds Setting"),
    (lambda: Bot("bo", settings=[Setting(f"s{i}", default=i) for i in range(21)]), "20 at most"),
])
def test_a_setting_declared_wrong_says_how_to_write_it(build, said):
    with pytest.raises(SettingError, match=said):
        build()


# ── Read ─────────────────────────────────────────────────────────────────────────────────────

def test_the_code_reads_the_defaults_then_the_values_given_in_a_test():
    bot = _bot()
    assert _said(bot.test_message("hi")) == {"images": "noir_et_blanc", "questions": 20, "rappels": True}
    assert _said(bot.test_message("hi", settings={"images": "couleur", "rappels": False})) == {
        "images": "couleur", "questions": 20, "rappels": False}
    assert bot.test_tool("etat_commande", numero="42", settings={"images": "couleur"}).content == "42:couleur"


@pytest.mark.parametrize("given, said", [({"inconnu": "x"}, "declares no setting 'inconnu'"),
                                         ({"images": "sepia"}, "does not allow 'sepia'"),
                                         ({"questions": "dix"}, "does not allow 'dix'"),
                                         ({"rappels": 1}, "does not allow 1"),
                                         ({"questions": True}, "does not allow True")])
def test_a_test_with_an_unknown_setting_or_a_value_not_allowed_raises(given, said):
    with pytest.raises(SettingError, match=said):
        _bot().test_message("hi", settings=given)


def test_every_local_test_takes_settings():
    bot = _bot()
    bot.on_due(lambda due, ctx: Reply.text(ctx.settings["images"]))
    assert bot.test_due({"job": 1}, settings={"images": "couleur"}).reply.texts == ("couleur",)


def test_handle_reads_what_technas_sends_and_completes_it_with_the_defaults():
    bot = _bot()
    sent = {"type": "whatsapp.message", "text": "x", "from": "1", "settings": {"images": "couleur", "inconnu": 1,
                                                                              "questions": "pas un nombre"}}
    said = json.loads(bot.handle(sent)["actions"][0]["texte"])
    # A value this version does not allow (or does not declare) gives the default: never an error at a person.
    assert said == {"images": "couleur", "questions": 20, "rappels": True}
    without = json.loads(bot.handle({"type": "whatsapp.message", "text": "x", "from": "1"})["actions"][0]["texte"])
    assert without == {"images": "noir_et_blanc", "questions": 20, "rappels": True}


def test_ctx_settings_is_read_only_and_an_undeclared_name_names_the_declared_ones():
    values = Settings({"images": "couleur"})
    assert values.get("autre", "d") == "d" and dict(values) == {"images": "couleur"}
    with pytest.raises(KeyError, match="declared: images"):
        values["autre"]
    with pytest.raises(TypeError):
        values["images"] = "x"   # type: ignore[index]


# ── technas run ──────────────────────────────────────────────────────────────────────────────

def _folder(tmp_path: Path) -> Path:
    root = tmp_path / "anglais"
    root.mkdir()
    (root / "technas.json").write_text('{"runtime": "python", "entree": "bot.py"}', encoding="utf-8")
    (root / "bot.py").write_text(SETTINGS_BOT, encoding="utf-8")
    return root


def test_run_local_sends_the_defaults_and_the_settings_given(tmp_path):
    root = _folder(tmp_path)
    assert run_local(root, message_event("hi")).response["actions"][0]["texte"] == "noir_et_blanc 20 True"
    run = run_local(root, message_event("hi"), settings={"images": "couleur", "questions": 5})
    assert run.response["actions"][0]["texte"] == "couleur 5 True"
    for wrong in ({"inconnu": 1}, {"images": "sepia"}):
        with pytest.raises(FunctionsError):
            run_local(root, message_event("hi"), settings=wrong)


def test_technas_run_takes_setting_typed_as_declared(tmp_path):
    root = _folder(tmp_path)
    out = io.StringIO()
    code = main(["run", str(root), "--message", "hi", "--raw", "--setting", "images=couleur", "--setting", "questions=7",
                 "--setting", "rappels=false"], stdout=out, stderr=io.StringIO())
    assert code == 0 and "couleur 7 False" in out.getvalue()
    err = io.StringIO()
    assert main(["run", str(root), "--message", "hi", "--setting", "images=sepia"], stdout=io.StringIO(), stderr=err) == 1
    assert "sepia" in err.getvalue()


# ── Written: t.functions.settings and technas settings ───────────────────────────────────────

WIRE = [{"name": "images", "type": "string", "choices": ["noir_et_blanc", "couleur"], "default": "noir_et_blanc",
         "description": "Les images", "value": "couleur", "set": True},
        {"name": "questions", "type": "number", "choices": None, "default": 20, "description": None, "value": 20,
         "set": False}]


def _functions(seen: List[httpx.Request], status: int = 200, payload: Any = None) -> Functions:
    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json=payload)
        return httpx.Response(200, json={"settings": WIRE})
    return Functions(SECRET, http_client=httpx.Client(transport=httpx.MockTransport(answer)))


def test_the_client_lists_sets_and_unsets_by_the_public_route():
    seen: List[httpx.Request] = []
    settings = _functions(seen).settings
    listed = settings.list("anglais")
    assert listed[0] == FunctionSetting(name="images", type="string", default="noir_et_blanc", value="couleur",
                                        choices=["noir_et_blanc", "couleur"], description="Les images", is_set=True)
    settings.set("anglais", "images", "couleur")
    settings.unset("anglais", "images")
    settings.put("anglais", {"questions": 10, "images": None})
    assert [(r.method, r.url.path) for r in seen] == [("GET", "/v1/functions/anglais/settings")] + [
        ("PUT", "/v1/functions/anglais/settings")] * 3
    assert [json.loads(r.content) for r in seen[1:]] == [{"values": {"images": "couleur"}}, {"values": {"images": None}},
                                                         {"values": {"questions": 10, "images": None}}]


@pytest.mark.parametrize("call", [lambda s: s.put("anglais", {}), lambda s: s.put("anglais", {"images": ["a"]}),
                                  lambda s: s.set("anglais", "images", None), lambda s: s.list("Mal nom")])
def test_the_client_refuses_before_sending(call):
    seen: List[httpx.Request] = []
    with pytest.raises(FunctionsError):
        call(_functions(seen).settings)
    assert seen == []


def test_the_defects_of_technas_come_back_as_invalid_function():
    seen: List[httpx.Request] = []
    refused = {"code": "invalid_function", "message": "The function has defects",
               "defects": ["images : \"sepia\" n'est pas permis (parmi \"noir_et_blanc\", \"couleur\")"]}
    with pytest.raises(FunctionsError) as error:
        _functions(seen, 422, refused).settings.set("anglais", "images", "sepia")
    assert error.value.code == "invalid_function" and "sepia" in error.value.defects[0]


def test_a_function_reads_its_settings_and_an_older_server_gives_none():
    assert Function.parse({"name": "a", "settings": WIRE}).settings[1].value == 20
    assert Function.parse({"name": "a"}).settings is None


def test_technas_settings_set_types_the_value_as_declared_and_list_shows_them():
    seen: List[httpx.Request] = []
    out = io.StringIO()
    assert main(["settings", "set", "anglais", "questions", "10"], functions=_functions(seen), stdout=out,
                stderr=io.StringIO()) == 0
    assert json.loads(seen[-1].content) == {"values": {"questions": 10}} and "no deploy" in out.getvalue()
    main(["settings", "set", "anglais", "images", "20"], functions=_functions(seen), stdout=io.StringIO(),
         stderr=io.StringIO())
    assert json.loads(seen[-1].content) == {"values": {"images": "20"}}       # a text stays a text
    main(["settings", "unset", "anglais", "images"], functions=_functions(seen), stdout=io.StringIO(),
         stderr=io.StringIO())
    assert json.loads(seen[-1].content) == {"values": {"images": None}}
    out = io.StringIO()
    assert main(["settings", "list", "anglais", "--json"], functions=_functions(seen), stdout=out,
                stderr=io.StringIO()) == 0
    assert json.loads(out.getvalue())["settings"][0]["value"] == "couleur"
    out = io.StringIO()
    main(["settings", "list", "anglais"], functions=_functions(seen), stdout=out, stderr=io.StringIO())
    assert 'images = "couleur"' in out.getvalue() and "questions = 20 (default)" in out.getvalue()


# ── Docs ─────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", ["README.md", "README.fr.md", "AGENTS.md", "llms.txt"])
def test_the_docs_tell_0_16_0(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    for said in ("Setting(\"images\"", "ctx.settings[\"images\"]", "ctx.settings.get(\"images\"", "technas settings set",
                 "technas settings unset", "technas settings list", "settings={\"images\": \"couleur\"}",
                 "--setting images=couleur", f"@v{technas.__version__}"):
        assert said in text, f"{name}: {said}"
    assert tuple(int(n) for n in technas.__version__.split(".")) >= (0, 16, 0)     # numbers: as text, "0.100.0" < "0.16.0"
