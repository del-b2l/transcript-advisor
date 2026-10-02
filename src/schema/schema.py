from pydantic import BaseModel, Field
from typing import Optional


class Course(BaseModel):
    code: str
    title: str
    credit_hours: float
    grade: str

    points_earned: Optional[float] = None
    remarks: Optional[str] = None

    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class Semester(BaseModel):
    label: str

    credits_attempted: float
    credits_earned: float
    gpa: float
    cgpa: float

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