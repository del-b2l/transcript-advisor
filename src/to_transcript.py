import json
import re
import sys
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


def build_course(row: dict) -> Course:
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


def build_semester(entry: dict) -> Semester:
    reasons = []
    courses = [build_course(r) for r in entry["table"]["rows"]]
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

    return Semester(
        label=entry["semester"],
        courses=courses,
        needs_review=bool(reasons),
        review_reasons=reasons,
        **summary,
    )


def build_transcript(reconstructed: list[dict], source_university: str) -> Transcript:
    semesters, reasons = [], []
    for entry in reconstructed:
        if "error" in entry:
            reasons.append(f"{entry['semester']}: {entry['error']}")
            continue
        semesters.append(build_semester(entry))

    if not semesters:
        reasons.append("no semesters extracted")
    if any(s.needs_review for s in semesters):
        reasons.append("one or more semesters need review")

    return Transcript(
        source_university=source_university,
        semesters=semesters,
        footer=Footer(),  # not extracted yet
        needs_review=bool(reasons),
        review_reasons=reasons,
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