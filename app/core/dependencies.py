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


def _resolve_client_ip(xff: str | None, peer: str, *, trust: bool, proxy_count: int) -> str:
    if trust and xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            # Take the entry the closest trusted proxy observed: count from the right.
            idx = min(max(proxy_count, 1), len(parts))
            return parts[-idx]
    return peer


def client_ip(request: Request) -> str:
    settings = get_settings()
    peer = request.client.host if request.client else "unknown"
    return _resolve_client_ip(
        request.headers.get("x-forwarded-for"),
        peer,
        trust=settings.trust_forwarded_for,
        proxy_count=settings.trusted_proxy_count,
    )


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
