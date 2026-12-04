#!/usr/bin/env python3
"""Fail closed if the retired business-category fact source reappears."""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
PRODUCTION_ROOTS = (
    ROOT / "addons" / "smart_core",
    ROOT / "addons" / "smart_construction_core",
    ROOT / "addons" / "smart_construction_scene",
    ROOT / "frontend" / "apps" / "web" / "src",
    ROOT / "config",
    ROOT / "docs" / "architecture" / "unified_page_contract_v2",
)
TEXT_SUFFIXES = {".py", ".xml", ".json", ".ts", ".vue"}
FORBIDDEN_TOKENS = (
    "sc.business.category",
    "business_category_id",
    "business_category_code",
    "business_category_options",
    "business_category_policy",
    "form_policy_json",
)
SCENARIO_ENTRY_FILE = (
    ROOT
    / "addons"
    / "smart_construction_core"
    / "models"
    / "support"
    / "product_scenario.py"
)
SCENARIO_ENTRY_ALLOWED_FIELDS = {
    "scenario_id",
    "menu_id",
    "menu_xmlid",
    "intent",
    "sequence",
    "center_key",
    "center_name",
    "center_sequence",
}
SCENARIO_ENTRY_POLICY_MARKERS = (
    "policy",
    "default_values",
    "attachment",
    "approval",
    "visibility",
    "permission",
    "route",
    "action_xmlid",
    "model",
)


def production_files():
    for root in PRODUCTION_ROOTS:
        for path in root.rglob("*"):
            if (
                path.is_file()
                and path.suffix in TEXT_SUFFIXES
                and "__pycache__" not in path.parts
                and "tests" not in path.parts
            ):
                yield path


def scenario_entry_fields():
    tree = ast.parse(SCENARIO_ENTRY_FILE.read_text(encoding="utf-8"))
    for node in tree.body:
        if not isinstance(node, ast.ClassDef) or node.name != "ScProductScenarioEntry":
            continue
        fields = set()
        for statement in node.body:
            if not isinstance(statement, (ast.Assign, ast.AnnAssign)):
                continue
            targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
            for target in targets:
                if isinstance(target, ast.Name) and target.id != "_name":
                    value = ast.unparse(statement.value)
                    if "fields." in value:
                        fields.add(target.id)
        return fields
    return None


def validate() -> list[str]:
    errors = []
    retired_model_file = (
        ROOT
        / "addons"
        / "smart_construction_core"
        / "models"
        / "support"
        / "business_category.py"
    )
    if retired_model_file.exists():
        errors.append(f"retired model file still exists: {retired_model_file.relative_to(ROOT)}")

    for path in production_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for token in FORBIDDEN_TOKENS:
            if token in text:
                errors.append(
                    f"{path.relative_to(ROOT)} contains retired token {token!r}"
                )
        if path.suffix == ".json" and text.strip():
            try:
                json.loads(text)
            except json.JSONDecodeError as exc:
                errors.append(f"{path.relative_to(ROOT)} is invalid JSON: {exc}")
        if path.suffix == ".xml" and re.search(
            r"(menu|action)_sc_business_category", text
        ):
            errors.append(f"{path.relative_to(ROOT)} exposes a retired category entry")

    fields = scenario_entry_fields()
    if fields is None:
        errors.append("ScProductScenarioEntry model was not found")
    else:
        unexpected = sorted(fields - SCENARIO_ENTRY_ALLOWED_FIELDS)
        if unexpected:
            errors.append(
                "scenario entry carries non-projection facts: "
                + ", ".join(unexpected)
            )
        for field_name in fields:
            normalized = field_name.lower()
            if any(marker in normalized for marker in SCENARIO_ENTRY_POLICY_MARKERS):
                errors.append(
                    f"scenario entry field {field_name!r} carries policy semantics"
                )
    return errors


def main() -> int:
    errors = validate()
    if errors:
        for error in errors:
            print(f"ERROR {error}", file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "guard": "business_category_retirement_guard",
                "status": "PASS",
                "scenario_entry_fields": sorted(scenario_entry_fields() or ()),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
