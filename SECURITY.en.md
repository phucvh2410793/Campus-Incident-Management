# Security policy — Campus Incident Management

**English** · [Tiếng Việt](SECURITY.md)

## Controls

- **Authentication and sessions.** Passwords use Argon2. PostgreSQL stores SHA-256 hashes of session tokens. Bearer access is backed by an `HttpOnly`, `SameSite=Lax` cookie with `Secure` in production. Users can change their password and review or revoke their sessions.
- **Authorization.** The backend applies role and record scope through `IncidentPolicy`, `DraftPolicy` and `InboxPolicy`. Requests outside record scope can return `404` to avoid exposing the record. Reporters cannot read internal notes.
- **Rate limits.** Login limits apply per email/IP pair and per IP. Refresh, report creation, evidence uploads, comments and supplements also have limits.
- **Evidence.** Files are stored outside the web root. The backend checks file contents, strips JPEG EXIF/GPS metadata and serves authorized downloads with `Cache-Control: no-store`, `Content-Security-Policy: sandbox` and `X-Content-Type-Options: nosniff`. Supported formats include PNG, JPEG, WebP and PDF without script or OpenAction.
- **Automation.** Webhooks use HMAC-SHA256 and a five-minute timestamp window. Internal endpoints require a service bearer token. The production Caddy proxy keeps them off the public interface.
- **Deployment and logs.** Caddy supplies HTTPS, security headers and a request-size limit. Structured HTTP logs mask sensitive headers such as `Authorization`, `Cookie` and `Set-Cookie`.

## Operating the service

- Keep `.env`, passwords, tokens, `N8N_ENCRYPTION_KEY` and real evidence out of Git.
- Use the production overlay for public deployments. Follow the [production runbook](docs/runbooks/production.md).
- Bind n8n administration to loopback and access it through SSH port forwarding.
- Never ask users to put a real password or one-time code into a report.

## Reporting a security issue

Contact the service administrator or development lead through the agreed private channel. Keep tokens, sensitive evidence and exploit code out of public issues.
