"""AWS Lambda entrypoints for periodic click-flush and DB migrations.

- handler: invoked by EventBridge on a schedule; runs one flush_clicks tick.
- migrate: invoked once (manually / by CI) to apply alembic migrations.

Both bridge the app's async code into Lambda's sync handler via asyncio.run.
"""
import asyncio
import subprocess

from app.db.redis.client import redis_client
from app.db.postgres.session import SessionLocal
from app.services.click_service import flush_clicks


async def _flush_once() -> int:
    async with SessionLocal() as session:
        return await flush_clicks(redis_client, session)


def handler(event, context):
    """EventBridge-triggered: flush buffered clicks from Redis to Postgres once."""
    flushed = asyncio.run(_flush_once())
    return {"flushed": flushed}


def migrate(event, context):
    """One-off: apply database migrations. ALEMBIC_DATABASE_URL is set from SSM env."""
    result = subprocess.run(
        ["alembic", "upgrade", "head"],
        check=True,
        capture_output=True,
        text=True,
    )
    return {"migrated": result.returncode == 0}
