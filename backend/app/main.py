from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.core.config import get_settings
from app.core.logging import log, setup_logging
from app.core.middleware import log_requests
from app.db import mongodb
from app.services import search

settings = get_settings()
setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await mongodb.connect()
    search.open_store()
    log.info("app_started", {"database": settings.mongodb_db_name, "log_level": settings.log_level})
    yield
    await mongodb.close()
    log.info("app_stopped")


app = FastAPI(title="Capstone API", lifespan=lifespan)

# Order matters: the middleware added last runs first. CORS goes outermost so
# even the 500 responses from the logging middleware carry CORS headers.
app.middleware("http")(log_requests)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
