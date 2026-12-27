"""Semantic search over the ingested Trailhead corpus.

Uses the Chroma store built by scripts/ingest_chroma.py. The collection remembers
its embedding function (all-MiniLM-L6-v2), so a query is embedded exactly the
same way the chunks were.
"""
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import log

_collection = None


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
    _collection.query(query_texts=["warm up"], n_results=1)  # load the embedding model now, not on the first user
    log.info("search_store_opened", {"collection": settings.chroma_collection, "chunks": _collection.count()})


def is_ready() -> bool:
    return _collection is not None


def search(query: str, top_k: int) -> list[dict]:
    if _collection is None:
        raise RuntimeError("vector store is not open")
    r = _collection.query(query_texts=[query], n_results=top_k, include=["documents", "metadatas", "distances"])
    return [
        {
            "id": chunk_id,
            "source": meta["source"],
            "section": meta["section"],
            "part": meta["part"],
            "parts": meta["parts"],
            "distance": round(distance, 4),
            "text": text,
        }
        for chunk_id, text, meta, distance in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])
    ]
