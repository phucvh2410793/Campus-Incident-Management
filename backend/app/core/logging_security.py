"""Security utilities for redaction, secret protection, and audit safety (N1-W10).

Ensures:
- Sensitive headers (Authorization, Cookie, etc.) are never logged in plaintext.
- Passwords and tokens are never written to audit logs, application logs, or exports.
- Only hashes (Argon2 for passwords, SHA-256 for tokens) reside in the database.
"""

import json
import logging
import time
from typing import Any
from uuid import uuid4

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

logger = logging.getLogger("cim.http")

SENSITIVE_FIELD_NAMES = {
    "password",
    "password_hash",
    "token",
    "token_hash",
    "access_token",
    "secret",
    "api_key",
}

SENSITIVE_HEADERS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
}

REDACTED_PLACEHOLDER = "[REDACTED]"


def redact_sensitive_headers(headers: dict[str, str] | list[tuple[str, str]]) -> dict[str, str]:
    """Return a copy of headers with sensitive values masked."""
    if isinstance(headers, list):
        header_dict = dict(headers)
    else:
        header_dict = dict(headers)

    redacted = {}
    for key, value in header_dict.items():
        if key.lower() in SENSITIVE_HEADERS:
            redacted[key] = REDACTED_PLACEHOLDER
        else:
            redacted[key] = value
    return redacted


def redact_sensitive_data(data: Any) -> Any:
    """Recursively mask sensitive keys in nested dictionaries and lists."""
    if isinstance(data, dict):
        result = {}
        for key, value in data.items():
            if str(key).lower() in SENSITIVE_FIELD_NAMES:
                result[key] = REDACTED_PLACEHOLDER
            elif isinstance(value, (dict, list)):
                result[key] = redact_sensitive_data(value)
            else:
                result[key] = value
        return result
    if isinstance(data, list):
        return [redact_sensitive_data(item) for item in data]
    return data


def contains_plaintext_token_or_secret(data: Any, known_secrets: set[str]) -> bool:
    """Check if any known secret or plaintext token appears anywhere in serialized data."""
    serialized = str(data)
    for secret in known_secrets:
        if secret and secret in serialized:
            return True
    return False


class SecurityAuditLoggingMiddleware(BaseHTTPMiddleware):
    """Emit structured JSON access logs while redacting sensitive headers."""

    async def dispatch(self, request: Request, call_next) -> Response:
        start = time.monotonic()
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.monotonic() - start) * 1000, 2)
            logger.exception(
                json.dumps(
                    {
                        "event": "http_request_error",
                        "request_id": request_id,
                        "method": request.method,
                        "path": request.url.path,
                        "client_ip": request.client.host if request.client else "unknown",
                        "duration_ms": duration_ms,
                        "headers": redact_sensitive_headers(dict(request.headers)),
                    },
                    ensure_ascii=False,
                )
            )
            raise
        duration_ms = round((time.monotonic() - start) * 1000, 2)
        resolved_request_id = response.headers.get("X-Request-ID", request_id)
        logger.info(
            json.dumps(
                {
                    "event": "http_request",
                    "request_id": resolved_request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "client_ip": request.client.host if request.client else "unknown",
                    "duration_ms": duration_ms,
                },
                ensure_ascii=False,
            )
        )
        return response
