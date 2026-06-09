from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from redis.asyncio import Redis
from app.db import get_session
from app.redis_client import get_redis
from app.config import get_settings
from app.models import Link, LinkStatus
from app.cache import get_cached_destination, set_cached_destination
from app.services.clicks import record_click

router = APIRouter(tags=["redirect"])


@router.get("/{code}")
async def redirect(
    code: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
):
    settings = get_settings()

    cached = await get_cached_destination(redis, code)
    if cached is not None:
        await record_click(redis, code)
        return RedirectResponse(cached, status_code=settings.redirect_status_code)

    link = await session.scalar(select(Link).where(Link.code == code))
    if link is None:
        return JSONResponse({"error": "not_found", "message": "Unknown short code."}, status_code=404)
    if link.status == LinkStatus.deactivated:
        return JSONResponse({"error": "gone", "message": "This link is no longer active."}, status_code=410)

    await set_cached_destination(redis, code, link.destination)
    await record_click(redis, code)
    return RedirectResponse(link.destination, status_code=settings.redirect_status_code)
