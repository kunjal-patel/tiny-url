from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.postgres.session import get_postgres_db
from app.core.config import get_settings
from app.core.dependencies import optional_user, get_limiter, client_ip
from app.schemas.link import ShortenRequest, LinkOut
from app.services.link_service import create_link
from app.utils.ratelimit import RateLimiter, parse_rule
from app.models.user import User

router = APIRouter(prefix="/api", tags=["shorten"])


@router.post("/shorten", response_model=LinkOut, status_code=201)
async def shorten(
    body: ShortenRequest,
    request: Request,
    session: AsyncSession = Depends(get_postgres_db),
    user: User | None = Depends(optional_user),
    limiter: RateLimiter = Depends(get_limiter),
):
    settings = get_settings()
    if user is not None:
        limit, window = parse_rule(settings.rate_limit_shorten_auth)
        await limiter.check(f"shorten:user:{user.id}", limit, window)
    else:
        limit, window = parse_rule(settings.rate_limit_shorten_anon)
        await limiter.check(f"shorten:ip:{client_ip(request)}", limit, window)

    link = await create_link(
        session,
        url=body.url,
        owner_id=user.id if user else None,
        alias=body.alias,
        new_code=body.new_code,
    )
    return _to_out(link)


def _to_out(link) -> LinkOut:
    settings = get_settings()
    return LinkOut(
        id=link.id, code=link.code,
        short_url=f"{settings.base_url}/{link.code}",
        destination=link.destination, status=link.status,
        click_count=link.click_count, created_at=link.created_at,
    )
