import json
import sys
from pathlib import Path

from src.ocr_indra import run_ocr_indra  # the call we actually used


def describe(obj, depth=0, max_depth=3):
    """Print structure only: types, keys, lengths. No values."""
    pad = "  " * depth
    if depth > max_depth:
        return
    if isinstance(obj, dict):
        print(f"{pad}dict with keys: {list(obj.keys())}")
        for k, v in obj.items():
            print(f"{pad}- {k}: {type(v).__name__}")
            describe(v, depth + 1, max_depth)
    elif isinstance(obj, list):
        print(f"{pad}list, length {len(obj)}")
        if obj:
            describe(obj[0], depth + 1, max_depth)
    else:
        print(f"{pad}{type(obj).__name__}")


if __name__ == "__main__":
    path = Path(sys.argv[1])
    out_dir = Path("data/tmp/indra_inspect")
    out_dir.mkdir(parents=True, exist_ok=True)

    result = run_ocr_indra(path)  # returns whatever Indra gives back
    describe(result)

    out_file = out_dir / f"{path.stem}.json"
    out_file.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str),
                        encoding="utf-8")
    print(f"\nFull output saved to {out_file}")