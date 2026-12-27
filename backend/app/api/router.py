from fastapi import APIRouter

from app.api.routes import health, search

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
api_router.include_router(search.router)
# Register future resource routers here, e.g.:
# api_router.include_router(items.router, prefix="/items")
