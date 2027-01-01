# Project requirements

**English** · [Tiếng Việt](requirements.md)

Use synthetic data for the demo. See the [business requirements](business-requirements.en.md) for roles, forms, permissions and incident handling.

| ID | Platform requirement |
| --- | --- |
| F01 | React and TypeScript frontend, reporter and staff wireframes, and a mock API |
| F02 | FastAPI health endpoints, login and sessions, and API documentation |
| F03 | PostgreSQL, SQLAlchemy and Alembic for identity and the incident, evidence and idempotency models |
| F04 | Local Docker Compose setup for the frontend, backend, PostgreSQL and n8n |
| F05 | Setup, lint, formatting and testing instructions |

| Area | Requirements | Owner |
| --- | --- | --- |
| Authentication | Bearer sessions, account provisioning, logout and deactivation | N1 |
| Authorization | Role, department and record or attachment ownership | N1 defines policy. N2–N5 apply it in their APIs. |
| Intake | Three category-specific forms, validation and evidence | N2 backend, N6 frontend |
| Classification | Versioned rules, severity, priority, explanations and manual triage | N3 backend, N7 frontend |
| Handling | Assignment, acknowledgement, transitions, resolution and history | N4 backend, N7 frontend |
| Automation | Outbox, internal API, n8n, notifications and retry | N5 |
| SLA | Response targets, deadlines, escalation and concurrency checks | N3 logic, N5 schedule/email, N7 display |
| Handover | End-to-end checks, backup and restore, demo and measurements | Each owner, with shared W11–W12 integration |

See the [weekly work plan](KE_HOACH_CONG_VIEC.en.md) for tasks and milestones.
