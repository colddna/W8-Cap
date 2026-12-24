from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db import mongodb

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> JSONResponse:
    try:
        await mongodb.ping()
        database = "connected"
    except Exception as exc:  # report any connectivity failure instead of crashing
        database = f"error: {type(exc).__name__}"

    healthy = database == "connected"
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "degraded", "api": "ok", "database": database},
    )
