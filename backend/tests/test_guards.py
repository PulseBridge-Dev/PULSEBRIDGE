import pytest
from fastapi.testclient import TestClient

from backend import hosted, operator_hash, sandbox
from backend.main import create_app


def test_secure_cookie_isolated_from_header_clients():
    app = hosted.create_app()
    app.state.sandbox_store = sandbox.InMemorySandboxStore()
    client = TestClient(app, base_url="https://demo.example")
    mode = {"X-PB-Sandbox-Mode": "cookie", "Origin": "https://demo.example"}
    start = client.post("/api/sandbox/runs", headers=mode, json={"scenario_id": "confirmed_rejection"})
    assert start.status_code == 201
    assert sandbox.SESSION_HEADER not in start.headers
    cookie = start.headers["set-cookie"].lower()
    assert all(value in cookie for value in ("__host-pb-sandbox=", "secure", "httponly",
                                             "samesite=strict", "max-age=", "path=/"))
    assert "domain=" not in cookie
    path = "/api/sandbox/runs/" + start.json()["run_id"]
    assert client.get(path, headers=mode).status_code == 200
    assert client.get(path).status_code == 404
    assert client.post(path + "/reset", headers={**mode, "Origin": "https://other.example"}).status_code == 403
    assert client.post(path + "/reset", headers=mode).status_code == 200
    assert client.get(path, headers={**mode, sandbox.SESSION_HEADER: "x" * 32}).status_code == 403


def test_limits_precede_auth_and_preserve_error_contract():
    app = create_app(use_mongo=False)
    with TestClient(app) as client:
        for _ in range(30):
            assert client.get("/v1/me").status_code == 401
        limited = client.get("/v1/me", headers={"X-Forwarded-For": "192.0.2.10"})
        assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
        assert limited.json()["error"]["request_id"] == limited.headers["x-request-id"]
        assert client.get("/healthz").status_code == 200
        assert client.get("/v1/events").status_code == 401


def test_flat_filters_only():
    with TestClient(create_app(use_mongo=False)) as client:
        for key in ("$where", "status[$ne]", "user.role"):
            assert client.get("/v1/events", params={key: "x"}).status_code == 400
        response = client.post("/sandbox/runs", json={"scenario_id": {"$ne": None}})
        assert response.status_code == 422


def test_hash_only_admin_config(monkeypatch):
    monkeypatch.delenv("PB_SANDBOX_ADMIN_TOKEN", raising=False)
    token = b"t" * 40
    encoded = operator_hash.hasher.hash(token)
    monkeypatch.setenv("PB_SANDBOX_ADMIN_HASH", encoded)
    assert encoded.startswith("$argon2id$")
    assert operator_hash.configured_hash(b"s" * 40) == encoded
    assert operator_hash.matches(encoded, token)
    assert not operator_hash.matches(encoded, b"x" * 40)
    with pytest.raises(RuntimeError):
        operator_hash.configured_hash(token)
    monkeypatch.setenv("PB_SANDBOX_ADMIN_TOKEN", token.decode())
    with pytest.raises(RuntimeError):
        operator_hash.configured_hash(b"s" * 40)
