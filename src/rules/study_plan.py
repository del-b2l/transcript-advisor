"""Parse the Flex 'Student Study Plan' grid: columns = semesters, rows = course slots."""
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

CODE = r"[A-Za-z]{1,3}\s?\d{3,4}"
CODE_LIST = re.compile(rf"^\s*(?:{CODE}\s*,?\s*)+$")
GRADE = re.compile(r"^(?:[A-D][+-]?|F|I|W|P|S|U)$")
PITCH = 352.0
KNOWN = {"AF", "AI", "AL", "CL", "CS", "EE", "EL", "MG", "MT", "NL", "NS", "SE", "SL", "SS"}
FOOTER_Y = 3250


def _t(i): return str(i["text"]).strip()
def _x(i): return (i["bbox"][0] + i["bbox"][2]) / 2
def _y(i): return i["bbox"][1]


def _norm(s):
    m = re.fullmatch(r"([A-Za-z]{1,3})\s?(\d{3,4})", s.strip())
    return f"{m[1].upper()} {m[2]}" if m else None


def _flat_plan(items):
    course_pattern = re.compile(
        r"^\s*([A-Za-z]{1,3})\s?(\d{3,4})\b(?:\s+(.*))?$"
    )
    course_lines = []
    for item in items:
        text = re.sub(r"(?i)^M5(?=\s?\d{3,4}\b)", "MS", _t(item))
        match = course_pattern.match(text)
        if match:
            course_lines.append((item, match))
    if not course_lines:
        return None

    first_course_y = min(_y(item) for item, _ in course_lines)
    headers = sorted(
        (item for item in items
         if re.fullmatch(r"\d{1,2}", _t(item)) and _y(item) < first_course_y),
        key=_x,
    )
    if not headers:
        return None

    columns = [(int(_t(header)), _x(header)) for header in headers]
    grouped = {semester: [] for semester, _ in columns}
    for item, match in course_lines:
        semester, x = min(columns, key=lambda column: abs(_x(item) - column[1]))
        grouped[semester].append((item, match))

    courses = []
    credit_pattern = re.compile(r"\b(\d+(?:\.\d+)?)\s*(?:credits?|ch)\b", re.I)
    for semester, x in columns:
        entries = sorted(grouped[semester], key=lambda entry: _y(entry[0]))
        for row, (main, match) in enumerate(entries, start=1):
            next_y = _y(entries[row][0]) if row < len(entries) else float("inf")
            title = [match.group(3).strip()] if match.group(3) else []
            credits = None
            prereqs = []
            grade = None
            for item in items:
                if item is main or not (_y(main) <= _y(item) < next_y):
                    continue
                if abs(_x(item) - x) > 150:
                    continue
                text = _t(item)
                credit = credit_pattern.search(text)
                if credit:
                    if credits is None:
                        credits = float(credit.group(1))
                elif GRADE.fullmatch(text):
                    grade = grade or text
                elif CODE_LIST.fullmatch(text):
                    prereqs.extend(
                        code for code in (_norm(value) for value in re.findall(CODE, text))
                        if code
                    )
                elif text and not re.fullmatch(r"\d{1,2}", text):
                    title.append(text)

            number = match.group(2)
            code = f"{match.group(1).upper()} {number}"
            courses.append({
                "fast_code": code,
                "title": " ".join(title) or None,
                "credits": credits,
                "semester": semester,
                "row": row,
                "grade": grade,
                "prereqs": list(dict.fromkeys(prereqs)),
                "flags": [],
            })
    duplicates = Counter(course["fast_code"] for course in courses)
    for course in courses:
        prefix, number = course["fast_code"].split()
        if len(number) != 4 or prefix not in KNOWN:
            course["flags"].append(f"check code {course['fast_code']}")
        if duplicates[course["fast_code"]] > 1:
            course["flags"].append(f"code appears {duplicates[course['fast_code']]}x in plan")
        if not course["title"]:
            course["flags"].append("title missing")
    return {"columns": len(columns), "courses": courses, "review": []}


def _anchors(items):
    """Row-top y values: seed = a y shared by 3+ code items, then fixed pitch."""
    codes = sorted((i for i in items if CODE_LIST.match(_t(i))), key=_y)
    if not codes:
        return []
    seeds = []
    for i in codes:
        near = [j for j in codes if abs(_y(j) - _y(i)) <= 8]
        if len(near) >= 3 and (not seeds or _y(i) - seeds[-1] > 100):
            seeds.append(_y(i))
    a0 = seeds[0] if seeds else _y(codes[0])
    pitch = statistics.median(b - a for a, b in zip(seeds, seeds[1:])) if len(seeds) > 1 else PITCH
    if abs(pitch - PITCH) > 25:
        pitch = PITCH
    ymax = max(_y(i) for i in items)
    out, k = [], 0
    while a0 + k * pitch - 15 <= ymax:
        out.append(a0 + k * pitch)
        k += 1
    return out


def _columns(xs):
    xs = sorted(xs)
    groups = [[xs[0]]]
    for x in xs[1:]:
        groups[-1].append(x) if x - groups[-1][-1] < 120 else groups.append([x])
    return [statistics.mean(g) for g in groups]


def parse_study_plan(pages):
    if pages and isinstance(pages[0], dict):
        flat_result = _flat_plan(pages)
        if flat_result is not None:
            return flat_result
        pages = [pages]

    prepared, xs = [], []
    for items in pages:
        items = [i for i in items if _y(i) < FOOTER_Y]
        anchors = _anchors(items)
        prepared.append((items, anchors))
        for y in anchors:
            xs += [_x(i) for i in items if CODE_LIST.match(_t(i)) and abs(_y(i) - y) <= 12]
    if not xs:
        return {"columns": 0, "courses": [], "review": ["no course codes found"]}
    cols = _columns(xs)

    cells, rowy, offset = {}, {}, 0
    for items, anchors in prepared:
        if not anchors:
            continue
        a0 = anchors[0]
        p = anchors[1] - anchors[0] if len(anchors) > 1 else PITCH
        for k, y in enumerate(anchors):
            rowy[offset + k] = y
        for i in items:
            if _y(i) < a0 - 15:
                continue
            c = min(range(len(cols)), key=lambda n: abs(_x(i) - cols[n]))
            if abs(_x(i) - cols[c]) > 150:
                continue  # Sr.# labels, margins
            r = int((_y(i) - a0 + 15) // p)
            cells.setdefault((offset + r, c), []).append(i)
        offset += len(anchors)

    courses, review = [], []
    for (r, c), its in sorted(cells.items()):
        its.sort(key=lambda i: (_y(i), _x(i)))
        if any(re.search(r"signature|submission|remarks", _t(i), re.I) for i in its):
            continue
        main = next((i for i in its if CODE_LIST.match(_t(i)) and "," not in _t(i)
                     and abs(_y(i) - rowy[r]) <= 16), None)
        if main is None:
            review.append(f"sem {c + 1} row {r + 1}: main code not read; saw {[_t(i) for i in its][:6]}")
            continue
        grade, prereqs, title, credits = None, [], [], None
        for i in its:
            if i is main:
                continue
            t = _t(i)
            if CODE_LIST.match(t):
                prereqs += [n for n in (_norm(m) for m in re.findall(CODE, t)) if n]
            elif GRADE.fullmatch(t):
                grade = grade or t
            elif credit := re.search(r"\b(\d+(?:\.\d+)?)\s*(?:credits?|ch)\b", t, re.I):
                credits = credits or float(credit.group(1))
            else:
                title.append(t)
        courses.append({
            "fast_code": _norm(_t(main)), "title": " ".join(title) or None,
            "credits": credits, "semester": c + 1, "row": r + 1, "grade": grade,
            "prereqs": list(dict.fromkeys(prereqs)), "flags": [],
        })

    counts = Counter(x[:2] for k in courses for x in [k["fast_code"]] + k["prereqs"]
                     if len(x.split()[1]) == 4)
    dup = Counter(k["fast_code"] for k in courses)
    for k in courses:
        for code in [k["fast_code"]] + k["prereqs"]:
            pre, num = code.split()
            if len(num) != 4 or pre not in KNOWN:
                k["flags"].append(f"check code {code}")
        if dup[k["fast_code"]] > 1:
            k["flags"].append(f"code appears {dup[k['fast_code']]}x in plan")
        if not k["title"]:
            k["flags"].append("title missing")
    return {"columns": len(cols), "courses": courses, "review": review}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("data/tmp/study_plan")
    files = sorted(src.glob("page_*.ocr.json"))
    out = parse_study_plan([json.loads(f.read_text(encoding="utf-8"))["items"] for f in files])
    (src / "parsed.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print("pages:", len(files), "| columns:", out["columns"], "| courses:", len(out["courses"]),
          "| review:", len(out["review"]))
    for c in sorted(out["courses"], key=lambda c: (c["semester"], c["row"])):
        print(c["semester"], c["row"], c["fast_code"], "|", c["title"], "|", c["grade"], "|",
              ",".join(c["prereqs"]), "|", "; ".join(c["flags"]))
    for r in out["review"]:
        print("REVIEW", r)


