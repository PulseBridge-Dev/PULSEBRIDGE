"""Cross-origin browser contract for the hosted sandbox. No Atlas connection."""
import pytest
from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from backend import hosted, sandbox

SITE = "https://pulsebridgefrontend.vercel.app"
PREVIEW = "https://preview.example"
RUNS = "/api/sandbox/runs"
TOKEN = sandbox.SESSION_HEADER


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PB_SANDBOX_FRONTEND_ORIGINS", f"{SITE}, {PREVIEW}/")
    app = hosted.create_app()
    # No lifespan. Use the in-memory sandbox for HTTP checks.
    app.state.sandbox_store = sandbox.InMemorySandboxStore()
    return TestClient(app)


def preflight(client, origin, method="POST", headers="content-type,x-pb-sandbox-session"):
    return client.options(RUNS, headers={
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": headers,
    })


@pytest.mark.parametrize("origin", [SITE, PREVIEW])
def test_browser_can_restore_a_run(client, origin):
    response = preflight(client, origin)
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in response.headers
    assert "origin" in response.headers["vary"].lower()
    assert preflight(client, origin, "GET", TOKEN).status_code == 200
    started = client.post(RUNS, json={"scenario_id": "timeout_blocked"}, headers={"Origin": origin})
    assert started.status_code == 201
    assert started.headers["access-control-allow-origin"] == origin
    exposed = {h.strip().lower() for h in started.headers["access-control-expose-headers"].split(",")}
    assert {TOKEN.lower(), "x-request-id", "retry-after"} <= exposed
    path = RUNS + "/" + started.json()["run_id"]
    assert client.get(path, headers={"Origin": origin, TOKEN: started.headers[TOKEN]}).status_code == 200
    denied = client.get(path, headers={"Origin": origin})
    assert denied.status_code == 404
    assert denied.headers["access-control-allow-origin"] == origin


def test_unlisted_sites_and_operator_headers_denied(client):
    for origin in ["null", SITE + ".example", "https://another.vercel.app"]:
        assert preflight(client, origin).status_code == 400
        response = client.get("/api/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in response.headers
    assert preflight(client, SITE, headers="authorization").status_code == 400
    assert preflight(client, SITE, method="DELETE").status_code == 400


def test_browser_sees_storage_error(client, monkeypatch):
    async def unavailable():
        raise PyMongoError("offline")

    monkeypatch.setattr(client.app.state.sandbox_store, "paused", unavailable, raising=False)
    response = client.get("/api/sandbox/status", headers={"Origin": SITE})
    assert response.status_code == 503
    assert response.headers["access-control-allow-origin"] == SITE
    assert response.headers["x-request-id"] == response.json()["error"]["request_id"]
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("value", [
    "*", "null", "https://*.vercel.app", "https://x.example/path", "https://x.example?x=1",
    "https://user@x.example", "http://x.example", "https://x.example:99999", SITE + ",",
])
def test_invalid_origin_fails_closed(monkeypatch, value):
    monkeypatch.setenv(hosted.ORIGINS_KEY, value)
    with pytest.raises(ValueError):
        hosted.create_app()


def test_origin_normalization_and_same_origin_only(monkeypatch):
    monkeypatch.setenv(hosted.ORIGINS_KEY, f"{SITE}/, {SITE}:443, http://localhost:5173/")
    assert hosted.sandbox_origins() == [SITE, "http://localhost:5173"]
    monkeypatch.setenv(hosted.ORIGINS_KEY, "")
    client = TestClient(hosted.create_app())
    assert client.get("/api/health").status_code == 200
    assert preflight(client, SITE).status_code == 400
