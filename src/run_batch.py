import json
import sys
import traceback
from pathlib import Path

from src.ocr import make_ocr, run_ocr
from src.pdf_to_images import pdf_to_images
from src.reconstruct import reconstruct
from src.to_transcript import build_transcript
from src.validate import validate_transcript

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}


def collect_reasons(t) -> list[str]:
    reasons = list(t.review_reasons)
    for s in t.semesters:
        reasons += [f"[{s.label}] {r}" for r in s.review_reasons]
        for c in s.courses:
            reasons += [f"[{s.label}] {c.code}: {r}" for r in c.review_reasons]
    return reasons


def process_one(path: Path, out_dir: Path, university: str, ocr) -> dict:
    name = "__".join(path.parts[-2:]).rsplit(".", 1)[0]  # e.g. real__sample1
    if path.suffix.lower() == ".pdf":
        pages = pdf_to_images(path, out_dir / "_tmp" /name )
    else:
        pages = [path]

    reconstructed = []
    for i, page in enumerate(pages, start=1):
        items = run_ocr(page, ocr)
        debug = out_dir / "debug"
        debug.mkdir(exist_ok=True)
        (debug / f"{name}_p{i}.ocr.json").write_text(
            json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8"
        )
        # reconstructed per page; semesters split across pages are not handled
        reconstructed += reconstruct({"items": items})

    t = build_transcript(reconstructed, university)
    validate_transcript(t)
    (out_dir / f"{name}.json").write_text(t.model_dump_json(indent=2), encoding="utf-8")

    reasons = collect_reasons(t)
    if not t.semesters:
        return {"file": path.name, "status": "failed", "reasons": reasons}
    return {
        "file": path.name,
        "status": "needs_review" if t.needs_review else "ok",
        "reasons": reasons,
    }


def main(in_dir: str, out_dir: str, university: str):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    ocr = make_ocr()  # load the model once
    report = []

    in_path = Path(in_dir)
    files = sorted(
        p for p in in_path.rglob("*")
        if p.is_file() and (p.suffix.lower() == ".pdf" or p.suffix.lower() in IMAGE_SUFFIXES)
    )
    print(f"Found {len(files)} input file(s) in {in_dir}")
    if not files:
        sys.exit("No PDFs or images found. Check the input folder path.")

    for p in files:
        try:
            report.append(process_one(p, out, university, ocr))
        except Exception as e:  # one bad file must not stop the batch
            traceback.print_exc()
            report.append({"file": p.name, "status": "failed",
                           "reasons": [f"{type(e).__name__}: {e}"]})
        print(p.name, "->", report[-1]["status"])

    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for status in ("ok", "needs_review", "failed"):
        print(status, sum(r["status"] == status for r in report))


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit('usage: python -m src.run_batch <in_dir> <out_dir> "<university>"')
    main(*sys.argv[1:])