from fastapi import Depends, Header, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.postgres.session import get_postgres_db
from app.db.redis.client import get_redis
from app.models.user import User
from app.core.security import decode_access_token
from app.core.exceptions import AuthError
from app.utils.ratelimit import RateLimiter
from app.core.config import get_settings


async def get_limiter(redis: Redis = Depends(get_redis)) -> RateLimiter:
    return RateLimiter(redis)


def client_ip(request: Request) -> str:
    settings = get_settings()
    if settings.trust_forwarded_for:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


async def optional_user(
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_postgres_db),
) -> User | None:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1]
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
    except Exception:
        # Fail closed: any decode/claim error yields an anonymous request,
        # which current_user turns into a 401 — never a 500.
        return None
    user = await session.get(User, user_id)
    return user


async def current_user(user: User | None = Depends(optional_user)) -> User:
    if user is None:
        raise AuthError("Authentication required.")
    return user
