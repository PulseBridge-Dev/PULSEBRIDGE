import logging
import re
from contextlib import asynccontextmanager
from http import HTTPStatus
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from pymongo.asynchronous.database import AsyncDatabase
from starlette.exceptions import HTTPException

if __package__:
    from . import db as mongo_db_module
    from . import schemas
    from .replay_store import InMemoryReplayStore, MongoReplayStore, ReplayStore
else:  # uvicorn main:app --app-dir backend
    import db as mongo_db_module
    import schemas
    from replay_store import InMemoryReplayStore, MongoReplayStore, ReplayStore

CLIENT_TRACE = re.compile(r"[A-Za-z0-9._-]{1,128}")
REQUEST_ID_HEADER = "X-Request-ID"
logger = logging.getLogger("pulsebridge.api")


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
    response = await call_next(request)
    add_trace_headers(request, response)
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
    logger.error("Unhandled API error request_id=%s", request.state.request_id)
    return error_response(request, 500, "INTERNAL_SERVER_ERROR", "An unexpected error occurred.")


def draft_examples() -> schemas.DraftExamplesResponse:
    return schemas.DraftExamplesResponse(
        event=schemas.EventSummary.model_config["json_schema_extra"]["examples"][0],
        replay_preview=schemas.ReplayPreviewResponse.model_config["json_schema_extra"]["examples"][0],
        replay_receipt=schemas.ReplayReceipt.model_config["json_schema_extra"]["examples"][0],
    )


def create_app(
    *,
    mongo_db: AsyncDatabase | None = None,
    use_mongo: bool | None = None,
) -> FastAPI:
    initial_store: ReplayStore = (
        MongoReplayStore(mongo_db) if mongo_db is not None else InMemoryReplayStore.seeded()
    )

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        client = None
        if mongo_db is not None:
            await mongo_db_module.ensure_indexes(mongo_db)
        else:
            should_connect_mongo = use_mongo is True or (
                use_mongo is None and mongo_db_module.has_mongo_uri()
            )
            if should_connect_mongo:
                settings = mongo_db_module.load_mongo_settings()
                client = mongo_db_module.create_mongo_client(settings.uri)
                await mongo_db_module.ping_database(client)
                database = client[settings.database]
                await mongo_db_module.ensure_indexes(database)
                application.state.mongo_client = client
                application.state.mongo_db = database
                application.state.replay_store = MongoReplayStore(database)
        try:
            yield
        finally:
            if client is not None:
                await client.close()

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
    application.state.mongo_client = None
    application.state.mongo_db = mongo_db
    application.state.replay_store = initial_store

    application.middleware("http")(assign_request_id)
    application.get("/healthz", summary="Check API health")(health)
    application.get(
        "/v1/draft/examples", summary="Inspect draft Day 3 schema examples", tags=["Draft schemas"]
    )(draft_examples)

    @application.get(
        "/v1/deliveries/{delivery_id}/preview",
        response_model=schemas.ReplayPreviewResponse,
        summary="Preview replay eligibility for a delivery",
        tags=["Replay"],
    )
    async def preview_replay(delivery_id: str, request: Request) -> schemas.ReplayPreviewResponse:
        store: ReplayStore = request.app.state.replay_store
        return await store.preview(delivery_id)

    @application.post(
        "/v1/deliveries/{delivery_id}/replay",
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
        return await store.queue_replay(
            delivery_id=delivery_id,
            reason=payload.reason,
            expected_generation=payload.expected_generation,
            idempotency_key=idempotency_key or "",
            request_id=request.state.request_id,
        )

    return application


app = create_app()
