from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeliveryAttempt(ContractModel):
    id: str
    attempted_at: AwareDatetime
    duration_ms: Annotated[int, Field(ge=0)]
    outcome: Literal["accepted", "rejected", "rate_limited", "timeout"]
    http_status: Annotated[int, Field(ge=100, le=599)] | None
    summary: str


class EventDelivery(ContractModel):
    id: str
    destination: str
    status: Literal["queued", "delivered", "rejected", "outcome_unknown"]
    attempts: list[DeliveryAttempt]


class EventDetail(ContractModel):
    id: str
    event_type: str
    source: str
    received_at: AwareDatetime
    deliveries: list[EventDelivery]


class ReplayPreview(ContractModel):
    delivery_id: str
    eligible: bool
    reason: str
    operation_key: str
    version: str


class ReplayRequest(ContractModel):
    preview_version: str
    reason: Annotated[str, Field(min_length=1, max_length=120)]


class ReplayReceipt(ContractModel):
    replay_id: str
    delivery_id: str
    status: Literal["queued"] = "queued"
