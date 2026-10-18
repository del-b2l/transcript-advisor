import json
from pathlib import Path

from src.packet.classify import classify_page
from src.reconstruct import reconstruct
from src.run_batch import collect_reasons
from src.to_transcript import build_transcript
from src.validate import validate_transcript


def main(root="data/tmp", out="data/out/packet_results.json"):
    rows = []
    for d in sorted(Path(root).glob("packet*")):
        for f in sorted(d.glob("page_*.ocr.json")):
            items = json.loads(f.read_text(encoding="utf-8"))["items"]
            label = classify_page(items).label
            row = {"packet": d.name, "page": f.name.split(".")[0], "class": label}
            if label == "transcript":
                try:
                    t = build_transcript(reconstruct({"items": items}), d.name)
                    validate_transcript(t)
                    row["semesters"] = len(t.semesters)
                    row["courses"] = sum(len(s.courses) for s in t.semesters)
                    row["status"] = (
                        "failed" if not t.semesters
                        else "needs_review" if t.needs_review else "ok"
                    )
                    row["reasons"] = collect_reasons(t)
                except Exception as e:
                    row["status"] = "failed"
                    row["reasons"] = [type(e).__name__]  # type only, no text
            rows.append(row)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(rows, indent=2), encoding="utf-8")
    for r in rows:
        print(r["packet"], r["page"], r["class"], r.get("status", "-"),
              r.get("semesters", "-"), r.get("courses", "-"))


if __name__ == "__main__":
    main()