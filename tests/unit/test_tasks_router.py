from fastapi.testclient import TestClient

from relay_api.main import create_app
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
