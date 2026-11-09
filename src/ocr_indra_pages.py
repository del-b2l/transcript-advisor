import json
from pathlib import Path

import pymupdf

from src.ocr_indra import run_ocr_indra

DPI = 300


def indra_pdf_pages(pdf_path: Path, out_dir: Path) -> list[list[dict]]:
    """One items-list per page, in the same format as src/ocr.py."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(pdf_path)
    z = DPI / 72
    pages = []
    for n, page in enumerate(doc, start=1):
        img = out_dir / f"page_{n}.png"
        pix = page.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False)
        pix.save(img)
        items = run_ocr_indra(img, source_dpi=300.0)
        # sanity check: bboxes should fall inside the image, not in PDF points
        max_x = max((b["bbox"][2] for b in items), default=0)
        max_y = max((b["bbox"][3] for b in items), default=0)
        print(f"page {n}: {len(items)} items, image {pix.width}x{pix.height}, "
              f"max bbox x={max_x:.0f} y={max_y:.0f}")
        (out_dir / f"page_{n}.ocr.json").write_text(
            json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")
        pages.append(items)
    doc.close()
    return pages


if __name__ == "__main__":
    import sys
    indra_pdf_pages(Path(sys.argv[1]), Path(sys.argv[2]))