import pytest
import fakeredis.aioredis
from app.utils.ratelimit import RateLimiter
from app.core.exceptions import RateLimitError


@pytest.fixture
async def redis():
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield client
    await client.flushall()


@pytest.mark.asyncio
async def test_allows_up_to_the_limit(redis):
    limiter = RateLimiter(redis)
    for _ in range(3):
        await limiter.check("k1", limit=3, window_seconds=60)  # no raise


@pytest.mark.asyncio
async def test_blocks_over_the_limit_with_retry_after(redis):
    limiter = RateLimiter(redis)
    for _ in range(3):
        await limiter.check("k1", limit=3, window_seconds=60)
    with pytest.raises(RateLimitError) as exc:
        await limiter.check("k1", limit=3, window_seconds=60)
    assert exc.value.retry_after >= 1


@pytest.mark.asyncio
async def test_separate_keys_are_independent(redis):
    limiter = RateLimiter(redis)
    await limiter.check("a", limit=1, window_seconds=60)
    await limiter.check("b", limit=1, window_seconds=60)  # no raise


def test_parse_rule():
    from app.utils.ratelimit import parse_rule
    assert parse_rule("10/60") == (10, 60)
