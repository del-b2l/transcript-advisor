import json
import re
from collections import defaultdict
from pathlib import Path

from src.reconstruct import reconstruct
from src.rules.match import match_courses
from src.rules.study_plan import KNOWN


def key(title):
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


plan = json.loads(Path("data/tmp/study_plan/parsed.json").read_text(encoding="utf-8"))
groups = defaultdict(list)
for c in sorted(plan["courses"], key=lambda c: (c["semester"], c["row"])):
    if c["title"] and c["fast_code"].split()[0] in KNOWN:
        groups[key(c["title"])].append(c)

courses, equivalences = [], []
for g in groups.values():
    codes = list(dict.fromkeys(c["fast_code"] for c in g))
    courses.append({"fast_code": g[0]["fast_code"], "title": g[0]["title"], "semester": g[0]["semester"]})
    equivalences.append({"fast_code": g[0]["fast_code"], "accepts": codes})
rules = {"source": "study plan, same-title grouping (NOT official policy)",
         "courses": courses, "equivalences": equivalences}
Path("data/rules/study_plan_parsed.json").write_text(json.dumps(rules, indent=1), encoding="utf-8")
print("rule slots:", len(courses), "| multi-code slots:", sum(len(e["accepts"]) > 1 for e in equivalences))

d = json.load(open(r"data\tmp\indra_mytranscript\page_1.ocr.json", encoding="utf-8"))
codes = [r["code"] for s in reconstruct(d) for r in s.get("table", {}).get("rows", [])]
rec = match_courses(codes, rules)
known = {a for e in equivalences for a in e["accepts"]}
print("transcript codes:", len(codes), "| exempted:", len(rec["exempted"]), "| must_take:", len(rec["must_take"]))
for r in rec["review"]:
    c = r["transcript_code"]
    print("REVIEW", c, "| suggest:", [k for k in known if k.split()[1] == c.split()[1] and k != c])
