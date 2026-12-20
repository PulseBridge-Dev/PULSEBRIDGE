"""Local-only sandbox. Never loaded by the deployed FastAPI entry point."""

import asyncio
import os
import secrets

import httpx
import uvicorn
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from urllib.parse import urlsplit

from . import db
from .intake import IDENTIFIER
from .main import create_app
from .seed import seed_demo_data
from .sender import LOCAL_KEYS, signed_sample


def configure():
    # Stable keys allow local retries and decryption after a restart.
    if not LOCAL_KEYS.exists():
        with LOCAL_KEYS.open("x", encoding="ascii") as output:
            output.write(f"PB_SIGNING_SECRET={secrets.token_urlsafe(32)}\n")
            output.write(f"PB_PAYLOAD_KEY={Fernet.generate_key().decode()}\n")
    keys = dotenv_values(LOCAL_KEYS)
    for name in ("PB_SIGNING_SECRET", "PB_PAYLOAD_KEY"):
        if not keys.get(name):
            raise RuntimeError("Missing local intake key")
        os.environ[name] = keys[name]
    os.environ["MONGODB_URI"] = "mongodb://127.0.0.1:27047/?replicaSet=pbdev"
    os.environ["MONGODB_DATABASE"] = "pulsebridge_local_intake"


async def seed():
    settings = db.load_mongo_settings()
    client = db.create_mongo_client(settings.uri)
    try:
        await seed_demo_data(client[settings.database])
    finally:
        await client.close()


def run():
    configure()
    asyncio.run(seed())
    app = create_app(use_mongo=True)
    local_origins = {
        origin for origin in app.state.frontend_origins
        if urlsplit(origin).hostname in {"localhost", "127.0.0.1"}
    }

    @app.post("/local/sample/{event_id}", include_in_schema=False)
    async def sample(event_id: str, request: Request):
        # Only the local dev UI may send this one fixed payload. No arbitrary signing.
        if (
            request.client is None
            or request.client.host != "127.0.0.1"
            or request.headers.get("origin") not in local_origins
            or request.headers.get("X-PB-Sample") != "payment"
        ):
            raise HTTPException(403)
        if not IDENTIFIER.fullmatch(event_id):
            raise HTTPException(400)
        raw, headers = signed_sample(event_id, os.environ["PB_SIGNING_SECRET"])
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client:
            result = await client.post(
                "/v1/events/src_checkout", content=raw, headers=headers
            )
        return JSONResponse(
            result.json(),
            status_code=result.status_code,
            headers={"X-Intake-Request-ID": result.headers["X-Request-ID"]},
        )

    uvicorn.run(app, host="127.0.0.1", port=8000, proxy_headers=False)


if __name__ == "__main__":
    run()
