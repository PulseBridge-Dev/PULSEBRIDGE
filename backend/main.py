import logging
from http import HTTPStatus
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from starlette.exceptions import HTTPException

REQUEST_ID_HEADER = "X-Request-ID"
logger = logging.getLogger("pulsebridge.api")


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


def health() -> HealthResponse:
    return HealthResponse()


async def assign_request_id(request: Request, call_next):
    request.state.request_id = str(uuid4())
    response = await call_next(request)
    response.headers[REQUEST_ID_HEADER] = request.state.request_id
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
    response.headers[REQUEST_ID_HEADER] = request_id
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


def create_app() -> FastAPI:
    application = FastAPI(
        title="PulseBridge",
        version="0.1.0",
        exception_handlers={
            HTTPException: handle_http_error,
            RequestValidationError: handle_validation_error,
            Exception: handle_unexpected_error,
        },
    )
    application.middleware("http")(assign_request_id)
    application.get("/healthz", summary="Check API health")(health)
    return application


app = create_app()
