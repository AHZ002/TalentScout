# Contributing to TalentScout

Search [existing issues](https://github.com/AHZ002/TalentScout/issues) before reporting a bug. Include a minimal reproduction with fictional inputs, the affected view, expected behavior and actual result. For a possible vulnerability, follow [SECURITY.md](SECURITY.md).

## Local checks

Use Python 3.12 and Node.js 24 to match [CI](.github/workflows/ci.yml). Run these PowerShell commands from the repository root. No application configuration or AI account is needed.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy backend/src
.\.venv\Scripts\python.exe -m pytest -m "not integration"
Push-Location frontend
npm ci --ignore-scripts --no-audit
npm run lint
npx --no-install tsc -b
npm audit --omit=dev --audit-level=high
Pop-Location
```

## Database tests

Integration tests create and delete records. Use a **new terminal** and a disposable database. The example starts PostgreSQL with pgvector on loopback only. Run the second block once the server is ready.

```powershell
docker run --rm -d --name talentscout-tests -e POSTGRES_PASSWORD=local_test -e POSTGRES_DB=talentscout_test -p 127.0.0.1:55876:5432 pgvector/pgvector:pg18
docker exec talentscout-tests pg_isready -U postgres -d talentscout_test
```

```powershell
$env:TALENTSCOUT_TEST_DATABASE_URL = 'postgresql+psycopg://postgres:local_test@127.0.0.1:55876/talentscout_test'
$env:TALENTSCOUT_DATABASE_URL = $env:TALENTSCOUT_TEST_DATABASE_URL
docker exec talentscout-tests psql -U postgres -d talentscout_test -c "CREATE EXTENSION IF NOT EXISTS vector"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m pytest -rs
```

Alembic reads the application database URL. Pytest ignores application settings and uses the test URL, defaulting to the local address above. Set test variables only in the shell. The standard suite exercises HTTP routes, session writes, isolation, retrieval and report recovery without calling AI providers.

Three live Jina checks skip by default. To run them, supply a dedicated `TALENTSCOUT_TEST_JINA_API_KEY` through your shell's secret manager and repeat pytest. These requests use provider quota. When finished, run `docker stop talentscout-tests` to discard the test database and close that terminal.

## Review and release

- Keep each change focused. For a bug, reproduce it first and include a regression test. Follow existing type annotations and keep persistence in repositories and orchestration in the graph.
- For changes to access or interview state, check workspace boundaries, stale submissions and reload behavior. For UI changes, follow the [browser checklist](frontend/README.md#browser-checks).
- Describe the user impact, reproducible checks, skipped checks and any deployment requirements in the pull request. Use synthetic data in screenshots.
- Before publishing a version, review changes since the previous release or the initial commit, confirm CI on the intended commit and record user-visible changes, migration order, compatibility and rollback considerations. Check deployment triggers before merging. Record only versions actually shipped.
