from fastapi.testclient import TestClient

from backend.tests.member_client import create_member_app as create_app


def test_evt_103_preview_and_queue_replay_succeeds() -> None:
    app = create_app(use_mongo=False)
    client = TestClient(app)

    preview_res = client.get("/v1/deliveries/del_103_crm/preview")
    assert preview_res.status_code == 200
    preview = preview_res.json()
    assert preview == {
        "delivery_id": "del_103_crm",
        "destination_name": "CRM sync",
        "eligible": True,
        "blockers": [],
        "operation_key": "evt_103-crm",
        "target_config_version": 3,
        "generation": 1,
    }

    replay_res = client.post(
        "/v1/deliveries/del_103_crm/replay",
        headers={"Idempotency-Key": "idem-evt103-001"},
        json={
            "reason": "Fixed CRM field mapping",
            "expected_generation": 1,
        },
    )
    assert replay_res.status_code == 202
    receipt = replay_res.json()
    assert receipt["replay_id"].startswith("rpl_")
    assert receipt["delivery_id"] == "del_103_crm"
    assert receipt["status"] == "replay_queued"
    assert receipt["operation_key"] == "evt_103-crm"
    assert receipt["reason"] == "Fixed CRM field mapping"

    after_preview = client.get("/v1/deliveries/del_103_crm/preview")
    assert after_preview.status_code == 200
    assert after_preview.json()["eligible"] is False
    assert after_preview.json()["generation"] == 2
    assert len(app.state.replay_store.audit_log) == 1


def test_duplicate_replay_with_same_idempotency_key_does_not_duplicate_job() -> None:
    app = create_app(use_mongo=False)
    client = TestClient(app)
    headers = {"Idempotency-Key": "idem-evt103-dup"}
    body = {"reason": "Fixed CRM field mapping", "expected_generation": 1}

    first = client.post("/v1/deliveries/del_103_crm/replay", headers=headers, json=body)
    second = client.post("/v1/deliveries/del_103_crm/replay", headers=headers, json=body)

    assert first.status_code == 202
    assert second.status_code == 202
    assert first.json() == second.json()
    assert len(app.state.replay_store.audit_log) == 1


def test_reused_idempotency_key_with_different_reason_returns_conflict() -> None:
    app = create_app(use_mongo=False)
    client = TestClient(app)
    headers = {"Idempotency-Key": "idem-evt103-conflict"}

    first = client.post(
        "/v1/deliveries/del_103_crm/replay",
        headers=headers,
        json={"reason": "Fixed CRM field mapping", "expected_generation": 1},
    )
    assert first.status_code == 202

    second = client.post(
        "/v1/deliveries/del_103_crm/replay",
        headers=headers,
        json={"reason": "Different reason", "expected_generation": 1},
    )
    assert second.status_code == 409
    assert len(app.state.replay_store.audit_log) == 1


def test_replay_requires_valid_reason_and_idempotency_key() -> None:
    app = create_app(use_mongo=False)
    client = TestClient(app)

    missing_key = client.post(
        "/v1/deliveries/del_103_crm/replay",
        json={"reason": "Fixed CRM field mapping", "expected_generation": 1},
    )
    assert missing_key.status_code == 400

    blank_reason = client.post(
        "/v1/deliveries/del_103_crm/replay",
        headers={"Idempotency-Key": "idem-evt103-blank"},
        json={"reason": "   ", "expected_generation": 1},
    )
    assert blank_reason.status_code == 422
    assert len(app.state.replay_store.audit_log) == 0


def test_evt_104_unknown_outcome_remains_blocked() -> None:
    app = create_app(use_mongo=False)
    client = TestClient(app)

    preview_res = client.get("/v1/deliveries/del_104_crm/preview")
    assert preview_res.status_code == 200
    preview = preview_res.json()
    assert preview["eligible"] is False
    assert len(preview["blockers"]) == 1
    assert "timed out" in preview["blockers"][0].lower()

    replay_res = client.post(
        "/v1/deliveries/del_104_crm/replay",
        headers={"Idempotency-Key": "idem-evt104-blocked"},
        json={"reason": "Attempt unsafe replay", "expected_generation": 2},
    )
    assert replay_res.status_code == 409
    assert len(app.state.replay_store.audit_log) == 0


def test_already_delivered_route_cannot_be_replayed() -> None:
    app = create_app(use_mongo=False)
    client = TestClient(app)

    preview_res = client.get("/v1/deliveries/del_104_orders/preview")
    assert preview_res.status_code == 200
    assert preview_res.json()["eligible"] is False

    replay_res = client.post(
        "/v1/deliveries/del_104_orders/replay",
        headers={"Idempotency-Key": "idem-evt104-orders"},
        json={"reason": "Should not replay delivered route", "expected_generation": 1},
    )
    assert replay_res.status_code == 409
    assert len(app.state.replay_store.audit_log) == 0
