"""Create isolated guest workspaces and enforce shared PostgreSQL quotas."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.config.settings import Settings, get_settings
from talentscout.db.models import Document, GuestUsage, GuestWorkspace, InterviewSession, Job
from talentscout.db.session import get_session

router = APIRouter(tags=["guests"])


class GuestRequest(BaseModel):
    captcha_token: str = Field(min_length=1, max_length=2048)


class GuestSession(BaseModel):
    token: str
    expires_at: datetime


async def reserve(session: AsyncSession, bucket: str, start: datetime, limit: int) -> None:
    statement = insert(GuestUsage).values(bucket=bucket, starts_at=start, used=1)
    statement = statement.on_conflict_do_update(
        index_elements=[GuestUsage.bucket, GuestUsage.starts_at],
        set_={"used": GuestUsage.used + 1},
        where=GuestUsage.used < limit,
    )
    if not limit or await session.scalar(statement.returning(GuestUsage.used)) is None:
        raise HTTPException(429, "Live demo limit reached. Please try again later.")


async def anonymous_signup(settings: Settings, captcha: str) -> UUID:
    # Supabase Auth validates Turnstile using the secret configured in its dashboard.
    key = settings.supabase_publishable_key
    if (
        not key
        or not key.get_secret_value().startswith("sb_publishable_")
        or not settings.supabase_url.startswith("https://")
    ):
        raise HTTPException(503, "Live demo unavailable.")
    try:
        async with httpx.AsyncClient(timeout=12) as client:
            response = await client.post(
                settings.supabase_url.rstrip("/") + "/auth/v1/signup",
                headers={"apikey": key.get_secret_value()},
                json={"data": {}, "gotrue_meta_security": {"captcha_token": captcha}},
            )
        if response.status_code == 429:
            raise HTTPException(429, "Too many demo requests. Please try again later.")
        if response.status_code in (400, 422):
            raise HTTPException(400, "Guest verification failed. Please retry.")
        response.raise_for_status()
        data = response.json()
        user = data["user"]
        if user["is_anonymous"] is not True or not data["access_token"]:
            raise ValueError
        return UUID(str(user["id"]))
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(503, "Guest sign-in unavailable. Please retry later.") from None


@router.get("/guests/status")
async def guest_status(settings: Settings = Depends(get_settings)) -> dict[str, bool]:
    """Report whether guest signups are enabled without creating a session."""
    return {"enabled": settings.guest_enabled and settings.guest_daily_operations > 0}


@router.post("/guests", status_code=201)
async def create_guest(
    payload: GuestRequest,
    settings: Settings = Depends(get_settings),
    session: AsyncSession = Depends(get_session, scope="function"),
) -> GuestSession:
    if not settings.guest_enabled or not settings.guest_daily_operations:
        raise HTTPException(503, "Live demo unavailable.")
    now = datetime.now(UTC)
    await reserve(session, "signup", now.replace(second=0, microsecond=0), 10)
    await session.commit()  # Count failed verifications too.
    user_id = await anonymous_signup(settings, payload.captcha_token)
    token = "guest_" + token_urlsafe(32)
    expires_at = now + timedelta(hours=24)
    session.add(
        GuestWorkspace(
            id=user_id,
            token_digest=sha256(token.encode()).hexdigest(),
            expires_at=expires_at,
        )
    )
    return GuestSession(token=token, expires_at=expires_at)


async def lock_guest(session: AsyncSession, workspace_id: UUID, *, provider: bool = False) -> None:
    """Only call before domain writes. Keep the quota reservation even on provider failure."""
    now = datetime.now(UTC)
    if provider:
        await reserve(session, f"provider:{workspace_id}", now.replace(second=0, microsecond=0), 8)
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        await reserve(session, f"daily:{workspace_id}", day, 24)
        await reserve(session, "provider", day, get_settings().guest_daily_operations)
        await session.commit()

    # Serialize mutations per workspace, including concurrent starts on different roles.
    locked = await session.scalar(
        select(GuestWorkspace.id)
        .where(GuestWorkspace.id == workspace_id, GuestWorkspace.expires_at > func.now())
        .with_for_update(skip_locked=True)
    )
    if locked is None:
        raise HTTPException(409, "Workspace busy or expired. Refresh and retry.")


async def check_job_limit(session: AsyncSession, workspace_id: UUID) -> None:
    await lock_guest(session, workspace_id)
    count = await session.scalar(select(func.count(Job.id)).where(Job.workspace_id == workspace_id))
    if count is not None and count >= 2:
        raise HTTPException(429, "The live demo allows two roles per workspace.")


async def check_upload_limit(session: AsyncSession, workspace_id: UUID, job_id: UUID) -> None:
    await lock_guest(session, workspace_id, provider=True)
    count = await session.scalar(select(func.count(Document.id)).where(Document.job_id == job_id))
    if count is not None and count >= 3:
        raise HTTPException(429, "The live demo allows three documents per role.")


async def check_interview_limit(session: AsyncSession, workspace_id: UUID) -> None:
    await lock_guest(session, workspace_id, provider=True)
    count = await session.scalar(
        select(func.count(InterviewSession.id)).join(Job).where(Job.workspace_id == workspace_id)
    )
    if count is not None and count >= 2:
        raise HTTPException(429, "The live demo allows two interviews per workspace.")
