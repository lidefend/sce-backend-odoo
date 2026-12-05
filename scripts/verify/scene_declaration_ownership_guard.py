#!/usr/bin/env python3
"""Fail closed when an explicit Atomic Scene becomes a page producer."""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
DATA_GLOB = "addons/smart_construction_scene/data/*.xml"
SCENES_ROOT = "addons/smart_construction_scene/scenes"
COMPILER_PATH = "addons/smart_core/core/scene_entry_contract_compiler.py"
SCENE_PROVIDER_REGISTRY_PATH = "addons/smart_scene/core/scene_provider_registry.py"
ATOMIC = "atomic"
FORBIDDEN_ATOMIC_KEYS = {
    "action_specs",
    "blocks",
    "data_sources",
    "datasets",
    "layout",
    "page",
    "product_policy",
    "provider_refs",
    "providers",
    "related_scenes",
    "role_variants",
    "runtime_fetch_hints",
    "tiles",
    "zones",
}
ALLOWED_TARGET_KEYS = {
    "action_id",
    "action_xmlid",
    "menu_id",
    "menu_xmlid",
    "model",
    "record_id_from",
    "route",
    "view_type",
    "view_xmlid",
}
FORBIDDEN_OWNERSHIP_KEYS = {
    "acl",
    "fields",
    "model_definition",
    "record_rules",
    "security",
    "view_definition",
    "workflow",
}
RECORD_CONTEXT_KEY = re.compile(r"^[a-z][a-z0-9_]*$")


def _field(record: ET.Element, name: str) -> ET.Element | None:
    return next(
        (row for row in record.findall("field") if row.get("name") == name),
        None,
    )


def _local_ref(value: str) -> str:
    return str(value or "").strip().split(".")[-1]


def _payload_records(root: Path) -> tuple[dict[str, dict], dict[str, str]]:
    versions: dict[str, dict] = {}
    active_versions: dict[str, str] = {}
    for path in sorted(root.glob(DATA_GLOB)):
        try:
            tree = ET.parse(path)
        except ET.ParseError as exc:
            raise ValueError(f"{path}: invalid XML: {exc}") from exc
        for record in tree.getroot().iter("record"):
            model = str(record.get("model") or "").strip()
            record_id = str(record.get("id") or "").strip()
            if model == "sc.scene.version":
                payload_field = _field(record, "payload_json")
                expression = str(payload_field.get("eval") or "").strip() if payload_field is not None else ""
                if not record_id or not expression:
                    continue
                try:
                    payload = ast.literal_eval(expression)
                except (SyntaxError, ValueError) as exc:
                    raise ValueError(f"{path}:{record_id}: payload_json is not a literal declaration") from exc
                if not isinstance(payload, dict):
                    raise ValueError(f"{path}:{record_id}: payload_json must be an object")
                versions[record_id] = payload
            elif model == "sc.scene":
                active_field = _field(record, "active_version_id")
                active_ref = str(active_field.get("ref") or "").strip() if active_field is not None else ""
                if record_id and active_ref:
                    active_versions[record_id] = _local_ref(active_ref)
    return versions, active_versions


def audit(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    compiler = root / COMPILER_PATH
    if compiler.exists():
        errors.append(
            f"{COMPILER_PATH}: dormant composite page compiler must not exist"
        )
    provider_registry = root / SCENE_PROVIDER_REGISTRY_PATH
    if provider_registry.is_file():
        provider_source = provider_registry.read_text()
        if "project_dashboard_scene_content.py" in provider_source:
            errors.append(
                f"{SCENE_PROVIDER_REGISTRY_PATH}: project dashboard page provider fallback must not exist"
            )

    try:
        versions, active_versions = _payload_records(root)
    except ValueError as exc:
        return [str(exc)]

    active: list[tuple[str, dict]] = []
    for scene_id, version_id in sorted(active_versions.items()):
        payload = versions.get(version_id)
        if not payload:
            errors.append(f"{scene_id}: active Scene version {version_id} is missing")
            continue
        active.append((scene_id, payload))

    native_pair_owners: dict[tuple[str, str], list[str]] = {}
    atomic_owners: list[tuple[str, str, tuple[str, str]]] = []
    atomic_codes: set[str] = set()
    for scene_id, payload in active:
        code = str(payload.get("code") or "").strip()
        target = payload.get("target") if isinstance(payload.get("target"), dict) else {}
        menu_xmlid = str(target.get("menu_xmlid") or "").strip()
        action_xmlid = str(target.get("action_xmlid") or "").strip()
        if menu_xmlid or action_xmlid:
            native_pair_owners.setdefault((menu_xmlid, action_xmlid), []).append(
                code or scene_id
            )
        if str(payload.get("scene_type") or "").strip().lower() != ATOMIC:
            continue
        if code:
            atomic_codes.add(code)
        if not code:
            errors.append(f"{scene_id}: Atomic Scene code is required")
        forbidden = sorted(FORBIDDEN_ATOMIC_KEYS & set(payload))
        if forbidden:
            errors.append(
                f"{scene_id}: Atomic Scene declares page/composition facts: "
                + ", ".join(forbidden)
            )
        ownership = sorted(FORBIDDEN_OWNERSHIP_KEYS & set(payload))
        if ownership:
            errors.append(
                f"{scene_id}: Atomic Scene duplicates module ownership: "
                + ", ".join(ownership)
            )
        if not target:
            errors.append(f"{scene_id}: Atomic Scene target is required")
            continue
        unknown_target = sorted(set(target) - ALLOWED_TARGET_KEYS)
        if unknown_target:
            errors.append(
                f"{scene_id}: Atomic Scene target contains undeclared ownership: "
                + ", ".join(unknown_target)
            )
        if "entry_intent" in target or "intent" in target:
            errors.append(f"{scene_id}: Atomic Scene must not declare an entry intent")
        if not (menu_xmlid or action_xmlid):
            errors.append(f"{scene_id}: Atomic Scene requires a native Menu or Action")
        if not str(target.get("model") or "").strip():
            errors.append(f"{scene_id}: Atomic Scene requires a native model")
        if not str(target.get("view_type") or "").strip():
            errors.append(f"{scene_id}: Atomic Scene requires a native view type")
        record_id_from = str(target.get("record_id_from") or "").strip()
        if record_id_from and not RECORD_CONTEXT_KEY.fullmatch(record_id_from):
            errors.append(
                f"{scene_id}: record_id_from must be a declared context key"
            )
        if record_id_from and str(target.get("view_type") or "").strip().lower() != "form":
            errors.append(
                f"{scene_id}: record_id_from is only valid for a declared form view"
            )
        if menu_xmlid or action_xmlid:
            atomic_owners.append(
                (scene_id, code or scene_id, (menu_xmlid, action_xmlid))
            )

    for scene_id, code, pair in atomic_owners:
        owners = native_pair_owners.get(pair, [])
        if len(owners) > 1:
            errors.append(
                f"{scene_id}: Atomic Scene {code} shares native target with "
                + ", ".join(sorted(owners))
            )

    scene_asset_root = root / SCENES_ROOT
    if scene_asset_root.is_dir():
        for path in sorted(scene_asset_root.rglob("*.scene.yaml")):
            try:
                source = path.read_text(encoding="utf-8")
            except OSError as exc:
                errors.append(f"{path.relative_to(root)}: unreadable Scene asset: {exc}")
                continue
            declared_keys = {
                match.group(1)
                for match in re.finditer(
                    r"(?m)^\s*(?:scene_key|code):\s*['\"]?([^'\"\s#]+)",
                    source,
                )
            }
            for code in sorted(atomic_codes & declared_keys):
                errors.append(
                    f"{path.relative_to(root)}: Atomic Scene {code} must not retain "
                    "a page-producing Scene asset"
                )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    errors = audit(args.root.resolve())
    if errors:
        for error in errors:
            print(f"SCENE_DECLARATION_OWNERSHIP_GUARD=FAIL {error}", file=sys.stderr)
        return 1
    print("SCENE_DECLARATION_OWNERSHIP_GUARD=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
