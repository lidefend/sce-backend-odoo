import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


TARGET = Path(__file__).with_name("github_issue_reconciliation.py")
SPEC = importlib.util.spec_from_file_location("github_issue_reconciliation", TARGET)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


SHA = "a" * 40
ISSUE = 1568
REPOSITORY = "lidefend/sce-backend-odoo"


def completed(stdout=""):
    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")


class Fixture:
    def __init__(self, *, state="OPEN", comments="", remote_main=SHA, is_pull_request=False):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.gh_config = self.root / ".gh"
        self.gh_config.mkdir()
        self.evidence = self.root / ".runtime/evidence.md"
        self.evidence.parent.mkdir()
        self.evidence.write_text(
            "# Issue #%d\n\nVerified main `%s`.\n" % (ISSUE, SHA),
            encoding="utf-8",
        )
        self.state = state
        self.comments = comments
        self.remote_main = remote_main
        self.is_pull_request = is_pull_request
        self.calls = []

    def close(self):
        self.temp.cleanup()

    def runner(self, command, **kwargs):
        self.calls.append(list(command))
        if command[:2] == ["git", "rev-parse"]:
            if command[2] == "--show-toplevel":
                return completed(str(self.root) + "\n")
            return completed(SHA + "\n")
        if command[:3] == ["git", "branch", "--show-current"]:
            return completed("main\n")
        if command[:2] == ["git", "status"]:
            return completed()
        if command[:2] == ["git", "ls-remote"]:
            return completed("%s\trefs/heads/main\n" % self.remote_main)
        if command[:2] == ["gh", "api"] and command[2] == "repos/%s/issues/%d" % (REPOSITORY, ISSUE):
            return completed(
                __import__("json").dumps(
                    {
                        "number": ISSUE,
                        "state": self.state,
                        "pull_request": {} if self.is_pull_request else None,
                        "html_url": "https://example.invalid/issues/1568",
                        "title": "Verified issue",
                    }
                )
            )
        if command[:2] == ["gh", "api"]:
            return completed(self.comments)
        if command[:3] == ["gh", "issue", "comment"]:
            return completed("https://example.invalid/comment")
        if command[:3] == ["gh", "issue", "close"]:
            self.state = "CLOSED"
            return completed()
        raise AssertionError(command)

    def reconcile(self):
        return MODULE.reconcile(
            root=self.root,
            repository=REPOSITORY,
            issue=ISSUE,
            expected_main=SHA,
            evidence_file=".runtime/evidence.md",
            gh_config_dir=self.gh_config,
            confirm=MODULE.CONFIRMATION,
            runner=self.runner,
        )


class GitHubIssueReconciliationTest(unittest.TestCase):
    def fixture(self, **kwargs):
        value = Fixture(**kwargs)
        self.addCleanup(value.close)
        return value

    def test_open_issue_posts_evidence_before_close_and_reads_back(self):
        fixture = self.fixture()
        result = fixture.reconcile()
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(result["action"], "closed")
        self.assertEqual(result["state"], "CLOSED")
        self.assertTrue(result["comment_added"])
        comment = next(i for i, row in enumerate(fixture.calls) if row[:3] == ["gh", "issue", "comment"])
        close = next(i for i, row in enumerate(fixture.calls) if row[:3] == ["gh", "issue", "close"])
        self.assertLess(comment, close)
        self.assertIn(fixture.calls[close][fixture.calls[close].index("--reason") + 1], {"completed"})
        self.assertFalse(any(row[:3] == ["gh", "issue", "view"] for row in fixture.calls))

    def test_exact_marker_makes_closed_issue_reconciliation_idempotent(self):
        evidence_sha = hashlib.sha256(
            ("# Issue #%d\n\nVerified main `%s`.\n" % (ISSUE, SHA)).encode()
        ).hexdigest()
        marker = (
            "<!-- sce-verified-issue-close:issue=%d:main=%s:evidence=%s -->"
            % (ISSUE, SHA, evidence_sha)
        )
        fixture = self.fixture(state="CLOSED", comments="Receipt\n" + marker)
        result = fixture.reconcile()
        self.assertEqual(result["action"], "reuse")
        self.assertFalse(result["comment_added"])
        self.assertFalse(any(row[:3] in (["gh", "issue", "comment"], ["gh", "issue", "close"]) for row in fixture.calls))

    def test_closed_issue_without_exact_receipt_is_not_reused(self):
        fixture = self.fixture(state="CLOSED")
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "already closed"):
            fixture.reconcile()

    def test_existing_marker_prevents_duplicate_comment_before_close(self):
        evidence_sha = hashlib.sha256(
            ("# Issue #%d\n\nVerified main `%s`.\n" % (ISSUE, SHA)).encode()
        ).hexdigest()
        marker = (
            "<!-- sce-verified-issue-close:issue=%d:main=%s:evidence=%s -->"
            % (ISSUE, SHA, evidence_sha)
        )
        fixture = self.fixture(comments=marker)
        result = fixture.reconcile()
        self.assertEqual(result["action"], "closed")
        self.assertFalse(result["comment_added"])
        self.assertFalse(any(row[:3] == ["gh", "issue", "comment"] for row in fixture.calls))

    def test_pull_request_and_stale_main_fail_before_mutation(self):
        fixture = self.fixture(is_pull_request=True)
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "pull request"):
            fixture.reconcile()
        self.assertFalse(any(row[:3] in (["gh", "issue", "comment"], ["gh", "issue", "close"]) for row in fixture.calls))

        stale = self.fixture(remote_main="b" * 40)
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "origin/main"):
            stale.reconcile()

    def test_evidence_must_identify_issue_main_and_current_in_store(self):
        fixture = self.fixture()
        fixture.evidence.write_text("Verified current main %s\n" % SHA)
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "identify issue"):
            MODULE._evidence(
                fixture.root,
                ".runtime/evidence.md",
                issue=ISSUE,
                expected_main=SHA,
            )
        fixture.evidence.write_text("Verified #%d\n" % ISSUE)
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "expected main"):
            MODULE._evidence(
                fixture.root,
                ".runtime/evidence.md",
                issue=ISSUE,
                expected_main=SHA,
            )
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "inside the repository"):
            MODULE._evidence(
                fixture.root,
                "../outside.md",
                issue=ISSUE,
                expected_main=SHA,
            )

    def test_confirmation_is_required(self):
        fixture = self.fixture()
        with self.assertRaisesRegex(MODULE.IssueReconciliationError, "confirmation"):
            MODULE.reconcile(
                root=fixture.root,
                repository=REPOSITORY,
                issue=ISSUE,
                expected_main=SHA,
                evidence_file=".runtime/evidence.md",
                gh_config_dir=fixture.gh_config,
                confirm="wrong",
                runner=fixture.runner,
            )
        self.assertEqual(fixture.calls, [])


if __name__ == "__main__":
    unittest.main()
