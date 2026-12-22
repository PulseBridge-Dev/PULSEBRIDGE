"""Read-only evidence for one project or one isolated sandbox run."""
from datetime import datetime, timezone
from itertools import groupby
from typing import Literal

from pydantic import BaseModel

if __package__:
    from .schemas import AttemptOutcome
else:
    from schemas import AttemptOutcome


class Evidence(BaseModel):
    event_id: str
    delivery_id: str
    attempt_id: str
    attempt_number: int
    started_at: datetime
    outcome: AttemptOutcome
    http_status: int | None
    previous_http_status: int | None
    latency_ms: int | None
    status: Literal["pending", "outcome_unknown", "rejected"]


class Incident(BaseModel):
    destination_name: str
    window_start: datetime
    event_count: int
    attempts: list[Evidence]


def _category(attempt: dict) -> str:
    code = attempt.get("http_status")
    if code in (401, 403):
        return "access"
    if code == 429:
        return "throttled"
    if code:
        return f"{code // 100}xx"
    return attempt["outcome"]


def group_incidents(deliveries: list[dict]) -> list[Incident]:
    """Only current failures become cards. A success or different class ends a streak."""
    stream = []
    for delivery in deliveries:
        attempts = [a for a in delivery.get("attempts", []) if a["outcome"] != "replay_queued"]
        for i, attempt in enumerate(attempts):
            stamp = attempt["started_at"]
            if isinstance(stamp, str):
                stamp = datetime.fromisoformat(stamp)
            stamp = stamp.astimezone(timezone.utc) if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
            window = stamp.replace(minute=stamp.minute // 5 * 5, second=0, microsecond=0)
            key = (delivery["endpoint_id"], window, _category(attempt), delivery["status"])
            row = None
            if delivery["status"] in ("pending", "outcome_unknown", "rejected") and attempt["outcome"] != "accepted":
                row = Evidence(
                    event_id=delivery["event_id"], delivery_id=delivery["_id"],
                    attempt_id=attempt["attempt_id"], attempt_number=attempt["attempt_number"],
                    outcome=attempt["outcome"], started_at=stamp,
                    latency_ms=attempt.get("latency_ms"), http_status=attempt.get("http_status"),
                    previous_http_status=attempts[i - 1].get("http_status") if i else None,
                    status=delivery["status"],
                )
            order = (delivery["endpoint_id"], stamp, attempt["attempt_number"], attempt["attempt_id"])
            stream.append((order, key, delivery["destination_name"], row, i == len(attempts) - 1))

    stream.sort(key=lambda item: item[0], reverse=True)
    groups = []
    for (_, window, _, _), streak in groupby(stream, key=lambda item: item[1]):
        # A prior 429 followed by a timeout provides context, not a second open incident.
        records = [(name, row, latest) for _, _, name, row, latest in streak if row]
        active = {row.delivery_id for _, row, latest in records if latest}
        if not active:
            continue
        rows = [row for _, row, _ in records if row.delivery_id in active]
        groups.append(Incident(
            destination_name=records[0][0], window_start=window,
            event_count=len({a.event_id for a in rows}), attempts=rows,
        ))
    return sorted(groups, key=lambda g: g.attempts[0].started_at, reverse=True)
