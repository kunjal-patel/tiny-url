from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from app.errors import AppError, RateLimitError
from app.routers import shorten, redirect, auth, links


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield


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
