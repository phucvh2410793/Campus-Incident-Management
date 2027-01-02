# Test plan

**English** · [Tiếng Việt](test-plan.md)

## Automated checks

Run `npm test`, `npm run lint` and `npm run build` in `frontend`. The test runner discovers all `test-*.ts` suites. Source assertions supplement browser and device testing. Run Ruff and `python -m pytest -q` in `backend` after migrating a separate PostgreSQL test database. See [development setup](development.en.md).

The HTTP smoke check covers the API and frontend proxy. After Compose starts, run `scripts/verify-docker.ps1` for the stack, health checks and Alembic schema check. Verify liveness stays at 200 when PostgreSQL is down, readiness returns 503 without connection details, readiness returns 200 after recovery, and CORS denies unlisted origins.

## Acceptance cases

| ID | Scenario | Expected result |
| --- | --- | --- |
| T01 | Minor leak away from electricity | `demo-v1` routes to the correct department and records the reason and notification. |
| T02 | Leak near electrical equipment | The rule raises priority and preserves the form data. |
| T03 | Electrical hazard with smoke or sparks | Correct evaluation, high-priority warning and approved emergency guidance. |
| T04 | Suspected phishing email with no interaction | Routes to IT without treating it as exposed credentials. |
| T05 | Credentials entered on a phishing page | `demo-v1` sets priority, routes to IT and records the timeline. |
| T06 | Missing required answer or unmatched rule | Invalid input is rejected. Valid unmatched reports enter manual triage. |
| T07 | Reporter changes IDs to access another report or attachment | The backend denies access and does not disclose content in the response, email or logs. |
| T08 | Cross-department access by handler or manager | The API applies the permission matrix. |
| T09 | Close or reopen without permission | The API denies the action. Authorized transitions require a reason where specified. |
| T10 | No acknowledgement at deadline | Escalation occurs within the configured polling delay. |
| T11 | Acknowledged before deadline | No acknowledgement escalation. |
| T12 | Acknowledgement races the SLA job | No incorrect escalation. |
| T13 | Duplicate event or webhook | No duplicate assignment, history entry or notification. |
| T14 | n8n offline during submission | The report persists, the event retries after recovery and the UI shows it is pending. |
| T15 | Email or API failure during a workflow | Record the error, retry within limits and allow manual intervention. |
| T16 | Two staff members update the same version | One update succeeds and the other receives a conflict. |
| T17 | Wrong file type, oversized file, unsafe name or embedded script | Enforce upload policy and leave no orphan file. |
| T18 | Restart or restore with clean workflow import | Incidents, permissions, history and configuration recover according to the runbook. |

## Ownership

N3 leads T01–T06 and T10–T12, N1 leads T07–T09 and T18, N5 leads T13–T15, N4 leads T16, and N2 leads T17. N6 and N7 own reporter and staff end-to-end checks. Use the shared [classification fixtures](n3-fixtures.md) and the [weekly plan](KE_HOACH_CONG_VIEC.en.md) for dependencies and integration dates. Rehearse restore in W11 and run T01–T18 before the W12 handover.
