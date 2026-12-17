from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from backend.main import app
from backend.schemas import (
    EventSummary,
    ReplayPreviewResponse,
    ReplayReceipt,
    ReplayRequest,
)

client = TestClient(app, raise_server_exceptions=False)


def test_event_summary_example_validates_three_destinations() -> None:
    example = EventSummary.model_config["json_schema_extra"]["examples"][0]
    event = EventSummary.model_validate(example)

    assert event.event_id == "evt_104"
    assert len(event.deliveries) == 3
    assert [d.destination_name for d in event.deliveries] == [
        "Orders API",
        "Team chat",
        "CRM sync",
    ]
    assert event.deliveries[2].status == "outcome_unknown"
    assert len(event.deliveries[2].attempts) == 2


def test_replay_schemas_validate_examples() -> None:
    preview = ReplayPreviewResponse.model_validate(
        ReplayPreviewResponse.model_config["json_schema_extra"]["examples"][0]
    )
    receipt = ReplayReceipt.model_validate(
        ReplayReceipt.model_config["json_schema_extra"]["examples"][0]
    )
    req = ReplayRequest.model_validate(
        ReplayRequest.model_config["json_schema_extra"]["examples"][0]
    )

    assert preview.eligible is False
    assert len(preview.blockers) == 1
    assert receipt.status == "replay_queued"
    assert req.expected_generation == 1


def test_replay_request_rejects_short_reason() -> None:
    with pytest.raises(ValidationError):
        ReplayRequest(reason="ok", expected_generation=1)


def test_draft_examples_endpoint_returns_valid_payload() -> None:
    response = client.get("/v1/draft/examples")

    assert response.status_code == 200
    body = response.json()
    assert body["event"]["event_id"] == "evt_104"
    assert len(body["event"]["deliveries"]) == 3
    assert body["replay_preview"]["eligible"] is False
    assert body["replay_receipt"]["status"] == "replay_queued"
