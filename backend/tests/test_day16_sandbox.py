from __future__ import annotations

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend import db as mongo_db_module
from backend.main import create_app


class _FakeDeleteResult:
    def __init__(self, deleted_count: int) -> None:
        self.deleted_count = deleted_count


class _FakeUpdateResult:
    def __init__(self, matched_count: int) -> None:
        self.matched_count = matched_count


class _FakeCollection:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []

    async def create_index(
        self, keys: Any, *, name: str, unique: bool = False, **kwargs: Any
    ) -> str:
        self.indexes.append({"name": name, "keys": keys, "unique": unique, **kwargs})
        return name

    def _matches(self, doc: dict[str, Any], filt: dict[str, Any]) -> bool:
        for key, val in filt.items():
            actual = doc.get(key)
            if isinstance(val, dict):
                if "$lte" in val and (actual is None or actual > val["$lte"]):
                    return False
                if "$gt" in val and (actual is None or actual <= val["$gt"]):
                    return False
            elif actual != val:
                return False
        return True

    async def find_one(self, filt: dict[str, Any], **kwargs: Any) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, filt):
                return deepcopy(doc)
        return None

    async def insert_one(self, doc: dict[str, Any], **kwargs: Any) -> None:
        self.docs.append(deepcopy(doc))

    async def count_documents(self, filt: dict[str, Any], session: Any = None) -> int:
        return sum(1 for doc in self.docs if self._matches(doc, filt))

    async def delete_one(self, filt: dict[str, Any]) -> _FakeDeleteResult:
        for i, doc in enumerate(self.docs):
            if self._matches(doc, filt):
                self.docs.pop(i)
                return _FakeDeleteResult(1)
        return _FakeDeleteResult(0)

    async def delete_many(self, filt: dict[str, Any]) -> _FakeDeleteResult:
        before = len(self.docs)
        self.docs = [doc for doc in self.docs if not self._matches(doc, filt)]
        return _FakeDeleteResult(before - len(self.docs))

    async def update_one(
        self, filt: dict[str, Any], update: dict[str, Any], **kwargs: Any
    ) -> _FakeUpdateResult:
        for doc in self.docs:
            if self._matches(doc, filt):
                for k, v in update.get("$set", {}).items():
                    doc[k] = deepcopy(v)
                for k, delta in update.get("$inc", {}).items():
                    doc[k] = doc.get(k, 0) + delta
                return _FakeUpdateResult(1)
        return _FakeUpdateResult(0)

    async def find_one_and_update(
        self,
        filt: dict[str, Any],
        update: dict[str, Any],
        *,
        upsert: bool = False,
        session: Any = None,
    ) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, filt):
                for k, v in update.get("$set", {}).items():
                    doc[k] = deepcopy(v)
                for k, delta in update.get("$inc", {}).items():
                    doc[k] = doc.get(k, 0) + delta
                return deepcopy(doc)
        if upsert:
            new_doc = deepcopy(filt)
            for k, v in update.get("$set", {}).items():
                new_doc[k] = deepcopy(v)
            for k, delta in update.get("$inc", {}).items():
                new_doc[k] = new_doc.get(k, 0) + delta
            self.docs.append(new_doc)
            return deepcopy(new_doc)
        return None


class _FakeSandboxSession:
    def __init__(self, db: _FakeSandboxDB) -> None:
        self._db = db

    async def __aenter__(self) -> _FakeSandboxSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def with_transaction(self, fn: Any, write_concern: Any = None) -> Any:
        async with self._db._txn_lock:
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


class _FakeSandboxClient:
    def __init__(self, db: _FakeSandboxDB) -> None:
        self._db = db

    def start_session(self) -> _FakeSandboxSession:
        return _FakeSandboxSession(self._db)


class _FakeSandboxDB:
    def __init__(self) -> None:
        self._txn_lock = asyncio.Lock()
        self.client = _FakeSandboxClient(self)
        self.projects = _FakeCollection()
        self.endpoints = _FakeCollection()
        self.sources = _FakeCollection()
        self.events = _FakeCollection()
        self.deliveries = _FakeCollection()
        self.outbox = _FakeCollection()
        self.replay_idempotency = _FakeCollection()
        self.replay_audits = _FakeCollection()
        self.worker_heartbeats = _FakeCollection()
        self.sandbox_runs = _FakeCollection()
        self.sandbox_locks = _FakeCollection()

    def _collections(self) -> dict[str, _FakeCollection]:
        return {
            "projects": self.projects,
            "endpoints": self.endpoints,
            "events": self.events,
            "deliveries": self.deliveries,
            "outbox": self.outbox,
            "replay_idempotency": self.replay_idempotency,
            "replay_audits": self.replay_audits,
            "worker_heartbeats": self.worker_heartbeats,
            "sandbox_runs": self.sandbox_runs,
            "sandbox_locks": self.sandbox_locks,
        }

    def __getitem__(self, name: str) -> _FakeCollection:
        return getattr(self, name)


def test_sandbox_ttl_and_session_indexes() -> None:
    db = _FakeSandboxDB()
    indexes = asyncio.run(mongo_db_module.ensure_indexes(db))  # type: ignore[arg-type]

    assert "sandbox_runs" in indexes
    ttl_idx = next(
        idx for idx in db.sandbox_runs.indexes if idx["name"] == "ttl_sandbox_runs_expires_at"
    )
    assert ttl_idx["expireAfterSeconds"] == 0


def test_two_session_isolation_reset_and_expiry() -> None:
    db = _FakeSandboxDB()
    session_a = "session_alpha_token_123456"
    session_b = "session_beta_token_654321"

    with TestClient(create_app(mongo_db=db)) as client:  # type: ignore[arg-type]
        # 1 & 2. Session A creates run_a; Session B creates run_b.
        res_a = client.post(
            "/sandbox/runs",
            headers={"X-PB-Sandbox-Session": session_a},
            json={"scenario_id": "confirmed_rejection"},
        )
        assert res_a.status_code == 201
        run_a = res_a.json()
        assert run_a["event"]["event_id"] == "evt_103"

        res_b = client.post(
            "/sandbox/runs",
            headers={"X-PB-Sandbox-Session": session_b},
            json={"scenario_id": "timeout_blocked"},
        )
        assert res_b.status_code == 201
        run_b = res_b.json()
        assert run_b["event"]["event_id"] == "evt_104"

        # 3 & 4. Session B cannot read or reset run_a.
        assert (
            client.get(
                f"/sandbox/runs/{run_a['run_id']}",
                headers={"X-PB-Sandbox-Session": session_b},
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/sandbox/runs/{run_a['run_id']}/reset",
                headers={"X-PB-Sandbox-Session": session_b},
            ).status_code
            == 404
        )
        assert client.get(f"/sandbox/runs/{run_a['run_id']}").status_code == 404

        # 5 & 6. Session A can read and reset run_a; run_b remains untouched.
        get_a = client.get(
            f"/sandbox/runs/{run_a['run_id']}",
            headers={"X-PB-Sandbox-Session": session_a},
        )
        assert get_a.status_code == 200
        assert get_a.json()["run_id"] == run_a["run_id"]

        reset_a = client.post(
            f"/sandbox/runs/{run_a['run_id']}/reset",
            headers={"X-PB-Sandbox-Session": session_a},
        )
        assert reset_a.status_code == 200
        assert reset_a.json()["reset_count"] == 1

        get_b = client.get(
            f"/sandbox/runs/{run_b['run_id']}",
            headers={"X-PB-Sandbox-Session": session_b},
        )
        assert get_b.status_code == 200
        assert get_b.json()["reset_count"] == 0

        # 7 & 11. Expiring run_a makes it inaccessible immediately (before TTL) and leaves run_b untouched.
        run_a_doc = next(d for d in db.sandbox_runs.docs if d["_id"] == run_a["run_id"])
        run_a_doc["expires_at"] = datetime.now(timezone.utc) - timedelta(seconds=5)

        expired_get = client.get(
            f"/sandbox/runs/{run_a['run_id']}",
            headers={"X-PB-Sandbox-Session": session_a},
        )
        assert expired_get.status_code == 404

        still_ok_b = client.get(
            f"/sandbox/runs/{run_b['run_id']}",
            headers={"X-PB-Sandbox-Session": session_b},
        )
        assert still_ok_b.status_code == 200


def test_sandbox_rejects_unsupported_scenarios_and_arbitrary_urls() -> None:
    with TestClient(create_app(use_mongo=False)) as client:
        bad_scenario = client.post("/sandbox/runs", json={"scenario_id": "custom_hack"})
        assert bad_scenario.status_code == 422

        injected_url = client.post(
            "/sandbox/runs",
            json={
                "scenario_id": "confirmed_rejection",
                "destination_url": "http://169.254.169.254/latest/meta-data",
            },
        )
        assert injected_url.status_code == 422


def test_sandbox_enforces_per_session_and_global_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PB_SANDBOX_MAX_PER_SESSION", "2")
    monkeypatch.setenv("PB_SANDBOX_MAX_GLOBAL", "3")

    with TestClient(create_app(use_mongo=False)) as client:
        s1 = "session_limit_one_123456"
        s2 = "session_limit_two_654321"

        assert client.post("/sandbox/runs", headers={"X-PB-Sandbox-Session": s1}, json={"scenario_id": "timeout_blocked"}).status_code == 201
        assert client.post("/sandbox/runs", headers={"X-PB-Sandbox-Session": s1}, json={"scenario_id": "confirmed_rejection"}).status_code == 201
        # 3rd run in session 1 hits per-session cap (2).
        assert client.post("/sandbox/runs", headers={"X-PB-Sandbox-Session": s1}, json={"scenario_id": "timeout_blocked"}).status_code == 429

        # Session 2 can create 1 run (global count = 3), then hits global cap (3).
        assert client.post("/sandbox/runs", headers={"X-PB-Sandbox-Session": s2}, json={"scenario_id": "timeout_blocked"}).status_code == 201
        assert client.post("/sandbox/runs", headers={"X-PB-Sandbox-Session": s2}, json={"scenario_id": "confirmed_rejection"}).status_code == 429


def test_concurrent_sandbox_creation_respects_per_session_and_global_caps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi import HTTPException
    from backend.sandbox import InMemorySandboxStore, MongoSandboxStore

    monkeypatch.setenv("PB_SANDBOX_MAX_PER_SESSION", "2")
    monkeypatch.setenv("PB_SANDBOX_MAX_GLOBAL", "3")

    for store in (InMemorySandboxStore(), MongoSandboxStore(_FakeSandboxDB())):  # type: ignore[arg-type]
        async def run_burst() -> tuple[list[Any], list[Any]]:
            burst_a = await asyncio.gather(
                *(
                    store.create_run(scenario_id="timeout_blocked", session_hash="hash_session_a")
                    for _ in range(5)
                ),
                return_exceptions=True,
            )
            burst_b = await asyncio.gather(
                *(
                    store.create_run(scenario_id="confirmed_rejection", session_hash="hash_session_b")
                    for _ in range(4)
                ),
                return_exceptions=True,
            )
            return burst_a, burst_b

        burst_a, burst_b = asyncio.run(run_burst())
        ok_a = [r for r in burst_a if not isinstance(r, BaseException)]
        err_a = [r for r in burst_a if isinstance(r, HTTPException) and r.status_code == 429]
        assert len(ok_a) == 2
        assert len(err_a) == 3

        ok_b = [r for r in burst_b if not isinstance(r, BaseException)]
        err_b = [r for r in burst_b if isinstance(r, HTTPException) and r.status_code == 429]
        assert len(ok_b) == 1
        assert len(err_b) == 3
