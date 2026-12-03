#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
GATE = ROOT / "scripts/verify/frontend_performance_gate.sh"
BUDGET = ROOT / "config/frontend/release_performance_budgets_v1.json"


class FrontendPerformanceGateWrapperTest(unittest.TestCase):
    def run_gate(
        self,
        first_status: int,
        second_status: int,
        final_status: int = 0,
        control_path: str = "",
        retry_eligible: bool = False,
    ):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        bin_dir = root / "bin"
        bin_dir.mkdir()
        calls = root / "calls.log"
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
printf '{"attempt":%s}\\n' "$attempt" > "$artifacts/performance.json"
if [ "$attempt" = "1" ]; then exit "${GATE_FIRST_STATUS}"; fi
exit "${GATE_SECOND_STATUS}"
""",
            encoding="utf-8",
        )
        fake_node = bin_dir / "node"
        fake_node.write_text(
            """#!/usr/bin/env bash
set -eu
if [ "$2" = "should-retry" ]; then
  printf 'should-retry\\n' >> "${GATE_CALLS}"
  exit "${GATE_RETRY_STATUS}"
fi
shift
shift
output=""
control="false"
reports=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --output) output="$2"; shift 2 ;;
    --control) control="true"; shift 2 ;;
    --budget) shift 2 ;;
    *) reports+=("$1"); shift ;;
  esac
done
printf 'aggregate reports=%s control=%s\\n' "${#reports[@]}" "$control" >> "${GATE_CALLS}"
mkdir -p "$(dirname "$output")"
printf '{"result":"PASS"}\\n' > "$output"
exit "${GATE_FINAL_STATUS}"
""",
            encoding="utf-8",
        )
        for executable in (fake_make, fake_node):
            executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
        output_root = root / "artifacts"
        environment = dict(os.environ)
        environment.update(
            {
                "PATH": f"{bin_dir}:{environment['PATH']}",
                "ROOT_DIR": str(ROOT),
                "DELIVERY_HARDENING_BUDGET_JSON": str(BUDGET),
                "DELIVERY_HARDENING_ARTIFACTS_DIR": str(output_root),
                "DELIVERY_HARDENING_MEASUREMENT_SESSION_ID": "gate-test",
                "GATE_CALLS": str(calls),
                "GATE_FIRST_STATUS": str(first_status),
                "GATE_SECOND_STATUS": str(second_status),
                "GATE_FINAL_STATUS": str(final_status),
                "GATE_RETRY_STATUS": "0" if retry_eligible else "1",
                "DELIVERY_HARDENING_CONTROL_PERFORMANCE_JSON": control_path,
            }
        )
        result = subprocess.run(
            ["bash", str(GATE)],
            cwd=ROOT,
            env=environment,
            text=True,
            capture_output=True,
        )
        return result, calls.read_text(encoding="utf-8").splitlines(), output_root

    def test_inconclusive_first_attempt_gets_exactly_one_performance_retest(self):
        result, calls, output_root = self.run_gate(2, 0, 0, retry_eligible=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [
            "attempt=1",
            "should-retry",
            "attempt=2",
            "aggregate reports=2 control=false",
        ])
        self.assertEqual(
            json.loads((output_root / "performance.json").read_text(encoding="utf-8")),
            {"result": "PASS"},
        )
        self.assertTrue((output_root / "performance-probe.json").is_file())

    def test_definitive_failure_does_not_trigger_a_retest(self):
        result, calls, _output_root = self.run_gate(2, 0, 1, retry_eligible=False)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(calls, [
            "attempt=1",
            "should-retry",
            "aggregate reports=1 control=false",
        ])

    def test_control_path_is_passed_to_the_final_aggregator(self):
        control = str(ROOT / "docs/frontend_productization/frontend_delivery_performance_baseline_v1.json")
        result, calls, output_root = self.run_gate(0, 0, 0, control_path=control)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[-1], "aggregate reports=1 control=true")
        self.assertTrue((output_root / "performance.json").is_file())


if __name__ == "__main__":
    unittest.main()
