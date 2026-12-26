"""Fixture-only hosted sandbox runs with session isolation, caps, and expiry."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import secrets
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal, Protocol
from uuid import uuid4

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict
from pymongo.asynchronous.database import AsyncDatabase
from pymongo.write_concern import WriteConcern

if __package__:
    from .metrics import Metrics, sandbox_metrics
    from .incidents import Incident, group_incidents
else:
    from metrics import Metrics, sandbox_metrics
    from incidents import Incident, group_incidents

ScenarioId = Literal["timeout_blocked", "confirmed_rejection"]

DEFAULT_RUN_TTL_SECONDS = 1800
DEFAULT_MAX_PER_SESSION = 5
DEFAULT_MAX_GLOBAL = 100
SESSION_HEADER = "X-PB-Sandbox-Session"
SESSION_COOKIE = "__Host-pb-sandbox"


def cookie_mode(request: Request) -> bool:
    if request.headers.get("X-PB-Sandbox-Mode") != "cookie":
        return False
    # An explicit non-simple header is required even for reads. Never allow
    # the cross-origin header API to export a browser's HttpOnly token.
    origin = request.headers.get("origin")
    if (SESSION_HEADER in request.headers
            or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
            or (origin and origin != "https://" + request.headers.get("host", ""))):
        raise HTTPException(403)
    return True


def session_value(request: Request) -> str | None:
    if cookie_mode(request):
        return request.cookies.get(SESSION_COOKIE)
    return request.headers.get(SESSION_HEADER)

_FIXED_RECEIVERS: dict[str, dict[str, str]] = {
    "ep_orders_api": {"name": "Orders API", "url": "https://orders.sandbox.internal/payment"},
    "ep_team_chat": {"name": "Team chat", "url": "https://chat.sandbox.internal/payment"},
    "ep_crm_sync": {"name": "CRM sync", "url": "https://crm.sandbox.internal/payment"},
}


class SandboxCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario_id: ScenarioId


class SandboxRunResponse(BaseModel):
    run_id: str
    scenario_id: ScenarioId
    status: Literal["active"]
    reset_count: int
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    event: dict[str, Any]
    incidents: list[Incident]
    metrics: Metrics
    replay_id: str | None = None
    receipt_confirmed: bool = False


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _hash_session(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sandbox_limits() -> tuple[int, int, int]:
    ttl = int(os.getenv("PB_SANDBOX_TTL_SECONDS", str(DEFAULT_RUN_TTL_SECONDS)))
    per_session = int(os.getenv("PB_SANDBOX_MAX_PER_SESSION", str(DEFAULT_MAX_PER_SESSION)))
    global_cap = int(os.getenv("PB_SANDBOX_MAX_GLOBAL", str(DEFAULT_MAX_GLOBAL)))
    return max(1, ttl), max(1, per_session), max(1, global_cap)


def _build_scenario_event(scenario_id: ScenarioId, now: datetime) -> dict[str, Any]:
    if scenario_id == "timeout_blocked":
        return {
            "event_id": "evt_104",
            "external_event_id": "pay_conf_9042",
            "event_type": "payment.confirmed",
            "source_name": "Checkout API",
            "received_at": now.isoformat(),
            "deliveries": [
                {
                    "delivery_id": "del_104_orders",
                    "destination_id": _FIXED_RECEIVERS["ep_orders_api"]["name"],
                    "destination_name": "Orders API",
                    "status": "delivered",
                    "operation_key": "evt_104-orders",
                    "config_version": 1,
                    "generation": 1,
                    "attempts": [
                        {
                            "attempt_id": "att_104_orders_1",
                            "attempt_number": 1,
                            "outcome": "accepted",
                            "http_status": 204,
                            "latency_ms": 92,
                            "started_at": now.isoformat(),
                            "next_retry_at": None,
                            "evidence": "HTTP 204 accepted in 92 ms.",
                        }
                    ],
                },
                {
                    "delivery_id": "del_104_chat",
                    "destination_id": _FIXED_RECEIVERS["ep_team_chat"]["name"],
                    "destination_name": "Team chat",
                    "status": "delivered",
                    "operation_key": "evt_104-chat",
                    "config_version": 2,
                    "generation": 1,
                    "attempts": [
                        {
                            "attempt_id": "att_104_chat_1",
                            "attempt_number": 1,
                            "outcome": "accepted",
                            "http_status": 200,
                            "latency_ms": 141,
                            "started_at": now.isoformat(),
                            "next_retry_at": None,
                            "evidence": "HTTP 200 accepted in 141 ms.",
                        }
                    ],
                },
                {
                    "delivery_id": "del_104_crm",
                    "destination_id": _FIXED_RECEIVERS["ep_crm_sync"]["name"],
                    "destination_name": "CRM sync",
                    "status": "outcome_unknown",
                    "operation_key": "evt_104-crm",
                    "config_version": 3,
                    "generation": 2,
                    "attempts": [
                        {
                            "attempt_id": "att_104_crm_1",
                            "attempt_number": 1,
                            "outcome": "rate_limited",
                            "http_status": 429,
                            "latency_ms": 84,
                            "started_at": now.isoformat(),
                            "next_retry_at": (now + timedelta(seconds=30)).isoformat(),
                            "evidence": "HTTP 429 rate limited; Retry-After 30s honored.",
                        },
                        {
                            "attempt_id": "att_104_crm_2",
                            "attempt_number": 2,
                            "outcome": "timeout",
                            "http_status": None,
                            "latency_ms": 5000,
                            "started_at": (now + timedelta(seconds=35)).isoformat(),
                            "next_retry_at": None,
                            "evidence": "Timed out after 5000 ms; remote outcome unknown. Replay blocked.",
                        },
                    ],
                },
            ],
        }

    return {
        "event_id": "evt_103",
        "external_event_id": "cust_upd_4419",
        "event_type": "customer.updated",
        "source_name": "Accounts API",
        "received_at": now.isoformat(),
        "deliveries": [
            {
                "delivery_id": "del_103_crm",
                "destination_id": _FIXED_RECEIVERS["ep_crm_sync"]["name"],
                "destination_name": "CRM sync",
                "status": "rejected",
                "operation_key": "evt_103-crm",
                "config_version": 3,
                "generation": 1,
                "attempts": [
                    {
                        "attempt_id": "att_103_crm_1",
                        "attempt_number": 1,
                        "outcome": "rejected",
                        "http_status": 422,
                        "latency_ms": 118,
                        "started_at": now.isoformat(),
                        "next_retry_at": None,
                        "evidence": "HTTP 422 validation failed; CRM confirmed payload rejection.",
                    }
                ],
            }
        ],
    }


def _to_response(doc: dict[str, Any]) -> SandboxRunResponse:
    return SandboxRunResponse(
        run_id=doc["_id"],
        scenario_id=doc["scenario_id"],
        status="active",
        reset_count=int(doc["reset_count"]),
        created_at=_as_utc(doc["created_at"]),
        updated_at=_as_utc(doc["updated_at"]),
        expires_at=_as_utc(doc["expires_at"]),
        event=doc["event"],
        metrics=sandbox_metrics(doc["event"]),
        replay_id=doc.get("replay_id"),
        receipt_confirmed=doc.get("receipt_confirmed", False),
        incidents=group_incidents([
            {**d, "_id": d["delivery_id"], "endpoint_id": d["destination_id"],
             "event_id": doc["event"]["event_id"]}
            for d in doc["event"]["deliveries"]
        ]),
    )


class SandboxStore(Protocol):
    async def create_run(self, *, scenario_id: ScenarioId, session_hash: str) -> SandboxRunResponse: ...
    async def get_run(self, *, run_id: str, session_hash: str) -> SandboxRunResponse: ...
    async def reset_run(self, *, run_id: str, session_hash: str) -> SandboxRunResponse: ...
    async def cleanup_expired(self) -> int: ...


@dataclass
class InMemorySandboxStore:
    runs: dict[str, dict[str, Any]] = field(default_factory=dict)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def cleanup_expired(self) -> int:
        now = _utc_now()
        expired_ids = [
            rid for rid, doc in self.runs.items() if _as_utc(doc["expires_at"]) <= now
        ]
        for rid in expired_ids:
            self.runs.pop(rid, None)
        return len(expired_ids)

    async def create_run(self, *, scenario_id: ScenarioId, session_hash: str) -> SandboxRunResponse:
        async with self._lock:
            await self.cleanup_expired()
            ttl, per_session, global_cap = _sandbox_limits()

            if len(self.runs) >= global_cap:
                raise HTTPException(status_code=429, detail="Sandbox capacity reached. Try again later.")
            session_count = sum(
                1 for doc in self.runs.values() if hmac.compare_digest(doc["session_hash"], session_hash)
            )
            if session_count >= per_session:
                raise HTTPException(status_code=429, detail="Session sandbox run limit reached.")

            now = _utc_now()
            run_id = f"sbx_{uuid4().hex[:16]}"
            doc = {
                "_id": run_id,
                "session_hash": session_hash,
                "scenario_id": scenario_id,
                "reset_count": 0,
                "created_at": now,
                "updated_at": now,
                "expires_at": now + timedelta(seconds=ttl),
                "event": _build_scenario_event(scenario_id, now),
            }
            self.runs[run_id] = doc
            return _to_response(deepcopy(doc))

    async def get_run(self, *, run_id: str, session_hash: str) -> SandboxRunResponse:
        doc = self.runs.get(run_id)
        if not doc or not hmac.compare_digest(doc["session_hash"], session_hash):
            raise HTTPException(status_code=404, detail="Sandbox run not found.")
        if _as_utc(doc["expires_at"]) <= _utc_now():
            self.runs.pop(run_id, None)
            raise HTTPException(status_code=404, detail="Sandbox run not found.")
        return _to_response(deepcopy(doc))

    async def reset_run(self, *, run_id: str, session_hash: str) -> SandboxRunResponse:
        doc = self.runs.get(run_id)
        if not doc or not hmac.compare_digest(doc["session_hash"], session_hash):
            raise HTTPException(status_code=404, detail="Sandbox run not found.")
        now = _utc_now()
        if _as_utc(doc["expires_at"]) <= now:
            self.runs.pop(run_id, None)
            raise HTTPException(status_code=404, detail="Sandbox run not found.")

        doc["event"] = _build_scenario_event(doc["scenario_id"], now)
        doc["reset_count"] = int(doc["reset_count"]) + 1
        doc["updated_at"] = now
        return _to_response(deepcopy(doc))


class MongoSandboxStore:
    def __init__(self, db: AsyncDatabase) -> None:
        self._db = db

    async def cleanup_expired(self) -> int:
        now = _utc_now()
        result = await self._db["sandbox_runs"].delete_many({"expires_at": {"$lte": now}})
        return int(result.deleted_count)

    async def create_run(self, *, scenario_id: ScenarioId, session_hash: str) -> SandboxRunResponse:
        await self.cleanup_expired()
        ttl, per_session, global_cap = _sandbox_limits()

        async def _execute_create(session) -> SandboxRunResponse:
            now = _utc_now()
            # Touch a shared lock document inside the transaction so concurrent creations
            # serialize cleanly under MongoDB write-conflict detection without write skew.
            await self._db["sandbox_locks"].find_one_and_update(
                {"_id": "global"},
                {"$inc": {"seq": 1}, "$set": {"updated_at": now}},
                upsert=True,
                session=session,
            )

            global_count = await self._db["sandbox_runs"].count_documents(
                {"expires_at": {"$gt": now}},
                session=session,
            )
            if global_count >= global_cap:
                raise HTTPException(
                    status_code=429, detail="Sandbox capacity reached. Try again later."
                )

            session_count = await self._db["sandbox_runs"].count_documents(
                {"session_hash": session_hash, "expires_at": {"$gt": now}},
                session=session,
            )
            if session_count >= per_session:
                raise HTTPException(status_code=429, detail="Session sandbox run limit reached.")

            run_id = f"sbx_{uuid4().hex[:16]}"
            doc = {
                "_id": run_id,
                "session_hash": session_hash,
                "scenario_id": scenario_id,
                "reset_count": 0,
                "created_at": now,
                "updated_at": now,
                "expires_at": now + timedelta(seconds=ttl),
                "event": _build_scenario_event(scenario_id, now),
            }
            await self._db["sandbox_runs"].insert_one(doc, session=session)
            return _to_response(doc)

        async with self._db.client.start_session() as session:
            return await session.with_transaction(
                _execute_create,
                write_concern=WriteConcern("majority"),
            )

    async def get_run(self, *, run_id: str, session_hash: str) -> SandboxRunResponse:
        doc = await self._db["sandbox_runs"].find_one({"_id": run_id})
        if not doc or not hmac.compare_digest(doc["session_hash"], session_hash):
            raise HTTPException(status_code=404, detail="Sandbox run not found.")
        if _as_utc(doc["expires_at"]) <= _utc_now():
            await self._db["sandbox_runs"].delete_one({"_id": run_id})
            raise HTTPException(status_code=404, detail="Sandbox run not found.")
        return _to_response(doc)

    async def reset_run(self, *, run_id: str, session_hash: str) -> SandboxRunResponse:
        doc = await self._db["sandbox_runs"].find_one({"_id": run_id})
        if not doc or not hmac.compare_digest(doc["session_hash"], session_hash):
            raise HTTPException(status_code=404, detail="Sandbox run not found.")
        now = _utc_now()
        if _as_utc(doc["expires_at"]) <= now:
            await self._db["sandbox_runs"].delete_one({"_id": run_id})
            raise HTTPException(status_code=404, detail="Sandbox run not found.")

        fresh_event = _build_scenario_event(doc["scenario_id"], now)
        await self._db["sandbox_runs"].update_one(
            {"_id": run_id, "session_hash": session_hash},
            {
                "$set": {"event": fresh_event, "updated_at": now},
                "$inc": {"reset_count": 1},
            },
        )
        doc["event"] = fresh_event
        doc["reset_count"] = int(doc["reset_count"]) + 1
        doc["updated_at"] = now
        return _to_response(doc)


router = APIRouter(prefix="/sandbox", tags=["Sandbox"])


def _require_session_hash(token: str | None) -> str:
    cleaned = (token or "").strip()
    if len(cleaned) < 16:
        raise HTTPException(status_code=404, detail="Sandbox run not found.")
    return _hash_session(cleaned)


@router.post("/runs", response_model=SandboxRunResponse, status_code=201)
async def create_sandbox_run(
    payload: SandboxCreateRequest,
    request: Request,
    response: Response,
    session_token: str | None = Header(default=None, alias=SESSION_HEADER),
) -> SandboxRunResponse:
    cleaned = (session_value(request) or "").strip()
    if len(cleaned) < 16:
        cleaned = secrets.token_urlsafe(32)
    if cookie_mode(request):
        response.set_cookie(SESSION_COOKIE, cleaned, max_age=_sandbox_limits()[0],
                            path="/", secure=True, httponly=True, samesite="strict")
    else:
        response.headers[SESSION_HEADER] = cleaned
    store: SandboxStore = request.app.state.sandbox_store
    return await store.create_run(
        scenario_id=payload.scenario_id,
        session_hash=_hash_session(cleaned),
    )


@router.get("/runs/{run_id}", response_model=SandboxRunResponse)
async def get_sandbox_run(
    run_id: str,
    request: Request,
    session_token: str | None = Header(default=None, alias=SESSION_HEADER),
) -> SandboxRunResponse:
    session_hash = _require_session_hash(session_value(request))
    store: SandboxStore = request.app.state.sandbox_store
    return await store.get_run(run_id=run_id, session_hash=session_hash)


@router.post("/runs/{run_id}/reset", response_model=SandboxRunResponse)
async def reset_sandbox_run(
    run_id: str,
    request: Request,
    session_token: str | None = Header(default=None, alias=SESSION_HEADER),
) -> SandboxRunResponse:
    session_hash = _require_session_hash(session_value(request))
    store: SandboxStore = request.app.state.sandbox_store
    return await store.reset_run(run_id=run_id, session_hash=session_hash)
