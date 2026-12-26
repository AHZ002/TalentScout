from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.db.models.job import Job


class JobRepository:
    """Handles database operations for hiring jobs."""

    def __init__(self, session: AsyncSession, workspace_id: UUID | None = None) -> None:
        self.session = session
        self.workspace_id = workspace_id

    async def create(self, job: Job) -> Job:
        """Save a new job to the database."""
        job.workspace_id = self.workspace_id
        self.session.add(job)
        await self.session.flush()
        await self.session.refresh(job)
        return job

    async def get_by_id(self, job_id: UUID) -> Job | None:
        """Find a job by its ID."""
        result = await self.session.execute(
            select(Job).where(Job.id == job_id, Job.workspace_id == self.workspace_id)
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> list[Job]:
        """Return hiring jobs, newest first."""
        result = await self.session.execute(
            select(Job).where(Job.workspace_id == self.workspace_id).order_by(Job.created_at.desc())
        )
        return list(result.scalars().all())
