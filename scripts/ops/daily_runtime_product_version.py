#!/usr/bin/env python3
"""Bind daily deployment to the selected commit and its published version."""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
VERSION = re.compile(r"^((?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2})(?:-rc\.([1-9][0-9]*))?$")
SSH_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
CONFIRMATION = "PREPARE_NEXT_DAILY_RUNTIME_RC"
REMOTE_ROOT = "/opt/projects/repos/sce-product-odoo"


class ProductVersionError(RuntimeError):
    pass


def _verify_publication(repository: Path, version: str, revision: str, tree: str) -> None:
    # Only the publisher's completed attempt links a local manifest to both
    # annotated tags and the externally published GitHub Release.
    sys.path.insert(0, str(ROOT / "scripts" / "release"))
    try:
        import release_publication as publisher
    except ImportError as exc:
        raise ProductVersionError("DAILY_PUBLICATION_READER_UNAVAILABLE") from exc
    finally:
        sys.path.pop(0)

    attempts = repository / "artifacts" / "release" / "candidates" / version / "publications"
    if attempts.resolve() != attempts:
        raise ProductVersionError("DAILY_PUBLICATION_PATH_INVALID")
    try:
        completed = []
        for path in attempts.glob("*/publication-report.json"):
            if path.parent.is_symlink() or not publisher.ATTEMPT_ID.fullmatch(path.parent.name):
                raise ProductVersionError("DAILY_PUBLICATION_PATH_INVALID")
            report = publisher.load_json(path, "publication report")
            if report.get("state") == "PUBLICATION_COMPLETE":
                completed.append((path.parent, report))
        if len(completed) != 1:
            raise ProductVersionError("DAILY_PUBLICATION_COMPLETE_REQUIRED")
        attempt, report = completed[0]
        manifest_path = attempt / "publication-manifest.json"
        manifest = publisher.load_json(manifest_path, "publication manifest")
        tag = "v" + version
        identity = report["identity"]
        external = report["external"]
        if (
            report["schema_version"] != "release_publication_report.v1"
            or report["PUBLICATION_COMPLETE"] is not True
            or report["publication_attempt_id"] != attempt.name
            or report["publication_manifest"] != {
                "path": manifest_path.name, "sha256": publisher.sha256_file(manifest_path),
            }
            or manifest["schema_version"] != "release_publication_manifest.v1"
            or manifest["publication_attempt_id"] != attempt.name
            or not publisher.ATTEMPT_ID.fullmatch(manifest["candidate_attempt_id"])
            or manifest["candidate_attempt_id"] != identity["candidate_attempt_id"]
            or not (manifest["version"] == identity["version"] == version)
            or not (manifest["source_sha"] == identity["candidate_source_sha"] == revision)
            or not (manifest["source_tree"] == identity["candidate_source_tree"] == tree)
            or not (manifest["release_tag"] == external["release"]["tag"] == tag)
            or external["tags"] != {"github": revision, "gitee": revision}
            or manifest["github_tag_commit"] != revision or manifest["gitee_tag_commit"] != revision
        ):
            raise ProductVersionError("DAILY_PUBLICATION_IDENTITY_MISMATCH")
        digests = set()
        evidence = [revision, tree, attempt.name, manifest["candidate_attempt_id"]]
        for key in ("manifest", "report", "archive", "sbom", "frontend_archive", "frontend_sbom"):
            field = "candidate_" + key + "_sha256"
            if not publisher.CHECKSUM.fullmatch(manifest[field]) or manifest[field] != identity[field]:
                raise ProductVersionError("DAILY_PUBLICATION_ARTIFACT_MISMATCH")
            if key != "manifest":
                evidence.append(manifest[field])
        for group, registry in (("registry", publisher.REGISTRY_REPOSITORY),
                                ("frontend_registry", publisher.FRONTEND_REGISTRY_REPOSITORY)):
            digest = manifest[group + "_digest"]
            tags = [f"{registry}:{version}", f"{registry}:sha-{revision[:12]}"]
            if (not publisher.DIGEST.fullmatch(digest) or digest in digests
                    or manifest[group + "_repository"] != registry
                    or manifest[group + "_tags"] != tags or external[group]["tags"] != tags
                    or external[group]["digest"] != digest):
                raise ProductVersionError("DAILY_PUBLICATION_ARTIFACT_MISMATCH")
            digests.add(digest)
            evidence.append(f"{registry}@{digest}")
        backend = publisher.ExternalBackend()
        if any(backend.tag_commit(remote, tag) != revision
               for remote in (publisher.GITHUB_REMOTE, publisher.GITEE_REMOTE)):
            raise ProductVersionError("DAILY_PUBLICATION_TAG_MISMATCH")
        release = backend.release(tag)
        if (not release or release["tagName"] != tag or release["isDraft"] is not False
                or release["isPrerelease"] is not False or not release["url"]
                or not (release["url"] == manifest["release_url"] == external["release"]["url"])
                or not all(value in release["body"] for value in evidence)):
            raise ProductVersionError("DAILY_PUBLICATION_RELEASE_MISMATCH")
    except (publisher.PublicationError, KeyError, TypeError, OSError) as exc:
        raise ProductVersionError("DAILY_PUBLICATION_EVIDENCE_INVALID") from exc


def source_version(repository: Path, expected_sha: str) -> str:
    if not FULL_SHA.fullmatch(expected_sha):
        raise ProductVersionError("DAILY_PRODUCT_VERSION_EXPECTED_SHA_INVALID")
    try:
        version = subprocess.check_output(
            ["git", "show", expected_sha + ":VERSION"], cwd=repository, text=True,
        ).strip()
        match = VERSION.fullmatch(version)
        if not match:
            raise ProductVersionError("DAILY_PRODUCT_VERSION_INVALID")
        if not match.group(2):
            tree = subprocess.check_output(
                ["git", "rev-parse", expected_sha + "^{tree}"], cwd=repository, text=True,
            ).strip()
            _verify_publication(repository, version, expected_sha, tree)
        return version
    except (subprocess.CalledProcessError, OSError) as exc:
        raise ProductVersionError("DAILY_PRODUCT_VERSION_SOURCE_UNAVAILABLE") from exc


def version_plan(records: list[dict], *, base_version: str, expected_sha: str) -> dict:
    """Persist the proven version. Server values only inform drift and repair."""
    target = VERSION.fullmatch(base_version)
    if not target or not records:
        raise ProductVersionError("DAILY_PRODUCT_VERSION_INVALID")
    core = tuple(map(int, target[1].split(".")))
    assigned = set()
    for row in records:
        value = row.get("product_version")
        if not value:
            continue
        old = VERSION.fullmatch(value)
        if not old:
            raise ProductVersionError("DAILY_PRODUCT_VERSION_INVALID")
        old_core = tuple(map(int, old[1].split(".")))
        if old_core > core or (old_core == core and not old[2] and target[2]):
            raise ProductVersionError("DAILY_PRODUCT_VERSION_BASE_DRIFT")
        if row.get("deployment_sha") == expected_sha:
            assigned.add(value)
    if len(assigned) > 1:
        raise ProductVersionError("DAILY_PRODUCT_VERSION_TARGET_DRIFT")
    # Duty refresh may omit secondary deployment SHAs. The build env must
    # always carry the full SHA and every supplied duty SHA must match it.
    aligned = records[0].get("deployment_sha") == expected_sha and all(
        row.get("product_version") == base_version
        and row.get("deployment_sha") in (None, "", expected_sha) for row in records
    )
    return {
        "action": "reuse" if aligned else "repair" if assigned else "align",
        "product_version": base_version,
        "rc_number": int(target[2]) if target[2] else None,
    }


VERSION_PLAN_SOURCE = (
    "class ProductVersionError(RuntimeError): pass\n"
    + f"VERSION = re.compile({VERSION.pattern!r})\n"
    + inspect.getsource(version_plan)
)


REMOTE_PROGRAM = r'''
import fcntl, json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

(expected_sha, duties_arg, base_version, build_env_path, remote_root) = sys.argv[1:6]
root = Path(remote_root)
if str(root) != "/opt/projects/repos/sce-product-odoo" or not root.is_dir():
    raise SystemExit("DAILY_PRODUCT_VERSION_REMOTE_ROOT_INVALID")
if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
    raise SystemExit("DAILY_PRODUCT_VERSION_EXPECTED_SHA_INVALID")
__VERSION_PLAN_SOURCE__

sys.path.insert(0, str(root / "scripts" / "ops"))
import daily_runtime_duty_identity as duty_identity

declaration = duty_identity.load_declaration()
ops_root = Path(str(declaration.get("ops_root") or ""))
if not str(ops_root).startswith("/"):
    raise SystemExit("DAILY_PRODUCT_VERSION_OPS_ROOT_INVALID")

def read_rows(path):
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError("DAILY_PRODUCT_VERSION_ENV_UNREADABLE:%s" % path) from exc

def env_value(rows, key):
    found = [row.split("=", 1)[1].strip() for row in rows if row.startswith(key + "=")]
    if len(found) > 1:
        raise RuntimeError("DAILY_PRODUCT_VERSION_ENV_KEY_DUPLICATE:%s" % key)
    return found[0] if found else ""

def set_env_value(rows, key, value):
    indexes = [index for index, row in enumerate(rows) if row.startswith(key + "=")]
    if len(indexes) > 1:
        raise RuntimeError("DAILY_PRODUCT_VERSION_ENV_KEY_DUPLICATE:%s" % key)
    target = key + "=" + value
    if indexes:
        rows[indexes[0]] = target
    else:
        rows.append(target)

paths = [Path(str(build_env_path))]
for name in duties_arg.split():
    duty = duty_identity.resolve(name)
    paths.append(Path(str(duty_identity.duty_env_path(duty, ops_root, reading=True))))

lock = open("/run/lock/sc_daily-runtime-product-version.lock", "a+")
fcntl.flock(lock.fileno(), fcntl.LOCK_EX)

if (subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != expected_sha
        or subprocess.check_output(["git", "show", expected_sha + ":VERSION"], cwd=root, text=True).strip() != base_version):
    raise RuntimeError("DAILY_PRODUCT_VERSION_SOURCE_DRIFT")

records = []
contents = {}
for path in paths:
    if not path.is_file():
        raise RuntimeError("DAILY_PRODUCT_VERSION_ENV_MISSING:%s" % path)
    rows = read_rows(path)
    contents[path] = rows
    records.append({
        "path": str(path),
        "product_version": env_value(rows, "SC_PRODUCT_VERSION"),
        "deployment_sha": env_value(rows, "SC_DEPLOYMENT_SHA"),
        "compose_project": env_value(rows, "COMPOSE_PROJECT_NAME"),
        "database": env_value(rows, "DB_NAME"),
        "database_role": env_value(rows, "DB_USER"),
    })

plan = version_plan(records, base_version=base_version, expected_sha=expected_sha)
originals = {}
backups = []
changed = []
try:
    if plan["action"] != "reuse":
        for record in records:
            path = Path(record["path"])
            original = path.read_bytes()
            originals[path] = original
            rows = contents[path]
            set_env_value(rows, "SC_PRODUCT_VERSION", plan["product_version"])
            set_env_value(rows, "SC_DEPLOYMENT_SHA", expected_sha)
            rendered = ("\n".join(rows).rstrip("\n") + "\n").encode("utf-8")
            if rendered == original:
                continue
            backup = path.with_name(path.name + ".product-version.bak")
            shutil.copy2(path, backup)
            backups.append({"path": str(backup), "sha256": __import__("hashlib").sha256(backup.read_bytes()).hexdigest()})
            mode = path.stat().st_mode & 0o777
            fd, temporary = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(rendered)
                os.chmod(temporary, mode)
                os.replace(temporary, path)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
            changed.append(str(path))
except Exception:
    for restore_path, data in originals.items():
        restore_path.write_bytes(data)
    raise

for record in records:
    path = Path(record["path"])
    rows = read_rows(path)
    if (
        env_value(rows, "SC_PRODUCT_VERSION") != plan["product_version"]
        or (
            plan["action"] != "reuse"
            and env_value(rows, "SC_DEPLOYMENT_SHA") != expected_sha
        )
        or (
            plan["action"] == "reuse"
            and path == paths[0]
            and env_value(rows, "SC_DEPLOYMENT_SHA") != expected_sha
        )
    ):
        for restore_path, data in originals.items():
            restore_path.write_bytes(data)
        raise RuntimeError("DAILY_PRODUCT_VERSION_READBACK_FAILED:%s" % path)

print(json.dumps({
    "schema": "daily.runtime.product_version.v1",
    "status": "PASS",
    "expected_sha": expected_sha,
    **plan,
    "duties": duties_arg.split(),
    "env_files": [str(path) for path in paths],
    "changed_files": changed,
    "backups": backups,
    "writes": bool(changed),
}, ensure_ascii=False, sort_keys=True))
'''


def remote_program() -> str:
    return REMOTE_PROGRAM.replace("__VERSION_PLAN_SOURCE__", VERSION_PLAN_SOURCE)


def run_remote(
    ssh_host: str,
    expected_sha: str,
    duties: list[str],
    base_version: str,
    build_env_path: str,
) -> dict:
    remote_arguments = [
        expected_sha,
        " ".join(duties),
        base_version,
        build_env_path,
        REMOTE_ROOT,
    ]
    remote_command = "python3 -c %s %s" % (
        shlex.quote(remote_program()),
        " ".join(shlex.quote(item) for item in remote_arguments),
    )
    command = [
        "ssh",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        ssh_host,
        remote_command,
    ]
    completed = subprocess.run(command, capture_output=True, text=True, check=False)
    output = (completed.stdout or "").strip()
    payload = None
    for line in reversed(output.splitlines()):
        try:
            candidate = json.loads(line)
        except ValueError:
            continue
        if isinstance(candidate, dict):
            payload = candidate
            break
    if completed.returncode or not payload or payload.get("status") != "PASS":
        detail = (completed.stderr or output).strip()[-1200:]
        raise ProductVersionError("daily runtime product version prepare failed: " + detail)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ssh-host", default="sc-root")
    parser.add_argument("--expected-sha", required=True)
    parser.add_argument("--duties", nargs="+", default=["demo", "platform_control"])
    parser.add_argument("--base-version", default="")
    parser.add_argument("--build-env", default="/opt/projects/repos/sce-product-odoo/.env.dev")
    parser.add_argument("--report", required=True)
    args = parser.parse_args(argv)
    if os.environ.get("CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION") != CONFIRMATION:
        raise ProductVersionError("exact daily runtime product-version confirmation is required")
    if not FULL_SHA.fullmatch(args.expected_sha or ""):
        raise ProductVersionError("expected source revision must be a full lowercase SHA")
    if not SSH_HOST.fullmatch(args.ssh_host or ""):
        raise ProductVersionError("ssh host is invalid")
    version = source_version(ROOT, args.expected_sha)
    if args.base_version and args.base_version != version:
        raise ProductVersionError("DAILY_PRODUCT_VERSION_SOURCE_DRIFT")
    payload = run_remote(
        args.ssh_host,
        args.expected_sha,
        args.duties,
        version,
        args.build_env,
    )
    if payload.get("expected_sha") != args.expected_sha or payload.get("product_version") != version:
        raise ProductVersionError("DAILY_PRODUCT_VERSION_RECEIPT_DRIFT")
    report = Path(args.report)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                      encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ProductVersionError as exc:
        print(f"[daily.runtime.product_version] BLOCKED {exc}")
        raise SystemExit(2)
