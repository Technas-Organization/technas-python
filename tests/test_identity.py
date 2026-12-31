"""0.45.0: ``t.identity`` and ``ctx.identity`` (Technas Identity), verifiable cards and the level report."""

import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

import technas
from technas import Technas
from technas.bot import Bot, Context, Reply, ReplyError, Report, ReportQuestion, SkillScore, TestMode, TestRun
from technas.identity import (Identity, IdentityError, IdentityNotAvailable, IdentityState, IdentityStatus,
                              IdentityUnavailable, IdentityVerification, MemoryIdentity, NoCreditsForIdentity,
                              _from_context)

KW = dict(family="niveau", name="Akossiwa KPODAR", big="B1", language="Anglais")
VERIFIED = {"verified": True, "state": "verifiee", "verification_id": "v-1", "name": "KPODAR Akossiwa Mawuénam",
            "since": "2026-12-20T10:00:00+00:00", "document": {"type": "id_card", "country": "TG"},
            "assurance": "substantial"}


def test_the_version():
    assert technas.__version__ == "0.101.0"


# ── The objects ──────────────────────────────────────────────────────────────

def test_a_verified_status_reads_as_objects():
    s = IdentityStatus.parse(VERIFIED)
    assert s.verified and s.state is IdentityState.VERIFIED and s.name == "KPODAR Akossiwa Mawuénam"
    assert s.since.year == 2026 and s.document.country == "TG" and not s.pending


def test_nobody_yet_is_not_verified_and_has_no_name():
    s = IdentityStatus.parse({"verified": False, "state": None})
    assert not s.verified and s.state is None and s.name is None


def test_a_started_verification_carries_its_link():
    v = IdentityVerification.parse({"verified": False, "state": "ouverte", "url": "https://x/v/abc",
                                    "expires_at": "2026-12-22T10:00:00+00:00"})
    assert v.url == "https://x/v/abc" and v.state is IdentityState.OPEN and v.state.pending


# ── t.identity, on a server ──────────────────────────────────────────────────

def _identity(handler):
    return Identity("tps_test_cle.secret", base_url="https://api.example.com",
                    http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_t_identity_starts_and_reads_with_the_secret_in_a_header():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(201, json={"verified": False, "state": "ouverte", "url": "https://x/v/1"})
        return httpx.Response(200, json=VERIFIED)

    ident = _identity(handler)
    v = ident.start(person="user-42", declared_name="  Awa   Mensah ", country="tg")
    assert v.url == "https://x/v/1"
    assert json.loads(seen[0].content) == {"person": "user-42", "declared_name": "Awa Mensah", "country": "TG"}
    assert ident.status(person="user-42").verified
    assert seen[1].url.params["person"] == "user-42"
    assert all("tps_test_" not in str(r.url) for r in seen)
    assert all(r.headers.get("authorization", "").startswith("Bearer ") for r in seen)


@pytest.mark.parametrize("person", ["", "a b", "x" * 129, "awa/1"])
def test_a_wrong_person_is_refused_before_the_network(person):
    ident = _identity(lambda r: pytest.fail("no request"))
    with pytest.raises((IdentityError, ValueError)):
        ident.status(person=person)


def test_the_product_is_on_the_client():
    assert "identity" in [n for n, v in vars(Technas).items() if isinstance(v, property)]


# ── ctx.identity, in a hosted bot ────────────────────────────────────────────

class _Hub(BaseHTTPRequestHandler):
    answers = {}

    def do_POST(self):  # noqa: N802
        size = int(self.headers.get("Content-Length") or 0)
        _Hub.last = (self.path, self.headers.get("Authorization"), json.loads(self.rfile.read(size) or b"{}"))
        status, body = _Hub.answers[self.path.rsplit("/", 1)[-1]]
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


@pytest.fixture()
def hub():
    server = HTTPServer(("127.0.0.1", 0), _Hub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/fonctions/identite"
    server.shutdown()


def test_ctx_identity_goes_to_technas_with_the_token_of_the_turn(hub):
    _Hub.answers = {"start": (201, {"verified": False, "state": "ouverte", "url": "https://x/v/2"}),
                    "status": (200, VERIFIED)}
    person = _from_context({"url": hub, "jeton": "jeton-du-tour"})
    assert person.start("Awa Mensah").url == "https://x/v/2"
    assert _Hub.last == ("/fonctions/identite/start", "Bearer jeton-du-tour", {"declared_name": "Awa Mensah"})
    assert person.status().name == "KPODAR Akossiwa Mawuénam"


@pytest.mark.parametrize("status, code, kind", [
    (403, "not_available", IdentityNotAvailable), (402, "insufficient_credits", NoCreditsForIdentity),
    (503, "identity_unavailable", IdentityUnavailable), (422, "invalid_request", IdentityError)])
def test_ctx_identity_errors_are_typed(hub, status, code, kind):
    _Hub.answers = {"status": (status, {"code": code, "message": "non"})}
    with pytest.raises(kind):
        _from_context({"url": hub, "jeton": "j"}).status()


def test_without_the_envelope_ctx_identity_says_why():
    with pytest.raises(IdentityNotAvailable):
        _from_context(None).status()


def test_the_test_double_moves_like_the_provider():
    bot = Bot("identite_essai")

    @bot.on_message
    def handle(message, ctx):
        s = ctx.identity.status()
        if s.verified:
            return Reply.text(f"Vérifiée : {s.name}")
        return Reply.text(ctx.identity.start("Awa Mensah").url or "en cours")

    assert bot.test_message("salut").reply.texts == (MemoryIdentity.LINK,)
    assert bot.test_identity.started == ["Awa Mensah"]
    bot.test_identity.verify("MENSAH Awa")
    assert bot.test_message("salut").reply.texts == ("Vérifiée : MENSAH Awa",)
    bot.test_identity.closed = True
    with pytest.raises(IdentityNotAvailable):
        Context.local(identity=bot.test_identity).identity.status()


# ── Verifiable cards and the level report ────────────────────────────────────

def test_a_verifiable_card_asks_for_the_qr_and_names_its_language():
    wire = Reply.card("kente-vertical", **KW, verifiable=True, ui_language="en").to_wire()["actions"][0]
    assert wire["verifiable"] is True and wire["langue_interface"] == "en"
    assert "verifiable" not in Reply.card("kente-vertical", **KW).to_wire()["actions"][0]
    with pytest.raises(ReplyError):
        Reply.card("kente-vertical", **KW, ui_language="ee")


def test_a_report_goes_out_as_the_hub_reads_it():
    reply = Reply.report("kente", name="Akossiwa KPODAR", big="B1", language="Anglais",
                         questions=[ReportQuestion(1, "Écoute", True, 41.6), ReportQuestion(2, "Grammaire", False)],
                         total_seconds=120, on=date(2026, 12, 21), ui_language="fr", file_name="niveau.pdf")
    wire = reply.to_wire()["actions"][0]
    assert wire["type"] == "rapport" and wire["style"] == "kente" and wire["estime"] is True
    assert wire["questions"] == [[1, "Écoute", True, 42], [2, "Grammaire", False, None]]
    assert wire["temps_total_s"] == 120 and wire["verifiable"] is True and wire["fichier"] == "niveau.pdf"
    assert wire["date"] == "2026-12-21" and isinstance(reply.reports[0], Report)


@pytest.mark.parametrize("question", [
    dict(number=0, skill="Écoute", correct=True), dict(number=1, skill="", correct=True),
    dict(number=1, skill="x" * 41, correct=True), dict(number=1, skill="Écoute", correct="oui"),
    dict(number=1, skill="Écoute", correct=True, seconds=-1), dict(number=1, skill="TOEIC", correct=True)])
def test_a_wrong_report_line_raises(question):
    with pytest.raises(ReplyError):
        ReportQuestion(**question)


def test_a_report_line_carries_its_topic_only_when_given():
    assert ReportQuestion(3, "Lecture", True, 12, topic="Logement").to_wire() == [3, "Lecture", True, 12, "Logement"]
    assert ReportQuestion(3, "Lecture", True).to_wire() == [3, "Lecture", True, None]
    for topic in ("", "x" * 41, "certifié"):
        with pytest.raises(ReplyError):
            ReportQuestion(1, "Lecture", True, topic=topic)


def test_a_report_never_says_certified():
    with pytest.raises(ReplyError):
        Reply.report("kente", name="Awa", big="B1 certifié", language="Anglais",
                     questions=[ReportQuestion(1, "Écoute", True)])


# ── The test run joined to a card or a report ────────────────────────────────

RUN = TestRun(TestMode.WRITTEN, 20, total_seconds=540.5, skills=[SkillScore("Écoute", 7, 10),
                                                                    SkillScore("Grammaire", 10, 10)],
              read_receipts=True)
RUN_WIRE = {"mode": "ecrit", "questions": 20, "temps_total_s": 540,
            "competences": [["Écoute", 7, 10], ["Grammaire", 10, 10]], "lecture": True}


def test_a_card_carries_its_test_run():
    wire = Reply.card("kente-vertical", **KW, verifiable=True, run=RUN).to_wire()["actions"][0]
    assert wire["deroule"] == RUN_WIRE
    assert "deroule" not in Reply.card("kente-vertical", **KW, verifiable=True).to_wire()["actions"][0]


def test_a_report_carries_its_test_run():
    def report(**kw):
        return Reply.report("kente", name="Awa", big="B1", language="Anglais",
                            questions=[ReportQuestion(1, "Écoute", True, 12)], **kw).to_wire()["actions"][0]
    assert report(run=RUN)["deroule"] == RUN_WIRE
    assert "deroule" not in report()
    bare = report(run=TestRun("appel", 1))
    assert bare["deroule"] == {"mode": "appel", "questions": 1, "temps_total_s": None, "competences": [],
                               "lecture": None}
    assert report(run=TestRun(TestMode.LISTENING, 3, 41.5, read_receipts=False))["deroule"]["temps_total_s"] == 42
    assert report(run=TestRun(TestMode.LISTENING, 3, 42.5))["deroule"]["temps_total_s"] == 42  # to the even one


@pytest.mark.parametrize("skill", [
    dict(name="", correct=1, asked=1), dict(name="x" * 41, correct=1, asked=1), dict(name="Écoute", correct=-1, asked=1),
    dict(name="Écoute", correct=3, asked=2), dict(name="Écoute", correct=0, asked=0),
    dict(name="Écoute", correct=True, asked=1), dict(name="Écoute", correct=1.0, asked=2),
    dict(name="Niveau TOEIC", correct=1, asked=1), dict(name="Diplôme", correct=1, asked=1)])
def test_a_wrong_skill_score_raises(skill):
    with pytest.raises(ReplyError):
        SkillScore(**skill)


@pytest.mark.parametrize("run", [
    dict(mode="oral", questions=1), dict(mode=TestMode.CALL, questions=0), dict(mode=TestMode.CALL, questions=201),
    dict(mode=TestMode.CALL, questions=True), dict(mode=TestMode.CALL, questions=2.0),
    dict(mode=TestMode.CALL, questions=1, total_seconds=-1), dict(mode=TestMode.CALL, questions=1, total_seconds="9"),
    dict(mode=TestMode.CALL, questions=1, skills=[("Écoute", 1, 1)]),
    dict(mode=TestMode.CALL, questions=1, skills=[SkillScore(f"S{i}", 1, 1) for i in range(9)]),
    dict(mode=TestMode.CALL, questions=1, read_receipts="oui")])
def test_a_wrong_test_run_raises(run):
    with pytest.raises(ReplyError):
        TestRun(**run)


def test_a_run_is_a_test_run_object():
    with pytest.raises(ReplyError):
        Reply.card("kente-vertical", **KW, run=RUN_WIRE)
    with pytest.raises(ReplyError):
        Reply.report("kente", name="Awa", big="B1", language="Anglais",
                     questions=[ReportQuestion(1, "Écoute", True)], run=RUN_WIRE)
