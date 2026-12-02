from src.to_transcript import build_course, build_semester
from src.reconstruct import _course_code, reconstruct


def test_missing_credits_flagged_not_zero():
    c = build_course({"code": "CS 1001", "course_title": "Intro", "credits": "",
                      "points": "", "grade": "A", "remarks": ""})
    assert c.credit_hours is None
    assert c.needs_review
    assert "credit_hours missing" in c.review_reasons


def test_summary_parsing():
    entry = {
        "semester": "Fall 2023",
        "table": {"rows": [{"code": "CS 1001", "course_title": "Intro",
                            "credits": "3", "points": "12", "grade": "A", "remarks": ""}]},
        "summary": {"credits_attempted": 15.0, "credits_earned": 15.0, "gpa": 3.5, "cgpa": 3.6}
    }
    s = build_semester(entry)
    assert (s.credits_attempted, s.gpa, s.cgpa) == (15.0, 3.5, 3.6)
    assert not s.needs_review


def test_reconstruct_course_headers_without_remarks_column():
    items = [
        {"text": "Fall 2025", "bbox": [20, 10, 100, 30]},
        {"text": "Spring 2026", "bbox": [520, 10, 620, 30]},
    ]
    columns = [
        ("Course Code", "code", 20),
        ("Course Title", "title", 80),
        ("CH", "credit_hours", 155),
        ("Grade", "grade", 210),
        ("GPs", "points", 260),
    ]
    for offset in (0, 500):
        for label, _, x in columns:
            items.append({"text": label, "bbox": [offset + x, 40, offset + x + 50, 60]})

    items.extend(
        [
            {"text": "CS 1001", "bbox": [25, 90, 85, 110]},
            {"text": "Programming Basics", "bbox": [85, 90, 150, 110]},
            {"text": "3", "bbox": [160, 90, 170, 110]},
            {"text": "A", "bbox": [215, 90, 230, 110]},
            {"text": "4.00", "bbox": [265, 90, 290, 110]},
            {"text": "CS 1002", "bbox": [525, 90, 585, 110]},
            {"text": "Data Structures", "bbox": [585, 90, 650, 110]},
            {"text": "3", "bbox": [660, 90, 670, 110]},
            {"text": "B", "bbox": [715, 90, 730, 110]},
            {"text": "3.00", "bbox": [765, 90, 790, 110]},
        ]
    )

    semesters = reconstruct({"items": items})

    assert [semester["semester"] for semester in semesters] == ["Fall 2025", "Spring 2026"]
    assert [semester["table"]["rows"][0]["code"] for semester in semesters] == ["CS 1001", "CS 1002"]
    assert semesters[0]["table"]["rows"][0]["credits"] == "3"
    assert semesters[0]["table"]["rows"][0]["grade"] == "A"
    assert semesters[0]["table"]["rows"][0]["points"] == "4.00"


def test_course_code_parser_handles_compact_prefix_and_adjacent_title():
    assert _course_code("CL1001") == ("CL 1001", "")
    assert _course_code("MT 1001Calculus and Analytical Geometry") == (
        "MT 1001",
        "Calculus and Analytical Geometry",
    )