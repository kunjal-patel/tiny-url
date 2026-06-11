import pytest
from app.core.config import get_settings

_PW = "Sup3rStr0ng!"


async def _register(client, email, password=_PW):
    r = await client.post("/api/auth/register", json={"email": email, "password": password})
    assert r.status_code == 201, r.text


@pytest.mark.asyncio
async def test_revoked_refresh_token_cannot_mint_access(client):
    await _register(client, "rev@example.com")
    r = await client.post("/api/auth/login",
                          json={"email": "rev@example.com", "password": _PW})
    refresh = r.json()["refresh_token"]
    # logout revokes the refresh token
    r = await client.post("/api/auth/logout", json={"refresh_token": refresh})
    assert r.status_code == 204
    # subsequent refresh must be rejected
    r = await client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 401
    assert r.json()["error"] == "unauthorized"


@pytest.mark.asyncio
async def test_garbage_refresh_token_is_401_on_refresh(client):
    r = await client.post("/api/auth/refresh", json={"refresh_token": "not.a.jwt"})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_logout_is_idempotent_for_garbage_token(client):
    r = await client.post("/api/auth/logout", json={"refresh_token": "not.a.jwt"})
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_login_is_rate_limited(client):
    await _register(client, "loginrl@example.com")
    limit, _ = get_settings().rate_limit_login.split("/")
    limit = int(limit)
    last = None
    for _ in range(limit + 1):
        last = await client.post("/api/auth/login",
                                 json={"email": "loginrl@example.com", "password": "WrongPass9!"})
    assert last.status_code == 429
