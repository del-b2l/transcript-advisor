import json

import streamlit_app
from src.schema.schema import Course, Footer, Semester, Transcript
from src.rules.match import match_courses
from streamlit_app import benchmark_fixture, smoke_test_fixture


def test_plan_review_actions_persist_course_decisions(monkeypatch, tmp_path) -> None:
    rules_path = tmp_path / "study_plan.json"
    initial_rules = {
        "courses": [{"fast_code": "MT 1003", "title": "Calculus"}],
        "equivalences": [{"fast_code": "MT 1003", "accepts": ["MT 1003"]}],
    }

    def load_test_rules(_slug):
        if rules_path.exists():
            return json.loads(rules_path.read_text(encoding="utf-8"))
        return json.loads(json.dumps(initial_rules))

    monkeypatch.setattr(streamlit_app, "STUDY_PLAN_RULES_PATH", rules_path)
    monkeypatch.setattr(streamlit_app, "load_rules", load_test_rules)

    streamlit_app._add_course_equivalence("WT 1003", "MT 1003")
    streamlit_app._add_course_to_study_plan("CS 4045", "Deep Learning")
    streamlit_app._mark_course_as_extra("SL 1000")
    updated_rules = load_test_rules("study_plan_parsed")

    assert "WT 1003" in updated_rules["equivalences"][0]["accepts"]
    assert {"fast_code": "CS 4045", "title": "Deep Learning"} in updated_rules["courses"]
    assert "SL 1000" in updated_rules["ignored_transcript_codes"]
    assert "MT 1003" in [
        item["fast_code"]
        for item in match_courses(["WT1003"], updated_rules)["exempted"]
    ]


def test_review_details_separate_course_semester_and_plan_findings() -> None:
    transcript = Transcript(
        source_university="University ABC",
        semesters=[
            Semester(
                label="Fall 2024",
                courses=[
                    Course(
                        code="CS 4045",
                        title="Deep Learning for Perception",
                        review_reasons=["Grade is not in the known grade set."],
                    )
                ],
                review_reasons=["GPA does not match weighted course points."],
            )
        ],
        footer=Footer(),
        review_reasons=[
            "One or more courses need review.",
            "One or more semesters need review.",
            "Footer credits do not match semester credits.",
        ],
    )

    details = streamlit_app._review_details(transcript)
    plan_rows = streamlit_app._plan_review_rows(
        transcript,
        [{"transcript_code": "CS 4045"}],
    )

    assert details["courses"][0]["course"] == "CS 4045"
    assert details["semesters"] == [
        {"semester": "Fall 2024", "reason": "GPA does not match weighted course points."}
    ]
    assert details["transcript"] == [
        {"reason": "Footer credits do not match semester credits."}
    ]
    assert plan_rows[0]["reason"] == (
        "No study-plan course or accepted equivalent is configured for this code."
    )


def test_study_plan_upload_runs_ocr_then_parser(monkeypatch, tmp_path) -> None:
    upload = tmp_path / "plan.png"
    upload.write_bytes(b"image bytes")
    engine = object()
    ocr_items = [
        {"text": "CS 1001", "bbox": [70, 60, 130, 75]},
        {"text": "Programming", "bbox": [70, 78, 130, 92]},
    ]
    captured = {}

    def fake_run_ocr(page, ocr_engine, *, source_dpi):
        captured["ocr"] = (page.suffix, ocr_engine, source_dpi)
        return ocr_items

    monkeypatch.setattr(streamlit_app, "run_ocr_indra", fake_run_ocr)

    result = streamlit_app.process_study_plan_upload(upload, ocr_engine=engine)

    assert captured["ocr"] == (".png", engine, 300.0)
    assert result["parsed"]["columns"] == 1
    assert result["parsed"]["courses"][0]["fast_code"] == "CS 1001"
    assert result["parsed"]["courses"][0]["title"] == "Programming"


def test_streamlit_fixture_smoke() -> None:
    transcript = smoke_test_fixture("tests/fixtures/ocr_result.example.json", "University ABC")

    assert transcript.source_university == "University ABC"
    assert len(transcript.semesters) == 2
    assert not transcript.needs_review

    metrics = benchmark_fixture("tests/fixtures/ocr_result.example.json")
    assert metrics["semester_count"] == 2
    assert metrics["page_count"] == 1
    assert metrics["seconds_per_page"] >= 0
    assert metrics["peak_memory_bytes"] >= 0
