"""End-to-end sandbox checks. Never use an external MongoDB deployment."""
import asyncio
import os
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pymongo import MongoClient

from backend import hosted

ROOT = "/api/sandbox"
RUNS = ROOT + "/runs"
TOKEN = "X-PB-Sandbox-Session"
ADMIN = {"Authorization": "Bearer " + "a" * 40}


@pytest.fixture
def demo(monkeypatch):
    port = os.getenv("PB_TEST_MONGO_PORT")
    if not port or not port.isdigit() or os.getenv("PB_TEST_ATLAS") != "0":
        pytest.skip("Requires a disposable loopback replica set")
    uri = f"mongodb://127.0.0.1:{port}/?directConnection=true"
    monkeypatch.setenv("PB_SANDBOX_MONGODB_URI", uri)
    monkeypatch.setenv("PB_SANDBOX_SECRET", "b" * 40)
    monkeypatch.setenv("PB_SANDBOX_ADMIN_TOKEN", "a" * 40)
    monkeypatch.setenv("PB_SANDBOX_MAX_PER_SESSION", "2")
    with MongoClient(uri) as mongo:
        monkeypatch.setattr(hosted, "DATABASE", "pb_test_" + uuid4().hex)
        try:
            with TestClient(hosted.app) as client:
                yield client, mongo[hosted.DATABASE]
        finally:
            mongo.drop_database(hosted.DATABASE)


def test_atlas_discovery_timeout_is_scoped_to_sandbox(demo):
    client, _ = demo
    options = client.app.state.sandbox_store.db.client.options
    assert options.server_selection_timeout == 45
    assert options.pool_options.connect_timeout == 20
    private = hosted.db.create_mongo_client("mongodb://127.0.0.1/?connect=false")
    try:
        assert private.options.server_selection_timeout == 5
        assert private.options.pool_options.connect_timeout == 5
    finally:
        asyncio.run(private.close())


def start(client, scenario):
    result = client.post(RUNS, json={"scenario_id": scenario})
    assert result.status_code == 201, result.text
    client.headers[TOKEN] = result.headers[TOKEN]
    return RUNS + "/" + result.json()["run_id"]


def finish(client, path):
    for _ in range(150):
        data = client.get(path).json()
        if all(d["status"] in ("delivered", "rejected", "outcome_unknown")
               for d in data["event"]["deliveries"]):
            return data
        time.sleep(.1)
    pytest.fail("Worker did not finish")


def test_signed_replay_and_isolation(demo):
    client, db = demo
    assert client.get("/api/readyz").status_code == 200
    assert client.get("/api/v1/events").status_code == 404
    assert client.post(RUNS, json={"scenario_id": "confirmed_rejection", "url": "x"}).status_code == 422
    path = start(client, "confirmed_rejection")
    run = finish(client, path)
    assert len(run["incidents"]) == 1
    assert db.events.find_one()["payload_encrypted"]
    assert db.sandbox_receipts.count_documents({}) == 2
    assert client.post(path + "/replay", headers={TOKEN: "wrong-session-token"}).status_code == 404
    assert client.post(path + "/reconcile").status_code == 409
    for _ in range(2):
        assert client.post(path + "/replay").status_code == 200
    done = finish(client, path)
    assert done["replay_id"] and done["incidents"] == []
    assert all(d["status"] == "delivered" for d in done["event"]["deliveries"])
    assert db.sandbox_receipts.count_documents({}) == 3
    assert db.replay_audits.count_documents({}) == 1
    assert db.outbox.count_documents({}) == 4
    for name in hosted.EXPIRING:
        assert db[name].index_information()["ttl_sandbox_expiry"]["expireAfterSeconds"] == 0
        assert not db[name].find_one({"expires_at": {"$exists": False}})


def test_receipt_pause_limits_and_expiry(demo):
    client, db = demo
    path = start(client, "timeout_blocked")
    run = finish(client, path)
    assert client.post(path + "/replay").status_code == 409
    checked = client.post(path + "/reconcile").json()
    assert checked["receipt_confirmed"] and checked["event"] == run["event"]
    control = ROOT + "/pause"
    assert client.post(control, json={"paused": True}).status_code == 403
    assert client.post(control, json={"paused": True}, headers=ADMIN).json()["paused"]
    assert client.get(ROOT + "/status").json()["paused"]
    assert client.get(path).status_code == 200
    assert client.post(path + "/reset").status_code == 503
    assert client.post(RUNS, json={"scenario_id": "timeout_blocked"}).status_code == 503
    assert not client.post(control, json={"paused": False}, headers=ADMIN).json()["paused"]
    reset = client.post(path + "/reset").json()
    assert reset["expires_at"] == run["expires_at"] and not reset["receipt_confirmed"]
    assert reset["event"]["event_id"] != run["event"]["event_id"]
    start(client, "confirmed_rejection")
    assert client.post(RUNS, json={"scenario_id": "timeout_blocked"}).status_code == 429
    db.sandbox_runs.update_one({"_id": run["run_id"]}, {"$set": {"expires_at": datetime.now(timezone.utc)}})
    assert client.get(path).status_code == 404
    assert client.post(path + "/reset").status_code == 404


def test_invalid_signature_rolls_back(demo, monkeypatch):
    from backend import intake
    client, db = demo
    monkeypatch.setattr(intake, "signed_body", lambda *args: {})
    response = client.post(RUNS, json={"scenario_id": "timeout_blocked"})
    assert response.status_code == 401
    assert response.json()["error"]["request_id"] == response.headers["X-Request-ID"]
    assert db.sandbox_runs.count_documents({}) == db.events.count_documents({}) == 0


def test_concurrent_capacity_and_reset_cap(demo, monkeypatch):
    client, db = demo
    monkeypatch.setenv("PB_SANDBOX_MAX_GLOBAL", "1")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: client.post(RUNS, json={"scenario_id": "timeout_blocked"}), range(4)))
    assert sorted(response.status_code for response in results) == [201, 429, 429, 429]
    winner = next(response for response in results if response.status_code == 201)
    path = RUNS + "/" + winner.json()["run_id"]
    assert client.get(path).status_code == 404
    client.headers[TOKEN] = winner.headers[TOKEN]
    for _ in range(3):
        assert client.post(path + "/reset").status_code == 200
    assert client.post(path + "/reset").status_code == 429
    assert db.events.count_documents({}) == 4
