import re
from datetime import datetime, timezone
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import get_settings
from app.core.exceptions import (
    AliasReservedError,
    AliasTakenError,
    ForbiddenError,
    MaliciousURLError,
    NotFoundError,
    ValidationError,
)
from app.crud.link import link_crud
from app.db.redis import cache
from app.models.link import Link, LinkStatus
from app.utils.codes import generate_code, is_reserved
from app.utils.safety import get_screener
from app.utils.urlnorm import normalize_url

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
        existing = await link_crud.get_active_by_owner_and_destination(
            session, owner_id, destination
        )
        if existing is not None:
            return existing

    if alias is not None:
        return await _create_with_alias(session, destination, owner_id, alias)
    return await _create_with_generated_code(session, destination, owner_id)


async def _create_with_alias(
    session: AsyncSession, destination: str, owner_id: int | None, alias: str
) -> Link:
    if not _ALIAS_RE.fullmatch(alias):
        raise ValidationError("Alias must be 3–30 chars of [A-Za-z0-9_-].")
    if is_reserved(alias):
        raise AliasReservedError("That alias is reserved.")
    link = Link(code=alias, destination=destination, owner_id=owner_id, is_custom_alias=True)
    try:
        return await link_crud.add(session, link)
    except IntegrityError:
        await session.rollback()
        raise AliasTakenError("That alias is already taken.")


async def _create_with_generated_code(
    session: AsyncSession, destination: str, owner_id: int | None
) -> Link:
    settings = get_settings()
    last_error: Exception | None = None
    for _ in range(settings.code_collision_retries):
        link = Link(code=generate_code(), destination=destination, owner_id=owner_id)
        try:
            return await link_crud.add(session, link)
        except IntegrityError as exc:
            await session.rollback()
            last_error = exc
            continue
    raise RuntimeError("Could not generate a unique code") from last_error


async def list_links(
    session: AsyncSession,
    *,
    owner_id: int,
    query: str | None,
    page: int,
    page_size: int,
) -> tuple[list[Link], int]:
    return await link_crud.list_for_owner(
        session, owner_id=owner_id, query=query, page=page, page_size=page_size
    )


async def _get_owned(session: AsyncSession, link_id: int, owner_id: int) -> Link:
    link = await link_crud.get(session, link_id)
    if link is None:
        raise NotFoundError("Link not found.")
    if link.owner_id != owner_id:
        raise ForbiddenError("You do not own this link.")
    return link


async def deactivate_link(
    session: AsyncSession, redis: Redis, link_id: int, owner_id: int
) -> Link:
    link = await _get_owned(session, link_id, owner_id)
    link.status = LinkStatus.deactivated
    link.deactivated_at = datetime.now(timezone.utc)
    await session.commit()
    await session.refresh(link)
    await cache.invalidate(redis, link.code)
    return link


async def reactivate_link(
    session: AsyncSession, redis: Redis, link_id: int, owner_id: int
) -> Link:
    link = await _get_owned(session, link_id, owner_id)
    # Reuses the same row, so the code stays unique — the unique constraint on
    # Link.code was never released by deactivation, so no collision is possible.
    link.status = LinkStatus.active
    link.deactivated_at = None
    await session.commit()
    await session.refresh(link)
    # Drop any stale cache entry so the next hit re-resolves the live destination.
    await cache.invalidate(redis, link.code)
    return link


async def delete_link(
    session: AsyncSession, redis: Redis, link_id: int, owner_id: int
) -> None:
    link = await _get_owned(session, link_id, owner_id)
    code = link.code
    # Soft-stop resolving immediately; mark deactivated so the code is not recycled
    # within the retention window (spec: deactivated/deleted codes not recycled).
    link.status = LinkStatus.deactivated
    link.deactivated_at = datetime.now(timezone.utc)
    await link_crud.delete(session, link)
    await cache.invalidate(redis, code)
