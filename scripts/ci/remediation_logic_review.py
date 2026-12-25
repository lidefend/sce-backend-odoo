#!/usr/bin/env python3
"""Block new runtime structure in remediation branches.

Remediation (`fix/*`) only converges existing owners and consumers. New runtime
files, callables, public parameters, configuration keys, Make targets, and XML
records require a separate feature topic. A governance-only commit is the only
exemption and must be independently reviewable by its commit boundary.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath


ROOT = Path(__file__).resolve().parents[2]
REMEDIATION_PREFIX = "fix/"
GOVERNANCE_COMMIT_PREFIX = "governance:"

GOVERNANCE_ROOTS = (
    "scripts/ci/",
    "scripts/verify/",
    ".github/workflows/",
    ".agent/",
    "docs/",
)
GOVERNANCE_FILES = {"AGENTS.md", "make/ci.mk"}

RUNTIME_ROOTS = (
    "addons/",
    "customer_addons/",
    "demo_addons/",
    "frontend/",
    "scripts/ci/",
    "scripts/ops/",
    "scripts/release/",
    "scripts/db/",
    "scripts/test/",
    "scripts/verify/",
    "contracts/",
    "config/",
    "make/",
)
NON_RUNTIME_PARTS = {
    ".agent",
    ".github",
    "__pycache__",
    "docs",
    "node_modules",
    "tests",
}

PYTHON_SUFFIXES = {".py"}
SCRIPT_SUFFIXES = {".js", ".jsx", ".mjs", ".ts", ".tsx", ".vue"}
XML_SUFFIXES = {".xml"}
JSON_SUFFIXES = {".json"}

MAKE_TARGET = re.compile(
    r"^([A-Za-z0-9_.%/-]+(?:\s+[A-Za-z0-9_.%/-]+)*)\s*:(?!=)"
)
XML_RECORD_ID = re.compile(r"\bid\s*=\s*[\"']([^\"']+)[\"']")
JS_FUNCTION = re.compile(
    r"\b(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)"
)
JS_CLASS = re.compile(r"\bclass\s+([A-Za-z_$][\w$]*)")
JS_ARROW = re.compile(
    r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
    r"(?:async\s*)?(?:\(([^)]*)\)|([A-Za-z_$][\w$]*))\s*=>"
)
SHELL_FUNCTION = re.compile(
    r"^\s*(?:function\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\(\)\s*\{",
    re.MULTILINE,
)


@dataclass(frozen=True)
class Violation:
    kind: str
    path: str
    detail: str

    def as_dict(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "path": self.path,
            "detail": self.detail,
        }


@dataclass
class PythonSurface:
    definitions: set[str]
    signatures: dict[str, tuple[str, ...]]
    constants: set[str]
    class_fields: set[str]


@dataclass
class ScriptSurface:
    functions: dict[str, tuple[str, ...]]
    classes: set[str]


def _git(root: Path, *arguments: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", *arguments],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and result.returncode:
        raise RuntimeError(
            f"git {arguments[0]} failed: {result.stderr.strip()[:600]}"
        )
    return result.stdout


def _git_text(root: Path, revision: str, path: str) -> str:
    result = subprocess.run(
        ["git", "show", f"{revision}:{path}"],
        cwd=root,
        text=True,
        errors="replace",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    return result.stdout if result.returncode == 0 else ""


def _is_governance_path(path: str) -> bool:
    return path in GOVERNANCE_FILES or path.startswith(GOVERNANCE_ROOTS)


def _is_test_or_documentation(path: str) -> bool:
    pure = PurePosixPath(path)
    name = pure.name
    return bool(
        NON_RUNTIME_PARTS.intersection(pure.parts)
        or name.startswith("test_")
        or name.endswith("_test.py")
        or ".test." in name
        or ".spec." in name
    )


def _is_runtime_path(path: str) -> bool:
    if not path or path.startswith(".runtime/"):
        return False
    if _is_test_or_documentation(path):
        return False
    return (
        path in {"Makefile", "make/ci.mk"}
        or path.endswith("/Makefile")
        or path.startswith(RUNTIME_ROOTS)
    )


def _commit_paths(root: Path, revision: str) -> list[str]:
    return _git(
        root,
        "diff-tree",
        "--no-commit-id",
        "--name-only",
        "-r",
        revision,
    ).splitlines()


def _governance_commit_paths(root: Path, revision: str) -> set[str]:
    subject = _git(
        root,
        "show",
        "-s",
        "--format=%s",
        revision,
    ).strip()
    if not subject.startswith(GOVERNANCE_COMMIT_PREFIX):
        return set()
    paths = _commit_paths(root, revision)
    if paths and all(_is_governance_path(path) for path in paths):
        return set(paths)
    return set()


def _committed_entries(
    root: Path,
    base: str,
    head: str,
) -> list[tuple[str, str, str, str]]:
    status_output = _git(
        root,
        "diff",
        "--name-status",
        "--no-renames",
        "-z",
        f"{base}...{head}",
    )
    tokens = [item for item in status_output.split("\0") if item]
    entries = []
    for index in range(0, len(tokens), 2):
        status = tokens[index][:1]
        path = tokens[index + 1]
        if not _is_runtime_path(path):
            continue
        old = _git_text(root, base, path) if status != "A" else ""
        new = _git_text(root, head, path) if status != "D" else ""
        entries.append((status, path, old, new))
    return entries


def _worktree_entries(
    root: Path,
    base: str,
) -> list[tuple[str, str, str, str]]:
    status_output = _git(
        root,
        "diff",
        "--name-status",
        "--no-renames",
        "-z",
        base,
        "--",
    )
    tokens = [item for item in status_output.split("\0") if item]
    entries = []
    seen = set()
    for index in range(0, len(tokens), 2):
        status = tokens[index][:1]
        path = tokens[index + 1]
        seen.add(path)
        if not _is_runtime_path(path):
            continue
        old = _git_text(root, base, path) if status != "A" else ""
        target = root / path
        new = (
            target.read_text(encoding="utf-8")
            if status != "D" and target.is_file()
            else ""
        )
        entries.append((status, path, old, new))
    untracked = _git(
        root,
        "ls-files",
        "--others",
        "--exclude-standard",
        "-z",
    )
    for path in (item for item in untracked.split("\0") if item):
        if path in seen:
            continue
        if not _is_runtime_path(path):
            continue
        target = root / path
        entries.append(("A", path, "", target.read_text(encoding="utf-8")))
    return entries


class _PythonVisitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.scope: list[str] = []
        self.definitions: set[str] = set()
        self.signatures: dict[str, tuple[str, ...]] = {}
        self.constants: set[str] = set()
        self.class_fields: set[str] = set()

    def _qualified(self, name: str) -> str:
        return ".".join((*self.scope, name))

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        qualified = self._qualified(node.name)
        self.definitions.add(f"class:{qualified}")
        for statement in node.body:
            if isinstance(statement, ast.Assign):
                for target in statement.targets:
                    if isinstance(target, ast.Name):
                        self.class_fields.add(f"{qualified}.{target.id}")
            elif (
                isinstance(statement, ast.AnnAssign)
                and isinstance(statement.target, ast.Name)
            ):
                self.class_fields.add(f"{qualified}.{statement.target.id}")
        self.scope.append(node.name)
        for statement in node.body:
            self.visit(statement)
        self.scope.pop()

    def _visit_function(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
    ) -> None:
        qualified = self._qualified(node.name)
        self.definitions.add(f"function:{qualified}")
        arguments = (
            *(item.arg for item in node.args.posonlyargs),
            *(item.arg for item in node.args.args),
            *(item.arg for item in node.args.kwonlyargs),
            *([node.args.vararg.arg] if node.args.vararg else []),
            *([node.args.kwarg.arg] if node.args.kwarg else []),
        )
        self.signatures[qualified] = arguments
        self.scope.append(node.name)
        for statement in node.body:
            self.visit(statement)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_function(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_function(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        if not self.scope:
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and re.fullmatch(r"[A-Z][A-Z0-9_]*", target.id)
                ):
                    self.constants.add(target.id)
        self.generic_visit(node)


def _python_surface(source: str) -> PythonSurface | str:
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        return f"python syntax error: {error.msg}"
    visitor = _PythonVisitor()
    visitor.visit(tree)
    return PythonSurface(
        visitor.definitions,
        visitor.signatures,
        visitor.constants,
        visitor.class_fields,
    )


def _parameters(raw: str) -> tuple[str, ...]:
    result = []
    for item in raw.split(","):
        name = item.strip().split(":", 1)[0].split("=", 1)[0].strip()
        if re.fullmatch(r"[A-Za-z_$][\w$]*", name):
            result.append(name.lstrip("."))
    return tuple(result)


def _strip_script_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"(?m)^\s*//.*$", "", source)


def _script_surface(source: str) -> ScriptSurface:
    cleaned = _strip_script_comments(source)
    functions = {
        match.group(1): _parameters(match.group(2))
        for match in JS_FUNCTION.finditer(cleaned)
    }
    functions.update(
        {
            match.group(1): _parameters(
                match.group(2)
                if match.group(2) is not None
                else match.group(3)
            )
            for match in JS_ARROW.finditer(cleaned)
        }
    )
    return ScriptSurface(
        functions,
        set(JS_CLASS.findall(cleaned)),
    )


def _make_targets(source: str) -> set[str]:
    targets: set[str] = set()
    for raw in source.splitlines():
        if raw.startswith("\t") or raw.lstrip().startswith("#"):
            continue
        match = MAKE_TARGET.match(raw.strip())
        if not match:
            continue
        targets.update(match.group(1).split())
    return targets


def _json_key_paths(source: str) -> set[str] | str:
    try:
        document = json.loads(source)
    except ValueError as error:
        return f"invalid JSON: {error}"
    paths: set[str] = set()

    def walk(value, prefix: tuple[str, ...]) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                path = (*prefix, str(key))
                paths.add(".".join(path))
                walk(child, path)
        elif isinstance(value, list):
            for child in value:
                walk(child, prefix)

    walk(document, ())
    return paths


def _expanded_signature_detail(
    name: str,
    signature: tuple[str, ...],
    previous: list[tuple[str, ...]],
) -> str:
    if not previous:
        return ""
    previous_arity = max(len(item) for item in previous)
    if len(signature) <= previous_arity:
        return ""
    known = set().union(*(set(item) for item in previous))
    added = [item for item in signature if item not in known]
    if added:
        return f"{name}: added {','.join(added)}"
    return f"{name}: arity {previous_arity}->{len(signature)}"


def _compare_many(
    path: str,
    old_sources: list[str],
    new: str,
) -> list[Violation]:
    suffix = PurePosixPath(path).suffix.lower()
    violations: list[Violation] = []
    if suffix in PYTHON_SUFFIXES:
        before = [_python_surface(source) for source in old_sources]
        after = _python_surface(new)
        errors = sorted(
            [surface for surface in before if isinstance(surface, str)]
            + ([after] if isinstance(after, str) else [])
        )
        if errors:
            detail = errors[0]
            return [Violation("runtime_parse_failed", path, detail)]
        before_surfaces = [
            surface for surface in before if isinstance(surface, PythonSurface)
        ]
        known_definitions = set().union(
            *(surface.definitions for surface in before_surfaces)
        )
        for symbol in sorted(after.definitions - known_definitions):
            violations.append(
                Violation(
                    "runtime_definition_added",
                    path,
                    symbol,
                )
            )
        for name, signature in sorted(after.signatures.items()):
            previous = [
                surface.signatures[name]
                for surface in before_surfaces
                if name in surface.signatures
            ]
            detail = _expanded_signature_detail(
                name,
                signature,
                previous,
            )
            if detail:
                violations.append(
                    Violation(
                        "callable_api_expanded",
                        path,
                        detail,
                    )
                )
        known_constants = set().union(
            *(surface.constants for surface in before_surfaces)
        )
        for name in sorted(after.constants - known_constants):
            violations.append(
                Violation("runtime_constant_added", path, name)
            )
        known_class_fields = set().union(
            *(surface.class_fields for surface in before_surfaces)
        )
        for name in sorted(after.class_fields - known_class_fields):
            violations.append(
                Violation("runtime_state_added", path, name)
            )
    elif suffix in SCRIPT_SUFFIXES:
        before = [_script_surface(source) for source in old_sources]
        after = _script_surface(new)
        known_functions = set().union(
            *(set(surface.functions) for surface in before)
        )
        for name in sorted(set(after.functions) - known_functions):
            violations.append(
                Violation("runtime_function_added", path, name)
            )
        known_classes = set().union(
            *(surface.classes for surface in before)
        )
        for name in sorted(set(after.classes) - known_classes):
            violations.append(
                Violation("runtime_class_added", path, name)
            )
        for name, signature in sorted(after.functions.items()):
            previous = [
                surface.functions[name]
                for surface in before
                if name in surface.functions
            ]
            detail = _expanded_signature_detail(
                name,
                signature,
                previous,
            )
            if detail:
                violations.append(
                    Violation(
                        "callable_api_expanded",
                        path,
                        detail,
                    )
                )
    elif suffix == ".mk" or path.endswith("Makefile"):
        known = set().union(*(_make_targets(source) for source in old_sources))
        for target in sorted(_make_targets(new) - known):
            violations.append(
                Violation("make_target_added", path, target)
            )
    elif suffix in XML_SUFFIXES:
        known = set().union(
            *(set(XML_RECORD_ID.findall(source)) for source in old_sources)
        )
        for record in sorted(
            set(XML_RECORD_ID.findall(new)) - known
        ):
            violations.append(
                Violation("xml_record_added", path, record)
            )
    elif suffix in JSON_SUFFIXES and path.startswith(("config/", "contracts/")):
        before = [_json_key_paths(source) for source in old_sources]
        after = _json_key_paths(new)
        errors = sorted(
            [surface for surface in before if isinstance(surface, str)]
            + ([after] if isinstance(after, str) else [])
        )
        if errors:
            detail = errors[0]
            return [Violation("config_parse_failed", path, detail)]
        known = set().union(
            *(
                surface
                for surface in before
                if isinstance(surface, set)
            )
        )
        for key in sorted(after - known):
            violations.append(
                Violation("config_key_added", path, key)
            )
    elif suffix == ".sh":
        functions = set(SHELL_FUNCTION.findall(new))
        known = set().union(
            *(set(SHELL_FUNCTION.findall(source)) for source in old_sources)
        )
        for name in sorted(functions - known):
            violations.append(
                Violation("shell_function_added", path, name)
            )
    return violations


def _compare(
    path: str,
    old: str,
    new: str,
) -> list[Violation]:
    return _compare_many(path, [old], new)


def _entry_violations(
    entries: list[tuple[str, str, str, str]],
) -> list[Violation]:
    violations: list[Violation] = []
    for status, path, old, new in entries:
        if not _is_runtime_path(path):
            continue
        if status == "A":
            violations.append(
                Violation(
                    "runtime_file_added",
                    path,
                    "new runtime files belong to a separate feature topic",
                )
            )
            continue
        if status == "D" or not new:
            continue
        violations.extend(_compare(path, old, new))
    return violations


def _result(
    head_ref: str,
    violations: list[Violation],
    governance_paths: set[str],
) -> dict:
    violations = sorted(
        set(violations),
        key=lambda item: (item.path, item.kind, item.detail),
    )
    return {
        "status": "blocked" if violations else "convergence_only",
        "head_ref": head_ref,
        "governance_paths": sorted(governance_paths),
        "violations": [item.as_dict() for item in violations],
    }


def _merge_resolution_violations(
    root: Path,
    revision: str,
    parents: list[str],
) -> list[Violation]:
    """Return additions introduced by the merge resolution itself.

    A merge commit may import changes that already exist on another parent.
    Those changes belong to their source commits and must not be reclassified
    as remediation additions. Compare the result with the union of structured
    facts from all parents so parent-relative descriptions cannot hide a new
    file, symbol, target, key or expanded callable signature.
    """
    changed_paths: set[str] = set()
    for parent in parents:
        output = _git(
            root,
            "diff",
            "--name-only",
            "--no-renames",
            "-z",
            parent,
            revision,
        )
        changed_paths.update(
            path for path in output.split("\0") if path
        )
    violations: list[Violation] = []
    for path in sorted(item for item in changed_paths if _is_runtime_path(item)):
        if not _git(
            root,
            "ls-tree",
            "-r",
            "--name-only",
            revision,
            "--",
            path,
        ).strip():
            continue
        new = _git_text(root, revision, path)
        parent_sources = [
            _git_text(root, parent, path)
            for parent in parents
            if _git(
                root,
                "ls-tree",
                "-r",
                "--name-only",
                parent,
                "--",
                path,
            ).strip()
        ]
        if not parent_sources:
            violations.append(
                Violation(
                    "runtime_file_added",
                    path,
                    "new runtime files belong to a separate feature topic",
                )
            )
            continue
        violations.extend(
            _compare_many(
                path,
                parent_sources,
                new,
            )
        )
    return sorted(
        set(violations),
        key=lambda item: (item.path, item.kind, item.detail),
    )


def _assess_commits(
    root: Path,
    base: str,
    head: str,
) -> tuple[list[Violation], set[str]]:
    violations: list[Violation] = []
    governance_paths: set[str] = set()
    revisions = _git(
        root,
        "rev-list",
        "--reverse",
        "--topo-order",
        f"{base}..{head}",
    ).splitlines()
    for revision in revisions:
        parents = _git(
            root,
            "show",
            "-s",
            "--format=%P",
            revision,
        ).split()
        qualified = _governance_commit_paths(root, revision)
        if qualified:
            governance_paths.update(qualified)
            continue
        if len(parents) > 1:
            violations.extend(
                _merge_resolution_violations(
                    root,
                    revision,
                    parents,
                )
            )
            continue
        parent = parents[0]
        violations.extend(
            _entry_violations(
                _committed_entries(root, parent, revision)
            )
        )
    return violations, governance_paths


def assess(root: Path, base: str, head: str, head_ref: str, paths=()) -> dict:
    del paths  # Git owns the exact diff; caller-provided paths cannot widen or narrow it.
    if not str(head_ref or "").startswith(REMEDIATION_PREFIX):
        return {
            "status": "not_required",
            "head_ref": head_ref,
            "violations": [],
        }
    comparison_base = _git(root, "merge-base", base, head).strip()
    if not comparison_base:
        raise RuntimeError(f"no merge base for {base} and {head}")
    violations, governance_paths = _assess_commits(
        root,
        comparison_base,
        head,
    )
    return _result(head_ref, violations, governance_paths)


def _default_base(root: Path) -> str:
    for reference in ("origin/main", "main"):
        result = subprocess.run(
            ["git", "merge-base", "HEAD", reference],
            cwd=root,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    raise RuntimeError("cannot derive remediation base from origin/main or main")


def assess_worktree(root: Path, base: str = "", head_ref: str = "") -> dict:
    branch = head_ref or _git(
        root,
        "branch",
        "--show-current",
    ).strip()
    resolved_base = base or _default_base(root)
    if not branch.startswith(REMEDIATION_PREFIX):
        return {
            "status": "not_required",
            "head_ref": branch,
            "violations": [],
        }
    violations, governance_paths = _assess_commits(
        root,
        resolved_base,
        "HEAD",
    )
    violations.extend(
        _entry_violations(_worktree_entries(root, "HEAD"))
    )
    return _result(branch, violations, governance_paths)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--base", default="")
    parser.add_argument("--head", default="")
    parser.add_argument("--head-ref", default="")
    parser.add_argument("--worktree", action="store_true")
    args = parser.parse_args()
    if args.worktree:
        result = assess_worktree(args.root, args.base, args.head_ref)
    else:
        if not args.base or not args.head or not args.head_ref:
            parser.error("--base, --head and --head-ref are required without --worktree")
        result = assess(
            args.root,
            args.base,
            args.head,
            args.head_ref,
        )
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 1 if result["status"] == "blocked" else 0


if __name__ == "__main__":
    sys.exit(main())
