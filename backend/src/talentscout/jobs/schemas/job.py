from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from talentscout.agents.role_competency import MAX_JOB_DESCRIPTION_LENGTH
from talentscout.db.models.job import JobStatus


class JobCreate(BaseModel):
    """Data required to create a new hiring job."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=MAX_JOB_DESCRIPTION_LENGTH)


class JobResponse(BaseModel):
    """Data returned by the API for a hiring job."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str
    description: str
    status: JobStatus
