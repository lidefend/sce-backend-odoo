#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts/verify/frontend_performance_gate.sh"
BUDGET = ROOT / "config/frontend/release_performance_budgets_v1.json"
POLICY = json.loads(BUDGET.read_text(encoding="utf-8"))


def summary(samples: list[int]) -> dict:
    ordered = sorted(samples)
    return {
        "samples_ms": samples,
        "sample_count": len(samples),
        "median_ms": ordered[len(ordered) // 2],
        "p95_ms": ordered[math.ceil(len(ordered) * 0.95) - 1],
        "max_ms": ordered[-1],
        "slowest_ms": ordered[-1],
    }


def runtime_sample(index: int) -> dict:
    runner = {
        "cpu_models": ["CPU-A"],
        "cgroup_root_cpu_max": None,
        "load_average": [1, 1, 1],
    }
    return {
        "sample": {"index": index},
        "total_ms": index,
        "requests": [],
        "runner_diagnostics": {"before": runner, "after": runner},
    }


def report(
    status: str = "PASS",
    *,
    near_median: bool = False,
    omit: tuple[str, ...] = (),
    git_sha: str = "a" * 40,
) -> dict:
    scenarios = {}
    for name in POLICY["scenarios"]:
        if name in omit:
            continue
        samples = (
            [2947, 2942, 3205, 3004, 3006]
            if near_median and name == "login_to_interactive"
            else [min(1000, POLICY["scenarios"][name]["median_ms"] - 100)] * 5
        )
        scenarios[name] = summary(samples)
    return {
        "schema_version": "frontend-performance/v2",
        "git_sha": git_sha,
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
            "session_id": "gate-test",
            "protocol": "frontend-performance-protocol/v1",
        },
        "budgets": POLICY["scenarios"],
        "scenarios": scenarios,
        "runtime_samples": {
            "login_to_interactive": [runtime_sample(1)],
            "company_switch": [runtime_sample(2)],
        },
        "decision": {
            "status": status,
            "reason": (
                "MEASUREMENT_UNCERTAIN"
                if status == "INCONCLUSIVE"
                else "ALL_SCENARIOS_WITHIN_BUDGET"
                if status == "PASS"
                else "DEFINITIVE_BUDGET_REGRESSION"
            ),
        },
        "execution": {
            "measurement_completed": True,
            "probe_exit_code": 0 if status == "PASS" else 75 if status == "INCONCLUSIVE" else 1,
            "cleanup_exit_code": 0,
            "command_exit_code": 0 if status == "PASS" else 2,
        },
        "result": status,
    }


class FrontendPerformanceGateWrapperTest(unittest.TestCase):
    def run_gate(
        self,
        *,
        first_report: dict | None,
        first_status: int,
        second_report: dict | None = None,
        second_status: int = 0,
        first_execution: dict | None = None,
        second_execution: dict | None = None,
        control_path: str = "",
        session_id: str = "gate-test",
    ):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        calls = root / "calls.log"
        first_fixture = root / "first.json"
        second_fixture = root / "second.json"
        first_execution_fixture = root / "first-execution.json"
        second_execution_fixture = root / "second-execution.json"
        if first_report is not None:
            first_fixture.write_text(json.dumps(first_report), encoding="utf-8")
            first_execution_fixture.write_text(
                json.dumps(first_execution or self.execution_for(first_report)),
                encoding="utf-8",
            )
        if second_report is not None:
            second_fixture.write_text(json.dumps(second_report), encoding="utf-8")
            second_execution_fixture.write_text(
                json.dumps(second_execution or self.execution_for(second_report)),
                encoding="utf-8",
            )
        fake_make = bin_dir / "make"
        fake_make.write_text(
            """#!/usr/bin/env bash
set -eu
attempt=1
artifacts=""
for arg in "$@"; do
  case "$arg" in
    DELIVERY_HARDENING_PERF_ATTEMPT=*) attempt="${arg#*=}" ;;
    DELIVERY_HARDENING_ARTIFACTS_DIR=*) artifacts="${arg#*=}" ;;
  esac
done
printf 'attempt=%s\\n' "$attempt" >> "${GATE_CALLS}"
mkdir -p "$artifacts"
if [ "$attempt" = "1" ]; then
  status="${GATE_FIRST_STATUS}"
  fixture="${GATE_FIRST_REPORT}"
  execution="${GATE_FIRST_EXECUTION}"
else
  status="${GATE_SECOND_STATUS}"
  fixture="${GATE_SECOND_REPORT}"
  execution="${GATE_SECOND_EXECUTION}"
fi
if [ -n "$fixture" ] && [ -f "$fixture" ]; then
  cp "$fixture" "$artifacts/performance.json"
  cp "$execution" "$artifacts/attempt-execution.json"
fi
exit "$status"
""",
            encoding="utf-8",
        )
        fake_make.chmod(fake_make.stat().st_mode | stat.S_IXUSR)
        output_root = root / "artifacts"
        environment = dict(os.environ)
        environment.update(
            {
                "PATH": f"{bin_dir}:{environment['PATH']}",
                "ROOT_DIR": str(ROOT),
                "DELIVERY_HARDENING_BUDGET_JSON": str(BUDGET),
                "DELIVERY_HARDENING_ARTIFACTS_DIR": str(output_root),
                "DELIVERY_HARDENING_MEASUREMENT_SESSION_ID": session_id,
                "GATE_CALLS": str(calls),
                "GATE_FIRST_STATUS": str(first_status),
                "GATE_SECOND_STATUS": str(second_status),
                "GATE_FIRST_REPORT": str(first_fixture) if first_report is not None else "",
                "GATE_SECOND_REPORT": str(second_fixture) if second_report is not None else "",
                "GATE_FIRST_EXECUTION": str(first_execution_fixture),
                "GATE_SECOND_EXECUTION": str(second_execution_fixture),
                "DELIVERY_HARDENING_CONTROL_PERFORMANCE_JSON": control_path,
                "DELIVERY_HARDENING_CONTROL_SHA": "b" * 40,
            }
        )
        result = subprocess.run(
            ["bash", str(GATE)],
            cwd=ROOT,
            env=environment,
            text=True,
            capture_output=True,
        )
        output = output_root / "performance.json"
        output_value = json.loads(output.read_text(encoding="utf-8")) if output.is_file() else None
        return result, calls.read_text(encoding="utf-8").splitlines(), output_root, output_value

    @staticmethod
    def execution_for(report_value: dict) -> dict:
        return {
            "probe_exit_code": (
                0 if report_value["result"] == "PASS"
                else 75 if report_value["result"] == "INCONCLUSIVE"
                else 1
            ),
            "cleanup_exit_code": 0,
        }

    def test_complete_pass_runs_once(self):
        result, calls, output_root, output = self.run_gate(
            first_report=report(),
            first_status=0,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["attempt=1"])
        self.assertEqual(output["result"], "PASS")
        self.assertEqual(len(output["decision"]["attempts"]), 1)
        self.assertTrue((output_root / "performance-probe.json").is_file())

    def test_attempt_directory_is_safe_for_artifact_upload(self):
        result, calls, output_root, output = self.run_gate(
            first_report=report(),
            first_status=0,
            session_id="47165521429:1",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["attempt=1"])
        attempt_roots = sorted((output_root / "attempts").iterdir())
        self.assertEqual([path.name for path in attempt_roots], ["47165521429_1"])
        self.assertNotIn(":", str(attempt_roots[0]))
        self.assertEqual(output["result"], "PASS")

    def test_legal_median_inconclusive_gets_exactly_one_retest(self):
        result, calls, _output_root, output = self.run_gate(
            first_report=report("INCONCLUSIVE", near_median=True),
            first_status=2,
            second_report=report(),
            second_status=0,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["attempt=1", "attempt=2"])
        self.assertEqual(output["result"], "PASS")
        self.assertEqual(output["decision"]["retry_count"], 1)
        self.assertEqual(len(output["decision"]["attempts"]), 2)

    def test_command_failure_after_pass_report_cannot_be_aggregated_as_pass(self):
        result, calls, _output_root, output = self.run_gate(
            first_report=report(),
            first_status=23,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["attempt=1"])
        self.assertEqual(output["result"], "FAIL")
        self.assertEqual(output["decision"]["reason"], "PERFORMANCE_ATTEMPT_EXECUTION_FAILED")

    def test_failed_second_attempt_cannot_borrow_missing_scenario(self):
        result, calls, _output_root, output = self.run_gate(
            first_report=report("INCONCLUSIVE", near_median=True),
            first_status=2,
            second_report=report("FAIL", omit=("company_switch",)),
            second_status=2,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["attempt=1", "attempt=2"])
        self.assertEqual(output["result"], "FAIL")
        self.assertEqual(output["decision"]["attempts"][1]["decision"]["status"], "FAIL")

    def test_cleanup_failure_cannot_be_aggregated_as_pass(self):
        result, calls, _output_root, output = self.run_gate(
            first_report=report(),
            first_status=2,
            first_execution={"probe_exit_code": 0, "cleanup_exit_code": 9},
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(calls, ["attempt=1"])
        self.assertEqual(output["result"], "FAIL")

    def test_control_path_is_passed_to_the_final_aggregator(self):
        control = report(git_sha="b" * 40)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        control_path = Path(temporary.name) / "control.json"
        control_path.write_text(json.dumps(control), encoding="utf-8")
        result, calls, output_root, output = self.run_gate(
            first_report=report(),
            first_status=0,
            control_path=str(control_path),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["attempt=1"])
        self.assertTrue((output_root / "performance.json").is_file())
        self.assertEqual(output["same_environment_regression"]["status"], "PASS")

    def test_same_environment_control_can_qualify_a_hosted_candidate_absolute_failure(self):
        control = report(git_sha="b" * 40)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        control_path = Path(temporary.name) / "control.json"
        control_path.write_text(json.dumps(control), encoding="utf-8")
        result, calls, _output_root, output = self.run_gate(
            first_report=report("FAIL"),
            first_status=2,
            control_path=str(control_path),
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, ["attempt=1"])
        self.assertEqual(output["absolute_result"], "FAIL")
        self.assertEqual(output["result"], "PASS")
        self.assertEqual(output["decision"]["qualification_basis"], "same_environment_control")

    def test_control_evidence_with_same_candidate_sha_cannot_qualify(self):
        control = report(git_sha="a" * 40)
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        control_path = Path(temporary.name) / "control.json"
        control_path.write_text(json.dumps(control), encoding="utf-8")
        result, _calls, _output_root, output = self.run_gate(
            first_report=report("FAIL"),
            first_status=2,
            control_path=str(control_path),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(output["result"], "FAIL")
        self.assertEqual(output["decision"]["reason"], "CONTROL_PERFORMANCE_EVIDENCE_INVALID")


if __name__ == "__main__":
    unittest.main()
