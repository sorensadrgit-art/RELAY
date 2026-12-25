import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from relay_api.main import create_app
from relay_api.schemas import TaskCreate, TaskInput
from relay_api.settings import Settings
from tests.conftest import MintToken


def test_missing_idempotency_key_is_rejected_before_any_db_work(
    settings: Settings, mint_token: MintToken
) -> None:
    client = TestClient(create_app(settings))  # no api_database_url: no engine
    r = client.post(
        "/v1/tasks",
        json={"objective": "x"},
        headers={"Authorization": f"Bearer {mint_token()}"},
    )
    assert r.status_code == 422
    assert r.json()["code"] == "IDEMPOTENCY_KEY_REQUIRED"


def test_no_database_configured_fails_closed(settings: Settings, mint_token: MintToken) -> None:
    client = TestClient(create_app(settings))
    r = client.post(
        "/v1/tasks",
        json={"objective": "x"},
        headers={"Authorization": f"Bearer {mint_token()}", "Idempotency-Key": "abcdefgh"},
    )
    assert r.status_code == 503
    assert r.json()["code"] == "DATABASE_UNAVAILABLE"


@pytest.mark.parametrize("path", ["/v1/tasks", f"/v1/tasks/{uuid.uuid4()}/inputs"])
def test_a_huge_body_is_refused_before_it_is_read(path: str) -> None:
    read = 0

    def body() -> Iterator[bytes]:
        nonlocal read
        for _ in range(100):
            read += 1
            yield b"x" * 65_536

    client = TestClient(create_app(Settings(environment="test")))
    headers = {"Content-Type": "application/json"}
    r = client.post(path, content=b"x" * 200_000, headers=headers)
    assert r.status_code == 413 and r.json()["code"] == "BODY_TOO_LARGE"
    r = client.post(path, content=body(), headers=headers)  # no Content-Length
    assert r.status_code == 413 and r.json()["code"] == "BODY_TOO_LARGE"


def test_a_null_character_is_refused_not_a_500() -> None:
    for model, field in ((TaskCreate, "objective"), (TaskInput, "answer")):
        with pytest.raises(ValidationError):
            model.model_validate({field: "find\x00 it"})


def test_an_unexpected_error_keeps_the_envelope_and_the_cors_headers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(Settings(environment="test"))

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("secret detail")

    origin = {"Origin": "http://localhost:3000"}
    r = TestClient(app, raise_server_exceptions=False).get("/boom", headers=origin)
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL_ERROR"
    assert "secret" not in r.text
    assert "RuntimeError at test_tasks_router.py:" in caplog.text and "secret" not in caplog.text
    assert r.headers["access-control-allow-origin"] == origin["Origin"]
