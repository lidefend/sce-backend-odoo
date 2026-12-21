#!/usr/bin/env python3
"""Allocate one retry-safe RC number for each daily runtime deployment."""

from __future__ import annotations

import argparse
import inspect
import json
import os
import re
import shlex
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")
RC_VERSION = re.compile(r"^(\d+\.\d+\.\d+)-rc\.(\d+)$")
SSH_HOST = re.compile(r"^[A-Za-z0-9._-]+$")
CONFIRMATION = "PREPARE_NEXT_DAILY_RUNTIME_RC"
REMOTE_ROOT = "/opt/projects/repos/sce-product-odoo"


class ProductVersionError(RuntimeError):
    pass


def parse_rc(value: str) -> tuple[str, int]:
    match = RC_VERSION.fullmatch(str(value or "").strip())
    if not match:
        raise ProductVersionError("DAILY_PRODUCT_VERSION_INVALID")
    return match.group(1), int(match.group(2))


def version_plan(
    records: list[dict],
    *,
    base_version: str,
    expected_sha: str,
) -> dict:
    """Choose the next RC without advancing twice for one source revision."""
    base_core, base_rc = parse_rc(base_version)
    base_core_key = tuple(int(part) for part in base_core.split("."))
    parsed = []
    for row in records:
        value = str(row.get("product_version") or "").strip()
        if not value:
            parsed.append((row, "", 0, None))
            continue
        core, rc = parse_rc(value)
        parsed.append((row, value, rc, core))
    if any(
        core and tuple(int(part) for part in core.split(".")) > base_core_key
        for _row, _value, _rc, core in parsed
    ):
        raise ProductVersionError("DAILY_PRODUCT_VERSION_BASE_DRIFT")
    versions = [
        rc for _row, _value, rc, core in parsed if rc and core == base_core
    ]
    targets = [(row, value, rc, core) for row, value, rc, core in parsed
               if str(row.get("deployment_sha") or "") == expected_sha and rc]
    if targets:
        target_values = {value for _row, value, _rc, _core in targets}
        target_cores = {core for _row, _value, _rc, core in targets}
        if len(target_values) != 1 or target_cores != {base_core}:
            raise ProductVersionError("DAILY_PRODUCT_VERSION_TARGET_DRIFT")
        selected = next(iter(target_values))
        _core, selected_rc = parse_rc(selected)
        if selected_rc < base_rc:
            raise ProductVersionError("DAILY_PRODUCT_VERSION_REGRESSION")
        if versions and max(versions) > selected_rc:
            raise ProductVersionError("DAILY_PRODUCT_VERSION_REGRESSION")
        # The deployment SHA is recorded in the build environment. Duty
        # environments intentionally carry only the selected product version;
        # requiring every duty to repeat the SHA would make an ordinary refresh
        # look like a partial write and rewrite identical files on every retry.
        action = (
            "reuse"
            if all(value == selected for _row, value, _rc, _core in parsed)
            else "repair"
        )
        return {
            "action": action,
            "product_version": selected,
            "rc_number": selected_rc,
            "previous_rc_number": max(versions) if versions else base_rc,
        }
    next_rc = max([base_rc, *versions]) + 1
    return {
        "action": "allocate",
        "product_version": f"{base_core}-rc.{next_rc}",
        "rc_number": next_rc,
        "previous_rc_number": max(versions) if versions else base_rc,
    }


VERSION_PLAN_SOURCE = (
    "class ProductVersionError(RuntimeError):\n"
    "    pass\n\n"
    "def parse_rc(value):\n"
    "    match = RC_VERSION.fullmatch(str(value or '').strip())\n"
    "    if not match:\n"
    "        raise RuntimeError('DAILY_PRODUCT_VERSION_INVALID')\n"
    "    return match.group(1), int(match.group(2))\n\n"
    + inspect.getsource(version_plan)
)


REMOTE_PROGRAM = r'''
import fcntl, json, os, re, shutil, sys, tempfile
from pathlib import Path

(expected_sha, duties_arg, base_version, build_env_path, remote_root) = sys.argv[1:6]
root = Path(remote_root)
if str(root) != "/opt/projects/repos/sce-product-odoo" or not root.is_dir():
    raise SystemExit("DAILY_PRODUCT_VERSION_REMOTE_ROOT_INVALID")
if not re.fullmatch(r"[0-9a-f]{40}", expected_sha):
    raise SystemExit("DAILY_PRODUCT_VERSION_EXPECTED_SHA_INVALID")
RC_VERSION = re.compile(r"^(\d+\.\d+\.\d+)-rc\.(\d+)$")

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
    parser.add_argument("--base-version", default=(ROOT / "VERSION").read_text(encoding="utf-8").strip())
    parser.add_argument("--build-env", default="/opt/projects/repos/sce-product-odoo/.env.dev")
    parser.add_argument("--report", required=True)
    args = parser.parse_args(argv)
    if os.environ.get("CONFIRM_DAILY_RUNTIME_PRODUCT_VERSION") != CONFIRMATION:
        raise ProductVersionError("exact daily runtime product-version confirmation is required")
    if not FULL_SHA.fullmatch(args.expected_sha or ""):
        raise ProductVersionError("expected source revision must be a full lowercase SHA")
    if not SSH_HOST.fullmatch(args.ssh_host or ""):
        raise ProductVersionError("ssh host is invalid")
    parse_rc(args.base_version)
    payload = run_remote(
        args.ssh_host,
        args.expected_sha,
        args.duties,
        args.base_version,
        args.build_env,
    )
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
