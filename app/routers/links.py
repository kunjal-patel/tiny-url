from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from app.db import get_session
from app.config import get_settings
from app.deps import current_user
from app.models import User
from app.schemas import LinkListOut, LinkOut
from app.services.links import list_links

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
