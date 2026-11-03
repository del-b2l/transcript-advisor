import json
import time
from pathlib import Path

from paddleocr import PaddleOCR

IMAGE_PATH = Path("data/tmp/page_1.png")
OUTPUT_PATH = Path("data/tmp/ocr_result.json")


def make_ocr(
    timings: dict[str, float] | None = None,
    *,
    text_detection_model_name: str | None = None,
    text_recognition_model_name: str | None = None,
):
    if (text_detection_model_name is None) != (text_recognition_model_name is None):
        raise ValueError("Both detection and recognition model names must be provided.")

    model_options = {}
    if text_detection_model_name is not None:
        model_options["text_detection_model_name"] = text_detection_model_name
    if text_recognition_model_name is not None:
        model_options["text_recognition_model_name"] = text_recognition_model_name

    start = time.perf_counter()
    try:
        options = {
            "use_doc_orientation_classify": False,
            "use_doc_unwarping": False,
            "use_textline_orientation": False,
        }
        if model_options:
            options.update(model_options)
        else:
            options["lang"] = "en"
        return PaddleOCR(**options)
    finally:
        if timings is not None:
            timings["ocr_initialization"] = (
                timings.get("ocr_initialization", 0.0) + time.perf_counter() - start
            )


def run_ocr(image_path: Path, ocr=None, timings: dict[str, float] | None = None):
    ocr = ocr or make_ocr()
    inference_start = time.perf_counter()
    try:
        results = ocr.predict(str(image_path))
    finally:
        if timings is not None:
            timings["ocr_inference"] = (
                timings.get("ocr_inference", 0.0)
                + time.perf_counter() - inference_start
            )

    conversion_start = time.perf_counter()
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

    if timings is not None:
        timings["ocr_result_conversion"] = (
            timings.get("ocr_result_conversion", 0.0)
            + time.perf_counter() - conversion_start
        )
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