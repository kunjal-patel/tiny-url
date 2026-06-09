import pytest


@pytest.mark.asyncio
async def test_valid_alias_used_in_short_url(client):
    r = await client.post("/api/shorten", json={"url": "https://brand.example", "alias": "my-brand"})
    assert r.status_code == 201
    assert r.json()["code"] == "my-brand"
    assert r.json()["short_url"].endswith("/my-brand")


@pytest.mark.asyncio
async def test_taken_alias_returns_409_and_no_record(client):
    await client.post("/api/shorten", json={"url": "https://a.example", "alias": "takenone"})
    r = await client.post("/api/shorten", json={"url": "https://b.example", "alias": "takenone"})
    assert r.status_code == 409
    # confirm the second URL was not created under any code by re-using alias check only
    redirect = await client.get("/takenone", follow_redirects=False)
    assert redirect.headers["location"] == "https://a.example"  # still the first


@pytest.mark.asyncio
async def test_reserved_alias_returns_409(client):
    r = await client.post("/api/shorten", json={"url": "https://x.example", "alias": "admin"})
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_invalid_alias_chars_returns_400(client):
    r = await client.post("/api/shorten", json={"url": "https://x.example", "alias": "bad alias!!"})
    assert r.status_code in (400, 422)  # pydantic length / service char check


@pytest.mark.asyncio
async def test_too_short_alias_rejected(client):
    r = await client.post("/api/shorten", json={"url": "https://x.example", "alias": "ab"})
    assert r.status_code in (400, 422)
