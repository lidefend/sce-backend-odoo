"""Stage the next product identity through a protected version-only PR."""

import json
import os
from pathlib import Path
import subprocess
import sys
import time

from product_release import parse_version, publication_is_prerelease

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/verify"))
from product_release_version_guard import DERIVED_VERSION_OBSERVATIONS


def next_version(current):
    if publication_is_prerelease(current):
        base, number = current.rsplit(".", 1)
        return f"{base}.{int(number) + 1}"
    (major, minor, patch), _ = parse_version(current)
    return f"{major}.{minor}.{patch + 1}"


def write_version(root, old, new):
    version = root / "VERSION"
    if version.read_text().strip() != old:
        raise ValueError("version source changed")
    for relative, keys in DERIVED_VERSION_OBSERVATIONS.items():
        path = root / relative
        document = json.loads(path.read_text())
        owner = document
        for key in keys[:-1]:
            owner = owner[key]
        if owner[keys[-1]] != old:
            raise ValueError(f"stale version projection: {relative}")
        owner[keys[-1]] = new
        path.write_text(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    version.write_text(new + "\n")


def wait_and_merge(work, pr, candidate):
    sys.path.insert(0, str(ROOT / "scripts/ops"))
    from integration_cycle import merge_readiness

    deadline = time.monotonic() + 3 * 3600
    while time.monotonic() < deadline:
        code, result = merge_readiness(work, pr)
        if result.get("pr_head") != candidate or result.get("failed_checks"):
            raise ValueError(f"version PR #{pr} changed or checks failed: {result}")
        if code == 0:
            subprocess.run(["make", "pr.merge", f"PR={pr}", f"EXPECTED_HEAD={candidate}"], cwd=work, check=True)
            return
        time.sleep(30)
    raise TimeoutError(f"version PR #{pr} checks did not complete")


def prepare_version_pr(head, current):
    new = next_version(current)
    branch = f"release/auto-{new}-{head[:12]}"
    # Preserve this checkout for retries without moving the qualifying main checkout.
    work = ROOT.parent / (ROOT.name + "-version")
    if not work.exists():
        subprocess.run(["git", "worktree", "add", "-b", branch, str(work), head], cwd=ROOT, check=True)

    def output(*args):
        return subprocess.check_output(args, cwd=work, text=True).strip()

    if output("git", "branch", "--show-current") != branch:
        raise ValueError("version preparation checkout has another owner")
    if output("git", "rev-parse", "HEAD") == head:
        if output("git", "status", "--porcelain"):
            raise ValueError("version preparation checkout is dirty")
        write_version(work, current, new)
        subprocess.run(["make", "verify.product.release.version"], cwd=work, check=True)
        subprocess.run(["git", "add", "--", "VERSION", *DERIVED_VERSION_OBSERVATIONS], cwd=work, check=True)
        timestamp = output("git", "show", "-s", "--format=%cI", head)
        env = dict(os.environ, GIT_AUTHOR_DATE=timestamp, GIT_COMMITTER_DATE=timestamp)
        subprocess.run(["git", "commit", "-m", f"release: advance product version to {new}"],
                       cwd=work, env=env, check=True)
    candidate = output("git", "rev-parse", "HEAD")
    expected_paths = {"VERSION", *map(str, DERIVED_VERSION_OBSERVATIONS)}
    if (output("git", "rev-parse", "HEAD^") != head or output("git", "status", "--porcelain")
            or output("git", "show", "HEAD:VERSION") != new
            or set(output("git", "diff", "--name-only", head, candidate).splitlines()) != expected_paths):
        raise ValueError("version commit differs from the qualified source and expected changes")

    def pulls():
        return json.loads(output("gh", "pr", "list", "--head", branch, "--base", "main",
                                 "--state", "all", "--json", "number,state,headRefOid,mergeCommit"))

    rows = pulls()
    if not rows:
        subprocess.run(["pnpm", "-C", "frontend", "install", "--frozen-lockfile", "--ignore-scripts"], cwd=work, check=True)
        body = work / ".runtime/automatic-version.md"
        body.parent.mkdir(exist_ok=True)
        body.write_text(f"Advance VERSION and its registered projection to {new} after main {head} qualified.\n")
        subprocess.run(["make", "pr.publish", f"EXPECTED_HEAD={candidate}", "PR_PUBLISH_MODE=review",
                        "PR_PUBLISH_TARGETED_CHECKS=verify.product.release.version",
                        f"PR_TITLE=release: {new}", f"PR_BODY_FILE={body}"], cwd=work, check=True)
        rows = pulls()
    if len(rows) != 1 or rows[0]["headRefOid"] != candidate:
        raise ValueError("version PR identity mismatch")
    pr = rows[0]["number"]
    if rows[0]["state"] == "OPEN":
        wait_and_merge(work, pr, candidate)
    merged = pulls()[0]
    if merged["state"] != "MERGED" or merged["headRefOid"] != candidate:
        raise ValueError("version PR did not merge")
    subprocess.run(["git", "fetch", "origin", "main"], cwd=work, check=True)
    landing = merged["mergeCommit"]["oid"]
    if output("git", "rev-parse", landing + "^{tree}") != output("git", "rev-parse", candidate + "^{tree}"):
        raise ValueError("version merge tree differs; the next main qualification must evaluate it")
    return landing
