import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from backend import identity
from backend.main import create_app
from backend.tests.test_intake_mongo import storage

ISSUER = "https://test.clerk.accounts.dev"
ORIGIN = "http://localhost:5173"


@pytest.fixture
def token(monkeypatch):
    identity.signing_keys.cache_clear()
    monkeypatch.setenv("CLERK_ISSUER", ISSUER)
    monkeypatch.setenv("FRONTEND_URL", ORIGIN)
    monkeypatch.setenv("PB_CLERK_MEMBER_IDS", "user_member")
    monkeypatch.setenv("PB_CLERK_OWNER_IDS", "user_owner")
    monkeypatch.setenv("PB_CLERK_VIEWER_IDS", "user_viewer")
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data",
                        lambda self: {"keys": [dict(public, kid="local", use="sig")]})

    def create(signing_key=key, **updates):
        now = int(time.time())
        payload = dict(iss=ISSUER, sub="user_member", sid="sess_test", azp=ORIGIN,
                       iat=now, nbf=now, exp=now + 60)
        encoded = jwt.encode(payload | updates, signing_key, algorithm="RS256", headers={"kid": "local"})
        return {"Authorization": "Bearer " + encoded}
    yield create
    identity.signing_keys.cache_clear()


def test_anonymous_boundaries():
    with TestClient(create_app(use_mongo=False)) as client:
        for path in ["me", "sources", "events", "events/evt_1", "worker/heartbeat",
                     "incidents", "metrics", "projects/p/metrics", "deliveries/d/preview"]:
            response = client.get("/v1/" + path)
            assert response.status_code == 401, path
            assert response.headers["www-authenticate"] == "Bearer"
            assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
        for path in ["setup/sources", "deliveries/d/replay"]:
            assert client.post("/v1/" + path, json={}).status_code == 401
        assert client.get("/healthz").is_success


def test_session_validation(token):
    with TestClient(create_app(use_mongo=False)) as client:
        for invalid in [
            token(exp=1), token(nbf=int(time.time()) + 3600), token(iss="https://other.example"),
            token(azp="https://other.example"), token(sts="pending"), token(sid=None),
            token(sub=""), token(rsa.generate_private_key(public_exponent=65537, key_size=2048)),
            {"Authorization": "Bearer malformed"},
        ]:
            assert client.get("/v1/me", headers=invalid).status_code == 401
        assert client.get("/v1/events", headers=token(sub="user_other")).status_code == 403
        assert client.get("/v1/deliveries/del_103_crm/preview", headers=token()).is_success


def test_roles_block_mutations_before_domain_logic(token, monkeypatch):
    with TestClient(create_app(use_mongo=False)) as client:
        path = "/v1/deliveries/del_103_crm"
        viewer = token(sub="user_viewer")
        assert client.get(path + "/preview", headers=viewer).status_code == 200
        assert client.post(path + "/replay", json={}, headers=viewer).status_code == 403
        assert client.post(path + "/replay", json={}, headers=token()).status_code == 422
        for subject in ("user_viewer", "user_member"):
            for route in ("sources", "sources/src_checkout/rotate"):
                assert client.post("/v1/setup/" + route, headers=token(sub=subject)).status_code == 403
        # Ownership does not bypass local setup protections.
        assert client.post("/v1/setup/sources", headers=token(sub="user_owner")).status_code == 403
        monkeypatch.setenv("PB_CLERK_OWNER_IDS", "user_viewer")
        assert client.get(path + "/preview", headers=viewer).status_code == 403


def test_mongo_session_and_membership(storage, token):
    db, _, _ = storage
    with TestClient(create_app()) as client:
        for _ in range(2):
            response = client.get("/v1/me", headers=token())
            assert response.json() == {"user_id": "user_member", "project_access": True, "role": "operator"}
            assert response.headers["cache-control"] == "no-store"
        outsider = token(sub="user_other")
        assert client.get("/v1/me", headers=outsider).json()["project_access"] is False
        assert client.get("/v1/me", headers=outsider).json()["role"] is None
        assert client.get("/v1/sources", headers=outsider).status_code == 403
        sources = client.get("/v1/sources", headers=token())
        assert sources.status_code == 200
        assert sources.headers["cache-control"] == "no-store"
        assert db.users.count_documents({}) == 2
        assert set(db.users.find_one()) == {"_id", "issuer", "clerk_id", "created_at", "last_seen_at"}
