import sys

import numpy as np
import pymupdf

from src.ocr_indra import run_ocr_indra

DPI = 300
ZOOM = DPI / 72


def main(pdf_path: str, page_no: int, labels: list[str]):
    doc = pymupdf.open(pdf_path)
    page = doc[page_no - 1]
    pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), alpha=False)
    img = "data/tmp/fit_check.png"
    pix.save(img)
    items = run_ocr_indra(img)

    pairs = []
    for label in labels:
        pdf_hits = page.search_for(label)
        ind_hits = [i for i in items if i["text"].strip() == label]
        if len(pdf_hits) != 1 or len(ind_hits) != 1:
            print(f"skip '{label}': PDF matches={len(pdf_hits)}, Indra matches={len(ind_hits)}")
            continue
        r = pdf_hits[0]
        px = ((r.x0 + r.x1) / 2 * ZOOM, (r.y0 + r.y1) / 2 * ZOOM)
        b = ind_hits[0]["bbox"]
        ix = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        pairs.append((px, ix))
        print(f"'{label}': pdf centre=({px[0]:.0f},{px[1]:.0f}) indra centre=({ix[0]:.0f},{ix[1]:.0f})")

    if len(pairs) < 3:
        print(f"Need at least 3 matched labels, got {len(pairs)}. Try other labels.")
        return

    P = np.array([p for p, _ in pairs])
    I = np.array([i for _, i in pairs])
    # fit indra = a * pdf + b, separately for x and y
    ax, bx = np.polyfit(P[:, 0], I[:, 0], 1)
    ay, by = np.polyfit(P[:, 1], I[:, 1], 1)
    print(f"x: indra = {ax:.4f} * px + {bx:.1f}")
    print(f"y: indra = {ay:.4f} * px + {by:.1f}")
    rx = I[:, 0] - (ax * P[:, 0] + bx)
    ry = I[:, 1] - (ay * P[:, 1] + by)
    print("residuals x:", [round(v) for v in rx])
    print("residuals y:", [round(v) for v in ry])
    print(f"worst residual: {max(abs(rx).max(), abs(ry).max()):.0f} px (small = linear map is valid)")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), sys.argv[3:])