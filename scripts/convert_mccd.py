"""Convert the MCCD PDFs to clean, searchable Markdown.

usage: python scripts/convert_mccd.py [--ocr-dir mccd-ocr]
Needs pymupdf (and rapidocr + onnxruntime the first time, for the contract).
mccd_corpus/*.pdf -> mccd-corpus-clean/*.md. The PDFs are never modified.

- The contract has no text layer (its letters are drawn shapes), so it is read with OCR.
  OCR takes minutes; results are kept in --ocr-dir and reused.
- Names of people, street addresses and phone numbers are left out; positions are kept.
  The script stops if a phone number or street address is still in the output.
- Removed: page numbers, running headers/footers, tables of contents, signatures.
- Bullets, curly quotes, dashes, section signs etc. become plain ASCII.
- Tables become one self-contained line per row, so a row makes sense on its own.
- Each job title's line also carries the pay for its range, copied from the pay table, so
  "what does a carpenter make" is answered by one line. Exempt pay exists only in the
  contract's 1/1/24 schedule and is labeled with that date.
- Pay cells that are blacked out on the page (ranges 11-14) still hold hidden numbers.
  They are left out on purpose.
"""
import argparse
import json
import re
import statistics
from multiprocessing import Pool
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
SRC, DST = ROOT / "mccd_corpus", ROOT / "mccd-corpus-clean"
CONTRACT = SRC / "2024_2027_contract.pdf"
OCR_DPI, OCR_WORKERS = 200, 3

CHAR_MAP = {
    "\u2014": " - ", "\u2013": "-", "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
    "\u2026": "...", "\u00a0": " ", "\u200b": "", "\ufeff": "", "\u00ad": "", "\u00ae": "",
    "\u00d7": "x", "\u00a7": "Section ", "\u2022": "- ", "\u25cf": "- ",
    "\uf0b7": "- ", "\uf09f": "- ", "\uf0a7": "- ", "\uf076": "- ",
}
MARKER = re.compile(r"(- |\(?(\d{1,2}|[A-Za-z]|[ivx]{1,4})[.)] )")
SMALL_WORDS = {"of", "and", "the", "for", "to", "in", "on", "or", "a", "an", "with", "at", "by", "from"}


def plain(text: str) -> str:
    text = re.sub(r"1\u00bd", "1 1/2", text).replace("\u00bd", "1/2")
    text = text.replace("\u00a7\u00a7", "Sections ")
    for src, dst in CHAR_MAP.items():
        text = text.replace(src, dst)
    text = re.sub(r"(?<=[\w.])(Sections? )(?=\d)", r" \1", text)     # "Ed. Code\u00a788001"
    text = re.sub(r"^(\d{1,2}\.)(?=[A-Z][a-z])", r"\1 ", text)         # "9.The"
    bad = sorted({c for c in text if ord(c) > 126 or (ord(c) < 32 and c != "\n")})
    if bad:
        raise SystemExit(f"unmapped characters {[f'U+{ord(c):04X}' for c in bad]} in {text[:80]!r}")
    return re.sub(r"[ \t]+", " ", text).strip()


def join(a: str, b: str) -> str:
    """Join wrapped lines. A line-end hyphen in these files is always a real one (two-year)."""
    return a + b if re.search(r"\w-$", a) else f"{a} {b}"


def title_case(text: str) -> bool:
    words = re.findall(r"[A-Za-z][\w'-]*", text)
    return bool(words) and words[0][0].isupper() and all(w[0].isupper() or w in SMALL_WORDS for w in words)


# ---------- rows -> paragraphs ----------

def group_rows(items: list[dict], tol: float) -> list[dict]:
    """Merge text pieces on the same baseline, left to right."""
    rows: list[list[dict]] = []
    for it in sorted(items, key=lambda i: i["y"]):
        if rows and abs(it["y"] - rows[-1][0]["y"]) < tol:
            rows[-1].append(it)
        else:
            rows.append([it])
    out = []
    for r in rows:
        r.sort(key=lambda i: i["x"])
        out.append({**r[0], "text": plain(" ".join(i["text"] for i in r)), "level": r[0].get("level", 0),
                    "rest": plain(" ".join(i.get("rest", "") for i in r))})
    return [r for r in out if r["text"]]


def to_blocks(pages: list[list[dict]], gap: float) -> list[tuple[int, str]]:
    """[(heading level or 0, text)]. A paragraph may continue onto the next page."""
    blocks: list[list] = []
    for page in pages:
        prev = None
        for r in page:
            last = blocks[-1] if blocks else None
            if r["level"]:
                if prev and prev["level"] == r["level"] and r["y"] - prev["y"] < gap and not prev["rest"]:
                    last[1] = join(last[1], r["text"])       # heading wrapped onto a second line
                else:
                    blocks.append([r["level"], r["text"]])
                if r["rest"]:
                    blocks.append([0, r["rest"]])
            elif last is None or last[0] or r.get("new"):
                blocks.append([0, r["text"]])
            elif not re.search(r"[.:;?!]$", last[1]) and (r["text"][0].islower() and not MARKER.match(r["text"]) or r.get("wrapped")):
                last[1] = join(last[1], r["text"])           # the sentence is still running
            elif MARKER.match(r["text"]):
                blocks.append([0, r["text"]])
            elif prev is None:                                # first line of a page
                done = re.search(r"[.:;?!]$", last[1])
                blocks.append([0, r["text"]]) if done else last.__setitem__(1, join(last[1], r["text"]))
            elif r["y"] - prev["y"] > gap:
                blocks.append([0, r["text"]])
            else:
                last[1] = join(last[1], r["text"])
            prev = r
    return [(lv, t) for lv, t in blocks]


def render(title: str, blocks: list[tuple[int, str]]) -> str:
    out = [f"# {title}"]
    for level, text in blocks:
        item = not level and text.startswith("- ")
        sep = "\n" if item and out[-1].startswith("- ") and "\n" not in out[-1] else "\n\n"
        out.append(("#" * level + " " if level else "") + text)
        out[-2] += sep
    return "".join(out) + "\n"


# ---------- PDFs with a text layer ----------

def pdf_rows(page, heading) -> list[dict]:
    items = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            spans = [s for s in l["spans"] if s["text"].strip()]
            if not spans:
                continue
            bold = [s for s in spans if "Bold" in s["font"] and "BoldIta" not in s["font"]]
            n = next((i for i, s in enumerate(spans) if s not in bold), len(spans))
            text = "".join(s["text"] for s in l["spans"])
            text = re.sub(r"^\s*o\s", "- ", text)             # second-level "o" bullet
            items.append({"x": l["bbox"][0], "y": l["bbox"][1], "text": text, "bold": " ".join(s["text"] for s in spans[:n]),
                          "font": spans[0]["font"], "size": spans[0]["size"], "after": " ".join(s["text"] for s in spans[n:])})
    rows = group_rows(items, 5)
    for r in rows:
        heading(r)
    return rows


def typical_gap(pages) -> float:
    d = [b["y"] - a["y"] for p in pages for a, b in zip(p, p[1:])]
    return statistics.median(d) * 1.35


def governance() -> str:
    def heading(r):
        if "Calibri-Bold" in r["font"]:
            r["level"] = 2 if r["size"] > 13.5 else 3
        elif r["font"].endswith("-Bold") and r["bold"].strip():
            r["level"] = 4
            if r["after"].strip():                            # "Board of Trustees.  Education Code ..."
                r["text"], r["rest"] = plain(r["bold"]).rstrip("."), plain(r["after"])

    doc, pages = pymupdf.open(SRC / "ParticipatoryGovernanceHandbook.pdf"), []
    for p in doc:
        if p.number < 4:                                      # cover and table of contents
            continue
        rows = [r for r in pdf_rows(p, heading) if not (r["y"] > 715 and re.fullmatch(r"\d+", r["text"]))]
        if p.number == 8:                                     # org chart drawn as boxes
            rows = [r for r in rows if not (90 < r["y"] < 240)]
            i = next(i for i, r in enumerate(rows) if "chart below" in r["text"])
            rows[i]["text"] = ("Constituency groups at Merced College: the Board of Trustees is at the top, then the "
                               "Superintendent/President. Under the Superintendent/President are the Academic Senate, MCFA, "
                               "CSEA, Classified Senate, ASMC, Management Association and MCCDPOA.")
        if p.number == 19:                                    # org chart is a picture
            i = next(i for i, r in enumerate(rows) if "chart below" in r["text"])
            rows[i + 1]["text"] += (
                " The Board of Trustees is at the top, then the President. College Council and the Educational Master Planning "
                "Committee (EMPC) are under the President. Under College Council: SAC and HR Council. Under EMPC: IMPC, SSMPC, "
                "ASMPC, Budget Committee, Technology Committee and Online Educational Technology Planning Committee. PROAC spans "
                "IMPC, SSMPC and ASMPC. In the bottom row are Instructional Council and the Health & Safety Committee.")
        pages.append(rows)
    intro = [(0, "Merced Community College District. www.mccd.edu.")]
    label = re.compile(r"(Mission/Charge|Membership|Member Terms|Meeting Schedule|Reporting Relationships|Evaluation|Resource|"
                       r"Minutes and Other Documentation|(?:Ex Officio |Voting )?Members)(?=$| [A-Z]| http)")
    blocks = []
    for level, text in to_blocks(pages, typical_gap(pages)):
        if not level and len(blocks) > 1:                     # committee charts: "Membership Members" + list
            text = re.sub(r"^Membership (?=(Ex Officio |Voting )?Members$)", "", text)
            text = label.sub(lambda m: {"Resource": "Resource members"}.get(m[1], m[1]) + ":", text, count=1) if label.match(text) else text
        blocks.append((level, text))
    return render("Merced College Participatory Governance Handbook", intro + blocks)


def injury_plan() -> str:
    noise = re.compile(r"(Review Date: July 2015.*|Revision Date: June 2022.*|Injury and Illness Prevention Plan|\d+|"
                       r"INJURY AND ILLNESS PREVENTION PROGRAM|Merced Community College District)$")

    def heading(r):
        if r["text"].startswith("The Program Administrator's responsibilities"):
            r["new"] = True
        if "Bold" not in r["font"]:
            return
        if re.match(r"\d\.0 [A-Z]", r["text"]):
            r["level"] = 2
        elif re.match(r"\d\.[1-9] [A-Z]", r["text"]):
            r["level"] = 3
        elif r["text"] in ("Orientation", "On-Site Supervisory Training", "Specific Training"):
            r["level"] = 4
        elif re.match(r"(Title|Address|Telephone):", r["text"]):
            r["new"] = True

    doc = pymupdf.open(SRC / "Injury-and-Illness-Prevention-Plan.pdf")
    pages = [[r for r in pdf_rows(p, heading) if not ((r["y"] > 670 or r["y"] < 60) and noise.match(r["text"]))]
             for p in doc if p.number > 1]
    for rows in pages:                                        # the administrator's position only: no name, address or phone
        rows[:] = [r for r in rows if not re.match(r"(Address|Telephone):", r["text"])]
        for r in rows:
            r["text"] = re.sub(r"^Title: .+?, (?=Director)", "Title: ", r["text"])
    intro = [(0, "Revised by the Department of Risk Management, 2022. Review date: July 2015. Revision date: June 2022.")]
    return render("Merced College Injury and Illness Prevention Program (IIPP)", intro + to_blocks(pages, typical_gap(pages)))


def health_handbook() -> str:
    def heading(r):
        if "Bold" in r["font"] and 13 < r["size"] < 15:
            r["level"] = 2
        r["new"] = r["text"].startswith("Core Outcome")

    doc = pymupdf.open(SRC / "Health-Handbook.pdf")
    pages = [[r for r in pdf_rows(p, heading) if r["size"] < 15] for p in doc]
    values = re.compile(r"^- (Students First|Academic and Service Excellence|Diversity, Equity, and Inclusion|Ethics and Integrity|"
                        r"Alliances|Leadership and Empowerment|Innovation|Stewardship of Resources|Health, Safety, and Security) ")
    blocks = [(lv, values.sub(r"- \1: ", t)) for lv, t in to_blocks(pages, typical_gap(pages))]
    return render("Merced College Health and Safety Committee Handbook", blocks)


# ---------- salary tables ----------

def pay_line(rng: int, cells: list[str], note: str = "") -> str:
    """One readable line per range. Cells blacked out on the page (15 - range of them) are dropped."""
    if len(cells) != 7:
        raise SystemExit(f"range {rng}: expected 7 steps, got {cells}")
    hidden = max(0, 15 - rng) if rng >= 11 else 0
    steps = ", ".join(f"step {i} ${c.lstrip('$')}" for i, c in enumerate(cells, 1) if i > hidden)
    gone = "" if not hidden else " (step 1 is blacked out)" if hidden == 1 else f" (steps 1-{hidden} are blacked out)"
    return f"- Range {rng}: {steps}{gone}.{note}"


def steps_by_range(lines: list[str]) -> dict[int, str]:
    """{30: "step 1 $6,696, ... step 7 $8,473"} from pay_line() rows."""
    return {int(m[1]): m[2] for l in lines if (m := re.match(r"- Range (\d+): (step .*?)\.(?: Minimum|$)", l))}


EXEMPT_LABEL = "Annual pay from the exempt schedule in the CSEA contract, effective 1/1/24"


def salary_schedule(exempt_pay: dict[int, str]) -> str:
    doc = pymupdf.open(SRC / "FY26-27_class_salary.pdf")
    pay, qual = [], ""
    for p in (0, 1):
        for row in doc[p].find_tables().tables[0].extract():
            if row[0] == "Range":
                continue
            qual = row[8] or qual
            for cells in zip(*(c.split("\n") for c in row[:8])):
                money = [f"{int(c):,}" for c in cells[1:]]
                pay.append(pay_line(int(cells[0]), money, f" Minimum qualifications: {plain(qual)}."))
    if [int(re.match(r"- Range (\d+)", l)[1]) for l in pay] != list(range(11, 36)):
        raise SystemExit("salary schedule: ranges are not 11-35")
    jobs = [row for p in (2, 3, 4) for row in doc[p].find_tables().tables[0].extract()]
    if len(jobs) != 46 + 46 + 24 or not all(a and b for a, b in jobs):
        raise SystemExit("salary schedule: job list is incomplete")

    monthly = steps_by_range(pay)

    def job_line(title: str, rng: str) -> str:
        n = int(re.search(r"\d+", rng)[0])
        if "Exempt" in rng:
            return f"- {plain(title)}: {plain(rng)}. {EXEMPT_LABEL}: {exempt_pay[n]}."
        return f"- {plain(title)}: Range {n}. Monthly pay effective 07/01/2026: {monthly[n]}."

    notes = []
    for b in doc[1].get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            r = (pymupdf.Rect(l["bbox"]) * doc[1].rotation_matrix).normalize()   # the page is stored sideways
            # This font has no usable multiplication sign; it extracts as U+FFFD.
            notes.append({"x": r.x0, "y": r.y0, "text": "".join(s["text"] for s in l["spans"]).replace("\ufffd", "x")})
    lines = [r["text"] for r in group_rows(notes, 4)]
    start = next(i for i, l in enumerate(lines) if l.startswith("Special Compensation"))
    ex = lines.index("Example")
    rule = " ".join(lines[start:ex])
    return render("Merced College Classified Salary Schedule FY 2026-27", [
        (0, "Classified monthly salary schedule, effective 07/01/2026. Reflects a 1% increase. Position list revised 04.15.26."),
        (2, "Monthly pay by range and step, effective 07/01/2026"),
        (0, "HS = high school, AA = associate degree, BA = bachelor's degree, Cert = certificate, as abbreviated in the schedule."),
        *[(0, l) for l in pay],
        (2, "Longevity pay"), (0, rule),
        (3, "Longevity pay example"), *[(0, "- " + re.sub(r"\s*=+>\s*", " = ", l)) for l in lines[ex + 1:]],
        (2, "Classified positions and salary ranges"), *[(0, job_line(a, b)) for a, b in jobs],
    ])


# ---------- contract (OCR) ----------

def ocr_pages(job: tuple[int, str]) -> None:
    import numpy as np
    from rapidocr import RapidOCR
    first, out = job
    engine = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 3, "Global.log_level": "error"})
    doc = pymupdf.open(CONTRACT)
    for i in range(first, len(doc), OCR_WORKERS):
        path = Path(out) / f"{i + 1:02d}.json"
        if path.exists():
            continue
        pix = doc[i].get_pixmap(dpi=OCR_DPI)
        img = np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.w, pix.n)[:, :, :3][:, :, ::-1]
        r = engine(img)
        found = [] if r.boxes is None else [
            {"box": [float(b[:, 0].min()), float(b[:, 1].min()), float(b[:, 0].max()), float(b[:, 1].max())],
             "text": t, "score": float(s)} for b, t, s in zip(r.boxes, r.txts, r.scores)]
        path.write_text(json.dumps(found), encoding="utf-8")


# OCR slips, each checked against the page image.
OCR_FIXES = [("one-half (1\u00bd) hour", "one-half (\u00bd) hour"), ("when l'm going", "when I'm going"),
             ("January 1,2019", "January 1, 2019"), ("longvity", "longevity")]
LETTER_FIXES = {"I.": "l.", "0.": "o.", "S.": "s."}           # list letters on pages 8-9 (a. to s.)


def contract_rows(n: int, items: list[dict]) -> list[dict]:
    rows = group_rows(items, 14)
    for r in rows:
        t = r["text"]
        if n in (8, 9) and r["x"] > 530 and t[:2] in LETTER_FIXES:
            t = r["text"] = LETTER_FIXES[t[:2]] + t[2:]
        if re.match(r"(ARTICLE \d+|EXHIBIT [A-C]) - ", t) or re.match(r"(ARTICLE \d+|EXHIBIT [A-C]) ?-", t):
            r["level"] = 2
        elif re.match(r"2[24]\.\d [A-Z]", t) or t in ("RECLASSIFICATION PROCESS",) or t.startswith("RELATIONSHIP OF CATASTROPHIC"):
            r["level"] = 3
    # Run-in ("Overtime: ...") and standalone ("Summer Hours") sub-headings start at the left margin.
    for i, r in enumerate(rows):
        r["wrapped"] = r["x"] < 205 and bool(re.match(r"\(\d+\) ", r["text"]))   # "... twelve / (12) months"
        if n == 27 and r["x"] > 280 and not r["level"] and not r["text"].startswith("-") and not re.match(
                r"[a-z]|Schedules\)|Denial of the appeal", r["text"]):
            r["text"] = "- " + r["text"]                      # OCR missed these bullets
        if re.match(r"[A-Za-z]\. ", r["text"]):
            continue
        if r["level"] or r["x"] > 205 or (i and r["y"] - rows[i - 1]["y"] < 41):
            continue
        head, colon, rest = r["text"].partition(":")
        if colon and len(head) < 75 and title_case(head):
            r["level"], r["text"], r["rest"] = 3, head, rest.strip()
        elif not re.search(r"[.,;:]$", r["text"]) and len(r["text"]) < (70 if r["text"][0].isdigit() else 45) and title_case(r["text"]):
            r["level"] = 3
    return rows


def tidy_contract(blocks: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Nest sub-headings under 22.x / 24.x / reclassification, and fix "C." read for "c." in a., b., c. lists."""
    out, nested, letter = [], False, ""
    for level, text in blocks:
        if level == 2 or re.match(r"2[24]\.\d ", text):
            nested = level == 3
        elif text == "RECLASSIFICATION PROCESS":
            nested = True
        elif text == "Incumbent Rights":                      # back to Article 27 itself
            nested = False
        elif level == 3 and nested:
            level = 4
        m = re.match(r"([A-Za-z])\. ", text)
        if m and not level:
            if m[1] == "C" and letter == "b":
                text = "c" + text[1:]
            letter = text[0]
        out.append((level, text))
    return out


def grid(items: list[dict], lo: float, hi: float) -> list[list[str]]:
    return [[i["text"] for i in sorted(r, key=lambda i: i["x"])] for r in _bands([i for i in items if lo < i["y"] < hi], 16)]


def _bands(items, tol):
    out = []
    for it in sorted(items, key=lambda i: i["y"]):
        out[-1].append(it) if out and it["y"] - out[-1][0]["y"] < tol else out.append([it])
    return out


def pay_grid(items, lo, hi, money=lambda c: c) -> list[tuple[int, str]]:
    return [(0, pay_line(int(r[0]), [money(c) for c in r[1:]])) for r in grid(items, lo, hi)]


def leave_guide(pages: dict[int, list[dict]]) -> list[tuple[int, str]]:
    """Exhibit C: question column plus one answer column each for PDL, CFRA and FMLA."""
    starts = re.compile(r"(I am eligible|How much|Should I|Am I|Will I|Will my|Do I|Is my)\b")
    cols = ["", "Pregnancy Disability Leave (PDL)", "California Family Rights Act Leave, Child Bonding (CFRA)", "Family & Medical Leave Act (FMLA)"]
    col = lambda x: 0 if x < 400 else 1 if x < 700 else 2 if x < 1050 else 3
    table: list[list[str]] = []
    for n in (44, 45, 46):
        items = sorted((i for i in pages[n] if i["y"] < 2040 and (n > 44 or i["y"] > 510)), key=lambda i: i["y"])
        tops = [i["y"] - 12 for i in items if col(i["x"]) == 0 and starts.match(i["text"])]
        base = len(table)
        for it in items:
            row = base + sum(t <= it["y"] for t in tops) - 1  # base - 1: row continued from the previous page
            while len(table) <= row:
                table.append(["", "", "", ""])
            c = col(it["x"])
            table[row][c] = join(table[row][c], it["text"]).strip()
    out = []
    for q, *answers in table:
        out.append((3, plain(q).rstrip(":")))
        out += [(0, f"- {name}: {plain(a)}") for name, a in zip(cols[1:], answers)]
    return out


def contract(ocr_dir: Path) -> tuple[str, dict[int, str]]:
    """(Markdown, exempt pay by range)"""
    ocr_dir.mkdir(exist_ok=True)
    total = len(pymupdf.open(CONTRACT))
    if len(list(ocr_dir.glob("*.json"))) < total:
        with Pool(OCR_WORKERS) as pool:
            pool.map(ocr_pages, [(k, str(ocr_dir)) for k in range(OCR_WORKERS)])
    pages = {}
    for n in range(1, total + 1):
        items = []
        for l in json.loads((ocr_dir / f"{n:02d}.json").read_text(encoding="utf-8")):
            t = l["text"]
            for a, b in OCR_FIXES:
                t = t.replace(a, b)
            items.append({"x": l["box"][0], "y": l["box"][1], "text": t})
        pages[n] = [i for i in items if not (i["y"] > 2040 and re.fullmatch(r"\d+", i["text"]))]

    def body(first, last):
        out = []
        for n in range(first, last + 1):
            items = pages[n]
            if n == 16:                                       # premium share table
                items = [i for i in items if not 595 < i["y"] < 830]
                items += [{"x": 296, "y": 600 + 40 * k, "text": f"\u2022{t}"} for k, t in enumerate((
                    "Employees contracted to work twenty (20) hours per week: District pays 50%",
                    "Employees contracted to work twenty-one (21) to thirty (30) hours per week: District pays 75%",
                    "Employees contracted to work thirty-one (31) to forty (40) hours per week: District pays 100%"))]
            if n == 17:                                       # two-column holidays, then the vacation table
                hol = sorted((i for i in items if 340 < i["y"] < 520), key=lambda i: (i["x"] > 700, i["y"]))
                if len(hol) != 12:
                    raise SystemExit("holiday list is not 12 entries")
                items = [i for i in items if not (340 < i["y"] < 520 or 1610 < i["y"] < 1850)]
                items += [{"x": 296, "y": 335 + 15 * k, "text": f"\u2022{h['text']}"} for k, h in enumerate(hol)]
                vac = [("0-5", 12, 8, 96, 192), ("6-10", 15, 10, 120, 240), ("11-15", 18, 12, 144, 288), ("16-20", 22.5, 15, 180, 360)]
                items += [{"x": 296, "y": 1610 + 40 * k, "text": f"\u2022{a} years of service: {b} days per year, {c} hours per month "
                           f"worked, {d} hours per year, maximum cap {e} hours"} for k, (a, b, c, d, e) in enumerate(vac)]
            out.append(contract_rows(n, items))
        return tidy_contract(to_blocks(out, 44))

    comma = lambda c: f"{int(c):,}"
    longevity = ("Special longevity increments: After an employee reaches the maximum of his/her range and no less than 8 years of "
                 "service, he/she shall be awarded 1% compounded for each additional year of service.")
    signed = ("- Signed by five representatives of the District (Nov 15-17, 2023).",      # names left out on purpose
              "- Signed by four representatives of CSEA (Nov 17-20, 2023).")
    exempt_rows = pay_grid(pages[43], 410, 700)
    exempt_pay = steps_by_range([l for _, l in exempt_rows])
    jobs = [f"- {r[0]}: Exempt, Range {r[1]}. Annual pay effective 1/1/24: {exempt_pay[int(r[1])]}." for r in grid(pages[43], 1090, 1400)]
    blocks = [
        (0, "Agreement between Merced Community College District and California School Employees Association (CSEA) Chapter 274, "
            "July 1, 2024 - June 30, 2027."),
        *body(4, 38),
        (2, "Approval of agreement provisions and related language"), *[(0, l) for l in signed],
        *body(40, 40),
        (2, "EXHIBIT B - Classified salary schedules 2023-24"),
        (3, "Classified monthly salary schedule 2023-24, effective 1/1/24"), (0, "Rev. 1/1/2024. Includes 6% increase."),
        *pay_grid(pages[41], 510, 1660, comma), (0, longevity),
        (3, "Classified hourly salary schedule 2023-24, effective 1/1/24"), (0, "Rev. 1/1/2024. Includes 6% increase."),
        *pay_grid(pages[42], 415, 1560), (0, longevity),
        (3, "Classified annual exempt salary schedule, effective 1/1/24"),
        (0, "Rev. 1/1/24. 6% increase. The difference between ranges and steps is 4% rounded."),
        *exempt_rows,
        (0, "Special longevity increments: On July 1 of the employee's eighth year of employment as a unit member with the District, "
            "the bargaining unit member will be eligible for a 1% annual longevity increase."),
        (3, "Exempt positions and ranges, effective 1/1/24"), *[(0, j) for j in jobs],
        (2, "EXHIBIT C - Quick reference for CFRA, FMLA, PDL"),
        (0, "Leave for Pregnancy Disability and Child Bonding: State of California Civil Rights Department Quick Reference Guide."),
        *leave_guide(pages),
    ]
    return render("Merced College CSEA Chapter 274 Contract 2024-2027", blocks), exempt_pay


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ocr-dir", type=Path, default=ROOT / "mccd-ocr")
    args = ap.parse_args()
    DST.mkdir(exist_ok=True)
    contract_md, exempt_pay = contract(args.ocr_dir)
    for stem, text in {
        "2024_2027_contract": contract_md,
        "FY26-27_class_salary": salary_schedule(exempt_pay),
        "Health-Handbook": health_handbook(),
        "Injury-and-Illness-Prevention-Plan": injury_plan(),
        "ParticipatoryGovernanceHandbook": governance(),
    }.items():
        if m := re.search(r"\(?\d{3}\)?[ .-]\d{3}-\d{4}|\d+ [A-Z]\w* Street|Telephone:", text):
            raise SystemExit(f"{stem}: contact details still in the text: {m[0]!r}")
        (DST / f"{stem}.md").write_text(text, encoding="ascii", newline="\n")
        print(f"{stem}.md: {len(text.split())} words, {len(re.findall('^#', text, flags=re.M))} headings")


if __name__ == "__main__":
    main()
