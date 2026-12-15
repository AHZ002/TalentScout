# TalentScout architecture and deployment audit

Repository audit completed **15 December 2026**. This guide describes the checked-out code and the verification performed during the audit.

## Product and current status

TalentScout implements a recruiter dashboard and a candidate interview flow. Recruiters create a role with a title and a Job Description (JD), optionally upload Additional Interview Guidance, start interviews, and review completed assessments. Candidates open a session by its ID, answer one question at a time, and receive the next question or a final report. Postgres persists the session and its evidence across requests.

The code implements four LLM-backed responsibilities covering role analysis, question generation, answer evaluation, and final assessment. Guidance retrieval is the fifth functional responsibility and runs as a deterministic service inside the graph. LangGraph coordinates transitions. See [Tests and verification](#tests-and-verification) for the scope of the checks.

## Repository map

| Path | Responsibility |
| --- | --- |
| `backend/src/talentscout/api/` | FastAPI entry point (`api/main.py`), CORS and liveness endpoint. |
| `backend/src/talentscout/jobs/api/`, `schemas/`, `services/`, `repositories/` under `jobs/` | HTTP contracts and dependency wiring, Pydantic models, use cases, and SQLAlchemy data access for jobs, guidance, and sessions. |
| `backend/src/talentscout/agents/` | LangGraph nodes and routing, prompt and result models, interview state and JSON serialization. |
| `backend/src/talentscout/documents/`, `embeddings/`, `storage/`, `llm/` | TXT/PDF extraction and chunking, job-scoped vector retrieval, Jina embeddings, local/Supabase file adapters, and the Groq LLM adapter. |
| `backend/src/talentscout/config/`, `db/` | Cached Pydantic settings, async SQLAlchemy engine and request-scoped sessions, and typed ORM models. |
| `backend/migrations/` and `alembic.ini` | Alembic configuration and the PostgreSQL migration chain. |
| `backend/src/talentscout/scripts/` | Interactive live-provider interview harness and explicit embedding backfill. |
| `backend/tests/{unit,integration}/` | Service, graph, schema and adapter checks, plus API, database and Jina integration tests. |
| `frontend/src/` | React SPA. `main.tsx` mounts `App.tsx`. `api.ts` contains the typed fetch client. `App.css` and `index.css` style the views. |
| `pyproject.toml`, `frontend/package.json`, `frontend/package-lock.json` | Python package and tooling settings, frontend scripts and dependency lock. |
| `compose.yaml`, `.env.example` | Local PostgreSQL service and backend configuration template. |

The backend uses Python 3.12, FastAPI, Pydantic v2, SQLAlchemy async with Psycopg 3, Alembic, PostgreSQL with pgvector, LangGraph, Groq, HTTPX, and pypdf. The frontend uses React 19, TypeScript 6, Vite 8, plain CSS, and ESLint. The frontend lockfile declares a Vite Node range of `^20.19.0 || >=22.12.0`.

## Application workflows

### Recruiter and candidate UI

The default SPA view lists and creates roles, shows guidance metadata and job-scoped interview history, and launches an interview. A successful launch sets the hash to `#/interviews/{session_id}`. That view fetches the persisted state on load, submits answers, and displays the final report. Completed reports also appear in recruiter history. The frontend types describe successful API responses at compile time. The fetch client parses error details and trusts successful response JSON at runtime.

FastAPI routes delegate to services, which coordinate repositories and providers. FastAPI dependencies supply a shared request-scoped `AsyncSession`. Repositories flush or query, and the session dependency commits on success or rolls back when the request raises.

### Job onboarding and optional guidance

1. Job creation accepts `title` (1 to 200 characters) and `description` (the JD). Jobs start as `draft`. The old database column `jobs.company_context` is mapped as `legacy_company_context` for historical data. The input schema rejects that field and the current UI, public response, and interview workflow omit it.
2. The guidance endpoint accepts multipart `file` and stores bytes through `StorageService`. Local storage writes under `storage/documents/` relative to the backend working directory. The Supabase adapter writes to the configured bucket using the backend service-role key.
3. The request extracts UTF-8 text from `text/plain` or text from `application/pdf`, then chunks the extracted text into 1,000-character windows with 150-character overlap. Jina produces one vector per chunk using `jina-embeddings-v5-text-small` by default. The current API implementation makes those embedding calls sequentially and checks the returned dimensions.
4. The upload flow uses `processing`, `completed`, and `failed` document statuses. The model also defines `pending` as its default. The upload path records certain extraction or embedding failures as `failed` metadata, which the POST can return with HTTP 201. It writes the source file before processing, and the storage write is outside the database transaction.
5. Retrieval scopes chunks to the selected job and ranks them by pgvector cosine distance. A job with no chunks skips the query-embedding request. The current dependency still constructs a Jina client and requires its API key even for a JD-only interview.

### Adaptive interview and report

1. Starting an interview snapshots the selected JD into an `in_progress` database row. The graph retrieves up to five chunks using the JD and calls the Role & Competency Agent. The structured role analysis includes competency priorities and supporting excerpts with source labels for JD, guidance, or both.
2. The Question Agent initially reuses the retrieved context. On later turns it retrieves fresh guidance using the JD and the latest answer. It selects the first remaining competency in role-analysis order, falling back to the first competency when needed. Its prompt includes the target, role analysis, guidance, completed turns, latest evaluation, and gaps. The graph enforces a 500-character limit and gives one corrective retry when the returned question is blank or oversized. A missing response body can fail in the Groq adapter before this check.
3. Submitting an answer reloads and validates state. The Answer Evaluation Agent returns a structured assessment with evidence, gaps, competency coverage, and a routing recommendation. The graph validates competency names, records the question, answer, target, and evaluation, and recomputes which competencies still require evidence.
4. Conditional graph edges continue the interview or generate a report. Early completion requires both an evaluator recommendation to complete and sufficient evidence across all tracked competencies. The eight-evaluated-turn cap can finish an incomplete assessment. The report includes per-competency performance and evidence, an overall summary, strengths, gaps, follow-up areas, and confidence. For unresolved competencies, the report code explicitly records insufficient evidence.
5. Start and submit requests run the graph to a question or report and save the validated state. Postgres JSONB is the durable state store. A conditional SQL update compares the previous JSON snapshot and in-progress status before writing, protecting against concurrent overwrites. Concurrent requests can still do duplicate provider work, and a late retry carries only answer text without an expected question or turn identifier.

Role analysis, evaluation, and reports use strict JSON Schema requests to Groq and Pydantic validation of the result. The Groq adapter has configurable timeouts, bounded retries for selected transient errors, and structured API error responses. Retrieval and question validation have separate failure paths. Supporting excerpts are model-produced text. Report guards check competency coverage and sufficiency, while exact transcript attribution and model output quality still require evaluation.

### HTTP API

| Method | Route | Behavior |
| --- | --- | --- |
| GET | `/health` | Process liveness. Returns `{"status":"ok"}`. |
| GET, POST | `/jobs` | List newest first or create a job. |
| GET | `/jobs/{job_id}` | Get a job by ID. |
| GET, POST | `/jobs/{job_id}/additional-interview-guidance` | List guidance metadata or upload a file and process it in the request. |
| GET | `/jobs/{job_id}/additional-interview-guidance/{document_id}` | Get job-scoped document metadata. |
| GET, POST | `/jobs/{job_id}/interviews` | List newest-first session summaries with reports or start a session and get the first question. |
| GET | `/interviews/{session_id}` | Get candidate-facing state and the completed report, when available. |
| POST | `/interviews/{session_id}/answers` | Accept a nonblank `candidate_answer` and return the next state. Completed sessions and concurrent changes can return 409. |

FastAPI exposes `/docs` and `/openapi.json`. The routes currently have no user authentication or recruiter/candidate authorization. Job and session IDs identify records. The dashboard disables launch for closed jobs in the UI, while the API's start service checks job existence without enforcing job status.

## Database and migrations

| Table | Stored data and relationships |
| --- | --- |
| `jobs` | UUID, title, JD, legacy context, `draft/active/closed` status and timestamps. |
| `documents` | UUID, job FK, original filename, content type, storage path, status and timestamps. |
| `document_chunks` | UUID, document FK, chunk order, text, nullable `vector(1024)` and creation timestamp. |
| `interview_sessions` | UUID, job FK, `in_progress/completed` status, JSONB state and timestamps. State includes the JD snapshot, competencies, questions, answers, evaluations, retrieval context and report. |

Foreign keys cascade from job to guidance and sessions and from guidance to chunks. Database cascades do not remove stored files. The schema indexes the foreign keys used by the lookup paths. Vector search currently orders by exact cosine distance, with no approximate vector index declared.

The single Alembic chain creates jobs (`34633b62a618`), adds legacy company context (`d688fe14a740`), creates documents (`d08617136b76`) and initial 1,536-dimensional chunks (`a963e816ac36`), changes the column to 1,024 dimensions (`9e08e12d2be9`), and creates sessions (`c8e8e2f1523b`, current repository head). Provision the database with the `vector` extension visible to the migration role before running migrations. The Compose image supplies pgvector binaries, but the migration chain contains no `CREATE EXTENSION` step. The dimension change issues a direct type alteration. Verify compatibility and plan re-embedding before applying it to a database with legacy vectors.

## Configuration and deployment

| Setting | Meaning |
| --- | --- |
| `TALENTSCOUT_DATABASE_URL` | Backend and Alembic use a `postgresql+psycopg://` DSN. Settings and `.env.example` default to the local Compose DB. The example also includes a commented Supabase session pooler DSN. |
| `TALENTSCOUT_STORAGE_BACKEND` | `local` by default, or `supabase`. Supabase mode requires `TALENTSCOUT_SUPABASE_URL`, `TALENTSCOUT_SUPABASE_SERVICE_ROLE_KEY` and a provisioned bucket named by `TALENTSCOUT_SUPABASE_STORAGE_BUCKET` (default `talentscout-documents`). |
| `TALENTSCOUT_JINA_API_KEY`, `TALENTSCOUT_EMBEDDING_MODEL`, `TALENTSCOUT_EMBEDDING_DIMENSIONS` | Jina credentials and model settings. Model and stored-vector dimensions must agree with the schema. |
| `TALENTSCOUT_GROQ_API_KEY`, `TALENTSCOUT_LLM_MODEL` | Groq credentials and model (default `openai/gpt-oss-20b`). `TALENTSCOUT_LLM_*` also controls timeouts, retries, backoff and structured completion budget. The settings default for the budget is 4,096 tokens and the example sets 2,048. |
| `TALENTSCOUT_APP_NAME`, `TALENTSCOUT_APP_VERSION`, `TALENTSCOUT_ENVIRONMENT`, `TALENTSCOUT_DEBUG` | API metadata and environment settings. |
| `TALENTSCOUT_CORS_ORIGINS` | JSON array of allowed browser origins. Defaults to localhost and 127.0.0.1 on port 5173. Current middleware allows GET, POST and OPTIONS and the Content-Type header, with credentials disabled. |
| `VITE_API_BASE_URL` | Public frontend API URL injected at build time. Defaults to `http://127.0.0.1:8000`. Set it via frontend environment configuration or the build environment. Keep backend credentials out of frontend variables. |

Settings load `.env` relative to the backend process working directory. Run backend commands from the root. The root `.env` and `frontend/.env` are ignored by Git. Use `.env.example` as a reference without committing secrets.

- **Checked-in infrastructure.** Compose defines one service, `postgres`, using `pgvector/pgvector:pg18`, host port 5432, a named persistent volume and a `pg_isready` health check. Backend and frontend run separately. The repository has no app Dockerfiles, release pipeline or hosting manifest. `npm run build` emits a static site to `frontend/dist` by default.
- **Observed local configuration.** The root dotenv file points to a Supabase PostgreSQL pooler with SSL required, selects local file storage and has values present for Groq and Jina credentials. The frontend dotenv file points to a local API. These are configuration observations. Database hosting and uploaded-file storage are independent.
- **Deployment verification pending.** Live database connectivity, deployed migration revision, vector extension and row counts, bucket availability, live Groq/Jina calls, browser end-to-end behavior, and any publicly hosted frontend or backend remain unverified in this audit. Docker Compose parsed the service definition. The sandbox account could not query the Docker daemon.

## Development commands

From the repository root in PowerShell. Create the environment on a fresh checkout and copy the template only if `.env` is absent.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
if (!(Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

For a local DB, configure `TALENTSCOUT_DATABASE_URL` for the Compose instance before running Alembic. After starting it, confirm the extension exists or provision it on the intended development database. For a managed development database, use that database's migration-capable connection and confirm its extension and privileges.

```powershell
docker compose up -d postgres
docker compose exec postgres psql -U talentscout -d talentscout -c "CREATE EXTENSION IF NOT EXISTS vector"
.\.venv\Scripts\python.exe -m alembic heads
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn talentscout.api.main:app --reload --app-dir backend/src
```

In a second terminal, install from the frontend lockfile and start Vite. Open the URL printed by Vite, normally `http://localhost:5173`. Alembic, pytest and CLI scripts account for Psycopg's Selector event-loop requirement on Windows. Verify the event loop when changing how Uvicorn is launched on Windows.

```powershell
cd frontend
npm ci
npm run dev
```

## Tests and verification

Run the backend commands from the root. Run the npm commands from `frontend/`.

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not integration"
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy backend/src
.\.venv\Scripts\python.exe -m mypy backend/src backend/tests
npm run lint
npm run build
```

Use `.\.venv\Scripts\python.exe -m pytest -m integration` against a dedicated, migrated test database with pgvector and a valid Jina key. The suite creates test records and uploads files. Use local document storage for the existing document API integration test because its cleanup removes a filesystem path. Interview API integration tests use the actual database and substitute the graph dependency. Plain `pytest` includes the integration suite. Frontend verification currently uses ESLint, TypeScript/Vite build, and browser smoke testing as applicable. There is no configured frontend test runner.

For manual verification with real providers, `.\.venv\Scripts\python.exe -m talentscout.scripts.run_real_interview` runs the graph interactively and prints agent output without writing database records. It selects an existing job with guidance unless `TALENTSCOUT_TEST_JOB_ID` is supplied through the process environment. It bypasses the HTTP session layer. Use the UI or API to verify actual persistence and retrieval. The separate `talentscout.scripts.reembed_missing_chunks` module **writes** embeddings for existing NULL-vector rows in the configured database.

| Check | Audit result |
| --- | --- |
| Backend unit suite | 64 passed. 9 integration tests deselected. The first run hit Windows permissions in pytest's default temp directory. A rerun using a fresh workspace temp path passed with the same tests. |
| Ruff | Passed for the repository. |
| Strict Mypy | Backend source passed across 57 files. Including `backend/tests` reported 40 existing errors in 7 test files, mostly fixture annotations, test doubles, and typed payloads. |
| Frontend | ESLint and the TypeScript/Vite production build passed. |
| Alembic and Compose | One repository migration head (`c8e8e2f1523b`). Offline upgrade SQL generated successfully. Compose listed `postgres`. Neither check establishes live migration state. |
| Integration and deployment | The 9 integration tests and live browser/provider checks were outside the executed audit. No database migrations or cloud writes were performed. |

## Remaining known work

- **Before public exposure.** Define and enforce recruiter, candidate, and tenant access. The API can currently return jobs, guidance metadata and interview reports without an identity check. Define candidate report visibility, handling of interview evidence sent to providers, and retention/deletion rules for transcripts and source files.
- **Deploy and verify.** Establish the intended hosting environments, build-time frontend API URL, API CORS settings, app startup configuration, database extension and migration procedure, and durable file storage. Run a clean-database rehearsal, the integration suite, and a real recruiter-to-candidate smoke test with and without guidance. `/health` currently validates process liveness only.
- **Harden upload and retrieval behavior.** Upload reads the full file and performs extraction and embedding in the request. The code has no explicit size limit, OCR path, or upload retry workflow. Empty extracted text can produce a `completed` document with no chunks. Storage is saved before database validation, so errors can leave an unreferenced file. Verify malformed-file handling and define cleanup. Retrieval currently applies no document-status filter, explicit NULL-vector filter, or minimum relevance threshold. Assess whether initial JD-based retrieval misses company priorities that appear only in guidance.
- **Harden interview operations and evaluation.** Define retry semantics for submissions after a lost response, review error handling beyond Groq failures, and measure provider latency and evidence quality. Exercise stored-state compatibility and real concurrency. Candidate identity and invite lifecycle, job lifecycle mutations, and pagination are absent from the present workflow.
- **Restore the quality baseline.** Resolve test-suite Mypy findings without weakening strict source checks. The first deployment-readiness verification on an isolated, migrated database is the highest-value next step before additional features.

## Documentation history

The root [README.md](README.md) provides the project overview and local quick start. `frontend/README.md` mostly describes the Vite template. This audit supersedes the previous backend-only architecture document, which remains available in Git history. The four `interview-*-audit.txt` files are source snapshots. The older `Agents.md` recorded an earlier Jina checkpoint with 17 embedded chunks and 19 passing tests. Those historical figures do not establish current database contents or current test coverage.
