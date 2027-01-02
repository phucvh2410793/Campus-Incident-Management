# Campus Incident Management weekly work plan

**English** · [Tiếng Việt](KE_HOACH_CONG_VIEC.md)

Development and testing run from 12 October 2026 to 3 January 2027. Review, rehearsals and the defense run from 4 to 12 January 2027. All seven workstreams start in W1 using the [API contract](api-contract.en.md), shared fixtures and mock APIs where needed. A task is done when its implementation runs and its checks pass. Document changes to the contract alongside fixture and test updates. Add new database migration revisions without rewriting applied revisions.

## N1 — Accounts, permissions and identity data

| Week | Task and acceptance check |
| --- | --- |
| W1 | Design user, department and session tables, the permission matrix, and shared Principal/Policy fixtures. Verify four roles against the standalone interface. |
| W2 | Add session migrations and seed demo accounts with credentials supplied outside Git. Check clean migration and repeatable seed. |
| W3 | Implement login, password hashing and rate limits. Test valid, invalid, locked and rate-limited login against the API. |
| W4 | Implement bearer sessions, /auth/me, logout, expiry and revocation. Check that expired and revoked sessions return 401. |
| W5 | Package shared role, ownership, department and assignment policy. Exercise its fixture and check out-of-scope 404 responses. |
| W6 | Add audited account, department and rule administration. Verify administrator access and account locking without manual database edits. |
| W7 | Integrate policy with incident, evidence, comment and workflow APIs. Verify cross-record 404/403. |
| W8 | Run negative coverage on roles, departments and revoked sessions with a larger seed. |
| W9 | Freeze the auth contract, update OpenAPI and test frontend compatibility. Login and routing must use the real API. |
| W10 | Review tokens, logs, secrets and rate limits. Confirm demo artifacts and exports contain no real credentials. |
| W11 | Write the account and PostgreSQL backup/restore runbook. Restore a fresh database and sign in as all roles. |
| W12 | Run auth and authorization regression tests and resolve demo issues. |

## N2 — Report intake and storage

| Week | Task and acceptance check |
| --- | --- |
| W1 | Define incident, answers, evidence and idempotency schemas and share three API fixtures with N3–N7. Document IDs, versions and timestamps. |
| W2 | Migrate storage and add indexes and synthetic seed records. Test repeatable seed and pagination. |
| W3 | Validate the three MVP forms. Reject unexpected fields and reporter IDs, and exercise valid, invalid and unknown values. |
| W4 | Build POST /incidents with Idempotency-Key and the event publisher boundary. Commit report, key and event atomically even with n8n down. |
| W5 | Build scoped list and detail endpoints with cursors and filters. Check stable pagination and account isolation. |
| W6 | Add supplements, public history and expected_version. Stale writes must return 409 without partial updates. |
| W7 | Add authorized evidence upload, listing and download. Check actual MIME type, size, private access and file cleanup. |
| W8 | Integrate policy and outbox. Submit reports with automation offline and verify that events persist. |
| W9 | Measure create/list latency with seeded data, tune filters and indexes, and check evidence after reset. Record the test environment and sample size. |
| W10 | Test transactions, concurrent 409s, upload failures and unsafe input. Verify consistent data and safe output rendering. |
| W11 | Document migrations, seeds and evidence recovery. Rehearse restoring metadata and files together. |
| W12 | Run intake, evidence and history regression checks and freeze the reporter contract. |

## N3 — Classification, triage and SLA

| Week | Task and acceptance check |
| --- | --- |
| W1 | Create independent T01–T06 and T10–T12 fixtures and define RuleResult and an injectable clock. |
| W2 | Add rule version, evaluation and escalation migrations. Seed demo-v1 and check uniqueness on a clean database. |
| W3 | Implement first-match rules with reasons, departments and priorities. Pass T01–T05 with repeatable results. |
| W4 | Route valid unmatched reports to manual triage. Pass T06 without defaulting to P3. |
| W5 | Calculate UTC P1/P2/P3 acknowledgement deadlines. Test before, at and after the deadline. |
| W6 | Recalculate unacknowledged deadlines when priority changes with a reason. Preserve history and earlier escalations. |
| W7 | Make escalations atomic and unique per level. Test the acknowledgement race and expose the SLA check to N5. |
| W8 | Integrate real create, triage and acknowledgement. Check department routing and incident reads with n8n stopped. |
| W9 | Test manual triage and rule version changes. Past decisions must remain traceable. |
| W10 | Test concurrent acknowledgement and priority changes, repeated jobs and duplicate prevention. |
| W11 | Document demo-v1, triage, deadlines and alerts. Reproduce the rule and SLA cases on the running system. |
| W12 | Run classification, triage and SLA regression checks and freeze the configuration. |

## N4 — Assignment and workflow lifecycle

| Week | Task and acceptance check |
| --- | --- |
| W1 | Define state transitions, the permission matrix and assignment/comment/version fixtures. |
| W2 | Migrate assignment, comments, status history and audit tables. Verify indexes, relationships and visibility. |
| W3 | Implement public and internal comments with scoped serialization. Verify that reporters never see internal notes. |
| W4 | Add assignment and department transfer with actor scope, active handler, reason and version checks. |
| W5 | Acknowledge once and transition assigned to in progress. Preserve the first timestamp and reject unassigned handlers. |
| W6 | Implement resolution, closure, return, reopening and duplicate/invalid disposition. Reject invalid edges and missing reasons. |
| W7 | Make updates and audit/history consistent. Two writes with the same version must produce one success and one 409. |
| W8 | Integrate N1 identity, N2 records and N3 priority on PostgreSQL. Verify the full set of transitions. |
| W9 | Test staff and evidence scope after handler and department transfers. Check that internal history does not leak. |
| W10 | Test the full lifecycle, unauthorized transitions and rollback. Cover T07–T09. |
| W11 | Document assignment, handling, reopening and audit. Provide the state diagram and runbook. |
| W12 | Run assignment, comment and lifecycle regression tests against PostgreSQL. |

## N5 — n8n, outbox and notifications

| Week | Task and acceptance check |
| --- | --- |
| W1 | Define the event envelope, signing and fixtures for reports, assignments, priority changes and escalations. |
| W2 | Add outbox and notification migrations, lease claims, a worker stub and the original test receiver. |
| W3 | Protect internal APIs with service bearer credentials and signed webhooks. Reject user tokens and invalid or expired signatures. |
| W4 | Implement outbox delivery, retry/backoff and restart recovery. Confirm offline n8n does not lose events. |
| W5 | Verify signatures and duplicates in n8n before calling the evaluator. Record a run ID. |
| W6 | Claim and send test email for reports, assignments and P1. Check recipients, links and content boundaries. |
| W7 | Add dead-letter handling and audited operator retry. Do not automatically resend uncertain mail. |
| W8 | Connect N2/N3/N4 events and schedule SLA checks. Run the three MVP cases with duplicate escalation checks. |
| W9 | Send public-state updates with deduplication and no internal content. |
| W10 | Test n8n, email and API failures, repeated events, restart, clock skew and retry. Pass T13–T15. |
| W11 | Document workflow import, credential setup and recovery. Rehearse a clean install with test mail. |
| W12 | Run automation, email and SLA regression checks. Export workflows without credentials. |

## N6 — Reporter interface

| Week | Task and acceptance check |
| --- | --- |
| W1 | Wireframe three forms and loading, empty, error, 401 and 409 states. Build mock API responses. |
| W2 | Implement responsive reporter routes, API client and in-memory session. Test mock login/logout. |
| W3 | Build the water-leak form, field validation and safety guidance near electricity. Match the API payload. |
| W4 | Build the electrical hazard form and safety warnings. Verify exposed-wire and smoke/spark inputs. |
| W5 | Build the phishing form and interaction/channel fields. Keep passwords and one-time codes out of reports. |
| W6 | Submit with idempotency, then upload each attachment. Report partial attachment failures accurately. |
| W7 | Build list, detail, public timeline, supplements and evidence controls. Enforce ownership and render empty/error/loading states. |
| W8 | Switch the reporter adapter to N1/N2 APIs. Handle 401, 403, 404 and 409 and request a reload on version conflict. |
| W9 | Check mobile layouts, focus, keyboard operation, labels and text priority indicators. |
| W10 | Run reporter end-to-end submission, tracking, supplement and upload tests. Check session, file and T16 conflict behavior. |
| W11 | Write the reporter demo guide and prepare reset data for all three cases, with illustrations and a fallback. |
| W12 | Run reporter regression on the final build and Compose stack. Stabilize forms, uploads and tracking. |

## N7 — Staff and manager interface

| Week | Task and acceptance check |
| --- | --- |
| W1 | Wireframe the queue, details and timeline. Mock staff roles, triage, conflicts and SLA. |
| W2 | Build staff navigation, filters and list states. Check handler and manager menus and loading/empty/error states. |
| W3 | Add cursor pagination and status, category, priority, department and triage filters. Preserve list position after viewing details. |
| W4 | Build staff detail, attachments, timeline and public/internal notes with clear visibility. |
| W5 | Build triage, assignment/transfer and priority actions with reasons. Keep form input after 409 and reload the record. |
| W6 | Build acknowledgement, resolution, closure/reopening and disposition actions. Present only valid actions per role and state. |
| W7 | Build the scoped SLA and automation dashboard with empty/error states. |
| W8 | Connect the staff adapter to N1/N3/N4/N5 APIs. Verify triage through closure on PostgreSQL. |
| W9 | Check keyboard operation, mobile, focus, priority labels and 403/409 recovery. |
| W10 | Run staff lifecycle end-to-end, including reopen, authorization, automation failures and T16 concurrency. |
| W11 | Prepare staff demo and reset data, explain the architecture and rehearse the fallback with N6. |
| W12 | Run staff and manager regression on the final Compose stack and freeze the interface. |

## Integration milestones

| Milestone | Shared check |
| --- | --- |
| End of W4, 8 November | Run authentication and report creation on the real API. Other teams continue with fixtures or mock endpoints as needed. |
| End of W7, 29 November | Integrate policy, incidents, classification, lifecycle and events at the API level. Keep independent suites. |
| W8–W9, 30 November–13 December | Connect the frontend and n8n to the backend. Run all three MVP cases end to end. |
| End of W11, 27 December | Rehearse a fresh Compose setup, migrations, seed, workflow import, backup/restore and browser flows. |
| W12, 28 December–3 January | Run T01–T18, lint, build and regression checks. Verify the documentation against the demo and hand over the code. |

Review architecture, business rules, security, the database, n8n and tests on 4–10 January. Hold at least two practice defenses. On 11–12 January, rehearse the demo, questions and fallback scenario. Feature work ends before this period.
