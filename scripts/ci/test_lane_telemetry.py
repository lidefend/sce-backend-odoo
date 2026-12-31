#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("lane_telemetry", ROOT / "scripts/ci/lane_telemetry.py")
assert SPEC and SPEC.loader
telemetry = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(telemetry)
LANE_SPEC = importlib.util.spec_from_file_location(
    "local_iteration_lane",
    ROOT / "scripts/ops/local_iteration_lane.py",
)
assert LANE_SPEC and LANE_SPEC.loader
local_iteration_lane = importlib.util.module_from_spec(LANE_SPEC)
LANE_SPEC.loader.exec_module(local_iteration_lane)


class LaneTelemetryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / "tracked.txt").write_text("baseline\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.root), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.root), "-c", "user.name=Codex Test",
             "-c", "user.email=codex-test@example.invalid", "commit", "-q", "-m", "fixture"],
            check=True,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _record(self, **overrides):
        kwargs = {
            "lane": "local.iteration",
            "entrypoint": "ci.local.iteration",
            "status": "passed",
            "duration_seconds": 1.5,
        }
        kwargs.update(overrides)
        return telemetry.record(self.root, **kwargs)

    def _start_wrapper_child(
        self,
        *,
        receipt_line: str = "",
        exit_after_ready: int | None = None,
    ) -> tuple[subprocess.Popen, int]:
        pid_file = self.root / ".runtime/child.pid"
        pid_file.parent.mkdir(parents=True, exist_ok=True)
        action = (
            f"raise SystemExit({exit_after_ready})"
            if exit_after_ready is not None
            else "time.sleep(60)"
        )
        script = (
            "import os, pathlib, time\n"
            f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid()))\n"
            + (
                f"print({receipt_line!r}, flush=True)\n"
                if receipt_line
                else ""
            )
            + f"{action}\n"
        )
        process = subprocess.Popen(
            [
                sys.executable,
                str(ROOT / "scripts/ops/local_iteration_lane.py"),
                "ci.local.iteration",
                "--",
                sys.executable,
                "-c",
                script,
            ],
            cwd=self.root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + 5
        while not pid_file.is_file() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(pid_file.is_file(), "child did not start")
        return process, int(pid_file.read_text(encoding="utf-8"))

    def _assert_process_gone(self, pid: int) -> None:
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.02)
        self.fail(f"child process {pid} was not reaped")

    def test_valid_record_round_trips(self) -> None:
        payload = self._record()
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["lane"], "local.iteration")
        self.assertEqual(records[0]["status"], "passed")
        self.assertEqual(records[0]["degraded"], [])
        self.assertIsNone(records[0]["failure_owner"])
        self.assertFalse(records[0]["worktree_dirty"])
        self.assertEqual(records[0]["head"], payload["head"])

    def test_optional_receipt_must_be_repository_relative_json(self) -> None:
        payload = self._record(
            receipt=".runtime/frontend-dev-validation/executions/run/receipt.json",
        )
        self.assertEqual(
            payload["receipt"],
            ".runtime/frontend-dev-validation/executions/run/receipt.json",
        )
        with self.assertRaisesRegex(telemetry.TelemetryError, "receipt must be"):
            self._record(receipt="/tmp/receipt.json")
        with self.assertRaisesRegex(telemetry.TelemetryError, "receipt must be"):
            self._record(receipt="../receipt.json")

    def test_optional_timing_is_bounded_and_numeric(self) -> None:
        payload = self._record(timing={
            "incremental_executor_seconds": 4.5,
            "outside_incremental_executor_seconds": 0.25,
            "target_interval_union_seconds": 3.75,
        })
        self.assertEqual(
            payload["timing"]["outside_incremental_executor_seconds"],
            0.25,
        )
        with self.assertRaisesRegex(telemetry.TelemetryError, "declared timing"):
            self._record(timing={"unexpected": 1.0})
        with self.assertRaisesRegex(telemetry.TelemetryError, "non-negative"):
            self._record(timing={"incremental_executor_seconds": -1.0})

    def test_unknown_lane_is_refused(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "unknown lane"):
            self._record(lane="local.imaginary")

    def test_entrypoint_must_belong_to_the_declared_lane(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "is not owned by lane"):
            self._record(entrypoint="ci.local.quick.run")

    def test_failed_run_needs_a_declared_failure_owner(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "needs one declared failure owner"):
            self._record(status="failed")
        with self.assertRaisesRegex(telemetry.TelemetryError, "needs one declared failure owner"):
            self._record(status="failed", failure_owner="because")

    def test_passing_run_must_not_carry_a_failure_owner(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "only a failed run may carry"):
            self._record(failure_owner="environment_defect")

    def test_unfinished_run_may_carry_a_declared_owner_and_stays_in_the_store(self) -> None:
        self._record(status="not_run", failure_owner="validation_tool_defect")
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual([record["status"] for record in records], ["not_run"])
        self.assertEqual(records[0]["failure_owner"], "validation_tool_defect")

    def test_unfinished_run_refuses_an_undeclared_owner(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "unknown failure owner"):
            self._record(status="not_run", failure_owner="vibes")

    def test_unknown_degraded_reason_is_refused(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "declared reasons"):
            self._record(degraded=("it_felt_slow",))

    def test_negative_duration_is_refused(self) -> None:
        with self.assertRaisesRegex(telemetry.TelemetryError, "non-negative"):
            self._record(duration_seconds=-1)

    def test_tampered_line_is_an_integrity_failure(self) -> None:
        self._record()
        path = telemetry.lane_path(self.root, "local.iteration")
        with path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({"lane": "local.iteration"}) + "\n")
        records, failures = telemetry.load(self.root)
        self.assertEqual(len(records), 1)
        self.assertEqual(len(failures), 1)
        summary = telemetry.summarise(self.root)
        self.assertGreater(summary["integrity_failure_rate"], 0)
        self.assertEqual(telemetry.check(self.root), 2)

    def test_record_filed_under_the_wrong_lane_is_an_integrity_failure(self) -> None:
        self._record()
        source = telemetry.lane_path(self.root, "local.iteration")
        target = telemetry.lane_path(self.root, "local.quick")
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        _records, failures = telemetry.load(self.root)
        self.assertTrue(any("filed under lane" in failure for failure in failures))

    def test_rates_aggregate_per_lane(self) -> None:
        self._record(duration_seconds=10.0)
        self._record(duration_seconds=20.0, degraded=("full_scan_fallback",))
        self._record(status="failed", duration_seconds=30.0, failure_owner="validation_tool_defect")
        stats = telemetry.summarise(self.root)["lanes"]["local.iteration"]
        self.assertEqual(stats["runs"], 3)
        self.assertEqual(stats["by_status"], {"failed": 1, "passed": 2})
        self.assertEqual(stats["pass_rate"], round(2 / 3, 4))
        self.assertEqual(stats["degraded_rate"], round(1 / 3, 4))
        self.assertEqual(stats["degraded_by_reason"], {"full_scan_fallback": 1})
        self.assertEqual(stats["failure_owners"], {"validation_tool_defect": 1})
        self.assertEqual(stats["duration_seconds"]["p50"], 20.0)
        self.assertEqual(stats["duration_seconds"]["max"], 30.0)

    def test_untouched_lanes_report_no_data_not_a_rate(self) -> None:
        self._record()
        summary = telemetry.summarise(self.root)
        self.assertEqual(summary["lanes"]["remote.frontend.full"]["runs"], 0)
        self.assertEqual(summary["lanes"]["remote.frontend.full"]["pass_rate"], 0.0)
        self.assertEqual(telemetry.check(self.root), 0)

    def test_summary_can_group_by_version(self) -> None:
        self._record()
        self._record(status="failed", duration_seconds=5.0, failure_owner="product_defect")
        by_head = telemetry.summarise(self.root, by_head=True)["by_head"]
        self.assertEqual(len(by_head), 1)
        version = next(iter(by_head.values()))
        self.assertEqual(version["lanes"]["local.iteration"]["runs"], 2)
        self.assertFalse(version["worktree_dirty"])

    def test_declared_lane_names_come_from_the_coverage_audit(self) -> None:
        # Every currently declared lane must appear, with its actual owners.
        # This must evolve with the authoritative lane catalog, not a copied list.
        summary = telemetry.summarise(self.root)
        self.assertEqual(set(summary["lanes"]), set(telemetry.lanes.LANES))
        for lane, entrypoints in telemetry.lanes.LANES.items():
            self.assertEqual(telemetry.owned_entrypoints(lane), list(entrypoints))
        self.assertIn("ci.local.quick", telemetry.owned_entrypoints("local.quick"))

    def test_local_iteration_wrapper_records_full_run_outcome(self) -> None:
        output = io.StringIO()

        returncode = local_iteration_lane.run(
            self.root,
            [sys.executable, "-c", "print('child-pass')"],
            output_stream=output,
        )

        self.assertEqual(returncode, 0)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["entrypoint"], "ci.local.iteration")
        self.assertEqual(records[0]["status"], "passed")
        self.assertIsNone(records[0]["failure_owner"])
        self.assertGreaterEqual(records[0]["duration_seconds"], 0)
        self.assertIn("child-pass", output.getvalue())

    def test_local_iteration_failure_uses_receipt_owner(self) -> None:
        receipt = (
            self.root
            / ".runtime/frontend-dev-validation/executions/fixture/receipt.json"
        )
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps({
            "status": "failed",
            "deliveryCost": {
                "failureOwner": "product_defect",
                "wallSeconds": 0.2,
                "targetExecution": {"intervalUnionSeconds": 0.1},
            },
        }), encoding="utf-8")
        command = (
            "print('[local.incremental] FAILED reason=target "
            "receipt=.runtime/frontend-dev-validation/executions/fixture/receipt.json');"
            "raise SystemExit(1)"
        )

        returncode = local_iteration_lane.run(
            self.root,
            [sys.executable, "-c", command],
            output_stream=io.StringIO(),
        )

        self.assertEqual(returncode, 1)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(records[0]["status"], "failed")
        self.assertEqual(records[0]["failure_owner"], "product_defect")
        self.assertEqual(
            records[0]["receipt"],
            ".runtime/frontend-dev-validation/executions/fixture/receipt.json",
        )
        self.assertEqual(
            records[0]["timing"]["target_interval_union_seconds"],
            0.1,
        )

    def test_local_iteration_failure_without_receipt_is_tool_defect(self) -> None:
        returncode = local_iteration_lane.run(
            self.root,
            [sys.executable, "-c", "raise SystemExit(2)"],
            output_stream=io.StringIO(),
        )

        self.assertEqual(returncode, 2)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(records[0]["status"], "failed")
        self.assertEqual(records[0]["failure_owner"], "validation_tool_defect")

    def test_telemetry_failure_does_not_change_validation_result(self) -> None:
        output = io.StringIO()
        with mock.patch.object(
            local_iteration_lane.lane_telemetry,
            "record",
            side_effect=telemetry.TelemetryError("evidence store unavailable"),
        ):
            returncode = local_iteration_lane.run(
                self.root,
                [sys.executable, "-c", "print('validation-pass')"],
                output_stream=output,
            )

        self.assertEqual(returncode, 0)
        self.assertIn("WARN telemetry not recorded", output.getvalue())

    def test_wrapper_forwards_sigint_and_reaps_child(self) -> None:
        process, child_pid = self._start_wrapper_child()
        try:
            process.send_signal(signal.SIGINT)
            process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
                self.fail("wrapper did not exit after SIGINT")

        self.assertEqual(process.returncode, 130)
        self._assert_process_gone(child_pid)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(records[-1]["status"], "cancelled")
        self.assertIsNone(records[-1]["failure_owner"])

    def test_wrapper_forwards_sigterm_and_links_partial_receipt(self) -> None:
        receipt = (
            self.root
            / ".runtime/frontend-dev-validation/executions/cancelled/receipt.json"
        )
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps({
            "status": "interrupted",
            "deliveryCost": {
                "wallSeconds": 0.1,
                "targetExecution": {"intervalUnionSeconds": 0.05},
            },
        }), encoding="utf-8")
        relative_receipt = receipt.relative_to(self.root).as_posix()
        process, child_pid = self._start_wrapper_child(
            receipt_line=(
                "[local.incremental] INTERRUPTED "
                f"receipt={relative_receipt}"
            ),
        )
        try:
            process.send_signal(signal.SIGTERM)
            process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
                self.fail("wrapper did not exit after SIGTERM")

        self.assertEqual(process.returncode, 143)
        self._assert_process_gone(child_pid)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(records[-1]["status"], "cancelled")
        self.assertIsNone(records[-1]["failure_owner"])
        self.assertEqual(records[-1]["receipt"], relative_receipt)
        self.assertIn("timing", records[-1])

    def test_external_sigterm_on_child_is_cancelled_and_reaped(self) -> None:
        process, child_pid = self._start_wrapper_child()
        try:
            os.kill(child_pid, signal.SIGTERM)
            process.communicate(timeout=10)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
                self.fail("wrapper did not exit after child SIGTERM")

        self.assertEqual(process.returncode, 143)
        self._assert_process_gone(child_pid)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(records[-1]["status"], "cancelled")
        self.assertIsNone(records[-1]["failure_owner"])

    def test_abnormal_child_exit_is_failed_and_reaped(self) -> None:
        process, child_pid = self._start_wrapper_child(exit_after_ready=7)
        process.communicate(timeout=10)

        self.assertEqual(process.returncode, 7)
        self._assert_process_gone(child_pid)
        records, failures = telemetry.load(self.root)
        self.assertEqual(failures, [])
        self.assertEqual(records[-1]["status"], "failed")
        self.assertEqual(
            records[-1]["failure_owner"],
            "validation_tool_defect",
        )


if __name__ == "__main__":
    unittest.main()
