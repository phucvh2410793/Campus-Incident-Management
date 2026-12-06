"""Verify N5 handover readiness: workflow exports and sample-secrets hygiene (W12).

Checks that:
1. All n8n workflow exports in ``workflows/*.json`` are valid, clean exports:
   - Required metadata (`id`, `name`, `nodes`, `connections`, `settings`) is present.
   - Exported workflows stay ``active: false`` so import never fires unexpectedly.
   - No runtime instance IDs or embedded credential values are exported.
   - HTTP nodes use only the symbolic ``CIM Internal Service Bearer`` credential ref.
2. Sample config templates (``.env.example``, ``backend/.env.example``) and N5 files
   (``workflows/``, ``docs/n5-*.md``, ``backend/app/automation/``, ``scripts/``)
   contain zero real credentials, live keys, JWTs, or private keys.

Usage (from the repository root):

    backend/.venv/Scripts/python.exe scripts/verify-n5-handover.py
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_WORKFLOWS: dict[str, dict[str, object]] = {
    "health-check.json": {
        "id": "CIMHealthCheck001",
        "requires_auth": False,
    },
    "mock-event-receiver.json": {
        "id": "CIMMockEventReceiver001",
        "requires_auth": False,
    },
    "event-processor.json": {
        "id": "CIMEventProcessor001",
        "requires_auth": True,
    },
    "notification-processor.json": {
        "id": "CIMNotificationProcessor001",
        "requires_auth": True,
    },
    "sla-check.json": {
        "id": "CIMSlaScheduleCheck001",
        "requires_auth": True,
    },
}

ALLOWED_CREDENTIAL_ID = "cim-internal-service-bearer"
ALLOWED_CREDENTIAL_NAME = "CIM Internal Service Bearer"

FORBIDDEN_RUNTIME_KEYS = frozenset({"meta", "versionId", "activeVersionId", "shared"})
FORBIDDEN_CREDENTIAL_KEYS = frozenset(
    {"data", "secret", "token", "password", "apiKey", "value"}
)

# Explicit sample placeholders allowed in repo templates/docs/defaults
ALLOWED_SAMPLE_BEARER_TOKENS = frozenset(
    {
        "cim-service-internal-secret-token-demo",
        "cim-internal-token-secret-change-me",
    }
)

PRIVATE_KEY_RE = re.compile(r"-----BEGIN\s+[A-Z0-9 ]*PRIVATE KEY-----")
VENDOR_SECRET_RE = re.compile(
    r"\b(?:sk_live_[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
    r"xox[bpoas]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z\-_]{35})\b"
)
JWT_TOKEN_RE = re.compile(
    r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"
)
AUTH_HEADER_BEARER_RE = re.compile(
    r"Authorization[\"'\s:=]+Bearer\s+([^\s\"'`<>]+)", re.IGNORECASE
)
INLINE_BEARER_TOKEN_RE = re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{12,})")
DSN_WITH_PASSWORD_RE = re.compile(r"postgresql(?:\+psycopg)?://[^/\s:@]+:([^@\s]+)@")

ENV_PLACEHOLDER_PREFIXES = ("replace-with-", "change-me-")
REQUIRED_ENV_PLACEHOLDER_KEYS = frozenset(
    {
        "POSTGRES_PASSWORD",
        "N8N_ENCRYPTION_KEY",
        "CIM_DEMO_REPORTER_PASSWORD",
        "CIM_DEMO_HANDLER_PASSWORD",
        "CIM_DEMO_MANAGER_PASSWORD",
        "CIM_DEMO_ADMIN_PASSWORD",
        "CIM_DEMO_TRIAGE_MANAGER_PASSWORD",
    }
)


def verify_workflow_exports(repo_root: Path = ROOT) -> list[str]:
    """Validate every workflow export in ``workflows/*.json`` and return any errors."""
    errors: list[str] = []
    workflows_dir = repo_root / "workflows"

    actual_files = {p.name for p in workflows_dir.glob("*.json")}
    missing = set(EXPECTED_WORKFLOWS) - actual_files
    for name in sorted(missing):
        errors.append(f"Missing workflow export: workflows/{name}")

    for filename, spec in EXPECTED_WORKFLOWS.items():
        path = workflows_dir / filename
        if not path.exists():
            continue

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"workflows/{filename}: invalid JSON ({exc})")
            continue

        if data.get("id") != spec["id"]:
            errors.append(
                f"workflows/{filename}: expected id={spec['id']!r}, got {data.get('id')!r}"
            )
        if not isinstance(data.get("name"), str) or not data["name"].strip():
            errors.append(f"workflows/{filename}: missing non-empty workflow name")
        if data.get("active") is not False:
            errors.append(
                f"workflows/{filename}: exported workflow must have active=false"
            )
        if not isinstance(data.get("nodes"), list) or not data["nodes"]:
            errors.append(f"workflows/{filename}: missing nodes array")
        if not isinstance(data.get("connections"), dict):
            errors.append(f"workflows/{filename}: missing connections object")
        if not isinstance(data.get("settings"), dict):
            errors.append(f"workflows/{filename}: missing settings object")

        for runtime_key in FORBIDDEN_RUNTIME_KEYS:
            if runtime_key in data:
                errors.append(
                    f"workflows/{filename}: contains runtime export key {runtime_key!r}"
                )

        # Ensure pinData never leaks real emails or real HMAC signatures
        pin_data = data.get("pinData") or {}
        pin_serialized = json.dumps(pin_data)
        if "@gmail.com" in pin_serialized or "@usth.edu.vn" in pin_serialized:
            errors.append(
                f"workflows/{filename}: pinData contains non-demo email domain"
            )

        has_expected_cred = False
        for node in data.get("nodes", []):
            node_name = node.get("name", "<unnamed>")
            params = node.get("parameters") or {}

            # Check no hardcoded Authorization header inside node parameters
            header_params = (params.get("headerParameters") or {}).get(
                "parameters"
            ) or []
            for header in header_params:
                if str(header.get("name", "")).lower() == "authorization":
                    errors.append(
                        f"workflows/{filename} node {node_name!r}: "
                        "hardcoded Authorization header forbidden; use Header Auth credential"
                    )

            # Check credentials use only symbolic placeholder reference
            creds = node.get("credentials") or {}
            for cred_type, cred_val in creds.items():
                if not isinstance(cred_val, dict):
                    errors.append(
                        f"workflows/{filename} node {node_name!r}: malformed credential entry"
                    )
                    continue
                extra_keys = set(cred_val) & FORBIDDEN_CREDENTIAL_KEYS
                if extra_keys:
                    errors.append(
                        f"workflows/{filename} node {node_name!r}: "
                        f"credential contains secret fields {sorted(extra_keys)}"
                    )
                if (
                    cred_type == "httpHeaderAuth"
                    and cred_val.get("id") == ALLOWED_CREDENTIAL_ID
                    and cred_val.get("name") == ALLOWED_CREDENTIAL_NAME
                ):
                    has_expected_cred = True
                else:
                    errors.append(
                        f"workflows/{filename} node {node_name!r}: unexpected credential "
                        f"{cred_type}={cred_val!r}"
                    )

        if spec["requires_auth"] and not has_expected_cred:
            errors.append(
                f"workflows/{filename}: expected credential {ALLOWED_CREDENTIAL_NAME!r} not found"
            )

    return errors


def _is_allowed_bearer_placeholder(token: str) -> bool:
    return (
        token in ALLOWED_SAMPLE_BEARER_TOKENS
        or token.startswith(ENV_PLACEHOLDER_PREFIXES)
        or token.startswith(("$", "{", "*"))
    )


def _scan_text_for_real_secrets(rel_path: str, text: str) -> list[str]:
    errors: list[str] = []

    if PRIVATE_KEY_RE.search(text):
        errors.append(f"{rel_path}: contains private key header")

    if VENDOR_SECRET_RE.search(text):
        errors.append(f"{rel_path}: matches real vendor secret pattern")

    if JWT_TOKEN_RE.search(text):
        errors.append(f"{rel_path}: contains JWT token literal")

    for match in AUTH_HEADER_BEARER_RE.finditer(text):
        token = match.group(1).rstrip(".,;)")
        if not _is_allowed_bearer_placeholder(token):
            errors.append(
                f"{rel_path}: contains non-placeholder Authorization Bearer token"
            )

    for match in INLINE_BEARER_TOKEN_RE.finditer(text):
        token = match.group(1)
        if _is_allowed_bearer_placeholder(token):
            continue
        # Require digits or token punctuation so prose like "Bearer Authentication" is ignored
        if not re.search(r"[0-9._~+/=-]", token):
            continue
        errors.append(
            f"{rel_path}: contains non-placeholder Bearer token {token[:8]}..."
        )

    for match in DSN_WITH_PASSWORD_RE.finditer(text):
        password = match.group(1)
        if not password.startswith(
            ENV_PLACEHOLDER_PREFIXES
        ) and not password.startswith("${"):
            errors.append(
                f"{rel_path}: PostgreSQL DSN contains non-placeholder password"
            )

    return errors


def _verify_env_template(rel_path: str, path: Path) -> list[str]:
    if not path.exists():
        return []

    errors: list[str] = []
    for lineno, raw_line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if key in REQUIRED_ENV_PLACEHOLDER_KEYS and not val.startswith(
            ENV_PLACEHOLDER_PREFIXES
        ):
            errors.append(
                f"{rel_path}:{lineno}: {key} must use a placeholder (replace-with-*), got value"
            )

    errors.extend(
        _scan_text_for_real_secrets(rel_path, path.read_text(encoding="utf-8"))
    )
    return errors


def audit_handover_secrets(repo_root: Path = ROOT) -> list[str]:
    """Scan sample env templates and all N5 deliverables for leaked real credentials."""
    errors: list[str] = []

    # 1. Sample env templates must use placeholders only
    errors.extend(_verify_env_template(".env.example", repo_root / ".env.example"))
    errors.extend(
        _verify_env_template(
            "backend/.env.example", repo_root / "backend" / ".env.example"
        )
    )

    # 2. Scan all N5 source, workflow, doc, and script files
    scan_paths: list[Path] = []
    scan_paths.extend(sorted((repo_root / "workflows").glob("*.json")))
    scan_paths.extend(sorted((repo_root / "workflows" / "events").glob("*.json")))
    scan_paths.extend(sorted((repo_root / "docs").glob("n5-*.md")))
    scan_paths.append(repo_root / "workflows" / "README.md")
    scan_paths.append(repo_root / "scripts" / "send-signed-event.py")
    scan_paths.extend(
        sorted((repo_root / "backend" / "app" / "automation").glob("*.py"))
    )

    for path in scan_paths:
        if not path.exists():
            continue
        rel = path.relative_to(repo_root).as_posix()
        text = path.read_text(encoding="utf-8")
        errors.extend(_scan_text_for_real_secrets(rel, text))

    # 3. Verify tracked .env files do not exist in git index
    if (repo_root / ".git").exists():
        result = subprocess.run(
            ["git", "ls-files", "--", ".env", "backend/.env", "frontend/.env"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=True,
        )
        for tracked_env in result.stdout.splitlines():
            errors.append(f"Runtime environment file tracked in Git: {tracked_env}")

    return errors


def main() -> int:
    workflow_errors = verify_workflow_exports(ROOT)
    secret_errors = audit_handover_secrets(ROOT)
    all_errors = workflow_errors + secret_errors

    if all_errors:
        print("FAIL: N5 handover verification detected issues:")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print(
        f"PASS: Verified {len(EXPECTED_WORKFLOWS)} workflow exports and N5 sample secrets hygiene "
        "(0 real credentials leaked)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
