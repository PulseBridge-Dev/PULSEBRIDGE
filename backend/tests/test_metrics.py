from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.tests.member_client import create_member_app as create_app
from backend.tests.test_day16_sandbox import _FakeSandboxDB
from backend.tests.test_intake_mongo import storage  # noqa: F401

PROJECT = "proj_integration"
PATH = "/v1/projects/proj_integration/metrics"


def add_event(db, n, when, statuses, project=PROJECT):
    eid = f"evt_{n}"
    db.events.insert_one(dict(_id=eid, project_id=project, event_id=eid, event_type="payment.confirmed",
                              source_id="src_checkout", external_event_id=f"checkout_{n}", created_at=when))
    for i, status in enumerate(statuses):
        attempts = []
        if status in ("delivered", "rejected", "outcome_unknown"):
            outcome = {"delivered": "accepted", "rejected": "rejected", "outcome_unknown": "timeout"}[status]
            attempts = [dict(attempt_number=1, attempt_id=f"att_{n}_{i}", outcome=outcome,
                             started_at=when, latency_ms=100 + i, trigger="initial", evidence="PRIVATE")]
        db.deliveries.insert_one(dict(
            _id=f"del_{n}_{i}", project_id=project, event_id=eid, endpoint_id=f"ep_{i}",
            destination_name=["Orders", "CRM", "Team chat"][i], operation_key="PRIVATE",
            status=status, config_version=1, generation=1, created_at=when, updated_at=when, attempts=attempts,
        ))


def test_metrics_window_and_linked_events(storage):
    db, _, _ = storage
    now = datetime.now(timezone.utc)
    add_event(db, 1, now, ["delivered", "rejected", "queued"])
    add_event(db, 2, now, ["delivered", "outcome_unknown", "pending"])
    add_event(db, 3, now - timedelta(hours=2), ["rejected", "replay_queued"])
    add_event(db, 4, now, ["delivered"], "other")
    db.deliveries.update_one({"_id": "del_1_0"}, {"$set": {"attempts.0.trigger": "retry"}})
    with TestClient(create_app()) as client:
        assert client.get("/v1/projects/other/metrics").status_code == 403
        assert client.get(PATH + "?window=bad").status_code == 422
        res = client.get(PATH + "?window=1h")
        assert res.status_code == 200 and res.headers["Cache-Control"] == "no-store"
        assert "PRIVATE" not in res.text
        data = res.json()
        assert data["events"] == 2 and data["total"] == 6
        assert data["counts"] == dict(delivered=2, queued=1, pending=1, replay_queued=0,
                                      rejected=1, outcome_unknown=1)
        assert data["retry_recoveries"] == 1 and data["p95_ms"] == 101
        assert sum(d["delivered"] for d in data["destinations"]) == 2
        assert client.get("/v1/metrics?window=24h").json()["total"] == 8
        query = {"status": "rejected", "since": data["since"], "until": data["refreshed_at"]}
        events = client.get("/v1/events", params=query).json()
        assert [e["event_id"] for e in events] == ["evt_1"]
        assert len(events[0]["deliveries"]) == 3
        incidents = client.get("/v1/incidents", params={"since": data["since"], "until": data["refreshed_at"]})
        assert {row["event_id"] for group in incidents.json() for row in group["attempts"]} == {"evt_1", "evt_2"}
        assert client.get("/v1/incidents", params={"since": data["since"]}).status_code == 400


def test_due_work_and_stale_heartbeat(storage):
    db, _, _ = storage
    now = datetime.now(timezone.utc)
    ago = lambda seconds: now - timedelta(seconds=seconds)
    with TestClient(create_app()) as client:
        empty = client.get(PATH).json()
        assert empty["total"] == 0 and empty["p95_ms"] is None
        assert empty["oldest_due_seconds"] is None and empty["worker"] == "unknown"
        job = dict(project_id=PROJECT, event_type="delivery.requested", status="pending", created_at=ago(600))
        for i, extra in enumerate([dict(due_at=ago(60)), dict(due_at=ago(-20)), dict(retries=1),
                                   dict(status="sending", lease_until=ago(35)), dict(status="completed"),
                                   dict(status="sending", lease_until=ago(-30)), dict(project_id="other"),
                                   dict(event_type="delivery.replay_requested", created_at=ago(85)),
                                   dict(event_type="unrelated")]):
            db.outbox.insert_one({**job, **extra, "aggregate_id": f"del_{i}"})
        for project, age in [(PROJECT, 180), ("other", 1)]:
            db.worker_heartbeats.insert_one(dict(project_id=project, worker_id=project, last_heartbeat_at=ago(age)))
        data = client.get(PATH).json()
        assert data["due_jobs"] == 3 and 85 <= data["oldest_due_seconds"] < 105
        assert data["worker"] == "stale"
        db.worker_heartbeats.update_one({"project_id": PROJECT}, {"$set": {"last_heartbeat_at": now}})
        assert client.get(PATH).json()["worker"] == "running"


def test_run_metrics_isolation_and_reset():
    with TestClient(create_app(mongo_db=_FakeSandboxDB())) as client:
        for scenario, total, accepted, latency in [("timeout_blocked", 3, 2, 5000), ("confirmed_rejection", 1, 0, 118)]:
            res = client.post("/sandbox/runs", json={"scenario_id": scenario})
            run = res.json()
            metrics = run["metrics"]
            assert metrics["events"] == 1 and metrics["total"] == total
            assert metrics["counts"]["delivered"] == accepted and metrics["p95_ms"] == latency
            assert metrics["worker"] is None and metrics["due_jobs"] is None
            path = "/sandbox/runs/" + run["run_id"]
            assert client.get(path).status_code == 404
            headers = {"X-PB-Sandbox-Session": res.headers["X-PB-Sandbox-Session"]}
            assert client.post(path + "/reset", headers=headers).json()["metrics"]["total"] == total
