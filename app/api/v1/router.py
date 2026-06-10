from fastapi import APIRouter
from app.api.v1.endpoints import auth, links, shorten

# Endpoint routers carry their own full path prefixes (/api, /api/auth,
# /api/links), so this aggregator adds no extra prefix. The redirect catch-all
# (/{code}) is mounted last in main.py so it never shadows /api routes.
router = APIRouter()
router.include_router(shorten.router)
router.include_router(auth.router)
router.include_router(links.router)
