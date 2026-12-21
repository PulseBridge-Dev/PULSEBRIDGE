"""Provision the loopback workspace without exposing database credentials."""
import hashlib
import os
import secrets
from datetime import datetime, timezone
from ipaddress import ip_address
from urllib.parse import urlsplit
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pymongo.errors import BulkWriteError, DuplicateKeyError
from pymongo.write_concern import WriteConcern

if __package__:
    from .intake import Source
    from .replay_store import MongoReplayStore
else:
    from intake import Source
    from replay_store import MongoReplayStore


def local_admin(request: Request):
    origins = request.app.state.frontend_origins
    origin = request.headers.get("origin")
    if (
        not request.client or request.client.host not in {"127.0.0.1", "::1"}
        or request.url.hostname not in {"127.0.0.1", "localhost", "::1"}
        or origin not in origins or urlsplit(origin).hostname not in {"localhost", "127.0.0.1"}
        or request.headers.get("X-PB-Setup") != "1"
    ):
        raise HTTPException(403)
    if not request.app.state.setup_key:
        raise HTTPException(503)


router = APIRouter(prefix="/v1/setup", tags=["Local setup"], dependencies=[Depends(local_admin)])


class Named(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80, pattern=r"^[^\x00-\x1f]+$")


class Target(Named):
    idempotent: bool = False
    retry_transient: bool = False
    url: str = Field(min_length=9, max_length=2048, repr=False)

    @field_validator("url")
    @classmethod
    def https_only(cls, value):
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        if (
            parsed.scheme != "https" or not host or "." not in host or host.endswith(".")
            or parsed.username is not None or parsed.fragment or parsed.port not in (None, 443)
            or host.endswith((".local", ".localhost", ".internal", ".invalid"))
            or "\\" in value or not value.isascii() or any(c.isspace() or ord(c) < 32 for c in value)
        ):
            raise ValueError("Use a public HTTPS URL on port 443.")
        try:
            address = ip_address(host)
        except ValueError:
            return value
        if not address.is_global or address.is_multicast:
            raise ValueError("Private destinations are not supported.")
        return value


class Setup(Named):
    project: str | None = Field(default=None, min_length=1, max_length=80)
    destinations: list[Target] = Field(min_length=1, max_length=3)


def managed_id(key):
    return "proj_" + hashlib.sha256(key).hexdigest()[:32]


def as_source(doc, cipher):
    return Source(doc["org_id"], doc["project_id"], doc["_id"],
                  cipher.decrypt(doc["signing_encrypted"]), cipher, tuple(doc["endpoint_ids"]))


async def restore(state, project):
    key = os.getenv("PB_PAYLOAD_KEY", "").strip().encode()
    state.setup_key = key
    if not key:
        return project
    cipher = Fernet(key)
    db = state.mongo_db
    if not project:
        project = managed_id(key)
        if not await db.projects.find_one({"_id": project}, {"_id": 1}):
            return None
    async for doc in db.sources.find({"project_id": project, "status": "active",
                                      "signing_encrypted": {"$exists": True}}):
        state.sources[doc["_id"]] = as_source(doc, cipher)
    return project


@router.post("/sources", status_code=201)
async def provision(data: Setup, request: Request, response: Response):
    state = request.app.state
    db = state.mongo_db
    cipher = Fernet(state.setup_key)
    if bool(data.project) == bool(state.project):
        raise HTTPException(409)
    if any(item.retry_transient and not item.idempotent for item in data.destinations):
        raise HTTPException(422)
    names = {item.name.casefold() for item in data.destinations}
    urls = {item.url for item in data.destinations}
    if min(len(names), len(urls)) != len(data.destinations):
        raise HTTPException(422)
    project = state.project or managed_id(state.setup_key)
    now = datetime.now(timezone.utc)
    secret = secrets.token_urlsafe(32)
    sid = "src_" + uuid4().hex
    routes = ["ep_" + uuid4().hex for _ in data.destinations]

    async def save(session):
        if data.project:
            org = "org_" + uuid4().hex
            await db.projects.insert_one({
                "_id": project, "name": data.project, "slug": project,
                "org_id": org, "created_at": now, "updated_at": now,
            }, session=session)
        else:
            existing = await db.projects.find_one({"_id": project}, session=session)
            if not existing:
                raise HTTPException(409)
            org = existing.get("org_id") or project
        scope = {"project_id": project, "org_id": org, "status": "active", "created_at": now}
        source = {
            **scope, "_id": sid, "name": data.name, "endpoint_ids": routes,
            "signing_encrypted": cipher.encrypt(secret.encode()),
        }
        await db.sources.insert_one(source, session=session)
        await db.endpoints.insert_many([
            {**scope, "_id": route, "name": item.name, "config_version": 1,
             "idempotent": item.idempotent, "retry_transient": item.retry_transient,
             "destination_encrypted": cipher.encrypt(item.url.encode())}
            for item, route in zip(data.destinations, routes)
        ], session=session)
        return source

    try:
        async with db.client.start_session() as session:
            source = await session.with_transaction(save, write_concern=WriteConcern("majority"))
    except BulkWriteError as exc:
        if any(err.get("code") == 11000 for err in exc.details.get("writeErrors", [])):
            raise HTTPException(409) from None
        raise
    except DuplicateKeyError:
        raise HTTPException(409) from None
    state.sources[sid] = as_source(source, cipher)
    state.project = project
    state.replay_store = MongoReplayStore(db, project)
    response.headers["Cache-Control"] = "no-store"
    return {"id": sid, "secret": secret, "project": project}


@router.post("/sources/{source_id}/rotate")
async def rotate(source_id: str, request: Request, response: Response):
    state = request.app.state
    if not state.project:
        raise HTTPException(404)
    cipher = Fernet(state.setup_key)
    secret = secrets.token_urlsafe(32)
    doc = await state.mongo_db.sources.find_one_and_update(
        {"_id": source_id, "project_id": state.project, "signing_encrypted": {"$exists": True},
         "status": "active"},
        {"$set": {"signing_encrypted": cipher.encrypt(secret.encode())}}, return_document=True,
    )
    if not doc:
        raise HTTPException(404)
    state.sources[source_id] = as_source(doc, cipher)
    response.headers["Cache-Control"] = "no-store"
    return {"id": source_id, "secret": secret, "project": state.project}
