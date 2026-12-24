import time
import traceback

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.logging import log


async def log_requests(request: Request, call_next):
    """Log the start and end of every request: method, route, status and duration.

    Only the path is logged: never the query string, headers or body, which can carry secrets.
    """
    start = time.perf_counter()
    details = {"method": request.method, "route": request.url.path}
    log.info("request_start", details)

    try:
        response = await call_next(request)
    except Exception as exc:
        log.error("request_failed", {**details, "error": type(exc).__name__, "message": str(exc)[:300]})
        log.debug("request_failed_trace", {"trace": traceback.format_exc()})
        response = JSONResponse(status_code=500, content={"detail": "Internal Server Error"})

    ms = round((time.perf_counter() - start) * 1000, 1)
    log.info("request_done", {**details, "status": response.status_code, "ms": ms})
    return response
