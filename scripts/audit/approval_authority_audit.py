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
RUNTIME_READBACK = ROOT / ".runtime/init_data_04c/approval_runtime_readback.json"
ROLE_MATRIX = ROOT / "docs/audit/init_data_04b/role_authority_matrix.json"
POLICY_MODEL = ROOT / "addons/smart_construction_core/models/support/approval_policy.py"
REVIEWER_GUARD_MODEL = (
    ROOT
    / "addons/smart_construction_core/models/support/approval_reviewer_guard.py"
)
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
TERMINAL_STATE_METHODS = {
    "action_done",
    "action_close",
    "action_complete",
    "action_finish",
    "action_mark_done",
    "action_post",
}
PROFESSIONAL_CONTROL_MODELS = {
    "project.cost.plan": "专业校验与版本发布（未接入统一审批）",
    "project.cost.period": "成本期间控制（未接入统一审批）",
    "project.budget": "预算版本控制（未接入统一审批）",
    "account.move": "会计过账（原生专业执行，非业务审批）",
}
PROFESSIONAL_CONTROL_LABELS = {
    "project.cost.plan": "项目目标成本计划",
    "project.cost.period": "项目成本期间",
    "project.budget": "项目预算头",
    "account.move": "会计凭证",
}
PURCHASE_APPROVAL_SCOPE_KEY = "purchase_manager"
PURCHASE_APPROVAL_ROLE_CODE = "purchase_manager"
PURCHASE_APPROVAL_GROUP_XMLID = (
    "smart_construction_core.group_sc_cap_purchase_manager"
)
GENERIC_OP_METHODS = {
    "create",
    "write",
    "unlink",
    "read",
    "search",
    "init",
    "_compute",
}
STATE_TRANSITION_HELPER_PREFIXES = (
    "_complete_",
    "_execute_",
    "_write_",
    "_mark_",
    "_finish_",
    "_close_",
    "_finalize_",
    "action_set_",
)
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
STATUS_VALUES = ("VERIFIED", "STATIC_ONLY", "NOT_VERIFIED", "GAP", "CLOSED")


class AuditError(RuntimeError):
    """The audit input cannot be reconciled safely."""


@dataclass
class PythonMethod:
    name: str
    path: str
    line: int
    parameters: list[str] = field(default_factory=list)
    calls: set[str] = field(default_factory=set)
    written_states: set[str] = field(default_factory=set)
    state_writes: dict[str, set[str]] = field(default_factory=dict)
    state_write_events: list[tuple[int, str, str]] = field(default_factory=list)
    field_writes: dict[str, set[Any]] = field(default_factory=dict)
    state_parameter_fields: dict[str, set[str]] = field(default_factory=dict)
    literal_calls: list[tuple[str, tuple[Any, ...], dict[str, Any], int]] = field(
        default_factory=list
    )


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
    state_field: str = "state"
    tier_state_to: set[str] = field(default_factory=set)
    tier_state_from: set[str] = field(default_factory=set)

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
        for path in sorted(root.rglob("*")):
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
            for path in sorted(module_dir.rglob("*.csv")):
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
            for path in sorted(module_dir.rglob("*.py")):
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
    ):
        if not constants.get(key):
            raise AuditError(f"required approval policy constant missing: {key}")
    constants.setdefault("USER_VISIBLE_APPROVAL_TEMPLATES", {})
    constants.setdefault("USER_VISIBLE_TEMPLATE_MARKER", "")
    constants["USER_VISIBLE_TEMPLATE_CONSTANTS_PRESENT"] = bool(
        constants.get("USER_VISIBLE_APPROVAL_TEMPLATES")
        or constants.get("USER_VISIBLE_TEMPLATE_MARKER")
    )
    constants["APPLY_USER_VISIBLE_APPROVAL_TEMPLATES_PRESENT"] = any(
        isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == "apply_user_visible_approval_templates"
        for node in ast.walk(policy_class)
    )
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


def _is_state_field(name: str) -> bool:
    return name == "state" or name.endswith("_state")


def _state_write_map(node: ast.AST) -> dict[str, set[str]]:
    writes: dict[str, set[str]] = {}
    for child in ast.walk(node):
        if isinstance(child, ast.Dict):
            for key, value in zip(child.keys, child.values):
                if not (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and _is_state_field(key.value)
                ):
                    continue
                literal = _literal(value)
                if isinstance(literal, str) and re.fullmatch(r"[a-z][a-z0-9_]*", literal):
                    writes.setdefault(key.value, set()).add(literal)
        elif isinstance(child, ast.Assign):
            literal = _literal(child.value)
            if not (
                isinstance(literal, str)
                and re.fullmatch(r"[a-z][a-z0-9_]*", literal)
            ):
                continue
            for target in child.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.attr, str)
                    and _is_state_field(target.attr)
                ):
                    writes.setdefault(target.attr, set()).add(literal)
    return writes


def _state_write_events(node: ast.AST) -> list[tuple[int, str, str]]:
    events: list[tuple[int, str, str]] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Dict):
            for key, value in zip(child.keys, child.values):
                if not (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and _is_state_field(key.value)
                ):
                    continue
                literal = _literal(value)
                if isinstance(literal, str) and re.fullmatch(r"[a-z][a-z0-9_]*", literal):
                    events.append((getattr(child, "lineno", 0), key.value, literal))
        elif isinstance(child, ast.Assign):
            literal = _literal(child.value)
            if not (
                isinstance(literal, str)
                and re.fullmatch(r"[a-z][a-z0-9_]*", literal)
            ):
                continue
            for target in child.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.attr, str)
                    and _is_state_field(target.attr)
                ):
                    events.append((getattr(child, "lineno", 0), target.attr, literal))
    return sorted(events)


def _scalar_write_map(node: ast.AST) -> dict[str, set[Any]]:
    writes: dict[str, set[Any]] = {}
    for child in ast.walk(node):
        if isinstance(child, ast.Dict):
            for key, value in zip(child.keys, child.values):
                if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                    continue
                literal = _literal(value)
                if isinstance(literal, (str, bool, int, float)) and literal is not None:
                    writes.setdefault(key.value, set()).add(literal)
        elif isinstance(child, ast.Assign):
            literal = _literal(child.value)
            if not (
                isinstance(literal, (str, bool, int, float))
                and literal is not None
            ):
                continue
            for target in child.targets:
                if isinstance(target, ast.Attribute) and isinstance(target.attr, str):
                    writes.setdefault(target.attr, set()).add(literal)
    return writes


def _state_parameter_fields(
    node: ast.AST,
    parameters: list[str],
) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    parameter_set = set(parameters)
    for child in ast.walk(node):
        if isinstance(child, ast.Dict):
            for key, value in zip(child.keys, child.values):
                if not (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and _is_state_field(key.value)
                    and isinstance(value, ast.Name)
                    and value.id in parameter_set
                ):
                    continue
                result.setdefault(value.id, set()).add(key.value)
        elif isinstance(child, ast.Assign):
            if not (
                isinstance(child.value, ast.Name)
                and child.value.id in parameter_set
            ):
                continue
            for target in child.targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.attr, str)
                    and _is_state_field(target.attr)
                ):
                    result.setdefault(child.value.id, set()).add(target.attr)
    return result


def _literal_calls(node: ast.AST) -> list[tuple[str, tuple[Any, ...], dict[str, Any], int]]:
    calls: list[tuple[str, tuple[Any, ...], dict[str, Any], int]] = []
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if isinstance(func, ast.Attribute):
            name = func.attr
        elif isinstance(func, ast.Name):
            name = func.id
        else:
            continue
        args = tuple(_literal(argument) for argument in child.args)
        kwargs = {
            keyword.arg: _literal(keyword.value)
            for keyword in child.keywords
            if keyword.arg
        }
        calls.append((name, args, kwargs, child.lineno))
    return calls


@functools.lru_cache(maxsize=1)
def parse_model_facts() -> dict[str, ModelFact]:
    models: dict[str, ModelFact] = {}
    primary_descriptions: dict[str, str] = {}
    inherited_descriptions: dict[str, str] = {}
    for root_name in ("addons", "demo_addons"):
        root = ROOT / root_name
        if not root.is_dir():
            continue
        for module_dir in sorted(
            path for path in root.iterdir() if path.is_dir() and (path / "__manifest__.py").is_file()
        ):
            module = module_dir.name
            for path in sorted(module_dir.rglob("*.py")):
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
                            parameters = [
                                argument.arg
                                for argument in (
                                    list(node.args.posonlyargs)
                                    + list(node.args.args)
                                    + list(node.args.kwonlyargs)
                                )
                            ]
                            state_writes = _state_write_map(node)
                            methods.append(
                                PythonMethod(
                                    name=node.name,
                                    path=_relative(path),
                                    line=node.lineno,
                                    parameters=parameters,
                                    calls=_calls_in(node),
                                    written_states=set().union(*state_writes.values())
                                    if state_writes
                                    else set(),
                                    state_writes=state_writes,
                                    state_write_events=_state_write_events(node),
                                    field_writes=_scalar_write_map(node),
                                    state_parameter_fields=_state_parameter_fields(
                                        node, parameters
                                    ),
                                    literal_calls=_literal_calls(node),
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
                                        "_state_from",
                                        "_state_field",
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
                    raw_description = class_values.get("_description")
                    description = (
                        raw_description.strip()
                        if isinstance(raw_description, str)
                        else ""
                    )
                    is_primary_definition = (
                        isinstance(class_values.get("_name"), str)
                        and name not in inherit
                    )
                    description_owner = (
                        primary_descriptions
                        if is_primary_definition
                        else inherited_descriptions
                    )
                    if description:
                        description_owner.setdefault(name, description)
                    fact = models.setdefault(
                        name,
                        ModelFact(
                            name=name,
                            module=module,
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
                    if isinstance(class_values.get("_state_field"), str):
                        fact.state_field = str(class_values["_state_field"])
                    fact.tier_state_to.update(
                        value
                        for value in _as_list(class_values.get("_state_to"))
                        if isinstance(value, str)
                    )
                    fact.tier_state_from.update(
                        value
                        for value in _as_list(class_values.get("_state_from"))
                        if isinstance(value, str)
                    )
                    for method in methods:
                        fact.add_method(method)
    for name, fact in models.items():
        fact.description = (
            primary_descriptions.get(name)
            or inherited_descriptions.get(name)
            or ""
        )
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
    templates: dict[str, dict[str, Any]] = constants.get(
        "USER_VISIBLE_APPROVAL_TEMPLATES", {}
    )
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
        "project.cost.plan": "成本管理",
        "project.cost.period": "成本管理",
        "project.budget": "成本管理",
        "account.move": "会计账务",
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


@functools.lru_cache(maxsize=None)
def _python_ast(path_text: str) -> ast.Module:
    return ast.parse(Path(path_text).read_text(encoding="utf-8"))


def _method_node(method: PythonMethod) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    path = (ROOT / method.path).resolve()
    for node in ast.walk(_python_ast(str(path))):
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name == method.name
            and node.lineno == method.line
        ):
            return node
    return None


def _primary_state_values(
    fact: ModelFact,
    writes: dict[str, set[str]],
) -> set[str]:
    if fact.state_field in writes:
        return set(writes[fact.state_field])
    if "state" in writes:
        return set(writes["state"])
    return set()


def _call_name(node: ast.AST) -> str:
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Attribute):
            return node.func.attr
        if isinstance(node.func, ast.Name):
            return node.func.id
    return ""


def _bound_argument(
    target: PythonMethod,
    parameter: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> Any:
    if parameter in kwargs:
        return kwargs[parameter]
    if parameter not in target.parameters:
        return None
    position = target.parameters.index(parameter)
    if target.parameters and target.parameters[0] in {"self", "cls"}:
        position -= 1
    if 0 <= position < len(args):
        return args[position]
    return None


def _follow_state_call(name: str) -> bool:
    return name.startswith(STATE_TRANSITION_HELPER_PREFIXES)


def _method_state_outputs(
    fact: ModelFact,
    method: PythonMethod,
    visiting: frozenset[tuple[str, str, int]] | None = None,
) -> set[str]:
    identity = (method.path, method.name, method.line)
    visiting = visiting or frozenset()
    if identity in visiting:
        return set()
    next_visiting = visiting | {identity}
    outputs = _primary_state_values(fact, method.state_writes)
    for call_name, args, kwargs, _line in method.literal_calls:
        if call_name in GENERIC_OP_METHODS or not _follow_state_call(call_name):
            continue
        for target in fact.methods.get(call_name, []):
            for parameter, fields in target.state_parameter_fields.items():
                if fact.state_field not in fields and "state" not in fields:
                    continue
                value = _bound_argument(target, parameter, args, kwargs)
                if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]*", value):
                    outputs.add(value)
            outputs |= _method_state_outputs(fact, target, next_visiting)
    return outputs


def _method_qualified_state_outputs(
    fact: ModelFact,
    method: PythonMethod,
    visiting: frozenset[tuple[str, str, int]] | None = None,
) -> dict[str, set[str]]:
    identity = (method.path, method.name, method.line)
    visiting = visiting or frozenset()
    if identity in visiting:
        return {}
    next_visiting = visiting | {identity}
    outputs = {
        field_name: set(values)
        for field_name, values in method.state_writes.items()
    }
    for call_name, args, kwargs, _line in method.literal_calls:
        if call_name in GENERIC_OP_METHODS or not _follow_state_call(call_name):
            continue
        for target in fact.methods.get(call_name, []):
            for parameter, fields in target.state_parameter_fields.items():
                value = _bound_argument(target, parameter, args, kwargs)
                if not isinstance(value, str):
                    continue
                for field_name in fields:
                    outputs.setdefault(field_name, set()).add(value)
            for field_name, values in _method_qualified_state_outputs(
                fact, target, next_visiting
            ).items():
                outputs.setdefault(field_name, set()).update(values)
    return outputs


def _state_outputs_for_call(
    fact: ModelFact,
    name: str,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
) -> set[str]:
    outputs: set[str] = set()
    for target in fact.methods.get(name, []):
        for parameter, fields in target.state_parameter_fields.items():
            if fact.state_field not in fields and "state" not in fields:
                continue
            value = _bound_argument(target, parameter, args, kwargs)
            if isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]*", value):
                outputs.add(value)
        outputs |= _method_state_outputs(fact, target)
    return outputs


def _state_outputs_for_names(fact: ModelFact, names: set[str]) -> set[str]:
    outputs: set[str] = set()
    for name in names:
        for method in fact.methods.get(name, []):
            outputs |= _method_state_outputs(fact, method)
    return outputs


def _qualified_state_outputs_for_names(
    fact: ModelFact,
    names: set[str],
) -> dict[str, set[str]]:
    outputs: dict[str, set[str]] = {}
    for name in names:
        for method in fact.methods.get(name, []):
            for field_name, values in _method_qualified_state_outputs(
                fact, method
            ).items():
                outputs.setdefault(field_name, set()).update(values)
    return outputs


def _execution_entry_methods(
    fact: ModelFact,
    *,
    submit_method_names: set[str],
    callback_names: set[str],
) -> list[PythonMethod]:
    direct_guards = {"_assert_submission_approved", "ensure_handling_ready"}
    local_guards = {
        method.name
        for method_list in fact.methods.values()
        for method in method_list
        if method.name.startswith(
            ("_assert_", "_check_", "_require_", "_ensure_")
        )
        and method.calls & direct_guards
    }
    guard_names = direct_guards | local_guards
    methods: list[PythonMethod] = []
    for method_list in fact.methods.values():
        for method in method_list:
            if (
                method.name in GENERIC_OP_METHODS
                or method.name in submit_method_names
                or method.name in callback_names
                or method.name.startswith(("_assert_", "_check_", "_require_"))
                or method.name.startswith("sc_demo_")
                or (
                    method.name.startswith("_")
                    and method.name != "_execute_confirmed"
                )
                or method.name
                in {
                    "action_approve",
                    "action_reject",
                    "action_approval_decision",
                    "action_approval_reject",
                }
            ):
                continue
            if (
                method.calls & guard_names
                or method.name in TERMINAL_STATE_METHODS
                or method.name == "_execute_confirmed"
            ):
                methods.append(method)
    return _unique_methods(methods)


def _start_closure_names(fact: ModelFact) -> set[str]:
    return _reverse_call_closure_names(
        fact, {"_start_submission_review", "request_validation"}
    )


def _reverse_call_closure_names(
    fact: ModelFact,
    roots: set[str],
) -> set[str]:
    names = set(roots)
    changed = True
    while changed:
        changed = False
        for method_list in fact.methods.values():
            for method in method_list:
                if method.name not in names and method.calls & names:
                    names.add(method.name)
                    changed = True
    return names


def _submission_entry_methods(
    fact: ModelFact,
    start_names: set[str],
) -> list[PythonMethod]:
    del start_names
    excluded = {
        "validate_tier",
        "reject_tier",
        "action_on_tier_approved",
        "action_on_tier_rejected",
    }
    all_methods = _unique_methods(
        method
        for method_list in fact.methods.values()
        for method in method_list
    )
    direct = [
        method
        for method in all_methods
        if "_start_submission_review" in method.calls
        and method.name not in excluded
    ]
    request_overrides = [
        method
        for method in all_methods
        if method.name == "request_validation"
    ]
    public_direct = [
        method for method in direct if not method.name.startswith("_")
    ]
    selected = public_direct + request_overrides
    if not selected:
        private_direct_names = {
            method.name
            for method in direct
            if method.name.startswith("_")
        }
        selected = [
            method
            for method in all_methods
            if not method.name.startswith("_")
            and method.name not in excluded
            and method.calls & private_direct_names
        ]
    return _unique_methods(selected)


def _first_start_call_line(
    method: PythonMethod,
    start_names: set[str],
) -> int | None:
    lines = [
        line
        for call_name, _args, _kwargs, line in method.literal_calls
        if call_name in start_names
    ]
    return min(lines) if lines else None


def _precondition_states(
    fact: ModelFact,
    method: PythonMethod,
    *,
    include_equality: bool = False,
) -> set[str]:
    function = _method_node(method)
    if function is None:
        return set()
    values: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Call):
            name = _call_name(node)
            if "require_state" in name or "assert_state" in name:
                for argument in node.args[:1]:
                    literal = _literal(argument)
                    if isinstance(literal, str):
                        values.add(literal)
                    elif isinstance(literal, (list, tuple, set)):
                        values.update(
                            item for item in literal if isinstance(item, str)
                        )
        elif isinstance(node, ast.Compare):
            left = node.left
            state_match = (
                isinstance(left, ast.Attribute)
                and left.attr == fact.state_field
            ) or (
                isinstance(left, ast.Name)
                and left.id == fact.state_field
            )
            if not state_match or len(node.ops) != 1 or len(node.comparators) != 1:
                continue
            operation = node.ops[0]
            comparator = _literal(node.comparators[0])
            if isinstance(operation, ast.NotEq) and isinstance(comparator, str):
                values.add(comparator)
            elif isinstance(operation, ast.NotIn) and isinstance(
                comparator, (list, tuple, set)
            ):
                values.update(
                    item for item in comparator if isinstance(item, str)
                )
            elif include_equality and isinstance(operation, ast.Eq) and isinstance(
                comparator, str
            ):
                values.add(comparator)
            elif (
                include_equality
                and isinstance(operation, ast.In)
                and isinstance(comparator, (list, tuple, set))
            ):
                values.update(
                    item for item in comparator if isinstance(item, str)
                )
    return values


def _submission_states(
    fact: ModelFact,
    methods: list[PythonMethod],
    start_names: set[str],
) -> set[str]:
    values: set[str] = set()
    for method in methods:
        boundary = _first_start_call_line(method, start_names)
        pre_call: set[str] = set()
        for line, field_name, state_value in method.state_write_events:
            if field_name not in {fact.state_field, "state"}:
                continue
            if boundary is None or line < boundary:
                pre_call.add(state_value)
        for call_name, args, kwargs, line in method.literal_calls:
            if (
                call_name not in fact.methods
                or call_name in start_names
                or not _follow_state_call(call_name)
                or call_name
                in {
                    "action_on_tier_approved",
                    "action_on_tier_rejected",
                    "_validate_tier",
                }
            ):
                continue
            if boundary is not None and line >= boundary:
                continue
            pre_call |= _state_outputs_for_call(fact, call_name, args, kwargs)
        if pre_call:
            values |= pre_call
        else:
            values |= _precondition_states(fact, method)
    return values


def _state_outputs_from_ast_nodes(
    fact: ModelFact,
    nodes: list[ast.stmt],
) -> set[str]:
    if not nodes:
        return set()
    module = ast.Module(body=list(nodes), type_ignores=[])
    outputs = _primary_state_values(fact, _state_write_map(module))
    for call_name, args, kwargs, _line in _literal_calls(module):
        if (
            call_name in fact.methods
            and call_name not in GENERIC_OP_METHODS
            and _follow_state_call(call_name)
        ):
            outputs |= _state_outputs_for_call(fact, call_name, args, kwargs)
    return outputs


def _start_test_polarity(
    test: ast.AST,
    start_names: set[str],
    start_variables: set[str],
) -> int | None:
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
        inner = _start_test_polarity(test.operand, start_names, start_variables)
        return -inner if inner is not None else None
    if isinstance(test, ast.Call):
        name = _call_name(test)
        return 1 if name in start_names else None
    if isinstance(test, ast.Name):
        return 1 if test.id in start_variables else None
    return None


def _no_policy_states_for_method(
    fact: ModelFact,
    method: PythonMethod,
    start_names: set[str],
) -> tuple[set[str], bool]:
    function = _method_node(method)
    if function is None:
        return set(), False
    start_variables: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and _calls_in(node.value) & start_names:
            start_variables.update(
                target.id
                for target in node.targets
                if isinstance(target, ast.Name)
            )
        elif (
            isinstance(node, ast.NamedExpr)
            and isinstance(node.target, ast.Name)
            and _calls_in(node.value) & start_names
        ):
            start_variables.add(node.target.id)

    outputs: set[str] = set()
    matched = False

    def visit_block(
        statements: list[ast.stmt],
        continuation: list[ast.stmt],
    ) -> None:
        nonlocal matched
        for index, statement in enumerate(statements):
            later = list(statements[index + 1 :]) + continuation
            if isinstance(statement, ast.If):
                polarity = _start_test_polarity(
                    statement.test, start_names, start_variables
                )
                if polarity is not None:
                    matched = True
                    if polarity > 0:
                        branch = statement.orelse if statement.orelse else later
                    else:
                        branch = statement.body
                    outputs.update(_state_outputs_from_ast_nodes(fact, branch))
                visit_block(statement.body, later)
                visit_block(statement.orelse, later)
            elif isinstance(statement, (ast.For, ast.AsyncFor, ast.While)):
                visit_block(statement.body, later)
                visit_block(statement.orelse, later)
            elif isinstance(statement, ast.Try):
                visit_block(statement.body, later)
                for handler in statement.handlers:
                    visit_block(handler.body, later)
                visit_block(statement.orelse, later)
                visit_block(statement.finalbody, later)
            elif hasattr(ast, "TryStar") and isinstance(statement, ast.TryStar):
                visit_block(statement.body, later)
                for handler in statement.handlers:
                    visit_block(handler.body, later)
                visit_block(statement.orelse, later)
                visit_block(statement.finalbody, later)
            elif isinstance(statement, (ast.With, ast.AsyncWith)):
                visit_block(statement.body, later)

    visit_block(function.body, [])
    return outputs, matched


def _review_state_contract() -> str:
    def selection_values(path: Path, field_name: str) -> list[str]:
        for node in ast.walk(_python_ast(str(path.resolve()))):
            if not isinstance(node, ast.Assign):
                continue
            if not any(
                isinstance(target, ast.Name) and target.id == field_name
                for target in node.targets
            ):
                continue
            call = node.value
            if not (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == "Selection"
            ):
                continue
            selection_node = (
                call.args[0]
                if call.args
                else next(
                    (
                        keyword.value
                        for keyword in call.keywords
                        if keyword.arg == "selection"
                    ),
                    None,
                )
            )
            selection = _literal(selection_node, [])
            return [
                item[0]
                for item in selection
                if isinstance(item, (list, tuple))
                and item
                and isinstance(item[0], str)
            ]
        return []

    validation = selection_values(OCA_TIER_VALIDATION, "validation_status")
    review = selection_values(OCA_TIER_REVIEW, "status")
    return (
        f"validation_status=[{','.join(validation)}];"
        f"tier.review.status=[{','.join(review)}]"
    )


def _lifecycle_for_model(
    fact: ModelFact,
    *,
    unified: bool,
    model: str,
    policies: list[dict[str, Any]],
) -> dict[str, Any]:
    if model in PROFESSIONAL_CONTROL_MODELS:
        control_methods = [
            method
            for method_list in fact.methods.values()
            for method in method_list
            if method.name.startswith(("action_", "button_"))
            and any(
                token in method.name
                for token in (
                    "validate",
                    "publish",
                    "adjust",
                    "archive",
                    "lock",
                    "unlock",
                    "post",
                    "draft",
                    "active",
                    "copy",
                )
            )
        ]
        outputs: set[str] = set()
        control_outputs: set[str] = set()
        field_notes: list[str] = []
        for method in control_methods:
            outputs |= _method_state_outputs(fact, method)
            for field_name in ("locked", "is_active"):
                values = method.field_writes.get(field_name)
                if values:
                    control_outputs.update(
                        f"{field_name}={str(value).lower()}"
                        for value in sorted(values, key=str)
                    )
        if model == "account.move":
            outputs.add("posted (native account.move.action_post delegation)")
            field_notes.append(
                "self-developed override calls super().action_post(); accounting state transition remains native Odoo authority"
            )
        execution_state = sorted(outputs | control_outputs)
        return {
            "submit_methods": [],
            "execution_methods": control_methods,
            "submit_state": "N/A: not an approval submission",
            "review_state": "N/A: not connected to tier.validation",
            "approved_state": "N/A: not an approval workflow",
            "rejected_state": "N/A: not an approval workflow",
            "execution_state": ",".join(execution_state) or "NOT_VERIFIED",
            "terminal_state": (
                "posted"
                if model == "account.move"
                else "NOT_DEFINED"
            ),
            "no_policy_state": "N/A: no approval policy lookup",
            "lifecycle_verification_status": (
                "STATIC_ONLY" if execution_state or model == "account.move"
                else "NOT_VERIFIED"
            ),
            "lifecycle_notes": ";".join(field_notes),
        }

    if not unified:
        all_methods = [
            method
            for method_list in fact.methods.values()
            for method in method_list
        ]
        submit_methods = [
            method for method in all_methods if method.name == "action_submit"
        ]
        decision_methods = [
            method
            for method in all_methods
            if method.name in {
                "action_confirm",
                "action_effective",
                "action_approve",
                "action_accept",
            }
        ]
        reject_methods = [
            method
            for method in all_methods
            if method.name in {"action_reject", "action_approval_reject"}
        ]
        submit_state = _state_outputs_for_names(
            fact, {method.name for method in submit_methods}
        )
        decision_state = _state_outputs_for_names(
            fact, {method.name for method in decision_methods}
        )
        rejected_state = _state_outputs_for_names(
            fact, {method.name for method in reject_methods}
        )
        terminal_state = _state_outputs_for_names(
            fact,
            {
                method.name
                for method in all_methods
                if method.name in TERMINAL_STATE_METHODS
            },
        )
        execution_methods = [
            method
            for method in all_methods
            if method.name in TERMINAL_STATE_METHODS
            or method.name in {
                "action_confirm",
                "action_effective",
                "action_accept",
                "action_approve",
            }
        ]
        states_complete = bool(decision_state or rejected_state or terminal_state)
        return {
            "submit_methods": submit_methods,
            "execution_methods": execution_methods,
            "submit_state": ",".join(sorted(submit_state)) or "NOT_DEFINED",
            "review_state": "N/A: direct business state methods",
            "approved_state": ",".join(sorted(decision_state)) or "NOT_DEFINED",
            "rejected_state": ",".join(sorted(rejected_state)) or "NOT_DEFINED",
            "execution_state": ",".join(
                sorted(decision_state | terminal_state)
            ) or "NOT_DEFINED",
            "terminal_state": ",".join(sorted(terminal_state)) or "NOT_DEFINED",
            "no_policy_state": "N/A: no approval policy lookup",
            "lifecycle_verification_status": (
                "STATIC_ONLY" if states_complete else "NOT_VERIFIED"
            ),
            "lifecycle_notes": "",
        }

    start_names = _start_closure_names(fact)
    submit_methods = _submission_entry_methods(fact, start_names)
    callback_names = {"action_on_tier_approved", "action_on_tier_rejected"}
    if "_validate_tier" in fact.methods:
        callback_names.add("_validate_tier")
    approved_states = _state_outputs_for_names(
        fact, {"action_on_tier_approved"} if "action_on_tier_approved" in fact.methods else {"_validate_tier"} if "_validate_tier" in fact.methods else set()
    )
    if not approved_states:
        approved_states |= fact.tier_state_to
    if not approved_states and callback_names.intersection(fact.methods):
        approved_label = "state_unchanged_by_review"
    else:
        approved_label = ",".join(sorted(approved_states)) or "NOT_VERIFIED"

    rejected_states = _state_outputs_for_names(
        fact, {"action_on_tier_rejected"}
    )
    if not rejected_states:
        rejected_methods = fact.methods.get(
            "action_on_tier_rejected"
        ) or fact.methods.get("reject_tier") or []
        for rejected_method in rejected_methods:
            rejected_states |= _precondition_states(
                fact,
                rejected_method,
                include_equality=True,
            )
    if rejected_states:
        rejected_label = ",".join(sorted(rejected_states))
    elif (
        "action_on_tier_rejected" in fact.methods or "reject_tier" in fact.methods
    ):
        rejected_label = "state_unchanged_by_review"
    else:
        rejected_label = ",".join(sorted(rejected_states)) or "NOT_VERIFIED"

    submit_state = _submission_states(fact, submit_methods, start_names)
    lifecycle_notes: list[str] = []
    if not submit_state and fact.tier_state_from:
        submit_state |= fact.tier_state_from
        lifecycle_notes.append(
            "submit_state derived from tier.validation _state_from"
        )
    no_policy_states: set[str] = set()
    no_policy_matched = False
    for method_list in fact.methods.values():
        for method in method_list:
            if method.name not in start_names:
                continue
            states, matched = _no_policy_states_for_method(
                fact, method, start_names
            )
            no_policy_states |= states
            no_policy_matched = no_policy_matched or matched
    if no_policy_matched and not no_policy_states and fact.tier_state_to:
        no_policy_states |= fact.tier_state_to
        lifecycle_notes.append(
            "no_policy_state derived from the false branch delegating to "
            "tier.validation _state_to"
        )

    terminal_methods = [
        method
        for method_list in fact.methods.values()
        for method in method_list
        if method.name in TERMINAL_STATE_METHODS
        and method.name not in {row.name for row in submit_methods}
        and method.name not in callback_names
    ]
    terminal_state = _state_outputs_for_names(
        fact, {method.name for method in terminal_methods}
    )
    execution_methods = _execution_entry_methods(
        fact,
        submit_method_names={row.name for row in submit_methods},
        callback_names=callback_names,
    )
    execution_field_states = _qualified_state_outputs_for_names(
        fact, {method.name for method in execution_methods}
    )
    execution_state: set[str] = set()
    for field_name, values in execution_field_states.items():
        for value in values:
            if field_name in {fact.state_field, "state"}:
                execution_state.add(value)
            else:
                execution_state.add(f"{field_name}={value}")
    if not terminal_state:
        terminal_state = {
            state
            for state in execution_state
            if state in {"done", "closed", "completed", "cancelled", "failed", "posted"}
        }
    lifecycle_unresolved = (
        not submit_state
        or approved_label in {"NOT_VERIFIED"}
        or rejected_label in {"NOT_VERIFIED"}
        or not no_policy_states
    )
    return {
        "submit_methods": submit_methods,
        "execution_methods": execution_methods,
        "submit_state": ",".join(sorted(submit_state)) or "NOT_VERIFIED",
        "review_state": _review_state_contract(),
        "approved_state": approved_label,
        "rejected_state": rejected_label,
        "execution_state": ",".join(sorted(execution_state)) or "NOT_DEFINED",
        "terminal_state": ",".join(sorted(terminal_state)) or "NOT_DEFINED",
        "no_policy_state": (
            ",".join(sorted(no_policy_states))
            if no_policy_states
            else "NOT_VERIFIED"
        ),
        "lifecycle_verification_status": (
            "NOT_VERIFIED" if lifecycle_unresolved else "STATIC_ONLY"
        ),
        "lifecycle_notes": (
            ";".join(lifecycle_notes)
            if no_policy_states
            else ";".join(
                lifecycle_notes
                + [
                    "approval entry exists but no explicit no-policy state transition was statically resolved"
                ]
            )
        ),
    }


def build_business_inventory(
    constants: dict[str, Any],
    models: dict[str, ModelFact],
    policies: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    selection = dict(constants["BUSINESS_MODEL_SELECTION"])
    policies_by_model: dict[str, list[dict[str, Any]]] = {}
    for policy in policies:
        policies_by_model.setdefault(policy["target_model"], []).append(policy)

    candidate_names = (
        set(selection)
        | set(policies_by_model)
        | set(PROFESSIONAL_CONTROL_MODELS)
    )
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

        direct_decision_methods = [
            method
            for method in all_methods
            if method.name in DIRECT_APPROVAL_METHODS
        ]
        callback_methods = [
            method
            for method in all_methods
            if method.name
            in {
                "action_on_tier_approved",
                "action_on_tier_rejected",
                "_validate_tier",
                "reject_tier",
            }
        ]
        lifecycle = _lifecycle_for_model(
            fact,
            unified=unified,
            model=model,
            policies=policy_rows,
        )
        start_methods = [_unique_methods(lifecycle["submit_methods"])]
        start_methods = list(start_methods[0]) if start_methods else []
        exec_methods = list(_unique_methods(lifecycle["execution_methods"]))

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

        if model in PROFESSIONAL_CONTROL_MODELS:
            semantics = PROFESSIONAL_CONTROL_MODELS[model]
        elif unified and policy_rows:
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
            no_policy_state = lifecycle["no_policy_state"]
            no_policy = (
                "is_approval_required=false; _start_submission_review returns false and "
                + (
                    f"the source no-policy branch advances to {no_policy_state}"
                    if no_policy_state != "NOT_VERIFIED"
                    else "the caller transition could not be statically resolved"
                )
            )
        elif model in PROFESSIONAL_CONTROL_MODELS:
            no_policy = "not applicable: professional execution path does not look up an approval policy"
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
        method_evidence = _evidence(
            start_methods
            + exec_methods
            + callback_methods
            + direct_decision_methods,
            10,
        )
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
                or (
                    policy_rows[0]["name"]
                    if policy_rows
                    else PROFESSIONAL_CONTROL_LABELS.get(model)
                    or fact.description
                    or model
                ),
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
                "submit_state": lifecycle["submit_state"],
                "review_state": lifecycle["review_state"],
                "approved_state": lifecycle["approved_state"],
                "rejected_state": lifecycle["rejected_state"],
                "execution_state": lifecycle["execution_state"],
                "terminal_state": lifecycle["terminal_state"],
                "no_policy_state": lifecycle["no_policy_state"],
                "lifecycle_verification_status": lifecycle[
                    "lifecycle_verification_status"
                ],
                "lifecycle_notes": lifecycle["lifecycle_notes"],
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
    dynamic_eligibility = _dynamic_reviewer_eligibility_runtime_verified(runtime)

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
                "CURRENT_PROJECT_OWNER_ONLY: the stored assignment is restricted to "
                "the current project.user_id when that owner is an active member of "
                "the qualification group in the record company"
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
                    "Tier Definition is company-scoped; reviewer assignment and every "
                    "later decision keep only active users allowed in the record company"
                ),
                "project_scope": project_scope,
                "candidate_assignment": (
                    "tier.review stores the original assigned reviewer snapshot at creation; "
                    "later membership changes do not add replacement reviewers"
                ),
                "revocation_effect": (
                    "before every approve/reject, original assigned reviewers are filtered "
                    "by current enabled state, role membership, company eligibility, project "
                    "owner and adjacent-step exclusion; no effective reviewer fails closed"
                ),
                "current_group_user_count": runtime_row.get("user_count", ""),
                "verification_status": (
                    "VERIFIED"
                    if scope == "project_manager" and dynamic_eligibility
                    else "STATIC_ONLY"
                ),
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


def build_configuration_surface(
    constants: dict[str, Any],
    runtime: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    handler = _relative(CONFIG_HANDLER)
    scope_view = "addons/smart_construction_core/views/support/approval_scope_views.xml"
    policy_model = _relative(POLICY_MODEL)
    model_count = len(constants["BUSINESS_MODEL_SELECTION"])
    scope_count = len(constants["APPROVAL_SCOPE_GROUP_XMLIDS"])
    reviewer_guard_verified = _reviewer_guard_runtime_verified(runtime)
    sync_verified = (
        _consecutive_same_group_runtime_verified(runtime)
        and _in_flight_definition_runtime_verified(runtime)
    )
    rows = [
        {
            "capability": "查看全部可配置审批业务",
            "status": "SUPPORTED",
            "behavior": (
                f"审批规则 selection 提供 {model_count} 个业务模型，"
                "规则页按业务模型读取当前公司或共享规则。"
            ),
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
            "behavior": (
                f"步骤仅允许 {scope_count} 个已声明 scope_key，"
                "并映射到对应 res.groups。"
            ),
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
            "status": "PARTIAL",
            "behavior": (
                f"原生审批岗位人员菜单只读展示 {scope_count} 个岗位的全局启用在岗"
                "内部用户数及授权用户；该数量不按当前公司或具体项目资格过滤，"
                "实际提交和办理仍以审批守卫的当前资格裁决为准。"
            ),
            "evidence": f"{scope_view}:1|addons/smart_construction_core/models/support/approval_scope.py:{_line_at(ROOT / 'addons/smart_construction_core/models/support/approval_scope.py', 'def _compute_user_ids')}",
            "verification_status": "STATIC_ONLY",
        },
        {
            "capability": "识别无有效人员的岗位",
            "status": "PARTIAL",
            "behavior": (
                "允许保存未配齐人员的审批草稿；规则启用后，提交和每次办理都会"
                "重新裁决原审批人的当前资格，无有效审批人时抛出明确配置异常，"
                "不生成无法办理的新实例，也不修改已有业务事实。"
            ),
            "evidence": (
                f"{handler}:{_line_at(CONFIG_HANDLER, 'if scope_key and scope_key not in self._valid_scope_keys(Policy)')}|"
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_current_review_configuration')}"
            ),
            "verification_status": (
                "VERIFIED" if reviewer_guard_verified else "STATIC_ONLY"
            ),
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
            "status": "SUPPORTED",
            "behavior": (
                "保存后会调用 sync_tier_definitions；无在途审批时按当前排序和语义"
                "正确合并或拆分定义，存在在途审批时创建新定义修订且保留旧定义语义，"
                "重复同步结果稳定。"
            ),
            "evidence": f"{policy_model}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}",
            "verification_status": (
                "VERIFIED" if sync_verified else "STATIC_ONLY"
            ),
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


def build_configuration_usability_audit(
    constants: dict[str, Any],
    runtime: dict[str, Any] | None,
    role_rows: list[dict[str, Any]],
    policies: list[dict[str, Any]],
    effective_steps: list[dict[str, Any]],
) -> dict[str, Any]:
    """Describe approval configuration usability without adding product rules."""
    runtime_summary = (runtime or {}).get("summary", {})
    runtime_scopes = (runtime or {}).get("approval_scopes", [])
    scope_count = len(constants["APPROVAL_SCOPE_GROUP_XMLIDS"])
    model_count = len(constants["BUSINESS_MODEL_SELECTION"])
    role_count = len({
        role_code
        for row in role_rows
        for role_code in str(row.get("standard_roles") or "").split(";")
        if role_code
    })
    empty_role_scopes = [
        row["scope_key"]
        for row in role_rows
        if row["empty_in_standard_roles"] == "true"
    ]
    configured_scopes = sum(
        1 for row in runtime_scopes if int(row.get("user_count") or 0) > 0
    )
    empty_install_scopes = sum(
        1 for row in runtime_scopes if int(row.get("user_count") or 0) == 0
    )
    total_scope_users = sum(
        int(row.get("user_count") or 0) for row in runtime_scopes
    )
    amount_condition_steps = sum(
        1
        for step in effective_steps
        if step.get("amount_min") or step.get("amount_max")
    )
    installed_policies = int(
        runtime_summary.get("policy_count", len(policies))
    )
    installed_steps = int(
        runtime_summary.get("step_count", len(effective_steps))
    )
    installed_reviews = int(
        runtime_summary.get("initial_approval_instance_count", 0)
    )
    standard_roles = (
        int(runtime_summary.get("installed_enterprise_role_count") or 0)
        if runtime
        else None
    )
    enabled_runtime_policies = sum(
        1
        for row in (runtime or {}).get("policies", [])
        if row.get("active") and row.get("approval_required")
    )
    if not runtime:
        enabled_runtime_policies = sum(
            1 for row in policies if row["effective_approval_required"]
        )
    project_manager_roles = next(
        (
            row["standard_roles"].replace(";", ", ")
            for row in role_rows
            if row["scope_key"] == "project_manager"
        ),
        "",
    )
    scope_model = _relative(
        ROOT / "addons/smart_construction_core/models/support/approval_scope.py"
    )
    config_handler = _relative(CONFIG_HANDLER)
    scope_view = "addons/smart_construction_core/views/support/approval_scope_views.xml"
    policy_view = "addons/smart_construction_core/views/support/approval_policy_views.xml"
    policy_model = _relative(POLICY_MODEL)
    reviewer_guard = _relative(REVIEWER_GUARD_MODEL)
    installed_scope_fact = (
        f"标准安装 {scope_count} 个岗位中已配置 {configured_scopes} 个、"
        f"空岗位 {empty_install_scopes} 个，全局启用在岗内部成员合计 {total_scope_users} 人"
        if runtime
        else f"已声明 {scope_count} 个岗位；安装态人数未采集"
    )
    project_owner_verified = _project_owner_approval_runtime_verified(runtime)
    self_approval_verified = _self_approval_runtime_verified(runtime)
    adjacent_verified = _consecutive_reviewer_dedupe_runtime_verified(runtime)
    inflight_verified = (
        _in_flight_definition_runtime_verified(runtime)
        and _dynamic_reviewer_eligibility_runtime_verified(runtime)
    )
    capability_rows = [
        {
            "capability_id": "C-01",
            "capability": "岗位人数",
            "support_status": "PARTIAL",
            "current_behavior": "岗位页只显示启用内部组成员总数，不按当前公司、具体项目、申请人回避或当前角色资格过滤。",
            "installed_fact": installed_scope_fact,
            "runtime_enforcement": "提交和每次办理时重新计算当前公司、启用、角色、项目与申请人资格。",
            "configuration_feedback": "配置 payload 与岗位页不返回当前公司有效人数、项目动态人数或申请人排除后人数。",
            "verification_status": "VERIFIED" if runtime else "STATIC_ONLY",
            "gap_id": "ACFG-001",
            "evidence": (
                f"{scope_model}:{_line_at(ROOT / 'addons/smart_construction_core/models/support/approval_scope.py', 'def _compute_user_count')}|"
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _sc_current_eligible_reviewers')}"
            ),
        },
        {
            "capability_id": "C-02",
            "capability": "岗位资格",
            "support_status": "PARTIAL",
            "current_behavior": "标准角色矩阵能追溯到审批岗位，但审批配置契约只返回岗位选项和标签，不返回岗位由哪些企业角色产生。",
            "installed_fact": (
                (
                    f"标准企业角色 {standard_roles} 个，其中 {role_count} 个产生岗位映射；"
                    if standard_roles is not None
                    else f"当前 {role_count} 个标准角色产生岗位映射；安装角色数未采集；"
                )
                + "标准角色为空的岗位："
                + (", ".join(empty_role_scopes) or "无")
            ),
            "runtime_enforcement": "当前系统角色授权和成员关系进入提交与办理资格裁决。",
            "configuration_feedback": "管理员看不到每个岗位的结构化角色来源和授权影响范围。",
            "verification_status": "STATIC_ONLY",
            "gap_id": "ACFG-002",
            "evidence": (
                "docs/audit/init_data_04b/role_authority_matrix.json|"
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'def _scope_options')}"
            ),
        },
        {
            "capability_id": "C-03",
            "capability": "项目负责人",
            "support_status": "PARTIAL",
            "current_behavior": "project_manager 在运行时动态解析当前项目负责人；配置契约仅给出岗位标签，不标记该岗位依赖项目负责人。",
            "installed_fact": (
                f"project_manager 标准角色来源：{project_manager_roles or '未映射'}；"
                "项目负责人在具体项目记录上解析"
            ),
            "runtime_enforcement": (
                "当前负责人且仍具备资格组/公司资格时才能办理，项目负责人变化后原审批人失效且不替换。"
                if project_owner_verified
                else "运行时动态绑定已实现，但当前安装证据不完整。"
            ),
            "configuration_feedback": "配置页没有“办理时动态判定”、当前项目负责人或负责人失格提示。",
            "verification_status": (
                "VERIFIED" if project_owner_verified else "STATIC_ONLY"
            ),
            "gap_id": "ACFG-003",
            "evidence": (
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _current_project')}|"
                f"{policy_view}:85"
            ),
        },
        {
            "capability_id": "C-04",
            "capability": "审批步骤",
            "support_status": "PARTIAL",
            "current_behavior": "支持新增、编辑、排序和停用步骤；保存前不检查空岗位、重复步骤、不可执行步骤或申请人/相邻步骤耗尽。",
            "installed_fact": (
                f"标准安装 {installed_policies} 条规则、{installed_steps} 条步骤，"
                f"默认启用规则 {enabled_runtime_policies} 条"
            ),
            "runtime_enforcement": "提交或办理时对空有效审批人、去重耗尽和资格失效失败关闭。",
            "configuration_feedback": "仅对空名称、空岗位和无效 scope 做结构错误反馈，没有预启用诊断。",
            "verification_status": "STATIC_ONLY",
            "gap_id": "ACFG-004",
            "evidence": (
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'def _step_vals')}|"
                f"{policy_model}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}"
            ),
        },
        {
            "capability_id": "C-05",
            "capability": "金额条件",
            "support_status": "PARTIAL",
            "current_behavior": "支持金额上下限并拒绝无金额字段模型；保存前不检查条件重叠、区间空洞、恒不匹配或全部步骤均无匹配。",
            "installed_fact": (
                f"{model_count} 个可选业务模型中，标准安装当前有 "
                f"{amount_condition_steps} 条步骤配置金额条件"
            ),
            "runtime_enforcement": "Tier domain 在提交时求值；启用审批但没有匹配步骤时明确阻断。",
            "configuration_feedback": "配置 payload 只声明金额字段、标签和是否支持，不返回区间分析。",
            "verification_status": "STATIC_ONLY",
            "gap_id": "ACFG-005",
            "evidence": (
                f"{policy_model}:{_line_at(POLICY_MODEL, 'def _tier_definition_domain')}|"
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'def _payload')}"
            ),
        },
        {
            "capability_id": "C-06",
            "capability": "申请人回避",
            "support_status": "PARTIAL",
            "current_behavior": "运行时会排除申请人并拒绝自审，但配置页不提示岗位仅由申请人组成或排除后将无审批人。",
            "installed_fact": "标准安装没有已启用审批规则和初始审批实例。",
            "runtime_enforcement": (
                "申请人从分配中排除，直接批准和驳回均被拒绝。"
                if self_approval_verified
                else "源码已实现回避，当前安装证据不完整。"
            ),
            "configuration_feedback": "配置契约没有申请人依赖或自审风险提示。",
            "verification_status": (
                "VERIFIED" if self_approval_verified else "STATIC_ONLY"
            ),
            "gap_id": "ACFG-006",
            "evidence": (
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_not_self_approver')}|"
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _group_reviewers')}"
            ),
        },
        {
            "capability_id": "C-07",
            "capability": "连续审批",
            "support_status": "PARTIAL",
            "current_behavior": "相邻步骤会去除上一级审批人并在耗尽时失败关闭，但配置页无法提前发现某一步没有可接续人员。",
            "installed_fact": "标准安装规则默认关闭，当前没有已启用连续审批链。",
            "runtime_enforcement": (
                "相邻审批人不得重复，无人可接续时在创建实例前阻断。"
                if adjacent_verified
                else "源码已实现相邻去重，当前安装证据不完整。"
            ),
            "configuration_feedback": "配置契约不返回逐级剩余候选人数或不可达步骤。",
            "verification_status": (
                "VERIFIED" if adjacent_verified else "STATIC_ONLY"
            ),
            "gap_id": "ACFG-007",
            "evidence": (
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def request_validation')}|"
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _sc_current_eligible_reviewers')}"
            ),
        },
        {
            "capability_id": "C-08",
            "capability": "规则启用",
            "support_status": "PARTIAL",
            "current_behavior": "规则草稿可保存；启用前只有 payment.request 特化检查至少一个有效步骤，其他业务模型可启用缺少步骤或人员的规则。",
            "installed_fact": (
                f"{model_count} 个业务模型，标准安装默认启用 "
                f"{enabled_runtime_policies} 条规则"
            ),
            "runtime_enforcement": "无步骤或无有效审批人时在提交/办理阶段阻断，属于运行期失败关闭。",
            "configuration_feedback": "没有统一的启用前确定性错误阻断和可定位处理入口。",
            "verification_status": "STATIC_ONLY",
            "gap_id": "ACFG-008",
            "evidence": (
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'Policy._require_payment_review_chain')}|"
                f"{policy_model}:{_line_at(POLICY_MODEL, 'def _require_payment_review_chain')}"
            ),
        },
        {
            "capability_id": "C-09",
            "capability": "在途审批",
            "support_status": "PARTIAL",
            "current_behavior": "配置变化会保护在途定义语义，人员当前资格会重裁，但配置页不列出将被影响的等待/待办审批。",
            "installed_fact": f"标准安装初始审批实例 {installed_reviews} 条。",
            "runtime_enforcement": (
                "规则变化创建新定义修订，旧实例保留原语义；资格变化阻断失效用户且不替换。"
                if inflight_verified
                else "源码已实现在途保护，当前安装证据不完整。"
            ),
            "configuration_feedback": "配置 payload 不返回受影响规则版本、实例数、记录或预计保留/切换行为。",
            "verification_status": (
                "VERIFIED" if inflight_verified else "STATIC_ONLY"
            ),
            "gap_id": "ACFG-009",
            "evidence": (
                f"{policy_model}:{_line_at(POLICY_MODEL, 'def _tier_definition_semantics_changed')}|"
                f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_current_review_configuration')}"
            ),
        },
        {
            "capability_id": "C-10",
            "capability": "配置反馈",
            "support_status": "PARTIAL",
            "current_behavior": "配置 payload 返回模型、规则、步骤、岗位选项和金额字段；没有统一 diagnostics、warning、blocking_error 或 remediation contract。",
            "installed_fact": "当前配置菜单只有审批规则和审批岗位人员两个只读/编辑入口，没有启用前诊断入口。",
            "runtime_enforcement": "确定性配置问题主要在提交或办理时以 UserError/ValidationError 暴露。",
            "configuration_feedback": "缺少可提前发现、可解释且能跳转到角色/人员/步骤处理点的结构化反馈。",
            "verification_status": "STATIC_ONLY",
            "gap_id": "ACFG-010",
            "evidence": (
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'def _payload')}|"
                f"{policy_view}:56"
            ),
        },
        {
            "capability_id": "C-11",
            "capability": "保存与启停原子性",
            "support_status": "PARTIAL",
            "current_behavior": (
                "审批步骤、显式启用状态和审批方式在一次请求中校验并提交；"
                "保存步骤不改变启停状态，启用规则不能通过清空或停用最后步骤"
                "被隐式关闭。"
            ),
            "installed_fact": "标准安装默认启用规则为 0，配置诊断不写入业务人员或默认策略。",
            "runtime_enforcement": (
                "已启用规则在一次请求中若不满足统一诊断，整次变更失败且规则、"
                "步骤和运行定义保持原状。"
            ),
            "configuration_feedback": (
                "启用前返回阻断诊断；保存草稿或显式停用时可保留停用步骤，"
                "不会顺带启用或关闭审批。"
            ),
            "verification_status": "STATIC_ONLY",
            "gap_id": "ACFG-011",
            "evidence": (
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'class ApprovalPolicyStepsSetHandler')}|"
                f"{config_handler}:{_line_at(CONFIG_HANDLER, 'def _steps_set_rule_state')}"
            ),
        },
    ]
    required_behaviors = {
        "ACFG-001": "岗位人数按当前公司和业务资格计算；项目依赖岗位显示为办理时动态判定，申请人排除后人数可解释。",
        "ACFG-002": "配置能力矩阵显示每个审批岗位由哪些企业角色产生，并区分直接岗位与动态岗位。",
        "ACFG-003": "project_manager 在配置中明确标记为办理时动态判定，并能说明具体项目负责人解析规则。",
        "ACFG-004": "启用前检查重复、空岗位和不可执行步骤；草稿允许保存，确定性错误在启用时阻断。",
        "ACFG-005": "启用前发现金额区间重叠、遗漏、恒不匹配和无规则匹配；只提示，不擅自改写条件。",
        "ACFG-006": "识别岗位只含申请人或排除申请人后无有效人员的风险，并在启用时阻断或明确提示。",
        "ACFG-007": "逐级计算可见审批人，提前发现相邻去重耗尽或无人员可接续的步骤。",
        "ACFG-008": "统一所有业务模型的启用前检查；未启用规则允许直接办理，草稿可保存，确定性配置错误阻断启用。",
        "ACFG-009": "应用配置前显示受影响的在途审批数量与记录，说明旧实例保留原语义、新实例使用新配置。",
        "ACFG-010": "契约返回结构化诊断、严重级别、原因码、说明和处理入口；前端只消费，不在前端重算审批规则。",
        "ACFG-011": "保存步骤不自动改变启停；草稿可保存，显式启用与步骤在同一请求原子提交，已启用规则修改后仍须可执行。",
    }
    behavior_by_gap = {
        "ACFG-001": (
            "配置诊断按当前公司、岗位成员和有效角色资格计算人数；项目权限岗位"
            "标记为办理时动态判定，申请人回避风险单独说明，不伪造申请人排除后人数。"
        ),
        "ACFG-002": (
            "配置诊断返回每个审批岗位的企业角色来源，并区分直接岗位来源和"
            "项目负责人动态解析；运行资格仍只由当前授权与成员事实裁决。"
        ),
        "ACFG-003": (
            "project_manager 明确标记为 project_owner_runtime：显示当前公司可用"
            "资格池，具体审批人只在具体项目上解析，配置阶段不虚构固定负责人。"
        ),
        "ACFG-004": (
            "草稿允许保存缺人员步骤；显式启用时检查无有效步骤、空岗位、相邻"
            "审批人耗尽等确定性错误并整次阻断，不自动修复或授权。"
        ),
        "ACFG-005": (
            "配置诊断按条件边界计算金额覆盖区间和实际命中链；重叠时说明逐级"
            "审批链并允许成立，出现无匹配空洞时阻断启用。"
        ),
        "ACFG-006": (
            "岗位当前只有一名有效人员时返回申请人回避警告；办理时仍以实际"
            "申请人排除和自审阻断为权威，不用配置提示替代运行时裁决。"
        ),
        "ACFG-007": (
            "连续步骤按实际运行时的同组同条件合并语义计算；相邻步骤排除上级"
            "审批人后确定性耗尽时阻断启用，依赖项目负责人或申请人的混合"
            "结果标为办理时动态风险，不自动寻找替代人员。"
        ),
        "ACFG-008": (
            "同一配置诊断入口覆盖 52 个业务模型；草稿允许缺人员保存，规则"
            "未启用时允许直接办理，显式启用遇到确定性配置错误时零写入阻断。"
        ),
        "ACFG-009": (
            "应用配置前返回受影响的 waiting/pending 审批数量、记录和定义标识；"
            "旧实例保留原规则语义，人员当前资格仍重新裁决。"
        ),
        "ACFG-010": (
            "配置处理器和只读诊断接口返回统一 issues、严重级别、阻断标记、"
            "范围事实、金额命中链和在途影响；前端只展示并调用后端诊断。"
        ),
        "ACFG-011": (
            "规则状态与步骤只在显式请求中一起校验并原子保存；保存步骤不切换"
            "启停，显式停用保留草稿步骤，已启用规则的无效变更整次拒绝。"
        ),
    }
    feedback_by_gap = {
        "ACFG-001": (
            "配置 payload 返回当前公司有效人数、资格池与动态判定类型；"
            "申请人回避作为办理时风险提示，不虚构具体申请人。"
        ),
        "ACFG-002": (
            "岗位选项返回产生该资格的企业角色编码和名称，前端只展示"
            "后端来源，不自行推导角色与岗位关系。"
        ),
        "ACFG-003": (
            "项目负责人岗位返回 project_owner_runtime 和当前资格池人数，"
            "明确具体审批人需在项目上下文判定。"
        ),
        "ACFG-004": (
            "只读诊断和保存响应返回无有效步骤、空岗位及不可执行步骤；"
            "草稿提示不阻断保存，显式启用时阻断确定性错误。"
        ),
        "ACFG-005": (
            "返回金额覆盖区间、每个区间的实际命中链和重叠说明；"
            "空洞作为阻断问题，合法逐级重叠不判错。"
        ),
        "ACFG-006": (
            "岗位只有一名有效人员时返回申请人回避警告，保存响应保留"
            "该风险；办理时继续执行真实申请人排除与自审阻断。"
        ),
        "ACFG-007": (
            "连续审批返回同组合并后的实际层级；确定性耗尽阻断启用，"
            "依赖项目负责人或申请人的组合标注办理时动态风险。"
        ),
        "ACFG-008": (
            "52 个业务模型共享同一诊断入口；启用前返回阻断问题，"
            "草稿可保存，未启用规则不写入默认审批策略。"
        ),
        "ACFG-009": (
            "诊断返回受影响在途审批数量、记录标识和定义标识，"
            "并说明旧实例保留原语义、人员资格在办理时重新裁决。"
        ),
        "ACFG-010": (
            "统一返回 issues、严重级别、blocking、范围事实、金额覆盖、"
            "在途影响和既有处理入口；前端不重新计算审批资格。"
        ),
        "ACFG-011": (
            "规则状态与完整步骤在同一请求中显式校验并保存；保存步骤"
            "不切换启停，显式停用保留草稿，无效变更零写入。"
        ),
    }
    installed_by_gap = {
        "ACFG-001": installed_scope_fact,
        "ACFG-002": (
            f"标准企业角色 {standard_roles if standard_roles is not None else role_count} 个；"
            f"{role_count} 个角色产生岗位映射"
        ),
        "ACFG-003": (
            f"project_manager 由标准企业角色 {project_manager_roles or '未映射'} 产生；"
            "具体负责人只在项目记录上解析"
        ),
        "ACFG-004": (
            f"标准安装 {installed_policies} 条规则、{installed_steps} 条步骤；"
            f"默认启用 {enabled_runtime_policies} 条"
        ),
        "ACFG-005": (
            f"{model_count} 个可选业务模型中，标准安装有 "
            f"{amount_condition_steps} 条步骤配置金额条件"
        ),
        "ACFG-006": "标准安装没有已启用审批规则和初始审批实例。",
        "ACFG-007": "标准安装没有已启用连续审批链。",
        "ACFG-008": (
            f"{model_count} 个业务模型共用配置诊断；默认启用 "
            f"{enabled_runtime_policies} 条规则"
        ),
        "ACFG-009": f"标准安装初始审批实例 {installed_reviews} 条。",
        "ACFG-010": (
            "配置诊断随现有审批规则和审批岗位入口返回；"
            "不新增配置中心、菜单或默认规则"
        ),
        "ACFG-011": "标准安装默认启用规则为 0；诊断和草稿读取不写业务事实。",
    }
    runtime_by_gap = {
        "ACFG-001": "提交和办理时重新计算当前公司、启用、角色、项目与申请人资格。",
        "ACFG-002": "运行资格只由当前角色授权、人员成员关系和公司范围裁决。",
        "ACFG-003": "当前项目负责人必须仍具备资格组和公司资格，变化后不自动替换。",
        "ACFG-004": "启用前诊断阻断确定性错误；提交和办理时继续执行真实资格守卫。",
        "ACFG-005": "诊断展示金额命中链；运行时 Tier domain 继续决定实际审批层级。",
        "ACFG-006": "实际申请人从分配中排除，直接批准和驳回均被拒绝。",
        "ACFG-007": "确定性耗尽在启用前阻断；动态组合在提交时按实际人员再次阻断。",
        "ACFG-008": "统一诊断阻止无效启用；提交和办理继续对未启用规则走直接办理。",
        "ACFG-009": "规则修订保留旧实例语义；人员当前资格在每次办理时重新裁决。",
        "ACFG-010": "前端只请求和展示诊断；处理器与运行时守卫仍是配置和办理权威。",
        "ACFG-011": "无效变更在处理器校验阶段零写入；有效启停和步骤同事务提交。",
    }
    verified_by_gap = {
        capability["gap_id"]: _configuration_usability_gap_verified(
            runtime,
            capability["gap_id"],
        )
        for capability in capability_rows
    }
    for capability in capability_rows:
        gap_id = capability["gap_id"]
        verified = verified_by_gap[gap_id]
        capability["support_status"] = (
            "SUPPORTED" if verified else "PARTIAL"
        )
        capability["current_behavior"] = behavior_by_gap[gap_id]
        capability["installed_fact"] = installed_by_gap[gap_id]
        capability["runtime_enforcement"] = runtime_by_gap[gap_id]
        capability["configuration_feedback"] = feedback_by_gap[gap_id]
        capability["verification_status"] = (
            "VERIFIED" if verified else "STATIC_ONLY"
        )
        if verified:
            capability["evidence"] += (
                f"|{_relative(RUNTIME_EVIDENCE)}:"
                f"configuration_usability.{gap_id}"
            )
    gap_rows = []
    for capability in capability_rows:
        gap_id = capability["gap_id"]
        gap_rows.append({
            "gap_id": gap_id,
            "priority": (
                "P1"
                if gap_id in {
                    "ACFG-001",
                    "ACFG-004",
                    "ACFG-005",
                    "ACFG-008",
                    "ACFG-009",
                }
                else "P2"
            ),
            "status": "CLOSED" if verified_by_gap[gap_id] else "OPEN",
            "capability": capability["capability"],
            "current_gap": (
                "运行证据已覆盖所需行为。"
                if verified_by_gap[gap_id]
                else capability["current_behavior"]
            ),
            "required_behavior": required_behaviors[gap_id],
            "owner_target": "INIT-DATA-04C-04B enterprise approval configuration diagnosis",
            "evidence": capability["evidence"],
        })
    return {
        "summary": {
            "models_configurable": model_count,
            "scopes": scope_count,
            "roles_with_scope": role_count,
            "standard_roles": standard_roles,
            "installed_scopes_populated": configured_scopes,
            "installed_scopes_empty": empty_install_scopes,
            "installed_scope_users_global": total_scope_users,
            "installed_policies": installed_policies,
            "installed_steps": installed_steps,
            "installed_enabled_policies": enabled_runtime_policies,
            "installed_initial_review_instances": installed_reviews,
            "amount_condition_steps": amount_condition_steps,
            "capability_count": len(capability_rows),
            "closed_gaps": sum(
                1 for row in gap_rows if row["status"] == "CLOSED"
            ),
            "open_gaps": sum(
                1 for row in gap_rows if row["status"] != "CLOSED"
            ),
        },
        "capabilities": capability_rows,
        "gaps": gap_rows,
    }


def render_configuration_usability_report(audit: dict[str, Any]) -> str:
    summary = audit["summary"]
    lines = [
        "# INIT-DATA-04C-04A 企业审批配置可用性审计",
        "",
        "## 审计结论",
        "",
        "本审计从当前声明、配置处理器、角色矩阵和隔离安装回读生成，不修改产品实现。",
        "审批配置在显式启用或变更前执行统一诊断；只在安装态运行证据覆盖后关闭对应缺口。",
        "",
        f"- 可配置业务模型：**{summary['models_configurable']}**",
        f"- 审批岗位：**{summary['scopes']}**",
        (
            f"- 标准企业角色 / 其中产生岗位映射：**{summary['standard_roles']} / {summary['roles_with_scope']}**"
            if summary["standard_roles"] is not None
            else f"- 标准角色—岗位映射：**{summary['roles_with_scope']}**"
        ),
        f"- 标准安装已配置岗位 / 空岗位：**{summary['installed_scopes_populated']} / {summary['installed_scopes_empty']}**",
        f"- 标准安装规则 / 步骤 / 默认启用：**{summary['installed_policies']} / {summary['installed_steps']} / {summary['installed_enabled_policies']}**",
        f"- 标准安装初始审批实例：**{summary['installed_initial_review_instances']}**",
        f"- 配置金额条件的安装步骤：**{summary['amount_condition_steps']}**",
        (
            f"- 配置可用性缺口：**{summary['closed_gaps']} CLOSED / "
            f"{summary['open_gaps']} OPEN**"
        ),
        "",
        "## 配置能力矩阵",
        "",
        "| 编号 | 能力 | 当前事实 | 运行期裁决 | 配置反馈 | 缺口 |",
        "|---|---|---|---|---|---|",
    ]
    for row in audit["capabilities"]:
        lines.append(
            f"| {row['capability_id']} | {row['capability']} | "
            f"{row['current_behavior']} | {row['runtime_enforcement']} | "
            f"{row['configuration_feedback']} | `{row['gap_id']}` |"
        )
    lines.extend([
        "",
        "## 缺口清单",
        "",
        "| 编号 | 优先级 | 状态 | 能力 | 需要达到的行为 |",
        "|---|---|---|---|---|",
    ])
    for row in audit["gaps"]:
        lines.append(
            f"| {row['gap_id']} | {row['priority']} | `{row['status']}` | "
            f"{row['capability']} | {row['required_behavior']} |"
        )
    lines.extend([
        "",
        "## 04B 边界",
        "",
        "- 草稿允许保存，未启用规则允许直接办理。",
        "- 确定性配置错误在启用时明确阻断；不自动授予审批权限，不预制人员，不默认启用规则。",
        "- 诊断由后端声明并通过现有契约返回；前端不得自行计算审批资格或复制业务规则。",
        "- 在途规则版本保持原语义，人员资格仍按当前事实裁决，不用自动替换掩盖配置异常。",
        "",
    ])
    return "\n".join(lines)


def build_runtime_behavior(
    runtime: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    oca_validation = _relative(OCA_TIER_VALIDATION)
    oca_review = _relative(OCA_TIER_REVIEW)
    policy = _relative(POLICY_MODEL)
    reviewer_guard = _relative(REVIEWER_GUARD_MODEL)
    reviewer_guard_closed = _reviewer_guard_runtime_verified(runtime)
    in_flight_definition_closed = _in_flight_definition_runtime_verified(runtime)
    company_scoped_reviewers_closed = (
        _company_scoped_reviewers_runtime_verified(runtime)
    )
    self_approval_closed = _self_approval_runtime_verified(runtime)
    project_owner_approval_closed = (
        _project_owner_approval_runtime_verified(runtime)
    )
    consecutive_reviewer_dedupe_closed = (
        _consecutive_reviewer_dedupe_runtime_verified(runtime)
    )
    dynamic_reviewer_eligibility_closed = (
        _dynamic_reviewer_eligibility_runtime_verified(runtime)
    )
    reviewer_guard_row = (
        "tier.validation rejects a group step with no active reviewer before creating tier.review",
        "blocked before an unreviewable task can be created",
        "VERIFIED",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _prepare_tier_review_vals')}",
        "",
    ) if reviewer_guard_closed else (
        "source rejects a matching group step before tier.review creation when no enabled reviewer exists; current isolated runtime proof is incomplete",
        "runtime closure evidence pending",
        "STATIC_ONLY",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _prepare_tier_review_vals')}",
        "G-004",
    )
    in_flight_definition_row = (
        "sync creates a new definition revision for future submissions while leaving the old definition's reviewer, domain and callback semantics unchanged",
        "in-flight reviews retain their original authority; new submissions use the current configuration",
        "VERIFIED",
        f"{policy}:{_line_at(POLICY_MODEL, 'def _tier_definition_semantics_changed')}|{oca_review}:{_line_at(OCA_TIER_REVIEW, 'reviewer_group_id = fields.Many2one')}",
        "",
    ) if in_flight_definition_closed else (
        "source publishes a new definition revision when a live review would lose its original semantics; current isolated runtime proof is incomplete",
        "runtime closure evidence pending",
        "STATIC_ONLY",
        f"{policy}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}|{oca_review}:{_line_at(OCA_TIER_REVIEW, 'reviewer_group_id = fields.Many2one')}",
        "G-005",
    )
    company_scoped_reviewers_row = (
        "tier.review stores only enabled users allowed in the record company; the same filter gates submission",
        "reviewer assignment and workbench company access agree",
        "VERIFIED",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _company_scoped_reviewers')}",
        "",
    ) if company_scoped_reviewers_closed else (
        "source filters reviewer assignment and current decision eligibility by the record company; current two-way runtime proof is incomplete",
        "runtime closure evidence pending",
        "STATIC_ONLY",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _company_scoped_reviewers')}",
        "G-010",
    )
    self_approval_row = (
        "the requester is excluded from stored reviewers, self-only groups fail before creation and direct approve/reject calls are denied",
        "segregation of duties is enforced at assignment and execution",
        "VERIFIED",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_not_self_approver')}",
        "",
    ) if self_approval_closed else (
        "source excludes the requester from stored reviewers and denies self approve/reject; current isolated runtime proof is incomplete",
        "runtime closure evidence pending",
        "STATIC_ONLY",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_not_self_approver')}",
        "G-009",
    )
    project_owner_approval_rows = (
        (
            "project_manager steps select the current project's owner when that owner is in the active company-qualified group",
            "current project owner is the sole assigned approver",
            "VERIFIED",
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _current_project')}",
            "",
        ),
        (
            "other project managers in the capability group and unowned projects do not receive reviewer assignment",
            "peers are excluded and unowned or unqualified projects fail closed",
            "VERIFIED",
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _group_reviewers')}",
            "",
        ),
    ) if project_owner_approval_closed else (
        (
            "source binds project_manager steps to the current qualified project owner; current isolated runtime proof is incomplete",
            "runtime closure evidence pending",
            "STATIC_ONLY",
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _current_project')}",
            "G-003",
        ),
        (
            "source excludes peers and fails closed for an unowned or currently unqualified owner; current isolated runtime proof is incomplete",
            "runtime closure evidence pending",
            "STATIC_ONLY",
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _group_reviewers')}",
            "G-003",
        ),
    )
    consecutive_reviewer_row = (
        "each adjacent review excludes reviewers assigned to the immediately preceding step",
        "no user is asked to approve consecutive steps; exhausted groups fail closed",
        "VERIFIED",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def request_validation')}",
        "",
    ) if consecutive_reviewer_dedupe_closed else (
        "source removes reviewers already assigned to the immediately preceding step and fails closed when exhausted; current isolated runtime proof is incomplete",
        "runtime closure evidence pending",
        "STATIC_ONLY",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def request_validation')}",
        "G-008",
    )
    dynamic_reviewer_row = (
        "reviewer_ids is the original assignment snapshot; every approve/reject re-adjudicates enabled state, role membership, company, current project owner and adjacent-step exclusion for those original reviewers, with no automatic substitute",
        "ineligible users cannot decide; missing effective reviewers fail closed with a configuration error before any state write",
        "VERIFIED",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _sc_current_eligible_reviewers')}|{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_current_reviewer_eligible')}",
        "",
    ) if dynamic_reviewer_eligibility_closed else (
        "source re-adjudicates the original reviewer snapshot before every decision and fails closed without automatic substitution; current isolated runtime proof is incomplete",
        "runtime closure evidence pending",
        "STATIC_ONLY",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _sc_current_eligible_reviewers')}",
        "",
    )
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
            *reviewer_guard_row,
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
            *consecutive_reviewer_row,
        ),
        (
            "A07",
            "申请人与审批人为同一人",
            *self_approval_row,
        ),
        (
            "A08",
            "当前项目负责人审批",
            *project_owner_approval_rows[0],
        ),
        (
            "A09",
            "其他项目负责人",
            *project_owner_approval_rows[1],
        ),
        (
            "A10",
            "跨公司人员",
            *company_scoped_reviewers_row,
        ),
        (
            "A11",
            "审批中修改审批规则",
            *in_flight_definition_row,
        ),
        (
            "A12",
            "审批中撤销人员角色",
            *dynamic_reviewer_row,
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


def build_execution_closure(
    business_rows: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    policy = _relative(POLICY_MODEL)
    reviewer_guard = _relative(REVIEWER_GUARD_MODEL)
    workbench = _relative(WORKBENCH_SERVICE)
    payment_projection = _relative(PAYMENT_PROJECTION)
    gaps_by_id = {row["gap_id"]: row for row in gaps}
    unified_count = sum(
        1 for row in business_rows if row["tier_enabled"] == "true"
    )

    def gated(
        gap_ids: list[str],
        implementation: str,
        verified_behavior: str,
        pending_behavior: str,
        evidence: str,
    ) -> dict[str, Any]:
        unresolved = [
            gaps_by_id[gap_id]
            for gap_id in gap_ids
            if gap_id in gaps_by_id
            and gaps_by_id[gap_id]["status"] != "CLOSED"
        ]
        if gap_ids and not unresolved:
            return {
                "implementation": implementation,
                "observed_behavior": verified_behavior,
                "verification_status": "VERIFIED",
                "gap_id": "",
                "evidence": evidence,
            }
        return {
            "implementation": implementation,
            "observed_behavior": pending_behavior,
            "verification_status": (
                "GAP"
                if any(row["status"] == "GAP" for row in unresolved)
                else "STATIC_ONLY"
            ),
            "gap_id": ",".join(row["gap_id"] for row in unresolved),
            "evidence": evidence,
        }

    submit = gated(
        ["G-007"],
        "model action calls _start_submission_review after its own guards",
        (
            f"unified {unified_count}-model set uses the common policy entry; "
            "contract changes and site variations preserve direct handling only when no policy is configured"
        ),
        "one or more unified approval coverage gaps remain open",
        f"{policy}:{_line_at(POLICY_MODEL, 'def _start_submission_review')}",
    )
    reviewer_resolution = gated(
        ["G-003", "G-004", "G-010"],
        (
            "tier.validation filters enabled, record-company, requester-excluded "
            "and current-project-owner reviewers before assignment"
        ),
        (
            "assignment stores the original eligible reviewer snapshot; empty, "
            "project-unqualified and wrong-company candidates fail closed"
        ),
        "current source implements the filters, but one or more isolated runtime proofs remain open",
        (
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _prepare_tier_review_vals')}|"
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _group_reviewers')}"
        ),
    )
    decision = gated(
        ["G-003", "G-004", "G-008", "G-009", "G-010"],
        (
            "common approve/reject entry re-adjudicates the original reviewer "
            "assignment against current active, role, company, project-owner and "
            "adjacent-step eligibility before any state write"
        ),
        (
            "ineligible users are denied, no substitute reviewer is discovered, "
            "and a missing effective approver raises a configuration error while "
            "preserving review and business facts"
        ),
        "current source implements decision-time eligibility, but one or more isolated runtime proofs remain open",
        (
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_current_reviewer_eligible')}|"
            f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def _sc_current_eligible_reviewers')}"
        ),
    )
    next_review = gated(
        ["G-008"],
        "OCA approve_sequence selects the next pending tier",
        (
            "sequential order is enforced; reviewers assigned to the immediately "
            "preceding step are excluded, and later membership changes cannot "
            "substitute an ineligible original reviewer"
        ),
        "current source implements adjacent-review de-duplication, but complete runtime proof remains open",
        f"{reviewer_guard}:{_line_at(REVIEWER_GUARD_MODEL, 'def request_validation')}",
    )
    continue_business = gated(
        ["G-007"],
        "model methods consume _assert_submission_approved and execute their own terminal transition",
        (
            "all unified models use the common policy path; models without a "
            "configured policy retain their declared direct-handling path"
        ),
        "one or more enterprise business approvals still lack verified unified coverage",
        f"{policy}:{_line_at(POLICY_MODEL, 'def _assert_submission_approved')}",
    )
    return [
        {
            "stage": "业务单据提交",
            **submit,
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
            "verification_status": (
                "VERIFIED"
                if gaps_by_id.get("G-004", {}).get("status") == "CLOSED"
                else "STATIC_ONLY"
            ),
            "gap_id": "",
            "evidence": f"{_relative(OCA_TIER_VALIDATION)}:{_line_at(OCA_TIER_VALIDATION, 'def request_validation')}",
        },
        {
            "stage": "确定有效审批人",
            **reviewer_resolution,
        },
        {
            "stage": "进入工作台待办",
            "implementation": "CurrentWorkItemService queries the original tier.review assignment and authorize_review_origin rechecks current decision eligibility plus record scope",
            "observed_behavior": "revoked or otherwise ineligible assignees receive no action authority and no replacement task",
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
            **decision,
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
            **next_review,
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
            **continue_business,
        },
        {
            "stage": "专业控制与会计过账（审批闭环之外）",
            "implementation": "cost plan validate/publish/adjust, cost period lock/unlock, budget active/archive and account.move action_post",
            "observed_behavior": "these methods execute professional controls and accounting facts without a tier.review; they are not classified as default business approval",
            "verification_status": "STATIC_ONLY",
            "gap_id": "",
            "evidence": (
                "addons/smart_construction_core/models/core/cost_plan.py:"
                f"{_line_at(ROOT / 'addons/smart_construction_core/models/core/cost_plan.py', 'def action_publish')}|"
                "addons/smart_construction_core/models/core/cost_period.py:"
                f"{_line_at(ROOT / 'addons/smart_construction_core/models/core/cost_period.py', 'def action_lock_period')}|"
                "addons/smart_construction_core/models/support/account_extend.py:"
                f"{_line_at(ROOT / 'addons/smart_construction_core/models/support/account_extend.py', 'def action_post')}"
            ),
        },
    ]


def _purchase_manager_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    """Require installed catalog and materialized-role evidence for G-001."""
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    expected_company_id = runtime.get("environment_company_id")
    if not isinstance(expected_company_id, int) or expected_company_id <= 0:
        return False
    catalog_match = any(
        isinstance(row, dict)
        and row.get("role_code") == PURCHASE_APPROVAL_ROLE_CODE
        and row.get("enterprise_role") is True
        and PURCHASE_APPROVAL_GROUP_XMLID
        in (row.get("capability_group_xmlids") or [])
        and "purchase.approve"
        in (row.get("business_capabilities") or [])
        for row in runtime.get("installed_role_catalog") or []
    )
    persisted_match = any(
        isinstance(row, dict)
        and row.get("code") == PURCHASE_APPROVAL_ROLE_CODE
        and row.get("source_kind") == "product_default"
        and row.get("state") == "enabled"
        and row.get("company_id") == expected_company_id
        and row.get("current_version_id")
        and PURCHASE_APPROVAL_GROUP_XMLID
        in (row.get("capability_group_xmlids") or [])
        and "purchase.approve"
        in (row.get("business_capabilities") or [])
        for row in runtime.get("installed_business_roles") or []
    )
    return catalog_match and persisted_match


def _reviewer_guard_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    """Require empty rejection, active acceptance and rollback evidence."""
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("reviewer_guard")
    if not isinstance(probe, dict):
        return False
    dynamic = _dynamic_reviewer_probe(runtime)
    return (
        probe.get("empty_group_rejected") is True
        and "没有启用状态的审批人"
        in str(probe.get("empty_group_error") or "")
        and probe.get("empty_group_review_count") == 0
        and probe.get("active_reviewer_accepted") is True
        and int(probe.get("active_reviewer_count") or 0) > 0
        and probe.get("active_reviewer_active_count")
        == probe.get("active_reviewer_count")
        and probe.get("rollback_verified") is True
        and dynamic.get("inactive_user_blocked") is True
        and dynamic.get("inactive_no_substitution") is True
        and dynamic.get("role_revoked_blocked") is True
        and dynamic.get("role_revoked_no_substitution") is True
        and dynamic.get("facts_preserved") is True
    )


def _in_flight_definition_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    """Require immutable in-flight semantics and a fresh submission revision."""
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("in_flight_definition")
    if not isinstance(probe, dict):
        return False
    return all(
        probe.get(key) is True
        for key in (
            "revision_created",
            "old_definition_deactivated",
            "new_definition_active",
            "old_semantics_preserved",
            "step_points_to_revision",
            "pending_review_definition_preserved",
            "pending_review_group_preserved",
            "pending_reviewer_preserved",
            "new_reviewer_group_changed",
            "new_submission_uses_revision",
            "rollback_verified",
        )
    )


def _company_scoped_reviewers_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    """Require reviewer filtering in both directions between two companies."""
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("company_scoped_reviewers")
    if not isinstance(probe, dict):
        return False
    dynamic = _dynamic_reviewer_probe(runtime)
    return all(
        probe.get(key) is True
        for key in (
            "company_a_has_admin",
            "company_a_excludes_other_company",
            "company_b_has_other_company_user",
            "company_b_excludes_company_a_user",
            "rollback_verified",
        )
    ) and all(
        dynamic.get(key) is True
        for key in (
            "company_lost_blocked",
            "company_lost_no_substitution",
            "facts_preserved",
        )
    )


def _self_approval_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    """Require self-only rejection, requester exclusion and action denial."""
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("self_approval")
    if not isinstance(probe, dict):
        return False
    return (
        probe.get("self_only_rejected") is True
        and probe.get("self_only_review_count") == 0
        and all(
            probe.get(key) is True
            for key in (
                "review_created",
                "requester_excluded",
                "independent_reviewer_assigned",
                "independent_can_review",
                "approve_blocked",
                "reject_blocked",
                "rollback_verified",
            )
        )
    )


def _project_owner_approval_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    """Require current-owner selection, peer exclusion and fail-closed cases."""
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("project_owner_approval")
    if not isinstance(probe, dict):
        return False
    dynamic = _dynamic_reviewer_probe(runtime)
    return all(
        probe.get(key) is True
        for key in (
            "owner_assigned",
            "peer_manager_excluded",
            "unowned_rejected",
            "unqualified_owner_rejected",
            "rollback_verified",
        )
    ) and all(
        dynamic.get(key) is True
        for key in (
            "project_owner_changed_blocked",
            "project_owner_no_substitution",
            "facts_preserved",
        )
    )


def _consecutive_same_group_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("consecutive_same_group")
    return isinstance(probe, dict) and all(
        probe.get(key) is True
        for key in (
            "steps_share_definition",
            "single_review_created",
            "different_group_splits",
            "no_inflight_group_split",
            "no_inflight_domain_split",
            "no_inflight_disable_preserves_remaining",
            "no_inflight_sequence_preserves_order",
            "no_inflight_delete_preserves_remaining",
            "repeat_sync_stable",
            "inflight_definition_preserved",
            "rollback_verified",
        )
    )


def _consecutive_reviewer_dedupe_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("consecutive_reviewer_dedupe")
    dynamic = _dynamic_reviewer_probe(runtime)
    return isinstance(probe, dict) and all(
        probe.get(key) is True
        for key in (
            "two_reviews_created",
            "first_step_reviewers",
            "second_step_reviewers",
            "no_adjacent_overlap",
            "exhausted_rejected",
            "rollback_verified",
        )
    ) and all(
        dynamic.get(key) is True
        for key in (
            "adjacent_change_blocked",
            "adjacent_change_no_substitution",
            "facts_preserved",
        )
    )


def _dynamic_reviewer_probe(
    runtime: dict[str, Any] | None,
) -> dict[str, Any]:
    if (
        not isinstance(runtime, dict)
        or runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return {}
    probe = runtime.get("dynamic_reviewer_eligibility")
    return probe if isinstance(probe, dict) else {}


def _dynamic_reviewer_eligibility_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    probe = _dynamic_reviewer_probe(runtime)
    return bool(probe) and all(
        probe.get(key) is True
        for key in (
            "project_owner_changed_blocked",
            "project_owner_no_substitution",
            "inactive_user_blocked",
            "inactive_no_substitution",
            "role_revoked_blocked",
            "role_revoked_no_substitution",
            "company_lost_blocked",
            "company_lost_no_substitution",
            "adjacent_change_blocked",
            "adjacent_change_no_substitution",
            "facts_preserved",
            "rollback_verified",
        )
    )


def _unified_variation_approval_runtime_verified(
    runtime: dict[str, Any] | None,
) -> bool:
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("unified_variation_approval")
    return isinstance(probe, dict) and all(
        probe.get(key) is True
        for key in (
            "site_variation_submitted",
            "site_variation_review",
            "site_variation_confirmed",
            "contract_change_submitted",
            "contract_change_review",
            "contract_change_effective",
            "rollback_verified",
        )
    )


_CONFIGURATION_USABILITY_EVIDENCE = {
    "ACFG-001": ("headcount_company_filtered",),
    "ACFG-002": ("role_sources_present",),
    "ACFG-003": ("project_owner_marked_dynamic",),
    "ACFG-004": (
        "empty_scope_blocks_enable",
        "draft_without_reviewer_allowed",
    ),
    "ACFG-005": (
        "amount_overlap_reported",
        "amount_gap_blocked",
    ),
    "ACFG-006": ("single_reviewer_warns",),
    "ACFG-007": (
        "adjacent_exhaustion_blocked",
        "same_group_steps_coalesced",
        "dynamic_project_adjacent_runtime_dependent",
        "dynamic_project_adjacent_runtime_oracle",
        "applicant_exhaustion_blocked",
        "all_invalid_contexts_not_safe",
    ),
    "ACFG-008": (
        "all_52_models_use_generic_precheck",
        "generic_precheck_verified_models",
        "draft_without_reviewer_allowed",
    ),
    "ACFG-009": ("in_flight_impact_visible",),
    "ACFG-010": ("structured_response_diagnostics",),
    "ACFG-011": (
        "atomic_steps_do_not_toggle_enable",
        "atomic_rule_and_steps_committed",
        "explicit_disable_preserves_steps",
        "enabled_invalid_change_rejected_atomically",
    ),
}


def _configuration_usability_gap_verified(
    runtime: dict[str, Any] | None,
    gap_id: str,
) -> bool:
    if not isinstance(runtime, dict):
        return False
    if (
        runtime.get("verification_status") != "VERIFIED"
        or runtime.get("cleanup") != "removed"
    ):
        return False
    probe = runtime.get("configuration_usability")
    if not isinstance(probe, dict) or probe.get("rollback_verified") is not True:
        return False
    required_fields = _CONFIGURATION_USABILITY_EVIDENCE.get(gap_id, ())
    if not required_fields:
        return False
    for field_name in required_fields:
        if field_name == "generic_precheck_verified_models":
            if probe.get(field_name) != 52:
                return False
        elif probe.get(field_name) is not True:
            return False
    return True


def build_gap_register(
    policies: list[dict[str, Any]],
    effective_steps: list[dict[str, Any]],
    replaced_step_xmlids: list[str],
    role_scopes: dict[str, list[str]],
    business_rows: list[dict[str, Any]],
    runtime: dict[str, Any] | None,
    *,
    constants: dict[str, Any] | None = None,
    functions: list[dict[str, Any]] | None = None,
    tier_analysis: dict[str, Any] | None = None,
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
    runtime_xmlids = set((runtime or {}).get("approval_xmlids", []))
    scope_rows = build_role_scope_matrix(
        constants or parse_policy_constants(),
        runtime,
    )[0]
    scope_labels_match_static = not any(
        row["label_mismatch"] == "true" for row in scope_rows
    )
    runtime_scope_labels = {
        row.get("scope_key"): row.get("name", "")
        for row in (runtime or {}).get("approval_scopes", [])
    }
    scope_labels_match_runtime = bool(runtime) and all(
        runtime_scope_labels.get(row["scope_key"])
        == row["policy_selection_label"]
        for row in scope_rows
    )
    policy_functions = [
        row
        for row in (functions or [])
        if row.get("model") == "sc.approval.policy"
        and row.get("method")
        in {
            "write",
            "search",
            "apply_user_visible_approval_templates",
        }
    ]
    source_initialization_removed = bool(constants) and (
        not constants.get("USER_VISIBLE_APPROVAL_TEMPLATES")
        and not constants.get("USER_VISIBLE_TEMPLATE_CONSTANTS_PRESENT")
        and not constants.get("APPLY_USER_VISIBLE_APPROVAL_TEMPLATES_PRESENT")
        and not policy_functions
        and not replaced_step_xmlids
    )
    installed_expected_xmlids = bool(runtime) and all(
        step.get("source_xmlid")
        and step["source_xmlid"] in runtime_xmlids
        for step in effective_steps
    )
    installed_source_step_count = sum(
        1
        for step in effective_steps
        if step.get("source_xmlid")
        and step["source_xmlid"] in runtime_xmlids
    )
    installed_without_template_markers = bool(runtime) and not any(
        row.get("template_marker")
        for row in (runtime or {}).get("policies", [])
    )
    installed_policies_active = bool(runtime) and all(
        row.get("active")
        for row in (runtime or {}).get("policies", [])
    )
    tier_exact = bool(tier_analysis) and (
        tier_analysis.get("expected_count") == tier_analysis.get("runtime_count")
        and tier_analysis.get("matched_count") == tier_analysis.get("expected_count")
        and not tier_analysis.get("mismatches")
        and not tier_analysis.get("missing_step_links")
        and not tier_analysis.get("duplicate_step_links")
        and not tier_analysis.get("inactive_orphans")
        and not tier_analysis.get("unexpected_active_definitions")
    )
    initialization_closed = (
        source_initialization_removed
        and installed_expected_xmlids
        and installed_without_template_markers
        and installed_policies_active
        and int(runtime_summary.get("policy_count") or 0) == len(policies)
        and int(runtime_summary.get("step_count") or 0) == len(effective_steps)
        and int(runtime_summary.get("xmlidless_approval_steps") or 0) == 0
        and tier_exact
    )
    scope_labels_closed = scope_labels_match_static and scope_labels_match_runtime
    overwrite_removed = bool(constants) and not policy_functions
    purchase_role_has_source = PURCHASE_APPROVAL_ROLE_CODE in role_scopes.get(
        PURCHASE_APPROVAL_SCOPE_KEY,
        [],
    )
    purchase_role_runtime_verified = _purchase_manager_runtime_verified(runtime)
    purchase_role_source_closed = (
        purchase_role_has_source and purchase_role_runtime_verified
    )
    reviewer_guard_closed = _reviewer_guard_runtime_verified(runtime)
    in_flight_definition_closed = _in_flight_definition_runtime_verified(runtime)
    company_scoped_reviewers_closed = (
        _company_scoped_reviewers_runtime_verified(runtime)
    )
    self_approval_closed = _self_approval_runtime_verified(runtime)
    project_owner_approval_closed = (
        _project_owner_approval_runtime_verified(runtime)
    )
    consecutive_same_group_closed = (
        _consecutive_same_group_runtime_verified(runtime)
    )
    consecutive_reviewer_dedupe_closed = (
        _consecutive_reviewer_dedupe_runtime_verified(runtime)
    )
    unified_variation_approval_closed = (
        _unified_variation_approval_runtime_verified(runtime)
    )
    gaps = [
        {
            "gap_id": "G-001",
            "priority": "P1",
            "status": "CLOSED" if purchase_role_source_closed else "GAP",
            "title": "采购审批岗位无标准企业角色承接",
            "impacted_business": "purchase.order",
            "observed_behavior": (
                "purchase_manager 标准角色在安装公司 "
                f"#{runtime.get('environment_company_id')} 中已启用，"
                "物化角色版本绑定 group_sc_cap_purchase_manager，"
                "并声明 purchase.approve"
                if purchase_role_source_closed
                else "采购审批岗位已由源码标准角色声明承接，但当前安装后物化角色证据尚不完整"
            ),
            "source_evidence": "docs/audit/init_data_04b/role_authority_matrix.json|"
            + policy
            + f":{_line_at(POLICY_MODEL, '\"purchase_manager\"')}|"
            + _relative(RUNTIME_EVIDENCE),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C-02B standard purchase manager role"
                if purchase_role_source_closed
                else "INIT-DATA-04C-02B purchase manager role design"
            ),
        },
        {
            "gap_id": "G-002",
            "priority": "P1",
            "status": "CLOSED" if consecutive_same_group_closed else "GAP",
            "title": "合同模板连续步骤共享同一执行组",
            "impacted_business": "construction.contract,sc.general.contract",
            "observed_behavior": (
                "consecutive active steps with the same approval group and amount domain "
                "share one Tier Definition and one approval review; without in-flight "
                "reviews, changing the group or amount domain, disabling, reordering or "
                "deleting a step preserves the remaining step's active definition; repeated "
                "sync is stable; live reviews retain the original definition semantics"
                if consecutive_same_group_closed
                else "current source reconciles equivalent adjacent steps and isolates "
                "differing semantics, but the complete no-in-flight and in-flight runtime "
                "evidence set is not available"
            ),
            "source_evidence": (
                f"{policy}:{_line_at(POLICY_MODEL, 'def sync_tier_definitions')}|"
                f"{policy}:{_line_at(POLICY_MODEL, 'def _tier_definition_vals')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C equivalent consecutive-step coalescing"
                if consecutive_same_group_closed
                else "INIT-DATA-04C-02 approval chain design"
            ),
        },
        {
            "gap_id": "G-003",
            "priority": "P1",
            "status": "CLOSED" if project_owner_approval_closed else "GAP",
            "title": "项目负责人审批资格未绑定当前项目负责人",
            "impacted_business": "project_manager approval steps",
            "observed_behavior": (
                "project_manager steps select only the current project.user_id when "
                "that owner is an eligible active member of the qualification group; "
                "other managers and unowned projects fail closed; changing the project "
                "owner during approval blocks the former assignee without substituting "
                "the new owner"
                if project_owner_approval_closed
                else "current source restricts project_manager assignment to the current "
                "qualified project owner, but complete installed runtime evidence is unavailable"
            ),
            "source_evidence": (
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def _current_project')}|"
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def _group_reviewers')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C current-project-owner binding"
                if project_owner_approval_closed
                else "INIT-DATA-04C-02 dynamic approval identity design"
            ),
        },
        {
            "gap_id": "G-004",
            "priority": "P1",
            "status": "CLOSED" if reviewer_guard_closed else "GAP",
            "title": "有效审批组为空时仍可生成无法办理的审批实例",
            "impacted_business": "all enabled approval policies",
            "observed_behavior": (
                "tier.validation rejects a matching group step with no active reviewer "
                "before tier.review creation; isolated runtime evidence verifies rejection, "
                "active-reviewer acceptance and rollback"
                if reviewer_guard_closed
                else "current source rejects empty or currently ineligible reviewer sets "
                "before a new unreviewable task can be created, but complete installed "
                "runtime evidence is unavailable"
            ),
            "source_evidence": (
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def _prepare_tier_review_vals')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C approval reviewer guard"
                if reviewer_guard_closed
                else "INIT-DATA-04C-03 configuration validation"
            ),
        },
        {
            "gap_id": "G-005",
            "priority": "P1",
            "status": "CLOSED" if in_flight_definition_closed else "GAP",
            "title": "审批规则同步会原地修改进行中审批所用的 Tier Definition",
            "impacted_business": "all pending tier.review records after configuration change",
            "observed_behavior": (
                "sync creates and links a new definition revision when a live review exists; "
                "the old definition's reviewer, domain and callback semantics remain "
                "unchanged; a definition still used by an unchanged step remains active, "
                "while one no longer used by any current step is removed from future matching"
                if in_flight_definition_closed
                else "current source creates a new definition revision when a live review's "
                "original semantics would otherwise change, but complete installed runtime "
                "evidence is unavailable"
            ),
            "source_evidence": (
                f"{policy}:{_line_at(POLICY_MODEL, 'def _tier_definition_semantics_changed')}|"
                f"{policy}:{_line_at(POLICY_MODEL, 'TierDefinition.create(vals)')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'reviewer_group_id = fields.Many2one')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C approval in-flight definition revision"
                if in_flight_definition_closed
                else "INIT-DATA-04C-02 runtime snapshot design"
            ),
        },
        {
            "gap_id": "G-006",
            "priority": "P2",
            "status": "CLOSED" if initialization_closed else "GAP",
            "title": "审批策略步骤存在重复初始化来源",
            "impacted_business": (
                ",".join(
                    row["code"] for row in policies if row["template_replacement"]
                )
                or "approval policy initialization"
            ),
            "observed_behavior": (
                (
                    "Python templates are absent, the Python initializer is absent, XML policy "
                    f"functions={len(policy_functions)}, replaced XMLIDs={len(replaced_step_xmlids)}, "
                    f"installed XMLID steps={installed_source_step_count}, "
                    f"xmlidless steps={runtime_summary.get('xmlidless_approval_steps', 'not captured')}; "
                    f"Tier Definition exact match={bool(tier_exact)}"
                    if initialization_closed
                    else "current XML source and generated Tier Definition code are present, "
                    "but installed reconciliation is incomplete: "
                    f"XML policy functions={len(policy_functions)}, "
                    f"replaced XMLIDs={len(replaced_step_xmlids)}, "
                    f"installed XMLID steps={installed_source_step_count}, "
                    f"xmlidless steps={runtime_summary.get('xmlidless_approval_steps', 'not captured')}, "
                    f"Tier Definition exact match={bool(tier_exact)}"
                )
            ),
            "source_evidence": (
                f"addons/smart_construction_core/data/approval_policy_seed.xml|"
                "addons/smart_construction_core/data/approval_policy_tier_sync.xml|"
                f"{policy}"
            ),
            "recommendation_owner": (
                "closed by INIT-DATA-04C-02A: XML initialization is the sole first-install source"
                if initialization_closed
                else "INIT-DATA-04C-02A initialization authority"
            ),
        },
        {
            "gap_id": "G-007",
            "priority": "P2",
            "status": "CLOSED" if unified_variation_approval_closed else "GAP",
            "title": "两项企业业务审批未接入统一审批规则",
            "impacted_business": (
                "sc.site.variation,sc.contract.change"
                if unified_variation_approval_closed
                else ",".join(direct_business_models) or "none detected"
            ),
            "observed_behavior": (
                "both models inherit tier.validation, support unified policy configuration "
                "and execute approval callbacks; no-policy direct handling remains available"
                if unified_variation_approval_closed
                else "current source routes contract changes and site variations through "
                "sc.approval.policy and tier.validation while preserving no-policy direct "
                "handling, but complete installed chain evidence is unavailable"
            ),
            "source_evidence": (
                "addons/smart_construction_core/models/support/variation_change.py:"
                f"{_line_at(ROOT / 'addons/smart_construction_core/models/support/variation_change.py', 'def action_on_tier_approved')}|"
                "addons/smart_construction_core/models/support/approval_policy.py:"
                f"{_line_at(POLICY_MODEL, 'sc.contract.change')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C unified variation approval coverage"
                if unified_variation_approval_closed
                else "INIT-DATA-04C-02 approval coverage design"
            ),
        },
        {
            "gap_id": "G-008",
            "priority": "P2",
            "status": "CLOSED" if consecutive_reviewer_dedupe_closed else "GAP",
            "title": "连续步骤未去重同一审批人",
            "impacted_business": "multi-step policies",
            "observed_behavior": (
                "each adjacent review excludes reviewers already assigned to the "
                "immediately preceding step; exhaustion fails before review creation"
                if consecutive_reviewer_dedupe_closed
                else "current source excludes reviewers already assigned to the immediately "
                "preceding step and fails closed when exhausted, but complete installed "
                "runtime evidence is unavailable"
            ),
            "source_evidence": (
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def request_validation')}|"
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'previous_reviews =')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C adjacent-review reviewer de-duplication"
                if consecutive_reviewer_dedupe_closed
                else "INIT-DATA-04C-02 chain simplicity design"
            ),
        },
        {
            "gap_id": "G-009",
            "priority": "P2",
            "status": "CLOSED" if self_approval_closed else "GAP",
            "title": "未禁止申请人审批本人单据",
            "impacted_business": "all unified policies",
            "observed_behavior": (
                "the requester is excluded from reviewer_ids; self-only groups fail "
                "before creation and direct approve/reject calls are denied"
                if self_approval_closed
                else "current source excludes the requester from assignment and denies self "
                "approve/reject, but complete installed runtime evidence is unavailable"
            ),
            "source_evidence": (
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def _assert_not_self_approver')}|"
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'if self.requested_by')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C segregation-of-duty guard"
                if self_approval_closed
                else "INIT-DATA-04C-02 segregation-of-duty design"
            ),
        },
        {
            "gap_id": "G-010",
            "priority": "P2",
            "status": (
                "CLOSED" if company_scoped_reviewers_closed else "STATIC_ONLY"
            ),
            "title": "审批人组本身不按公司过滤",
            "impacted_business": "multi-company organizations",
            "observed_behavior": (
                "tier.review and the pre-creation guard keep only enabled users "
                "allowed in the record company; two-way isolated runtime evidence "
                "excludes cross-company group members"
                if company_scoped_reviewers_closed
                else "current source filters reviewer assignment and later decisions by the "
                "record company, but the complete two-way installed runtime evidence is unavailable"
            ),
            "source_evidence": (
                f"{_relative(REVIEWER_GUARD_MODEL)}:"
                f"{_line_at(REVIEWER_GUARD_MODEL, 'def _company_scoped_reviewers')}|"
                f"{_relative(OCA_TIER_REVIEW)}:{_line_at(OCA_TIER_REVIEW, 'def _get_reviewers')}"
            ),
            "recommendation_owner": (
                "CLOSED by INIT-DATA-04C company-scoped approval reviewers"
                if company_scoped_reviewers_closed
                else "INIT-DATA-04C-02 company-scope design"
            ),
        },
        {
            "gap_id": "G-011",
            "priority": "P2",
            "status": "CLOSED" if scope_labels_closed else "GAP",
            "title": "业务配置审批岗位的配置页显示名称与岗位真实名称不一致",
            "impacted_business": "business_admin approval position",
            "observed_behavior": (
                "approval scope seed labels and policy selection labels are reconciled; "
                f"static mismatch count={sum(1 for row in scope_rows if row['label_mismatch'] == 'true')}, "
                f"installed scope label match={scope_labels_match_runtime}"
            ),
            "source_evidence": (
                "addons/smart_construction_core/data/approval_scope_seed.xml:"
                f"{_line_at(SCOPE_SEED, 'configuration_approver')}|"
                f"{policy}:{_line_at(POLICY_MODEL, 'APPROVAL_SCOPE_LABELS')}"
            ),
            "recommendation_owner": (
                "closed by INIT-DATA-04C-02A: display labels distinguish approval qualification from business roles"
                if scope_labels_closed
                else "INIT-DATA-04C-02 approval-position language design"
            ),
        },
        {
            "gap_id": "G-012",
            "priority": "P2",
            "status": "CLOSED" if overwrite_removed else "GAP",
            "title": "升级时嵌套 XML function 会再次覆盖一般合同审批规则名称",
            "impacted_business": "sc.general.contract approval policy",
            "observed_behavior": (
                f"approval_policy_seed.xml is noupdate first-install data and contains "
                f"{len(policy_functions)} root-level policy functions"
            ),
            "source_evidence": "addons/smart_construction_core/data/approval_policy_seed.xml",
            "recommendation_owner": (
                "closed by INIT-DATA-04C-02A: names are direct first-install XML fields"
                if overwrite_removed
                else "INIT-DATA-04C-02A initialization authority"
            ),
        },
    ]
    return gaps


def _status_legend() -> dict[str, str]:
    return {
        "VERIFIED": "已由本次隔离安装后的数据库回读确认。",
        "STATIC_ONLY": "由当前源码、XML、角色矩阵或既有测试实现确认，本批未重新运行业务行为。",
        "NOT_VERIFIED": "源码可见实现意图，但本批没有足够证据确认运行结果。",
        "GAP": "已确认的配置、权限、生命周期或初始化缺口，本批只登记不修复。",
        "CLOSED": "已由当前源码事实及对应安装回读对账关闭，作用范围仅限该登记缺口。",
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
    constants: dict[str, Any] | None = None,
    server_action_mapping: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    constants = constants or {}
    server_action_mapping = server_action_mapping or {}
    if not runtime:
        return {
            "expected_count": len(effective_steps),
            "expected_active_count": sum(
                1
                for policy in policies
                for _step in [
                    row
                    for row in effective_steps
                    if row["policy_code"] == policy["code"]
                ]
                if policy["effective_approval_required"]
                and policy["effective_mode"] != "none"
            ),
            "runtime_count": 0,
            "runtime_active_count": 0,
            "matched_count": 0,
            "field_mismatch_count": 0,
            "step_checks": [],
            "missing_step_links": [],
            "duplicate_step_links": [],
            "inactive_orphans": [],
            "unexpected_active_definitions": [],
            "orphan_status": "NOT_VERIFIED",
            "verification_status": "STATIC_ONLY",
        }

    def canonical_domain(value: Any) -> Any:
        if isinstance(value, str):
            try:
                value = ast.literal_eval(value)
            except (SyntaxError, ValueError):
                return value
        if not isinstance(value, (list, tuple)):
            return value
        result = []
        for row in value:
            if isinstance(row, (list, tuple)):
                result.append(
                    tuple(
                        round(item, 8) if isinstance(item, float) else item
                        for item in row
                    )
                )
            else:
                result.append(row)
        return result

    runtime_definitions = [
        dict(row) for row in runtime.get("tier_definitions", [])
    ]
    definitions_by_id = {
        int(row.get("id") or 0): row
        for row in runtime_definitions
        if int(row.get("id") or 0) > 0
    }
    environment_company_id = int(runtime.get("environment_company_id") or 0)
    amount_fields = constants.get("AMOUNT_CONDITION_FIELDS") or {}
    expected: list[dict[str, Any]] = []
    for policy in runtime.get("policies", []):
        target_model = str(policy.get("target_model") or "")
        amount_field = str(amount_fields.get(target_model) or "")
        approve_xmlid, reject_xmlid = server_action_mapping.get(
            target_model, [None, None]
        )
        for position, step in enumerate(policy.get("steps") or [], start=1):
            amount_min = step.get("amount_min") or 0
            amount_max = step.get("amount_max") or 0
            domain = []
            if amount_field and amount_min:
                domain.append((amount_field, ">=", amount_min))
            if amount_field and amount_max:
                domain.append((amount_field, "<=", amount_max))
            expected.append(
                {
                    "policy_code": policy.get("code", ""),
                    "step_id": int(step.get("id") or 0),
                    "step_name": step.get("name", ""),
                    "tier_definition_id": int(
                        step.get("tier_definition_id") or 0
                    ),
                    "name": f"{policy.get('name', '')} - {step.get('name', '')}",
                    "model": target_model,
                    "company_id": int(
                        policy.get("company_id") or environment_company_id
                    ),
                    "active": bool(
                        policy.get("active")
                        and policy.get("approval_required")
                        and policy.get("mode") != "none"
                        and step.get("active")
                    ),
                    "sequence": -position,
                    "approve_sequence": policy.get("mode") == "linear",
                    "review_type": "group",
                    "reviewer_group_xmlid": step.get(
                        "approve_group_xmlid", ""
                    ),
                    "definition_type": "domain",
                    "definition_domain": domain,
                    "server_action_xmlid": approve_xmlid or "",
                    "rejected_server_action_xmlid": reject_xmlid or "",
                }
            )

    compare_fields = (
        "name",
        "model",
        "company_id",
        "active",
        "sequence",
        "approve_sequence",
        "review_type",
        "reviewer_group_xmlid",
        "definition_type",
        "definition_domain",
        "server_action_xmlid",
        "rejected_server_action_xmlid",
    )
    step_checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []
    missing_step_links: list[dict[str, Any]] = []
    link_counts: dict[int, int] = {}
    for expectation in expected:
        definition_id = expectation["tier_definition_id"]
        if definition_id > 0:
            link_counts[definition_id] = link_counts.get(definition_id, 0) + 1
        if definition_id <= 0:
            issue = {
                "policy_code": expectation["policy_code"],
                "step_id": expectation["step_id"],
                "step_name": expectation["step_name"],
                "reason": "step has no tier_definition_id",
            }
            missing_step_links.append(issue)
            step_checks.append(
                {
                    "policy_code": expectation["policy_code"],
                    "step_id": expectation["step_id"],
                    "step_name": expectation["step_name"],
                    "tier_definition_id": definition_id,
                    "matched": False,
                    "mismatches": [issue],
                }
            )
            continue
        definition = definitions_by_id.get(definition_id)
        step_mismatches: list[dict[str, Any]] = []
        if definition is None:
            step_mismatches.append(
                {
                    "field": "tier_definition_id",
                    "expected": definition_id,
                    "actual": None,
                }
            )
        else:
            for field_name in compare_fields:
                expected_value = expectation[field_name]
                actual_value = definition.get(field_name)
                if field_name == "definition_domain":
                    comparable_expected = canonical_domain(expected_value)
                    comparable_actual = canonical_domain(actual_value)
                elif field_name in {
                    "active",
                    "approve_sequence",
                }:
                    comparable_expected = bool(expected_value)
                    comparable_actual = bool(actual_value)
                elif field_name in {"company_id", "sequence"}:
                    comparable_expected = int(expected_value or 0)
                    comparable_actual = int(actual_value or 0)
                else:
                    comparable_expected = str(expected_value or "")
                    comparable_actual = str(actual_value or "")
                if comparable_expected != comparable_actual:
                    step_mismatches.append(
                        {
                            "field": field_name,
                            "expected": comparable_expected,
                            "actual": comparable_actual,
                        }
                    )
        for mismatch in step_mismatches:
            mismatches.append(
                {
                    "policy_code": expectation["policy_code"],
                    "step_id": expectation["step_id"],
                    "step_name": expectation["step_name"],
                    "tier_definition_id": definition_id,
                    **mismatch,
                }
            )
        step_checks.append(
            {
                "policy_code": expectation["policy_code"],
                "step_id": expectation["step_id"],
                "step_name": expectation["step_name"],
                "tier_definition_id": definition_id,
                "matched": not step_mismatches,
                "mismatches": step_mismatches,
            }
        )

    duplicate_step_links = [
        {"tier_definition_id": definition_id, "step_count": count}
        for definition_id, count in sorted(link_counts.items())
        if count > 1
    ]
    referenced_ids = set(link_counts)
    inactive_orphans = [
        row
        for definition_id, row in definitions_by_id.items()
        if definition_id not in referenced_ids and not row.get("active")
    ]
    unexpected_active = [
        row
        for definition_id, row in definitions_by_id.items()
        if definition_id not in referenced_ids and row.get("active")
    ]
    matched = sum(1 for row in step_checks if row["matched"])
    exact_match = (
        len(step_checks) == len(expected)
        and matched == len(expected)
        and not mismatches
        and not missing_step_links
        and not duplicate_step_links
        and not unexpected_active
    )
    return {
        "expected_count": len(expected),
        "expected_active_count": sum(1 for row in expected if row["active"]),
        "runtime_count": len(runtime_definitions),
        "runtime_active_count": sum(
            1 for row in runtime_definitions if row.get("active")
        ),
        "matched_count": matched,
        "field_mismatch_count": len(mismatches),
        "mismatches": mismatches,
        "step_checks": step_checks,
        "missing_step_links": missing_step_links,
        "duplicate_step_links": duplicate_step_links,
        "inactive_orphans": inactive_orphans,
        "unexpected_active_definitions": unexpected_active,
        "orphan_status": "GAP" if inactive_orphans or unexpected_active else "NONE",
        "verification_status": (
            "VERIFIED"
            if exact_match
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
    runtime_behavior = build_runtime_behavior(runtime)
    configuration = build_configuration_surface(constants, runtime)
    configuration_usability = build_configuration_usability_audit(
        constants,
        runtime,
        role_rows,
        policies,
        effective_steps,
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
    tier_analysis = analyze_tier_definitions(
        policies,
        effective_steps,
        runtime,
        constants,
        server_actions["mapping"],
    )
    gaps = build_gap_register(
        policies,
        effective_steps,
        replaced_xmlids,
        role_scopes,
        business,
        runtime,
        constants=constants,
        functions=functions,
        tier_analysis=tier_analysis,
    )
    execution = build_execution_closure(business, gaps)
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
    disabled_policy_count = sum(
        1 for row in policies if not row["effective_approval_required"]
    )
    mode_none_policy_count = sum(
        1 for row in policies if row["effective_mode"] == "none"
    )
    single_suggested_step_policy_count = sum(
        1
        for policy_row in policies
        if sum(
            1
            for step in effective_steps
            if step["policy_code"] == policy_row["code"]
        )
        == 1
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
    unified_business = [
        row for row in business if row["tier_enabled"] == "true"
    ]
    unresolved_lifecycle = [
        row["model"]
        for row in unified_business
        if row["lifecycle_verification_status"] != "STATIC_ONLY"
    ]
    professional_control_coverage = [
        {
            "model": row["model"],
            "business_name": row["business_name"],
            "business_domain": row["business_domain"],
            "semantics": row["semantics"],
            "execution_method": row["execution_method"],
            "execution_state": row["execution_state"],
            "terminal_state": row["terminal_state"],
            "lifecycle_verification_status": row[
                "lifecycle_verification_status"
            ],
            "evidence": row["evidence"],
        }
        for row in business
        if row["model"] in PROFESSIONAL_CONTROL_MODELS
    ]
    lifecycle_field_definitions = {
        "submit_state": "调用 _start_submission_review 后，单据进入审批等待时的业务状态字段值；未改状态时记录调用前允许状态。",
        "review_state": "审批实例自身状态，包括 validation_status 与 tier.review.status；不等同于业务单据状态。",
        "approved_state": "审批通过回调或 tier.validation 的 _state_to 确认后的业务状态。",
        "rejected_state": "审批驳回回调写入的业务状态；回调只写原因而不改业务状态时明确为 state_unchanged_by_review。",
        "execution_state": "审批之后由专业执行/确认方法产生的状态；与审批通过状态分开记录。",
        "terminal_state": "明确的完成、关闭或过账等终态；没有明确终态时标记 NOT_DEFINED。",
        "no_policy_state": "_start_submission_review 返回 false 时，源码所走无审批分支的目标状态。",
    }
    standard_role_count = len(
        json.loads(ROLE_MATRIX.read_text(encoding="utf-8"))["candidate_roles"]
    )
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
        "seed_policies_disabled": disabled_policy_count,
        "seed_policies_mode_none": mode_none_policy_count,
        "seed_policies_with_one_suggested_step": single_suggested_step_policy_count,
        "effective_approval_steps": len(effective_steps),
        "python_template_policies": len(constants["USER_VISIBLE_APPROVAL_TEMPLATES"]),
        "python_template_constants_present": bool(
            constants.get("USER_VISIBLE_TEMPLATE_CONSTANTS_PRESENT")
        ),
        "python_template_initializer_present": bool(
            constants.get("APPLY_USER_VISIBLE_APPROVAL_TEMPLATES_PRESENT")
        ),
        "replaced_xml_step_xmlids": len(replaced_xmlids),
        "expected_xmlidless_steps": len(
            [step for step in effective_steps if not step["source_xmlid"]]
        ),
        "approval_scopes": len(role_rows),
        "standard_roles": standard_role_count,
        "unassigned_standard_scopes": missing_role_scopes,
        "duplicate_group_xmlids": shared_groups,
        "configuration_rows": len(configuration),
        "runtime_scenarios": len(runtime_behavior),
        "dynamic_reviewer_eligibility_verified": (
            _dynamic_reviewer_eligibility_runtime_verified(runtime)
        ),
        "gaps": len(gaps),
        "gaps_closed": sum(1 for gap in gaps if gap["status"] == "CLOSED"),
        "gaps_open": sum(1 for gap in gaps if gap["status"] != "CLOSED"),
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
        "unified_lifecycle_models": len(unified_business),
        "unified_lifecycle_resolved": len(unified_business)
        - len(unresolved_lifecycle),
        "unified_lifecycle_not_verified": len(unresolved_lifecycle),
        "unified_lifecycle_not_verified_models": unresolved_lifecycle,
        "professional_control_models": len(professional_control_coverage),
        "cost_management_control_models": sum(
            1
            for row in professional_control_coverage
            if row["business_domain"] == "成本管理"
        ),
        "accounting_posting_models": sum(
            1
            for row in professional_control_coverage
            if row["business_domain"] == "会计账务"
        ),
        "tier_definition_exact_match_steps": tier_analysis["matched_count"],
        "tier_definition_field_mismatches": tier_analysis[
            "field_mismatch_count"
        ],
        "tier_definition_missing_step_links": len(
            tier_analysis["missing_step_links"]
        ),
        "tier_definition_duplicate_step_links": len(
            tier_analysis["duplicate_step_links"]
        ),
        "tier_definition_unexpected_active": len(
            tier_analysis["unexpected_active_definitions"]
        ),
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
        "configuration_usability": configuration_usability,
        "execution_closure": execution,
        "lifecycle_field_definitions": lifecycle_field_definitions,
        "professional_control_coverage": professional_control_coverage,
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
        "configuration_usability": configuration_usability,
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
        "submit_state",
        "review_state",
        "approved_state",
        "rejected_state",
        "execution_state",
        "terminal_state",
        "no_policy_state",
        "lifecycle_verification_status",
        "lifecycle_notes",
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
    "approval_configuration_capability_matrix.csv": [
        "capability_id",
        "capability",
        "support_status",
        "current_behavior",
        "installed_fact",
        "runtime_enforcement",
        "configuration_feedback",
        "verification_status",
        "gap_id",
        "evidence",
    ],
    "approval_configuration_gap_register.csv": [
        "gap_id",
        "priority",
        "status",
        "capability",
        "current_gap",
        "required_behavior",
        "owner_target",
        "evidence",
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
    gaps_by_id = {gap["gap_id"]: gap for gap in gaps}
    lines = [
        "# INIT-DATA-04C 企业标准审批事实审计报告（03R 更新）",
        "",
        "## 1. 结论摘要",
        "",
        f"本批共盘点 **{summary['business_models']}** 个含审批、专业控制或办理信号的自研业务记录模型，其中 "
        f"**{summary['business_models_with_unified_tier']}** 个显式接入 `tier.validation`，"
        f"**{summary['business_models_outside_unified_tier_with_approval_signal']}** 个存在审批/确认/状态办理方法但未通过统一审批策略执行。",
        "",
        f"XML 声明 **{summary['seed_policies']}** 条审批策略，其中默认启用 "
        f"**{summary['seed_policies_requiring_approval']}** 条、关闭 "
        f"**{summary['seed_policies_disabled']}** 条；`mode=none` 为 "
        f"**{summary['seed_policies_mode_none']}** 条，保留恰好一个建议步骤的策略为 "
        f"**{summary['seed_policies_with_one_suggested_step']}** 条，当前有效源步骤共 "
        f"**{summary['effective_approval_steps']}** 条。",
        "",
        f"Python 用户可见审批模板为 **{summary['python_template_policies']}** 套，"
        f"模板常量存在=`{str(summary['python_template_constants_present']).lower()}`，"
        f"首次安装替换函数存在=`{str(summary['python_template_initializer_present']).lower()}`；"
        f"被替换删除的 XML 源步骤 **{summary['replaced_xml_step_xmlids']}** 条，"
        f"预计无 XMLID 步骤 **{summary['expected_xmlidless_steps']}** 条。",
        "",
        f"本次运行态状态：**{runtime_status}**。隔离安装统计为策略 "
        f"`{runtime_summary.get('policy_count', 'not_run')}`、步骤 "
        f"`{runtime_summary.get('step_count', 'not_run')}`、无 XMLID 步骤 "
        f"`{runtime_summary.get('xmlidless_approval_steps', 'not_run')}`、"
        f"Tier Definition `{runtime_summary.get('tier_definition_count', 'not_run')}`、"
        f"初始审批实例 `{runtime_summary.get('initial_approval_instance_count', 'not_run')}`；"
        f"清理状态 `{runtime.get('cleanup', 'not_run') if runtime else 'not_run'}`。",
        "",
        (
            f"按当前 {summary['effective_approval_steps']} 条有效步骤应映射 "
            f"{tier_analysis['expected_count']} 条 Tier Definition；"
            f"运行态实际存在 {tier_analysis['runtime_count']} 条，其中 "
            f"{tier_analysis['matched_count']} 条与当前步骤全字段匹配、"
            f"字段差异 {tier_analysis['field_mismatch_count']} 项、"
            f"步骤缺少真实定义链接 {len(tier_analysis['missing_step_links'])} 条、"
            f"重复链接 {len(tier_analysis['duplicate_step_links'])} 条、"
            f"异常启用定义 {len(tier_analysis['unexpected_active_definitions'])} 条、"
            f"{len(tier_analysis['inactive_orphans'])} 条为已停用孤儿定义，"
            f"启用 {tier_analysis['runtime_active_count']} 条。"
            if runtime
            else "当前未附运行态 Tier Definition 对账。"
        ),
        "",
        (
            f"{summary['unified_lifecycle_models']} 个统一审批模型的生命周期字段已全部完成源码提取："
            f"**{summary['unified_lifecycle_resolved']}** 个为 `STATIC_ONLY`，"
            f"**{summary['unified_lifecycle_not_verified']}** 个为 `NOT_VERIFIED`。"
            "提交、审批实例、审批通过、驳回、专业执行、终态和无规则直接推进已分列，不再合并为一个历史状态集合。"
        ),
        "",
        (
            f"成本管理和会计账务补充识别 **{summary['professional_control_models']}** 个专业控制/执行路径："
            f"成本管理 {summary['cost_management_control_models']} 个，"
            f"会计账务 {summary['accounting_posting_models']} 个。"
            "它们均不冒充业务审批；是否纳入统一审批留给后续产品裁定。"
        ),
        "",
        (
            f"隔离标准安装后，{summary['fresh_install_empty_approval_scopes']} 个审批岗位均没有有效用户，"
            f"已有人选的岗位为 {summary['fresh_install_populated_approval_scopes']} 个。"
            "这意味着模块安装本身不提供审批人员，必须先完成企业人员与系统角色授权；"
            "规则草稿可以保存；规则启用后，没有当前有效原审批人的提交或办理会"
            "明确失败关闭，不生成新审批实例，也不修改已有业务事实。"
            if runtime
            else "标准安装中的审批岗位人员数未采集。"
        ),
        "",
        f"问题登记结果：当前关闭 **{summary['gaps_closed']}** 项，仍开放 "
        f"**{summary['gaps_open']}** 项。状态从统一缺口登记和当前安装回读共同派生，"
        "不按单次批次手写结论。",
        "",
        "### 四个优先问题的直接回答",
        "",
        (
            "1. **采购审批岗位已有唯一标准角色来源。** 安装后的 "
            f"{summary['standard_roles']} 个标准企业角色中，`purchase_manager` "
            "绑定既有采购审核能力组；采购经办和物资主管不因此获得采购审核资格。"
            if gaps_by_id["G-001"]["status"] == "CLOSED"
            else "1. **采购审批岗位来源尚待安装证据收口。** 当前标准角色声明已存在，但安装后物化角色证据尚不完整。"
        ),
        "2. **合同岗位映射相同但不再形成重复审批层。** `contract_user` 与 `operation_user` 仍映射到同一个能力组；相邻且审批组、金额条件相同的启用步骤共享一个定义和一层审批，任一条件不同则保持独立定义。",
        (
            "3. **项目负责人审批已绑定当前项目负责人并持续复核。** "
            "`project_manager` 步骤只分配给当前 `project.user_id`，且该负责人必须仍是"
            "资格组内启用、归属当前公司的成员；审批期间负责人变化时，原审批人失去办理资格，"
            "系统不会自动替换为新负责人。"
            if gaps_by_id["G-003"]["status"] == "CLOSED"
            else "3. **项目负责人审批绑定尚待当前运行证据收口。** 源码已限制到当前合格负责人，但完整安装回读尚不完整。"
        ),
        (
            "4. **初始化重复来源已关闭。** XML 是唯一首次安装来源，Python 模板和替换函数均已移除；"
            "安装后步骤 XMLID、Tier Definition 与清理结果逐项匹配。"
            if gaps_by_id["G-006"]["status"] == "CLOSED"
            else "4. **初始化重复来源仍未关闭。** 当前来源对账显示重复生产或安装结果不一致，详见 G-006。"
        ),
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
            "- `专业校验与版本发布`：成本计划校验、发布和调整版本；`版本控制`包括预算版本切换与归档；`成本期间控制`锁定/解锁成本期间。",
            "- `会计过账`：自研 `account.move` 扩展调用原生 `action_post` 后写入项目成本事实，不等同于企业业务审批。",
            f"- `平台发布/运维审批`：平台维护、发布快照，不进入企业 {summary['standard_roles']} 角色目录。",
            "",
            f"当前检测到未接入统一规则且含直接业务审批动作的模型："
            + (", ".join(f"`{item}`" for item in direct_models) or "无")
            + "。",
            "",
            "另有 `sc.workflow.instance` 历史流程引擎实现，但运行入口要求 "
            "`allow_legacy_workflow_runtime`，默认关闭；本批不把它计作现行业务审批。",
            "",
            "### 3.1 生命周期状态口径",
            "",
            "| 字段 | 含义 |",
            "|---|---|",
        ]
    )
    for field_name, explanation in payload["matrix"][
        "lifecycle_field_definitions"
    ].items():
        lines.append(f"| `{field_name}` | {explanation} |")
    lines.extend(
        [
            "",
            "字段中的逗号分隔值表示多个源码入口或分支均可产生该结果，不表示一次办理依次经过全部列出的状态；"
            "无法从当前方法边界证明的分支不会合并进审批通过状态。",
        ]
    )
    business_by_model = {row["model"]: row for row in business}
    lifecycle_examples = [
        business_by_model[model]
        for model in (
            "construction.contract",
            "payment.request",
            "project.material.plan",
            "project.task",
            "sc.settlement.order",
            "sc.material.settlement",
        )
        if model in business_by_model
    ]
    lines.extend(
        [
            "",
            "评审指出的六个歧义样例已按源码拆分如下：",
            "",
            "| 模型 | 提交 | 审批通过 | 驳回 | 专业执行 | 终态 | 无规则 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for row in lifecycle_examples:
        lines.append(
            f"| `{row['model']}` | `{row['submit_state']}` | `{row['approved_state']}` | "
            f"`{row['rejected_state']}` | `{row['execution_state']}` | "
            f"`{row['terminal_state']}` | `{row['no_policy_state']}` |"
        )
    lines.extend(
        [
            "",
            "`review_state` 统一引用 OCA 的 `validation_status` 与 `tier.review.status` 选择值。"
            "审批回调、执行动作和终态动作各自由对应方法闭包提取；仅角色授权调整批次会在批准时同步执行，因此其 `done/failed` 同时属于审批后执行与终态。",
            "",
            "### 3.2 成本、预算、期间及会计过账",
            "",
            "| 模型 | 业务分类 | 专业执行方法 | 执行结果状态 | 说明 |",
            "|---|---|---|---|---|",
        ]
    )
    for row in payload["matrix"]["professional_control_coverage"]:
        lines.append(
            f"| `{row['model']}` | {row['semantics']} | "
            f"`{row['execution_method']}` | `{row['execution_state']}` | "
            f"`{row['lifecycle_verification_status']}` |"
        )
    lines.extend(
        [
            "",
            "成本计划发布同时归档旧版本并生成新发布版本，成本期间通过 `locked` 布尔值控制，预算通过 `is_active` 管理生效版本；"
            "`account.move` 的自研覆盖调用原生 `super().action_post()` 后同步项目成本事实。"
            "这些路径均是专业执行事实，不因审计纳入而自动变成审批业务。",
            "",
            "## 4. 初始化来源与 04C-02A 收敛结果",
            "",
            (
                f"当前检测到 {len(template_codes)} 套 Python 用户可见模板"
                + (
                    "：" + ", ".join(f"`{code}`" for code in template_codes)
                    if template_codes
                    else "，首次安装替换函数存在="
                    + str(summary["python_template_initializer_present"]).lower()
                )
                + "。"
            ),
            "",
            "当前首次安装顺序与目标事实如下：",
            "",
            "```text",
            "approval_policy_seed.xml（noupdate=1）",
            f"  -> 创建 {summary['seed_policies']} 条策略和 {summary['effective_approval_steps']} 条带 XMLID 的建议步骤",
            "approval_policy_tier_sync.xml（noupdate=0）",
            "  -> sync_all_tier_definitions()",
            f"     -> 为 {tier_analysis['expected_count']} 条步骤维护生成定义；默认启用 {tier_analysis['expected_active_count']} 条",
            "升级时",
            "  -> noupdate 策略与步骤种子不重播、不补齐企业已删除的步骤",
            "  -> sync_all_tier_definitions() 仅同步现有步骤对应的 Tier Definition",
            "```",
            "",
            f"G-006 当前状态为 `{gaps_by_id['G-006']['status']}`；"
            f"G-012 当前状态为 `{gaps_by_id['G-012']['status']}`。"
            "源码与隔离回读的逐项结果见 `approval_initialization_inventory.csv` 和 `approval_runtime_evidence.json`。",
            "",
            "被替换删除的 XML 源步骤为："
            + (", ".join(f"`{item}`" for item in replaced_xmlids) or "无")
            + "。",
            "",
            "当前初始化所有权事实：",
            "",
            "- `approval_policy_seed.xml` 是策略、建议步骤和中文名称的唯一首次安装来源；",
            "- Python 用户可见模板、标记和首次安装删除重建方法均不再存在；",
            "- `approval_policy_seed.xml` 不再通过 XML function 在升级时重写企业维护的策略名称；",
            "- `approval_policy_tier_sync.xml`、组补丁及配置保存后的 `sync_*` 调用只同步生成定义，不创建或恢复策略步骤；",
            "- 策略与步骤的 `noupdate=1` 语义保留，企业删除的步骤不会因模块升级重新出现。",
            "",
            f"初始化来源扫描覆盖 {summary['csv_files_scanned']} 个非权限/非测试 CSV 文件，"
            f"发现审批初始化生产者 {summary['csv_approval_producers']} 个；"
            f"覆盖 {summary['manifest_hooks_scanned']} 个 manifest hook，"
            f"发现直接审批初始化 hook {summary['approval_hook_producers']} 个。",
            "",
            "本批检查的 G-006、G-011、G-012 状态依次为 "
            f"`{gaps_by_id['G-006']['status']}`、`{gaps_by_id['G-011']['status']}`、"
            f"`{gaps_by_id['G-012']['status']}`；审批引擎、审批岗位授权关系及仍开放的 "
            f"{summary['gaps_open']} 项缺口不随本批改变。",
            "",
            f"## 5. {summary['standard_roles']} 个标准角色与 "
            f"{summary['approval_scopes']} 个审批岗位",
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
            "其中 `business_admin` 的种子说明明确要求独立任命，不等同于业务配置管理员，因此它是保留特殊岗位而非自动标准角色。",
            (
                "`purchase_manager` 已由标准角色 `purchase_manager` 承接，且安装后"
                "物化角色的授权快照包含 `group_sc_cap_purchase_manager` 与 "
                "`purchase.approve`；采购经办和物资主管不继承该审核能力。"
                if gaps_by_id["G-001"]["status"] == "CLOSED"
                else "`purchase_manager` 尚无同时由标准角色目录和安装后物化角色证明的承接来源。"
            ),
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
            "岗位页的人数仍是全局启用在岗内部成员数，不按当前公司或具体项目资格过滤；"
            "因此它只能辅助配置，不能替代提交和办理时的当前资格裁决。草稿允许保存，"
            "启用规则若没有当前有效原审批人则明确失败关闭。",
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
            (
                f"Tier Definition 严格对账：{tier_analysis['expected_count']} 条步骤全部通过真实 `tier_definition_id` 反查；"
                "逐项比较 `tier_definition_id`、`name`、`model`、`company_id`、`active`、"
                "`sequence`、`approve_sequence`、`review_type`、`reviewer_group_xmlid`、"
                "`definition_type`、`definition_domain`、`server_action_xmlid` 与 "
                "`rejected_server_action_xmlid`，"
                f"字段差异 {tier_analysis['field_mismatch_count']}、缺少链接 {len(tier_analysis['missing_step_links'])}、"
                f"重复链接 {len(tier_analysis['duplicate_step_links'])}、异常启用定义 "
                f"{len(tier_analysis['unexpected_active_definitions'])}。"
                if runtime
                else "Tier Definition 严格对账尚未绑定安装回读。"
            ),
            "",
            (
                "本次回读写入按随机数据库名隔离的 attempt 目录；"
                f"期望数据库 `{(runtime or {}).get('database_identity', {}).get('expected_database', 'not_run')}`，"
                f"回读数据库 `{(runtime or {}).get('database', 'not_run')}`，"
                f"身份匹配 `{(runtime or {}).get('database_identity', {}).get('matched', False)}`。"
                "源码摘要只在数据库身份匹配且一次性数据库删除回读成功后绑定。"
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
            "工作台待办不是直接相信 `reviewer_group_id`：`CurrentWorkItemService` 查询原始分配快照，"
            "`authorize_review_origin` 还会检查当前记录读取 ACL、记录规则、当前公司、业务范围，"
            "并通过 `can_review` 重新裁决当前资格。失效审批人不会继续获得办理权，也不会自动出现替代人员。",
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
            "A01-A16 的每行状态独立取自当前源码和对应隔离回读：有完整运行探针的显示 "
            "`VERIFIED`，只有源码路径的显示 `STATIC_ONLY`，仍缺证明的保留 `NOT_VERIFIED`。"
            "终态幂等性等未充分覆盖的行为不会被写成通过。",
            "",
            "## 9. 问题登记",
            "",
            "| 编号 | 状态 | 优先级 | 问题 | 影响业务 |",
            "|---|---|---|---|---|",
        ]
    )
    for gap in gaps:
        lines.append(
            f"| {gap['gap_id']} | `{gap['status']}` | {gap['priority']} | "
            f"{gap['title']} | {gap['impacted_business']} |"
        )
    lines.extend(
        [
            "",
            "上表是唯一缺口状态来源；报告正文、执行闭环和岗位矩阵都从同一登记及当前运行证据派生。"
            "未取得完整运行证明的项保持开放，不以源码存在、旧回执或生成文件相互一致代替行为证明。",
        ]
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
            "| 业务领域 | 审计模型数 | 说明 |",
            "|---|---:|---|",
        ]
    )
    domain_notes = {
        "成本管理": "已纳入成本计划、成本期间和预算版本控制；属于专业校验/版本控制，不自动视为业务审批。",
        "会计账务": "已纳入 account.move 自研过账扩展；属于原生会计执行及成本事实同步，不自动视为业务审批。",
    }
    for domain in payload["matrix"]["domains"]:
        lines.append(
            f"| {domain['domain']} | {domain['model_count']} | "
            f"{domain_notes.get(domain['domain'], '已纳入业务清单。')} |"
        )
    lines.extend(
        [
            "",
            "- 本批覆盖全部自研模块中的审批政策模型、显式 Tier Validation 模型、直接审批/确认信号模型，以及标准角色矩阵、配置处理器、工作台和 OCA 审批路径。",
            "- 03R 只整改审批定义同步、动态资格裁决和审计事实一致性；不修改标准角色、ACL、"
            "默认审批策略、OCA/原生 Odoo 源码、前端运行时或 Practice。",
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
            "- `approval_configuration_capability_matrix.csv`",
            "- `approval_configuration_gap_register.csv`",
            "- `approval_configuration_usability_audit.md`",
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
        if filename == "approval_configuration_capability_matrix.csv":
            rows = payload["configuration_usability"]["capabilities"]
        elif filename == "approval_configuration_gap_register.csv":
            rows = payload["configuration_usability"]["gaps"]
        else:
            key = {
                "approval_business_inventory.csv": "business",
                "approval_initialization_inventory.csv": "initialization",
                "approval_role_scope_matrix.csv": "roles",
                "approval_runtime_behavior.csv": "runtime_behavior",
                "approval_configuration_surface.csv": "configuration",
                "approval_execution_closure.csv": "execution",
                "approval_gap_register.csv": "gaps",
            }[filename]
            rows = payload[key]
        outputs[filename] = _csv_text(rows, fields)
    outputs["approval_authority_matrix.json"] = (
        json.dumps(payload["matrix"], ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    )
    outputs["approval_authority_audit.md"] = render_report(payload, runtime)
    outputs["approval_configuration_usability_audit.md"] = (
        render_configuration_usability_report(
            payload["configuration_usability"]
        )
    )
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
    if runtime:
        database_identity = runtime.get("database_identity") or {}
        if (
            database_identity.get("matched") is not True
            or runtime.get("database")
            != database_identity.get("expected_database")
        ):
            mismatches.append("approval_runtime_evidence.json:database_identity")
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

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.smart_construction_core.services.product_default_roles import (
    load_product_default_roles,
)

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
server_action_xmlids = xmlid_map("ir.actions.server")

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
            "tier_definition_id": int(step.tier_definition_id.id or 0),
            "amount_min": float(step.amount_min or 0) if step.amount_min else 0,
            "amount_max": float(step.amount_max or 0) if step.amount_max else 0,
        })
    policies.append({
        "id": policy.id,
        "xmlid": policy_xmlids.get(policy.id, ""),
        "code": str(policy.code or ""),
        "name": str(policy.name or ""),
        "target_model": str(policy.target_model or ""),
        "company_id": int(policy.company_id.id or 0),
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

installed_role_catalog = []
for role in load_product_default_roles(env).get("roles") or []:
    installed_role_catalog.append({
        "role_code": str(role.get("role_code") or ""),
        "label": str(role.get("label") or ""),
        "enterprise_role": role.get("enterprise_role") is True,
        "group_xmlids": list(role.get("group_xmlids") or []),
        "identity_group_xmlids": list(role.get("identity_group_xmlids") or []),
        "capability_group_xmlids": list(role.get("capability_group_xmlids") or []),
        "business_capabilities": list(role.get("business_capabilities") or []),
        "approval_handling": str(role.get("approval_handling") or ""),
    })

installed_business_roles = []
for role in env["sc.business.role"].sudo().with_context(active_test=False).search(
    [("source_kind", "=", "product_default")],
    order="company_id,sequence,code,id",
):
    version = role.current_version_id
    snapshot = version.sudo().authority_snapshot if version else {}
    installed_business_roles.append({
        "code": str(role.code or ""),
        "name": str(role.name or ""),
        "company_id": int(role.company_id.id or 0),
        "state": str(role.state or ""),
        "source_kind": str(role.source_kind or ""),
        "current_version_id": int(version.id or 0),
        "capability_group_xmlids": list(
            snapshot.get("capability_group_xmlids") or []
        ),
        "business_capabilities": list(
            snapshot.get("business_capabilities") or []
        ),
        "approval_handling": str(snapshot.get("approval_handling") or ""),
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
        "company_id": int(definition.company_id.id or 0),
        "company_scoped": bool(definition.company_id),
        "active": bool(definition.active),
        "sequence": int(definition.sequence or 0),
        "review_type": str(definition.review_type or ""),
        "reviewer_group_xmlid": group_xmlid(definition.reviewer_group_id),
        "definition_type": str(definition.definition_type or ""),
        "definition_domain": str(definition.definition_domain or ""),
        "approve_sequence": bool(definition.approve_sequence),
        "server_action_id": int(definition.server_action_id.id or 0),
        "server_action_xmlid": server_action_xmlids.get(
            definition.server_action_id.id, ""
        ),
        "rejected_server_action_id": int(
            definition.rejected_server_action_id.id or 0
        ),
        "rejected_server_action_xmlid": server_action_xmlids.get(
            definition.rejected_server_action_id.id, ""
        ),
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

probe_code = "init_data_04c_reviewer_guard_runtime_probe"
probe_group = env.ref(
    "smart_construction_core.group_sc_cap_executive_approver"
).sudo()
probe_group_users_before = set(probe_group.users.ids)
probe_finance_group = env.ref(
    "smart_construction_core.group_sc_cap_finance_manager"
).sudo()
probe_finance_group_users_before = set(probe_finance_group.users.ids)
probe_project_manager_group = env.ref(
    "smart_construction_core.group_sc_cap_project_manager"
).sudo()
probe_project_manager_users_before = set(
    probe_project_manager_group.users.ids
)
review_count_before = env["tier.review"].sudo().search_count([])
tier_definition_count_before = env["tier.definition"].sudo().with_context(
    active_test=False
).search_count([])
company_count_before = env["res.company"].sudo().search_count([])
user_count_before = env["res.users"].sudo().with_context(
    active_test=False
).search_count([])
admin = env.ref("base.user_admin").sudo()
admin_company_before = admin.company_id.id or 0
admin_companies_before = set(admin.company_ids.ids)
reviewer_guard = {
    "empty_group_rejected": False,
    "empty_group_error": "",
    "empty_group_review_count": -1,
    "active_reviewer_accepted": False,
    "active_reviewer_count": 0,
    "active_reviewer_active_count": 0,
    "rollback_verified": False,
}
in_flight_definition = {
    "revision_created": False,
    "old_definition_deactivated": False,
    "new_definition_active": False,
    "old_semantics_preserved": False,
    "step_points_to_revision": False,
    "pending_review_definition_preserved": False,
    "pending_review_group_preserved": False,
    "pending_reviewer_preserved": False,
    "new_reviewer_group_changed": False,
    "new_submission_uses_revision": False,
    "rollback_verified": False,
}
company_scoped_reviewers = {
    "company_a_has_admin": False,
    "company_a_excludes_other_company": False,
    "company_b_has_other_company_user": False,
    "company_b_excludes_company_a_user": False,
    "rollback_verified": False,
}
self_approval = {
    "self_only_rejected": False,
    "self_only_review_count": -1,
    "review_created": False,
    "requester_excluded": False,
    "independent_reviewer_assigned": False,
    "independent_can_review": False,
    "approve_blocked": False,
    "reject_blocked": False,
    "rollback_verified": False,
}
project_owner_approval = {
    "owner_assigned": False,
    "peer_manager_excluded": False,
    "unowned_rejected": False,
    "unqualified_owner_rejected": False,
    "rollback_verified": False,
}
consecutive_same_group = {
    "steps_share_definition": False,
    "single_review_created": False,
    "different_group_splits": False,
    "no_inflight_group_split": False,
    "no_inflight_domain_split": False,
    "no_inflight_disable_preserves_remaining": False,
    "no_inflight_sequence_preserves_order": False,
    "no_inflight_delete_preserves_remaining": False,
    "repeat_sync_stable": False,
    "inflight_definition_preserved": False,
    "rollback_verified": False,
}
dynamic_reviewer_eligibility = {
    "project_owner_changed_blocked": False,
    "project_owner_no_substitution": False,
    "inactive_user_blocked": False,
    "inactive_no_substitution": False,
    "role_revoked_blocked": False,
    "role_revoked_no_substitution": False,
    "company_lost_blocked": False,
    "company_lost_no_substitution": False,
    "adjacent_change_blocked": False,
    "adjacent_change_no_substitution": False,
    "facts_preserved": False,
    "rollback_verified": False,
}
configuration_usability = {
    "headcount_company_filtered": False,
    "role_sources_present": False,
    "project_owner_marked_dynamic": False,
    "single_reviewer_warns": False,
    "empty_scope_blocks_enable": False,
    "draft_without_reviewer_allowed": False,
    "atomic_steps_do_not_toggle_enable": False,
    "atomic_rule_and_steps_committed": False,
    "explicit_disable_preserves_steps": False,
    "enabled_invalid_change_rejected_atomically": False,
    "dynamic_project_adjacent_runtime_dependent": False,
    "dynamic_project_adjacent_runtime_oracle": False,
    "applicant_exhaustion_blocked": False,
    "applicant_scope_excludes_external_accounts": False,
    "applicant_scope_keeps_internal_runtime": False,
    "applicant_scope_acl_exception_unconfirmed": False,
    "all_invalid_contexts_not_safe": False,
    "adjacent_exhaustion_blocked": False,
    "same_group_steps_coalesced": False,
    "amount_overlap_reported": False,
    "amount_gap_blocked": False,
    "in_flight_impact_visible": False,
    "structured_response_diagnostics": False,
    "all_52_models_use_generic_precheck": False,
    "generic_precheck_verified_models": 0,
    "rollback_verified": False,
}
consecutive_reviewer_dedupe = {
    "two_reviews_created": False,
    "first_step_reviewers": False,
    "second_step_reviewers": False,
    "no_adjacent_overlap": False,
    "exhausted_rejected": False,
    "rollback_verified": False,
}
unified_variation_approval = {
    "site_variation_submitted": False,
    "site_variation_review": False,
    "site_variation_confirmed": False,
    "contract_change_submitted": False,
    "contract_change_review": False,
    "contract_change_effective": False,
    "rollback_verified": False,
}
probe_savepoint = env.cr.savepoint()
probe_company_b_id = 0
probe_other_user_id = 0
probe_independent_user_id = 0
try:
    probe_group.write({"users": [(6, 0, [])]})
    probe_policy = env["sc.approval.policy"].sudo().create({
        "name": "Approval reviewer guard runtime probe",
        "code": probe_code,
        "target_model": "project.project",
        "company_id": env.company.id,
        "approval_required": True,
        "mode": "single",
        "step_ids": [(0, 0, {
            "name": "Approval reviewer guard step",
            "approval_scope_key": "executive",
        })],
    })
    empty_reviewer_project = env["project.project"].sudo().create({
        "name": "No active reviewer probe",
        "company_id": env.company.id,
    })
    try:
        empty_reviewer_project.request_validation()
    except UserError as error:
        reviewer_guard["empty_group_rejected"] = True
        reviewer_guard["empty_group_error"] = str(error)
    reviewer_guard["empty_group_review_count"] = env["tier.review"].sudo().search_count([
        ("model", "=", "project.project"),
        ("res_id", "=", empty_reviewer_project.id),
    ])

    probe_group.write({"users": [(4, admin.id)]})
    active_reviewer_project = env["project.project"].sudo().create({
        "name": "Active reviewer probe",
        "company_id": env.company.id,
    })
    created_reviews = active_reviewer_project.request_validation()
    reviewer_ids = created_reviews.mapped("reviewer_ids")
    reviewer_guard["active_reviewer_accepted"] = bool(created_reviews)
    reviewer_guard["active_reviewer_count"] = len(reviewer_ids)
    reviewer_guard["active_reviewer_active_count"] = len(
        reviewer_ids.filtered("active")
    )

    probe_step = probe_policy.step_ids
    old_definition = probe_step.tier_definition_id.sudo()
    old_semantics_before = {
        "name": str(old_definition.name or ""),
        "reviewer_group_id": old_definition.reviewer_group_id.id or 0,
        "definition_domain": str(old_definition.definition_domain or ""),
        "approve_sequence": bool(old_definition.approve_sequence),
        "server_action_id": old_definition.server_action_id.id or 0,
        "rejected_server_action_id": (
            old_definition.rejected_server_action_id.id or 0
        ),
    }
    probe_finance_group.write({"users": [(4, admin.id)]})
    probe_step.write({
        "name": "Approval reviewer guard revised step",
        "approval_scope_key": "finance_manager",
    })
    new_definition = probe_step.tier_definition_id.sudo()
    old_semantics_after = {
        "name": str(old_definition.name or ""),
        "reviewer_group_id": old_definition.reviewer_group_id.id or 0,
        "definition_domain": str(old_definition.definition_domain or ""),
        "approve_sequence": bool(old_definition.approve_sequence),
        "server_action_id": old_definition.server_action_id.id or 0,
        "rejected_server_action_id": (
            old_definition.rejected_server_action_id.id or 0
        ),
    }
    pending_review = created_reviews[:1]
    revised_project = env["project.project"].sudo().create({
        "name": "Revised definition probe",
        "company_id": env.company.id,
    })
    revised_reviews = revised_project.request_validation()
    in_flight_definition.update({
        "revision_created": new_definition.id != old_definition.id,
        "old_definition_deactivated": not bool(old_definition.active),
        "new_definition_active": bool(new_definition.active),
        "old_semantics_preserved": old_semantics_before == old_semantics_after,
        "step_points_to_revision": probe_step.tier_definition_id == new_definition,
        "pending_review_definition_preserved": (
            bool(pending_review)
            and pending_review.definition_id == old_definition
        ),
        "pending_review_group_preserved": (
            bool(pending_review)
            and pending_review.reviewer_group_id == probe_group
        ),
        "pending_reviewer_preserved": (
            bool(pending_review)
            and admin in pending_review.reviewer_ids
        ),
        "new_reviewer_group_changed": (
            new_definition.reviewer_group_id == probe_finance_group
        ),
        "new_submission_uses_revision": (
            bool(revised_reviews)
            and all(
                review.definition_id == new_definition
                and review.reviewer_group_id == probe_finance_group
                and admin in review.reviewer_ids
                for review in revised_reviews
            )
        ),
    })

    admin.write({
        "company_id": env.company.id,
        "company_ids": [(6, 0, [env.company.id])],
    })
    probe_company_b = env["res.company"].sudo().create({
        "name": "Approval company scope runtime probe",
    })
    probe_company_b_id = probe_company_b.id
    probe_other_user = env["res.users"].sudo().with_context(
        no_reset_password=True
    ).create({
        "name": "Other company approval reviewer probe",
        "login": "init_data_other_company_reviewer_probe",
        "company_id": probe_company_b.id,
        "company_ids": [(6, 0, [probe_company_b.id])],
        "groups_id": [(6, 0, [
            env.ref("base.group_user").id,
            probe_finance_group.id,
        ])],
    })
    probe_other_user_id = probe_other_user.id
    probe_finance_group.write({"users": [(4, probe_other_user.id)]})
    env["sc.approval.policy"].sudo().create({
        "name": "Approval company scope runtime policy",
        "code": "init_data_04c_company_scope_runtime_probe",
        "target_model": "project.project",
        "company_id": probe_company_b.id,
        "approval_required": True,
        "mode": "single",
        "step_ids": [(0, 0, {
            "name": "Approval company scope runtime step",
            "approval_scope_key": "finance_manager",
        })],
    })
    revised_reviews.invalidate_recordset(["reviewer_ids"])
    probe_company_b_project = env["project.project"].sudo().create({
        "name": "Company B reviewer probe",
        "company_id": probe_company_b.id,
    })
    probe_company_b_reviews = probe_company_b_project.with_company(
        probe_company_b
    ).request_validation()
    company_scoped_reviewers.update({
        "company_a_has_admin": admin in revised_reviews.reviewer_ids,
        "company_a_excludes_other_company": (
            probe_other_user not in revised_reviews.reviewer_ids
        ),
        "company_b_has_other_company_user": (
            probe_other_user in probe_company_b_reviews.reviewer_ids
        ),
        "company_b_excludes_company_a_user": (
            admin not in probe_company_b_reviews.reviewer_ids
        ),
    })

    admin_actor = env["res.users"].browse(admin.id)
    self_only_project = env["project.project"].sudo().create({
        "name": "Self-approval blocked probe",
        "company_id": env.company.id,
    })
    try:
        self_only_project.with_user(admin_actor).request_validation()
    except UserError as error:
        self_approval["self_only_rejected"] = (
            "没有独立于申请人的审批人" in str(error)
        )
    self_approval["self_only_review_count"] = env[
        "tier.review"
    ].sudo().search_count([
        ("model", "=", "project.project"),
        ("res_id", "=", self_only_project.id),
    ])

    probe_independent_user = env["res.users"].sudo().with_context(
        no_reset_password=True
    ).create({
        "name": "Independent approval reviewer probe",
        "login": "init_data_independent_reviewer_probe",
        "company_id": env.company.id,
        "company_ids": [(6, 0, [env.company.id])],
        "groups_id": [(6, 0, [
            env.ref("base.group_user").id,
            env.ref("project.group_project_user").id,
            probe_finance_group.id,
        ])],
    })
    probe_independent_user_id = probe_independent_user.id
    reviewed_project = env["project.project"].sudo().create({
        "name": "Self-approval review probe",
        "company_id": env.company.id,
    })
    self_review_records = reviewed_project.with_user(
        admin_actor
    ).request_validation()
    self_review = self_review_records[:1]
    self_approval.update({
        "review_created": bool(self_review),
        "requester_excluded": (
            bool(self_review)
            and admin not in self_review.reviewer_ids
        ),
        "independent_reviewer_assigned": (
            bool(self_review)
            and probe_independent_user in self_review.reviewer_ids
        ),
        "independent_can_review": bool(
            self_review
            and reviewed_project.with_user(
                probe_independent_user
            ).can_review
        ),
    })
    try:
        reviewed_project.with_user(admin_actor).validate_tier()
    except AccessError:
        self_approval["approve_blocked"] = True
    try:
        reviewed_project.with_user(admin_actor).reject_tier()
    except AccessError:
        self_approval["reject_blocked"] = True

    probe_project_manager_group.write({"users": [(6, 0, [])]})
    probe_project_manager_group.write({"users": [
        (4, admin.id),
        (4, probe_independent_user.id),
    ]})
    probe_step.write({
        "name": "Current project owner approval step",
        "approval_scope_key": "project_manager",
    })
    owned_project = env["project.project"].sudo().create({
        "name": "Current project owner probe",
        "company_id": env.company.id,
        "user_id": probe_independent_user.id,
    })
    owned_reviews = owned_project.request_validation()
    project_owner_approval.update({
        "owner_assigned": (
            bool(owned_reviews)
            and probe_independent_user in owned_reviews.reviewer_ids
        ),
        "peer_manager_excluded": (
            bool(owned_reviews)
            and admin not in owned_reviews.reviewer_ids
        ),
    })
    unowned_project = env["project.project"].sudo().create({
        "name": "No project owner probe",
        "company_id": env.company.id,
        "user_id": False,
    })
    try:
        unowned_project.request_validation()
    except UserError as error:
        project_owner_approval["unowned_rejected"] = (
            "当前项目负责人不在有效审批资格" in str(error)
        )
    probe_project_manager_group.write({"users": [(3, probe_independent_user.id)]})
    unqualified_project = env["project.project"].sudo().create({
        "name": "Unqualified project owner probe",
        "company_id": env.company.id,
        "user_id": probe_independent_user.id,
    })
    try:
        unqualified_project.request_validation()
    except UserError as error:
        project_owner_approval["unqualified_owner_rejected"] = (
            "当前项目负责人不在有效审批资格" in str(error)
        )

    probe_step.write({"approval_scope_key": "finance_manager"})
    probe_policy.write({
        "mode": "linear",
        "step_ids": [(0, 0, {
            "name": "Coalesced approval step probe",
            "sequence": 20,
            "approval_scope_key": "finance_manager",
        })],
    })
    chain_steps = probe_policy.step_ids.sorted(
        lambda step: (step.sequence, step.id)
    )
    consecutive_same_group["steps_share_definition"] = (
        len(chain_steps) == 2
        and chain_steps[0].tier_definition_id
        == chain_steps[1].tier_definition_id
    )
    chain_project = env["project.project"].sudo().create({
        "name": "Coalesced approval request probe",
        "company_id": env.company.id,
    })
    chain_reviews = chain_project.request_validation()
    consecutive_same_group["single_review_created"] = len(chain_reviews) == 1
    chain_steps[1].write({"approval_scope_key": "contract_manager"})
    consecutive_same_group["different_group_splits"] = (
        chain_steps[0].tier_definition_id
        != chain_steps[1].tier_definition_id
    )

    reconcile_policy = env["sc.approval.policy"].sudo().create({
        "name": "Definition reconciliation runtime probe",
        "code": "init_data_04c_definition_reconciliation_probe",
        "target_model": "sc.contract.event",
        "company_id": env.company.id,
        "approval_required": True,
        "mode": "linear",
        "step_ids": [
            (0, 0, {
                "name": "Reconcile executive first",
                "sequence": 10,
                "approval_scope_key": "executive",
            }),
            (0, 0, {
                "name": "Reconcile executive second",
                "sequence": 20,
                "approval_scope_key": "executive",
            }),
            (0, 0, {
                "name": "Reconcile finance third",
                "sequence": 30,
                "approval_scope_key": "finance_manager",
            }),
        ],
    })
    reconcile_steps = reconcile_policy.step_ids.sorted(
        lambda step: (step.sequence, step.id)
    )
    first_step, second_step, third_step = reconcile_steps
    initial_mapping = {
        step.id: step.tier_definition_id.id
        for step in reconcile_steps
    }
    reconcile_policy.sync_tier_definitions()
    reconcile_policy.sync_tier_definitions()
    initial_sync_stable = (
        {
            step.id: step.tier_definition_id.id
            for step in reconcile_policy.step_ids.sorted(
                lambda item: (item.sequence, item.id)
            )
        }
        == initial_mapping
    )

    second_step.write({"approval_scope_key": "contract_manager"})
    group_split = (
        first_step.tier_definition_id != second_step.tier_definition_id
        and first_step.tier_definition_id.active
        and second_step.tier_definition_id.active
        and first_step.tier_definition_id.reviewer_group_id
        == probe_group
        and second_step.tier_definition_id.reviewer_group_id
        == env.ref(
            "smart_construction_core.group_sc_cap_contract_manager"
        ).sudo()
    )
    consecutive_same_group["no_inflight_group_split"] = group_split

    second_step.write({"approval_scope_key": "executive"})
    first_step.write({"amount_max": 99.0})
    second_step.write({"amount_min": 100.0})
    domain_split = (
        first_step.tier_definition_id != second_step.tier_definition_id
        and first_step.tier_definition_id.active
        and second_step.tier_definition_id.active
        and "amount_impact', '<=', 99.0"
        in str(first_step.tier_definition_id.definition_domain or "")
        and "amount_impact', '>=', 100.0"
        in str(second_step.tier_definition_id.definition_domain or "")
    )
    consecutive_same_group["no_inflight_domain_split"] = domain_split

    first_step.write({"amount_max": False})
    second_step.write({"amount_min": False})
    reconcile_policy.sync_tier_definitions()
    coalesced_definition = first_step.tier_definition_id
    second_step.write({"active": False})
    consecutive_same_group[
        "no_inflight_disable_preserves_remaining"
    ] = (
        first_step.tier_definition_id == coalesced_definition
        and first_step.tier_definition_id.active
        and second_step.tier_definition_id != first_step.tier_definition_id
    )

    second_step.write({"active": True})
    third_step.write({"sequence": 5})
    sequence_order = (
        first_step.tier_definition_id == second_step.tier_definition_id
        and first_step.tier_definition_id != third_step.tier_definition_id
        and first_step.tier_definition_id.sequence == -2
        and third_step.tier_definition_id.sequence == -1
        and first_step.tier_definition_id.active
        and third_step.tier_definition_id.active
    )
    consecutive_same_group["no_inflight_sequence_preserves_order"] = (
        sequence_order
    )

    retained_definition = first_step.tier_definition_id
    second_step.write({"active": False})
    second_step.unlink()
    remaining_steps = reconcile_policy.step_ids.sorted(
        lambda step: (step.sequence, step.id)
    )
    final_mapping = {
        step.id: step.tier_definition_id.id
        for step in remaining_steps
    }
    consecutive_same_group[
        "no_inflight_delete_preserves_remaining"
    ] = (
        len(remaining_steps) == 2
        and first_step.tier_definition_id == retained_definition
        and retained_definition.active
        and len(final_mapping) == 2
    )
    reconcile_policy.sync_tier_definitions()
    reconcile_policy.sync_tier_definitions()
    final_sync_stable = (
        {
            step.id: step.tier_definition_id.id
            for step in reconcile_policy.step_ids.sorted(
                lambda item: (item.sequence, item.id)
            )
        }
        == final_mapping
    )
    consecutive_same_group["repeat_sync_stable"] = (
        initial_sync_stable and final_sync_stable
    )
    consecutive_same_group["inflight_definition_preserved"] = (
        in_flight_definition.get("revision_created") is True
        and in_flight_definition.get("old_semantics_preserved") is True
        and in_flight_definition.get(
            "pending_review_definition_preserved"
        ) is True
    )

    chain_steps[0].write({"approval_scope_key": "executive"})
    chain_steps[1].write({"approval_scope_key": "finance_manager"})
    dedupe_project = env["project.project"].sudo().create({
        "name": "Consecutive reviewer dedupe probe",
        "company_id": env.company.id,
    })
    dedupe_reviews = dedupe_project.request_validation().sorted("sequence")
    consecutive_reviewer_dedupe.update({
        "two_reviews_created": len(dedupe_reviews) == 2,
        "first_step_reviewers": (
            len(dedupe_reviews) == 2
            and set(dedupe_reviews[0].reviewer_ids.ids) == {admin.id}
        ),
        "second_step_reviewers": (
            len(dedupe_reviews) == 2
            and set(dedupe_reviews[1].reviewer_ids.ids)
            == {probe_independent_user.id}
        ),
        "no_adjacent_overlap": (
            len(dedupe_reviews) == 2
            and not (
                dedupe_reviews[0].reviewer_ids
                & dedupe_reviews[1].reviewer_ids
            )
        ),
    })
    probe_finance_group.write({"users": [(3, probe_independent_user.id)]})
    exhausted_project = env["project.project"].sudo().create({
        "name": "Consecutive reviewer exhaustion probe",
        "company_id": env.company.id,
    })
    try:
        exhausted_project.request_validation()
    except UserError as error:
        consecutive_reviewer_dedupe["exhausted_rejected"] = (
            "没有不同于上一步的审批人" in str(error)
        )

    for code, target_model, label in [
        (
            "init_data_04c_site_variation_runtime_probe",
            "sc.site.variation",
            "Site variation runtime approval",
        ),
        (
            "init_data_04c_contract_change_runtime_probe",
            "sc.contract.change",
            "Contract change runtime approval",
        ),
    ]:
        env["sc.approval.policy"].sudo().create({
            "name": label,
            "code": code,
            "target_model": target_model,
            "company_id": env.company.id,
            "approval_required": True,
            "mode": "single",
            "step_ids": [(0, 0, {
                "name": label + " step",
                "approval_scope_key": "executive",
            })],
        })
    variation_project = env["project.project"].sudo().create({
        "name": "Unified variation approval probe",
        "company_id": env.company.id,
    })
    variation_partner = env["res.partner"].sudo().create({
        "name": "Unified variation approval partner",
    })
    probe_tax_group = env["account.tax.group"].sudo().create({
        "name": "Unified variation approval tax group",
        "company_id": env.company.id,
    })
    env["account.tax"].sudo().create({
        "name": "13%",
        "amount": 13.0,
        "amount_type": "percent",
        "type_tax_use": "purchase",
        "company_id": env.company.id,
        "tax_group_id": probe_tax_group.id,
    })
    variation_contract = env["construction.contract"].sudo().create({
        "subject": "Unified variation approval contract",
        "type": "in",
        "project_id": variation_project.id,
        "partner_id": variation_partner.id,
        "amount_final": 1000,
    })
    variation_record = env["sc.site.variation"].sudo().create({
        "project_id": variation_project.id,
        "contract_id": variation_contract.id,
        "subject": "Unified approval variation",
        "estimated_amount_delta": 120,
    })
    variation_record.action_submit()
    unified_variation_approval.update({
        "site_variation_submitted": variation_record.state == "submitted",
        "site_variation_review": bool(variation_record.review_ids),
    })
    variation_record.with_user(admin_actor).action_confirm()
    unified_variation_approval["site_variation_confirmed"] = (
        variation_record.state == "confirmed"
    )

    contract_change = env["sc.contract.change"].sudo().create({
        "contract_id": variation_contract.id,
        "subject": "Unified approval contract change",
        "amount_delta": 120,
    })
    contract_change.action_submit()
    unified_variation_approval.update({
        "contract_change_submitted": contract_change.state == "submitted",
        "contract_change_review": bool(contract_change.review_ids),
    })
    contract_change.with_user(admin_actor).action_effective()
    unified_variation_approval["contract_change_effective"] = (
        contract_change.state == "effective"
    )

    dynamic_third_user = env["res.users"].sudo().with_context(
        no_reset_password=True
    ).create({
        "name": "Dynamic eligibility third reviewer probe",
        "login": "init_data_dynamic_third_reviewer_probe",
        "company_id": env.company.id,
        "company_ids": [(6, 0, [env.company.id])],
        "groups_id": [(6, 0, [
            env.ref("base.group_user").id,
            env.ref("project.group_project_user").id,
        ])],
    })
    dynamic_third_user_id = dynamic_third_user.id

    def dynamic_actions_blocked(record, actor, review):
        review.invalidate_recordset()
        record.invalidate_recordset()
        review_before = review.read([
            "status",
            "done_by",
            "reviewed_date",
        ])
        business_before = record.validation_status
        actor_record = record.with_env(env(user=actor, su=True))
        for method_name in ("validate_tier", "reject_tier"):
            try:
                getattr(actor_record, method_name)()
                return False
            except UserError as error:
                if "没有仍具备审批资格" not in str(error):
                    return False
            review.invalidate_recordset()
            record.invalidate_recordset()
            if review.read([
                "status",
                "done_by",
                "reviewed_date",
            ]) != review_before:
                return False
            if record.validation_status != business_before:
                return False
        return True

    owner_scenario = env.cr.savepoint()
    try:
        probe_project_manager_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
        ])]})
        owner_policy_steps = probe_policy.step_ids.sorted(
            lambda step: (step.sequence, step.id)
        )
        owner_policy_steps[1].write({"active": False})
        owner_policy_steps[0].write({
            "approval_scope_key": "project_manager",
        })
        owner_change_project = env["project.project"].sudo().create({
            "name": "Dynamic project owner change probe",
            "company_id": env.company.id,
            "user_id": admin.id,
        })
        owner_change_review = owner_change_project.with_context(
            skip_check_state_condition=True,
        ).request_validation()
        owner_change_project.with_context(
            skip_validation_check=True,
        ).write({"user_id": probe_independent_user.id})
        dynamic_reviewer_eligibility[
            "project_owner_changed_blocked"
        ] = dynamic_actions_blocked(
            owner_change_project,
            admin,
            owner_change_review,
        )
        owner_change_review.with_context(
            active_test=False,
        ).invalidate_recordset()
        dynamic_reviewer_eligibility[
            "project_owner_no_substitution"
        ] = (
            owner_change_review.with_context(
                active_test=False,
            ).reviewer_ids
            == admin
        )
    finally:
        owner_scenario.rollback()
        env.invalidate_all()

    dynamic_policy = reconcile_policy

    def dynamic_policy_step_groups():
        steps = dynamic_policy.step_ids.sorted(
            lambda step: (step.sequence, step.id)
        )
        executive_steps = steps.filtered(
            lambda step: step.approve_group_id == probe_group
        )
        finance_steps = steps.filtered(
            lambda step: step.approve_group_id == probe_finance_group
        )
        return executive_steps[:1], finance_steps[:1]

    def dynamic_event(label):
        return env["sc.contract.event"].sudo().create({
            "name": label,
            "event_type": "design_change",
            "project_id": variation_project.id,
            "amount_impact": 50.0,
        })

    inactive_scenario = env.cr.savepoint()
    try:
        inactive_exec_step, inactive_finance_step = (
            dynamic_policy_step_groups()
        )
        inactive_finance_step.write({"active": False})
        inactive_exec_step.write({"active": True})
        probe_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        inactive_event = dynamic_event("Dynamic inactive user probe")
        inactive_event_review = inactive_event.with_context(
            skip_check_state_condition=True,
        ).request_validation()
        probe_independent_user.write({"active": False})
        dynamic_reviewer_eligibility["inactive_user_blocked"] = (
            dynamic_actions_blocked(
                inactive_event,
                admin,
                inactive_event_review,
            )
        )
        inactive_event_review.with_context(
            active_test=False,
        ).invalidate_recordset()
        dynamic_reviewer_eligibility[
            "inactive_no_substitution"
        ] = (
            inactive_event_review.with_context(
                active_test=False,
            ).reviewer_ids
            == probe_independent_user
        )
    finally:
        inactive_scenario.rollback()
        env.invalidate_all()

    role_scenario = env.cr.savepoint()
    try:
        role_exec_step, role_finance_step = dynamic_policy_step_groups()
        role_finance_step.write({"active": False})
        role_exec_step.write({"active": True})
        probe_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        role_event = dynamic_event("Dynamic role revocation probe")
        role_event_review = role_event.with_context(
            skip_check_state_condition=True,
        ).request_validation()
        probe_group.write({
            "users": [(3, probe_independent_user.id)],
        })
        dynamic_reviewer_eligibility["role_revoked_blocked"] = (
            dynamic_actions_blocked(
                role_event,
                probe_independent_user,
                role_event_review,
            )
        )
        role_event_review.with_context(
            active_test=False,
        ).invalidate_recordset()
        dynamic_reviewer_eligibility[
            "role_revoked_no_substitution"
        ] = (
            role_event_review.with_context(
                active_test=False,
            ).reviewer_ids
            == probe_independent_user
        )
    finally:
        role_scenario.rollback()
        env.invalidate_all()

    company_scenario = env.cr.savepoint()
    try:
        company_exec_step, company_finance_step = (
            dynamic_policy_step_groups()
        )
        company_finance_step.write({"active": False})
        company_exec_step.write({"active": True})
        probe_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        company_event = dynamic_event("Dynamic company loss probe")
        company_event_review = company_event.with_context(
            skip_check_state_condition=True,
        ).request_validation()
        probe_independent_user.write({
            "company_id": probe_company_b.id,
            "company_ids": [(6, 0, [probe_company_b.id])],
        })
        dynamic_reviewer_eligibility["company_lost_blocked"] = (
            dynamic_actions_blocked(
                company_event,
                probe_independent_user,
                company_event_review,
            )
        )
        company_event_review.with_context(
            active_test=False,
        ).invalidate_recordset()
        dynamic_reviewer_eligibility[
            "company_lost_no_substitution"
        ] = (
            company_event_review.with_context(
                active_test=False,
            ).reviewer_ids
            == probe_independent_user
        )
    finally:
        company_scenario.rollback()
        env.invalidate_all()

    adjacent_scenario = env.cr.savepoint()
    try:
        adjacent_exec_step, adjacent_finance_step = (
            dynamic_policy_step_groups()
        )
        adjacent_finance_step.write({
            "active": True,
            "sequence": 20,
        })
        adjacent_exec_step.write({
            "active": True,
            "sequence": 10,
        })
        probe_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
        ])]})
        probe_finance_group.write({"users": [(6, 0, [
            probe_independent_user.id,
            dynamic_third_user.id,
        ])]})
        adjacent_event = dynamic_event("Dynamic adjacent membership probe")
        adjacent_event_reviews = adjacent_event.with_context(
            skip_check_state_condition=True,
        ).request_validation().sorted("sequence")
        initial_adjacent_reviewer_sets = [
            set(review.reviewer_ids.ids)
            for review in adjacent_event_reviews
        ]
        probe_group.write({"users": [(6, 0, [
            dynamic_third_user.id,
        ])]})
        dynamic_reviewer_eligibility["adjacent_change_blocked"] = (
            len(adjacent_event_reviews) == 2
            and dynamic_actions_blocked(
                adjacent_event,
                dynamic_third_user,
                adjacent_event_reviews[0],
            )
        )
        adjacent_event_reviews.invalidate_recordset()
        dynamic_reviewer_eligibility[
            "adjacent_change_no_substitution"
        ] = (
            len(adjacent_event_reviews) == 2
            and [
                set(review.reviewer_ids.ids)
                for review in adjacent_event_reviews
            ]
            == initial_adjacent_reviewer_sets
            and initial_adjacent_reviewer_sets[0]
            == {admin.id, probe_independent_user.id}
            and initial_adjacent_reviewer_sets[1]
            == {dynamic_third_user.id}
        )
    finally:
        adjacent_scenario.rollback()
        env.invalidate_all()

    from odoo.addons.smart_construction_core.handlers.approval_policy_configuration import (
        ApprovalPolicyStepsSetHandler,
    )

    ConfigPolicy = env["sc.approval.policy"].sudo()
    ConfigurationDiagnostic = env["sc.approval.configuration.diagnostic"]
    config_target_model = "project.task"
    configuration_policy_before = ConfigPolicy.search_count([
        ("target_model", "=", config_target_model),
    ])

    def config_step(
        label,
        scope_key,
        *,
        sequence=10,
        amount_min=False,
        amount_max=False,
    ):
        return {
            "name": label,
            "approval_scope_key": scope_key,
            "active": True,
            "sequence": sequence,
            "amount_min": amount_min,
            "amount_max": amount_max,
        }

    def config_diagnose(steps, *, approval_required=True, mode="linear"):
        return ConfigurationDiagnostic.diagnose(
            ConfigPolicy.browse(),
            model=config_target_model,
            company=env.company,
            proposed_steps=steps,
            approval_required=approval_required,
            mode=mode,
        )

    scope_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
            probe_other_user.id,
        ])]})
        scope_result = config_diagnose([
            config_step("Configuration scope probe", "executive"),
        ])
        executive_fact = next(
            row for row in scope_result["scope_facts"]
            if row["scope_key"] == "executive"
        )
        configuration_usability["headcount_company_filtered"] = (
            executive_fact["company_user_count"] == 2
            and executive_fact["effective_user_count"] == 2
        )
        configuration_usability["role_sources_present"] = bool(
            executive_fact["role_sources"]
        )
    finally:
        scope_scenario.rollback()
        env.invalidate_all()

    empty_config_scenario = env.cr.savepoint()
    try:
        probe_finance_group.write({"users": [(6, 0, [])]})
        empty_enabled = config_diagnose([
            config_step("Configuration empty scope", "finance_manager"),
        ], mode="single")
        empty_draft = config_diagnose([
            config_step("Configuration empty scope", "finance_manager"),
        ], approval_required=False, mode="none")
        configuration_usability["empty_scope_blocks_enable"] = any(
            issue["blocking"]
            and issue["code"] == "APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS"
            for issue in empty_enabled["issues"]
        )
        configuration_usability["draft_without_reviewer_allowed"] = (
            empty_draft["counts"]["blocking"] == 0
        )
        enable_params = {
            "model": config_target_model,
            "approval_required": True,
            "mode": "single",
            "steps": [
                config_step("Configuration handler step", "finance_manager"),
            ],
        }
        enable_blocked = False
        try:
            ApprovalPolicyStepsSetHandler(
                env,
                payload={"params": enable_params},
            ).handle()
        except ValidationError:
            enable_blocked = True
        configuration_usability["empty_scope_blocks_enable"] = (
            configuration_usability["empty_scope_blocks_enable"]
            and enable_blocked
            and ConfigPolicy.search_count([
                ("target_model", "=", config_target_model),
            ]) == 0
        )
        draft_response = ApprovalPolicyStepsSetHandler(
            env,
            payload={
                "params": {
                    **enable_params,
                    "approval_required": False,
                    "mode": "none",
                },
            },
        ).handle()
        draft_policy = ConfigPolicy.search([
            ("target_model", "=", config_target_model),
        ], limit=1)
        configuration_usability["draft_without_reviewer_allowed"] = (
            configuration_usability["draft_without_reviewer_allowed"]
            and draft_response.get("ok") is True
            and bool(draft_policy)
            and not draft_policy.approval_required
            and draft_policy.mode == "none"
        )
        configuration_usability["structured_response_diagnostics"] = bool(
            (draft_response.get("data") or {}).get("diagnostics")
        )
        second_draft = ApprovalPolicyStepsSetHandler(
            env,
            payload={
                "params": {
                    "model": config_target_model,
                    "steps": [
                        config_step(
                            "Configuration draft step revised",
                            "finance_manager",
                        ),
                    ],
                },
            },
        ).handle()
        draft_policy.invalidate_recordset()
        configuration_usability[
            "atomic_steps_do_not_toggle_enable"
        ] = (
            second_draft.get("ok") is True
            and not draft_policy.approval_required
            and draft_policy.mode == "none"
        )
        generic_precheck_verified_models = 0
        for generic_model, _label in ConfigPolicy.BUSINESS_MODEL_SELECTION:
            generic_result = ConfigurationDiagnostic.diagnose(
                ConfigPolicy.browse(),
                model=generic_model,
                company=env.company,
                proposed_steps=[
                    config_step(
                        "Configuration generic precheck",
                        "finance_manager",
                    ),
                ],
                approval_required=True,
                mode="single",
            )
            if any(
                issue["blocking"]
                and issue["code"] == "APPROVAL_SCOPE_NO_EFFECTIVE_REVIEWERS"
                for issue in generic_result["issues"]
            ):
                generic_precheck_verified_models += 1
        configuration_usability[
            "generic_precheck_verified_models"
        ] = generic_precheck_verified_models
        configuration_usability[
            "all_52_models_use_generic_precheck"
        ] = (
            len(ConfigPolicy.BUSINESS_MODEL_SELECTION) == 52
            and generic_precheck_verified_models == 52
        )
    finally:
        empty_config_scenario.rollback()
        env.invalidate_all()

    atomic_config_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
        ])]})
        draft_create_response = ApprovalPolicyStepsSetHandler(
            env,
            payload={
                "params": {
                    "model": config_target_model,
                    "approval_required": False,
                    "mode": "none",
                    "steps": [
                        config_step(
                            "Configuration atomic step",
                            "executive",
                        ),
                    ],
                },
            },
        ).handle()
        atomic_policy = ConfigPolicy.search([
            ("target_model", "=", config_target_model),
        ], limit=1)
        atomic_step = env["sc.approval.step"].sudo().with_context(
            active_test=False,
        ).search([
            ("policy_id", "=", atomic_policy.id),
        ], limit=1)
        enable_response = ApprovalPolicyStepsSetHandler(
            env,
            payload={
                "params": {
                    "model": config_target_model,
                    "approval_required": True,
                    "mode": "single",
                    "steps": [{
                        "id": atomic_step.id,
                        "name": atomic_step.name,
                        "approval_scope_key": atomic_step.approval_scope_key,
                        "active": True,
                    }],
                },
            },
        ).handle()
        atomic_policy.invalidate_recordset()
        atomic_step.invalidate_recordset()
        configuration_usability["atomic_rule_and_steps_committed"] = (
            draft_create_response.get("ok") is True
            and enable_response.get("ok") is True
            and atomic_policy.approval_required
            and atomic_policy.mode == "single"
            and atomic_step.active
            and atomic_step.approval_scope_key == "executive"
        )
        invalid_change_blocked = False
        try:
            ApprovalPolicyStepsSetHandler(
                env,
                payload={
                    "params": {
                        "model": config_target_model,
                        "steps": [{
                            "id": atomic_step.id,
                            "name": atomic_step.name,
                            "approval_scope_key": "executive",
                            "active": False,
                        }],
                    },
                },
            ).handle()
        except ValidationError:
            invalid_change_blocked = True
        atomic_policy.invalidate_recordset()
        atomic_step.invalidate_recordset()
        configuration_usability[
            "enabled_invalid_change_rejected_atomically"
        ] = (
            invalid_change_blocked
            and atomic_policy.approval_required
            and atomic_policy.mode == "single"
            and atomic_step.active
            and atomic_step.approval_scope_key == "executive"
        )
        disable_response = ApprovalPolicyStepsSetHandler(
            env,
            payload={
                "params": {
                    "model": config_target_model,
                    "approval_required": False,
                    "mode": "none",
                    "steps": [{
                        "id": atomic_step.id,
                        "name": atomic_step.name,
                        "approval_scope_key": atomic_step.approval_scope_key,
                        "active": False,
                    }],
                },
            },
        ).handle()
        atomic_policy.invalidate_recordset()
        atomic_step.invalidate_recordset()
        configuration_usability[
            "explicit_disable_preserves_steps"
        ] = (
            disable_response.get("ok") is True
            and not atomic_policy.approval_required
            and atomic_policy.mode == "none"
            and bool(atomic_step)
            and not atomic_step.active
        )
    finally:
        atomic_config_scenario.rollback()
        env.invalidate_all()

    project_config_scenario = env.cr.savepoint()
    try:
        probe_project_manager_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
        ])]})
        project_result = config_diagnose([
            config_step("Configuration project owner", "project_manager"),
        ], mode="single")
        project_fact = next(
            row for row in project_result["scope_facts"]
            if row["scope_key"] == "project_manager"
        )
        configuration_usability["project_owner_marked_dynamic"] = (
            project_fact["resolution_mode"] == "project_owner_runtime"
            and project_fact["effective_user_count"] is None
            and project_fact["qualified_pool_count"] == 2
            and any(
                issue["code"] == "PROJECT_OWNER_DYNAMIC"
                and not issue["blocking"]
                for issue in project_result["issues"]
            )
        )
    finally:
        project_config_scenario.rollback()
        env.invalidate_all()

    dynamic_chain_scenario = env.cr.savepoint()
    try:
        probe_project_manager_group.write({"users": [(6, 0, [
            probe_independent_user.id,
            dynamic_third_user.id,
        ])]})
        probe_finance_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        dynamic_result = config_diagnose([
            config_step(
                "Configuration dynamic project owner",
                "project_manager",
                sequence=10,
            ),
            config_step(
                "Configuration finance after dynamic owner",
                "finance_manager",
                sequence=20,
            ),
        ])
        configuration_usability[
            "dynamic_project_adjacent_runtime_dependent"
        ] = (
            dynamic_result["counts"]["blocking"] == 0
            and not any(
                issue["code"] == "ADJACENT_REVIEWER_EXHAUSTED"
                for issue in dynamic_result["issues"]
            )
            and any(
                issue["code"] == "ADJACENT_REVIEWER_RUNTIME_DEPENDENT"
                and issue["severity"] == "warning"
                for issue in dynamic_result["issues"]
            )
        )
        project_policies = ConfigPolicy.search([
            ("target_model", "=", "project.project"),
            ("company_id", "in", [env.company.id, False]),
        ])
        dynamic_policy = project_policies[:1]
        for other_policy in project_policies - dynamic_policy:
            other_policy.write({
                "approval_required": False,
                "mode": "none",
            })
        dynamic_policy.step_ids.write({"active": False})
        dynamic_policy.write({
            "active": True,
            "approval_required": True,
            "mode": "linear",
            "step_ids": [
                (5, 0, 0),
                (0, 0, config_step(
                    "Configuration runtime project owner",
                    "project_manager",
                    sequence=10,
                )),
                (0, 0, config_step(
                    "Configuration runtime finance",
                    "finance_manager",
                    sequence=20,
                )),
            ],
        })
        working_project = env["project.project"].sudo().create({
            "name": "Configuration executable dynamic chain",
            "company_id": env.company.id,
            "user_id": dynamic_third_user.id,
        })
        working_reviews = working_project.with_context(
            skip_check_state_condition=True,
        ).request_validation().sorted("sequence")
        blocked_project = env["project.project"].sudo().create({
            "name": "Configuration exhausted dynamic chain",
            "company_id": env.company.id,
            "user_id": probe_independent_user.id,
        })
        blocked_rejected = False
        try:
            blocked_project.with_context(
                skip_check_state_condition=True,
            ).request_validation()
        except UserError:
            blocked_rejected = True
        configuration_usability[
            "dynamic_project_adjacent_runtime_oracle"
        ] = (
            bool(dynamic_policy)
            and len(working_reviews) == 2
            and working_reviews[0].reviewer_ids.ids
            == [dynamic_third_user.id]
            and working_reviews[1].reviewer_ids.ids
            == [probe_independent_user.id]
            and blocked_rejected
            and not blocked_project.review_ids
        )
    finally:
        dynamic_chain_scenario.rollback()
        env.invalidate_all()

    applicant_context_scenario = env.cr.savepoint()
    try:
        exact_company = env["res.company"].sudo().create({
            "name": "Configuration exact applicant company",
        })
        probe_independent_user.write({
            "company_ids": [(4, exact_company.id)],
        })
        dynamic_third_user.write({
            "company_ids": [(4, exact_company.id)],
        })
        probe_project_manager_group.write({"users": [(6, 0, [
            probe_independent_user.id,
            dynamic_third_user.id,
        ])]})
        probe_finance_group.write({"users": [(6, 0, [
            dynamic_third_user.id,
        ])]})
        exact_dynamic = ConfigurationDiagnostic.diagnose(
            ConfigPolicy.browse(),
            model=config_target_model,
            company=exact_company,
            proposed_steps=[
                config_step(
                    "Configuration exact project owner",
                    "project_manager",
                    sequence=10,
                ),
                config_step(
                    "Configuration exact finance",
                    "finance_manager",
                    sequence=20,
                ),
            ],
            approval_required=True,
            mode="linear",
        )
        configuration_usability[
            "all_invalid_contexts_not_safe"
        ] = (
            exact_dynamic["counts"]["blocking"] > 0
            and any(
                issue["code"] in {
                    "ADJACENT_REVIEWER_EXHAUSTED",
                    "APPLICANT_REVIEWER_EXHAUSTED",
                }
                and issue["blocking"]
                for issue in exact_dynamic["issues"]
            )
        )

        probe_other_user.write({
            "company_ids": [(4, exact_company.id)],
        })
        probe_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        probe_finance_group.write({"users": [(6, 0, [
            dynamic_third_user.id,
        ])]})
        contract_manager_group = env.ref(
            "smart_construction_core.group_sc_cap_contract_manager"
        ).sudo()
        contract_manager_group.write({"users": [(6, 0, [
            probe_other_user.id,
        ])]})
        project_user_group = env.ref(
            "project.group_project_user"
        ).sudo()
        probe_other_user.write({
            "groups_id": [(4, project_user_group.id)],
        })
        external_applicant = env["res.users"].sudo().with_context(
            no_reset_password=True
        ).create({
            "name": "Configuration external applicant probe",
            "login": "init_data_configuration_external_applicant_probe",
            "company_id": exact_company.id,
            "company_ids": [(6, 0, [exact_company.id])],
            "groups_id": [(6, 0, [
                env.ref("base.group_portal").id,
            ])],
        })
        applicant_only = ConfigurationDiagnostic.diagnose(
            ConfigPolicy.browse(),
            model=config_target_model,
            company=exact_company,
            proposed_steps=[
                config_step(
                    "Configuration exact applicant A",
                    "executive",
                    sequence=10,
                ),
                config_step(
                    "Configuration exact applicant B",
                    "finance_manager",
                    sequence=20,
                ),
                config_step(
                    "Configuration exact applicant C",
                    "contract_manager",
                    sequence=30,
                ),
            ],
            approval_required=True,
            mode="linear",
        )
        configuration_usability[
            "applicant_exhaustion_blocked"
        ] = any(
            issue["code"] == "APPLICANT_REVIEWER_EXHAUSTED"
            and issue["blocking"]
            for issue in applicant_only["issues"]
        )
        configuration_usability[
            "applicant_scope_excludes_external_accounts"
        ] = (
            external_applicant.share
            and configuration_usability[
                "applicant_exhaustion_blocked"
            ]
        )
        internal_applicant = env["res.users"].sudo().with_context(
            no_reset_password=True
        ).create({
            "name": "Configuration internal applicant probe",
            "login": "init_data_configuration_internal_applicant_probe",
            "company_id": exact_company.id,
            "company_ids": [(6, 0, [exact_company.id])],
            "groups_id": [(6, 0, [
                env.ref("base.group_user").id,
                project_user_group.id,
            ])],
        })
        applicant_runtime = ConfigurationDiagnostic.diagnose(
            ConfigPolicy.browse(),
            model=config_target_model,
            company=exact_company,
            proposed_steps=[
                config_step(
                    "Configuration runtime applicant A",
                    "executive",
                    sequence=10,
                ),
                config_step(
                    "Configuration runtime applicant B",
                    "finance_manager",
                    sequence=20,
                ),
                config_step(
                    "Configuration runtime applicant C",
                    "contract_manager",
                    sequence=30,
                ),
            ],
            approval_required=True,
            mode="linear",
        )
        configuration_usability[
            "applicant_scope_keeps_internal_runtime"
        ] = (
            internal_applicant.active
            and not internal_applicant.share
            and applicant_runtime["counts"]["blocking"] == 0
            and any(
                issue["code"] == "ADJACENT_REVIEWER_RUNTIME_DEPENDENT"
                and issue["severity"] == "warning"
                for issue in applicant_runtime["issues"]
            )
        )
        target_model_class = type(env[config_target_model])
        original_check_access_rights = (
            target_model_class.check_access_rights
        )

        def acl_probe_with_exception(
            records,
            operation,
            raise_exception=False,
        ):
            if (
                operation == "read"
                and records.env.uid == internal_applicant.id
            ):
                raise RuntimeError("synthetic ACL probe failure")
            return original_check_access_rights(
                records,
                operation,
                raise_exception=raise_exception,
            )

        target_model_class.check_access_rights = (
            acl_probe_with_exception
        )
        try:
            acl_scope = (
                ConfigurationDiagnostic._company_applicant_scope(
                    exact_company,
                    config_target_model,
                )
            )
            acl_exception_result = ConfigurationDiagnostic.diagnose(
                ConfigPolicy.browse(),
                model=config_target_model,
                company=exact_company,
                proposed_steps=[
                    config_step(
                        "Configuration ACL error applicant A",
                        "executive",
                        sequence=10,
                    ),
                    config_step(
                        "Configuration ACL error applicant B",
                        "finance_manager",
                        sequence=20,
                    ),
                    config_step(
                        "Configuration ACL error applicant C",
                        "contract_manager",
                        sequence=30,
                    ),
                ],
                approval_required=True,
                mode="linear",
            )
        finally:
            target_model_class.check_access_rights = (
                original_check_access_rights
            )
        configuration_usability[
            "applicant_scope_acl_exception_unconfirmed"
        ] = (
            internal_applicant
            not in acl_scope["eligible"]
            and internal_applicant in acl_scope["unknown"]
            and acl_exception_result["counts"]["blocking"] == 0
            and any(
                issue["code"] == "ADJACENT_REVIEWER_RUNTIME_DEPENDENT"
                and issue["severity"] == "warning"
                for issue in acl_exception_result["issues"]
            )
        )
    finally:
        applicant_context_scenario.rollback()
        env.invalidate_all()

    single_config_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        single_result = config_diagnose([
            config_step("Configuration single reviewer", "executive"),
        ])
        configuration_usability["single_reviewer_warns"] = (
            single_result["counts"]["blocking"] == 0
            and any(
                issue["code"] == "SINGLE_REVIEWER_APPLICANT_RISK"
                and issue["severity"] == "warning"
                for issue in single_result["issues"]
            )
            and not any(
                issue["code"] in {
                    "ADJACENT_REVIEWER_EXHAUSTED",
                    "ADJACENT_REVIEWER_RUNTIME_DEPENDENT",
                    "APPLICANT_REVIEWER_EXHAUSTED",
                }
                for issue in single_result["issues"]
            )
        )
    finally:
        single_config_scenario.rollback()
        env.invalidate_all()

    adjacent_config_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        probe_finance_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        adjacent_result = config_diagnose([
            config_step(
                "Configuration adjacent first",
                "executive",
                sequence=10,
            ),
            config_step(
                "Configuration adjacent second",
                "finance_manager",
                sequence=20,
            ),
        ])
        configuration_usability["adjacent_exhaustion_blocked"] = any(
            issue["code"] == "ADJACENT_REVIEWER_EXHAUSTED"
            and issue["blocking"]
            for issue in adjacent_result["issues"]
        )
    finally:
        adjacent_config_scenario.rollback()
        env.invalidate_all()

    coalesced_config_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
        ])]})
        coalesced_result = config_diagnose([
            config_step(
                "Configuration coalesced first",
                "executive",
                sequence=10,
            ),
            config_step(
                "Configuration coalesced second",
                "executive",
                sequence=20,
            ),
        ])
        configuration_usability["same_group_steps_coalesced"] = (
            not any(
                issue["code"] == "ADJACENT_REVIEWER_EXHAUSTED"
                for issue in coalesced_result["issues"]
            )
            and bool(coalesced_result["coverage"])
            and all(
                len(row["matched_levels"]) == 1
                for row in coalesced_result["coverage"]
            )
        )
    finally:
        coalesced_config_scenario.rollback()
        env.invalidate_all()

    amount_config_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [admin.id])]})
        probe_finance_group.write({"users": [(6, 0, [
            probe_independent_user.id,
        ])]})
        contract_manager_group = env.ref(
            "smart_construction_core.group_sc_cap_contract_manager"
        ).sudo()
        contract_manager_group.write({"users": [(6, 0, [
            dynamic_third_user.id,
        ])]})
        amount_requester = env["res.users"].sudo().with_context(
            no_reset_password=True
        ).create({
            "name": "Amount overlap ordinary requester probe",
            "login": "init_data_amount_overlap_requester_probe",
            "company_id": env.company.id,
            "company_ids": [(6, 0, [env.company.id])],
            "groups_id": [(6, 0, [
                env.ref("base.group_user").id,
                env.ref("project.group_project_user").id,
            ])],
        })
        overlap_result = config_diagnose([
            config_step(
                "Configuration amount base",
                "executive",
                sequence=10,
            ),
            config_step(
                "Configuration amount finance",
                "finance_manager",
                sequence=20,
                amount_min=100.0,
            ),
            config_step(
                "Configuration amount contract",
                "contract_manager",
                sequence=30,
                amount_min=500.0,
            ),
        ])
        configuration_usability["amount_overlap_reported"] = (
            overlap_result["counts"]["blocking"] == 0
            and amount_requester.active
            and env.company.id in amount_requester.company_ids.ids
            and any(
                issue["code"] == "AMOUNT_RANGE_OVERLAP"
                for issue in overlap_result["issues"]
            )
            and any(
                row["conditioned_overlap"]
                and len(row["matched_levels"]) == 3
                for row in overlap_result["coverage"]
            )
        )
        gap_result = config_diagnose([
            config_step(
                "Configuration amount gap",
                "executive",
                amount_max=100.0,
            ),
        ])
        configuration_usability["amount_gap_blocked"] = any(
            issue["code"] == "AMOUNT_COVERAGE_GAP"
            and issue["blocking"]
            for issue in gap_result["issues"]
        )
    finally:
        amount_config_scenario.rollback()
        env.invalidate_all()

    flight_config_scenario = env.cr.savepoint()
    try:
        probe_group.write({"users": [(6, 0, [
            admin.id,
            probe_independent_user.id,
        ])]})
        flight_policy = ConfigPolicy.create({
            "name": "Configuration in-flight probe",
            "code": "init_data_04b_configuration_inflight_probe",
            "target_model": config_target_model,
            "company_id": env.company.id,
            "approval_required": True,
            "mode": "single",
            "step_ids": [(0, 0, config_step(
                "Configuration in-flight step",
                "executive",
            ))],
        })
        flight_task = env["project.task"].sudo().create({
            "name": "Configuration diagnostic in-flight task",
            "project_id": variation_project.id,
        })
        flight_review = flight_task.with_context(
            skip_check_state_condition=True,
        ).request_validation()
        flight_result = ConfigurationDiagnostic.diagnose(
            flight_policy,
            model=config_target_model,
            company=env.company,
        )
        configuration_usability["in_flight_impact_visible"] = (
            bool(flight_review)
            and flight_result["in_flight"]["review_count"] >= 1
            and flight_result["in_flight"]["preserved_count"]
            == flight_result["in_flight"]["review_count"]
            and flight_review.id in {
                row["id"] for row in flight_result["in_flight"]["records"]
            }
        )
    finally:
        flight_config_scenario.rollback()
        env.invalidate_all()

    dynamic_reviewer_eligibility["facts_preserved"] = all(
        dynamic_reviewer_eligibility.get(key) is True
        for key in (
            "project_owner_changed_blocked",
            "inactive_user_blocked",
            "role_revoked_blocked",
            "company_lost_blocked",
            "adjacent_change_blocked",
        )
    )
finally:
    probe_savepoint.rollback()
    env.invalidate_all()

post_group = env.ref(
    "smart_construction_core.group_sc_cap_executive_approver"
).sudo()
reviewer_guard["rollback_verified"] = (
    env["sc.approval.policy"].sudo().search_count([
        ("code", "=", probe_code),
    ]) == 0
    and set(post_group.users.ids) == probe_group_users_before
    and env["tier.review"].sudo().search_count([]) == review_count_before
)
post_finance_group = env.ref(
    "smart_construction_core.group_sc_cap_finance_manager"
).sudo()
in_flight_definition["rollback_verified"] = (
    set(post_finance_group.users.ids) == probe_finance_group_users_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
)
post_admin = env.ref("base.user_admin").sudo()
company_scoped_reviewers["rollback_verified"] = (
    env["res.company"].sudo().search_count([
        ("id", "=", probe_company_b_id),
    ]) == 0
    and env["res.users"].sudo().with_context(active_test=False).search_count([
        ("id", "=", probe_other_user_id),
    ]) == 0
    and set(post_finance_group.users.ids) == probe_finance_group_users_before
    and (post_admin.company_id.id or 0) == admin_company_before
    and set(post_admin.company_ids.ids) == admin_companies_before
    and env["res.company"].sudo().search_count([]) == company_count_before
    and env["res.users"].sudo().with_context(
        active_test=False
    ).search_count([]) == user_count_before
)
self_approval["rollback_verified"] = (
    env["res.users"].sudo().with_context(active_test=False).search_count([
        ("id", "=", probe_independent_user_id),
    ]) == 0
    and set(post_finance_group.users.ids) == probe_finance_group_users_before
    and env["res.users"].sudo().with_context(
        active_test=False
    ).search_count([]) == user_count_before
)
post_project_manager_group = env.ref(
    "smart_construction_core.group_sc_cap_project_manager"
).sudo()
project_owner_approval["rollback_verified"] = (
    set(post_project_manager_group.users.ids)
    == probe_project_manager_users_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
)
consecutive_same_group["rollback_verified"] = (
    env["sc.approval.policy"].sudo().search_count([
        ("code", "=", "init_data_04c_definition_reconciliation_probe"),
    ]) == 0
    and env["tier.review"].sudo().search_count([]) == review_count_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
)
dynamic_reviewer_eligibility["rollback_verified"] = (
    env["sc.approval.policy"].sudo().search_count([
        ("code", "=", "init_data_04c_definition_reconciliation_probe"),
    ]) == 0
    and env["tier.review"].sudo().search_count([]) == review_count_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
    and env["res.users"].sudo().with_context(
        active_test=False
    ).search_count([]) == user_count_before
    and set(post_group.users.ids) == probe_group_users_before
    and set(post_finance_group.users.ids) == probe_finance_group_users_before
    and set(post_project_manager_group.users.ids)
    == probe_project_manager_users_before
)
consecutive_reviewer_dedupe["rollback_verified"] = (
    set(post_finance_group.users.ids) == probe_finance_group_users_before
    and env["tier.review"].sudo().search_count([]) == review_count_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
)
unified_variation_approval["rollback_verified"] = (
    env["sc.approval.policy"].sudo().search_count([
        ("code", "in", [
            "init_data_04c_site_variation_runtime_probe",
            "init_data_04c_contract_change_runtime_probe",
        ]),
    ]) == 0
    and env["tier.review"].sudo().search_count([]) == review_count_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
)
configuration_usability["rollback_verified"] = (
    env["sc.approval.policy"].sudo().search_count([
        ("target_model", "=", "project.task"),
    ]) == configuration_policy_before
    and set(post_group.users.ids) == probe_group_users_before
    and set(post_finance_group.users.ids) == probe_finance_group_users_before
    and env["tier.review"].sudo().search_count([]) == review_count_before
    and env["tier.definition"].sudo().with_context(
        active_test=False
    ).search_count([]) == tier_definition_count_before
)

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
    "initial_approval_instance_count": env["tier.review"].sudo().search_count([]),
    "source_policy_xmlid_count": len(source_policy_xmlids),
    "source_step_xmlid_count": len(source_step_xmlids),
    "installed_role_catalog_count": len(installed_role_catalog),
    "installed_enterprise_role_count": sum(
        1 for row in installed_role_catalog if row["enterprise_role"]
    ),
    "installed_business_role_count": len(installed_business_roles),
}
payload = {
    "schema": "sce.init_data_04c.approval_runtime_evidence.v6",
    "database_role": "disposable_standard",
    "database": env.cr.dbname,
    "environment_company_id": int(env.company.id or 0),
    "approval_xmlids": approval_xmlids,
    "missing_source_step_xmlids": missing_step_xmlids,
    "policies": policies,
    "approval_scopes": scopes,
    "installed_role_catalog": installed_role_catalog,
    "installed_business_roles": installed_business_roles,
    "tier_definitions": tier_definitions,
    "reviewer_guard": reviewer_guard,
    "in_flight_definition": in_flight_definition,
    "company_scoped_reviewers": company_scoped_reviewers,
    "self_approval": self_approval,
    "project_owner_approval": project_owner_approval,
    "consecutive_same_group": consecutive_same_group,
    "dynamic_reviewer_eligibility": dynamic_reviewer_eligibility,
    "configuration_usability": configuration_usability,
    "consecutive_reviewer_dedupe": consecutive_reviewer_dedupe,
    "unified_variation_approval": unified_variation_approval,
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


def validate_runtime_readback_database(
    readback: dict[str, Any],
    expected_database: str,
) -> dict[str, Any]:
    observed_database = str(readback.get("database") or "")
    if observed_database != expected_database:
        raise AuditError(
            "runtime approval readback database identity mismatch: "
            f"expected={expected_database} observed={observed_database or '<missing>'}"
        )
    return {
        "expected_database": expected_database,
        "observed_database": observed_database,
        "matched": True,
    }


def validate_runtime_initialization_contract(
    readback: dict[str, Any],
) -> None:
    """Reject an installation that contradicts the XML-owned default contract."""
    constants = parse_policy_constants()
    xml_records, functions = parse_approval_xml()
    policies, effective_steps, replaced_xmlids = build_policy_facts(
        constants,
        xml_records,
        runtime=readback,
    )
    server_actions = parse_approval_server_actions()
    tier_analysis = analyze_tier_definitions(
        policies,
        effective_steps,
        readback,
        constants,
        server_actions["mapping"],
    )
    runtime_summary = readback.get("summary", {})
    scopes = {
        row.get("scope_key"): row
        for row in readback.get("approval_scopes", [])
    }
    errors: list[str] = []
    if constants.get("USER_VISIBLE_APPROVAL_TEMPLATES"):
        errors.append("Python approval templates are still declared")
    if constants.get("APPLY_USER_VISIBLE_APPROVAL_TEMPLATES_PRESENT"):
        errors.append("Python approval template initializer is still present")
    if any(
        row.get("model") == "sc.approval.policy"
        and row.get("method")
        in {"write", "search", "apply_user_visible_approval_templates"}
        for row in functions
    ):
        errors.append("XML still rewrites or replaces approval policy initialization data")
    if replaced_xmlids:
        errors.append(
            f"source XMLIDs replaced on install: {len(replaced_xmlids)}"
        )
    if int(runtime_summary.get("policy_count") or 0) != len(policies):
        errors.append("installed policy count differs from XML declarations")
    if int(runtime_summary.get("step_count") or 0) != len(effective_steps):
        errors.append("installed step count differs from XML declarations")
    if runtime_summary.get("missing_source_step_xmlids"):
        errors.append("installed database is missing source step XMLIDs")
    if int(runtime_summary.get("xmlidless_approval_steps") or 0) != 0:
        errors.append("installed database contains XMLID-less approval steps")
    for policy in policies:
        source_step_count = sum(
            1
            for step in effective_steps
            if step["policy_code"] == policy["code"]
        )
        if policy["xml_approval_required"]:
            errors.append(f"XML policy {policy['code']} is enabled by default")
        if policy["xml_mode"] != "none":
            errors.append(
                f"XML policy {policy['code']} mode is {policy['xml_mode']}, expected none"
            )
        if source_step_count != 1:
            errors.append(
                f"XML policy {policy['code']} has {source_step_count} suggested steps"
            )
        if policy["effective_approval_required"]:
            errors.append(f"policy {policy['code']} is enabled by default")
        if policy["effective_mode"] != "none":
            errors.append(
                f"policy {policy['code']} mode is {policy['effective_mode']}, expected none"
            )
        if int(policy["effective_step_count"] or 0) != 1:
            errors.append(
                f"policy {policy['code']} has {policy['effective_step_count']} steps"
            )
    for policy in readback.get("policies", []):
        if not policy.get("active"):
            errors.append(
                f"installed policy {policy.get('code')} is archived instead of configurable"
            )
        if policy.get("template_marker"):
            errors.append(
                f"installed policy {policy.get('code')} carries a removed template marker"
            )
        if int(policy.get("step_count") or 0) != 1:
            errors.append(
                f"installed policy {policy.get('code')} does not have one suggested step"
            )
    if tier_analysis["verification_status"] != "VERIFIED":
        errors.append("installed Tier Definitions do not match XML steps exactly")
    if tier_analysis["runtime_active_count"] != 0:
        errors.append("an approval Tier Definition is enabled by default")
    if tier_analysis["inactive_orphans"]:
        errors.append("installation created inactive orphan Tier Definitions")
    if int(runtime_summary.get("initial_approval_instance_count") or 0) != 0:
        errors.append("fresh installation created approval instances")
    if len(scopes) != len(constants["APPROVAL_SCOPE_GROUP_XMLIDS"]):
        errors.append("installed approval scope count differs from policy declarations")
    for scope_key, label in constants["APPROVAL_SCOPE_LABELS"].items():
        installed = scopes.get(scope_key)
        if not installed or installed.get("name") != label:
            errors.append(
                f"approval scope {scope_key} label differs from policy selection"
            )
    if errors:
        raise AuditError(
            "runtime approval initialization contract mismatch: "
            + "; ".join(errors)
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
    attempt_output = output / "attempts" / database
    if attempt_output.exists():
        raise AuditError(
            f"runtime capture attempt directory already exists: {_relative(attempt_output)}"
        )
    attempt_output.mkdir(parents=True, exist_ok=False)
    capture_dir = attempt_output / "capture-output"
    capture_dir.mkdir(parents=True, exist_ok=False)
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
            output=attempt_output,
        )
        returncode = governed._run(
            command,
            environment,
            attempt_output / "capture.log",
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
        database_identity = validate_runtime_readback_database(
            readback, database
        )
    finally:
        if cleanup == "delete_pending":
            cleanup = governed._drop_database(
                profile, environment, database, attempt_output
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
    readback["database_identity"] = database_identity
    readback["capture_attempt_output"] = _relative(attempt_output)
    readback["capture_log"] = _relative(attempt_output / "capture.log")
    for filename, key in (
        ("install.log", "install_log_sha256"),
        ("capture.log", "capture_log_sha256"),
        ("drop-database.log", "cleanup_log_sha256"),
    ):
        path = attempt_output / filename
        if path.is_file():
            readback[key] = hashlib.sha256(path.read_bytes()).hexdigest()
    readback["verification_status"] = (
        "VERIFIED"
        if cleanup == "removed"
        and readback.get("database")
        == readback["database_identity"]["expected_database"]
        else "NOT_VERIFIED"
    )
    if readback["verification_status"] == "VERIFIED":
        validate_runtime_initialization_contract(readback)
        RUNTIME_READBACK.parent.mkdir(parents=True, exist_ok=True)
        RUNTIME_READBACK.write_text(
            json.dumps(readback, ensure_ascii=False, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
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
