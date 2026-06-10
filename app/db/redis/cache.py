from redis.asyncio import Redis
from app.core.config import get_settings

_PREFIX = "redirect:"


def _key(code: str) -> str:
    return f"{_PREFIX}{code}"


async def get_cached_destination(redis: Redis, code: str) -> str | None:
    return await redis.get(_key(code))


async def set_cached_destination(redis: Redis, code: str, destination: str) -> None:
    ttl = get_settings().cache_ttl_seconds
    await redis.set(_key(code), destination, ex=ttl)


async def invalidate(redis: Redis, code: str) -> None:
    await redis.delete(_key(code))
