from src.packet.form import (
    _labelled_value,
    _row_right,
    normalize_ocr_code,
    parse_form,
)


def _item(text, x, y, width=50, height=20):
    return {
        "text": text,
        "confidence": 1.0,
        "bbox": [x - width / 2, y - height / 2, x + width / 2, y + height / 2],
    }


def _synthetic_form():
    items = [
        _item("Already Passed Courses", 400, 100, 250),
        _item("NUCES Courses Recommended for Exemption", 1100, 100, 400),
        _item("Sr.No", 100, 150),
        _item("Code", 300, 150),
        _item("Course Title", 500, 150, 120),
        _item("Cr.Hrs", 700, 150),
        _item("Code", 900, 150),
        _item("Course Title", 1100, 150, 120),
        _item("Cr.Hrs", 1400, 150),
    ]

    fast_courses = [
        ("CS1002", "Programming Fundamentals", 3, 220),
        ("CL1002", "Programming Fundamentals Lab", 1, 280),
        ("CL1000", "Introduction to ICT", 1, 370),
        ("SS1012", "Functional English", 2, 450),
        ("SL1012", "Functional English Lab", 1, 510),
        ("SS1015", "Pakistan Studies", 2, 570),
        ("CS1001", "Discrete Mathematics", None, 630),
    ]
    for code, title, credits, y in fast_courses:
        items.extend([
            _item(code, 900, y),
            _item(title, 1100, y, 180),
        ])
        if credits is not None:
            items.append(_item(str(credits), 1400, y))

    passed_courses = [
        ("CSC 113", "Computer Programming", 3, 220),
        ("CSL 113", "Computer Programming Lab", 1, 280),
        ("CSC 114", "Introduction to ICT", 2, 340),
        ("CSL 114", "Introduction to ICT Lab", 1, 400),
        ("ENG 101", "Functional English", 3, 500),
        ("PAK 105", "Pakistan Studies", 2, 570),
    ]
    for sr_no, (code, title, credits, y) in enumerate(passed_courses, start=1):
        height = 75 if code == "ENG 101" else 60 if code == "CSL 114" else 20
        items.extend([
            _item(str(sr_no), 100, y, height=height),
            _item(code, 300, y, 80, height),
            _item(title, 500, y, 180, height),
            _item(str(credits), 700, y, height=height),
        ])
    return items


def test_study_plan_value_does_not_include_name_from_adjacent_row():
    items = [
        _item("Study Plan", 100, 100),
        _item("BS(SE) - Fall 2024", 230, 100, 150),
        _item("Rubia Tahir", 230, 110, 120),
    ]

    assert _labelled_value(items, "study plan") == "BS(SE) - Fall 2024"


def test_labelled_value_stops_at_nearby_student_header_and_sanitizes_inline_name():
    nearby_header_items = [
        _item("Study Plan", 100, 100, height=40),
        _item("BS(SE) - Fall 2024", 230, 100, 150),
        _item("Student Name:", 350, 105, 100),
        _item("Rubia Tahir", 470, 105, 100),
    ]
    student_name_items = [
        _item("Study Plan", 100, 100),
        _item("BS(CS) - Fall 2025", 230, 100, 150),
        _item("Rubia Tahir", 370, 100, 100),
    ]
    inline_label_items = [
        _item("Study Plan: BS(SE) - Fall 2024 Name of Student: Rubia Tahir", 300, 100, 500),
    ]
    inline_without_colon_items = [
        _item("Study Plan BS(SE) - Fall 2024 Name of Student: Rubia Tahir", 300, 100, 500),
    ]
    trailing_text_items = [
        _item("Study Plan: BS(SE) - Fall 2024 extra text", 300, 100, 500),
    ]
    nonstandard_plan_items = [
        _item("Study Plan: Engineering Diploma - Winter 2026", 300, 100, 500),
    ]

    assert _labelled_value(nearby_header_items, "study plan") == "BS(SE) - Fall 2024"
    assert _labelled_value(student_name_items, "study plan") == "BS(CS) - Fall 2025"
    assert _labelled_value(inline_label_items, "study plan") == "BS(SE) - Fall 2024"
    assert _labelled_value(inline_without_colon_items, "study plan") == "BS(SE) - Fall 2024"
    assert _labelled_value(trailing_text_items, "study plan") == "BS(SE) - Fall 2024"
    assert _labelled_value(nonstandard_plan_items, "study plan") == "Engineering Diploma - Winter 2026"


def test_row_right_accepts_items_near_label_baseline_with_requested_geometry():
    label = _item("Study Plan", 100, 100)
    aligned_value = _item("BS(SE)", 120, 109, 80)
    next_row_value = _item("Rubia Tahir", 120, 112, 80)
    below_tolerance = _item("Unrelated text", 120, 130, 80)

    assert _row_right(
        [label, aligned_value, next_row_value, below_tolerance], label
    ) == [aligned_value, next_row_value]


def test_study_plan_ignores_name_tokens_on_page_two_header_layout():
    items = [
        _item("Study Plan", 265, 290.5, 170, 45),
        _item("BS(CS) -Fall 2025", 595.5, 292, 257, 38),
        _item("Zainab", 610.5, 347.5, 295, 87),
        _item("M", 839, 338.5, 118, 75),
        _item("Name of Student", 312.5, 362.5, 259, 37),
    ]

    assert _labelled_value(items, "study plan") == "BS(CS) -Fall 2025"


def test_parse_form_falls_back_to_degree_pattern_across_document_items():
    items = _synthetic_form()
    items.extend([
        _item("Study Plan", 1700, 700),
        _item("BS(SE) - Fall 2024", 900, 800, 200),
    ])

    form, _ = parse_form([items])

    assert form.study_plan == "BS(SE) - Fall 2024"


def test_parse_form_uses_broad_study_plan_text_when_degree_pattern_does_not_match():
    items = _synthetic_form()
    items.extend([
        _item("Study Plan", 1700, 700),
        _item("BS (SE) - Winter 2024", 900, 800, 220),
    ])

    form, _ = parse_form([items])

    assert form.study_plan == "BS (SE) - Winter 2024"


def test_fast_rows_are_extracted_independently_of_passed_course_serials():
    form, _ = parse_form([_synthetic_form()])

    assert [row.fast_code for row in form.rows] == [
        "CS1002", "CL1002", "CL1000", "SS1012", "SL1012", "SS1015", "CS1001",
    ]
    assert sum(row.fast_credit_hours or 0 for row in form.rows) == 10
    assert sum(
        course.credit_hours or 0 for row in form.rows for course in row.passed
    ) == 15
    assert form.rows[2].sr_no == 3
    assert [course.code for course in form.rows[2].passed] == ["CSC 114", "CSL 114"]
    assert [course.code for course in form.rows[3].passed] == ["ENG 101"]
    assert form.rows[3].sr_no == 4
    assert [course.code for course in form.rows[3].passed] == ["ENG 101"]
    assert form.rows[4].sr_no == 5
    assert [course.code for course in form.rows[4].passed] == ["ENG 101"]
    assert "ambiguous alignment" not in form.rows[4].review_reasons
    assert form.rows[5].sr_no == 6
    assert [course.code for course in form.rows[5].passed] == ["PAK 105"]
    assert form.rows[6].sr_no is None
    assert "no passed course aligned" in form.rows[6].review_reasons
    assert form.rows[6].fast_credit_hours is None
    assert "missing FAST credit hours" in form.rows[6].review_reasons
    assert form.needs_review


def test_normalize_ocr_code_fixes_known_department_prefixes():
    assert normalize_ocr_code("ENC101") == "ENG101"
    assert normalize_ocr_code("MC4011") == "MG4011"
    assert normalize_ocr_code("SEGC305") == "SEG305"


def test_parse_form_stores_normalized_passed_course_code():
    items = _synthetic_form()
    next(item for item in items if item["text"] == "ENG 101")["text"] = "ENC101"

    form, _ = parse_form([items])

    assert any(
        course.code == "ENG101"
        for row in form.rows
        for course in row.passed
    )


def test_serial_and_code_position_resolve_passed_course_near_row_boundary():
    items = [
        _item("Already Passed Courses", 400, 100, 250),
        _item("NUCES Courses Recommended for Exemption", 1100, 100, 400),
        _item("Sr.No", 100, 150),
        _item("Code", 300, 150),
        _item("Course Title", 500, 150, 120),
        _item("Cr.Hrs", 700, 150),
        _item("Code", 900, 150),
        _item("Course Title", 1100, 150, 120),
        _item("Cr.Hrs", 1400, 150),
        _item("5", 100, 450, height=40),
        _item("6", 100, 512, height=40),
        _item("SS1005", 300, 480.5, height=48),
        _item("English Language", 500, 488, 160, height=48),
        _item("3", 700, 488, height=48),
        _item("SS1012", 900, 450),
        _item("Functional English", 1100, 450, 180),
        _item("2", 1400, 450),
        _item("SL1012", 900, 510),
        _item("Functional English - Lab", 1100, 510, 180),
        _item("1", 1400, 510),
    ]

    form, _ = parse_form([items])

    assert form.rows[0].fast_code == "SS1012"
    assert form.rows[0].sr_no == 5
    assert [course.code for course in form.rows[0].passed] == ["SS1005"]
    assert form.rows[0].review_reasons == []
    assert form.rows[1].fast_code == "SL1012"
    assert form.rows[1].sr_no == 6
    assert [course.code for course in form.rows[1].passed] == ["SS1005"]
    assert form.rows[1].review_reasons == []


def test_empty_passed_codes_do_not_leave_ambiguous_alignment_warning():
    items = [
        _item("Already Passed Courses", 400, 100, 250),
        _item("NUCES Courses Recommended for Exemption", 1100, 100, 400),
        _item("Sr.No", 100, 150),
        _item("Code", 300, 150),
        _item("Course Title", 500, 150, 120),
        _item("Cr.Hrs", 700, 150),
        _item("Code", 900, 150),
        _item("Course Title", 1100, 150, 120),
        _item("Cr.Hrs", 1400, 150),
        _item("SS1012", 900, 450),
        _item("Functional English", 1100, 450, 180),
        _item("2", 1400, 450),
        _item("SL1012", 900, 510),
        _item("Functional English - Lab", 1100, 510, 180),
        _item("1", 1400, 510),
        _item("", 300, 480.1, height=1),
        _item("Exempt", 500, 480.1, height=1),
        _item("1", 700, 480.1, height=1),
    ]

    form, _ = parse_form([items])
    exempt_courses = [
        course for row in form.rows for course in row.passed
        if course.title == "Exempt"
    ]

    assert exempt_courses
    assert all(course.code == "" for course in exempt_courses)
    assert all(
        "ambiguous alignment" not in row.review_reasons
        for row in form.rows
    )


def test_passed_code_is_recovered_from_title_when_code_column_is_invalid():
    for code_text in ("\u2713", ""):
        items = _synthetic_form()
        for item in items:
            if item["text"] == "CSC 113":
                item["text"] = code_text
                break
        for item in items:
            if item["text"] == "Computer Programming":
                item["text"] = "CSC 113 Computer Programming"
                break

        form, _ = parse_form([items])
        passed_courses = [
            course for row in form.rows for course in row.passed
        ]

        assert any(
            course.code == "CSC 113" and course.title == "Computer Programming"
            for course in passed_courses
        )


def test_passed_code_cleanup_removes_noise_and_single_digit_prefix():
    items = _synthetic_form()
    for item in items:
        if item["text"] == "CSC 113":
            item["text"] = "  \u2713 1 QT101   "
        elif item["text"] == "Computer Programming":
            item["text"] = "  Computer Programming  "

    form, _ = parse_form([items])
    passed_courses = [
        course for row in form.rows for course in row.passed
    ]

    assert any(
        course.code == "QT101" and course.title == "Computer Programming"
        for course in passed_courses
    )
    assert all(
        "passed code unreadable" not in row.review_reasons
        for row in form.rows
    )


def test_empty_cleaned_passed_code_is_unreadable_only_without_a_valid_title():
    for title, should_be_unreadable in (
        ("Computer Programming", False),
        ("\u2713", True),
    ):
        items = _synthetic_form()
        for item in items:
            if item["text"] == "CSC 113":
                item["text"] = "\u2713"
            elif item["text"] == "Computer Programming":
                item["text"] = title

        form, _ = parse_form([items])
        passed_courses = [
            course for row in form.rows for course in row.passed
        ]

        assert any(course.code == "" for course in passed_courses)
        assert ("passed code unreadable" in form.rows[0].review_reasons) is should_be_unreadable


def test_empty_passed_entries_are_skipped_but_exempt_titles_are_kept():
    empty_items = _synthetic_form()
    for item in empty_items:
        if item["text"] == "CSC 113":
            item["text"] = "  "
        elif item["text"] == "Computer Programming":
            item["text"] = "  "

    empty_form, _ = parse_form([empty_items])
    empty_passed = [
        course for row in empty_form.rows for course in row.passed
    ]
    assert all(course.code or course.title for course in empty_passed)

    exempt_items = _synthetic_form()
    for item in exempt_items:
        if item["text"] == "CSC 113":
            item["text"] = "  "
        elif item["text"] == "Computer Programming":
            item["text"] = " Exempt "

    exempt_form, _ = parse_form([exempt_items])
    exempt_passed = [
        course for row in exempt_form.rows for course in row.passed
    ]
    assert any(course.code == "" and course.title == "Exempt" for course in exempt_passed)
    assert "passed code unreadable" not in exempt_form.rows[0].review_reasons


def test_headers_are_grouped_by_order_when_a_column_crosses_section_midpoint():
    items = [
        _item("Already Passed Courses", 500, 100, 250),
        _item("NUCES Courses Recommended for Exemption", 1400, 100, 400),
        _item("Sr.No", 100, 150),
        _item("Code", 350, 150),
        _item("Course Title", 600, 150, 120),
        _item("Cr.Hrs", 1000, 150),
        _item("Code", 1150, 150),
        _item("Course Title", 1400, 150, 120),
        _item("Cr.Hrs", 1650, 150),
        _item("5", 100, 350),
        _item("SS1005", 350, 350),
        _item("English Language", 600, 350, 160),
        _item("3", 1000, 350),
        _item("SS1012", 1150, 350),
        _item("Functional English", 1400, 350, 180),
        _item("2", 1650, 350),
    ]

    form, _ = parse_form([items])

    assert len(form.rows) == 1
    assert form.rows[0].fast_code == "SS1012"
    assert form.rows[0].sr_no == 5
    assert [course.code for course in form.rows[0].passed] == ["SS1005"]
