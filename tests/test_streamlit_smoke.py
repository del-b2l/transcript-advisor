from streamlit_app import benchmark_fixture, smoke_test_fixture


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
