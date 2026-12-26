"""Restrict the live workspace and scope candidate credentials to one interview."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from uuid import UUID

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.config.settings import Settings, get_settings
from talentscout.db.models import GuestWorkspace, InterviewSession, Job
from talentscout.db.session import get_session
from talentscout.jobs.repositories.job import JobRepository

bearer = HTTPBearer(auto_error=False)
CANDIDATE_ACCESS_DURATION = timedelta(hours=24)


def _is_recruiter(credentials: HTTPAuthorizationCredentials | None, settings: Settings) -> bool:
    return bool(
        credentials is not None
        and settings.recruiter_token is not None
        and compare_digest(
            credentials.credentials.encode(), settings.recruiter_token.get_secret_value().encode()
        )
    )


def _authentication_required() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="A valid access token is required.",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_recruiter(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> UUID | None:
    """None is the private operator. Guests may only manage their own jobs."""
    if _is_recruiter(credentials, settings):
        return None
    if settings.guest_enabled and credentials and credentials.credentials.startswith("guest_"):
        workspace_id = await session.scalar(
            select(GuestWorkspace.id).where(
                GuestWorkspace.token_digest == sha256(credentials.credentials.encode()).hexdigest(),
                GuestWorkspace.expires_at > func.now(),
            )
        )
        if workspace_id is not None:
            return workspace_id
    raise _authentication_required()


async def require_job(
    job_id: UUID,
    workspace_id: UUID | None = Depends(require_recruiter),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> UUID | None:
    if await JobRepository(session, workspace_id).get_by_id(job_id) is None:
        raise HTTPException(404, "Job not found")
    return workspace_id


async def require_session_owner(
    session_id: UUID,
    workspace_id: UUID | None = Depends(require_recruiter),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> UUID | None:
    owned = await session.scalar(
        select(InterviewSession.id)
        .join(Job)
        .where(InterviewSession.id == session_id, Job.workspace_id == workspace_id)
    )
    if owned is None:
        raise HTTPException(404, "Interview session not found")
    return workspace_id


def issue_candidate_access(interview: InterviewSession) -> str:
    token = token_urlsafe(32)
    interview.candidate_token_digest = sha256(token.encode()).hexdigest()
    interview.candidate_token_expires_at = datetime.now(UTC) + CANDIDATE_ACCESS_DURATION
    return token


async def require_interview_access(
    session_id: UUID,
    credentials: HTTPAuthorizationCredentials | None = Security(bearer),
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> UUID | None:
    if credentials is None:
        raise _authentication_required()

    # Authorize against metadata only, before loading any answers or reports.
    row = (
        (
            await session.execute(
                select(
                    Job.workspace_id,
                    GuestWorkspace.expires_at,
                    InterviewSession.candidate_token_digest,
                    InterviewSession.candidate_token_expires_at,
                )
                .select_from(InterviewSession)
                .join(Job)
                .outerjoin(GuestWorkspace)
                .where(InterviewSession.id == session_id)
            )
        )
        .tuples()
        .one_or_none()
    )
    if row is None:
        if _is_recruiter(credentials, settings):
            # Let request validation and the session service handle missing resources.
            return None
        raise _authentication_required()

    workspace_id, expires_at, digest, token_expiry = row
    if workspace_id is None and _is_recruiter(credentials, settings):
        return None
    now = datetime.now(UTC)
    if workspace_id is not None and (
        not settings.guest_enabled or expires_at is None or expires_at <= now
    ):
        raise _authentication_required()
    if (
        digest is None
        or token_expiry is None
        or token_expiry <= now
        or not compare_digest(digest, sha256(credentials.credentials.encode()).hexdigest())
    ):
        raise _authentication_required()
    return workspace_id
