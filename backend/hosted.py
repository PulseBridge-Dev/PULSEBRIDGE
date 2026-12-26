"""Public demo entry point. Never mount the private workspace API here."""
import asyncio
import logging
import os
import re
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from dotenv import dotenv_values
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StrictBool
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db, main, sandbox, operator_hash, telemetry
from .sandbox_worker import CONTROL, WorkerSandbox

DATABASE = "pulsebridge_sandbox"
EXPIRING = (
    "events",
    "deliveries",
    "outbox",
    "sandbox_receipts",
    "replay_audits",
    "replay_idempotency",
)
logger = logging.getLogger("pulsebridge.hosted")

ORIGINS_KEY = "PB_SANDBOX_FRONTEND_ORIGINS"


def sandbox_origins() -> list[str]:
    """Keep hosted browser clients separate from the private workspace's FRONTEND_URL."""
    value = os.getenv(ORIGINS_KEY)
    if value is None:
        env = dotenv_values(Path(__file__).with_name(".env"), interpolate=False)
        value = env.get(ORIGINS_KEY, "https://pulsebridgefrontend.vercel.app")
    if not value or not value.strip():
        return []  # Same-origin deployment.

    origins = []
    for item in value.split(","):
        origin = item.strip().removesuffix("/")
        parsed = urlsplit(origin)
        host = parsed.hostname or ""
        local = host in {"localhost", "127.0.0.1"}
        if (
            not re.fullmatch(r"[a-zA-Z0-9.-]+", host)
            or parsed.username is not None
            or parsed.scheme != "https" and not (local and parsed.scheme == "http")
            or origin != f"{parsed.scheme}://{parsed.netloc}"
            or parsed.netloc.endswith(":")
            or any(c.isspace() for c in origin)
        ):
            raise ValueError(f"{ORIGINS_KEY} requires exact HTTPS origins or loopback URLs")
        port = parsed.port
        default = 443 if parsed.scheme == "https" else 80
        normalized = f"{parsed.scheme}://{host}"
        if port is not None and port != default:
            normalized += f":{port}"
        if normalized not in origins:
            origins.append(normalized)
    return origins


@asynccontextmanager
async def lifespan(app: FastAPI):
    uri = os.environ["PB_SANDBOX_MONGODB_URI"].strip()
    secret = os.environ["PB_SANDBOX_SECRET"].encode()
    if not uri or len(secret) < 32:
        raise RuntimeError(
            "Set a dedicated sandbox URI and two distinct secrets "
            "of at least 32 bytes."
        )

    app.state.admin_hash = await asyncio.to_thread(operator_hash.configured_hash, secret)
    app.state.admin_slots = asyncio.Semaphore(2)
    sandbox._sandbox_limits()

    # Cold SRV discovery and replica selection can outlast a single TCP connection.
    client = db.create_mongo_client(
        uri,
        selection_ms=45000,
        connect_ms=20000,
    )

    try:
        database = client[DATABASE]
        await db.ensure_indexes(database)

        for name in EXPIRING:
            await database[name].create_index(
                "expires_at",
                name="ttl_sandbox_expiry",
                expireAfterSeconds=0,
            )

        store = WorkerSandbox(database, secret)
        await store.prepare()

        app.state.sandbox_store = store

        app.state.tracing = telemetry.provider("pulsebridge-sandbox")
        store.tracing = app.state.tracing
        task = asyncio.create_task(store.work())

        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await asyncio.to_thread(app.state.tracing.shutdown)

    finally:
        await client.close()


async def protect(request: Request, call_next):
    async def dispatch(req):
        try:
            return await call_next(req)
        except PyMongoError:
            return main.error_response(
                req,
                503,
                "STORAGE_UNAVAILABLE",
                "Sandbox temporarily unavailable.",
            )
        except Exception as exc:
            return await main.handle_unexpected_error(req, exc)

    response = await main.assign_request_id(request, dispatch)

    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "frame-ancestors 'none'; "
        "base-uri 'none'"
    )

    return response


router = APIRouter()


@router.get("/api/health")
def health():
    return main.health()


@router.get("/api/readyz")
async def ready(request: Request):
    store = request.app.state.sandbox_store
    await store.db.command("ping")

    if monotonic() - store.last_tick > 45:
        raise HTTPException(503)

    return {"status": "ok"}


@router.get("/api/sandbox/status")
async def status(request: Request):
    return {
        "paused": await request.app.state.sandbox_store.paused()
    }


class Pause(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: StrictBool


@router.post("/api/sandbox/pause")
async def pause(payload: Pause, request: Request):
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not 32 <= len(token) <= 512:
        raise HTTPException(403)
    async with request.app.state.admin_slots:
        if not await asyncio.to_thread(operator_hash.matches, request.app.state.admin_hash, token.encode()):
            raise HTTPException(403)

    store = request.app.state.sandbox_store

    await store.db.sandbox_locks.update_one(
        CONTROL,
        {"$set": {"paused": payload.paused}},
    )

    store.wake.set()

    telemetry.emit("sandbox.pause", paused=payload.paused, request_id=request.state.request_id)

    return {"paused": payload.paused}


@router.post("/api/sandbox/runs/{run_id}/{action}")
async def recover(
    run_id: str,
    action: Literal["replay", "reconcile"],
    request: Request,
):
    session = sandbox._require_session_hash(
        sandbox.session_value(request)
    )

    return await request.app.state.sandbox_store.recover(
        run_id,
        session,
        action,
        request.state.request_id,
    )


def create_app() -> FastAPI:
    app = FastAPI(lifespan=lifespan, openapi_url=None)
    app.state.api_timeout = telemetry.deadline()
    app.state.tracing = telemetry.trace.get_tracer_provider()
    app.add_exception_handler(StarletteHTTPException, main.handle_http_error)
    app.add_exception_handler(RequestValidationError, main.handle_validation_error)
    app.add_middleware(main.performance.ReadCompression)
    app.add_middleware(telemetry.ApiDeadline, error=main.error_response)
    app.add_middleware(main.guards.ApiGuard, error=main.error_response, prefix="/api")
    app.middleware("http")(protect)
    # Register last so errors converted by protect also reach browser clients.
    # The operator's Authorization header is never needed by the public UI.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=sandbox_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", main.REQUEST_ID_HEADER, sandbox.SESSION_HEADER],
        expose_headers=[
            sandbox.SESSION_HEADER, main.REQUEST_ID_HEADER, "X-Correlation-ID", "Retry-After", "X-Trace-ID",
        ],
    )
    # Register reset before the generic recovery action and API routes before static files.
    app.include_router(sandbox.router, prefix="/api")
    app.include_router(router)
    dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if (dist / "walkthrough" / "index.html").is_file():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app


app = create_app()
