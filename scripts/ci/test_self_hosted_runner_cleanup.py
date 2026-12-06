from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class SelfHostedRunnerCleanupTest(unittest.TestCase):
    def run_cleanup(self, mode: str) -> subprocess.CompletedProcess[str]:
        temporary = tempfile.TemporaryDirectory(prefix="cleanup-test-")
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        workspace = base / "repo"
        runner_temp = base / "runner" / "_temp"
        bin_dir = base / "bin"
        for directory in (
            workspace / "scripts/ci",
            workspace / "scripts/common",
            runner_temp,
            bin_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)
        script = workspace / "scripts/ci/self_hosted_runner_cleanup.sh"
        shutil.copy2(ROOT / "scripts/ci/self_hosted_runner_cleanup.sh", script)
        (workspace / "scripts/common/frontend_release_ci_identity.sh").write_text(
            "verify_frozen_frontend_release_ci_identity() { :; }\n"
            "validate_frozen_frontend_release_ci_resources() { :; }\n",
            encoding="utf-8",
        )
        docker = bin_dir / "docker"
        docker.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        docker.chmod(0o755)
        (workspace / "marker").write_text("owned by this run\n", encoding="utf-8")
        environment = {
            **os.environ,
            "PATH": str(bin_dir) + ":/usr/bin:/bin",
            "GITHUB_ACTIONS": "true",
            "GITHUB_REPOSITORY": "lidefend/sce-backend-odoo",
            "GITHUB_WORKSPACE": str(workspace),
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_RUN_ID": "101",
            "GITHUB_RUN_ATTEMPT": "1",
            "CI_PROJECT_NAME": "sc-fe-release-101-1",
            "FRONTEND_MODE": mode,
            "CONTRACT_DIAGNOSTIC_REQUIRED": "false",
            "PAYMENT_REQUEST_DIAGNOSTIC": "0",
        }
        return subprocess.run(
            ["bash", str(script)],
            env=environment,
            text=True,
            capture_output=True,
            check=False,
        )

    def test_all_frontend_lifecycle_modes_are_explicit(self) -> None:
        for mode in ("full", "standard", "owned_logic", "skip"):
            with self.subTest(mode=mode):
                result = self.run_cleanup(mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("PASS", result.stdout)

    def test_unknown_frontend_lifecycle_mode_fails_closed(self) -> None:
        result = self.run_cleanup("mystery")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid frontend lane", result.stderr)


if __name__ == "__main__":
    unittest.main()
