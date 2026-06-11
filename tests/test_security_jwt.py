import base64
import json

import pytest
from datetime import datetime, timedelta, timezone
from jose import jwt
from app.core.config import get_settings


def _b64(data: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()


async def _register_and_login(client, email="jwt@example.com", password="Sup3rStr0ng!"):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text
    r = await client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _make_token(claims: dict, *, secret: str | None = None, alg: str | None = None) -> str:
    s = get_settings()
    return jwt.encode(claims, secret or s.jwt_secret, algorithm=alg or s.jwt_algorithm)


@pytest.mark.asyncio
async def test_valid_token_reaches_protected_route(client):
    token = await _register_and_login(client)
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200


@pytest.mark.asyncio
async def test_no_token_is_401(client):
    r = await client.get("/api/links")
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


@pytest.mark.asyncio
async def test_wrong_secret_is_401(client):
    token = _make_token(
        {"sub": "1", "type": "access",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
        secret="not-the-real-secret",
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_alg_none_is_rejected(client):
    # An attacker-forged unsigned token must never authenticate. jose refuses to
    # *create* an alg=none token, so build one by hand (header.payload. with an
    # empty signature) to probe the decoder directly.
    header = _b64({"alg": "none", "typ": "JWT"})
    payload = _b64({"sub": "1", "type": "access"})
    token = f"{header}.{payload}."
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_expired_token_is_401(client):
    token = _make_token(
        {"sub": "1", "type": "access",
         "iat": int((datetime.now(timezone.utc) - timedelta(hours=2)).timestamp()),
         "exp": int((datetime.now(timezone.utc) - timedelta(hours=1)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_refresh_token_rejected_on_access_route(client):
    # type="refresh" must not be accepted where an access token is expected.
    token = _make_token(
        {"sub": "1", "type": "refresh",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_non_integer_sub_is_401_not_500(client):
    # F1: a token with a non-integer sub must yield 401, not crash with 500.
    token = _make_token(
        {"sub": "not-an-int", "type": "access",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_missing_sub_is_401_not_500(client):
    # F1: a token with no sub claim must yield 401, not crash with 500.
    token = _make_token(
        {"type": "access",
         "iat": int(datetime.now(timezone.utc).timestamp()),
         "exp": int((datetime.now(timezone.utc) + timedelta(minutes=10)).timestamp())},
    )
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
