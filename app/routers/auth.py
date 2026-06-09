import uuid
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.redis_client import get_redis
from app.config import get_settings
from app.schemas import RegisterRequest, LoginRequest, TokenPair, RefreshRequest
from app.services.auth import register, authenticate, issue_tokens, revoke_refresh, is_refresh_revoked
from app.security import decode_refresh_token, create_access_token
from app.deps import get_limiter, client_ip
from app.ratelimit import RateLimiter, parse_rule
from app.errors import AuthError

router = APIRouter(prefix="/api/auth", tags=["auth"])


class UserOut(BaseModel):
    id: int
    email: str
    model_config = {"from_attributes": True}


@router.post("/register", response_model=UserOut, status_code=201)
async def register_endpoint(body: RegisterRequest, session: AsyncSession = Depends(get_session)):
    return await register(session, body.email, body.password)


@router.post("/login", response_model=TokenPair)
async def login_endpoint(
    body: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    limiter: RateLimiter = Depends(get_limiter),
):
    settings = get_settings()
    limit, window = parse_rule(settings.rate_limit_login)
    await limiter.check(f"login:ip:{client_ip(request)}", limit, window)
    await limiter.check(f"login:email:{body.email}", limit, window)
    user = await authenticate(session, body.email, body.password)
    access, refresh = issue_tokens(user.id, jti=str(uuid.uuid4()))
    return TokenPair(access_token=access, refresh_token=refresh)


@router.post("/logout", status_code=204)
async def logout_endpoint(body: RefreshRequest, redis: Redis = Depends(get_redis)):
    try:
        payload = decode_refresh_token(body.refresh_token)
    except Exception:
        return Response(status_code=204)  # idempotent
    jti = payload.get("jti")
    if jti:
        await revoke_refresh(redis, jti)
    return Response(status_code=204)


@router.post("/refresh", response_model=TokenPair)
async def refresh_endpoint(body: RefreshRequest, redis: Redis = Depends(get_redis)):
    try:
        payload = decode_refresh_token(body.refresh_token)
    except Exception:
        raise AuthError("Invalid refresh token.")
    jti = payload.get("jti")
    if not jti or await is_refresh_revoked(redis, jti):
        raise AuthError("Refresh token is no longer valid.")
    user_id = int(payload["sub"])
    access = create_access_token(user_id)
    return TokenPair(access_token=access, refresh_token=body.refresh_token)
