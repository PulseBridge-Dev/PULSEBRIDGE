from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from backend.retry import plan_retry


NOW = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
LIMITED = {"idempotent": True}
TRANSIENT = {"idempotent": True, "retry_transient": True}


@pytest.mark.parametrize(("code", "target"), [
    (429, {}), (503, LIMITED), (408, LIMITED), (None, LIMITED),
    (429, {"retry_transient": True}), (200, TRANSIENT), (301, TRANSIENT),
    (401, TRANSIENT), (403, TRANSIENT), (422, TRANSIENT), (404, TRANSIENT),
])
def test_ineligible_results_have_no_deadline(code, target):
    assert plan_retry(target, code, 0, NOW).due is None


@pytest.mark.parametrize("header", [None, "bad", "-3", "0", "30", format_datetime(NOW)])
def test_rate_limit_uses_later_deadline_and_stops_after_two_retries(header):
    for count, seconds in enumerate((60, 120)):
        assert plan_retry(LIMITED, 429, count, NOW, header).due == NOW + timedelta(seconds=seconds)
    stop = plan_retry(LIMITED, 429, 2, NOW, header)
    assert stop.due is None and stop.reason == "exhausted"


@pytest.mark.parametrize("code", [408, 429, 500, 502, 503, 504, None])
def test_transient_opt_in_uses_bounded_jitter_and_four_retries(code, monkeypatch):
    monkeypatch.setattr("backend.retry.uniform", lambda low, high: high)
    for count, seconds in enumerate((5, 10, 20, 40)):
        assert plan_retry(TRANSIENT, code, count, NOW).due == NOW + timedelta(seconds=seconds)
    assert plan_retry(TRANSIENT, code, 4, NOW).reason == "exhausted"


def test_retry_after_seconds_and_http_date_are_minimum_deadlines():
    later = NOW + timedelta(seconds=201)
    for value in ("201", format_datetime(later, usegmt=True)):
        plan = plan_retry(TRANSIENT, 503, 0, NOW, value)
        assert plan.due == later and plan.reason == "receiver"
    # A BSON date truncates to milliseconds. Never round the deadline down.
    assert plan_retry(LIMITED, 429, 0, NOW.replace(microsecond=1), "61").due > NOW + timedelta(seconds=61)
    assert plan_retry(LIMITED, 429, 0, NOW, "9" * 5000).due is None
    assert plan_retry(LIMITED, 429, 0, NOW, "201", later).reason == "expired"
