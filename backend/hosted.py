
"""Public demo entry point. Never mount the private workspace API here."""
import asyncio
import logging
import os
import secrets
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from time import monotonic
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StrictBool
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db, main, sandbox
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

# Only the deployed public Vercel frontend is allowed to call this API.
ALLOWED_ORIGINS = [
    "https://pulsebridgefrontend.vercel.app",
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    uri = os.environ["PB_SANDBOX_MONGODB_URI"].strip()
    secret = os.environ["PB_SANDBOX_SECRET"].encode()
    admin = os.environ["PB_SANDBOX_ADMIN_TOKEN"].encode()

    if not uri or min(len(secret), len(admin)) < 32 or secret == admin:
        raise RuntimeError(
            "Set a dedicated sandbox URI and two distinct secrets "
            "of at least 32 bytes."
        )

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
        app.state.authorization = b"Bearer " + admin

        task = asyncio.create_task(store.work())

        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    finally:
        await client.close()


app = FastAPI(lifespan=lifespan, openapi_url=None)

# CORS must be registered before the application handles browser API requests.
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

app.add_exception_handler(
    StarletteHTTPException,
    main.handle_http_error,
)
app.add_exception_handler(
    RequestValidationError,
    main.handle_validation_error,
)


@app.middleware("http")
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

    if response.status_code >= 400 and request.url.path.startswith("/api/"):
        logger.warning(
            "sandbox status=%s request_id=%s",
            response.status_code,
            request.state.request_id,
        )

    return response


app.include_router(sandbox.router, prefix="/api")


@app.get("/api/health")
def health():
    return main.health()


@app.get("/api/readyz")
async def ready(request: Request):
    store = request.app.state.sandbox_store
    await store.db.command("ping")

    if monotonic() - store.last_tick > 45:
        raise HTTPException(503)

    return {"status": "ok"}


@app.get("/api/sandbox/status")
async def status(request: Request):
    return {
        "paused": await request.app.state.sandbox_store.paused()
    }


class Pause(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paused: StrictBool


@app.post("/api/sandbox/pause")
async def pause(payload: Pause, request: Request):
    supplied = request.headers.get("authorization", "").encode()

    if not secrets.compare_digest(
        request.app.state.authorization,
        supplied,
    ):
        raise HTTPException(403)

    store = request.app.state.sandbox_store

    await store.db.sandbox_locks.update_one(
        CONTROL,
        {"$set": {"paused": payload.paused}},
    )

    store.wake.set()

    logger.warning(
        "sandbox paused=%s request_id=%s",
        payload.paused,
        request.state.request_id,
    )

    return {"paused": payload.paused}


@app.post("/api/sandbox/runs/{run_id}/{action}")
async def recover(
    run_id: str,
    action: Literal["replay", "reconcile"],
    request: Request,
):
    session = sandbox._require_session_hash(
        request.headers.get(sandbox.SESSION_HEADER)
    )

    return await request.app.state.sandbox_store.recover(
        run_id,
        session,
        action,
        request.state.request_id,
    )


# Leave API tests independent of the Node build. The deployment image includes dist.
dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"

if (dist / "walkthrough" / "index.html").is_file():
    app.mount(
        "/",
        StaticFiles(directory=dist, html=True),
    )
