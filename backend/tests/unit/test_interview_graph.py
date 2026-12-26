"""Unit tests for the LangGraph interview workflow."""

from uuid import uuid4

import pytest

from talentscout.agents.answer_evaluation import (
    AnswerEvaluation,
    AnswerEvaluationAgent,
    EvaluationLevel,
    InterviewDecision,
)
from talentscout.agents.assessment_report import (
    AssessmentReport,
    AssessmentReportAgent,
    AssessmentReportRequest,
    CompetencyAssessment,
)
from talentscout.agents.graph import build_interview_graph
from talentscout.agents.question_constraints import (
    MAX_INTERVIEW_QUESTION_LENGTH,
)
from talentscout.agents.role_competency import (
    AssessmentPriority,
    CompetencyRequirement,
    RequirementEvidence,
    RequirementSource,
    RoleCompetencyAgent,
    RoleCompetencyAnalysis,
)
from talentscout.agents.state import InterviewState


class FakeRoleCompetencyAgent(RoleCompetencyAgent):
    """Return a deterministic role analysis without calling a real LLM."""

    def __init__(self) -> None:
        """Initialize the fake agent and its call tracking."""
        self.call_count = 0
        self.last_request = None

    async def analyze(self, request) -> RoleCompetencyAnalysis:
        """Return a deterministic competency analysis."""
        self.call_count += 1
        self.last_request = request

        return RoleCompetencyAnalysis(
            role_summary="Python backend engineer",
            required_technologies=["Python", "FastAPI"],
            competencies=[
                CompetencyRequirement(
                    name="API resilience",
                    description="Ability to build resilient backend APIs.",
                    priority=AssessmentPriority.MEDIUM,
                    source=RequirementSource.JOB_DESCRIPTION,
                    technologies=["FastAPI"],
                    assessment_focus=["Error handling"],
                    evidence=[
                        RequirementEvidence(
                            source=RequirementSource.JOB_DESCRIPTION,
                            excerpt="Build resilient backend APIs.",
                        )
                    ],
                ),
            ],
            guidance_priorities=[],
            de_emphasized_areas=[],
        )


class TwoCompetencyRoleAgent(FakeRoleCompetencyAgent):
    """Return two competencies to test target selection and progression."""

    async def analyze(self, request) -> RoleCompetencyAnalysis:
        """Add a second competency to the normal deterministic analysis."""
        analysis = await super().analyze(request)
        second_competency = CompetencyRequirement(
            name="Database scalability",
            description="Ability to design scalable database access.",
            priority=AssessmentPriority.HIGH,
            source=RequirementSource.JOB_DESCRIPTION,
            technologies=["PostgreSQL"],
            assessment_focus=["Connection pooling", "Query performance"],
            evidence=[
                RequirementEvidence(
                    source=RequirementSource.JOB_DESCRIPTION,
                    excerpt="Design scalable database access.",
                )
            ],
        )
        return analysis.model_copy(
            update={
                "competencies": [
                    *analysis.competencies,
                    second_competency,
                ]
            }
        )


class FakeDocumentChunk:
    """Represent the document-chunk fields needed by the graph test."""

    def __init__(self, text: str) -> None:
        """Initialize a fake retrieved document chunk."""
        self.text = text


class FakeRetriever:
    """Return deterministic retrieval results without accessing the database."""

    def __init__(self) -> None:
        """Initialize the fake retriever and call tracking."""
        self.call_count = 0
        self.queries: list[str] = []

    async def retrieve(
        self,
        job_id,
        query: str,
        limit: int = 5,
    ) -> list:
        """Return no guidance while recording the retrieval request."""
        self.call_count += 1
        self.queries.append(query)
        return [
            FakeDocumentChunk(
                text="Focus on designing resilient FastAPI APIs.",
            )
        ]


class FakeAnswerEvaluationAgent(AnswerEvaluationAgent):
    """Return deterministic answer evaluations without calling an LLM."""

    def __init__(
        self,
        next_action: InterviewDecision = InterviewDecision.CONTINUE,
        assessed_competencies: list[str] | None = None,
        sufficiently_assessed_competencies: list[str] | None = None,
    ) -> None:
        """Initialize the fake evaluator and call tracking."""
        self.call_count = 0
        self.requests = []
        self.next_action = next_action

        self.assessed_competencies = (
            assessed_competencies if assessed_competencies is not None else ["API resilience"]
        )

        self.sufficiently_assessed_competencies = (
            sufficiently_assessed_competencies
            if sufficiently_assessed_competencies is not None
            else self.assessed_competencies.copy()
        )

    async def evaluate(self, request) -> AnswerEvaluation:
        """Return a deterministic answer evaluation."""
        self.call_count += 1
        self.requests.append(request)

        return AnswerEvaluation(
            correctness=EvaluationLevel.STRONG,
            depth=EvaluationLevel.ADEQUATE,
            reasoning=EvaluationLevel.STRONG,
            demonstrated_competencies=["API resilience"],
            strengths=["Clear architecture reasoning."],
            gaps=["Error handling was not discussed."],
            evidence=["Candidate described separating API and service layers."],
            assessed_competencies=self.assessed_competencies,
            sufficiently_assessed_competencies=self.sufficiently_assessed_competencies,
            next_action=self.next_action,
            decision_reason="Deterministic test routing decision.",
            confidence=0.9,
        )


class FakeAssessmentReportAgent(AssessmentReportAgent):
    """Return a deterministic final assessment without calling an LLM."""

    def __init__(self) -> None:
        """Initialize the fake report agent."""
        self.call_count = 0
        self.last_request: AssessmentReportRequest | None = None

    async def generate(self, request) -> AssessmentReport:
        """Return a deterministic final report."""
        self.call_count += 1
        self.last_request = request

        return AssessmentReport(
            overall_summary="Candidate demonstrated strong backend fundamentals.",
            competency_assessments=[
                CompetencyAssessment(
                    name="Python backend development",
                    performance=EvaluationLevel.STRONG,
                    evidence=["Candidate demonstrated layered backend design."],
                    gaps=["Error handling needs more evidence."],
                )
            ],
            strengths=["Clear architecture reasoning."],
            gaps=["Error handling needs more evidence."],
            follow_up_areas=["Exception handling."],
            confidence=0.9,
        )


class FakeLLM:
    """Return deterministic interview questions without calling an LLM provider."""

    def __init__(self, responses: list[str] | None = None) -> None:
        """Initialize the fake LLM and call tracking."""
        self.call_count = 0
        self.system_prompts: list[str] = []
        self.user_prompts: list[str] = []
        self.responses = responses

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> str:
        """Return a configured response or the default interview question."""
        self.call_count += 1
        self.system_prompts.append(system_prompt)
        self.user_prompts.append(user_prompt)

        if self.responses is not None:
            return self.responses[self.call_count - 1]

        return "How would you design a FastAPI service for this role?"


@pytest.mark.asyncio
async def test_interview_graph_reuses_initial_retrieval() -> None:
    """Verify that the first question reuses guidance retrieved during role analysis."""
    role_agent = FakeRoleCompetencyAgent()
    retriever = FakeRetriever()
    llm = FakeLLM()

    graph = build_interview_graph(
        retriever=retriever,
        llm=llm,
        role_competency_agent=role_agent,
    )

    job_id = uuid4()

    initial_state: InterviewState = {
        "job_id": job_id,
        "job_description": ("Build backend services using Python and FastAPI."),
    }

    result = await graph.ainvoke(initial_state)

    assert role_agent.call_count == 1
    assert retriever.call_count == 1
    assert llm.call_count == 1

    assert role_agent.last_request is not None
    assert role_agent.last_request.additional_guidance == [
        "Focus on designing resilient FastAPI APIs."
    ]

    assert result["retrieved_context"] == ["Focus on designing resilient FastAPI APIs."]

    assert result["role_competency_analysis"].role_summary == ("Python backend engineer")

    assert result["current_question"] == ("How would you design a FastAPI service for this role?")

    assert result["current_question"] == ("How would you design a FastAPI service for this role?")


@pytest.mark.asyncio
async def test_interview_graph_handles_initial_and_follow_up_turns() -> None:
    """Verify role analysis runs once and follow-up turns reuse the analysis."""
    role_agent = FakeRoleCompetencyAgent()
    evaluation_agent = FakeAnswerEvaluationAgent()
    retriever = FakeRetriever()
    llm = FakeLLM()

    graph = build_interview_graph(
        retriever=retriever,
        llm=llm,
        role_competency_agent=role_agent,
        answer_evaluation_agent=evaluation_agent,
    )

    job_id = uuid4()

    initial_state: InterviewState = {
        "job_id": job_id,
        "job_description": ("Build backend services using Python and FastAPI."),
    }

    first_result = await graph.ainvoke(initial_state)

    # Initial interview: role analysis and retrieval both happen.
    assert role_agent.call_count == 1
    assert retriever.call_count == 1
    assert llm.call_count == 1
    assert evaluation_agent.call_count == 0

    assert role_agent.last_request is not None
    assert role_agent.last_request.additional_guidance == [
        "Focus on designing resilient FastAPI APIs."
    ]

    assert first_result["retrieved_context"] == ["Focus on designing resilient FastAPI APIs."]

    assert first_result["interview_history"] == []

    assert first_result["current_question"] == (
        "How would you design a FastAPI service for this role?"
    )

    assert "No previous answer has been evaluated yet." in (llm.user_prompts[0])

    follow_up_state: InterviewState = {
        **first_result,
        "candidate_answer": (
            "I would use a layered architecture with separate API, service, and repository layers."
        ),
    }

    second_result = await graph.ainvoke(follow_up_state)

    # Follow-up: role analysis must NOT run again.
    assert role_agent.call_count == 1

    # Retrieval and question generation do happen again for adaptation.
    assert retriever.call_count == 2
    assert llm.call_count == 2
    assert evaluation_agent.call_count == 1
    assert second_result["interview_complete"] is False
    assert second_result["assessed_competencies"] == ["API resilience"]
    assert second_result["sufficiently_assessed_competencies"] == ["API resilience"]
    assert second_result["remaining_competencies"] == []
    assert evaluation_agent.requests[0].target_competency == "API resilience"

    assert second_result["answer_evaluation"].correctness is (EvaluationLevel.STRONG)

    # The answer has been evaluated and recorded, so it must not remain pending.
    assert second_result.get("candidate_answer", "") == ""

    assert "Error handling was not discussed." in llm.user_prompts[1]
    assert "Candidate described separating API and service layers." in llm.user_prompts[1]

    assert (
        "I would use a layered architecture with separate API, "
        "service, and repository layers." in llm.user_prompts[1]
    )

    assert second_result["interview_history"] == [
        {
            "question": ("How would you design a FastAPI service for this role?"),
            "candidate_answer": (
                "I would use a layered architecture with separate API, "
                "service, and repository layers."
            ),
            "evaluation": second_result["answer_evaluation"],
            "target_competency": "API resilience",
        }
    ]

    assert second_result["current_question"] == (
        "How would you design a FastAPI service for this role?"
    )


@pytest.mark.asyncio
async def test_interview_graph_generates_report_when_interview_is_complete() -> None:
    """Verify that the final answer routes to the assessment report."""
    role_agent = FakeRoleCompetencyAgent()
    evaluation_agent = FakeAnswerEvaluationAgent(
        next_action=InterviewDecision.COMPLETE,
    )
    report_agent = FakeAssessmentReportAgent()
    retriever = FakeRetriever()
    llm = FakeLLM()

    graph = build_interview_graph(
        retriever=retriever,
        llm=llm,
        role_competency_agent=role_agent,
        answer_evaluation_agent=evaluation_agent,
        assessment_report_agent=report_agent,
    )

    job_id = uuid4()

    initial_state: InterviewState = {
        "job_id": job_id,
        "job_description": ("Build backend services using Python and FastAPI."),
    }

    first_result = await graph.ainvoke(initial_state)

    final_state: InterviewState = {
        **first_result,
        "candidate_answer": ("I would separate the API, service, and repository layers."),
    }

    result = await graph.ainvoke(final_state)

    assert result["interview_complete"] is True
    assert result["completion_reason"] == "evidence_sufficient"
    assert role_agent.call_count == 1
    assert evaluation_agent.call_count == 1
    assert report_agent.call_count == 1

    # The final answer must be recorded before the report is generated.
    assert len(result["interview_history"]) == 1
    assert result["interview_history"][0]["candidate_answer"] == (
        "I would separate the API, service, and repository layers."
    )

    assert result["assessment_report"].overall_summary == (
        "Candidate demonstrated strong backend fundamentals."
    )


@pytest.mark.asyncio
async def test_interview_graph_continues_when_all_competencies_are_assessed() -> None:
    """Ensure CONTINUE is not overridden by full competency coverage."""
    role_agent = FakeRoleCompetencyAgent()
    evaluation_agent = FakeAnswerEvaluationAgent(
        next_action=InterviewDecision.CONTINUE,
        assessed_competencies=["API resilience"],
    )
    retriever = FakeRetriever()
    llm = FakeLLM()
    report_agent = FakeAssessmentReportAgent()

    graph = build_interview_graph(
        retriever=retriever,
        llm=llm,
        role_competency_agent=role_agent,
        answer_evaluation_agent=evaluation_agent,
        assessment_report_agent=report_agent,
    )

    job_id = uuid4()

    initial_state: InterviewState = {
        "job_id": job_id,
        "job_description": ("Build backend services using Python and FastAPI."),
    }

    # Generate the first question.
    first_result = await graph.ainvoke(initial_state)

    # Submit an answer to the generated question.
    follow_up_state: InterviewState = {
        **first_result,
        "candidate_answer": (
            "I would use structured exception handling and centralized error responses."
        ),
    }

    result = await graph.ainvoke(follow_up_state)

    # The evaluator says CONTINUE, so the interview must remain active
    # even though every role competency has now been assessed.
    assert result["interview_complete"] is False
    assert result["assessed_competencies"] == ["API resilience"]
    assert result["remaining_competencies"] == []

    # The interviewer must generate the next question.
    assert llm.call_count == 2
    assert result["current_question"] == ("How would you design a FastAPI service for this role?")

    # A final report must not be generated while the evaluator says CONTINUE.
    assert report_agent.call_count == 0


@pytest.mark.asyncio
async def test_interview_graph_rejects_early_completion_with_insufficient_evidence() -> None:
    """A COMPLETE recommendation cannot bypass unresolved competency evidence."""
    role_agent = FakeRoleCompetencyAgent()
    evaluation_agent = FakeAnswerEvaluationAgent(
        next_action=InterviewDecision.COMPLETE,
        assessed_competencies=["API resilience"],
        sufficiently_assessed_competencies=[],
    )
    report_agent = FakeAssessmentReportAgent()
    retriever = FakeRetriever()
    llm = FakeLLM()

    graph = build_interview_graph(
        retriever=retriever,
        llm=llm,
        role_competency_agent=role_agent,
        answer_evaluation_agent=evaluation_agent,
        assessment_report_agent=report_agent,
    )

    initial_state: InterviewState = {
        "job_id": uuid4(),
        "job_description": "Build backend services using Python and FastAPI.",
    }

    first_result = await graph.ainvoke(initial_state)

    result = await graph.ainvoke(
        {
            **first_result,
            "candidate_answer": (
                "I would use a layered architecture, but I have not "
                "explained error handling or resilience."
            ),
        }
    )

    assert result["interview_complete"] is False
    assert result["assessed_competencies"] == ["API resilience"]
    assert result["sufficiently_assessed_competencies"] == []
    assert result["remaining_competencies"] == ["API resilience"]
    assert report_agent.call_count == 0
    assert llm.call_count == 2


@pytest.mark.asyncio
async def test_interview_graph_retries_oversized_question() -> None:
    """Retry once when the LLM generates an oversized question."""
    oversized_question = "x" * (MAX_INTERVIEW_QUESTION_LENGTH + 1)
    valid_question = "How would you handle database connection failures?"
    llm = FakeLLM(responses=[oversized_question, valid_question])
    graph = build_interview_graph(
        retriever=FakeRetriever(),
        llm=llm,
        role_competency_agent=FakeRoleCompetencyAgent(),
    )
    initial_state: InterviewState = {
        "job_id": uuid4(),
        "job_description": "Build backend services using Python and FastAPI.",
    }

    result = await graph.ainvoke(initial_state)

    assert llm.call_count == 2
    assert result["current_question"] == valid_question
    assert len(result["current_question"]) <= MAX_INTERVIEW_QUESTION_LENGTH
    assert "previous output violated the length constraint" in llm.system_prompts[1]


@pytest.mark.asyncio
async def test_interview_graph_rejects_question_after_failed_retry() -> None:
    """Raise an error when both generated questions exceed the limit."""
    oversized_question = "x" * (MAX_INTERVIEW_QUESTION_LENGTH + 1)
    llm = FakeLLM(
        responses=[oversized_question, oversized_question],
    )
    graph = build_interview_graph(
        retriever=FakeRetriever(),
        llm=llm,
        role_competency_agent=FakeRoleCompetencyAgent(),
    )
    initial_state: InterviewState = {
        "job_id": uuid4(),
        "job_description": "Build backend services using Python and FastAPI.",
    }

    with pytest.raises(
        ValueError,
        match="could not generate a valid question within",
    ):
        await graph.ainvoke(initial_state)

    assert llm.call_count == 2


@pytest.mark.asyncio
async def test_interview_graph_moves_to_next_unresolved_competency() -> None:
    """Move to the next competency after sufficient evidence is collected."""
    role_agent = TwoCompetencyRoleAgent()
    evaluation_agent = FakeAnswerEvaluationAgent(
        next_action=InterviewDecision.CONTINUE,
        assessed_competencies=["API resilience"],
        sufficiently_assessed_competencies=["API resilience"],
    )
    llm = FakeLLM()
    graph = build_interview_graph(
        retriever=FakeRetriever(),
        llm=llm,
        role_competency_agent=role_agent,
        answer_evaluation_agent=evaluation_agent,
    )
    initial_state: InterviewState = {
        "job_id": uuid4(),
        "job_description": "Build reliable Python backend services.",
    }

    first_result = await graph.ainvoke(initial_state)

    assert first_result["current_question_competency"] == "API resilience"

    result = await graph.ainvoke(
        {
            **first_result,
            "candidate_answer": (
                "I would implement structured error handling, retries, "
                "timeouts, and centralized exception responses."
            ),
        }
    )

    assert result["remaining_competencies"] == ["Database scalability"]
    assert result["current_question_competency"] == "Database scalability"
    assert evaluation_agent.requests[0].target_competency == "API resilience"


@pytest.mark.asyncio
async def test_interview_graph_keeps_unresolved_competency_as_target() -> None:
    """Continue probing the same competency while evidence is insufficient."""
    role_agent = TwoCompetencyRoleAgent()
    evaluation_agent = FakeAnswerEvaluationAgent(
        next_action=InterviewDecision.CONTINUE,
        assessed_competencies=["API resilience"],
        sufficiently_assessed_competencies=[],
    )
    graph = build_interview_graph(
        retriever=FakeRetriever(),
        llm=FakeLLM(),
        role_competency_agent=role_agent,
        answer_evaluation_agent=evaluation_agent,
    )
    initial_state: InterviewState = {
        "job_id": uuid4(),
        "job_description": "Build reliable Python backend services.",
    }

    first_result = await graph.ainvoke(initial_state)

    result = await graph.ainvoke(
        {
            **first_result,
            "candidate_answer": "I would use try/except blocks.",
        }
    )

    assert result["remaining_competencies"] == [
        "API resilience",
        "Database scalability",
    ]
    assert result["current_question_competency"] == "API resilience"
    assert evaluation_agent.requests[0].target_competency == "API resilience"


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [5, 8])
async def test_interview_graph_records_max_turn_completion_reason(limit: int) -> None:
    """Record an incomplete assessment when the safety limit is reached."""
    evaluation_agent = FakeAnswerEvaluationAgent(
        next_action=InterviewDecision.CONTINUE,
        assessed_competencies=["API resilience"],
        sufficiently_assessed_competencies=[],
    )
    report_agent = FakeAssessmentReportAgent()
    graph = build_interview_graph(
        retriever=FakeRetriever(),
        llm=FakeLLM(),
        role_competency_agent=FakeRoleCompetencyAgent(),
        answer_evaluation_agent=evaluation_agent,
        assessment_report_agent=report_agent,
    )
    state: InterviewState = {
        "job_id": uuid4(),
        "job_description": "Build reliable Python backend services.",
    }

    state = await graph.ainvoke(state)
    for _ in range(8):
        state = await graph.ainvoke(
            {
                **state,
                "candidate_answer": "I would use basic exception handling.",
            },
            config={"configurable": {"max_turns": limit}} if limit == 5 else None,
        )
        if state["interview_complete"]:
            break

    assert len(state["interview_history"]) == limit

    assert state["interview_complete"] is True
    assert state["completion_reason"] == "max_turns_reached"
    assert state["remaining_competencies"] == ["API resilience"]
    assert report_agent.last_request is not None
    assert report_agent.last_request.completion_reason == "max_turns_reached"
    assert report_agent.last_request.remaining_competencies == ["API resilience"]
