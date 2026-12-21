"""Opt-in delivery worker for the configured local project."""
import asyncio
import http.client
import os
import socket
import ssl
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet
from pymongo import ReturnDocument
from pymongo.write_concern import WriteConcern

from . import db, workspace
from .provision import Target, managed_id


def send(url, raw, operation, event_id, hosts):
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
            try:
                conn.request("POST", path, body=raw, headers={
                    "Content-Type": "application/json", "Idempotency-Key": operation,
                    "X-PB-Event-ID": event_id,
                })
                return conn.getresponse().status
            except (OSError, http.client.HTTPException):
                # Bytes might already have reached the receiver.
                return None
    finally:
        conn.close()


async def process(database, project, cipher, hosts, transport=send):
    now = datetime.now(timezone.utc)
    token = uuid4().hex
    job = await database.outbox.find_one_and_update(
        {"project_id": project, "event_type": {"$in": ["delivery.requested", "delivery.replay_requested"]},
         "$or": [{"status": "pending", "due_at": {"$lte": now}},
                 {"status": "pending", "due_at": {"$exists": False}},
                 {"status": "sending", "lease_until": {"$lte": now}}]},
        {"$set": {"status": "sending", "lease": token, "lease_until": now + timedelta(seconds=90)}},
        sort=[("created_at", 1)], return_document=ReturnDocument.BEFORE,
    )
    if not job:
        return False
    delivery = await database.deliveries.find_one({"_id": job["aggregate_id"], "project_id": project})
    if not delivery or delivery["status"] not in ("queued", "pending", "replay_queued"):
        await database.outbox.update_one({"_id": job["_id"], "lease": token},
                                         {"$set": {"status": "blocked"}})
        return True
    scope = {"project_id": project, "org_id": delivery["org_id"]}
    target = await database.endpoints.find_one({
        **scope, "_id": delivery["endpoint_id"], "status": "active",
        "config_version": delivery["config_version"],
    })
    event = await database.events.find_one({**scope, "_id": delivery["event_id"]})
    attempt = len(delivery.get("attempts", [])) + 1
    status, outcome, code = "outcome_unknown", "timeout", None
    evidence = "No confirmed response. Verify the operation key before retrying."
    retry = None
    if job["status"] != "sending":
        try:
            if not target or not event or "destination_encrypted" not in target:
                raise ValueError("Route unavailable")
            url = cipher.decrypt(target["destination_encrypted"]).decode()
            raw = cipher.decrypt(event["payload_encrypted"])
            code = await asyncio.wait_for(
                asyncio.to_thread(transport, url, raw, delivery["operation_key"], event["_id"], hosts),
                timeout=25,
            )
        except asyncio.TimeoutError:
            pass
        except (ValueError, OSError):
            status, outcome, evidence = "rejected", "network_error", "Connection or route check failed before sending."
        if code is not None:
            evidence = f"HTTP {code}"
            if 200 <= code < 300:
                status, outcome = "delivered", "accepted"
            elif code == 429:
                status, outcome = "rejected", "rate_limited"
                if target.get("idempotent") is True and job.get("retries", 0) < 2:
                    status = "pending"
                    retry = datetime.now(timezone.utc) + timedelta(seconds=60 * (2 ** job.get("retries", 0)))
            elif 300 <= code < 500 and code != 408:
                status, outcome = "rejected", "rejected"
            else:
                outcome = "network_error"
                evidence += " with an uncertain outcome. Check the receiver."
    finished = datetime.now(timezone.utc)
    record = {"attempt_id": "att_" + token, "attempt_number": attempt,
              "outcome": outcome, "http_status": code, "started_at": now,
              "latency_ms": int((finished - now).total_seconds() * 1000),
              "next_retry_at": retry, "evidence": evidence}

    async def finish(session):
        changes = {"status": "pending" if retry else "completed", "published_at": None if retry else finished}
        if retry:
            changes["due_at"] = retry
        result = await database.outbox.update_one(
            {"_id": job["_id"], "lease": token, "status": "sending"},
            {"$set": changes, "$unset": {"lease": "", "lease_until": ""},
             "$inc": {"retries": int(bool(retry))}}, session=session)
        if result.matched_count:
            saved = await database.deliveries.update_one(
                {**scope, "_id": delivery["_id"], "generation": delivery["generation"]},
                {"$set": {"status": status, "updated_at": finished}, "$push": {"attempts": record}},
                session=session)
            if not saved.matched_count:
                raise RuntimeError("Delivery generation changed")
    async with database.client.start_session() as session:
        await session.with_transaction(finish, write_concern=WriteConcern("majority"))
    return True


async def run():
    settings = db.load_mongo_settings()
    hosts = {h.strip().lower() for h in os.getenv("PB_DELIVERY_HOSTS", "").split(",") if h.strip()}
    if not hosts:
        raise SystemExit("Set PB_DELIVERY_HOSTS to exact approved receiver hostnames before sending.")
    key = os.environ["PB_PAYLOAD_KEY"].encode()
    project = workspace.configured_project() or managed_id(key)
    client = db.create_mongo_client(settings.uri)
    try:
        database = client[settings.database]
        await db.ping_database(client)
        cipher = Fernet(key)
        while True:
            if not await process(database, project, cipher, hosts):
                await asyncio.sleep(3)
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(run())
