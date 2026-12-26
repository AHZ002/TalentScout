"""FastAPI endpoints for starting and continuing candidate interviews."""

from collections.abc import AsyncIterator
from copy import deepcopy
from typing import Any, cast
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.agents.assessment_report import ReportValidationError
from talentscout.agents.graph import build_interview_graph
from talentscout.agents.state import InterviewState
from talentscout.agents.state_serializer import deserialize_interview_state
from talentscout.api.access import (
    issue_candidate_access,
    require_interview_access,
    require_job,
    require_session_owner,
)
from talentscout.api.guests import check_interview_limit, lock_guest
from talentscout.db.models.interview_session import InterviewSession, InterviewSessionStatus
from talentscout.db.session import get_session
from talentscout.documents.retriever import DocumentRetriever
from talentscout.embeddings.jina import JinaEmbeddingService
from talentscout.jobs.repositories.document_chunk import DocumentChunkRepository
from talentscout.jobs.repositories.interview_session import (
    InterviewSessionRepository,
)
from talentscout.jobs.repositories.job import JobRepository
from talentscout.jobs.schemas.interview_session import (
    CandidateAccessResponse,
    InterviewAnswerSubmit,
    InterviewSessionResponse,
    InterviewSessionSummaryResponse,
    InterviewStartResponse,
)
from talentscout.jobs.services.interview_session import (
    InterviewSessionAlreadyCompletedError,
    InterviewSessionConflictError,
    InterviewSessionNotFoundError,
    InterviewSessionService,
    JobNotFoundError,
)
from talentscout.llm.groq import GroqLLMService, GroqServiceError, StructuredOutputError

router = APIRouter(tags=["interviews"])


def get_job_interview_service(
    workspace_id: UUID | None = Depends(require_job),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> InterviewSessionService:
    return InterviewSessionService(
        session_repository=InterviewSessionRepository(session),
        job_repository=JobRepository(session, workspace_id),
    )


def get_interview_session_service(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> InterviewSessionService:
    """Build the interview-session service with request-scoped repositories."""
    return InterviewSessionService(
        session_repository=InterviewSessionRepository(session),
        job_repository=JobRepository(session),
    )


async def get_interview_graph(
    session: AsyncSession = Depends(get_session, scope="function"),
) -> AsyncIterator[Any]:
    """Build the real interview graph and close its LLM client after the request."""
    llm = GroqLLMService()

    try:
        embedding_service = JinaEmbeddingService()
        chunk_repository = DocumentChunkRepository(session)
        retriever = DocumentRetriever(
            repository=chunk_repository,
            embedding_service=embedding_service,
        )
        graph = build_interview_graph(retriever=retriever, llm=llm, defer_report=True)

        yield graph
    finally:
        await llm.client.close()


def build_session_response(
    interview_session: InterviewSession,
    state: InterviewState,
) -> InterviewSessionResponse:
    """Convert validated persisted state into the public API response."""
    return InterviewSessionResponse(
        id=interview_session.id,
        job_id=interview_session.job_id,
        status=interview_session.status,
        current_question=state.get("current_question"),
        interview_complete=state.get("interview_complete", False),
        report_pending=state.get("report_pending", False),
        turn_count=len(state.get("interview_history", [])),
        assessment_report=state.get("assessment_report"),
    )


def build_session_summary_response(
    interview_session: InterviewSession,
) -> InterviewSessionSummaryResponse:
    """Convert a persisted interview session into a recruiter-facing summary."""
    state = deserialize_interview_state(interview_session.state)

    return InterviewSessionSummaryResponse(
        id=interview_session.id,
        job_id=interview_session.job_id,
        status=interview_session.status,
        created_at=interview_session.created_at,
        report_pending=state.get("report_pending", False),
        turn_count=len(state.get("interview_history", [])),
        assessment_report=state.get("assessment_report"),
    )


async def invoke_interview_graph(
    graph: Any,
    state: InterviewState,
    *, guest: bool = False,
) -> InterviewState:
    """Invoke the interview graph and translate Groq failures into API errors."""
    try:
        if guest:
            result = await graph.ainvoke(state, config={"configurable": {"max_turns": 5}})
        else:
            result = await graph.ainvoke(state)
    except GroqServiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={
                "code": exc.error_code,
                "message": exc.public_message,
                "retryable": exc.retryable,
            },
        ) from exc
    except httpx.HTTPError:
        raise HTTPException(
            503, "Guidance retrieval is temporarily unavailable. Please retry."
        ) from None

    return cast(InterviewState, result)


@router.post(
    "/jobs/{job_id}/interviews",
    response_model=InterviewStartResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_interview(
    job_id: UUID,
    workspace_id: UUID | None = Depends(require_job),
    session: AsyncSession = Depends(get_session, scope="function"),
    service: InterviewSessionService = Depends(get_job_interview_service),
    graph: Any = Depends(get_interview_graph, scope="function"),
) -> InterviewStartResponse:
    """Create a session and generate its first interview question."""
    if workspace_id is not None:
        await check_interview_limit(session, workspace_id)
    try:
        interview_session = await service.create_session(job_id)
    except JobNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        ) from exc

    interview_session, state = await service.resume_session(interview_session.id)

    # Preserve the exact database snapshot before the graph processes it.
    expected_state = deepcopy(interview_session.state)

    result = await invoke_interview_graph(graph, state)

    try:
        saved_session = await service.save_state(
            interview_session.id,
            result,
            expected_state=expected_state,
        )
    except InterviewSessionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interview session changed while processing. Please retry.",
        ) from exc

    saved_state = deserialize_interview_state(saved_session.state)
    candidate_token = issue_candidate_access(saved_session)
    return InterviewStartResponse(
        **build_session_response(saved_session, saved_state).model_dump(),
        candidate_token=candidate_token,
    )


@router.get(
    "/jobs/{job_id}/interviews",
    response_model=list[InterviewSessionSummaryResponse],
)
async def list_job_interviews(
    job_id: UUID,
    service: InterviewSessionService = Depends(get_job_interview_service),
) -> list[InterviewSessionSummaryResponse]:
    """Return interview history and assessment reports for a recruiter job."""
    try:
        interview_sessions = await service.list_job_sessions(job_id)
    except JobNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Job not found",
        ) from exc

    return [
        build_session_summary_response(interview_session)
        for interview_session in interview_sessions
    ]


@router.get(
    "/interviews/{session_id}",
    response_model=InterviewSessionResponse,
)
async def get_interview(
    session_id: UUID,
    workspace_id: UUID | None = Depends(require_interview_access),
    service: InterviewSessionService = Depends(get_interview_session_service),
) -> InterviewSessionResponse:
    """Return the current state of an interview session."""
    interview_session = await service.get_session(session_id)

    if interview_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview session not found",
        )

    state = deserialize_interview_state(interview_session.state)
    return build_session_response(interview_session, state)


@router.post(
    "/interviews/{session_id}/candidate-access",
    response_model=CandidateAccessResponse,
)
async def renew_candidate_access(
    session_id: UUID,
    workspace_id: UUID | None = Depends(require_session_owner),
    session: AsyncSession = Depends(get_session, scope="function"),
    service: InterviewSessionService = Depends(get_interview_session_service),
) -> CandidateAccessResponse:
    """Replace the link for an existing, unfinished session."""
    if workspace_id is not None:
        await lock_guest(session, workspace_id)
    interview = await service.get_session(session_id)
    if interview is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Interview session not found"
        )
    if interview.status == InterviewSessionStatus.COMPLETED:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Interview session is already completed"
        )
    return CandidateAccessResponse(candidate_token=issue_candidate_access(interview))


@router.post(
    "/interviews/{session_id}/answers",
    response_model=InterviewSessionResponse,
)
async def submit_interview_answer(
    session_id: UUID,
    data: InterviewAnswerSubmit,
    workspace_id: UUID | None = Depends(require_interview_access),
    session: AsyncSession = Depends(get_session, scope="function"),
    service: InterviewSessionService = Depends(get_interview_session_service),
    graph: Any = Depends(get_interview_graph, scope="function"),
) -> InterviewSessionResponse:
    """Evaluate one candidate answer and return the updated interview state."""
    try:
        interview_session, state = await service.resume_session(session_id)
    except InterviewSessionNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Interview session not found",
        ) from exc
    except InterviewSessionAlreadyCompletedError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Interview session is already completed",
        ) from exc

    if not state.get("current_question") or data.expected_turn != len(
        state.get("interview_history", [])
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This question is no longer current. Reload the interview to continue.",
        )

    if workspace_id is not None:
        await lock_guest(session, workspace_id, provider=True)
        # A competing submission or link replacement may have committed during reservation.
        original_digest = interview_session.candidate_token_digest
        original_state = interview_session.state
        await session.refresh(interview_session)
        if (
            interview_session.candidate_token_digest != original_digest
            or interview_session.state != original_state
        ):
            raise HTTPException(409, "The interview changed. Reopen your current link.")

    # Capture the persisted state before modifying the graph input.
    expected_state = deepcopy(interview_session.state)

    state["candidate_answer"] = data.candidate_answer
    result = await invoke_interview_graph(graph, state, guest=workspace_id is not None)

    try:
        saved_session = await service.save_state(
            interview_session.id,
            result,
            expected_state=expected_state,
        )
    except (InterviewSessionConflictError, InterviewSessionAlreadyCompletedError) as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Interview session was modified by another request. "
                "Retrieve the latest session state before submitting another answer."
            ),
        ) from exc

    if result.get("report_pending"):
        # The answer must survive report validation failures and provider timeouts.
        await session.commit()
        return await finish_report(saved_session, result, service, graph)
    return build_session_response(saved_session, result)


async def finish_report(
    interview: InterviewSession,
    state: InterviewState,
    service: InterviewSessionService,
    graph: Any,
) -> InterviewSessionResponse:
    """Run only the report node against the already committed final turn."""
    if not await service.session_repository.lock_for_report(interview):
        raise HTTPException(409, "The report is being updated. Reload the interview shortly.")
    pending = build_session_response(interview, state)
    try:
        result = await graph.ainvoke(state)
    except (ReportValidationError, StructuredOutputError):
        pending.report_error = "The generated assessment did not pass validation."
        return pending
    except GroqServiceError as exc:
        pending.report_error = exc.public_message
        pending.report_retryable = exc.retryable
        return pending

    saved = await service.save_state(interview.id, result, expected_state=interview.state)
    return build_session_response(saved, result)


@router.post("/interviews/{session_id}/report", response_model=InterviewSessionResponse)
async def retry_assessment_report(
    session_id: UUID,
    workspace_id: UUID | None = Depends(require_interview_access),
    session: AsyncSession = Depends(get_session, scope="function"),
    service: InterviewSessionService = Depends(get_interview_session_service),
    graph: Any = Depends(get_interview_graph, scope="function"),
) -> InterviewSessionResponse:
    """Retry a pending assessment without resubmitting or evaluating an answer."""
    interview = await service.get_session(session_id)
    if interview is None:
        raise HTTPException(404, "Interview session not found")
    state = deserialize_interview_state(interview.state)
    if state.get("interview_complete"):
        return build_session_response(interview, state)
    if not state.get("report_pending"):
        raise HTTPException(409, "Finish the interview before requesting a report.")
    if workspace_id is not None:
        await lock_guest(session, workspace_id, provider=True)
    return await finish_report(interview, state, service, graph)
