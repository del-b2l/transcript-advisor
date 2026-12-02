import json
import re
from pathlib import Path
from typing import Any
import difflib

OCR_RESULT_PATH = Path("data/tmp/ocr_result.json")
COLUMN_NAMES = ("code", "course_title", "credits", "points", "grade", "remarks")
REQUIRED_COLUMN_NAMES = {"code", "course_title", "credits", "points", "grade"}
SEMESTER_PATTERN = re.compile(r"^(Fall|Spring|Summer)\s+\d{4}$", re.IGNORECASE)
COURSE_CODE_PATTERN = re.compile(r"^([A-Z]{1,3})\s*(\d{3,4})(.*)$", re.IGNORECASE)

SUMMARY_LABELS = {
    "credits attempted": "credits_attempted",
    "credits earned": "credits_earned",
    "gpa": "gpa",
    "cgpa": "cgpa",
}
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _summary_values(items, semester, next_semester, split_x, is_left) -> dict:
    top = semester["bbox"][3]
    bottom = next_semester["bbox"][1] if next_semester else float("inf")
    side = [
        i for i in items
        if _is_on_side(i, split_x, is_left) and top <= i["bbox"][1] < bottom
    ]
    picks = {}
    for label in sorted(side, key=lambda i: i["bbox"][1]):
        key = _text(label).casefold().rstrip(":. ").strip()
        field = SUMMARY_LABELS.get(key)
        if field is None:
            m = difflib.get_close_matches(key, list(SUMMARY_LABELS), n=1, cutoff=0.85)
            field = SUMMARY_LABELS[m[0]] if m else None
        if field is None or field in picks:
            continue  # first match only, so footer repeats are ignored
        ly = _bbox_center(label)[1]
        row = [
            i for i in side
            if i is not label
            and i["bbox"][0] >= label["bbox"][2] - 5
            and abs(_bbox_center(i)[1] - ly) <= 30
        ]
        # stop at the next text label on this row so we never grab its value
        stop = min((i["bbox"][0] for i in row if not NUMBER.fullmatch(_text(i))),
                   default=float("inf"))
        cands = [i for i in row if NUMBER.fullmatch(_text(i)) and i["bbox"][0] < stop]
        picks[field] = min(cands, key=lambda i: abs(_bbox_center(i)[1] - ly), default=None)

    # if two labels picked the same box, it's ambiguous: leave both empty
    used = [id(p) for p in picks.values() if p is not None]
    return {
        f: (float(_text(p)) if p is not None and used.count(id(p)) == 1 else None)
        for f, p in picks.items()
    }


def _text(item: dict[str, Any]) -> str:
    return str(item["text"]).strip()


def _bbox_center(item: dict[str, Any]) -> tuple[float, float]:
    x1, y1, x2, y2 = item["bbox"]
    return (x1 + x2) / 2, (y1 + y2) / 2


def _header_name(text: str) -> str | None:
    normalized = re.sub(r"[^a-z]", "", text.casefold())
    if normalized in {"code", "coursecode"}:
        return "code"
    if normalized in {"coursetitle", "title"}:
        return "course_title"
    if normalized in {"crd", "cr", "ch", "credit", "credits", "credithour", "credithours"}:
        return "credits"
    if normalized in {"pnt", "pt", "gp", "gps", "gradepoint", "gradepoints", "points"}:
        return "points"
    if normalized in {"grd", "grade"}:
        return "grade"
    if normalized in {"rmk", "remark", "remarks"}:
        return "remarks"
    if len(normalized) >= 6:  # fuzzy only for long headers; short ones (crd/grd/pnt) stay exact
        close = difflib.get_close_matches(
            normalized, ["coursetitle", "coursecode", "credithours", "gradepoints"], n=1, cutoff=0.8)
        if close:
            return {"coursetitle": "course_title", "coursecode": "code",
                    "credithours": "credits", "gradepoints": "points"}[close[0]]
    return None


def _semester_labels(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    labels = sorted(
        (item for item in items if SEMESTER_PATTERN.match(_text(item))),
        key=lambda item: _bbox_center(item)[1],
    )
    bands: list[list[dict[str, Any]]] = []
    for label in labels:
        if not bands or _bbox_center(label)[1] - _bbox_center(bands[-1][0])[1] > 100:
            bands.append([label])
        else:
            bands[-1].append(label)
    return [label for band in bands for label in sorted(band, key=lambda item: item["bbox"][0])]


def _table_split_x(labels: list[dict[str, Any]]) -> float:
    centers = sorted({_bbox_center(item)[0] for item in labels})
    if len(centers) < 2:
        return float("inf")
    largest_gap = max(
        zip(centers, centers[1:]),
        key=lambda pair: pair[1] - pair[0],
    )
    return sum(largest_gap) / 2


def _is_on_side(item: dict[str, Any], split_x: float, is_left: bool) -> bool:
    center_x, _ = _bbox_center(item)
    return center_x < split_x if is_left else center_x >= split_x


def _header_centers(
    items: list[dict[str, Any]],
    semester: dict[str, Any],
    split_x: float,
    is_left: bool,
) -> dict[str, float]:
    _, semester_center_y = _bbox_center(semester)
    centers: dict[str, float] = {}

    for item in items:
        if not _is_on_side(item, split_x, is_left):
            continue
        name = _header_name(_text(item))
        _, center_y = _bbox_center(item)
        if name is not None and abs(center_y - semester_center_y) <= 90:
            centers[name] = _bbox_center(item)[0]

    missing = REQUIRED_COLUMN_NAMES - centers.keys()
    if missing:
        raise ValueError(f"Could not locate table headers: {', '.join(sorted(missing))}")
    return centers


CODE_LOOSE = re.compile(r"^([A-Z0-9]{2,3}?)\s*(\d{3,4})(?!\d)\.?(.*)$", re.IGNORECASE)
PREFIX_LOOKALIKES = str.maketrans({"5": "S", "0": "O", "8": "B", "1": "I"})


def _course_code(text: str) -> tuple[str, str] | None:
    match = CODE_LOOSE.match(text)
    if match is None or not (any(ch.isalpha() for ch in match.group(1)) or match.group(1) == "55"):
        return None
    prefix = match.group(1).replace("l", "I").upper().translate(PREFIX_LOOKALIKES)
    return f"{prefix} {match.group(2)}", match.group(3).strip()


def _course_items(
    items: list[dict[str, Any]],
    semester: dict[str, Any],
    next_semester: dict[str, Any] | None,
    split_x: float,
    is_left: bool,
) -> list[dict[str, Any]]:
    lower_y = semester["bbox"][3]
    upper_y = next_semester["bbox"][1] if next_semester else float("inf")
    found = []

    for item in items:
        text = _text(item)
        x1, y1, _, _ = item["bbox"]
        if not lower_y <= y1 < upper_y or not _is_on_side(item, split_x, is_left):
            continue
        if x1 < (0 if is_left else split_x):
            continue
        parsed_code = _course_code(text)
        if parsed_code is not None:
            found.append((item, parsed_code))

    return [item for item, _ in sorted(found, key=lambda pair: pair[0]["bbox"][1])]


def _summary_start(
    items: list[dict[str, Any]],
    semester: dict[str, Any],
    split_x: float,
    is_left: bool,
    after_y: float,
) -> float:
    summary_labels = ("credits attempted", "credits attempted.", "gpa:", "cgpa:")
    starts = [
        item["bbox"][1]
        for item in items
        if _is_on_side(item, split_x, is_left)
        and item["bbox"][1] > after_y
        and _text(item).casefold().startswith(summary_labels)
    ]
    return min(starts, default=float("inf"))

def _grade_anchors(items, headers, split_x, is_left, lo, hi, course_count):
    ys = [
        _bbox_center(i)[1]
        for i in items
        if _is_on_side(i, split_x, is_left)
        and lo <= i["bbox"][1] < hi
        and abs(_bbox_center(i)[0] - headers["grade"]) < 40
        and re.fullmatch(r"[A-Za-z][+-]?", _text(i))
    ]
    return sorted(ys)[:course_count]

def _reconstruct_table(
    items: list[dict[str, Any]],
    semester: dict[str, Any],
    next_semester: dict[str, Any] | None,
    split_x: float,
    is_left: bool,
) -> dict[str, Any]:
    headers = _header_centers(items, semester, split_x, is_left)
    course_items = _course_items(items, semester, next_semester, split_x, is_left)
    band_lo = semester["bbox"][3]
    band_hi = next_semester["bbox"][1] if next_semester else float("inf")
    grade_ys = _grade_anchors(items, headers, split_x, is_left, band_lo, band_hi, len(course_items))
    course_centers = [_bbox_center(item)[1] for item in course_items]
    rows = []

    for index, course_item in enumerate(course_items):
        row_start = course_item["bbox"][1]
        row_end = (
            course_items[index + 1]["bbox"][1]
            if index + 1 < len(course_items)
            else _summary_start(items, semester, split_x, is_left, row_start)
        )
        row_center_start = (
            (course_centers[index - 1] + course_centers[index]) / 2 - 5
            if index > 0
            else _bbox_center(semester)[1] + 60
        )
        row_center_end = (
            (course_centers[index] + course_centers[index + 1]) / 2 - 5
            if index + 1 < len(course_items)
            else row_end
        )
        row = {column: [] for column in COLUMN_NAMES}

        for item in items:
            x1, y1, _, _ = item["bbox"]
            text = _text(item)
            if not _is_on_side(item, split_x, is_left):
                continue

            parsed_code = _course_code(text)
            if item is course_item:
                code, title_suffix = parsed_code
                row["code"].append(code)
                if title_suffix:
                    row["course_title"].append(title_suffix)
                continue
            if parsed_code is not None:
                continue

            column = min(headers, key=lambda name: abs(_bbox_center(item)[0] - headers[name]))
            if column == "code" and x1 > headers["code"] + 55:
                column = "course_title"
            elif column == "code":
                continue
            if column == "remarks":
                if not band_lo <= item["bbox"][1] < band_hi:
                    continue
            if column == "remarks" and grade_ys:
                y_center = _bbox_center(item)[1]
                nearest = min(range(len(grade_ys)), key=lambda k: abs(grade_ys[k] - y_center))
                if nearest != index:
                    continue
            if column in {"credits", "points", "grade"}:
                center_y = _bbox_center(item)[1]
                if not row_center_start <= center_y < row_center_end:
                    continue
            if column == "remarks":
                if re.fullmatch(r"\d+(?:\.\d+)?", text):
                    continue
                if _header_name(text) == "remarks":
                    continue
                if grade_ys and abs(_bbox_center(item)[1] - grade_ys[index]) > 12:
                    continue
            elif column == "course_title":
                title_start = row_start - 15
                title_end = (
                    course_items[index + 1]["bbox"][1] - 15
                    if index + 1 < len(course_items)
                    else row_end
                )
                if not title_start <= y1 < title_end or re.fullmatch(r"\d+(?:\.\d+)?", text):
                    continue
                text = re.sub(r"^\d+(?=[A-Za-z])", "", text)
            row[column].append(text)

        rows.append({column: " ".join(values) for column, values in row.items()})

    return {"columns": list(COLUMN_NAMES), "rows": rows}

MERGED_NUM_LABEL = re.compile(r"^(\d+(?:\.\d+)?)\s+((?:Credits|GPA|CGPA).*)$", re.IGNORECASE)

def _split_merged(items):
    out = []
    for it in items:
        m = MERGED_NUM_LABEL.match(_text(it))
        if not m:
            out.append(it)
            continue
        x1, y1, x2, y2 = it["bbox"]
        cut = x1 + (x2 - x1) * len(m.group(1)) / len(_text(it))
        out.append({**it, "text": m.group(1), "bbox": [x1, y1, cut, y2]})
        out.append({**it, "text": m.group(2), "bbox": [cut, y1, x2, y2]})
    return out

def reconstruct(ocr_result: dict[str, Any]) -> list[dict[str, Any]]:
    items = _split_merged(ocr_result["items"])    
    labels = _semester_labels(items)
    split_x = _table_split_x(labels)
    semesters = []

    for index, semester in enumerate(labels):
        is_left = _bbox_center(semester)[0] < split_x
        next_semester = next(
            (
                candidate
                for candidate in labels[index + 1 :]
                if (_bbox_center(candidate)[0] < split_x) == is_left
            ),
            None,
        )
        try:
            table = _reconstruct_table(items, semester, next_semester, split_x, is_left)
            semesters.append({
                "semester": _text(semester),
                "table": table,
                "summary": _summary_values(items, semester, next_semester, split_x, is_left),
            })
        except ValueError as e:
            semesters.append({"semester": _text(semester), "error": str(e)})

    return semesters


def print_reconstructed_rows(semesters: list[dict[str, Any]]) -> None:
    for semester in semesters:
        print(semester["semester"])
        print("Summary:", semester.get("summary_text", ""))
        for row in semester["table"]["rows"]:
            print(json.dumps(row, ensure_ascii=False))


def _summary_text(items, semester, next_semester, split_x, is_left) -> str:
    start = _summary_start(items, semester, split_x, is_left, semester["bbox"][3])
    end = next_semester["bbox"][1] if next_semester else float("inf")
    region = [
        i for i in items
        if _is_on_side(i, split_x, is_left) and start <= i["bbox"][1] < end
    ]
    region.sort(key=lambda i: (round(_bbox_center(i)[1] / 15), i["bbox"][0]))
    return " ".join(_text(i) for i in region)


if __name__ == "__main__":
    with OCR_RESULT_PATH.open(encoding="utf-8") as file:
        result = reconstruct(json.load(file))
    print_reconstructed_rows(result)