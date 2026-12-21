#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
PERFORMANCE_POLICY = ROOT / "config/frontend/release_performance_budgets_v1.json"
RELEASE_POLICY = ROOT / "config/ci/frontend_release_gate_v1.json"


class EvidenceError(ValueError):
    pass


class InconclusiveEvidenceError(EvidenceError):
    pass


def read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EvidenceError(f"EVIDENCE_INVALID:{path}:{exc}") from exc
    if not isinstance(value, dict):
        raise EvidenceError(f"EVIDENCE_NOT_OBJECT:{path}")
    return value


def require_sha(report: dict[str, Any], expected_sha: str, name: str) -> None:
    if str(report.get("git_sha") or "") != expected_sha:
        raise EvidenceError(f"EVIDENCE_SHA_MISMATCH:{name}")


def git_value(*args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_navigation(report: dict[str, Any], expected_sha: str) -> dict[str, Any]:
    require_sha(report, expected_sha, "navigation")
    total = report.get("total") or {}
    roles = report.get("roles") or {}
    expected_roles = set(ROLE_RELEASE_SUBJECTS)
    actual_total = int(total.get("actual_count") or 0)
    if (
        total.get("result") != "PASS"
        or actual_total <= 0
    ):
        raise EvidenceError("NAVIGATION_OBSERVATION_NOT_PASS")
    if set(roles) != expected_roles:
        raise EvidenceError("NAVIGATION_ROLE_SET_MISMATCH")
    observed_total = 0
    for role in expected_roles:
        row = roles.get(role) or {}
        actual_count = int(row.get("actual_count") or 0)
        if (
            row.get("result") != "PASS"
            or actual_count <= 0
            or row.get("duplicate_leaf_keys")
            or row.get("invalid_leaf_keys")
        ):
            raise EvidenceError(f"NAVIGATION_OBSERVATION_INVALID:{role}")
        observed_total += actual_count
    if observed_total != actual_total:
        raise EvidenceError("NAVIGATION_OBSERVED_TOTAL_MISMATCH")
    return {"result": "PASS", "roles": roles, "total": total}


ROLE_RELEASE_SUBJECTS = {
    "finance": ("fixture_role_finance", "finance"),
    "project_a_member": ("fixture_role_project_a_member", "project_member"),
    "pm": ("fixture_role_pm", "pm"),
    "owner": ("fixture_role_owner", "owner"),
}


def _projection_problem_summary(problem: dict[str, Any]) -> dict[str, Any]:
    if problem.get("reason") in ("subject_identity_mismatch", "collect_error"):
        return problem
    return {
        "expected_count": problem.get("expected_count"),
        "actual_count": problem.get("actual_count"),
        "missing_count": len(problem.get("missing") or []),
        "unexpected_count": len(problem.get("unexpected") or []),
        "missing_sample": (problem.get("missing") or [])[:8],
        "unexpected_sample": (problem.get("unexpected") or [])[:8],
        "duplicate_identities": problem.get("actual_duplicates")
        or problem.get("expected_duplicates"),
        "invalid_identities": problem.get("invalid_identities"),
    }


def _strict_positive_int(value: Any) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("snapshot id must be a positive integer")
    return value


def validate_role_release_projection(
    report: dict[str, Any], expected_sha: str, receipt: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Recompute the per-role published projection from the raw identity list.

    The collector gathers identities and never prints PASS. This validator binds
    the evidence to the expected database, subjects and role codes, then
    re-derives missing/unexpected for every role instead of failing fast on the
    first difference. A report whose scope is not yet VERIFIED fails with
    ``ROLE_RELEASE_PROJECTION_SCOPE_MISMATCH`` and keeps all per-role diagnostics;
    only a VERIFIED scope is held to the hard identity equality.
    """
    require_sha(report, expected_sha, "role_release_projection")
    expected_run_id = os.environ.get("SC_ACCEPTANCE_RUN_ID") or os.environ.get("GITHUB_RUN_ID", "local")
    expected_run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "1")
    if str(report.get("run_id") or "") != expected_run_id:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RUN_ID_MISMATCH")
    if str(report.get("run_attempt") or "") != expected_run_attempt:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RUN_ATTEMPT_MISMATCH")
    if not isinstance(receipt, dict):
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_MISSING")
    if str(receipt.get("git_sha") or "") != expected_sha:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_SHA_MISMATCH")
    if str(receipt.get("run_id") or "") != expected_run_id:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_RUN_ID_MISMATCH")
    if str(receipt.get("run_attempt") or "") != expected_run_attempt:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_RUN_ATTEMPT_MISMATCH")
    inner = receipt.get("receipt") or {}
    if not isinstance(inner, dict):
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_NOT_OBJECT")
    for field in ("database", "version", "snapshot_id", "fingerprint", "source_revision"):
        if field not in inner:
            raise EvidenceError(f"ROLE_RELEASE_PROJECTION_RECEIPT_{field.upper()}_MISSING")
    if str(inner.get("source_revision") or "") != expected_sha:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_SOURCE_REVISION_MISMATCH")
    if str(inner.get("version") or "") != f"frontend-audit-{expected_sha[:12]}":
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_VERSION_MISMATCH")
    if str(inner.get("database") or "") != "sc_frontend_acceptance":
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_DB_MISMATCH")
    try:
        receipt_snapshot_id = _strict_positive_int(inner.get("snapshot_id"))
    except (TypeError, ValueError) as exc:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_SNAPSHOT_ID_INVALID") from exc
    if not str(inner.get("fingerprint") or "").strip():
        raise EvidenceError("ROLE_RELEASE_PROJECTION_RECEIPT_FINGERPRINT_MISSING")
    snapshot = report.get("release_snapshot") or {}
    if not isinstance(snapshot, dict):
        raise EvidenceError("ROLE_RELEASE_PROJECTION_SNAPSHOT_NOT_OBJECT")
    try:
        snapshot_id = _strict_positive_int(snapshot.get("snapshot_id") or 0)
    except (TypeError, ValueError) as exc:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_SNAPSHOT_ID_INVALID") from exc
    for field in ("database", "version", "snapshot_id", "fingerprint"):
        actual = snapshot.get(field)
        expected = inner.get(field)
        if str(actual) != str(expected):
            raise EvidenceError(f"ROLE_RELEASE_PROJECTION_SNAPSHOT_{field.upper()}_MISMATCH")
    if str(report.get("db") or "") != "sc_frontend_acceptance":
        raise EvidenceError("ROLE_RELEASE_PROJECTION_DB_MISMATCH")
    declared_roles = set(ROLE_RELEASE_SUBJECTS)
    actual_roles = report.get("roles") or {}
    if set(actual_roles) != declared_roles:
        raise EvidenceError("ROLE_RELEASE_PROJECTION_ROLE_SET_MISMATCH")
    scope_status = str(report.get("scope_status") or "NOT_VERIFIED")
    sections: dict[str, Any] = {}
    problems: dict[str, Any] = {}
    for role in sorted(declared_roles):
        row = actual_roles.get(role) or {}
        expected_login, expected_role_code = ROLE_RELEASE_SUBJECTS[role]
        if row.get("login") != expected_login or row.get("role_code") != expected_role_code:
            problems[role] = {
                "reason": "subject_identity_mismatch",
                "expected": {"login": expected_login, "role_code": expected_role_code},
                "actual": {"login": row.get("login"), "role_code": row.get("role_code")},
            }
            sections[role] = {"result": "FAIL", "reason": "subject_identity_mismatch"}
            continue
        p0 = row.get("p0") or {}
        if p0.get("error"):
            problems[role] = {"reason": "collect_error", "error": p0["error"]}
            sections[role] = {"result": "FAIL", "reason": "collect_error"}
            continue
        identities = p0.get("primary_home_identities")
        if not isinstance(identities, list) or not identities:
            problems[role] = {"reason": "missing_primary_home_identities"}
            sections[role] = {"result": "FAIL", "reason": "missing_primary_home_identities"}
            continue
        normalized = []
        invalid = []
        duplicates = []
        seen = set()
        for raw in identities:
            if not isinstance(raw, str):
                invalid.append(str(raw))
                continue
            parts = [part.strip() for part in raw.strip().split("|")]
            if len(parts) != 3 or not parts[0] or (
                bool(parts[1]) != bool(parts[2])
            ):
                invalid.append(raw)
                continue
            key = "|".join(parts)
            if key in seen:
                duplicates.append(key)
                continue
            seen.add(key)
            normalized.append(key)
        comparison = {
            "expected_count": None,
            "actual_count": len(normalized),
            "missing": [],
            "unexpected": [],
            "expected_duplicates": [],
            "actual_duplicates": sorted(set(duplicates)),
            "invalid_identities": sorted(set(invalid)),
            "consistent": bool(normalized) and not duplicates and not invalid,
        }
        sections[role] = comparison
        if not comparison["consistent"]:
            problems[role] = comparison
    identity_problems = {
        role: problem
        for role, problem in problems.items()
        if problem.get("reason") in ("subject_identity_mismatch", "collect_error")
    }
    scope_problems = {
        role: problem for role, problem in problems.items() if role not in identity_problems
    }
    summary = {
        role: _projection_problem_summary(problems.get(role, {}))
        for role in sorted(declared_roles)
    }
    if identity_problems:
        error = EvidenceError(
            "ROLE_RELEASE_PROJECTION_IDENTITY_MISMATCH:"
            + json.dumps(summary, ensure_ascii=False)
        )
        error.role_sections = sections
        raise error
    if scope_status != "VERIFIED":
        error = EvidenceError(
            "ROLE_RELEASE_PROJECTION_SCOPE_MISMATCH:"
            + json.dumps(summary, ensure_ascii=False)
        )
        error.role_sections = sections
        raise error
    if scope_problems:
        error = EvidenceError(
            "ROLE_RELEASE_PROJECTION_IDENTITY_MISMATCH:"
            + json.dumps(summary, ensure_ascii=False)
        )
        error.role_sections = sections
        raise error
    return {"result": "PASS", "roles": sections, "scope_status": scope_status}


def validate_accessibility(report: dict[str, Any], expected_sha: str) -> dict[str, Any]:
    require_sha(report, expected_sha, "accessibility")
    if report.get("result") != "PASS":
        raise EvidenceError("ACCESSIBILITY_NOT_PASS")
    if int(report.get("critical") or 0) or int(report.get("serious") or 0):
        raise EvidenceError("ACCESSIBILITY_BLOCKING_VIOLATIONS")
    if not report.get("scans"):
        raise EvidenceError("ACCESSIBILITY_NOT_RUN")
    return {
        "result": "PASS",
        "engine": report.get("engine"),
        "critical": 0,
        "serious": 0,
        "scan_count": len(report["scans"]),
    }


def replay_same_environment_performance(
    report: dict[str, Any],
    expected_sha: str,
    *,
    attempt_root: Path,
    control_path: Path,
    control_sha: str,
    session_id: str,
) -> None:
    if not re.fullmatch(r"[0-9a-f]{40}", control_sha) or not session_id:
        raise EvidenceError("PERFORMANCE_CONTROL_IDENTITY_MISSING")
    session_key = re.sub(r"[^A-Za-z0-9._-]", "_", session_id)
    if session_key in {".", ".."}:
        raise EvidenceError("PERFORMANCE_MEASUREMENT_SESSION_INVALID")
    session_root = attempt_root / session_key
    attempt_paths = [session_root / "attempt-1/performance.json"]
    second_attempt = session_root / "attempt-2/performance.json"
    if second_attempt.exists():
        attempt_paths.append(second_attempt)
        # A definitive retry can leave only the first attempt's timings in the aggregate.
        if report["decision"].get("combined_sample_sets") != len(attempt_paths):
            raise EvidenceError("PERFORMANCE_CONTROL_RETRY_NOT_COMBINED")
    attempts = report["decision"]["attempts"]
    if len(attempts) != len(attempt_paths):
        raise EvidenceError("PERFORMANCE_CONTROL_ATTEMPT_COUNT_MISMATCH")
    for number, (attempt_path, attempt_evidence) in enumerate(zip(attempt_paths, attempts), start=1):
        attempt = read_json(attempt_path)
        require_sha(attempt, expected_sha, f"performance_attempt_{number}")
        measurement = attempt.get("measurement")
        if (
            attempt.get("schema_version") != "frontend-performance/v2"
            or not isinstance(measurement, dict)
            or measurement.get("session_id") != session_id
            or measurement.get("attempt") != number
            or measurement.get("protocol") != "frontend-performance-protocol/v1"
        ):
            raise EvidenceError(f"PERFORMANCE_ATTEMPT_MEASUREMENT_MISMATCH:{number}")
        if len(attempt_paths) == 1 and report.get("absolute_result") == "FAIL":
            raw_decision = attempt.get("decision") or {}
            scenario_decisions = attempt_evidence["decision"].get("scenario_decisions") or {}
            if (
                attempt.get("result") != "FAIL"
                or not isinstance(raw_decision, dict)
                or raw_decision.get("status") != "FAIL"
                or raw_decision.get("reason") != "DEFINITIVE_BUDGET_REGRESSION"
                or not isinstance(scenario_decisions, dict)
                or not any(
                    isinstance(scenario, dict)
                    and scenario.get("status") == "FAIL"
                    and scenario.get("reason") in {"TAIL_OR_MAX_BUDGET_EXCEEDED", "MEDIAN_BUDGET_EXCEEDED"}
                    for scenario in scenario_decisions.values()
                )
            ):
                raise EvidenceError(f"PERFORMANCE_CONTROL_NON_BUDGET_FAILURE:{number}")

    with tempfile.TemporaryDirectory(prefix="frontend-performance-audit-") as directory:
        output = Path(directory) / "performance.json"
        try:
            completed = subprocess.run(
                [
                    "node",
                    "scripts/verify/frontend_performance_decision.mjs",
                    "aggregate",
                    "--budget", str(PERFORMANCE_POLICY),
                    "--output", str(output),
                    "--control", str(control_path),
                    "--control-sha", control_sha,
                    *(str(path) for path in attempt_paths),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
            )
        except OSError as exc:
            raise EvidenceError("PERFORMANCE_CONTROL_REPLAY_UNAVAILABLE") from exc
        expected_exit = 1 if report.get("result") == "FAIL" else 0
        if completed.returncode != expected_exit or read_json(output) != report:
            raise EvidenceError("PERFORMANCE_CONTROL_REPLAY_MISMATCH")


def validate_performance(
    report: dict[str, Any],
    expected_sha: str,
    *,
    evidence_dir: Path | None = None,
    control_sha: str = "",
    session_id: str = "",
) -> dict[str, Any]:
    require_sha(report, expected_sha, "performance")
    decision = report.get("decision") or {}
    if not isinstance(decision, dict) or not decision:
        raise EvidenceError("PERFORMANCE_DECISION_MISSING")
    same_environment = report.get("same_environment_regression")
    uses_control = decision.get("qualification_basis") == "same_environment_control"
    measured_status = report.get("result")
    recorded_failure = (
        uses_control
        and measured_status == decision.get("status") == "FAIL"
        and isinstance(same_environment, dict)
        and same_environment.get("status") == "FAIL"
        and same_environment.get("reason") == decision.get("reason")
        and decision.get("reason") in read_json(RELEASE_POLICY).get("performance_observation_reasons", [])
        and (decision.get("absolute_status") in {"PASS", "FAIL", "INCONCLUSIVE"})
    )
    if control_sha and not uses_control:
        raise EvidenceError("PERFORMANCE_CONTROL_QUALIFICATION_MISSING")
    if isinstance(same_environment, dict):
        if same_environment.get("status") == "INCONCLUSIVE":
            raise InconclusiveEvidenceError(
                f"PERFORMANCE_SAME_ENVIRONMENT_INCONCLUSIVE:{same_environment.get('reason') or 'UNKNOWN'}"
            )
        if same_environment.get("status") != "PASS" and not recorded_failure:
            raise EvidenceError(
                f"PERFORMANCE_SAME_ENVIRONMENT_REGRESSION:{same_environment.get('reason') or 'UNKNOWN'}"
            )
    if not recorded_failure and (measured_status != "PASS" or decision.get("status") != "PASS"):
        if report.get("result") == "INCONCLUSIVE" or decision.get("status") == "INCONCLUSIVE":
            raise InconclusiveEvidenceError(
                f"PERFORMANCE_INCONCLUSIVE:{decision.get('reason') or report.get('measurement_reason') or 'UNKNOWN'}"
            )
        raise EvidenceError("PERFORMANCE_NOT_PASS")
    if not report.get("budget_source"):
        raise EvidenceError("PERFORMANCE_BUDGET_SOURCE_MISSING")
    attempts = decision.get("attempts")
    if not isinstance(attempts, list) or not attempts or len(attempts) > 2:
        raise EvidenceError("PERFORMANCE_ATTEMPTS_INVALID")
    if int(decision.get("retry_count") or 0) > 1:
        raise EvidenceError("PERFORMANCE_RETRY_LIMIT_EXCEEDED")
    if any(not isinstance(attempt, dict) or not isinstance(attempt.get("decision"), dict)
           for attempt in attempts):
        raise EvidenceError("PERFORMANCE_ATTEMPT_EVIDENCE_INVALID")
    for index, attempt in enumerate(attempts):
        execution = attempt.get("execution")
        if (
            not isinstance(execution, dict)
            or execution.get("status") != "completed"
            or execution.get("valid") is not True
        ):
            raise EvidenceError(f"PERFORMANCE_ATTEMPT_EXECUTION_INVALID:{index + 1}")
        attempt_status = attempt["decision"].get("status")
        attempt_reason = attempt["decision"].get("reason")
        if index < len(attempts) - 1:
            if attempt_status != "INCONCLUSIVE" or attempt_reason != "MEASUREMENT_UNCERTAIN":
                raise EvidenceError(f"PERFORMANCE_ATTEMPT_RETRY_INVALID:{index + 1}")
        elif (
            attempt_status != "PASS"
            and not (
                attempt_status == "INCONCLUSIVE"
                and attempt_reason == "MEASUREMENT_UNCERTAIN"
            )
            and not (
                uses_control
                and len(attempts) == 1
                and attempt_status == "FAIL"
                and attempt_reason in {"PERFORMANCE_REPORT_FAILED", "DEFINITIVE_BUDGET_REGRESSION"}
            )
        ):
            raise EvidenceError(f"PERFORMANCE_FINAL_ATTEMPT_NOT_PASS:{index + 1}")
    if decision.get("retry_eligible") is not False:
        raise EvidenceError("PERFORMANCE_RETRY_REMAINS_ELIGIBLE")
    scenarios = report.get("scenarios") or {}
    budgets = report.get("budgets") or {}
    policy = read_json(PERFORMANCE_POLICY)
    if budgets != policy.get("scenarios"):
        raise EvidenceError("PERFORMANCE_BUDGET_AUTHORITY_MISMATCH")
    if set(scenarios) != set(budgets):
        raise EvidenceError("PERFORMANCE_BUDGET_COVERAGE_MISMATCH")
    if recorded_failure:
        comparisons = same_environment.get("scenarios")
        if (
            not isinstance(comparisons, dict) or set(comparisons) != set(budgets)
            or any(not isinstance(row, dict) or row.get("status") not in {"PASS", "FAIL"}
                   for row in comparisons.values())
            or not any(row["status"] == "FAIL" for row in comparisons.values())
        ):
            raise EvidenceError("PERFORMANCE_OBSERVATION_COMPARISON_INCOMPLETE")
    relative_pass = report.get("relative_budget_pass") is True
    absolute_pass = report.get("absolute_budget_pass") is True
    if not uses_control and not absolute_pass:
        raise EvidenceError("PERFORMANCE_BUDGET_NOT_PASS")
    for name, metrics in scenarios.items():
        budget = budgets[name]
        samples = metrics.get("samples_ms")
        if (not isinstance(samples, list) or len(samples) < int(policy["minimum_sample_count"])
                or metrics.get("sample_count") != len(samples)):
            raise EvidenceError(f"PERFORMANCE_SAMPLE_COUNT:{name}")
        if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in samples):
            raise EvidenceError(f"PERFORMANCE_SAMPLE_INVALID:{name}")
        ordered = sorted(samples)
        observed = {"median_ms": ordered[len(ordered) // 2],
                    "p95_ms": ordered[math.ceil(len(ordered) * .95) - 1], "max_ms": ordered[-1]}
        if any(type(metrics.get(key)) not in (int, float) or metrics[key] != value for key, value in observed.items()):
            raise EvidenceError(f"PERFORMANCE_SUMMARY_MISMATCH:{name}")
        scenario_decision = (decision.get("scenario_decisions") or {}).get(name) or {}
        if not uses_control and scenario_decision.get("status") != "PASS":
            raise EvidenceError(f"PERFORMANCE_DECISION_NOT_PASS:{name}")
        if not uses_control:
            for metric in ("median_ms", "p95_ms", "max_ms"):
                if float(metrics.get(metric) or 0) > float(budget.get(metric) or 0):
                    raise EvidenceError(f"PERFORMANCE_BUDGET_EXCEEDED:{name}:{metric}")
    qualification = {}
    if uses_control:
        if evidence_dir is None or not control_sha or not session_id:
            raise EvidenceError("PERFORMANCE_CONTROL_IDENTITY_MISSING")
        replay_same_environment_performance(
            report, expected_sha,
            attempt_root=evidence_dir / "attempts",
            control_path=evidence_dir / "control/performance.json",
            control_sha=control_sha,
            session_id=session_id,
        )
        qualification = {
            "qualification_basis": "same_environment_control",
            "absolute_status": decision["absolute_status"],
            "control_sha": control_sha,
            "session_id": session_id,
        }
    return {
        "result": measured_status,
        **({"release_disposition": "known_issue", "reason": decision["reason"]} if recorded_failure else {}),
        "scenario_count": len(scenarios),
        "scenarios": scenarios,
        "absolute_budget_pass": absolute_pass,
        "relative_budget_pass": relative_pass,
        "relative_baseline_path": report.get("relative_baseline_path"),
        "decision": {
            "status": measured_status,
            **qualification,
            "attempt_count": len(attempts),
            "retry_count": int(decision.get("retry_count") or 0),
            "environment_fingerprint": (decision.get("environment") or {}).get("fingerprint"),
        },
    }


def validate_runtime(report: dict[str, Any], expected_sha: str) -> dict[str, Any]:
    require_sha(report, expected_sha, "delivery_hardening")
    runtime = report.get("runtime") or {}
    if report.get("pass") is not True:
        raise EvidenceError("DELIVERY_HARDENING_NOT_PASS")
    failures = {key: runtime.get(key) or [] for key in ("console", "pageerror", "unhandled", "http")}
    if any(failures.values()):
        raise EvidenceError("UNEXPECTED_BROWSER_RUNTIME_ERRORS")
    journeys = report.get("journeys") or {}
    if not journeys or any(value != "PASS" for value in journeys.values()):
        raise EvidenceError("CORE_JOURNEY_NOT_PASS")
    return {"result": "PASS", "journeys": journeys, "unexpected_errors": failures}


def validate_responsive(report: dict[str, Any], expected_sha: str) -> dict[str, Any]:
    require_sha(report, expected_sha, "responsive")
    pages = report.get("pages") or []
    if not pages:
        raise EvidenceError("RESPONSIVE_NOT_RUN")
    if int(report.get("horizontal_overflow") or 0) or any(row.get("pass") is not True for row in pages):
        raise EvidenceError("RESPONSIVE_NOT_PASS")
    return {
        "result": "PASS",
        "viewports": report.get("viewports") or [],
        "page_count": len(pages),
        "horizontal_overflow": 0,
    }


def validate_error_recovery(report: dict[str, Any], expected_sha: str) -> dict[str, Any]:
    require_sha(report, expected_sha, "error_recovery")
    required = ("network_retry", "conflict_refresh", "session_expired")
    if any(report.get(name) != "PASS" for name in required):
        raise EvidenceError("ERROR_RECOVERY_NOT_PASS")
    return {"result": "PASS", "journeys": {name: report[name] for name in required}}


def validate_static(report: dict[str, Any], expected_sha: str) -> dict[str, Any]:
    require_sha(report, expected_sha, "static")
    checks = report.get("checks") or {}
    if report.get("result") != "PASS" or not checks or any(row.get("result") != "PASS" for row in checks.values()):
        raise EvidenceError("FRONTEND_STATIC_GUARDS_NOT_PASS")
    return {"result": "PASS", "checks": checks}


def aggregate(evidence_root: Path, expected_sha: str) -> dict[str, Any]:
    paths = {
        "static": evidence_root / "frontend-release-audit/static.json",
        "navigation": evidence_root / "frontend-page-identity/navigation-report.json",
        "role_release_projection": evidence_root / "frontend-release-audit/role-release-projection.json",
        "delivery_hardening": evidence_root / "frontend-delivery-hardening/report.json",
        "accessibility": evidence_root / "frontend-delivery-hardening/accessibility.json",
        "performance": evidence_root / "frontend-delivery-hardening/performance.json",
        "responsive": evidence_root / "frontend-delivery-hardening/responsive.json",
        "error_recovery": evidence_root / "frontend-delivery-hardening/error-recovery.json",
    }
    validators = {
        "static": validate_static,
        "navigation": validate_navigation,
        "role_release_projection": validate_role_release_projection,
        "delivery_hardening": validate_runtime,
        "accessibility": validate_accessibility,
        "performance": validate_performance,
        "responsive": validate_responsive,
        "error_recovery": validate_error_recovery,
    }
    sections: dict[str, Any] = {}
    evidence: dict[str, Any] = {}
    failures: list[str] = []
    inconclusive_failures: list[str] = []
    missing_evidence: list[str] = []
    receipt_path = evidence_root / "frontend-release-audit/release-snapshot-receipt.json"
    snapshot_receipt: dict[str, Any] | None = None
    if receipt_path.exists():
        snapshot_receipt = read_json(receipt_path)
    for name, validator in validators.items():
        report: dict[str, Any] | None = None
        try:
            report = read_json(paths[name])
            if name == "role_release_projection":
                sections[name] = validator(report, expected_sha, snapshot_receipt)
            elif name == "performance":
                sections[name] = validator(
                    report, expected_sha,
                    evidence_dir=paths[name].parent,
                    control_sha=os.environ.get("DELIVERY_HARDENING_CONTROL_SHA", ""),
                    session_id=os.environ.get("DELIVERY_HARDENING_MEASUREMENT_SESSION_ID", ""),
                )
            else:
                sections[name] = validator(report, expected_sha)
            evidence[name] = {
                "path": str(paths[name].relative_to(ROOT)),
                "git_sha": report.get("git_sha"),
                "sha256": sha256(paths[name]),
            }
        except EvidenceError as exc:
            inconclusive = isinstance(exc, InconclusiveEvidenceError)
            sections[name] = {"result": "INCONCLUSIVE" if inconclusive else "FAIL", "reason": str(exc)}
            if name == "navigation" and report is not None:
                sections[name].update(
                    {
                        "source": report.get("source"),
                        "identity": report.get("identity"),
                        "roles": report.get("roles"),
                        "total": report.get("total"),
                    }
                )
            if name == "role_release_projection" and getattr(exc, "role_sections", None):
                sections[name]["roles"] = exc.role_sections
            if str(exc).startswith(("EVIDENCE_INVALID:", "EVIDENCE_NOT_OBJECT:")):
                missing_evidence.append(str(exc))
            if inconclusive:
                inconclusive_failures.append(str(exc))
            else:
                failures.append(str(exc))
    return {
        "schema_version": "frontend-release-audit/v2",
        "git_sha": expected_sha,
        "git_tree": git_value("rev-parse", "HEAD^{tree}"),
        "workflow": {
            "name": os.environ.get("GITHUB_WORKFLOW", "local"),
            "run_id": os.environ.get("GITHUB_RUN_ID", "local"),
            "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
            "event": os.environ.get("GITHUB_EVENT_NAME", "local"),
            "github_sha": os.environ.get("GITHUB_SHA", expected_sha),
            "checkout_sha": expected_sha,
            "pr_head_sha": os.environ.get("FRONTEND_RELEASE_PR_HEAD_SHA", ""),
        },
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "result": "FAIL" if failures else "INCONCLUSIVE" if inconclusive_failures else "PASS",
        "summary_exit_code": 2 if failures else 75 if inconclusive_failures else 0,
        "blocking_failures": failures,
        "inconclusive_failures": inconclusive_failures,
        "missing_evidence": missing_evidence,
        "required_sections": sorted(validators),
        "evidence": evidence,
        "sections": sections,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence-root", default="artifacts")
    parser.add_argument("--output", default="artifacts/frontend-release-audit/report.json")
    parser.add_argument("--sha", default="")
    parser.add_argument("--verify-known-performance-failure", action="store_true")
    args = parser.parse_args()
    expected_sha = args.sha or subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    if args.verify_known_performance_failure:
        directory = ROOT / args.evidence_root / "frontend-delivery-hardening"
        try:
            result = validate_performance(
                read_json(directory / "performance.json"), expected_sha,
                evidence_dir=directory,
                control_sha=os.environ.get("DELIVERY_HARDENING_CONTROL_SHA", ""),
                session_id=os.environ.get("DELIVERY_HARDENING_MEASUREMENT_SESSION_ID", ""),
            )
        except EvidenceError as exc:
            print(f"[frontend_release_audit] performance evidence rejected: {exc}", file=sys.stderr)
            return 2
        if result.get("release_disposition") != "known_issue":
            print("[frontend_release_audit] failed command has no verified budget deviation", file=sys.stderr)
            return 2
        print(f"[frontend_release_audit] measured performance=FAIL disposition=known_issue reason={result['reason']}")
        return 0
    try:
        report = aggregate(ROOT / args.evidence_root, expected_sha)
    except EvidenceError as exc:
        report = {
            "schema_version": "frontend-release-audit/v2",
            "git_sha": expected_sha,
            "git_tree": git_value("rev-parse", "HEAD^{tree}"),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "result": "FAIL",
            "blocking_failures": [str(exc)],
            "missing_evidence": [str(exc)],
            "sections": {},
        }
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[frontend_release_audit] {report['result']} evidence={output.relative_to(ROOT)}")
    return 0 if report["result"] == "PASS" else 75 if report["result"] == "INCONCLUSIVE" else 2


if __name__ == "__main__":
    sys.exit(main())
