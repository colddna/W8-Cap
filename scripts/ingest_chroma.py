"""Embed every chunk in trailhead-chunks/ and load it into a local, persistent Chroma store.

usage (from the project root, with the ingestion environment):
    .venv-ingest/Scripts/python scripts/ingest_chroma.py

- Store: chroma_store/ in the project, saved to disk (survives after the script ends).
- Embeddings: Chroma's built-in default model, all-MiniLM-L6-v2 (384 dimensions),
  run locally. No account or API key. Queries must be embedded with the same model.
- Each vector is stored with its chunk text and metadata, under the chunk's id.
- Re-runnable: the collection is rebuilt from scratch, so chunks are never duplicated.
- Fails loudly (exit code 1) if any count check doesn't match.
"""
import json
import math
import sys
from pathlib import Path

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

ROOT = Path(__file__).resolve().parent.parent
CHUNKS_DIR = ROOT / "trailhead-chunks"
STORE_DIR = ROOT / "chroma_store"
COLLECTION = "trailhead"
EXPECTED_DIM = 384


def fail(message: str) -> None:
    print(f"FAILED: {message}")
    sys.exit(1)


def load_chunks() -> list[dict]:
    chunks = []
    for path in sorted(CHUNKS_DIR.glob("*.jsonl")):
        lines = [l for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
        chunks += [json.loads(l) for l in lines]
        print(f"  {path.name}: {len(lines)} chunks")
    ids = [c["id"] for c in chunks]
    if len(set(ids)) != len(ids):
        fail("duplicate chunk ids")
    return chunks


def metadata(chunk: dict) -> dict:
    """Chroma metadata must be flat str/int/float/bool values."""
    return {
        "source": chunk["source"],
        "doc_title": chunk["doc_title"],
        "section": chunk["section"],
        "subsections": " | ".join(chunk.get("subsections", [])),
        "section_index": chunk["section_index"],
        "part": chunk["part"],
        "parts": chunk["parts"],
        "overlap_chars": chunk["overlap_chars"],
        "char_count": chunk["char_count"],
    }


def main() -> None:
    print("1. reading chunks")
    chunks = load_chunks()
    texts = [c["text"] for c in chunks]
    print(f"   chunks in: {len(chunks)}")

    print("2. embedding (all-MiniLM-L6-v2, local)")
    embed = DefaultEmbeddingFunction()
    vectors = embed(texts)
    print(f"   vectors out: {len(vectors)}")
    if len(vectors) != len(chunks):
        fail(f"{len(chunks)} chunks in but {len(vectors)} vectors out")
    bad = [c["id"] for c, v in zip(chunks, vectors)
           if len(v) != EXPECTED_DIM or not all(math.isfinite(float(x)) for x in v)]
    if bad:
        fail(f"{len(bad)} vectors have the wrong size or invalid numbers: {bad[:5]}")

    print(f"3. loading into Chroma at {STORE_DIR.relative_to(ROOT)}/")
    client = chromadb.PersistentClient(path=str(STORE_DIR))
    if COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)            # rebuild, never duplicate
    collection = client.create_collection(
        COLLECTION,
        embedding_function=embed,                       # same model embeds queries later
        metadata={"hnsw:space": "cosine"},
    )
    collection.add(
        ids=[c["id"] for c in chunks],
        embeddings=vectors,
        documents=texts,
        metadatas=[metadata(c) for c in chunks],
    )
    stored = collection.count()
    print(f"   count in store: {stored}")
    if stored != len(chunks):
        fail(f"store holds {stored}, expected {len(chunks)}")

    print("4. reopening the store from disk in a fresh client")
    del collection, client
    reopened = chromadb.PersistentClient(path=str(STORE_DIR)).get_collection(COLLECTION)
    after = reopened.count()
    sample = reopened.get(ids=[chunks[0]["id"]], include=["documents", "metadatas", "embeddings"])
    print(f"   count after reopening: {after}")
    if after != len(chunks):
        fail(f"after reopening the store holds {after}, expected {len(chunks)}")
    if sample["documents"][0] != texts[0] or len(sample["embeddings"][0]) != EXPECTED_DIM:
        fail("stored text or vector does not match what was loaded")
    print(f"   sample {sample['ids'][0]}: text and {EXPECTED_DIM}-dim vector intact")

    print(f"\nOK: {len(chunks)} chunks -> {len(vectors)} vectors -> {after} stored in '{COLLECTION}'")


if __name__ == "__main__":
    main()
