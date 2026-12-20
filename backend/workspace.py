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
    records = []
    async for source in db.sources.find({"project_id": project}, {"name": 1, "status": 1, "endpoint_ids": 1, "signing_encrypted": 1}):
        targets = [
            {"name": endpoint["name"], "status": endpoint["status"]}
            async for endpoint in db.endpoints.find(
                {"project_id": project, "_id": {"$in": source.get("endpoint_ids", [])}},
                {"name": 1, "status": 1},
            )
        ]
        records.append({
            "managed": "signing_encrypted" in source, "id": source["_id"], "name": source.get("name") or source["_id"],
            "configured": source["_id"] in request.app.state.sources and source.get("status") == "active",
            "destinations": targets,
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
         "source_name": 1, "created_at": 1},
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
