import json
import re
from pathlib import Path

RULES_DIR = Path("data/rules")


def norm(code: str) -> str:
    """Compare codes ignoring spaces, dots, hyphens and case: 'CSC 113' == 'CSC113'."""
    return re.sub(r"[\s.\-]", "", code).upper()


def load_rules(study_plan_slug: str) -> dict:
    return json.loads((RULES_DIR / f"{study_plan_slug}.json").read_text(encoding="utf-8"))


def match_courses(transcript_codes: list[str], rules: dict) -> dict:
    """Exact code match only. Returns exempted, must_take and review lists."""
    taken = {norm(c): c for c in transcript_codes}
    used = set()
    exempted, must_take = [], []

    equivalences = {}
    for eq in rules.get("equivalences", []):
        equivalences.setdefault(eq["fast_code"], []).extend(eq["accepts"])

    for course in rules["courses"]:
        hits = [a for a in equivalences.get(course["fast_code"], []) if norm(a) in taken]
        if hits:
            exempted.append({"fast_code": course["fast_code"], "title": course["title"],
                             "matched": [taken[norm(h)] for h in hits]})
            used.update(norm(h) for h in hits)
        else:
            must_take.append({"fast_code": course["fast_code"], "title": course["title"]})

    ignored_codes = {norm(code) for code in rules.get("ignored_transcript_codes", [])}
    review = [
        {"transcript_code": code}
        for code in transcript_codes
        if norm(code) not in used and norm(code) not in ignored_codes
    ]
    return {"exempted": exempted, "must_take": must_take, "review": review}