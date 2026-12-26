"""Signed synthetic events and in-process receivers for the public sandbox."""
import asyncio
import base64
import hmac
import json
import logging
from datetime import timedelta
from time import monotonic
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException
from pymongo.write_concern import WriteConcern

from . import intake, sandbox, schemas, worker, workspace, telemetry
from .replay_store import MongoReplayStore

PROJECT = "proj_sandbox"
CRM = "ep_crm_sync"
CONTROL = {"_id": "sandbox"}
RECEIVERS = sandbox._FIXED_RECEIVERS
MAX_RESETS = 3
logger = logging.getLogger("pulsebridge.sandbox")


class WorkerSandbox:
    def __init__(self, database, secret: bytes):
        self.tracing = None
        self.db = database
        key = base64.urlsafe_b64encode(hmac.digest(secret, b"payload", "sha256"))
        self.source = intake.Source(
            "org_sandbox", PROJECT, "src_checkout",
            hmac.digest(secret, b"signing", "sha256").hex().encode(),
            Fernet(key), tuple(RECEIVERS),
        )
        self.wake = asyncio.Event()
        self.last_tick = monotonic()

    async def prepare(self):
        scope = {"project_id": PROJECT, "org_id": self.source.org_id, "status": "active"}
        await self.db.sandbox_locks.update_one(
            CONTROL, {"$setOnInsert": {"paused": False}}, upsert=True,
        )
        await self.db.sources.update_one(
            {"_id": self.source.source_id},
            {"$set": {**scope, "name": "Checkout API", "endpoint_ids": list(RECEIVERS)}}, upsert=True,
        )
        for key, receiver in RECEIVERS.items():
            await self.db.endpoints.update_one(
                {"_id": key},
                {"$set": {**scope, "name": receiver["name"], "config_version": 1,
                          "destination_encrypted": self.source.cipher.encrypt(receiver["url"].encode()),
                          "idempotent": False}}, upsert=True,
            )

    async def paused(self):
        control = await self.db.sandbox_locks.find_one(CONTROL)
        return not control or control["paused"]

    async def _write(self, callback):
        async def guarded(session):
            # Serialize admission and pause on the same row, including concurrent requests.
            result = await self.db.sandbox_locks.update_one(
                {**CONTROL, "paused": False}, {"$inc": {"revision": 1}}, session=session,
            )
            if not result.matched_count:
                raise HTTPException(503, headers={"Retry-After": "10"})
            return await callback(session)

        async with self.db.client.start_session() as session:
            result = await session.with_transaction(guarded, write_concern=WriteConcern("majority"))
        self.wake.set()
        return result

    async def _submit(self, run, session):
        external = f'{run["_id"]}_{run["reset_count"]}'
        kind = "payment.confirmed" if run["scenario_id"] == "timeout_blocked" else "customer.updated"
        raw = json.dumps({"type": kind, "scenario_id": run["scenario_id"]}).encode()
        headers = intake.signed_body(external, self.source.secret.decode(), raw)
        verified = intake.verify(headers, raw, self.source.secret)
        event, _ = await intake.persist(
            self.db, self.source, verified, kind, raw, transaction=session, expires_at=run["expires_at"],
        )
        run.update(event_id=event["_id"], updated_at=worker.utc_now(), replay_id=None, receipt_confirmed=False)

    async def create_run(self, *, scenario_id, session_hash):
        ttl, per_session, capacity = sandbox._sandbox_limits()
        run_id = "run_" + uuid4().hex

        async def create(session):
            now = worker.utc_now()
            active = {"expires_at": {"$gt": now}}
            for scope, limit in ((active, capacity), ({**active, "session_hash": session_hash}, per_session)):
                if await self.db.sandbox_runs.count_documents(scope, session=session) >= limit:
                    raise HTTPException(429)
            run = dict(_id=run_id, scenario_id=scenario_id, session_hash=session_hash,
                       reset_count=0, created_at=now, expires_at=now + timedelta(seconds=ttl))
            await self._submit(run, session)
            await self.db.sandbox_runs.insert_one(run, session=session)

        await self._write(create)
        return await self.get_run(run_id=run_id, session_hash=session_hash)

    async def _find(self, run_id, session_hash, session=None):
        run = await self.db.sandbox_runs.find_one(
            {"_id": run_id, "session_hash": session_hash, "expires_at": {"$gt": worker.utc_now()}},
            session=session,
        )
        if not run:
            raise HTTPException(404)
        return run

    async def get_run(self, *, run_id, session_hash):
        run = await self._find(run_id, session_hash)
        rows = await workspace.read_events(self.db, PROJECT, 1, event_id=run["event_id"])
        if not rows:
            raise HTTPException(404)
        event = schemas.EventSummary.model_validate(rows[0]).model_dump(mode="json")
        return sandbox._to_response({**run, "event": event})

    async def reset_run(self, *, run_id, session_hash):
        async def reset(session):
            run = await self._find(run_id, session_hash, session)
            if run["reset_count"] >= MAX_RESETS:
                raise HTTPException(429)
            run.pop("reconciled_request_id", None)
            run["reset_count"] += 1
            await self._submit(run, session)
            await self.db.sandbox_runs.replace_one({"_id": run_id}, run, session=session)

        await self._write(reset)
        return await self.get_run(run_id=run_id, session_hash=session_hash)

    async def recover(self, run_id, session_hash, action, request_id):
        async def apply(session):
            run = await self._find(run_id, session_hash, session)
            delivery = await self.db.deliveries.find_one(
                {"project_id": PROJECT, "event_id": run["event_id"], "endpoint_id": CRM}, session=session,
            )
            if not delivery or not delivery["attempts"]:
                raise HTTPException(409)
            if action == "replay":
                if run.get("replay_id"):
                    return
                if (run["scenario_id"] != "confirmed_rejection" or
                        delivery["attempts"][-1]["http_status"] != 422):
                    raise HTTPException(409)
                receipt = await MongoReplayStore(self.db, PROJECT).queue_replay(
                    delivery_id=delivery["_id"], reason="Corrected synthetic CRM mapping after HTTP 422",
                    expected_generation=1, idempotency_key=run["event_id"], request_id=request_id,
                    transaction=session,
                )
                changes = {"replay_id": receipt.replay_id}
            else:
                if delivery["status"] != "outcome_unknown":
                    raise HTTPException(409)
                if run.get("receipt_confirmed"):
                    return
                proof = await self.db.sandbox_receipts.find_one(
                    {"_id": delivery["operation_key"], "event_id": run["event_id"], "endpoint_id": CRM},
                    session=session,
                )
                if not proof:
                    raise HTTPException(409)
                changes = {"receipt_confirmed": True, "reconciled_request_id": request_id}
            changes["updated_at"] = worker.utc_now()
            await self.db.sandbox_runs.update_one({"_id": run_id}, {"$set": changes}, session=session)

        await self._write(apply)
        return await self.get_run(run_id=run_id, session_hash=session_hash)

    async def receive(self, url, raw, operation, event_id, _hosts, attempt_id):
        # Do not resolve or connect to an address, even if configuration changes.
        endpoint = next((key for key, item in RECEIVERS.items() if item["url"] == url), None)
        delivery = await self.db.deliveries.find_one({
            "_id": operation, "event_id": event_id, "project_id": PROJECT, "endpoint_id": endpoint,
            "expires_at": {"$gt": worker.utc_now()},
        })
        if not endpoint or not delivery:
            raise ValueError("Unknown or expired receiver")
        scenario = json.loads(raw)["scenario_id"]
        if endpoint == CRM and scenario == "confirmed_rejection" and delivery["generation"] == 1:
            return 422
        await self.db.sandbox_receipts.update_one(
            {"_id": operation},
            {"$setOnInsert": {"event_id": event_id, "endpoint_id": endpoint, "attempt_id": attempt_id,
                              "received_at": worker.utc_now(), "expires_at": delivery["expires_at"]}},
            upsert=True,
        )
        if endpoint == CRM and scenario == "timeout_blocked":
            return None  # The receiver committed, but the response was lost.
        return 204 if endpoint == "ep_orders_api" else 200

    async def work(self):
        heartbeat = 0
        while True:
            self.wake.clear()
            try:
                paused = await self.paused()
                if monotonic() >= heartbeat:
                    await worker.record_heartbeat(self.db, "wrk_sandbox", PROJECT,
                                                  status="paused" if paused else "running")
                    heartbeat = monotonic() + 15
                busy = not paused and await worker.process(
                    self.db, PROJECT, self.source.cipher, set(), transport=self.receive, tracing=self.tracing,
                )
                self.last_tick = monotonic()
                if busy:
                    continue
            except Exception as exc:
                telemetry.emit("sandbox.worker_error", level=logging.ERROR, error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(self.wake.wait(), 3)
            except TimeoutError:
                pass
