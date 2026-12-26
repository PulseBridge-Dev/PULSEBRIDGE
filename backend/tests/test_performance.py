import os
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pymongo.asynchronous.collection import AsyncCollection
from redis.exceptions import ConnectionError

from backend.tests.test_hosted import demo, finish, start
from backend.tests.member_client import create_member_app
from backend.tests.test_incidents import failure
from backend.tests.test_intake_mongo import ROUTES, URL, signed_sample, storage
from backend.tests.test_metrics import add_event


def test_brotli_negotiation():
    client = TestClient(create_member_app(use_mongo=False))
    compressed = client.get("/openapi.json", headers={"Accept-Encoding": "br"})
    plain = client.get("/openapi.json", headers={"Accept-Encoding": "identity"})
    assert compressed.headers["content-encoding"] == "br"
    assert "accept-encoding" in compressed.headers["vary"].lower()
    assert "content-encoding" not in plain.headers
    assert compressed.json() == plain.json()
    assert int(compressed.headers["content-length"]) < len(plain.content)
    assert "content-encoding" not in client.get("/healthz").headers


def test_hosted_brotli(demo):
    client, _ = demo
    path = start(client, "confirmed_rejection")
    finish(client, path)
    result = client.get(path, headers={"Accept-Encoding": "br"})
    assert result.headers["content-encoding"] == "br"
    assert result.json()["run_id"] == path.split("/")[-1]
    assert "content-encoding" not in client.get("/api/health").headers


def test_bulk_route_lookup_and_literal_event_search(storage, monkeypatch):
    db, key, _ = storage
    original = AsyncCollection.find
    queries = []

    def observe(collection, *args, **kwargs):
        if collection.name == "endpoints":
            queries.append(args[0])
        return original(collection, *args, **kwargs)

    with TestClient(create_member_app()) as client:
        monkeypatch.setattr(AsyncCollection, "find", observe)
        for value in ["invoice_01", "invoice_02", "other"]:
            raw, headers = signed_sample(value, key)
            assert client.post(URL, content=raw, headers=headers).status_code == 202
        assert len(queries) == 3
        assert queries[0]["_id"]["$in"] == list(ROUTES)
        first = client.get("/v1/events?q=INVOICE&limit=1")
        token = first.headers["x-next-cursor"]
        second = client.get("/v1/events", params={"q": "INVOICE", "cursor": token})
        assert {e["external_event_id"] for e in first.json() + second.json()} == {"invoice_01", "invoice_02"}
        assert client.get("/v1/events", params={"q": "other", "cursor": token}).status_code == 400
        assert client.get("/v1/events?q=.*").json() == []
        assert len(client.get("/v1/events?q=integration.received").json()) == 3
        assert client.get("/v1/events", params={"q": "x" * 81}).status_code == 422


def test_source_and_incident_pages(storage):
    db, _, _ = storage
    for n in range(3):
        db.events.insert_one({"event_id": f"evt_{n}", "project_id": "proj_integration"})
        db.deliveries.insert_one(failure(n, n, endpoint=f"endpoint_{n}"))
    with TestClient(create_member_app()) as client:
        first = client.get("/v1/sources?limit=1")
        second = client.get("/v1/sources", params={"after": first.headers["x-next-cursor"]})
        assert "x-next-cursor" not in second.headers
        assert [s["id"] for s in first.json()["sources"] + second.json()["sources"]] == ["other", "src_checkout"]
        first = client.get("/v1/incidents?limit=2")
        second = client.get("/v1/incidents", params={"offset": first.headers["x-next-cursor"]})
        assert len(first.json()) == 2 and len(second.json()) == 1
        assert first.json() + second.json() == client.get("/v1/incidents").json()
        for path in ["sources", "incidents"]:
            assert client.get(f"/v1/{path}?limit=101").status_code == 422


def test_redis_hit_window_and_forced_refresh(storage, monkeypatch):
    port = os.getenv("PB_TEST_REDIS_PORT")
    if not port:
        pytest.skip("Set PB_TEST_REDIS_PORT for disposable local Redis")
    monkeypatch.setenv("PB_REDIS_URL", f"redis://127.0.0.1:{int(port)}/0")
    db, _, _ = storage
    add_event(db, 1, datetime.now(timezone.utc), ["delivered"])
    with TestClient(create_member_app()) as client:
        path = "/v1/metrics"
        first = client.get(path).json()
        assert first["events"] == 1
        add_event(db, 2, datetime.now(timezone.utc), ["rejected"])
        assert client.get(path).json() == first
        assert client.get(path + "?window=7d").json()["events"] == 2
        assert client.get(path + "?project_id=other").status_code == 403
        assert client.get(path + "?fresh=true").json()["events"] == 2
        assert client.get(path).json()["events"] == 2


def test_redis_failure_keeps_mongo_available(storage, monkeypatch):
    async def unavailable(*args, **kwargs):
        raise ConnectionError()

    monkeypatch.setenv("PB_REDIS_URL", "redis://127.0.0.1:1")
    with TestClient(create_member_app()) as client:
        cache = client.app.state.metrics_cache
        monkeypatch.setattr(cache, "get", unavailable)
        monkeypatch.setattr(cache, "set", unavailable)
        assert client.get("/v1/metrics").json()["events"] == 0
        assert client.get("/v1/metrics?fresh=true").json()["events"] == 0
