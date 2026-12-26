from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from pymongo import ASCENDING, AsyncMongoClient, DESCENDING
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.errors import PyMongoError
from pymongo.server_api import ServerApi

_BACKEND_DIR = Path(__file__).resolve().parent


class MongoConfigurationError(RuntimeError):
    """Raised when required MongoDB configuration is missing."""


class MongoConnectionError(RuntimeError):
    """Raised when MongoDB Atlas connectivity verification fails."""


@dataclass(frozen=True)
class MongoSettings:
    uri: str = field(repr=False)
    database: str


def load_mongo_settings(env_path: Path | None = None) -> MongoSettings:
    target_env = env_path or (_BACKEND_DIR / ".env")
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)

    uri = os.getenv("MONGODB_URI", "").strip()
    if not uri:
        raise MongoConfigurationError(
            "MONGODB_URI is not configured. Set it in backend/.env or environment variables."
        )

    database = os.getenv("MONGODB_DATABASE", "pulsebridge").strip() or "pulsebridge"
    return MongoSettings(uri=uri, database=database)


def has_mongo_uri(env_path: Path | None = None) -> bool:
    target_env = env_path or (_BACKEND_DIR / ".env")
    if target_env.exists():
        load_dotenv(dotenv_path=target_env, override=False)
    return bool(os.getenv("MONGODB_URI", "").strip())


def create_mongo_client(
    uri: str, *, selection_ms: int = 5000, connect_ms: int = 5000,
) -> AsyncMongoClient:
    try:
        return AsyncMongoClient(
            uri,
            server_api=ServerApi("1"),
            maxPoolSize=50,
            minPoolSize=1,
            serverSelectionTimeoutMS=selection_ms,
            connectTimeoutMS=connect_ms,
        )
    except PyMongoError:
        raise MongoConnectionError(
            "Could not initialize MongoDB Atlas client. Check MONGODB_URI and network access."
        ) from None


async def ping_database(client: AsyncMongoClient) -> None:
    try:
        await client.admin.command("ping")
    except PyMongoError:
        raise MongoConnectionError(
            "Could not connect to MongoDB Atlas (ping failed). Check network access and credentials."
        ) from None


async def ensure_indexes(db: AsyncDatabase) -> dict[str, list[str]]:
    """Create collections (implicitly on index creation) and idempotent indexes."""
    created: dict[str, list[str]] = {}

    created["projects"] = [
        await db["projects"].create_index(
            [("slug", ASCENDING)], name="uniq_project_slug", unique=True
        ),
        await db["projects"].create_index(
            [("created_at", DESCENDING)], name="idx_projects_created_at"
        ),
    ]

    created["endpoints"] = [
        await db["endpoints"].create_index(
            [("project_id", ASCENDING), ("name", ASCENDING)],
            name="uniq_endpoint_project_name",
            unique=True,
        ),
        await db["endpoints"].create_index(
            [("project_id", ASCENDING), ("status", ASCENDING)],
            name="idx_endpoints_project_status",
        ),
    ]

    created["sources"] = [
        await db["sources"].create_index(
            [("project_id", ASCENDING), ("_id", ASCENDING)],
            name="idx_sources_project_page",
        ),
    ]

    created["events"] = [
        await db["events"].create_index(
            [("project_id", ASCENDING), ("created_at", DESCENDING), ("event_id", DESCENDING)],
            name="idx_events_project_page",
        ),
        await db["events"].create_index(
            [("project_id", ASCENDING), ("event_id", ASCENDING)],
            name="uniq_event_project_idempotency",
            unique=True,
        ),
        await db["events"].create_index(
            [("project_id", ASCENDING), ("created_at", DESCENDING)],
            name="idx_events_project_created_at",
        ),
    ]

    created["deliveries"] = [
        await db["deliveries"].create_index(
            [("project_id", ASCENDING), ("updated_at", DESCENDING), ("_id", DESCENDING)],
            name="idx_deliveries_project_recent",
        ),
        await db["deliveries"].create_index(
            [("project_id", ASCENDING), ("event_id", ASCENDING), ("_id", ASCENDING)],
            name="idx_deliveries_project_event",
        ),
        await db["deliveries"].create_index(
            [("event_id", ASCENDING), ("endpoint_id", ASCENDING)],
            name="uniq_delivery_event_endpoint",
            unique=True,
        ),
        await db["deliveries"].create_index(
            [("project_id", ASCENDING), ("status", ASCENDING), ("updated_at", DESCENDING)],
            name="idx_deliveries_project_status_updated",
        ),
        await db["deliveries"].create_index(
            [("created_at", DESCENDING)],
            name="idx_deliveries_created_at",
        ),
    ]

    created["outbox"] = [
        await db["outbox"].create_index(
            [("project_id", ASCENDING), ("status", ASCENDING),
             ("created_at", ASCENDING), ("_id", ASCENDING)],
            name="idx_outbox_dispatch_order",
        ),
        await db["outbox"].create_index(
            [("status", ASCENDING), ("created_at", ASCENDING)],
            name="idx_outbox_status_created",
        ),
        await db["outbox"].create_index(
            [("project_id", ASCENDING), ("aggregate_id", ASCENDING)],
            name="idx_outbox_project_aggregate",
        ),
    ]

    created["replay_idempotency"] = [
        await db["replay_idempotency"].create_index(
            [("delivery_id", ASCENDING), ("idempotency_key", ASCENDING)],
            name="uniq_replay_idempotency_key",
            unique=True,
        ),
    ]

    created["replay_audits"] = [
        await db["replay_audits"].create_index(
            [("replay_id", ASCENDING)],
            name="uniq_replay_audit_id",
            unique=True,
        ),
        await db["replay_audits"].create_index(
            [("delivery_id", ASCENDING), ("queued_at", DESCENDING)],
            name="idx_replay_audits_delivery_queued",
        ),
    ]

    created["worker_heartbeats"] = [
        await db["worker_heartbeats"].create_index(
            [("worker_id", ASCENDING)],
            name="uniq_worker_heartbeat_id",
            unique=True,
        ),
        await db["worker_heartbeats"].create_index(
            [("project_id", ASCENDING), ("last_heartbeat_at", DESCENDING)],
            name="idx_worker_heartbeats_project_updated",
        ),
    ]

    created["sandbox_runs"] = [
        await db["sandbox_runs"].create_index(
            [("session_hash", ASCENDING), ("expires_at", DESCENDING)],
            name="idx_sandbox_runs_session_expires",
        ),
        await db["sandbox_runs"].create_index(
            [("expires_at", ASCENDING)],
            name="ttl_sandbox_runs_expires_at",
            expireAfterSeconds=0,
        ),
    ]

    return created


async def _main_async() -> None:
    settings = load_mongo_settings()
    client = create_mongo_client(settings.uri)
    try:
        await ping_database(client)
        db = client[settings.database]
        indexes = await ensure_indexes(db)
        print(f"Connected to MongoDB database '{settings.database}' and ensured indexes:")
        for collection, names in indexes.items():
            print(f"  - {collection}: {', '.join(names)}")
    finally:
        await client.close()


def main() -> None:
    asyncio.run(_main_async())


async def latest_heartbeat(database, project: str | None) -> dict | None:
    """Read only the configured project's most recent worker signal."""
    if database is None or not project:
        return None
    return await database["worker_heartbeats"].find_one(
        {"project_id": project},
        {"_id": 0, "worker_id": 1, "status": 1, "last_heartbeat_at": 1},
        sort=[("last_heartbeat_at", -1)],
    )


def due_jobs_filter(project: str, now) -> dict:
    """Shared eligibility for worker claims and the overdue queue count."""
    return {
        "project_id": project,
        "event_type": {"$in": ["delivery.requested", "delivery.replay_requested"]},
        "$or": [
            {"status": "pending", "due_at": {"$lte": now}},
            {"status": "pending", "due_at": {"$exists": False}, "retries": {"$in": [None, 0]}},
            {"status": "sending", "lease_until": {"$lte": now}},
        ],
    }


if __name__ == "__main__":
    main()
