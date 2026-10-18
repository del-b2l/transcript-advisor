import tempfile
from pathlib import Path

import pymupdf

from src.ocr import make_ocr, run_ocr
from src.packet.classify import classify_page
import json

FIRST_PASS_DPI = 150
FINAL_DPI = 300


def _render(page, dpi: int, path: Path) -> None:
    z = dpi / 72
    page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False, annots=True).save(path)


def process_packet_pages(pdf_path: Path, out_dir: Path, ocr=None) -> list[dict]:
    """
        Classify each PDF page to decide whether it should be kept or skipped.
        Save high-resolution images and OCR results for relevant pages.
        Return: list of the pages it kept, along with their file paths.
    """
    ocr = ocr or make_ocr()
    out_dir.mkdir(parents=True, exist_ok=True)
    kept = []
    doc = pymupdf.open(pdf_path)
    with tempfile.TemporaryDirectory() as tmp:
        for n, page in enumerate(doc, start=1):
            tmp_img = Path(tmp) / f"p{n}.png"
            _render(page, FIRST_PASS_DPI, tmp_img)
            cls = classify_page(run_ocr(tmp_img, ocr))
            print(f"page {n}: {cls.label} (form={cls.form_score}, transcript={cls.transcript_score})")
            if cls.label == "skip":
                continue  # temp image is deleted with the temp dir
            img = out_dir / f"page_{n}.png"
            _render(page, FINAL_DPI, img)
            items = run_ocr(img, ocr)
            ocr_path = out_dir / f"page_{n}.ocr.json"
            ocr_path.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
            kept.append({"page": n, "label": cls.label, "image": img, "ocr": ocr_path}) # recording the kept page
    doc.close()
    return kept


if __name__ == "__main__":
    import sys
    pages = process_packet_pages(Path(sys.argv[1]), Path(sys.argv[2]))
    print([(p["page"], p["label"]) for p in pages])