import subprocess
import tempfile
import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class PrPublishPreflightTest(unittest.TestCase):
    def test_serial_publish_shares_preflight_and_stops_before_create_on_failure(self):
        source = (ROOT / 'make/codex.mk').read_text()
        block = re.search(r'(?m)^pr\.publish:[^\n]*\n(?:\t[^\n]*\n)+', source)
        self.assertIsNotNone(block)
        # Run the real orchestration recipe against non-mutating fake stages;
        # this exercises recursive make and shared phony prerequisites under -j.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'Makefile').write_text(block.group() + '''
.PHONY: guard.prod.forbid pr.publish.preflight pr.push pr.create
guard.prod.forbid:
\t@:
pr.publish.preflight:
\t@echo preflight >> trace
\t@test "$(FAIL_PREFLIGHT)" != 1
pr.push: pr.publish.preflight
\t@echo push >> trace
\t@test "$(FAIL_PUSH)" != 1
pr.create: pr.publish.preflight
\t@echo create >> trace
''')
            for flags, expected, success in [([], ['preflight', 'push', 'create'], True),
                    (['FAIL_PREFLIGHT=1'], ['preflight'], False),
                    (['FAIL_PUSH=1'], ['preflight', 'push'], False)]:
                (root / 'trace').unlink(missing_ok=True)
                result = subprocess.run(['make', '--no-print-directory', '-j4', '-k', 'pr.publish', *flags],
                                        cwd=root, text=True, capture_output=True)
                self.assertEqual(success, result.returncode == 0, result.stderr)
                self.assertEqual(expected, (root / 'trace').read_text().splitlines())

    def test_head_mismatch_blocks_push_preflight(self):
        proc = subprocess.run(
            ["make", "--no-print-directory", "pr.publish.preflight", "EXPECTED_HEAD=" + "a" * 40],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("does not match EXPECTED_HEAD", proc.stdout + proc.stderr)

    def test_missing_quick_evidence_is_not_reusable(self):
        proc = subprocess.run(
            [
                "python3",
                "scripts/ops/local_quick_evidence.py",
                "verify",
                "--expected-head",
                "0" * 40,
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_pr_create_blocks_on_local_head_mismatch(self):
        proc = subprocess.run(
            [
                "make",
                "--no-print-directory",
                "pr.create",
                "EXPECTED_HEAD=" + "a" * 40,
                "PR_TITLE=x",
            ],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("does not match EXPECTED_HEAD", proc.stdout + proc.stderr)

    def test_pr_create_cannot_bypass_publish_preflight(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        import re
        m = re.search(r"^pr\.create:\s*(.*)$", makefile, re.MULTILINE)
        self.assertIsNotNone(m)
        self.assertIn("pr.publish.preflight", m.group(1))

    def test_review_publication_is_explicit_and_merge_keeps_runtime_gate(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        self.assertIn("PR_PUBLISH_MODE ?= merge", makefile)
        block = re.search(r"(?m)^pr\.publish\.preflight:[^\n]*\n(?:\t[^\n]*\n)+", makefile)
        self.assertIsNotNone(block)
        self.assertIn("REVIEW_ONLY merge-time runtime evidence may remain pending", block.group())
        self.assertIn("--stage merge --require-ready", block.group())
        self.assertIn("PR_PUBLISH_MODE must be merge or review", block.group())

    def test_explicit_targeted_checks_bypass_cross_layer_planner_only_by_verify_targets(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        self.assertIn("PR_PUBLISH_TARGETED_CHECKS ?=", makefile)
        block = re.search(r"(?m)^pr\.publish\.preflight:[^\n]*\n(?:\t[^\n]*\n)+", makefile)
        self.assertIsNotNone(block)
        recipe = block.group()
        self.assertIn("targeted check must be a verify.* target", recipe)
        self.assertIn("$(PR_PUBLISH_TARGETED_CHECKS)", recipe)
        self.assertIn("ci.local.iteration", recipe)

    def test_clean_head_iteration_receipt_is_reused_before_rerunning_iteration(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        block = re.search(r"(?m)^pr\.publish\.preflight:[^\n]*\n(?:\t[^\n]*\n)+", makefile)
        self.assertIsNotNone(block)
        recipe = block.group()
        reuse = "frontend_dev_incremental.py --reuse-clean-worktree"
        self.assertIn(reuse, recipe)
        self.assertLess(recipe.index(reuse), recipe.index("ci.local.iteration"))

    def test_backend_candidate_replays_the_exact_focused_plan_before_publish(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        block = re.search(r"(?m)^pr\.publish\.preflight:[^\n]*\n(?:\t[^\n]*\n)+", makefile)
        self.assertIsNotNone(block)
        recipe = block.group()
        self.assertIn("verify.ci.backend_plan.exact", recipe)
        self.assertIn("verify.unified_page_contract.v2.assembler", recipe)
        self.assertIn("PR_BACKEND_PLAN_BASE", recipe)
        self.assertIn("PR_BACKEND_PLAN_HEAD", recipe)

    def test_exact_pr_range_replays_the_remote_ownership_classifier(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        block = re.search(r"(?m)^pr\.publish\.preflight:[^\n]*\n(?:\t[^\n]*\n)+", makefile)
        self.assertIsNotNone(block)
        recipe = block.group()
        self.assertIn("scripts/ci/ci_path_ownership.py", recipe)
        self.assertIn('git diff --name-only "$(PR_BACKEND_PLAN_BASE)" "$(PR_BACKEND_PLAN_HEAD)"', recipe)
        self.assertIn("ownership paths=", recipe)
        self.assertLess(recipe.index("ci_risk_classifier.py"), recipe.index("ci.local.iteration"))
        self.assertIn('--head "$(EXPECTED_HEAD)" --head-ref "$$(git branch --show-current)"', recipe)
        self.assertIn("NATIVE_REUSE_REVIEW_EVIDENCE_REQUIRED", recipe)

    def test_stacked_pr_retarget_is_exact_and_readback_bound(self):
        makefile = (ROOT / "make" / "codex.mk").read_text(encoding="utf-8")
        block = re.search(r"(?m)^pr\.retarget:[^\n]*\n(?:\t[^\n]*\n)+", makefile)
        self.assertIsNotNone(block)
        recipe = block.group()
        for required in (
            "PR_RETARGET_FROM",
            "PR_RETARGET_MAIN",
            "remote branch head does not match EXPECTED_HEAD",
            "live main does not match PR_RETARGET_MAIN",
            "PR identity/base/state mismatch",
            'gh pr edit "$$PR" --base main',
            "readback failed",
        ):
            with self.subTest(required=required):
                self.assertIn(required, recipe)
        self.assertNotIn("--force", recipe)
        self.assertNotRegex(recipe, r"--base\s+\$\$\{?BASE")


if __name__ == "__main__":
    unittest.main()
