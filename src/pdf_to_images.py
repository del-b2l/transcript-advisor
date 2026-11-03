"""
    checking raw scanned PDFs before running OCR
    converting each page to an image (~300 DPI)
"""

import time

import pymupdf
from pathlib import Path


# PDF_PATH = Path("data/samples/real/My Transcript.pdf")
PDF_PATH = Path("data/samples/redacted/My Transcript (Redacted).pdf")
OUTPUT_DIR = Path("data/tmp")


def pdf_to_images(
    pdf_path: Path,
    output_dir: Path,
    dpi: int = 300,
    timings: dict[str, float] | None = None,
    max_pages: int | None = None,
):
    output_dir.mkdir(parents=True, exist_ok=True)

    open_start = time.perf_counter()
    try:
        doc = pymupdf.open(pdf_path)
        page_count = doc.page_count
    finally:
        if timings is not None:
            timings["pdf_open_page_count"] = (
                timings.get("pdf_open_page_count", 0.0)
                + time.perf_counter() - open_start
            )

    try:
        if max_pages is not None and page_count > max_pages:
            raise ValueError(
                f"{pdf_path.name} has {page_count} pages. Limit is {max_pages} pages."
            )

        zoom = dpi / 72
        matrix = pymupdf.Matrix(zoom, zoom)
        paths = []
        render_start = time.perf_counter()
        try:
            for page_number, page in enumerate(doc):
                pixmap = page.get_pixmap(matrix=matrix, alpha=False, annots=True)

                output_path = output_dir / f"page_{page_number + 1}.png"
                pixmap.save(output_path)
                paths.append(output_path)

                print(f"Saved {output_path}")
        finally:
            if timings is not None:
                timings["page_rendering"] = (
                    timings.get("page_rendering", 0.0)
                    + time.perf_counter() - render_start
                )

        return paths
    finally:
        doc.close()

if __name__ == "__main__":
    pdf_to_images(PDF_PATH, OUTPUT_DIR)