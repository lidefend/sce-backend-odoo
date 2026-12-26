#!/usr/bin/env python3
"""Select test classes from the current run's changed Odoo test files.

The local iteration lane runs only the affected test-only surface. Full owning
module baselines remain the remote integration authority unless a production
model, handler, security or workflow input changed in the same module.
"""
from __future__ import annotations

import argparse
import ast
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.ops.agent_run_context import delta_paths, resolve_run

TEST_LIFECYCLE_METHODS = {
    "setUp",
    "setUpClass",
    "tearDown",
    "tearDownClass",
}


def _test_source(path: Path) -> ast.Module:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError) as exc:
        raise ValueError(f"unreadable test source: {path}") from exc


def _module_path(path: Path, module: str) -> Path | None:
    if not module:
        return None
    if module.startswith("."):
        level = len(module) - len(module.lstrip("."))
        target = path.parent
        for _ in range(max(0, level - 1)):
            target = target.parent
        remainder = module[level:]
        return target.joinpath(*remainder.split(".")).with_suffix(".py") if remainder else target
    if module.startswith("odoo.addons."):
        parts = module.split(".")[2:]
        candidate = ROOT.joinpath("addons", *parts).with_suffix(".py")
        return candidate if candidate.is_file() else None
    return None


def _imports(tree: ast.Module) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    named: dict[str, tuple[str, str]] = {}
    modules: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            module = ("." * int(getattr(node, "level", 0) or 0)) + (node.module or "")
            for alias in node.names:
                local_name = alias.asname or alias.name
                if alias.name == "*":
                    continue
                if node.module is None:
                    modules[local_name] = module + alias.name
                elif module:
                    named[local_name] = (module, alias.name)
                else:
                    modules[local_name] = f".{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                modules[alias.asname or alias.name.split(".")[0]] = alias.name
    return named, modules


def _decorated_as_odoo_test(node: ast.ClassDef) -> bool:
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Name) and target.id == "tagged":
            return True
    return False


def _looks_like_test_class(node: ast.ClassDef) -> bool:
    return node.name.startswith("Test") or node.name.endswith(("Test", "Tests")) or _decorated_as_odoo_test(node)


def _class_kind(
    path: Path,
    node: ast.ClassDef,
    *,
    seen: set[tuple[Path, str]],
) -> str:
    key = (path.resolve(), node.name)
    if key in seen:
        return "unknown"
    seen = {*seen, key}
    tree = _test_source(path)
    named_imports, module_imports = _imports(tree)
    local_classes = {
        item.name: item for item in tree.body if isinstance(item, ast.ClassDef)
    }
    kinds: set[str] = set()

    def resolve_class(module: str, class_name: str) -> str:
        module_path = _module_path(path, module)
        if module_path is None or not module_path.is_file():
            return "unknown"
        module_tree = _test_source(module_path)
        target = next(
            (
                item for item in module_tree.body
                if isinstance(item, ast.ClassDef) and item.name == class_name
            ),
            None,
        )
        return _class_kind(module_path, target, seen=seen) if target is not None else "unknown"

    for base in node.bases:
        if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
            owner = base.value.id
            if owner == "unittest" and base.attr == "TestCase":
                kinds.add("offline")
                continue
            if owner in module_imports:
                kinds.add(resolve_class(module_imports[owner], base.attr))
                continue
            imported = named_imports.get(owner)
            if imported:
                module, _name = imported
                kinds.add(resolve_class(f"{module}.{base.attr}", "") if module else "unknown")
                continue
        if isinstance(base, ast.Name):
            if base.id in local_classes:
                kinds.add(_class_kind(path, local_classes[base.id], seen=seen))
                continue
            imported = named_imports.get(base.id)
            if imported:
                module, imported_name = imported
                if module == "unittest" and imported_name == "TestCase":
                    kinds.add("offline")
                elif module == "odoo.tests" or module.startswith("odoo.tests."):
                    kinds.add("orm")
                else:
                    kinds.add(resolve_class(module, imported_name))
                continue
            if base.id == "TestCase" and "TestCase" in module_imports:
                kinds.add("offline")
                continue
        kinds.add("unknown")

    if "orm" in kinds and "offline" in kinds:
        raise ValueError(f"ambiguous Odoo/unittest test base: {path}:{node.name}")
    if "orm" in kinds:
        return "orm"
    if "offline" in kinds:
        return "offline"
    return "unknown"


def odoo_test_classes(path: Path) -> list[ast.ClassDef]:
    tree = _test_source(path)
    class_nodes = [node for node in tree.body if isinstance(node, ast.ClassDef)]
    if not class_nodes:
        raise ValueError(f"changed test file declares no class: {path}")
    odoo_classes = []
    for node in class_nodes:
        kind = _class_kind(path, node, seen=set())
        if kind == "orm":
            odoo_classes.append(node)
        elif kind == "unknown" and _looks_like_test_class(node):
            raise ValueError(f"cannot identify Odoo or unittest test base: {path}:{node.name}")
    return odoo_classes


def classes(path: Path, module: str) -> list[str]:
    names = sorted(node.name for node in odoo_test_classes(path))
    return [f"/{module}:{name}" for name in names]


def _node_signature(node: ast.AST) -> str:
    return ast.dump(node, include_attributes=False)


def _method_calls(node: ast.AST) -> set[str]:
    calls = set()
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        if (
            isinstance(child.func, ast.Attribute)
            and isinstance(child.func.value, ast.Name)
            and child.func.value.id in {"self", "cls"}
        ):
            calls.add(child.func.attr)
        elif isinstance(child.func, ast.Name):
            calls.add(child.func.id)
    return calls


def changed_methods(
    root: Path,
    module: str,
    relative: str,
    base: str,
) -> list[str]:
    current_path = root / relative
    current_classes = {
        node.name: node
        for node in odoo_test_classes(current_path)
    }
    result = subprocess.run(
        ["git", "show", f"{base}:{relative}"],
        cwd=root,
        text=True,
        capture_output=True,
        check=False,
    )
    if result.returncode:
        return classes(current_path, module)
    try:
        before_tree = ast.parse(result.stdout, filename=f"{base}:{relative}")
        after_tree = _test_source(current_path)
    except (SyntaxError, ValueError):
        return classes(current_path, module)
    before_classes = {
        node.name: node
        for node in before_tree.body
        if isinstance(node, ast.ClassDef)
    }
    if (
        [_node_signature(node) for node in before_tree.body if not isinstance(node, ast.ClassDef)]
        != [_node_signature(node) for node in after_tree.body if not isinstance(node, ast.ClassDef)]
    ):
        return classes(current_path, module)
    tags = []
    for name, current in current_classes.items():
        previous = before_classes.get(name)
        if previous is None:
            tags.append(f"/{module}:{name}")
            continue
        current_shell = (
            [_node_signature(node) for node in current.decorator_list],
            [_node_signature(node) for node in current.bases],
            [_node_signature(node) for node in current.keywords],
            [
                _node_signature(node)
                for node in current.body
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            ],
        )
        previous_shell = (
            [_node_signature(node) for node in previous.decorator_list],
            [_node_signature(node) for node in previous.bases],
            [_node_signature(node) for node in previous.keywords],
            [
                _node_signature(node)
                for node in previous.body
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            ],
        )
        if current_shell != previous_shell:
            tags.append(f"/{module}:{name}")
            continue
        current_methods = {
            node.name: node for node in current.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        previous_methods = {
            node.name: node for node in previous.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        changed_helpers = {
            method_name
            for method_name, method in current_methods.items()
            if (
                method_name not in previous_methods
                or _node_signature(method) != _node_signature(previous_methods[method_name])
            )
            and not method_name.startswith("test_")
        }
        if set(previous_methods) - set(current_methods):
            tags.append(f"/{module}:{name}")
            continue
        affected = set(changed_helpers)
        while True:
            callers = {
                method_name
                for method_name, method in current_methods.items()
                if method_name not in affected
                and _method_calls(method) & affected
            }
            if not callers:
                break
            affected.update(callers)
        if affected & TEST_LIFECYCLE_METHODS:
            tags.append(f"/{module}:{name}")
            continue
        for method_name, method in sorted(current_methods.items()):
            if (
                method_name.startswith("test_")
                and (
                    method_name not in previous_methods
                    or _node_signature(method) != _node_signature(previous_methods[method_name])
                    or method_name in affected
                )
            ):
                tags.append(f"/{module}:{name}.{method_name}")
    return sorted(set(tags))


def selection(
    root: Path,
    module: str,
    *,
    paths: list[str] | None = None,
    base: str = "",
) -> list[str]:
    if not re.fullmatch(r"[a-z][a-z0-9_]*", str(module or "")):
        raise ValueError("invalid Odoo module")
    if paths is None:
        selected = resolve_run(root)
        if selected is None:
            raise ValueError("no registered run")
        _, run = selected
        base = base or run["baseline_sha"]
        paths = delta_paths(root, run["baseline_sha"])
    prefix = f"addons/{module}/tests/"
    paths = [
        path for path in paths
        if path.startswith(prefix)
        and Path(path).name.startswith("test_")
        and path.endswith(".py")
        and (root / path).is_file()
    ]
    if not paths:
        raise ValueError(f"no changed test files for module: {module}")
    tags: list[str] = []
    for relative in paths:
        if base:
            tags.extend(changed_methods(root, module, relative, base))
        else:
            tags.extend(classes(root / relative, module))
    return sorted(set(tags))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--module", required=True)
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args(argv)
    try:
        tags = selection(args.root.resolve(), args.module)
    except (OSError, ValueError, TypeError) as exc:
        print(f"[changed-odoo-tests] BLOCKED {exc}", file=sys.stderr)
        return 2
    print(",".join(tags))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
