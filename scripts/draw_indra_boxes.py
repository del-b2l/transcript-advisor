import sys
from pathlib import Path

from PIL import Image, ImageDraw

from src.ocr_indra import run_ocr_indra


def main(img_path: str, scales: list[float]):
    img_path = Path(img_path)
    items = run_ocr_indra(img_path, source_dpi=300.0)
    base = Image.open(img_path).convert("RGB")
    out_dir = Path("data/tmp/scale_views")
    out_dir.mkdir(parents=True, exist_ok=True)

    for s in scales:
        canvas = base.copy()
        draw = ImageDraw.Draw(canvas)
        for it in items:
            x1, y1, x2, y2 = (v / s for v in it["bbox"])
            draw.rectangle([x1, y1, x2, y2], outline="red", width=4)
        out = out_dir / f"scale_{s}.png"
        canvas.save(out)
        print("saved", out)


if __name__ == "__main__":
    main(sys.argv[1], [float(s) for s in sys.argv[2:]])