from src.packet.classify import classify_page


def words(*ws):
    return [{"text": w, "confidence": 1.0, "bbox": [0, 0, 1, 1]} for w in ws]


def test_form():
    assert classify_page(words("Exemption Request Form", "Study Plan", "NUCES Courses",
                               "Already Passed Courses")).label == "exemption_form"


def test_exemption_form_title_outweighs_transcript_references():
    assert classify_page(words(
        "Course Exemption Request Form (External Institute)",
        "Credit hours earned",
        "CGPA",
        "Grade",
        "Original Transcript",
    )).label == "exemption_form"


def test_transcript():
    assert classify_page(words("Academic Transcript", "Fall 2023", "Crd", "Grd",
                               "GPA:", "CGPA:")).label == "transcript"


def test_email_mentioning_transcript_is_skipped():
    assert classify_page(words("Dear Sir, please find my transcript attached.",
                               "Regards")).label == "skip"