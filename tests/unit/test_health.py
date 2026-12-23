from fastapi.testclient import TestClient

from relay_api.main import create_app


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
