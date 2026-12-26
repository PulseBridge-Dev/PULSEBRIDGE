"""Run in a disposable database on Atlas or a loopback replica set."""

import asyncio
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pymongo import MongoClient

from backend.db import load_mongo_settings

ROUTES = ("ep_a", "ep_b", "ep_c")
from backend.tests.member_client import create_member_app as create_app
from backend.sender import signed_body


def signed_sample(event_id, key):
    raw = b'{"event_type":"integration.received"}'
    return raw, signed_body(event_id, key, raw)


@pytest.fixture
def storage(monkeypatch):
    port = os.getenv("PB_TEST_MONGO_PORT")
    if os.getenv("PB_TEST_ATLAS") == "1":
        uri = load_mongo_settings().uri
    elif port:
        uri = f"mongodb://127.0.0.1:{int(port)}/?directConnection=true"
    else:
        pytest.skip("Opt in with PB_TEST_ATLAS=1 or PB_TEST_MONGO_PORT")
    name = "pb_test_" + uuid4().hex[:24]
    key = secrets.token_urlsafe(32)
    cipher = Fernet.generate_key()
    monkeypatch.setenv("MONGODB_URI", uri)
    monkeypatch.setenv("MONGODB_DATABASE", name)
    monkeypatch.setenv("PB_SIGNING_SECRET", key)
    monkeypatch.setenv("PB_PAYLOAD_KEY", cipher.decode())
    monkeypatch.setenv("PB_PROJECT_ID", "proj_integration")
    monkeypatch.setenv("PB_SOURCE_ID", "src_checkout")
    with MongoClient(uri, serverSelectionTimeoutMS=10000) as client:
        db = client[name]
        try:
            db.projects.insert_one({"_id": "proj_integration", "slug": "integration"})
            for source in ("src_checkout", "other"):
                db.sources.insert_one({
                    "_id": source, "project_id": "proj_integration", "org_id": "org_demo",
                    "endpoint_ids": list(ROUTES), "status": "active", "name": source,
                })
            for route in ROUTES:
                db.endpoints.insert_one(
                    {
                        "_id": route,
                        "project_id": "proj_integration",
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
        original = client.get("/v1/events").json()[0]["receipt"]
        assert original == {k: v for k, v in receipt.items() if k not in ("duplicate", "request_id")}
        db.deliveries.update_one({"_id": receipt["destinations"][0]["delivery_id"]},
                                 {"$set": {"status": "delivered"}})
        history = client.get("/v1/events").json()[0]
        assert history["receipt"] == original
        assert any(d["status"] == "delivered" for d in history["deliveries"])
        assert "payload_encrypted" not in history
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

def test_workspace_isolation_and_replay(storage, monkeypatch):
    db, key, _ = storage
    raw, headers = signed_sample("real_route_check", key)
    with TestClient(create_app()) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/v1/events").json() == []
        sources = client.get("/v1/sources").json()["sources"]
        assert sum(s["configured"] for s in sources) == 1
        assert len(sources[0]["destinations"]) == 3
        assert client.post(URL, content=raw, headers=headers).status_code == 202
        event = client.get("/v1/events").json()[0]
        assert len(event["deliveries"]) == 3
        assert event["external_event_id"] == "real_route_check"
        assert "payload" not in event and "payload_encrypted" not in event
        delivery = event["deliveries"][0]["delivery_id"]
        path = "/v1/deliveries/" + delivery
        assert not client.get(path + "/preview").json()["eligible"]
        db.deliveries.update_one({"_id": delivery}, {"$set": {"status": "rejected"}})
        assert client.get(path + "/preview").json()["eligible"]
        args = {"headers": {"Idempotency-Key": "integration_key_187"},
                "json": {"reason": "Mapping corrected", "expected_generation": 1}}
        response = client.post(path + "/replay", **args)
        assert response.status_code == 202
        assert client.post(path + "/replay", **args).json() == response.json()
        assert counts(db) == [1, 3, 4]
        assert db.replay_audits.count_documents({}) == 1
        delivery_row = client.get("/v1/events").json()[0]["deliveries"][0]
        assert delivery_row["status"] == "replay_queued" and delivery_row["attempts"] == []
    db.projects.insert_one({"_id": "proj_empty", "slug": "empty"})
    monkeypatch.setenv("PB_PROJECT_ID", "proj_empty")
    with TestClient(create_app()) as client:
        assert client.get("/v1/events").json() == []
        assert client.get("/v1/sources").json()["sources"] == []
        assert client.get(path + "/preview").status_code == 404
        assert client.post(path + "/replay", **args).status_code == 404

    monkeypatch.setenv("PB_PROJECT_ID", "")
    with TestClient(create_app()) as client:
        assert client.get("/readyz").status_code == 200
        assert client.get("/v1/events").json() == []
        assert client.get("/v1/sources").json() == {"project": None, "sources": []}
        assert client.get(path + "/preview").status_code == 404
        assert client.post(URL, content=raw, headers=headers).status_code == 401
        assert client.post("/local/sample/check").status_code == 404
        assert counts(db) == [1, 3, 4]


def test_dashboard_setup(storage, monkeypatch):
    db, _, cipher = storage
    monkeypatch.setenv("PB_PROJECT_ID", "")
    monkeypatch.setenv("PB_SOURCE_ID", "")
    opts = {"base_url": "http://localhost:8000", "client": ("127.0.0.1", 8888)}
    headers = {"Origin": "http://localhost:5173", "X-PB-Setup": "1"}
    path = "/v1/setup/sources"
    target = {"name": "Receiver", "url": "https://receiver.example.org/hooks/private-url"}
    body = {"project": "Integration", "name": "Publisher", "destinations": [target]}
    with TestClient(create_app(), **opts) as c:
        assert c.post(path, json=body).status_code == 403
        assert c.post(path, json=body, headers={**headers, "Origin": "https://wrong.invalid"}).status_code == 403
        for url in ["http://host.org", "https://127.0.0.1", "https://user:pwd@host.org"]:
            bad = {**body, "destinations": [{**target, "url": url}]}
            assert c.post(path, json=bad, headers=headers).status_code == 422
        r = c.post(path, json=body, headers=headers)
        assert r.status_code == 201
        assert r.headers["cache-control"] == "no-store"
        sid, key = r.json()["id"], r.json()["secret"]
        assert c.post(path, json=body, headers=headers).status_code == 409
        assert c.post(path, json={**body, "project": None}, headers=headers).status_code == 409
        assert db.sources.count_documents({"project_id": r.json()["project"]}) == 1
        assert cipher.decrypt(db.endpoints.find_one({"name":"Receiver"})["destination_encrypted"]).decode() == target["url"]
        assert key not in str(db.sources.find_one({"_id": sid}))
    with TestClient(create_app(), **opts) as c:
        listing = c.get("/v1/sources")
        assert key not in listing.text and target["url"] not in listing.text
        assert listing.json()["sources"][0]["configured"]
        route = "/v1/events/" + sid
        raw, signed = signed_sample("first", key)
        assert c.post(route, content=raw, headers=signed).status_code == 202
        rotated = c.post(path + "/" + sid + "/rotate", headers=headers)
        assert rotated.status_code == 200
        assert c.post(route, content=raw, headers=signed).status_code == 401
        raw, signed = signed_sample("second", rotated.json()["secret"])
        assert c.post(route, content=raw, headers=signed).status_code == 202
        assert len(c.get("/v1/events").json()) == 2


def test_worker_success_retry_and_uncertainty(storage, monkeypatch):
    from backend.worker import process
    from backend.db import load_mongo_settings, create_mongo_client

    db, _, cipher = storage
    monkeypatch.setenv("PB_PROJECT_ID", "")
    monkeypatch.setenv("PB_SOURCE_ID", "")
    headers = {"Origin": "http://localhost:5173", "X-PB-Setup": "1"}
    target = {"name": "Orders", "url": "https://api.example.org/receive", "idempotent": True}
    with TestClient(create_app(), base_url="http://localhost:8000", client=("127.0.0.1", 8877)) as c:
        setup = c.post("/v1/setup/sources", headers=headers, json={
            "project": "Test", "name": "Test", "destinations": [target],
        }).json()
        path = "/v1/events/" + setup["id"]
        for i in range(2):
            raw, signed = signed_sample("event_" + str(i), setup["secret"])
            assert c.post(path, content=raw, headers=signed).status_code == 202

        seen = []
        codes = iter([429, None, 204])
        def send(url, payload, operation, event_id, hosts, attempt_id):
            assert url == target["url"] and payload == raw
            seen.append(operation)
            return next(codes)

        async def exercise():
            settings = load_mongo_settings()
            client = create_mongo_client(settings.uri)
            database = client[settings.database]
            try:
                for _ in range(2):
                    assert await process(database, setup["project"], cipher, set(), send)
                assert not await process(database, setup["project"], cipher, set(), send)
                from backend import worker
                from backend.workspace import utc
                pending = await database.outbox.find_one({"status": "pending"})
                monkeypatch.setattr(worker, "utc_now", lambda: utc(pending["due_at"]))
                assert await process(database, setup["project"], cipher, set(), send)
            finally:
                await client.close()

        asyncio.run(exercise())
        assert seen[0] == seen[2] and seen[0] != seen[1]
        events = c.get("/v1/events").json()
        assert {e["deliveries"][0]["status"] for e in events} == {"delivered", "outcome_unknown"}
        for event in events:
            detail = c.get("/v1/events/" + event["event_id"]).json()
            assert detail == event
            delivery = detail["deliveries"][0]
            outcomes = [a["outcome"] for a in delivery["attempts"]]
            if delivery["status"] == "delivered":
                assert outcomes == ["rate_limited", "accepted"]
                assert [a["trigger"] for a in delivery["attempts"]] == ["initial", "retry"]
                assert len({a["attempt_id"] for a in delivery["attempts"]}) == 2
                assert delivery["attempts"][0]["next_retry_at"].endswith("Z")
            else:
                assert outcomes == ["timeout"]
        assert db.outbox.count_documents({"status": "completed"}) == 2


def test_source_listing_excludes_foreign_routes_and_secrets(storage):
    db, _, _ = storage
    db.endpoints.insert_one({
        "_id": "foreign", "project_id": "unrelated", "name": "Private", "status": "active",
    })
    db.endpoints.update_one({"_id": ROUTES[0]}, {"$set": {"destination_encrypted": b"private"}})
    db.sources.insert_many([
        {"_id": "empty", "project_id": "proj_integration", "status": "inactive"},
        {"_id": "mixed", "project_id": "proj_integration", "status": "active",
         "name": "Mixed", "endpoint_ids": ["foreign", ROUTES[0], "missing", ROUTES[0]]},
        {"_id": "unrelated", "project_id": "unrelated", "endpoint_ids": ["foreign"]},
    ])
    with TestClient(create_app()) as client:
        response = client.get("/v1/sources")
        assert response.status_code == 200
        rows = {s["id"]: s for s in response.json()["sources"]}
        assert set(rows) == {"empty", "mixed", "src_checkout", "other"}
        assert rows["empty"]["destinations"] == []
        assert rows["mixed"] == {
            "id": "mixed", "name": "Mixed", "configured": False, "managed": False,
            "destinations": [{"name": ROUTES[0], "status": "active"}],
        }
        assert rows["src_checkout"]["configured"]
        assert len(rows["other"]["destinations"]) == 3


def test_event_pages_stable_with_equal_timestamps_and_new_inserts(storage, monkeypatch):
    from datetime import datetime, timedelta, timezone

    monkeypatch.setenv("FRONTEND_URL", "http://localhost:5173")
    db, key, _ = storage
    with TestClient(create_app()) as client:
        for i in range(7):
            raw, headers = signed_sample(f"page_{i}", key)
            assert client.post(URL, content=raw, headers=headers).status_code == 202
        stamp = datetime(2026, 1, 1, tzinfo=timezone.utc)
        db.events.update_many({}, {"$set": {"created_at": stamp}})
        ordered = sorted(db.events.distinct("event_id"), reverse=True)
        first = client.get(
            "/v1/events?limit=3&project_id=proj_integration",
            headers={"Origin": "http://localhost:5173"},
        )
        assert "x-next-cursor" in first.headers["access-control-expose-headers"].lower()
        assert [e["event_id"] for e in first.json()] == ordered[:3]
        assert first.headers["cache-control"] == "no-store"
        cursor = first.headers["x-next-cursor"]
        raw, headers = signed_sample("later", key)
        assert client.post(URL, content=raw, headers=headers).status_code == 202
        db.events.update_one({"external_event_id": "later"},
                             {"$set": {"created_at": stamp + timedelta(seconds=1)}})
        seen = ordered[:3]
        for size in (3, 1):
            page = client.get("/v1/events", params={"limit": 3, "cursor": cursor})
            assert page.status_code == 200
            assert len(page.json()) == size
            seen.extend(e["event_id"] for e in page.json())
            cursor = page.headers.get("x-next-cursor")
        assert cursor is None and seen == ordered
        assert client.get("/v1/events").json()[0]["external_event_id"] == "later"
        for params in ({"status": "broken"}, {"limit": 0}, {"limit": 101}):
            assert client.get("/v1/events", params=params).status_code == 422
        for token in ("bad", "", "[]", "!" * 100):
            invalid = client.get("/v1/events", params={"cursor": token})
            assert invalid.status_code == 400
            assert invalid.json()["error"]["request_id"] == invalid.headers["x-request-id"]
        assert client.get("/v1/events?project_id=other").status_code == 403


def test_event_status_filters_before_paging_and_keeps_siblings(storage):
    db, key, _ = storage
    with TestClient(create_app()) as client:
        ids = []
        for i in range(4):
            raw, headers = signed_sample(f"status_{i}", key)
            ids.append(client.post(URL, content=raw, headers=headers).json()["event_id"])
        db.deliveries.update_many(
            {"event_id": {"$in": ids[:2]}, "endpoint_id": {"$in": ROUTES[:2]}},
            {"$set": {"status": "rejected"}},
        )
        db.deliveries.update_one({"event_id": ids[3]}, {"$set": {"project_id": "foreign", "status": "rejected"}})
        params = {"limit": 1, "status": "rejected"}
        first = client.get("/v1/events", params=params)
        assert len(first.json()) == 1
        assert len(first.json()[0]["deliveries"]) == 3
        cursor = first.headers["x-next-cursor"]
        second = client.get("/v1/events", params={**params, "cursor": cursor})
        assert "x-next-cursor" not in second.headers
        assert {first.json()[0]["event_id"], second.json()[0]["event_id"]} == set(ids[:2])
        assert client.get("/v1/events?status=delivered").json() == []
        assert client.get("/v1/events", params={"cursor": cursor, "status": "queued"}).status_code == 400
        client.app.state.project = "foreign"
        assert client.get("/v1/events", params={**params, "cursor": cursor}).status_code == 400


def test_event_detail_by_internal_id_with_three_queued_destinations(storage):
    db, key, _ = storage
    raw = b'{"event_type":"payment.confirmed","private":"hidden-payment-data"}'
    with TestClient(create_app()) as client:
        receipt = client.post(URL, content=raw, headers=signed_body("payment_10", key, raw)).json()
        path = "/v1/events/" + receipt["event_id"]
        for i in range(7):
            body, headers = signed_sample(f"later_{i}", key)
            assert client.post(URL, content=body, headers=headers).status_code == 202
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-request-id"] != receipt["request_id"]
        detail = response.json()
        assert detail["event_id"] == receipt["event_id"]
        assert detail["event_type"] == "payment.confirmed"
        assert detail["external_event_id"] == "payment_10"
        assert detail["receipt"]["destinations"] == receipt["destinations"]
        assert {d["delivery_id"] for d in detail["deliveries"]} == {
            d["delivery_id"] for d in receipt["destinations"]
        }
        assert len(detail["deliveries"]) == 3
        assert all(d["status"] == "queued" and d["attempts"] == [] for d in detail["deliveries"])
        assert "hidden-payment-data" not in response.text and "payload" not in response.text
        assert client.get("/v1/events/payment_10").status_code == 404
        assert counts(db) == [8, 24, 24]


def test_event_detail_is_scoped_even_with_foreign_delivery(storage):
    db, key, _ = storage
    raw, headers = signed_sample("scoped", key)
    with TestClient(create_app()) as client:
        eid = client.post(URL, content=raw, headers=headers).json()["event_id"]
        path = "/v1/events/" + eid
        db.deliveries.insert_one({
            "_id": "foreign_delivery", "project_id": "other", "event_id": eid,
            "endpoint_id": "ep_other", "destination_name": "private-receiver",
        })
        response = client.get(path + "?project_id=proj_integration")
        assert response.status_code == 200
        assert len(response.json()["deliveries"]) == 3
        assert "private-receiver" not in response.text
        for url in (path + "?project_id=other", "/v1/events/missing", "/v1/events/bad.id"):
            error = client.get(url)
            assert error.status_code == 404
            assert error.json()["error"]["request_id"] == error.headers["x-request-id"]
        for project in ("other", None):
            client.app.state.project = project
            error = client.get(path)
            assert error.status_code == 404 and eid not in error.text
            assert error.json()["error"]["code"] == "NOT_FOUND"


def test_event_detail_separates_attempts_and_masks_receiver_data(storage):
    from datetime import datetime, timezone

    db, key, _ = storage
    raw, headers = signed_sample("masked", key)
    with TestClient(create_app()) as client:
        eid = client.post(URL, content=raw, headers=headers).json()["event_id"]
        stamp = datetime.now(timezone.utc)
        attempt = {
            "attempt_id": "att_a", "attempt_number": 1, "outcome": "accepted",
            "http_status": 204, "latency_ms": 92, "started_at": stamp,
            "evidence": "secret-body", "raw_headers": "secret-header",
        }
        db.deliveries.update_one({"event_id": eid, "endpoint_id": ROUTES[0]}, {"$set": {
            "status": "delivered", "attempts": [attempt, {"outcome": "replay_queued"}],
        }})
        db.deliveries.update_one({"event_id": eid, "endpoint_id": ROUTES[1]}, {"$set": {
            "status": "outcome_unknown", "attempts": [
                {**attempt, "attempt_id": "att_b", "outcome": "timeout", "http_status": None},
            ],
        }})
        response = client.get("/v1/events/" + eid)
        assert response.status_code == 200
        assert "secret-" not in response.text and "secret-" not in client.get("/v1/events").text
        detail = response.json()
        assert all(d["status"] == "queued" for d in detail["receipt"]["destinations"])
        destinations = {d["destination_id"]: d for d in detail["deliveries"]}
        a, b, c = (destinations[route]["attempts"] for route in ROUTES)
        assert len(a) == len(b) == 1 and c == []
        assert a[0]["http_status"] == 204 and a[0]["latency_ms"] == 92
        assert a[0]["started_at"].endswith("Z") and a[0]["evidence"]
        assert b[0]["outcome"] == "timeout" and b[0]["http_status"] is None
        assert detail == client.get("/v1/events").json()[0]


def test_event_detail_legacy_record_and_unavailable_store(storage):
    db, key, _ = storage
    raw, headers = signed_sample("legacy", key)
    with TestClient(create_app()) as client:
        eid = client.post(URL, content=raw, headers=headers).json()["event_id"]
        path = "/v1/events/" + eid
        db.events.update_one({"event_id": eid}, {"$unset": {"receipt": "", "source_name": ""}})
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["receipt"] is None
        assert response.json()["source_name"] == "src_checkout"
        assert len(response.json()["deliveries"]) == 3
        client.app.state.mongo_db = None
        unavailable = client.get(path)
        assert unavailable.status_code == 503
        assert unavailable.json()["error"]["request_id"] == unavailable.headers["x-request-id"]


def test_worker_controlled_payment_and_competing_leases(storage):
    import hashlib
    from datetime import datetime
    from backend.tests.controlled_receiver import ROUTES as receivers, success_receiver

    db, key, cipher = storage
    db.sources.update_one({"_id": "src_checkout"}, {"$set": {"endpoint_ids": list(ROUTES[:2])}})
    for endpoint, name, url in zip(ROUTES[:2], ("Orders", "Team Chat"), receivers):
        db.endpoints.update_one({"_id": endpoint}, {"$set": {
            "name": name, "org_id": "org_demo", "config_version": 1,
            "destination_encrypted": cipher.encrypt(url.encode()),
        }})
    raw = b'{"event_type":"payment.confirmed","amount":4200}'
    signed = signed_body("day11_payment", key, raw)
    with TestClient(create_app()) as api, success_receiver() as (send, receipts):
        result = api.post(URL, content=raw, headers=signed)
        assert result.status_code == 202
        event_id = result.json()["event_id"]
        assert api.post(URL, content=raw, headers=signed).json()["duplicate"]
        assert sum(run_workers(cipher, send, 6)) == 2
        assert run_workers(cipher, send, 1) == [False]
        assert counts(db) == [1, 2, 2]
        assert len(receipts) == 2
        assert db.outbox.count_documents({
            "status": "completed", "lease": {"$exists": False}, "lease_until": {"$exists": False},
        }) == 2
        event = api.get("/v1/events/" + event_id).json()
        by_name = {d["destination_name"]: d for d in event["deliveries"]}
        assert set(by_name) == {"Orders", "Team Chat"}
        assert len({r["attempt_id"] for r in receipts}) == 2
        for name, (path, status) in zip(("Orders", "Team Chat"), receivers.values()):
            delivery = by_name[name]
            assert delivery["status"] == "delivered"
            attempt, = delivery["attempts"]
            assert attempt["outcome"] == "accepted" and attempt["http_status"] == status
            assert attempt["attempt_number"] == 1 and attempt["trigger"] == "initial"
            assert attempt["latency_ms"] >= 0 and attempt["started_at"].endswith("Z")
            assert datetime.fromisoformat(attempt["finished_at"]) >= datetime.fromisoformat(attempt["started_at"])
            assert {
                "path": path, "event_id": event_id, "operation_key": delivery["operation_key"],
                "attempt_id": attempt["attempt_id"], "content_type": "application/json",
                "body_hash": hashlib.sha256(raw).hexdigest(),
            } in receipts
            print(name, status, attempt["attempt_id"], "one matching receipt")


def run_workers(cipher, transport, count, project="proj_integration"):
    from backend.db import create_mongo_client
    from backend.worker import process

    async def run():
        settings = load_mongo_settings()
        client = create_mongo_client(settings.uri)
        try:
            return await asyncio.gather(*(
                process(client[settings.database], project, cipher, set(), transport)
                for _ in range(count)
            ))
        finally:
            await client.close()

    return asyncio.run(run())


def test_worker_expired_lease_keeps_attempt_identity_without_resend(storage):
    from datetime import datetime, timedelta, timezone

    db, key, cipher = storage
    raw, headers = signed_sample("expired", key)
    with TestClient(create_app()) as api:
        eid = api.post(URL, content=raw, headers=headers).json()["event_id"]
        db.outbox.update_many({}, {"$set": {"status": "blocked"}})
        started = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(minutes=2)
        db.outbox.update_one({}, {"$set": {
            "status": "sending", "lease": "lost", "lease_until": started + timedelta(seconds=90),
            "attempt_id": "att_interrupted", "started_at": started,
        }})
        assert run_workers(cipher, lambda *a: pytest.fail("uncertain delivery was resent"), 1) == [True]
        event = api.get("/v1/events/" + eid).json()
        delivery, = [d for d in event["deliveries"] if d["status"] == "outcome_unknown"]
        attempt, = delivery["attempts"]
        assert attempt["attempt_id"] == "att_interrupted"
        assert attempt["outcome"] == "interrupted"
        assert attempt["started_at"] == started.strftime("%Y-%m-%dT%H:%M:%SZ")
        assert attempt["latency_ms"] is None and attempt["finished_at"] is None
        preview = api.get("/v1/deliveries/" + delivery["delivery_id"] + "/preview").json()
        assert not preview["eligible"] and "lease expired" in preview["blockers"][0]


def test_worker_replay_has_new_attempt_and_stable_operation_key(storage):
    db, key, cipher = storage
    db.sources.update_one({"_id": "src_checkout"}, {"$set": {"endpoint_ids": [ROUTES[0]]}})
    db.endpoints.update_one({"_id": ROUTES[0]}, {"$set": {
        "org_id": "org_demo", "config_version": 1,
        "destination_encrypted": cipher.encrypt(b"https://orders.example.org/payment"),
    }})
    seen = []

    def respond(url, body, operation, event_id, hosts, attempt_id):
        seen.append((operation, attempt_id))
        return 400 if len(seen) == 1 else 204

    with TestClient(create_app()) as api:
        raw, headers = signed_sample("recovery", key)
        receipt = api.post(URL, content=raw, headers=headers).json()
        assert run_workers(cipher, respond, 1) == [True]
        delivery_id = receipt["destinations"][0]["delivery_id"]
        replay = api.post(
            f"/v1/deliveries/{delivery_id}/replay",
            headers={"Idempotency-Key": "day11-replay"},
            json={"reason": "Mapping corrected", "expected_generation": 1},
        )
        assert replay.status_code == 202
        assert run_workers(cipher, respond, 2).count(True) == 1
        delivery, = api.get("/v1/events/" + receipt["event_id"]).json()["deliveries"]
        assert delivery["status"] == "delivered"
        assert [a["trigger"] for a in delivery["attempts"]] == ["initial", "replay"]
        assert [a["attempt_number"] for a in delivery["attempts"]] == [1, 2]
        assert seen[0][0] == seen[1][0] == delivery["operation_key"]
        assert seen[0][1] != seen[1][1]


def test_worker_skips_stale_generation_and_foreign_jobs(storage):
    db, key, cipher = storage
    raw, headers = signed_sample("stale", key)
    with TestClient(create_app()) as api:
        assert api.post(URL, content=raw, headers=headers).status_code == 202
        db.outbox.update_one({}, {"$set": {"project_id": "elsewhere"}})
        db.deliveries.update_many({}, {"$inc": {"generation": 1}})
        assert sum(run_workers(cipher, lambda *a: pytest.fail("stale job sent"), 4)) == 2
        assert db.outbox.count_documents({"status": "blocked", "lease": {"$exists": False}}) == 2
        assert db.outbox.count_documents({"project_id": "elsewhere", "status": "pending"}) == 1
        assert db.deliveries.count_documents({"attempts": []}) == 3


def test_retry_after_is_durable_exclusive_and_deduplicated(storage, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from backend import worker
    from backend.tests.controlled_receiver import ROUTES as receivers, success_receiver

    db, key, cipher = storage
    db.sources.update_one({"_id": "src_checkout"}, {"$set": {"endpoint_ids": list(ROUTES[:2])}})
    for ep, url in zip(ROUTES[:2], receivers):
        db.endpoints.update_one({"_id": ep}, {"$set": {
            "org_id": "org_demo", "config_version": 1, "idempotent": True,
            "destination_encrypted": cipher.encrypt(url.encode()),
        }})
    raw, headers = signed_sample("day12", key)
    with success_receiver(retry_after=95) as (send, receipts):
        with TestClient(create_app()) as api:
            eid = api.post(URL, content=raw, headers=headers).json()["event_id"]
            now = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=1)
            monkeypatch.setattr(worker, "utc_now", lambda: now)
            assert sum(run_workers(cipher, send, 3)) == 2
            deliveries = api.get("/v1/events/" + eid).json()["deliveries"]
            waiting, = [d for d in deliveries if d["status"] == "pending"]
            first, = waiting["attempts"]
            assert first["retry_reason"] == "receiver"
            due = datetime.fromisoformat(first["next_retry_at"])
            assert due == now + timedelta(seconds=95)
            job = db.outbox.find_one({"aggregate_id": waiting["delivery_id"]})
            assert job["due_at"].replace(tzinfo=timezone.utc) == due
            assert job["status"] == "pending" and "lease" not in job
        # Reopen the API and the worker client. Do not rewrite the stored deadline.
        with TestClient(create_app()) as api:
            now = due - timedelta(milliseconds=1)
            assert run_workers(cipher, send, 1) == [False]
            assert len(receipts) == 2
            now = due
            assert sum(run_workers(cipher, send, 4)) == 1
            result = api.get("/v1/events/" + eid).json()
            assert all(d["status"] == "delivered" for d in result["deliveries"])
            orders = next(d for d in result["deliveries"] if d["delivery_id"] == waiting["delivery_id"])
            assert [a["http_status"] for a in orders["attempts"]] == [429, 204]
            assert orders["attempts"][-1]["next_retry_at"] is None
            assert db.outbox.count_documents({"status": "completed", "due_at": {"$exists": True}}) == 0
            sends = [r for r in receipts if r["path"] == "/orders"]
            assert len(receipts) == 3 and len(sends) == 2
            assert sends[0]["operation_key"] == sends[1]["operation_key"]
            assert sends[0]["attempt_id"] != sends[1]["attempt_id"]
            assert sends[0]["body_hash"] == sends[1]["body_hash"]
            assert sum(r["applied"] for r in sends) == 1


def test_extended_retry_setup_and_exhaustion(storage, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from backend import worker

    db, _, cipher = storage
    monkeypatch.setenv("PB_PROJECT_ID", "")
    monkeypatch.setenv("PB_SOURCE_ID", "")
    monkeypatch.setattr("backend.retry.uniform", lambda low, high: high)
    target = {"name": "CRM", "url": "https://crm.example.org/sync", "retry_transient": True}
    body = {"project": "Retry", "name": "Checkout", "destinations": [target]}
    headers = {"Origin": "http://localhost:5173", "X-PB-Setup": "1"}
    with TestClient(create_app(), base_url="http://localhost:8000", client=("127.0.0.1", 8877)) as api:
        path = "/v1/setup/sources"
        assert api.post(path, headers=headers, json=body).status_code == 422
        target["idempotent"] = True
        setup = api.post(path, headers=headers, json=body).json()
        raw, signed = signed_sample("extended", setup["secret"])
        eid = api.post("/v1/events/" + setup["id"], content=raw, headers=signed).json()["event_id"]
        now = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(seconds=1)
        monkeypatch.setattr(worker, "utc_now", lambda: now)
        responses = iter([503, None, 408, 429, 503])
        def unavailable(*args):
            return next(responses)
        for index, delay in enumerate((5, 10, 20, 40, None)):
            assert run_workers(cipher, unavailable, 1, setup["project"]) == [True]
            detail = api.get("/v1/events/" + eid)
            assert detail.headers["X-PB-Server-Time"]
            delivery, = detail.json()["deliveries"]
            attempt = delivery["attempts"][-1]
            assert attempt["attempt_number"] == index + 1
            if delay:
                assert delivery["status"] == "pending" and attempt["retry_reason"] == "backoff"
                now += timedelta(seconds=delay)
                assert datetime.fromisoformat(attempt["next_retry_at"]) == now
        assert delivery["status"] == "outcome_unknown"
        assert attempt["retry_reason"] == "exhausted" and attempt["next_retry_at"] is None
        assert run_workers(cipher, unavailable, 1, setup["project"]) == [False]
        assert db.outbox.count_documents({"status": "completed", "retries": 4}) == 1
