import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http import HTTPStatus
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

if __package__:
    from . import schemas
else:  # uvicorn main:app --app-dir backend
    import schemas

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


@dataclass
class _DeliveryState:
    delivery_id: str
    destination_name: str
    status: schemas.DeliveryStatus
    operation_key: str
    config_version: int
    generation: int


@dataclass
class _ReplayStore:
    deliveries: dict[str, _DeliveryState]
    idempotency: dict[tuple[str, str], tuple[str, int, schemas.ReplayReceipt]] = field(
        default_factory=dict
    )
    audit_log: list[dict[str, str]] = field(default_factory=list)


def _seed_replay_store() -> _ReplayStore:
    return _ReplayStore(
        deliveries={
            "del_104_orders": _DeliveryState(
                delivery_id="del_104_orders",
                destination_name="Orders API",
                status="delivered",
                operation_key="evt_104-orders",
                config_version=1,
                generation=1,
            ),
            "del_104_chat": _DeliveryState(
                delivery_id="del_104_chat",
                destination_name="Team chat",
                status="delivered",
                operation_key="evt_104-chat",
                config_version=2,
                generation=1,
            ),
            "del_104_crm": _DeliveryState(
                delivery_id="del_104_crm",
                destination_name="CRM sync",
                status="outcome_unknown",
                operation_key="evt_104-crm",
                config_version=3,
                generation=2,
            ),
            "del_103_crm": _DeliveryState(
                delivery_id="del_103_crm",
                destination_name="CRM sync",
                status="rejected",
                operation_key="evt_103-crm",
                config_version=3,
                generation=1,
            ),
            "del_102_orders": _DeliveryState(
                delivery_id="del_102_orders",
                destination_name="Orders API",
                status="delivered",
                operation_key="evt_102-orders",
                config_version=1,
                generation=1,
            ),
        }
    )


def _preview_for_delivery(delivery: _DeliveryState) -> schemas.ReplayPreviewResponse:
    if delivery.status == "rejected":
        eligible = True
        blockers: list[str] = []
    elif delivery.status == "outcome_unknown":
        eligible = False
        blockers = ["Previous attempt timed out; verify receiver receipt before replaying."]
    elif delivery.status == "replay_queued":
        eligible = False
        blockers = ["A replay is already queued for this delivery."]
    elif delivery.status == "delivered":
        eligible = False
        blockers = ["Delivery was already accepted by the destination."]
    else:
        eligible = False
        blockers = ["Delivery is not in a replayable state."]

    return schemas.ReplayPreviewResponse(
        delivery_id=delivery.delivery_id,
        destination_name=delivery.destination_name,
        eligible=eligible,
        blockers=blockers,
        operation_key=delivery.operation_key,
        target_config_version=delivery.config_version,
        generation=delivery.generation,
    )


def create_app() -> FastAPI:
    store = _seed_replay_store()

    application = FastAPI(
        title="PulseBridge",
        version="0.1.0",
        exception_handlers={
            HTTPException: handle_http_error,
            RequestValidationError: handle_validation_error,
            Exception: handle_unexpected_error,
        },
    )
    application.state.replay_store = store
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
    def preview_replay(delivery_id: str) -> schemas.ReplayPreviewResponse:
        delivery = store.deliveries.get(delivery_id)
        if delivery is None:
            raise HTTPException(status_code=404, detail="Delivery not found.")
        return _preview_for_delivery(delivery)

    @application.post(
        "/v1/deliveries/{delivery_id}/replay",
        response_model=schemas.ReplayReceipt,
        status_code=202,
        summary="Queue an audited replay for an eligible delivery",
        tags=["Replay"],
    )
    def queue_replay(
        delivery_id: str,
        payload: schemas.ReplayRequest,
        request: Request,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> schemas.ReplayReceipt:
        delivery = store.deliveries.get(delivery_id)
        if delivery is None:
            raise HTTPException(status_code=404, detail="Delivery not found.")

        key = (idempotency_key or "").strip()
        if not key:
            raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")

        reason = payload.reason.strip()
        if len(reason) < 3:
            raise HTTPException(
                status_code=422, detail="Recovery reason must be at least 3 characters."
            )

        dedup_key = (delivery_id, key)
        if dedup_key in store.idempotency:
            prev_reason, prev_gen, prev_receipt = store.idempotency[dedup_key]
            if prev_reason == reason and prev_gen == payload.expected_generation:
                return prev_receipt
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key was already used with different replay parameters.",
            )

        if delivery.status != "rejected":
            raise HTTPException(
                status_code=409,
                detail="Delivery is not eligible for replay.",
            )

        if delivery.generation != payload.expected_generation:
            raise HTTPException(
                status_code=409,
                detail="Delivery state changed; refresh replay preview.",
            )

        queued_at = datetime.now(timezone.utc)
        replay_id = f"rpl_{uuid4().hex[:12]}"
        delivery.status = "replay_queued"
        delivery.generation += 1

        receipt = schemas.ReplayReceipt(
            replay_id=replay_id,
            delivery_id=delivery.delivery_id,
            status="replay_queued",
            operation_key=delivery.operation_key,
            reason=reason,
            queued_at=queued_at,
        )
        store.idempotency[dedup_key] = (reason, payload.expected_generation, receipt)
        store.audit_log.append(
            {
                "replay_id": replay_id,
                "delivery_id": delivery.delivery_id,
                "operation_key": delivery.operation_key,
                "reason": reason,
                "queued_at": queued_at.isoformat(),
                "request_id": request.state.request_id,
            }
        )
        return receipt

    return application


app = create_app()
