import pytest
from sqlalchemy import select
from app.models import Link
from app.services.click_service import record_click, flush_clicks


@pytest.mark.asyncio
async def test_record_click_increments_redis_buffer(client, fake_redis):
    r = await client.post("/api/shorten", json={"url": "https://example.com"})
    code = r.json()["code"]
    await record_click(fake_redis, code)
    await record_click(fake_redis, code)
    assert await fake_redis.hget("clicks:pending", code) == "2"


@pytest.mark.asyncio
async def test_redirect_increments_then_flush_persists(client, fake_redis, session):
    r = await client.post("/api/shorten", json={"url": "https://example.com/a"})
    code = r.json()["code"]
    await client.get(f"/{code}", follow_redirects=False)
    await flush_clicks(fake_redis, session)
    link = await session.scalar(select(Link).where(Link.code == code))
    assert link.click_count == 1


@pytest.mark.asyncio
async def test_flush_clicks_safe_survives_failure_and_keeps_running():
    """A single failing flush must NOT kill the background worker (the prod bug:
    an unguarded `while True` died on the first exception and never recovered)."""
    from app.services.click_service import flush_clicks_safe

    calls = {"n": 0}

    async def flaky_flush():
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient DB blip")
        return calls["n"]

    # First call swallows the error and returns 0; subsequent calls proceed.
    assert await flush_clicks_safe(flaky_flush) == 0
    assert await flush_clicks_safe(flaky_flush) == 2
    assert calls["n"] == 2
