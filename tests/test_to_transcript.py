from src.to_transcript import build_course, build_semester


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