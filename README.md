# TalentScout

TalentScout is an AI-powered technical screening platform. It turns a job description into a set of competencies, asks adaptive interview questions, and produces an assessment grounded in the candidate’s answers.

The public homepage shows a walkthrough with fictional data. Live interviews are part of the private recruiter workspace.

## How it works

1. A recruiter creates a role with a title and a job description. They can upload TXT or PDF guidance to highlight skills, scenarios, or topics to assess.
2. TalentScout starts an interview and generates the first question. As the candidate answers, it evaluates the evidence, tracks competency gaps, and uses them to select the next question.
3. The recruiter can review completed assessments in the role’s interview history. Each report includes competency-level findings, supporting evidence, and areas that need follow-up.

The React and TypeScript frontend calls a FastAPI backend. LangGraph coordinates role analysis, question generation, answer evaluation, and reporting through Groq. Jina and pgvector support retrieval from optional guidance. PostgreSQL stores jobs, document metadata, and interview sessions.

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

The following commands target the local Compose database and local file storage, overriding those two settings for this terminal. Wait for `docker compose ps` to show PostgreSQL as healthy before enabling pgvector and applying migrations.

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

Use **Recruiter access** to sign in with the recruiter token. Starting a live interview produces a private candidate link valid for 24 hours. For an unfinished interview, use **Replace candidate link** in interview history to renew access and invalidate the previous link.

## Checks

From the root, run the backend unit tests, lint, and source type checks.

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not integration"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy backend/src
```

From `frontend/`, run `npm run lint` and `npm run build`. For integration tests, use a dedicated PostgreSQL test database with pgvector and the migrations applied. Set the test database URL and a valid Jina key, use local document storage, and run `.\.venv\Scripts\python.exe -m pytest -m integration` from the root.

## Deployment status

Compose provides PostgreSQL for local development. The API and frontend run separately. Apply Alembic migrations to the intended database and configure the recruiter token on the API host before releasing the matching backend and frontend builds. Previously shared interview URLs require a new candidate link from the recruiter workspace. The recruiter credential grants access to the entire workspace and is intended for a single operator.
