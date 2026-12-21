#!/usr/bin/env python3
"""Guard workflow inventory method coverage against backend profiles."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

from workflow_contract_profile_loader import load_profiles


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_SERVICE = ROOT / "addons/smart_construction_core/models/support/workflow_contract_service.py"
WORKFLOW_INVENTORY = ROOT / "scripts/audit/workflow_state_inventory.py"


def _literal_module_attr(path: Path, attr_name: str):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id == attr_name:
                return ast.literal_eval(node.value)
    raise ValueError(f"missing {attr_name} in {path}")


def main() -> int:
    profiles = load_profiles(WORKFLOW_SERVICE)
    inventory_methods = set(_literal_module_attr(WORKFLOW_INVENTORY, "WORKFLOW_METHOD_NAMES"))
    profile_methods = {
        method
        for profile in profiles.values()
        for method in (profile.get("method_by_action") or {}).values()
        if method
    }
    missing = sorted(profile_methods - inventory_methods)
    if missing:
        print(
            "[workflow_inventory_profile_method_guard] FAIL missing inventory methods: %s"
            % ", ".join(missing),
            file=sys.stderr,
        )
        return 1
    print(
        "[workflow_inventory_profile_method_guard] PASS profile_methods=%s inventory_methods=%s"
        % (len(profile_methods), len(inventory_methods))
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
