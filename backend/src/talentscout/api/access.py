"""Restrict the live workspace and scope candidate credentials to one interview."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from uuid import UUID

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.config.settings import Settings, get_settings
from talentscout.db.models.interview_session import InterviewSession
from talentscout.db.session import get_session
from talentscout.jobs.repositories.interview_session import InterviewSessionRepository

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


def require_recruiter(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer),
    settings: Settings = Depends(get_settings),
) -> None:
    if not _is_recruiter(credentials, settings):
        raise _authentication_required()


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
) -> None:
    if _is_recruiter(credentials, settings):
        return
    if credentials is None:
        raise _authentication_required()

    interview = await InterviewSessionRepository(session).get_by_id(session_id)
    if (
        interview is None
        or interview.candidate_token_digest is None
        or interview.candidate_token_expires_at is None
        or interview.candidate_token_expires_at <= datetime.now(UTC)
        or not compare_digest(
            interview.candidate_token_digest, sha256(credentials.credentials.encode()).hexdigest()
        )
    ):
        raise _authentication_required()
