#!/usr/bin/env python3
"""Reject static Odoo Selection declarations that cannot reflect to metadata."""

from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SMART_CORE = ROOT / "addons" / "smart_core"


def _mapping_kind(node: ast.AST) -> str:
    if isinstance(node, ast.List):
        return "list"
    if isinstance(node, ast.Tuple):
        return "tuple"
    return "dynamic"


def _module_constants(tree: ast.Module) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        else:
            continue
        kind = _mapping_kind(node.value)
        if kind == "dynamic":
            continue
        for target in targets:
            if isinstance(target, ast.Name):
                constants[target.id] = kind
    return constants


def _selection_argument(call: ast.Call) -> ast.AST | None:
    if call.args:
        return call.args[0]
    return next(
        (keyword.value for keyword in call.keywords if keyword.arg == "selection"),
        None,
    )


def _is_list_projection(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "list"
    )


def violations(path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    constants = _module_constants(tree)
    failures: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "Selection"
        ):
            continue
        argument = _selection_argument(node)
        if argument is None:
            continue
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            continue
        if isinstance(argument, (ast.List, ast.ListComp, ast.Lambda)) or _is_list_projection(argument):
            continue
        if isinstance(argument, ast.Tuple):
            failures.append((node.lineno, "Selection uses a tuple literal"))
            continue
        if isinstance(argument, ast.Name):
            kind = constants.get(argument.id)
            if kind == "list":
                continue
            failures.append((
                node.lineno,
                f"Selection constant {argument.id!r} resolves to {kind or 'unknown'}",
            ))
            continue
        failures.append((
            node.lineno,
            "Selection must use a list, list(constant), or callable/string method name",
        ))
    return failures


def validate(root: Path = SMART_CORE) -> list[str]:
    errors: list[str] = []
    for path in sorted(root.rglob("*.py")):
        for line, reason in violations(path):
            errors.append(f"{path.relative_to(ROOT)}:{line}: {reason}")
    return errors


def main() -> int:
    errors = validate()
    if errors:
        print("[native-selection-declaration] FAIL")
        for error in errors:
            print("  " + error)
        return 1
    print("[native-selection-declaration] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
