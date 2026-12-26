from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from backend import db as mongo_db_module
from backend import worker
from backend.tests.member_client import create_member_app as create_app
from backend.tests.controlled_receiver import success_receiver


class _FakeUpdateResult:
    def __init__(self, matched_count: int, upserted_id: Any = None) -> None:
        self.matched_count = matched_count
        self.upserted_id = upserted_id


class _FakeSession:
    def __init__(self, db: _FakeRecoveryDB) -> None:
        self._db = db

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def with_transaction(self, fn: Any, write_concern: Any = None) -> Any:
        snapshot = {
            name: deepcopy(col.docs) for name, col in self._db._collections().items()
        }
        try:
            return await fn(self)
        except Exception:
            for name, docs in snapshot.items():
                self._db[name].docs = docs
            raise


class _FakeClient:
    def __init__(self, db: _FakeRecoveryDB) -> None:
        self._db = db

    def start_session(self) -> _FakeSession:
        return _FakeSession(self._db)


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []
        self.raise_on_update = False

    async def create_index(self, keys: Any, *, name: str, unique: bool = False, **kwargs: Any) -> str:
        self.indexes.append({"name": name, "keys": keys, "unique": unique})
        return name

    def _matches(self, doc: dict[str, Any], filt: dict[str, Any]) -> bool:
        for key, val in filt.items():
            if key == "$or":
                if not any(self._matches(doc, branch) for branch in val):
                    return False
            elif isinstance(val, dict):
                actual = doc.get(key)
                if "$in" in val and actual not in val["$in"]:
                    return False
                if "$lte" in val and (actual is None or actual > val["$lte"]):
                    return False
                if "$exists" in val and (key in doc) != val["$exists"]:
                    return False
            elif doc.get(key) != val:
                return False
        return True

    async def find_one(
        self,
        filt: dict[str, Any],
        projection: dict[str, int] | None = None,
        sort: Any = None,
        session: Any = None,
    ) -> dict[str, Any] | None:
        matches = [doc for doc in self.docs if self._matches(doc, filt)]
        if not matches:
            return None
        if sort:
            key, direction = sort[0]
            matches.sort(key=lambda d: d.get(key), reverse=(direction < 0))
        return deepcopy(matches[0])

    async def insert_one(self, doc: dict[str, Any], session: Any = None) -> None:
        self.docs.append(deepcopy(doc))

    async def update_one(
        self,
        filt: dict[str, Any],
        update: dict[str, Any],
        *,
        upsert: bool = False,
        session: Any = None,
    ) -> _FakeUpdateResult:
        if self.raise_on_update:
            raise PyMongoError("simulated heartbeat write error")
        for doc in self.docs:
            if self._matches(doc, filt):
                for k, v in update.get("$set", {}).items():
                    doc[k] = deepcopy(v)
                for k in update.get("$unset", {}):
                    doc.pop(k, None)
                for k, delta in update.get("$inc", {}).items():
                    doc[k] = doc.get(k, 0) + delta
                for k, item in update.get("$push", {}).items():
                    doc.setdefault(k, []).append(deepcopy(item))
                return _FakeUpdateResult(matched_count=1)
        if upsert:
            new_doc = deepcopy(update.get("$setOnInsert", {}))
            for k, v in update.get("$set", {}).items():
                new_doc[k] = deepcopy(v)
            self.docs.append(new_doc)
            return _FakeUpdateResult(matched_count=0, upserted_id=new_doc.get("_id"))
        return _FakeUpdateResult(matched_count=0)

    async def find_one_and_update(
        self,
        filt: dict[str, Any],
        update: Any,
        *,
        sort: Any = None,
        return_document: Any = None,
        session: Any = None,
    ) -> dict[str, Any] | None:
        matches = [doc for doc in self.docs if self._matches(doc, filt)]
        if not matches:
            return None
        if sort:
            matches.sort(key=lambda d: (d.get("created_at"), d.get("_id")))
        doc = matches[0]
        if isinstance(update, list):
            was_sending = doc.get("status") == "sending"
            for stage in update:
                for k, expr in stage.get("$set", {}).items():
                    if isinstance(expr, dict) and "$cond" in expr:
                        _cond, true_val, false_val = expr["$cond"]
                        chosen = true_val if was_sending else false_val
                        if isinstance(chosen, dict) and "$ifNull" in chosen:
                            field_name = chosen["$ifNull"][0].lstrip("$")
                            doc[k] = doc.get(field_name) or chosen["$ifNull"][1]
                        else:
                            doc[k] = chosen
                    elif isinstance(expr, dict) and "$eq" in expr:
                        doc[k] = was_sending
                    else:
                        doc[k] = deepcopy(expr)
        else:
            for k, v in update.get("$set", {}).items():
                doc[k] = deepcopy(v)
            for k, delta in update.get("$inc", {}).items():
                doc[k] = doc.get(k, 0) + delta
        return deepcopy(doc)


class _FakeRecoveryDB:
    def __init__(self) -> None:
        self.client = _FakeClient(self)
        self.endpoints = _FakeCollection()
        self.sources = _FakeCollection()
        self.events = _FakeCollection()
        self.deliveries = _FakeCollection()
        self.outbox = _FakeCollection()
        self.projects = _FakeCollection()
        self.replay_idempotency = _FakeCollection()
        self.replay_audits = _FakeCollection()
        self.worker_heartbeats = _FakeCollection()
        self.sandbox_runs = _FakeCollection()

    def _collections(self) -> dict[str, _FakeCollection]:
        return {
            "endpoints": self.endpoints,
            "events": self.events,
            "deliveries": self.deliveries,
            "outbox": self.outbox,
            "projects": self.projects,
            "replay_idempotency": self.replay_idempotency,
            "replay_audits": self.replay_audits,
            "worker_heartbeats": self.worker_heartbeats,
            "sandbox_runs": self.sandbox_runs,
        }

    def __getitem__(self, name: str) -> _FakeCollection:
        return getattr(self, name)


def test_heartbeat_never_falls_back_to_another_project() -> None:
    db = _FakeRecoveryDB()
    asyncio.run(worker.record_heartbeat(db, "wrk_private", "other"))
    app = create_app(mongo_db=db)  # type: ignore[arg-type]
    with TestClient(app) as client:
        for project in (None, "empty_project"):
            app.state.project = project
            response = client.get("/v1/worker/heartbeat")
            assert response.status_code == 200
            assert response.json() == {"status": "unknown", "worker_id": None, "last_heartbeat_at": None}


def test_worker_heartbeat_creates_updates_and_survives_errors() -> None:
    db = _FakeRecoveryDB()
    t1 = datetime(2026, 12, 21, 12, 0, 0, tzinfo=timezone.utc)
    t2 = t1 + timedelta(seconds=5)

    asyncio.run(mongo_db_module.ensure_indexes(db))  # type: ignore[arg-type]
    assert any(
        idx["name"] == "uniq_worker_heartbeat_id" and idx["unique"]
        for idx in db.worker_heartbeats.indexes
    )

    assert asyncio.run(worker.record_heartbeat(db, "wrk_primary", "proj_15", now=t1)) is True
    assert asyncio.run(worker.record_heartbeat(db, "wrk_primary", "proj_15", now=t2)) is True
    assert len(db.worker_heartbeats.docs) == 1
    assert db.worker_heartbeats.docs[0]["last_heartbeat_at"] == t2

    app = create_app(mongo_db=db)  # type: ignore[arg-type]
    with TestClient(app) as client:
        app.state.project = "proj_15"
        res = client.get("/v1/worker/heartbeat")
        assert res.status_code == 200
        body = res.json()
        assert body["worker_id"] == "wrk_primary"
        assert body["status"] == "running"
        assert body["last_heartbeat_at"].startswith("2026-12-21T12:00:05")

    # Heartbeat DB failure does not raise and returns False safely.
    db.worker_heartbeats.raise_on_update = True
    assert asyncio.run(worker.record_heartbeat(db, "wrk_primary", "proj_15")) is False


def test_expired_lease_recovery_preserves_attempt_id_and_reconciles_remaining_deliveries() -> None:
    key = Fernet.generate_key()
    cipher = Fernet(key)
    db = _FakeRecoveryDB()
    now = datetime.now(timezone.utc)
    project_id = "proj_day15"
    org_id = "org_day15"

    async def seed() -> None:
        await db.endpoints.insert_one({
            "_id": "ep_crm",
            "org_id": org_id,
            "project_id": project_id,
            "name": "CRM sync",
            "status": "active",
            "config_version": 3,
            "destination_encrypted": cipher.encrypt(b"https://crm.example.org/payment"),
        })
        await db.endpoints.insert_one({
            "_id": "ep_orders",
            "org_id": org_id,
            "project_id": project_id,
            "name": "Orders API",
            "status": "active",
            "config_version": 1,
            "destination_encrypted": cipher.encrypt(b"https://orders.example.org/payment"),
        })
        await db.endpoints.insert_one({
            "_id": "ep_chat",
            "org_id": org_id,
            "project_id": project_id,
            "name": "Team chat",
            "status": "active",
            "config_version": 1,
            "destination_encrypted": cipher.encrypt(b"https://chat.example.org/payment"),
        })
        await db.events.insert_one({
            "_id": "evt_104_run",
            "org_id": org_id,
            "project_id": project_id,
            "payload_encrypted": cipher.encrypt(b'{"event_type":"payment.confirmed","amount":4900}'),
            "payload_expires_at": now + timedelta(hours=24),
        })
        # CRM delivery was mid-send when the previous worker stopped (expired lease).
        await db.deliveries.insert_one({
            "_id": "del_crm_inflight",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_104_run",
            "endpoint_id": "ep_crm",
            "destination_name": "CRM sync",
            "operation_key": "evt_104_run-crm",
            "config_version": 3,
            "generation": 1,
            "status": "queued",
            "attempts": [],
        })
        await db.outbox.insert_one({
            "_id": "obx_1_crm_expired",
            "project_id": project_id,
            "aggregate_id": "del_crm_inflight",
            "event_type": "delivery.requested",
            "payload": {"generation": 1},
            "status": "sending",
            "lease": "dead_worker_token",
            "lease_until": now - timedelta(seconds=10),
            "attempt_id": "att_inflight_123",
            "started_at": now - timedelta(seconds=100),
            "retries": 0,
            "created_at": now - timedelta(seconds=105),
        })
        # Orders and Team chat are still pending.
        await db.deliveries.insert_one({
            "_id": "del_orders_pending",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_104_run",
            "endpoint_id": "ep_orders",
            "destination_name": "Orders API",
            "operation_key": "evt_104_run-orders",
            "config_version": 1,
            "generation": 1,
            "status": "queued",
            "attempts": [],
        })
        await db.outbox.insert_one({
            "_id": "obx_2_orders",
            "project_id": project_id,
            "aggregate_id": "del_orders_pending",
            "event_type": "delivery.requested",
            "payload": {"generation": 1},
            "status": "pending",
            "retries": 0,
            "created_at": now - timedelta(seconds=5),
        })
        await db.deliveries.insert_one({
            "_id": "del_chat_pending",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_104_run",
            "endpoint_id": "ep_chat",
            "destination_name": "Team chat",
            "operation_key": "evt_104_run-chat",
            "config_version": 1,
            "generation": 1,
            "status": "queued",
            "attempts": [],
        })
        await db.outbox.insert_one({
            "_id": "obx_3_chat",
            "project_id": project_id,
            "aggregate_id": "del_chat_pending",
            "event_type": "delivery.requested",
            "payload": {"generation": 1},
            "status": "pending",
            "retries": 0,
            "created_at": now - timedelta(seconds=4),
        })

    asyncio.run(seed())

    with success_receiver() as (transport, receipts):
        async def run_all() -> tuple[bool, bool, bool, bool]:
            r1 = await worker.process(db, project_id, cipher, {"crm.example.org", "orders.example.org", "chat.example.org"}, transport=transport)
            r2 = await worker.process(db, project_id, cipher, {"crm.example.org", "orders.example.org", "chat.example.org"}, transport=transport)
            r3 = await worker.process(db, project_id, cipher, {"crm.example.org", "orders.example.org", "chat.example.org"}, transport=transport)
            r4 = await worker.process(db, project_id, cipher, {"crm.example.org", "orders.example.org", "chat.example.org"}, transport=transport)
            return r1, r2, r3, r4

        r1, r2, r3, r4 = asyncio.run(run_all())

    assert (r1, r2, r3, r4) == (True, True, True, False)

    # Expired CRM job was NOT resent; original attempt_id preserved and marked interrupted / outcome_unknown.
    crm_del = next(d for d in db.deliveries.docs if d["_id"] == "del_crm_inflight")
    assert crm_del["status"] == "outcome_unknown"
    assert len(crm_del["attempts"]) == 1
    assert crm_del["attempts"][0]["attempt_id"] == "att_inflight_123"
    assert crm_del["attempts"][0]["outcome"] == "interrupted"
    assert crm_del["attempts"][0]["next_retry_at"] is None
    assert "lease expired" in crm_del["attempts"][0]["evidence"].lower()

    # Remaining pending deliveries completed and reconciled 1-to-1 with receiver receipts.
    orders_del = next(d for d in db.deliveries.docs if d["_id"] == "del_orders_pending")
    chat_del = next(d for d in db.deliveries.docs if d["_id"] == "del_chat_pending")
    assert orders_del["status"] == "delivered"
    assert chat_del["status"] == "delivered"

    assert len(receipts) == 2
    assert {r["path"] for r in receipts} == {"/orders", "/team-chat"}
    assert {r["event_id"] for r in receipts} == {"evt_104_run"}
    assert {r["operation_key"] for r in receipts} == {"evt_104_run-orders", "evt_104_run-chat"}


def test_concurrent_workers_cannot_claim_same_job() -> None:
    key = Fernet.generate_key()
    cipher = Fernet(key)
    db = _FakeRecoveryDB()
    now = datetime.now(timezone.utc)
    project_id = "proj_race"
    org_id = "org_race"

    async def seed() -> None:
        await db.endpoints.insert_one({
            "_id": "ep_orders",
            "org_id": org_id,
            "project_id": project_id,
            "name": "Orders API",
            "status": "active",
            "config_version": 1,
            "destination_encrypted": cipher.encrypt(b"https://orders.example.org/payment"),
        })
        await db.events.insert_one({
            "_id": "evt_race",
            "org_id": org_id,
            "project_id": project_id,
            "payload_encrypted": cipher.encrypt(b'{"event_type":"payment.confirmed"}'),
            "payload_expires_at": now + timedelta(hours=24),
        })
        await db.deliveries.insert_one({
            "_id": "del_race",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_race",
            "endpoint_id": "ep_orders",
            "destination_name": "Orders API",
            "operation_key": "evt_race-orders",
            "config_version": 1,
            "generation": 1,
            "status": "queued",
            "attempts": [],
        })
        await db.outbox.insert_one({
            "_id": "obx_race",
            "project_id": project_id,
            "aggregate_id": "del_race",
            "event_type": "delivery.requested",
            "payload": {"generation": 1},
            "status": "pending",
            "retries": 0,
            "created_at": now - timedelta(seconds=1),
        })

    asyncio.run(seed())

    with success_receiver() as (transport, receipts):
        async def race() -> list[bool]:
            return await asyncio.gather(
                worker.process(db, project_id, cipher, {"orders.example.org"}, transport=transport),
                worker.process(db, project_id, cipher, {"orders.example.org"}, transport=transport),
            )

        results = asyncio.run(race())

    assert sorted(results) == [False, True]
    assert len(receipts) == 1
    assert len(db.deliveries.docs[0]["attempts"]) == 1
