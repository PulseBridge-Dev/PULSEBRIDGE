"""Explicit recovery decision policy for delivery inspection and manual replay."""

from dataclasses import dataclass


@dataclass(frozen=True)
class RecoveryDecision:
    eligible: bool
    policy_code: str
    blockers: list[str]
    recommended_action: str


def evaluate_recovery_policy(
    status: str,
    *,
    last_outcome: str | None = None,
    operation_key: str | None = None,
) -> RecoveryDecision:
    """Evaluate whether a delivery may be manually replayed."""
    key_hint = f" ({operation_key})" if operation_key else ""

    if status == "rejected":
        return RecoveryDecision(
            eligible=True,
            policy_code="eligible_confirmed_rejection",
            blockers=[],
            recommended_action="Confirm the receiver mapping is repaired, enter a reason, and queue replay.",
        )

    if status == "outcome_unknown":
        explanation = {
            "timeout": "The previous attempt timed out.",
            "interrupted": "The worker lease expired before a result was recorded.",
            "network_error": "The destination returned an uncertain server or network result.",
        }.get(last_outcome, "The remote outcome is unknown.")
        return RecoveryDecision(
            eligible=False,
            policy_code="hold_on_unknown",
            blockers=[
                f"{explanation} Verify the receiver receipt{key_hint} before replaying."
            ],
            recommended_action=(
                f"Check the destination ledger for operation key{key_hint} before taking manual action."
            ),
        )

    if status == "delivered":
        return RecoveryDecision(
            eligible=False,
            policy_code="already_delivered",
            blockers=["Delivery was already accepted by the destination."],
            recommended_action="No replay needed; the destination already accepted this event.",
        )

    if status == "replay_queued":
        return RecoveryDecision(
            eligible=False,
            policy_code="replay_already_queued",
            blockers=["A replay is already queued for this delivery."],
            recommended_action="Wait for the queued replay attempt to complete.",
        )

    if status in ("queued", "pending"):
        return RecoveryDecision(
            eligible=False,
            policy_code="delivery_in_flight",
            blockers=["Delivery is already queued or pending automatic processing."],
            recommended_action="Wait for the active delivery or scheduled retry to complete.",
        )

    return RecoveryDecision(
        eligible=False,
        policy_code="not_replayable",
        blockers=["Delivery is not in a replayable state."],
        recommended_action="Inspect the attempt history before taking action.",
    )
