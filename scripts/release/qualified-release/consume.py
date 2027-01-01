"""Read a trusted candidate gate from GitHub; run its exact mainline release tools."""

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

REPOSITORY = "lidefend/sce-backend-odoo"
WORKFLOW = "release_candidate_gate.yml"
ORIGIN = f"https://github.com/{REPOSITORY}.git"
MIRROR = "git@gitee.com:leegege/sce-product-odoo.git"


def output(*args, cwd=None):
    return subprocess.check_output(args, text=True, cwd=cwd).strip()


def api(path):
    return json.loads(output("gh", "api", f"repos/{REPOSITORY}/{path}"))


def gate_attempt(manifest, head):
    if (manifest.get("expected_main") != head or manifest.get("repository") != REPOSITORY
            or manifest.get("event") != "workflow_dispatch" or manifest.get("head_branch") != "main"):
        raise ValueError("dispatch manifest identity mismatch")
    gates = [row for row in manifest["workflows"] if row["workflow"] == WORKFLOW]
    if len(gates) != 1 or any(row.get("conclusion") != "success" for row in manifest["workflows"]):
        raise ValueError("qualification is incomplete")
    return gates[0]


def qualify_and_publish(state, head, slot):
    if not re.fullmatch("[0-9a-f]{40}", head):
        raise ValueError("invalid GitHub main identity")
    work = state / head
    with tempfile.TemporaryDirectory(dir=state) as tmp:
        if not work.exists():
            fresh = Path(tmp) / "source"
            subprocess.run(["git", "clone", "--single-branch", "--branch", "main", ORIGIN, str(fresh)], check=True)
            subprocess.run(["git", "remote", "add", "gitee-mirror", MIRROR], cwd=fresh, check=True)
            fresh.rename(work)
        if (output("git", "rev-parse", "HEAD", cwd=work) != head
                or output("git", "branch", "--show-current", cwd=work) != "main"
                or output("git", "status", "--porcelain", cwd=work)
                or output("git", "remote", "get-url", "origin", cwd=work) != ORIGIN
                or output("git", "remote", "get-url", "gitee-mirror", cwd=work) != MIRROR):
            raise ValueError("release checkout identity mismatch")
        receipt = state / f"{slot}-{head}.result.json"
        if receipt.exists():
            return json.loads(receipt.read_text())["version_pr_merge"]
        manifest = state / f"{slot}-{head}.dispatch.json"
        args = [f"EXPECTED_MAIN={head}", f"MAIN_FULL_RELEASE_MANIFEST={manifest}"]
        if not manifest.exists():
            subprocess.run(["make", "release.main_full.dispatch", *args], cwd=work, check=True)
        subprocess.run(["make", "release.main_full.verify", *args], cwd=work, check=True)
        gate = gate_attempt(json.loads(manifest.read_text()), head)
        name = f"release-condition-{int(gate['run_id'])}-{int(gate['attempt'])}-{head}"
        subprocess.run(["gh", "run", "download", str(gate["run_id"]), "--repo", REPOSITORY,
                        "--name", name, "--dir", tmp], check=True)
        condition = Path(tmp) / "release-condition.json"
        if not condition.is_file() or condition.is_symlink():
            raise ValueError("release condition artifact is missing")
        result = Path(tmp) / "result.json"
        subprocess.run(["python3", "scripts/release/publish_qualified_release.py", str(condition),
                        head, "workflow_dispatch", str(result)], cwd=work, check=True)
        next_main = json.loads(result.read_text())["version_pr_merge"]
        os.replace(result, receipt)
        return next_main


def main():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    mode = api("actions/variables/SCE_NIGHTLY_TRIGGER")["value"]
    if mode != "local":
        raise ValueError("local nightly trigger is not enabled for the repository")
    state = Path.home() / ".local/state/sce-qualified-release"
    state.mkdir(parents=True, exist_ok=True)
    head = api("git/ref/heads/main")["object"]["sha"]
    slot = datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    landing = qualify_and_publish(state, head, slot)
    if landing and qualify_and_publish(state, landing, slot):
        raise ValueError("version qualification unexpectedly requested another increment")


if __name__ == "__main__":
    main()
