"""Unit tests for interview-session API request validation."""

import pytest
from pydantic import ValidationError

from talentscout.agents.answer_evaluation import MAX_CANDIDATE_ANSWER_LENGTH
from talentscout.jobs.schemas.interview_session import InterviewAnswerSubmit


def test_candidate_answer_is_trimmed() -> None:
    """Normalize surrounding whitespace before processing an answer."""
    request = InterviewAnswerSubmit(
        candidate_answer="  I would use FastAPI.  ",
        expected_turn=0,
    )

    assert request.candidate_answer == "I would use FastAPI."


def test_whitespace_only_candidate_answer_is_rejected() -> None:
    """Reject answers that contain no meaningful content."""
    with pytest.raises(ValidationError):
        InterviewAnswerSubmit(candidate_answer="   ", expected_turn=0)


def test_empty_candidate_answer_is_rejected() -> None:
    """Reject an empty answer."""
    with pytest.raises(ValidationError):
        InterviewAnswerSubmit(candidate_answer="", expected_turn=0)


def test_unexpected_request_fields_are_rejected() -> None:
    """Prevent undocumented fields from silently entering the API."""
    with pytest.raises(ValidationError):
        InterviewAnswerSubmit.model_validate(
            {"candidate_answer": "I would use FastAPI.", "expected_turn": 0, "job_id": "unexpected"}
        )


def test_answer_requires_the_displayed_turn_and_respects_the_evaluator_limit() -> None:
    answer = "x" * MAX_CANDIDATE_ANSWER_LENGTH
    request = InterviewAnswerSubmit(candidate_answer=answer, expected_turn=0)
    assert request.candidate_answer == answer
    for fields in (
        {"candidate_answer": answer + "x", "expected_turn": 0},
        {"candidate_answer": "An answer"},
        {"candidate_answer": "An answer", "expected_turn": -1},
    ):
        with pytest.raises(ValidationError):
            InterviewAnswerSubmit.model_validate(fields)
