from pathlib import Path

from paddleocr import PaddleOCR


def run_ocr(image_path: Path):
    ocr = PaddleOCR(
        lang="en",
        use_doc_orientation_classify=False, 
        use_doc_unwarping=False,
        use_textline_orientation=False
    )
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