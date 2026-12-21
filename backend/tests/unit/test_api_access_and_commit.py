from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from talentscout.api.main import create_app
from talentscout.db import session as db_session
from talentscout.db.models.job import Job, JobStatus
from talentscout.jobs.api.interviews import get_interview_graph
from talentscout.jobs.repositories.job import JobRepository


@pytest.mark.asyncio
async def test_public_api_requests_cannot_access_the_live_workspace() -> None:
    app = create_app()

    async def fail_if_called() -> None:
        pytest.fail("An unauthenticated request reached the provider dependency")

    app.dependency_overrides[get_interview_graph] = fail_if_called
    identifier = str(uuid4())
    job_path = f"/jobs/{identifier}"
    guidance_path = f"{job_path}/additional-interview-guidance"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.get("/jobs")).status_code == 401
        create = await client.post("/jobs", json={"title": "Engineer", "description": "Test"})
        assert create.status_code == 401
        assert (await client.get(job_path)).status_code == 401
        assert (await client.get(f"{job_path}/interviews")).status_code == 401
        assert (await client.post(f"{job_path}/interviews")).status_code == 401
        assert (await client.get(guidance_path)).status_code == 401
        assert (await client.post(guidance_path, files={
            "file": ("sample.txt", b"synthetic guidance", "text/plain"),
        })).status_code == 401
        assert (await client.get(f"/interviews/{identifier}")).status_code == 401
        assert (await client.post(f"/interviews/{identifier}/answers", json={
            "candidate_answer": "Use a connection pool.", "expected_turn": 0,
        })).status_code == 401
        assert (await client.post(f"/interviews/{identifier}/candidate-access")).status_code == 401


@pytest.mark.asyncio
async def test_job_api_cannot_report_creation_if_commit_fails(
    monkeypatch: pytest.MonkeyPatch,
    recruiter_headers: dict[str, str],
) -> None:
    rolled_back = False

    class FailingCommit:
        async def __aenter__(self) -> "FailingCommit":
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

        async def commit(self) -> None:
            raise RuntimeError("Simulated write failure")

        async def rollback(self) -> None:
            nonlocal rolled_back
            rolled_back = True

    async def simulate_insert(repository: JobRepository, job: Job) -> Job:
        job.id = uuid4()
        job.status = JobStatus.DRAFT
        return job

    monkeypatch.setattr(db_session, "SessionFactory", FailingCommit)
    monkeypatch.setattr(JobRepository, "create", simulate_insert)

    async with AsyncClient(
        transport=ASGITransport(app=create_app(), raise_app_exceptions=False),
        base_url="http://test",
        headers=recruiter_headers,
    ) as client:
        response = await client.post("/jobs", json={"title": "Engineer", "description": "Test"})

    assert response.status_code == 500
    assert rolled_back
