"""Single-project workspace. No automatic selection of another tenant's records."""
import json
import os
from base64 import b64decode, urlsafe_b64encode
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pymongo.errors import PyMongoError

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


def next_cursor(project: str, status: schemas.DeliveryStatus | None, event: dict) -> str:
    position = [project, status, utc(event["created_at"]).isoformat(), event["event_id"]]
    return urlsafe_b64encode(json.dumps(position).encode()).decode().rstrip("=")


def cursor_boundary(
    token: str, project: str | None, status: schemas.DeliveryStatus | None
) -> list[dict]:
    # Client input only determines the position. Tenant selection always comes from the API.
    try:
        raw = b64decode(token + "=" * (-len(token) % 4), altchars=b"-_", validate=True)
        encoded = json.loads(raw.decode("utf-8"))
        if not isinstance(encoded, list) or len(encoded) != 4 or encoded[:2] != [project, status]:
            raise ValueError
        stamp, event_id = encoded[2:]
        if not isinstance(event_id, str) or not IDENTIFIER.fullmatch(event_id):
            raise ValueError
        date = datetime.fromisoformat(stamp)
        if date.tzinfo != timezone.utc or date.microsecond % 1000:
            raise ValueError
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise HTTPException(400) from None
    return [
        {"created_at": {"$lt": date}},
        {"created_at": date, "event_id": {"$lt": event_id}},
    ]


@router.get(
    "/v1/events",
    response_model=list[schemas.EventSummary],
    responses={
        200: {"headers": {"X-Next-Cursor": {
            "description": "Pass as cursor with the same status to fetch older events.",
            "schema": {"type": "string"},
        }}},
        400: {"description": "Invalid cursor for this project or delivery status"},
        403: {"description": "Project differs from the configured workspace"},
        503: {"description": "Event history unavailable"},
    },
)
async def recent_events(
    request: Request,
    response: Response,
    project_id: str | None = None,
    status: schemas.DeliveryStatus | None = Query(None, description="Match any current delivery"),
    cursor: str | None = Query(None, max_length=768),
    limit: int = Query(50, ge=1, le=100),
):
    db = database(request)
    project = request.app.state.project
    response.headers["Cache-Control"] = "no-store"
    if project_id is not None and project_id != project:
        raise HTTPException(403)
    match = {"project_id": project}
    if cursor is not None:
        match["$or"] = cursor_boundary(cursor, project, status)
    if not project:
        await db.command("ping")
        return []

    pipeline = [
        {"$match": match},
        {"$sort": {"created_at": -1, "event_id": -1}},
        {"$project": {"_id": 0, "event_id": 1, "external_event_id": 1, "event_type": 1,
                      "source_id": 1, "source_name": 1, "created_at": 1, "receipt": 1}},
    ]
    # Limit the common unfiltered path before joining. Filtered pages count events,
    # not matching deliveries, and always retain the other destinations.
    if not status:
        pipeline.append({"$limit": limit + 1})
    pipeline.append({"$lookup": {
        "from": "deliveries", "localField": "event_id", "foreignField": "event_id",
        "pipeline": [
            {"$match": {"project_id": project}},
            {"$sort": {"_id": 1}},
            {"$project": {"endpoint_id": 1, "destination_name": 1, "status": 1,
                          "operation_key": 1, "config_version": 1, "generation": 1, "attempts": 1}},
        ],
        "as": "deliveries",
    }})
    if status:
        pipeline.extend([{"$match": {"deliveries.status": status}}, {"$limit": limit + 1}])

    try:
        async with await db.events.aggregate(pipeline, maxTimeMS=10000) as result:
            events = await result.to_list(length=limit + 1)
    except PyMongoError:
        raise HTTPException(503, headers={"Retry-After": "2"}) from None
    if len(events) > limit:
        events.pop()
        response.headers["X-Next-Cursor"] = next_cursor(project, status, events[-1])

    for event in events:
        event["received_at"] = utc(event["created_at"])
        event["source_name"] = event.get("source_name") or event["source_id"]
        for delivery in event["deliveries"]:
            delivery["delivery_id"] = delivery["_id"]
            delivery["destination_id"] = delivery["endpoint_id"]
            delivery["attempts"] = [
                {**a, "started_at": utc(a["started_at"]), "next_retry_at": utc(a.get("next_retry_at"))}
                for a in delivery.get("attempts", []) if a["outcome"] != "replay_queued"
            ]
    return events
