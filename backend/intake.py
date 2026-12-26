"""Signed intake for a configured source. Never parse or reserialize before verification."""

import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException, Request
from pymongo.errors import DuplicateKeyError, PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

if __package__:
    from .schemas import IntakeReceipt
else:
    from schemas import IntakeReceipt

LIMIT = 256 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,128}")



@dataclass(frozen=True)
class Source:
    org_id: str
    project_id: str
    source_id: str
    secret: bytes = field(repr=False)
    cipher: Fernet = field(repr=False)
    routes: tuple[str, ...] = ()


async def configured_sources(db, project: str) -> dict[str, Source]:
    source_id = os.getenv("PB_SOURCE_ID", "").strip()
    if not source_id:
        return {}
    if not IDENTIFIER.fullmatch(source_id):
        raise RuntimeError("Invalid PB_SOURCE_ID")
    record = await db.sources.find_one({"_id": source_id, "project_id": project, "status": "active"})
    if not record:
        return {}
    signing = os.getenv("PB_SIGNING_SECRET")
    encryption = os.getenv("PB_PAYLOAD_KEY")
    if not signing and not encryption:
        return {}
    if (
        not signing
        or len(signing.encode()) < 32
        or not encryption
        or signing == encryption
    ):
        raise RuntimeError(
            "Set independent PB_SIGNING_SECRET and PB_PAYLOAD_KEY values."
        )
    routes = record.get("endpoint_ids", [])
    if not isinstance(routes, list) or not all(isinstance(r, str) and IDENTIFIER.fullmatch(r) for r in routes):
        raise RuntimeError("Invalid source endpoint IDs")
    source = Source(
        record["org_id"], project, source_id, signing.encode(), Fernet(encryption.encode()), tuple(routes)
    )
    return {source.source_id: source}


class Receipt(IntakeReceipt):
    duplicate: bool
    request_id: str


def signed_body(event_id: str, secret: str, raw: bytes) -> dict[str, str]:
    stamp = str(int(time.time()))
    message = f"{stamp}.{event_id}.".encode() + raw
    return {
        "Content-Type": "application/json",
        "X-PB-Event-ID": event_id,
        "X-PB-Timestamp": stamp,
        "X-PB-Signature": hmac.digest(secret.encode(), message, "sha256").hex(),
    }


def verify(headers, body: bytes, secret: bytes) -> str:
    event_id = headers.get("X-PB-Event-ID", "")
    stamp = headers.get("X-PB-Timestamp", "")
    signature = headers.get("X-PB-Signature", "")
    if not (
        IDENTIFIER.fullmatch(event_id)
        and re.fullmatch(r"[0-9]{10}", stamp)
        and abs(int(time.time()) - int(stamp)) <= 300
        and re.fullmatch(r"[0-9a-f]{64}", signature)
    ):
        raise HTTPException(401)
    expected = hmac.digest(
        secret, f"{stamp}.{event_id}.".encode() + body, "sha256"
    ).hex()
    if not hmac.compare_digest(expected, signature):
        raise HTTPException(401)
    return event_id


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def reject_constant(_):
    raise ValueError("Non-finite JSON number")


async def receive(endpoint_id: str, request: Request) -> Receipt:
    source = request.app.state.sources.get(endpoint_id)
    if not source or any(
        len(request.headers.getlist(h)) != 1
        for h in ("X-PB-Event-ID", "X-PB-Timestamp", "X-PB-Signature")
    ):
        raise HTTPException(401)
    if (
        len(request.headers.getlist("content-type")) != 1
        or "content-encoding" in request.headers
        or request.headers.get("content-type", "").partition(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415)
    if len(request.headers.getlist("content-length")) > 1:
        raise HTTPException(400)
    length = request.headers.get("content-length")
    if length is not None:
        if not re.fullmatch(r"[0-9]{1,19}", length):
            raise HTTPException(400)
        if int(length) > LIMIT:
            raise HTTPException(413)
    buf = bytearray()
    async for chunk in request.stream():
        if len(buf) + len(chunk) > LIMIT:
            raise HTTPException(413)
        buf.extend(chunk)
    if length is not None and int(length) != len(buf):
        raise HTTPException(400)
    raw = bytes(buf)
    external = verify(request.headers, raw, source.secret)
    try:
        data = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=unique_fields,
            parse_constant=reject_constant,
        )
    except (ValueError, RecursionError):
        raise HTTPException(400) from None
    if not (
        isinstance(data, dict)
        and isinstance(data.get("event_type"), str)
        and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", data["event_type"])
    ):
        raise HTTPException(400)
    db = request.app.state.mongo_db
    if db is None:
        raise HTTPException(503)
    try:
        event, duplicate = await persist(db, source, external, data["event_type"], raw)
    except PyMongoError:
        raise HTTPException(503, headers={"Retry-After": "2"}) from None
    return Receipt(
        **event["receipt"], duplicate=duplicate, request_id=request.state.request_id
    )


async def persist(db, source: Source, external: str, event_type: str, raw: bytes, *,
                  transaction=None, expires_at: datetime | None = None):
    scope = {
        "org_id": source.org_id,
        "project_id": source.project_id,
        "source_id": source.source_id,
    }
    # Mongo's unique _id enforces the tenant/source/external-ID boundary even on races.
    key = json.dumps([*scope.values(), external], separators=(",", ":")).encode()
    event_id = "evt_" + hashlib.sha256(key).hexdigest()
    digest = hashlib.sha256(raw).hexdigest()
    query = {"_id": event_id, **scope, "external_event_id": external}

    def existing(doc):
        if doc["payload_hash"] != digest:
            raise HTTPException(409)
        return doc, True

    async def commit(session):
        prior = await db.events.find_one(query, session=session)
        if prior:
            return existing(prior)
        now = datetime.now(timezone.utc)
        deliveries, jobs, destinations = [], [], []
        if not 1 <= len(set(source.routes)) == len(source.routes) <= 3:
            raise HTTPException(503)
        active = await db.sources.find_one(
            {"_id": source.source_id, "project_id": source.project_id, "org_id": source.org_id,
             "status": "active", "endpoint_ids": list(source.routes)}, session=session,
        )
        if not active:
            raise HTTPException(503)
        # Read the whole route set from the same transaction snapshot. MongoDB
        # does not guarantee $in order, so validate in configured order below.
        targets = {
            row["_id"]: row async for row in db.endpoints.find(
                {"_id": {"$in": list(source.routes)}, "project_id": source.project_id,
                 "status": "active"},
                {"name": 1, "org_id": 1, "config_version": 1}, session=session,
            )
        }
        for route in source.routes:
            target = targets.get(route)
            # Day 6 endpoints are project-scoped. Honor explicit tenant ownership
            # when present and reject broken routes before committing any work.
            if (
                target is None
                or target.get("org_id", source.org_id) != source.org_id
                or not isinstance(target.get("name"), str)
                or not target["name"].strip()
            ):
                raise HTTPException(503)
            delivery_id = "del_" + uuid4().hex
            common = {
                **scope,
                "event_id": event_id,
                "endpoint_id": route,
                "operation_key": delivery_id,
                "generation": 1,
            }
            deliveries.append(
                {
                    "_id": delivery_id,
                    **common,
                    "destination_name": target["name"],
                    "config_version": target.get("config_version", 1),
                    "status": "queued",
                    "attempts": [],
                    "created_at": now,
                    "updated_at": now,
                }
            )
            jobs.append(
                {
                    "_id": "obx_" + delivery_id,
                    **scope,
                    "aggregate_id": delivery_id,
                    "event_type": "delivery.requested",
                    "status": "pending",
                    "due_at": now,
                    "payload": {**common, "delivery_id": delivery_id},
                    "created_at": now,
                    "published_at": None,
                }
            )
            destinations.append({"delivery_id": delivery_id, "name": target["name"]})
        receipt = {
            "event_id": event_id,
            "external_event_id": external,
            "accepted_at": now.isoformat(),
            "destinations": destinations,
        }
        event = {
            **query,
            "event_id": event_id,
            "event_type": event_type,
            "source_name": active.get("name") or source.source_id,
            "payload_hash": digest,
            "payload_encrypted": source.cipher.encrypt(raw),
            "receipt": receipt,
            "created_at": now,
        }
        if expires_at is not None:
            event["payload_expires_at"] = expires_at
            for row in (event, *deliveries, *jobs):
                row["expires_at"] = expires_at
        await db.events.insert_one(event, session=session)
        await db.deliveries.insert_many(deliveries, session=session)
        await db.outbox.insert_many(jobs, session=session)
        return event, False

    if transaction is not None:
        return await commit(transaction)
    async with db.client.start_session() as session:
        try:
            return await session.with_transaction(
                commit,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
            )
        except DuplicateKeyError:
            # Another sender may have won the unique event insert.
            winner = await db.events.with_options(
                read_concern=ReadConcern("majority")
            ).find_one(query)
            if winner is None:
                raise
            return existing(winner)
