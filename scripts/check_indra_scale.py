import json
import sys
from pathlib import Path

import pymupdf

from src.ocr_indra import run_ocr_indra

DPI = 300
ZOOM = DPI / 72


def main(pdf_path: str, page_no: int, known_word: str):
    doc = pymupdf.open(pdf_path)
    page = doc[page_no - 1]

    # 1. Image size we actually sent to Indra
    pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), alpha=False)
    img_path = Path("data/tmp/scale_check.png")
    img_path.parent.mkdir(parents=True, exist_ok=True)
    pix.save(img_path)
    print(f"image: {pix.width} x {pix.height} px at {DPI} dpi")
    print(f"PDF page size (points): {page.rect.width:.0f} x {page.rect.height:.0f}")

    # 2. Where the known word sits on the page, from the PDF itself (points -> px)
    hits = page.search_for(known_word)
    if hits:
        r = hits[0]
        print(f"'{known_word}' in PDF (px at {DPI} dpi): "
              f"x0={r.x0*ZOOM:.0f} y0={r.y0*ZOOM:.0f} x1={r.x1*ZOOM:.0f} y1={r.y1*ZOOM:.0f}")
    else:
        print(f"'{known_word}' not found in PDF text (it may be a scan with no text layer)")

    # 3. What Indra returned for that word
    items = run_ocr_indra(img_path)
    matches = [i for i in items if known_word.lower() in i["text"].lower()]
    print(f"Indra items containing '{known_word}': {len(matches)}")
    for i in matches[:3]:
        print("  bbox:", [round(v) for v in i["bbox"]], "conf:", round(i["confidence"], 2))

    # 4. Scale factor estimate, if we have both
    if hits and matches:
        ix = matches[0]["bbox"]
        px = hits[0]
        print("scale x (Indra / PDF-px):", round(ix[0] / (px.x0 * ZOOM), 3) if px.x0 else "n/a")
        print("scale y (Indra / PDF-px):", round(ix[1] / (px.y0 * ZOOM), 3) if px.y0 else "n/a")

    # 5. Global extent, to compare with the image size
    print("max x:", round(max(i["bbox"][2] for i in items)),
          "max y:", round(max(i["bbox"][3] for i in items)),
          "| image", pix.width, "x", pix.height)
    print("has text layer on this page:", bool(page.get_text("words")))


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3])