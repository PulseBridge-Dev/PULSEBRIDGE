from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol
from uuid import uuid4

from pymongo import ReturnDocument
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.write_concern import WriteConcern
from starlette.exceptions import HTTPException

if __package__:
    from . import schemas
    from .recovery_policy import evaluate_recovery_policy
else:
    import schemas
    from recovery_policy import evaluate_recovery_policy


@dataclass
class DeliveryState:
    delivery_id: str
    destination_name: str
    status: schemas.DeliveryStatus
    operation_key: str
    config_version: int
    generation: int


class ReplayStore(Protocol):
    async def preview(self, delivery_id: str) -> schemas.ReplayPreviewResponse: ...

    async def queue_replay(
        self,
        *,
        delivery_id: str,
        reason: str,
        expected_generation: int,
        idempotency_key: str,
        request_id: str,
    ) -> schemas.ReplayReceipt: ...


def _build_preview(
    *,
    delivery_id: str,
    destination_name: str,
    status: str,
    operation_key: str,
    config_version: int,
    generation: int,
    last_outcome: str | None = None,
) -> schemas.ReplayPreviewResponse:
    decision = evaluate_recovery_policy(
        status,
        last_outcome=last_outcome,
        operation_key=operation_key,
    )
    return schemas.ReplayPreviewResponse(
        delivery_id=delivery_id,
        destination_name=destination_name,
        eligible=decision.eligible,
        blockers=decision.blockers,
        operation_key=operation_key,
        target_config_version=config_version,
        generation=generation,
    )


def _validate_replay_inputs(reason: str, idempotency_key: str | None) -> tuple[str, str]:
    key = (idempotency_key or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Idempotency-Key header is required.")

    cleaned_reason = reason.strip()
    if len(cleaned_reason) < 3:
        raise HTTPException(
            status_code=422, detail="Recovery reason must be at least 3 characters."
        )
    return key, cleaned_reason


@dataclass
class InMemoryReplayStore:
    deliveries: dict[str, DeliveryState]
    idempotency: dict[tuple[str, str], tuple[str, int, schemas.ReplayReceipt]] = field(
        default_factory=dict
    )
    audit_log: list[dict[str, str]] = field(default_factory=list)

    @classmethod
    def seeded(cls) -> InMemoryReplayStore:
        return cls(
            deliveries={
                "del_104_orders": DeliveryState(
                    delivery_id="del_104_orders",
                    destination_name="Orders API",
                    status="delivered",
                    operation_key="evt_104-orders",
                    config_version=1,
                    generation=1,
                ),
                "del_104_chat": DeliveryState(
                    delivery_id="del_104_chat",
                    destination_name="Team chat",
                    status="delivered",
                    operation_key="evt_104-chat",
                    config_version=2,
                    generation=1,
                ),
                "del_104_crm": DeliveryState(
                    delivery_id="del_104_crm",
                    destination_name="CRM sync",
                    status="outcome_unknown",
                    operation_key="evt_104-crm",
                    config_version=3,
                    generation=2,
                ),
                "del_103_crm": DeliveryState(
                    delivery_id="del_103_crm",
                    destination_name="CRM sync",
                    status="rejected",
                    operation_key="evt_103-crm",
                    config_version=3,
                    generation=1,
                ),
                "del_102_orders": DeliveryState(
                    delivery_id="del_102_orders",
                    destination_name="Orders API",
                    status="delivered",
                    operation_key="evt_102-orders",
                    config_version=1,
                    generation=1,
                ),
            }
        )

    async def preview(self, delivery_id: str) -> schemas.ReplayPreviewResponse:
        delivery = self.deliveries.get(delivery_id)
        if delivery is None:
            raise HTTPException(status_code=404, detail="Delivery not found.")
        # The in-memory demo's unknown outcome is the CRM timeout fixture.
        return _build_preview(
            last_outcome="timeout",
            delivery_id=delivery.delivery_id,
            destination_name=delivery.destination_name,
            status=delivery.status,
            operation_key=delivery.operation_key,
            config_version=delivery.config_version,
            generation=delivery.generation,
        )

    async def queue_replay(
        self,
        *,
        delivery_id: str,
        reason: str,
        expected_generation: int,
        idempotency_key: str,
        request_id: str,
    ) -> schemas.ReplayReceipt:
        delivery = self.deliveries.get(delivery_id)
        if delivery is None:
            raise HTTPException(status_code=404, detail="Delivery not found.")

        key, cleaned_reason = _validate_replay_inputs(reason, idempotency_key)
        dedup_key = (delivery_id, key)
        if dedup_key in self.idempotency:
            prev_reason, prev_gen, prev_receipt = self.idempotency[dedup_key]
            if prev_reason == cleaned_reason and prev_gen == expected_generation:
                return prev_receipt
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key was already used with different replay parameters.",
            )

        if delivery.status != "rejected":
            raise HTTPException(status_code=409, detail="Delivery is not eligible for replay.")

        if delivery.generation != expected_generation:
            raise HTTPException(
                status_code=409, detail="Delivery state changed; refresh replay preview."
            )

        queued_at = datetime.now(timezone.utc)
        replay_id = f"rpl_{uuid4().hex[:12]}"
        delivery.status = "replay_queued"
        delivery.generation += 1

        receipt = schemas.ReplayReceipt(
            replay_id=replay_id,
            delivery_id=delivery.delivery_id,
            status="replay_queued",
            operation_key=delivery.operation_key,
            reason=cleaned_reason,
            queued_at=queued_at,
        )
        self.idempotency[dedup_key] = (cleaned_reason, expected_generation, receipt)
        self.audit_log.append(
            {
                "replay_id": replay_id,
                "delivery_id": delivery.delivery_id,
                "operation_key": delivery.operation_key,
                "reason": cleaned_reason,
                "queued_at": queued_at.isoformat(),
                "request_id": request_id,
            }
        )
        return receipt


class MongoReplayStore:
    def __init__(self, db: AsyncDatabase, project: str | None = None) -> None:
        self._scope = {"project_id": project} if project else {}
        self._db = db

    async def preview(self, delivery_id: str) -> schemas.ReplayPreviewResponse:
        doc = await self._db["deliveries"].find_one({"_id": delivery_id, **self._scope})
        if doc is None:
            raise HTTPException(status_code=404, detail="Delivery not found.")
        attempts = doc.get("attempts", [])
        return _build_preview(
            last_outcome=attempts[-1].get("outcome") if attempts else None,
            delivery_id=doc["_id"],
            destination_name=doc["destination_name"],
            status=doc["status"],
            operation_key=doc["operation_key"],
            config_version=int(doc["config_version"]),
            generation=int(doc["generation"]),
        )

    async def queue_replay(
        self,
        *,
        delivery_id: str,
        reason: str,
        expected_generation: int,
        idempotency_key: str,
        request_id: str,
        transaction=None,
    ) -> schemas.ReplayReceipt:
        key, cleaned_reason = _validate_replay_inputs(reason, idempotency_key)

        async def _execute_replay(session) -> schemas.ReplayReceipt:
            existing_delivery = await self._db["deliveries"].find_one(
                {"_id": delivery_id, **self._scope},
                session=session,
            )
            if existing_delivery is None:
                raise HTTPException(status_code=404, detail="Delivery not found.")

            existing_idem = await self._db["replay_idempotency"].find_one(
                {"delivery_id": delivery_id, "idempotency_key": key, **self._scope},
                session=session,
            )
            if existing_idem is not None:
                if (
                    existing_idem["reason"] == cleaned_reason
                    and int(existing_idem["expected_generation"]) == expected_generation
                ):
                    return schemas.ReplayReceipt.model_validate(existing_idem["receipt"])
                raise HTTPException(
                    status_code=409,
                    detail="Idempotency-Key was already used with different replay parameters.",
                )

            attempts = existing_delivery.get("attempts", [])
            decision = evaluate_recovery_policy(
                existing_delivery["status"],
                last_outcome=attempts[-1].get("outcome") if attempts else None,
                operation_key=existing_delivery.get("operation_key"),
            )
            if not decision.eligible:
                raise HTTPException(
                    status_code=409,
                    detail=decision.blockers[0] if decision.blockers else "Delivery is not eligible for replay.",
                )
            if int(existing_delivery["generation"]) != expected_generation:
                raise HTTPException(
                    status_code=409, detail="Delivery state changed; refresh replay preview."
                )

            queued_at = datetime.now(timezone.utc)
            replay_id = f"rpl_{uuid4().hex[:12]}"
            updated = await self._db["deliveries"].find_one_and_update(
                {
                    "_id": delivery_id,
                    **self._scope,
                    "status": "rejected",
                    "generation": expected_generation,
                },
                {
                    "$set": {"status": "replay_queued", "updated_at": queued_at},
                    "$inc": {"generation": 1},
                },
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if updated is None:
                raise HTTPException(
                    status_code=409, detail="Delivery state changed; refresh replay preview."
                )

            receipt = schemas.ReplayReceipt(
                replay_id=replay_id,
                delivery_id=delivery_id,
                status="replay_queued",
                operation_key=updated["operation_key"],
                reason=cleaned_reason,
                queued_at=queued_at,
            )

            expiry = {"expires_at": updated["expires_at"]} if "expires_at" in updated else {}
            await self._db["outbox"].insert_one(
                {
                    **expiry,
                    "_id": f"obx_{replay_id}",
                    "project_id": updated["project_id"],
                    "aggregate_id": delivery_id,
                    "event_type": "delivery.replay_requested",
                    "payload": {
                        "replay_id": replay_id,
                        "delivery_id": delivery_id,
                        "event_id": updated["event_id"],
                        "endpoint_id": updated["endpoint_id"],
                        "operation_key": updated["operation_key"],
                        "generation": updated["generation"],
                        "reason": cleaned_reason,
                    },
                    "status": "pending",
                    "created_at": queued_at,
                    "published_at": None,
                },
                session=session,
            )

            await self._db["replay_audits"].insert_one(
                {
                    **expiry,
                    "_id": replay_id,
                    "replay_id": replay_id,
                    "delivery_id": delivery_id,
                    "operation_key": updated["operation_key"],
                    "reason": cleaned_reason,
                    "queued_at": queued_at.isoformat(),
                    "request_id": request_id,
                },
                session=session,
            )

            await self._db["replay_idempotency"].insert_one(
                {
                    **expiry,
                    "_id": f"{delivery_id}:{key}",
                    "project_id": updated["project_id"],
                    "delivery_id": delivery_id,
                    "idempotency_key": key,
                    "reason": cleaned_reason,
                    "expected_generation": expected_generation,
                    "receipt": receipt.model_dump(mode="json"),
                    "created_at": queued_at,
                },
                session=session,
            )

            return receipt

        if transaction is not None:
            return await _execute_replay(transaction)
        async with self._db.client.start_session() as session:
            return await session.with_transaction(
                _execute_replay,
                write_concern=WriteConcern("majority"),
            )
