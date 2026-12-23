"""Review signals from changed Odoo model code, without an upstream inventory."""

from __future__ import annotations

import ast
from collections import Counter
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


def _record_model(node, aliases):
    if isinstance(node, ast.Name):
        return aliases.get(node.id)
    if _call_name(node) in RECORDSET_METHODS:
        return _record_model(node.func.value, aliases)
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute):
        if node.value.attr == "env":
            return _literal(node.slice, str)
    return None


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
    signals = []
    if inherited and method.name in LIFECYCLE and not _forward_only(method):
        signature = json.dumps({
            "arguments": _symbol(method.args),
            "decorators": list(map(_symbol, method.decorator_list)),
            "body": list(map(_symbol, _method_statements(method))),
        })
        signals.append(("lifecycle_override", signature))
    nodes = list(ast.walk(ast.Module(body=method.body, type_ignores=[])))
    aliases = {}
    for node in nodes:
        if isinstance(node, ast.Assign):
            model_name = _record_model(node.value, aliases)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    aliases[target.id] = model_name
    for node in nodes:
        name = _call_name(node)
        if name == "sudo" and (
            not node.args or _literal(node.args[0], bool) is not False
        ) and not any(kw.arg == "flag" and _literal(kw.value, bool) is False for kw in node.keywords):
            signals.append(("privileged_execution", _symbol(node)))
        if name == "with_user" and node.args and (
            _literal(node.args[0], int) == 1
            or isinstance(node.args[0], ast.Name) and node.args[0].id == "SUPERUSER_ID"
        ):
            signals.append(("privileged_execution", _symbol(node)))
        if name in MUTATIONS:
            target_model = _record_model(node.func.value, aliases)
            if target_model and target_model != model:
                signals.append(("cross_model_write", f"{target_model}:{_symbol(node)}"))
    return Counter(signals)


def _mirrored_field(field_name, declaration, methods):
    if not isinstance(declaration, ast.Call) or not isinstance(declaration.func, ast.Attribute):
        return None
    if not isinstance(declaration.func.value, ast.Name) or declaration.func.value.id != "fields":
        return None
    options = {item.arg: item.value for item in declaration.keywords}
    related = _literal(options.get("related"), str)
    if related and "." not in related and related != field_name:
        return related
    compute = _literal(options.get("compute"), str)
    if compute not in methods:
        return None
    for node in ast.walk(methods[compute]):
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
            found = _method_signals(method, model, bool(parents))
            if found:
                signals[(model, cls.name, name)] = found
        if parents:
            for field, declaration in attributes.items():
                if source_field := _mirrored_field(field, declaration, methods):
                    signals[(model, cls.name, field)] = Counter({("field_alias", source_field): 1})
    return signals


def candidates_for_path(path, before, after):
    previous = _signals(before)
    for (model, cls, member), current in _signals(after).items():
        added = current - previous.get((model, cls, member), Counter())
        for kind in sorted({kind for kind, _ in added}):
            details = sorted((detail, count) for (signal, detail), count in added.items() if signal == kind)
            yield {
                "path": path, "model": model, "class": cls, "member": member, "signal": kind,
                "change_digest": hashlib.sha256(json.dumps(details).encode()).hexdigest(),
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
