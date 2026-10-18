from pydantic import BaseModel, Field
from typing import Optional


class Course(BaseModel):
    code: str
    title: Optional[str] = None
    credit_hours: Optional[float] = None
    grade: Optional[str] = None

    points_earned: Optional[float] = None
    remarks: Optional[str] = None

    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class Semester(BaseModel):
    label: str

    credits_attempted: Optional[float] = None
    credits_earned: Optional[float] = None
    gpa: Optional[float] = None
    cgpa: Optional[float] = None

    courses: list[Course]

    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class Footer(BaseModel):
    cgpa_required: Optional[float] = None
    cgpa_earned: Optional[float] = None
    credits_required: Optional[float] = None
    credits_transferred: Optional[float] = None
    percentage: Optional[float] = None
    credits_earned: Optional[float] = None
    degree_status: Optional[str] = None
    credits_completed: Optional[float] = None


class Transcript(BaseModel):
    source_university: str
    semesters: list[Semester]
    footer: Footer

    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class PassedCourse(BaseModel):
    code: str
    title: Optional[str] = None
    credit_hours: Optional[float] = None


class ExemptionRow(BaseModel):
    sr_no: Optional[int] = None
    fast_code: str
    fast_title: Optional[str] = None
    fast_credit_hours: Optional[int] = None
    passed: list[PassedCourse] = Field(default_factory=list)
    decision: str = "unknown"  # set in Phase 10
    red_mark: bool = False
    blue_mark: bool = False
    margin_note: Optional[str] = None
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class ExemptionForm(BaseModel):
    study_plan: Optional[str] = None
    campus: Optional[str] = None
    transferred_from_text: Optional[str] = None
    rows: list[ExemptionRow] = Field(default_factory=list)
    margin_notes: list[str] = Field(default_factory=list)
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)