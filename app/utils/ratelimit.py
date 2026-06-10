from redis.asyncio import Redis
from app.core.exceptions import RateLimitError


def parse_rule(rule: str) -> tuple[int, int]:
    limit_str, window_str = rule.split("/")
    return int(limit_str), int(window_str)


class RateLimiter:
    """Fixed-window counter in Redis (INCR + EXPIRE).

    The first request in a window sets the key with TTL = window. Subsequent
    requests INCR it. When count > limit, raise 429 with a Retry-After hint
    derived from the key's remaining TTL.
    """

    def __init__(self, redis: Redis):
        self._redis = redis

    async def check(self, key: str, limit: int, window_seconds: int) -> None:
        redis_key = f"rl:{key}:{window_seconds}"
        count = await self._redis.incr(redis_key)
        if count == 1:
            await self._redis.expire(redis_key, window_seconds)
        if count > limit:
            ttl = await self._redis.ttl(redis_key)
            retry_after = ttl if ttl and ttl > 0 else window_seconds
            raise RateLimitError("Rate limit exceeded.", retry_after=retry_after)
