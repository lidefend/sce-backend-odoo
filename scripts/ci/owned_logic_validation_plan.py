#!/usr/bin/env python3
"""Publish an exact-head plan from the shared owned-logic validation baseline."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ci.contract_mechanism_impact import (
    assert_product_fact_closure_selectors,
    product_fact_closure_scope,
)
from scripts.ops.owned_logic_validation import load_baseline, offline_targets


SHA = re.compile(r"^[0-9a-f]{40}$")


def exact(value: str, label: str, *, allow_empty: bool = False) -> str:
    if allow_empty and not value:
        return ""
    if not SHA.fullmatch(value or ""):
        raise ValueError(f"{label} must be a full lowercase SHA")
    return value


def build_plan(*, base: str, head: str, channel: str, root: Path = ROOT) -> dict:
    exact(base, "base", allow_empty=True)
    exact(head, "head")
    current = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if current != head:
        raise ValueError("planned head differs from checked-out HEAD")
    baseline = load_baseline()
    target_list = offline_targets(channel, payload=baseline)
    if not target_list:
        raise ValueError("owned-logic channel has no offline validation target")
    if any(
        baseline["target_contracts"][target]["kind"] == "runtime"
        for target in target_list
    ):
        raise ValueError("owned-logic runtime targets require the product fact closure lane")
    product_closure = None
    if base and channel == "backend":
        changed = subprocess.run(
            ["git", "-C", str(root), "diff", "--name-only", "--no-renames", "-z", f"{base}...{head}", "--"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.split("\0")
        product_closure = product_fact_closure_scope(changed, root=root, base=base, head=head)

    if product_closure:
        assert_product_fact_closure_selectors(product_closure, product_closure["selectors"])
        # The product fact closure lane owns installation and reconciliation.
        # This plan remains an offline baseline for every candidate.
        if any(target.endswith(".orm") for target in target_list):
            raise ValueError("invalid owned-logic target selection for product fact closure")

    semantic = {
        "schema_version": "owned-logic-validation-plan/v1",
        "baseline_id": baseline["id"],
        "base": base,
        "head": head,
        "channel": channel,
        "targets": target_list,
    }
    if product_closure:
        semantic["product_fact_closure"] = product_closure
    encoded = json.dumps(semantic, sort_keys=True, separators=(",", ":")).encode()
    semantic["plan_sha256"] = hashlib.sha256(encoded).hexdigest()
    return semantic


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="")
    parser.add_argument("--head", required=True)
    parser.add_argument("--channel", required=True, choices=("backend", "frontend", "tooling"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--github-output")
    args = parser.parse_args()
    plan = build_plan(base=args.base, head=args.head, channel=args.channel)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if args.github_output:
        flat = json.dumps(plan["targets"], separators=(",", ":"))
        with Path(args.github_output).open("a", encoding="utf-8") as handle:
            handle.write(f"owned_logic_targets_json={flat}\n")
            handle.write(f"owned_logic_plan_sha256={plan['plan_sha256']}\n")
            closure = plan.get("product_fact_closure") or {}
            configuration_scope = closure.get("configuration_fact_scope")
            native_field_scope = closure.get("native_field_scope")
            handle.write(
                "configuration_fact_scope_json="
                + json.dumps(
                    configuration_scope,
                    ensure_ascii=True,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            )
            handle.write(
                "native_field_scope_json="
                + json.dumps(
                    native_field_scope,
                    ensure_ascii=True,
                    sort_keys=True,
                    separators=(",", ":"),
                )
                + "\n"
            )
            handle.write(
                "product_fact_only="
                + str(closure.get("product_fact_only") is True).lower()
                + "\n"
            )
            handle.write(
                "product_fact_closure_required="
                + ("true" if closure else "false")
                + "\n"
            )
    print(json.dumps(plan, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
