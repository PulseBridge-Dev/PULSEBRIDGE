"""Compute a durable, per-job retry deadline without holding a worker lease."""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from random import uniform


@dataclass(frozen=True)
class RetryPlan:
    due: datetime | None = None
    reason: str | None = None


def receiver_deadline(value: str | None, now: datetime) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        digits = value.lstrip("0") or "0"
        if len(digits) > 12:
            raise OverflowError
        return now + timedelta(seconds=int(digits))
    try:
        date = parsedate_to_datetime(value)
    except (ValueError, TypeError, IndexError):
        return None
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)
    return date.astimezone(timezone.utc)


def plan_retry(target, code, retries, now, retry_after=None, expires_at=None) -> RetryPlan:
    """Count automatic retries in this generation, excluding the initial send."""
    transient = code is None or code == 408 or 500 <= code < 600
    if code != 429 and not transient:
        return RetryPlan()
    extended = target.get("retry_transient") is True
    if target.get("idempotent") is not True or (transient and not extended):
        return RetryPlan(reason="disabled")
    if retries >= (4 if extended else 2):
        return RetryPlan(reason="exhausted")

    # Existing sources opted into 429-only retries at fixed intervals.
    delay = uniform(0, min(300, 5 * 2**retries)) if extended else (60, 120)[retries]
    due = now + timedelta(seconds=delay)
    reason = "backoff"
    try:
        minimum = receiver_deadline(retry_after, now)
        if minimum and minimum > due:
            due, reason = minimum, "receiver"
        # BSON truncates sub-millisecond precision. Round up, never early.
        due += timedelta(microseconds=(-due.microsecond) % 1000)
    except OverflowError:
        return RetryPlan(reason="out_of_range")
    if expires_at is not None and due >= expires_at:
        return RetryPlan(reason="expired")
    return RetryPlan(due, reason)
