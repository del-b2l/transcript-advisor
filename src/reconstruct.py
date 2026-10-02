import json
import re
from pathlib import Path
from typing import Any


OCR_RESULT_PATH = Path("data/tmp/ocr_result.json")
COLUMN_NAMES = ("code", "course_title", "credits", "points", "grade", "remarks")
SEMESTER_PATTERN = re.compile(r"^(Fall|Spring|Summer)\s+\d{4}$", re.IGNORECASE)
COURSE_CODE_PATTERN = re.compile(r"^([A-Z]{1,3})\s*(\d{3,4})(.*)$", re.IGNORECASE)


def _text(item: dict[str, Any]) -> str:
    return str(item["text"]).strip()


def _bbox_center(item: dict[str, Any]) -> tuple[float, float]:
    x1, y1, x2, y2 = item["bbox"]
    return (x1 + x2) / 2, (y1 + y2) / 2


def _header_name(text: str) -> str | None:
    normalized = text.casefold().strip()
    if normalized.startswith("cod"):
        return "code"
    if normalized.startswith("cour") and "title" in normalized:
        return "course_title"
    return {
        "crd": "credits",
        "pnt": "points",
        "grd": "grade",
        "rmk": "remarks",
    }.get(normalized)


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

    missing = set(COLUMN_NAMES) - centers.keys()
    if missing:
        raise ValueError(f"Could not locate table headers: {', '.join(sorted(missing))}")
    return centers


def _course_code(text: str) -> tuple[str, str] | None:
    match = COURSE_CODE_PATTERN.match(text)
    if match is None:
        return None
    code = f"{match.group(1).upper()} {match.group(2)}"
    return code, match.group(3).strip()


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


def _reconstruct_table(
    items: list[dict[str, Any]],
    semester: dict[str, Any],
    next_semester: dict[str, Any] | None,
    split_x: float,
    is_left: bool,
) -> dict[str, Any]:
    headers = _header_centers(items, semester, split_x, is_left)
    course_items = _course_items(items, semester, next_semester, split_x, is_left)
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
            if column in {"credits", "points", "grade", "remarks"}:
                center_y = _bbox_center(item)[1]
                if not row_center_start <= center_y < row_center_end:
                    continue
                if column == "remarks" and re.fullmatch(r"\d+(?:\.\d+)?", text):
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


def reconstruct(ocr_result: dict[str, Any]) -> list[dict[str, Any]]:
    items = ocr_result["items"]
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
        table = _reconstruct_table(items, semester, next_semester, split_x, is_left)
        semesters.append({"semester": _text(semester), "table": table})

    return semesters


def print_reconstructed_rows(semesters: list[dict[str, Any]]) -> None:
    for semester in semesters:
        print(semester["semester"])
        for row in semester["table"]["rows"]:
            print(json.dumps(row, ensure_ascii=False))


if __name__ == "__main__":
    with OCR_RESULT_PATH.open(encoding="utf-8") as file:
        result = reconstruct(json.load(file))
    print_reconstructed_rows(result)