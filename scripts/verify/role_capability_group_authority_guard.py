#!/usr/bin/env python3
"""Enforce role -> capability-group -> native Odoo group authority."""

from __future__ import annotations

import ast
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
MODULE_ROOT = ROOT / "addons/smart_construction_core"
MANIFEST = MODULE_ROOT / "__manifest__.py"
CAPABILITY_AUTHORIZATIONS = MODULE_ROOT / "services/business_role_capabilities.py"
DEFAULT_MODULE = "smart_construction_core."
REF_CALL = re.compile(r"ref\(\s*'([^']+)'\s*\)")
ACTION_GROUP_DATA = "security/action_groups_patch.xml"
MENU_PARITY_DATA = "data/menu_action_group_parity.xml"


def _qualify(xmlid: str) -> str:
    value = str(xmlid or "").strip()
    if not value:
        return ""
    return value if "." in value else DEFAULT_MODULE + value


def manifest_group_xml_paths(manifest: Path = MANIFEST) -> list[Path]:
    body = ast.literal_eval(manifest.read_text(encoding="utf-8"))
    return [
        manifest.parent / relative
        for relative in (body.get("data") or [])
        if str(relative).endswith(".xml")
    ]


def _commands(eval_text: str) -> list[tuple]:
    normalized = REF_CALL.sub(
        lambda match: repr(_qualify(match.group(1))),
        str(eval_text or ""),
    )
    try:
        value = ast.literal_eval(normalized)
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"invalid implied_ids eval: {eval_text!r}") from exc
    return value if isinstance(value, list) else []


def group_graph(paths: list[Path]) -> dict[str, set[str]]:
    graph: dict[str, set[str]] = {}
    for path in paths:
        if not path.is_file():
            continue
        root = ET.parse(path).getroot()
        for record in root.findall(".//record[@model='res.groups']"):
            group = _qualify(record.get("id") or "")
            if not group:
                continue
            edges = graph.setdefault(group, set())
            for field in record.findall("field[@name='implied_ids']"):
                for command in _commands(field.get("eval") or ""):
                    if not isinstance(command, (list, tuple)) or not command:
                        continue
                    operation = int(command[0])
                    if operation == 6 and len(command) >= 3:
                        edges.clear()
                        edges.update(_qualify(item) for item in command[2] or [])
                    elif operation == 4 and len(command) >= 2:
                        payload = command[1]
                        values = payload if isinstance(payload, (list, tuple)) else [payload]
                        edges.update(_qualify(item) for item in values if str(item).strip())
                    elif operation == 3 and len(command) >= 2:
                        payload = command[1]
                        values = payload if isinstance(payload, (list, tuple)) else [payload]
                        edges.difference_update(
                            _qualify(item) for item in values if str(item).strip()
                        )
    return graph


def replay_drift_violations(paths: list[Path]) -> list[dict]:
    """Every XML write must preserve the graph during unchanged reload."""
    graph = group_graph(paths)
    errors = []
    for path in paths:
        if not path.is_file():
            continue
        for record in ET.parse(path).findall(".//record[@model='res.groups']"):
            group = _qualify(record.get("id") or "")
            for field in record.findall("field[@name='implied_ids']"):
                before = set(graph[group])
                for command in _commands(field.get("eval") or ""):
                    operation = int(command[0])
                    if operation == 6:
                        graph[group] = {_qualify(value) for value in command[2]}
                    elif operation in (3, 4):
                        values = command[1] if isinstance(command[1], (list, tuple)) else [command[1]]
                        values = {_qualify(value) for value in values}
                        if operation == 4:
                            graph[group].update(values)
                        else:
                            graph[group].difference_update(values)
                if graph[group] != before:
                    errors.append({
                        "code": "GROUP_DEFINITION_REPLAY_DRIFT",
                        "group": group,
                        "path": str(path),
                    })
    return errors


def reference_order_violations(paths: list[Path]) -> list[dict]:
    defined = set()
    errors = []
    for path in paths:
        if not path.is_file():
            continue
        root = ET.parse(path).getroot()
        for record in root.findall(".//record[@model='res.groups']"):
            group = _qualify(record.get("id") or "")
            for field in record.findall("field[@name='implied_ids']"):
                for command in _commands(field.get("eval") or ""):
                    if not isinstance(command, (list, tuple)) or not command:
                        continue
                    if int(command[0]) not in {4, 6}:
                        continue
                    payload = (
                        command[2]
                        if int(command[0]) == 6 and len(command) >= 3
                        else command[1]
                    )
                    values = payload if isinstance(payload, (list, tuple)) else [payload]
                    for target in values:
                        target = _qualify(target)
                        if target.startswith(DEFAULT_MODULE) and target not in defined:
                            errors.append({
                                "code": "GROUP_REFERENCE_BEFORE_DEFINITION",
                                "group": group,
                                "target": target,
                                "file": path.relative_to(ROOT).as_posix(),
                            })
            if group:
                defined.add(group)
    return errors


def _kind(group: str) -> str:
    if ".group_sc_role_" in group or group.endswith(".group_sc_business_full"):
        return "role"
    if ".group_sc_cap_" in group or group.endswith(".group_sc_internal_user"):
        return "capability"
    return "native_or_other"


def violations(graph: dict[str, set[str]]) -> list[dict]:
    errors: list[dict] = []
    retired_tokens = (".group_sc_entry_p", ".group_sc_cap_entry_scope_")
    for group, targets in sorted(graph.items()):
        if any(token in group for token in retired_tokens):
            errors.append({
                "code": "RETIRED_ENTRY_VISIBILITY_GROUP",
                "group": group,
            })
        kind = _kind(group)
        for target in sorted(targets):
            if any(token in target for token in retired_tokens):
                errors.append({
                    "code": "RETIRED_ENTRY_VISIBILITY_EDGE",
                    "group": group,
                    "target": target,
                })
            target_kind = _kind(target)
            if kind == "role" and target_kind not in {"role", "capability"}:
                errors.append({
                    "code": "ROLE_DIRECT_PERMISSION_EDGE",
                    "group": group,
                    "target": target,
                    "target_kind": target_kind,
                })
            elif kind == "capability" and target_kind == "role":
                errors.append({
                    "code": "CAPABILITY_TO_ROLE_EDGE",
                    "group": group,
                    "target": target,
                })
    return errors


def retired_authorization_violations() -> list[dict]:
    text = CAPABILITY_AUTHORIZATIONS.read_text(encoding="utf-8")
    return [
        {"code": "RETIRED_ENTRY_AUTHORIZATION_REFERENCE", "token": token}
        for token in (
            "group_sc_cap_entry_scope_",
            "group_sc_entry_p",
        )
        if token in text
    ]


def manifest_menu_parity_violations(manifest: Path = MANIFEST) -> list[dict]:
    body = ast.literal_eval(manifest.read_text(encoding="utf-8"))
    data = [str(item) for item in body.get("data") or []]
    errors: list[dict] = []
    if MENU_PARITY_DATA not in data:
        errors.append({"code": "MENU_ACTION_PARITY_DATA_MISSING"})
    if ACTION_GROUP_DATA not in data:
        errors.append({"code": "ACTION_GROUP_PATCH_DATA_MISSING"})
    if (
        ACTION_GROUP_DATA in data
        and MENU_PARITY_DATA in data
        and data.index(ACTION_GROUP_DATA) > data.index(MENU_PARITY_DATA)
    ):
        errors.append({"code": "MENU_ACTION_PARITY_BEFORE_ACTION_GROUPS"})
    retired_data = {
        "security/sc_entry_groups.xml",
        "data/menu_entry_group_rebinding.xml",
    }
    for relative in sorted(retired_data & set(data)):
        errors.append({"code": "RETIRED_ENTRY_DATA_INSTALLED", "path": relative})
    return errors


def main() -> int:
    paths = manifest_group_xml_paths()
    report = reference_order_violations(paths)
    report.extend(violations(group_graph(paths)))
    report.extend(replay_drift_violations(paths))
    report.extend(retired_authorization_violations())
    report.extend(manifest_menu_parity_violations())
    if (
        MODULE_ROOT / "data/menu_entry_group_rebinding.json"
    ).exists():
        report.append({"code": "PARALLEL_MENU_VISIBILITY_MAPPING_PRESENT"})
    if report:
        print("role_capability_group_authority_guard FAIL")
        for row in report:
            print(f"  - {row}")
        return 1
    print(
        "role_capability_group_authority_guard PASS: "
        "role identities only compose capability groups; "
        "no parallel menu visibility authority remains"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
