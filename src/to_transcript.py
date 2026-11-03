import json
import re
import sys
import time
from pathlib import Path

from src.schema.schema import Course, Footer, Semester, Transcript

_NUM = re.compile(r"\d+(?:\.\d+)?")

# _NUM_GROUP = r"(\d+(?:\.\d+)?)"
# SUMMARY_PATTERNS = {
#     "credits_attempted": rf"credits\s+attempted\.?\s*:?\s*{_NUM_GROUP}",
#     "credits_earned": rf"credits\s+earned\.?\s*:?\s*{_NUM_GROUP}",
#     "gpa": rf"(?<![a-z])gpa\s*:?\s*{_NUM_GROUP}",
#     "cgpa": rf"cgpa\s*:?\s*{_NUM_GROUP}",
# }


def _num(text: str):
    t = text.strip()
    return float(t) if _NUM.fullmatch(t) else None


def _record_model_validation(timings: dict[str, float] | None, elapsed: float) -> None:
    if timings is not None:
        timings["pydantic_validation"] = (
            timings.get("pydantic_validation", 0.0) + elapsed
        )


def build_course(row: dict, timings: dict[str, float] | None = None) -> Course:
    reasons = []

    title = row.get("course_title", "").strip() or None
    if title is None:
        reasons.append("title missing")

    credits_raw = row.get("credits", "").strip()
    credit_hours = _num(credits_raw)
    if credit_hours is None:
        reasons.append(
            "credit_hours missing" if not credits_raw
            else f"credit_hours unparseable: {credits_raw!r}"
        )

    points_raw = row.get("points", "").strip()
    points = _num(points_raw)
    if points_raw and points is None:
        reasons.append(f"points unparseable: {points_raw!r}")

    grade = row.get("grade", "").strip().rstrip(".").strip() or None
    if grade is None:
        reasons.append("grade missing")

    validation_start = time.perf_counter()
    try:
        return Course(
            code=row["code"],
            title=title,
            credit_hours=credit_hours,
            grade=grade,
            points_earned=points,
            remarks=row.get("remarks", "").strip() or None,
            needs_review=bool(reasons),
            review_reasons=reasons,
        )
    finally:
        _record_model_validation(
            timings, time.perf_counter() - validation_start
        )


def build_semester(
    entry: dict,
    timings: dict[str, float] | None = None,
) -> Semester:
    reasons = []
    courses = [build_course(r, timings) for r in entry["table"]["rows"]]
    if not courses:
        reasons.append("no courses found")

    summary = {}
    values = entry.get("summary", {})
    for field in ("credits_attempted", "credits_earned", "gpa", "cgpa"):
        summary[field] = values.get(field)
        if summary[field] is None:
            reasons.append(f"{field} not found")

    if any(c.needs_review for c in courses):
        reasons.append("one or more courses need review")

    validation_start = time.perf_counter()
    try:
        return Semester(
            label=entry["semester"],
            courses=courses,
            needs_review=bool(reasons),
            review_reasons=reasons,
            **summary,
        )
    finally:
        _record_model_validation(
            timings, time.perf_counter() - validation_start
        )


def build_transcript(
    reconstructed: list[dict],
    source_university: str,
    timings: dict[str, float] | None = None,
) -> Transcript:
    semesters, reasons = [], []
    for entry in reconstructed:
        if "error" in entry:
            reasons.append(f"{entry['semester']}: {entry['error']}")
            continue
        semesters.append(build_semester(entry, timings))

    if not semesters:
        reasons.append("no semesters extracted")
    if any(s.needs_review for s in semesters):
        reasons.append("one or more semesters need review")

    footer_start = time.perf_counter()
    try:
        footer = Footer()  # not extracted yet
    finally:
        _record_model_validation(timings, time.perf_counter() - footer_start)

    validation_start = time.perf_counter()
    try:
        return Transcript(
            source_university=source_university,
            semesters=semesters,
            footer=footer,
            needs_review=bool(reasons),
            review_reasons=reasons,
        )
    finally:
        _record_model_validation(
            timings, time.perf_counter() - validation_start
        )


if __name__ == "__main__":
    from src.reconstruct import reconstruct

    ocr = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    t = build_transcript(reconstruct(ocr), sys.argv[2])
    out = Path(sys.argv[1]).with_name("transcript.json")
    out.write_text(t.model_dump_json(indent=2), encoding="utf-8")
    print(f"wrote {out}, needs_review={t.needs_review}")
    for r in t.review_reasons:
        print(" -", r)
    from src.validate import validate_transcript
    validate_transcript(t)
    for s in t.semesters:
        for r in s.review_reasons:
            print(f"[{s.label}] {r}")
        for c in s.courses:
            for r in c.review_reasons:
                print(f"[{s.label}] {c.code}: {r}")