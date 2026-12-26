"""CI may shrug at an unreachable issuer, never at a token that is wrongly accepted."""

import functools
import importlib.util
import json
import os
import re
import subprocess
import textwrap
import uuid
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec

from relay_api.errors import ApiError

REPO = Path(__file__).resolve().parents[2]
CI = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8").split("\njobs:\n")[1]
JOBS = dict(re.findall(r"^  ([\w-]+):\n((?:(?:   .*)?\n)+)", CI, re.M))
TOKEN = jwt.encode({"sub": str(uuid.uuid4())}, ec.generate_private_key(ec.SECP256R1()), "ES256")


@pytest.fixture
def check(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location("hac", REPO / "scripts/hosted_auth_check.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setenv("RELAY_SUPABASE_URL", "https://ref.example")
    monkeypatch.setenv("RELAY_SUPABASE_PUBLISHABLE_KEY", "publishable")
    return module


def _run(
    check: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    issuer: Callable[[httpx.Request], httpx.Response],
    verify: Callable[[str], Any] | None = None,
) -> int:
    client = functools.partial(httpx.Client, transport=httpx.MockTransport(issuer))
    monkeypatch.setattr(check, "httpx", SimpleNamespace(Client=client, HTTPError=httpx.HTTPError))
    if verify:
        monkeypatch.setattr(check, "TokenVerifier", lambda _: SimpleNamespace(verify=verify))
    try:
        return int(check.main())
    except SystemExit as exc:
        return int(exc.code or 0)


def _jwks(request: httpx.Request) -> httpx.Response | None:
    if request.url.path.endswith("jwks.json"):
        return httpx.Response(200, json={"keys": [{"kid": "k", "alg": "ES256"}]})
    return None


def _healthy(request: httpx.Request) -> httpx.Response:
    return _jwks(request) or httpx.Response(200, json={"access_token": TOKEN})


def _off(code: str) -> Callable[[httpx.Request], httpx.Response]:
    return lambda r: _jwks(r) or httpx.Response(422, json={"code": 422, "error_code": code})


def _symmetric(request: httpx.Request) -> httpx.Response:
    if request.url.path.endswith("jwks.json"):
        return httpx.Response(200, json={"keys": [{"kid": "k", "alg": "HS256"}]})
    return _off("anonymous_provider_disabled")(request)


def _refused(_: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused")


def _denied(reason: str) -> ApiError:
    return ApiError(401, "UNAUTHENTICATED", "A valid bearer token is required", {"reason": reason})


def _good(token: str) -> Any:
    raise _denied("AnonymousSignIn" if token == TOKEN else "InvalidSignatureError")


def _accepts_everything(_: str) -> Any:
    return SimpleNamespace(role="user", owner_id=uuid.uuid4())


def _accepts_anonymous(token: str) -> Any:
    return _accepts_everything(token) if token == TOKEN else _good(token)


def _accepts_forgeries(token: str) -> Any:
    return _good(token) if token == TOKEN else _accepts_everything(token)


def _keys_unreachable(_: str) -> Any:
    raise _denied("PyJWKClientConnectionError")


def _rejects_everything(_: str) -> Any:
    raise _denied("InvalidIssuerError")


@pytest.mark.parametrize(
    ("issuer", "verify", "code"),
    [
        (_healthy, _good, 0),
        (_healthy, _accepts_everything, 1),
        (_healthy, _accepts_anonymous, 1),
        (_healthy, _accepts_forgeries, 1),
        # The owner's setting: nobody can sign in without an invitation. Not a failure.
        (_off("anonymous_provider_disabled"), _good, 0),
        (_off("signup_disabled"), _good, 0),
        (_off("anonymous_provider_disabled"), _accepts_forgeries, 1),
        (_off("anonymous_provider_disabled"), _keys_unreachable, 75),
        (_symmetric, _good, 1),
        (_healthy, _rejects_everything, 1),
        (_healthy, _keys_unreachable, 75),
        (_refused, _good, 75),
        (lambda _: httpx.Response(503), _good, 75),
        (lambda _: httpx.Response(540), _good, 75),  # a paused Supabase project
        (lambda _: httpx.Response(429), _good, 75),
        (lambda _: httpx.Response(422), _good, 1),  # refused for a reason we do not know
        (_off("captcha_failed"), _good, 1),
    ],
)
def test_only_an_unreachable_issuer_is_excused(
    check: ModuleType,
    monkeypatch: pytest.MonkeyPatch,
    issuer: Callable[[httpx.Request], httpx.Response],
    verify: Callable[[str], Any],
    code: int,
) -> None:
    assert _run(check, monkeypatch, issuer, verify) == code


def _shell(job: str, fragment: str, env: dict[str, str]) -> int:
    [step] = [t for t in JOBS[job].split("\n      - ")[1:] if "run: |\n" in t and fragment in t]
    assert "continue-on-error" not in step
    script = textwrap.dedent(step.split("run: |\n")[1])
    return subprocess.run(["bash", "-e", "-c", script], env=env, check=False).returncode  # noqa: S603, S607


@pytest.mark.parametrize(("exit_code", "expected"), [(0, 0), (75, 0), (1, 1), (2, 2)])
def test_the_ci_step_fails_on_everything_else(
    tmp_path: Path, exit_code: int, expected: int
) -> None:
    uv = tmp_path / "uv"
    uv.write_text(f"#!/bin/sh\nexit {exit_code}\n")
    uv.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.environ['PATH']}"}
    assert _shell("hosted-auth", "hosted_auth_check.py", env) == expected


@pytest.mark.parametrize(
    ("changed", "expected"),
    [({}, 0), ({"web": "skipped", "e2e": "skipped"}, 1), ({"unit": "failure"}, 1)],
)
def test_tests_ok_needs_every_job(changed: dict[str, str], expected: int) -> None:
    listed = re.search(r"needs: \[(.*)\]", JOBS["tests-ok"])
    assert listed
    needs = {name: {"result": changed.get(name, "success")} for name in listed[1].split(", ")}
    assert set(needs) == set(JOBS) - {"tests-ok"}
    env = {"PATH": os.environ["PATH"], "NEEDS_JSON": json.dumps(needs)}
    assert _shell("tests-ok", "NEEDS_JSON", env) == expected
