#!/usr/bin/env python3
"""Close an owner-approved, exact-head set of stale pull requests.

This command never deletes branches. It binds every PR to its full head,
repository, main base and current main SHA, creates one recovery bundle for all
listed heads before the first close, and reads every PR back after closure.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import subprocess
from typing import Any, Iterable


FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
BRANCH = re.compile(r"^(feature|fix|refactor|audit|release|codex)/.+$")
CONFIRMATION = "CLOSE_APPROVED_STALE_PULL_REQUESTS"
DISPOSITIONS = {"superseded", "historical_research", "stale_candidate"}
PR_FIELDS = (
    "number,state,isDraft,headRefName,headRefOid,isCrossRepository,"
    "baseRefName,url,title"
)


class ClosureError(RuntimeError):
    """Raised when closure identity or evidence is unsafe."""


@dataclass(frozen=True)
class PullRequestEntry:
    number: int
    branch: str
    head: str
    disposition: str
    reason: str
    evidence: tuple[str, ...]


def require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ClosureError(f"{label} must be a non-empty string")
    return value.strip()


def require_number(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ClosureError(f"{label} must be a positive integer")
    return value


def manifest_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_manifest(path: Path) -> tuple[dict[str, Any], tuple[PullRequestEntry, ...]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ClosureError(f"cannot read manifest {path}: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ClosureError("manifest schema_version must be 1")
    repository = payload.get("repository")
    authorization = payload.get("authorization")
    if not isinstance(repository, dict) or not isinstance(authorization, dict):
        raise ClosureError("manifest repository and authorization must be objects")
    require_text(repository.get("name"), "repository.name")
    require_text(repository.get("origin_url"), "repository.origin_url")
    require_text(authorization.get("owner"), "authorization.owner")
    require_text(authorization.get("authorized_at"), "authorization.authorized_at")
    require_text(authorization.get("scope"), "authorization.scope")

    keep_open_raw = payload.get("keep_open")
    if not isinstance(keep_open_raw, list) or not keep_open_raw:
        raise ClosureError("keep_open must be a non-empty list")
    keep_open = tuple(
        require_number(value, f"keep_open[{index}]")
        for index, value in enumerate(keep_open_raw)
    )
    if len(set(keep_open)) != len(keep_open):
        raise ClosureError("keep_open contains duplicate PR numbers")

    entries_raw = payload.get("pull_requests")
    if not isinstance(entries_raw, list) or not entries_raw:
        raise ClosureError("pull_requests must be a non-empty list")
    entries: list[PullRequestEntry] = []
    seen_numbers: set[int] = set()
    seen_branches: set[str] = set()
    seen_heads: set[str] = set()
    for index, raw in enumerate(entries_raw):
        label = f"pull_requests[{index}]"
        if not isinstance(raw, dict):
            raise ClosureError(f"{label} must be an object")
        number = require_number(raw.get("number"), f"{label}.number")
        branch = require_text(raw.get("branch"), f"{label}.branch")
        head = require_text(raw.get("head"), f"{label}.head")
        disposition = require_text(raw.get("disposition"), f"{label}.disposition")
        reason = require_text(raw.get("reason"), f"{label}.reason")
        evidence_raw = raw.get("evidence")
        if not BRANCH.fullmatch(branch):
            raise ClosureError(f"{label}.branch is not governed: {branch}")
        if not FULL_SHA.fullmatch(head):
            raise ClosureError(f"{label}.head must be a full lowercase SHA")
        if disposition not in DISPOSITIONS:
            raise ClosureError(f"{label}.disposition is invalid: {disposition}")
        if not isinstance(evidence_raw, list) or not evidence_raw:
            raise ClosureError(f"{label}.evidence must be a non-empty list")
        evidence = tuple(
            require_text(item, f"{label}.evidence") for item in evidence_raw
        )
        if number in seen_numbers:
            raise ClosureError(f"duplicate PR number: {number}")
        if branch in seen_branches:
            raise ClosureError(f"duplicate branch: {branch}")
        if head in seen_heads:
            raise ClosureError(f"duplicate head: {head}")
        if number in keep_open:
            raise ClosureError(f"PR #{number} cannot be both kept open and closed")
        seen_numbers.add(number)
        seen_branches.add(branch)
        seen_heads.add(head)
        entries.append(
            PullRequestEntry(number, branch, head, disposition, reason, evidence)
        )
    return payload, tuple(entries)


def run_git(root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    process = subprocess.run(
        ["git", *args],
        cwd=root,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if process.returncode:
        raise ClosureError(
            f"git {' '.join(args)} failed ({process.returncode}): "
            f"{process.stdout.strip()}"
        )
    return process


def gh(root: Path, *args: str) -> str:
    process = subprocess.run(
        ["gh", *args],
        cwd=root,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if process.returncode:
        raise ClosureError(
            f"gh {' '.join(args)} failed ({process.returncode}): "
            f"{process.stderr.strip() or process.stdout.strip()}"
        )
    return process.stdout


def read_pr(root: Path, number: int) -> dict[str, Any]:
    try:
        return json.loads(gh(root, "pr", "view", str(number), "--json", PR_FIELDS))
    except json.JSONDecodeError as exc:
        raise ClosureError(f"cannot parse PR #{number} identity") from exc


def open_pr_numbers(root: Path) -> set[int]:
    output = gh(
        root,
        "pr",
        "list",
        "--state",
        "open",
        "--limit",
        "200",
        "--json",
        "number",
    )
    try:
        records = json.loads(output)
    except json.JSONDecodeError as exc:
        raise ClosureError("cannot parse open PR inventory") from exc
    if not isinstance(records, list):
        raise ClosureError("open PR inventory is not a list")
    numbers: set[int] = set()
    for record in records:
        if not isinstance(record, dict):
            raise ClosureError("open PR inventory entry is not an object")
        numbers.add(require_number(record.get("number"), "open PR number"))
    return numbers


def remote_main_sha(root: Path, remote: str = "origin") -> str:
    output = run_git(root, "ls-remote", "--heads", remote, "refs/heads/main").stdout
    sha = output.split("\t", 1)[0].strip()
    if not FULL_SHA.fullmatch(sha):
        raise ClosureError(f"cannot resolve {remote}/main")
    return sha


def validate_pr(
    observed: dict[str, Any],
    entry: PullRequestEntry,
    expected_main: str,
) -> None:
    if observed.get("number") != entry.number:
        raise ClosureError(f"PR #{entry.number} number drift")
    if observed.get("state") not in {"OPEN", "CLOSED"}:
        raise ClosureError(f"PR #{entry.number} state is invalid or merged")
    if observed.get("isCrossRepository") is not False:
        raise ClosureError(f"PR #{entry.number} must be same-repository")
    if observed.get("baseRefName") != "main":
        raise ClosureError(f"PR #{entry.number} base is not main")
    if observed.get("headRefName") != entry.branch:
        raise ClosureError(f"PR #{entry.number} branch drift")
    if observed.get("headRefOid") != entry.head:
        raise ClosureError(f"PR #{entry.number} head drift")
    if not expected_main:
        raise ClosureError("expected main is required")


def validate_keep_open(observed: dict[str, Any], number: int) -> None:
    if observed.get("number") != number or observed.get("state") != "OPEN":
        raise ClosureError(f"keep-open PR #{number} is not open")
    if observed.get("baseRefName") != "main" or observed.get("isCrossRepository") is not False:
        raise ClosureError(f"keep-open PR #{number} identity is outside this repository")


def ensure_objects(root: Path, entries: Iterable[PullRequestEntry]) -> None:
    for entry in entries:
        result = run_git(root, "cat-file", "-e", f"{entry.head}^{{commit}}")
        if result.returncode:
            raise ClosureError(f"recovery object is absent for PR #{entry.number}")


def create_recovery_bundle(
    root: Path,
    bundle: Path,
    entries: tuple[PullRequestEntry, ...],
    expected_main: str,
) -> dict[str, Any]:
    bundle.parent.mkdir(parents=True, exist_ok=True)
    heads = [entry.head for entry in entries]
    recovery_refs = [
        (f"refs/codex/pr-backlog-recovery/{entry.number}", entry.head)
        for entry in entries
    ]
    try:
        for ref, head in recovery_refs:
            run_git(root, "update-ref", ref, head)
        run_git(
            root,
            "bundle",
            "create",
            str(bundle),
            *(ref for ref, _head in recovery_refs),
            "--not",
            expected_main,
        )
    finally:
        for ref, head in recovery_refs:
            run_git(root, "update-ref", "-d", ref, head)
    run_git(root, "bundle", "verify", str(bundle))
    listed = run_git(root, "bundle", "list-heads", str(bundle)).stdout
    listed_shas = {
        line.split(" ", 1)[0].strip()
        for line in listed.splitlines()
        if line.split(" ", 1)[0].strip()
    }
    missing = sorted(set(heads) - listed_shas)
    if missing:
        raise ClosureError(f"recovery bundle omitted heads: {', '.join(missing)}")
    return {
        "path": str(bundle),
        "sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "size": bundle.stat().st_size,
        "heads": heads,
    }


def closing_comment(entry: PullRequestEntry) -> str:
    evidence = "\n".join(f"- {item}" for item in entry.evidence)
    return (
        "Closed by owner-authorized pull-request backlog triage.\n\n"
        f"Disposition: `{entry.disposition}`\n\n"
        f"Reason: {entry.reason}\n\n"
        f"Evidence:\n{evidence}\n\n"
        "The source branch is retained. This closure is not a merge claim and "
        "does not represent product acceptance."
    )


def write_report(path: Path, report: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def execute(args: argparse.Namespace, root: Path) -> dict[str, Any]:
    payload, entries = load_manifest(args.manifest)
    digest = manifest_digest(args.manifest)
    if digest != args.manifest_sha256:
        raise ClosureError("manifest SHA-256 mismatch")
    if args.apply and args.confirm != CONFIRMATION:
        raise ClosureError(f"APPLY requires confirmation {CONFIRMATION}")
    origin = run_git(root, "remote", "get-url", "origin").stdout.strip()
    if origin != payload["repository"]["origin_url"]:
        raise ClosureError("origin URL mismatch")
    if remote_main_sha(root) != args.expected_main:
        raise ClosureError("origin/main drift")

    observed = {entry.number: read_pr(root, entry.number) for entry in entries}
    for entry in entries:
        validate_pr(observed[entry.number], entry, args.expected_main)
    keep_open = payload["keep_open"]
    expected_open = {entry.number for entry in entries} | set(keep_open)
    unexpected_open = open_pr_numbers(root) - expected_open
    if unexpected_open:
        raise ClosureError(
            "open PR inventory drift: " + ", ".join(map(str, sorted(unexpected_open)))
        )
    for number in keep_open:
        validate_keep_open(read_pr(root, number), number)
    ensure_objects(root, entries)

    report: dict[str, Any] = {
        "schema": "pr-backlog-closure/v1",
        "mode": "apply" if args.apply else "dry-run",
        "manifest_sha256": digest,
        "expected_main": args.expected_main,
        "keep_open": keep_open,
        "entries": [entry.__dict__ | {"before": observed[entry.number]} for entry in entries],
        "bundle": None,
        "closed": [],
        "readback": {},
    }
    if not args.apply:
        write_report(args.report, report)
        return report

    report["bundle"] = create_recovery_bundle(
        root, args.bundle, entries, args.expected_main
    )
    write_report(args.report, report)

    rechecked = {entry.number: read_pr(root, entry.number) for entry in entries}
    for entry in entries:
        validate_pr(rechecked[entry.number], entry, args.expected_main)
    if remote_main_sha(root) != args.expected_main:
        raise ClosureError("origin/main advanced during recovery bundle creation")

    report["status"] = "partial"
    write_report(args.report, report)
    for entry in entries:
        current = rechecked[entry.number]
        if current["state"] == "OPEN":
            gh(
                root,
                "pr",
                "close",
                str(entry.number),
                "--comment",
                closing_comment(entry),
            )
        report["closed"].append(entry.number)
        report["readback"][str(entry.number)] = read_pr(root, entry.number)
        write_report(args.report, report)

    for entry in entries:
        final = read_pr(root, entry.number)
        validate_pr(final, entry, args.expected_main)
        if final["state"] != "CLOSED":
            raise ClosureError(f"PR #{entry.number} did not close")
        report["readback"][str(entry.number)] = final
    for number in keep_open:
        validate_keep_open(read_pr(root, number), number)
    if open_pr_numbers(root) != set(keep_open):
        raise ClosureError("post-close open PR inventory differs from keep_open")
    if remote_main_sha(root) != args.expected_main:
        raise ClosureError("origin/main advanced during closure")

    report["status"] = "passed"
    write_report(args.report, report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--expected-main", required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args()
    root = Path(
        subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"], text=True
        ).strip()
    )
    try:
        report = execute(args, root)
    except (ClosureError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"[pr.close.superseded] DENY {exc}\n")
    print(
        "[pr.close.superseded] "
        f"{report['mode']} {report.get('status', 'validated')} "
        f"prs={len(report['entries'])} report={args.report}"
    )


if __name__ == "__main__":
    main()
