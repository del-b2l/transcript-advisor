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
        grade, prereqs, title = None, [], []
        for i in its:
            if i is main:
                continue
            t = _t(i)
            if CODE_LIST.match(t):
                prereqs += [n for n in (_norm(m) for m in re.findall(CODE, t)) if n]
            elif GRADE.fullmatch(t):
                grade = grade or t
            else:
                title.append(t)
        courses.append({
            "fast_code": _norm(_t(main)), "title": " ".join(title) or None,
            "semester": c + 1, "row": r + 1, "grade": grade,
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


