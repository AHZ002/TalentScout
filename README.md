# TalentScout

Copyright © 2026 AHZ002. Licensed under the [MIT License](LICENSE).

[Live demo](https://talentscout.abdulhadizeeshan79.workers.dev/) · [API docs](https://talentscout-b9su.onrender.com/docs) · [Backend health check](https://talentscout-b9su.onrender.com/health)

Backend API base URL `https://talentscout-b9su.onrender.com`

TalentScout is an AI-powered technical screening platform. It turns a job description into a set of competencies, asks adaptive interview questions, and produces an assessment grounded in the candidate’s answers.

The homepage includes a fictional walkthrough. When live demos are enabled, **Try live demo** creates a temporary guest workspace without registration. Add a role, upload non-confidential company guidance, then open the candidate link in a second tab. Return to the original tab for the assessment. The owner workspace is separate.

## How it works

1. A recruiter creates a role with a title and a job description. They can upload TXT or PDF guidance to highlight skills, scenarios, or topics to assess.
2. TalentScout starts an interview and generates the first question. As the candidate answers, it evaluates the evidence, tracks competency gaps, and uses them to select the next question.
3. The recruiter can review completed assessments in the role’s interview history. Each report includes competency-level findings, supporting evidence, and areas that need follow-up.

The React and TypeScript frontend calls a FastAPI backend. LangGraph coordinates role analysis, question generation, answer evaluation, and reporting through Groq. Jina and pgvector support retrieval from optional guidance. PostgreSQL stores jobs, document metadata, and interview sessions.

## Find your way around

| Area | Start here |
| --- | --- |
| Recruiter and candidate views, guest access and typed HTTP client | [Frontend guide](frontend/README.md) |
| HTTP routes, session persistence and access checks | [Interview API](backend/src/talentscout/jobs/api/interviews.py), [repositories](backend/src/talentscout/jobs/repositories), [guest workspaces](backend/src/talentscout/api/guests.py) |
| Question selection, evaluation and reporting | [LangGraph workflow](backend/src/talentscout/agents/graph.py), [persisted state](backend/src/talentscout/agents/state_serializer.py) |
| Guidance processing and job-scoped vector search | [Document service](backend/src/talentscout/jobs/services/document.py), [chunk repository](backend/src/talentscout/jobs/repositories/document_chunk.py) |
| Schema and migrations | [SQLAlchemy models](backend/src/talentscout/db/models), [Alembic revisions](backend/migrations/versions) |

The API saves the final answer before generating the assessment. If generation fails, the session can show a pending report. Retrying a recoverable failure runs the report step without submitting the answer again. The [guest workflow tests](backend/tests/integration/test_guest_workspace.py) exercise this path with synthetic data.

## Contributing

[@AHZ002](https://github.com/AHZ002) created and maintains TalentScout. See [CONTRIBUTING.md](CONTRIBUTING.md) for local checks, bug reports and pull requests. Follow [SECURITY.md](SECURITY.md) for private vulnerability reporting. You can run the standard checks without AI provider accounts.

## Run locally

You’ll need Python 3.12, Node.js 20.19+ on the 20.x line or 22.12+, Docker with Compose, and Groq and Jina API keys. The commands below use PowerShell.

### 1. Configure the backend

From the repository root, create a virtual environment and install the backend and development tools.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
if (!(Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Set `TALENTSCOUT_GROQ_API_KEY` and `TALENTSCOUT_JINA_API_KEY` in the root `.env`. The current backend requires a Jina key to start interviews even when the role has no guidance. To enable the recruiter workspace, set `TALENTSCOUT_RECRUITER_TOKEN` to a private, randomly generated value of at least 32 characters. Keep all three values in the backend environment.

### 2. Start PostgreSQL and the API

The following commands target the local Compose database and local file storage, overriding those two settings for this terminal. Compose publishes port 5432 with development credentials. Use a trusted development machine and restrict external access to that port. Wait for `docker compose ps` to show PostgreSQL as healthy before enabling pgvector and applying migrations.

```powershell
$env:TALENTSCOUT_DATABASE_URL = 'postgresql+psycopg://talentscout:talentscout@localhost:5432/talentscout'
$env:TALENTSCOUT_STORAGE_BACKEND = 'local'
docker compose up -d postgres
docker compose ps
```

```powershell
docker compose exec postgres psql -U talentscout -d talentscout -c "CREATE EXTENSION IF NOT EXISTS vector"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn talentscout.api.main:app --reload --app-dir backend/src
```

The API runs on port 8000. Open the [interactive API docs](http://127.0.0.1:8000/docs) to explore the endpoints.

### 3. Start the frontend

Run these commands from the repository root in a second terminal.

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints, typically `http://localhost:5173`. The frontend uses `http://127.0.0.1:8000` by default. If you use a different API URL, set `VITE_API_BASE_URL` in the frontend environment and include the browser’s origin in `TALENTSCOUT_CORS_ORIGINS`.

Use **Owner access** to sign in with the recruiter token. Starting a live interview produces a private candidate link valid for 24 hours. For an unfinished interview, use **Replace candidate link** in interview history to renew access and invalidate the previous link.

## Checks

From the root, run the backend unit tests, lint, and source type checks.

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not integration"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy backend/src
```

From `frontend/`, run `npm run lint` and `npx --no-install tsc -b`. Use `npm run build` when verifying a production bundle. Follow the [isolated database instructions](CONTRIBUTING.md#database-tests) before running integration tests. Pytest ignores the application's `.env` and skips live Jina tests unless explicitly enabled.

## Live demo setup

Guest access defaults to off. Use the same Supabase project for PostgreSQL and anonymous Auth.

1. Apply Alembic through revision `b38a46c9a512`. Existing jobs stay private. The migration revokes direct table grants for Supabase browser roles. Check for other grants, views and functions exposing these tables, and keep the owner storage bucket private.
2. Enable [anonymous sign-ins](https://supabase.com/docs/guides/auth/auth-anonymous) and [Turnstile CAPTCHA protection](https://supabase.com/docs/guides/auth/auth-captcha) in Supabase Auth. Restrict the widget to the frontend hostname. Put its secret only in Supabase. The API forwards the challenge to Supabase and relies on Supabase to validate it. Signups share the backend IP, so check the anonymous sign-in rate limit.
3. Enable [Supabase Cron](https://supabase.com/docs/guides/cron/quickstart) and run [guest_cleanup.sql](backend/guest_cleanup.sql) once in its SQL editor. Verify successful runs in Cron history. Access expires at 24 hours even if cleanup is delayed. Every five minutes the job deletes expired workspaces, related jobs, guidance, chunks, sessions, reports and associated anonymous users. Usage counters are retained for up to two days. Check for orphan anonymous users after signup or database failures.
4. On Render configure `TALENTSCOUT_SUPABASE_URL`, `TALENTSCOUT_SUPABASE_PUBLISHABLE_KEY` (sb_publishable_ key), `TALENTSCOUT_GUEST_DAILY_OPERATIONS` and `TALENTSCOUT_GUEST_ENABLED=true`. Keep debug disabled. Set CORS to the exact frontend origin. Confirm a bogus challenge sent to `POST /guests` is rejected before opening the demo.
5. Set the public `VITE_TURNSTILE_SITE_KEY` and `VITE_API_BASE_URL` for the Cloudflare frontend build and rebuild. Never put backend credentials in Vite. Use separate browsers to check isolation, role creation, upload, candidate link replacement, interview resumption and report generation.

With a site key configured, the homepage checks `GET /guests/status` before offering the live demo. The sample remains available while the API starts or if the check fails. To pause guest access, set `TALENTSCOUT_GUEST_ENABLED=false` on Render and deploy that setting. This also blocks existing guest links. No frontend rebuild is required.

### Limits and retention

The API exchanges a successful anonymous signup for a random workspace credential. Only its digest is saved in PostgreSQL. The browser keeps the credential in tab session storage. Exiting clears local access. Anyone holding a candidate link can answer that interview and see its final report until expiry or replacement. Guest links expire with the workspace.

Each workspace allows two roles, three files per role, two interviews and up to five questions per interview. Uploads accept PDF or UTF-8 TXT up to 2 MiB. Guest guidance must be text-readable, up to 20 PDF pages and 20,000 characters. Guest originals are discarded after processing. Extracted chunks, embeddings and interview state are retained temporarily. Jina and Groq process inputs under their own data policies. Use synthetic or non-sensitive information.

PostgreSQL limits guest signup attempts to 10 per minute globally. Upload, start and answer attempts share a budget of 8 per minute and 24 per UTC day per workspace, with a configurable global daily cap (default 60). Attempts can count even on failure. One attempt may make multiple provider calls, including retries. Set provider-side spending limits and check free quotas before release. These limits do not guarantee zero cost.

## Deployment notes

Compose provides PostgreSQL for local development. The API and frontend run separately. Apply Alembic migrations to the intended database and configure the recruiter token on the API host before releasing the matching backend and frontend builds. Previously shared interview URLs require a new candidate link from the recruiter workspace. The recruiter credential grants access to the entire workspace and is intended for a single operator.
