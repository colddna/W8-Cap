"""Search by meaning and matching words (see hybrid_search.py) over the ingested MCCD (Merced College) documents.

Uses the Chroma store built by scripts/ingest_chroma.py. The collection remembers
its embedding function (all-MiniLM-L6-v2), so a query is embedded exactly the
same way the chunks were.
"""
from pathlib import Path
from threading import Lock

from app.core.config import get_settings
from app.core.logging import log
from app.services import hybrid_search

_collection = None
# One search at a time: each run of the embedding model needs its own working memory,
# and several at once can pass Render's 512 MB. Others wait their turn (~0.25 s each).
_one_at_a_time = Lock()


def open_store() -> None:
    """Open the vector store once at startup. If it is missing, search stays off
    and the rest of the API keeps working."""
    global _collection
    settings = get_settings()
    path = Path(settings.chroma_path)
    if not (path / "chroma.sqlite3").exists():
        log.warn("search_store_missing", {"path": str(path)})
        return

    import chromadb  # imported only when there is a store to open

    _collection = chromadb.PersistentClient(path=str(path)).get_collection(settings.chroma_collection)
    hybrid_search.search(_collection, "warm up", 1)  # load the model and word index now, not on the first user
    log.info("search_store_opened", {"collection": settings.chroma_collection, "chunks": _collection.count()})


def is_ready() -> bool:
    return _collection is not None


def search(query: str, top_k: int) -> list[dict]:
    if _collection is None:
        raise RuntimeError("vector store is not open")
    with _one_at_a_time:
        results = hybrid_search.search(_collection, query, top_k)
    return [
        {
            "id": r["id"],
            "source": r["meta"]["source"],
            "section": r["meta"]["section"],
            "subsections": r["meta"]["subsections"],
            "part": r["meta"]["part"],
            "parts": r["meta"]["parts"],
            "distance": round(r["distance"], 4),
            "text": r["text"],
        }
        for r in results
    ]
