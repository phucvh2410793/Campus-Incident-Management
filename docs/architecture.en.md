# System architecture

**English** · [Tiếng Việt](architecture.md)

```mermaid
flowchart LR
    Browser --> UI[React and Vite]
    UI -->|/api proxy| API[FastAPI]
    API --> DB[(PostgreSQL)]
    Migration[Alembic] --> DB
    DB --> Worker[Outbox worker]
    Worker -->|Signed events| N8N[n8n]
    N8N -->|Internal API| API
    N8N --> Store[(n8n volume)]
```

## Components and data flow

- The React frontend displays reports and collects input. FastAPI enforces authentication, record-level permissions, validation and valid status transitions.
- PostgreSQL stores accounts, sessions, reports, evidence metadata, workflow history and outbox events. SQLAlchemy maps records and Alembic manages schema changes. The API does not create tables at startup.
- The backend commits a new report and its outbox event in one transaction. The worker sends signed events to n8n, which calls the internal API using service credentials. Event IDs protect against repeated processing.
- n8n keeps its own workflow, credential and execution data. It never writes directly to the application tables. Its health workflow checks backend connectivity.
- User accounts have one role and at most one department. Add a migration if these relationships change.

## Deployment

Use local Compose for development. For a public deployment, follow the [production runbook](runbooks/production.md) for HTTPS, secrets, backups, resource limits and logging. See the [API contract](api-contract.en.md) for endpoints and the [business requirements](business-requirements.en.md) for reporting and SLA rules.

Related references include the [incident data model](incident-data-model.md) and the [shared identity policy](n1-identity-contract.md).
