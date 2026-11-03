import json
import tempfile
import time
from pathlib import Path

import pymupdf

from src.ocr import make_ocr, run_ocr
from src.packet.classify import classify_page

FIRST_PASS_DPI = 150
FINAL_DPI = 300


def _render(
    page,
    dpi: int,
    path: Path,
    timings: dict[str, float | int] | None = None,
) -> None:
    z = dpi / 72
    start = time.perf_counter()
    try:
        page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False, annots=True).save(path)
    finally:
        if timings is not None:
            timings["page_rendering"] = (
                timings.get("page_rendering", 0.0) + time.perf_counter() - start
            )


def _run_ocr_pass(
    image_path: Path,
    ocr,
    timings: dict[str, float | int],
    pass_name: str,
    page_number: int,
) -> list[dict]:
    call_timings: dict[str, float] = {}
    try:
        return run_ocr(image_path, ocr, call_timings)
    finally:
        inference_seconds = call_timings.get("ocr_inference", 0.0)
        for key, elapsed in call_timings.items():
            timings[key] = timings.get(key, 0.0) + elapsed

        calls_key = f"{pass_name}_ocr_calls"
        timings[calls_key] = int(timings.get(calls_key, 0)) + 1
        inference_key = f"{pass_name}_ocr_inference"
        timings[inference_key] = timings.get(inference_key, 0.0) + inference_seconds
        timings[f"{pass_name}_ocr_page_{page_number}_inference_seconds"] = (
            inference_seconds
        )


def process_packet_pages(
    pdf_path: Path,
    out_dir: Path,
    ocr=None,
    timings: dict[str, float | int] | None = None,
) -> list[dict]:
    """
        Classify each PDF page to decide whether it should be kept or skipped.
        Save high-resolution images and OCR results for relevant pages.
        Return: list of the pages it kept, along with their file paths.
    """
    timings = timings if timings is not None else {}
    total_start = time.perf_counter()
    if ocr is None:
        initialization_timings: dict[str, float] = {}
        ocr = make_ocr(initialization_timings)
        timings.update(initialization_timings)
    out_dir.mkdir(parents=True, exist_ok=True)
    kept = []
    open_start = time.perf_counter()
    try:
        doc = pymupdf.open(pdf_path)
        page_count = doc.page_count
    finally:
        timings["pdf_open_page_count"] = (
            timings.get("pdf_open_page_count", 0.0)
            + time.perf_counter() - open_start
        )

    try:
        with tempfile.TemporaryDirectory() as tmp:
            for n, page in enumerate(doc, start=1):
                tmp_img = Path(tmp) / f"p{n}.png"
                _render(page, FIRST_PASS_DPI, tmp_img, timings)
                ocr_items = _run_ocr_pass(
                    tmp_img, ocr, timings, "first_pass", n
                )
                classify_start = time.perf_counter()
                cls = classify_page(ocr_items)
                timings["page_classification"] = (
                    timings.get("page_classification", 0.0)
                    + time.perf_counter() - classify_start
                )
                print(f"page {n}: {cls.label} (form={cls.form_score}, transcript={cls.transcript_score})")
                if cls.label == "skip":
                    continue  # temp image is deleted with the temp dir
                img = out_dir / f"page_{n}.png"
                _render(page, FINAL_DPI, img, timings)
                items = _run_ocr_pass(
                    img, ocr, timings, "second_pass", n
                )
                ocr_path = out_dir / f"page_{n}.ocr.json"
                ocr_path.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
                kept.append({"page": n, "label": cls.label, "image": img, "ocr": ocr_path}) # recording the kept page
    finally:
        doc.close()
        timings["packet_pages"] = page_count
        timings["total_processing"] = time.perf_counter() - total_start
    return kept


if __name__ == "__main__":
    import sys
    timings: dict[str, float | int] = {}
    pages = process_packet_pages(Path(sys.argv[1]), Path(sys.argv[2]), timings=timings)
    print([(p["page"], p["label"]) for p in pages])
    print("timings (s):", timings)