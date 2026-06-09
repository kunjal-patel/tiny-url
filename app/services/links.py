import re
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.models import Link, LinkStatus
from app.codes import generate_code, is_reserved
from app.urlnorm import normalize_url
from app.safety import get_screener
from app.errors import MaliciousURLError, AliasTakenError, AliasReservedError, ValidationError

_ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,30}$")


async def create_link(
    session: AsyncSession,
    *,
    url: str,
    owner_id: int | None,
    alias: str | None = None,
    new_code: bool = False,
) -> Link:
    settings = get_settings()
    destination = normalize_url(url)

    screener = get_screener()
    if not await screener.is_safe(destination):
        raise MaliciousURLError("This destination is flagged as unsafe.")

    # Authenticated dedup: return the user's existing active link for this URL.
    if owner_id is not None and settings.dedup_authenticated and not new_code and alias is None:
        existing = await session.scalar(
            select(Link).where(
                Link.owner_id == owner_id,
                Link.destination == destination,
                Link.status == LinkStatus.active,
            )
        )
        if existing is not None:
            return existing

    if alias is not None:
        return await _create_with_alias(session, destination, owner_id, alias)
    return await _create_with_generated_code(session, destination, owner_id)


async def _create_with_alias(session, destination, owner_id, alias) -> Link:
    if not _ALIAS_RE.fullmatch(alias):
        raise ValidationError("Alias must be 3–30 chars of [A-Za-z0-9_-].")
    if is_reserved(alias):
        raise AliasReservedError("That alias is reserved.")
    link = Link(code=alias, destination=destination, owner_id=owner_id, is_custom_alias=True)
    session.add(link)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise AliasTakenError("That alias is already taken.")
    await session.refresh(link)
    return link


async def _create_with_generated_code(session, destination, owner_id) -> Link:
    settings = get_settings()
    last_error: Exception | None = None
    for _ in range(settings.code_collision_retries):
        link = Link(code=generate_code(), destination=destination, owner_id=owner_id)
        session.add(link)
        try:
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            last_error = exc
            continue
        await session.refresh(link)
        return link
    raise RuntimeError("Could not generate a unique code") from last_error


async def list_links(
    session: AsyncSession,
    *,
    owner_id: int,
    query: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Link], int]:
    from sqlalchemy import func, or_
    base = select(Link).where(Link.owner_id == owner_id)
    if query:
        like = f"%{query}%"
        base = base.where(or_(Link.destination.ilike(like), Link.code.ilike(like)))
    total = await session.scalar(
        select(func.count()).select_from(base.subquery())
    )
    rows = await session.scalars(
        base.order_by(Link.created_at.desc()).limit(page_size).offset((page - 1) * page_size)
    )
    return list(rows), int(total or 0)


from datetime import datetime, timezone
from redis.asyncio import Redis
from app.errors import NotFoundError, ForbiddenError
from app import cache


async def _get_owned(session: AsyncSession, link_id: int, owner_id: int) -> Link:
    link = await session.get(Link, link_id)
    if link is None:
        raise NotFoundError("Link not found.")
    if link.owner_id != owner_id:
        raise ForbiddenError("You do not own this link.")
    return link


async def deactivate_link(session: AsyncSession, redis: Redis, link_id: int, owner_id: int) -> Link:
    link = await _get_owned(session, link_id, owner_id)
    link.status = LinkStatus.deactivated
    link.deactivated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(link)
    await cache.invalidate(redis, link.code)
    return link


async def delete_link(session: AsyncSession, redis: Redis, link_id: int, owner_id: int) -> None:
    link = await _get_owned(session, link_id, owner_id)
    code = link.code
    # Soft-stop resolving immediately; mark deactivated so the code is not recycled
    # within the retention window (spec: deactivated/deleted codes not recycled).
    link.status = LinkStatus.deactivated
    link.deactivated_at = datetime.now(timezone.utc)
    await session.delete(link)
    await session.commit()
    await cache.invalidate(redis, code)
