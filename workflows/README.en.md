# n8n workflows

**English** · [Tiếng Việt](README.md)

Use the [operations runbook](../docs/n5-runbook.md) for clean setup, credential creation, failed events and recovery. Keep workflow credentials outside Git.

| Export | Trigger | What it does |
| --- | --- | --- |
| `health-check.json` | Manual | Calls backend liveness. Expected response is `status=ok`. |
| `event-processor.json` | `POST /webhook/events` | Verifies the signed raw request, checks for a duplicate, calls the backend evaluator and records the final result. |
| `notification-processor.json` | Notification webhook | Claims a notification, sends a test email and records its outcome. |
| `sla-check.json` | Schedule | Asks the backend to check acknowledgement deadlines and write any new escalations. |

## Import and configure

Start n8n and create its owner account at `http://localhost:5678`. Import the exports into n8n. In Compose, use `http://backend:8000` for the API. For the internal HTTP nodes, create the Header Auth credential named `CIM Internal Service Bearer`, with header `Authorization` and value `Bearer <service token>`. Configure the test mail provider for the notification workflow. Publish the workflows used by the demo. Keep the health check manual, and disable any previously imported W2 demo workflow using the `events` webhook path.

To import and run only the health check from PowerShell:

```powershell
docker compose cp workflows/health-check.json n8n:/tmp/cim-health-check.json
docker compose exec -T n8n n8n import:workflow --input=/tmp/cim-health-check.json
docker compose exec -T -e N8N_RUNNERS_BROKER_PORT=5680 n8n n8n execute --id=CIMHealthCheck001
```

The separate broker port avoids a collision with the running n8n server. The health check uses only Manual Trigger and HTTP Request nodes.

## Event and email handling

The event workflow verifies the signature and timestamp before calling the evaluator. An invalid event is rejected. A completed event returns a duplicate acknowledgement without another evaluation. Responses include a workflow run ID for tracing. See the [API contract](../docs/api-contract.en.md) for request and response behavior.

The notification workflow claims each `(event_id, kind, recipient_user_id)` before sending. Use test mailboxes. Keep attachments, internal notes, passwords and tokens out of outgoing email. Public status emails use the stored public-state snapshot. A `sent` or `uncertain` notification is never automatically resent. Inspect uncertain delivery with the mail provider before any authorized retry and record the reason.

## SLA and handover checks

The scheduled workflow calls `POST /internal/sla/check`. PostgreSQL ensures a single escalation per incident and level. Check incidents around their acknowledgement deadline and confirm a repeated run creates no duplicate escalation.

From the repository root, run `python scripts/verify-n5-handover.py` to validate the four workflow exports and sample secret hygiene. For worker startup and the manual checks for retries, duplicate events and SLA, see the [detailed workflow instructions](README.md) and [operations runbook](../docs/n5-runbook.md).
