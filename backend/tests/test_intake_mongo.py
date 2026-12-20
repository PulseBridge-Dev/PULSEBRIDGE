"""Opt in with PB_TEST_MONGO_PORT pointing to an isolated loopback replica set."""

import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pymongo import MongoClient

from backend.intake import ROUTES
from backend.main import create_app
from backend.sender import signed_sample


@pytest.fixture
def storage(monkeypatch):
    port = os.getenv("PB_TEST_MONGO_PORT")
    if not port:
        pytest.skip("Set PB_TEST_MONGO_PORT to test a local MongoDB replica set")
    uri = f"mongodb://127.0.0.1:{int(port)}/?directConnection=true"
    name = "pb_test_" + uuid4().hex
    key = secrets.token_urlsafe(32)
    cipher = Fernet.generate_key()
    monkeypatch.setenv("MONGODB_URI", uri)
    monkeypatch.setenv("MONGODB_DATABASE", name)
    monkeypatch.setenv("PB_SIGNING_SECRET", key)
    monkeypatch.setenv("PB_PAYLOAD_KEY", cipher.decode())
    with MongoClient(uri, serverSelectionTimeoutMS=5000) as client:
        db = client[name]
        try:
            for route in ROUTES:
                db.endpoints.insert_one(
                    {
                        "_id": route,
                        "project_id": "proj_pulsebridge_demo",
                        "name": route,
                        "status": "active",
                    }
                )
            yield db, key, Fernet(cipher)
        finally:
            client.drop_database(name)


URL = "/v1/events/src_checkout"


def counts(db):
    return [db[name].count_documents({}) for name in ("events", "deliveries", "outbox")]


def test_atomic_retry_restart_and_scope(storage):
    db, key, cipher = storage
    raw, headers = signed_sample("payment_42", key)
    with TestClient(create_app(use_mongo=True)) as client:

        def send(_):
            return client.post(URL, content=raw, headers=headers)

        assert client.post(URL, content=raw + b" ", headers=headers).status_code == 401
        assert counts(db) == [0, 0, 0]
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(send, range(6)))
        assert [r.status_code for r in results] == [202] * 6
        assert sum(not r.json()["duplicate"] for r in results) == 1
        assert len({r.json()["event_id"] for r in results}) == 1
        assert len({r.json()["request_id"] for r in results}) == 6
        receipt = results[0].json()
        assert all(r.json()["destinations"] == receipt["destinations"] for r in results)
        assert len(receipt["destinations"]) == 3
        assert counts(db) == [1, 3, 3]
        event = db.events.find_one()
        assert (
            cipher.decrypt(event["payload_encrypted"]) == raw and "payload" not in event
        )
        assert set(db.outbox.distinct("aggregate_id")) == set(
            db.deliveries.distinct("_id")
        )
        assert set(db.deliveries.distinct("endpoint_id")) == set(ROUTES)
    with TestClient(create_app(use_mongo=True)) as client:
        duplicate = client.post(URL, content=raw, headers=headers).json()
        assert (
            duplicate["duplicate"]
            and duplicate["accepted_at"] == receipt["accepted_at"]
        )
        assert duplicate["event_id"] == receipt["event_id"]
        import hmac

        changed = raw + b" "
        stamp = headers["X-PB-Timestamp"]
        altered = hmac.digest(
            key.encode(), f"{stamp}.payment_42.".encode() + changed, "sha256"
        )
        conflict = client.post(
            URL, content=changed, headers={**headers, "X-PB-Signature": altered.hex()}
        )
        assert conflict.status_code == 409
        assert counts(db) == [1, 3, 3]
        from dataclasses import replace

        source = client.app.state.sources["src_checkout"]
        client.app.state.sources["other"] = replace(source, source_id="other")
        assert (
            client.post("/v1/events/other", content=raw, headers=headers).status_code
            == 202
        )
        assert counts(db) == [2, 6, 6]


def test_job_failure_rolls_back(storage):
    db, key, _ = storage
    db.create_collection("outbox", validator={"never_present": {"$exists": True}})
    with TestClient(create_app(use_mongo=True)) as client:
        raw, headers = signed_sample("rollback", key)
        assert client.post(URL, content=raw, headers=headers).status_code == 503
        assert counts(db) == [0, 0, 0]


def test_route_failure_and_retry_snapshot(storage):
    db, key, _ = storage
    raw, headers = signed_sample("route_check", key)
    target = {"_id": ROUTES[-1]}
    with TestClient(create_app(use_mongo=True)) as client:
        for change in ({"org_id": "other"}, {"org_id": "org_demo", "name": ""},
                       {"name": "Billing", "status": "paused"}):
            db.endpoints.update_one(target, {"$set": change})
            assert client.post(URL, content=raw, headers=headers).status_code == 503
            assert counts(db) == [0, 0, 0]
        db.endpoints.update_one(target, {"$set": {"status": "active"}})
        first = client.post(URL, content=raw, headers=headers)
        assert first.status_code == 202
        db.endpoints.delete_one(target)
        retry = client.post(URL, content=raw, headers=headers)
        assert retry.status_code == 202
        assert retry.json() == {
            **first.json(), "request_id": retry.headers["X-Request-ID"], "duplicate": True
        }
        assert counts(db) == [1, 3, 3]
        for destination in first.json()["destinations"]:
            delivery = db.deliveries.find_one({"_id": destination["delivery_id"]})
            job = db.outbox.find_one({"aggregate_id": delivery["_id"]})
            assert delivery["status"] == destination["status"] == "queued"
            assert job["status"] == "pending"
            assert job["payload"]["operation_key"] == delivery["operation_key"]
            assert job["payload"]["event_id"] == first.json()["event_id"]
