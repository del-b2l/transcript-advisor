"""
    checking raw scanned PDFs before running OCR
    converting each page to an image (~300 DPI)
"""

import pymupdf
from pathlib import Path


# PDF_PATH = Path("data/samples/real/My Transcript.pdf")
PDF_PATH = Path("data/samples/redacted/My Transcript (Redacted).pdf")
OUTPUT_DIR = Path("data/tmp")


def pdf_to_images(pdf_path: Path, output_dir: Path, dpi: int = 300):
    output_dir.mkdir(parents=True, exist_ok=True)

    doc = pymupdf.open(pdf_path)

    zoom = dpi / 72
    matrix = pymupdf.Matrix(zoom, zoom)
    paths = []

    for page_number, page in enumerate(doc):
        pixmap = page.get_pixmap(matrix=matrix, alpha=False, annots=True)

        output_path = output_dir / f"page_{page_number + 1}.png"
        pixmap.save(output_path)
        paths.append(output_path)

        print(f"Saved {output_path}")

    doc.close()
    return paths

if __name__ == "__main__":
    pdf_to_images(PDF_PATH, OUTPUT_DIR)