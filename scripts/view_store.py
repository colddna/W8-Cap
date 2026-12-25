"""Look inside the local Chroma store.

usage (from the project folder):
  .venv-ingest\\Scripts\\python.exe scripts\\view_store.py                 count per document
  .venv-ingest\\Scripts\\python.exe scripts\\view_store.py list [source]   every chunk id and section
  .venv-ingest\\Scripts\\python.exe scripts\\view_store.py show <id>       one chunk's full text and metadata
  .venv-ingest\\Scripts\\python.exe scripts\\view_store.py search "question" [n]   closest chunks
  .venv-ingest\\Scripts\\python.exe scripts\\view_store.py search          keep asking questions
"""
import sys
from collections import Counter
from pathlib import Path

import chromadb

STORE = Path(__file__).resolve().parent.parent / "chroma_store"
collection = chromadb.PersistentClient(path=str(STORE)).get_collection("trailhead")


def count() -> None:
    metas = collection.get(include=["metadatas"])["metadatas"]
    print(f"Chunks in store: {collection.count()}")
    for source, n in Counter(m["source"] for m in metas).most_common():
        print(f"  {source}: {n}")


def list_chunks(source: str | None) -> None:
    r = collection.get(include=["metadatas"])
    rows = sorted(zip(r["ids"], r["metadatas"]), key=lambda x: (x[1]["source"], x[1]["section_index"], x[1]["part"]))
    for chunk_id, m in rows:
        if source and source not in m["source"]:
            continue
        print(f"{chunk_id:40} {m['char_count']:5} chars  {m['section']}  (part {m['part']}/{m['parts']})")


def show(chunk_id: str) -> None:
    r = collection.get(ids=[chunk_id], include=["metadatas", "documents"])
    if not r["ids"]:
        sys.exit(f"no chunk with id {chunk_id!r} (try: list)")
    for key, value in sorted(r["metadatas"][0].items()):
        print(f"{key}: {value}")
    print("-" * 60)
    print(r["documents"][0])


def search(question: str, n: int) -> None:
    r = collection.query(query_texts=[question], n_results=n)
    for rank, (chunk_id, doc, dist) in enumerate(zip(r["ids"][0], r["documents"][0], r["distances"][0]), 1):
        print(f"#{rank}  {chunk_id}  (distance {dist:.3f}, lower = closer)")
        print(doc)
        print("-" * 60)


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        count()
    elif args[0] == "list":
        list_chunks(args[1] if len(args) > 1 else None)
    elif args[0] == "show" and len(args) == 2:
        show(args[1])
    elif args[0] == "search" and len(args) >= 2:
        search(args[1], int(args[2]) if len(args) > 2 else 3)
    elif args[0] == "search":
        print("Type a question and press Enter. Blank line or Ctrl+C to quit.")
        try:
            while question := input("\nquestion> ").strip():
                search(question, 3)
        except (KeyboardInterrupt, EOFError):
            pass
    else:
        sys.exit(__doc__)
