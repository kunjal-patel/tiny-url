import pytest


@pytest.mark.asyncio
async def test_register_creates_account(client):
    r = await client.post("/api/auth/register", json={"email": "a@example.com", "password": "Sup3rStr0ng!"})
    assert r.status_code == 201
    assert r.json()["email"] == "a@example.com"


@pytest.mark.asyncio
async def test_register_duplicate_email_409(client):
    payload = {"email": "dup@example.com", "password": "Sup3rStr0ng!"}
    await client.post("/api/auth/register", json=payload)
    r = await client.post("/api/auth/register", json=payload)
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_register_weak_password_400(client):
    r = await client.post("/api/auth/register", json={"email": "b@example.com", "password": "short"})
    assert r.status_code in (400, 422)  # pydantic min_length → 422; policy → 400


@pytest.mark.asyncio
async def test_register_invalid_email_422(client):
    r = await client.post("/api/auth/register", json={"email": "not-an-email", "password": "Sup3rStr0ng!"})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_password_never_returned(client):
    r = await client.post("/api/auth/register", json={"email": "c@example.com", "password": "Sup3rStr0ng!"})
    assert "password" not in r.json()
    assert "password_hash" not in r.json()


@pytest.mark.asyncio
async def test_login_returns_token_pair(client):
    await client.post("/api/auth/register", json={"email": "l@example.com", "password": "Sup3rStr0ng!"})
    r = await client.post("/api/auth/login", json={"email": "l@example.com", "password": "Sup3rStr0ng!"})
    assert r.status_code == 200
    body = r.json()
    assert body["access_token"] and body["refresh_token"]


@pytest.mark.asyncio
async def test_login_bad_credentials_generic_401(client):
    await client.post("/api/auth/register", json={"email": "m@example.com", "password": "Sup3rStr0ng!"})
    r = await client.post("/api/auth/login", json={"email": "m@example.com", "password": "WrongPass9!"})
    assert r.status_code == 401
    assert "password" not in r.json()["message"].lower() or "invalid" in r.json()["message"].lower()


@pytest.mark.asyncio
async def test_login_rate_limited_after_repeated_failures(client):
    await client.post("/api/auth/register", json={"email": "n@example.com", "password": "Sup3rStr0ng!"})
    last = None
    for _ in range(6):  # default login limit 5/60
        last = await client.post("/api/auth/login", json={"email": "n@example.com", "password": "Nope9!xx"})
    assert last.status_code == 429


@pytest.mark.asyncio
async def test_logout_revokes_refresh_token(client):
    await client.post("/api/auth/register", json={"email": "o@example.com", "password": "Sup3rStr0ng!"})
    login = await client.post("/api/auth/login", json={"email": "o@example.com", "password": "Sup3rStr0ng!"})
    refresh = login.json()["refresh_token"]
    out = await client.post("/api/auth/logout", json={"refresh_token": refresh})
    assert out.status_code == 204
    # refresh now rejected
    r = await client.post("/api/auth/refresh", json={"refresh_token": refresh})
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_refresh_issues_new_access_token(client):
    await client.post("/api/auth/register", json={"email": "p@example.com", "password": "Sup3rStr0ng!"})
    login = await client.post("/api/auth/login", json={"email": "p@example.com", "password": "Sup3rStr0ng!"})
    r = await client.post("/api/auth/refresh", json={"refresh_token": login.json()["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["access_token"]
