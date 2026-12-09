#!/usr/bin/env python3
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ci/frontend_performance_control_checkout.sh"
HARNESS = "scripts/common/frontend_release_ci_identity.sh"


class FrontendPerformanceControlCheckoutTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name) / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.name", "synthetic")
        self.git("config", "user.email", "synthetic@example.test")
        harness = self.repo / HARNESS
        harness.parent.mkdir(parents=True)
        harness.write_text("#!/usr/bin/env bash\n# base harness\n", encoding="utf-8")
        harness.chmod(0o755)
        self.git("add", HARNESS)
        self.git("commit", "-qm", "base")
        self.control = self.git("rev-parse", "HEAD").stdout.strip()
        harness.write_text((ROOT / HARNESS).read_text(encoding="utf-8"), encoding="utf-8")
        harness.chmod(0o755)
        self.git("add", HARNESS)
        self.git("commit", "-qm", "candidate")
        self.candidate = self.git("rev-parse", "HEAD").stdout.strip()

    def git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", "-C", str(self.repo), *args],
            check=True,
            text=True,
            capture_output=True,
        )

    def run_control(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), *args],
            cwd=self.repo,
            env={"SC_PERFORMANCE_CONTROL_ROOT": str(self.repo)},
            text=True,
            capture_output=True,
        )

    def assert_head(self, expected: str) -> None:
        self.assertEqual(self.git("rev-parse", "HEAD").stdout.strip(), expected)

    def test_prepare_keeps_base_source_and_installs_candidate_harness(self) -> None:
        result = self.run_control("prepare", self.candidate, self.control)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_head(self.control)
        installed = self.git("hash-object", str(self.repo / HARNESS)).stdout.strip()
        expected = self.git("rev-parse", f"{self.candidate}:{HARNESS}").stdout.strip()
        self.assertEqual(installed, expected)
        self.assertIn("PREPARED", result.stdout)

    def test_restore_returns_exact_candidate_and_harness(self) -> None:
        self.assertEqual(self.run_control("prepare", self.candidate, self.control).returncode, 0)
        result = self.run_control("restore", self.candidate)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_head(self.candidate)
        self.assertFalse(self.git("status", "--porcelain").stdout.strip())

    def test_prepare_rejects_same_or_malformed_control(self) -> None:
        same = self.run_control("prepare", self.candidate, self.candidate)
        self.assertEqual(same.returncode, 2)
        self.assertIn("must differ", same.stderr)
        malformed = self.run_control("prepare", self.candidate, "not-a-sha")
        self.assertEqual(malformed.returncode, 2)
        self.assertIn("invalid performance control SHA", malformed.stderr)

    def test_prepare_rejects_non_ancestor_control(self) -> None:
        tree = self.git("rev-parse", f"{self.candidate}^{{tree}}").stdout.strip()
        side = self.git("commit-tree", tree, "-m", "side").stdout.strip()
        result = self.run_control("prepare", self.candidate, side)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not an ancestor", result.stderr)

    def test_restore_rejects_missing_candidate(self) -> None:
        result = self.run_control("restore", "f" * 40)
        self.assertEqual(result.returncode, 2)
        self.assertIn("candidate commit is missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
