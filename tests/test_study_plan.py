from src.rules.study_plan import parse_study_plan


def test_two_semester_columns_and_wrapped_title():
    # Invented OCR fixture: two semester headers and eight course-content items.
    items = [
        {"text": "1", "confidence": .99, "bbox": [95, 10, 105, 22]},
        {"text": "2", "confidence": .99, "bbox": [295, 10, 305, 22]},
        {"text": "CS 1002", "confidence": .98, "bbox": [70, 60, 130, 75]},
        {"text": "Programming", "confidence": .97, "bbox": [70, 78, 130, 92]},
        {"text": "Fundamentals", "confidence": .97, "bbox": [70, 94, 130, 108]},
        {"text": "3 credits", "confidence": .99, "bbox": [70, 110, 130, 122]},
        {"text": "M5 2101 Data Structures", "confidence": .91,
         "bbox": [270, 60, 350, 76]},
        {"text": "3 CH", "confidence": .99, "bbox": [270, 80, 310, 92]},
        {"text": "CS 2202 Algorithms", "confidence": .98,
         "bbox": [270, 130, 350, 146]},
        {"text": "4 credits", "confidence": .99, "bbox": [270, 150, 320, 162]},
    ]
    result = parse_study_plan(items)
    assert [
        (course["fast_code"], course["title"], course["credits"], course["semester"])
        for course in result["courses"]
    ] == [
        ("CS 1002", "Programming Fundamentals", 3, 1),
        ("MS 2101", "Data Structures", 3, 2),
        ("CS 2202", "Algorithms", 4, 2),
    ]
    assert isinstance(result["review"], list)
