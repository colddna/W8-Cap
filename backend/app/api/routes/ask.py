from typing import Annotated

import anthropic
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, StringConstraints

from app.core.config import get_settings
from app.core.limits import QuestionLimit
from app.core.logging import log
from app.services import ask as ask_service
from app.services import search as search_service

router = APIRouter(tags=["ask"])

limit = QuestionLimit(per_minute=get_settings().ask_per_minute, per_day=get_settings().ask_per_day)


class AskRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class AskResponse(BaseModel):
    answer: str
    source: str | None  # null when the answer is "I don't know"


def _person(request: Request) -> str:
    """The visitor's address. Behind Render's proxy it is the first one in X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    return forwarded or (request.client.host if request.client else "unknown")


# A plain def: FastAPI runs it in a worker thread, so waiting for Claude doesn't stall other requests.
@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, request: Request) -> AskResponse:
    if not search_service.is_ready() or not get_settings().anthropic_api_key:
        raise HTTPException(status_code=503, detail="Answers are not available right now.")
    if message := limit.refusal(_person(request)):
        log.warn("ask_limited")
        raise HTTPException(status_code=429, detail=message)
    try:
        answer, source = ask_service.answer(body.question)
    except ask_service.Declined:
        log.warn("ask_declined")
        raise HTTPException(status_code=422, detail="That question can't be answered here.")
    except anthropic.APIError as e:
        # The error type and status only: never the message, which could hold request details.
        log.error("ask_failed", {"error": type(e).__name__, "status": getattr(e, "status_code", None)})
        raise HTTPException(status_code=502, detail="The answer service had a problem. Please try again.")
    log.info("ask_done", {"question": body.question, "answered": answer != ask_service.I_DONT_KNOW, "source": source})
    return AskResponse(answer=answer, source=source)
