"""``technas login <code>``: the code of the Console for a key of this machine, kept at 600.

No network: Technas is a ``httpx.MockTransport`` that plays the gateway (a code works once, six tries
a minute). The folder of the key is a temporary one (``conftest.no_login_of_this_machine``).
"""

from __future__ import annotations

import io
import json
import os
import stat
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
import pytest

from technas import Technas, login
from technas.cli import main
from technas.functions import Functions, FunctionsError
from technas.login import LoginError, SecretSource, Session

CODE = "4821-7391-0264"
SECRET = "tps_test_pk_machine.ws_avis"
ENV_SECRET = "tps_test_pk_env.ws_env"


class Gateway:
    """What pay-api answers to ``/v1/cli/login`` and ``/v1/cli/logout``."""

    def __init__(self) -> None:
        self.codes = {CODE.replace("-", ""): SECRET}
        self.seen: List[Tuple[str, str, Dict[str, Any], Dict[str, str]]] = []
        self.tries = 0
        self.limit = 6
        self.revoked: List[str] = []
        self.logout_answer: Optional[Tuple[int, Dict[str, Any]]] = None
        self.functions: List[Dict[str, Any]] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else {}
        if self.down:
            raise httpx.ConnectError(f"could not reach {request.url} with {request.content!r}")
        self.seen.append((request.method, str(request.url), body, dict(request.headers)))
        if request.url.path == "/v1/cli/login":
            self.tries += 1
            if self.tries > self.limit:
                return httpx.Response(429, json={"code": "rate_limited", "message": "Too many attempts", "retry_after": 60})
            secret = self.codes.pop(body.get("code"), None)
            if secret is None:
                return httpx.Response(400, json={"code": "invalid_code", "message": "This code is wrong, expired or already used."})
            return httpx.Response(200, json={"secret": secret, "key_id": "k-1", "mode": "test", "device": body.get("machine"),
                                             "app": {"id": "a-1", "name": "Ma boutique"}, "account": "Kola SARL"})
        if request.url.path == "/v1/cli/logout":
            if self.logout_answer:
                return httpx.Response(self.logout_answer[0], json=self.logout_answer[1])
            self.revoked.append(request.headers["authorization"])
            return httpx.Response(200, json={"id": "k-1", "active": False})
        if request.url.path == "/v1/functions":
            return httpx.Response(200, json={"functions": self.functions})
        return httpx.Response(404, json={"code": "not_found", "message": "Not found"})


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> Gateway:
    played = Gateway()
    real = httpx.Client

    def client(*args: Any, **options: Any) -> httpx.Client:
        options.setdefault("transport", httpx.MockTransport(played))
        return real(*args, **options)

    monkeypatch.setattr(login.httpx, "Client", client)
    for name in login.SECRET_ENVS:
        monkeypatch.delenv(name, raising=False)
    return played


def run(*argv: str) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    return main(list(argv), stdout=out, stderr=err, plain=True), out.getvalue(), err.getvalue()


def mode_of(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


# ── The exchange ─────────────────────────────────────────────────────────────────────────────

def test_login_keeps_a_new_key_readable_by_the_person_alone(gateway: Gateway) -> None:
    code, out, err = run("login", CODE, "--device", "laptop of Ama")
    assert code == 0 and err == ""
    assert "Connected to Ma boutique (test), account Kola SARL" in out and "laptop of Ama" in out
    # Neither the code nor the key is printed.
    for hidden in (CODE, CODE.replace("-", ""), SECRET, "pk_machine"):
        assert hidden not in out
    path = login.credentials_path()
    assert json.loads(path.read_text())["secret"] == SECRET
    if os.name == "posix":
        assert mode_of(path) == 0o600 and mode_of(path.parent) == 0o700
    # One POST, the code in the BODY, never in the address, no key sent.
    method, url, body, headers = gateway.seen[0]
    assert (method, url) == ("POST", "https://pay-api.technas.fr/v1/cli/login")
    assert body == {"code": CODE.replace("-", ""), "machine": "laptop of Ama"} and "authorization" not in headers
    session = Session.current()
    assert session is not None and session.app == "Ma boutique" and session.test_mode and session.mode == "test"
    assert SECRET not in repr(session) and session.secret == SECRET


def test_a_code_works_once(gateway: Gateway) -> None:
    assert run("login", CODE)[0] == 0
    code, out, err = run("login", CODE)
    assert code == 1 and "invalid_code" in err and "Copy a new line from the Console" in err
    assert CODE not in err and CODE.replace("-", "") not in err
    # The first key is still there: a refused code changes nothing on this machine.
    assert Session.current().secret == SECRET


@pytest.mark.parametrize("typed", ["4821-7391", "4821-7391-026a", "tps_test_pk_x.ws_y", "48217391026400"])
def test_what_is_not_a_code_never_leaves_the_machine(gateway: Gateway, typed: str) -> None:
    code, out, err = run("login", typed)
    assert code == 1 and "invalid_code" in err and gateway.seen == []
    assert typed not in err and typed not in out          # a secret pasted by mistake is not echoed
    assert not login.credentials_path().exists()


def test_login_without_a_code_says_where_the_line_is(gateway: Gateway) -> None:
    code, out, err = run("login")
    assert code == 2 and "Developers › Keys" in err and gateway.seen == []


def test_too_many_tries(gateway: Gateway) -> None:
    for _ in range(6):
        assert run("login", "1111-1111-1111")[0] == 1
    code, out, err = run("login", CODE)
    assert code == 1 and "rate_limited" in err and "Wait a minute" in err
    assert not login.credentials_path().exists()


def test_technas_unreachable(gateway: Gateway) -> None:
    gateway.down = True
    with pytest.raises(LoginError) as refused:
        Session.open(CODE)
    assert refused.value.code == "unreachable" and CODE.replace("-", "") not in str(refused.value)
    # The network error (its text quotes the request) is not chained to ours.
    assert refused.value.__cause__ is None and refused.value.__suppress_context__
    code, _, err = run("login", CODE)
    assert code == 1 and "unreachable" in err and "Check your connection" in err


def test_a_file_left_open_to_others_is_closed_before_use(gateway: Gateway) -> None:
    run("login", CODE)
    path = login.credentials_path()
    if os.name != "posix":
        pytest.skip("rights of a POSIX file")
    os.chmod(path, 0o644)
    assert Session.current().secret == SECRET and mode_of(path) == 0o600
    # A second login replaces the file without ever widening it.
    gateway.codes["111122223333"] = "tps_test_pk_second.ws_avis"
    assert run("login", "1111 2222 3333")[0] == 0
    assert Session.current().secret == "tps_test_pk_second.ws_avis" and mode_of(path) == 0o600
    assert [p.name for p in path.parent.iterdir()] == ["credentials.json"]       # no temporary file left


def test_a_broken_file_is_no_session(gateway: Gateway) -> None:
    path = login.credentials_path()
    for written in ("", "{", "[]", '{"secret": "not a secret"}', '{"secret": 12}'):
        path.write_text(written)
        assert Session.current() is None and login.resolve_secret() is None


# ── Who reads the key ────────────────────────────────────────────────────────────────────────

def test_the_environment_wins_over_the_login(gateway: Gateway, monkeypatch: pytest.MonkeyPatch) -> None:
    assert login.secret_source() is SecretSource.NONE and login.resolve_secret() is None
    run("login", CODE)
    assert login.secret_source() is SecretSource.LOGIN and login.resolve_secret() == SECRET
    monkeypatch.setenv("TECHNAS_SECRET", ENV_SECRET)
    assert login.secret_source() is SecretSource.ENVIRONMENT and login.resolve_secret() == ENV_SECRET
    monkeypatch.delenv("TECHNAS_SECRET")
    monkeypatch.setenv("TECHNAS_PAY_SECRET", ENV_SECRET)
    assert login.resolve_secret() == ENV_SECRET
    # And login says so, instead of leaving the person wonder which key is used.
    gateway.codes["111122223333"] = SECRET
    code, out, _ = run("login", "1111-2222-3333")
    assert code == 0 and "wins over the login" in out and ENV_SECRET not in out


def _keys_sent(monkeypatch: pytest.MonkeyPatch) -> List[str]:
    sent: List[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(request.headers["authorization"])
        return httpx.Response(200, json={"functions": []})

    return sent, httpx.Client(transport=httpx.MockTransport(answer))


def test_every_client_reads_the_key_of_the_login(gateway: Gateway, monkeypatch: pytest.MonkeyPatch) -> None:
    sent, http = _keys_sent(monkeypatch)
    with pytest.raises(FunctionsError) as missing:
        Functions(http_client=http).list()
    assert missing.value.code == "invalid_secret" and "technas login" in missing.value.message
    run("login", CODE)
    Functions(http_client=http).list()                    # what deploy, logs, secrets… are built on
    Technas(http_client=http).functions.list()            # and the one client of the SDK
    assert sent == ["Bearer pk_machine", "Bearer pk_machine"]
    monkeypatch.setenv("TECHNAS_SECRET", ENV_SECRET)      # a CI
    Functions(http_client=http).list()
    assert sent[-1] == "Bearer pk_env"
    Functions(SECRET.replace("machine", "given"), http_client=http).list()     # secret= in the code wins over both
    assert sent[-1] == "Bearer pk_given"


def test_a_command_never_prints_the_key_of_the_login(gateway: Gateway) -> None:
    run("login", CODE)

    class Leaky:
        def list(self) -> Any:
            raise FunctionsError("unavailable", f"the server quoted {SECRET}", status=503)

        def close(self) -> None:
            pass

    out, err = io.StringIO(), io.StringIO()
    assert main(["list"], functions=Leaky(), stdout=out, stderr=err, plain=True) == 1  # type: ignore[arg-type]
    assert SECRET not in err.getvalue() and "***" in err.getvalue()


# ── Logout ───────────────────────────────────────────────────────────────────────────────────

def test_logout_revokes_the_key_and_forgets_it(gateway: Gateway) -> None:
    run("login", CODE)
    code, out, err = run("logout")
    assert code == 0 and "revoked and forgotten" in out and SECRET not in out
    assert gateway.revoked == ["Bearer pk_machine"] and not login.credentials_path().exists()
    assert run("logout")[1].startswith("Nobody is logged in")


def test_logout_does_not_cut_a_bot_that_runs_with_the_key(gateway: Gateway) -> None:
    run("login", CODE)
    gateway.functions = [{"name": "suivi_commande", "secrets": ["TECHNAS_SECRET", "CLE_API"]}, {"name": "autre", "secrets": []}]
    code, out, _ = run("logout")
    assert code == 0 and "still valid" in out and "suivi_commande" in out and "autre" not in out.split("still valid")[1]
    assert gateway.revoked == [] and not login.credentials_path().exists()
    # --revoke is the person's decision.
    gateway.codes["111122223333"] = SECRET
    run("login", "111122223333")
    assert run("logout", "--revoke")[0] == 0 and gateway.revoked == ["Bearer pk_machine"]


def test_logout_keep_key_calls_nobody(gateway: Gateway) -> None:
    run("login", CODE)
    seen = len(gateway.seen)
    code, out, _ = run("logout", "--keep-key")
    assert code == 0 and "still valid" in out and len(gateway.seen) == seen and not login.credentials_path().exists()


def test_logout_when_the_key_cannot_be_revoked_says_so(gateway: Gateway) -> None:
    run("login", CODE)
    gateway.logout_answer = (409, {"code": "last_live_key", "message": "Create a new live key before revoking the last one"})
    code, out, err = run("logout", "--revoke")
    assert code == 1 and "last_live_key" in err and "not revoked" in err
    assert not login.credentials_path().exists()
    # Already revoked in the Console: nothing left to do, and no error.
    gateway.logout_answer = None
    gateway.codes["111122223333"] = SECRET
    run("login", "111122223333")
    gateway.logout_answer = (404, {"code": "key_not_found", "message": "Unknown or already revoked key"})
    assert run("logout", "--revoke")[0] == 0


def test_the_guide_and_the_help_teach_login_first(gateway: Gateway) -> None:
    _, guide, _ = run("guide")
    assert "technas login 4821-7391-0264" in guide and "export TECHNAS_SECRET=tps_test_…" in guide   # the CI way stays
    data = json.loads(run("guide", "--json")[1])
    steps = [step["command"] for step in data["steps"]]
    assert "technas login 4821-7391-0264" in steps and "export TECHNAS_SECRET=tps_test_…" not in steps
    assert steps.index("technas login 4821-7391-0264") < steps.index("technas deploy suivi_commande")
    named = {command["name"]: command for command in data["commands"]}
    assert named["login"]["needs_secret"] is False and named["logout"]["needs_secret"] is False
    _, help_, _ = run("--help")
    assert "login <code>" in help_ and "logout" in help_ and "TECHNAS_SECRET" in help_
