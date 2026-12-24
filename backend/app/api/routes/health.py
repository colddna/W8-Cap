from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.core.logging import log
from app.db import mongodb

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> JSONResponse:
    try:
        await mongodb.ping()
        database = "connected"
    except Exception as exc:  # report any connectivity failure instead of crashing
        database = f"error: {type(exc).__name__}"
        # Error type and message only: never the connection string.
        log.warn("db_ping_failed", {"error": type(exc).__name__, "message": str(exc)[:300]})

    # Noisy line used to prove the dev/prod split: visible at debug, silent in prod (info).
    log.debug("health_checked", {"database": database})

    healthy = database == "connected"
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={"status": "ok" if healthy else "degraded", "api": "ok", "database": database},
    )
