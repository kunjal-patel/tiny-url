from redis.asyncio import Redis
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Link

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
