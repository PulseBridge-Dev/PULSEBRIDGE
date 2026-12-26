"""Opt-in delivery worker for the configured local project."""
import asyncio
import http.client
import logging
from inspect import iscoroutinefunction
import os
import socket
import ssl
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet, InvalidToken
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError
from pymongo.write_concern import WriteConcern

from . import db, workspace, telemetry
from .provision import Target, managed_id
from .retry import RetryPlan, plan_retry

LEASE_SECONDS = 90
REQUEST_TIMEOUT = 25
logger = logging.getLogger("pulsebridge.worker")


def utc_now():
    return datetime.now(timezone.utc)


async def record_heartbeat(
    database,
    worker_id: str,
    project_id: str | None = None,
    *,
    status: str = "running",
    now: datetime | None = None,
) -> bool:
    """Persist a single durable heartbeat document per worker without failing delivery loops."""
    timestamp = now or utc_now()
    doc: dict[str, object] = {
        "worker_id": worker_id,
        "last_heartbeat_at": timestamp,
        "status": status,
        "updated_at": timestamp,
    }
    if project_id is not None:
        doc["project_id"] = project_id
    try:
        await database.worker_heartbeats.update_one(
            {"_id": worker_id},
            {
                "$set": doc,
                "$setOnInsert": {"_id": worker_id, "created_at": timestamp},
            },
            upsert=True,
        )
        return True
    except (PyMongoError, OSError) as exc:
        telemetry.emit("worker.heartbeat_failed", level=logging.WARNING, error_type=type(exc).__name__)
        return False


def post_delivery(conn, path, raw, operation, event_id, attempt_id):
    """Issue one POST without retrying a lost response."""
    try:
        conn.request("POST", path, body=raw, headers={
            "Content-Type": "application/json",
            "Idempotency-Key": operation,
            "X-PB-Event-ID": event_id,
            "X-PB-Attempt-ID": attempt_id,
        })
        with conn.getresponse() as response:
            return response.status, response.getheader("Retry-After")
    except (OSError, http.client.HTTPException):
        return None


def send(url, raw, operation, event_id, hosts, attempt_id):
    """Pin the connection to a checked public IP. Keep the hostname for TLS."""
    parsed = urlsplit(Target(name="receiver", url=url).url)
    host = parsed.hostname
    if host not in hosts:
        raise ValueError("Unapproved destination")
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for _, _, _, _, address in addresses:
        ip = ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback:
            raise ValueError("Unapproved address")
    conn = http.client.HTTPSConnection(host, timeout=8)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    try:
        with socket.create_connection((addresses[0][4][0], 443), timeout=8) as sock:
            conn.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            return post_delivery(conn, path, raw, operation, event_id, attempt_id)
    finally:
        conn.close()


async def process(database, project, cipher, hosts, transport=send, *, tracing=None):
    now = utc_now()
    token = uuid4().hex
    # Persist the public correlation ID atomically with the private lease token.
    # An expired send must keep its identity, even if recovery itself is interrupted.
    recovering = {"$eq": ["$status", "sending"]}
    attempt_id = "att_" + uuid4().hex
    job = await database.outbox.find_one_and_update(
        db.due_jobs_filter(project, now),
        [{"$set": {
            "status": "sending", "lease": token, "lease_until": now + timedelta(seconds=LEASE_SECONDS),
            "attempt_id": {"$cond": [recovering, {"$ifNull": ["$attempt_id", attempt_id]}, attempt_id]},
            "started_at": {"$cond": [recovering, {"$ifNull": ["$started_at", now]}, now]},
            "interrupted": recovering,
        }}],
        sort=[("created_at", 1), ("_id", 1)], return_document=ReturnDocument.AFTER,
    )
    if not job:
        return False
    with telemetry.delivery(tracing or telemetry.trace.get_tracer_provider()) as span:
        span.set_attribute("delivery.attempt_id", job["attempt_id"])
        return await _process_claim(database, project, cipher, hosts, transport, job, token)


async def _process_claim(database, project, cipher, hosts, transport, job, token):
    owner = {"_id": job["_id"], "project_id": project, "lease": token, "status": "sending"}
    release = {"lease": "", "lease_until": ""}
    delivery = await database.deliveries.find_one({"_id": job["aggregate_id"], "project_id": project})
    replay = job["event_type"] == "delivery.replay_requested"
    trigger = "retry" if job.get("retries") else "replay" if replay else "initial"
    expected = {"initial": "queued", "retry": "pending", "replay": "replay_queued"}[trigger]
    generation = job.get("payload", {}).get("generation")
    if not delivery or delivery["status"] != expected or (
        generation is not None and delivery["generation"] != generation
    ):
        await database.outbox.update_one(owner, {"$set": {"status": "blocked"}, "$unset": release})
        return True
    scope = {"project_id": project, "org_id": delivery["org_id"]}
    attempt = 1 + max((a.get("attempt_number", 0) for a in delivery.get("attempts", [])), default=0)
    status, outcome, code = "outcome_unknown", "timeout", None
    evidence = "No confirmed response. Verify the operation key before retrying."
    plan = RetryPlan()
    retry_after = None
    sent = False
    expires_at = None
    latency_ms = None
    started_at = job["started_at"]
    if job["interrupted"]:
        outcome = "interrupted"
        evidence = "Lease expired without a confirmed result. Verify the receiver receipt."
    else:
        target = await database.endpoints.find_one({
            **scope, "_id": delivery["endpoint_id"], "status": "active",
            "config_version": delivery["config_version"],
        }, {"destination_encrypted": 1, "idempotent": 1, "retry_transient": 1})
        event = await database.events.find_one(
            {**scope, "_id": delivery["event_id"]}, {"payload_encrypted": 1, "payload_expires_at": 1},
        )
        try:
            if not target or not event or "destination_encrypted" not in target or "payload_encrypted" not in event:
                raise ValueError("Route unavailable")
            expires_at = workspace.utc(event.get("payload_expires_at"))
            if expires_at and expires_at <= utc_now():
                plan = RetryPlan(reason="expired")
                raise ValueError("Payload expired")
            if trigger == "retry" and target.get("idempotent") is not True:
                plan = RetryPlan(reason="disabled")
                raise ValueError("Retry no longer permitted")
            url = cipher.decrypt(target["destination_encrypted"]).decode()
            raw = cipher.decrypt(event["payload_encrypted"])
            started_at = utc_now()
            # Do not begin a new send if a slow lookup consumed the lease.
            if started_at + timedelta(seconds=REQUEST_TIMEOUT) >= workspace.utc(job["lease_until"]):
                raise ValueError("Insufficient lease time")
            started = monotonic()
            try:
                sent = True
                args = (url, raw, delivery["operation_key"], event["_id"], hosts, job["attempt_id"])
                call = transport(*args) if iscoroutinefunction(transport) else asyncio.to_thread(transport, *args)
                result = await asyncio.wait_for(call, timeout=REQUEST_TIMEOUT)
                code, retry_after = result if isinstance(result, tuple) else (result, None)
            finally:
                latency_ms = round((monotonic() - started) * 1000)
        except asyncio.TimeoutError:
            pass
        except (ValueError, OSError, InvalidToken):
            status, outcome, evidence = "rejected", "network_error", "Connection or route check failed before sending."
        if code is not None:
            evidence = f"HTTP {code}"
            if 200 <= code < 300:
                status, outcome = "delivered", "accepted"
            elif code == 429:
                status, outcome = "rejected", "rate_limited"
            elif 300 <= code < 500 and code != 408:
                status, outcome = "rejected", "rejected"
            else:
                outcome = "network_error"
                evidence += " with an uncertain outcome. Check the receiver."
    finished = utc_now()
    # A failed preflight, a blocked destination or a lost lease must never
    # schedule a new send. An HTTP timeout needs explicit deduplication support.
    if sent and (code is not None or outcome == "timeout"):
        plan = plan_retry(target, code, job.get("retries", 0), finished, retry_after, expires_at)
        if plan.due:
            status = "pending"
    retry = plan.due
    record = {
        "attempt_id": job["attempt_id"], "attempt_number": attempt, "trigger": trigger,
        "outcome": outcome, "http_status": code, "started_at": started_at,
        "finished_at": None if job["interrupted"] else finished, "latency_ms": latency_ms,
        "next_retry_at": retry, "retry_reason": plan.reason, "evidence": evidence,
    }

    async def finish(session):
        changes = {"status": "pending" if retry else "completed", "published_at": None if retry else finished}
        if retry:
            changes["due_at"] = retry
        clear = release if retry else {**release, "due_at": ""}
        result = await database.outbox.update_one(
            owner,
            {"$set": changes, "$unset": clear,
             "$inc": {"retries": int(bool(retry))}}, session=session)
        if result.matched_count:
            saved = await database.deliveries.update_one(
                {**scope, "_id": delivery["_id"], "generation": delivery["generation"], "status": expected},
                {"$set": {"status": status, "updated_at": finished}, "$push": {"attempts": record}},
                session=session)
            if not saved.matched_count:
                raise RuntimeError("Delivery generation changed")
    async with database.client.start_session() as session:
        await session.with_transaction(finish, write_concern=WriteConcern("majority"))
    telemetry.emit("delivery.processed", attempt_id=job["attempt_id"], outcome=outcome, trigger=trigger)
    return True


async def run():
    settings = db.load_mongo_settings()
    hosts = {h.strip().lower() for h in os.getenv("PB_DELIVERY_HOSTS", "").split(",") if h.strip()}
    if not hosts:
        raise SystemExit("Set PB_DELIVERY_HOSTS to exact approved receiver hostnames before sending.")
    key = os.environ["PB_PAYLOAD_KEY"].encode()
    project = workspace.configured_project() or managed_id(key)
    worker_id = os.getenv("PB_WORKER_ID", "").strip() or f"wrk_{uuid4().hex[:12]}"
    client = db.create_mongo_client(settings.uri)
    tracing = telemetry.provider("pulsebridge-worker")
    try:
        database = client[settings.database]
        await db.ping_database(client)
        cipher = Fernet(key)
        while True:
            await record_heartbeat(database, worker_id, project, status="running")
            if not await process(database, project, cipher, hosts, tracing=tracing):
                await asyncio.sleep(3)
    finally:
        await client.close()
        await asyncio.to_thread(tracing.shutdown)


if __name__ == "__main__":
    asyncio.run(run())
