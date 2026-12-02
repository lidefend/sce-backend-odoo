"""Read declared handler policies without importing Odoo or inventing intent facts.

This is a source audit, not the installed runtime registry. Dynamic handlers are
reported by their possible effects; runtime resolves their actual parameters.
"""
from __future__ import annotations

import ast
import importlib.util
from pathlib import Path


def _policy_module():
    path = Path(__file__).resolve().parents[1] / "core/intent_operation_policy.py"
    spec = importlib.util.spec_from_file_location("handler_source_execution_policy", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _literal(node, constants):
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    if isinstance(node, ast.Subscript):
        container, key = _literal(node.value, constants), _literal(node.slice, constants)
        return container.get(key) if isinstance(container, dict) else None
    if isinstance(node, (ast.List, ast.Tuple)):
        values = [_literal(item, constants) for item in node.elts]
        return tuple(values) if isinstance(node, ast.Tuple) else values
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return None


def _assignments(body, constants):
    values = {}
    for node in body:
        if isinstance(node, ast.Assign):
            value = _literal(node.value, {**constants, **values})
            for target in node.targets:
                if isinstance(target, ast.Name):
                    values[target.id] = value
    return values


def handler_policy_rows(root: Path, handler_dirs=None) -> list[dict]:
    policy = _policy_module()
    boundary = root / "addons/smart_core/utils/backend_contract_boundaries.py"
    imported = _assignments(ast.parse(boundary.read_text()).body, {}) if boundary.is_file() else {}
    rows = []
    owners = {}
    directories = sorted((root / "addons").glob("*/handlers")) if handler_dirs is None else handler_dirs
    for directory in directories:
        for path in sorted(directory.glob("*.py")):
            tree = ast.parse(path.read_text(), filename=str(path))
            constants = {}
            for node in tree.body:
                if isinstance(node, ast.ImportFrom) and (node.module or "").endswith("backend_contract_boundaries"):
                    for alias in node.names:
                        if alias.name in imported:
                            constants[alias.asname or alias.name] = imported[alias.name]
            constants.update(_assignments(tree.body, constants))
            classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
            attributes = {name: _assignments(cls.body, constants) for name, cls in classes.items()}

            missing = object()

            def inherited(name, key, visited=()):
                if name in visited or name not in classes:
                    return missing
                if key in attributes[name]:
                    return attributes[name][key]
                for base in classes[name].bases:
                    if isinstance(base, ast.Name):
                        value = inherited(base.id, key, (*visited, name))
                        if value is not missing:
                            return value
                return missing

            for name, cls in classes.items():
                attrs = attributes[name]
                if "INTENT_TYPE" not in attrs:
                    continue
                intent = attrs["INTENT_TYPE"]
                if not isinstance(intent, str) or not intent.strip():
                    raise ValueError(f"unresolved concrete intent declaration: {path}::{name}")
                carrier = {"EXECUTION_POLICIES": attrs.get("EXECUTION_POLICIES")}
                if any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "execution_policy_for" for node in cls.body):
                    carrier["execution_policy_for"] = lambda params: None
                declared = policy.declared_execution_policies(type(name, (), carrier))
                mutates = any(policy.policy_for_handler(type(name, (), {"EXECUTION_POLICIES": (item,)}))["mutates"] for item in declared)
                groups = inherited(name, "REQUIRED_GROUPS")
                if groups is missing:
                    groups = []
                if not isinstance(groups, list) or any(not isinstance(group, str) or not group.strip() for group in groups):
                    raise ValueError(f"unresolved REQUIRED_GROUPS: {path}::{name}")
                acl_mode = inherited(name, "ACL_MODE")
                if acl_mode is missing:
                    acl_mode = ""
                if not isinstance(acl_mode, str):
                    raise ValueError(f"unresolved ACL_MODE: {path}::{name}")
                source = str(path.relative_to(root))
                if intent in owners:
                    raise ValueError(f"duplicate source intent {intent}: {owners[intent]} and {source}")
                owners[intent] = source
                rows.append({"intent_type": intent, "class_name": name, "source": source,
                             "policies": list(declared), "is_write": mutates,
                             "required_groups": groups, "acl_mode": acl_mode})
    return sorted(rows, key=lambda row: row["intent_type"])
