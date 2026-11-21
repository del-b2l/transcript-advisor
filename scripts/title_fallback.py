import difflib
import json
import re
import urllib.request
from pathlib import Path

from src.reconstruct import reconstruct
from src.rules.match import match_courses


def key(t):
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


rules = json.loads(Path("data/rules/study_plan_parsed.json").read_text(encoding="utf-8"))
d = json.load(open(r"data\tmp\indra_mytranscript\page_1.ocr.json", encoding="utf-8"))
rows = [r for s in reconstruct(d) for r in s.get("table", {}).get("rows", [])]
titles = {r["code"]: r["course_title"] for r in rows}
rec = match_courses(list(titles), rules)
cands = [(c["fast_code"], c["title"]) for c in rules["courses"]]


def ask(title, top):
    lines = "\n".join(f"{c}: {t}" for c, t in top)
    prompt = (f"Course title from a transcript: {title}\nCandidates:\n{lines}\n"
              'Which candidate is the same course? Answer JSON only: {"code": "<candidate code or null>", "reason": "<short>"}')
    body = json.dumps({"model": "llama3.2:3b", "prompt": prompt, "stream": False,
                       "format": "json", "options": {"temperature": 0}}).encode()
    req = urllib.request.Request("http://localhost:11434/api/generate", body,
                                 {"Content-Type": "application/json"})
    return json.loads(json.loads(urllib.request.urlopen(req, timeout=120).read())["response"])


for r in rec["review"]:
    code = r["transcript_code"]
    title = titles.get(code) or ""
    top = sorted(cands, key=lambda c: -difflib.SequenceMatcher(None, key(title), key(c[1])).ratio())[:4]
    best = difflib.SequenceMatcher(None, key(title), key(top[0][1])).ratio()
    print("REVIEW", code, "|", title, "| closest title:", top[0][0], round(best, 2))
    try:
        ans = ask(title, top)
        ok = ans.get("code") in [c for c, _ in top]
        print("   SLM:", ans.get("code") if ok else None, "|", ans.get("reason"))
    except Exception as e:
        print("   SLM unavailable:", e)
