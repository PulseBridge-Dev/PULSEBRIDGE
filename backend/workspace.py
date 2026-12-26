"""Single-project workspace. No automatic selection of another tenant's records."""
import hashlib
import json
import os
import re
from base64 import b64decode, urlsafe_b64encode
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pymongo.errors import PyMongoError

if __package__:
    from . import schemas
    from .metrics import Metrics, Window
    from .performance import overview
    from .incidents import Incident, group_incidents
    from .intake import IDENTIFIER
else:
    import schemas
    from metrics import Metrics, Window
    from performance import overview
    from incidents import Incident, group_incidents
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


async def ready(request: Request):
    await database(request).command("ping")
    return {"status": "ok"}


@router.get("/v1/sources")
async def sources(request: Request, response: Response,
                  after: str | None = Query(None, min_length=1, max_length=256),
                  limit: int = Query(50, ge=1, le=100)):
    db = database(request)
    project = request.app.state.project
    if not project:
        await db.command("ping")
        return {"project": None, "sources": []}
    # Join in MongoDB so adding sources does not add client round trips.
    # Constrain both sides of the join and keep credentials out of the result.
    match = {"project_id": project}
    if after:
        match["_id"] = {"$gt": after}
    pipeline = [
        {"$match": match},
        {"$sort": {"_id": 1}},
        {"$limit": limit + 1},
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
    if len(records) > limit:
        records.pop()
        response.headers["X-Next-Cursor"] = records[-1]["id"]
    info = await db.projects.find_one({"_id": project}, {"name": 1})
    return {"project": project, "project_name": (info or {}).get("name"), "sources": records}


def utc(value):
    return value if value is None or value.tzinfo else value.replace(tzinfo=timezone.utc)


def event_period(since: datetime | None, until: datetime | None) -> dict | None:
    if since is None and until is None:
        return None
    if not since or not until or not since.tzinfo or not until.tzinfo or since >= until:
        raise HTTPException(400)
    return {"$gte": since, "$lte": until}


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
    since: datetime | None = None,
    until: datetime | None = None,
    cursor: str | None = Query(None, max_length=768),
    q: str = Query("", max_length=80, pattern=r"^[^\x00-\x1f]*$"),
    limit: int = Query(50, ge=1, le=100),
):
    db = database(request)
    project = request.app.state.project
    response.headers["Cache-Control"] = "no-store"
    if project_id is not None and project_id != project:
        raise HTTPException(403)
    period = event_period(since, until)
    scope = f"{project}/{since.isoformat()}/{until.isoformat()}" if since and until else project
    search = q.strip()
    if search:
        # Keep cursors bounded even for escaped Unicode search terms.
        scope = hashlib.sha256(json.dumps([scope, search]).encode()).hexdigest()
    boundary = cursor_boundary(cursor, scope, status) if cursor is not None else None
    if not project:
        await db.command("ping")
        return []

    events = await read_events(db, project, limit + 1, boundary=boundary, status=status,
                               period=period, search=search)
    if len(events) > limit:
        events.pop()
        response.headers["X-Next-Cursor"] = next_cursor(scope, status, events[-1])
    response.headers["X-PB-Server-Time"] = datetime.now(timezone.utc).isoformat()
    return events


@router.get(
    "/v1/events/{event_id}",
    response_model=schemas.EventSummary,
    summary="Inspect a stored event and its destination histories",
    responses={
        404: {"description": "Event unavailable in the current project"},
        503: {"description": "Event store unavailable"},
    },
)
async def event_detail(
    event_id: str, request: Request, response: Response, project_id: str | None = None,
):
    """Use the internal event ID from the intake receipt. Receiver bodies stay private."""
    project = request.app.state.project
    if (
        not project
        or (project_id is not None and project_id != project)
        or not IDENTIFIER.fullmatch(event_id)
    ):
        raise HTTPException(404)
    events = await read_events(database(request), project, 1, event_id=event_id)
    if not events:
        raise HTTPException(404)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-PB-Server-Time"] = datetime.now(timezone.utc).isoformat()
    return events[0]


# Derive display text from known outcomes. Never echo arbitrary receiver evidence.
ATTEMPT_EVIDENCE = {
    "interrupted": "Worker lease expired. Check the receiver for this attempt ID before resending.",
    "accepted": "The receiver accepted this delivery.",
    "rejected": "The receiver rejected this delivery.",
    "rate_limited": "The receiver asked PulseBridge to slow down.",
    "timeout": "No confirmed response. Check the receiver for this operation key.",
    "network_error": "Delivery could not be confirmed. Check the receiver and connection.",
}


async def read_events(
    db, project: str, count: int, *, event_id: str | None = None, search: str = "",
    period: dict | None = None, boundary: list[dict] | None = None, status: schemas.DeliveryStatus | None = None,
) -> list[dict]:
    """Apply the same project scope, field allowlist and UTC conversion to both reads."""
    match = {"project_id": project}
    if period:
        match["created_at"] = period
    if event_id is not None:
        match["event_id"] = event_id
    if boundary is not None:
        match["$or"] = boundary
    if search:
        literal = {"$regex": re.escape(search), "$options": "i"}
        match["$and"] = [{"$or": [
            {field: literal} for field in ("event_id", "external_event_id", "event_type",
                                           "source_id", "source_name")
        ]}]
    pipeline = [{"$match": match}]
    if event_id is None:
        pipeline.append({"$sort": {"created_at": -1, "event_id": -1}})
    pipeline.append({"$project": {
        "_id": 0, "event_id": 1, "external_event_id": 1, "event_type": 1,
        "source_id": 1, "source_name": 1, "created_at": 1, "receipt": 1,
    }})
    # Limit the common unfiltered path before joining. Filtered pages count events,
    # not matching deliveries, and always retain the other destinations.
    if not status:
        pipeline.append({"$limit": count})
    pipeline.append({"$lookup": {
        "from": "deliveries", "localField": "event_id", "foreignField": "event_id",
        "pipeline": [
            {"$match": {"project_id": project}},
            {"$sort": {"_id": 1}},
            {"$project": {"endpoint_id": 1, "destination_name": 1, "status": 1,
                          "operation_key": 1, "config_version": 1, "generation": 1,
                          "attempts.attempt_id": 1, "attempts.attempt_number": 1,
                          "attempts.outcome": 1, "attempts.http_status": 1,
                          "attempts.latency_ms": 1, "attempts.started_at": 1,
                          "attempts.retry_reason": 1,
                          "attempts.trigger": 1, "attempts.finished_at": 1, "attempts.next_retry_at": 1}},
        ],
        "as": "deliveries",
    }})
    if status:
        pipeline.extend([{"$match": {"deliveries.status": status}}, {"$limit": count}])

    try:
        async with await db.events.aggregate(pipeline, maxTimeMS=10000) as result:
            events = await result.to_list(length=count)
    except PyMongoError:
        raise HTTPException(503, headers={"Retry-After": "2"}) from None
    for event in events:
        event["received_at"] = utc(event["created_at"])
        event["source_name"] = event.get("source_name") or event["source_id"]
        for delivery in event["deliveries"]:
            delivery["delivery_id"] = delivery["_id"]
            delivery["destination_id"] = delivery["endpoint_id"]
            delivery["attempts"] = [
                {
                    **attempt,
                    "started_at": utc(attempt["started_at"]),
                    "finished_at": utc(attempt.get("finished_at")),
                    "next_retry_at": utc(attempt.get("next_retry_at")),
                    "evidence": ATTEMPT_EVIDENCE[attempt["outcome"]],
                }
                for attempt in delivery.get("attempts", [])
                if attempt["outcome"] != "replay_queued"
            ]
    return events


@router.get("/v1/projects/{project_id}/incidents", response_model=list[Incident])
@router.get("/v1/incidents", response_model=list[Incident])
async def recent_incidents(
    request: Request, response: Response, project_id: str | None = None,
    since: datetime | None = None, until: datetime | None = None,
    offset: int = Query(0, ge=0, le=200), limit: int = Query(50, ge=1, le=100),
):
    """Group unresolved attempts in the last 200 updated deliveries for this workspace."""
    project = request.app.state.project
    response.headers["Cache-Control"] = "no-store"
    if project_id is not None and project_id != project:
        raise HTTPException(403)
    if not project:
        return []
    db = database(request)
    parent = {"project_id": project}
    period = event_period(since, until)
    if period:
        parent["created_at"] = period
    pipeline = [
        {"$match": {"project_id": project}},
        {"$sort": {"updated_at": -1, "_id": -1}},
        {"$limit": 200},
        {"$project": {
            "event_id": 1, "endpoint_id": 1, "destination_name": 1, "status": 1,
            "attempts.attempt_id": 1, "attempts.attempt_number": 1, "attempts.outcome": 1,
            "attempts.started_at": 1, "attempts.http_status": 1, "attempts.latency_ms": 1,
        }},
        {"$lookup": {
            "from": "events", "localField": "event_id", "foreignField": "event_id",
            "pipeline": [{"$match": parent}, {"$project": {"_id": 1}}, {"$limit": 1}],
            "as": "parent",
        }},
        {"$match": {"parent.0": {"$exists": True}}},
    ]
    try:
        async with await db.deliveries.aggregate(pipeline, maxTimeMS=10000) as cursor:
            # Group before slicing so evidence for one incident stays together.
            groups = group_incidents(await cursor.to_list(length=200))
            if offset + limit < len(groups):
                response.headers["X-Next-Cursor"] = str(offset + limit)
            return groups[offset:offset + limit]
    except PyMongoError:
        raise HTTPException(503, headers={"Retry-After": "2"}) from None


@router.get("/v1/projects/{project_id}/metrics", response_model=Metrics)
@router.get("/v1/metrics", response_model=Metrics | None)
async def overview_metrics(request: Request, response: Response, project_id: str | None = None,
                           window: Window = "24h", fresh: bool = False):
    """Delivery counts for events received in this window, plus current queue and worker state."""
    response.headers["Cache-Control"] = "no-store"
    project = request.app.state.project
    if project_id is not None and project_id != project:
        raise HTTPException(403)
    if not project:
        return None
    return await overview(request.app.state.metrics_cache, database(request), project, window, fresh)
