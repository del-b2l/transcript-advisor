"""Indra OCR engine adapter for controlled OCR evaluation.

This module wraps `indra-ocr` to provide an interface compatible with `src/ocr.py`.
It extracts line-level text, confidence, and bounding boxes, converting all coordinates
to 300-DPI pixel space so they can be consumed directly by downstream reconstruct
and form-parsing pipelines without modifying existing code.
"""

from __future__ import annotations

import struct
import time
from pathlib import Path
from typing import Any

import cv2
from src import indra_ocr
import numpy as np

TARGET_DPI: float = 300.0
DEFAULT_INDRA_DPI: float = 200.0


def make_ocr_indra(
    timings: dict[str, float] | None = None,
    *,
    threads: int = 1,
    dpi: float = DEFAULT_INDRA_DPI,
    mode: str = "ocr",
) -> indra_ocr.document.Converter:
    """Initialize an Indra OCR Converter instance using 1 thread (no multiprocessing).

    Args:
        timings: Optional telemetry dictionary for recording initialization elapsed time.
        threads: Thread count for ONNX Runtime (strictly 1 worker, 1 thread).
        dpi: Internal PDF rasterization DPI (default 200.0).
        mode: Operation mode ("auto" uses PDF text layer where valid; "ocr" forces visual OCR).

    Returns:
        An initialized indra_ocr.document.Converter instance.
    """
    start = time.perf_counter()
    try:
        return indra_ocr.load(threads=threads, dpi=dpi, mode=mode)
    finally:
        if timings is not None:
            timings["ocr_initialization"] = (
                timings.get("ocr_initialization", 0.0) + time.perf_counter() - start
            )


def extract_image_dpi(image_path: str | Path) -> float | None:
    """Extract verified DPI metadata from image file headers (PNG pHYs or JPEG JFIF).

    Returns:
        DPI as a float if present and valid; otherwise None.
    """
    path = Path(image_path)
    if not path.is_file():
        return None

    try:
        with open(path, "rb") as f:
            header = f.read(4096)
    except OSError:
        return None

    # Check for PNG pHYs chunk
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        offset = 8
        while offset + 8 <= len(header):
            length, chunk_type = struct.unpack(">I4s", header[offset : offset + 8])
            offset += 8
            if chunk_type == b"pHYs" and offset + 9 <= len(header):
                ppux, _ppuy, unit = struct.unpack(">IIB", header[offset : offset + 9])
                if unit == 1 and ppux > 0:  # 1 = metre
                    return round(float(ppux) * 0.0254, 2)
            offset += length + 4  # skip data + 4-byte CRC
            if chunk_type == b"IDAT":  # stopped before image data
                break

    # Check for JPEG JFIF header
    elif header.startswith(b"\xff\xd8"):
        offset = 2
        while offset + 4 <= len(header):
            marker, length = struct.unpack(">HH", header[offset : offset + 4])
            if marker == 0xFFE0 and header[offset + 4 : offset + 9] == b"JFIF\x00":
                units, x_dens, _y_dens = struct.unpack(
                    ">BHH", header[offset + 11 : offset + 16]
                )
                if units == 1 and x_dens > 0:  # 1 = dots per inch
                    return float(x_dens)
                elif units == 2 and x_dens > 0:  # 2 = dots per cm
                    return round(float(x_dens) * 2.54, 2)
            offset += 2 + length

    return None


def calculate_scale_factor(source_dpi: float) -> float:
    """Calculate the coordinate scaling factor to normalize coordinates to 300-DPI pixels.

    Formula:
        scale_factor = 300.0 / source_dpi
        x_300 = x_source * scale_factor
        y_300 = y_source * scale_factor

    Verifications:
        - 150 DPI: 300.0 / 150.0 = 2.0000
        - 200 DPI: 300.0 / 200.0 = 1.5000
        - 300 DPI: 300.0 / 300.0 = 1.0000
    """
    if source_dpi <= 0:
        raise ValueError(f"source_dpi must be positive, got {source_dpi}")
    return TARGET_DPI / float(source_dpi)


def run_ocr_indra(
    image_or_pdf_page: Any,
    ocr: indra_ocr.document.Converter | None = None,
    timings: dict[str, float] | None = None,
    *,
    source_dpi: float | None = None,
    mode: str = "ocr",
    page_index: int = 0,
) -> list[dict[str, Any]]:
    """Run line-level OCR using Indra and return results matching the src/ocr.py format.

    Supports:
        - PDF files (Path or str): Uses Indra's native PDF pipeline (`conv.pdf_page`),
          exercising true digital text-layer extraction in `mode="auto"` or visual OCR in `mode="ocr"`.
        - Image files (Path or str): Extracts verified DPI metadata or requires explicit `source_dpi`.
        - NumPy arrays (2D grayscale or 3D BGR): Requires explicit `source_dpi`.

    Output format:
        [
            {
                "text": "...",
                "confidence": 0.985,  # strictly clamped to [0.0, 1.0]
                "bbox": [x1, y1, x2, y2],  # coordinates scaled to 300-DPI pixels
            },
            ...
        ]

    Raises:
        ValueError: If DPI cannot be verified from metadata and source_dpi is not provided.
        FileNotFoundError: If input file path does not exist.
        TypeError: If input type is unsupported.
    """
    ocr = ocr or make_ocr_indra(timings=timings, threads=1, mode=mode)

    # -------------------------------------------------------------
    # Case 1: PDF Document Input
    # -------------------------------------------------------------
    if isinstance(image_or_pdf_page, (str, Path)) and str(image_or_pdf_page).lower().endswith(".pdf"):
        pdf_path = Path(image_or_pdf_page).resolve()
        if not pdf_path.is_file():
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")

        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(pdf_path))
        try:
            if page_index < 0 or page_index >= len(doc):
                raise IndexError(f"page_index {page_index} out of range for PDF with {len(doc)} pages")

            page_obj = doc[page_index]
            # Derive DPI directly from actual PDF rendering scale:
            # page_scale(page) computes pixels per PDF point. 72 points = 1 inch.
            render_scale = ocr.page_scale(page_obj)
            effective_source_dpi = render_scale * 72.0
            scale_factor = calculate_scale_factor(effective_source_dpi)

            inference_start = time.perf_counter()
            try:
                # Exercise Indra's native PDF pipeline (text layer in auto mode, OCR in ocr mode)
                page_output = ocr.pdf_page(str(pdf_path), doc, page_index)
            finally:
                if timings is not None:
                    timings["ocr_inference"] = (
                        timings.get("ocr_inference", 0.0)
                        + time.perf_counter() - inference_start
                    )
        finally:
            doc.close()

    # -------------------------------------------------------------
    # Case 2: Image File Input (PNG, JPEG, TIFF, BMP, WebP)
    # -------------------------------------------------------------
    elif isinstance(image_or_pdf_page, (str, Path)):
        img_path = Path(image_or_pdf_page).resolve()
        if not img_path.is_file():
            raise FileNotFoundError(f"Image file not found: {img_path}")

        # Resolve DPI strictly: metadata or explicit parameter
        if source_dpi is not None:
            effective_source_dpi = float(source_dpi)
        else:
            meta_dpi = extract_image_dpi(img_path)
            if meta_dpi is not None and meta_dpi > 0:
                effective_source_dpi = meta_dpi
            else:
                raise ValueError(
                    f"DPI is unknown for image file '{img_path.name}'. "
                    "Image file header does not contain verified DPI metadata. "
                    "An explicit 'source_dpi' parameter must be provided."
                )

        scale_factor = calculate_scale_factor(effective_source_dpi)

        prep_start = time.perf_counter()
        gray = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
        if gray is None:
            raise ValueError(f"Could not decode image from '{img_path}'")
        if timings is not None:
            timings["ocr_image_preparation"] = (
                timings.get("ocr_image_preparation", 0.0)
                + time.perf_counter() - prep_start
            )

        inference_start = time.perf_counter()
        try:
            page_output = ocr.ocr(gray, turn=True)
        finally:
            if timings is not None:
                timings["ocr_inference"] = (
                    timings.get("ocr_inference", 0.0)
                    + time.perf_counter() - inference_start
                )

    # -------------------------------------------------------------
    # Case 3: In-Memory NumPy Array (Grayscale or Color)
    # -------------------------------------------------------------
    elif isinstance(image_or_pdf_page, np.ndarray):
        if source_dpi is None:
            raise ValueError(
                "DPI is unknown for raw NumPy array input. "
                "An explicit 'source_dpi' parameter must be provided."
            )
        effective_source_dpi = float(source_dpi)
        scale_factor = calculate_scale_factor(effective_source_dpi)

        prep_start = time.perf_counter()
        if image_or_pdf_page.ndim == 3:
            gray = cv2.cvtColor(image_or_pdf_page, cv2.COLOR_BGR2GRAY)
        elif image_or_pdf_page.ndim == 2:
            gray = image_or_pdf_page
        else:
            raise ValueError(f"NumPy array must be 2D or 3D, got ndim={image_or_pdf_page.ndim}")

        if timings is not None:
            timings["ocr_image_preparation"] = (
                timings.get("ocr_image_preparation", 0.0)
                + time.perf_counter() - prep_start
            )

        inference_start = time.perf_counter()
        try:
            page_output = ocr.ocr(gray, turn=True)
        finally:
            if timings is not None:
                timings["ocr_inference"] = (
                    timings.get("ocr_inference", 0.0)
                    + time.perf_counter() - inference_start
                )

    # -------------------------------------------------------------
    # Case 4: PyMuPDF Page Object (if passed in packet workflows)
    # -------------------------------------------------------------
    elif hasattr(image_or_pdf_page, "get_pixmap"):
        # pymupdf.Page
        render_dpi = int(source_dpi) if source_dpi is not None else int(ocr.dpi)
        effective_source_dpi = float(render_dpi)
        scale_factor = calculate_scale_factor(effective_source_dpi)

        prep_start = time.perf_counter()
        pix = image_or_pdf_page.get_pixmap(dpi=render_dpi, colorspace="gray")
        gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
        if timings is not None:
            timings["ocr_image_preparation"] = (
                timings.get("ocr_image_preparation", 0.0)
                + time.perf_counter() - prep_start
            )

        inference_start = time.perf_counter()
        try:
            page_output = ocr.ocr(gray, turn=True)
        finally:
            if timings is not None:
                timings["ocr_inference"] = (
                    timings.get("ocr_inference", 0.0)
                    + time.perf_counter() - inference_start
                )

    else:
        raise TypeError(f"Unsupported input type for run_ocr_indra: {type(image_or_pdf_page)}")

    # -------------------------------------------------------------
    # Record Scale & Source Metadata Telemetry
    # -------------------------------------------------------------
    if timings is not None:
        timings["ocr_indra_source_dpi"] = effective_source_dpi
        timings["ocr_indra_scale_factor"] = scale_factor
        timings["ocr_indra_page_source"] = page_output.source

    # -------------------------------------------------------------
    # Conversion to Canonical Format
    # -------------------------------------------------------------
    conversion_start = time.perf_counter()
    items: list[dict[str, Any]] = []

    for ln in page_output.lines:
        text = str(ln.text).strip()
        if not text:
            continue

        raw_box = ln.box  # [x0, y0, x1, y1] in source raster coordinates
        scaled_bbox = [
            float(round(raw_box[0] * scale_factor, 2)),
            float(round(raw_box[1] * scale_factor, 2)),
            float(round(raw_box[2] * scale_factor, 2)),
            float(round(raw_box[3] * scale_factor, 2)),
        ]

        # Clamp confidence strictly to [0.0, 1.0]
        clamped_conf = max(0.0, min(1.0, float(ln.conf)))

        items.append({
            "text": text,
            "confidence": float(round(clamped_conf, 4)),
            "bbox": scaled_bbox,
        })

    if timings is not None:
        timings["ocr_result_conversion"] = (
            timings.get("ocr_result_conversion", 0.0)
            + time.perf_counter() - conversion_start
        )

    return items
