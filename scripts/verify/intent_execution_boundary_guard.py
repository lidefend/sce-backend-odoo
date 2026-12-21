#!/usr/bin/env python3
"""Freeze the generic native-operation intent surface."""
from __future__ import annotations

import ast
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
PROXY_PATH = "addons/smart_core/core/native_operation_proxy.py"
SPECIALIZED_DATA_INTENTS = frozenset({"api.data.aggregate", "api.data.import"})


def nested_handler_call_errors(tree: ast.Module) -> list[str]:
    """Only implementation inheritance may call handle directly."""
    classes = {node.name: node for node in tree.body if isinstance(node, ast.ClassDef)}
    def ancestors(name, seen=()):
        if name in seen or name not in classes:
            return set()
        direct = {base.id for base in classes[name].bases if isinstance(base, ast.Name)}
        return direct | set().union(*(ancestors(base, (*seen, name)) for base in direct))
    errors = []
    for name, cls in classes.items():
        inherited = ancestors(name)
        for node in ast.walk(cls):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute) or node.func.attr != "handle":
                continue
            receiver = node.func.value
            if isinstance(receiver, ast.Call) and isinstance(receiver.func, ast.Name) and receiver.func.id == "super":
                continue
            if (isinstance(receiver, ast.Name) and receiver.id in inherited
                    and node.args and isinstance(node.args[0], ast.Name) and node.args[0].id == "self"):
                continue
            errors.append(f"{name}:{node.lineno}: direct handle call bypasses installed intent execution")
    return errors


def _assignment_value(node: ast.Assign) -> Any:
    if (
        isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id in {"set", "frozenset", "tuple", "list"}
        and node.value.args
    ):
        try:
            items = ast.literal_eval(node.value.args[0])
        except Exception:
            return None
        if not isinstance(items, (set, frozenset, list, tuple)):
            return None
        return tuple(items)
    try:
        return ast.literal_eval(node.value)
    except Exception:
        return None


def _module_constants(tree: ast.Module) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        value = _assignment_value(node)
        if value is None:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                values[target.id] = value
    return values


def _class_attrs(cls: ast.ClassDef) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for node in cls.body:
        if not isinstance(node, ast.Assign):
            continue
        value = _assignment_value(node)
        if value is None:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                values[target.id] = value
    return values


def _boundary(root: Path) -> tuple[set[str], set[str]]:
    tree = ast.parse((root / PROXY_PATH).read_text(encoding="utf-8"))
    constants = _module_constants(tree)
    intents = constants.get("GENERIC_EXECUTION_INTENTS")
    kinds = constants.get("GENERIC_EXECUTION_SOURCE_KINDS")
    if not isinstance(intents, (set, frozenset, list, tuple)):
        raise ValueError("GENERIC_EXECUTION_INTENTS is not an explicit collection")
    if not isinstance(kinds, (set, frozenset, list, tuple)):
        raise ValueError("GENERIC_EXECUTION_SOURCE_KINDS is not an explicit collection")
    return {str(item) for item in intents}, {str(item) for item in kinds}


def _model_names(root: Path) -> set[str]:
    models: set[str] = set()
    for path in (root / "addons").rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            else:
                continue
            value = node.value
            if not isinstance(value, ast.Constant) or not isinstance(value.value, str):
                continue
            for target in targets:
                if isinstance(target, ast.Name) and target.id == "_name":
                    models.add(value.value)
    return models


def _model_bound(intent: str, models: set[str]) -> str:
    for model in sorted(models, key=len, reverse=True):
        if intent == model or intent.startswith(f"{model}."):
            return model
    return ""


def _data_mutation_errors(cls: ast.ClassDef) -> list[str]:
    """Check actual mutation call sites, not the presence of a proxy import.

    The multipurpose handler uses inline proxy construction so every initial
    and retry mutation can be bound syntactically to the native executor.
    This does not claim to prove arbitrary Python data flow or runtime ACLs.
    """
    errors = []
    for method_name, operation in (("_op_create", "create"), ("_op_write", "write")):
        method = next((node for node in cls.body
                       if isinstance(node, ast.FunctionDef) and node.name == method_name), None)
        calls = [] if method is None else [node for node in ast.walk(method)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"create", "write", "unlink"}]
        if not calls:
            errors.append(f"api.data: {method_name} has no native proxy mutation")
        for call in calls:
            receiver = call.func.value
            if not (call.func.attr == operation and isinstance(receiver, ast.Call)
                    and isinstance(receiver.func, ast.Name)
                    and receiver.func.id == "NativeOperationProxy"):
                errors.append(f"api.data: {method_name} bypasses NativeOperationProxy at line {call.lineno}")
    return errors


def inspect(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []
    generic_intents, generic_kinds = _boundary(root)
    models = _model_names(root)
    declared: dict[str, list[str]] = {}
    generic_handlers: list[str] = []
    actual_model_bound: dict[str, dict[str, str]] = {}

    for path in sorted((root / "addons").glob("*/handlers/*.py")):
        relative = path.relative_to(root).as_posix()
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(path))
        errors.extend(f"{relative}::{error}" for error in nested_handler_call_errors(tree))
        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            attrs = _class_attrs(cls)
            intent = str(attrs.get("INTENT_TYPE") or "").strip()
            aliases = [str(item).strip() for item in (attrs.get("ALIASES") or []) if str(item).strip()]
            source_kind = str(attrs.get("SOURCE_KIND") or "").strip()
            names = [name for name in [intent, *aliases] if name]
            if intent and any(isinstance(node, ast.FunctionDef) and node.name == "run"
                              for node in cls.body):
                errors.append(f"{intent}: handler overrides the unified run authorization entry")
            if intent == "api.data":
                if intent not in generic_intents:
                    errors.append("api.data: public mutation entry missing from generic execution set")
                errors.extend(_data_mutation_errors(cls))
            for name in names:
                declared.setdefault(name, []).append(f"{relative}::{cls.name}")
                model = _model_bound(name, models)
                if model:
                    actual_model_bound[name] = {
                        "model": model,
                        "owner": f"{relative}::{cls.name}",
                    }

            if intent.startswith("api.data.") and intent not in generic_intents | SPECIALIZED_DATA_INTENTS:
                errors.append(f"unregistered api.data operation intent: {intent} ({relative}::{cls.name})")

            if source_kind in generic_kinds and intent not in generic_intents:
                errors.append(
                    f"generic source kind outside the closed intent set: {intent} ({source_kind})"
                )
            if intent not in generic_intents:
                continue

            generic_handlers.append(intent)
            if source_kind not in generic_kinds:
                errors.append(f"{intent}: source kind is not a registered generic execution kind")
            if "NativeOperationProxy(" not in text:
                errors.append(f"{intent}: does not execute through NativeOperationProxy")
            if "ALLOWED_MODELS" in text or "WRITE_ALLOWLIST" in text:
                errors.append(f"{intent}: generic handler owns a model/field allowlist")

    for intent in sorted(generic_intents):
        owners = declared.get(intent, [])
        if len(owners) != 1:
            errors.append(f"{intent}: expected exactly one handler declaration, found {owners}")
    for intent in sorted(actual_model_bound):
        errors.append(
            f"new model-bound public intent is forbidden: {intent} "
            f"({actual_model_bound[intent]['model']}); put model in payload and use a generic operation"
        )

    payload = {
        "ok": not errors,
        "summary": {
            "generic_intent_count": len(generic_intents),
            "generic_handler_count": len(generic_handlers),
            "generic_source_kind_count": len(generic_kinds),
            "model_bound_public_intent_count": len(actual_model_bound),
            "model_bound_public_intent_budget": 0,
            "error_count": len(errors),
        },
        "generic_intents": sorted(generic_intents),
        "generic_source_kinds": sorted(generic_kinds),
        "specialized_data_intents": sorted(SPECIALIZED_DATA_INTENTS),
        "model_bound_public_intents": actual_model_bound,
        "errors": errors,
    }
    return payload


def main() -> int:
    payload = inspect()
    print(
        "[intent_execution_boundary_guard] "
        f"generic_intents={payload['summary']['generic_intent_count']} "
        f"handlers={payload['summary']['generic_handler_count']} "
        f"errors={payload['summary']['error_count']}"
    )
    for error in payload["errors"]:
        print(f"- {error}")
    return 0 if payload["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
