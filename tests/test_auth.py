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
