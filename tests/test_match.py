from src.rules.match import match_courses, norm

RULES = {
    "courses": [
        {"fast_code": "CL1002", "title": "Programming Fundamentals - Lab", "credits": 1},
        {"fast_code": "SS1012", "title": "Functional English", "credits": 3},
    ],
    "equivalences": [
        {"fast_code": "CL1002", "accepts": ["CSL 113"]},
        {"fast_code": "SS1012", "accepts": ["ENG 101"]},
    ],
}


def test_norm_ignores_spaces_and_case():
    assert norm("csc 113") == norm("CSC113") == "CSC113"


def test_exact_match_exempts():
    r = match_courses(["CSL 113", "XYZ 999"], RULES)
    assert [e["fast_code"] for e in r["exempted"]] == ["CL1002"]
    assert [m["fast_code"] for m in r["must_take"]] == ["SS1012"]
    assert [x["transcript_code"] for x in r["review"]] == ["XYZ 999"]


def test_nothing_taken_means_all_must_take():
    r = match_courses([], RULES)
    assert r["exempted"] == [] and len(r["must_take"]) == 2


def test_ignored_transcript_codes_are_not_reviewed():
    rules = {
        "courses": [],
        "equivalences": [],
        "ignored_transcript_codes": ["SL 1000", "MT 3001"],
    }

    r = match_courses(["SL1000", "MT 3001", "CS 4045"], rules)

    assert r["review"] == [{"transcript_code": "CS 4045"}]