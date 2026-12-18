from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from pymongo.asynchronous.database import AsyncDatabase

if __package__:
    from .db import create_mongo_client, ensure_indexes, load_mongo_settings, ping_database
else:
    from db import create_mongo_client, ensure_indexes, load_mongo_settings, ping_database

DEMO_PROJECT_ID = "proj_pulsebridge_demo"


def _payload_hash(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


async def seed_demo_data(db: AsyncDatabase) -> dict[str, int]:
    """Idempotently seed the PulseBridge demo project, endpoints, events, and deliveries."""
    await ensure_indexes(db)
    now = datetime.now(timezone.utc)

    upserted = {
        "projects": 0,
        "endpoints": 0,
        "events": 0,
        "deliveries": 0,
    }

    proj_res = await db["projects"].update_one(
        {"_id": DEMO_PROJECT_ID},
        {
            "$setOnInsert": {
                "_id": DEMO_PROJECT_ID,
                "name": "PulseBridge Demo",
                "slug": "pulsebridge-demo",
                "created_at": now,
                "updated_at": now,
            }
        },
        upsert=True,
    )
    if proj_res.upserted_id is not None:
        upserted["projects"] += 1

    endpoints = [
        {
            "_id": "ep_orders_api",
            "project_id": DEMO_PROJECT_ID,
            "name": "Orders API",
            "destination_url": "https://demo.pulsebridge.invalid/orders",
            "status": "active",
            "created_at": now,
            "updated_at": now,
        },
        {
            "_id": "ep_team_chat",
            "project_id": DEMO_PROJECT_ID,
            "name": "Team chat",
            "destination_url": "https://demo.pulsebridge.invalid/chat",
            "status": "active",
            "created_at": now,
            "updated_at": now,
        },
        {
            "_id": "ep_crm_sync",
            "project_id": DEMO_PROJECT_ID,
            "name": "CRM sync",
            "destination_url": "https://demo.pulsebridge.invalid/crm",
            "status": "active",
            "created_at": now,
            "updated_at": now,
        },
    ]
    for endpoint in endpoints:
        res = await db["endpoints"].update_one(
            {"_id": endpoint["_id"]},
            {"$setOnInsert": endpoint},
            upsert=True,
        )
        if res.upserted_id is not None:
            upserted["endpoints"] += 1

    evt_104_payload = {"order_id": "ord_9042", "amount_cents": 4900, "currency": "USD"}
    evt_103_payload = {"customer_id": "cust_4419", "plan": "growth"}
    evt_102_payload = {"refund_id": "ref_2108", "amount_cents": 1200, "currency": "USD"}

    events = [
        {
            "_id": "evt_104",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_104",
            "event_type": "payment.confirmed",
            "payload": evt_104_payload,
            "payload_hash": _payload_hash(evt_104_payload),
            "created_at": datetime(2026, 12, 16, 10, 0, 0, tzinfo=timezone.utc),
        },
        {
            "_id": "evt_103",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_103",
            "event_type": "customer.updated",
            "payload": evt_103_payload,
            "payload_hash": _payload_hash(evt_103_payload),
            "created_at": datetime(2026, 12, 16, 9, 56, 18, tzinfo=timezone.utc),
        },
        {
            "_id": "evt_102",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_102",
            "event_type": "refund.processed",
            "payload": evt_102_payload,
            "payload_hash": _payload_hash(evt_102_payload),
            "created_at": datetime(2026, 12, 16, 9, 53, 42, tzinfo=timezone.utc),
        },
    ]
    for event in events:
        res = await db["events"].update_one(
            {"_id": event["_id"]},
            {"$setOnInsert": event},
            upsert=True,
        )
        if res.upserted_id is not None:
            upserted["events"] += 1

    deliveries = [
        {
            "_id": "del_104_orders",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_104",
            "endpoint_id": "ep_orders_api",
            "destination_name": "Orders API",
            "status": "delivered",
            "operation_key": "evt_104-orders",
            "config_version": 1,
            "generation": 1,
            "attempts": [
                {
                    "attempt_id": "att_104_orders_1",
                    "attempt_number": 1,
                    "outcome": "accepted",
                    "http_status": 204,
                    "latency_ms": 92,
                    "started_at": datetime(2026, 12, 16, 10, 0, 1, tzinfo=timezone.utc),
                    "next_retry_at": None,
                    "evidence": "HTTP 204 accepted in 92 ms.",
                }
            ],
            "created_at": now,
            "updated_at": now,
        },
        {
            "_id": "del_104_chat",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_104",
            "endpoint_id": "ep_team_chat",
            "destination_name": "Team chat",
            "status": "delivered",
            "operation_key": "evt_104-chat",
            "config_version": 2,
            "generation": 1,
            "attempts": [
                {
                    "attempt_id": "att_104_chat_1",
                    "attempt_number": 1,
                    "outcome": "accepted",
                    "http_status": 200,
                    "latency_ms": 141,
                    "started_at": datetime(2026, 12, 16, 10, 0, 1, tzinfo=timezone.utc),
                    "next_retry_at": None,
                    "evidence": "HTTP 200 accepted in 141 ms.",
                }
            ],
            "created_at": now,
            "updated_at": now,
        },
        {
            "_id": "del_104_crm",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_104",
            "endpoint_id": "ep_crm_sync",
            "destination_name": "CRM sync",
            "status": "outcome_unknown",
            "operation_key": "evt_104-crm",
            "config_version": 3,
            "generation": 2,
            "attempts": [
                {
                    "attempt_id": "att_104_crm_1",
                    "attempt_number": 1,
                    "outcome": "rate_limited",
                    "http_status": 429,
                    "latency_ms": 84,
                    "started_at": datetime(2026, 12, 16, 10, 0, 1, tzinfo=timezone.utc),
                    "next_retry_at": datetime(2026, 12, 16, 10, 0, 31, tzinfo=timezone.utc),
                    "evidence": "HTTP 429 rate limited; Retry-After 30s honored.",
                },
                {
                    "attempt_id": "att_104_crm_2",
                    "attempt_number": 2,
                    "outcome": "timeout",
                    "http_status": None,
                    "latency_ms": 5000,
                    "started_at": datetime(2026, 12, 16, 10, 0, 36, tzinfo=timezone.utc),
                    "next_retry_at": None,
                    "evidence": "Timed out after 5000 ms; remote outcome unknown.",
                },
            ],
            "created_at": now,
            "updated_at": now,
        },
        {
            "_id": "del_103_crm",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_103",
            "endpoint_id": "ep_crm_sync",
            "destination_name": "CRM sync",
            "status": "rejected",
            "operation_key": "evt_103-crm",
            "config_version": 3,
            "generation": 1,
            "attempts": [
                {
                    "attempt_id": "att_103_crm_1",
                    "attempt_number": 1,
                    "outcome": "rejected",
                    "http_status": 422,
                    "latency_ms": 118,
                    "started_at": datetime(2026, 12, 16, 9, 56, 19, tzinfo=timezone.utc),
                    "next_retry_at": None,
                    "evidence": "HTTP 422 validation failed; CRM confirmed payload rejection.",
                }
            ],
            "created_at": now,
            "updated_at": now,
        },
        {
            "_id": "del_102_orders",
            "project_id": DEMO_PROJECT_ID,
            "event_id": "evt_102",
            "endpoint_id": "ep_orders_api",
            "destination_name": "Orders API",
            "status": "delivered",
            "operation_key": "evt_102-orders",
            "config_version": 1,
            "generation": 1,
            "attempts": [
                {
                    "attempt_id": "att_102_orders_1",
                    "attempt_number": 1,
                    "outcome": "accepted",
                    "http_status": 204,
                    "latency_ms": 76,
                    "started_at": datetime(2026, 12, 16, 9, 53, 43, tzinfo=timezone.utc),
                    "next_retry_at": None,
                    "evidence": "HTTP 204 accepted in 76 ms.",
                }
            ],
            "created_at": now,
            "updated_at": now,
        },
    ]
    for delivery in deliveries:
        res = await db["deliveries"].update_one(
            {"_id": delivery["_id"]},
            {"$setOnInsert": delivery},
            upsert=True,
        )
        if res.upserted_id is not None:
            upserted["deliveries"] += 1

    return upserted


async def _main_async() -> None:
    settings = load_mongo_settings()
    client = create_mongo_client(settings.uri)
    try:
        await ping_database(client)
        db = client[settings.database]
        counts = await seed_demo_data(db)
        print(
            f"Seeded database '{settings.database}': "
            f"projects={counts['projects']}, endpoints={counts['endpoints']}, "
            f"events={counts['events']}, deliveries={counts['deliveries']}"
        )
    finally:
        await client.close()


def main() -> None:
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
