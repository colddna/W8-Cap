"""Chunk clean Markdown files into JSONL, ready for scripts/ingest_chroma.py.

usage (from the project root, with the ingestion environment):
    .venv-ingest/Scripts/python scripts/chunk_markdown.py mccd-corpus-clean mccd-chunks

- Chunks never cross a heading. Each starts with its document title and heading path,
  so it makes sense on its own.
- At most MAX_CHARS characters AND MAX_TOKENS tokens: the embedding model ignores
  everything past 256 tokens, and lines of numbers use far more tokens than prose.
- A section that is too long is split into even parts, between paragraphs or list items;
  a paragraph is only split (between sentences) if it is too long by itself. A single
  sentence over the limit is cut at a semicolon or comma.
- Parts after the first repeat the last sentence or so of the previous part, except
  after a list item or table row, which stands alone.
- Each salary-table row (a pay range, or a position and its range) is its own chunk:
  many rows in one chunk blur together and a search for one job title misses it.
- A position's row also lists its pay. "embed_text" leaves the pay out, so the chunk is
  found by job title (seven dollar figures would drown it out) but still returns the pay.
  A pay range's row is embedded the same way, by its range number.
- A "such as the following:" line is repeated at the top of every part of its list.
"""
import json
import re
import sys
from pathlib import Path

from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

MAX_CHARS, MAX_TOKENS, MAX_OVERLAP, MAX_LEAD_IN = 1000, 250, 160, 200

_ef = ONNXMiniLM_L6_V2()
_ef._download_model_if_not_exists()
_tok = _ef.tokenizer
_tok.no_truncation()
_tok.no_padding()
ITEM = re.compile(r"- |\(?(\d{1,2}|[A-Za-z]|[ivx]{1,4})[.)] ")


TABLE_ROW = re.compile(r"- (Range \d+: step|.+: (Exempt, )?Range \d+\. (Monthly|Annual) pay )")

JOB_PAY = re.compile(r"(: (?:Exempt, )?Range \d+\. (?:Monthly|Annual) pay ).*")

RANGE_PAY = re.compile(r"(\n\nRange \d+): step .*")


def tokens(text: str) -> int:
    return len(_tok.encode(text).ids)


def fits(text: str) -> bool:
    return len(text) <= MAX_CHARS and tokens(text) <= MAX_TOKENS


def sentences(text: str) -> list[str]:
    """Split after . ? ! ; before a capital or quote, but not after abbreviations or list numbers."""
    parts = re.split(r"(?<=[.?!;])\s+(?=[A-Z\"(])", text)
    out = []
    for p in parts:
        if out and re.search(r"(\b(Code|Regs|Cal|Gov|Ed|tit|No|Sec|e\.g|i\.e|U\.S\.C|C\.F\.R|Dr|Mr|Ms|[A-Z]|\d{1,2})\.)$", out[-1]):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


def clauses(sentence: str, ok) -> list[str]:
    """Last resort for one very long legal sentence: cut after a semicolon, else after a comma."""
    for mark in (";", ","):
        pieces = re.split(rf"(?<={mark})\s+", sentence)
        out = [pieces[0]]
        for p in pieces[1:]:
            if len(out[-1]) + len(p) < MAX_CHARS // 2:
                out[-1] += " " + p
            else:
                out.append(p)
        if all(ok(p) for p in out):
            return out
    raise SystemExit(f"cannot split: {sentence[:80]!r}")


def sections(md: str) -> tuple[str, list[tuple[list[str], list[str]]]]:
    """(document title, [(heading path, blocks)])"""
    title, path, out = "", [], []
    for line in md.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"(#+) (.+)", line)
        if m and len(m[1]) == 1:
            title = m[2]
            out.append(([], []))
        elif m:
            depth = len(m[1]) - 2
            path = [*path[:depth], m[2]]
            out.append((path, []))
        else:
            out[-1][1].append(line)
    return title, [(p, b) for p, b in out if b]


def split(head: str, blocks: list[str]) -> list[tuple[str, int]]:
    """[(body, overlap chars)] with head + body inside the limits."""
    ok = lambda body: fits(f"{head}\n\n{body}")
    whole = "\n".join(blocks)
    if ok(whole):
        return [(whole, 0)]

    units: list[tuple[str, str]] = []                          # (text, lead-in line of its list)
    lead = ""
    for b in blocks:
        item = bool(ITEM.match(b))
        if not item:
            lead = b if b.endswith(":") and len(b) <= MAX_LEAD_IN else ""
        pieces = [b] if ok("x" * MAX_OVERLAP + "\n" + b) else sentences(b)
        for p in pieces:                                      # a single sentence over the limit: cut at ; or ,
            units += [(q, lead if item else "") for q in ([p] if ok(p) else clauses(p, ok))]

    size = len(whole)
    parts = max(2, -(-size // (MAX_CHARS - len(head) - 2)))
    while True:
        target, chunks, cur, overlap, done = size / parts, [], [], 0, 0
        for i, (text, lead) in enumerate(units):
            # Close a part when it is full, or when it has reached its even share.
            full = cur and not ok("\n".join([*cur, text]))
            share = cur and done + len(text) / 2 > target * (len(chunks) + 1) and len(chunks) + 1 < parts
            orphan = cur and cur[-1].endswith(":") and not full   # keep "the following:" with its list
            if full or (share and not orphan):
                carry = []
                if full and cur[-1].endswith(":") and len(cur) > 1 and cur[-1] != lead:
                    carry, cur = [cur[-1]], cur[:-1]
                chunks.append(("\n".join(cur), overlap))
                prev = units[i - 1][0]
                repeat = ""
                if not carry and lead and lead != text:
                    repeat = lead
                elif not carry and not ITEM.match(text) and not ITEM.match(prev):
                    last = sentences(prev)[-1]
                    repeat = last if len(last) <= MAX_OVERLAP else ""
                if repeat and not ok(f"{repeat}\n{text}"):
                    repeat = ""
                overlap = len(repeat)
                cur = [*carry, *([repeat] if repeat else [])]
            cur.append(text)
            done += len(text) + 1
        chunks.append(("\n".join(cur), overlap))
        if all(ok(c) for c, _ in chunks):
            return chunks
        parts += 1
        if parts > len(units) + 1:
            raise SystemExit(f"cannot fit {head!r} without cutting a sentence")


def plain(body: str) -> str:
    return re.sub(r"^- ", "", body, flags=re.M)


def main() -> None:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(exist_ok=True)
    for path in sorted(src.glob("*.md")):
        title, secs = sections(path.read_text(encoding="utf-8"))
        records = []
        for s_idx, (heads, blocks) in enumerate(secs, start=1):
            head = " > ".join([title, *heads])
            rows = [b for b in blocks if TABLE_ROW.match(b)]
            prose = [b for b in blocks if not TABLE_ROW.match(b)]
            pieces = (split(head, prose) if prose else []) + [(r, 0) for r in rows]
            for p_idx, (body, overlap) in enumerate(pieces, start=1):
                text = f"{head}\n\n{plain(body)}"
                record = {
                    "id": f"{path.stem}-s{s_idx:03d}-p{p_idx}", "source": path.name, "doc_title": title,
                    "section": heads[0] if heads else title, "subsections": heads[1:],
                    "section_index": s_idx, "part": p_idx, "parts": len(pieces),
                    "overlap_chars": overlap, "char_count": len(text), "text": text,
                }
                if JOB_PAY.search(text):
                    record["embed_text"] = JOB_PAY.sub(r"\1", text)
                elif RANGE_PAY.search(text):
                    record["embed_text"] = RANGE_PAY.sub(r"\1 pay for each step", text)
                records.append(record)
        with (dst / f"{path.stem}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
            f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        print(f"{path.name}: {len(secs)} sections -> {len(records)} chunks")


if __name__ == "__main__":
    main()
