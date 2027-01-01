#!/usr/bin/env python3
"""Start the GitHub qualification workflows; no local checkout, build or release."""

import argparse
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
from zoneinfo import ZoneInfo

REPOSITORY = "lidefend/sce-backend-odoo"
WORKFLOWS = ("public_guard.yml", "professional_quality_gate.yml", "frontend_release_gate.yml", "release_candidate_gate.yml")


def dispatch(head, slot, state, *, manual=False):
    if not re.fullmatch("[0-9a-f]{40}", head):
        raise ValueError("invalid main SHA")
    state.mkdir(parents=True, exist_ok=True)
    with (state / "dispatch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        receipt = state / (slot + ".json")
        previous = json.loads(receipt.read_text()) if receipt.exists() and not manual else {}
        if previous.get("sent") == list(WORKFLOWS):
            return
        sent = previous.get("sent", []) if previous.get("head") == head else []
        for workflow in WORKFLOWS:
            if workflow in sent:
                continue
            live = subprocess.check_output(["gh", "api", f"repos/{REPOSITORY}/git/ref/heads/main",
                                            "--jq", ".object.sha"], text=True).strip()
            if live != head:
                raise ValueError("main advanced during dispatch")
            subprocess.run(["gh", "workflow", "run", workflow, "--repo", REPOSITORY, "--ref", "main"], check=True)
            sent.append(workflow)
            tmp = receipt.with_suffix(".tmp")
            tmp.write_text(json.dumps({"head":head, "sent":sent}) + "\n")
            os.replace(tmp, receipt)
        print(f"Dispatched GitHub qualification for {head}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manual", action="store_true", help="start a fresh qualification even after today's timer")
    args = parser.parse_args()
    head = subprocess.check_output(["gh", "api", f"repos/{REPOSITORY}/git/ref/heads/main",
                                    "--jq", ".object.sha"], text=True).strip()
    now = datetime.now(ZoneInfo("Asia/Shanghai"))
    slot = now.strftime("manual-%Y%m%d-%H%M%S-%f" if args.manual else "%Y-%m-%d")
    dispatch(head, slot, Path.home() / ".local/state/sce-qualified-release", manual=args.manual)
