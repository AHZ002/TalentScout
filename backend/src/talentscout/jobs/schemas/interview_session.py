"""Pydantic request and response schemas for interview sessions."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from talentscout.agents.answer_evaluation import MAX_CANDIDATE_ANSWER_LENGTH
from talentscout.agents.assessment_report import AssessmentReport
from talentscout.db.models.interview_session import InterviewSessionStatus


class InterviewAnswerSubmit(BaseModel):
    """Validate a candidate's answer submitted to an interview session."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    candidate_answer: str = Field(min_length=1, max_length=MAX_CANDIDATE_ANSWER_LENGTH)
    expected_turn: int = Field(strict=True, ge=0)


class InterviewSessionResponse(BaseModel):
    """Expose the candidate-facing state of an interview session."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    job_id: UUID
    status: InterviewSessionStatus
    current_question: str | None = None
    interview_complete: bool
    report_pending: bool = False
    report_error: str | None = None
    report_retryable: bool = True
    turn_count: int
    assessment_report: AssessmentReport | None = None


class InterviewSessionSummaryResponse(BaseModel):
    """Expose interview history and assessment results to recruiters."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    job_id: UUID
    status: InterviewSessionStatus
    created_at: datetime
    report_pending: bool = False
    turn_count: int
    assessment_report: AssessmentReport | None = None


class InterviewStartResponse(InterviewSessionResponse):
    """Return the candidate credential only when a recruiter creates a session."""

    candidate_token: str


class CandidateAccessResponse(BaseModel):
    """Return the replacement credential to the recruiter."""

    candidate_token: str
