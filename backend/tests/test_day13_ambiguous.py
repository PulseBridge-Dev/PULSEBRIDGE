from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend import worker
from backend.tests.member_client import create_member_app as create_app
from backend.recovery_policy import evaluate_recovery_policy
from backend.tests.controlled_receiver import success_receiver


class _FakeUpdateResult:
    def __init__(self, matched_count: int) -> None:
        self.matched_count = matched_count


class _FakeSession:
    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def with_transaction(self, fn: Any, write_concern: Any = None) -> Any:
        return await fn(self)


class _FakeClient:
    def start_session(self) -> _FakeSession:
        return _FakeSession()


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []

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


class _FakeWorkerDB:
    def __init__(self) -> None:
        self.client = _FakeClient()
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

    def __getitem__(self, name: str) -> _FakeCollection:
        return getattr(self, name)


def test_recovery_decision_policy_blocks_non_rejected_states() -> None:
    for blocked_status in ("delivered", "queued", "pending", "replay_queued", "outcome_unknown"):
        decision = evaluate_recovery_policy(
            blocked_status,
            last_outcome="timeout" if blocked_status == "outcome_unknown" else None,
            operation_key="evt_demo-crm",
        )
        assert decision.eligible is False
        assert len(decision.blockers) == 1

    allowed = evaluate_recovery_policy("rejected", last_outcome="rejected", operation_key="evt_demo-crm")
    assert allowed.eligible is True
    assert allowed.policy_code == "eligible_confirmed_rejection"
    assert allowed.blockers == []


def test_crm_saves_operation_drops_response_records_outcome_unknown_and_blocks_replay() -> None:
    key = Fernet.generate_key()
    cipher = Fernet(key)
    db = _FakeWorkerDB()
    now = datetime.now(timezone.utc)
    project_id = "proj_day13"
    org_id = "org_day13"

    async def seed_and_run(transport: Any) -> bool:
        await db.endpoints.insert_one({
            "_id": "ep_crm_sync",
            "org_id": org_id,
            "project_id": project_id,
            "name": "CRM sync",
            "status": "active",
            "config_version": 3,
            "idempotent": False,
            "retry_transient": False,
            "destination_encrypted": cipher.encrypt(b"https://crm.example.org/payment"),
        })
        await db.events.insert_one({
            "_id": "evt_crm_ambig",
            "org_id": org_id,
            "project_id": project_id,
            "payload_encrypted": cipher.encrypt(b'{"event_type":"payment.confirmed","amount":4900}'),
            "payload_expires_at": now + timedelta(hours=24),
        })
        await db.deliveries.insert_one({
            "_id": "del_crm_ambig",
            "org_id": org_id,
            "project_id": project_id,
            "event_id": "evt_crm_ambig",
            "endpoint_id": "ep_crm_sync",
            "destination_name": "CRM sync",
            "operation_key": "evt_crm-ambig",
            "config_version": 3,
            "generation": 1,
            "status": "queued",
            "attempts": [],
        })
        await db.outbox.insert_one({
            "_id": "obx_crm_ambig",
            "project_id": project_id,
            "aggregate_id": "del_crm_ambig",
            "event_type": "delivery.requested",
            "payload": {"generation": 1},
            "status": "pending",
            "retries": 0,
            "created_at": now - timedelta(seconds=1),
        })
        return await worker.process(db, project_id, cipher, {"crm.example.org"}, transport=transport)

    with success_receiver(drop_response_paths={"/crm"}) as (transport, receipts):
        processed = asyncio.run(seed_and_run(transport))

    assert processed is True
    # Controlled CRM saved exactly 1 operation before dropping the response.
    assert len(receipts) == 1
    assert receipts[0]["path"] == "/crm"
    assert receipts[0]["operation_key"] == "evt_crm-ambig"
    assert receipts[0]["applied"] is True
    assert receipts[0]["response_dropped"] is True

    # Delivery recorded as outcome_unknown with 1 timeout attempt and no automatic retry.
    delivery = db.deliveries.docs[0]
    assert delivery["status"] == "outcome_unknown"
    assert len(delivery["attempts"]) == 1
    attempt = delivery["attempts"][0]
    assert attempt["outcome"] == "timeout"
    assert attempt["http_status"] is None
    assert attempt["next_retry_at"] is None

    outbox_job = db.outbox.docs[0]
    assert outbox_job["status"] == "completed"
    assert outbox_job.get("due_at") is None

    # Replay preview is blocked and POST /replay returns 409 without creating a replay job or audit entry.
    with TestClient(create_app(mongo_db=db)) as client:  # type: ignore[arg-type]
        preview = client.get("/v1/deliveries/del_crm_ambig/preview")
        assert preview.status_code == 200
        preview_body = preview.json()
        assert preview_body["eligible"] is False
        assert preview_body["operation_key"] == "evt_crm-ambig"
        assert "timed out" in preview_body["blockers"][0].lower()

        replay = client.post(
            "/v1/deliveries/del_crm_ambig/replay",
            headers={"Idempotency-Key": "day13-blocked-replay"},
            json={"reason": "Attempt unsafe replay", "expected_generation": 1},
        )
        assert replay.status_code == 409

    assert len(db.outbox.docs) == 1
    assert len(db.replay_audits.docs) == 0
