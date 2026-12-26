"""Exercise actual HTTP routes, pgvector, LangGraph and cleanup with offline providers."""

import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from talentscout.agents.answer_evaluation import InterviewDecision
from talentscout.agents.assessment_report import AssessmentReportAgent
from talentscout.agents.graph import build_interview_graph
from talentscout.api import guests
from talentscout.api.main import create_app
from talentscout.config.settings import get_settings
from talentscout.db.models import (
    Document,
    DocumentChunk,
    GuestUsage,
    GuestWorkspace,
    InterviewSession,
    Job,
)
from talentscout.db.session import SessionFactory, engine, get_session
from talentscout.embeddings.jina import JinaEmbeddingService
from talentscout.jobs.api import interviews
from talentscout.llm.groq import GroqRateLimitError
from unit.test_interview_graph import (
    FakeAnswerEvaluationAgent,
    FakeAssessmentReportAgent,
    FakeLLM,
    TwoCompetencyRoleAgent,
)


@pytest.mark.integration
@pytest.mark.parametrize("failure", ["none", "omission", "repeated", "rate_limit"])
async def test_guest_workflow(monkeypatch, recruiter_headers, failure):
    settings = get_settings()
    monkeypatch.setattr(settings, "guest_enabled", True)
    monkeypatch.setattr(settings, "jina_api_key", "offline")
    monkeypatch.setattr(settings, "groq_api_key", "offline")
    monkeypatch.setattr(settings, "guest_daily_operations", 100)
    identities = [uuid4(), uuid4()]
    llm = FakeLLM()
    evaluator = FakeAnswerEvaluationAgent(next_action=InterviewDecision.CONTINUE)
    embeddings = []
    prompts = []

    async def generate_report(**kwargs):
        prompts.append(kwargs["user_prompt"])
        if failure == "rate_limit" and len(prompts) == 1:
            raise GroqRateLimitError()
        report = await FakeAssessmentReportAgent().generate(None)
        omissions = {"omission": 1, "repeated": 2}.get(failure, 0)
        report.competency_assessments[0].name = (
            "Database scalability" if len(prompts) <= omissions else "API resilience"
        )
        return report

    monkeypatch.setattr(llm, "generate_structured", generate_report, raising=False)

    async def signup(settings, captcha):
        return identities[int(captcha)]

    async def embed(self, text):
        embeddings.append(text)
        return [1.0] * 1024

    async def embed_many(self, texts):
        return [await embed(self, text) for text in texts]

    def graph(retriever, **kwargs):
        return build_interview_graph(
            retriever=retriever,
            llm=llm,
            role_competency_agent=TwoCompetencyRoleAgent(),
            answer_evaluation_agent=evaluator,
            assessment_report_agent=AssessmentReportAgent(llm),
            defer_report=kwargs["defer_report"],
        )

    monkeypatch.setattr(guests, "anonymous_signup", signup)
    monkeypatch.setattr(JinaEmbeddingService, "embed", embed)
    monkeypatch.setattr(JinaEmbeddingService, "embed_many", embed_many)
    monkeypatch.setattr(interviews, "build_interview_graph", graph)
    app = create_app()
    async with engine.connect() as connection:
        await connection.begin()

        async def test_session():
            async with AsyncSession(
                bind=connection,
                join_transaction_mode="create_savepoint",
                expire_on_commit=False,
            ) as session:
                yield session
                await session.commit()

        app.dependency_overrides[get_session] = test_session
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:

            async def guest(number):
                r = await client.post("/guests", json={"captcha_token": str(number)})
                assert r.status_code == 201
                return {"Authorization": "Bearer " + r.json()["token"]}

            first, second = await guest(0), await guest(1)
            payload = {"title": "Engineer", "description": "Build reliable APIs"}
            client.headers.update(first)
            job = (await client.post("/jobs", json=payload)).json()
            path = "/jobs/" + job["id"]
            docs = path + "/additional-interview-guidance"
            history = path + "/interviews"
            assert (await client.post("/jobs", json=payload)).status_code == 201
            assert (await client.post("/jobs", json=payload)).status_code == 429
            assert (await client.get("/jobs", headers=second)).json() == []
            files = {"file": ("guide.txt", b"Assess retry strategies", "text/plain")}
            for unauthorized in (second, recruiter_headers):
                for url in (path, docs, history):
                    assert (await client.get(url, headers=unauthorized)).status_code == 404
                assert (await client.post(history, headers=unauthorized)).status_code == 404
                r = await client.post(docs, headers=unauthorized, files=files)
                assert r.status_code == 404

            uploaded = await client.post(docs, files=files)
            assert uploaded.status_code == 201
            assert uploaded.json()["storage_path"] is None
            doc_id = uploaded.json()["id"]
            assert (await client.get(f"{docs}/{doc_id}", headers=second)).status_code == 404
            started = (await client.post(history)).json()
            assert "Assess retry strategies" in llm.user_prompts[0]
            url = "/interviews/" + started["id"]
            renew = url + "/candidate-access"
            candidate = {"Authorization": "Bearer " + started["candidate_token"]}
            retry = url + "/report"
            assert (await client.post(retry, headers=candidate)).status_code == 409
            assert (await client.post(retry, headers=second)).status_code == 401
            assert (await client.post(renew, headers=second)).status_code == 404
            assert (await client.get(url, headers=second)).status_code == 401
            assert (await client.get(history, headers=candidate)).status_code == 401
            for turn in range(5):
                state = (await client.get(url, headers=candidate)).json()
                assert state["turn_count"] == turn
                result = await client.post(
                    url + "/answers",
                    headers=candidate,
                    json={"candidate_answer": "Use backoff.", "expected_turn": turn},
                )
                assert result.status_code == 200
            assert len(prompts) == (2 if failure in ("omission", "repeated") else 1)
            if failure in ("omission", "repeated"):
                assert "omitted competencies" in prompts[1] and "API resilience" in prompts[1]
            if failure in ("repeated", "rate_limit"):
                assert result.json()["report_error"]
                pending = (await client.get(url, headers=candidate)).json()
                assert pending["report_pending"] and not pending["interview_complete"]
                assert pending["turn_count"] == 5 and pending["current_question"] is None
                assert pending["assessment_report"] is None
                assert (await client.get(history)).json()[0]["report_pending"]
                replay = await client.post(
                    url + "/answers", headers=candidate,
                    json={"candidate_answer": "Duplicate", "expected_turn": 4},
                )
                assert replay.status_code == 409
                before = len(embeddings)
                result = await client.post(retry, headers=candidate)
                assert result.status_code == 200
                assert len(embeddings) == before
            assert result.json()["interview_complete"] and not result.json()["report_pending"]
            assert result.json()["turn_count"] == evaluator.call_count == 5
            calls = len(prompts)
            assert (await client.post(retry, headers=candidate)).json() == result.json()
            assert len(prompts) == calls
            report = result.json()["assessment_report"]
            assert report and (await client.get(history)).json()[0]["assessment_report"] == report
            # Start a fresh minute bucket to exercise the interview cap independently.
            await connection.execute(
                delete(GuestUsage).where(GuestUsage.bucket == f"provider:{identities[0]}")
            )
            assert (await client.post(history)).status_code == 201
            third = await client.post(history)
            assert third.status_code == 429
            assert "two interviews" in third.json()["detail"]

            other = await client.post("/jobs", headers=second, json=payload)
            upload = f"/jobs/{other.json()['id']}/additional-interview-guidance"
            for _ in range(3):
                assert (await client.post(upload, headers=second, files=files)).status_code == 201
            assert (await client.post(upload, headers=second, files=files)).status_code == 429
            monkeypatch.setattr(settings, "guest_daily_operations", 1)
            exhausted = await client.post(f"/jobs/{other.json()['id']}/interviews", headers=second)
            assert exhausted.status_code == 429

            await connection.execute(
                update(GuestWorkspace)
                .where(GuestWorkspace.id == identities[0])
                .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
            )
            assert (await client.get("/jobs")).status_code == 401
            assert (await client.get(url, headers=candidate)).status_code == 401
            await connection.execute(
                delete(GuestWorkspace).where(GuestWorkspace.id == identities[0])
            )
            for model, identifier in (
                (Job, job["id"]),
                (InterviewSession, started["id"]),
                (Document, doc_id),
            ):
                assert (
                    await connection.scalar(select(model.id).where(model.id == UUID(identifier)))
                    is None
                )
            assert (
                await connection.scalar(
                    select(DocumentChunk.id).where(DocumentChunk.document_id == UUID(doc_id))
                )
                is None
            )
            assert (await client.get("/jobs", headers=second)).status_code == 200


@pytest.mark.integration
async def test_concurrent_quota_reservations():
    """One available slot must never admit two simultaneous operations."""
    bucket = str(uuid4())
    start = datetime.now(UTC)

    async def attempt():
        async with SessionFactory() as session:
            try:
                await guests.reserve(session, bucket, start, 1)
                await session.commit()
                return 200
            except HTTPException as exc:
                return exc.status_code

    try:
        assert sorted(await asyncio.gather(attempt(), attempt())) == [200, 429]
    finally:
        async with SessionFactory() as session:
            await session.execute(delete(GuestUsage).where(GuestUsage.bucket == bucket))
            await session.commit()
