import asyncio
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.core.config import get_settings, validate_security_config
from app.core.exceptions import register_exception_handlers
from app.db.redis.client import redis_client
from app.db.postgres.session import SessionLocal
from app.services.click_service import flush_clicks, flush_clicks_safe
from app.api.router import router as api_router
from app.api.v1.endpoints import redirect


async def _flush_once() -> int:
    async with SessionLocal() as session:
        return await flush_clicks(redis_client, session)


async def _click_flush_loop():
    # asyncio.CancelledError must propagate to stop the loop on shutdown;
    # every other error is swallowed per-tick so one failure can't kill it.
    while True:
        await asyncio.sleep(5)
        await flush_clicks_safe(_flush_once)


def run_background_flush() -> bool:
    """Whether to run the in-process periodic flush loop.

    Disabled under Lambda (RUN_BACKGROUND_FLUSH=0) because Lambda freezes the
    execution environment between invocations; the flush runs as a separate
    EventBridge-scheduled function instead. Defaults to enabled for uvicorn/ECS.
    """
    return os.getenv("RUN_BACKGROUND_FLUSH", "1") != "0"


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_security_config(get_settings())
    task = None
    if run_background_flush():
        task = asyncio.create_task(_click_flush_loop())
    try:
        yield
    finally:
        if task is not None:
            task.cancel()


app = FastAPI(title="URL Shortener", lifespan=lifespan)

register_exception_handlers(app)


@app.get("/health")
async def health():
    return {"status": "ok"}


app.include_router(api_router)
# Redirect catch-all (/{code}) MUST be registered last so /api routes match first.
app.include_router(redirect.router)
