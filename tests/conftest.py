import os

import pytest
import fakeredis.aioredis
from httpx import AsyncClient, ASGITransport
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine, AsyncSession
from app.db.postgres.session import Base, get_postgres_db
from app.db.redis.client import get_redis
from app.main import app

# CI overrides this via TEST_DATABASE_URL (its Postgres listens on 5432);
# local dev keeps the 5433 default from docker-compose port remap.
TEST_DB_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5433/urlshortener_test",
)


@pytest.fixture
async def engine():
    # FUNCTION-scoped on purpose (see plan Environment Notes): engine, session,
    # and test must share one event loop or asyncpg raises "different loop".
    eng = create_async_engine(TEST_DB_URL, pool_pre_ping=True)
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest.fixture
async def session(engine) -> AsyncSession:
    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    async with maker() as s:
        yield s


@pytest.fixture
async def fake_redis():
    client = fakeredis.aioredis.FakeRedis(decode_responses=True)
    yield client
    await client.flushall()


@pytest.fixture
async def client(engine, fake_redis):
    maker = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def _override_session():
        async with maker() as s:
            yield s

    async def _override_redis():
        return fake_redis

    app.dependency_overrides[get_postgres_db] = _override_session
    app.dependency_overrides[get_redis] = _override_redis
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()
