from uuid import UUID

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app, raise_server_exceptions=False)


def test_healthz_returns_ok_and_request_id() -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    request_id = response.headers.get("X-Request-ID")
    assert request_id is not None
    assert UUID(request_id).version == 4
    assert "X-Correlation-ID" not in response.headers


def test_healthz_preserves_valid_client_trace_separately() -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "trace-day2-001"})

    assert response.status_code == 200
    assert response.headers["X-Correlation-ID"] == "trace-day2-001"
    assert UUID(response.headers["X-Request-ID"]).version == 4


def test_invalid_request_id_is_replaced() -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "bad id with spaces"})

    assert response.status_code == 200
    request_id = response.headers.get("X-Request-ID")
    assert request_id is not None
    assert UUID(request_id).version == 4
    assert "X-Correlation-ID" not in response.headers


def test_not_found_returns_stable_error_with_request_id() -> None:
    response = client.get("/does-not-exist", headers={"X-Request-ID": "err-404-check"})

    assert response.status_code == 404
    assert response.headers["X-Correlation-ID"] == "err-404-check"
    assert response.json()["error"] == {
        "code": "NOT_FOUND",
        "message": "Not Found",
        "request_id": response.headers["X-Request-ID"],
    }


def test_method_not_allowed_returns_stable_error_with_request_id() -> None:
    response = client.post("/healthz")

    assert response.status_code == 405
    body = response.json()["error"]
    assert body["code"] == "METHOD_NOT_ALLOWED"
    assert isinstance(body["message"], str) and body["message"]
    assert body["request_id"] == response.headers.get("X-Request-ID")

