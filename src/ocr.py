import json
from pathlib import Path

from paddleocr import PaddleOCR

IMAGE_PATH = Path("data/tmp/page_1.png")
OUTPUT_PATH = Path("data/tmp/ocr_result.json")


def make_ocr():
    return PaddleOCR(
        lang="en",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )

def run_ocr(image_path: Path, ocr=None):
    ocr = ocr or make_ocr()
    results = ocr.predict(str(image_path))

    items = []

    for result in results:
        texts = result["rec_texts"]
        scores = result["rec_scores"]
        polygons = result["rec_polys"]

        for text, score, polygon in zip(texts, scores, polygons):
            polygon = polygon.tolist()

            xs = [point[0] for point in polygon]
            ys = [point[1] for point in polygon]

            bbox = [
                min(xs),
                min(ys),
                max(xs),
                max(ys),
            ]

            items.append({
                "text": text,
                "confidence": float(score),
                "bbox": bbox,
            })

    return items


if __name__ == "__main__":
    items = run_ocr(IMAGE_PATH)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps({"items": items}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print(f"OCR detected {len(items)} text regions.")
    print(f"Saved to {OUTPUT_PATH}")