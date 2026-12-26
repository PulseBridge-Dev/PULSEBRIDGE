import asyncio
import json

from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from backend import telemetry
from backend.main import create_app


def test_timeout_cancels_work_and_correlates_safe_telemetry(monkeypatch):
    app = create_app(use_mongo=False)
    messages = []
    cancelled = []
    monkeypatch.setattr(telemetry._log, "log", lambda level, msg: messages.append(json.loads(msg)))

    @app.get("/v1/test/{item}")
    async def slow(item: str):
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    with TestClient(app) as client:
        app.state.api_timeout = .05
        exporter = InMemorySpanExporter()
        app.state.tracing.add_span_processor(SimpleSpanProcessor(exporter))
        trace_id = "1" * 32
        result = client.get("/v1/test/private-id?secret=private-query", headers={
            "Authorization": "Bearer private-token",
            "traceparent": f"00-{trace_id}-2222222222222222-01",
        })
        assert cancelled and result.status_code == 504
        assert result.json()["error"]["code"] == "REQUEST_TIMEOUT"
        assert result.headers["x-trace-id"] == trace_id
        entry = messages[-1]
        assert entry["route"] == "/v1/test/{item}" and entry["status"] == 504
        assert entry["trace_id"] == trace_id
        assert entry["request_id"] == result.headers["x-request-id"]
        span, = exporter.get_finished_spans()
        assert span.status.status_code.name == "ERROR"
        assert span.attributes["request.id"] == entry["request_id"]
        assert "private-" not in json.dumps(messages) + span.to_json()
        assert client.get("/healthz").is_success


def test_exporter_disabled_by_default(monkeypatch):
    for name in ("OTEL_EXPORTER_OTLP_ENDPOINT", "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(create_app(use_mongo=False)) as client:
        response = client.get("/healthz")
        assert int(response.headers["x-trace-id"], 16) > 0
