import pytest
from app.db.redis.cache import get_cached_destination


@pytest.mark.asyncio
async def test_first_redirect_populates_cache(client, fake_redis):
    r = await client.post("/api/shorten", json={"url": "https://example.com/c"})
    code = r.json()["code"]
    assert await get_cached_destination(fake_redis, code) is None
    await client.get(f"/{code}", follow_redirects=False)
    assert await get_cached_destination(fake_redis, code) == "https://example.com/c"


@pytest.mark.asyncio
async def test_cache_served_without_db_change(client, fake_redis):
    r = await client.post("/api/shorten", json={"url": "https://example.com/c"})
    code = r.json()["code"]
    await client.get(f"/{code}", follow_redirects=False)  # populate
    # poison the DB-independent path: cache value is what gets served
    await fake_redis.set(f"redirect:{code}", "https://cached.example/override", ex=3600)
    r2 = await client.get(f"/{code}", follow_redirects=False)
    assert r2.headers["location"] == "https://cached.example/override"
