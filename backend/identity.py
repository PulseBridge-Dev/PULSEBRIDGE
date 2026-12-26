"""Clerk session verification for the private API only."""
import os
import re
from datetime import datetime, timezone
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from pymongo import ReturnDocument


class Session(BaseModel):
    user_id: str
    project_access: bool


@lru_cache(maxsize=2)
def signing_keys(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=5)


def unauthorized() -> HTTPException:
    return HTTPException(401, headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"})


def verify_session(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
) -> str:
    if not credentials or len(credentials.credentials) > 8192:
        raise unauthorized()
    issuer = os.getenv("CLERK_ISSUER", "").rstrip("/")
    if not re.fullmatch(r"https://[a-z0-9.-]+", issuer):
        raise HTTPException(503)
    token = credentials.credentials
    try:
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise unauthorized()
        key = signing_keys(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, key.key, algorithms=["RS256"], issuer=issuer,
            options={"require": ["exp", "nbf", "iat", "sub", "sid", "azp"]},
        )
    except jwt.exceptions.PyJWKClientConnectionError:
        raise HTTPException(503) from None
    except (jwt.PyJWTError, ValueError, TypeError, OverflowError):
        raise unauthorized() from None
    if (
        claims["azp"] not in request.app.state.frontend_origins
        or claims.get("sts", "active") != "active"
        or not isinstance(claims["sid"], str) or not claims["sid"].startswith("sess_")
        or not re.fullmatch(r"user_[A-Za-z0-9]+", claims["sub"])
    ):
        raise unauthorized()
    return claims["sub"]


def has_access(subject: str) -> bool:
    # Temporary operator list for this single-project server until invitations land.
    allowed = os.getenv("PB_CLERK_MEMBER_IDS", "").split(",")
    return subject in {value.strip() for value in allowed}


def require_member(subject: str = Depends(verify_session)) -> None:
    if not has_access(subject):
        raise HTTPException(403)


async def current_session(
    request: Request, subject: str = Depends(verify_session),
) -> Session:
    database = request.app.state.mongo_db
    if database is None:
        raise HTTPException(503)
    # No project membership is created by signing in. Never persist session tokens.
    issuer = os.environ["CLERK_ISSUER"].rstrip("/")
    user = await database.users.find_one_and_update(
        {"_id": f"{issuer}/{subject}"},
        {"$setOnInsert": {"issuer": issuer, "clerk_id": subject,
                          "created_at": datetime.now(timezone.utc)},
         "$currentDate": {"last_seen_at": True}},
        upsert=True, return_document=ReturnDocument.AFTER,
        projection={"clerk_id": 1},
    )
    return Session(user_id=user["clerk_id"], project_access=has_access(subject))
