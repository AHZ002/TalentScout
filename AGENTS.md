# TalentScout engineering instructions

TalentScout runs adaptive technical interviews from a required Job Description and optional Additional Interview Guidance. Consult the relevant section of [ARCHITECTURE.md](ARCHITECTURE.md) only when the task needs architectural, setup, or deployment context.

## Working agreements

- Inspect the relevant code first. Resolve meaningful ambiguity with the user. Explain tradeoffs and challenge decisions when evidence supports a better approach.
- Before a meaningful change, identify the exact files and locations, why they change, and the required dependencies and commands. Recommend one next implementation step and get approval before substantial architectural changes.
- Ship small, production-quality changes. Keep components focused, preserve existing behavior and comments where applicable, and avoid unrelated refactors or placeholder implementations. Include required configuration, dependencies, and migrations when they are in scope.
- Use strict typing and Pydantic schemas for important inputs and LLM outputs. Keep deterministic storage, processing, embedding, retrieval, and validation in services. Use LangGraph for orchestration and keep provider interfaces replaceable where practical.
- Use the JD as the role's source of truth. Guidance supplies optional assessment priorities without duplicating the JD. Keep legacy company context out of onboarding and interviews. Use interview evidence to adapt questions and support assessments.
- Run relevant checks after each meaningful change. Verify real database or provider behavior when needed, report gaps in verification, and fix root causes without weakening checks. Summarize significant decisions and give a suggested commit message.

## Routine commands

From the root in PowerShell, using the project's Python 3.12 environment.

```powershell
.\.venv\Scripts\python.exe -m uvicorn talentscout.api.main:app --reload --app-dir backend/src
.\.venv\Scripts\python.exe -m pytest -m "not integration"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy backend/src
```

From `frontend/`, run `npm ci` for setup, `npm run dev` to start Vite, and `npm run lint` plus `npm run build` to verify changes. See [development setup](ARCHITECTURE.md#development-commands) before running migrations and [testing procedures](ARCHITECTURE.md#tests-and-verification) before running integration tests.
