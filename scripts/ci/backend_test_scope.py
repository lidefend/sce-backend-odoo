#!/usr/bin/env python3
"""Prove test inputs separately from product runtime; never cancel test duties."""
from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess

def added_test_registration_only(path: str, paths: list[str], base: str, head: str, *, root: Path) -> bool:
    """Prove __init__ only imports newly added, independently selected test files.

    Removing/reordering existing registrations, helpers, executable statements,
    conditional/absolute imports and newly importing preexisting tests fall back.
    """
    if not all(re.fullmatch(r'[0-9a-f]{40}', sha) for sha in (base, head)):
        return False
    def git(*args):
        return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True,
                              timeout=15).stdout.decode('utf-8')

    def imports(text):
        names = []
        for node in ast.parse(text).body:
            if not isinstance(node, ast.ImportFrom) or node.level != 1 or node.module is not None:
                raise ValueError('not a literal relative test registration')
            for alias in node.names:
                if alias.asname or not re.fullmatch(r'test_[A-Za-z0-9_]+', alias.name):
                    raise ValueError('not a direct test import')
                names.append(alias.name)
        return names
    try:
        ancestor = git('merge-base', base, head).strip()
        for sha in (ancestor, head):
            if not re.fullmatch(r'100644 blob [0-9a-f]{40}\t' + re.escape(path) + r'\n',
                                git('ls-tree', sha, '--', path)):
                return False
        old = imports(git('show', f'{ancestor}:{path}'))
        new = imports(git('show', f'{head}:{path}'))
        additions = [name for name in new if name not in old]
        if not additions or len(additions) != len(set(additions)) or [name for name in new if name in old] != old:
            return False
        added_paths = set(git('diff', '--name-only', '--no-renames', '--diff-filter=A', ancestor, head).splitlines())
        for name in additions:
            test_path = str(Path(path).parent / (name + '.py'))
            if test_path not in added_paths or test_path not in paths:
                return False
            if not re.fullmatch(r'100644 blob [0-9a-f]{40}\t' + re.escape(test_path) + r'\n',
                                git('ls-tree', head, '--', test_path)):
                return False
            source = git('show', f'{head}:{test_path}')
            tree = ast.parse(source)
            classes = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
            if any(not isinstance(node, (ast.Import, ast.ImportFrom, ast.ClassDef))
                   and not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                            and isinstance(node.value.value, str)) for node in tree.body):
                return False
            collected = {node.name for node in tree.body if isinstance(node, ast.ClassDef)
                         and any(isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))
                                 and method.name.startswith('test_') for method in node.body)}
            if not classes or len(classes) != len(set(classes)) or set(classes) != collected:
                return False  # inherited-only / unenumerated new classes need broader coverage
        return True
    except (ValueError, SyntaxError, OSError, UnicodeError, subprocess.SubprocessError):
        return False


def proven_test_paths(paths, *, root: Path, base: str, head: str) -> tuple[str, ...]:
    """Only direct, nondeleted regular test files and proven registrations qualify."""
    if not all(re.fullmatch(r'[0-9a-f]{40}', sha or '') for sha in (base, head)):
        return ()
    try:
        def git(*args):
            return subprocess.run(['git', *args], cwd=root, check=True, capture_output=True,
                                  timeout=15).stdout.decode('utf-8')
        ancestor = git('merge-base', base, head).strip()
        changes = git('diff', '--name-only', '--no-renames', ancestor, head).splitlines()
        if not set(paths) <= set(changes):
            return ()
        qualified = []
        for path in paths:
            if re.fullmatch(r'(?:addons|demo_addons)/[A-Za-z_][A-Za-z0-9_]*/tests/test[A-Za-z0-9_.-]*\.py', path):
                previous = git('ls-tree', ancestor, '--', path)
                if previous and not re.fullmatch(r'100644 blob [0-9a-f]{40}\t' + re.escape(path) + r'\n', previous):
                    continue
                entry = git('ls-tree', head, '--', path)
                if re.fullmatch(r'100644 blob [0-9a-f]{40}\t' + re.escape(path) + r'\n', entry):
                    ast.parse(git('show', f'{head}:{path}'))
                    qualified.append(path)
            elif re.fullmatch(r'(?:addons|demo_addons)/[A-Za-z_][A-Za-z0-9_]*/tests/__init__\.py', path):
                if added_test_registration_only(path, changes, ancestor, head, root=root):
                    qualified.append(path)
        return tuple(sorted(qualified))
    except (SyntaxError, ValueError, OSError, UnicodeError, subprocess.SubprocessError):
        return ()
