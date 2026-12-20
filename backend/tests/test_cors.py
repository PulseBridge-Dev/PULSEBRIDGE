import pytest
from fastapi.testclient import TestClient

from backend.main import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173/")
    return TestClient(create_app(use_mongo=False))


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173"])
def test_allowed_dashboard(client, origin):
    for path, method, headers in [
        ("/healthz", "GET", "x-request-id"),
        ("/v1/draft/examples", "GET", "x-request-id"),
        ("/v1/deliveries/del_103_crm/preview", "GET", "x-request-id"),
        ("/v1/deliveries/del_103_crm/replay", "POST", "idempotency-key,content-type"),
        ("/v1/events/src_checkout", "POST", "x-pb-event-id,x-pb-timestamp,x-pb-signature,content-type"),
        ("/local/sample/example", "POST", "x-pb-sample"),
    ]:
        response = client.options(path, headers={
            "Origin": origin,
            "Access-Control-Request-Method": method,
            "Access-Control-Request-Headers": headers,
        })
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin
        assert "access-control-allow-credentials" not in response.headers
    for path, code in [("/healthz", 200), ("/v1/deliveries/missing/preview", 404)]:
        response = client.get(path, headers={"Origin": origin})
        assert response.status_code == code
        assert response.headers["access-control-allow-origin"] == origin
        assert "X-Request-ID" in response.headers["access-control-expose-headers"]


@pytest.mark.parametrize("origin", ["http://localhost:5174", "https://untrusted.invalid", "null"])
def test_foreign_origin(client, origin):
    response = client.options("/healthz", headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
    })
    assert response.status_code == 400
    assert "access-control-allow-origin" not in response.headers
    assert "access-control-allow-origin" not in client.get("/healthz", headers={"Origin": origin}).headers


def test_configured_frontend_replaces_defaults(monkeypatch):
    monkeypatch.setenv("FRONTEND_URL", "https://dashboard.example")
    assert create_app().state.frontend_origins == ["https://dashboard.example"]
    monkeypatch.setenv("FRONTEND_URL", "*")
    with pytest.raises(ValueError):
        create_app()
