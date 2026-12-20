"""Single-project workspace. No automatic selection of another tenant's records."""
import os
from datetime import timezone

from fastapi import APIRouter, HTTPException, Request

if __package__:
    from . import schemas
    from .intake import IDENTIFIER
else:
    import schemas
    from intake import IDENTIFIER

router = APIRouter(tags=["Workspace"])


def configured_project() -> str | None:
    project = os.getenv("PB_PROJECT_ID", "").strip()
    if not project:
        return None
    if project == "proj_pulsebridge_demo" or not IDENTIFIER.fullmatch(project):
        raise RuntimeError("PB_PROJECT_ID must identify a non-demo project")
    return project


def database(request: Request):
    db = request.app.state.mongo_db
    if db is None:
        raise HTTPException(503)
    return db


@router.get("/readyz")
async def ready(request: Request):
    await database(request).command("ping")
    return {"status": "ok"}


@router.get("/v1/sources")
async def sources(request: Request):
    db = database(request)
    project = request.app.state.project
    if not project:
        await db.command("ping")
        return {"project": None, "sources": []}
    # Join in MongoDB so adding sources does not add client round trips.
    # Constrain both sides of the join and keep credentials out of the result.
    pipeline = [
        {"$match": {"project_id": project}},
        {"$lookup": {
            "from": "endpoints",
            "localField": "endpoint_ids",
            "foreignField": "_id",
            "pipeline": [
                {"$match": {"project_id": project}},
                {"$project": {"_id": 0, "name": 1, "status": 1}},
            ],
            "as": "destinations",
        }},
        {"$project": {
            "name": 1, "status": 1, "destinations": 1,
            "managed": {"$ne": [{"$type": "$signing_encrypted"}, "missing"]},
        }},
    ]
    records = []
    async for source in await db.sources.aggregate(pipeline):
        source_id = source["_id"]
        records.append({
            "managed": source["managed"],
            "id": source_id,
            "name": source.get("name") or source_id,
            "configured": source_id in request.app.state.sources and source.get("status") == "active",
            "destinations": source["destinations"],
        })
    info = await db.projects.find_one({"_id": project}, {"name": 1})
    return {"project": project, "project_name": (info or {}).get("name"), "sources": records}


def utc(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


@router.get("/v1/events", response_model=list[schemas.EventSummary])
async def recent_events(request: Request):
    db = database(request)
    project = request.app.state.project
    if not project:
        await db.command("ping")
        return []
    events = await db.events.find(
        {"project_id": project},
        {"event_id": 1, "external_event_id": 1, "event_type": 1, "source_id": 1,
         "source_name": 1, "created_at": 1, "receipt": 1},
    ).sort([("created_at", -1), ("_id", -1)]).limit(50).to_list(length=50)
    grouped = {e["event_id"]: [] for e in events}
    if grouped:
        async for delivery in db.deliveries.find(
            {"project_id": project, "event_id": {"$in": list(grouped)}},
            {"event_id": 1, "endpoint_id": 1, "destination_name": 1, "status": 1,
             "operation_key": 1, "config_version": 1, "generation": 1, "attempts": 1},
        ).sort("_id", 1):
            attempts = [
                {**a, "started_at": utc(a["started_at"]), "next_retry_at": utc(a.get("next_retry_at"))}
                for a in delivery.get("attempts", []) if a["outcome"] != "replay_queued"
            ]
            grouped[delivery["event_id"]].append({
                **delivery, "delivery_id": delivery["_id"], "destination_id": delivery["endpoint_id"],
                "attempts": attempts,
            })
    return [
        {**e, "received_at": utc(e["created_at"]), "deliveries": grouped[e["event_id"]],
         "source_name": e.get("source_name") or e["source_id"]}
        for e in events
    ]
