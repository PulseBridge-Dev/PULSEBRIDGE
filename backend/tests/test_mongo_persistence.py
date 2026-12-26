from __future__ import annotations

import asyncio
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pymongo.errors import PyMongoError

from backend import db as mongo_db_module
from backend.tests.member_client import create_member_app as create_app
from backend.seed import seed_demo_data


class _UpdateResult:
    def __init__(self, upserted_id: Any = None) -> None:
        self.upserted_id = upserted_id


class _FakeCollection:
    def __init__(self, name: str) -> None:
        self.name = name
        self.docs: list[dict[str, Any]] = []
        self.indexes: list[dict[str, Any]] = []

    async def create_index(
        self, keys: list[tuple[str, int]], *, name: str, unique: bool = False, **kwargs: Any
    ) -> str:
        for existing in self.indexes:
            if existing["name"] == name:
                return name
        self.indexes.append({"name": name, "keys": keys, "unique": unique})
        return name

    def _matches(self, doc: dict[str, Any], filt: dict[str, Any]) -> bool:
        for key, val in filt.items():
            if doc.get(key) != val:
                return False
        return True

    async def find_one(self, filt: dict[str, Any], session: Any = None) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, filt):
                return deepcopy(doc)
        return None

    def sync_find(
        self, filt: dict[str, Any] | None = None, projection: dict[str, int] | None = None
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for doc in self.docs:
            if filt and not self._matches(doc, filt):
                continue
            item = deepcopy(doc)
            if projection and projection.get("_id") == 0:
                item.pop("_id", None)
            results.append(item)
        return results

    def sync_count(self, filt: dict[str, Any] | None = None) -> int:
        if not filt:
            return len(self.docs)
        return sum(1 for doc in self.docs if self._matches(doc, filt))

    async def insert_one(self, doc: dict[str, Any], session: Any = None) -> None:
        copy = deepcopy(doc)
        for existing in self.docs:
            if "_id" in copy and existing.get("_id") == copy["_id"]:
                raise PyMongoError("Duplicate _id")
        self.docs.append(copy)

    async def update_one(
        self, filt: dict[str, Any], update: dict[str, Any], *, upsert: bool = False, session: Any = None
    ) -> _UpdateResult:
        for doc in self.docs:
            if self._matches(doc, filt):
                if "$set" in update:
                    doc.update(deepcopy(update["$set"]))
                return _UpdateResult(upserted_id=None)
        if upsert:
            new_doc = deepcopy(update.get("$setOnInsert", {}))
            if "$set" in update:
                new_doc.update(deepcopy(update["$set"]))
            self.docs.append(new_doc)
            return _UpdateResult(upserted_id=new_doc.get("_id"))
        return _UpdateResult(upserted_id=None)

    async def find_one_and_update(
        self,
        filt: dict[str, Any],
        update: dict[str, Any],
        *,
        return_document: Any = None,
        session: Any = None,
    ) -> dict[str, Any] | None:
        for doc in self.docs:
            if self._matches(doc, filt):
                if "$set" in update:
                    doc.update(deepcopy(update["$set"]))
                if "$inc" in update:
                    for k, delta in update["$inc"].items():
                        doc[k] = doc.get(k, 0) + delta
                if "$push" in update:
                    for k, val in update["$push"].items():
                        doc.setdefault(k, []).append(deepcopy(val))
                return deepcopy(doc)
        return None


class _FakeSession:
    def __init__(self, db: _FakeDatabase) -> None:
        self._db = db

    async def __aenter__(self) -> _FakeSession:
        return self

    async def __aexit__(self, *args: object) -> None:
        return None

    async def with_transaction(self, fn: Any, write_concern: Any = None) -> Any:
        snapshot = {
            name: deepcopy(col.docs) for name, col in self._db._collections.items()
        }
        try:
            return await fn(self)
        except Exception:
            for name, docs in snapshot.items():
                self._db._collections[name].docs = docs
            raise


class _FakeDBClient:
    def __init__(self, db: _FakeDatabase) -> None:
        self._db = db

    def start_session(self) -> _FakeSession:
        return _FakeSession(self._db)


class _FakeDatabase:
    def __init__(self) -> None:
        self._collections: dict[str, _FakeCollection] = {}
        self.client = _FakeDBClient(self)

    def __getitem__(self, name: str) -> _FakeCollection:
        if name not in self._collections:
            self._collections[name] = _FakeCollection(name)
        return self._collections[name]


class _FakeAdmin:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.ping_calls = 0

    async def command(self, cmd: str) -> dict[str, int]:
        assert cmd == "ping"
        self.ping_calls += 1
        if self.should_fail:
            raise PyMongoError("simulated network timeout")
        return {"ok": 1}


class _FakeAsyncMongoClient:
    def __init__(self, should_fail: bool = False) -> None:
        self.admin = _FakeAdmin(should_fail=should_fail)
        self.closed = False

    async def close(self) -> None:
        self.closed = True


def test_mongo_configuration_and_ping_errors_omit_secrets(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("MONGODB_URI", raising=False)
    monkeypatch.delenv("MONGODB_DATABASE", raising=False)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    with pytest.raises(mongo_db_module.MongoConfigurationError):
        mongo_db_module.load_mongo_settings(env_path=empty_env)

    secret = "mongodb+srv://test:placeholder@example.invalid"
    monkeypatch.setenv("MONGODB_URI", secret)
    assert secret not in repr(mongo_db_module.load_mongo_settings(env_path=empty_env))

    ok_client = _FakeAsyncMongoClient(should_fail=False)
    asyncio.run(mongo_db_module.ping_database(ok_client))  # type: ignore[arg-type]
    assert ok_client.admin.ping_calls == 1

    bad_client = _FakeAsyncMongoClient(should_fail=True)
    with pytest.raises(mongo_db_module.MongoConnectionError) as exc_info:
        asyncio.run(mongo_db_module.ping_database(bad_client))  # type: ignore[arg-type]
    assert "mongodb+srv" not in str(exc_info.value).lower()


def test_collection_and_index_initialization() -> None:
    fake_db = _FakeDatabase()
    indexes = asyncio.run(mongo_db_module.ensure_indexes(fake_db))  # type: ignore[arg-type]

    assert set(indexes.keys()) == {
        "projects",
        "sources",
        "endpoints",
        "events",
        "deliveries",
        "outbox",
        "replay_idempotency",
        "replay_audits",
        "worker_heartbeats",
        "sandbox_runs",
    }
    assert any(
        idx["name"] == "uniq_project_slug" and idx["unique"]
        for idx in fake_db["projects"].indexes
    )
    assert any(
        idx["name"] == "uniq_endpoint_project_name" and idx["unique"]
        for idx in fake_db["endpoints"].indexes
    )
    assert any(
        idx["name"] == "uniq_event_project_idempotency" and idx["unique"]
        for idx in fake_db["events"].indexes
    )
    assert any(
        idx["name"] == "uniq_delivery_event_endpoint" and idx["unique"]
        for idx in fake_db["deliveries"].indexes
    )
    assert any(
        idx["name"] == "idx_outbox_status_created"
        for idx in fake_db["outbox"].indexes
    )


def test_idempotent_seed_persists_projects_endpoints_events_and_deliveries() -> None:
    fake_db = _FakeDatabase()

    first = asyncio.run(seed_demo_data(fake_db))  # type: ignore[arg-type]
    second = asyncio.run(seed_demo_data(fake_db))  # type: ignore[arg-type]

    assert first == {"projects": 1, "endpoints": 3, "events": 3, "deliveries": 5}
    assert second == {"projects": 0, "endpoints": 0, "events": 0, "deliveries": 0}
    assert fake_db["projects"].sync_count() == 1
    assert fake_db["endpoints"].sync_count() == 3
    assert fake_db["events"].sync_count() == 3
    assert fake_db["deliveries"].sync_count() == 5


def test_mongo_replay_persistence_across_backend_restart() -> None:
    fake_db = _FakeDatabase()
    asyncio.run(seed_demo_data(fake_db))  # type: ignore[arg-type]

    with TestClient(create_app(mongo_db=fake_db)) as client1:  # type: ignore[arg-type]
        res = client1.post(
            "/v1/deliveries/del_103_crm/replay",
            headers={"Idempotency-Key": "mongo-idem-103", "X-Request-ID": "trace-103"},
            json={"reason": "Fixed CRM field mapping", "expected_generation": 1},
        )
        assert res.status_code == 202
        receipt = res.json()
        assert receipt["status"] == "replay_queued"
        assert receipt["delivery_id"] == "del_103_crm"

    # Verify outbox and audit persistence in MongoDB
    assert fake_db["outbox"].sync_count({"aggregate_id": "del_103_crm", "status": "pending"}) == 1
    audits = fake_db["replay_audits"].sync_find({"delivery_id": "del_103_crm"})
    assert len(audits) == 1
    assert audits[0]["replay_id"] == receipt["replay_id"]
    assert audits[0]["reason"] == "Fixed CRM field mapping"
    assert isinstance(audits[0]["request_id"], str) and audits[0]["request_id"]

    # Simulate backend restart with a fresh FastAPI app instance sharing the same MongoDB
    with TestClient(create_app(mongo_db=fake_db)) as client2:  # type: ignore[arg-type]
        preview_after = client2.get("/v1/deliveries/del_103_crm/preview")
        assert preview_after.status_code == 200
        assert preview_after.json()["eligible"] is False
        assert preview_after.json()["generation"] == 2

        dup_after = client2.post(
            "/v1/deliveries/del_103_crm/replay",
            headers={"Idempotency-Key": "mongo-idem-103"},
            json={"reason": "Fixed CRM field mapping", "expected_generation": 1},
        )
        assert dup_after.status_code == 202
        assert dup_after.json()["replay_id"] == receipt["replay_id"]
        assert fake_db["outbox"].sync_count() == 1
        assert fake_db["replay_audits"].sync_count() == 1


def test_mongo_evt_104_remains_blocked_and_mismatch_idem_conflicts() -> None:
    fake_db = _FakeDatabase()
    asyncio.run(seed_demo_data(fake_db))  # type: ignore[arg-type]
    with TestClient(create_app(mongo_db=fake_db)) as client:  # type: ignore[arg-type]
        preview_104 = client.get("/v1/deliveries/del_104_crm/preview")
        assert preview_104.status_code == 200
        assert preview_104.json()["eligible"] is False

        blocked_104 = client.post(
            "/v1/deliveries/del_104_crm/replay",
            headers={"Idempotency-Key": "mongo-idem-104"},
            json={"reason": "Unsafe attempt", "expected_generation": 2},
        )
        assert blocked_104.status_code == 409
        assert fake_db["outbox"].sync_count() == 0
        assert fake_db["replay_audits"].sync_count() == 0

        first_103 = client.post(
            "/v1/deliveries/del_103_crm/replay",
            headers={"Idempotency-Key": "mongo-idem-conflict"},
            json={"reason": "Fixed CRM field mapping", "expected_generation": 1},
        )
        assert first_103.status_code == 202

        conflict_103 = client.post(
            "/v1/deliveries/del_103_crm/replay",
            headers={"Idempotency-Key": "mongo-idem-conflict"},
            json={"reason": "Changed reason", "expected_generation": 1},
        )
        assert conflict_103.status_code == 409
        assert fake_db["replay_audits"].sync_count() == 1
