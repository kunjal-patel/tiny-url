import pytest


async def _login(client, email):
    await client.post("/api/auth/register", json={"email": email, "password": "Sup3rStr0ng!"})
    r = await client.post("/api/auth/login", json={"email": email, "password": "Sup3rStr0ng!"})
    return r.json()["access_token"]


@pytest.mark.asyncio
async def test_lists_only_my_links(client):
    t1 = await _login(client, "u1@example.com")
    t2 = await _login(client, "u2@example.com")
    await client.post("/api/shorten", json={"url": "https://mine.example/1"},
                     headers={"Authorization": f"Bearer {t1}"})
    await client.post("/api/shorten", json={"url": "https://theirs.example/1"},
                     headers={"Authorization": f"Bearer {t2}"})
    r = await client.get("/api/links", headers={"Authorization": f"Bearer {t1}"})
    assert r.status_code == 200
    dests = [i["destination"] for i in r.json()["items"]]
    assert dests == ["https://mine.example/1"]


@pytest.mark.asyncio
async def test_unauthenticated_list_401(client):
    r = await client.get("/api/links")
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_search_by_destination(client):
    t = await _login(client, "u3@example.com")
    h = {"Authorization": f"Bearer {t}"}
    await client.post("/api/shorten", json={"url": "https://apple.example"}, headers=h)
    await client.post("/api/shorten", json={"url": "https://banana.example"}, headers=h)
    r = await client.get("/api/links?q=banana", headers=h)
    items = r.json()["items"]
    assert len(items) == 1 and "banana" in items[0]["destination"]


@pytest.mark.asyncio
async def test_search_by_alias(client):
    t = await _login(client, "u4@example.com")
    h = {"Authorization": f"Bearer {t}"}
    await client.post("/api/shorten", json={"url": "https://x.example", "alias": "findme"}, headers=h)
    r = await client.get("/api/links?q=findme", headers=h)
    assert any(i["code"] == "findme" for i in r.json()["items"])


@pytest.mark.asyncio
async def test_pagination(client):
    t = await _login(client, "u5@example.com")
    h = {"Authorization": f"Bearer {t}"}
    for i in range(3):
        await client.post("/api/shorten", json={"url": f"https://p{i}.example"}, headers=h)
    r = await client.get("/api/links?page=1&page_size=2", headers=h)
    body = r.json()
    assert body["total"] == 3 and len(body["items"]) == 2 and body["page"] == 1
