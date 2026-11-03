"""Benchmark local PDF OCR models and render DPIs without saving OCR text."""

import argparse
import json
import re
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any

import paddle
import paddleocr
from PIL import Image

from src.ocr import make_ocr, run_ocr
from src.pdf_to_images import pdf_to_images
from src.reconstruct import reconstruct
from src.to_transcript import build_transcript
from src.validate import validate_transcript

MODELS = (
    ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),
    ("PP-OCRv4_mobile_det", "en_PP-OCRv4_mobile_rec"),
)
DEFAULT_DPIS = (150, 180, 200, 300)


def _save_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = path.with_suffix(path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary_path.replace(path)


def _page_dimensions(pages: list[Path]) -> list[dict[str, int]]:
    dimensions = []
    for page_number, page in enumerate(pages, start=1):
        with Image.open(page) as image:
            width, height = image.size
        dimensions.append(
            {"page": page_number, "width": width, "height": height}
        )
    return dimensions


def _normalized(value: Any) -> str:
    if isinstance(value, (int, float)):
        return str(round(float(value), 4))
    return re.sub(r"\s+", " ", str(value)).strip().casefold()


def _transcript_values(transcript: dict[str, Any]) -> dict[str, list[Any]]:
    semesters = transcript.get("semesters", [])
    courses = [course for semester in semesters for course in semester.get("courses", [])]
    cgp_values = [semester["cgpa"] for semester in semesters if semester.get("cgpa") is not None]
    footer = transcript.get("footer") or {}
    if footer.get("cgpa_earned") is not None:
        cgp_values.append(footer["cgpa_earned"])
    return {
        "course_codes": [course["code"] for course in courses if course.get("code")],
        "grades": [course["grade"] for course in courses if course.get("grade")],
        "credit_hours": [
            course["credit_hours"]
            for course in courses
            if course.get("credit_hours") is not None
        ],
        "semester_labels": [
            semester["label"] for semester in semesters if semester.get("label")
        ],
        "cgpa": cgp_values,
    }


def _score_values(expected: list[Any], actual: list[Any]) -> dict[str, int | float]:
    expected_counts = Counter(_normalized(value) for value in expected)
    actual_counts = Counter(_normalized(value) for value in actual)
    matched = sum((expected_counts & actual_counts).values())
    expected_count = sum(expected_counts.values())
    actual_count = sum(actual_counts.values())
    return {
        "matched": matched,
        "expected": expected_count,
        "actual": actual_count,
        "precision": matched / actual_count if actual_count else 0.0,
        "recall": matched / expected_count if expected_count else 0.0,
    }


def _accuracy(
    transcript: dict[str, Any],
    ocr_text: str,
    ground_truth: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if ground_truth is None:
        return None

    expected_transcript = ground_truth.get("transcript", ground_truth)
    expected_values = _transcript_values(expected_transcript)
    actual_values = _transcript_values(transcript)
    scores = {
        field: _score_values(expected_values[field], actual_values[field])
        for field in expected_values
    }

    expected_student_info = ground_truth.get("student_information")
    if expected_student_info is None:
        scores["student_information"] = None
    else:
        normalized_text = _normalized(ocr_text)
        matches = sum(
            _normalized(value) in normalized_text
            for value in expected_student_info
            if _normalized(value)
        )
        expected_count = sum(bool(_normalized(value)) for value in expected_student_info)
        scores["student_information"] = {
            "matched": matches,
            "expected": expected_count,
            "recall": matches / expected_count if expected_count else 0.0,
        }
    return scores


def benchmark_pdf(
    pdf_path: Path,
    dpis: tuple[int, ...] = DEFAULT_DPIS,
    ground_truth: dict[str, Any] | None = None,
    report_path: Path | None = None,
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "paddleocr_version": paddleocr.__version__,
        "paddlepaddle_version": paddle.__version__,
        "device": paddle.device.get_device(),
        "dpi_values": list(dpis),
        "models": [],
    }
    if report_path is not None:
        _save_report(report_path, report)

    for detection_model, recognition_model in MODELS:
        print(
            f"Initializing {detection_model} + {recognition_model}",
            flush=True,
        )
        init_timings: dict[str, float] = {}
        engine = make_ocr(
            init_timings,
            text_detection_model_name=detection_model,
            text_recognition_model_name=recognition_model,
        )
        model_result = {
            "text_detection_model": detection_model,
            "text_recognition_model": recognition_model,
            "ocr_initialization_seconds": init_timings["ocr_initialization"],
            "runs": [],
        }
        report["models"].append(model_result)
        if report_path is not None:
            _save_report(report_path, report)
        print(
            f"Model initialization: {init_timings['ocr_initialization']:.2f}s",
            flush=True,
        )

        for dpi in dpis:
            timings: dict[str, float] = {}
            run_start = time.perf_counter()
            with tempfile.TemporaryDirectory(prefix="transcript-advisor-ocr-") as temp:
                pages = pdf_to_images(
                    pdf_path,
                    Path(temp),
                    dpi=dpi,
                    timings=timings,
                )
                image_dimensions = _page_dimensions(pages)
                total_image_bytes = sum(page.stat().st_size for page in pages)
                reconstructed = []
                text_items = []
                for page in pages:
                    items = run_ocr(page, engine, timings)
                    text_items.extend(item["text"] for item in items)
                    reconstruction_start = time.perf_counter()
                    reconstructed.extend(reconstruct({"items": items}))
                    timings["reconstruction"] = (
                        timings.get("reconstruction", 0.0)
                        + time.perf_counter() - reconstruction_start
                    )

                validation_before_build = timings.get("pydantic_validation", 0.0)
                build_start = time.perf_counter()
                transcript = build_transcript(reconstructed, "benchmark", timings)
                build_elapsed = time.perf_counter() - build_start
                timings["transcript_building"] = max(
                    0.0,
                    build_elapsed
                    - (
                        timings.get("pydantic_validation", 0.0)
                        - validation_before_build
                    ),
                )
                validation_start = time.perf_counter()
                validate_transcript(transcript)
                timings["transcript_validation"] = (
                    time.perf_counter() - validation_start
                )
                transcript_data = transcript.model_dump(mode="json")
                accuracy = _accuracy(
                    transcript_data,
                    " ".join(text_items),
                    ground_truth,
                )

            total_seconds = time.perf_counter() - run_start
            run = {
                "dpi": dpi,
                "page_count": len(pages),
                "image_dimensions": image_dimensions,
                "png_bytes_total": total_image_bytes,
                "png_bytes_per_page": (
                    total_image_bytes / len(pages) if pages else 0
                ),
                "timings_seconds": timings,
                "total_processing_seconds": total_seconds,
                "cold_total_seconds": (
                    total_seconds + init_timings["ocr_initialization"]
                ),
                "accuracy": accuracy,
            }
            model_result["runs"].append(run)
            if report_path is not None:
                _save_report(report_path, report)
            print(
                f"{detection_model} + {recognition_model} at {dpi} DPI: "
                f"{total_seconds:.2f}s",
                flush=True,
            )
    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Benchmark local PDF rendering/OCR at 150, 180, 200, and 300 DPI "
            "with PP-OCRv6 medium and PP-OCRv4 mobile."
        )
    )
    parser.add_argument("pdf", type=Path, help="Local PDF to benchmark")
    parser.add_argument(
        "--ground-truth",
        type=Path,
        help=(
            "Manually verified transcript JSON, optionally wrapped as "
            "{'transcript': {...}, 'student_information': [...]}"
        ),
    )
    parser.add_argument(
        "--dpis",
        type=int,
        nargs="+",
        default=list(DEFAULT_DPIS),
        help="Render DPIs to compare (default: 150 180 200 300)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Optional local JSON report path; report contains metrics, not OCR text",
    )
    args = parser.parse_args()

    ground_truth = None
    if args.ground_truth is not None:
        ground_truth = json.loads(args.ground_truth.read_text(encoding="utf-8"))

    report = benchmark_pdf(
        args.pdf,
        tuple(args.dpis),
        ground_truth,
        report_path=args.output,
    )
    rendered = json.dumps(report, indent=2, ensure_ascii=False)
    if args.output is not None:
        _save_report(args.output, report)
    print(rendered)


if __name__ == "__main__":
    main()
