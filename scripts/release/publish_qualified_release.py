"""Connect one successful main gate to the existing immutable release transaction."""

import json
import os
from pathlib import Path
import subprocess
import sys

from release_candidate import (
    artifact_directory, attempt_report_path, load_latest_attempt, validate_version,
)
from release_publication import ExternalBackend, REPOSITORY, RESUMABLE_STATES, validate_attempt_id
from qualified_version_pr import prepare_version_pr
from product_release import publication_is_prerelease


def require_condition(condition, head, tree, event):
    expected = {
        "schema_version": "sce.release_condition.v1", "status": "SATISFIED",
        "repository": REPOSITORY, "head_branch": "main", "exact_head": head,
        "exact_tree": tree, "current_main": head, "current_main_verified": True,
        "event": event, "producer_event": event, "candidate_build_eligible": True,
    }
    if event not in {"schedule", "workflow_dispatch"} or any(
        type(condition.get(k)) is not type(v) or condition[k] != v for k, v in expected.items()
    ):
        raise ValueError("release condition does not qualify this main commit")


def publish(condition, head, event):
    backend = ExternalBackend()
    sha, tree = backend.publication_tool_identity()
    if sha != head or backend.remote_main("origin") != (head, tree):
        raise ValueError("qualified source is no longer current main")
    require_condition(condition, head, tree, event)
    version = validate_version(Path("VERSION").read_text().strip())
    root = artifact_directory(version)
    publication_index = root / "publications/latest.json"
    prior = json.loads(publication_index.read_text()) if publication_index.exists() else {}
    resume = prior.get("state") in RESUMABLE_STATES
    tag = f"v{version}"
    release = backend.release(tag)
    if release and not resume:
        github_tag = backend.tag_commit("origin", tag)
        if (not github_tag or backend.tag_commit("gitee-mirror", tag) != github_tag
                or release.get("isDraft") is not False
                or release.get("isPrerelease") is not publication_is_prerelease(version)
                or release.get("tagName") != tag
                or not backend.candidate_is_first_parent_ancestor(github_tag, head)
                or f"Candidate source SHA: `{github_tag}`" not in release.get("body", "")):
            raise ValueError("existing release conflicts with the canonical version")
        if github_tag == head:
            print(f"{tag} already published for this head")
        else:
            return prepare_version_pr(head, version)
        return
    subprocess.run(["make", "mirror.main.gitee", "ENV=dev"], check=True)
    latest = load_latest_attempt(root)
    restored_ready = latest and latest["status"] == "ready"
    if not restored_ready:
        env = dict(os.environ, RELEASE_CANDIDATE_MAIN_SYNCED="1", RELEASE_CANDIDATE_QUALIFIED_MAIN=head)
        if latest and latest["status"] == "running":
            env["RELEASE_CANDIDATE_ATTEMPT_ID"] = latest["attempt_id"]
        subprocess.run(["make", "release.candidate", "ENV=dev", f"VERSION={version}"], env=env, check=True)
        latest = load_latest_attempt(root)
    report = json.loads(attempt_report_path(root, latest["attempt_id"]).read_text())
    source = report["source"]
    if (report.get("CANDIDATE_READY") is not True or report["status"] != "ready"
            or source["commit_sha"] != head or source["tree_sha"] != tree
            or source["required_checks_head_sha"] != head or source["product_version"] != version):
        raise ValueError("candidate build and qualification identities differ")
    if restored_ready and os.environ.get("GITHUB_ACTIONS") == "true":
        from release_publication import candidate_identity
        candidate_identity(version, latest["attempt_id"], head)
        directory = attempt_report_path(root, latest["attempt_id"]).parent
        for archive in ("candidate-image.tar", "candidate-frontend-image.tar"):
            subprocess.run(["docker", "load", "--input", str(directory / archive)], check=True)
    args = ["make", "release.publish", "ENV=dev", f"VERSION={version}",
            f"CANDIDATE_ATTEMPT_ID={latest['attempt_id']}", f"EXPECTED_SOURCE_SHA={head}",
            f"EXPECTED_LIVE_MAIN_SHA={head}", f"EXPECTED_PUBLICATION_TOOL_SHA={head}"]
    if resume:
        attempt = validate_attempt_id(prior["publication_attempt_id"], "publication attempt")
        args.append(f"PUBLICATION_ATTEMPT_ID={attempt}")
    subprocess.run(args, check=True)


if __name__ == "__main__":
    next_main = publish(json.loads(Path(sys.argv[1]).read_text()), sys.argv[2], sys.argv[3])
    Path(sys.argv[4]).write_text(json.dumps({"version_pr_merge": next_main}))
