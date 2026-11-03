"""Comprehensive test suite for Indra OCR adapter (src/ocr_indra.py).

Tests synthetic documents only:
1. Empty synthetic page (NumPy array, PDF).
2. Synthetic printed text with verified coordinates.
3. Coordinate scaling for 150 DPI (scale=2.0) and 300 DPI (scale=1.0).
4. Mode auto vs mode ocr on synthetic text-layer PDF (verifying page.source).
5. Synthetic image-only scanned PDF (verifying page.source fallback).
6. Strict DPI verification and ValueError raising when unknown.
7. Confidence clamping to [0.0, 1.0].
8. Process memory measurement (baseline, init, inference, total peak).
"""

import ctypes
from ctypes import wintypes
import os
import sys
import time
from pathlib import Path

# Ensure project root is in sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import cv2
import numpy as np
import pypdfium2 as pdfium
try:
    import pytest
except ImportError:
    class _RaisesContext:
        def __init__(self, exc_type, match=None):
            self.exc_type = exc_type
            self.match = match
        def __enter__(self):
            return self
        def __exit__(self, exc_type, exc_val, exc_tb):
            if exc_val is None:
                raise AssertionError(f"Expected exception {self.exc_type.__name__} but none was raised")
            if not isinstance(exc_val, self.exc_type):
                return False
            if self.match and self.match not in str(exc_val):
                raise AssertionError(f"Expected {self.match!r} in {str(exc_val)!r}")
            return True

    class _MockPytest:
        @staticmethod
        def raises(exc_type, match=None):
            return _RaisesContext(exc_type, match)

    pytest = _MockPytest()

from src.ocr_indra import (
    TARGET_DPI,
    calculate_scale_factor,
    extract_image_dpi,
    make_ocr_indra,
    run_ocr_indra,
)


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


def get_working_set_mb() -> float:
    GetProcessMemoryInfo = ctypes.windll.psapi.GetProcessMemoryInfo
    GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.WorkingSetSize / (1024 * 1024)


def get_peak_working_set_mb() -> float:
    GetProcessMemoryInfo = ctypes.windll.psapi.GetProcessMemoryInfo
    GetProcessMemoryInfo.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
        wintypes.DWORD,
    ]
    GetProcessMemoryInfo.restype = wintypes.BOOL
    counters = PROCESS_MEMORY_COUNTERS()
    counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
    GetProcessMemoryInfo(ctypes.windll.kernel32.GetCurrentProcess(), ctypes.byref(counters), counters.cb)
    return counters.PeakWorkingSetSize / (1024 * 1024)


def create_synthetic_text_pdf(path: Path, text: str = "CS 1001 PROGRAMMING FUNDAMENTALS") -> None:
    """Generate a minimal valid PDF with a true digital text layer."""
    stream_content = f"BT\n/F1 14 Tf\n72 700 Td\n({text}) Tj\nET\n".encode("latin1")
    stream_len = len(stream_content)

    pdf_bytes = (
        b"%PDF-1.4\n"
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n"
        + f"5 0 obj << /Length {stream_len} >> stream\n".encode("latin1")
        + stream_content
        + b"endstream\nendobj\n"
        b"xref\n0 6\n"
        b"0000000000 65535 f \n"
        b"0000000009 00000 n \n"
        b"0000000058 00000 n \n"
        b"0000000115 00000 n \n"
        b"0000000229 00000 n \n"
        b"0000000298 00000 n \n"
        b"trailer << /Size 6 /Root 1 0 R >>\n"
        b"startxref\n422\n%%EOF\n"
    )
    path.write_bytes(pdf_bytes)


def create_synthetic_scanned_pdf(path: Path, text: str = "SCANNED IMAGE ONLY TEST") -> None:
    """Generate a synthetic scanned (image-only) PDF with no text layer."""
    img = np.full((1100, 850, 3), 255, dtype=np.uint8)
    cv2.putText(img, text, (100, 200), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 3)

    temp_jpg = path.with_suffix(".temp.jpg")
    cv2.imwrite(str(temp_jpg), img)
    try:
        doc = pdfium.PdfDocument.new()
        page = doc.new_page(612, 792)
        image_obj = pdfium.PdfImage.new(doc)
        image_obj.load_jpeg(str(temp_jpg))
        image_obj.set_matrix(pdfium.PdfMatrix(612, 0, 0, 792, 0, 0))
        page.insert_obj(image_obj)
        page.gen_content()
        doc.save(str(path))
        doc.close()
    finally:
        if temp_jpg.exists():
            temp_jpg.unlink()


def test_empty_page_handling(tmp_path):
    """Verify empty synthetic pages return an empty list."""
    ocr = make_ocr_indra(threads=1, mode="ocr")

    # Empty NumPy array at 300 DPI
    empty_arr = np.full((3300, 2550), 255, dtype=np.uint8)
    results = run_ocr_indra(empty_arr, ocr=ocr, source_dpi=300.0)
    assert results == []

    # Empty PDF page
    doc = pdfium.PdfDocument.new()
    doc.new_page(612, 792)
    empty_pdf = tmp_path / "empty.pdf"
    doc.save(str(empty_pdf))
    doc.close()

    pdf_results = run_ocr_indra(empty_pdf, ocr=ocr)
    assert pdf_results == []


def test_coordinate_scaling_calculation():
    """Verify exact coordinate scaling formula for 150, 200, and 300 DPI."""
    assert calculate_scale_factor(300.0) == 1.0
    assert calculate_scale_factor(150.0) == 2.0
    assert calculate_scale_factor(200.0) == 1.5

    with pytest.raises(ValueError):
        calculate_scale_factor(0.0)
    with pytest.raises(ValueError):
        calculate_scale_factor(-100.0)


def test_unknown_dpi_raises_value_error():
    """Verify that omitting source_dpi on raw arrays or images without metadata raises ValueError."""
    ocr = make_ocr_indra(threads=1, mode="ocr")
    raw_arr = np.full((500, 500), 255, dtype=np.uint8)

    with pytest.raises(ValueError, match="DPI is unknown"):
        run_ocr_indra(raw_arr, ocr=ocr, source_dpi=None)


def test_synthetic_text_coordinates_at_150_and_300_dpi():
    """Verify coordinates scale accurately for 150 DPI and 300 DPI images."""
    ocr = make_ocr_indra(threads=1, mode="ocr")

    # 300 DPI synthetic image
    img_300 = np.full((3300, 2550), 255, dtype=np.uint8)
    cv2.putText(img_300, "CS 1001 PROGRAMMING FUNDAMENTALS", (300, 500), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0,), 3)

    results_300 = run_ocr_indra(img_300, ocr=ocr, source_dpi=300.0)
    assert len(results_300) == 1
    item_300 = results_300[0]
    assert "PROGRAMMING" in item_300["text"]
    assert 290 <= item_300["bbox"][0] <= 315
    assert 460 <= item_300["bbox"][1] <= 480
    assert 0.0 <= item_300["confidence"] <= 1.0

    # 150 DPI synthetic image (half dimensions, coordinates at 150, 250)
    img_150 = np.full((1650, 1275), 255, dtype=np.uint8)
    cv2.putText(img_150, "CS 1001 PROGRAMMING FUNDAMENTALS", (150, 250), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (0,), 2)

    results_150 = run_ocr_indra(img_150, ocr=ocr, source_dpi=150.0)
    assert len(results_150) == 1
    item_150 = results_150[0]
    # Coordinates in 150 DPI should be scaled by 2.0 to 300 DPI pixels (~300, ~500)
    assert 280 <= item_150["bbox"][0] <= 325
    assert 450 <= item_150["bbox"][1] <= 510


def test_mode_auto_vs_mode_ocr_on_text_layer_pdf(tmp_path):
    """Verify mode='auto' exercises PDF text layer (source='text') and mode='ocr' forces OCR (source='ocr')."""
    pdf_path = tmp_path / "text_layer.pdf"
    create_synthetic_text_pdf(pdf_path, text="CS 1001 PROGRAMMING FUNDAMENTALS")

    # Mode AUTO on text PDF
    timings_auto = {}
    ocr_auto = make_ocr_indra(threads=1, mode="auto")
    results_auto = run_ocr_indra(pdf_path, ocr=ocr_auto, timings=timings_auto)

    assert len(results_auto) >= 1
    assert "PROGRAMMING" in results_auto[0]["text"]
    assert timings_auto["ocr_indra_page_source"] == "text"

    # Mode OCR on text PDF
    timings_ocr = {}
    ocr_forced = make_ocr_indra(threads=1, mode="ocr")
    results_ocr = run_ocr_indra(pdf_path, ocr=ocr_forced, timings=timings_ocr)

    assert len(results_ocr) >= 1
    assert "PROGRAMMING" in results_ocr[0]["text"]
    assert timings_ocr["ocr_indra_page_source"] == "ocr"


def test_mode_auto_on_scanned_image_pdf(tmp_path):
    """Verify mode='auto' correctly detects missing text layer and falls back to visual OCR."""
    pdf_path = tmp_path / "scanned_doc.pdf"
    create_synthetic_scanned_pdf(pdf_path, text="SCANNED IMAGE ONLY TEST")

    timings_auto = {}
    ocr_auto = make_ocr_indra(threads=1, mode="auto")
    results_auto = run_ocr_indra(pdf_path, ocr=ocr_auto, timings=timings_auto)

    assert len(results_auto) >= 1
    assert "SCANNED" in results_auto[0]["text"]
    # Because there is no digital text layer, auto mode falls back to OCR
    assert timings_auto["ocr_indra_page_source"] == "ocr"


def test_memory_measurements_and_2gb_constraint():
    """Verify initialization, inference, and total peak memory under 2 GB limit."""
    base_ram = get_working_set_mb()

    init_timings = {}
    engine = make_ocr_indra(timings=init_timings, threads=1, mode="ocr")
    post_init_ws = get_working_set_mb()

    synthetic_page = np.full((3300, 2550), 255, dtype=np.uint8)
    cv2.putText(synthetic_page, "MEMORY EVALUATION TEST", (200, 400), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0,), 3)

    inference_timings = {}
    run_ocr_indra(synthetic_page, ocr=engine, source_dpi=300.0, timings=inference_timings)
    post_inf_ws = get_working_set_mb()
    peak_working_set = get_peak_working_set_mb()

    init_overhead = max(0.0, post_init_ws - base_ram)
    inf_overhead = max(0.0, post_inf_ws - post_init_ws)

    print("\n--- Memory Profile Breakdown ---")
    print(f"Base Working Set: {base_ram:.2f} MB")
    print(f"Post-Init Working Set: {post_init_ws:.2f} MB (Init overhead: {init_overhead:.2f} MB)")
    print(f"Post-Inference Working Set: {post_inf_ws:.2f} MB (Inference incremental: {inf_overhead:.2f} MB)")
    print(f"Total Peak Working Set (High-Water Mark): {peak_working_set:.2f} MB")
    print(f"2 GB Limit: 2048.00 MB")
    print(f"Headroom: {2048.00 - peak_working_set:.2f} MB")

    assert peak_working_set <= 2048.0, f"Exceeded 2 GB limit: {peak_working_set:.2f} MB"


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        print("\n1. Testing empty page handling...")
        test_empty_page_handling(tmp)
        print("PASS")

        print("\n2. Testing coordinate scaling calculation...")
        test_coordinate_scaling_calculation()
        print("PASS")

        print("\n3. Testing unknown DPI raises ValueError...")
        test_unknown_dpi_raises_value_error()
        print("PASS")

        print("\n4. Testing synthetic text coordinates at 150 and 300 DPI...")
        test_synthetic_text_coordinates_at_150_and_300_dpi()
        print("PASS")

        print("\n5. Testing mode='auto' vs mode='ocr' on text-layer PDF...")
        test_mode_auto_vs_mode_ocr_on_text_layer_pdf(tmp)
        print("PASS")

        print("\n6. Testing mode='auto' on scanned image PDF (fallback)...")
        test_mode_auto_on_scanned_image_pdf(tmp)
        print("PASS")

        print("\n7. Testing memory measurements and 2 GB constraint...")
        test_memory_measurements_and_2gb_constraint()
        print("PASS")

    print("\nALL 7 TEST SUITES PASSED SUCCESSFULLY!")
