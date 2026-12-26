from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend import worker
from backend.tests.member_client import create_member_app as create_app
from backend.tests.controlled_receiver import success_receiver


class _FakeUpdateResult:
    def __init__(self, matched_count: int) -> None:
        self.matched_count = matched_count


class _FakeSession:
    def __init__(self, db: _FakeTransactionalDB) -> None:
        self._db = db

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def with_transaction(self, fn: Any, write_concern: Any = None) -> Any:
        snapshot = {
            name: deepcopy(col.docs)
            for name, col in self._db._collections().items()
        }
        try:
            return await fn(self)
        except Exception:
            for name, docs in snapshot.items():
                self._db[name].docs = docs
            raise


class _FakeClient:
    def __init__(self, db: _FakeTransactionalDB) -> None:
        self._db = db

    def start_session(self) -> _FakeSession:
        return _FakeSession(self._db)


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []
        self.fail_next_insert = False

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
        self, filt: dict[str, Any], projection: dict[str, int] | None = None, session: Any = None
    ) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, filt):
                return deepcopy(doc)
        return None

    async def insert_one(self, doc: dict[str, Any], session: Any = None) -> None:
        if self.fail_next_insert:
            self.fail_next_insert = False
            raise RuntimeError("Simulated write failure mid-transaction")
        self.docs.append(deepcopy(doc))

    async def update_one(
        self, filt: dict[str, Any], update: dict[str, Any], session: Any = None
    ) -> _FakeUpdateResult:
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
        for doc in self.docs:
            if self._matches(doc, filt):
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
        return None


class _FakeTransactionalDB:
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


def _seed_day14_db(db: _FakeTransactionalDB, cipher: Fernet) -> tuple[str, str]:
    now = datetime.now(timezone.utc)
    project_id = "proj_day14"
    org_id = "org_day14"

    async def _seed() -> None:
        await db.endpoints.insert_one({
            "_id": "ep_orders",
            "org_id": org_id,
            "project_id": project_id,
            "name": "Orders API",
            "status": "active",
            "config_version": 1,
            "idempotent": True,
            "retry_transient": False,
            "destination_encrypted": cipher.encrypt(b"https://orders.example.org/payment"),
        })
        await db.endpoints.insert_one({
            "_id": "ep_chat",
            "org_id": org_id,
            "project_id": project_id,
            "name": "Team chat",
            "status": "active",
            "config_version": 1,
            "idempotent": False,
            "retry_transient": False,
            "destination_encrypted": cipher.encrypt(b"https://chat.example.org/payment"),
        })
        await db.endpoints.insert_one({
            "_id": "ep_crm",
            "org_id": org_id,
            "project_id": project_id,
            "name": "CRM sync",
            "status": "active",
            "config_version": 3,
            "idempotent": True,
            "retry_transient": False,
            "destination_encrypted": cipher.encrypt(b"https://crm.example.org/payment"),
        })
        await db.events.insert_one({
            "_id": "evt_day14",
            "org_id": org_id,
            "project_id": project_id,
            "payload_encrypted": cipher.encrypt(b'{"event_type":"customer.updated","customer_id":"cust_4419"}'),
            "payload_expires_at": now + timedelta(hours=24),
        })
        await db.deliveries.insert_one({
            "_id": "del_orders_ok",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_day14",
            "endpoint_id": "ep_orders",
            "destination_name": "Orders API",
            "operation_key": "evt_day14-orders",
            "config_version": 1,
            "generation": 1,
            "status": "delivered",
            "attempts": [{"attempt_id": "att_ord_1", "attempt_number": 1, "outcome": "accepted", "http_status": 204}],
        })
        await db.deliveries.insert_one({
            "_id": "del_chat_ok",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_day14",
            "endpoint_id": "ep_chat",
            "destination_name": "Team chat",
            "operation_key": "evt_day14-chat",
            "config_version": 1,
            "generation": 1,
            "status": "delivered",
            "attempts": [{"attempt_id": "att_chat_1", "attempt_number": 1, "outcome": "accepted", "http_status": 200}],
        })
        await db.deliveries.insert_one({
            "_id": "del_crm_422",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_day14",
            "endpoint_id": "ep_crm",
            "destination_name": "CRM sync",
            "operation_key": "evt_day14-crm",
            "config_version": 3,
            "generation": 1,
            "status": "queued",
            "attempts": [],
        })
        await db.outbox.insert_one({
            "_id": "obx_initial_crm",
            "project_id": project_id,
            "aggregate_id": "del_crm_422",
            "event_type": "delivery.requested",
            "payload": {"generation": 1},
            "status": "pending",
            "retries": 0,
            "created_at": now - timedelta(seconds=2),
        })

    asyncio.run(_seed())
    return project_id, org_id


def test_day14_transactional_replay_dedup_and_crm_only_delivery() -> None:
    key = Fernet.generate_key()
    cipher = Fernet(key)
    db = _FakeTransactionalDB()
    project_id, _ = _seed_day14_db(db, cipher)

    # 1. Initial CRM send returns 422 -> worker marks delivery as rejected (no retry).
    def rejecting_transport(url, raw, operation, event_id, hosts, attempt_id):
        return (422, None)

    assert asyncio.run(
        worker.process(db, project_id, cipher, {"crm.example.org"}, transport=rejecting_transport)
    ) is True
    crm_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_crm_422")
    assert crm_delivery["status"] == "rejected"
    assert len(crm_delivery["attempts"]) == 1
    assert crm_delivery["attempts"][0]["http_status"] == 422

    # 2 & 3. Preview is eligible; clicking replay twice with same Idempotency-Key produces 1 job + 1 audit.
    with TestClient(create_app(mongo_db=db)) as client:  # type: ignore[arg-type]
        preview = client.get("/v1/deliveries/del_crm_422/preview")
        assert preview.status_code == 200
        assert preview.json()["eligible"] is True
        assert preview.json()["generation"] == 1

        # 4a. Stale generation is rejected with 409 without partial DB changes.
        stale = client.post(
            "/v1/deliveries/del_crm_422/replay",
            headers={"Idempotency-Key": "day14-stale"},
            json={"reason": "Fixed CRM mapping", "expected_generation": 99},
        )
        assert stale.status_code == 409
        assert len(db.outbox.docs) == 1
        assert len(db.replay_audits.docs) == 0

        headers = {"Idempotency-Key": "day14-crm-double-click"}
        body = {"reason": "Fixed CRM field mapping", "expected_generation": 1}
        first = client.post("/v1/deliveries/del_crm_422/replay", headers=headers, json=body)
        second = client.post("/v1/deliveries/del_crm_422/replay", headers=headers, json=body)

        assert first.status_code == 202
        assert second.status_code == 202
        assert first.json()["replay_id"] == second.json()["replay_id"]

    replay_jobs = [j for j in db.outbox.docs if j["event_type"] == "delivery.replay_requested"]
    assert len(replay_jobs) == 1
    assert replay_jobs[0]["payload"]["operation_key"] == "evt_day14-crm"
    assert replay_jobs[0]["payload"]["generation"] == 2
    assert len(db.replay_audits.docs) == 1
    crm_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_crm_422")
    assert crm_delivery["status"] == "replay_queued"
    assert crm_delivery["generation"] == 2

    # 5 & 6. After fixing CRM receiver (now returns 200), worker delivers ONLY to CRM with original operation_key.
    with success_receiver() as (transport, receipts):
        processed = asyncio.run(
            worker.process(db, project_id, cipher, {"crm.example.org"}, transport=transport)
        )

    assert processed is True
    assert len(receipts) == 1
    assert receipts[0]["path"] == "/crm"
    assert receipts[0]["operation_key"] == "evt_day14-crm"

    assert crm_delivery["status"] == "delivered"
    assert len(crm_delivery["attempts"]) == 2
    assert crm_delivery["attempts"][1]["trigger"] == "replay"
    assert crm_delivery["attempts"][1]["http_status"] == 200

    # Orders API and Team chat remain untouched.
    orders_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_orders_ok")
    chat_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_chat_ok")
    assert len(orders_delivery["attempts"]) == 1
    assert len(chat_delivery["attempts"]) == 1


def test_day14_transaction_rolls_back_on_mid_write_failure() -> None:
    key = Fernet.generate_key()
    cipher = Fernet(key)
    db = _FakeTransactionalDB()
    _seed_day14_db(db, cipher)
    crm_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_crm_422")
    crm_delivery["status"] = "rejected"

    # Simulate an error when inserting the outbox job inside the transaction.
    db.outbox.fail_next_insert = True

    with TestClient(create_app(mongo_db=db), raise_server_exceptions=False) as client:  # type: ignore[arg-type]
        res = client.post(
            "/v1/deliveries/del_crm_422/replay",
            headers={"Idempotency-Key": "day14-rollback"},
            json={"reason": "Fixed CRM mapping", "expected_generation": 1},
        )
        assert res.status_code == 500

    # All transaction changes rolled back: status is still rejected, generation still 1, no audit/idem saved.
    crm_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_crm_422")
    assert crm_delivery["status"] == "rejected"
    assert crm_delivery["generation"] == 1
    assert len(db.outbox.docs) == 1
    assert len(db.replay_audits.docs) == 0
    assert len(db.replay_idempotency.docs) == 0


def test_cross_project_idempotency_isolation() -> None:
    import pytest
    from starlette.exceptions import HTTPException
    from backend.replay_store import MongoReplayStore

    key = Fernet.generate_key()
    cipher = Fernet(key)
    db = _FakeTransactionalDB()
    project_a, _ = _seed_day14_db(db, cipher)
    crm_delivery = next(d for d in db.deliveries.docs if d["_id"] == "del_crm_422")
    crm_delivery["status"] = "rejected"

    store_a = MongoReplayStore(db, project=project_a)  # type: ignore[arg-type]
    store_b = MongoReplayStore(db, project="proj_other")  # type: ignore[arg-type]

    receipt_a = asyncio.run(
        store_a.queue_replay(
            delivery_id="del_crm_422",
            reason="Fixed CRM mapping",
            expected_generation=1,
            idempotency_key="shared-cross-proj-key",
            request_id="req_proj_a",
        )
    )
    assert receipt_a.status == "replay_queued"
    assert db.replay_idempotency.docs[0]["project_id"] == project_a

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(
            store_b.queue_replay(
                delivery_id="del_crm_422",
                reason="Fixed CRM mapping",
                expected_generation=1,
                idempotency_key="shared-cross-proj-key",
                request_id="req_proj_b",
            )
        )
    assert exc_info.value.status_code == 404
    assert len(db.replay_audits.docs) == 1
