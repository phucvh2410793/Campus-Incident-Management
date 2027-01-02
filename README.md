# Campus Incident Management

**English** · [Tiếng Việt](README.vi.md)

Campus Incident Management is a web application for reporting, assigning, and tracking safety and security incidents on a university campus. It uses predefined rules to assess severity, set priority, and route reports to the responsible department. n8n coordinates notifications and response deadline checks.

The project was developed by a Cyber Security student team at the University of Science and Technology of Hanoi (USTH).

## Project documentation

- [Weekly work plan](docs/KE_HOACH_CONG_VIEC.en.md)
- [Development setup](docs/development.en.md)
- [Architecture](docs/architecture.en.md) · [Requirements](docs/requirements.en.md) · [API contract](docs/api-contract.en.md)
- [Business requirements](docs/business-requirements.en.md) · [Test plan](docs/test-plan.en.md)
- [Security](SECURITY.en.md)
- [n8n workflows](workflows/README.en.md) · [Identity and database runbook](docs/runbooks/identity-and-database.en.md)

The N1–N7 workstreams cover identity and access, incident intake, classification and SLA, incident handling, automation, the reporter interface, and the staff interface. The work plan tracks responsibilities and integration milestones.

## Scope and features

The original MVP covers water leaks, electrical hazards, and phishing. The core workflow takes a report from submission through assignment, acknowledgement, resolution, and closure.

- Reporters submit a location, a description, and supporting evidence through forms suited to each incident type.
- Versioned rules record why a report received a severity, priority, and routing decision. Incomplete or unmatched reports go to manual triage.
- Staff can filter their queue, assign reports, record internal notes, update statuses, and review the audit history.
- An outbox worker delivers events to n8n for notifications and automation. The system tracks delivery outcomes and handles retries.
- The demo acknowledgement targets are 15 minutes for P1, 2 hours for P2, and 8 hours for P3. The timer runs from submission to acknowledgement. Assignment alone does not stop it.

Severity measures impact. Priority determines the handling order based on impact and urgency. For example, a small leak away from electrical equipment may be P3, while a leak near electrical equipment may be P1. The demo rules and response targets require campus approval before operational use. For immediate danger, follow the university’s designated emergency procedure.

## Roles and access

| Role | Access |
| --- | --- |
| Reporter | Submit reports, view their own reports and shared updates, and add information or evidence. |
| Handler | View assigned incidents, acknowledge them, record internal notes, and propose a resolution. |
| Department Manager | View departmental incidents, reassign work, adjust priority with a reason, and close or reopen incidents. |
| Administrator | Manage the system and access incidents and attachments across departments, subject to API version checks, valid status transitions, and auditing. |

The backend enforces access to individual records and attachments. Internal notes stay within the authorized staff workflow.

## Incident workflow

```mermaid
flowchart LR
    A[Reported] --> B[Assigned]
    B --> C[In Progress]
    C --> D[Resolved]
    D --> E[Closed]
    D -->|Return for more work| C
    E -->|Reopen with a reason| C
```

FastAPI validates the report and saves it with an outbox event in one transaction. The worker sends authenticated events to n8n, which calls internal APIs for workflow operations. Event IDs and idempotency controls prevent duplicate processing. The audit history records who changed the status, when it changed, and the reason where required. Overdue acknowledgements generate an escalation for the responsible team.

## Architecture

| Component | Technology | Responsibility |
| --- | --- | --- |
| `frontend/` | React, TypeScript, Vite | Reporting forms, case tracking, and staff dashboards. |
| `backend/` | Python, FastAPI, Alembic | Authentication, authorization, incident APIs, business rules, and database migrations. |
| Database | PostgreSQL | Incidents, evidence metadata, assignments, rule evaluations, SLA, notifications, and audit records. |
| `workflows/` | n8n | Notification workflows, scheduled SLA checks, and integration with internal APIs. |
| `compose.yaml` | Docker Compose | Reproducible local development and demos. |

## Run locally

Start Docker Desktop or Docker Engine with Linux containers. From the repository root, run the following in PowerShell.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/init-env.ps1
docker compose config --quiet
docker compose up --build -d --wait
powershell -ExecutionPolicy Bypass -File scripts/verify-docker.ps1
```

| Service | Local address |
| --- | --- |
| Frontend | [localhost:5173](http://localhost:5173) |
| FastAPI documentation | [localhost:8000/docs](http://localhost:8000/docs) |
| Liveness | [localhost:8000/api/v1/health/live](http://localhost:8000/api/v1/health/live) |
| Readiness | [localhost:8000/api/v1/health/ready](http://localhost:8000/api/v1/health/ready) |
| n8n | [localhost:5678](http://localhost:5678) |
| PostgreSQL | `localhost:15432` |

Compose applies database migrations before starting the backend. Open n8n to create its owner account. Use the [development guide](docs/development.md#seed-tài-khoản-demo-n1) to create demo accounts and the [incident data guide](docs/incident-data-model.md#migration-và-seed-w2) to load sample reports. The frontend uses the real API by default and offers a mock mode for offline demos.

For email and outbox processing, follow the [automation runbook](docs/n5-runbook.md#10-bàn-giao-vận-hành-đầu-cuối-n5-nc10) to configure and publish the workflows, then start the worker.

```powershell
docker compose --profile automation up -d worker
```

The default Compose file runs a local development server. Use the [development guide](docs/development.md) for standalone frontend or backend setup.

## Testing

```powershell
# From frontend/
npm ci
npm test
npm run lint
npm run build

# From backend/, after creating .venv
.venv/Scripts/python.exe -m pip install -r requirements-dev.txt
.venv/Scripts/ruff.exe check .
.venv/Scripts/ruff.exe format --check .
.venv/Scripts/python.exe -m pytest -q
```

Test rule decisions, status transitions, SLA deadlines, and the full reporting workflow. Include cross-account and cross-department access checks, attachment access, duplicate events, delivery failures, and service restarts. Use the [test plan](docs/test-plan.md) for expected outcomes, and the [identity and database runbook](docs/runbooks/identity-and-database.md) for backup, restore, and login verification.

Keep `.env`, credentials, sensitive logs, and real evidence out of Git. Review the [security policy](SECURITY.md) before handling real incident data.

## Technology references

- [Vite guide](https://vite.dev/guide/)
- [FastAPI in Docker](https://fastapi.tiangolo.com/deployment/docker/)
- [n8n with Docker](https://docs.n8n.io/deploy/host-n8n/install-options/install-with-docker.md)
