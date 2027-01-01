# API contract — Campus Incident Management

**English** · [Tiếng Việt](api-contract.md)

Use the shared [OpenAPI schema](openapi.json) for exact endpoint schemas and field names, and the [Vietnamese contract](api-contract.md) for the full examples. Update OpenAPI and tests alongside any contract change.

## Conventions

- User endpoints use `/api/v1`. Internal endpoints use `/internal`. Send UTF-8 JSON except for multipart file uploads. Downloads stream as attachments.
- Incident and user IDs are UUIDs. Catalog category and location IDs are codes in the reporter API and UUIDs in administrative updates. Use UTC ISO 8601 timestamps. `observed_at` cannot be in the future.
- Keep incident state, priority, severity, ownership and actor decisions on the server. Unknown fields in a create payload are rejected with 422. A report needing triage can have null priority and severity.
- Writes to existing incidents require `expected_version`. A stale version returns `409 version_conflict` without writing. Lists use an opaque cursor, newest first by `reported_at` then `id`, with default size 20 and maximum 100.
- Responses include `X-Request-ID`. Errors use `{error: {code, message, details, request_id}}`. Return 401 for invalid sessions, 403 for an action outside the caller’s role on a visible record, 404 for missing or out-of-scope records, 409 for conflicts, 413 for oversized files, 415 for unsupported media, 422 for invalid fields, 429 for rate limits and 503 for unavailable required services.

## Authentication and access

Use `POST /auth/login`, `GET /auth/me` and `POST /auth/logout`. Requests use `Authorization: Bearer <token>`. The browser can restore a real session through `POST /auth/refresh`. Password changes and session management use `POST /auth/change-password`, `GET /auth/sessions` and `DELETE /auth/sessions/{session_id}`. `UserSummary` never includes the password hash.

Reporters access their own reports and public history. Handlers access assigned work. Managers access their department. Administrators can act across departments, subject to the same validation, version and audit rules. A transferred handler loses scope. Public visibility still requires permission to view the report.

## Create and read reports

`POST /incidents` requires a UUID `Idempotency-Key` scoped to the user and retained for 24 hours. First submission returns 201 with a `Location` header. A matching retry returns 200. Reusing the key with a different payload returns 409. The incident, idempotency record and outbox event commit together even if n8n is offline.

| Form | Required answers | Optional answer |
| --- | --- | --- |
| `water_leak` | `leak_amount` small/large/unknown and `near_electricity` yes/no/unknown | `slip_risk` boolean or null |
| `electrical_hazard` | `exposed_wire` and `smoke_or_sparks`, each yes/no/unknown | `equipment` up to 200 characters |
| `phishing` | `interaction` none/clicked_link/entered_information/unknown and `channel` email/message/other | `sender_text` up to 254 characters |

General reports use `category_id`, `title`, `description` and `location_status`. Read the active options at `GET /incidents/catalog`. For `known`, send an active `location_id`, optionally with details. For `unknown` or `not_applicable`, omit the location ID and detail. Optional answers allow up to 20 entries, keys up to 32 lowercase letters/digits/underscores and values that are strings up to 500 characters, booleans or null. A disabled or incompatible category returns `422 invalid_category`. A disabled or invalid location returns `422 invalid_location`. See the [fixtures](fixtures/n2-nc9-reports.json).

`GET /incidents` lists records in scope. Filter by status, category, priority, department, triage, overdue, reporter or search. Staff can also filter by handler, queue and an inclusive UTC report-date range. Use `GET /incidents/mine/counts` for own-report totals, `GET /incidents/{id}` for details and `GET /incidents/{id}/history` for paginated history. Open reports can receive supplements through `POST /incidents/{id}/supplements`. The response exposes only fields in the caller’s scope.

## Drafts, requests and feedback

- `GET /incidents/drafts/current` reads the caller’s draft, or returns 404. `PUT` accepts `payload` and `expected_version`, with null for a new draft. Updating or deleting a saved draft checks both its ID and version. A stale draft returns `409 draft_conflict`.
- To submit a draft, send its ID as `Idempotency-Key` and its version as `Draft-Version`. Report creation and draft deletion are atomic. An identical retry during the 24-hour window returns the original report and leaves newer drafts intact.
- `GET /incidents/{id}/feedback` reads feedback in scope. Authorized staff create information requests at `/incidents/{id}/info-requests`. The reporter replies at `/incidents/{id}/info-requests/{request_id}/reply`.
- The reporter posts `confirmed` or `disagreed` at `/incidents/{id}/resolution-confirmation`. Disagreement requires a reason of at least five characters.
- The reporter or authorized staff can use `/incidents/{id}/location-correction` on open reports. Supply a reason and the expected version, an active location code for a general report or building text for a legacy report. Audit retains both values and the other party receives an inbox notification.

## Attachments, comments and staff operations

Upload through `POST /incidents/{id}/attachments` using multipart `file` and `expected_version`. The limit is five files per incident and 10 MiB per file. The backend validates content and stores files privately. A failed upload leaves the report intact. List at `GET /incidents/{id}/attachments` and download at `GET /incidents/{id}/attachments/{attachment_id}/download`. Downloads require authorization and use `Cache-Control: no-store`. Use the schema and [security policy](../SECURITY.en.md) for supported media protections.

Use GET and POST on `/incidents/{id}/comments`. Comments accept 1–2000 characters and a visibility value. Reporters can post public comments only. Staff actions use POST with the incident version:

| Suffix | Behavior |
| --- | --- |
| `/assign` | Assign an active department and optionally an active handler from that department. Requires a reason. Valid in reported, assigned and in progress. |
| `/acknowledge` | Assigned → in progress. Records acknowledgement once. |
| `/priority` | Set p1/p2/p3 with a reason. Recalculate an unacknowledged deadline from report time. |
| `/transitions` | Resolve with a non-empty resolution, close, or reopen with a reason where required. Invalid transitions return 409. |
| `/disposition` | Mark an open record duplicate or invalid with a reason and the original incident ID for duplicates. Preserve history. |

The assignment directory is `GET /staff/handlers?department_id=<UUID>`. Managers can query their own department and administrators can query any. User, department and rule administration uses `/admin` APIs. Browser automation endpoints under `/automation` show redacted summaries to managers in scope and administrators. Only administrators can retry failed outbox events, with a 5–1000 character reason. A non-failed event returns 409.

## n8n and reliability

The outbox worker signs an envelope containing `event_id`, `event_type`, `incident_id`, `occurred_at`, `schema_version` and `request_id`. It claims events using a lease and retries with bounded backoff. A successful webhook response acknowledges receipt. The workflow records completion separately. The envelope excludes file content, internal notes and secrets.

| Internal endpoint | Purpose |
| --- | --- |
| `GET /internal/events/{event_id}` | Read minimal event metadata. |
| `POST /internal/events/{event_id}/evaluate` | Evaluate once per event. Repeated calls return the stored snapshot without overwriting staff decisions. |
| `POST /internal/events/{event_id}/complete` | Record `done` or `failed`. A done event cannot become failed. |
| `POST /internal/notifications/claim` | Claim once per event, notification kind and recipient. |
| `POST /internal/notifications/{id}/complete` | Record `sent`, `failed` or `uncertain`. Never automatically resend sent or uncertain mail. |
| `POST /internal/sla/check` | Record new escalations atomically, once per incident and level. |

`incident.state_changed` also carries a public-state snapshot. Its handler notifies the reporter without reevaluating classification. If a mail provider might have accepted a message before a failure, verify delivery manually before a retry.

See the [test plan](test-plan.en.md) for acceptance cases, including service outages, duplicate requests, stale writes and out-of-scope records.
