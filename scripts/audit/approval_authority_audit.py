#!/usr/bin/env python3
"""Read-only approval authority audit for INIT-DATA-04C-01.

The audit joins source declarations, model methods, standard-role authority,
configuration handlers and one disposable installed-database readback. It never
changes product source, policies, roles, workflows or persistent databases.
"""
from __future__ import annotations

import argparse
import ast
import csv
import functools
import hashlib
import io
import json
import re
import secrets
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[2]
OUTPUT_DIR = ROOT / "docs/audit/init_data_04c"
RUNTIME_EVIDENCE = OUTPUT_DIR / "approval_runtime_evidence.json"
ROLE_MATRIX = ROOT / "docs/audit/init_data_04b/role_authority_matrix.json"
POLICY_MODEL = ROOT / "addons/smart_construction_core/models/support/approval_policy.py"
POLICY_SEED = ROOT / "addons/smart_construction_core/data/approval_policy_seed.xml"
SCOPE_SEED = ROOT / "addons/smart_construction_core/data/approval_scope_seed.xml"
TIER_SYNC = ROOT / "addons/smart_construction_core/data/approval_policy_tier_sync.xml"
CONFIG_HANDLER = ROOT / "addons/smart_construction_core/handlers/approval_policy_configuration.py"
WORKBENCH_SERVICE = ROOT / "addons/smart_construction_core/services/review_work_item_service.py"
PAYMENT_PROJECTION = (
    ROOT
    / "addons/smart_construction_core/services/payment_request_action_projection.py"
)
OCA_TIER_VALIDATION = (
    ROOT
    / "addons_external/oca_server_ux/base_tier_validation/models/tier_validation.py"
)
OCA_TIER_REVIEW = (
    ROOT
    / "addons_external/oca_server_ux/base_tier_validation/models/tier_review.py"
)

APPROVAL_MODELS = {
    "sc.approval.policy",
    "sc.approval.step",
    "sc.approval.scope",
    "tier.definition",
    "tier.review",
    "tier.validation",
}
APPROVAL_HELPERS = {
    "_start_submission_review",
    "_approve_submission_review",
    "_reject_submission_review",
    "_assert_submission_approved",
    "_complete_initiation_approval",
    "ensure_handling_ready",
    "is_approval_required",
    "next_state_after_submit",
    "request_validation",
    "validate_tier",
    "reject_tier",
    "restart_validation",
}
DIRECT_APPROVAL_METHODS = {
    "action_approve",
    "action_reject",
    "action_approval_reject",
    "action_approval_decision",
    "action_effective",
    "action_confirm",
    "action_confirm_return",
    "action_accept",
}
FOLLOWUP_STATE_METHODS = {
    "action_done",
    "action_confirm",
    "action_accept",
    "action_effective",
    "action_close",
    "action_post",
    "action_finish",
    "action_confirm_return",
}
STATE_NAMES = {
    "approved",
    "done",
    "posted",
    "confirmed",
    "effective",
    "accepted",
    "closed",
    "complete",
    "completed",
    "validated",
    "purchase",
}
MIXIN_MODELS = {
    "mail.thread",
    "mail.activity.mixin",
    "portal.mixin",
    "rating.mixin",
    "tier.validation",
    "sc.delete.guard.mixin",
}
DOMAIN_ORDER = [
    "企业治理",
    "项目管理",
    "市场经营",
    "合同管理",
    "成本管理",
    "采购管理",
    "物资管理",
    "租赁管理",
    "结算管理",
    "资金管理",
    "财务管理",
    "税务管理",
    "会计账务",
    "行政人事",
    "项目履约",
    "平台治理",
]
STATUS_VALUES = ("VERIFIED", "STATIC_ONLY", "NOT_VERIFIED", "GAP")


class AuditError(RuntimeError):
    """The audit input cannot be reconciled safely."""


@dataclass
class PythonMethod:
    name: str
    path: str
    line: int
    calls: set[str] = field(default_factory=set)
    written_states: set[str] = field(default_factory=set)


@dataclass
class ModelFact:
    name: str
    module: str
    description: str = ""
    paths: set[str] = field(default_factory=set)
    lines: set[int] = field(default_factory=set)
    inherits: set[str] = field(default_factory=set)
    methods: dict[str, list[PythonMethod]] = field(default_factory=dict)
    fields: set[str] = field(default_factory=set)
    abstract: bool = False
    transient: bool = False
    approved_states: set[str] = field(default_factory=set)

    def add_method(self, method: PythonMethod) -> None:
        self.methods.setdefault(method.name, []).append(method)


@dataclass
class XmlFact:
    module: str
    xmlid: str
    model: str
    values: dict[str, str]
    files: list[str]
    noupdate: bool
    line: int


def _literal(node: ast.AST | None, default: Any = None) -> Any:
    if node is None:
        return default
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return default


def _as_list(value: Any) -> list[Any]:
    if value in (None, False):
        return []
    return list(value) if isinstance(value, (list, tuple, set)) else [value]


def _relative(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return resolved.as_posix()


def _line_at(path: Path, needle: str) -> int:
    for index, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if needle in line:
            return index
    return 1


def _artifact_digest(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted({item.resolve() for item in paths}, key=lambda item: item.as_posix()):
        if not path.is_file():
            continue
        digest.update(_relative(path).encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _source_files() -> list[Path]:
    files: list[Path] = []
    for root_name in ("addons", "demo_addons"):
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".xml", ".csv"}:
                continue
            parts = set(path.parts)
            if parts.intersection({"tests", "migrations", "i18n", "static"}):
                continue
            files.append(path)
    files.extend(
        [
            ROLE_MATRIX,
            ROOT / "config/tenant/module_sets.v1.json",
        ]
    )
    return files


@functools.lru_cache(maxsize=1)
def source_digest() -> str:
    return _artifact_digest(_source_files())


@functools.lru_cache(maxsize=1)
def source_coverage() -> dict[str, Any]:
    files = _source_files()
    modules: set[str] = set()
    product_files: list[Path] = []
    for path in files:
        relative = _relative(path).split("/")
        if len(relative) >= 2 and relative[0] in {"addons", "demo_addons"}:
            modules.add(f"{relative[0]}/{relative[1]}")
            product_files.append(path)
    return {
        "modules_scanned": len(modules),
        "modules": sorted(modules),
        "source_files_scanned": len(product_files),
        "python_files_scanned": sum(1 for path in product_files if path.suffix == ".py"),
        "xml_files_scanned": sum(1 for path in product_files if path.suffix == ".xml"),
        "csv_files_scanned": sum(1 for path in product_files if path.suffix == ".csv"),
        "verification_status": "STATIC_ONLY",
    }


@functools.lru_cache(maxsize=1)
def scan_auxiliary_initialization_sources() -> dict[str, Any]:
    """Record CSV and manifest-hook coverage even when no producer is found."""
    csv_scanned = 0
    csv_matches: list[str] = []
    hook_entries: list[dict[str, Any]] = []
    hook_matches: list[dict[str, Any]] = []
    approval_tokens = (
        "sc.approval.policy",
        "sc.approval.step",
        "sc.approval.scope",
        "tier.definition",
        "tier.review",
        "apply_user_visible_approval_templates",
        "sync_tier_definitions",
        "sync_all_tier_definitions",
    )
    for root_name in ("addons", "demo_addons"):
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for module_dir in sorted(
            path for path in root.iterdir() if path.is_dir() and (path / "__manifest__.py").is_file()
        ):
            module = module_dir.name
            for path in module_dir.rglob("*.csv"):
                if any(
                    part in {"tests", "migrations", "i18n", "static", "security"}
                    for part in path.parts
                ):
                    continue
                csv_scanned += 1
                text = path.read_text(encoding="utf-8", errors="replace")
                if any(token in text for token in approval_tokens):
                    csv_matches.append(_relative(path))

            manifest_tree = ast.parse((module_dir / "__manifest__.py").read_text(encoding="utf-8"))
            manifest: dict[str, Any] = {}
            for node in manifest_tree.body:
                if isinstance(node, ast.Expr):
                    value = _literal(node.value, {})
                    if isinstance(value, dict):
                        manifest = value
                if isinstance(node, ast.Assign) and any(
                    isinstance(target, ast.Name) and target.id == "manifest"
                    for target in node.targets
                ):
                    value = _literal(node.value, {})
                    if isinstance(value, dict):
                        manifest = value
            hook_names = {
                key: str(manifest[key])
                for key in ("pre_init_hook", "post_init_hook", "uninstall_hook")
                if manifest.get(key)
            }
            if not hook_names:
                continue
            function_sources: dict[str, tuple[str, int, set[str], set[str]]] = {}
            for path in module_dir.rglob("*.py"):
                if any(part in {"tests", "migrations"} for part in path.parts):
                    continue
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                except (SyntaxError, UnicodeDecodeError):
                    continue
                for node in ast.walk(tree):
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    calls = _calls_in(node)
                    literals = {
                        child.value
                        for child in ast.walk(node)
                        if isinstance(child, ast.Constant) and isinstance(child.value, str)
                    }
                    function_sources[node.name] = (
                        _relative(path),
                        node.lineno,
                        calls,
                        literals,
                    )
            for hook_kind, hook_name in hook_names.items():
                source = function_sources.get(hook_name)
                entry = {
                    "module": module,
                    "hook_kind": hook_kind,
                    "hook_name": hook_name,
                    "source_file": source[0] if source else "",
                    "source_line": source[1] if source else 0,
                    "approval_producer": False,
                }
                if source and (
                    source[2].intersection(
                        {
                            "apply_user_visible_approval_templates",
                            "sync_tier_definitions",
                            "sync_all_tier_definitions",
                        }
                    )
                    or any(
                        token in literal
                        for literal in source[3]
                        for token in (
                            "sc.approval.policy",
                            "sc.approval.step",
                            "tier.definition",
                        )
                    )
                ):
                    entry["approval_producer"] = True
                    hook_matches.append(entry)
                hook_entries.append(entry)
    return {
        "csv_files_scanned": csv_scanned,
        "csv_approval_producers": csv_matches,
        "manifest_hooks": hook_entries,
        "approval_hook_producers": hook_matches,
        "verification_status": "STATIC_ONLY",
    }


@functools.lru_cache(maxsize=1)
def parse_policy_constants() -> dict[str, Any]:
    tree = ast.parse(POLICY_MODEL.read_text(encoding="utf-8"))
    policy_class = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "ScApprovalPolicy"
        ),
        None,
    )
    if policy_class is None:
        raise AuditError("ScApprovalPolicy class not found")
    constants: dict[str, Any] = {}
    for node in policy_class.body:
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            if isinstance(target, ast.Name) and target.id.startswith(
                ("BUSINESS_MODEL_SELECTION", "APPROVAL_SCOPE_", "USER_VISIBLE_")
            ):
                value = _literal(node.value)
                if value is not None:
                    constants[target.id] = value
                    constants[f"{target.id}__line"] = node.lineno

    for method_name, output_key, node_type in (
        ("_tier_sync_supported", "TIER_SYNC_SUPPORTED", ast.Set),
        ("_amount_condition_authority", "AMOUNT_CONDITION_FIELDS", ast.Dict),
    ):
        method = next(
            (
                node
                for node in policy_class.body
                if isinstance(node, ast.FunctionDef) and node.name == method_name
            ),
            None,
        )
        if method is None:
            raise AuditError(f"approval policy method missing: {method_name}")
        candidates = [
            node
            for node in ast.walk(method)
            if isinstance(node, node_type)
            and (
                node_type is not ast.Set
                or len([elt for elt in node.elts if isinstance(elt, ast.Constant) and isinstance(elt.value, str)]) > 10
            )
        ]
        if not candidates:
            raise AuditError(f"literal fact missing in {method_name}")
        chosen = max(candidates, key=lambda item: len(getattr(item, "elts", [])))
        value = _literal(chosen)
        constants[output_key] = value
        constants[f"{output_key}__line"] = chosen.lineno

    for key in (
        "BUSINESS_MODEL_SELECTION",
        "APPROVAL_SCOPE_GROUP_XMLIDS",
        "APPROVAL_SCOPE_LABELS",
        "USER_VISIBLE_APPROVAL_TEMPLATES",
    ):
        if not constants.get(key):
            raise AuditError(f"required approval policy constant missing: {key}")
    return constants


def _calls_in(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if isinstance(func, ast.Attribute):
            names.add(func.attr)
        elif isinstance(func, ast.Name):
            names.add(func.id)
    return names


def _written_states(node: ast.AST) -> set[str]:
    states: set[str] = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Dict):
            continue
        for key, value in zip(child.keys, child.values):
            if isinstance(key, ast.Constant) and key.value == "state":
                literal = _literal(value)
                if isinstance(literal, str) and re.fullmatch(r"[a-z][a-z0-9_]+", literal):
                    states.add(literal)
    return states


@functools.lru_cache(maxsize=1)
def parse_model_facts() -> dict[str, ModelFact]:
    models: dict[str, ModelFact] = {}
    for root_name in ("addons", "demo_addons"):
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for module_dir in sorted(
            path for path in root.iterdir() if path.is_dir() and (path / "__manifest__.py").is_file()
        ):
            module = module_dir.name
            for path in module_dir.rglob("*.py"):
                if any(part in {"tests", "migrations"} for part in path.parts):
                    continue
                try:
                    tree = ast.parse(path.read_text(encoding="utf-8"))
                except (SyntaxError, UnicodeDecodeError):
                    continue
                for cls in (node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)):
                    base_names = {
                        base.attr if isinstance(base, ast.Attribute) else base.id
                        for base in cls.bases
                        if isinstance(base, (ast.Attribute, ast.Name))
                    }
                    class_values: dict[str, Any] = {}
                    class_lines: dict[str, int] = {}
                    fields: set[str] = set()
                    methods: list[PythonMethod] = []
                    for node in cls.body:
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            methods.append(
                                PythonMethod(
                                    name=node.name,
                                    path=_relative(path),
                                    line=node.lineno,
                                    calls=_calls_in(node),
                                    written_states=_written_states(node),
                                )
                            )
                        elif isinstance(node, ast.Assign):
                            for target in node.targets:
                                if isinstance(target, ast.Name):
                                    if target.id in {
                                        "_name",
                                        "_description",
                                        "_inherit",
                                        "_abstract",
                                        "_state_to",
                                    }:
                                        class_values[target.id] = _literal(node.value)
                                        class_lines[target.id] = node.lineno
                                    else:
                                        fields.add(target.id)
                    inherit = _as_list(class_values.get("_inherit"))
                    name = class_values.get("_name")
                    if not isinstance(name, str):
                        name = next(
                            (
                                item
                                for item in inherit
                                if isinstance(item, str) and item not in MIXIN_MODELS
                            ),
                            None,
                        )
                    if not isinstance(name, str) or not re.fullmatch(
                        r"[a-z][a-z0-9_.]+", name
                    ):
                        continue
                    fact = models.setdefault(
                        name,
                        ModelFact(
                            name=name,
                            module=module,
                            description=str(class_values.get("_description") or ""),
                        ),
                    )
                    fact.paths.add(_relative(path))
                    fact.lines.update(class_lines.values())
                    fact.inherits.update(
                        item
                        for item in inherit
                        if isinstance(item, str) and item in MIXIN_MODELS
                    )
                    fact.fields.update(fields)
                    if bool(class_values.get("_abstract")):
                        fact.abstract = True
                    if "AbstractModel" in base_names:
                        fact.abstract = True
                    if "TransientModel" in base_names:
                        fact.transient = True
                    fact.approved_states.update(
                        value
                        for value in _as_list(class_values.get("_state_to"))
                        if isinstance(value, str)
                    )
                    for method in methods:
                        fact.add_method(method)
    return models


@functools.lru_cache(maxsize=1)
def parse_approval_xml() -> tuple[list[XmlFact], list[dict[str, Any]]]:
    records: list[XmlFact] = []
    functions: list[dict[str, Any]] = []
    for root_name in ("addons", "demo_addons"):
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.xml")):
            if any(part in {"tests", "i18n", "static"} for part in path.parts):
                continue
            try:
                tree = ET.parse(path)
            except ET.ParseError:
                continue
            module = path.relative_to(root).parts[0]

            def visit(node: ET.Element, inherited_noupdate: bool = False) -> None:
                tag = node.tag.rsplit("}", 1)[-1]
                noupdate = inherited_noupdate
                if tag == "data" and "noupdate" in node.attrib:
                    noupdate = node.attrib["noupdate"].strip().lower() in {"1", "true", "yes"}
                if tag == "record":
                    model = node.attrib.get("model", "")
                    if model in APPROVAL_MODELS:
                        identifier = node.attrib.get("id", "")
                        values: dict[str, str] = {}
                        for child in node:
                            if child.tag.rsplit("}", 1)[-1] != "field":
                                continue
                            field_name = child.attrib.get("name", "")
                            if not field_name:
                                continue
                            if "ref" in child.attrib:
                                values[field_name] = child.attrib["ref"]
                            elif "eval" in child.attrib:
                                values[field_name] = child.attrib["eval"]
                            else:
                                values[field_name] = (child.text or "").strip()
                        line = _line_at(path, f'id="{identifier}"') if identifier else 1
                        records.append(
                            XmlFact(
                                module=module,
                                xmlid=f"{module}.{identifier}" if identifier else "",
                                model=model,
                                values=values,
                                files=[_relative(path)],
                                noupdate=noupdate,
                                line=line,
                            )
                        )
                elif tag == "function":
                    model = node.attrib.get("model", "")
                    method = node.attrib.get("name", "")
                    if model in APPROVAL_MODELS or method in {
                        "apply_user_visible_approval_templates",
                        "sync_all_tier_definitions",
                        "sync_tier_definitions",
                    }:
                        functions.append(
                            {
                                "module": module,
                                "model": model,
                                "method": method,
                                "file": _relative(path),
                                "line": _line_at(
                                    path, f'name="{method}"'
                                ),
                                "noupdate": noupdate,
                                "evidence_status": "STATIC_ONLY",
                            }
                        )
                for child in node:
                    visit(child, noupdate)

            visit(tree.getroot())
    return records, functions


@functools.lru_cache(maxsize=1)
def parse_approval_server_actions() -> dict[str, Any]:
    """Reconcile the code-owned Tier callback mapping with server-action XML."""
    tree = ast.parse(POLICY_MODEL.read_text(encoding="utf-8"))
    policy_class = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "ScApprovalPolicy"
    )
    method = next(
        node
        for node in policy_class.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_tier_server_action_xmlids"
    )
    mapping_node = max(
        (
            node
            for node in ast.walk(method)
            if isinstance(node, ast.Dict)
            and len(node.keys) > 20
        ),
        key=lambda node: len(node.keys),
    )
    mapping: dict[str, tuple[str, str]] = {}
    for key, value in zip(mapping_node.keys, mapping_node.values):
        model = _literal(key)
        pair = _literal(value)
        if isinstance(model, str) and isinstance(pair, tuple) and len(pair) == 2:
            mapping[model] = (str(pair[0]), str(pair[1]))

    records: dict[str, dict[str, Any]] = {}
    for root_name in ("addons", "demo_addons"):
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.xml")):
            if any(part in {"tests", "i18n", "static"} for part in path.parts):
                continue
            try:
                xml_tree = ET.parse(path)
            except ET.ParseError:
                continue
            module = path.relative_to(root).parts[0]

            def visit(node: ET.Element, inherited_noupdate: bool = False) -> None:
                tag = node.tag.rsplit("}", 1)[-1]
                noupdate = inherited_noupdate
                if tag == "data" and "noupdate" in node.attrib:
                    noupdate = node.attrib["noupdate"].strip().lower() in {
                        "1",
                        "true",
                        "yes",
                    }
                if (
                    tag == "record"
                    and node.attrib.get("model") == "ir.actions.server"
                ):
                    local_id = node.attrib.get("id", "")
                    xmlid = f"{module}.{local_id}" if local_id else ""
                    values = {
                        child.attrib.get("name", ""): (
                            child.attrib.get("ref")
                            if "ref" in child.attrib
                            else child.attrib.get("eval")
                            if "eval" in child.attrib
                            else (child.text or "").strip()
                        )
                        for child in node
                        if child.tag.rsplit("}", 1)[-1] == "field"
                        and child.attrib.get("name")
                    }
                    records[xmlid] = {
                        "xmlid": xmlid,
                        "name": values.get("name", ""),
                        "model_id_ref": values.get("model_id", ""),
                        "state": values.get("state", ""),
                        "code": values.get("code", ""),
                        "groups_id": values.get("groups_id", ""),
                        "noupdate": noupdate,
                        "source_file": _relative(path),
                        "source_line": _line_at(path, f'id="{local_id}"') if local_id else 1,
                    }
                for child in node:
                    visit(child, noupdate)

            visit(xml_tree.getroot())

    rows: list[dict[str, Any]] = []
    missing: list[str] = []
    for model, pair in sorted(mapping.items()):
        for direction, xmlid in zip(("approved", "rejected"), pair):
            record = records.get(xmlid)
            if record is None:
                missing.append(xmlid)
                continue
            rows.append(
                {
                    **record,
                    "mapped_model": model,
                    "direction": direction,
                    "verification_status": "STATIC_ONLY",
                }
            )
    mapped_ids = {row["xmlid"] for row in rows}
    unclaimed_tier_actions = [
        row
        for xmlid, row in sorted(records.items())
        if xmlid not in mapped_ids
        and (
            ("tier" in xmlid or "approval" in xmlid)
            and ("approved" in xmlid or "rejected" in xmlid)
        )
    ]
    return {
        "mapping": {model: list(pair) for model, pair in sorted(mapping.items())},
        "actions": rows,
        "missing_mapped_xmlids": sorted(missing),
        "unclaimed_tier_actions": unclaimed_tier_actions,
    }


def build_policy_facts(
    constants: dict[str, Any],
    xml_records: list[XmlFact],
    runtime: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    xml_policies = {
        (
            item.xmlid.split(".", 1)[1]
            if "." in item.xmlid
            else item.xmlid
        ): item
        for item in xml_records
        if item.model == "sc.approval.policy"
    }
    xml_steps = [item for item in xml_records if item.model == "sc.approval.step"]
    templates: dict[str, dict[str, Any]] = constants["USER_VISIBLE_APPROVAL_TEMPLATES"]
    sync_supported = set(constants["TIER_SYNC_SUPPORTED"])
    group_xmlids = constants["APPROVAL_SCOPE_GROUP_XMLIDS"]
    runtime_policies = {
        row["code"]: row for row in (runtime or {}).get("policies", [])
    }

    effective_policies: list[dict[str, Any]] = []
    effective_steps: list[dict[str, Any]] = []
    replaced_step_xmlids: list[str] = []

    for local_id, policy in sorted(xml_policies.items(), key=lambda pair: pair[1].xmlid):
        code = policy.values.get("code", "")
        target = policy.values.get("target_model", "")
        values = dict(policy.values)
        values["runtime_state"] = (
            "tier_validation" if target in sync_supported else values.get("runtime_state", "policy_only")
        )
        template = templates.get(code)
        source_steps = [
            step
            for step in xml_steps
            if step.values.get("policy_id", "").rsplit(".", 1)[-1] == local_id
        ]
        effective_steps_for_policy: list[dict[str, Any]] = []
        if template:
            values["approval_required"] = "1" if template["mode"] != "none" else "0"
            values["mode"] = str(template["mode"])
            values["manager_scope_key"] = str(template["manager_scope_key"])
            values["note"] = f"{constants.get('USER_VISIBLE_TEMPLATE_MARKER', '')} {template['note']}".strip()
            for step in source_steps:
                if step.xmlid:
                    replaced_step_xmlids.append(step.xmlid)
            for sequence, (step_name, scope_key) in enumerate(template["steps"], start=1):
                effective_steps_for_policy.append(
                    {
                        "policy_code": code,
                        "target_model": target,
                        "name": step_name,
                        "sequence": sequence * 10,
                        "scope_key": scope_key,
                        "group_xmlid": group_xmlids.get(scope_key, ""),
                        "source_xmlid": "",
                        "source_kind": "python_user_visible_template",
                        "source_file": "addons/smart_construction_core/models/support/approval_policy.py",
                        "source_line": constants.get(
                            "USER_VISIBLE_APPROVAL_TEMPLATES__line", 1
                        ),
                        "noupdate": True,
                        "install_action": "delete declared XML step and create xmlidless step",
                        "upgrade_action": "do not reseed after first installation",
                    }
                )
        else:
            for step in source_steps:
                scope_key = step.values.get("approval_scope_key", "")
                effective_steps_for_policy.append(
                    {
                        "policy_code": code,
                        "target_model": target,
                        "name": step.values.get("name", ""),
                        "sequence": int(step.values.get("sequence", "0") or 0),
                        "scope_key": scope_key,
                        "group_xmlid": step.values.get("approve_group_id", "")
                        or group_xmlids.get(scope_key, ""),
                        "source_xmlid": step.xmlid,
                        "source_kind": "xml_seed",
                        "source_file": step.files[0],
                        "source_line": step.line,
                        "noupdate": step.noupdate,
                        "install_action": "keep declared XML record",
                        "upgrade_action": "noupdate preserves maintained rows",
                    }
                )

        approval_required = str(values.get("approval_required", "0")).lower() in {
            "1",
            "true",
        }
        mode = str(values.get("mode", "none"))
        runtime_policy = runtime_policies.get(code)
        if runtime_policy:
            runtime_state = runtime_policy.get("runtime_state") or values["runtime_state"]
            effective_approval_required = bool(runtime_policy.get("approval_required"))
            effective_mode = runtime_policy.get("mode") or mode
            installed_step_count = int(runtime_policy.get("step_count") or 0)
        else:
            runtime_state = values["runtime_state"]
            effective_approval_required = approval_required
            effective_mode = mode
            installed_step_count = len(effective_steps_for_policy)
        effective_policies.append(
            {
                "xmlid": policy.xmlid,
                "name": values.get("name", ""),
                "code": code,
                "target_model": target,
                "sequence": int(values.get("sequence", "0") or 0),
                "source_file": policy.files[0],
                "source_line": policy.line,
                "noupdate": policy.noupdate,
                "xml_approval_required": approval_required,
                "xml_mode": mode,
                "effective_approval_required": effective_approval_required,
                "effective_mode": effective_mode,
                "effective_runtime_state": runtime_state,
                "effective_manager_scope_key": values.get("manager_scope_key", ""),
                "template_replacement": bool(template),
                "effective_step_count": installed_step_count,
                "tier_sync_supported": target in sync_supported,
                "verification_status": "VERIFIED" if runtime_policy else "STATIC_ONLY",
            }
        )
        effective_steps.extend(effective_steps_for_policy)

    return effective_policies, effective_steps, sorted(set(replaced_step_xmlids))


def _domain_for_model(model: str) -> str:
    exact = {
        "sc.business.role.change": "企业治理",
        "project.project": "项目管理",
        "project.task": "项目管理",
        "sc.project.document": "项目管理",
        "sc.plan": "项目管理",
        "sc.plan.report": "项目管理",
        "sc.plan.version": "项目管理",
        "sc.construction.diary": "项目履约",
        "tender.doc.purchase": "市场经营",
        "tender.guarantee": "市场经营",
        "tender.document": "市场经营",
        "tender.opportunity": "市场经营",
        "tender.bid": "市场经营",
        "construction.contract": "合同管理",
        "sc.general.contract": "合同管理",
        "sc.contract.event": "合同管理",
        "sc.contract.change": "合同管理",
        "sc.site.variation": "项目履约",
        "purchase.order": "采购管理",
        "sc.material.purchase.request": "采购管理",
        "sc.material.rfq": "采购管理",
        "project.material.plan": "物资管理",
        "sc.material.outbound": "物资管理",
        "sc.material.inbound": "物资管理",
        "sc.material.acceptance": "物资管理",
        "sc.material.settlement": "物资管理",
        "sc.material.supplier.return": "物资管理",
        "sc.material.rental.plan": "租赁管理",
        "sc.material.rental.order": "租赁管理",
        "sc.material.rental.settlement": "租赁管理",
        "sc.equipment.plan": "租赁管理",
        "sc.equipment.request": "租赁管理",
        "sc.equipment.usage": "租赁管理",
        "sc.equipment.settlement": "租赁管理",
        "sc.labor.plan": "行政人事",
        "sc.labor.request": "行政人事",
        "sc.labor.usage": "行政人事",
        "sc.labor.settlement": "行政人事",
        "sc.attendance.checkin": "行政人事",
        "sc.hr.payroll.document": "行政人事",
        "sc.hr.salary.payment": "行政人事",
        "sc.subcontract.plan": "结算管理",
        "sc.subcontract.request": "结算管理",
        "sc.subcontract.settlement": "结算管理",
        "sc.settlement.order": "结算管理",
        "sc.settlement.adjustment": "结算管理",
        "project.settlement": "结算管理",
        "payment.request": "资金管理",
        "sc.payment.execution": "资金管理",
        "sc.financing.loan": "资金管理",
        "sc.self.funding.registration": "资金管理",
        "sc.treasury.reconciliation": "资金管理",
        "sc.fund.account.operation": "资金管理",
        "sc.expense.claim": "财务管理",
        "sc.receipt.income": "财务管理",
        "sc.invoice.registration": "财务管理",
        "sc.output.invoice.adjustment": "财务管理",
        "sc.tax.deduction.registration": "税务管理",
        "sc.tax.filing": "税务管理",
        "sc.safety.plan": "项目履约",
        "sc.safety.disclosure": "项目履约",
        "sc.safety.issue": "项目履约",
        "sc.quality.issue": "项目履约",
        "sc.workflow.instance": "企业治理",
        "sc.platform.maintenance.access": "平台治理",
        "sc.edition.release.snapshot": "平台治理",
        "sc.release.action": "平台治理",
        "sc.scene.version": "平台治理",
    }
    if model in exact:
        return exact[model]
    if model.startswith(("sc.platform.", "sc.edition.release.", "sc.release.")):
        return "平台治理"
    if model.startswith(("construction.", "sc.general.contract", "sc.contract.")):
        return "合同管理"
    if model.startswith(("sc.material.", "project.material.")):
        return "物资管理"
    if model.startswith(("payment.", "sc.payment.", "sc.financing.", "sc.treasury.", "sc.self.funding")):
        return "资金管理"
    if model.startswith(("sc.invoice.", "sc.output.invoice.", "sc.receipt.", "sc.expense.")):
        return "财务管理"
    if model.startswith(("sc.subcontract.", "sc.settlement.")):
        return "结算管理"
    if model.startswith(("sc.labor.", "sc.hr.", "sc.attendance.")):
        return "行政人事"
    if model.startswith(("sc.safety.", "sc.quality.", "sc.site.")):
        return "项目履约"
    return "项目履约"


def _method_refs(fact: ModelFact, names: set[str]) -> list[PythonMethod]:
    return [
        method
        for method_list in fact.methods.values()
        for method in method_list
        if names.intersection(method.calls) or method.name in names
    ]


def _unique_methods(methods: Iterable[PythonMethod]) -> list[PythonMethod]:
    seen: set[tuple[str, str, int]] = set()
    result: list[PythonMethod] = []
    for method in methods:
        key = (method.path, method.name, method.line)
        if key in seen:
            continue
        seen.add(key)
        result.append(method)
    return result


def _evidence(methods: Iterable[PythonMethod], limit: int = 6) -> str:
    rows = []
    for method in _unique_methods(methods):
        row = f"{method.path}:{method.line}"
        if method.name not in row and row not in rows:
            row += f" {method.name}"
        if row not in rows:
            rows.append(row)
        if len(rows) >= limit:
            break
    return ";".join(rows)


def _extract_approved_states(methods: Iterable[PythonMethod]) -> set[str]:
    values: set[str] = set()
    for method in methods:
        path = ROOT / method.path
        tree = ast.parse(path.read_text(encoding="utf-8"))
        function = next(
            (
                node
                for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == method.name
                and node.lineno == method.line
            ),
            None,
        )
        if function is None:
            continue
        for node in ast.walk(function):
            if not isinstance(node, ast.Call):
                continue
            name = (
                node.func.attr
                if isinstance(node.func, ast.Attribute)
                else node.func.id
                if isinstance(node.func, ast.Name)
                else ""
            )
            if name not in {
                "_assert_submission_approved",
                "ensure_handling_ready",
                "next_state_after_submit",
            }:
                continue
            for argument in node.args:
                literal = _literal(argument)
                for item in _as_list(literal):
                    if isinstance(item, str) and item in STATE_NAMES:
                        values.add(item)
        values.update(method.written_states & STATE_NAMES)
    return values


def build_business_inventory(
    constants: dict[str, Any],
    models: dict[str, ModelFact],
    policies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    selection = dict(constants["BUSINESS_MODEL_SELECTION"])
    policies_by_model: dict[str, list[dict[str, Any]]] = {}
    for policy in policies:
        policies_by_model.setdefault(policy["target_model"], []).append(policy)

    candidate_names = set(selection) | set(policies_by_model)
    for name, fact in models.items():
        if fact.abstract or fact.transient or name in APPROVAL_MODELS:
            continue
        call_names = {
            call
            for method_list in fact.methods.values()
            for method in method_list
            for call in method.calls
        }
        method_names = set(fact.methods)
        field_names = set(fact.fields)
        unified_call = bool(call_names & APPROVAL_HELPERS)
        direct_approval = bool(method_names & DIRECT_APPROVAL_METHODS)
        professional_followup = bool(
            "action_submit" in method_names
            and method_names & FOLLOWUP_STATE_METHODS
        )
        approval_field = any(
            "approval" in field_name or field_name in {"review_ids", "validation_status"}
            for field_name in field_names
        )
        if unified_call or direct_approval or professional_followup or approval_field:
            candidate_names.add(name)

    rows: list[dict[str, Any]] = []
    for model in sorted(candidate_names):
        fact = models.get(model)
        if (
            fact is None
            or fact.abstract
            or fact.transient
            or model in APPROVAL_MODELS
        ):
            continue
        all_methods = [
            method
            for method_list in fact.methods.values()
            for method in method_list
        ]
        calls = {call for method in all_methods for call in method.calls}
        tier_inherited = "tier.validation" in fact.inherits
        unified = bool(
            tier_inherited
            or calls & {"_start_submission_review", "request_validation", "validate_tier", "reject_tier"}
        )
        policy_rows = policies_by_model.get(model, [])
        policy_codes = [row["code"] for row in policy_rows]
        policy_required = [bool(row["effective_approval_required"]) for row in policy_rows]
        policy_runtime = [row["effective_runtime_state"] for row in policy_rows]

        start_methods = [
            method
            for method in all_methods
            if {"_start_submission_review", "request_validation", "next_state_after_submit"}
            & method.calls
        ]
        if not start_methods:
            start_methods = [
                method
                for method in all_methods
                if method.name == "action_submit"
            ]
        exec_methods = [
            method
            for method in all_methods
            if {
                "_assert_submission_approved",
                "ensure_handling_ready",
                "_approve_submission_review",
                "_reject_submission_review",
            }
            & method.calls
            or method.name.startswith("_complete_")
            or method.name in DIRECT_APPROVAL_METHODS
            or method.name in FOLLOWUP_STATE_METHODS
            or method.name in {"button_confirm", "action_post", "action_finish"}
        ]
        direct_decision_methods = [
            method
            for method in all_methods
            if method.name in DIRECT_APPROVAL_METHODS
        ]
        approved_states = (
            _extract_approved_states(exec_methods or all_methods)
            | (fact.approved_states & STATE_NAMES)
        )

        direct_reject = any(
            method.name in {"action_reject", "action_approval_reject"}
            for method in all_methods
        )
        direct_business_decision = bool(
            {
                "action_approve",
                "action_confirm",
                "action_effective",
                "action_approval_decision",
            }
            & set(fact.methods)
        ) and direct_reject and model != "sc.workflow.instance"

        if unified:
            authority = "sc.approval.policy -> tier.definition -> tier.review"
        elif direct_business_decision:
            authority = "business document methods (direct group/state decision)"
        elif policy_rows:
            authority = "sc.approval.policy declaration without tier execution"
        else:
            authority = "business state methods (no unified approval policy)"

        if unified and policy_rows:
            semantics = (
                "业务审批"
                if any(policy_required)
                else "统一审批已接入但默认关闭"
            )
        elif unified:
            semantics = "统一审批已接入但未配置初始化策略"
        elif model == "sc.workflow.instance":
            semantics = "历史流程引擎（默认禁用）"
        elif model.startswith(
            ("sc.platform.", "sc.edition.release.", "sc.release.", "sc.scene.version")
        ):
            semantics = "平台发布/运维审批（非企业业务）"
        elif direct_business_decision:
            semantics = "业务单据直接审批（未接入统一规则）"
        elif model.startswith("sc.safety.issue") or model.startswith("sc.quality.issue"):
            semantics = "专业整改/闭环状态确认"
        elif "action_done" in fact.methods:
            semantics = "专业审核/状态确认（未接入统一审批）"
        else:
            semantics = "业务状态确认/专业办理"

        if unified:
            no_policy = (
                "is_approval_required=false; _start_submission_review returns false and "
                "the caller's declared transition proceeds"
            )
        elif direct_decision_methods:
            no_policy = "not applicable: the business method decides directly"
        else:
            no_policy = "not applicable: no policy lookup in the detected approval path"

        evidence_parts = []
        if policy_rows:
            evidence_parts.append(
                ";".join(
                    f"{row['source_file']}:{row['source_line']}"
                    for row in policy_rows
                )
            )
        method_evidence = _evidence(start_methods + exec_methods + direct_decision_methods, 6)
        if method_evidence:
            evidence_parts.append(method_evidence)
        if not evidence_parts:
            evidence_parts.append(
                ";".join(
                    f"{path}:{min(fact.lines)}"
                    for path in sorted(fact.paths)
                    if fact.lines
                )
            )

        rows.append(
            {
                "model": model,
                "business_name": selection.get(model)
                or (policy_rows[0]["name"] if policy_rows else fact.description or model),
                "business_domain": _domain_for_model(model),
                "semantics": semantics,
                "module": fact.module,
                "submit_method": ",".join(sorted({row.name for row in start_methods})),
                "approval_authority": authority,
                "policy_code": ",".join(policy_codes),
                "approval_required_default": (
                    "true" if any(policy_required) else "false" if policy_rows else ""
                ),
                "tier_enabled": "true" if unified else "false",
                "policy_runtime_state": ",".join(sorted(set(policy_runtime))),
                "approved_state": ",".join(sorted(approved_states)),
                "execution_method": ",".join(sorted({row.name for row in exec_methods})),
                "no_policy_behavior": no_policy,
                "verification_status": "STATIC_ONLY",
                "evidence": "|".join(part for part in evidence_parts if part),
            }
        )
    return rows


def build_initialization_inventory(
    constants: dict[str, Any],
    xml_records: list[XmlFact],
    functions: list[dict[str, Any]],
    policies: list[dict[str, Any]],
    effective_steps: list[dict[str, Any]],
    replaced_step_xmlids: list[str],
    runtime: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    runtime_xmlids = set((runtime or {}).get("approval_xmlids", []))
    runtime_policies = {row["code"]: row for row in (runtime or {}).get("policies", [])}

    for policy in policies:
        installed = runtime_policies.get(policy["code"])
        rows.append(
            {
                "source_kind": "xml_policy_seed",
                "source_file": policy["source_file"],
                "source_line": policy["source_line"],
                "source_xmlid": policy["xmlid"],
                "model": "sc.approval.policy",
                "target_model": policy["target_model"],
                "policy_code": policy["code"],
                "scope_key": policy["effective_manager_scope_key"],
                "approval_required": str(policy["effective_approval_required"]).lower(),
                "mode": policy["effective_mode"],
                "noupdate": str(policy["noupdate"]).lower(),
                "install_action": (
                    "Python user-visible template overwrites policy and steps"
                    if policy["template_replacement"]
                    else "preserve XML policy declaration"
                ),
                "upgrade_action": (
                    "noupdate seed; generated Tier Definition is refreshed by sync_all_tier_definitions"
                    if policy["noupdate"]
                    else "module update may reapply managed XML fact"
                ),
                "final_tier_runtime": policy["effective_runtime_state"],
                "installed_outcome": (
                    f"policy present; steps={installed.get('step_count', 0)}"
                    if installed
                    else "not captured"
                ),
                "verification_status": "VERIFIED" if installed else "STATIC_ONLY",
                "evidence": f"{policy['source_file']}:{policy['source_line']}",
            }
        )

    for step in effective_steps:
        xmlid = step["source_xmlid"]
        installed_missing = bool(runtime and xmlid and xmlid not in runtime_xmlids)
        rows.append(
            {
                "source_kind": step["source_kind"],
                "source_file": step["source_file"],
                "source_line": step["source_line"],
                "source_xmlid": xmlid,
                "model": "sc.approval.step",
                "target_model": step["target_model"],
                "policy_code": step["policy_code"],
                "scope_key": step["scope_key"],
                "approval_required": "",
                "mode": "",
                "noupdate": str(step["noupdate"]).lower(),
                "install_action": step["install_action"],
                "upgrade_action": step["upgrade_action"],
                "final_tier_runtime": "base_tier_validation",
                "installed_outcome": (
                    "source XMLID absent after installation; replacement created without XMLID"
                    if installed_missing
                    else "source XMLID not declared; step is generated without XMLID"
                    if not xmlid and runtime
                    else "not captured"
                    if runtime is None
                    else "source XMLID remains installed"
                ),
                "verification_status": "VERIFIED" if runtime else "STATIC_ONLY",
                "evidence": f"{step['source_file']}:{step['source_line']}",
            }
        )

    for function in functions:
        rows.append(
            {
                "source_kind": "xml_function",
                "source_file": function["file"],
                "source_line": function["line"],
                "source_xmlid": "",
                "model": function["model"],
                "target_model": "",
                "policy_code": "",
                "scope_key": "",
                "approval_required": "",
                "mode": "",
                "noupdate": str(function["noupdate"]).lower(),
                "install_action": f"call {function['method']}",
                "upgrade_action": (
                    "runs on every upgrade and rewrites generated Tier Definitions"
                    if function["method"] in {"sync_all_tier_definitions", "sync_tier_definitions"}
                    else "first-install template guard only"
                    if function["method"] == "apply_user_visible_approval_templates"
                    else "runs when the module upgrade reloads this XML data block"
                ),
                "final_tier_runtime": "base_tier_validation",
                "installed_outcome": (
                    "executed during module installation"
                    if runtime and function["method"]
                    else "not captured"
                ),
                "verification_status": "STATIC_ONLY",
                "evidence": f"{function['file']}:{function['line']}",
            }
        )

    for xmlid in replaced_step_xmlids:
        rows.append(
            {
                "source_kind": "xml_step_replaced_on_install",
                "source_file": _relative(POLICY_MODEL),
                "source_line": constants.get("USER_VISIBLE_APPROVAL_TEMPLATES__line", 1),
                "source_xmlid": xmlid,
                "model": "sc.approval.step",
                "target_model": "",
                "policy_code": "",
                "scope_key": "",
                "approval_required": "",
                "mode": "",
                "noupdate": "true",
                "install_action": "XML step unlinked by apply_user_visible_approval_templates",
                "upgrade_action": "no reseed; replacement rows are not recreated on update",
                "final_tier_runtime": "base_tier_validation",
                "installed_outcome": (
                    "XMLID confirmed absent"
                    if runtime and xmlid not in runtime_xmlids
                    else "not captured"
                ),
                "verification_status": "VERIFIED" if runtime else "STATIC_ONLY",
                "evidence": (
                    f"{_relative(POLICY_MODEL)}:{_line_at(POLICY_MODEL, 'policy.step_ids.with_context')}"
                    f"|addons/smart_construction_core/data/approval_policy_tier_sync.xml"
                ),
            }
        )
    return rows


def build_role_scope_matrix(
    constants: dict[str, Any],
    runtime: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    role_data = json.loads(ROLE_MATRIX.read_text(encoding="utf-8"))
    scope_seed_labels = _scope_seed_labels()
    standard_roles = role_data["candidate_roles"]
    scope_to_roles: dict[str, list[str]] = {
        scope: [] for scope in constants["APPROVAL_SCOPE_GROUP_XMLIDS"]
    }
    role_labels = {}
    for role in standard_roles:
        role_labels[role["candidate_code"]] = role["label"]
        for scope in role["approval_scopes"]:
            scope_to_roles.setdefault(scope, []).append(role["candidate_code"])

    group_to_scopes: dict[str, list[str]] = {}
    for scope, xmlid in constants["APPROVAL_SCOPE_GROUP_XMLIDS"].items():
        group_to_scopes.setdefault(xmlid, []).append(scope)
    runtime_scopes = {
        row["scope_key"]: row for row in (runtime or {}).get("approval_scopes", [])
    }

    rows: list[dict[str, Any]] = []
    for scope, xmlid in sorted(
        constants["APPROVAL_SCOPE_GROUP_XMLIDS"].items(),
        key=lambda pair: pair[0],
    ):
        roles = sorted(scope_to_roles.get(scope, []))
        same_group = sorted(
            item for item in group_to_scopes.get(xmlid, []) if item != scope
        )
        runtime_row = runtime_scopes.get(scope, {})
        if scope == "project_manager":
            project_scope = (
                "GROUP_USERS_ONLY: tier.review assigns every user in the capability "
                "group; no project.user_id filter at assignment"
            )
        elif scope == "business_admin":
            project_scope = "NOT_APPLICABLE: enterprise configuration/reserved scope"
        else:
            project_scope = (
                "GROUP_USERS_ONLY: project/record limits depend on each target model's record rules"
            )
        rows.append(
            {
                "scope_key": scope,
                "scope_label": scope_seed_labels.get(
                    scope, constants["APPROVAL_SCOPE_LABELS"].get(scope, scope)
                ),
                "policy_selection_label": constants["APPROVAL_SCOPE_LABELS"].get(
                    scope, scope
                ),
                "label_mismatch": (
                    "true"
                    if scope_seed_labels.get(scope)
                    and scope_seed_labels.get(scope)
                    != constants["APPROVAL_SCOPE_LABELS"].get(scope, scope)
                    else "false"
                ),
                "group_xmlid": xmlid,
                "standard_roles": ";".join(roles),
                "standard_role_labels": ";".join(role_labels[item] for item in roles),
                "standard_role_count": len(roles),
                "shared_group_with": ";".join(same_group),
                "duplicate_group": "true" if same_group else "false",
                "empty_in_standard_roles": "true" if not roles else "false",
                "company_scope": (
                    "Tier Definition is company-scoped; group membership itself is global; "
                    "record rules and workbench authorization gate cross-company access"
                ),
                "project_scope": project_scope,
                "candidate_assignment": (
                    "reviewer_group_id.users at tier.review creation; no per-document approver list"
                ),
                "revocation_effect": (
                    "system-role removal changes group membership; reviewer/access predicates "
                    "are recomputed, but cross-request immediate revocation was not runtime-tested"
                ),
                "current_group_user_count": runtime_row.get("user_count", ""),
                "verification_status": "STATIC_ONLY",
                "evidence": (
                    "addons/smart_construction_core/models/support/approval_policy.py:"
                    f"{constants['APPROVAL_SCOPE_GROUP_XMLIDS__line']}|"
                    "addons_external/oca_server_ux/base_tier_validation/models/tier_review.py:"
                    f"{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}"
                ),
            }
        )
    return rows, scope_to_roles


@functools.lru_cache(maxsize=1)
def _scope_seed_labels() -> dict[str, str]:
    if not SCOPE_SEED.is_file():
        return {}
    tree = ET.parse(SCOPE_SEED)
    labels: dict[str, str] = {}
    for record in tree.iter():
        if record.tag.rsplit("}", 1)[-1] != "record":
            continue
        if record.attrib.get("model") != "sc.approval.scope":
            continue
        values = {
            child.attrib.get("name", ""): (child.text or "").strip()
            for child in record
            if child.tag.rsplit("}", 1)[-1] == "field"
        }
        scope_key = values.get("scope_key")
        if scope_key:
            labels[scope_key] = values.get("name", "")
    return labels


def build_configuration_surface() -> list[dict[str, Any]]:
    handler = _relative(CONFIG_HANDLER)
    scope_view = "addons/smart_construction_core/views/support/approval_scope_views.xml"
    policy_model = _relative(POLICY_MODEL)
    rows = [
        {
            "capability": "查看全部可配置审批业务",
            "status": "SUPPORTED",
            "behavior": "审批规则 selection 提供 50 个业务模型，规则页按业务模型读取当前公司或共享规则。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'def _payload')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "启用、关闭审批",
            "status": "SUPPORTED",
            "behavior": "approval_required/mode 归一化后保存，并同步 Tier Definition。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'def handle')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "增加审批步骤",
            "status": "SUPPORTED",
            "behavior": "steps_set 对缺少 id 的步骤创建新 sc.approval.step，并重写 sequence。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'for step_id, vals in prepared')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "删除审批步骤",
            "status": "PARTIAL",
            "behavior": "低代码 steps_set 对缺失步骤执行 active=false，不物理 unlink；原生表单可删除 one2many 行。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'if step_id not in seen_ids')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "调整审批顺序",
            "status": "SUPPORTED",
            "behavior": "steps_set 按提交数组重写 sequence，Tier Definition 使用负向优先级同步。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'self._step_vals(Policy, raw, (index + 1) * 10)')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "设置审批岗位",
            "status": "SUPPORTED",
            "behavior": "步骤仅允许 17 个已声明 scope_key，并映射到对应 res.groups。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'def _valid_scope_keys')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "设置金额条件",
            "status": "SUPPORTED",
            "behavior": "按模型声明的金额字段生成 Tier domain；未声明金额字段时拒绝金额条件。",
            "evidence": f"{policy_model}:{_line_at(POLICY_MODEL, 'def _tier_definition_domain')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "查看岗位对应人员",
            "status": "SUPPORTED",
            "behavior": "原生审批岗位人员菜单只读展示 17 岗位、人数及授权用户；人员仍由系统角色授权生成。",
            "evidence": f"{scope_view}:1|addons/smart_construction_core/models/support/approval_scope.py:{_line_at(ROOT / 'addons/smart_construction_core/models/support/approval_scope.py', 'def _compute_user_ids')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "识别无有效人员的岗位",
            "status": "PARTIAL",
            "behavior": "岗位人员列表显示 user_count=0，但审批规则保存只校验岗位存在，不阻止选择没有有效用户的岗位。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'if scope_key and scope_key not in self._valid_scope_keys(Policy)')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "设置不同企业审批规则",
            "status": "SUPPORTED",
            "behavior": "配置写当前公司规则；运行时本地公司规则优先于共享规则。",
            "evidence": f"{policy_model}:{_line_at(POLICY_MODEL, 'def get_active_policy')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "保存后同步运行规则",
            "status": "PARTIAL",
            "behavior": "保存后会调用 sync_tier_definitions，但该同步原地修改 Tier Definition，可能影响已存在的审批实例。",
            "evidence": f"{policy_model}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "配置管理员不因维护审批配置获得业务审批权",
            "status": "SUPPORTED",
            "behavior": "business_config_admin 标准角色的 approval_scopes 为空；配置处理器使用 sudo 代理维护规则，不自动授予审批组。",
            "evidence": f"{handler}:{_line_at(CONFIG_HANDLER, 'def _policy_model')}|docs/audit/init_data_04b/role_authority_matrix.json",
            "verification_status": "STATIC_ONLY",
        },
    ]
    return rows


def build_runtime_behavior() -> list[dict[str, Any]]:
    oca_validation = _relative(OCA_TIER_VALIDATION)
    oca_review = _relative(OCA_TIER_REVIEW)
    policy = _relative(POLICY_MODEL)
    rows = [
        (
            "A01",
            "没有审批规则",
            "get_active_policy returns empty; _start_submission_review returns false; handling gate can inline the submit transition",
            "caller advances directly",
            "STATIC_ONLY",
            f"{policy}:{_line_at(POLICY_MODEL, 'def is_approval_required')}",
            "",
        ),
        (
            "A02",
            "规则关闭",
            "inactive policy is excluded; approval_required=false or mode=none makes is_approval_required false",
            "direct transition",
            "STATIC_ONLY",
            f"{policy}:{_line_at(POLICY_MODEL, 'def get_active_policy')}",
            "",
        ),
        (
            "A03",
            "规则启用但没有步骤",
            "request_validation creates no tier.review; _start_submission_review raises UserError explicitly",
            "blocked with configuration error",
            "STATIC_ONLY",
            f"{policy}:{_line_at(POLICY_MODEL, 'if not record.request_validation()')}",
            "",
        ),
        (
            "A04",
            "步骤存在但没有审批人",
            "tier.review is created from reviewer_group_id.users; no runtime check rejects an empty active user set",
            "can become an unreviewable task",
            "GAP",
            f"{oca_review}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}",
            "G-004",
        ),
        (
            "A05",
            "存在多个审批人",
            "all users in reviewer_group_id are reviewer_ids; one reviewer decision completes the tier review",
            "one-of-group approval",
            "STATIC_ONLY",
            f"{oca_review}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}",
            "",
        ),
        (
            "A06",
            "连续步骤为同一人员",
            "sync creates one sequential Tier Definition per step without reviewer de-duplication",
            "same person can be asked to approve consecutive steps",
            "GAP",
            f"{policy}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}",
            "G-008",
        ),
        (
            "A07",
            "申请人与审批人为同一人",
            "no submitter-versus-reviewer exclusion is present in policy approval helper or OCA reviewer selection",
            "self-approval allowed if user belongs to the reviewer group",
            "GAP",
            f"{policy}:{_line_at(POLICY_MODEL, 'def _approve_submission_review')}",
            "G-009",
        ),
        (
            "A08",
            "当前项目负责人审批",
            "project_manager scope maps to the capability group; OCA selects all group users and does not query project.user_id",
            "not dynamically bound to the current project's owner",
            "GAP",
            f"{policy}:{_line_at(POLICY_MODEL, 'APPROVAL_SCOPE_GROUP_XMLIDS')}|{oca_review}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}",
            "G-003",
        ),
        (
            "A09",
            "其他项目负责人",
            "other users in the same capability group receive reviewer_ids; workbench/record-rule access may filter some records but assignment is not project-local",
            "not deterministically excluded at approval assignment",
            "GAP",
            f"{oca_review}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}|{_relative(WORKBENCH_SERVICE)}:{_line_at(WORKBENCH_SERVICE, 'def authorize_review_origin')}",
            "G-003",
        ),
        (
            "A10",
            "跨公司人员",
            "Tier Definition/request are company-scoped; reviewer group membership is global; final access is checked by record ACL/rules and workbench company gate",
            "company scope is not applied when reviewer_ids is computed",
            "STATIC_ONLY",
            f"{oca_validation}:{_line_at(OCA_TIER_VALIDATION, 'tier_definitions = td_obj.search')}|{_relative(WORKBENCH_SERVICE)}:{_line_at(WORKBENCH_SERVICE, 'company = record.company_id')}",
            "G-010",
        ),
        (
            "A11",
            "审批中修改审批规则",
            "sync_tier_definitions updates the existing tier.definition referenced by tier.review; reviewer_group_id is related to that mutable definition",
            "in-flight reviewer assignment can change",
            "GAP",
            f"{policy}:{_line_at(POLICY_MODEL, 'step.tier_definition_id.sudo().write(vals)')}|{oca_review}:{_line_at(OCA_TIER_REVIEW, 'reviewer_group_id = fields.Many2one')}",
            "G-005",
        ),
        (
            "A12",
            "审批中撤销人员角色",
            "reviewer_ids is computed from reviewer_group_id.users and decision methods require current can_review membership",
            "revocation is intended to take effect on the next authorization computation",
            "STATIC_ONLY",
            f"{oca_review}:{_line_at(OCA_TIER_REVIEW, 'def _compute_reviewer_ids')}|{policy}:{_line_at(POLICY_MODEL, 'if not record.can_review')}",
            "",
        ),
        (
            "A13",
            "驳回后重新提交",
            "live pending/waiting review blocks resubmission; rejected or validated instances are reset and rebuilt from current policy",
            "new chain is generated from current policy",
            "STATIC_ONLY",
            f"{policy}:{_line_at(POLICY_MODEL, 'record.restart_validation()')}",
            "",
        ),
        (
            "A14",
            "审批完成后执行业务",
            "business methods call _assert_submission_approved or consume the validated review before terminal transitions",
            "model-specific execution after approval",
            "STATIC_ONLY",
            f"{policy}:{_line_at(POLICY_MODEL, 'def _assert_submission_approved')}",
            "",
        ),
        (
            "A15",
            "重复提交及重复审批",
            "live review refuses duplicate start; validated instance returns None on a repeated approval helper call; terminal business idempotency remains model-owned",
            "approval-level duplicate guard exists; terminal business result not globally proven",
            "NOT_VERIFIED",
            f"{policy}:{_line_at(POLICY_MODEL, 'if record.validation_status in (\"waiting\", \"pending\")')}",
            "",
        ),
        (
            "A16",
            "金额条件未匹配",
            "Tier Definitions use declared amount domains; zero matched definitions causes _start_submission_review to raise instead of silently approving",
            "fails closed when approval is enabled but no tier matches",
            "STATIC_ONLY",
            f"{policy}:{_line_at(POLICY_MODEL, 'def _tier_definition_domain')}",
            "",
        ),
    ]
    return [
        {
            "scenario_id": scenario,
            "scenario": label,
            "observed_behavior": behavior,
            "outcome": outcome,
            "verification_status": status,
            "evidence": evidence,
            "gap_id": gap,
        }
        for scenario, label, behavior, outcome, status, evidence, gap in rows
    ]


def build_execution_closure() -> list[dict[str, Any]]:
    policy = _relative(POLICY_MODEL)
    workbench = _relative(WORKBENCH_SERVICE)
    payment_projection = _relative(PAYMENT_PROJECTION)
    return [
        {
            "stage": "业务单据提交",
            "implementation": "model action calls _start_submission_review after its own guards",
            "observed_behavior": "unified 50-model subset uses the common policy entry",
            "verification_status": "STATIC_ONLY",
            "gap_id": "G-007",
            "evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def _start_submission_review')}",
        },
        {
            "stage": "统一审批策略判定",
            "implementation": "sc.approval.policy.get_active_policy + is_approval_required",
            "observed_behavior": "company rule wins over shared; absent/disabled rule returns false",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def get_active_policy')}",
        },
        {
            "stage": "直接推进",
            "implementation": "caller receives false or ensure_handling_ready performs inline submit",
            "observed_behavior": "no approval instance is generated",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def ensure_handling_ready')}",
        },
        {
            "stage": "生成审批实例",
            "implementation": "request_validation creates tier.review rows from active Tier Definitions",
            "observed_behavior": "zero matching definitions raises a configuration error",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{_relative(OCA_TIER_VALIDATION)}:{_line_at(OCA_TIER_VALIDATION, 'def request_validation')}",
        },
        {
            "stage": "确定有效审批人",
            "implementation": "tier.review.reviewer_ids = reviewer_group_id.users",
            "observed_behavior": "global group membership; no project-owner or company filter at assignment",
            "verification_status": "GAP",
            "gap_id": "G-003,G-004,G-010",
            "evidence": f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}",
        },
        {
            "stage": "进入工作台待办",
            "implementation": "CurrentWorkItemService queries tier.review assigned to current user and then authorizes record scope",
            "observed_behavior": "workbench filters through record ACL/rule and business scope",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{workbench}:{_line_at(WORKBENCH_SERVICE, 'reviews = review_env[\"tier.review\"]')}",
        },
        {
            "stage": "打开业务单据",
            "implementation": "authorize_review_origin validates review model/res id, user membership, record read access, rules and can_review",
            "observed_behavior": "unauthorized reviewer receives no valid open authority",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{workbench}:{_line_at(WORKBENCH_SERVICE, 'def authorize_review_origin')}",
        },
        {
            "stage": "审批处理",
            "implementation": "common _approve_submission_review/_reject_submission_review or payment-specific methods",
            "observed_behavior": "validate/reject requires current can_review; reject can persist a reason",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def _reject_submission_review')}",
        },
        {
            "stage": "前端审批办理契约",
            "implementation": "payment projection publishes submit/approve/reject/done; generic models use native validate_tier/reject_tier through the UI contract",
            "observed_behavior": "action availability combines business state, preconditions and current authorization; role hints are informational and never grant authority",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{payment_projection}:{_line_at(PAYMENT_PROJECTION, 'def _action_entry')}|{workbench}:{_line_at(WORKBENCH_SERVICE, 'def authorize_review_origin')}",
        },
        {
            "stage": "审批结果回写",
            "implementation": "Tier review state and model/server-action callbacks advance the business record",
            "observed_behavior": "payment has dedicated decision/complete methods; other models consume validated reviews through callbacks or _assert_submission_approved",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{payment_projection}:{_line_at(PAYMENT_PROJECTION, 'def _authorization_for_action')}|{policy}:{_line_at(POLICY_MODEL, 'def _approve_submission_review')}",
        },
        {
            "stage": "下一审批步骤",
            "implementation": "OCA approve_sequence selects the next pending tier",
            "observed_behavior": "sequential order is enforced; duplicate reviewers or same person are not de-duplicated",
            "verification_status": "GAP",
            "gap_id": "G-008",
            "evidence": f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _compute_can_review')}",
        },
        {
            "stage": "驳回后重新提交",
            "implementation": "restart_validation/unlink old reviews and rebuild from current policy",
            "observed_behavior": "a live review cannot be silently restarted",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": f"{policy}:{_line_at(POLICY_MODEL, 'record.restart_validation()')}",
        },
        {
            "stage": "继续专业业务办理",
            "implementation": "model methods consume _assert_submission_approved and execute their own terminal transition",
            "observed_behavior": "implemented per model; two enterprise business approvals still bypass the unified policy",
            "verification_status": "GAP",
            "gap_id": "G-007",
            "evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def _assert_submission_approved')}",
        },
    ]


def build_gap_register(
    policies: list[dict[str, Any]],
    effective_steps: list[dict[str, Any]],
    replaced_step_xmlids: list[str],
    role_scopes: dict[str, list[str]],
    business_rows: list[dict[str, Any]],
    runtime: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    policy = _relative(POLICY_MODEL)
    no_role_scopes = sorted(
        scope for scope, roles in role_scopes.items() if not roles
    )
    shared = {}
    for step in effective_steps:
        shared.setdefault(step["group_xmlid"], set()).add(step["scope_key"])
    duplicate_groups = {
        group: sorted(scopes)
        for group, scopes in shared.items()
        if group and len(scopes) > 1
    }
    direct_business_models = [
        row["model"]
        for row in business_rows
        if row["semantics"] == "业务单据直接审批（未接入统一规则）"
    ]
    runtime_summary = (runtime or {}).get("summary", {})
    gaps = [
        {
            "gap_id": "G-001",
            "priority": "P1",
            "status": "GAP",
            "title": "采购审批岗位无标准企业角色承接",
            "impacted_business": "purchase.order",
            "observed_behavior": (
                "purchase_manager has no source role in the 18 standard roles; "
                "the approval group is separate capability-only membership"
            ),
            "source_evidence": "docs/audit/init_data_04b/role_authority_matrix.json|"
            + policy
            + f":{_line_at(POLICY_MODEL, '\"purchase_manager\"')}",
            "recommendation_owner": "INIT-DATA-04C-02 role/position design",
        },
        {
            "gap_id": "G-002",
            "priority": "P1",
            "status": "GAP",
            "title": "合同模板连续步骤共享同一执行组",
            "impacted_business": "construction.contract,sc.general.contract",
            "observed_behavior": (
                "contract_user and operation_user both map to "
                "group_sc_cap_contract_user; default templates place them consecutively"
            ),
            "source_evidence": (
                f"{policy}:{_line_at(POLICY_MODEL, 'APPROVAL_SCOPE_GROUP_XMLIDS')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-02 approval chain design",
        },
        {
            "gap_id": "G-003",
            "priority": "P1",
            "status": "GAP",
            "title": "项目负责人审批资格未绑定当前项目负责人",
            "impacted_business": "project_manager approval steps",
            "observed_behavior": (
                "Tier Definition uses project_manager capability group; OCA populates "
                "reviewer_ids from all group users and has no project.user_id predicate"
            ),
            "source_evidence": (
                f"{policy}:{_line_at(POLICY_MODEL, 'def _tier_definition_vals')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-02 dynamic approval identity design",
        },
        {
            "gap_id": "G-004",
            "priority": "P1",
            "status": "GAP",
            "title": "有效审批组为空时仍可生成无法办理的审批实例",
            "impacted_business": "all enabled approval policies",
            "observed_behavior": (
                "validation checks group presence, not active users; reviewer_ids becomes empty "
                "and no user receives a reviewable task"
            ),
            "source_evidence": (
                f"{policy}:{_line_at(POLICY_MODEL, 'def assert_user_can_approve')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-03 configuration validation",
        },
        {
            "gap_id": "G-005",
            "priority": "P1",
            "status": "GAP",
            "title": "审批规则同步会原地修改进行中审批所用的 Tier Definition",
            "impacted_business": "all pending tier.review records after configuration change",
            "observed_behavior": (
                "sync_tier_definitions writes existing step.tier_definition_id; tier.review "
                "reviewer_group_id is related to that mutable definition and reviewer_ids is computed from it"
            ),
            "source_evidence": (
                f"{policy}:{_line_at(POLICY_MODEL, 'step.tier_definition_id.sudo().write(vals)')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'reviewer_group_id = fields.Many2one')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-02 runtime snapshot design",
        },
        {
            "gap_id": "G-006",
            "priority": "P2",
            "status": "GAP",
            "title": "XML 与 Python 双重初始化删除 7 个源 XMLID 步骤、生成 27 个无 XMLID 步骤并留下 7 条停用孤儿定义",
            "impacted_business": "7 template-backed approval policies",
            "observed_behavior": (
                f"source XMLIDs deleted={len(replaced_step_xmlids)}; "
                f"xmlidless installed steps={runtime_summary.get('xmlidless_approval_steps', 'not captured')}; "
                f"tier definitions total={runtime_summary.get('tier_definition_count', 'not captured')}, "
                f"active={runtime_summary.get('active_tier_definition_count', 'not captured')}"
            ),
            "source_evidence": (
                f"addons/smart_construction_core/data/approval_policy_seed.xml|"
                f"{policy}:{_line_at(POLICY_MODEL, 'def apply_user_visible_approval_templates')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-03 initialization authority",
        },
        {
            "gap_id": "G-007",
            "priority": "P2",
            "status": "GAP",
            "title": "两项企业业务审批未接入统一审批规则",
            "impacted_business": ",".join(direct_business_models) or "none detected",
            "observed_behavior": (
                "business methods decide submitted/effective/rejected directly through capability "
                "group checks instead of sc.approval.policy + tier.validation"
            ),
            "source_evidence": (
                "addons/smart_construction_core/models/support/variation_change.py:"
                f"{_line_at(ROOT / 'addons/smart_construction_core/models/support/variation_change.py', 'def action_effective')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-02 approval coverage design",
        },
        {
            "gap_id": "G-008",
            "priority": "P2",
            "status": "GAP",
            "title": "连续步骤未去重同一审批人",
            "impacted_business": "multi-step policies",
            "observed_behavior": (
                "every configured step creates an independent sequential Tier Definition; "
                "the same user may approve multiple consecutive steps"
            ),
            "source_evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}",
            "recommendation_owner": "INIT-DATA-04C-02 chain simplicity design",
        },
        {
            "gap_id": "G-009",
            "priority": "P2",
            "status": "GAP",
            "title": "未禁止申请人审批本人单据",
            "impacted_business": "all unified policies",
            "observed_behavior": (
                "approval helper checks can_review but does not compare submitter with reviewer"
            ),
            "source_evidence": f"{policy}:{_line_at(POLICY_MODEL, 'def _approve_submission_review')}",
            "recommendation_owner": "INIT-DATA-04C-02 segregation-of-duty design",
        },
        {
            "gap_id": "G-010",
            "priority": "P2",
            "status": "STATIC_ONLY",
            "title": "审批人组本身不按公司过滤",
            "impacted_business": "multi-company organizations",
            "observed_behavior": (
                "Tier Definition and request are company-scoped, but reviewer_group_id.users "
                "is global; record rules/workbench provide the downstream company guard"
            ),
            "source_evidence": f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}",
            "recommendation_owner": "INIT-DATA-04C-02 company-scope design",
        },
        {
            "gap_id": "G-011",
            "priority": "P2",
            "status": "GAP",
            "title": "业务配置审批岗位的配置页显示名称与岗位真实名称不一致",
            "impacted_business": "business_admin approval position",
            "observed_behavior": (
                "approval_scope_seed.xml names it 配置审批执行人 and explicitly says it is "
                "independently appointed, while APPROVAL_SCOPE_LABELS presents it as 业务配置管理员; "
                "the standard business_config_admin role does not own this group"
            ),
            "source_evidence": (
                "addons/smart_construction_core/data/approval_scope_seed.xml:"
                f"{_line_at(SCOPE_SEED, 'configuration_approver')}|"
                f"{policy}:{_line_at(POLICY_MODEL, 'APPROVAL_SCOPE_LABELS')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-02 approval-position language design",
        },
        {
            "gap_id": "G-012",
            "priority": "P2",
            "status": "GAP",
            "title": "升级时嵌套 XML function 会再次覆盖一般合同审批规则名称",
            "impacted_business": "sc.general.contract approval policy",
            "observed_behavior": (
                "approval_policy_seed.xml puts the record seed under noupdate=1 but places "
                "a root-level search/write function after the data block; every module update "
                "rewrites the maintained policy name to 一般合同（公司）"
            ),
            "source_evidence": (
                "addons/smart_construction_core/data/approval_policy_seed.xml:"
                f"{_line_at(POLICY_SEED, '<function model=\"sc.approval.policy\" name=\"write\">')}"
            ),
            "recommendation_owner": "INIT-DATA-04C-03 initialization authority",
        },
    ]
    return gaps


def _status_legend() -> dict[str, str]:
    return {
        "VERIFIED": "已由本次隔离安装后的数据库回读确认。",
        "STATIC_ONLY": "由当前源码、XML、角色矩阵或既有测试实现确认，本批未重新运行业务行为。",
        "NOT_VERIFIED": "源码可见实现意图，但本批没有足够证据确认运行结果。",
        "GAP": "已确认的配置、权限、生命周期或初始化缺口，本批只登记不修复。",
    }


def _delivery_rows(
    policies: list[dict[str, Any]],
    effective_steps: list[dict[str, Any]],
    replaced_step_xmlids: list[str],
    role_rows: list[dict[str, Any]],
    config_rows: list[dict[str, Any]],
    business_rows: list[dict[str, Any]],
    runtime: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for policy in policies:
        rows.append(
            {
                "fact_id": f"source_policy:{policy['code']}",
                "fact_type": "source_policy",
                "name": policy["name"],
                "target_model": policy["target_model"],
                "scope_key": policy["effective_manager_scope_key"],
                "status": policy["verification_status"],
                "source": f"{policy['source_file']}:{policy['source_line']}",
                "details": (
                    f"required={policy['effective_approval_required']}; "
                    f"mode={policy['effective_mode']}; "
                    f"steps={policy['effective_step_count']}"
                ),
            }
        )
    for step in effective_steps:
        rows.append(
            {
                "fact_id": f"effective_step:{step['policy_code']}:{step['sequence']}:{step['scope_key']}",
                "fact_type": "effective_initial_step",
                "name": step["name"],
                "target_model": step["target_model"],
                "scope_key": step["scope_key"],
                "status": "VERIFIED" if runtime else "STATIC_ONLY",
                "source": f"{step['source_file']}:{step['source_line']}",
                "details": (
                    f"source={step['source_kind']}; "
                    f"source_xmlid={step['source_xmlid'] or 'NONE'}"
                ),
            }
        )
    rows.append(
        {
            "fact_id": "missing_step_xmlids",
            "fact_type": "source_to_installed_divergence",
            "name": "python template replaced XML steps",
            "target_model": "",
            "scope_key": "",
            "status": "VERIFIED" if runtime else "STATIC_ONLY",
            "source": _relative(POLICY_SEED),
            "details": ",".join(replaced_step_xmlids),
        }
    )
    for role in role_rows:
        rows.append(
            {
                "fact_id": f"scope:{role['scope_key']}",
                "fact_type": "role_to_approval_scope",
                "name": role["scope_label"],
                "target_model": "",
                "scope_key": role["scope_key"],
                "status": "STATIC_ONLY",
                "source": role["evidence"],
                "details": (
                    f"standard_roles={role['standard_roles'] or 'NONE'}; "
                    f"group={role['group_xmlid']}"
                ),
            }
        )
    for capability in config_rows:
        rows.append(
            {
                "fact_id": f"config:{capability['capability']}",
                "fact_type": "configuration_surface",
                "name": capability["capability"],
                "target_model": "",
                "scope_key": "",
                "status": capability["verification_status"],
                "source": capability["evidence"],
                "details": f"{capability['status']}: {capability['behavior']}",
            }
        )
    for business in business_rows:
        rows.append(
            {
                "fact_id": f"business:{business['model']}",
                "fact_type": "business_approval",
                "name": business["business_name"],
                "target_model": business["model"],
                "scope_key": business["policy_code"],
                "status": business["verification_status"],
                "source": business["evidence"],
                "details": (
                    f"domain={business['business_domain']}; "
                    f"semantics={business['semantics']}; "
                    f"tier={business['tier_enabled']}"
                ),
            }
        )
    return rows


def analyze_tier_definitions(
    policies: list[dict[str, Any]],
    effective_steps: list[dict[str, Any]],
    runtime: dict[str, Any] | None,
) -> dict[str, Any]:
    policy_by_code = {row["code"]: row for row in policies}
    expected: list[dict[str, Any]] = []
    for step in effective_steps:
        if not step["group_xmlid"]:
            continue
        policy = policy_by_code[step["policy_code"]]
        expected.append(
            {
                "name": f"{policy['name']} - {step['name']}",
                "model": step["target_model"],
                "reviewer_group_xmlid": step["group_xmlid"],
                "active": bool(
                    policy["effective_approval_required"]
                    and policy["effective_mode"] != "none"
                ),
                "policy_code": step["policy_code"],
                "scope_key": step["scope_key"],
            }
        )
    if not runtime:
        return {
            "expected_count": len(expected),
            "expected_active_count": sum(1 for row in expected if row["active"]),
            "runtime_count": 0,
            "runtime_active_count": 0,
            "matched_count": 0,
            "inactive_orphans": [],
            "unexpected_active_definitions": [],
            "verification_status": "STATIC_ONLY",
        }

    runtime_definitions = list(runtime.get("tier_definitions", []))
    unused = [dict(row) for row in runtime_definitions]
    matched = 0
    for expectation in expected:
        match = next(
            (
                index
                for index, row in enumerate(unused)
                if row.get("name") == expectation["name"]
                and row.get("model") == expectation["model"]
                and row.get("reviewer_group_xmlid")
                == expectation["reviewer_group_xmlid"]
            ),
            None,
        )
        if match is not None:
            unused.pop(match)
            matched += 1
    inactive_orphans = [row for row in unused if not row.get("active")]
    unexpected_active = [row for row in unused if row.get("active")]
    return {
        "expected_count": len(expected),
        "expected_active_count": sum(1 for row in expected if row["active"]),
        "runtime_count": len(runtime_definitions),
        "runtime_active_count": sum(
            1 for row in runtime_definitions if row.get("active")
        ),
        "matched_count": matched,
        "inactive_orphans": inactive_orphans,
        "unexpected_active_definitions": unexpected_active,
        "verification_status": (
            "VERIFIED"
            if matched == len(expected) and not unexpected_active
            else "GAP"
        ),
    }


def build_payload(
    *,
    runtime: dict[str, Any] | None = None,
) -> dict[str, list[dict[str, Any]] | dict[str, Any]]:
    constants = parse_policy_constants()
    xml_records, functions = parse_approval_xml()
    policies, effective_steps, replaced_xmlids = build_policy_facts(
        constants, xml_records, runtime
    )
    models = parse_model_facts()
    business = build_business_inventory(constants, models, policies)
    server_actions = parse_approval_server_actions()
    initialization = build_initialization_inventory(
        constants,
        xml_records,
        functions,
        policies,
        effective_steps,
        replaced_xmlids,
        runtime,
    )
    for action in server_actions["actions"]:
        initialization.append(
            {
                "source_kind": f"server_action_{action['direction']}",
                "source_file": action["source_file"],
                "source_line": action["source_line"],
                "source_xmlid": action["xmlid"],
                "model": "ir.actions.server",
                "target_model": action["mapped_model"],
                "policy_code": "",
                "scope_key": "",
                "approval_required": "",
                "mode": "",
                "noupdate": str(action["noupdate"]).lower(),
                "install_action": f"declare {action['direction']} Tier callback",
                "upgrade_action": (
                    "XML data reload; callback groups refreshed by "
                    "sync_tier_server_action_groups"
                ),
                "final_tier_runtime": "base_tier_validation",
                "installed_outcome": "source-declared callback; runtime record not separately captured",
                "verification_status": "STATIC_ONLY",
                "evidence": f"{action['source_file']}:{action['source_line']}",
            }
        )
    role_rows, role_scopes = build_role_scope_matrix(constants, runtime)
    runtime_behavior = build_runtime_behavior()
    configuration = build_configuration_surface()
    execution = build_execution_closure()
    gaps = build_gap_register(
        policies,
        effective_steps,
        replaced_xmlids,
        role_scopes,
        business,
        runtime,
    )
    auxiliary_sources = scan_auxiliary_initialization_sources()
    coverage = source_coverage()
    tier_models = sorted(
        row["model"] for row in business if row["tier_enabled"] == "true"
    )
    mapped_tier_models = set(server_actions["mapping"])
    unmapped_tier_models = sorted(set(tier_models) - mapped_tier_models)
    custom_callback_models = [
        model
        for model in unmapped_tier_models
        if models.get(model)
        and {
            "validate_tier",
            "_validate_tier",
        }.intersection(models[model].methods)
    ]
    tier_analysis = analyze_tier_definitions(policies, effective_steps, runtime)
    delivery_rows = _delivery_rows(
        policies,
        effective_steps,
        replaced_xmlids,
        role_rows,
        configuration,
        business,
        runtime,
    )
    runtime_summary = (runtime or {}).get("summary", {})
    actual_policies = len(runtime_summary.get("policies", [])) if isinstance(
        runtime_summary.get("policies"), list
    ) else int(runtime_summary.get("policy_count", 0))
    xmlidless = int(
        runtime_summary.get(
            "xmlidless_approval_steps",
            len([step for step in effective_steps if not step["source_xmlid"]]),
        )
    )
    required_policies = sum(
        1 for row in policies if row["effective_approval_required"]
    )
    domain_counts: dict[str, int] = {}
    for row in business:
        domain = row["business_domain"]
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
    missing_role_scopes = sorted(
        row["scope_key"] for row in role_rows if row["empty_in_standard_roles"] == "true"
    )
    shared_groups = sorted(
        {
            row["group_xmlid"]
            for row in role_rows
            if row["duplicate_group"] == "true"
        }
    )
    approval_scope_runtime = (runtime or {}).get("approval_scopes", [])
    summary = {
        "business_models": len(business),
        "business_models_with_unified_tier": sum(
            1 for row in business if row["tier_enabled"] == "true"
        ),
        "business_models_outside_unified_tier_with_approval_signal": sum(
            1 for row in business if row["tier_enabled"] == "false"
        ),
        "seed_policies": len(policies),
        "seed_policies_requiring_approval": required_policies,
        "effective_approval_steps": len(effective_steps),
        "python_template_policies": len(constants["USER_VISIBLE_APPROVAL_TEMPLATES"]),
        "replaced_xml_step_xmlids": len(replaced_xmlids),
        "expected_xmlidless_steps": len(
            [step for step in effective_steps if not step["source_xmlid"]]
        ),
        "approval_scopes": len(role_rows),
        "standard_roles": 18,
        "unassigned_standard_scopes": missing_role_scopes,
        "duplicate_group_xmlids": shared_groups,
        "configuration_rows": len(configuration),
        "runtime_scenarios": len(runtime_behavior),
        "gaps": len(gaps),
        "domains": domain_counts,
        "runtime_verified": runtime is not None,
        "installed_policies": int(
            runtime_summary.get(
                "policy_count",
                actual_policies,
            )
        ),
        "installed_steps": int(
            runtime_summary.get("step_count", len(effective_steps))
        ),
        "installed_xmlidless_steps": xmlidless,
        "installed_tier_definitions": int(
            runtime_summary.get("tier_definition_count", 0)
        ),
        "expected_tier_definitions": tier_analysis["expected_count"],
        "installed_active_tier_definitions": tier_analysis["runtime_active_count"],
        "inactive_orphan_tier_definitions": len(tier_analysis["inactive_orphans"]),
        "fresh_install_populated_approval_scopes": sum(
            1 for row in approval_scope_runtime if int(row.get("user_count") or 0) > 0
        ),
        "fresh_install_empty_approval_scopes": sum(
            1 for row in approval_scope_runtime if int(row.get("user_count") or 0) == 0
        ),
        "csv_files_scanned": auxiliary_sources["csv_files_scanned"],
        "csv_approval_producers": len(auxiliary_sources["csv_approval_producers"]),
        "manifest_hooks_scanned": len(auxiliary_sources["manifest_hooks"]),
        "approval_hook_producers": len(auxiliary_sources["approval_hook_producers"]),
        "tier_server_actions": len(server_actions["actions"]),
        "tier_server_action_mapped_models": len(server_actions["mapping"]),
        "missing_tier_server_actions": len(server_actions["missing_mapped_xmlids"]),
        "unclaimed_tier_server_actions": len(server_actions["unclaimed_tier_actions"]),
        "tier_models_without_server_action": unmapped_tier_models,
        "tier_models_with_model_callback_override": custom_callback_models,
        "modules_scanned": coverage["modules_scanned"],
        "source_files_scanned": coverage["source_files_scanned"],
    }
    matrix = {
        "schema": "sce.init_data_04c.approval_authority_matrix.v1",
        "source_digest": source_digest(),
        "status_definitions": _status_legend(),
        "source_coverage": coverage,
        "summary": summary,
        "policy_constants": {
            key: sorted(value) if isinstance(value, set) else value
            for key, value in constants.items()
            if not key.endswith("__line")
        },
        "policies": policies,
        "effective_steps": effective_steps,
        "replaced_xml_step_xmlids": replaced_xmlids,
        "role_scope_matrix": role_rows,
        "business_inventory": business,
        "initialization_inventory": initialization,
        "initialization_scan_coverage": auxiliary_sources,
        "tier_server_action_inventory": {
            **server_actions,
            "tier_validation_models": tier_models,
            "models_without_mapped_server_action": unmapped_tier_models,
            "models_with_model_callback_override": custom_callback_models,
        },
        "runtime_behavior": runtime_behavior,
        "configuration_surface": configuration,
        "execution_closure": execution,
        "tier_definition_analysis": tier_analysis,
        "gap_register": gaps,
        "runtime_evidence": {
            "present": runtime is not None,
            "path": _relative(RUNTIME_EVIDENCE),
            "installed_source_digest": (runtime or {}).get(
                "installed_source_digest", ""
            ),
            "cleanup": (runtime or {}).get("cleanup", "not_run"),
            "summary": runtime_summary,
        },
        "domains": [
            {
                "domain": domain,
                "model_count": domain_counts.get(domain, 0),
                "models": [
                    row["model"]
                    for row in business
                    if row["business_domain"] == domain
                ],
            }
            for domain in DOMAIN_ORDER
        ],
        "verification_limits": [
            "Static source and existing role-matrix facts do not prove arbitrary live configuration combinations.",
            "Runtime A01-A16 behavior is not re-executed by this audit; isolated installation verifies declared and generated database facts only.",
            "Business approval is distinguished from professional confirmation, status closure and accounting posting.",
            "No default approval policy is recommended or changed by this audit.",
        ],
    }
    return {
        "summary": summary,
        "policies": policies,
        "effective_steps": effective_steps,
        "business": business,
        "initialization": initialization,
        "roles": role_rows,
        "runtime_behavior": runtime_behavior,
        "configuration": configuration,
        "execution": execution,
        "tier_analysis": tier_analysis,
        "gaps": gaps,
        "delivery_rows": delivery_rows,
        "matrix": matrix,
    }


CSV_SCHEMAS = {
    "approval_business_inventory.csv": [
        "model",
        "business_name",
        "business_domain",
        "semantics",
        "module",
        "submit_method",
        "approval_authority",
        "policy_code",
        "approval_required_default",
        "tier_enabled",
        "policy_runtime_state",
        "approved_state",
        "execution_method",
        "no_policy_behavior",
        "verification_status",
        "evidence",
    ],
    "approval_initialization_inventory.csv": [
        "source_kind",
        "source_file",
        "source_line",
        "source_xmlid",
        "model",
        "target_model",
        "policy_code",
        "scope_key",
        "approval_required",
        "mode",
        "noupdate",
        "install_action",
        "upgrade_action",
        "final_tier_runtime",
        "installed_outcome",
        "verification_status",
        "evidence",
    ],
    "approval_role_scope_matrix.csv": [
        "scope_key",
        "scope_label",
        "policy_selection_label",
        "label_mismatch",
        "group_xmlid",
        "standard_roles",
        "standard_role_labels",
        "standard_role_count",
        "shared_group_with",
        "duplicate_group",
        "empty_in_standard_roles",
        "company_scope",
        "project_scope",
        "candidate_assignment",
        "revocation_effect",
        "current_group_user_count",
        "verification_status",
        "evidence",
    ],
    "approval_runtime_behavior.csv": [
        "scenario_id",
        "scenario",
        "observed_behavior",
        "outcome",
        "verification_status",
        "evidence",
        "gap_id",
    ],
    "approval_configuration_surface.csv": [
        "capability",
        "status",
        "behavior",
        "evidence",
        "verification_status",
    ],
    "approval_execution_closure.csv": [
        "stage",
        "implementation",
        "observed_behavior",
        "verification_status",
        "gap_id",
        "evidence",
    ],
    "approval_gap_register.csv": [
        "gap_id",
        "priority",
        "status",
        "title",
        "impacted_business",
        "observed_behavior",
        "source_evidence",
        "recommendation_owner",
    ],
}


def _csv_text(rows: list[dict[str, Any]], fields: list[str]) -> str:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in fields})
    return stream.getvalue()


def render_report(
    payload: dict[str, Any],
    runtime: dict[str, Any] | None,
) -> str:
    summary = payload["summary"]
    gaps = payload["gaps"]
    roles = payload["roles"]
    business = payload["business"]
    runtime_summary = (runtime or {}).get("summary", {})
    tier_analysis = payload["tier_analysis"]
    runtime_status = (
        "本次隔离安装回读完成"
        if runtime and runtime_summary
        else "当前产物未附隔离安装回读"
    )
    empty_scopes = [
        row for row in roles if row["empty_in_standard_roles"] == "true"
    ]
    duplicate_scopes = [
        row
        for row in roles
        if row["duplicate_group"] == "true"
        and row["scope_key"] < row["shared_group_with"]
    ]
    label_mismatches = [
        row for row in roles if row["label_mismatch"] == "true"
    ]
    direct_models = [
        row["model"]
        for row in business
        if row["semantics"] == "业务单据直接审批（未接入统一规则）"
    ]
    template_codes = [
        row["code"]
        for row in payload["policies"]
        if row["template_replacement"]
    ]
    replaced_xmlids = payload["matrix"]["replaced_xml_step_xmlids"]
    lines = [
        "# INIT-DATA-04C-01 企业标准审批事实审计报告",
        "",
        "## 1. 结论摘要",
        "",
        f"本批共盘点 **{summary['business_models']}** 个含审批信号的自研业务记录模型，其中 "
        f"**{summary['business_models_with_unified_tier']}** 个显式接入 `tier.validation`，"
        f"**{summary['business_models_outside_unified_tier_with_approval_signal']}** 个存在审批/确认/状态办理方法但未通过统一审批策略执行。",
        "",
        f"源码声明 **{summary['seed_policies']}** 条审批策略，其中 "
        f"**{summary['seed_policies_requiring_approval']}** 条默认启用；"
        f"**{summary['python_template_policies']}** 套 Python 用户可见模板在首次安装时覆盖对应 XML 策略和步骤。"
        f"最终初始步骤 **{summary['effective_approval_steps']}** 条，其中 **{summary['replaced_xml_step_xmlids']}** 条 XML 源步骤 XMLID 被替换删除，"
        f"**{summary['expected_xmlidless_steps']}** 条安装步骤不带 XMLID。",
        "",
        f"本次运行态状态：**{runtime_status}**。隔离安装统计为策略 "
        f"`{runtime_summary.get('policy_count', 'not_run')}`、步骤 "
        f"`{runtime_summary.get('step_count', 'not_run')}`、无 XMLID 步骤 "
        f"`{runtime_summary.get('xmlidless_approval_steps', 'not_run')}`、"
        f"Tier Definition `{runtime_summary.get('tier_definition_count', 'not_run')}`；"
        f"清理状态 `{runtime.get('cleanup', 'not_run') if runtime else 'not_run'}`。",
        "",
        (
            f"按当前 35 条有效步骤应映射 {tier_analysis['expected_count']} 条 Tier Definition；"
            f"运行态实际存在 {tier_analysis['runtime_count']} 条，其中 "
            f"{tier_analysis['matched_count']} 条与当前步骤匹配、"
            f"{len(tier_analysis['inactive_orphans'])} 条为已停用孤儿定义，"
            f"启用 {tier_analysis['runtime_active_count']} 条。"
            if runtime
            else "当前未附运行态 Tier Definition 对账。"
        ),
        "",
        (
            f"隔离标准安装后，{summary['fresh_install_empty_approval_scopes']} 个审批岗位均没有有效用户，"
            f"已有人选的岗位为 {summary['fresh_install_populated_approval_scopes']} 个。"
            "这意味着模块安装本身不提供审批人员，必须先完成企业人员与系统角色授权；"
            "当前运行时不会因岗位为空而在提交前给出配置阻断。"
            if runtime
            else "标准安装中的审批岗位人员数未采集。"
        ),
        "",
        "### 四个优先问题的直接回答",
        "",
        "1. **采购审批岗位没有标准角色承接。** `purchase_manager` 在 18 个标准角色的 `approval_scopes` 中为空；采购经办角色不能自然获得采购审核资格。",
        "2. **合同重复岗位属实。** `contract_user` 与 `operation_user` 映射到同一个 `group_sc_cap_contract_user`，而默认合同模板把两步连续排列。",
        "3. **项目负责人审批尚未绑定当前项目负责人。** `project_manager` 只映射能力组，OCA Tier Review 把该组全部用户代入 `reviewer_ids`，没有 `project.user_id` 过滤。后续记录规则仍可能拒绝多数用户打开单据，但审批资格分配本身不是项目动态身份。",
        "4. **XML/Python 双生产是 7 条缺失 XMLID 的直接根因。** 首次安装先建 XML 步骤，随后 `apply_user_visible_approval_templates()` 删除这些步骤并按模板重新创建无 XMLID 步骤；`noupdate=1` 只阻止升级重播，不保留被删除步骤的 XMLID。",
        "",
        "## 2. 证据状态",
        "",
        "| 状态 | 含义 |",
        "|---|---|",
    ]
    for status in STATUS_VALUES:
        lines.append(f"| `{status}` | {_status_legend()[status]} |")
    lines.extend(
        [
            "",
            "## 3. 审批权威与业务语义",
            "",
            "本报告没有把所有出现 `approve`、`confirm` 或 `submit` 的模型一概判为业务审批。分类如下：",
            "",
            "- `业务审批`：业务提交后由 `sc.approval.policy` 判定并生成 `tier.review`。",
            "- `统一审批已接入但默认关闭`：代码已接入 Tier Validation，但安装策略 `approval_required=0`。",
            "- `业务单据直接审批（未接入统一规则）`：由业务模型的确认/生效方法直接判断，当前批次不得视为统一审批覆盖。",
            "- `专业整改/闭环状态确认`：质量、安全等整改与闭环状态，不等同于业务经营者审批。",
            "- `平台发布/运维审批`：平台维护、发布快照，不进入企业 18 角色目录。",
            "",
            f"当前检测到未接入统一规则且含直接业务审批动作的模型："
            + (", ".join(f"`{item}`" for item in direct_models) or "无")
            + "。",
            "",
            "另有 `sc.workflow.instance` 历史流程引擎实现，但运行入口要求 "
            "`allow_legacy_workflow_runtime`，默认关闭；本批不把它计作现行业务审批。",
            "",
            "## 4. 初始化来源与 7 条缺失 XMLID",
            "",
            f"7 套 Python 用户可见模板对应的策略为："
            + ", ".join(f"`{code}`" for code in template_codes)
            + "。",
            "",
            "安装顺序与结果如下：",
            "",
            "```text",
            "approval_policy_seed.xml（noupdate=1）",
            "  -> 创建 15 条策略和 15 条源步骤",
            "approval_policy_tier_sync.xml（noupdate=1）",
            "  -> apply_user_visible_approval_templates()",
            "     -> 对 7 条模板策略删除原步骤",
            "     -> 被删步骤对应的 7 条 Tier Definition 仅停用，不删除",
            "     -> 新建 27 条步骤，未写 ir.model.data XMLID",
            "  -> sync_tier_definitions()",
            "     -> 当前 35 条步骤对应 35 条定义；另有 7 条停用孤儿定义",
            "升级时",
            "  -> noupdate 种子不重播",
            "  -> sync_all_tier_definitions() 仍会刷新生成的 Tier Definition",
            "```",
            "",
            "这能解释此前审计中的数字同时成立：15 条策略、35 条步骤、27 条无 XMLID 步骤、7 条源 XMLID 安装后缺失。"
            "源码与隔离回读的逐项结果见 `approval_initialization_inventory.csv` 和 `approval_runtime_evidence.json`。",
            "",
            "安装后缺失的 7 个源 XMLID 为："
            + ", ".join(f"`{item}`" for item in replaced_xmlids)
            + "。这些步骤由 Python 模板重新创建，因此最终 7 条模板策略生效的是 Python 步骤集合；其余 8 条策略继续使用 XML 步骤。"
            "被删除步骤在 `ScApprovalStep.unlink()` 中只把对应 Tier Definition 设为停用，故数据库留下 7 条停用孤儿定义。",
            "",
            "当前可识别的多生产来源：",
            "",
            "- `approval_policy_seed.xml` 同时声明 7 套会被 Python 模板整体替换的步骤；",
            "- `approval_policy_seed.xml` 把记录种子置于 `noupdate=1`，但尾部嵌套 `search/write` 位于该数据块之外，因此每次升级都会再次覆盖一般合同审批规则名称；",
            "- Python `USER_VISIBLE_APPROVAL_TEMPLATES` 在首次安装时删除并重建步骤；",
            "- `approval_policy_tier_sync.xml` 与 `action_groups_patch.xml` 都调用 `sync_all_tier_definitions()`；",
            "- 业务配置处理器在每次规则或步骤保存后再次调用 `sync_tier_definitions()`。",
            "",
            f"初始化来源扫描覆盖 {summary['csv_files_scanned']} 个非权限/非测试 CSV 文件，"
            f"发现审批初始化生产者 {summary['csv_approval_producers']} 个；"
            f"覆盖 {summary['manifest_hooks_scanned']} 个 manifest hook，"
            f"发现直接审批初始化 hook {summary['approval_hook_producers']} 个。",
            "",
            "后续 INIT-DATA-04C-03 可选择的收敛方向是：最终审批链只保留一个初始化所有权；名称直接写种子字段而不使用嵌套函数；升级时只保留一个覆盖全部组与 Action 补丁后的 Tier Definition 同步入口。"
            "本批不选择默认审批规则，也不修改上述任何来源。",
            "",
            "## 5. 18 个标准角色与 17 个审批岗位",
            "",
            "| 岗位 | 标准角色 | 重复执行组 | 标准角色为空 |",
            "|---|---|:---:|:---:|",
        ]
    )
    for row in roles:
        lines.append(
            f"| `{row['scope_key']}` {row['scope_label']} | "
            f"{row['standard_roles'].replace(';', ', ') or '—'} | "
            f"{'是' if row['duplicate_group'] == 'true' else '否'} | "
            f"{'是' if row['empty_in_standard_roles'] == 'true' else '否'} |"
        )
    lines.extend(
        [
            "",
            "标准角色中为空的审批岗位："
            + (", ".join(f"`{row['scope_key']}`" for row in empty_scopes) or "无")
            + "。",
            "",
            "其中 `business_admin` 的种子说明明确要求独立任命，不等同于业务配置管理员，因此它是保留特殊岗位而非自动标准角色。"
            "`purchase_manager` 没有对应标准角色，也没有同等标准授权路径，构成可执行性风险。",
            "",
            "岗位名称不一致："
            + (
                ", ".join(
                    f"`{row['scope_key']}` 真实岗位为“{row['scope_label']}”，配置页显示为“{row['policy_selection_label']}”"
                    for row in label_mismatches
                )
                or "无"
            )
            + "。",
            "",
            "重复执行组："
            + (
                ", ".join(
                    f"`{row['scope_key']}` / `{row['shared_group_with']}` -> `{row['group_xmlid']}`"
                    for row in duplicate_scopes
                )
                or "无"
            )
            + "。",
            "",
            "审批资格只是“能进入该审批步骤候选人集合”。最终是否能够打开并办理单据，仍由目标模型 ACL、记录规则、当前公司和工作台 `authorize_review_origin` 共同裁决。本报告不把岗位资格等同于任意单据审批权。",
            "",
            "## 6. 配置管理员实际能力",
            "",
            "| 能力 | 状态 | 当前行为 |",
            "|---|---|---|",
        ]
    )
    for row in payload["configuration"]:
        lines.append(
            f"| {row['capability']} | {row['status']} | {row['behavior']} |"
        )
    lines.extend(
        [
            "",
            "配置管理员能够维护规则、步骤、顺序、岗位、金额条件和公司覆盖规则，也能通过只读“审批岗位人员”页面看到每个岗位的实际人员。"
            "当前缺口不是完全看不到空岗位，而是保存规则时不阻止选择没有有效人员的岗位，也不在运行时对空候选人给出明确配置错误。",
            "",
            "## 7. 审批执行闭环",
            "",
            f"审批回调来源对账：{summary['tier_server_action_mapped_models']} 个 Tier 模型映射到 "
            f"{summary['tier_server_actions']} 个源码声明的 Server Action，"
            f"缺失映射 XMLID {summary['missing_tier_server_actions']} 个、未归属 Tier 回调 "
            f"{summary['unclaimed_tier_server_actions']} 个。"
            + (
                "没有独立 Server Action 的 Tier 模型为 "
                + ", ".join(
                    f"`{item}`" for item in summary["tier_models_without_server_action"]
                )
                + "；其中模型自身覆写了 `validate_tier/_validate_tier`，"
                + "采用模型回调路径。"
                if summary["tier_models_without_server_action"]
                else ""
            ),
            "",
            "| 节点 | 当前实现与结论 | 状态 |",
            "|---|---|---|",
        ]
    )
    for row in payload["execution"]:
        lines.append(
            f"| {row['stage']} | {row['observed_behavior']} | `{row['verification_status']}` |"
        )
    lines.extend(
        [
            "",
            "工作台待办并不是直接相信 `reviewer_group_id`：`CurrentWorkItemService` 和 `authorize_review_origin` 还会检查当前记录读取 ACL、记录规则、当前公司、业务范围和 `can_review`。"
            "但是审批实例的候选人集合本身仍是组级候选，不存在项目负责人动态绑定、空岗位阻断或审批中配置快照。",
            "",
            "## 8. A01-A16 运行行为",
            "",
            "| 编号 | 场景 | 实际行为 | 结论 |",
            "|---|---|---|---|",
        ]
    )
    for row in payload["runtime_behavior"]:
        lines.append(
            f"| {row['scenario_id']} | {row['scenario']} | "
            f"{row['observed_behavior']} | `{row['verification_status']}` |"
        )
    lines.extend(
        [
            "",
            "A01-A16 以源码追踪为主要依据，未在本批创建 16 组通用 ORM 行为矩阵。"
            "凡无法由当前静态路径和无业务写入的安装回读确定的终态幂等性，均保留为 `NOT_VERIFIED`，而不是写成通过。",
            "",
            "## 9. 问题登记",
            "",
            "| 编号 | 优先级 | 问题 | 影响业务 |",
            "|---|---|---|---|",
        ]
    )
    for gap in gaps:
        lines.append(
            f"| {gap['gap_id']} | {gap['priority']} | {gap['title']} | {gap['impacted_business']} |"
        )
    lines.extend(
        [
            "",
            "## 10. 覆盖边界与下一步",
            "",
            f"源码扫描覆盖 {summary['modules_scanned']} 个自研模块、"
            f"{summary['source_files_scanned']} 个生产 Python/XML/CSV 文件；"
            "未依赖 15 条初始化策略反推业务范围。",
            "",
            "### 业务领域覆盖",
            "",
            "| 业务领域 | 含审批/确认信号的模型数 | 说明 |",
            "|---|---:|---|",
        ]
    )
    zero_domain_notes = {
        "成本管理": "未发现独立成本审批模型；成本事实由预算、采购、合同和财务办理来源承接。",
        "会计账务": "未发现自研会计凭证审批模型；Odoo 凭证过账属于会计状态执行，不能等同于业务审批。",
    }
    for domain in payload["matrix"]["domains"]:
        lines.append(
            f"| {domain['domain']} | {domain['model_count']} | "
            f"{zero_domain_notes.get(domain['domain'], '已纳入业务清单。')} |"
        )
    lines.extend(
        [
            "",
            "- 本批覆盖全部自研模块中的审批政策模型、显式 Tier Validation 模型、直接审批/确认信号模型，以及标准角色矩阵、配置处理器、工作台和 OCA 审批路径。",
            "- 未修改任何产品源码、初始化数据、18 角色、审批岗位、权限、前端或 Practice。",
            "- 默认审批链是否应启用、精简或改为可选模板，属于下一阶段产品裁定；本报告只给出事实、风险和决策入口。",
            "- 所有审计结果应在 `INIT-DATA-04C-02` 中逐项裁定，未裁定的模型不得由执行器自行设定默认审批。",
            "",
            "## 11. 交付物",
            "",
            "- `approval_business_inventory.csv`",
            "- `approval_initialization_inventory.csv`",
            "- `approval_role_scope_matrix.csv`",
            "- `approval_runtime_behavior.csv`",
            "- `approval_configuration_surface.csv`",
            "- `approval_execution_closure.csv`",
            "- `approval_gap_register.csv`",
            "- `approval_authority_matrix.json`",
            "- `approval_runtime_evidence.json`",
        ]
    )
    return "\n".join(lines) + "\n"


def generate_outputs(runtime: dict[str, Any] | None = None) -> dict[str, str]:
    if runtime is None and RUNTIME_EVIDENCE.is_file():
        runtime = json.loads(RUNTIME_EVIDENCE.read_text(encoding="utf-8"))
    payload = build_payload(runtime=runtime)
    outputs: dict[str, str] = {}
    for filename, fields in CSV_SCHEMAS.items():
        key = {
            "approval_business_inventory.csv": "business",
            "approval_initialization_inventory.csv": "initialization",
            "approval_role_scope_matrix.csv": "roles",
            "approval_runtime_behavior.csv": "runtime_behavior",
            "approval_configuration_surface.csv": "configuration",
            "approval_execution_closure.csv": "execution",
            "approval_gap_register.csv": "gaps",
        }[filename]
        outputs[filename] = _csv_text(payload[key], fields)
    outputs["approval_authority_matrix.json"] = (
        json.dumps(payload["matrix"], ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    )
    outputs["approval_authority_audit.md"] = render_report(payload, runtime)
    return outputs


def write_generated(runtime: dict[str, Any] | None = None) -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if runtime is not None:
        RUNTIME_EVIDENCE.write_text(
            json.dumps(runtime, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    for filename, text in generate_outputs(runtime).items():
        (OUTPUT_DIR / filename).write_text(text, encoding="utf-8")


def verify_generated() -> int:
    runtime = (
        json.loads(RUNTIME_EVIDENCE.read_text(encoding="utf-8"))
        if RUNTIME_EVIDENCE.is_file()
        else None
    )
    outputs = generate_outputs(runtime)
    mismatches = []
    for filename, expected in outputs.items():
        path = OUTPUT_DIR / filename
        if not path.is_file() or path.read_text(encoding="utf-8") != expected:
            mismatches.append(filename)
    if runtime and runtime.get("installed_source_digest") != source_digest():
        mismatches.append("approval_runtime_evidence.json:installed_source_digest")
    if mismatches:
        print(
            "[approval-authority-audit] BLOCKED generated evidence mismatch: "
            + ", ".join(mismatches),
            file=sys.stderr,
        )
        return 1
    summary = build_payload(runtime=runtime)["summary"]
    print(
        "[approval-authority-audit] verified "
        f"business={summary['business_models']} policies={summary['seed_policies']} "
        f"steps={summary['effective_approval_steps']} scopes={summary['approval_scopes']} "
        f"gaps={summary['gaps']}"
    )
    return 0


def _runtime_capture_program(
    *,
    source_policy_xmlids: list[str],
    source_step_xmlids: list[str],
    policy_target_models: list[str],
) -> str:
    source_policy_json = json.dumps(source_policy_xmlids, ensure_ascii=False)
    source_step_json = json.dumps(source_step_xmlids, ensure_ascii=False)
    target_models_json = json.dumps(policy_target_models, ensure_ascii=False)
    program = r"""
import json
from pathlib import Path

Data = env["ir.model.data"].sudo().with_context(active_test=False)
def xmlid_map(model):
    result = {}
    for row in Data.search([("model", "=", model)], order="module,name"):
        result[row.res_id] = f"{row.module}.{row.name}"
    return result

def group_xmlid(group):
    if not group:
        return ""
    mapping = group.get_external_id()
    return str(mapping.get(group.id) or "")

policy_xmlids = xmlid_map("sc.approval.policy")
step_xmlids = xmlid_map("sc.approval.step")
scope_xmlids = xmlid_map("sc.approval.scope")

policies = []
for policy in env["sc.approval.policy"].sudo().with_context(active_test=False).search([], order="sequence,id"):
    steps = []
    for step in policy.step_ids.sudo().with_context(active_test=False).sorted(lambda item: (item.sequence, item.id)):
        steps.append({
            "id": step.id,
            "xmlid": step_xmlids.get(step.id, ""),
            "name": str(step.name or ""),
            "sequence": int(step.sequence or 0),
            "active": bool(step.active),
            "scope_key": str(step.approval_scope_key or ""),
            "approve_group_xmlid": group_xmlid(step.approve_group_id),
            "amount_min": float(step.amount_min or 0) if step.amount_min else 0,
            "amount_max": float(step.amount_max or 0) if step.amount_max else 0,
        })
    policies.append({
        "id": policy.id,
        "xmlid": policy_xmlids.get(policy.id, ""),
        "code": str(policy.code or ""),
        "name": str(policy.name or ""),
        "target_model": str(policy.target_model or ""),
        "company_scoped": bool(policy.company_id),
        "active": bool(policy.active),
        "approval_required": bool(policy.approval_required),
        "mode": str(policy.mode or ""),
        "trigger": str(policy.trigger or ""),
        "runtime_state": str(policy.runtime_state or ""),
        "manager_scope_key": str(policy.manager_scope_key or ""),
        "manager_group_xmlid": group_xmlid(policy.manager_group_id),
        "template_marker": "[user_visible_approval_template_v1]" in str(policy.note or ""),
        "step_count": len(steps),
        "steps": steps,
    })

scopes = []
for scope in env["sc.approval.scope"].sudo().with_context(active_test=False).search([], order="sequence,id"):
    scopes.append({
        "id": scope.id,
        "xmlid": scope_xmlids.get(scope.id, ""),
        "scope_key": str(scope.scope_key or ""),
        "name": str(scope.name or ""),
        "group_xmlid": group_xmlid(scope.group_id),
        "user_count": len(scope.group_id.sudo().users.filtered(lambda user: user.active and not user.share)),
    })

tier_definitions = []
all_tier_definition_count = 0
policy_target_models = set(json.loads(__TARGET_MODELS_JSON__))
for definition in env["tier.definition"].sudo().with_context(active_test=False).search([], order="model,sequence,id"):
    all_tier_definition_count += 1
    if definition.model not in policy_target_models:
        continue
    tier_definitions.append({
        "id": definition.id,
        "name": str(definition.name or ""),
        "model": str(definition.model or ""),
        "company_scoped": bool(definition.company_id),
        "active": bool(definition.active),
        "sequence": int(definition.sequence or 0),
        "review_type": str(definition.review_type or ""),
        "reviewer_group_xmlid": group_xmlid(definition.reviewer_group_id),
        "definition_type": str(definition.definition_type or ""),
        "definition_domain": str(definition.definition_domain or ""),
        "approve_sequence": bool(definition.approve_sequence),
    })

approval_records = Data.search([
    ("module", "=", "smart_construction_core"),
    ("model", "in", ["sc.approval.policy", "sc.approval.step", "sc.approval.scope", "tier.definition", "tier.review"]),
])
approval_xmlids = sorted(f"{row.module}.{row.name}" for row in approval_records)
source_policy_xmlids = json.loads(__SOURCE_POLICY_JSON__)
source_step_xmlids = json.loads(__SOURCE_STEP_JSON__)
installed_xmlids = set(approval_xmlids)
missing_step_xmlids = sorted(set(source_step_xmlids) - installed_xmlids)
xmlidless_steps = sum(1 for policy in policies for step in policy["steps"] if not step["xmlid"])
summary = {
    "policy_count": len(policies),
    "policy_xmlid_count": sum(1 for row in policies if row["xmlid"]),
    "step_count": sum(row["step_count"] for row in policies),
    "xmlidless_approval_steps": xmlidless_steps,
    "missing_source_step_xmlids": missing_step_xmlids,
    "approval_scope_count": len(scopes),
    "approval_scope_xmlid_count": sum(1 for row in scopes if row["xmlid"]),
    "tier_definition_count": len(tier_definitions),
    "all_tier_definition_count": all_tier_definition_count,
    "active_tier_definition_count": sum(1 for row in tier_definitions if row["active"]),
    "tier_review_count": env["tier.review"].sudo().search_count([]),
    "source_policy_xmlid_count": len(source_policy_xmlids),
    "source_step_xmlid_count": len(source_step_xmlids),
}
payload = {
    "schema": "sce.init_data_04c.approval_runtime_evidence.v1",
    "database_role": "disposable_standard",
    "database": env.cr.dbname,
    "approval_xmlids": approval_xmlids,
    "missing_source_step_xmlids": missing_step_xmlids,
    "policies": policies,
    "approval_scopes": scopes,
    "tier_definitions": tier_definitions,
    "summary": summary,
}
Path("/mnt/approval-audit/readback.json").write_text(
    json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
    encoding="utf-8",
)
print(json.dumps({
    "database": env.cr.dbname,
    "policies": len(policies),
    "steps": summary["step_count"],
    "xmlidless_steps": xmlidless_steps,
    "tier_definitions": len(tier_definitions),
}, ensure_ascii=False))
"""
    return (
        program.replace("__TARGET_MODELS_JSON__", repr(target_models_json))
        .replace("__SOURCE_POLICY_JSON__", repr(source_policy_json))
        .replace("__SOURCE_STEP_JSON__", repr(source_step_json))
    )


def capture_runtime() -> dict[str, Any]:
    """Install standard product modules in one disposable database and read approval facts."""
    try:
        from scripts.audit import init_data_fact_inventory as governed
    except ModuleNotFoundError:
        sys.path.insert(0, str(ROOT))
        from scripts.audit import init_data_fact_inventory as governed

    profile = governed._profile(governed.ENV_FILE)
    environment = governed._safe_env(profile)
    constants = parse_policy_constants()
    xml_records, _functions = parse_approval_xml()
    source_policy_xmlids = sorted(
        row.xmlid for row in xml_records if row.model == "sc.approval.policy" and row.xmlid
    )
    source_step_xmlids = sorted(
        row.xmlid for row in xml_records if row.model == "sc.approval.step" and row.xmlid
    )
    policy_target_models = sorted(
        str(model) for model, _label in constants["BUSINESS_MODEL_SELECTION"]
    )
    output = ROOT / ".runtime/init_data_04c/standard"
    output.mkdir(parents=True, exist_ok=True)
    modules = governed.read_module_sets(ROOT)["product_modules"]
    # Reuse the governed disposable-database namespace so the existing
    # fail-closed cleanup helper accepts this exact generated identity.
    database = f"sc_init_std_{secrets.token_hex(6)}"
    governed._ensure_database_services(profile, environment, output)
    capture_dir = output / "capture-output"
    capture_dir.mkdir(parents=True, exist_ok=True)
    capture_dir.chmod(0o777)
    addons = (
        "/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,"
        "/mnt/demo-addons,/mnt/addons_external/oca_server_ux"
    )
    shell = f"""set -euo pipefail
python3 -c 'import jsonschema' 2>/dev/null || python3 -m pip install -q -r /mnt/config/requirements-test.txt
exec python3 /usr/bin/odoo shell \\
  --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" \\
  -d {database} --db-filter='^{database}$' \\
  --addons-path={addons} --no-http --workers=0 --max-cron-threads=0
"""
    command = governed._compose(profile) + [
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--user",
        "root",
        "-v",
        f"{capture_dir}:/mnt/approval-audit",
        "-v",
        f"{ROOT / 'config'}:/mnt/config:ro",
        "-e",
        f"DB_NAME={database}",
        "--entrypoint",
        "bash",
        "odoo",
        "-ec",
        shell,
    ]
    readback: dict[str, Any] | None = None
    cleanup = "delete_pending"
    try:
        governed._install(
            profile,
            environment,
            mode="standard",
            database=database,
            modules=modules,
            output=output,
        )
        returncode = governed._run(
            command,
            environment,
            output / "capture.log",
            timeout=1800,
            stdin_text=_runtime_capture_program(
                source_policy_xmlids=source_policy_xmlids,
                source_step_xmlids=source_step_xmlids,
                policy_target_models=policy_target_models,
            ),
        )
        if returncode:
            raise AuditError("runtime approval capture failed")
        path = capture_dir / "readback.json"
        if not path.is_file():
            raise AuditError("runtime approval capture produced no readback.json")
        readback = json.loads(path.read_text(encoding="utf-8"))
    finally:
        if cleanup == "delete_pending":
            cleanup = governed._drop_database(
                profile, environment, database, output
            )
        if cleanup == "removed":
            try:
                database_still_exists = governed._database_exists(
                    profile, environment, database
                )
            except RuntimeError:
                database_still_exists = True
            if database_still_exists:
                cleanup = "failed_readback"
        if cleanup != "removed":
            print(
                f"[approval-authority-audit] disposable database cleanup={cleanup}",
                file=sys.stderr,
            )
    if readback is None:
        raise AuditError("runtime approval capture incomplete")
    readback["installed_source_digest"] = source_digest()
    readback["cleanup"] = cleanup
    readback["modules"] = modules
    readback["capture_log"] = _relative(output / "capture.log")
    for filename, key in (
        ("install.log", "install_log_sha256"),
        ("capture.log", "capture_log_sha256"),
        ("drop-database.log", "cleanup_log_sha256"),
    ):
        path = output / filename
        if path.is_file():
            readback[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    readback["verification_status"] = (
        "VERIFIED" if cleanup == "removed" else "NOT_VERIFIED"
    )
    return readback


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("generate", "verify", "capture-runtime", "static"),
    )
    args = parser.parse_args(argv)
    try:
        if args.command in {"generate", "static"}:
            write_generated()
            summary = build_payload()["summary"]
            print(
                "[approval-authority-audit] generated "
                f"business={summary['business_models']} policies={summary['seed_policies']} "
                f"steps={summary['effective_approval_steps']} gaps={summary['gaps']}"
            )
            return 0
        if args.command == "verify":
            return verify_generated()
        runtime = capture_runtime()
        write_generated(runtime)
        if runtime.get("cleanup") != "removed" or runtime.get("verification_status") != "VERIFIED":
            raise AuditError("disposable installation was not verified and removed")
        print(
            "[approval-authority-audit] runtime captured "
            f"policies={runtime['summary']['policy_count']} "
            f"steps={runtime['summary']['step_count']} "
            f"xmlidless={runtime['summary']['xmlidless_approval_steps']} "
            "cleanup=removed"
        )
        return 0
    except AuditError as exc:
        print(f"[approval-authority-audit] BLOCKED {exc}", file=sys.stderr)
        return 2
    except subprocess.TimeoutExpired:
        print("[approval-authority-audit] BLOCKED timeout", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(
            f"[approval-authority-audit] BLOCKED {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
