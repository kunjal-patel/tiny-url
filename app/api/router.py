from fastapi import APIRouter
from app.api.v1.router import router as v1_router

# Top-level API aggregator. Versioned routers already encode /api in their
# endpoint prefixes, so this simply mounts them.
router = APIRouter()
router.include_router(v1_router)
