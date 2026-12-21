from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

DeliveryStatus = Literal[
    "queued",
    "pending",
    "delivered",
    "rejected",
    "outcome_unknown",
    "replay_queued",
]

AttemptOutcome = Literal[
    "accepted",
    "rate_limited",
    "rejected",
    "timeout",
    "network_error",
    "interrupted",
]


class AttemptSummary(BaseModel):
    attempt_id: str = Field(..., examples=["att_104_crm_2"])
    attempt_number: int = Field(..., ge=1, examples=[2])
    trigger: Literal["initial", "retry", "replay"] | None = None
    finished_at: datetime | None = None
    outcome: AttemptOutcome = Field(..., examples=["timeout"])
    http_status: int | None = Field(default=None, ge=100, le=599, examples=[None])
    latency_ms: int | None = Field(default=None, ge=0, examples=[5000])
    started_at: datetime = Field(..., examples=["2026-12-16T10:00:36Z"])
    retry_reason: Literal["receiver", "backoff", "exhausted", "expired", "disabled", "out_of_range"] | None = None
    next_retry_at: datetime | None = Field(default=None, examples=[None])
    evidence: str = Field(..., examples=["Timed out after 5000 ms; remote outcome unknown."])


class DeliverySummary(BaseModel):
    delivery_id: str = Field(..., examples=["del_104_crm"])
    destination_id: str = Field(..., examples=["dst_crm_sync"])
    destination_name: str = Field(..., examples=["CRM sync"])
    status: DeliveryStatus = Field(..., examples=["outcome_unknown"])
    operation_key: str = Field(..., examples=["evt_104-crm"])
    config_version: int = Field(..., ge=1, examples=[3])
    generation: int = Field(..., ge=1, examples=[2])
    attempts: list[AttemptSummary] = Field(default_factory=list)


class Destination(BaseModel):
    delivery_id: str
    name: str
    status: Literal["queued"] = "queued"


class IntakeReceipt(BaseModel):
    event_id: str
    external_event_id: str
    status: Literal["accepted"] = "accepted"
    accepted_at: datetime
    destinations: list[Destination]


class EventSummary(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "event_id": "evt_104",
                    "external_event_id": "pay_conf_9042",
                    "event_type": "payment.confirmed",
                    "source_name": "Checkout API",
                    "received_at": "2026-12-16T10:00:00Z",
                    "deliveries": [
                        {
                            "delivery_id": "del_104_orders",
                            "destination_id": "dst_orders_api",
                            "destination_name": "Orders API",
                            "status": "delivered",
                            "operation_key": "evt_104-orders",
                            "config_version": 1,
                            "generation": 1,
                            "attempts": [
                                {
                                    "attempt_id": "att_104_orders_1",
                                    "attempt_number": 1,
                                    "outcome": "accepted",
                                    "http_status": 204,
                                    "latency_ms": 92,
                                    "started_at": "2026-12-16T10:00:01Z",
                                    "next_retry_at": None,
                                    "evidence": "HTTP 204 accepted in 92 ms.",
                                }
                            ],
                        },
                        {
                            "delivery_id": "del_104_chat",
                            "destination_id": "dst_team_chat",
                            "destination_name": "Team chat",
                            "status": "delivered",
                            "operation_key": "evt_104-chat",
                            "config_version": 2,
                            "generation": 1,
                            "attempts": [
                                {
                                    "attempt_id": "att_104_chat_1",
                                    "attempt_number": 1,
                                    "outcome": "accepted",
                                    "http_status": 200,
                                    "latency_ms": 141,
                                    "started_at": "2026-12-16T10:00:01Z",
                                    "next_retry_at": None,
                                    "evidence": "HTTP 200 accepted in 141 ms.",
                                }
                            ],
                        },
                        {
                            "delivery_id": "del_104_crm",
                            "destination_id": "dst_crm_sync",
                            "destination_name": "CRM sync",
                            "status": "outcome_unknown",
                            "operation_key": "evt_104-crm",
                            "config_version": 3,
                            "generation": 2,
                            "attempts": [
                                {
                                    "attempt_id": "att_104_crm_1",
                                    "attempt_number": 1,
                                    "outcome": "rate_limited",
                                    "http_status": 429,
                                    "latency_ms": 84,
                                    "started_at": "2026-12-16T10:00:01Z",
                                    "next_retry_at": "2026-12-16T10:00:31Z",
                                    "evidence": "HTTP 429 rate limited; Retry-After 30s honored.",
                                },
                                {
                                    "attempt_id": "att_104_crm_2",
                                    "attempt_number": 2,
                                    "outcome": "timeout",
                                    "http_status": None,
                                    "latency_ms": 5000,
                                    "started_at": "2026-12-16T10:00:36Z",
                                    "next_retry_at": None,
                                    "evidence": "Timed out after 5000 ms; remote outcome unknown.",
                                },
                            ],
                        },
                    ],
                }
            ]
        }
    )

    event_id: str
    external_event_id: str
    event_type: str
    source_name: str
    received_at: datetime
    receipt: IntakeReceipt | None = None
    deliveries: list[DeliverySummary]


class ReplayPreviewResponse(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "delivery_id": "del_104_crm",
                    "destination_name": "CRM sync",
                    "eligible": False,
                    "blockers": ["Previous attempt timed out; verify receiver receipt before replaying."],
                    "operation_key": "evt_104-crm",
                    "target_config_version": 3,
                    "generation": 2,
                }
            ]
        }
    )

    delivery_id: str
    destination_name: str
    eligible: bool
    blockers: list[str]
    operation_key: str
    target_config_version: int = Field(..., ge=1)
    generation: int = Field(..., ge=1)


class ReplayRequest(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "reason": "Fixed CRM field mapping after 422 validation failure",
                    "expected_generation": 1,
                }
            ]
        }
    )

    reason: str = Field(..., min_length=3, max_length=200)
    expected_generation: int = Field(..., ge=1)


class ReplayReceipt(BaseModel):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "replay_id": "rpl_103_crm",
                    "delivery_id": "del_103_crm",
                    "status": "replay_queued",
                    "operation_key": "evt_103-crm",
                    "reason": "Fixed CRM field mapping after 422 validation failure",
                    "queued_at": "2026-12-16T10:02:00Z",
                }
            ]
        }
    )

    replay_id: str
    delivery_id: str
    status: Literal["replay_queued"] = "replay_queued"
    operation_key: str
    reason: str
    queued_at: datetime


class DraftExamplesResponse(BaseModel):
    event: EventSummary
    replay_preview: ReplayPreviewResponse
    replay_receipt: ReplayReceipt
