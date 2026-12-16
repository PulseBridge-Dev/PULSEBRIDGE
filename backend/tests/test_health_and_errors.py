from fastapi.testclient import TestClient

from main import app

client = TestClient(app, raise_server_exceptions=False)


def test_healthz_returns_ok_and_request_id() -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    request_id = response.headers.get("X-Request-ID")
    assert request_id is not None
    assert request_id.startswith("req_")


def test_healthz_echoes_valid_request_id() -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "trace-day2-001"})

    assert response.status_code == 200
    assert response.headers.get("X-Request-ID") == "trace-day2-001"


def test_invalid_request_id_is_replaced() -> None:
    response = client.get("/healthz", headers={"X-Request-ID": "bad id with spaces"})

    assert response.status_code == 200
    request_id = response.headers.get("X-Request-ID")
    assert request_id is not None
    assert request_id.startswith("req_")


def test_not_found_returns_stable_error_with_request_id() -> None:
    response = client.get("/does-not-exist", headers={"X-Request-ID": "err-404-check"})

    assert response.status_code == 404
    assert response.headers.get("X-Request-ID") == "err-404-check"
    assert response.json() == {
        "code": "not_found",
        "message": "Not Found",
        "request_id": "err-404-check",
    }


def test_method_not_allowed_returns_stable_error_with_request_id() -> None:
    response = client.post("/healthz")

    assert response.status_code == 405
    body = response.json()
    assert body["code"] == "method_not_allowed"
    assert isinstance(body["message"], str) and body["message"]
    assert body["request_id"] == response.headers.get("X-Request-ID")

