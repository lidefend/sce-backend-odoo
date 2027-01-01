#!/usr/bin/env python3
"""Close one GitHub issue only after exact-main evidence is recorded."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parents[2]
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
REPOSITORY = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
CONFIRMATION = "CLOSE_VERIFIED_GITHUB_ISSUE"


class IssueReconciliationError(RuntimeError):
    pass


Runner = Callable[..., subprocess.CompletedProcess]


def _run(
    runner: Runner,
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str],
) -> str:
    completed = runner(
        command,
        cwd=str(cwd),
        env=environment,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if completed.returncode:
        detail = ((completed.stderr or "") + "\n" + (completed.stdout or "")).strip()
        raise IssueReconciliationError(
            "command failed (%s): %s" % (" ".join(command[:4]), detail[-1200:])
        )
    return (completed.stdout or "").strip()


def _git(runner: Runner, root: Path, *args: str) -> str:
    return _run(
        runner,
        ["git", *args],
        cwd=root,
        environment=dict(os.environ),
    )


def _gh(
    runner: Runner,
    root: Path,
    gh_config_dir: Path,
    *args: str,
) -> str:
    environment = dict(os.environ)
    environment["GH_CONFIG_DIR"] = str(gh_config_dir)
    return _run(runner, ["gh", *args], cwd=root, environment=environment)


def _evidence(
    root: Path,
    raw_path: str,
    *,
    issue: int,
    expected_main: str,
) -> tuple[Path, str, str]:
    candidate = Path(raw_path)
    path = (candidate if candidate.is_absolute() else root / candidate).resolve()
    if path != root and root not in path.parents:
        raise IssueReconciliationError("evidence file must stay inside the repository")
    if not path.is_file():
        raise IssueReconciliationError("evidence file does not exist")
    raw = path.read_bytes()
    if not raw.strip():
        raise IssueReconciliationError("evidence file is empty")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IssueReconciliationError("evidence file is not UTF-8") from exc
    if expected_main not in text:
        raise IssueReconciliationError(
            "evidence file does not contain expected main SHA %s" % expected_main
        )
    if not re.search(r"(?:#|/issues/)%d(?!\d)" % issue, text):
        raise IssueReconciliationError(
            "evidence file does not identify issue #%d" % issue
        )
    return path, text, hashlib.sha256(raw).hexdigest()


def _issue(
    runner: Runner,
    root: Path,
    gh_config_dir: Path,
    repository: str,
    issue: int,
) -> dict:
    raw = _gh(
        runner,
        root,
        gh_config_dir,
        "issue",
        "view",
        str(issue),
        "--repo",
        repository,
        "--json",
        "number,state,isPullRequest,url,title",
    )
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise IssueReconciliationError("GitHub issue response is not JSON") from exc
    if not isinstance(payload, dict) or payload.get("number") != issue:
        raise IssueReconciliationError("GitHub issue identity mismatch")
    if payload.get("isPullRequest") is not False:
        raise IssueReconciliationError("target is a pull request, not an issue")
    if not isinstance(payload.get("url"), str) or not payload["url"]:
        raise IssueReconciliationError("GitHub issue URL is missing")
    if not isinstance(payload.get("title"), str) or not payload["title"]:
        raise IssueReconciliationError("GitHub issue title is missing")
    return payload


def reconcile(
    *,
    root: Path,
    repository: str,
    issue: int,
    expected_main: str,
    evidence_file: str,
    gh_config_dir: Path,
    confirm: str,
    runner: Runner = subprocess.run,
) -> dict:
    root = root.resolve()
    if confirm != CONFIRMATION:
        raise IssueReconciliationError(
            "exact confirmation %s is required" % CONFIRMATION
        )
    if not REPOSITORY.fullmatch(repository):
        raise IssueReconciliationError("repository must be owner/name")
    if issue <= 0:
        raise IssueReconciliationError("issue number must be positive")
    if not FULL_SHA.fullmatch(expected_main):
        raise IssueReconciliationError("expected main must be a full lowercase SHA")
    if not gh_config_dir.is_dir():
        raise IssueReconciliationError("GitHub CLI configuration directory is missing")

    evidence_path, evidence_text, evidence_sha256 = _evidence(
        root,
        evidence_file,
        issue=issue,
        expected_main=expected_main,
    )
    actual_root = Path(_git(runner, root, "rev-parse", "--show-toplevel")).resolve()
    if actual_root != root:
        raise IssueReconciliationError("repository root mismatch")
    branch = _git(runner, root, "branch", "--show-current")
    if branch != "main":
        raise IssueReconciliationError("issue closure must run from the main branch")
    if _git(runner, root, "status", "--porcelain=v2", "--untracked-files=all"):
        raise IssueReconciliationError("main worktree must be clean")
    local_main = _git(runner, root, "rev-parse", "HEAD")
    if local_main != expected_main:
        raise IssueReconciliationError(
            "local main %s differs from expected main %s" % (local_main, expected_main)
        )
    remote_lines = _git(
        runner,
        root,
        "ls-remote",
        "origin",
        "refs/heads/main",
    ).splitlines()
    if len(remote_lines) != 1 or remote_lines[0].split()[0] != expected_main:
        raise IssueReconciliationError("origin/main differs from expected main")

    payload = _issue(runner, root, gh_config_dir, repository, issue)
    marker = (
        "<!-- sce-verified-issue-close:issue=%d:main=%s:evidence=%s -->"
        % (issue, expected_main, evidence_sha256)
    )
    comments = _gh(
        runner,
        root,
        gh_config_dir,
        "api",
        "--paginate",
        "repos/%s/issues/%d/comments" % (repository, issue),
        "--jq",
        ".[].body",
    )
    state = str(payload.get("state") or "").lower()
    comment_present = marker in comments
    if state == "closed":
        if not comment_present:
            raise IssueReconciliationError(
                "issue is already closed without the exact evidence receipt"
            )
        return {
            "schema": "github.issue_reconciliation.v1",
            "status": "PASS",
            "action": "reuse",
            "issue": issue,
            "repository": repository,
            "title": payload["title"],
            "url": payload["url"],
            "state": "CLOSED",
            "expected_main": expected_main,
            "evidence_file": str(evidence_path.relative_to(root)),
            "evidence_sha256": evidence_sha256,
            "marker": marker,
            "comment_added": False,
        }
    if state != "open":
        raise IssueReconciliationError("unknown GitHub issue state: %s" % state)

    comment_added = False
    if not comment_present:
        comment = evidence_text.rstrip() + "\n\n" + marker + "\n"
        _gh(
            runner,
            root,
            gh_config_dir,
            "issue",
            "comment",
            str(issue),
            "--repo",
            repository,
            "--body",
            comment,
        )
        comment_added = True
    _gh(
        runner,
        root,
        gh_config_dir,
        "issue",
        "close",
        str(issue),
        "--repo",
        repository,
        "--reason",
        "completed",
    )
    readback = _issue(runner, root, gh_config_dir, repository, issue)
    if str(readback.get("state") or "").lower() != "closed":
        raise IssueReconciliationError("GitHub issue did not read back as CLOSED")
    return {
        "schema": "github.issue_reconciliation.v1",
        "status": "PASS",
        "action": "closed",
        "issue": issue,
        "repository": repository,
        "title": readback["title"],
        "url": readback["url"],
        "state": "CLOSED",
        "expected_main": expected_main,
        "evidence_file": str(evidence_path.relative_to(root)),
        "evidence_sha256": evidence_sha256,
        "marker": marker,
        "comment_added": comment_added,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--issue", required=True, type=int)
    parser.add_argument("--expected-main", required=True)
    parser.add_argument("--evidence-file", required=True)
    parser.add_argument("--gh-config-dir", type=Path, required=True)
    parser.add_argument("--confirm", default="")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    try:
        result = reconcile(
            root=args.root,
            repository=args.repository,
            issue=args.issue,
            expected_main=args.expected_main,
            evidence_file=args.evidence_file,
            gh_config_dir=args.gh_config_dir,
            confirm=args.confirm,
        )
        if args.report:
            report = args.report
            if not report.is_absolute():
                report = args.root.resolve() / report
            report.parent.mkdir(parents=True, exist_ok=True)
            report.write_text(
                json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
            )
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except IssueReconciliationError as exc:
        print(f"[github.issue.reconcile] BLOCKED {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
