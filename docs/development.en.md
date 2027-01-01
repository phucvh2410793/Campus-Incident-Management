# Development setup

**English** · [Tiếng Việt](development.md)

Use Git, Docker Desktop with Linux containers, Node.js 24 and Python 3.14. Run the Compose commands from the repository root. Keep `.env` local.

## Start the Compose stack

```powershell
docker version
powershell -ExecutionPolicy Bypass -File scripts/init-env.ps1
docker compose config --quiet
docker compose up --build -d --wait
powershell -ExecutionPolicy Bypass -File scripts/verify-docker.ps1
```

| Service | Local address |
| --- | --- |
| Frontend | http://localhost:5173 |
| API documentation | http://localhost:8000/docs |
| Backend liveness | http://localhost:8000/api/v1/health/live |
| Backend readiness | http://localhost:8000/api/v1/health/ready |
| n8n | http://localhost:5678 |
| PostgreSQL | `localhost:15432` |

Compose applies migrations before starting the backend. Create the n8n owner account, then follow the [workflow instructions](../workflows/README.en.md) to enable automation. Use the [production runbook](runbooks/production.md) for public deployments.

## Seed demo accounts

```powershell
docker compose --profile demo run --build --rm seed-demo
```

The setup script generates separate passwords in `.env`. For an existing environment, populate the five `CIM_DEMO_*_PASSWORD` variables with distinct passwords of at least 12 characters. See the [identity and database runbook](runbooks/identity-and-database.en.md) for more seed options and backup/restore.

## Run the frontend directly

```powershell
cd frontend
npm ci
npm run dev
```

The development server proxies `/api` to the backend. The default target is the local API on port 8000.

## Run the backend directly

From the root, start PostgreSQL. Copy `backend/.env.example` to `backend/.env` if needed, and set its `DATABASE_URL` to match the root Compose PostgreSQL settings, using the published local port.

```powershell
docker compose up -d postgres
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/alembic.exe upgrade head
.venv/Scripts/python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## Run checks

In `frontend/`, run `npm run lint`, `npm test` and `npm run build`. In `backend/`, run Ruff check and format, then run pytest against a separate PostgreSQL database named `campus_incident_test`. Set both `DATABASE_URL` and `TEST_DATABASE_URL` to the test database before applying migrations and running pytest.

```powershell
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
.venv/Scripts/alembic.exe upgrade head
.venv/Scripts/alembic.exe current
.venv/Scripts/python.exe -m pytest -q
```

You can render migration SQL with `.venv/Scripts/alembic.exe upgrade head --sql`. See the [test plan](test-plan.en.md) for coverage. For a standalone HTTP smoke check, run `backend/.venv/Scripts/python.exe scripts/smoke-check.py` from the repository root after installing both sets of dependencies.

## Inspect logs and stop the stack

```powershell
docker compose logs --tail 100 backend migrate postgres
docker compose logs --tail 100 n8n
docker compose down
```

If readiness fails, check PostgreSQL connectivity and migration logs. If the API works directly but fails from the browser, check the frontend proxy, the configured origin and the port in use.
