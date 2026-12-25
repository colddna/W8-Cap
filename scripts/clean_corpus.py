"""Plain-text sweep: strip formatting and page noise, normalize characters, lowercase.

usage: python scripts/clean_corpus.py trailhead-corpus trailhead-corpus-clean
Originals are never modified; cleaned copies go to dest_dir.
Only the prose documents are cleaned: pricing.csv is tabular data and is skipped.
"""
import re
import sys
from pathlib import Path

# The handbook's ASCII-art org chart, rewritten as plain reporting lines (same facts).
ORG_CHART = """greta lindqvist, co-founder and ceo/owner.
cal okafor, co-founder and coo (operations and fulfillment), reports to greta lindqvist.
reporting to cal okafor: priya nair (retail floor manager), rosa iglesias (customer experience lead), devon walsh (e-commerce and fulfillment lead), sam whitfield (buyer / inventory manager), lewis tran (repair tech), hana kim (marketing and community) and nadia foster (bookkeeper, part-time).
floor sales associates, including brett castellano (senior sales associate), report to priya nair.
fulfillment / warehouse staff report to devon walsh."""

CHAR_MAP = {
    "\u2014": " - ",   # em dash
    "\u2013": "-",     # en dash (ranges like 9:00-6:00)
    "\u00b7": ",",     # middle dot used as a separator
    "\u00b0": " degree",
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2026": "...", "\u00a0": " ", "\u200b": "", "\ufeff": "",
}


def normalize_chars(text: str) -> str:
    for src, dst in CHAR_MAP.items():
        text = text.replace(src, dst)
    leftover = sorted({c for c in text if ord(c) > 127})
    if leftover:
        raise SystemExit(f"unmapped non-ascii characters: {[f'U+{ord(c):04X}' for c in leftover]}")
    return text


def strip_markdown(text: str) -> str:
    # Code fences: the only one is the org chart; replace the whole block.
    text = re.sub(r"```.*?```", ORG_CHART, text, flags=re.S)
    out = []
    for line in text.split("\n"):
        s = line.strip()
        if re.fullmatch(r"([-*_]\s*){3,}", s):           # horizontal rule
            continue
        if re.fullmatch(r"\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?", s):  # table separator row
            continue
        if s.startswith("|") and s.endswith("|"):         # table row -> "a, b"
            s = ", ".join(c.strip() for c in s.strip("|").split("|"))
        s = re.sub(r"^#{1,6}\s+", "", s)                  # heading markers
        s = re.sub(r"^>\s?", "", s)                       # blockquote
        s = re.sub(r"^[-*+]\s+", "", s)                   # bullet markers (numbers kept: step order matters)
        s = re.sub(r"^\[[ xX]?\]\s*", "", s)              # checklist boxes "[ ]"
        s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)            # bold
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", s)  # italics
        out.append(s)
    return "\n".join(out)


def strip_page_noise(text: str) -> str:
    """Remove page-break artifacts from the paginated .txt policy."""
    lines = text.split("\n")
    header = "trailhead supply co. - confidential"
    out, seen_header = [], False
    for line in lines:
        s = re.sub(r"\s+", " ", line).strip()  # em-dash replacement can leave double spaces
        if re.fullmatch(r"page \d+ of \d+", s, flags=re.I):
            continue
        if s.lower() == header:
            if seen_header:
                continue                                   # keep the first header only
            seen_header = True
        if re.search(r"\(continued\)$", s, flags=re.I):    # heading repeated after a page break
            continue
        out.append(line)
    return "\n".join(out)


# Contact-line footer at the end of the handbook (company address, phone, email, site).
FOOTER = re.compile(r"^trailhead supply co\., 214 pine street.*$", re.I | re.M)


def strip_footer(text: str) -> str:
    return FOOTER.sub("", text)


def tidy_whitespace(text: str) -> str:
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text)                 # at most one blank line
    text = re.sub(r" ([,.;:])", r"\1", text)               # space before punctuation from replacements
    return text.strip() + "\n"


def clean(path: Path) -> str:
    text = path.read_text(encoding="utf-8").replace("\r\n", "\n")
    text = normalize_chars(text)
    if path.suffix == ".md":
        text = strip_markdown(text)
    text = strip_page_noise(text)
    text = tidy_whitespace(text)
    text = strip_footer(text)
    return tidy_whitespace(text).lower()


def main() -> None:
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(exist_ok=True)
    for path in sorted(src.iterdir()):
        if not path.is_file() or path.suffix not in (".md", ".txt"):
            continue
        name = path.stem + ".txt"
        (dst / name).write_text(clean(path), encoding="utf-8", newline="\n")
        print(f"{path.name} -> {name}")


if __name__ == "__main__":
    main()
