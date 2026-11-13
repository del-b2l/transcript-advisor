import json
import re
import statistics
import sys
from difflib import SequenceMatcher
from pathlib import Path

from src.schema.schema import ExemptionForm, ExemptionRow, PassedCourse

# Named settings (pixels are at 300 DPI)
HEADER_DEPTH = 250
TABLE_RIGHT_PAD = 60
HEADER_MATCH = 0.6
ROW_TOL = 1 / 3
LINE_GAP = 0.6
# FAST_CODE = re.compile(r"^[A-Z]{2}\s?\d{4}$", re.I)
FAST_CODE = re.compile(r"^[A-Z]{2}\s?\d{4}[A-Z]?$", re.I)
PASSED_CODE = re.compile(r"^[A-Z]{1,4}[-\s]?\d{2,4}[A-Z0-9]{0,3}$", re.I) # e.g. 'EE20ST' or '1QT101' / multi-character course prefixes or suffixes recognized as valid codes 
COURSE_CODE_PREFIX = re.compile(r"^([A-Z]{1,4}[-\s]?\d{2,4}[A-Z0-9]{0,3})\b\s*(.*)")
KNOWN_PREFIX_FIXES = {
    r"^ENC(\d)": r"ENG\1",
    r"^MC(\d)": r"MG\1",
    r"^SEGC(\d)": r"SEG\1",
}
CANON = {"sr_no": "srno", "code": "code", "title": "coursetitle", "cr": "crhrs"}


def normalize_ocr_code(code: str) -> str:
    for pattern, replacement in KNOWN_PREFIX_FIXES.items():
        code = re.sub(pattern, replacement, code, count=1, flags=re.IGNORECASE)
    return code


def _t(i): return str(i["text"]).strip()
def _cx(i): return (i["bbox"][0] + i["bbox"][2]) / 2
def _cy(i): return (i["bbox"][1] + i["bbox"][3]) / 2
def _h(i): return i["bbox"][3] - i["bbox"][1]
def _norm(s): return re.sub(r"[^a-z]", "", s.lower())
def _in(i, rng): return rng[0] <= _cx(i) < rng[1]


# ---------- header (study plan, campus, transferred from) ----------
def _row_right(items, label):
    return sorted(
        (i for i in items if i is not label
         and _cx(i) > _cx(label)
         and i["bbox"][0] >= label["bbox"][0]
         and i["bbox"][1] < label["bbox"][3] + 10
         and abs(_cy(i) - _cy(label)) <= max(
             15.0, _h(label) * 1.2
         )),
        key=lambda i: (abs(_cy(i) - _cy(label)), i["bbox"][0]),
    )


def _labelled_value(items, key):
    def sanitize(value):
        if key == "study plan":
            value = re.split(
                r"(?i)\b(name|student|roll|campus)\b", value, maxsplit=1
            )[0]
            plan = re.search(
                r"\bBS\b.*?\b(?:Fall|Spring)\s+\d{4}\b", value, re.I
            )
            if plan:
                value = plan.group()
            value = re.sub(r"^[:\s\-\|]+", "", value)
        value = value.strip()
        return value or None

    for lab in sorted(items, key=lambda i: (i["bbox"][1], i["bbox"][0])):
        t = _t(lab)
        if key in t.lower():
            if key == "study plan":
                match = re.search(r"(?i)study\s*plan\s*:?\s*(.+)", t)
                if match and match.group(1).strip():
                    value = sanitize(match.group(1).strip())
                    if value:
                        return value
            if ":" in t and t.split(":", 1)[1].strip():
                return sanitize(t.split(":", 1)[1].strip())
            parts = []
            for i in _row_right(items, lab):
                item_text = _t(i).lower()
                if any(k in item_text for k in (
                    "name", "student", "roll", "campus", "arn", "transferred",
                    "rubia", "tahir",
                )) or (
                    key == "study plan" and i["bbox"][1] >= lab["bbox"][3] - 2
                ):
                    break
                parts.append(_t(i))
            return sanitize(" ".join(parts))
    return None


def _study_plan_fallback(pages):
    items = [item for page in pages for item in page]
    pattern = re.compile(
        r"(?i)\bBS\s*\([A-Z]{2,4}\)\s*[-\u2013\u2014]?\s*"
        r"(?:Fall|Spring|Summer)?\s*\d{4}\b"
    )
    for item in items:
        match = pattern.search(_t(item))
        if match:
            return match.group(0).strip()

    for item in items:
        text = _t(item)
        if (
            re.search(r"(?i)\bBS(?:\(|\s)", text)
            and re.search(r"\b\d{4}\b", text)
        ):
            return text
    return None


def _transferred(items):
    for i in sorted(items, key=lambda i: (i["bbox"][1], i["bbox"][0])):
        t = _t(i)
        k = t.lower().find("transferred from")
        if k >= 0:
            # drop tokens that look like roll numbers (4+ digits)
            words = [w for w in t[k:].split() if len(re.findall(r"\d", w)) < 4]
            return " ".join(words)
    return None

def _split_x(items, secs, band_top):
    """Boundary between the two tables. NUCES has 4 headers, passed has 3.
    The label's side (from label position) decides which count goes left."""
    nuces_left = _cx(secs["nuces"]) < _cx(secs["passed"])
    left_count = 4 if nuces_left else 3
    xs = sorted(
        _cx(i) for i in items
        if 10 < _cy(i) - band_top <= HEADER_DEPTH
        and max(SequenceMatcher(None, _norm(_t(i)), k).ratio()
                for k in CANON.values()) >= HEADER_MATCH
    )
    if len(xs) == 7:
        return (xs[left_count - 1] + xs[left_count]) / 2
    return (_cx(secs["nuces"]) + _cx(secs["passed"])) / 2  # fallback: old midpoint

HEADER_WORDS = {
    "sr_no": ("sr", "srno"),
    "code": ("code",),
    "title": ("title", "name", "yitle"),
    "cr": ("cr", "hrs"),
}


def _header_pieces(item):
    """Return [(key, pseudo_box)] for each header keyword inside one OCR box.
    A merged box gives each keyword an approximate x-range by character position."""
    text = _t(item)
    x1, y1, x2, y2 = item["bbox"]
    width = max(x2 - x1, 1.0)
    n = max(len(text), 1)
    seen, out = set(), []
    for m in re.finditer(r"[A-Za-z]+", text):
        word = m.group().lower()
        for key, words in HEADER_WORDS.items():
            if word in words and key not in seen:
                seen.add(key)
                out.append((key, {
                    "text": text,
                    "bbox": [x1 + width * m.start() / n, y1,
                             x1 + width * m.end() / n, y2],
                }))
    return out

# ---------- table geometry ----------
def _geometry(items):
    secs = {}
    for i in items:
        t = _t(i).lower()
        if "nuces" in t and "course" in t:
            secs.setdefault("nuces", i)
        elif "passed" in t and "course" in t:
            secs.setdefault("passed", i)
    if len(secs) < 2:
        return None
    ordered_secs = sorted(secs.items(), key=lambda pair: _cx(pair[1]))
    found = {
        name: (index == 0, {})
        for index, (name, _) in enumerate(ordered_secs)
    }

    pieces = []
    for i in items:
        if any(10 < _cy(i) - _cy(lab) <= HEADER_DEPTH for _, lab in ordered_secs):
            pieces.extend(_header_pieces(i))

    for key in ("sr_no", "code", "title", "cr"):
        candidates = sorted((box for k, box in pieces if k == key), key=_cx)
        if key == "sr_no" and len(candidates) == 1:
            section = min(
                ordered_secs,
                key=lambda pair: abs(_cx(pair[1]) - _cx(candidates[0])),
            )[0]
            found[section][1][key] = candidates[0]
        elif len(candidates) == len(ordered_secs):
            for (name, _), candidate in zip(ordered_secs, candidates):
                found[name][1][key] = candidate

    if any(not {"code", "title", "cr"} <= hdr.keys() for _, hdr in found.values()):
        return None

    left_section = next(name for name, _ in ordered_secs)
    right_section = ordered_secs[-1][0]
    # split_x = (
    #     _cx(found[left_section][1]["cr"]) + _cx(found[right_section][1]["code"])
    # ) / 2

    split_x = _split_x(items, secs, min(_cy(lab) for lab in secs.values()))

    right = [h for left, h in found.values() if not left]
    table_right = right[0]["cr"]["bbox"][2] + TABLE_RIGHT_PAD

    cols = {}
    for name, (left, hdr) in found.items():
        order = sorted(hdr, key=lambda k: _cx(hdr[k]))
        cs = [_cx(hdr[k]) for k in order]
        edges = [0 if left else split_x] + [(a + b) / 2 for a, b in zip(cs, cs[1:])] \
            + [split_x if left else table_right]
        cols[name] = {k: (edges[n], edges[n + 1]) for n, k in enumerate(order)}

    sr = next((c["sr_no"] for c in cols.values() if "sr_no" in c), None)
    if sr is None:
        return None
    sr_section, sr_header = next(
        (name, hdr["sr_no"])
        for name, (_, hdr) in found.items()
        if "sr_no" in hdr
    )
    sr_row_slope = None
    if sr_section == "nuces" and "code" in found[sr_section][1]:
        code_header = found[sr_section][1]["code"]
        dx = _cx(code_header) - _cx(sr_header)
        if dx:
            sr_row_slope = (_cy(code_header) - _cy(sr_header)) / dx
    table_top = max(
        h["bbox"][3]
        for _, hdr in found.values()
        for key, h in hdr.items()
        if key != "sr_no"
    )
    return {"cols": cols, "sr": sr, "table_top": table_top,
            "table_right": table_right, "split_x": split_x,
            "sr_x": _cx(sr_header), "sr_row_slope": sr_row_slope}


def _assign(cy, bands):
    d = [0 if a <= cy < b else min(abs(cy - a), abs(cy - b)) for a, b in bands]
    best = min(d)
    idx = d.index(best)
    tol = (bands[idx][1] - bands[idx][0]) * ROW_TOL
    return idx, (best > tol or d.count(best) > 1)


def _bands_for_centers(centers):
    gaps = [b - a for a, b in zip(centers, centers[1:])]
    med = statistics.median(gaps) if gaps else 120
    edges = [centers[0] - med / 2]
    edges.extend((a + b) / 2 for a, b in zip(centers, centers[1:]))
    edges.append(centers[-1] + med / 2)
    return list(zip(edges, edges[1:])), med

def _looks_like_code(text):
    """Loose test for a typed FAST code: letters and at least three digits."""
    t = re.sub(r"[\s.\-_]", "", text).upper()
    return bool(re.search(r"[A-Z]", t)) and bool(re.search(r"\d{3}", t)) and 5 <= len(t) <= 9


def clean_fast_code(text):
    """Remove spaces and punctuation only. Never guess a corrected code."""
    return re.sub(r"[\s.\-_]", "", text).upper()

LEADING_CODE = re.compile(r"^([A-Za-z]{1,3}\s?\d{3,4}[A-Za-z]?)\b\s*(.*)$")


def _split_code_title(item):
    m = LEADING_CODE.match(_t(item))
    if m:
        return m.group(1), m.group(2).strip()
    return None, None

# ---------- one page ----------
def _parse_page(items, geo):
    n, p, top = geo["cols"]["nuces"], geo["cols"]["passed"], geo["table_top"]

    fast_codes = sorted(
        (i for i in items
         if n["code"][0] <= i["bbox"][0] < n["code"][1]
         and _cy(i) >= top and _split_code_title(i)[0]),
        key=_cy,
    )
    if not fast_codes:
        return [], [], [], 0

    bands, _ = _bands_for_centers([_cy(i) for i in fast_codes])
    sr_x, sr_row_slope = geo["sr_x"], geo["sr_row_slope"]
    max_slope_offset = (
        max(abs(sr_row_slope * (_cx(code) - sr_x)) for code in fast_codes)
        if sr_row_slope is not None else 0
    )
    serials = [
        i for i in items if _in(i, geo["sr"])
        and bands[0][0] - max_slope_offset - _h(i) <= _cy(i)
        < bands[-1][1] + max_slope_offset + _h(i)
        and re.fullmatch(r"\d{1,3}", _t(i))
    ]

    def serial_y(code):
        offset = (
            sr_row_slope * (_cx(code) - sr_x)
            if sr_row_slope is not None else 0
        )
        return _cy(code) - offset

    rows = []
    for code, (a, b) in zip(fast_codes, bands):
        in_band = [i for i in items if a <= _cy(i) < b]
        title = " ".join(_t(i) for i in sorted((i for i in in_band if _in(i, n["title"])),
                                               key=lambda i: (_cy(i), i["bbox"][0])))
        cr = next((int(m.group()) for i in in_band if _in(i, n["cr"])
                   for m in [re.search(r"\d+", _t(i))] if m), None)
        serial = max(
            serials,
            key=lambda i: -abs(_cy(i) - serial_y(code)),
            default=None,
        )
        sr_no = None
        if serial is not None and abs(_cy(serial) - serial_y(code)) <= max(
            _h(serial) * 1.2, (b - a) / 2
        ):
            sr_no = int(_t(serial))
        code_text, inline_title = _split_code_title(code)
        rows.append(ExemptionRow(
            sr_no=sr_no,
            fast_code=clean_fast_code(code_text or _t(code)),
            fast_title=title or inline_title or None,
            fast_credit_hours=cr))
        if cr is None:
            rows[-1].review_reasons.append("missing FAST credit hours")
        if not FAST_CODE.fullmatch(rows[-1].fast_code):
            rows[-1].review_reasons.append(
                f"fast code unreadable: {rows[-1].fast_code!r}")

    # passed entries: group into lines
    bottom = bands[-1][1]
    cand = [i for i in items if bands[0][0] <= _cy(i) < bottom
            and (_in(i, p["code"]) or _in(i, p["title"]) or _in(i, p["cr"]))]
    cand.sort(key=_cy)
    hmed = statistics.median([_h(i) for i in cand]) if cand else 30
    lines = []
    for i in cand:
        if lines and _cy(i) - statistics.mean(_cy(x) for x in lines[-1]) <= hmed * LINE_GAP:
            lines[-1].append(i)
        else:
            lines.append([i])

    entries = []  # [cy, code, title, cr, top, bottom]
    for ln in lines:
        code_items = [i for i in ln if _in(i, p["code"])]
        code = normalize_ocr_code(
            " ".join(_t(i) for i in sorted(code_items, key=lambda i: i["bbox"][0]))
        )
        title = " ".join(_t(i) for i in sorted(ln, key=lambda i: i["bbox"][0]) if _in(i, p["title"]))
        if not code.strip() or not PASSED_CODE.match(code.strip()):
            combined_text = " ".join(
                _t(i) for i in sorted(ln, key=lambda i: i["bbox"][0])
            )
            title = normalize_ocr_code(title)
            combined_text = normalize_ocr_code(combined_text)
            match = COURSE_CODE_PREFIX.match(title) or COURSE_CODE_PREFIX.match(combined_text)
            if match:
                code = normalize_ocr_code(match.group(1))
                title = match.group(2).strip()
        code = re.sub(r"^[^A-Za-z0-9]*", "", code).strip()
        code = re.sub(r"^\d\s+", "", code).strip()
        code = normalize_ocr_code(code)
        title = title.strip()
        if not code and not title:
            continue
        crt = " ".join(_t(i) for i in ln if _in(i, p["cr"]))
        cy = statistics.mean(_cy(i) for i in code_items or ln)
        line_top = min(i["bbox"][1] for i in ln)
        line_bottom = max(i["bbox"][3] for i in ln)
        if not code and title and entries and cy - entries[-1][0] <= hmed * 2.2:
            entries[-1][2] = (entries[-1][2] + " " + title).strip()  # wrapped title
            entries[-1][5] = max(entries[-1][5], line_bottom)
            continue
        m = re.search(r"\d+(?:\.\d+)?", crt)
        entries.append([cy, code, title, float(m.group()) if m else None,
                        line_top, line_bottom])

    passed_credit_total = sum(entry[3] or 0 for entry in entries)
    for cy, code, title, cr, line_top, line_bottom in entries:
        centers = [_cy(i) for i in fast_codes]
        distances = sorted(abs(cy - center) for center in centers)
        line_height = max(line_bottom - line_top, 1)
        overlapping = [
            idx for idx, (a, b) in enumerate(bands)
            if max(0, min(line_bottom, b) - max(line_top, a)) / line_height >= 0.2
        ]
        if len(overlapping) < 2:
            overlapping = [min(range(len(centers)), key=lambda i: abs(cy - centers[i]))]

        serial = min(serials, key=lambda i: abs(_cy(i) - cy)) if serials else None
        sr_no = None
        if serial is not None and abs(_cy(serial) - cy) <= _h(serial) * 1.2:
            sr_no = int(_t(serial))
        if len(overlapping) > 1 and title:
            title_scores = [
                (SequenceMatcher(None, _norm(title), _norm(rows[idx].fast_title or "")).ratio(), idx)
                for idx in overlapping
            ]
            matching = [idx for score, idx in title_scores if score >= 0.75]
            if len(matching) == 1:
                overlapping = matching
            elif not matching:
                substantial_overlaps = [
                    idx for idx in overlapping
                    if max(0, min(line_bottom, bands[idx][1]) - max(line_top, bands[idx][0]))
                    / line_height >= 0.35
                ]
                overlapping = substantial_overlaps or [
                    min(overlapping, key=lambda i: abs(cy - centers[i]))
                ]
        ambiguity_tolerance = max(1.0, hmed * 0.05)
        band_start, band_end = bands[overlapping[0]]
        center_well_within_band = (
            band_start + ambiguity_tolerance < cy
            < band_end - ambiguity_tolerance
        )
        ambiguous = (
            len(overlapping) == 1
            and len(distances) > 1
            and distances[1] - distances[0] <= ambiguity_tolerance
            and not center_well_within_band
        )
        for idx in overlapping:
            r = rows[idx]
            r.passed.append(PassedCourse(
                code=code, title=title or None, credit_hours=cr))
            if ambiguous:
                r.review_reasons.append("ambiguous alignment")
            if (
                (code and not PASSED_CODE.match(normalize_ocr_code(code)))
                or (not code and not re.search(r"[A-Za-z]", title))
            ):
                r.review_reasons.append("passed code unreadable")

    for r in rows:
        if not r.passed:
            r.review_reasons.append("no passed course aligned")
        passed_codes = [
            normalize_ocr_code(course.code.strip())
            for course in r.passed if course.code.strip()
        ]
        if not any(PASSED_CODE.fullmatch(code) for code in passed_codes):
            r.review_reasons = [
                reason for reason in r.review_reasons
                if reason != "ambiguous alignment"
            ]

    # margin notes
    margin = sorted((i for i in items if i["bbox"][0] >= geo["table_right"]
                     and bands[0][0] <= _cy(i) < bottom), key=_cy)
    blocks = []
    for i in margin:
        if blocks and i["bbox"][1] - max(x["bbox"][3] for x in blocks[-1]) <= hmed * 1.5:
            blocks[-1].append(i)
        else:
            blocks.append([i])
    notes = []
    for bl in blocks:
        text = " ".join(_t(i) for i in sorted(bl, key=lambda i: (_cy(i), i["bbox"][0])))
        idx, _ = _assign(statistics.mean(_cy(i) for i in bl), bands)
        rows[idx].margin_note = (rows[idx].margin_note + " " + text).strip() \
            if rows[idx].margin_note else text
        notes.append(text)

    for r in rows:
        r.needs_review = bool(r.review_reasons)
    return rows, notes, bands, passed_credit_total


# ---------- whole form (one or more pages) ----------
def parse_form(pages: list[list[dict]]):
    form = ExemptionForm()
    geos, geo = [], None
    for pn, items in enumerate(pages):
        g = _geometry(items)
        if g is None and geo is not None:       # continuation page, no headers
            g = dict(geo, table_top=0)
        if g is None:
            form.review_reasons.append(f"form page {pn + 1}: table headers not found")
            continue
        geo = g
        if pn == 0:
            form.study_plan = _labelled_value(items, "study plan")
            form.campus = _labelled_value(items, "campus")
            form.transferred_from_text = _transferred(items)
        rows, notes, bands, passed_credit_total = _parse_page(items, g)
        if not rows:  # labels may disagree with where the typed FAST codes are
            g2 = dict(g, cols={"nuces": g["cols"]["passed"], "passed": g["cols"]["nuces"]})
            rows, notes, bands, passed_credit_total = _parse_page(items, g2)
            if rows:
                g = g2
                form.review_reasons.append(f"form page {pn + 1}: sides swapped vs labels")
        form.rows += rows
        form.margin_notes += notes
        geos.append({"page_index": pn, "bands": bands,
                     "passed_credit_hours": passed_credit_total, **g})
    if not form.rows:
        form.review_reasons.append("no FAST rows found")
    if not form.study_plan:
        form.study_plan = _study_plan_fallback(pages)
    form.needs_review = bool(form.review_reasons) or any(r.needs_review for r in form.rows)

    for r in form.rows:
        if r.sr_no is None:
            r.review_reasons.append("sr_no unreadable")
    counts = {}
    for r in form.rows:
        if r.sr_no is not None:
            counts[r.sr_no] = counts.get(r.sr_no, 0) + 1
    for r in form.rows:
        if r.sr_no is not None and counts[r.sr_no] > 1:
            r.review_reasons.append(f"duplicate sr_no {r.sr_no}")
    for r in form.rows:
        r.needs_review = bool(r.review_reasons)
    form.needs_review = bool(form.review_reasons) or any(r.needs_review for r in form.rows)

    return form, geos


if __name__ == "__main__":
    pages = [json.loads(Path(p).read_text(encoding="utf-8"))["items"] for p in sys.argv[1:]]
    form, geos = parse_form(pages)
    print("study_plan:", form.study_plan, "| campus:", form.campus)
    print("transferred_from:", form.transferred_from_text)
    print("NUCES credit hours:",
          sum(r.fast_credit_hours or 0 for r in form.rows))
    print("already-passed credit hours:",
          sum(g["passed_credit_hours"] for g in geos))
    for r in form.rows:
        print(r.sr_no, r.fast_code, r.fast_credit_hours,
              [p.code for p in r.passed], "NOTE" if r.margin_note else "",
              r.review_reasons)
    print("form needs_review:", form.needs_review)
    print("form review:", form.review_reasons)