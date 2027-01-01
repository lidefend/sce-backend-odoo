#!/usr/bin/env python3
"""Read-only inventory of product initialization-data producers and facts.

The static inventory never imports Odoo modules. The runtime commands install the
declared standard and demo module sets into disposable databases in the existing
local.clean carrier, capture database facts, and remove those databases again.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Iterable
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
MODULE_SETS = ROOT / "config/tenant/module_sets.v1.json"
ENV_FILE = Path("/home/lidefend/workspace/sce-backend-odoo/.env.local.clean")
OUTPUT_DIR = ROOT / "docs/audit/init_data_01"
STATIC_JSON = OUTPUT_DIR / "init_data_fact_inventory.json"
STATIC_CSV = OUTPUT_DIR / "init_data_fact_inventory.csv"
STATIC_MD = OUTPUT_DIR / "init_data_fact_inventory.md"
RUNTIME_ROOT = ROOT / ".runtime/init-data-audit"
REQUIRED_FIELDS = (
    "module",
    "model",
    "xmlid",
    "name",
    "declared_count",
    "installed_count",
    "generation_method",
    "generation_time",
    "effective_scope",
    "business_usage",
    "user_maintenance_entry",
    "upgrade_strategy",
    "data_layer",
    "recommendation",
)
REMEDIATION_CLASSES = {
    "KEEP",
    "NORMALIZE",
    "COMPLETE",
    "MERGE",
    "TEMPLATE",
    "ISOLATE",
    "REMOVE",
}
TECHNICAL_MODELS = {
    "ir.actions.act_window",
    "ir.actions.client",
    "ir.actions.server",
    "ir.config_parameter",
    "ir.cron",
    "ir.model.access",
    "ir.rule",
    "ir.ui.menu",
    "ir.ui.view",
    "res.groups",
}
AUTO_METADATA_MODELS = {
    "ir.model",
    "ir.model.access",
    "ir.model.constraint",
    "ir.model.fields",
    "ir.model.fields.selection",
    "ir.model.inherit",
}
MECHANISM_GENERATED_MODELS = {"mail.alias"}
INDUSTRY_REFERENCE_MODELS = {
    "account.payment.term",
    "product.category",
    "project.category",
    "res.partner.category",
    "sc.dictionary.item",
    "uom.category",
    "uom.uom",
}
CSV_MODEL_ID_FIELD = "model_id:id"
INITIALIZATION_SOURCE_SUFFIXES = {
    ".csv",
    ".json",
    ".po",
    ".pot",
    ".py",
    ".xml",
    ".yaml",
    ".yml",
}
TEMPLATE_MODELS = {
    "approval.policy",
    "approval.scope",
    "ir.sequence",
    "project.project.stage",
    "project.stage.requirement.item",
    "sc.business.role",
    "sc.business.role.capability.group",
    "sc.capability.group",
    "sc.product.scenario",
}
ENTERPRISE_MODELS = {
    "hr.department",
    "hr.employee",
    "hr.job",
    "res.company",
    "res.users",
}
BUSINESS_RECORD_PREFIXES = (
    "account.",
    "construction.",
    "contract.",
    "expense.",
    "finance.",
    "material.",
    "payment.",
    "project.project",
    "project.task",
    "purchase.",
    "sc.contract",
    "sc.cost",
    "sc.payment",
    "settlement.",
    "stock.",
)
PLACEHOLDER_NAMES = {
    "基础项目类型",
    "基础项目类别",
    "基础合同",
    "测试",
    "示例",
    "demo",
    "test",
}
CJK_RE = re.compile(r"[\u3400-\u9fff]")
ASCII_WORD_RE = re.compile(r"[A-Za-z]")
TECHNICAL_NAME_RE = re.compile(r"(^|[_\-.])base([_\-. ]|$)|^base_", re.I)
ENV_MODEL_RE = re.compile(r"^env\[\s*['\"]([a-z][a-z0-9_.]+)['\"]\s*\]")
SAFE_DB_RE = re.compile(r"^(sc_init_std_[a-f0-9]{12}|sc_demo_init_audit_[a-f0-9]{12})$")
SAFE_PROJECT_RE = re.compile(r"^sc-[a-z0-9-]+$")


@dataclass(frozen=True)
class ModuleManifest:
    module: str
    path: Path
    payload: dict[str, Any]

    @property
    def data_files(self) -> tuple[str, ...]:
        values: list[str] = []
        for key in ("data", "init_xml", "update_xml", "demo"):
            raw = self.payload.get(key, [])
            if isinstance(raw, (list, tuple)):
                values.extend(str(item) for item in raw)
        return tuple(dict.fromkeys(values))


@dataclass
class SourceFact:
    fact_id: str
    module: str
    model: str
    xmlid: str
    name: str
    code: str
    source_file: str
    source_ref: str
    generation_method: str
    generation_time: str
    declared_count: int | None
    installed_count: int | None
    noupdate: bool | None
    effective_scope: str
    business_usage: str
    user_maintenance_entry: str
    upgrade_strategy: str
    data_layer: str
    recommendation: str
    review_status: str = "provisional"
    issues: list[str] = field(default_factory=list)
    installed_model_mismatch: str = ""
    record_name: str = ""

    def to_row(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["issues"] = ";".join(self.issues)
        return payload


def _literal(path: Path) -> Any:
    try:
        return ast.literal_eval(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, ValueError) as exc:
        raise ValueError(f"invalid Python literal: {path.relative_to(ROOT)}") from exc


def read_module_sets(root: Path = ROOT) -> dict[str, list[str]]:
    path = root / MODULE_SETS.relative_to(ROOT)
    payload = json.loads(path.read_text(encoding="utf-8"))
    result: dict[str, list[str]] = {}
    for key in ("product_modules", "demo_modules", "acceptance_modules"):
        values = payload.get(key)
        if not isinstance(values, list) or not values or any(
            not isinstance(item, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", item)
            for item in values
        ):
            raise ValueError(f"invalid module set: {key}")
        result[key] = values
    return result


def manifest_path(root: Path, module: str) -> Path:
    for folder in ("addons", "demo_addons"):
        candidate = root / folder / module / "__manifest__.py"
        if candidate.is_file():
            return candidate
    raise ValueError(f"module manifest not found: {module}")


def read_manifest(root: Path, module: str) -> ModuleManifest:
    path = manifest_path(root, module)
    payload = _literal(path)
    if not isinstance(payload, dict) or payload.get("installable", True) is not True:
        raise ValueError(f"invalid or non-installable manifest: {module}")
    depends = payload.get("depends", [])
    if not isinstance(depends, (list, tuple)) or any(not isinstance(item, str) for item in depends):
        raise ValueError(f"invalid module dependencies: {module}")
    return ModuleManifest(module=module, path=path, payload=payload)


def repository_modules(root: Path = ROOT) -> dict[str, ModuleManifest]:
    result: dict[str, ModuleManifest] = {}
    for folder in ("addons", "demo_addons"):
        for path in sorted((root / folder).glob("*/__manifest__.py")):
            module = path.parent.name
            result[module] = read_manifest(root, module)
    return result


def dependency_closure(manifests: dict[str, ModuleManifest], roots: Iterable[str]) -> set[str]:
    closure: set[str] = set()
    pending = list(roots)
    while pending:
        module = pending.pop()
        if module in closure:
            continue
        closure.add(module)
        manifest = manifests.get(module)
        if manifest:
            pending.extend(str(dep) for dep in manifest.payload.get("depends", []))
    return closure


def _field_values(record: ET.Element) -> dict[str, str]:
    result: dict[str, str] = {}
    for child in record:
        if child.tag != "field":
            continue
        name = child.attrib.get("name", "").strip()
        if not name:
            continue
        if "ref" in child.attrib:
            value = child.attrib["ref"]
        elif "eval" in child.attrib:
            value = child.attrib["eval"]
        else:
            value = "".join(child.itertext()).strip()
        result[name] = value
    return result


def _pick_name(values: dict[str, str]) -> str:
    for key in ("name", "display_name", "complete_name", "login", "code"):
        value = " ".join(str(values.get(key, "")).split())
        if value:
            return value
    return ""


def _pick_code(values: dict[str, str]) -> str:
    for key in ("code", "technical_name", "key", "sequence_code", "prefix"):
        value = " ".join(str(values.get(key, "")).split())
        if value:
            return value
    return ""


def parse_xml_file(
    root: Path,
    module: str,
    source: Path,
    *,
    generation_method: str = "xml",
) -> tuple[list[SourceFact], list[tuple[str, str]]]:
    try:
        tree = ET.parse(source)
    except ET.ParseError as exc:
        raise ValueError(f"invalid XML: {source.relative_to(root)}") from exc
    facts: list[SourceFact] = []
    actions: list[tuple[str, str]] = []

    def walk(parent: ET.Element, inherited_noupdate: bool) -> None:
        for node in list(parent):
            noupdate = inherited_noupdate
            if node.tag in {"data", "odoo"}:
                noupdate = noupdate or node.attrib.get("noupdate", "0") in {"1", "true", "True"}
            if node.tag in {"record", "menuitem", "template"}:
                model = node.attrib.get("model", "").strip()
                record_id = node.attrib.get("id", "").strip()
                values = _field_values(node)
                if node.tag == "menuitem":
                    model = "ir.ui.menu"
                    values["name"] = node.attrib.get("name", "")
                    values["action"] = node.attrib.get("action", "")
                    values["parent_id"] = node.attrib.get("parent", "")
                elif node.tag == "template":
                    model = "ir.ui.view"
                    values["name"] = node.attrib.get("name", "")
                if model:
                    xmlid = (
                        record_id
                        if record_id and "." in record_id
                        else (f"{module}.{record_id}" if record_id else "")
                    )
                    fact = SourceFact(
                        fact_id=f"xml:{source.relative_to(root)}:{record_id or len(facts)}",
                        module=module,
                        model=model,
                        xmlid=xmlid,
                        name=_pick_name(values),
                        code=_pick_code(values),
                        source_file=str(source.relative_to(root)),
                        source_ref=record_id,
                        generation_method=generation_method,
                        generation_time="module_install_and_upgrade",
                        declared_count=1,
                        installed_count=None,
                        noupdate=noupdate,
                        effective_scope=scope_for_model(model),
                        business_usage="",
                        user_maintenance_entry="",
                        upgrade_strategy=(
                            "preserve_existing_values_no_update"
                            if noupdate
                            else "module_owned_update_on_upgrade"
                        ),
                        data_layer="",
                        recommendation="",
                    )
                    facts.append(fact)
                    if model == "ir.actions.act_window" and values.get("res_model"):
                        actions.append((xmlid, values["res_model"]))
            elif node.tag == "function":
                name = node.attrib.get("name", "") or node.attrib.get("model", "")
                facts.append(
                    SourceFact(
                        fact_id=f"xml_function:{source.relative_to(root)}:{len(facts)}",
                        module=module,
                        model=node.attrib.get("model", "UNKNOWN"),
                        xmlid="",
                        name=name,
                        code="",
                        source_file=str(source.relative_to(root)),
                        source_ref=name,
                        generation_method="xml_function",
                        generation_time="module_install_and_upgrade",
                        declared_count=None,
                        installed_count=None,
                        noupdate=noupdate,
                        effective_scope="dynamic",
                        business_usage="",
                        user_maintenance_entry="",
                        upgrade_strategy="python_callable_idempotence_review",
                        data_layer="",
                        recommendation="",
                    )
                )
            walk(node, noupdate)

    walk(tree.getroot(), tree.getroot().attrib.get("noupdate", "0") in {"1", "true", "True"})
    return facts, actions


def parse_csv_file(root: Path, module: str, source: Path) -> list[SourceFact]:
    facts: list[SourceFact] = []
    with source.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or "id" not in reader.fieldnames:
            return facts
        for index, raw in enumerate(reader, start=1):
            record_id = str(raw.get("id") or "").strip()
            target_model = csv_target_model(raw)
            if not target_model or not record_id:
                continue
            model = "ir.model.access" if CSV_MODEL_ID_FIELD in reader.fieldnames else str(raw.get("model") or "").strip()
            if not model:
                continue
            name = _pick_name({key: str(value or "") for key, value in raw.items()})
            code = _pick_code({key: str(value or "") for key, value in raw.items()})
            issues = [f"target_model={target_model}"] if model == "ir.model.access" else []
            facts.append(
                SourceFact(
                    fact_id=f"csv:{source.relative_to(root)}:{index}",
                    module=module,
                    model=model,
                    xmlid=f"{module}.{record_id}",
                    name=name,
                    code=code,
                    source_file=str(source.relative_to(root)),
                    source_ref=record_id,
                    generation_method="csv",
                    generation_time="module_install_and_upgrade",
                    declared_count=1,
                    installed_count=None,
                    noupdate=False,
                    effective_scope=scope_for_model(model),
                    business_usage="",
                    user_maintenance_entry="",
                    upgrade_strategy="module_owned_update_on_upgrade",
                    data_layer="",
                    recommendation="",
                    issues=issues,
                )
            )
    return facts


def csv_target_model(raw: dict[str, Any]) -> str:
    explicit = str(raw.get("model") or "").strip()
    if explicit:
        return explicit
    reference = str(raw.get(CSV_MODEL_ID_FIELD) or "").strip()
    if not reference:
        return ""
    external_id = reference.rsplit(".", 1)[-1]
    if external_id.startswith("model_"):
        external_id = external_id[len("model_"):]
    return external_id.replace("_", ".")


def initialization_source_files(
    root: Path,
    manifests: dict[str, ModuleManifest],
    modules: Iterable[str],
) -> list[str]:
    files: set[str] = set()
    for module in sorted(set(modules)):
        manifest = manifests[module]
        files.add(str(manifest.path.relative_to(root)))
        module_root = manifest.path.parent
        for path in module_root.rglob("*"):
            if not path.is_file() or path.is_symlink():
                continue
            relative = path.relative_to(module_root)
            if "__pycache__" in relative.parts:
                continue
            if "tests" in relative.parts or "static" in relative.parts:
                continue
            if path.suffix.lower() not in INITIALIZATION_SOURCE_SUFFIXES:
                continue
            files.add(str(path.relative_to(root)))
    files.add(str((root / "config/tenant/module_sets.v1.json").relative_to(root)))
    return sorted(files)


def initialization_source_digest(root: Path, files: Iterable[str]) -> str:
    digest = hashlib.sha256()
    for relative in sorted(set(files)):
        path = root / relative
        digest.update(relative.encode())
        digest.update(b"\0")
        digest.update(path.read_bytes() if path.is_file() else b"missing")
        digest.update(b"\0")
    return digest.hexdigest()


def _python_files(module_root: Path, *, include_tests: bool = False) -> list[Path]:
    files: list[Path] = []
    for path in sorted(module_root.rglob("*.py")):
        relative = path.relative_to(module_root)
        if "__pycache__" in relative.parts:
            continue
        if not include_tests and ("tests" in relative.parts or "migrations" in relative.parts):
            continue
        files.append(path)
    return files


def _env_models(node: ast.AST) -> set[str]:
    models: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Subscript):
            value = child.value
            sl = child.slice
            if isinstance(value, ast.Name) and value.id == "env" and isinstance(sl, ast.Constant):
                if isinstance(sl.value, str) and re.fullmatch(r"[a-z][a-z0-9_.]+", sl.value):
                    models.add(sl.value)
        elif isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute):
            owner = child.func.value
            if (
                isinstance(owner, ast.Attribute)
                and owner.attr == "env"
                and isinstance(owner.value, ast.Name)
                and isinstance(child.func.attr, str)
            ):
                pass
    return models


def _function_node(path: Path, function_name: str) -> ast.AST | None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError):
        return None
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function_name:
            return node
    return None


def hook_facts(root: Path, manifest: ModuleManifest) -> list[SourceFact]:
    facts: list[SourceFact] = []
    module_root = manifest.path.parent
    python_files = _python_files(module_root)
    for hook_name in ("pre_init_hook", "post_init_hook"):
        function_name = manifest.payload.get(hook_name)
        if not isinstance(function_name, str) or not function_name:
            continue
        node = next(
            (
                candidate
                for path in python_files
                if (candidate := _function_node(path, function_name)) is not None
            ),
            None,
        )
        source = next((path for path in python_files if _function_node(path, function_name)), manifest.path)
        models = sorted(_env_models(node)) if node is not None else []
        if not models:
            models = ["UNKNOWN"]
        for model in models:
            facts.append(
                SourceFact(
                    fact_id=f"hook:{manifest.module}:{function_name}:{model}",
                    module=manifest.module,
                    model=model,
                    xmlid="",
                    name=function_name,
                    code="",
                    source_file=str(source.relative_to(root)),
                    source_ref=function_name,
                    generation_method=hook_name,
                    generation_time="module_install",
                    declared_count=None,
                    installed_count=None,
                    noupdate=None,
                    effective_scope=scope_for_model(model),
                    business_usage="",
                    user_maintenance_entry="",
                    upgrade_strategy="python_hook_idempotence_and_upgrade_review",
                    data_layer="",
                    recommendation="",
                )
            )
    return facts


def migration_facts(root: Path, manifest: ModuleManifest) -> list[SourceFact]:
    facts: list[SourceFact] = []
    for path in sorted((manifest.path.parent / "migrations").glob("*/*.py")):
        try:
            node = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            node = ast.Module(body=[], type_ignores=[])
        models = sorted(_env_models(node)) or ["UNKNOWN"]
        for model in models:
            facts.append(
                SourceFact(
                    fact_id=f"migration:{manifest.module}:{path.relative_to(root)}:{model}",
                    module=manifest.module,
                    model=model,
                    xmlid="",
                    name=path.name,
                    code="",
                    source_file=str(path.relative_to(root)),
                    source_ref=path.name,
                    generation_method="migration",
                    generation_time="module_upgrade",
                    declared_count=None,
                    installed_count=None,
                    noupdate=None,
                    effective_scope=scope_for_model(model),
                    business_usage="",
                    user_maintenance_entry="",
                    upgrade_strategy="versioned_python_migration",
                    data_layer="",
                    recommendation="",
                )
            )
    return facts


def seed_facts(root: Path, manifest: ModuleManifest) -> list[SourceFact]:
    facts: list[SourceFact] = []
    seed_root = manifest.path.parent / "seed"
    if not seed_root.is_dir():
        return facts
    profiles = seed_profiles(seed_root / "registry.py")
    profile_by_step: dict[str, list[str]] = {}
    for profile, steps in profiles.items():
        for step in steps:
            profile_by_step.setdefault(step, []).append(profile)
    for path in sorted((seed_root / "steps").glob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        step_name = path.stem.removeprefix("step_")
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Name) or func.id != "SeedStep":
                continue
            for keyword in node.keywords:
                if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                    step_name = str(keyword.value.value)
        models = sorted(_env_models(tree)) or ["UNKNOWN"]
        for model in models:
            profiles_for_step = sorted(profile_by_step.get(step_name, []))
            facts.append(
                SourceFact(
                    fact_id=f"seed:{manifest.module}:{step_name}:{model}",
                    module=manifest.module,
                    model=model,
                    xmlid="",
                    name=step_name,
                    code="",
                    source_file=str(path.relative_to(root)),
                    source_ref=step_name,
                    generation_method="seed_step",
                    generation_time=(
                        "explicit_seed_execution"
                        if profiles_for_step
                        else "registered_seed_step_not_in_profile"
                    ),
                    declared_count=None,
                    installed_count=None,
                    noupdate=None,
                    effective_scope=scope_for_model(model),
                    business_usage="",
                    user_maintenance_entry="",
                    upgrade_strategy="python_seed_idempotence_and_profile_review",
                    data_layer="",
                    recommendation="",
                    issues=(
                        [f"profiles={','.join(profiles_for_step)}"]
                        if profiles_for_step
                        else ["not_registered_in_declared_profile"]
                    ),
                )
            )
    return facts


def seed_profiles(path: Path) -> dict[str, list[str]]:
    if not path.is_file():
        return {}
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}
    profiles: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        if not any(isinstance(target, ast.Name) and target.id == "_PROFILES" for target in targets):
            continue
        try:
            value = ast.literal_eval(node.value)
        except ValueError:
            continue
        if isinstance(value, dict):
            for key, steps in value.items():
                if isinstance(key, str) and isinstance(steps, list) and all(
                    isinstance(step, str) for step in steps
                ):
                    profiles[key] = steps
    return profiles


def model_logic_facts(root: Path, manifests: dict[str, ModuleManifest], modules: Iterable[str]) -> list[SourceFact]:
    facts: list[SourceFact] = []
    for module in sorted(set(modules)):
        manifest = manifests.get(module)
        if not manifest:
            continue
        for path in _python_files(manifest.path.parent):
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError):
                continue
            for class_node in (node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)):
                model = ""
                for statement in class_node.body:
                    if isinstance(statement, (ast.Assign, ast.AnnAssign)):
                        targets = statement.targets if isinstance(statement, ast.Assign) else [statement.target]
                        if any(isinstance(target, ast.Name) and target.id == "_name" for target in targets):
                            try:
                                value = ast.literal_eval(statement.value)
                            except ValueError:
                                continue
                            if isinstance(value, str):
                                model = value
                if not model:
                    continue
                for method in class_node.body:
                    if not isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        continue
                    if method.name == "default_get" or method.name.startswith("_default_"):
                        facts.append(
                            model_logic_fact(
                                root,
                                module,
                                model,
                                path,
                                method.name,
                                "default_get_or_default_method",
                                "record_create",
                            )
                        )
                        continue
                    if method.name in {"create", "_create", "_init_column", "_auto_init"}:
                        facts.append(
                            model_logic_fact(
                                root,
                                module,
                                model,
                                path,
                                method.name,
                                "model_initialization_logic",
                                "model_init_or_record_create",
                            )
                        )
                    has_field_default = any(
                        isinstance(node, ast.Call)
                        and any(keyword.arg == "default" for keyword in node.keywords)
                        for node in ast.walk(class_node)
                    )
                    if has_field_default and method is class_node.body[0]:
                        facts.append(
                            model_logic_fact(
                                root,
                                module,
                                model,
                                path,
                                "field_defaults",
                                "field_default",
                                "record_create",
                            )
                        )
    return _dedupe_facts(facts)


def expected_generated_xmlids(root: Path, manifest: ModuleManifest) -> list[str]:
    names: set[str] = set()
    for path in _python_files(manifest.path.parent):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            name = function.id if isinstance(function, ast.Name) else (
                function.attr if isinstance(function, ast.Attribute) else ""
            )
            if name != "_bind_generated_demo_xmlid" or len(node.args) < 2:
                continue
            value = node.args[1]
            if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
                continue
            xmlid = (
                value.value
                if "." in value.value
                else f"{manifest.module}.{value.value}"
            )
            names.add(xmlid)
    return sorted(names)


def model_logic_fact(
    root: Path,
    module: str,
    model: str,
    path: Path,
    symbol: str,
    method: str,
    generation_time: str,
) -> SourceFact:
    return SourceFact(
        fact_id=f"{method}:{module}:{model}:{path.relative_to(root)}:{symbol}",
        module=module,
        model=model,
        xmlid="",
        name=f"{model}.{symbol}",
        code="",
        source_file=str(path.relative_to(root)),
        source_ref=symbol,
        generation_method=method,
        generation_time=generation_time,
        declared_count=None,
        installed_count=None,
        noupdate=None,
        effective_scope=scope_for_model(model),
        business_usage="",
        user_maintenance_entry="",
        upgrade_strategy="runtime_generated_requires_dependency_review",
        data_layer="",
        recommendation="",
    )


def _dedupe_facts(facts: Iterable[SourceFact]) -> list[SourceFact]:
    result: dict[str, SourceFact] = {}
    for fact in facts:
        result.setdefault(fact.fact_id, fact)
    return list(result.values())


def scope_for_model(model: str) -> str:
    if model.startswith("ir.") or model in {"res.groups", "res.lang", "res.currency"}:
        return "system"
    if model.startswith("sc.tenant.") or model.startswith("sc.data.space"):
        return "system"
    if model in {"res.company", "hr.department", "hr.job", "res.users", "res.partner"}:
        return "company_or_user"
    if model.startswith(("project.", "account.", "purchase.", "stock.", "sc.")):
        return "company_or_dynamic"
    return "model_declared"


def layer_for(module: str, model: str, source_file: str) -> str:
    if module == "smart_construction_acceptance_fixture" or "/tests/" in source_file or source_file.startswith("scripts/verify/"):
        return "L6"
    if module == "smart_construction_demo" or "/demo/" in source_file:
        return "L5"
    if model in {"ir.sequence", "project.project.stage"}:
        return "L2"
    if model in TECHNICAL_MODELS or model.startswith("ir."):
        return "L0"
    if model in INDUSTRY_REFERENCE_MODELS:
        return "L1"
    if model in TEMPLATE_MODELS or "approval" in model or "role" in model or "dictionary" in model:
        return "L2"
    if model in ENTERPRISE_MODELS:
        return "L3"
    if model.startswith(BUSINESS_RECORD_PREFIXES):
        return "L4"
    return "L1"


def maintenance_for(layer: str, actions: list[str]) -> str:
    actions_text = ",".join(sorted(set(actions)))
    suffix = f";declared_actions={actions_text}" if actions_text else ";no_declared_action"
    labels = {
        "L0": "system_or_product_configuration",
        "L1": "business_dictionary_maintenance",
        "L2": "enterprise_template_configuration",
        "L3": "enterprise_master_data",
        "L4": "business_operation",
        "L5": "demo_carrier_only",
        "L6": "test_fixture_only",
    }
    return labels.get(layer, "unclassified") + suffix


def _name_issues(fact: SourceFact) -> list[str]:
    if fact.generation_method not in {"xml", "csv", "scenario_xml"}:
        return []
    issues: list[str] = []
    if fact.name and fact.name.casefold() in PLACEHOLDER_NAMES:
        issues.append("placeholder_name")
    if fact.name and TECHNICAL_NAME_RE.search(fact.name):
        issues.append("technical_base_name")
    if fact.xmlid and TECHNICAL_NAME_RE.search(fact.xmlid.split(".", 1)[-1]):
        issues.append("technical_base_xmlid")
    if (
        fact.name
        and fact.model not in TECHNICAL_MODELS
        and ASCII_WORD_RE.search(fact.name)
        and not CJK_RE.search(fact.name)
    ):
        issues.append("ascii_only_user_label")
    if not fact.name and fact.xmlid and fact.model not in TECHNICAL_MODELS:
        issues.append("missing_user_visible_name")
    return issues


def apply_classification(facts: list[SourceFact]) -> None:
    action_models: dict[str, list[str]] = {}
    for fact in facts:
        if fact.model != "ir.actions.act_window":
            continue
        target = next(
            (
                issue.split("=", 1)[1]
                for issue in fact.issues
                if issue.startswith("action_target=")
            ),
            "",
        )
        if target and fact.xmlid:
            action_models.setdefault(target, []).append(fact.xmlid)
    for fact in facts:
        fact.data_layer = layer_for(fact.module, fact.model, fact.source_file)
        fact.business_usage = (
            f"static_model_references={count_model_references(ROOT, fact.model)};"
            "runtime_consumer_semantics=pending"
        )
        fact.user_maintenance_entry = maintenance_for(
            fact.data_layer,
            action_models.get(fact.model, []),
        )
        fact.issues.extend(_name_issues(fact))

    duplicates_name: dict[tuple[str, str], list[SourceFact]] = {}
    duplicates_code: dict[tuple[str, str], list[SourceFact]] = {}
    duplicate_xmlids: dict[str, list[SourceFact]] = {}
    for fact in facts:
        if (
            fact.name
            and not fact.model.startswith("ir.")
            and fact.model
            not in {"res.groups", "res.users", "sc.approval.step"}
        ):
            duplicates_name.setdefault((fact.model, fact.name.casefold()), []).append(fact)
        if fact.code:
            duplicates_code.setdefault((fact.model, fact.code.casefold()), []).append(fact)
        if fact.xmlid:
            duplicate_xmlids.setdefault(fact.xmlid, []).append(fact)
    duplicate_name_keys = {key for key, rows in duplicates_name.items() if len(rows) > 1}
    duplicate_code_keys = {key for key, rows in duplicates_code.items() if len(rows) > 1}
    for fact in facts:
        if fact.name and (fact.model, fact.name.casefold()) in duplicate_name_keys:
            fact.issues.append("duplicate_model_name")
        if fact.code and (fact.model, fact.code.casefold()) in duplicate_code_keys:
            fact.issues.append("duplicate_model_code")
        if fact.xmlid and len(duplicate_xmlids.get(fact.xmlid, [])) > 1:
            models = {row.model for row in duplicate_xmlids[fact.xmlid]}
            fact.issues.append(
                "duplicate_xmlid" if len(models) > 1 else "redeclared_xmlid"
            )
        fact.issues = sorted(set(fact.issues))
        if fact.data_layer in {"L5", "L6"}:
            fact.recommendation = "ISOLATE"
        elif (
            "duplicate_xmlid" in fact.issues
            or "redeclared_xmlid" in fact.issues
            or "duplicate_model_name" in fact.issues
        ):
            fact.recommendation = "MERGE"
        elif "placeholder_name" in fact.issues or "technical_base_name" in fact.issues or "technical_base_xmlid" in fact.issues or "ascii_only_user_label" in fact.issues:
            fact.recommendation = "NORMALIZE"
        elif "missing_user_visible_name" in fact.issues:
            fact.recommendation = "COMPLETE"
        elif fact.data_layer == "L2":
            fact.recommendation = "TEMPLATE"
        else:
            fact.recommendation = "KEEP"
        if fact.recommendation not in REMEDIATION_CLASSES:
            raise ValueError(f"invalid remediation class: {fact.recommendation}")


_REFERENCE_COUNTS: dict[str, int] = {}


def count_model_references(root: Path, model: str) -> int:
    if not model or model == "UNKNOWN":
        return 0
    if model in _REFERENCE_COUNTS:
        return _REFERENCE_COUNTS[model]
    count = 0
    for folder in ("addons", "demo_addons"):
        for suffix in ("*.py", "*.xml", "*.json", "*.csv"):
            for path in (root / folder).rglob(suffix):
                if "/tests/" in path.as_posix() or "/__pycache__/" in path.as_posix():
                    continue
                try:
                    count += path.read_text(encoding="utf-8").count(model)
                except (OSError, UnicodeDecodeError):
                    continue
    _REFERENCE_COUNTS[model] = count
    return count


def collect_static_facts(root: Path = ROOT) -> tuple[list[SourceFact], dict[str, Any]]:
    module_sets = read_module_sets(root)
    manifests = repository_modules(root)
    selected = dependency_closure(
        manifests,
        module_sets["product_modules"]
        + ["smart_construction_demo", "smart_construction_acceptance_fixture"],
    )
    selected |= set(module_sets["product_modules"])
    selected &= set(manifests)
    facts: list[SourceFact] = []
    action_targets: dict[str, str] = {}
    generated_xmlids: set[str] = set()
    scanned_files: list[str] = []
    for module in sorted(selected):
        manifest = manifests[module]
        parsed_paths: set[Path] = set()
        for data_entry in manifest.data_files:
            matches = sorted(manifest.path.parent.glob(data_entry))
            for source in matches:
                if not source.is_file():
                    continue
                parsed_paths.add(source)
                relative = str(source.relative_to(root))
                scanned_files.append(relative)
                if source.suffix == ".xml":
                    parsed, actions = parse_xml_file(root, module, source)
                    facts.extend(parsed)
                    for xmlid, model in actions:
                        action_targets[xmlid] = model
                elif source.suffix == ".csv":
                    facts.extend(parse_csv_file(root, module, source))
        if module == "smart_construction_demo":
            for source in sorted((manifest.path.parent / "data/scenario").rglob("*.xml")):
                if source in parsed_paths or not source.is_file():
                    continue
                parsed_paths.add(source)
                scanned_files.append(str(source.relative_to(root)))
                parsed, actions = parse_xml_file(
                    root,
                    module,
                    source,
                    generation_method="scenario_xml",
                )
                facts.extend(parsed)
                for xmlid, model in actions:
                    action_targets[xmlid] = model
        facts.extend(hook_facts(root, manifest))
        facts.extend(migration_facts(root, manifest))
        facts.extend(seed_facts(root, manifest))
        facts.extend(model_logic_facts(root, manifests, [module]))
        generated_xmlids.update(expected_generated_xmlids(root, manifest))

    facts = _dedupe_facts(facts)
    # Attach declared target models to action facts after all XML has been read.
    for fact in facts:
        if fact.xmlid in action_targets:
            target = action_targets[fact.xmlid]
            fact.issues.append(f"action_target={target}")
    apply_classification(facts)
    facts.sort(key=lambda item: (item.module, item.model, item.xmlid, item.fact_id))
    source_input_files = initialization_source_files(root, manifests, selected)
    return facts, {
        "module_sets": module_sets,
        "module_closure": sorted(selected),
        "scanned_files": sorted(set(scanned_files)),
        "action_targets": action_targets,
        "expected_generated_xmlids": sorted(generated_xmlids),
        "initialization_source_files": source_input_files,
    }


def _source_identity(root: Path, facts: list[SourceFact], generated: dict[str, Any]) -> dict[str, Any]:
    return {
        "source_digest": initialization_source_digest(
            root,
            generated["initialization_source_files"],
        )
    }


def static_payload(root: Path = ROOT) -> dict[str, Any]:
    facts, generated = collect_static_facts(root)
    identity = _source_identity(root, facts, generated)
    summary = {
        "fact_rows": len(facts),
        "xml_records": sum(fact.generation_method in {"xml", "xml_function"} for fact in facts),
        "csv_records": sum(fact.generation_method == "csv" for fact in facts),
        "hook_producers": sum(fact.generation_method.endswith("_hook") for fact in facts),
        "seed_producers": sum(fact.generation_method == "seed_step" for fact in facts),
        "migration_producers": sum(fact.generation_method == "migration" for fact in facts),
        "model_logic_producers": sum(
            fact.generation_method
            in {"default_get_or_default_method", "field_default", "model_initialization_logic"}
            for fact in facts
        ),
        "dynamic_unknown_count": sum(fact.declared_count is None for fact in facts),
        "initialization_source_files": len(generated["initialization_source_files"]),
        "by_layer": {},
        "by_recommendation": {},
        "by_module": {},
        "issue_counts": {},
    }
    for fact in facts:
        for key, value in (
            ("by_layer", fact.data_layer),
            ("by_recommendation", fact.recommendation),
            ("by_module", fact.module),
        ):
            summary[key][value] = summary[key].get(value, 0) + 1
        for issue in fact.issues:
            key = issue.split("=", 1)[0]
            summary["issue_counts"][key] = summary["issue_counts"].get(key, 0) + 1
    return {
        "schema": "sce.init_data_fact_inventory.v1",
        "identity": identity,
        "module_sets": generated["module_sets"],
        "module_closure": generated["module_closure"],
        "scanned_files": generated["scanned_files"],
        "initialization_source_files": generated["initialization_source_files"],
        "expected_generated_xmlids": generated["expected_generated_xmlids"],
        "summary": summary,
        "facts": [fact.to_row() for fact in facts],
    }


def render_static_outputs(
    root: Path = ROOT,
) -> tuple[dict[str, Any], dict[Path, str]]:
    payload = static_payload(root)
    csv_path = root / STATIC_CSV.relative_to(ROOT)
    csv_buffer = io.StringIO(newline="")
    writer = csv.DictWriter(
        csv_buffer,
        fieldnames=[
            "fact_id",
            "module",
            "model",
            "xmlid",
            "name",
            "declared_count",
            "installed_count",
            "generation_method",
            "generation_time",
            "effective_scope",
            "business_usage",
            "user_maintenance_entry",
            "upgrade_strategy",
            "data_layer",
            "recommendation",
            "code",
            "source_file",
            "source_ref",
            "noupdate",
            "review_status",
            "issues",
            "installed_model_mismatch",
            "record_name",
        ],
        lineterminator="\n",
    )
    writer.writeheader()
    writer.writerows(payload["facts"])
    csv_text = csv_buffer.getvalue()
    json_payload = {
        key: value
        for key, value in payload.items()
        if key != "facts"
    }
    json_payload["fact_record_file"] = STATIC_CSV.name
    json_payload["fact_record_sha256"] = hashlib.sha256(
        csv_text.encode("utf-8")
    ).hexdigest()
    json_payload["fact_record_count"] = len(payload["facts"])
    json_path = root / STATIC_JSON.relative_to(ROOT)
    json_text = (
        json.dumps(json_payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    )
    md_path = root / STATIC_MD.relative_to(ROOT)
    summary = payload["summary"]
    lines = [
        "# INIT-DATA-01 Static Initialization-Data Inventory",
        "",
        "Full audit report: [INIT_DATA_01_FACT_AUDIT_REPORT.md](INIT_DATA_01_FACT_AUDIT_REPORT.md)",
        "",
        f"- Source digest: `{payload['identity']['source_digest']}`",
        f"- Initialization source files: `{summary['initialization_source_files']}`",
        f"- Fact rows: `{summary['fact_rows']}`",
        f"- XML records/functions: `{summary['xml_records']}`",
        f"- CSV records: `{summary['csv_records']}`",
        f"- Hook producers: `{summary['hook_producers']}`",
        f"- Seed producers: `{summary['seed_producers']}`",
        f"- Migration producers: `{summary['migration_producers']}`",
        f"- Model default/init sites: `{summary['model_logic_producers']}`",
        f"- Dynamic producers with unknown final count: `{summary['dynamic_unknown_count']}`",
        "",
        "## Layers",
        "",
        "| Layer | Rows |",
        "| --- | ---: |",
    ]
    lines.extend(f"| {key} | {value} |" for key, value in sorted(summary["by_layer"].items()))
    lines.extend(
        [
            "",
            "## Provisional Remediation",
            "",
            "| Class | Rows |",
            "| --- | ---: |",
        ]
    )
    lines.extend(
        f"| {key} | {value} |"
        for key, value in sorted(summary["by_recommendation"].items())
    )
    lines.extend(
        [
            "",
            "## Detected Review Signals",
            "",
            "| Signal | Rows |",
            "| --- | ---: |",
        ]
    )
    lines.extend(f"| {key} | {value} |" for key, value in sorted(summary["issue_counts"].items()))
    lines.extend(
        [
            "",
            "All remediation classes are provisional audit classifications. They are",
            "not an instruction to modify product data; dependency and industry-design",
            "review remains in the later INIT topics.",
            "",
        ]
    )
    return payload, {
        csv_path: csv_text,
        json_path: json_text,
        md_path: "\n".join(lines),
    }


def write_static_outputs(root: Path = ROOT) -> dict[str, Any]:
    payload, rendered = render_static_outputs(root)
    for path, content in rendered.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as handle:
            handle.write(content)
    return payload


def check_static_outputs(root: Path = ROOT) -> dict[str, Any]:
    payload, rendered = render_static_outputs(root)
    mismatches = []
    for path, expected in rendered.items():
        actual = path.read_text(encoding="utf-8") if path.is_file() else None
        if actual != expected:
            mismatches.append(path.relative_to(root).as_posix())
    if mismatches:
        raise RuntimeError(
            "stale static outputs: "
            + ", ".join(sorted(mismatches))
            + "; run `python3 scripts/audit/init_data_fact_inventory.py static` explicitly"
        )
    return payload


def _profile(path: Path) -> dict[str, str]:
    if path != ENV_FILE or path.is_symlink() or not path.is_file():
        raise ValueError("registered local.clean credential file required")
    if path.stat().st_mode & 0o077:
        raise ValueError("local.clean credential file must have mode 600")
    result: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, separator, raw = line.partition("=")
        if not separator or not re.fullmatch(r"[A-Z][A-Z0-9_]*", key) or key in result:
            raise ValueError("invalid local.clean profile entry")
        parts = shlex.split(raw, comments=False)
        if len(parts) != 1 or any(char in parts[0] for char in ("`", "\n", "\r")) or "$(" in raw:
            raise ValueError("local.clean profile values must be literal")
        result[key] = parts[0]
    required = {
        "COMPOSE_PROJECT_NAME": "sc-local-clean",
        "DB_NAME": "sc_clean",
        "DB_USER": "sc_clean_odoo",
        "DB_DATA": "sc_local_clean_db_data",
        "REDIS_DATA": "sc_local_clean_redis_data",
        "ODOO_DATA": "sc_local_clean_odoo_data",
        "NGINX_PORT": "18083",
        "ODOO_PORT": "8072",
    }
    for key, expected in required.items():
        if result.get(key) != expected:
            raise ValueError(f"foreign local.clean identity: {key}")
    for key in ("DB_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET", "SC_BOOTSTRAP_SECRET"):
        if not result.get(key):
            raise ValueError(f"missing local.clean secret: {key}")
    if result.get("SC_ALLOW_DEMO_DATA") != "0":
        raise ValueError("local.clean profile must disable persistent demo data")
    if not SAFE_PROJECT_RE.fullmatch(result["COMPOSE_PROJECT_NAME"]):
        raise ValueError("invalid compose project")
    return result


def _compose(profile: dict[str, str]) -> list[str]:
    return [
        "docker",
        "compose",
        "--env-file",
        str(ENV_FILE),
        "-p",
        profile["COMPOSE_PROJECT_NAME"],
        "-f",
        str(ROOT / "docker-compose.yml"),
    ]


def _safe_env(profile: dict[str, str]) -> dict[str, str]:
    env = {key: os.environ[key] for key in ("PATH", "HOME", "DOCKER_HOST", "DOCKER_CONFIG") if key in os.environ}
    env.update(profile)
    env["ENV_FILE"] = str(ENV_FILE)
    return env


def _run(
    command: list[str],
    env: dict[str, str],
    log_path: Path,
    *,
    timeout: int,
    stdin_text: str | None = None,
) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w", encoding="utf-8") as stream:
        result = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            text=True,
            input=stdin_text,
            stdout=stream,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=False,
        )
    text = log_path.read_text(encoding="utf-8", errors="replace")
    for key in ("DB_PASSWORD", "ADMIN_PASSWD", "JWT_SECRET", "SC_BOOTSTRAP_SECRET", "SC_DEMO_USER_PASSWORD"):
        value = env.get(key, "")
        if value:
            text = text.replace(value, "[REDACTED]")
    log_path.write_text(text, encoding="utf-8")
    return result.returncode


def _ensure_database_services(profile: dict[str, str], env: dict[str, str], output: Path) -> None:
    code = _run(
        _compose(profile) + ["up", "-d", "--wait", "db", "redis"],
        env,
        output / "services.log",
        timeout=180,
    )
    if code:
        raise RuntimeError("failed to start registered local.clean database services")


def _demo_data_dir(database: str) -> str:
    # Compose mounts odoo_data at /var/lib/odoo in each disposable container.
    # Never select a shared database directory or accept a caller-supplied path.
    if not SAFE_DB_RE.fullmatch(database) or not database.startswith("sc_demo_init_audit_"):
        raise ValueError("unsafe demo audit identity")
    return "/var/lib/odoo/" + database


def _drop_database(profile: dict[str, str], env: dict[str, str], database: str, output: Path) -> str:
    if not SAFE_DB_RE.fullmatch(database):
        raise ValueError("unsafe audit database identity")
    code = _run(
        _compose(profile)
        + [
            "exec",
            "-T",
            "db",
            "dropdb",
            "-U",
            profile["DB_USER"],
            "--if-exists",
            database,
        ],
        env,
        output / "drop-database.log",
        timeout=120,
    )
    if code == 0 and database.startswith("sc_demo_init_audit_"):
        code = _run(
            _compose(profile) + [
                "run", "--rm", "--no-deps", "-T", "--entrypoint", "python3", "odoo",
                "-c", "import os, shutil, sys; p = sys.argv[1]; os.path.lexists(p) and shutil.rmtree(p)",
                _demo_data_dir(database),
            ],
            env, output / "drop-filestore.log", timeout=120,
        )
    return "removed" if code == 0 else "failed"


def _database_exists(profile: dict[str, str], env: dict[str, str], database: str) -> bool:
    if not SAFE_DB_RE.fullmatch(database):
        raise ValueError("unsafe audit database identity")
    result = subprocess.run(
        _compose(profile)
        + [
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            profile["DB_USER"],
            "-d",
            "postgres",
            "-Atc",
            f"SELECT 1 FROM pg_database WHERE datname='{database}'",
        ],
        cwd=ROOT,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("failed to read audit database identity")
    return result.stdout.strip() == "1"


def _marker_path(mode: str) -> Path:
    return RUNTIME_ROOT / mode / "installed_database.json"


def _read_marker(mode: str) -> dict[str, Any]:
    path = _marker_path(mode)
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_marker(mode: str, payload: dict[str, Any]) -> None:
    path = _marker_path(mode)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _clear_marker(mode: str) -> None:
    path = _marker_path(mode)
    if path.is_file() and not path.is_symlink():
        path.unlink()


def _module_list(mode: str, module_sets: dict[str, list[str]]) -> list[str]:
    if mode == "standard":
        return module_sets["product_modules"]
    if mode == "demo":
        return module_sets["demo_modules"]
    raise ValueError(f"unsupported runtime mode: {mode}")


def forbidden_modules_for_mode(mode: str) -> list[str]:
    if mode == "standard":
        return ["smart_construction_acceptance_fixture", "smart_construction_demo"]
    if mode == "demo":
        return ["smart_construction_acceptance_fixture"]
    raise ValueError(f"unsupported runtime mode: {mode}")


def _database_name(mode: str) -> str:
    token = secrets.token_hex(6)
    return f"sc_init_std_{token}" if mode == "standard" else f"sc_demo_init_audit_{token}"


def _capture_program(plan: dict[str, Any], output_name: str) -> str:
    plan_json = json.dumps(plan, ensure_ascii=False, sort_keys=True)
    return f"""
import json
from pathlib import Path

plan = json.loads({plan_json!r})
modules = plan["expected_modules"]
forbidden_modules = plan["forbidden_modules"]
query_modules = plan["query_modules"]
source_xmlids = set(plan["source_xmlids"])
Data = env["ir.model.data"].sudo().with_context(active_test=False)
Module = env["ir.module.module"].sudo().with_context(active_test=False)
module_rows = Module.search_read(
    [("name", "in", query_modules)],
    ["name", "state", "installed_version", "latest_version"],
)
module_state = {{row["name"]: row for row in module_rows}}
xmlid_rows = Data.search_read(
    [("module", "in", query_modules)],
    ["module", "name", "model", "res_id", "noupdate"],
    order="module,name",
)
records = []
for row in xmlid_rows:
    record_name = ""
    model = row["model"]
    if model in env.registry:
        record = env[model].sudo().with_context(active_test=False).browse(row["res_id"]).exists()
        if record:
            if model == "product.product" and row["module"] == "smart_construction_demo":
                row["product_tmpl_id"] = record.product_tmpl_id.id
            try:
                record_name = str(record.display_name or "")
            except Exception:
                record_name = ""
    records.append(dict(row, record_name=record_name))

model_facts = []
for model in plan["target_models"]:
    if model not in env.registry:
        model_facts.append({{"model": model, "installed": False, "count": None, "xmlidless_count": None}})
        continue
    recordset = env[model].sudo().with_context(active_test=False)
    if getattr(recordset, "_abstract", False):
        model_facts.append({{
            "model": model,
            "installed": True,
            "abstract": True,
            "count": None,
            "xmlidless_count": None,
            "company_scoped": "company_id" in recordset._fields,
            "user_scoped": "user_id" in recordset._fields,
        }})
        continue
    model_data = Data.search([("model", "=", model)])
    xmlid_res_ids = set(model_data.mapped("res_id"))
    model_facts.append({{
        "model": model,
        "installed": True,
        "abstract": False,
        "count": recordset.search_count([]),
        "xmlidless_count": len(set(recordset.search([]).ids) - xmlid_res_ids),
        "company_scoped": "company_id" in recordset._fields,
        "user_scoped": "user_id" in recordset._fields,
    }})

payload = {{
    "schema": "sce.init_data_runtime_readback.v1",
    "mode": plan["mode"],
    "database": env.cr.dbname,
    "source_head": plan["source_head"],
    "source_digest": plan["source_digest"],
    "expected_modules": modules,
    "forbidden_modules": forbidden_modules,
    "query_modules": query_modules,
    "module_state": module_state,
    "xmlids": records,
    "model_facts": model_facts,
    "counts": {{
        "xmlids": len(records),
        "noupdate_xmlids": sum(bool(row["noupdate"]) for row in records),
        "models": len(model_facts),
    }},
}}
if plan["mode"] == "demo":
    from odoo.addons.smart_construction_demo.tools import scenario_loader as loader

    from odoo.addons.smart_construction_demo.seed.showroom_catalog import SHOWROOM_PROJECT_NAMES

    showroom = env["project.project"].search([("name", "in", list(SHOWROOM_PROJECT_NAMES))])
    showcased = [("project_id", "in", showroom.ids)]
    settled = env["sc.settlement.order"].search(showcased).mapped("project_id")
    late_stages = env["ir.model.data"].search([
        ("module", "=", "smart_construction_core"), ("model", "=", "project.project.stage"),
        ("name", "in", ["project_stage_closing", "project_stage_closed", "project_stage_warranty", "project_stage_archived"]),
    ]).mapped("res_id")
    payload["demo_showroom"] = dict(
        declared=len(SHOWROOM_PROJECT_NAMES), projects=len(showroom),
        ready=len(showroom.filtered("sc_project_showcase_ready")),
        tasks=env["project.task"].search_count(showcased),
        contracts=env["construction.contract"].search_count(showcased),
        stages=len(showroom.mapped("stage_id")),
        settled_late=len(settled.filtered(lambda p: p.stage_id.id in late_stages)),
    )
    submitter = env.ref(loader._DEMO_DOCUMENT_SUBMITTER)
    witness = env.ref("smart_construction_demo.user_sc_project_viewer_test")
    Assignment = env["sc.user.role.assignment"]
    payload["demo_role_history"] = {{
        key: Assignment.search([("user_id", "=", user.id)]).mapped("state")
        for key, user in (("submitter", submitter), ("revocation_witness", witness))
    }}
    policy = env["sc.approval.policy"]
    model = "sc.general.contract"
    actor_facts = {{}}
    for action in ("action_confirm", "action_signed"):
        seat = loader._DEMO_LIFECYCLE_ACTION_ACTORS[model, action]
        actor = env.ref("smart_construction_demo." + seat)
        acting = env[model].with_user(actor).sudo(False)
        actor_facts[action] = {{
            "seat": seat, "can_write": acting.check_access_rights("write", raise_exception=False),
            "can_manage": acting.env.user.has_group("smart_construction_core.group_sc_cap_general_contract_manager"),
        }}
    signer = env.ref("smart_construction_demo." + actor_facts["action_signed"]["seat"])
    payload["demo_prices"] = {{
        row["name"]: price.state
        for row in xmlid_rows
        if row["module"] == "smart_construction_demo"
        and row["model"] in ("sc.subcontract.price", "sc.labor.price", "sc.equipment.price")
        for price in env[row["model"]].browse(row["res_id"]).exists()
    }}
    from odoo.addons.smart_construction_demo.seed.business_roles import MODEL_SEATS

    payment = env.ref("smart_construction_demo.payment_request_floorplan_demo_record", raise_if_not_found=False)
    if payment:
        from odoo.addons.smart_construction_demo.seed.steps.step_90_verify_demo import _verify_full_product_principal
        payload["demo_payment_visibility"] = _verify_full_product_principal(payment)
        payload["demo_payment_roles"] = {{}}
        for login in ("wutao", "demo_full"):
            user = env["res.users"].search([("login", "=", login)])
            assignments = Assignment.search([
                ("user_id", "=", user.id), ("company_id", "=", payment.company_id.id), ("state", "=", "active"),
            ])
            payload["demo_payment_roles"][login] = assignments.mapped("role_id.code")
        # Only the explicit Demo audit reads sample files. Never archive their contents.
        import base64
        import hashlib
        from odoo.addons.smart_core.handlers.chatter_timeline import ChatterTimelineHandler
        from odoo.addons.smart_core.handlers.file_download import FileDownloadHandler

        downloads = []
        for model_name, seats in (
            ("sc.project.document", ("user_sc_project_user", "user_demo_full", "user_wutao_full_product")),
            ("sc.expense.claim", ("user_sc_fin_01",)),
            ("payment.request", ("user_demo_full", "user_wutao_full_product")),
        ):
            parents = env[model_name].search([("attachment_ids", "!=", False)])
            for seat in seats:
                user = env.ref("smart_construction_demo." + seat)
                acting = parents.with_user(user).sudo(False).with_context(allowed_company_ids=payment.company_id.ids).env
                for parent in parents:
                    params = dict(model=model_name, res_id=parent.id, scope="attachments", include_audit=False)
                    page, _meta = ChatterTimelineHandler(env=acting, payload=dict(params=params)).handle()
                    downloadable = {{item["id"] for item in page.get("items", []) if item["attachment"]["can_download"]}}
                    for attachment in parent.attachment_ids:
                        result = FileDownloadHandler(env=acting, payload=dict(params=dict(id=attachment.id))).handle()
                        raw = base64.b64decode((result.get("data") or {{}}).get("datas") or b"")
                        digest = hashlib.sha1(raw).hexdigest() if raw else None
                        downloads.append(dict(
                            model=model_name, parent=parent.id, id=attachment.id, seat=seat,
                            owner_matches=(attachment.res_model, attachment.res_id) == (model_name, parent.id),
                            offered=attachment.id in downloadable, sha1=digest,
                            opened=bool(result.get("ok") and digest and digest == attachment.checksum
                                        and len(raw) == attachment.file_size),
                        ))
        payload["demo_downloads"] = downloads
        images = []
        for row in xmlid_rows:
            if row["module"] != "smart_construction_demo" or row["model"] != "hr.employee":
                continue
            user = env["hr.employee"].browse(row["res_id"]).user_id
            partner = user.partner_id.with_user(user).sudo(False)
            for field in ("image_1920", "image_1024", "image_512", "image_256", "image_128"):
                attachment = env["ir.attachment"].search([
                    ("res_model", "=", "res.partner"), ("res_id", "=", partner.id), ("res_field", "=", field),
                ])
                raw = base64.b64decode(partner[field] or b"")
                digest = hashlib.sha1(raw).hexdigest() if raw else None
                images.append(dict(employee=row["name"], field=field, sha1=digest,
                                   opened=bool(digest and digest == attachment.checksum)))
        payload["demo_images"] = images
    project = env.ref("smart_construction_demo.sc_demo_project_001", raise_if_not_found=False)
    if project:
        variations = env["sc.site.variation"].search([
            ("project_id", "=", project.id), ("variation_scope", "=", "general"),
            ("subject", "=", "基础局部设计调整"),
        ])
        changes = env["sc.contract.change"].search([("source_site_variation_id", "in", variations.ids)])
        payload["demo_variations"] = [
            {{"model": doc._name, "state": doc.state, "main_company": doc.company_id == env.company,
              "author_matches": doc.create_uid == env.ref("smart_construction_demo." + MODEL_SEATS[doc._name]),
              "scope": doc.variation_scope if doc._name == "sc.site.variation" else doc.source_site_variation_id.variation_scope,
              "amount": doc.estimated_amount_delta if doc._name == "sc.site.variation" else doc.amount_delta}}
            for rows in (variations, changes) for doc in rows
        ]
    payload["demo_documents"] = {{}}
    for row in xmlid_rows:
        if row["module"] != "smart_construction_demo" or not row["name"].startswith("sc_demo_exec_"):
            continue
        document = env[row["model"]].browse(row["res_id"]).exists()
        if not document:
            continue
        facts = {{"model": document._name}}
        if "state" in document._fields:
            facts["state"] = document.state
        if "project_id" in document._fields:
            facts["project"] = document.project_id.project_code
        if "company_id" in document._fields:
            facts["main_company"] = document.company_id == env.ref("base.main_company")
        if "review_ids" in document._fields:
            facts["reviews"] = document.review_ids.mapped("status")
        if document._name == "sc.settlement.order":
            author = env.ref("smart_construction_demo.user_sc_settlement_user_cap")
            facts.update(
                submitter_can_read=bool(document.with_user(submitter).sudo(False).search_count([("id", "=", document.id)])),
                created_by_settlement_operator=document.create_uid == author,
                line_authors_match=all(line.create_uid == author for line in document.line_ids),
                amount=document.settlement_amount,
                line_total=sum(document.line_ids.mapped("amount")),
                purchase_states=document.purchase_order_ids.mapped("state"),
                approval_required=policy.is_approval_required(document._name, company=document.company_id),
            )
        payload["demo_documents"][row["name"]] = facts
    payload["daily_contracts"] = {{
        "actors": actor_facts,
        "approval_required": policy.is_approval_required(model, company=env.company),
        "records": [
            {{"xmlid": row["name"], "state": contract.state,
              "reviews": contract.review_ids.mapped("status"),
              "last_writer_is_signer": contract.write_uid == signer}}
            for row in xmlid_rows
            if row["module"] == "smart_construction_demo" and row["model"] == model
            for contract in env[model].browse(row["res_id"]).exists()
        ],
    }}
if source_xmlids:
    payload["missing_source_xmlids"] = sorted(
        source_xmlids - {{row["module"] + "." + row["name"] for row in records}}
    )
else:
    payload["missing_source_xmlids"] = []
Path("/mnt/init-audit/{output_name}").write_text(
    json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\\n",
    encoding="utf-8",
)
print("[init-data-audit] runtime_readback=/mnt/init-audit/{output_name}")
""".strip()


def _install(
    profile: dict[str, str],
    env: dict[str, str],
    *,
    mode: str,
    database: str,
    modules: list[str],
    output: Path,
) -> None:
    addons = "/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/addons_external/oca_server_ux"
    script = f"""set -euo pipefail
python3 -c 'import jsonschema' 2>/dev/null || python3 -m pip install -q -r /mnt/config/requirements-test.txt
exec python3 /usr/bin/odoo \
  --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" \
  -d {database} --db-filter='^{database}$' \
  --data-dir={_demo_data_dir(database) if mode == "demo" else "/tmp/init-data-audit"} --addons-path={addons} \
  -i {",".join(modules)} --without-demo=all \
  --no-http --workers=0 --max-cron-threads=0 --stop-after-init --log-level=warn
"""
    command = _compose(profile) + [
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "-v",
        str(ROOT / "config") + ":/mnt/config:ro",
        "-e",
        "DB_NAME=" + database,
        "-e",
        "ODOO_DBFILTER=^" + database + "$",
        "-e",
        "SC_SEED_ENABLED=0",
        "-e",
        "SC_ENVIRONMENT=" + ("demo" if mode == "demo" else "test"),
        "-e",
        "SC_ALLOW_DEMO_DATA=" + ("1" if mode == "demo" else "0"),
        "-e",
        "SC_DEMO_USER_PASSWORD=" + (env.get("SC_DEMO_USER_PASSWORD", "") if mode == "demo" else ""),
        "--entrypoint",
        "bash",
        "odoo",
        "-ec",
        script,
    ]
    code = _run(command, env, output / "install.log", timeout=5400)
    if code:
        raise RuntimeError(f"{mode} module installation failed")


def _demo_seed_plan() -> tuple[dict[str, Any], str]:
    """Use the same seed program as the demo duty, never its remote database."""
    from scripts.ops import daily_runtime_database_duty as duty

    declaration = duty.load_declaration(ROOT / duty.DEFAULT_DECLARATION)
    demo, = [row for row in declaration["duties"] if row.get("data_purpose") == duty.DEMO_PURPOSE]
    failures = duty.validate_demo_seed(demo["duty"], demo)
    if failures:
        raise ValueError("; ".join(failures))
    seed = demo["demo_seed"]
    if tuple(seed["stages"]) != duty.DEMO_SEED_STAGES:
        raise ValueError("demo audit requires the complete ordered seed chain")
    program = duty.demo_seed_program(seed["carrier"], seed["stages"])
    return {key: seed[key] for key in ("carrier", "profile", "stages")}, program


def _run_demo_seed(
    profile: dict[str, str],
    env: dict[str, str],
    database: str,
    output: Path,
) -> str:
    seed, program = _demo_seed_plan()
    addons = "/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/addons_external/oca_server_ux"
    script = f"""set -euo pipefail
python3 -c 'import jsonschema' 2>/dev/null || python3 -m pip install -q -r /mnt/config/requirements-test.txt
exec python3 /usr/bin/odoo shell \
  --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" \
  -d {database} --db-filter='^{database}$' \
  --data-dir={_demo_data_dir(database)} --addons-path={addons} --no-http --workers=0 --max-cron-threads=0
"""
    command = _compose(profile) + [
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "-v",
        str(ROOT / "config") + ":/mnt/config:ro",
        "-e",
        "DB_NAME=" + database,
        "-e",
        "SC_ENVIRONMENT=demo",
        "-e",
        "SC_ALLOW_DEMO_DATA=1",
        "-e",
        "SC_DEMO_USER_PASSWORD=" + env.get("SC_DEMO_USER_PASSWORD", ""),
        "-e",
        "SC_DEMO_SEED_PROFILE=" + seed["profile"],
        "-e",
        "SC_DEMO_SEED_STAGES=" + ",".join(seed["stages"]),
        "--entrypoint",
        "bash",
        "odoo",
        "-ec",
        script,
    ]
    code = _run(command, env, output / "demo-seed.log", timeout=3600, stdin_text=program)
    return "passed" if code == 0 else "failed"


def _capture_runtime(
    profile: dict[str, str],
    env: dict[str, str],
    database: str,
    plan: dict[str, Any],
    output: Path,
) -> dict[str, Any]:
    addons = "/usr/lib/python3/dist-packages/odoo/addons,/mnt/source-addons,/mnt/demo-addons,/mnt/addons_external/oca_server_ux"
    output.mkdir(parents=True, exist_ok=True)
    capture_dir = output / "capture-output"
    capture_dir.mkdir(parents=True, exist_ok=True)
    capture_dir.chmod(0o777)
    script = f"""set -euo pipefail
python3 -c 'import jsonschema' 2>/dev/null || python3 -m pip install -q -r /mnt/config/requirements-test.txt
exec python3 /usr/bin/odoo shell \
  --db_host=db --db_port=5432 --db_user="$DB_USER" --db_password="$DB_PASSWORD" \
  -d {database} --db-filter='^{database}$' \
  {"--data-dir=" + _demo_data_dir(database) if plan["mode"] == "demo" else ""} --addons-path={addons} --no-http --workers=0 --max-cron-threads=0
"""
    command = _compose(profile) + [
        "run",
        "--rm",
        "--no-deps",
        "-T",
        "--user",
        "root",
        "-v",
        str(capture_dir) + ":/mnt/init-audit",
        "-v",
        str(ROOT / "config") + ":/mnt/config:ro",
        "-e",
        "DB_NAME=" + database,
        "--entrypoint",
        "bash",
        "odoo",
        "-ec",
        script,
    ]
    code = _run(
        command,
        env,
        output / "capture.log",
        timeout=1800,
        stdin_text=_capture_program(plan, "readback.json"),
    )
    if code:
        raise RuntimeError("runtime initialization-data capture failed")
    path = capture_dir / "readback.json"
    if not path.is_file():
        raise RuntimeError("runtime capture did not produce readback.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _reconcile(
    mode: str,
    static: dict[str, Any],
    runtime: dict[str, Any],
) -> dict[str, Any]:
    expected_modules = (
        static["module_sets"]["product_modules"]
        if mode == "standard"
        else static["module_sets"]["demo_modules"]
    )
    module_states = {
        name: runtime["module_state"].get(name, {})
        for name in expected_modules
    }
    missing_modules = [
        name
        for name, state in module_states.items()
        if state.get("state") != "installed"
    ]
    all_runtime_xmlids = {
        f"{row['module']}.{row['name']}": row
        for row in runtime["xmlids"]
    }
    runtime_xmlids = {
        xmlid: row
        for xmlid, row in all_runtime_xmlids.items()
        if row["module"] in expected_modules
    }
    source_rows = [
        fact
        for fact in static["facts"]
        if fact["module"] in expected_modules
    ]
    source_xmlids = {
        fact["xmlid"]: fact
        for fact in source_rows
        if fact["xmlid"]
    }
    module_owned_source_xmlids = {
        xmlid: fact
        for xmlid, fact in source_xmlids.items()
        if xmlid.split(".", 1)[0] in expected_modules
    }
    cross_module_overlays = sorted(set(source_xmlids) - set(module_owned_source_xmlids))
    missing_source = sorted(set(module_owned_source_xmlids) - set(runtime_xmlids))
    runtime_orphans = sorted(set(runtime_xmlids) - set(source_xmlids))
    dynamic_models = {
        fact["model"]
        for fact in source_rows
        if not fact["xmlid"]
        and fact["declared_count"] is None
        and fact["model"]
        and fact["model"] != "UNKNOWN"
    }
    explained_dynamic_orphans = [
        xmlid
        for xmlid in runtime_orphans
        if runtime_xmlids[xmlid]["model"] in dynamic_models
        or xmlid in set(static.get("expected_generated_xmlids", []))
    ]
    # Odoo creates a template XMLID for XML-defined variants. Require the
    # declared product and the installed many2one, not just the name suffix.
    generated_templates = {
        xmlid + "_product_template": row["product_tmpl_id"]
        for xmlid, row in runtime_xmlids.items()
        if row["module"] == "smart_construction_demo"
        and source_xmlids.get(xmlid, {}).get("model") == row["model"] == "product.product"
        and row.get("product_tmpl_id")
    }
    mechanism_generated_orphans = [
        xmlid
        for xmlid in runtime_orphans
        if runtime_xmlids[xmlid]["model"] in AUTO_METADATA_MODELS
        or runtime_xmlids[xmlid]["model"] in MECHANISM_GENERATED_MODELS
        or (
            xmlid in generated_templates
            and runtime_xmlids[xmlid]["model"] == "product.template"
            and runtime_xmlids[xmlid].get("res_id") == generated_templates[xmlid]
        )
        or (
            runtime_xmlids[xmlid]["model"] == "ir.actions.server"
            and runtime_xmlids[xmlid]["name"].startswith("ir_cron_")
            and runtime_xmlids[xmlid]["name"].endswith("_ir_actions_server")
        )
    ]
    unexplained_orphans = [
        xmlid
        for xmlid in runtime_orphans
        if xmlid not in explained_dynamic_orphans
        and xmlid not in mechanism_generated_orphans
    ]
    mismatches = []
    for xmlid, fact in sorted(source_xmlids.items()):
        runtime_row = runtime_xmlids.get(xmlid)
        if runtime_row and runtime_row["model"] != fact["model"]:
            mismatches.append(
                {
                    "xmlid": xmlid,
                    "source_model": fact["model"],
                    "installed_model": runtime_row["model"],
                }
            )
    forbidden_modules = set(
        runtime.get("forbidden_modules") or forbidden_modules_for_mode(mode)
    )
    forbidden_module_states = {
        name: runtime.get("module_state", {}).get(name, {})
        for name in sorted(forbidden_modules)
    }
    forbidden_installed = sorted(
        name
        for name in forbidden_modules
        if runtime.get("module_state", {}).get(name, {}).get("state") == "installed"
    )
    forbidden_xmlids = sorted(
        xmlid
        for xmlid in all_runtime_xmlids
        if xmlid.split(".", 1)[0] in forbidden_modules
    )
    model_counts = {
        row["model"]: row
        for row in runtime.get("model_facts", [])
    }
    for fact in source_rows:
        if fact["xmlid"]:
            owner_module = fact["xmlid"].split(".", 1)[0]
            if owner_module not in expected_modules:
                fact["installed_count"] = None
                fact["installed_model"] = ""
                fact["reconciliation_status"] = "cross_module_overlay"
                fact["runtime_model_count"] = model_counts.get(fact["model"], {}).get("count")
                continue
            fact["installed_count"] = 1 if fact["xmlid"] in runtime_xmlids else 0
            fact["reconciliation_status"] = "missing" if fact["xmlid"] not in runtime_xmlids else "installed"
            if fact["xmlid"] in runtime_xmlids:
                fact["record_name"] = runtime_xmlids[fact["xmlid"]].get("record_name", "")
                fact["installed_model"] = runtime_xmlids[fact["xmlid"]]["model"]
                if runtime_xmlids[fact["xmlid"]]["model"] != fact["model"]:
                    fact["installed_model_mismatch"] = runtime_xmlids[fact["xmlid"]]["model"]
                    fact["reconciliation_status"] = "model_mismatch"
            else:
                fact["installed_model"] = ""
        else:
            model_fact = model_counts.get(fact["model"], {})
            fact["installed_count"] = model_fact.get("count")
            fact["installed_model"] = ""
            fact["reconciliation_status"] = (
                "dynamic_model_observed"
                if model_fact.get("installed")
                else "dynamic_model_unavailable"
            )
        fact["runtime_model_count"] = model_counts.get(fact["model"], {}).get("count")
    return {
        "schema": "sce.init_data_runtime_reconciliation.v1",
        "mode": mode,
        "source_head": runtime.get("source_head", ""),
        "source_digest": static["identity"]["source_digest"],
        "seed_status": runtime.get("seed_status", "not_applicable"),
        "expected_modules": expected_modules,
        "module_states": module_states,
        "forbidden_modules": sorted(forbidden_modules),
        "forbidden_module_states": forbidden_module_states,
        "missing_modules": missing_modules,
        "forbidden_installed_modules": forbidden_installed,
        "forbidden_installed_xmlids": forbidden_xmlids,
        "source_xmlids": len(source_xmlids),
        "module_owned_source_xmlids": len(module_owned_source_xmlids),
        "cross_module_overlay_xmlids": cross_module_overlays,
        "installed_xmlids": len(runtime_xmlids),
        "missing_source_xmlids": missing_source,
        "database_orphan_xmlids": runtime_orphans,
        "explained_dynamic_orphan_xmlids": explained_dynamic_orphans,
        "mechanism_generated_orphan_xmlids": mechanism_generated_orphans,
        "unexplained_database_orphan_xmlids": unexplained_orphans,
        "model_mismatches": mismatches,
        "dynamic_model_facts": runtime.get("model_facts", []),
        "record_facts": source_rows,
        "summary": {
            "missing_module_count": len(missing_modules),
            "missing_source_xmlid_count": len(missing_source),
            "database_orphan_xmlid_count": len(runtime_orphans),
            "explained_dynamic_orphan_xmlid_count": len(explained_dynamic_orphans),
            "mechanism_generated_orphan_xmlid_count": len(mechanism_generated_orphans),
            "unexplained_database_orphan_xmlid_count": len(unexplained_orphans),
            "model_mismatch_count": len(mismatches),
            "forbidden_installed_module_count": len(forbidden_installed),
            "forbidden_installed_xmlid_count": len(forbidden_xmlids),
            "probed_forbidden_module_count": len(forbidden_modules),
            "seed_failed": runtime.get("seed_status") == "failed",
            "record_fact_count": len(source_rows),
            "audit_complete": not (
                missing_modules
                or mismatches
                or forbidden_installed
                or forbidden_xmlids
                or unexplained_orphans
            ),
            "reconciliation_clean": not (
                missing_modules
                or missing_source
                or mismatches
                or forbidden_installed
                or forbidden_xmlids
                or runtime_orphans
                or runtime.get("seed_status") == "failed"
            ),
        },
    }


def _publish_reconciliation(
    mode: str,
    static: dict[str, Any],
    runtime: dict[str, Any],
    output: Path,
) -> dict[str, Any]:
    reconciliation = _reconcile(mode, static, runtime)
    csv_path = ROOT / (OUTPUT_DIR.relative_to(ROOT)) / f"installed_facts_{mode}.csv"
    records = reconciliation["record_facts"]
    if records:
        fieldnames = sorted({key for record in records for key in record})
        with csv_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=fieldnames,
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerows(records)
    json_reconciliation = {
        key: value
        for key, value in reconciliation.items()
        if key != "record_facts"
    }
    json_reconciliation["record_facts_file"] = csv_path.name
    json_reconciliation["record_facts_sha256"] = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    rendered = json.dumps(
        json_reconciliation,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    ) + "\n"
    (output / "reconciliation.json").write_text(rendered, encoding="utf-8")
    tracked_path = OUTPUT_DIR / f"runtime_reconciliation_{mode}.json"
    path = ROOT / tracked_path.relative_to(ROOT)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(rendered, encoding="utf-8")
    summary = reconciliation["summary"]
    print(
        f"[init_data_audit:{mode}] modules={len(reconciliation['expected_modules'])} "
        f"source_xmlids={reconciliation['source_xmlids']} "
        f"installed_xmlids={reconciliation['installed_xmlids']} "
        f"missing_source={summary['missing_source_xmlid_count']} "
        f"db_orphans={summary['database_orphan_xmlid_count']} "
        f"mechanism_orphans={summary['mechanism_generated_orphan_xmlid_count']} "
        f"dynamic_orphans={summary['explained_dynamic_orphan_xmlid_count']} "
        f"unexplained_orphans={summary['unexplained_database_orphan_xmlid_count']} "
        f"model_mismatches={summary['model_mismatch_count']} "
        f"forbidden_modules={summary['forbidden_installed_module_count']} "
        f"forbidden_xmlids={summary['forbidden_installed_xmlid_count']} "
        f"seed={reconciliation.get('seed_status')} "
        f"clean=" + str(summary["reconciliation_clean"]).lower()
    )
    return reconciliation


def reusable_runtime_readback(
    existing: dict[str, Any],
    *,
    mode: str,
    modules: list[str],
    source_digest: str,
) -> bool:
    """Reuse installed facts when the exact source-data bytes are unchanged."""
    return (
        existing.get("mode") == mode
        and (mode != "demo" or (
            existing.get("seed_complete") is True
            and existing.get("seed_status") == "passed"
            and existing.get("demo_seed") == _demo_seed_plan()[0]
        ))
        and existing.get("expected_modules") == modules
        and existing.get("cleanup") == "removed"
        and existing.get("source_digest") == source_digest
    )


def runtime_audit(mode: str) -> int:
    profile = _profile(ENV_FILE)
    env = _safe_env(profile)
    output = RUNTIME_ROOT / mode
    output.mkdir(parents=True, exist_ok=True)
    static = write_static_outputs()
    module_sets = static["module_sets"]
    modules = _module_list(mode, module_sets)
    database = _database_name(mode)
    if mode == "demo":
        env["SC_DEMO_USER_PASSWORD"] = "audit-only-" + secrets.token_hex(12)
    target_models = sorted(
        {
            fact["model"]
            for fact in static["facts"]
            if fact["module"] in modules
            and fact["model"]
            and fact["model"] != "UNKNOWN"
            and re.fullmatch(r"[a-z][a-z0-9_.]+", fact["model"])
        }
    )
    source_xmlids = sorted(
        {
            fact["xmlid"]
            for fact in static["facts"]
            if fact["module"] in modules and fact["xmlid"]
        }
    )
    plan = {
        "mode": mode,
        "source_head": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            text=True,
            capture_output=True,
        ).stdout.strip(),
        "source_digest": static["identity"]["source_digest"],
        "expected_modules": modules,
        "forbidden_modules": forbidden_modules_for_mode(mode),
        "query_modules": sorted(set(modules + forbidden_modules_for_mode(mode))),
        "target_models": target_models,
        "source_xmlids": source_xmlids,
    }
    if mode == "demo":
        plan["demo_seed"] = _demo_seed_plan()[0]
    (output / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    source_head = plan["source_head"]
    readback_path = output / "readback.json"
    if readback_path.is_file() and not readback_path.is_symlink():
        existing = json.loads(readback_path.read_text(encoding="utf-8"))
        reusable_readback = reusable_runtime_readback(
            existing,
            mode=mode,
            modules=modules,
            source_digest=static["identity"]["source_digest"],
        )
        if reusable_readback:
            reconciliation = _publish_reconciliation(mode, static, existing, output)
            print(f"[init_data_audit:{mode}] reused verified runtime readback")
            return 0 if reconciliation["summary"]["audit_complete"] else 1
    _ensure_database_services(profile, env, output)
    marker = _read_marker(mode)
    installation_complete = False
    seed_complete = mode == "standard"
    seed_attempted = False
    seed_status = "not_applicable" if mode == "standard" else "not_run"
    if marker:
        marker_database = str(marker.get("database") or "")
        marker_matches = (
            marker.get("source_head") == source_head
            and marker.get("source_digest") == static["identity"]["source_digest"]
            and marker.get("modules") == modules
            and marker.get("demo_seed") == plan.get("demo_seed")
            and SAFE_DB_RE.fullmatch(marker_database)
        )
        if marker_matches and _database_exists(profile, env, marker_database):
            database = marker_database
            installation_complete = True
            seed_complete = bool(marker.get("seed_complete"))
            seed_attempted = bool(marker.get("seed_attempted"))
            seed_status = str(marker.get("seed_status") or seed_status)
            print(f"[init_data_audit:{mode}] reuse installed database={database}")
        else:
            if marker_database and SAFE_DB_RE.fullmatch(marker_database) and _database_exists(
                profile, env, marker_database
            ):
                _drop_database(profile, env, marker_database, output)
            _clear_marker(mode)
    cleanup = "not_created"
    runtime: dict[str, Any] | None = None
    try:
        if not installation_complete:
            _install(profile, env, mode=mode, database=database, modules=modules, output=output)
            installation_complete = True
            _write_marker(
                mode,
                {
                    "database": database,
                    "source_head": source_head,
                    "source_digest": static["identity"]["source_digest"],
                    "modules": modules,
                    "demo_seed": plan.get("demo_seed"),
                    "seed_complete": seed_complete,
                    "seed_attempted": seed_attempted,
                    "seed_status": seed_status,
                },
            )
        cleanup = "delete_pending"
        if mode == "demo" and not seed_complete and not seed_attempted:
            seed_status = _run_demo_seed(profile, env, database, output)
            seed_attempted = True
            seed_complete = seed_status == "passed"
            _write_marker(
                mode,
                {
                    "database": database,
                    "source_head": source_head,
                    "source_digest": static["identity"]["source_digest"],
                    "modules": modules,
                    "demo_seed": plan.get("demo_seed"),
                    "seed_complete": seed_complete,
                    "seed_attempted": seed_attempted,
                    "seed_status": seed_status,
                },
            )
        runtime = _capture_runtime(profile, env, database, plan, output)
        runtime["seed_status"] = seed_status
        runtime["seed_complete"] = seed_complete
        if mode == "demo":
            runtime["demo_seed"] = plan["demo_seed"]
    finally:
        if runtime is not None or not installation_complete:
            if cleanup == "delete_pending":
                cleanup = _drop_database(profile, env, database, output)
            elif not installation_complete:
                cleanup = _drop_database(profile, env, database, output)
            if cleanup == "removed":
                _clear_marker(mode)
        else:
            cleanup = "retained_for_capture_retry"
    if runtime is None:
        raise RuntimeError("runtime audit incomplete")
    runtime["cleanup"] = cleanup
    readback_path.write_text(
        json.dumps(runtime, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    reconciliation = _publish_reconciliation(mode, static, runtime, output)
    return 0 if reconciliation["summary"]["audit_complete"] and seed_complete and cleanup == "removed" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=("static", "write-static", "standard", "demo"),
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "static":
            payload = check_static_outputs()
            summary = payload["summary"]
            print(
                f"[init_data_audit:static-check] PASS facts={summary['fact_rows']} "
                f"layers={json.dumps(summary['by_layer'], sort_keys=True)} "
                f"recommendations={json.dumps(summary['by_recommendation'], sort_keys=True)}"
            )
            return 0
        if args.command == "write-static":
            payload = write_static_outputs()
            summary = payload["summary"]
            print(
                f"[init_data_audit:static-write] facts={summary['fact_rows']} "
                f"layers={json.dumps(summary['by_layer'], sort_keys=True)} "
                f"recommendations={json.dumps(summary['by_recommendation'], sort_keys=True)}"
            )
            return 0
        return runtime_audit(args.command)
    except subprocess.TimeoutExpired:
        print("[init_data_audit] BLOCKED timeout", file=sys.stderr)
        return 2
    except (OSError, ValueError, RuntimeError, KeyError) as exc:
        print(f"[init_data_audit] BLOCKED {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
