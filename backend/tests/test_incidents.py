from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.tests.member_client import create_member_app as create_app
from backend.tests.test_day16_sandbox import _FakeSandboxDB
from backend.tests.test_intake_mongo import storage  # noqa: F401


START = datetime(2026, 12, 22, 10, tzinfo=timezone.utc)


def failure(n, seconds, status="rejected", endpoint="crm"):
    when = START + timedelta(seconds=seconds)
    return {
        "_id": f"del_{n}", "project_id": "proj_integration", "event_id": f"evt_{n}",
        "endpoint_id": endpoint, "destination_name": "CRM", "updated_at": when,
        "status": status, "operation_key": "PRIVATE", "payload": "PRIVATE",
        "attempts": [{
            "attempt_id": f"att_{n}", "attempt_number": 1, "started_at": when,
            "outcome": "accepted" if status == "delivered" else "rejected",
            "http_status": 200 if status == "delivered" else 422,
            "latency_ms": 103, "evidence": "PRIVATE", "response_headers": "PRIVATE",
        }],
    }


def test_consecutive_groups_and_distinct_counts():
    from backend.incidents import group_incidents

    first = failure(1, 1)
    first["attempts"].append(dict(first["attempts"][0], attempt_id="att_1b", attempt_number=2))
    groups = group_incidents([failure(6, 300), first, failure(3, 12, "delivered"),
                              failure(2, 8), failure(4, 13), failure(5, 14, endpoint="chat")])
    assert [(g.event_count, len(g.attempts)) for g in groups] == [(1, 1), (1, 1), (1, 1), (2, 3)]
    assert groups[-1].attempts[0].attempt_id == "att_2"
    assert "PRIVATE" not in str(groups)


def test_separate_categories_and_skip_inactive():
    from backend.incidents import group_incidents

    unknown = failure(2, 15, "outcome_unknown")
    unknown["attempts"][0].update(outcome="timeout", http_status=None)
    groups = group_incidents([failure(1, 10), unknown, failure(3, 20, "replay_queued"),
                              failure(4, 23, "queued"), dict(failure(5, 27), attempts=[])])
    assert [g.attempts[0].outcome for g in groups] == ["timeout", "rejected"]


def test_sandbox_incident_matches_real_timeline_and_session():
    with TestClient(create_app(mongo_db=_FakeSandboxDB())) as client:
        for scenario, expected, code in [("timeout_blocked", "att_104_crm_2", None),
                                         ("confirmed_rejection", "att_103_crm_1", 422)]:
            res = client.post("/sandbox/runs", json={"scenario_id": scenario})
            run = res.json()
            group, = run["incidents"]
            row, = group["attempts"]
            assert row["attempt_id"] == expected and row["http_status"] == code
            assert row["event_id"] == run["event"]["event_id"]
            assert "operation_key" not in str(group) and "evidence" not in str(group)
            if code is None:
                assert row["previous_http_status"] == 429 and row["latency_ms"] == 5000
            path = "/sandbox/runs/" + run["run_id"]
            assert client.get(path).status_code == 404
            headers = {"X-PB-Sandbox-Session": res.headers["X-PB-Sandbox-Session"]}
            assert client.get(path, headers=headers).json()["incidents"] == [group]
            assert client.post(path + "/reset", headers=headers).json()["incidents"][0]["attempts"][0]["attempt_id"] == expected


def test_project_incidents_are_scoped_and_redacted(storage):
    db, _, _ = storage
    with TestClient(create_app()) as client:
        path = "/v1/projects/proj_integration/incidents"
        assert client.get(path).json() == []
        assert client.get("/v1/projects/other/incidents").status_code == 403
        db.deliveries.insert_many([failure(1, 5), failure(2, 6), dict(failure(3, 7), project_id="other"),
                                   failure(4, 8), failure(5, 9, "delivered")])
        for n in [1, 2, 3, 4, 5]:
            db.events.insert_one({"_id": f"evt_{n}", "event_id": f"evt_{n}",
                                  "project_id": "other" if n == 4 else "proj_integration"})
        response = client.get(path)
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
        assert "PRIVATE" not in response.text
        group, = response.json()
        assert group["event_count"] == 2
        assert [a["event_id"] for a in group["attempts"]] == ["evt_2", "evt_1"]
        assert client.get("/v1/incidents").json() == [group]


def test_historical_failure_cannot_speak_for_a_different_open_incident():
    from backend.incidents import group_incidents

    changed = failure(1, 8)
    changed["status"] = "outcome_unknown"
    changed["attempts"].append(dict(changed["attempts"][0], attempt_id="att_timeout",
                                    attempt_number=2, outcome="timeout", http_status=None,
                                    started_at=START + timedelta(seconds=11)))
    groups = group_incidents([failure(2, 4), changed])
    assert [[a.attempt_id for a in g.attempts] for g in groups] == [["att_timeout"], ["att_2"]]
