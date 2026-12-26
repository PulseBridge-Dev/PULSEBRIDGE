import asyncio
import logging
import os
import re
from pathlib import Path
from urllib.parse import urlsplit
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from dotenv import dotenv_values
from pydantic import BaseModel
from pymongo.errors import PyMongoError
from pymongo.asynchronous.database import AsyncDatabase
from starlette.exceptions import HTTPException

if __package__:
    from . import db as mongo_db_module
    from . import identity, intake, schemas, workspace, provision, sandbox, performance, guards, telemetry
    from .replay_store import InMemoryReplayStore, MongoReplayStore, ReplayStore
else:  # uvicorn main:app --app-dir backend
    import db as mongo_db_module
    import identity, intake, schemas, workspace, provision, sandbox, performance, guards, telemetry
    from replay_store import InMemoryReplayStore, MongoReplayStore, ReplayStore

CLIENT_TRACE = re.compile(r"[A-Za-z0-9._-]{1,128}")
REQUEST_ID_HEADER = "X-Request-ID"
logger = logging.getLogger("pulsebridge.api")


def frontend_origins() -> list[str]:
    value = os.getenv("FRONTEND_URL")
    if value is None:
        value = dotenv_values(Path(__file__).with_name(".env")).get(
            "FRONTEND_URL", "http://localhost:5173"
        )
    origin = (value or "").strip().rstrip("/")
    parsed = urlsplit(origin)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname or parsed.username is not None
        or "*" in origin or any(c.isspace() for c in origin)
        or origin != f"{parsed.scheme}://{parsed.netloc}"
    ):
        raise ValueError("FRONTEND_URL must be a single HTTP or HTTPS origin")
    port = parsed.port
    if parsed.hostname in {"localhost", "127.0.0.1"}:
        suffix = f":{port}" if port else ""
        return [f"{parsed.scheme}://{host}{suffix}" for host in ("localhost", "127.0.0.1")]
    return [origin]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


def health() -> HealthResponse:
    return HealthResponse()


def add_trace_headers(request: Request, response: Response) -> None:
    response.headers[REQUEST_ID_HEADER] = request.state.request_id
    client_trace = request.headers.get(REQUEST_ID_HEADER, "").strip()
    if CLIENT_TRACE.fullmatch(client_trace):
        response.headers["X-Correlation-ID"] = client_trace


async def assign_request_id(request: Request, call_next):
    request.state.request_id = str(uuid4())
    response = await telemetry.serve(request, call_next)
    add_trace_headers(request, response)
    if request.url.path.startswith("/v1/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = request.state.request_id
    response = JSONResponse(
        status_code=status,
        content={"error": {"code": code, "message": message, "request_id": request_id}},
        headers=headers,
    )
    add_trace_headers(request, response)
    return response


async def handle_http_error(request: Request, exc: HTTPException) -> Response:
    if exc.status_code < 200 or exc.status_code in (204, 205, 304):
        return Response(status_code=exc.status_code, headers=exc.headers)
    try:
        status = HTTPStatus(exc.status_code)
        code, message = status.name, status.phrase
    except ValueError:
        code, message = "HTTP_ERROR", "The request could not be completed."
    return error_response(request, exc.status_code, code, message, exc.headers)


async def handle_validation_error(request: Request, _exc: RequestValidationError) -> JSONResponse:
    return error_response(request, 422, "VALIDATION_ERROR", "The request contains invalid data.")


async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
    logger.error('{"event":"http.unhandled","request_id":"%s"}', request.state.request_id)
    return error_response(request, 500, "INTERNAL_SERVER_ERROR", "An unexpected error occurred.")


def create_app(
    *,
    mongo_db: AsyncDatabase | None = None,
    use_mongo: bool | None = None,
) -> FastAPI:
    initial_store = None
    if mongo_db is not None:
        initial_store = MongoReplayStore(mongo_db)
    elif use_mongo is False:
        # Only explicitly isolated tests request this store.
        initial_store = InMemoryReplayStore.seeded()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        client = None
        tracing = None
        try:
            if mongo_db is not None:
                await mongo_db_module.ensure_indexes(mongo_db)
            elif use_mongo is not False:
                settings = mongo_db_module.load_mongo_settings()
                client = mongo_db_module.create_mongo_client(settings.uri)
                await mongo_db_module.ping_database(client)
                database = client[settings.database]
                await mongo_db_module.ensure_indexes(database)
                application.state.mongo_client = client
                application.state.mongo_db = database
                application.state.sandbox_store = sandbox.MongoSandboxStore(database)
                project = await provision.restore(application.state, workspace.configured_project())
                application.state.project = project
                if project:
                    if not await database.projects.find_one({"_id": project}, {"_id": 1}):
                        raise RuntimeError("Configured project was not found in MongoDB")
                    application.state.replay_store = MongoReplayStore(database, project)
                    application.state.sources.update(await intake.configured_sources(database, project))
            application.state.metrics_cache = performance.open_cache()
            application.state.api_timeout = telemetry.deadline()
            tracing = application.state.tracing = telemetry.provider("pulsebridge-api")
            yield
        finally:
            if tracing is not None:
                await asyncio.to_thread(tracing.shutdown)
            if client is not None:
                await client.close()
            if application.state.metrics_cache is not None:
                await application.state.metrics_cache.aclose()

    application = FastAPI(
        title="PulseBridge",
        version="0.1.0",
        lifespan=lifespan,
        exception_handlers={
            HTTPException: handle_http_error,
            RequestValidationError: handle_validation_error,
            Exception: handle_unexpected_error,
        },
    )
    @application.exception_handler(PyMongoError)
    async def storage_error(request: Request, exc: PyMongoError):
        return error_response(request, 503, "STORAGE_UNAVAILABLE", "Database unavailable.")

    application.state.setup_key = None
    application.state.api_timeout = telemetry.deadline()
    application.state.tracing = telemetry.trace.get_tracer_provider()
    application.state.metrics_cache = None
    application.state.project = None
    application.state.sources = {}
    application.state.mongo_client = None
    application.state.mongo_db = mongo_db
    application.state.replay_store = initial_store
    application.state.sandbox_store = (
        sandbox.MongoSandboxStore(mongo_db)
        if mongo_db is not None
        else sandbox.InMemorySandboxStore()
    )

    origins = frontend_origins()
    application.state.frontend_origins = origins
    application.add_middleware(performance.ReadCompression)
    application.add_middleware(telemetry.ApiDeadline, error=error_response)
    application.add_middleware(guards.ApiGuard, error=error_response)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=["GET", "POST"],
        allow_headers=[
            "Content-Type", "Idempotency-Key", "X-Request-ID", "Authorization",
            "X-PB-Event-ID", "X-PB-Timestamp", "X-PB-Signature", "X-PB-Setup",
            "X-PB-Sandbox-Session",
        ],
        expose_headers=[
            "X-Request-ID", "X-Correlation-ID", "X-Intake-Request-ID", "X-Trace-ID",
            "Retry-After", "X-Next-Cursor", "X-PB-Server-Time",
            "X-PB-Sandbox-Session",
        ],
    )
    application.middleware("http")(assign_request_id)
    application.get("/healthz", summary="Check API health")(health)
    application.include_router(sandbox.router)

    application.get("/readyz")(workspace.ready)
    application.get("/v1/me", response_model=identity.Session)(identity.current_session)
    private = [Depends(identity.require_member)]

    @application.get("/v1/worker/heartbeat", dependencies=private, tags=["Operations"])
    async def worker_heartbeat(request: Request) -> dict[str, object]:
        database = getattr(request.app.state, "mongo_db", None)
        project = getattr(request.app.state, "project", None)
        doc = await mongo_db_module.latest_heartbeat(database, project)
        if not doc:
            return {"status": "unknown", "worker_id": None, "last_heartbeat_at": None}
        last_at = doc.get("last_heartbeat_at")
        return {
            "status": doc.get("status", "running"),
            "worker_id": doc.get("worker_id"),
            "last_heartbeat_at": last_at.isoformat() if hasattr(last_at, "isoformat") else last_at,
        }

    application.include_router(workspace.router, dependencies=private)
    application.include_router(provision.router, dependencies=[Depends(identity.require_owner)])

    application.post(
        "/v1/events/{endpoint_id}", status_code=202, tags=["Intake"],
        summary="Verify a signed event and atomically queue its deliveries",
        openapi_extra={
            "parameters": [
                {"in": "header", "name": header, "required": True, "schema": {"type": "string"}}
                for header in ("X-PB-Event-ID", "X-PB-Timestamp", "X-PB-Signature")
            ],
            "requestBody": {"required": True, "content": {"application/json": {"schema": {
                "type": "object", "required": ["event_type"],
                "properties": {"event_type": {"type": "string", "example": "payment.confirmed"}},
            }}}},
        },
    )(intake.receive)

    @application.get(
        "/v1/deliveries/{delivery_id}/preview",
        dependencies=private,
        response_model=schemas.ReplayPreviewResponse,
        summary="Preview replay eligibility for a delivery",
        tags=["Replay"],
    )
    async def preview_replay(delivery_id: str, request: Request) -> schemas.ReplayPreviewResponse:
        store: ReplayStore = request.app.state.replay_store
        if store is None:
            raise HTTPException(404)
        return await store.preview(delivery_id)

    @application.post(
        "/v1/deliveries/{delivery_id}/replay",
        dependencies=[Depends(identity.require_operator)],
        response_model=schemas.ReplayReceipt,
        status_code=202,
        summary="Queue an audited replay for an eligible delivery",
        tags=["Replay"],
    )
    async def queue_replay(
        delivery_id: str,
        payload: schemas.ReplayRequest,
        request: Request,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> schemas.ReplayReceipt:
        store: ReplayStore = request.app.state.replay_store
        if store is None:
            raise HTTPException(404)
        return await store.queue_replay(
            delivery_id=delivery_id,
            reason=payload.reason,
            expected_generation=payload.expected_generation,
            idempotency_key=idempotency_key or "",
            request_id=request.state.request_id,
        )

    return application


app = create_app()
