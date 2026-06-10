from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.crud.base import CRUDBase
from app.models.link import Link, LinkStatus


class CRUDLink(CRUDBase[Link]):
    async def get_active_by_owner_and_destination(
        self, session: AsyncSession, owner_id: int, destination: str
    ) -> Link | None:
        return await session.scalar(
            select(Link).where(
                Link.owner_id == owner_id,
                Link.destination == destination,
                Link.status == LinkStatus.active,
            )
        )

    async def get_by_code(self, session: AsyncSession, code: str) -> Link | None:
        return await session.scalar(select(Link).where(Link.code == code))

    async def list_for_owner(
        self,
        session: AsyncSession,
        *,
        owner_id: int,
        query: str | None,
        page: int,
        page_size: int,
    ) -> tuple[list[Link], int]:
        base = select(Link).where(Link.owner_id == owner_id)
        if query:
            like = f"%{query}%"
            base = base.where(or_(Link.destination.ilike(like), Link.code.ilike(like)))
        total = await session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await session.scalars(
            base.order_by(Link.created_at.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
        return list(rows), int(total or 0)


link_crud = CRUDLink(Link)
