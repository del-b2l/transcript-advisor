import unittest

from src.schema.schema import Course, Footer, Semester, Transcript
from src.validate import validate_transcript


def make_course(
    code: str,
    credit_hours: float,
    grade: str,
    points_earned: float | None,
    remarks: str | None = None,
) -> Course:
    return Course(
        code=code,
        title="Test course",
        credit_hours=credit_hours,
        grade=grade,
        points_earned=points_earned,
        remarks=remarks,
    )


def make_semester(
    label: str,
    attempted: float,
    earned: float,
    gpa: float,
    courses: list[Course],
) -> Semester:
    return Semester(
        label=label,
        credits_attempted=attempted,
        credits_earned=earned,
        gpa=gpa,
        cgpa=gpa,
        courses=courses,
    )


def make_transcript(semesters: list[Semester], credits_earned: float) -> Transcript:
    return Transcript(
        source_university="Test university",
        semesters=semesters,
        footer=Footer(credits_earned=credits_earned),
    )


class ValidateTranscriptTests(unittest.TestCase):
    def test_weighted_gpa_excludes_nc_and_allows_rounding(self) -> None:
        semester = make_semester(
            "Fall 2023",
            attempted=4,
            earned=4,
            gpa=3.83,
            courses=[
                make_course("CS 1001", 3, "A", 3.99),
                make_course("CS 1002", 1, "B+", 3.33),
                make_course("SS 1001", 2, "S", None, "NC"),
            ],
        )
        transcript = make_transcript([semester], credits_earned=4)

        validate_transcript(transcript)

        self.assertFalse(transcript.needs_review)
        self.assertFalse(semester.needs_review)
        self.assertTrue(all(not course.needs_review for course in semester.courses))

    def test_nc_courses_are_excluded_from_gpa_and_attempted_credits(self) -> None:
        semester = make_semester(
            "Spring 2024",
            attempted=1,
            earned=1,
            gpa=3.0,
            courses=[
                make_course("CS 1001", 1, "B", 3.0),
                make_course("SS 1001", 2, "A+", 4.0, "NC"),
                make_course("SS 1002", 1, "S", None, "NC"),
            ],
        )
        transcript = make_transcript([semester], credits_earned=1)

        validate_transcript(transcript)

        self.assertFalse(semester.needs_review)

    def test_non_nc_spring_courses_match_extracted_371_gpa(self) -> None:
        semester = make_semester(
            "Spring 2024",
            attempted=17,
            earned=17,
            gpa=3.71,
            courses=[
                make_course("CL 1004", 1, "A-", 3.67),
                make_course("CS 1004", 3, "A", 4.0),
                make_course("EE 1005", 3, "A-", 3.67),
                make_course("EL 1005", 1, "A", 4.0),
                make_course("MT 1008", 3, "B+", 3.33),
                make_course("SL 1014", 1, "A+", 4.0),
                make_course("SS 1013", 2, "B+", 3.33),
                make_course("SS 1018", 1, "S", None),
                make_course("SS 1014", 2, "A+", 4.0),
                make_course("SS 1019", 1, "S", None, "NC"),
            ],
        )
        transcript = make_transcript([semester], credits_earned=17)

        validate_transcript(transcript)

        self.assertFalse(
            any("GPA" in reason for reason in semester.review_reasons)
        )

    def test_accepts_cumulative_semester_credit_totals(self) -> None:
        first = make_semester(
            "Fall 2023",
            attempted=1,
            earned=1,
            gpa=4.0,
            courses=[make_course("CS 1001", 1, "A", 4.0)],
        )
        second = make_semester(
            "Spring 2024",
            attempted=2,
            earned=2,
            gpa=3.67,
            courses=[make_course("CS 1002", 1, "A-", 3.67)],
        )
        transcript = make_transcript([first, second], credits_earned=2)

        validate_transcript(transcript)

        self.assertFalse(transcript.needs_review)
        self.assertFalse(first.needs_review)
        self.assertFalse(second.needs_review)

    def test_marks_invalid_code_grade_points_totals_and_footer(self) -> None:
        invalid_code = make_course("CS-1001", 1, "A", 3.0)
        invalid_grade = make_course("CS 1002", 3, "A.", 3.67)
        semester = make_semester(
            "Fall 2023",
            attempted=5,
            earned=4,
            gpa=4.0,
            courses=[invalid_code, invalid_grade],
        )
        transcript = make_transcript([semester], credits_earned=6)

        validate_transcript(transcript)

        self.assertTrue(invalid_code.needs_review)
        self.assertTrue(any("Pnt" in reason for reason in invalid_code.review_reasons))
        self.assertTrue(invalid_grade.needs_review)
        self.assertTrue(any("known grade set" in reason for reason in invalid_grade.review_reasons))
        self.assertTrue(semester.needs_review)
        self.assertTrue(transcript.needs_review)


if __name__ == "__main__":
    unittest.main()