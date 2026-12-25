"""Chunk one cleaned Trailhead document into JSONL, ready for embedding.

usage: python scripts/chunk_document.py <cleaned_file> [output_dir]
       [--by-chapter] [--chapter "title" ...] [--not-heading "text" ...]

Rules:
- One chunk per section, with the section title prefixed to the chunk text.
- Every chunk (title + overlap + content) is at most MAX_CHARS characters.
- A section that doesn't fit is split evenly into the fewest parts that do fit
  (a 1,200-char section becomes two ~600-char parts). Each cut goes on a paragraph
  break near the even-split point if there is one, otherwise between sentences:
  never mid-sentence.
- Each part after the first repeats whole sentences from the end of the previous
  part as overlap, choosing the amount closest to OVERLAP_TARGET of the part.
  Overlap never crosses from one section into another.
- Q&A sections (FAQ): a question and its answer are never separated. Cuts go only
  between pairs, sections are split into the fewest, most even groups of pairs that
  fit, and pairs carry no overlap (each pair stands alone). A single pair may exceed
  MAX_CHARS, but only up to MAX_QA_WORDS words; a bigger pair is an error.
- --by-chapter (handbook): numbered headings ("7. paid time off") and any --chapter
  titles are chapters; other headings are sub-topics. Each chapter is chunked like one
  section, sub-topic headings kept inline, using the section rules above (never across
  chapters); cuts prefer the start of a sub-topic, then a paragraph break, then a
  sentence break. Every chunk after the first in a chapter starts with whole-sentence
  overlap (~11%). A heading is never separated from the text under it.
  --not-heading marks short lines that look like headings but aren't (a sign-off).
"""
import argparse
import json
import math
import re
import sys
from pathlib import Path

MAX_CHARS = 1000
OVERLAP_TARGET = 0.11          # 10-12% band; whole sentences win over the exact percentage
PARAGRAPH_SNAP = 0.25          # use a paragraph break within +/-25% of the even-split point
MAX_QA_WORDS = 300             # a single Q&A pair may exceed MAX_CHARS up to this many words


def is_heading(para: str) -> bool:
    return "\n" not in para and len(para) < 70 and not para.rstrip().endswith((".", ":", "?", "!"))


def split_sections(text: str) -> tuple[list[str], list[tuple[str, str]]]:
    """Return (document-level titles, [(section title, body)])."""
    doc_titles, sections, title, body = [], [], None, []
    for para in [p.strip() for p in text.strip().split("\n\n") if p.strip()]:
        if is_heading(para):
            if title is not None:
                (sections.append((title, "\n\n".join(body))) if body else doc_titles.append(title))
            title, body = para, []
        else:
            body.append(para)
    if title is not None and body:
        sections.append((title, "\n\n".join(body)))
    return doc_titles, sections


def sentence_starts(body: str) -> list[int]:
    """Offsets where a sentence begins (0 plus each position after '. ', '? ', etc.).

    The '.' of a list number ("3. inspect the item") is not a sentence end. Every new
    line also starts a sentence: a list line ("cal okafor - coo") is a complete item
    even without end punctuation.
    """
    starts = {0}
    for m in re.finditer(r"[.!?:]\s+", body):
        line_before = body[:m.start()].rsplit("\n", 1)[-1]
        if not line_before.isdigit():
            starts.add(m.end())
    starts.update(m.end() for m in re.finditer(r"\n+", body))
    # Never start right after a heading: a heading stays with the text under it.
    after_heading = lambda s: body[:s].endswith("\n\n") and is_heading(body[:s].rstrip("\n").rsplit("\n\n", 1)[-1])
    return sorted(s for s in starts if not after_heading(s))


def step_starts(body: str) -> list[int]:
    """Offsets where a numbered list step ("4. look up the proof of purchase.") begins a line."""
    return [m.start() + 1 for m in re.finditer(r"\n\d+\. ", body)]


def paragraph_starts(body: str) -> list[int]:
    """Paragraph breaks, except the one right after a heading (a heading stays with its text)."""
    starts = []
    for m in re.finditer(r"\n\n", body):
        prev_para = body[:m.start()].rsplit("\n\n", 1)[-1]
        if not is_heading(prev_para):
            starts.append(m.end())
    return starts


def choose_cuts(body: str, parts: int, use_paragraphs: bool = True,
                preferred: list[int] | None = None) -> list[int]:
    """Cut points for `parts` even parts: a preferred point (sub-topic start) if one is
    near the even-split point, else a paragraph break, else the start of a numbered
    list step, else a sentence break."""
    size = len(body) / parts
    paras, steps, sents = paragraph_starts(body), step_starts(body), sentence_starts(body)[1:]
    cuts = []
    for k in range(1, parts):
        target = size * k
        near = lambda pts: [p for p in pts if abs(p - target) <= size * PARAGRAPH_SNAP]
        pool = (near(preferred or []) or near(paras) or near(steps)) if use_paragraphs else []
        cuts.append(min(pool or sents, key=lambda c: abs(c - target)))
    return sorted(set(cuts))


def overlap_start(body: str, prev_start: int, cut: int, part_len: int) -> int:
    """Start of the whole-sentence overlap before `cut`, closest to OVERLAP_TARGET * part_len."""
    candidates = [s for s in sentence_starts(body) if prev_start <= s < cut]
    return min(candidates, key=lambda s: abs((cut - s) - OVERLAP_TARGET * part_len))


def split_section(title: str, body: str, preferred: list[int] | None = None) -> list[tuple[str, int, int]]:
    """Return [(chunk content, overlap_chars, start offset of new content)] for one section."""
    budget = MAX_CHARS - len(title) - 2                # room left after "title\n\n"
    if len(body) <= budget:
        return [(body, 0, 0)]
    parts = math.ceil(len(body) / budget)
    while True:
        # Prefer sub-topic / paragraph-break cuts; if they come out too uneven to fit,
        # try sentence-break cuts at the same part count before adding another part.
        for use_paragraphs in (True, False):
            bounds = [0, *choose_cuts(body, parts, use_paragraphs, preferred), len(body)]
            pieces = []
            for i in range(len(bounds) - 1):
                start, end = bounds[i], bounds[i + 1]
                ov = start if i == 0 else overlap_start(body, bounds[i - 1], start, end - start)
                pieces.append((body[ov:end].strip(), start - ov, start))
            if all(len(p) <= budget for p, _, _ in pieces):
                return pieces
        parts += 1
        if parts > len(sentence_starts(body)):
            raise SystemExit(f"cannot split {title!r} into {MAX_CHARS}-char chunks without cutting a sentence")


def qa_units(body: str) -> list[str] | None:
    """Group a section into units: each question with its answer; other paragraphs alone.

    Returns None if the section has no Q&A, so the regular splitter is used.
    """
    paras = body.split("\n\n")
    if not any(p.startswith("q: ") for p in paras):
        return None
    units, i = [], 0
    while i < len(paras):
        if paras[i].startswith("q: ") and i + 1 < len(paras) and paras[i + 1].startswith("a: "):
            units.append(f"{paras[i]}\n\n{paras[i + 1]}")
            i += 2
        else:
            units.append(paras[i])
            i += 1
    return units


def group_units(units: list[str], budget: int) -> list[str]:
    """Split units into the fewest contiguous groups that fit, as evenly as possible.

    A group over budget is allowed only if it is a single unit of at most MAX_QA_WORDS words.
    """
    for unit in units:
        if len(unit) > budget and len(unit.split()) > MAX_QA_WORDS:
            raise SystemExit(f"q&a pair over {MAX_QA_WORDS} words: {unit[:60]!r}")
    joined = lambda us: "\n\n".join(us)
    fits = lambda us: len(joined(us)) <= budget or len(us) == 1

    n = len(units)
    # best[i] = (groups, largest group size, cuts) for units[:i]; fewest groups, then most even.
    best = {0: (0, 0, [])}
    for end in range(1, n + 1):
        options = []
        for start in range(end):
            if start in best and fits(units[start:end]):
                g, biggest, cuts = best[start]
                options.append((g + 1, max(biggest, len(joined(units[start:end]))), cuts + [start]))
        best[end] = min(options)
    cuts = best[n][2] + [n]
    return [joined(units[cuts[i]:cuts[i + 1]]) for i in range(len(cuts) - 1)]


def split_chapters(text: str, extra_chapters: set[str], not_headings: set[str]) -> list[dict]:
    """[{"title", "units": [(sub-topic heading or None, body)]}], in document order."""
    chapters, sub, body = [], None, []

    def flush():
        if chapters and body:
            chapters[-1]["units"].append((sub, "\n\n".join(body)))

    for para in [p.strip() for p in text.strip().split("\n\n") if p.strip()]:
        heading = (is_heading(para) or para in extra_chapters) and para not in not_headings
        if heading and (not chapters or re.match(r"\d+\. ", para) or para in extra_chapters):
            flush()
            chapters.append({"title": para, "units": []})
            sub, body = None, []
        elif heading:
            flush()
            sub, body = para, []
        else:
            body.append(para)
    flush()
    return chapters


def chunk_chapter(chapter: dict) -> list[dict]:
    """Chunk a whole chapter like one section, with its sub-topic headings kept inline.

    Uses the section rules (fewest even parts, whole-sentence overlap ~11%, size cap);
    cuts prefer the start of a sub-topic, then a paragraph break, then a sentence break.
    """
    title = chapter["title"]
    texts, heading_at = [], []                          # heading_at: (offset, sub-topic)
    offset = 0
    for sub, body in chapter["units"]:
        text = f"{sub}\n\n{body}" if sub else body
        if sub:
            heading_at.append((offset, sub))
        texts.append(text)
        offset += len(text) + 2
    body = "\n\n".join(texts)
    preferred = [o for o, _ in heading_at if o > 0]

    chunks = []
    for content, overlap, new_start in split_section(title, body, preferred):
        new_end = new_start + len(content) - overlap
        active = [sub for o, sub in heading_at if o <= new_start][-1:]   # sub-topic continuing into this chunk
        inside = [sub for o, sub in heading_at if new_start < o < new_end]
        chunks.append({
            "text": f"{title}\n\n{content}",
            "overlap_chars": overlap,
            "subsections": list(dict.fromkeys(active + inside)),
        })
    return chunks


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("out_dir", nargs="?", default="trailhead-chunks")
    ap.add_argument("--by-chapter", action="store_true")
    ap.add_argument("--chapter", action="append", default=[])
    ap.add_argument("--not-heading", action="append", default=[])
    args = ap.parse_args()
    src, out_dir = Path(args.src), Path(args.out_dir)
    out_dir.mkdir(exist_ok=True)
    text = src.read_text(encoding="utf-8")

    if args.by_chapter:
        records = []
        chapters = split_chapters(text, set(args.chapter), set(args.not_heading))
        for c_idx, chapter in enumerate(chapters, start=1):
            chunks = chunk_chapter(chapter)
            for p_idx, ch in enumerate(chunks, start=1):
                records.append({
                    "id": f"{src.stem}-s{c_idx:02d}-p{p_idx}",
                    "source": src.name,
                    "doc_title": chapters[0]["title"],
                    "section": chapter["title"],
                    "subsections": ch["subsections"],
                    "section_index": c_idx,
                    "part": p_idx,
                    "parts": len(chunks),
                    "overlap_chars": ch["overlap_chars"],
                    "char_count": len(ch["text"]),
                    "text": ch["text"],
                })
        write_records(src, out_dir, records, len(chapters), "chapters")
        return

    doc_titles, sections = split_sections(text)

    records = []
    for s_idx, (title, body) in enumerate(sections, start=1):
        units = qa_units(body)
        if units is None:
            pieces = [(content, ov) for content, ov, _ in split_section(title, body)]
        else:
            pieces = [(group, 0) for group in group_units(units, MAX_CHARS - len(title) - 2)]
        for p_idx, (content, overlap) in enumerate(pieces, start=1):
            text = f"{title}\n\n{content}"
            records.append({
                "id": f"{src.stem}-s{s_idx:02d}-p{p_idx}",
                "source": src.name,
                "doc_title": " | ".join(doc_titles),
                "section": title,
                "section_index": s_idx,
                "part": p_idx,
                "parts": len(pieces),
                "overlap_chars": overlap,
                "char_count": len(text),
                "text": text,
            })

    write_records(src, out_dir, records, len(sections), "sections")


def write_records(src: Path, out_dir: Path, records: list[dict], n_groups: int, kind: str) -> None:
    out = out_dir / f"{src.stem}.jsonl"
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"{src.name}: {n_groups} {kind} -> {len(records)} chunks -> {out}")


if __name__ == "__main__":
    main()
