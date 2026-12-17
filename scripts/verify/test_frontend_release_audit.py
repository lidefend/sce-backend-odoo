#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from frontend_release_audit import (
    EvidenceError,
    InconclusiveEvidenceError,
    RELEASE_POLICY,
    read_json,
    validate_accessibility,
    validate_navigation,
    validate_performance,
    validate_responsive,
    validate_error_recovery,
    validate_role_release_projection,
)

SHA = "a" * 40
ROOT = Path(__file__).resolve().parents[2]


class FrontendReleaseAuditFailClosedTest(unittest.TestCase):
    def test_missing_or_damaged_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with self.assertRaises(EvidenceError):
                read_json(root / "missing.json")
            damaged = root / "damaged.json"
            damaged.write_text("{", encoding="utf-8")
            with self.assertRaises(EvidenceError):
                read_json(damaged)

    def test_runtime_navigation_observation_requires_nonzero_unique_valid_identities(self):
        roles = ("finance", "project_a_member", "pm", "owner")
        base = {
            "git_sha": SHA,
            "total": {
                "result": "PASS",
                "actual_count": len(roles),
            },
            "roles": {
                role: {
                    "actual_count": 1,
                    "duplicate_leaf_keys": [],
                    "invalid_leaf_keys": [],
                    "result": "PASS",
                }
                for role in roles
            },
        }
        validate_navigation(base, SHA)
        for field in ("duplicate_leaf_keys", "invalid_leaf_keys"):
            report = json.loads(json.dumps(base))
            report["roles"]["finance"][field] = ["x"]
            with self.assertRaises(EvidenceError):
                validate_navigation(report, SHA)
        empty = json.loads(json.dumps(base))
        empty["roles"]["finance"].update(actual_count=0, result="FAIL")
        with self.assertRaises(EvidenceError):
            validate_navigation(empty, SHA)

    def test_accessibility_missing_serious_or_sha_mismatch_is_rejected(self):
        valid = {"git_sha": SHA, "result": "PASS", "critical": 0, "serious": 0, "scans": [{"page": "/"}]}
        validate_accessibility(valid, SHA)
        for report in (
            {**valid, "scans": []},
            {**valid, "serious": 1},
            {**valid, "git_sha": "b" * 40},
        ):
            with self.assertRaises(EvidenceError):
                validate_accessibility(report, SHA)

    @patch('frontend_release_audit.read_json', return_value={
        'minimum_sample_count': 5,
        'scenarios': {'home': {'median_ms': 20, 'p95_ms': 30, 'max_ms': 30}}})
    def test_performance_sample_and_budget_fail_closed(self, policy_read):
        metrics = {"samples_ms": [10, 10, 10, 20, 20], "sample_count": 5, "median_ms": 10, "p95_ms": 20, "max_ms": 20}
        budget = {"median_ms": 20, "p95_ms": 30, "max_ms": 30}
        valid = {
            "git_sha": SHA,
            "result": "PASS",
            "budget_source": "config.json",
            "scenarios": {"home": metrics},
            "budgets": {"home": budget},
            "absolute_budget_pass": True,
            "relative_budget_pass": False,
            "decision": {
                "status": "PASS",
                "retry_count": 0,
                "retry_eligible": False,
                "environment": {"fingerprint": "c" * 64},
                "attempts": [{
                    "execution": {"status": "completed", "valid": True},
                    "decision": {"status": "PASS", "reason": "ALL_SCENARIOS_WITHIN_BUDGET"},
                }],
                "scenario_decisions": {"home": {"status": "PASS"}},
            },
        }
        validate_performance(valid, SHA)
        for report in (
            {**valid, "scenarios": {"home": {**metrics, "sample_count": 4}}},
            {**valid, "scenarios": {"home": {**metrics, "p95_ms": 31}}},
            {**valid, "result": "NOT_RUN"},
            {**valid, "scenarios": {}, "budgets": {}},
            {**valid, "scenarios": {"home": {key: value for key, value in metrics.items() if key != "median_ms"}}},
            {**valid, "scenarios": {"home": {**metrics, "median_ms": float('nan')}}},
            {**valid, "budgets": {"home": {**budget, "median_ms": 99999}}},
            {**valid, "scenarios": {"home": {**metrics, "samples_ms": [1, 1, 1, 1, 1]}}},
            {**valid, "scenarios": {"home": {**metrics, "samples_ms": [10, 10, 10, 20, float('nan')]}}},
            {**valid, "scenarios": {"home": {**metrics, "samples_ms": None}}},
        ):
            with self.assertRaises(EvidenceError):
                validate_performance(report, SHA)

        relative = {
            **valid,
            "absolute_budget_pass": False,
            "relative_budget_pass": True,
            "scenarios": {
                "home": {
                    **metrics,
                    "median_ms": 21,
                    "p95_ms": 31,
                    "max_ms": 31,
                }
            },
            "metric_regression_percent": {
                "home": {"median_ms": 5.0, "p95_ms": -5.0, "max_ms": -5.0}
            },
        }
        with self.assertRaises(EvidenceError):
            validate_performance(relative, SHA)
        for metric in ("median_ms", "p95_ms", "max_ms"):
            regressed = json.loads(json.dumps(relative))
            regressed["metric_regression_percent"]["home"][metric] = 11.0
            with self.assertRaises(EvidenceError):
                validate_performance(regressed, SHA)

    @patch('frontend_release_audit.read_json', return_value={
        'minimum_sample_count': 5,
        'scenarios': {'home': {'median_ms': 20, 'p95_ms': 30, 'max_ms': 30}}})
    def test_performance_inconclusive_is_not_collapsed_into_failure(self, policy_read):
        report = {
            "git_sha": SHA,
            "result": "INCONCLUSIVE",
            "budget_source": "config.json",
            "decision": {"status": "INCONCLUSIVE", "reason": "MEDIAN_BUDGET_UNCERTAIN"},
        }
        with self.assertRaises(InconclusiveEvidenceError):
            validate_performance(report, SHA)

    def test_known_relative_regression_requires_replay_and_keeps_the_failed_result(self):
        reason = "SAME_ENVIRONMENT_MEDIAN_REGRESSION"
        budget = {"median_ms": 20, "p95_ms": 30, "max_ms": 30}
        report = {
            "git_sha": SHA, "result": "FAIL", "budget_source": "config.json",
            "scenarios": {"home": {**budget, "samples_ms": [20, 20, 20, 30, 30], "sample_count": 5}},
            "budgets": {"home": budget},
            "decision": {"status": "FAIL", "reason": reason, "qualification_basis": "same_environment_control",
                         "absolute_status": "PASS", "retry_eligible": False, "attempts": [{
                             "execution": {"status": "completed", "valid": True},
                             "decision": {"status": "PASS"},
                         }]},
            "same_environment_regression": {"status": "FAIL", "reason": reason,
                                            "scenarios": {"home": {"status": "FAIL"}}},
        }
        def policy(path):
            if path == RELEASE_POLICY:
                return {"performance_observation_reasons": [reason]}
            return {"minimum_sample_count": 5, "scenarios": {"home": budget}}
        with patch("frontend_release_audit.read_json", side_effect=policy), patch(
            "frontend_release_audit.replay_same_environment_performance",
        ) as replay:
            options = {"evidence_dir": Path("fixture"), "control_sha": "b" * 40, "session_id": "current"}
            result = validate_performance(report, SHA, **options)
            self.assertEqual((result["result"], result["release_disposition"]), ("FAIL", "known_issue"))
            replay.assert_called_once()
            replay.side_effect = EvidenceError("PERFORMANCE_CONTROL_REPLAY_MISMATCH")
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_CONTROL_REPLAY_MISMATCH"):
                validate_performance(report, SHA, **options)
            report["same_environment_regression"]["scenarios"]["home"]["status"] = "INCONCLUSIVE"
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_OBSERVATION_COMPARISON_INCOMPLETE"):
                validate_performance(report, SHA, **options)

    @patch('frontend_release_audit.read_json', return_value={
        'minimum_sample_count': 5,
        'scenarios': {'home': {'median_ms': 20, 'p95_ms': 30, 'max_ms': 30}}})
    def test_same_environment_regression_cannot_be_hidden_by_absolute_pass(self, policy_read):
        metrics = {
            "samples_ms": [10, 10, 10, 20, 20],
            "sample_count": 5,
            "median_ms": 10,
            "p95_ms": 20,
            "max_ms": 20,
        }
        report = {
            "git_sha": SHA,
            "result": "PASS",
            "budget_source": "config.json",
            "scenarios": {"home": metrics},
            "budgets": {"home": {"median_ms": 20, "p95_ms": 30, "max_ms": 30}},
            "absolute_budget_pass": True,
            "relative_budget_pass": True,
            "decision": {
                "status": "PASS",
                "retry_count": 0,
                "retry_eligible": False,
                "environment": {"fingerprint": "c" * 64},
                "attempts": [{
                    "execution": {"status": "completed", "valid": True},
                    "decision": {"status": "PASS", "reason": "ALL_SCENARIOS_WITHIN_BUDGET"},
                }],
                "scenario_decisions": {"home": {"status": "PASS"}},
            },
            "same_environment_regression": {"status": "FAIL", "reason": "REGRESSION"},
        }
        with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_SAME_ENVIRONMENT_REGRESSION"):
            validate_performance(report, SHA)
        report["same_environment_regression"] = {
            "status": "INCONCLUSIVE",
            "reason": "IDENTITY_NOT_PROVEN",
        }
        with self.assertRaises(InconclusiveEvidenceError):
            validate_performance(report, SHA)

    @patch('frontend_release_audit.read_json', return_value={
        'minimum_sample_count': 5,
        'scenarios': {'home': {'median_ms': 20, 'p95_ms': 30, 'max_ms': 30}}})
    def test_attempt_execution_failure_cannot_be_hidden_by_aggregate_pass(self, policy_read):
        metrics = {
            "samples_ms": [10, 10, 10, 20, 20],
            "sample_count": 5,
            "median_ms": 10,
            "p95_ms": 20,
            "max_ms": 20,
        }
        report = {
            "git_sha": SHA,
            "result": "PASS",
            "budget_source": "config.json",
            "scenarios": {"home": metrics},
            "budgets": {"home": {"median_ms": 20, "p95_ms": 30, "max_ms": 30}},
            "absolute_budget_pass": True,
            "relative_budget_pass": True,
            "decision": {
                "status": "PASS",
                "retry_count": 0,
                "retry_eligible": False,
                "environment": {"fingerprint": "c" * 64},
                "attempts": [{
                    "execution": {"status": "failed", "valid": False},
                    "decision": {"status": "PASS", "reason": "ALL_SCENARIOS_WITHIN_BUDGET"},
                }],
                "scenario_decisions": {"home": {"status": "PASS"}},
            },
        }
        with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_ATTEMPT_EXECUTION_INVALID"):
            validate_performance(report, SHA)

    def performance_attempt(self, near_scenario):
        policy = json.loads(
            (ROOT / "config/frontend/release_performance_budgets_v1.json").read_text(
                encoding="utf-8"
            )
        )

        def summary(samples):
            ordered = sorted(samples)
            return {
                "samples_ms": samples,
                "sample_count": len(samples),
                "median_ms": ordered[len(ordered) // 2],
                "p95_ms": ordered[-1],
                "max_ms": ordered[-1],
                "slowest_ms": ordered[-1],
            }

        runner = {
            "cpu_models": ["CPU-A"],
            "cgroup_root_cpu_max": None,
            "load_average": [1, 1, 1],
        }
        runtime = {
            "sample": {"index": 1},
            "total_ms": 1,
            "requests": [],
            "runner_diagnostics": {"before": runner, "after": runner},
        }

        samples = {
            name: [min(1000, budget["median_ms"] - 100)] * 5
            for name, budget in policy["scenarios"].items()
        }
        samples[near_scenario] = (
            [2947, 2942, 3205, 3004, 3006]
            if near_scenario == "login_to_interactive"
            else [1901, 1903, 2219, 2215, 2244]
        )
        return {
            "schema_version": "frontend-performance/v2",
            "git_sha": SHA,
            "generated_at": "2026-12-03T00:00:00Z",
            "environment": {
                "browser": "147.0.7727.15",
                "platform": "linux-x64",
                "database": "sc_frontend_acceptance",
                "base_url": "http://127.0.0.1:5175",
            },
            "measurement": {
                "attempt": 1,
                "maximum_attempts": 2,
                "session_id": "cross-layer",
                "protocol": "frontend-performance-protocol/v1",
            },
            "execution": {
                "measurement_completed": True,
                "probe_exit_code": 75,
                "cleanup_exit_code": 0,
                "command_exit_code": 2,
            },
            "budgets": policy["scenarios"],
            "budget_source": "config/frontend/release_performance_budgets_v1.json",
            "scenarios": {
                name: summary(values)
                for name, values in samples.items()
            },
            "runtime_samples": {
                "login_to_interactive": [runtime],
                "company_switch": [runtime],
            },
            "decision": {
                "status": "INCONCLUSIVE",
                "reason": "MEASUREMENT_UNCERTAIN",
            },
            "result": "INCONCLUSIVE",
            "relative_budget_pass": True,
        }


    def test_two_complete_inconclusive_batches_pass_after_real_aggregation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "first.json"
            second = root / "second.json"
            output = root / "performance.json"
            first.write_text(
                json.dumps(self.performance_attempt("login_to_interactive")),
                encoding="utf-8",
            )
            second.write_text(
                json.dumps(self.performance_attempt("company_switch")),
                encoding="utf-8",
            )
            subprocess.run(
                [
                    "node",
                    "scripts/verify/frontend_performance_decision.mjs",
                    "aggregate",
                    "--budget",
                    "config/frontend/release_performance_budgets_v1.json",
                    "--output",
                    str(output),
                    str(first),
                    str(second),
                ],
                cwd=ROOT,
                check=True,
            )
            aggregate = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(aggregate["result"], "PASS")
            self.assertEqual(
                [row["decision"]["status"] for row in aggregate["decision"]["attempts"]],
                ["INCONCLUSIVE", "INCONCLUSIVE"],
            )
            validate_performance(aggregate, SHA)

    def test_hosted_qualification_replays_original_attempt_and_control(self):
        candidate = self.performance_attempt("login_to_interactive")
        candidate["decision"] = {"status": "FAIL", "reason": "DEFINITIVE_BUDGET_REGRESSION"}
        candidate["scenarios"]["login_to_interactive"] = {
            "samples_ms": [6000] * 5, "sample_count": 5, "median_ms": 6000,
            "p95_ms": 6000, "max_ms": 6000, "slowest_ms": 6000,
        }
        candidate.update(result="FAIL", execution={
            "measurement_completed": True,
            "probe_exit_code": 1,
            "cleanup_exit_code": 0,
            "command_exit_code": 2,
        })
        control_sha = "b" * 40
        control = {**candidate, "git_sha": control_sha}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            attempt = root / "attempts/cross-layer/attempt-1/performance.json"
            control_path = root / "control/performance.json"
            output = root / "performance.json"
            for path, report in ((attempt, candidate), (control_path, control)):
                path.parent.mkdir(parents=True)
                path.write_text(json.dumps(report), encoding="utf-8")
            def produce(*attempts):
                subprocess.run([
                    "node", "scripts/verify/frontend_performance_decision.mjs", "aggregate",
                    "--budget", "config/frontend/release_performance_budgets_v1.json",
                    "--output", str(output), "--control", str(control_path),
                    "--control-sha", control_sha, *(str(path) for path in attempts),
                ], cwd=ROOT, check=True)
                return read_json(output)

            report = produce(attempt)
            args = {"evidence_dir": root, "control_sha": control_sha, "session_id": "cross-layer"}
            result = validate_performance(report, SHA, **args)
            self.assertFalse(result["absolute_budget_pass"])
            self.assertEqual(result["decision"]["absolute_status"], "FAIL")
            self.assertEqual(result["decision"]["control_sha"], control_sha)

            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_CONTROL_IDENTITY_MISSING"):
                validate_performance(report, SHA)
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_CONTROL_REPLAY_MISMATCH"):
                validate_performance(report, SHA, **{**args, "control_sha": "c" * 40})
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_CONTROL_REPLAY_MISMATCH"):
                validate_performance({**report, "same_environment_regression": {"status": "PASS"}}, SHA, **args)

            incomplete = {key: value for key, value in candidate.items() if key != "decision"}
            attempt.write_text(json.dumps(incomplete), encoding="utf-8")
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_CONTROL_NON_BUDGET_FAILURE"):
                validate_performance(produce(attempt), SHA, **args)
            attempt.write_text(json.dumps(candidate), encoding="utf-8")

            control["scenarios"]["login_to_interactive"]["samples_ms"] = [1000] * 5
            control_path.write_text(json.dumps(control), encoding="utf-8")
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_CONTROL_REPLAY_MISMATCH"):
                validate_performance(report, SHA, **args)
            attempt.unlink()
            with self.assertRaisesRegex(EvidenceError, "EVIDENCE_INVALID"):
                validate_performance(report, SHA, **args)

            first = self.performance_attempt("login_to_interactive")
            second = {**candidate, "measurement": {**candidate["measurement"], "attempt": 2}}
            second_attempt = root / "attempts/cross-layer/attempt-2/performance.json"
            second_attempt.parent.mkdir()
            for path, payload in (
                (attempt, first), (second_attempt, second), (control_path, {**first, "git_sha": control_sha}),
            ):
                path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaisesRegex(EvidenceError, "PERFORMANCE_FINAL_ATTEMPT_NOT_PASS"):
                validate_performance(produce(attempt, second_attempt), SHA, **args)

            second = self.performance_attempt("company_switch")
            second["measurement"]["attempt"] = 2
            second_attempt.write_text(json.dumps(second), encoding="utf-8")
            control = {**first, "git_sha": control_sha, "scenarios": {
                name: {"samples_ms": metrics["samples_ms"] + second["scenarios"][name]["samples_ms"]}
                for name, metrics in first["scenarios"].items()
            }}
            control_path.write_text(json.dumps(control), encoding="utf-8")
            combined = validate_performance(produce(attempt, second_attempt), SHA, **args)
            self.assertEqual(combined["decision"]["attempt_count"], 2)

    def test_responsive_and_error_recovery_fail_closed(self):
        responsive = {
            "git_sha": SHA,
            "pages": [{"name": "home", "pass": True}],
            "viewports": [{"width": 390, "height": 844}],
            "horizontal_overflow": 0,
        }
        validate_responsive(responsive, SHA)
        with self.assertRaises(EvidenceError):
            validate_responsive({**responsive, "pages": []}, SHA)
        with self.assertRaises(EvidenceError):
            validate_responsive({**responsive, "horizontal_overflow": 1}, SHA)

        recovery = {
            "git_sha": SHA,
            "network_retry": "PASS",
            "conflict_refresh": "PASS",
            "session_expired": "PASS",
        }
        validate_error_recovery(recovery, SHA)
        with self.assertRaises(EvidenceError):
            validate_error_recovery({**recovery, "session_expired": "NOT_RUN"}, SHA)


class RoleReleaseProjectionValidatorTest(unittest.TestCase):
    SUBJECTS = {
        "finance": ("fixture_role_finance", "finance"),
        "project_a_member": ("fixture_role_project_a_member", "project_member"),
        "pm": ("fixture_role_pm", "pm"),
        "owner": ("fixture_role_owner", "owner"),
    }
    RECEIPT = {
        "git_sha": SHA,
        "run_id": "test-managed-run",
        "run_attempt": "7",
        "receipt": {
            "database": "sc_frontend_acceptance",
            "snapshot_id": 3,
            "fingerprint": "12e8edf300b58ea9d82fff9525677c8467453445c5228f780c75fc5840ab9b1f",
            "version": f"frontend-audit-{SHA[:12]}",
            "source_revision": SHA,
        },
    }

    def setUp(self):
        env_patch = patch.dict(
            os.environ,
            {
                "SC_ACCEPTANCE_RUN_ID": "test-managed-run",
                "GITHUB_RUN_ID": "42191333658",
                "GITHUB_RUN_ATTEMPT": "7",
            },
            clear=False,
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def _report(self, mutate=None, scope_status="VERIFIED"):
        role_identities = {
            role: [
                f"module.menu_{role}_a|module.action_{role}_a|model.{role}",
                f"module.menu_{role}_b|module.action_{role}_b|model.{role}",
            ]
            for role in self.SUBJECTS
        }
        roles = {
            role: {
                "login": self.SUBJECTS[role][0],
                "role_code": self.SUBJECTS[role][1],
                "p0": {"primary_home_identities": list(role_identities[role]), "error": None},
            }
            for role in self.SUBJECTS
        }
        report = {
            "git_sha": SHA,
            "db": "sc_frontend_acceptance",
            "scope_status": scope_status,
            "run_id": os.environ.get("SC_ACCEPTANCE_RUN_ID")
            or os.environ.get("GITHUB_RUN_ID", "local"),
            "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
            "release_snapshot": {
                "database": "sc_frontend_acceptance",
                "snapshot_id": 3,
                "fingerprint": "12e8edf300b58ea9d82fff9525677c8467453445c5228f780c75fc5840ab9b1f",
                "version": f"frontend-audit-{SHA[:12]}",
            },
            "roles": roles,
        }
        if mutate:
            mutate(report, role_identities)
        return report

    def _validate(self, report):
        return validate_role_release_projection(report, SHA, self.RECEIPT)

    def test_matching_identities_pass(self):
        self._validate(self._report())

    def test_matching_identities_with_unverified_scope_still_fail(self):
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(scope_status="NOT_VERIFIED"))
        self.assertIn("ROLE_RELEASE_PROJECTION_SCOPE_MISMATCH", str(ctx.exception))

    def test_missing_or_misspelled_scope_still_fail(self):
        for scope in (None, "VERIFYED", "not-verified"):
            report = self._report()
            report["scope_status"] = scope
            with self.assertRaises(EvidenceError) as ctx:
                self._validate(report)
            self.assertIn("ROLE_RELEASE_PROJECTION_SCOPE_MISMATCH", str(ctx.exception))

    def test_stale_run_attempt_rejected(self):
        def mutate(report, _manifest):
            report["run_attempt"] = "1"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_RUN_ATTEMPT_MISMATCH", str(ctx.exception))

    def test_stale_run_id_rejected(self):
        def mutate(report, _manifest):
            report["run_id"] = "test-managed-run-other"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_RUN_ID_MISMATCH", str(ctx.exception))

    def test_stale_snapshot_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"]["version"] = "frontend-audit-000000000000"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_VERSION_MISMATCH", str(ctx.exception))

    def test_stale_snapshot_fingerprint_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"]["fingerprint"] = "0" * 64
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_FINGERPRINT_MISMATCH", str(ctx.exception))

    def test_invalid_snapshot_id_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"]["snapshot_id"] = "abc"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_ID_INVALID", str(ctx.exception))

    def test_missing_receipt_rejected(self):
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, None)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_MISSING", str(ctx.exception))

    def test_receipt_missing_fingerprint_rejected(self):
        receipt = json.loads(json.dumps(self.RECEIPT))
        del receipt["receipt"]["fingerprint"]
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, receipt)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_FINGERPRINT_MISSING", str(ctx.exception))

    def test_receipt_sha_mismatch_rejected(self):
        receipt = json.loads(json.dumps(self.RECEIPT))
        receipt["git_sha"] = "b" * 40
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, receipt)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_SHA_MISMATCH", str(ctx.exception))

    def test_receipt_stale_source_revision_rejected(self):
        receipt = json.loads(json.dumps(self.RECEIPT))
        receipt["receipt"]["source_revision"] = "c" * 40
        receipt["receipt"]["version"] = "frontend-audit-cccccccccccc"
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, receipt)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_SOURCE_REVISION_MISMATCH", str(ctx.exception))

    def test_receipt_run_id_mismatch_rejected(self):
        receipt = json.loads(json.dumps(self.RECEIPT))
        receipt["run_id"] = "other-managed-run"
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, receipt)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_RUN_ID_MISMATCH", str(ctx.exception))

    def test_receipt_not_object_rejected(self):
        receipt = {"git_sha": SHA, "run_id": "test-managed-run", "run_attempt": "7", "receipt": 42}
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, receipt)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_NOT_OBJECT", str(ctx.exception))

    def test_snapshot_id_boolean_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"]["snapshot_id"] = True
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_ID_INVALID", str(ctx.exception))

    def test_receipt_snapshot_id_float_rejected(self):
        receipt = json.loads(json.dumps(self.RECEIPT))
        receipt["receipt"]["snapshot_id"] = 3.5
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), SHA, receipt)
        self.assertIn("ROLE_RELEASE_PROJECTION_RECEIPT_SNAPSHOT_ID_INVALID", str(ctx.exception))

    def test_collection_snapshot_id_float_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"]["snapshot_id"] = 3.5
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_ID_INVALID", str(ctx.exception))

    def test_collection_snapshot_id_string_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"]["snapshot_id"] = "3"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_ID_INVALID", str(ctx.exception))

    def test_collection_snapshot_not_object_rejected(self):
        def mutate(report, _manifest):
            report["release_snapshot"] = [1]
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_SNAPSHOT_NOT_OBJECT", str(ctx.exception))

    def test_same_count_duplicate_identity_rejected(self):
        def mutate(report, _identities):
            identities = report["roles"]["pm"]["p0"]["primary_home_identities"]
            identities[1] = identities[0]
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_IDENTITY_MISMATCH", str(ctx.exception))

    def test_same_entries_wrong_role_rejected(self):
        def mutate(report, _manifest):
            report["roles"]["pm"]["role_code"] = "finance"
            report["roles"]["pm"]["login"] = "fixture_role_finance"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_IDENTITY_MISMATCH", str(ctx.exception))
        self.assertIn("subject_identity_mismatch", str(ctx.exception))

    def test_wrong_database_rejected(self):
        def mutate(report, _manifest):
            report["db"] = "sc_frontend_acceptance_candidate"
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_DB_MISMATCH", str(ctx.exception))

    def test_scope_not_verified_keeps_all_role_diagnostics(self):
        def mutate(report, _identities):
            for role in report["roles"]:
                report["roles"][role]["p0"]["primary_home_identities"] = [
                    "smart_construction_core.menu_sc_workspace_home||"
                ]
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate, scope_status="NOT_VERIFIED"))
        text = str(ctx.exception)
        self.assertIn("ROLE_RELEASE_PROJECTION_SCOPE_MISMATCH", text)
        for role in self.SUBJECTS:
            self.assertIn(f'"{role}"', text)

    def test_missing_role_rejected(self):
        def mutate(report, _manifest):
            report["roles"].pop("owner")
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_ROLE_SET_MISMATCH", str(ctx.exception))

    def test_sha_mismatch_rejected(self):
        with self.assertRaises(EvidenceError) as ctx:
            validate_role_release_projection(self._report(), "b" * 40)
        self.assertIn("EVIDENCE_SHA_MISMATCH", str(ctx.exception))

    def test_duplicate_identity_rejected(self):
        def mutate(report, _manifest):
            identities = report["roles"]["finance"]["p0"]["primary_home_identities"]
            identities.append(identities[0])
        with self.assertRaises(EvidenceError) as ctx:
            self._validate(self._report(mutate))
        self.assertIn("ROLE_RELEASE_PROJECTION_IDENTITY_MISMATCH", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
