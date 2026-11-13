import json
import os
import re
from pathlib import Path

RULES = json.loads((Path(__file__).parent / "rules.json").read_text(encoding="utf-8"))


def norm(code):
    return re.sub(r"[\s.\-]", "", str(code)).upper()


def apply_rules(taken_codes, study_plan):
    plan = RULES[study_plan]
    taken = {norm(c) for c in taken_codes}
    exempted, must_take = [], []
    for rule in plan["exemptions"]:
        hits = [a for a in rule["accepts"] if norm(a) in taken]
        (exempted if hits else must_take).append(
            {"fast_code": rule["fast_code"], "title": rule["fast_title"], "matched": hits})
    exempt_codes = {e["fast_code"] for e in exempted}
    choose = []
    for group in plan.get("choose_one", []):
        got = [c for c in group["options"] if c in exempt_codes]
        choose.append({"options": group["options"], "needs_choice": len(got) != 1})
    return {"exempted": exempted, "must_take": must_take, "choose_one": choose}


def summarize(result, study_plan):
    lines = [f"Study plan: {study_plan}"]
    if result["exempted"]:
        lines.append("Exempted: " + ", ".join(e["fast_code"] for e in result["exempted"]))
    if result["must_take"]:
        lines.append("Still to take: " + ", ".join(m["fast_code"] for m in result["must_take"]))
    for g in result["choose_one"]:
        if g["needs_choice"]:
            lines.append("Choose one of: " + ", ".join(g["options"]))
    return "\n".join(lines)


def polish(text):
    """Optional: a small language model rewrites the summary. It never decides anything."""
    key = os.environ.get("OPENROUTER_API_KEY")
    model = os.environ.get("OPENROUTER_MODEL")
    if not key or not model:
        return text
    try:
        from openai import OpenAI
        client = OpenAI(base_url="https://openrouter.ai/api/v1", api_key=key, timeout=30)
        reply = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": "Rewrite these course decisions as short, friendly "
                 "next steps. Do not add, remove or change any course code."},
                {"role": "user", "content": text},
            ],
        )
        return reply.choices[0].message.content
    except Exception:
        return text  # fall back to the plain summary