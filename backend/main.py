import re
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from schemas import (
    DraftExamplesResponse,
    EventSummary,
    ReplayPreviewResponse,
    ReplayReceipt,
)

_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

_HTTP_ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    422: "validation_error",
    429: "rate_limited",
}


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class ErrorResponse(BaseModel):
    code: str
    message: str
    request_id: str


def _resolve_request_id(request: Request) -> str:
    candidate = request.headers.get("x-request-id", "").strip()
    if candidate and _REQUEST_ID_PATTERN.match(candidate):
        return candidate
    return f"req_{uuid4().hex}"


def _get_request_id(request: Request) -> str:
    request_id = getattr(request.state, "request_id", None)
    if isinstance(request_id, str) and request_id:
        return request_id
    request_id = _resolve_request_id(request)
    request.state.request_id = request_id
    return request_id


def _error_json_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    payload = ErrorResponse(code=code, message=message, request_id=request_id)
    response_headers = dict(headers) if headers else {}
    response_headers["X-Request-ID"] = request_id
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(),
        headers=response_headers,
    )


app = FastAPI(title="PulseBridge", version="0.1.0")


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    request_id = _resolve_request_id(request)
    request.state.request_id = request_id
    try:
        response = await call_next(request)
    except Exception:
        return _error_json_response(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="internal_error",
            message="An unexpected error occurred.",
            request_id=request_id,
        )
    response.headers["X-Request-ID"] = request_id
    return response


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    request_id = _get_request_id(request)
    code = _HTTP_ERROR_CODES.get(exc.status_code, "http_error")
    if exc.status_code >= 500:
        message = "An unexpected error occurred."
    elif isinstance(exc.detail, str) and exc.detail.strip():
        message = exc.detail
    else:
        message = "Request failed."
    headers = dict(exc.headers) if exc.headers else None
    return _error_json_response(
        status_code=exc.status_code,
        code=code,
        message=message,
        request_id=request_id,
        headers=headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, _exc: RequestValidationError) -> JSONResponse:
    request_id = _get_request_id(request)
    return _error_json_response(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        code="validation_error",
        message="Request validation failed.",
        request_id=request_id,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, _exc: Exception) -> JSONResponse:
    request_id = _get_request_id(request)
    return _error_json_response(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        code="internal_error",
        message="An unexpected error occurred.",
        request_id=request_id,
    )


@app.get("/healthz", summary="Check API health")
def health() -> HealthResponse:
    return HealthResponse()


@app.get("/v1/draft/examples", summary="Inspect draft Day 3 schema examples", tags=["Draft schemas"])
def draft_examples() -> DraftExamplesResponse:
    return DraftExamplesResponse(
        event=EventSummary.model_validate(EventSummary.model_config["json_schema_extra"]["examples"][0]),
        replay_preview=ReplayPreviewResponse.model_validate(
            ReplayPreviewResponse.model_config["json_schema_extra"]["examples"][0]
        ),
        replay_receipt=ReplayReceipt.model_validate(
            ReplayReceipt.model_config["json_schema_extra"]["examples"][0]
        ),
    )
