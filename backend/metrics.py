"""Delivery outcomes for an event cohort and current project queue health."""
from datetime import datetime, timedelta, timezone
from math import ceil
from typing import Literal, get_args

from pydantic import BaseModel

if __package__:
    from .db import due_jobs_filter, latest_heartbeat
    from .schemas import DeliveryStatus
else:
    from db import due_jobs_filter, latest_heartbeat
    from schemas import DeliveryStatus

Window = Literal["1h", "24h", "7d"]
DURATIONS = {"1h": timedelta(hours=1), "24h": timedelta(days=1), "7d": timedelta(days=7)}
STALE_SECONDS = 60


class DestinationMetrics(BaseModel):
    name: str
    total: int
    delivered: int
    pending: int


class Metrics(BaseModel):
    events: int
    counts: dict[DeliveryStatus, int]
    total: int
    destinations: list[DestinationMetrics]
    retry_recoveries: int
    p95_ms: int | None
    refreshed_at: datetime
    since: datetime | None = None
    worker: Literal["running", "stale", "unknown", "stopped"] | None = None
    heartbeat_at: datetime | None = None
    due_jobs: int | None = None
    oldest_due_seconds: int | None = None


def summarize(rows, **values):
    counts = dict.fromkeys(get_args(DeliveryStatus), 0)
    routes = {}
    for row in rows:
        status, amount = row["status"], row["count"]
        counts[status] += amount
        route = routes.setdefault(row["endpoint"], DestinationMetrics(
            name=row["name"], total=0, delivered=0, pending=0,
        ))
        route.total += amount
        if status == "delivered":
            route.delivered += amount
        elif status in ("queued", "pending", "replay_queued"):
            route.pending += amount
    return Metrics(counts=counts, total=sum(counts.values()),
                   destinations=sorted(routes.values(), key=lambda d: (-d.total, d.name)), **values)


def sandbox_metrics(event: dict) -> Metrics:
    deliveries = event["deliveries"]
    latency = sorted(a["latency_ms"] for d in deliveries for a in d["attempts"]
                     if a.get("latency_ms") is not None)
    return summarize(
        [dict(endpoint=d["destination_id"], name=d["destination_name"], status=d["status"], count=1)
         for d in deliveries],
        events=1, refreshed_at=datetime.now(timezone.utc),
        retry_recoveries=sum(d["status"] == "delivered" and bool(d["attempts"])
                             and d["attempts"][-1].get("trigger") == "retry" for d in deliveries),
        p95_ms=latency[ceil(.95 * len(latency)) - 1] if latency else None,
    )


async def aggregate_one(collection, pipeline):
    async with await collection.aggregate(pipeline, maxTimeMS=10000) as cursor:
        return next(iter(await cursor.to_list(length=1)), {})


async def project_metrics(db, project: str, window: Window) -> Metrics:
    now = datetime.now(timezone.utc)
    now = now.replace(microsecond=now.microsecond // 1000 * 1000)
    since = now - DURATIONS[window]
    # Use the same event timestamps and scoped join as the linked event list.
    stats = await aggregate_one(db.events, [
        {"$match": {"project_id": project, "created_at": {"$gte": since, "$lte": now}}},
        {"$project": {"event_id": 1, "_id": 0}},
        {"$lookup": {
            "from": "deliveries", "localField": "event_id", "foreignField": "event_id",
            "pipeline": [
                {"$match": {"project_id": project}},
                {"$project": {"_id": 0, "status": 1, "endpoint_id": 1, "destination_name": 1,
                              "attempts.trigger": 1, "attempts.latency_ms": 1}},
            ], "as": "d",
        }},
        {"$facet": {
            "events": [{"$count": "n"}],
            "routes": [
                {"$unwind": "$d"},
                {"$group": {
                    "_id": {"endpoint": "$d.endpoint_id", "status": "$d.status"},
                    "name": {"$first": "$d.destination_name"}, "count": {"$sum": 1},
                    "recovered": {"$sum": {"$cond": [{"$and": [
                        {"$eq": ["$d.status", "delivered"]},
                        {"$eq": [{"$arrayElemAt": ["$d.attempts.trigger", -1]}, "retry"]},
                    ]}, 1, 0]}},
                }},
            ],
            "latency": [
                {"$unwind": "$d"}, {"$unwind": "$d.attempts"},
                {"$match": {"d.attempts.latency_ms": {"$type": "number"}}},
                {"$group": {"_id": None, "p95": {"$percentile": {
                    "input": "$d.attempts.latency_ms", "p": [0.95], "method": "approximate",
                }}}},
            ],
        }},
    ])
    queue = await aggregate_one(db.outbox, [
        {"$match": due_jobs_filter(project, now)},
        {"$group": {"_id": None, "count": {"$sum": 1}, "oldest": {"$min": {"$cond": [
            {"$eq": ["$status", "sending"]}, "$lease_until", {"$ifNull": ["$due_at", "$created_at"]},
        ]}}}},
    ])
    beat = await latest_heartbeat(db, project)
    last = (beat or {}).get("last_heartbeat_at")
    worker = "unknown"
    if last:
        last = last.replace(tzinfo=timezone.utc)
        worker = "running" if beat.get("status", "running") == "running" else "stopped"
        if (now - last).total_seconds() >= STALE_SECONDS:
            worker = "stale"
    oldest = queue.get("oldest")
    return summarize(
        [{**r["_id"], "count": r["count"], "name": r["name"]} for r in stats["routes"]],
        events=stats["events"][0]["n"] if stats["events"] else 0,
        retry_recoveries=sum(r["recovered"] for r in stats["routes"]),
        p95_ms=round(stats["latency"][0]["p95"][0]) if stats["latency"] else None,
        since=since, refreshed_at=now, worker=worker, heartbeat_at=last, due_jobs=queue.get("count", 0),
        oldest_due_seconds=max(0, int((now - oldest.replace(tzinfo=timezone.utc)).total_seconds())) if oldest else None,
    )
