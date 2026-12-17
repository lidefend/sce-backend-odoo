#!/usr/bin/env python3
from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/ci/frontend_performance_control_checkout.sh"
HARNESS = "scripts/common/frontend_release_ci_identity.sh"
MEASURER = "scripts/verify/frontend_performance_harness.mjs"
MANIFEST = "scripts/verify/frontend_performance_harness.paths"
BROWSER = "scripts/verify/frontend_delivery_hardening_browser.mjs"
PRODUCT = "frontend/route.txt"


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
        self.write(BROWSER, "playwright-locator-wait-v1")
        self.write(PRODUCT, "base product")
        self.git("add", HARNESS, BROWSER, PRODUCT)
        self.git("commit", "-qm", "base")
        self.control = self.git("rev-parse", "HEAD").stdout.strip()
        harness.write_text((ROOT / HARNESS).read_text(encoding="utf-8"), encoding="utf-8")
        harness.chmod(0o755)
        self.write(BROWSER, "playwright-bounded-visibility-v1")
        self.write(PRODUCT, "candidate product")
        self.write(MANIFEST, "\n".join((HARNESS, BROWSER, MEASURER, MANIFEST)) + "\n")
        self.write(MEASURER, (ROOT / MEASURER).read_text(encoding="utf-8"))
        self.git("add", HARNESS, BROWSER, PRODUCT, MANIFEST, MEASURER)
        self.git("commit", "-qm", "candidate")
        self.candidate = self.git("rev-parse", "HEAD").stdout.strip()

    def write(self, relative_path: str, value: str) -> None:
        path = self.repo / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding="utf-8")

    def measurement_digest(self) -> str:
        result = subprocess.run(
            ["node", "--input-type=module", "-e",
             f"import {{performanceHarnessSha256}} from './{MEASURER}'; "
             "console.log(performanceHarnessSha256())"],
            cwd=self.repo,
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip()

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
        candidate_digest = self.measurement_digest()
        result = self.run_control("prepare", self.candidate, self.control)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / PRODUCT).read_text(), "base product")
        self.assertEqual((self.repo / BROWSER).read_text(), "playwright-bounded-visibility-v1")
        self.assertRegex(candidate_digest, r"^[a-f0-9]{64}$")
        self.assertEqual(self.measurement_digest(), candidate_digest)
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

    def test_prepare_rejects_product_file_in_harness_manifest(self) -> None:
        self.write(MANIFEST, HARNESS + "\n" + PRODUCT + "\n")
        self.git("add", MANIFEST)
        self.git("commit", "-qm", "invalid overlay")
        candidate = self.git("rev-parse", "HEAD").stdout.strip()
        result = self.run_control("prepare", candidate, self.control)
        self.assertEqual(result.returncode, 2)
        self.assertIn("outside the frontend performance harness", result.stderr)
        self.assert_head(candidate)

    def test_restore_rejects_missing_candidate(self) -> None:
        result = self.run_control("restore", "f" * 40)
        self.assertEqual(result.returncode, 2)
        self.assertIn("candidate commit is missing", result.stderr)


if __name__ == "__main__":
    unittest.main()
