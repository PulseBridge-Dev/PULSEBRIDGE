"""Request and delivery diagnostics. Never log raw URLs, bodies or exception messages."""
import asyncio
import json
import logging
import math
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from time import monotonic

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator
from starlette.requests import Request


_log = logging.getLogger("pulsebridge.events")
if not _log.handlers:
    _log.addHandler(logging.StreamHandler())
_log.setLevel(logging.INFO)
_log.propagate = False


def emit(event, *, level=logging.INFO, **fields):
    ctx = trace.get_current_span().get_span_context()
    if ctx.is_valid:
        fields.update(trace_id=format(ctx.trace_id, "032x"), span_id=format(ctx.span_id, "016x"))
    _log.log(level, json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(), "severity": logging.getLevelName(level),
        "event": event, **fields,
    }, separators=(",", ":")))


def provider(service):
    result = TracerProvider(resource=Resource.create({"service.name": service}), shutdown_on_exit=False)
    if os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT") or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        result.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(timeout=3)))
    return result


def deadline():
    seconds = float(os.getenv("PB_API_TIMEOUT_SECONDS", "10"))
    if not math.isfinite(seconds) or not 0 < seconds <= 120:
        raise ValueError("PB_API_TIMEOUT_SECONDS must be positive and at most 120")
    return seconds


class ApiDeadline:
    """Cancel the underlying ASGI task. Never send a second response after headers."""
    def __init__(self, app, error):
        self.app, self.error = app, error

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith(
            ("/v1/", "/sandbox/", "/api/", "/healthz", "/readyz")
        ):
            return await self.app(scope, receive, send)
        started = False

        async def track(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        timer = asyncio.timeout(scope["app"].state.api_timeout)
        try:
            async with timer:
                await self.app(scope, receive, track)
        except TimeoutError:
            if started or not timer.expired():
                raise
            response = self.error(Request(scope), 504, "REQUEST_TIMEOUT",
                                  "Request timed out. Check the outcome before retrying.")
            await response(scope, receive, send)


async def serve(request, call_next):
    start = monotonic()
    state = request.app.state
    # Extract trace context only. Do not propagate user-supplied baggage.
    parent = TraceContextTextMapPropagator().extract({"traceparent": request.headers.get("traceparent", "")})
    method = request.method if request.method in {"GET", "POST", "HEAD", "OPTIONS"} else "OTHER"
    status = 500
    with state.tracing.get_tracer("pulsebridge.api").start_as_current_span(
        method, context=parent, kind=trace.SpanKind.SERVER,
        record_exception=False, set_status_on_exception=False,
    ) as span:
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Trace-ID"] = format(span.get_span_context().trace_id, "032x")
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", None) or "unmatched"
            span.update_name(f"{method} {route}")
            span.set_attributes({"http.request.method": method, "http.route": route,
                                 "http.response.status_code": status, "request.id": request.state.request_id})
            if status >= 500:
                span.set_status(trace.StatusCode.ERROR)
            emit("http.request", level=logging.ERROR if status >= 500 else logging.INFO,
                 method=method, route=route, status=status, request_id=request.state.request_id,
                 duration_ms=round((monotonic() - start) * 1000, 2))


@contextmanager
def delivery(tracing):
    with tracing.get_tracer("pulsebridge.worker").start_as_current_span(
        "delivery.process", kind=trace.SpanKind.CONSUMER,
        record_exception=False, set_status_on_exception=False,
    ) as span:
        try:
            yield span
        except Exception as exc:
            span.set_status(trace.StatusCode.ERROR)
            emit("delivery.error", level=logging.ERROR, error_type=type(exc).__name__)
            raise
