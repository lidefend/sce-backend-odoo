"""Review signals from changed Odoo model code, without an upstream inventory."""

from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
import json
from pathlib import PurePosixPath
import re
import subprocess


LIFECYCLE = {"create", "write", "unlink", "load", "default_get"}
MUTATIONS = {"create", "write", "unlink", "load"}
RECORDSET_METHODS = {
    "browse", "exists", "filtered", "search", "sorted", "sudo",
    "with_company", "with_context", "with_env", "with_user",
}
NON_RUNTIME = {"tests", "migrations", "upgrades", "fixtures"}
ADDON_ROOTS = {"addons", "customer_addons", "demo_addons"}


def _python_sources(path):
    parts = PurePosixPath(path).parts
    return (
        len(parts) >= 3 and parts[0] in ADDON_ROOTS and path.endswith(".py")
        and not NON_RUNTIME.intersection(parts[2:-1])
        and not parts[-1].startswith("test_")
    )


def _literal(node, kind):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, kind) else None


def _symbol(node):
    return ast.dump(node, include_attributes=False)


def _call_name(node):
    return node.func.attr if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) else None


def _attributes(cls):
    values = {}
    for node in cls.body:
        if isinstance(node, ast.Assign):
            values.update((target.id, node.value) for target in node.targets if isinstance(target, ast.Name))
    return values


_ENV = object()
_UNRESOLVED_ENV = object()
_UNRESOLVED_MODEL = object()


def _merge_binding(left, right):
    if left == right:
        return left
    if left in (_ENV, _UNRESOLVED_ENV) or right in (_ENV, _UNRESOLVED_ENV):
        return _UNRESOLVED_ENV
    if left is not None or right is not None:
        return _UNRESOLVED_MODEL
    return None


class _RiskCalls(ast.NodeVisitor):
    """Follow local model bindings through statements and merge uncertain branches."""

    def __init__(self, model, method):
        self.model = model
        self.bindings = {}
        arguments = (*method.args.posonlyargs, *method.args.args)
        if arguments:
            self.bindings[arguments[0].arg] = model
        self.kinds = set()

    def _binding(self, node):
        if isinstance(node, ast.Name):
            return self.bindings.get(node.id)
        if isinstance(node, ast.Attribute):
            if node.attr == "env":
                return _ENV
            if self._binding(node.value) is not None:
                return _UNRESOLVED_MODEL
        if isinstance(node, ast.Subscript):
            base = self._binding(node.value)
            if base is _ENV:
                return _literal(node.slice, str) or _UNRESOLVED_MODEL
            if base is _UNRESOLVED_ENV:
                return _UNRESOLVED_MODEL
            if base:
                return base
        if name := _call_name(node):
            receiver = self._binding(node.func.value)
            if name in RECORDSET_METHODS:
                return receiver
            if receiver is not None:
                return _UNRESOLVED_MODEL
        if isinstance(node, ast.IfExp):
            return _merge_binding(self._binding(node.body), self._binding(node.orelse))
        return None

    def _bind(self, target, value):
        if isinstance(target, ast.Name):
            self.bindings[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            for item in target.elts:
                self._bind(item, None)

    def visit_Assign(self, node):
        self.visit(node.value)
        value = self._binding(node.value)
        for target in node.targets:
            self._bind(target, value)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit(node.value)
            self._bind(node.target, self._binding(node.value))

    def visit_If(self, node):
        self.visit(node.test)
        before = self.bindings.copy()
        for statement in node.body:
            self.visit(statement)
        body = self.bindings
        self.bindings = before
        for statement in node.orelse:
            self.visit(statement)
        self._merge_with(body)

    def visit_For(self, node):
        self.visit(node.iter)
        before = self.bindings.copy()
        self._bind(node.target, self._binding(node.iter))
        for statement in node.body:
            self.visit(statement)
        self._merge_with(before)
        for statement in node.orelse:
            self.visit(statement)

    def _merge_with(self, other):
        self.bindings = {
            name: _merge_binding(self.bindings.get(name), other.get(name))
            for name in self.bindings.keys() | other.keys()
        }

    def visit_Call(self, node):
        name = _call_name(node)
        if name == "sudo":
            flag = _argument(node, "flag")
            if flag is None or _literal(flag, bool) is True:
                self.kinds.add("privileged_execution")
            elif _literal(flag, bool) is not False:
                self.kinds.add("unresolved_privilege")
        elif name == "with_user":
            user = _argument(node, "user")
            if _literal(user, int) == 1 or (
                isinstance(user, ast.Name) and user.id == "SUPERUSER_ID"
            ):
                self.kinds.add("privileged_execution")
            elif not isinstance(user, ast.Constant):
                self.kinds.add("unresolved_privilege")
        elif name in MUTATIONS:
            target = self._binding(node.func.value)
            if target is _UNRESOLVED_MODEL:
                self.kinds.add("unresolved_model_write")
            elif isinstance(target, str) and target != self.model:
                self.kinds.add("cross_model_write")
        self.generic_visit(node)


def _argument(node, name):
    if node.args:
        return node.args[0]
    return next((keyword.value for keyword in node.keywords if keyword.arg == name), None)


class _WithoutDocstrings(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        node.body = _method_statements(node)
        return self.generic_visit(node)

    visit_AsyncFunctionDef = visit_FunctionDef
    visit_ClassDef = visit_FunctionDef


def _semantic_digest(*nodes):
    syntax = [_symbol(_WithoutDocstrings().visit(deepcopy(node))) for node in nodes]
    return hashlib.sha256(json.dumps(syntax).encode()).hexdigest()


def _method_statements(method):
    body = method.body
    if ast.get_docstring(method, clean=False) is not None:
        body = body[1:]
    return body


def _forward_only(method):
    body = _method_statements(method)
    if len(body) != 1 or not isinstance(body[0], ast.Return):
        return False
    call = body[0].value
    if _call_name(call) != method.name:
        return False
    receiver = call.func.value
    if not isinstance(receiver, ast.Call) or _symbol(receiver) != _symbol(ast.parse("super()", mode="eval").body):
        return False
    arguments = method.args
    positional = [arg.arg for arg in (*arguments.posonlyargs, *arguments.args)][1:]
    expected_args = [ast.Name(id=name, ctx=ast.Load()) for name in positional]
    if arguments.vararg:
        expected_args.append(ast.Starred(value=ast.Name(id=arguments.vararg.arg, ctx=ast.Load()), ctx=ast.Load()))
    expected_keywords = [ast.keyword(arg=arg.arg, value=ast.Name(id=arg.arg, ctx=ast.Load())) for arg in arguments.kwonlyargs]
    if arguments.kwarg:
        expected_keywords.append(ast.keyword(arg=None, value=ast.Name(id=arguments.kwarg.arg, ctx=ast.Load())))
    return list(map(_symbol, call.args)) == list(map(_symbol, expected_args)) and (
        list(map(_symbol, call.keywords)) == list(map(_symbol, expected_keywords))
    )


def _method_signals(method, model, inherited):
    finder = _RiskCalls(model, method)
    for statement in method.body:
        finder.visit(statement)
    if inherited and method.name in LIFECYCLE and not _forward_only(method):
        finder.kinds.add("lifecycle_override")
    return finder.kinds


def _field_options(declaration):
    if (
        isinstance(declaration, ast.Call)
        and isinstance(declaration.func, ast.Attribute)
        and isinstance(declaration.func.value, ast.Name)
        and declaration.func.value.id == "fields"
    ):
        return {item.arg: item.value for item in declaration.keywords}
    return None


def _mirrored_field(field_name, options, compute):
    related = _literal(options.get("related"), str)
    if related and "." not in related and related != field_name:
        return related
    if compute is None:
        return None
    for node in ast.walk(compute):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        source = node.value
        if isinstance(source, ast.BoolOp) and isinstance(source.op, ast.Or):
            if all(isinstance(value, ast.Constant) for value in source.values[1:]):
                source = source.values[0]
        if _call_name(source) == "strip" and not source.args and not source.keywords:
            source = source.func.value
            if isinstance(source, ast.BoolOp) and isinstance(source.op, ast.Or):
                if all(isinstance(value, ast.Constant) for value in source.values[1:]):
                    source = source.values[0]
        if (
            isinstance(target, ast.Attribute) and target.attr == field_name
            and isinstance(source, ast.Attribute) and source.attr != field_name
            and isinstance(target.value, ast.Name) and _symbol(target.value) == _symbol(source.value)
        ):
            return source.attr
    return None


def _signals(source):
    signals = {}
    for cls in ast.parse(source).body:
        if not isinstance(cls, ast.ClassDef):
            continue
        attributes = _attributes(cls)
        model = _literal(attributes.get("_name"), str)
        inherited = attributes.get("_inherit")
        parents = []
        if isinstance(inherited, (ast.List, ast.Tuple)):
            parents = [name for item in inherited.elts if (name := _literal(item, str))]
        elif name := _literal(inherited, str):
            parents = [name]
        if not (model or parents):
            continue
        model = model or parents[0]
        methods = {item.name: item for item in cls.body if isinstance(item, ast.FunctionDef)}
        for name, method in methods.items():
            signals[(model, cls.name, name)] = (
                _method_signals(method, model, bool(parents)), _semantic_digest(method)
            )
        if parents:
            for field, declaration in attributes.items():
                options = _field_options(declaration)
                if options is None:
                    continue
                compute = methods.get(_literal(options.get("compute"), str))
                nodes = [declaration]
                if compute is not None:
                    nodes.append(compute)
                kinds = {"field_alias"} if _mirrored_field(field, options, compute) else set()
                signals[(model, cls.name, field)] = (kinds, _semantic_digest(*nodes))
    return signals


def candidates_for_path(path, before, after):
    previous = _signals(before)
    for (model, cls, member), current in sorted(_signals(after).items()):
        previous_kinds, previous_digest = previous.get((model, cls, member), (set(), None))
        kinds, digest = current
        if kinds == previous_kinds and digest == previous_digest:
            continue
        for kind in sorted(kinds | previous_kinds):
            yield {
                "path": path, "model": model, "class": cls, "member": member, "signal": kind,
                "change_digest": digest,
            }


def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


def _blob(root, revision, path):
    result = subprocess.run(
        ["git", "cat-file", "--batch"], input=f"{revision}:{path}\n", cwd=root,
        check=True, capture_output=True, text=True,
    ).stdout
    header, _, body = result.partition("\n")
    if header.endswith(" missing"):
        return ""
    if " blob " not in header:
        raise ValueError(f"Expected a blob for {path}")
    return body.removesuffix("\n")


def assess(root, base, head, head_ref, paths):
    paths = sorted(path for path in paths if _python_sources(path))
    if not paths:
        return {"candidates": [], "status": "not_required"}
    ancestor = _git(root, "merge-base", base, head).strip()
    candidates = [
        entry for path in paths for entry in
        candidates_for_path(path, _blob(root, ancestor, path), _blob(root, head, path))
    ]
    if not candidates:
        return {"candidates": [], "status": "not_required"}
    digest = hashlib.sha256(json.dumps(candidates, sort_keys=True).encode()).hexdigest()
    report = {"candidates": candidates, "candidate_digest": digest, "status": "missing_evidence"}
    index = json.loads(_blob(root, head, ".agent/active-runs.json") or "{}")
    record = index.get("branches", {}).get(head_ref, "")
    if not isinstance(record, str) or not re.fullmatch(r"\.agent/runs/[A-Za-z0-9_-]+/run\.json", record):
        return report
    run = json.loads(_blob(root, head, record) or "{}")
    evidence = run.get("native_reuse")
    report["record"] = record
    if not isinstance(evidence, dict) or evidence.get("candidate_digest") != digest:
        return report
    fields = ("decision", "upstream", "gap", "extension", "verification")
    if run.get("branch") == head_ref and all(
        isinstance(evidence.get(field), str) and evidence[field].strip() for field in fields
    ):
        report["status"] = "ready_for_review"
    return report
