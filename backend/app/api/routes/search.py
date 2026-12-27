from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, StringConstraints

from app.core.logging import log
from app.services import search as search_service

router = APIRouter(tags=["search"])

TOP_K = 3


class SearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Passage(BaseModel):
    id: str
    source: str
    section: str
    part: int
    parts: int
    distance: float
    text: str


class SearchResponse(BaseModel):
    query: str
    results: list[Passage]


# A plain def: FastAPI runs it in a worker thread, so the blocking Chroma call
# doesn't stall other requests.
@router.post("/search", response_model=SearchResponse)
def search(body: SearchRequest) -> SearchResponse:
    if not search_service.is_ready():
        raise HTTPException(status_code=503, detail="search is not available")
    results = search_service.search(body.query, TOP_K)
    log.info("search_done", {"query": body.query, "results": len(results)})
    return SearchResponse(query=body.query, results=results)
