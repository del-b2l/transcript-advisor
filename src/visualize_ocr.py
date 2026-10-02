from pathlib import Path

from PIL import Image, ImageDraw

from ocr import run_ocr


IMAGE_PATH = Path("data/tmp/page_1.png")
OUTPUT_PATH = Path("data/tmp/ocr_boxes.png")


def visualize_ocr(image_path: Path, output_path: Path):
    image = Image.open(image_path).convert("RGB")
    draw = ImageDraw.Draw(image)

    items = run_ocr(image_path)

    for item in items:
        x1, y1, x2, y2 = item["bbox"]
        confidence = item["confidence"]

        draw.rectangle(
            [x1, y1, x2, y2],
            outline="red",
            width=2,
        )

        if confidence < 0.95:
            draw.text(
                (x1, max(0, y1 - 15)),
                f"{confidence:.2f}",
                fill="red",
            )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(output_path)

    print(f"Saved annotated image to {output_path}")
    print(f"Detected {len(items)} text regions.")


if __name__ == "__main__":
    visualize_ocr(IMAGE_PATH, OUTPUT_PATH)