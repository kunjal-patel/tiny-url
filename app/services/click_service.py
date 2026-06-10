import logging
from typing import Awaitable, Callable
from redis.asyncio import Redis
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.link import Link

logger = logging.getLogger(__name__)

_PENDING = "clicks:pending"


async def record_click(redis: Redis, code: str) -> None:
    """Non-blocking: buffer the click in a Redis hash. Never touches Postgres
    on the redirect hot path, so it adds no measurable latency."""
    await redis.hincrby(_PENDING, code, 1)


async def flush_clicks(redis: Redis, session: AsyncSession) -> int:
    """Drain the pending buffer into Postgres. Called by a periodic worker
    (see main.py lifespan note). Eventual consistency is acceptable per spec."""
    pending = await redis.hgetall(_PENDING)
    if not pending:
        return 0
    await redis.delete(_PENDING)
    for code, count in pending.items():
        await session.execute(
            update(Link).where(Link.code == code).values(click_count=Link.click_count + int(count))
        )
    await session.commit()
    return len(pending)


async def flush_clicks_safe(flush: Callable[[], Awaitable[int]]) -> int:
    """Run one flush, swallowing and logging any error so a single transient
    failure never kills the long-running background worker. Returns the number
    of codes flushed, or 0 on failure. (Prod bug fix: the previous `while True`
    loop had no guard and died permanently on the first exception.)"""
    try:
        return await flush()
    except Exception:
        logger.exception("click flush failed; will retry on next tick")
        return 0
