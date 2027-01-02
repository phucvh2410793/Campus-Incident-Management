"""Exercise T01-T06 and manual triage through HTTP on a disposable demo database.

Each run creates six synthetic reports. Credentials are read only from environment.
"""

import argparse
import json
import os
from pathlib import Path
from uuid import uuid4

import httpx


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:18000")
    args = parser.parse_args()
    required = (
        "CIM_DEMO_REPORTER_PASSWORD",
        "CIM_DEMO_ADMIN_PASSWORD",
        "CIM_N3_SERVICE_TOKEN",
    )
    if any(not os.environ.get(name) for name in required):
        parser.error(
            "Set reporter/admin demo passwords and CIM_N3_SERVICE_TOKEN in environment"
        )
    cases = json.loads(
        (Path(__file__).parents[1] / "docs/fixtures/n3_cases.json").read_text(
            encoding="utf-8"
        )
    )["classification_cases"]
    with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=15) as client:

        def login(email, variable):
            response = client.post(
                "/api/v1/auth/login",
                json={
                    "email": email,
                    "password": os.environ[variable],
                },
            )
            response.raise_for_status()
            return {"Authorization": "Bearer " + response.json()["access_token"]}

        reporter = login("reporter@demo.invalid", "CIM_DEMO_REPORTER_PASSWORD")
        admin = login("admin@demo.invalid", "CIM_DEMO_ADMIN_PASSWORD")
        service = {"Authorization": "Bearer " + os.environ["CIM_N3_SERVICE_TOKEN"]}
        departments = client.get("/api/v1/admin/departments", headers=admin)
        departments.raise_for_status()
        department_ids = {row["name"]: row["id"] for row in departments.json()}
        for case in cases:
            response = client.post(
                "/api/v1/incidents",
                headers={
                    **reporter,
                    "Idempotency-Key": str(uuid4()),
                },
                json={
                    "title": f"N3 acceptance {case['test_id']}",
                    "building": "Demo building",
                    "description": "Synthetic classification and SLA acceptance report.",
                    **case["request"],
                },
            )
            response.raise_for_status()
            incident = response.json()
            expected = case["expected"]
            for field in ("priority", "severity", "triage_required"):
                assert incident[field] == expected[field], (case["test_id"], field)
            assert incident["rule_evaluation"] == expected
            assert incident["department_id"] == department_ids[expected["department"]]
            outbox = client.get("/api/v1/automation/outbox", headers=admin)
            outbox.raise_for_status()
            event = next(
                row
                for row in outbox.json()["items"]
                if row["incident_id"] == incident["id"]
            )
            path = f"/internal/events/{event['id']}/evaluate"
            evaluation = client.post(
                path, headers=service, json={"run_id": "n3-http-acceptance"}
            )
            evaluation.raise_for_status()
            replay = client.post(
                path, headers=service, json={"run_id": "n3-http-replay"}
            )
            replay.raise_for_status()
            assert replay.json() == evaluation.json()
            print(
                f"PASS {case['test_id']}: priority={incident['priority']}, "
                f"rule={expected['rule_id']}"
            )
            if case["test_id"] == "T06":
                triage = client.post(
                    f"/api/v1/incidents/{incident['id']}/triage",
                    headers=admin,
                    json={
                        "expected_version": incident["version"],
                        "severity": "high",
                        "priority": "p1",
                        "department_id": department_ids["Điện và an toàn"],
                        "reason": "Human inspection confirmed electrical risk",
                    },
                )
                triage.raise_for_status()
                late = client.post(
                    path, headers=service, json={"run_id": "n3-delayed-event"}
                )
                late.raise_for_status()
                assert late.json() == evaluation.json()
                current = client.get(
                    f"/api/v1/incidents/{incident['id']}", headers=reporter
                )
                current.raise_for_status()
                assert current.json() == triage.json()
                history = client.get(
                    f"/api/v1/incidents/{incident['id']}/rule-evaluations",
                    headers=admin,
                )
                history.raise_for_status()
                assert len(history.json()) == 2
                print(
                    "PASS T06 manual triage: version 2, two evaluations, "
                    "delayed event preserves decision"
                )


if __name__ == "__main__":
    main()
