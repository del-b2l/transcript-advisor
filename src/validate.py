import re
from math import isclose

from .schema.schema import Course, Footer, Semester, Transcript


GRADE_POINT_VALUES = {
    "A+": 4.00,
    "A": 4.00,
    "A-": 3.67,
    "B+": 3.33,
    "B": 3.00,
    "B-": 2.67,
    "C+": 2.33,
    "C": 2.00,
    "C-": 1.67,
    "D+": 1.33,
    "D": 1.00,
    "F": 0.00,
}
NON_GPA_GRADES = {"S"}
COURSE_CODE_PATTERN = re.compile(r"^[A-Z]{2}\s?\d{4}$", re.IGNORECASE)
DEFAULT_TOLERANCE = 0.02


def _matches(actual: float, expected: float, tolerance: float) -> bool:
    return isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=tolerance)


def _mark_review(target: Course | Semester | Transcript, reason: str) -> None:
    if reason not in target.review_reasons:
        target.review_reasons.append(reason)
    target.needs_review = True


def _grade(course: Course) -> str:
    return course.grade.strip().upper()


def _is_noncredit(course: Course) -> bool:
    return "NC" in (course.remarks or "").upper()


def _validate_course(course: Course, tolerance: float) -> None:
    normalized_code = " ".join(course.code.upper().split())
    if not COURSE_CODE_PATTERN.fullmatch(normalized_code):
        _mark_review(
            course,
            f"Course code {course.code!r} does not match the expected two-letter, four-digit pattern.",
        )

    grade = _grade(course)
    if grade not in GRADE_POINT_VALUES and grade not in NON_GPA_GRADES:
        _mark_review(course, f"Grade {course.grade!r} is not in the known grade set.")
        return
    if _is_noncredit(course) or grade in NON_GPA_GRADES:
        return

    expected_points = GRADE_POINT_VALUES[grade]
    if course.points_earned is None:
        _mark_review(course, f"Grade {grade} has no recorded Pnt value.")
    elif not _matches(course.points_earned, expected_points, tolerance):
        _mark_review(
            course,
            f"Recorded Pnt {course.points_earned:.2f} does not match grade {grade} ({expected_points:.2f}).",
        )


def _validate_semester(semester: Semester, previous_attempted: float, tolerance: float) -> None:
    attempted_from_courses = sum(
        course.credit_hours for course in semester.courses if not _is_noncredit(course)
    )
    attempted_delta = semester.credits_attempted - previous_attempted
    if not (
        _matches(semester.credits_attempted, attempted_from_courses, tolerance)
        or _matches(attempted_delta, attempted_from_courses, tolerance)
    ):
        _mark_review(
            semester,
            f"Credits attempted {semester.credits_attempted:g} match neither term course credits "
            f"({attempted_from_courses:g}) nor the cumulative change ({attempted_delta:g}).",
        )

    total_quality_points = 0.0
    credits_counted = 0.0
    for course in semester.courses:
        grade = _grade(course)
        if _is_noncredit(course) or grade in NON_GPA_GRADES:
            continue

        grade_points = GRADE_POINT_VALUES.get(grade)
        recorded_points = course.points_earned
        if recorded_points is None and grade_points is None:
            continue

        point_value = recorded_points if recorded_points is not None else grade_points
        total_quality_points += course.credit_hours * point_value
        credits_counted += course.credit_hours

    if credits_counted > 0:
        expected_gpa = total_quality_points / credits_counted
        if not _matches(semester.gpa, expected_gpa, tolerance):
            _mark_review(
                semester,
                f"GPA {semester.gpa:.2f} does not match weighted course points "
                f"({total_quality_points:.2f} / {credits_counted:g} = {expected_gpa:.2f}).",
            )


def _validate_footer(transcript: Transcript, tolerance: float) -> None:
    recorded_earned = [semester.credits_earned for semester in transcript.semesters]
    footer_earned = transcript.footer.credits_earned
    if footer_earned is None:
        _mark_review(transcript, "Footer credits earned are missing; the total cannot be checked.")
        return

    semester_sum = sum(recorded_earned)
    cumulative_values = all(
        current + tolerance >= previous
        for previous, current in zip(recorded_earned, recorded_earned[1:])
    )
    matches_per_term = _matches(footer_earned, semester_sum, tolerance)
    matches_cumulative = bool(recorded_earned) and cumulative_values and _matches(
        footer_earned, recorded_earned[-1], tolerance
    )
    if not matches_per_term and not matches_cumulative:
        _mark_review(
            transcript,
            f"Footer credits earned {footer_earned:g} do not match semester credits earned "
            f"({semester_sum:g}).",
        )


def validate_transcript(
    transcript: Transcript,
    tolerance: float = DEFAULT_TOLERANCE,
) -> Transcript:
    """Mark OCR inconsistencies on the transcript, its semesters, and courses."""
    previous_attempted = 0.0
    for semester in transcript.semesters:
        for course in semester.courses:
            _validate_course(course, tolerance)
        _validate_semester(semester, previous_attempted, tolerance)
        previous_attempted = semester.credits_attempted

    _validate_footer(transcript, tolerance)
    return transcript