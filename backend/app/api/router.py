from fastapi import APIRouter

from app.api.routes import health

api_router = APIRouter(prefix="/api")
api_router.include_router(health.router)
# Register future resource routers here, e.g.:
# api_router.include_router(items.router, prefix="/items")
