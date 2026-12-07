#!/usr/bin/env python3
"""Read-only ownership audit for the two construction P1 modules."""
from __future__ import annotations

import argparse
import ast
import csv
import importlib.util
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
import re
import subprocess
from typing import Any, Iterable
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
MODULES = {
    "smart_core": ROOT / "addons" / "smart_core",
    "smart_construction_core": ROOT / "addons" / "smart_construction_core",
    "smart_construction_scene": ROOT / "addons" / "smart_construction_scene",
}
P1_MODULES = ("smart_construction_core", "smart_construction_scene")
DEFAULT_OUTPUT = ROOT / "docs" / "audit" / "p1_core_scene_ownership_closure_01"

PRODUCT_MODEL_PREFIXES = (
    "sc.scene",
    "sc.capability",
    "sc.product.scenario",
    "sc.business.role",
    "sc.user.role.assignment",
)
PRODUCT_FILE_TOKENS = (
    "product_menu",
    "formal_business_product",
    "primary_center",
    "scenario_product",
    "product_scenario",
    "business_role",
    "product_default",
    "default_role",
    "role_catalog",
    "role_surface",
    "business_capability",
    "product_policy",
    "product_center",
    "product_capability",
    "locked_menu_policy",
    "scenario_surface",
    "menu_scene",
    "scene_registry",
)
NATIVE_EXPRESSION_MODELS = {
    "ir.ui.menu",
    "ir.ui.view",
    "ir.actions.act_window",
    "ir.actions.client",
    "ir.actions.server",
    "ir.actions.report",
}


def text(value: Any) -> str:
    return str(value or "").strip()


def module_of(path: Path) -> str:
    relative = path.relative_to(ROOT / "addons")
    return relative.parts[0]


def read_manifest(module: str) -> dict[str, Any]:
    path = MODULES[module] / "__manifest__.py"
    if not path.is_file():
        return {}
    try:
        value = ast.literal_eval(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def target_owner_for_model(model: str, *, module: str = "") -> tuple[str, str]:
    if not model:
        return "review", "model identity unresolved"
    if module == "smart_core":
        return "smart_core", "platform model"
    if any(model == prefix or model.startswith(prefix + ".") for prefix in PRODUCT_MODEL_PREFIXES):
        return "smart_construction_scene", "product/Scene model"
    if model.startswith("sc.product.policy") or model == "sc.edition.release.snapshot":
        return "smart_core", "generic release mechanism"
    if model in NATIVE_EXPRESSION_MODELS:
        return "smart_construction_core", "native Odoo expression"
    return "smart_construction_core", "construction business capability"


def target_owner_for_file(module: str, path: Path, models: Iterable[str]) -> tuple[str, str]:
    if module == "smart_core":
        return module, "platform mechanism"
    model_owners = {target_owner_for_model(model)[0] for model in models if model}
    if model_owners == {"smart_construction_scene"}:
        return "smart_construction_scene", "defines product/Scene model"
    if model_owners == {"smart_core"}:
        return "smart_core", "defines generic release model"
    if model_owners == {"smart_construction_core"}:
        return "smart_construction_core", "defines construction capability"
    if len(model_owners) > 1:
        return "mixed", "defines models across ownership domains"
    relative = path.relative_to(MODULES[module]).as_posix().lower()
    name = path.name.lower()
    if module == "smart_construction_core":
        if any(token in relative or token in name for token in PRODUCT_FILE_TOKENS):
            return "smart_construction_scene", "product catalog/assembly asset"
    if module == "smart_construction_scene":
        if path.suffix == ".py" and path.name == "__manifest__.py":
            return module, "module manifest"
        return module, "Scene product layer"
    return "review", "unclassified"


def iter_module_files(module: str) -> Iterable[Path]:
    base = MODULES[module]
    for path in sorted(base.rglob("*")):
        if not path.is_file():
            continue
        if "__pycache__" in path.parts:
            continue
        if path.suffix in {".pyc", ".pyo"}:
            continue
        yield path


def parse_python(path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return [], [], []
    models: list[dict[str, Any]] = []
    imports: list[dict[str, Any]] = []
    strings: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            model_name = ""
            inherits: list[str] = []
            bases = [
                base.attr if isinstance(base, ast.Attribute) else base.id
                for base in node.bases
                if isinstance(base, (ast.Attribute, ast.Name))
            ]
            is_odoo_model = any(
                str(base).endswith(("Model", "TransientModel", "AbstractModel"))
                for base in bases
            )
            for item in node.body:
                if not isinstance(item, (ast.Assign, ast.AnnAssign)):
                    continue
                targets = item.targets if isinstance(item, ast.Assign) else [item.target]
                names = {target.id for target in targets if isinstance(target, ast.Name)}
                value = item.value
                if "_name" in names and isinstance(value, ast.Constant) and isinstance(value.value, str):
                    model_name = value.value.strip()
                if "_inherit" in names:
                    if isinstance(value, ast.Constant) and isinstance(value.value, str):
                        inherits = [value.value.strip()]
                    elif isinstance(value, (ast.List, ast.Tuple)):
                        inherits = [
                            str(entry.value).strip()
                            for entry in value.elts
                            if isinstance(entry, ast.Constant) and isinstance(entry.value, str)
                        ]
            if is_odoo_model and (model_name or inherits):
                models.append({
                    "class_name": node.name,
                    "model": model_name or (inherits[0] if len(inherits) == 1 else ""),
                    "name": model_name,
                    "inherit": inherits,
                    "line": node.lineno,
                })
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.append({"kind": "python_import", "value": alias.name, "line": node.lineno})
        elif isinstance(node, ast.ImportFrom):
            value = "." * int(node.level or 0) + text(node.module)
            imports.append({"kind": "python_from", "value": value, "line": node.lineno})
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            value = node.value.strip()
            if value.startswith(("odoo.addons.", "sc.", "smart_construction_", "smart_core")):
                strings.append(value)
    return models, imports, strings


def parse_xml(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError, UnicodeDecodeError):
        return [], []
    records: list[dict[str, Any]] = []
    referenced_modules: list[str] = []
    for node in root.iter():
        for key, value in node.attrib.items():
            if key in {"ref", "parent", "action", "groups", "group", "menu", "view_id"} or key.endswith("_id"):
                for xmlid in re.findall(r"[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_.]*", text(value)):
                    referenced_modules.append(xmlid.split(".", 1)[0])
        if node.tag not in {"record", "menuitem"} or not node.get("id"):
            continue
        model = text(node.get("model"))
        if node.tag == "menuitem":
            model = "ir.ui.menu"
        refs: set[str] = set()
        fields: dict[str, str] = {}
        for field_node in node.iter("field"):
            field_name = text(field_node.get("name"))
            if field_name:
                field_value = text(field_node.get("ref") or field_node.text or field_node.get("eval"))
                if field_value:
                    fields[field_name] = field_value
            for ref in re.findall(r"[A-Za-z_][A-Za-z0-9_]*\.[A-Za-z_][A-Za-z0-9_.]*", text(field_node.get("ref"))):
                refs.add(ref)
            for ref in re.findall(r"ref\(['\"]([^'\"]+)['\"]\)", text(field_node.get("eval"))):
                refs.add(ref)
        records.append({
            "xmlid": text(node.get("id")),
            "model": model,
            "refs": sorted(refs),
            "fields": fields,
        })
    return records, sorted(set(referenced_modules))


def parse_csv_acl(path: Path) -> list[dict[str, Any]]:
    try:
        with path.open(encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle))
    except (OSError, UnicodeDecodeError, csv.Error):
        return []
    result: list[dict[str, Any]] = []
    for line_no, row in enumerate(rows, start=1):
        if len(row) < 5 or row[0].strip() in {"id", ""}:
            continue
        result.append({
            "xmlid": row[0].strip(),
            "model": row[2].strip().removeprefix("model_").replace("_", "."),
            "group": row[3].strip(),
            "line": line_no,
        })
    return result


def product_capability_groups() -> dict[str, list[str]]:
    path = MODULES["smart_construction_core"] / "services" / "business_capability_catalog.py"
    try:
        spec = importlib.util.spec_from_file_location("p1_ownership_capability_catalog", path)
        if spec is None or spec.loader is None:
            return {}
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        rows = getattr(module, "BUSINESS_CAPABILITIES", ())
    except Exception:
        return {}
    result: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        if not isinstance(row, dict):
            continue
        group = text(row.get("group_xmlid"))
        key = text(row.get("key"))
        if group and key:
            result[group].append(key)
    return result


@dataclass
class Audit:
    file_rows: list[dict[str, Any]] = field(default_factory=list)
    model_rows: list[dict[str, Any]] = field(default_factory=list)
    data_rows: list[dict[str, Any]] = field(default_factory=list)
    dependency_rows: list[dict[str, Any]] = field(default_factory=list)
    permission_group_rows: list[dict[str, Any]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)


def add_dependency(audit: Audit, source: str, target: str, kind: str, evidence: str, status: str, detail: str = "") -> None:
    audit.dependency_rows.append({
        "source_module": source,
        "target_module": target,
        "kind": kind,
        "evidence": evidence,
        "status": status,
        "detail": detail,
    })


def audit() -> Audit:
    result = Audit()
    manifests = {module: read_manifest(module) for module in MODULES}
    for module, manifest in manifests.items():
        for dependency in manifest.get("depends") or []:
            if dependency not in MODULES:
                continue
            status = "allowed"
            if module == "smart_core" and dependency in P1_MODULES:
                status = "violation"
            elif module == "smart_construction_core" and dependency == "smart_construction_scene":
                status = "violation"
            elif module == "smart_construction_scene" and dependency == "smart_construction_core":
                status = "expected"
            add_dependency(
                result,
                module,
                dependency,
                "manifest_depends",
                f"addons/{module}/__manifest__.py",
                status,
            )

    python_by_module: dict[str, list[Path]] = defaultdict(list)
    xml_by_module: dict[str, list[Path]] = defaultdict(list)
    model_index: dict[str, list[dict[str, Any]]] = defaultdict(list)
    xmlid_index: dict[str, dict[str, Any]] = {}
    group_definition_index: dict[str, dict[str, Any]] = {}
    native_action_group_usage: dict[str, list[str]] = defaultdict(list)
    acl_group_usage: dict[str, list[str]] = defaultdict(list)

    for module in MODULES:
        for path in iter_module_files(module):
            relative = path.relative_to(ROOT).as_posix()
            file_models: list[str] = []
            if path.suffix == ".py":
                python_by_module[module].append(path)
                models, imports, strings = parse_python(path)
                for model in models:
                    row = {
                        "module": module,
                        "path": relative,
                        **model,
                    }
                    row["target_owner"], row["reason"] = target_owner_for_model(
                        model["model"],
                        module=module,
                    )
                    result.model_rows.append(row)
                    model_index[model["model"]].append(row)
                    if model["model"]:
                        file_models.append(model["model"])
                for imported in imports:
                    imported_value = imported["value"]
                    for other in MODULES:
                        if other == module:
                            continue
                        if f"odoo.addons.{other}" in imported_value:
                            status = "expected"
                            if module == "smart_construction_core" and other == "smart_construction_scene":
                                status = "violation"
                                result.findings.append({
                                    "severity": "P1",
                                    "code": "CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY",
                                    "path": relative,
                                    "line": imported["line"],
                                    "evidence": imported_value,
                                })
                            add_dependency(
                                result,
                                module,
                                other,
                                imported["kind"],
                                f"{relative}:{imported['line']}",
                                status,
                                imported_value,
                            )
                for value in strings:
                    if "smart_construction_scene" in value and module == "smart_construction_core":
                        result.findings.append({
                            "severity": "P1",
                            "code": "CORE_REFERENCES_SCENE_IDENTITY",
                            "path": relative,
                            "evidence": value,
                        })
            elif path.suffix == ".xml":
                xml_by_module[module].append(path)
                records, referenced_modules = parse_xml(path)
                for record in records:
                    xmlid = record["xmlid"]
                    if "." not in xmlid:
                        xmlid = f"{module}.{xmlid}"
                    record["xmlid"] = xmlid
                    xmlid_index[xmlid] = {
                        "module": module,
                        "path": relative,
                        "model": record["model"],
                        "refs": record["refs"],
                    }
                    if record["model"] == "res.groups":
                        group_definition_index[xmlid] = {
                            "module": module,
                            "path": relative,
                            "name": text((record.get("fields") or {}).get("name")) or xmlid,
                            "implied_ids": [
                                ref for ref in record["refs"]
                                if ref.startswith(("base.group_", "smart_", "sc_"))
                            ],
                        }
                    if record["model"].startswith("ir.actions."):
                        for ref in record["refs"]:
                            if ".group_" in ref:
                                native_action_group_usage[ref].append(xmlid)
                    target_owner, reason = target_owner_for_model(
                        record["model"],
                        module=module,
                    )
                    cross_refs = sorted({
                        ref for ref in record["refs"]
                        if "." in ref and ref.split(".", 1)[0] != module
                    })
                    issue = ""
                    if module == "smart_construction_core" and target_owner == "smart_construction_scene":
                        issue = "product/Scene data produced by industry module"
                        result.findings.append({
                            "severity": "P1",
                            "code": "CORE_PRODUCES_SCENE_PRODUCT_DATA",
                            "path": relative,
                            "evidence": f"{xmlid} model={record['model']}",
                        })
                    if module == "smart_construction_core" and any(
                        ref.startswith("smart_construction_scene.") for ref in cross_refs
                    ):
                        issue = "core XML references Scene-owned XMLID"
                        result.findings.append({
                            "severity": "P1",
                            "code": "CORE_XML_REFERENCES_SCENE",
                            "path": relative,
                            "evidence": f"{xmlid} refs={','.join(cross_refs)}",
                        })
                    result.data_rows.append({
                        "kind": "xml_record",
                        "module": module,
                        "path": relative,
                        "xmlid": xmlid,
                        "model": record["model"],
                        "target_owner": target_owner,
                        "cross_module_refs": ";".join(cross_refs),
                        "reason": reason,
                        "issue": issue,
                    })
                for other in referenced_modules:
                    if other in MODULES and other != module:
                        status = "expected"
                        if module == "smart_construction_core" and other == "smart_construction_scene":
                            status = "violation"
                        add_dependency(
                            result,
                            module,
                            other,
                            "xml_reference",
                            relative,
                            status,
                        )
            elif path.suffix == ".csv":
                for acl in parse_csv_acl(path):
                    if acl["group"]:
                        acl_group_usage[acl["group"]].append(f"{module}.{acl['xmlid']}")
                    target_owner, reason = target_owner_for_model(
                        acl["model"],
                        module=module,
                    )
                    issue = ""
                    if module == "smart_construction_core" and target_owner == "smart_construction_scene":
                        issue = "ACL for product/Scene model owned by industry module"
                        result.findings.append({
                            "severity": "P1",
                            "code": "CORE_ACL_FOR_SCENE_MODEL",
                            "path": relative,
                            "line": acl["line"],
                            "evidence": f"{acl['xmlid']} model={acl['model']}",
                        })
                    result.data_rows.append({
                        "kind": "model_acl",
                        "module": module,
                        "path": relative,
                        "xmlid": f"{module}.{acl['xmlid']}",
                        "model": acl["model"],
                        "target_owner": target_owner,
                        "cross_module_refs": "",
                        "reason": reason,
                        "issue": issue,
                    })

            target_owner, reason = target_owner_for_file(module, path, file_models)
            result.file_rows.append({
                "module": module,
                "path": relative,
                "type": path.suffix.lstrip(".") or "none",
                "target_owner": target_owner,
                "classification": reason,
                "models": ";".join(file_models),
            })

    definitions: dict[str, set[str]] = defaultdict(set)
    for row in result.model_rows:
        if row.get("name"):
            definitions[row["model"]].add(row["module"])
    for row in result.model_rows:
        issue = ""
        for inherited in row.get("inherit") or []:
            definition_modules = definitions.get(inherited) or set()
            if row["module"] == "smart_construction_scene" and "smart_construction_core" in definition_modules:
                issue = "Scene extension relies on model defined in industry module"
                result.findings.append({
                    "severity": "P1",
                    "code": "SCENE_EXTENDS_CORE_OWNED_PRODUCT_MODEL",
                    "path": row["path"],
                    "line": row["line"],
                    "evidence": f"{row['class_name']} _inherit={inherited} defined_in=smart_construction_core",
                })
            if row["module"] == "smart_construction_core" and "smart_construction_scene" in definition_modules:
                issue = issue or "Core extends Scene-owned model"
                result.findings.append({
                    "severity": "P1",
                    "code": "CORE_EXTENDS_SCENE_OWNED_MODEL",
                    "path": row["path"],
                    "line": row["line"],
                    "evidence": f"{row['class_name']} _inherit={inherited} defined_in=smart_construction_scene",
                })
        if row["module"] == "smart_construction_core" and row["target_owner"] == "smart_construction_scene":
            issue = issue or "product/Scene model defined in industry module"
            result.findings.append({
                "severity": "P1",
                "code": "CORE_DEFINES_SCENE_PRODUCT_MODEL",
                "path": row["path"],
                "line": row["line"],
                "evidence": f"{row['class_name']} model={row['model']}",
            })
        row["issue"] = issue

    for xmlid, row in xmlid_index.items():
        if row["module"] == "smart_construction_core" and any(
            ref.startswith("smart_construction_scene.") for ref in row["refs"]
        ):
            add_dependency(
                result,
                "smart_construction_core",
                "smart_construction_scene",
                "xmlid_reference",
                row["path"],
                "violation",
                xmlid,
            )

    duplicate_product_json = defaultdict(list)
    for path in sorted((ROOT / "config").glob("*product*.json")) + sorted(
        (ROOT / "addons" / "smart_construction_core" / "data").glob("*product*.json")
    ):
        duplicate_product_json[path.name].append(path.relative_to(ROOT).as_posix())
    for name, paths in duplicate_product_json.items():
        if len(paths) > 1:
            result.findings.append({
                "severity": "P1",
                "code": "DUPLICATE_PRODUCT_DEFINITION",
                "path": ";".join(paths),
                "evidence": name,
            })

    capability_groups = product_capability_groups()
    all_groups = sorted(set(group_definition_index) | set(capability_groups) | set(acl_group_usage))
    for group_xmlid in all_groups:
        definition = group_definition_index.get(group_xmlid) or {}
        capability_keys = sorted(capability_groups.get(group_xmlid) or [])
        action_refs = sorted(set(native_action_group_usage.get(group_xmlid) or []))
        acl_refs = sorted(set(acl_group_usage.get(group_xmlid) or []))
        issue = ""
        if capability_keys and (action_refs or acl_refs):
            issue = "same group carries product capability semantics and native execution authorization"
            result.findings.append({
                "severity": "P1",
                "code": "SHARED_PRODUCT_NATIVE_PERMISSION_GROUP",
                "path": definition.get("path", ""),
                "evidence": (
                    f"{group_xmlid} capabilities={','.join(capability_keys)} "
                    f"actions={len(action_refs)} acls={len(acl_refs)}"
                ),
            })
        result.permission_group_rows.append({
            "group_xmlid": group_xmlid,
            "defined_in_module": definition.get("module", ""),
            "definition_path": definition.get("path", ""),
            "name": definition.get("name", ""),
            "implied_ids": ";".join(definition.get("implied_ids") or []),
            "product_capability_keys": ";".join(capability_keys),
            "native_action_refs": ";".join(action_refs),
            "native_acl_refs": ";".join(acl_refs),
            "target_product_semantics_owner": "smart_construction_scene" if capability_keys else "",
            "target_native_execution_owner": "smart_construction_core",
            "issue": issue,
        })

    result.findings = dedupe_findings(result.findings)
    return result


def dedupe_findings(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    rows: list[dict[str, Any]] = []
    for finding in findings:
        key = (
            finding.get("severity"),
            finding.get("code"),
            finding.get("path"),
            finding.get("line"),
            finding.get("evidence"),
        )
        if key in seen:
            continue
        seen.add(key)
        rows.append(finding)
    return sorted(rows, key=lambda row: (
        text(row.get("severity")),
        text(row.get("code")),
        text(row.get("path")),
        int(row.get("line") or 0),
        text(row.get("evidence")),
    ))


def write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def summary(result: Audit, manifests: dict[str, dict[str, Any]]) -> dict[str, Any]:
    finding_counts = Counter(row["code"] for row in result.findings)
    dependency_counts = Counter((row["status"], row["kind"]) for row in result.dependency_rows)
    wrong_models = [
        row for row in result.model_rows
        if row["module"] in P1_MODULES
        and row["module"] != row["target_owner"]
        and row["target_owner"] != "review"
    ]
    wrong_files = [
        row for row in result.file_rows
        if row["module"] != row["target_owner"] and row["target_owner"] not in {"review", "mixed"}
    ]
    return {
        "schema": "p1_core_scene_ownership_audit.v1",
        "candidate": {
            "head": git_head(),
            "branch": git_branch(),
            "dirty_scope": "current worktree; product code not modified by audit",
        },
        "manifest_depends": {
            module: list(manifests[module].get("depends") or [])
            for module in MODULES
        },
        "counts": {
            "files": len(result.file_rows),
            "models": len(result.model_rows),
            "data_rows": len(result.data_rows),
            "dependencies": len(result.dependency_rows),
            "permission_groups": len(result.permission_group_rows),
            "findings": len(result.findings),
            "wrong_owner_models": len(wrong_models),
            "wrong_owner_files": len(wrong_files),
        },
        "finding_counts": dict(sorted(finding_counts.items())),
        "dependency_counts": {
            f"{status}:{kind}": count
            for (status, kind), count in sorted(dependency_counts.items())
        },
        "wrong_owner_models": wrong_models,
        "wrong_owner_files": wrong_files,
        "findings": result.findings,
    }


def git_branch() -> str:
    head = ROOT / ".git" / "HEAD"
    try:
        value = head.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return value.removeprefix("ref: refs/heads/")


def git_head() -> str:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def render_markdown(payload: dict[str, Any]) -> str:
    counts = payload["counts"]
    lines = [
        "# P1 Core/Scene Ownership Closure 01",
        "",
        "Status: read-only audit",
        "",
        "> Governance status: the proposed Core-to-Scene migration is permanently",
        "> frozen by `ARCH-DECISION-012`. Findings are retained as audit evidence.",
        "> See [DISPOSITION.md](DISPOSITION.md) for accepted-current and",
        "> selective-remediation decisions. Target-owner columns record the",
        "> historical proposal, not the final architecture.",
        "",
        f"- Branch: `{payload['candidate']['branch']}`",
        f"- Source HEAD marker: `{payload['candidate']['head']}`",
        f"- Files: {counts['files']}",
        f"- Models: {counts['models']}",
        f"- Data rows: {counts['data_rows']}",
        f"- Dependency edges: {counts['dependencies']}",
        f"- Permission groups: {counts['permission_groups']}",
        f"- Findings: {counts['findings']}",
        f"- Wrong-owner models: {counts['wrong_owner_models']}",
        f"- Wrong-owner files: {counts['wrong_owner_files']}",
        "",
        "## Manifest dependency direction",
        "",
        "| Module | Depends |",
        "| --- | --- |",
    ]
    for module, depends in payload["manifest_depends"].items():
        lines.append(f"| `{module}` | {', '.join(f'`{item}`' for item in depends)} |")
    lines.extend([
        "",
        "## Finding summary",
        "",
        "| Finding | Count |",
        "| --- | ---: |",
    ])
    for code, count in payload["finding_counts"].items():
        lines.append(f"| `{code}` | {count} |")
    lines.extend([
        "",
        "## Critical conclusions",
        "",
        f"- `smart_construction_core` directly imports `smart_construction_scene` in "
        f"{payload['finding_counts'].get('CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY', 0)} places "
        "while its manifest has no Scene dependency.",
        f"- The industry module defines "
        f"{payload['finding_counts'].get('CORE_DEFINES_SCENE_PRODUCT_MODEL', 0)} product/Scene models, "
        "including `sc.scene`, `sc.product.scenario` and `sc.business.role` families.",
        f"- The industry module produces "
        f"{payload['finding_counts'].get('CORE_PRODUCES_SCENE_PRODUCT_DATA', 0)} product/Scene XML records "
        f"and owns {payload['finding_counts'].get('CORE_ACL_FOR_SCENE_MODEL', 0)} ACL rows for those models.",
        f"- {payload['finding_counts'].get('SHARED_PRODUCT_NATIVE_PERMISSION_GROUP', 0)} `group_sc_cap_*` "
        "groups currently carry both user-facing business capability semantics and native Action/ACL execution.",
        f"- {payload['finding_counts'].get('DUPLICATE_PRODUCT_DEFINITION', 0)} product definition files "
        "exist in both repository config and module data locations.",
        "- The current target dependency cannot be enforced until the hidden imports, model definitions, "
        "data producers and shared permission groups are migrated.",
        "",
    ])
    lines.extend([
        "",
        "## Blocking ownership gaps",
        "",
    ])
    blocking_codes = {
        "CORE_IMPORTS_SCENE_WITHOUT_DEPENDENCY",
        "CORE_REFERENCES_SCENE_IDENTITY",
        "CORE_PRODUCES_SCENE_PRODUCT_DATA",
        "CORE_XML_REFERENCES_SCENE",
        "CORE_ACL_FOR_SCENE_MODEL",
        "CORE_DEFINES_SCENE_PRODUCT_MODEL",
        "CORE_EXTENDS_SCENE_OWNED_MODEL",
        "SCENE_EXTENDS_CORE_OWNED_PRODUCT_MODEL",
        "DUPLICATE_PRODUCT_DEFINITION",
        "SHARED_PRODUCT_NATIVE_PERMISSION_GROUP",
    }
    blocking = [row for row in payload["findings"] if row["code"] in blocking_codes]
    if not blocking:
        lines.append("No blocking findings.")
    else:
        lines.extend([
            "| Severity | Code | Evidence |",
            "| --- | --- | --- |",
        ])
        for row in blocking[:80]:
            evidence = f"{row.get('path', '')}:{row.get('line', '')} {row.get('evidence', '')}".strip()
            lines.append(
                f"| {row.get('severity', '')} | `{row.get('code', '')}` | {evidence.replace('|', '/')} |"
            )
        if len(blocking) > 80:
            lines.append(f"| ... |  | {len(blocking) - 80} additional rows in JSON |")
    lines.extend([
        "",
        "## Audit boundary",
        "",
        "- Product code was not changed.",
        "- This audit reports ownership and dependency facts; it does not authorize migration.",
        "- XMIDs remain stable identities during migration unless a separately governed move is approved.",
        "- The final product structure is fixed by ARCH-DECISION-012.",
        "- Physical Core -> Scene model, permission, XMLID and data migration is frozen.",
        "",
    ])
    return "\n".join(lines)


def output(result: Audit, destination: Path) -> dict[str, Any]:
    destination.mkdir(parents=True, exist_ok=True)
    write_csv(
        destination / "file_ownership_matrix.csv",
        result.file_rows,
        ["module", "path", "type", "target_owner", "classification", "models"],
    )
    write_csv(
        destination / "model_ownership_matrix.csv",
        result.model_rows,
        ["module", "path", "line", "class_name", "model", "name", "inherit", "target_owner", "reason", "issue"],
    )
    write_csv(
        destination / "data_ownership_matrix.csv",
        result.data_rows,
        ["kind", "module", "path", "xmlid", "model", "target_owner", "cross_module_refs", "reason", "issue"],
    )
    write_csv(
        destination / "dependency_matrix.csv",
        result.dependency_rows,
        ["source_module", "target_module", "kind", "evidence", "status", "detail"],
    )
    write_csv(
        destination / "permission_group_ownership_matrix.csv",
        result.permission_group_rows,
        [
            "group_xmlid",
            "defined_in_module",
            "definition_path",
            "name",
            "implied_ids",
            "product_capability_keys",
            "native_action_refs",
            "native_acl_refs",
            "target_product_semantics_owner",
            "target_native_execution_owner",
            "issue",
        ],
    )
    write_csv(
        destination / "findings.csv",
        result.findings,
        ["severity", "code", "path", "line", "evidence"],
    )
    manifests = {module: read_manifest(module) for module in MODULES}
    payload = summary(result, manifests)
    (destination / "summary.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    (destination / "README.md").write_text(render_markdown(payload), encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)
    result = audit()
    payload = output(result, args.output) if args.write else summary(
        result,
        {module: read_manifest(module) for module in MODULES},
    )
    print(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
