# N3 W10–W11 Runbook: Classification, Triage and SLA

## 1. Purpose and scope

This runbook explains the N3 `demo-v1` classification rules, manual triage, acknowledgement deadlines and SLA escalation. It is written against the backend routes and fixtures in this repository.

The shared source of truth for the six classification examples and three SLA examples is `docs/fixtures/n3_cases.json`. Keep the fixture and this guide aligned when rules change.

## 2. Start the backend

1. Follow `docs/development.md` to create the Python environment, install backend dependencies and configure the database.
2. Apply the repository migrations and seed the demo data using the commands in that document.
3. Start the API using the command in `docs/development.md`.
4. Open `/docs` on the local API host to inspect the OpenAPI contract.

The API uses PostgreSQL. The concurrency tests in section 7 require `TEST_DATABASE_URL` to point to the isolated `campus_incident_test` database. Do not point test cleanup at a development or production database.

## 3. demo-v1 classification: T01–T06

Classification is evaluated when an incident is created. The result stores the rule version, matched rule, severity, priority, department, reason, triage flag and safety flags. The current shared fixture covers these cases:

| Case | Input | Expected result |
|---|---|---|
| T01 | Small water leak; not near electricity | R07, low, P3, Cơ sở vật chất; no safety flag |
| T02 | Small water leak; near electricity | R03, high, P1, Cơ sở vật chất; `near_electricity` safety flag |
| T03 | Electrical hazard; smoke or sparks reported | R01, critical, P1, Điện và an toàn |
| T04 | Phishing; no interaction; email channel | R08, low, P3, IT/Security |
| T05 | Phishing; information entered; email channel | R02, high, P1, IT/Security |
| T06 | Water leak answers are unknown | No matching rule; manual queue; `triage_required=true`; priority and severity remain unset |

**How to explain the result:** a rule match is not just a priority label. It also records why the case matched and which department receives it. T02 is escalated because the water leak is near electricity. T06 is deliberately not assigned an invented priority: it waits in the manual triage queue until a staff member has enough information.

The current rules are seeded as the single `demo-v1` version. The admin API exposes rule-version listing/creation under `/api/v1/admin/rules`; do not edit the shared fixture casually to make a test pass.

## 4. Manual triage for T06

1. Sign in with an authorized staff/manager account and open the incident queue.
2. Find the incident whose evaluation has `triage_required=true` and whose department is **Hàng đợi phân loại thủ công**.
3. Review the incident description and answers. If information is missing, request clarification through the existing incident workflow rather than guessing.
4. Submit the manual triage action with a valid department, severity, priority and a non-empty reason. The request also carries `expected_version`.
5. Confirm the incident is moved out of the manual queue, `triage_required` becomes false, the priority deadline is calculated from the original `reported_at`, and a new rule-evaluation/audit record is present.
6. If the API returns `409 version_conflict`, reload the incident and review the latest values before retrying.

Relevant routes:
- `POST /api/v1/incidents/{incident_id}/triage`
- `GET /api/v1/incidents/{incident_id}/rule-evaluations`
- `POST /api/v1/incidents/{incident_id}/reevaluate`

Manual triage and rule re-evaluation are separate actions. Manual triage records a human decision and reason; re-evaluation applies the selected stored rule version again.

## 5. Acknowledgement deadlines and priority changes

The acknowledgement SLA is measured from the incident's original `reported_at` timestamp:

| Priority | Acknowledgement SLA |
|---|---:|
| P1 | 15 minutes |
| P2 | 2 hours |
| P3 | 8 hours |

`acknowledgment_deadline_at` is stored as a timezone-aware timestamp. Calculations normalize the report time to UTC before adding the SLA duration. A priority change before acknowledgement recalculates the deadline from the original report time; it does not start a fresh timer from the time of the change.

Example: an incident reported at `09:30Z` with P1 has a deadline of `09:45Z`. If its priority changes to P2, the deadline becomes `11:30Z`, not two hours after the priority-change action.

Acknowledge route:
- `POST /api/v1/incidents/{incident_id}/acknowledge`

Priority change route:
- `POST /api/v1/incidents/{incident_id}/priority`

Acknowledgement is allowed once while the incident is assigned. It records `acknowledged_at`, changes status to `in_progress` and increments the incident version. Acknowledgement does not reset or rewrite the original deadline. Once acknowledged, the incident is no longer eligible for acknowledgement-SLA escalation.

## 6. SLA job and escalation

The scheduled job calls `POST /internal/sla/check` with the service bearer credential. The route:
- checks eligible `reported` or `assigned` incidents that have a priority and are not acknowledged, resolved or closed;
- locks each incident row and rechecks mutable fields after acquiring the lock;
- compares the check time with the stored deadline (or calculates a UTC fallback from `reported_at` when no stored deadline exists);
- creates level-1 escalation history and an `SLA_ESCALATED` outbox event once;
- commits the operation in the route transaction.

The database unique constraint on `(incident_id, level)` is the final duplicate guard. `escalation_level` is also checked before creating another escalation. A repeated job should therefore return zero newly created escalations for an incident already escalated at level 1.

Do not call the internal route from a browser without the service bearer credential. Keep that credential in the local environment/secret store and out of screenshots, reports and Git.

## 7. SLA fixture cases: T10–T12

| Case | Situation | Expected result |
|---|---|---|
| T10 | P1 reported at 09:30Z; deadline 09:45Z; job runs at 09:45:30Z; not acknowledged | Escalation is created |
| T11 | Same deadline; acknowledged at 09:40Z before the job | No escalation |
| T12 | Acknowledgement and SLA job race at the deadline | Acknowledgement-first produces zero escalation; SLA-job-first may produce one; never more than one |

T12 is a transaction-order test, not a promise that the scheduler always wins or always loses. The row lock and conditional acknowledgement update serialize the competing writes. The unique database constraint prevents duplicate escalation records.

Run the focused tests from `backend`:

```powershell
python -m pytest tests/test_n3_sla.py tests/test_n3_engine.py tests/test_n3_fixtures.py -q
```

Run PostgreSQL-backed storage and concurrency checks after configuring `TEST_DATABASE_URL`:

```powershell
python -m pytest tests/test_n3_storage.py tests/test_workflow_concurrency_pg.py -q
```

The concurrency suite includes two simultaneous SLA workers and an acknowledgement-versus-SLA race. SQLite/unit tests are useful for policy and validation, but they do not prove PostgreSQL row-lock behavior.

## 8. Demo checklist

- [ ] Show T01 and explain why the water leak is P3.
- [ ] Show T02 and explain the near-electricity safety flag and P1 priority.
- [ ] Show T03 and explain the critical electrical hazard result.
- [ ] Show T04 and T05 to contrast phishing with no interaction versus entered information.
- [ ] Show T06 in the manual triage queue; explain why priority is unset until a human decision.
- [ ] Manually triage T06 with a reason and show the updated evaluation history.
- [ ] Explain the P1/P2/P3 acknowledgement durations and show a UTC deadline.
- [ ] Show T10 and T11 from the fixture/test output.
- [ ] Explain both valid T12 transaction orders and the one-escalation maximum.
- [ ] Confirm the internal service credential and database connection string are not visible in the demo.

## 9. Troubleshooting

- **No rule matched:** check the category and answer values against `docs/fixtures/n3_cases.json`; unknown or incomplete values may correctly route to manual triage.
- **Manual triage returns 409:** another action changed the incident version. Reload and review before submitting again.
- **Deadline appears shifted:** inspect the original `reported_at`, the priority and the timezone suffix. API timestamps should be UTC (`Z`) and calculations must use timezone-aware datetimes.
- **No escalation appears:** confirm the incident is still `reported`/`assigned`, has a priority, is not acknowledged/resolved/closed, and the job time is at or after its deadline.
- **Duplicate escalation test fails:** run it against PostgreSQL with `TEST_DATABASE_URL`; verify the unique constraint migration is applied.
- **PostgreSQL tests are skipped or error during setup:** configure the isolated test database first. A missing `TEST_DATABASE_URL` is an environment/setup issue, not evidence that the assertions passed.

## 10. W11–W12 acceptance

Classification is saved during incident creation. The internal evaluator returns that decision and persists its first response in `outbox_events.evaluation_result`. Replay returns the snapshot without overwriting later manual triage, priority or department changes. This column is separate from the webhook payload and is not sent to n8n. The existing `incident.state_changed` notification path is preserved.

Only a legacy `incident.reported` at version 1, still `reported` and without `rule_evaluation`, may be classified by the evaluator. Unmatched reports keep priority, severity and deadline unset until manual triage.

Apply migration `n3w12_event_snapshot` with `alembic upgrade head`. Use an isolated PostgreSQL database; migrations read `DATABASE_URL`, while database tests also require `TEST_DATABASE_URL`.

From `backend`, with development dependencies installed:

```powershell
python -m pytest -q
python -m pytest -q tests/test_n3_w12_regression.py tests/test_workflow_concurrency_pg.py
```

For the HTTP demonstration, start the migrated backend on a disposable demo database with seeded demo accounts. Set `CIM_DEMO_REPORTER_PASSWORD`, `CIM_DEMO_ADMIN_PASSWORD` and `CIM_N3_SERVICE_TOKEN` in the shell to match the backend. From the repository root:

```powershell
python scripts/verify-n3-demo.py --base-url http://127.0.0.1:18000
```

Each run creates six synthetic reports. The script verifies T01–T06, rule/department results, stable replay, and manual triage of T06 with two evaluation-history entries. Credentials are read from the environment and are not printed.

Verified: 698 backend tests passed on PostgreSQL. The focused regression/concurrency suites passed 20 tests, including both transaction orders for acknowledgement versus SLA and priority change versus SLA. Real HTTP checks passed T01–T06 and manual triage. The presentation checklist remains for the team to rehearse.
