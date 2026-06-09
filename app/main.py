import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from app.errors import AppError, RateLimitError
from app.redis_client import redis_client
from app.db import SessionLocal
from app.services.clicks import flush_clicks
from app.routers import shorten, redirect, auth, links


async def _click_flush_loop():
    while True:
        await asyncio.sleep(5)
        async with SessionLocal() as session:
            await flush_clicks(redis_client, session)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(_click_flush_loop())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(title="URL Shortener", lifespan=lifespan)


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    headers = {}
    if isinstance(exc, RateLimitError):
        headers["Retry-After"] = str(exc.retry_after)
    return JSONResponse(
        {"error": exc.code, "message": exc.message},
        status_code=exc.status_code,
        headers=headers,
    )


@app.get("/health")
async def health():
    return {"status": "ok"}


app.include_router(shorten.router)
app.include_router(auth.router)     # Task 12/13
app.include_router(links.router)    # Task 16/17
app.include_router(redirect.router)  # MUST be last: catch-all /{code}
