import json
from pathlib import Path

import numpy as np

import src.benchmark_ocr as benchmark_ocr
from src.benchmark_ocr import _accuracy, _page_dimensions
from src.ocr import run_ocr
from src.pdf_to_images import pdf_to_images
from src.reconstruct import reconstruct
from src.to_transcript import build_transcript


def test_pdf_rendering_records_open_and_render_timings(tmp_path):
    import pymupdf

    pdf_path = tmp_path / "one-page.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(pdf_path)
    doc.close()

    timings = {}
    pages = pdf_to_images(pdf_path, tmp_path / "rendered", dpi=72, timings=timings)

    assert len(pages) == 1
    assert timings["pdf_open_page_count"] >= 0
    assert timings["page_rendering"] >= 0


def test_benchmark_page_dimensions_report_actual_rendered_size(tmp_path):
    import pymupdf

    pdf_path = tmp_path / "dimension-check.pdf"
    doc = pymupdf.open()
    doc.new_page(width=432, height=648)
    doc.save(pdf_path)
    doc.close()

    pages = pdf_to_images(pdf_path, tmp_path / "rendered-dimensions", dpi=72)

    assert _page_dimensions(pages) == [
        {"page": 1, "width": 432, "height": 648}
    ]


def test_benchmark_records_dimensions_before_temporary_images_are_removed(
    tmp_path, monkeypatch
):
    import pymupdf

    pdf_path = tmp_path / "temporary-image.pdf"
    doc = pymupdf.open()
    doc.new_page(width=432, height=648)
    doc.save(pdf_path)
    doc.close()

    rendered_paths = []
    original_pdf_to_images = benchmark_ocr.pdf_to_images

    def tracked_pdf_to_images(*args, **kwargs):
        pages = original_pdf_to_images(*args, **kwargs)
        rendered_paths.extend(pages)
        return pages

    def fake_make_ocr(timings, **_kwargs):
        timings["ocr_initialization"] = 0.0
        return object()

    monkeypatch.setattr(benchmark_ocr, "pdf_to_images", tracked_pdf_to_images)
    monkeypatch.setattr(benchmark_ocr, "make_ocr", fake_make_ocr)
    monkeypatch.setattr(
        benchmark_ocr,
        "run_ocr",
        lambda _path, _engine, timings: timings.update(ocr_inference=0.0) or [],
    )
    monkeypatch.setattr(benchmark_ocr, "reconstruct", lambda _ocr: [])
    monkeypatch.setattr(
        benchmark_ocr,
        "build_transcript",
        lambda *_args, **_kwargs: type(
            "TranscriptStub", (), {"model_dump": lambda _self, mode: {}}
        )(),
    )
    monkeypatch.setattr(benchmark_ocr, "validate_transcript", lambda _transcript: None)

    report = benchmark_ocr.benchmark_pdf(pdf_path, dpis=(72,))

    assert len(rendered_paths) == 2
    assert report["models"][0]["runs"][0]["image_dimensions"] == [
        {"page": 1, "width": 432, "height": 648}
    ]
    assert report["models"][1]["runs"][0]["image_dimensions"] == [
        {"page": 1, "width": 432, "height": 648}
    ]
    assert all(not path.exists() for path in rendered_paths)


def test_accuracy_reports_field_counts_without_values():
    ground_truth = {
        "transcript": {
            "semesters": [
                {
                    "label": "Fall 2025",
                    "cgpa": 3.5,
                    "courses": [
                        {"code": "CS 1001", "grade": "A", "credit_hours": 3}
                    ],
                }
            ],
            "footer": {"cgpa_earned": 3.5},
        },
        "student_information": ["Student ID 123"],
    }
    actual = {
        "semesters": [
            {
                "label": "Fall 2025",
                "cgpa": 3.5,
                "courses": [
                    {"code": "CS 1001", "grade": "A", "credit_hours": 3.0}
                ],
            }
        ],
        "footer": {"cgpa_earned": 3.5},
    }

    result = _accuracy(actual, "Student ID 123", ground_truth)

    assert result["course_codes"]["matched"] == 1
    assert result["grades"]["matched"] == 1
    assert result["credit_hours"]["matched"] == 1
    assert result["semester_labels"]["matched"] == 1
    assert result["cgpa"]["matched"] == 2
    assert result["student_information"]["matched"] == 1
    assert "Student ID 123" not in str(result)


def test_ocr_inference_and_conversion_are_timed_separately(tmp_path):
    class FakeOcr:
        def predict(self, image_path):
            return [
                {
                    "rec_texts": ["CS 1001"],
                    "rec_scores": [0.99],
                    "rec_polys": [np.array([[0, 0], [10, 0], [10, 5], [0, 5]])],
                }
            ]

    timings = {}
    items = run_ocr(tmp_path / "unused.png", FakeOcr(), timings)

    assert items == [
        {"text": "CS 1001", "confidence": 0.99, "bbox": [0, 0, 10, 5]}
    ]
    assert timings["ocr_inference"] >= 0
    assert timings["ocr_result_conversion"] >= 0


def test_transcript_construction_records_pydantic_validation_time():
    payload = json.loads(
        Path("tests/fixtures/ocr_result.example.json").read_text(encoding="utf-8")
    )
    timings = {}
    transcript = build_transcript(reconstruct(payload), "University ABC", timings)

    assert transcript.semesters
    assert timings["pydantic_validation"] >= 0
