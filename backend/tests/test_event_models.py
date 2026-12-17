import unittest
from pathlib import Path

from backend.event_models import EventDetail, ReplayPreview, ReplayReceipt, ReplayRequest


class EventContractTests(unittest.TestCase):
    def test_dashboard_fixture_matches_api_contract(self):
        fixture = (
            Path(__file__).resolve().parents[2]
            / "frontend"
            / "src"
            / "fixtures"
            / "day3-event.json"
        )
        event = EventDetail.model_validate_json(fixture.read_text(encoding="utf-8"))
        self.assertEqual(event.event_type, "payment.confirmed")
        orders, chat, crm = event.deliveries
        self.assertEqual((orders.status, chat.status, crm.status), (
            "delivered", "delivered", "outcome_unknown"
        ))
        self.assertEqual([attempt.http_status for attempt in crm.attempts], [429, None])
        self.assertEqual(crm.attempts[-1].outcome, "timeout")

    def test_replay_examples_target_a_single_delivery(self):
        preview = ReplayPreview(
            delivery_id="dlv_crm",
            eligible=True,
            reason="The receiver confirmed it rejected the earlier request.",
            operation_key="evt_demo_105-dlv_crm",
            version="v1",
        )
        request = ReplayRequest(preview_version=preview.version, reason="Receiver corrected")
        receipt = ReplayReceipt(replay_id="rpl_demo", delivery_id=preview.delivery_id)
        self.assertEqual(request.preview_version, preview.version)
        self.assertEqual(receipt.delivery_id, preview.delivery_id)
        self.assertEqual(receipt.status, "queued")
