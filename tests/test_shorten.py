import pytest
from app.models import User
from app.core.security import hash_password
from app.services.link_service import create_link
from app.core.exceptions import ValidationError, MaliciousURLError, AliasTakenError


async def _make_user(session, email="svc@example.com") -> int:
    user = User(email=email, password_hash=hash_password("Sup3rStr0ng!"))
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user.id


@pytest.mark.asyncio
async def test_create_link_persists_and_returns_code(session):
    link = await create_link(session, url="example.com/x", owner_id=None)
    assert link.code and len(link.code) == 7
    assert link.destination == "https://example.com/x"
    assert link.owner_id is None


@pytest.mark.asyncio
async def test_create_link_rejects_invalid_url(session):
    with pytest.raises(ValidationError):
        await create_link(session, url="ftp://host", owner_id=None)


@pytest.mark.asyncio
async def test_create_link_rejects_malicious(session):
    with pytest.raises(MaliciousURLError):
        await create_link(session, url="https://malware.test/x", owner_id=None)


@pytest.mark.asyncio
async def test_authenticated_dedup_returns_existing_code(session):
    owner_id = await _make_user(session, "dedup@example.com")
    a = await create_link(session, url="https://dup.example/a", owner_id=owner_id)
    b = await create_link(session, url="https://dup.example/a", owner_id=owner_id)
    assert a.code == b.code  # dedup on by default


@pytest.mark.asyncio
async def test_anonymous_no_dedup(session):
    a = await create_link(session, url="https://dup.example/a", owner_id=None)
    b = await create_link(session, url="https://dup.example/a", owner_id=None)
    assert a.code != b.code


@pytest.mark.asyncio
async def test_custom_alias_taken_raises(session):
    owner_id = await _make_user(session, "alias@example.com")
    await create_link(session, url="https://x.example", owner_id=owner_id, alias="myalias")
    with pytest.raises(AliasTakenError):
        await create_link(session, url="https://y.example", owner_id=owner_id, alias="myalias")
