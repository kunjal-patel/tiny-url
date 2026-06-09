import pytest


async def _register_and_login(client, email="owner@example.com"):
    await client.post("/api/auth/register", json={"email": email, "password": "Sup3rStr0ng!"})
    r = await client.post("/api/auth/login", json={"email": email, "password": "Sup3rStr0ng!"})
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_authenticated_shorten_is_owned(client):
    token = await _register_and_login(client)
    r = await client.post("/api/shorten", json={"url": "https://owned.example/x"},
                          headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 201
    # list endpoint (Task 16) shows it; here we assert via re-shorten dedup
    r2 = await client.post("/api/shorten", json={"url": "https://owned.example/x"},
                           headers={"Authorization": f"Bearer {token}"})
    assert r2.json()["code"] == r.json()["code"]  # dedup returns same code


@pytest.mark.asyncio
async def test_new_code_flag_forces_distinct_code(client):
    token = await _register_and_login(client, "owner2@example.com")
    a = await client.post("/api/shorten", json={"url": "https://owned.example/y"},
                          headers={"Authorization": f"Bearer {token}"})
    b = await client.post("/api/shorten", json={"url": "https://owned.example/y", "new_code": True},
                          headers={"Authorization": f"Bearer {token}"})
    assert a.json()["code"] != b.json()["code"]


@pytest.mark.asyncio
async def test_anonymous_link_has_no_owner(client):
    # anonymous re-shorten yields distinct codes (no dedup)
    a = await client.post("/api/shorten", json={"url": "https://anon.example/z"})
    b = await client.post("/api/shorten", json={"url": "https://anon.example/z"})
    assert a.json()["code"] != b.json()["code"]
