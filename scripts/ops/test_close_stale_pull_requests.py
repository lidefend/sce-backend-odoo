import argparse
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts.ops import close_stale_pull_requests as tool


class ManifestTests(unittest.TestCase):
    def write_manifest(self, payload):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "manifest.json"
        path.write_text(__import__("json").dumps(payload), encoding="utf-8")
        return path

    def payload(self):
        return {
            "schema_version": 1,
            "repository": {
                "name": "sce",
                "origin_url": "https://example.test/sce.git",
            },
            "authorization": {
                "owner": "owner",
                "authorized_at": "2026-12-03",
                "scope": "close stale PRs",
            },
            "keep_open": [1107],
            "pull_requests": [
                {
                    "number": 851,
                    "branch": "fix/stale",
                    "head": "a" * 40,
                    "disposition": "stale_candidate",
                    "reason": "superseded",
                    "evidence": ["merged successor"],
                }
            ],
        }

    def test_exact_manifest_loads(self):
        payload, entries = tool.load_manifest(self.write_manifest(self.payload()))
        self.assertEqual(payload["keep_open"], [1107])
        self.assertEqual(entries[0].number, 851)

    def test_keep_open_cannot_be_closed(self):
        payload = self.payload()
        payload["pull_requests"][0]["number"] = 1107
        with self.assertRaisesRegex(tool.ClosureError, "kept open"):
            tool.load_manifest(self.write_manifest(payload))

    def test_duplicate_and_invalid_identity_are_rejected(self):
        payload = self.payload()
        payload["pull_requests"].append(dict(payload["pull_requests"][0], branch="fix/other", head="b" * 40))
        with self.assertRaisesRegex(tool.ClosureError, "duplicate PR"):
            tool.load_manifest(self.write_manifest(payload))
        payload = self.payload()
        payload["pull_requests"][0]["head"] = "short"
        with self.assertRaisesRegex(tool.ClosureError, "full lowercase SHA"):
            tool.load_manifest(self.write_manifest(payload))


class IdentityTests(unittest.TestCase):
    def entry(self):
        return tool.PullRequestEntry(
            number=851,
            branch="fix/stale",
            head="a" * 40,
            disposition="stale_candidate",
            reason="superseded",
            evidence=("merged successor",),
        )

    def observed(self, **changes):
        value = {
            "number": 851,
            "state": "OPEN",
            "isDraft": False,
            "headRefName": "fix/stale",
            "headRefOid": "a" * 40,
            "isCrossRepository": False,
            "baseRefName": "main",
            "url": "https://example.test/pr/851",
            "title": "stale",
        }
        value.update(changes)
        return value

    def test_exact_identity(self):
        tool.validate_pr(self.observed(), self.entry(), "b" * 40)

    def test_every_identity_field_fails_closed(self):
        for field, value in (
            ("number", 852),
            ("state", "MERGED"),
            ("isCrossRepository", True),
            ("baseRefName", "develop"),
            ("headRefName", "fix/other"),
            ("headRefOid", "c" * 40),
        ):
            with self.subTest(field=field):
                with self.assertRaises(tool.ClosureError):
                    tool.validate_pr(self.observed(**{field: value}), self.entry(), "b" * 40)


class RecoveryBundleTests(unittest.TestCase):
    def test_bundle_contains_exact_heads_and_removes_temporary_refs(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.name", "test"], cwd=root, check=True)
            subprocess.run(["git", "config", "user.email", "test@example.test"], cwd=root, check=True)
            (root / "tracked.txt").write_text("base\n", encoding="utf-8")
            subprocess.run(["git", "add", "tracked.txt"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "base"], cwd=root, check=True)
            base = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()

            subprocess.run(["git", "switch", "-qc", "fix/one"], cwd=root, check=True)
            (root / "one.txt").write_text("one\n", encoding="utf-8")
            subprocess.run(["git", "add", "one.txt"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "one"], cwd=root, check=True)
            one = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()

            subprocess.run(["git", "switch", "-q", "main"], cwd=root, check=True)
            subprocess.run(["git", "switch", "-qc", "fix/two"], cwd=root, check=True)
            (root / "two.txt").write_text("two\n", encoding="utf-8")
            subprocess.run(["git", "add", "two.txt"], cwd=root, check=True)
            subprocess.run(["git", "commit", "-qm", "two"], cwd=root, check=True)
            two = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()

            entries = (
                tool.PullRequestEntry(1, "fix/one", one, "stale_candidate", "one", ("test",)),
                tool.PullRequestEntry(2, "fix/two", two, "stale_candidate", "two", ("test",)),
            )
            report = tool.create_recovery_bundle(root, root / "recovery.bundle", entries, base)
            self.assertEqual(set(report["heads"]), {one, two})
            self.assertEqual(
                subprocess.check_output(
                    ["git", "for-each-ref", "--format=%(refname)", "refs/codex/pr-backlog-recovery"],
                    cwd=root,
                    text=True,
                ),
                "",
            )


class ExecutionTests(unittest.TestCase):
    def args(self, root, apply=False):
        return argparse.Namespace(
            manifest=root / "manifest.json",
            manifest_sha256="digest",
            expected_main="b" * 40,
            bundle=root / "recovery.bundle",
            report=root / "report.json",
            apply=apply,
            confirm=tool.CONFIRMATION if apply else "",
        )

    def payload(self):
        return {
            "repository": {"origin_url": "https://example.test/sce.git"},
            "keep_open": [1107],
            "authorization": {},
        }

    def entry(self):
        return tool.PullRequestEntry(
            number=851,
            branch="fix/stale",
            head="a" * 40,
            disposition="stale_candidate",
            reason="superseded",
            evidence=("merged successor",),
        )

    def observed(self, number=851, state="OPEN"):
        return {
            "number": number,
            "state": state,
            "isDraft": False,
            "headRefName": "fix/stale" if number == 851 else "keep/open",
            "headRefOid": "a" * 40,
            "isCrossRepository": False,
            "baseRefName": "main",
            "url": f"https://example.test/pr/{number}",
            "title": "candidate",
        }

    def test_dry_run_never_closes_or_builds_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.args(root)
            with patch.object(tool, "load_manifest", return_value=(self.payload(), (self.entry(),))), \
                 patch.object(tool, "manifest_digest", return_value="digest"), \
                 patch.object(tool, "run_git", return_value=type("P", (), {"stdout": "https://example.test/sce.git"})()), \
                 patch.object(tool, "remote_main_sha", return_value="b" * 40), \
                 patch.object(tool, "read_pr", side_effect=lambda _root, number: self.observed(number) if number == 851 else self.observed(1107)), \
                 patch.object(tool, "open_pr_numbers", return_value={851, 1107}), \
                 patch.object(tool, "ensure_objects"), \
                 patch.object(tool, "create_recovery_bundle") as bundle, \
                 patch.object(tool, "gh") as gh, \
                 patch.object(tool, "write_report"):
                report = tool.execute(args, root)
        self.assertEqual(report["mode"], "dry-run")
        bundle.assert_not_called()
        gh.assert_not_called()

    def test_apply_builds_and_verifies_bundle_before_close(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.args(root, apply=True)
            states = {851: "OPEN", 1107: "OPEN"}
            calls = []

            def read_pr(_root, number):
                value = self.observed(number, states[number])
                if number == 1107:
                    value["headRefName"] = "keep/open"
                return value

            def close_pr(_root, *args):
                calls.append(("close", args[2], args))
                states[851] = "CLOSED"
                return ""

            def create_bundle(*_args):
                calls.append(("bundle", "created"))
                return {"path": "bundle", "sha256": "c" * 64, "size": 1, "heads": ["a" * 40]}

            with patch.object(tool, "load_manifest", return_value=(self.payload(), (self.entry(),))), \
                 patch.object(tool, "manifest_digest", return_value="digest"), \
                 patch.object(tool, "run_git", return_value=type("P", (), {"stdout": "https://example.test/sce.git"})()), \
                 patch.object(tool, "remote_main_sha", return_value="b" * 40), \
                 patch.object(tool, "read_pr", side_effect=read_pr), \
                 patch.object(tool, "open_pr_numbers", side_effect=[{851, 1107}, {1107}]), \
                 patch.object(tool, "ensure_objects"), \
                 patch.object(tool, "create_recovery_bundle", side_effect=create_bundle), \
                 patch.object(tool, "gh", side_effect=close_pr), \
                 patch.object(tool, "write_report"):
                report = tool.execute(args, root)
        self.assertEqual(calls[0], ("bundle", "created"))
        self.assertEqual(calls[1][:2], ("close", "851"))
        self.assertNotIn("-d", calls[1][2])
        self.assertNotIn("--delete-branch", calls[1][2])
        self.assertEqual(report["status"], "passed")
        self.assertEqual(report["closed"], [851])

    def test_main_drift_blocks_before_bundle_or_close(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.args(root, apply=True)
            with patch.object(tool, "load_manifest", return_value=(self.payload(), (self.entry(),))), \
                 patch.object(tool, "manifest_digest", return_value="digest"), \
                 patch.object(tool, "run_git", return_value=type("P", (), {"stdout": "https://example.test/sce.git"})()), \
                 patch.object(tool, "remote_main_sha", return_value="d" * 40), \
                 patch.object(tool, "create_recovery_bundle") as bundle, \
                 patch.object(tool, "gh") as gh:
                with self.assertRaisesRegex(tool.ClosureError, "origin/main drift"):
                    tool.execute(args, root)
        bundle.assert_not_called()
        gh.assert_not_called()

    def test_unexpected_open_pr_blocks_all_closure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.args(root, apply=True)
            with patch.object(tool, "load_manifest", return_value=(self.payload(), (self.entry(),))), \
                 patch.object(tool, "manifest_digest", return_value="digest"), \
                 patch.object(tool, "run_git", return_value=type("P", (), {"stdout": "https://example.test/sce.git"})()), \
                 patch.object(tool, "remote_main_sha", return_value="b" * 40), \
                 patch.object(tool, "read_pr", side_effect=lambda _root, number: self.observed(number) if number == 851 else self.observed(1107)), \
                 patch.object(tool, "open_pr_numbers", return_value={851, 1107, 999}), \
                 patch.object(tool, "create_recovery_bundle") as bundle, \
                 patch.object(tool, "gh") as gh:
                with self.assertRaisesRegex(tool.ClosureError, "inventory drift"):
                    tool.execute(args, root)
        bundle.assert_not_called()
        gh.assert_not_called()

    def test_apply_confirmation_is_required(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            args = self.args(root, apply=True)
            args.confirm = ""
            with patch.object(tool, "load_manifest", return_value=(self.payload(), (self.entry(),))), \
                 patch.object(tool, "manifest_digest", return_value="digest"):
                with self.assertRaisesRegex(tool.ClosureError, "requires confirmation"):
                    tool.execute(args, root)


if __name__ == "__main__":
    unittest.main()
