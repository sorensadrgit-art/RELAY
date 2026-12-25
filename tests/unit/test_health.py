import pytest
from fastapi.testclient import TestClient

from relay_api.main import create_app
from relay_api.settings import Settings


def test_health_returns_ok_and_request_id() -> None:
    client = TestClient(create_app())
    response = client.get("/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["x-request-id"]


def test_client_supplied_request_id_is_echoed_when_safe() -> None:
    client = TestClient(create_app())
    response = client.get("/v1/health", headers={"x-request-id": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"


def test_unsafe_request_id_is_replaced() -> None:
    client = TestClient(create_app())
    response = client.get("/v1/health", headers={"x-request-id": "x" * 200})
    assert response.headers["x-request-id"] != "x" * 200
    assert len(response.headers["x-request-id"]) <= 64


def test_ready_says_when_the_database_is_missing_or_unreachable() -> None:
    nowhere = "postgresql+asyncpg://relay_api:x@127.0.0.1:1/none"
    for url in (None, nowhere):
        client = TestClient(create_app(Settings(environment="test", api_database_url=url)))
        response = client.get("/v1/ready")
        assert response.status_code == 503
        assert response.json()["code"] == "DATABASE_UNAVAILABLE"
        assert "127.0.0.1" not in response.text
        assert client.get("/v1/health").status_code == 200


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_api_description_is_not_served_in_prod(path: str) -> None:
    jwks = "https://issuer.example/jwks.json"
    prod = Settings(environment="prod", jwt_jwks_url=jwks)
    assert TestClient(create_app(prod)).get(path).status_code == 404
    assert TestClient(create_app(Settings(environment="test"))).get(path).status_code == 200
