# Business requirements — Campus Incident Management

**English** · [Tiếng Việt](business-requirements.md)

## MVP and reporting flow

The demo uses synthetic data for water leaks, electrical hazards and phishing. A user signs in and submits a report. The backend saves it with an event, evaluates versioned rules, and supports assignment, acknowledgement, resolution, closure and reopening. The system records history, sends test notifications and tracks acknowledgement deadlines. If n8n is offline, submissions still persist and events are processed after recovery. The demo excludes monitoring-based incident detection and university email/SMS integration.

| Role | Responsibilities and scope |
| --- | --- |
| Reporter | Submit and follow their own reports, add information and use public comments. |
| Handler | Acknowledge and resolve assigned incidents, add updates and internal notes. |
| Department manager | Manage their department queue, assign cases, change priority, and close or reopen with a reason where required. |
| Administrator | Manage accounts, departments and rule versions, and handle records across departments with audit. |
| n8n service | Use the restricted internal API for automation. |

## Forms and routing

Common fields are title (5–120 characters), description (20–2000), building or area, optional location detail (up to 200), optional observation time (no future date), and optional evidence. The session identifies the reporter. The server validates all input and renders user content as text.

| Type | Required inputs | Optional inputs | Typical destination |
| --- | --- | --- | --- |
| Water leak | Small, large or unknown. Near electricity, yes/no/unknown. | Slip risk | Facilities, with a safety flag near electricity |
| Electrical hazard | Exposed wire and smoke or sparks, each yes/no/unknown | Equipment | Electrical and Safety |
| Phishing | Interaction and delivery channel | Sender as text | IT/Security |

## Classification and acknowledgement SLA

Severity describes impact and priority determines service order. The first matching rule wins and the system stores its ID, version and reason. The following order is for the demo.

| Order | Condition | Severity | Priority |
| --- | --- | --- | --- |
| 1 | Electrical hazard with smoke or sparks | Critical | P1 |
| 2 | Phishing with information entered | High | P1 |
| 3 | Water leak near electricity | High | P1 |
| 4 | Electrical hazard with exposed wiring | High | P1 |
| 5 | Phishing link clicked without information entered | Medium | P2 |
| 6 | Large leak away from electricity | Medium | P2 |
| 7 | Small leak away from electricity | Low | P3 |
| 8 | Phishing without interaction | Low | P3 |
| 9 | Electrical hazard without exposed wiring, smoke or sparks | Medium | P2 |

Unknown or unmatched reports go to manual triage without a default priority or handler. Show these immediately and alert the triage manager within the separate 15-minute review target.

The 24/7 demo clock starts at `reported_at` UTC and stops at `acknowledged_at`. Assignment does not stop it. P1 has a 15-minute target and a one-minute polling interval. P2 and P3 have two-hour and eight-hour targets with five-minute polling intervals. An unacknowledged case at or past its deadline escalates to the responsible department manager once per level. If priority changes before acknowledgement, recalculate from the original report time and keep the earlier escalation and audit history. Transfer does not restart the clock. Resolved or closed cases are ineligible. Reopening does not create a new acknowledgement deadline. These targets are for the demo.

## Status changes and permissions

| Transition | Authorized actor | Required behavior |
| --- | --- | --- |
| Reported → Assigned | Trusted automation, scoped manager or administrator | Record the department and reason or rule version. |
| Assigned → In Progress | Assigned handler, scoped manager or administrator | Write acknowledgement once. |
| In Progress → Resolved | Assigned handler, scoped manager or administrator | Record a non-empty resolution. |
| Resolved → Closed | Scoped manager or administrator | Confirm the outcome and record closure. |
| Resolved → In Progress | Scoped manager or administrator | Record why the case needs more work. |
| Closed → In Progress | Scoped manager or administrator | Record a reopening reason and preserve history. |

Use an audited assignment action for transfers and optimistic version checks for updates. Mark duplicate or invalid reports with a reason and link the original for duplicates. Keep the incident and its history. An authorized reporter can add missing information while the record is open. Public comments are visible only to authorized users. Internal notes, attachments, credentials and other sensitive content stay out of email. See the [API contract](api-contract.en.md) for permissions by operation.

## Emergency guidance and demo data

For immediate danger, leave the area and use the university’s official emergency procedure. Show emergency contact details only after the university confirms them. For suspected phishing, never request passwords or one-time codes. Direct affected users to official IT/Security channels.

Only use synthetic accounts, reports and evidence for the demo. Store evidence privately and authorize each download. Mask sensitive log content and retain only what is needed for tracing. Remove unneeded demo copies afterward. Real data requires school-approved access, retention, deletion and backup procedures.

See the [test plan](test-plan.en.md) for acceptance scenarios.
