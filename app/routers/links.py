from fastapi import APIRouter, Depends, Path, Query
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.redis_client import get_redis
from app.config import get_settings
from app.deps import current_user
from app.models import User
from app.schemas import LinkListOut, LinkOut
from app.services.links import list_links, deactivate_link, delete_link

router = APIRouter(prefix="/api/links", tags=["links"])


def _to_out(link) -> LinkOut:
    s = get_settings()
    return LinkOut(
        id=link.id, code=link.code, short_url=f"{s.base_url}/{link.code}",
        destination=link.destination, status=link.status,
        click_count=link.click_count, created_at=link.created_at,
    )


@router.get("", response_model=LinkListOut)
async def list_endpoint(
    q: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
):
    rows, total = await list_links(session, owner_id=user.id, query=q, page=page, page_size=page_size)
    return LinkListOut(items=[_to_out(r) for r in rows], total=total, page=page, page_size=page_size)


@router.post("/{link_id}/deactivate", response_model=LinkOut)
async def deactivate_endpoint(
    link_id: int = Path(...),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
):
    link = await deactivate_link(session, redis, link_id, user.id)
    return _to_out(link)


@router.delete("/{link_id}", status_code=204)
async def delete_endpoint(
    link_id: int = Path(...),
    user: User = Depends(current_user),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
):
    await delete_link(session, redis, link_id, user.id)
