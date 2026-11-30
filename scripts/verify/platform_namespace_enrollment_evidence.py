#!/usr/bin/env python3
"""Verify the retained evidence from the isolated namespace enrollment run."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / ".runtime/platform-database-rehearsal/evidence"
READBACK = EVIDENCE / "platform-namespace-readback.json"


class EnrollmentEvidenceError(ValueError):
    pass


def validate_payloads(readback: dict, acceptance: dict) -> dict:
    expected = {
        "namespace_id": "ns_000000000101",
        "alias": "lifecycle-rehearsal",
        "alias_kind": "path",
        "audience": "tenant",
        "lifecycle_state": "active",
        "duty_key": "tenant_lifecycle_rehearsal",
        "tenant_key": "lifecycle-rehearsal-only",
    }
    namespace = readback.get("namespace") if isinstance(readback, dict) else None
    if not isinstance(namespace, dict) or any(namespace.get(key) != value for key, value in expected.items()):
        raise EnrollmentEvidenceError("namespace readback identity mismatch")
    if (
        readback.get("ok") is not True
        or readback.get("database_bound") is not True
        or readback.get("customer_business_data_allowed") is not False
    ):
        raise EnrollmentEvidenceError("namespace readback boundary mismatch")
    if acceptance.get("ok") is not True:
        raise EnrollmentEvidenceError("acceptance report is not successful")
    operations = acceptance.get("operations")
    if not isinstance(operations, list) or len(operations) < 5:
        raise EnrollmentEvidenceError("database lifecycle operations are incomplete")
    namespace_operations = acceptance.get("namespace_operations")
    observed = [
        (row.get("operation"), row.get("readback", {}).get("lifecycle_state"))
        for row in namespace_operations or []
        if isinstance(row, dict)
    ]
    if observed != [("register", "declared"), ("activate", "active")]:
        raise EnrollmentEvidenceError("namespace register/activate evidence mismatch")
    return {
        "namespace_id": namespace["namespace_id"],
        "alias": namespace["alias"],
        "tenant_key": namespace["tenant_key"],
        "lifecycle_state": namespace["lifecycle_state"],
        "database_operations": len(operations),
        "namespace_operations": len(observed),
    }


def load_json(path: Path) -> dict:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EnrollmentEvidenceError(f"unreadable evidence: {path.name}: {exc}") from exc
    if not isinstance(payload, dict):
        raise EnrollmentEvidenceError(f"evidence is not an object: {path.name}")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--readback", type=Path, default=READBACK)
    parser.add_argument("--acceptance", type=Path)
    args = parser.parse_args()
    try:
        if args.acceptance:
            acceptance_path = args.acceptance
        else:
            candidates = sorted(EVIDENCE.glob("acceptance-*.json"))
            if not candidates:
                raise EnrollmentEvidenceError("acceptance evidence is missing")
            acceptance_path = candidates[-1]
        result = validate_payloads(
            load_json(args.readback),
            load_json(acceptance_path),
        )
    except EnrollmentEvidenceError as exc:
        raise SystemExit(f"[platform.namespace.enrollment.evidence] BLOCKED: {exc}") from exc
    print(
        "[platform.namespace.enrollment.evidence] PASS "
        f"namespace={result['namespace_id']} alias={result['alias']} "
        f"tenant={result['tenant_key']} state={result['lifecycle_state']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
