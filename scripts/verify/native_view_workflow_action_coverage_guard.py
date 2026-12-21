#!/usr/bin/env python3
"""Audit native object buttons against workflow and model-owned declarations."""

from __future__ import annotations

import argparse
import ast
import json
import runpy
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import workflow_contract_profile_loader as profile_loader  # noqa: E402

# Load the pure declaration protocol without importing the Odoo addon package.
_protocol = runpy.run_path(str(ROOT / "addons/smart_core/core/native_action_permission.py"))
NativeButtonFact = _protocol["NativeButtonFact"]
NativeButtonDeclarationError = _protocol["NativeButtonDeclarationError"]
declared_model = _protocol["declared_model"]
merge_action_declarations = _protocol["merge_action_declarations"]
_AUTHORITY_ATTRIBUTES = _protocol["AUTHORITY_ATTRIBUTES"]
_ATTRIBUTES = {"_name", "_inherit"} | _AUTHORITY_ATTRIBUTES


@dataclass(frozen=True)
class ViewOccurrence:
    file: str
    view: str
    button: int


@dataclass(frozen=True)
class ModelClass:
    file: Path
    node: ast.ClassDef
    attributes: dict[str, ast.AST]

    @property
    def source(self):
        return f"{self.file}:{self.node.lineno} ({self.node.name})"

    def value(self, name, default=None):
        if name not in self.attributes:
            return default
        return ast.literal_eval(self.attributes[name])

    def identity(self):
        return declared_model(self.value("_name"), self.value("_inherit"))


def adopted_models() -> set[str]:
    return profile_loader.adopted_models(profile_loader.load_profiles())


def declared_methods() -> set[tuple[str, str]]:
    return {
        (model, method)
        for model, profile in profile_loader.load_profiles().items()
        for method in profile_loader.declared_methods({model: profile})
    }


def native_object_buttons(models: set[str], root: Path = ROOT):
    found = defaultdict(list)
    for path in sorted(root.glob("addons/**/views/**/*.xml")):
        if path.stat().st_size == 0:
            continue
        try:
            xml = ET.parse(path)
        except ET.ParseError as exc:
            raise NativeButtonDeclarationError(f"{path.relative_to(root)}: {exc}") from exc
        for record in xml.iter("record"):
            if record.get("model") != "ir.ui.view":
                continue
            model = record.findtext("field[@name='model']", "").strip()
            arch = record.find("field[@name='arch']")
            if model not in models or arch is None:
                continue
            for ordinal, button in enumerate(arch.iter("button"), start=1):
                if button.get("type") != "object":
                    continue
                name = button.get("name")
                if not name:
                    raise NativeButtonDeclarationError(f"{path}:{record.get('id')}: object button has no name")
                found[model, name].append(ViewOccurrence(
                    path.relative_to(root).as_posix(), record.get("id", ""), ordinal,
                ))
    return dict(found)


def _classes(root):
    for path in sorted(root.glob("addons/**/models/**/*.py")):
        for node in ast.parse(path.read_text(encoding="utf-8"), filename=str(path)).body:
            if not isinstance(node, ast.ClassDef):
                continue
            attributes = {}
            for stmt in node.body:
                if isinstance(stmt, ast.Assign):
                    targets = stmt.targets
                elif isinstance(stmt, ast.AnnAssign):
                    targets = (stmt.target,)
                else:
                    if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and any(
                        isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)
                        and part.id in _AUTHORITY_ATTRIBUTES for part in ast.walk(stmt)
                    ):
                        raise NativeButtonDeclarationError(f"{path}:{stmt.lineno}: dynamic button declaration")
                    continue
                for target in targets:
                    if isinstance(target, ast.Name) and target.id in _ATTRIBUTES:
                        if target.id in attributes:
                            raise NativeButtonDeclarationError(f"{path}:{stmt.lineno}: duplicate attribute {target.id}")
                        attributes[target.id] = stmt.value
            yield ModelClass(path.relative_to(root), node, attributes)


def _method_implementations(model, by_model, by_file, visited):
    if model in visited:
        return set()
    visited.add(model)
    methods = set()
    for cls in by_model.get(model, []):
        methods.update(_python_methods(cls, by_file, set()))
        inherited = cls.value("_inherit", ())
        inherited = (inherited,) if isinstance(inherited, str) else inherited or ()
        for parent in inherited:
            methods.update(_method_implementations(parent, by_model, by_file, visited))
    return methods


def _python_methods(cls, by_file, visited):
    if cls.node.name in visited:
        return set()
    visited.add(cls.node.name)
    methods = {node.name for node in cls.node.body if isinstance(node, ast.FunctionDef)}
    for base in cls.node.bases:
        if isinstance(base, ast.Name):
            parent = by_file.get((cls.file, base.id))
            if parent is not None:
                methods.update(_python_methods(parent, by_file, visited))
    return methods


def model_declarations(root: Path = ROOT):
    """Index facts without importing model code or inferring purpose from names."""
    by_model, by_file = defaultdict(list), {}
    for cls in _classes(root):
        by_file[cls.file, cls.node.name] = cls
        has_authority = bool(_AUTHORITY_ATTRIBUTES & cls.attributes.keys())
        try:
            model = cls.identity()
        except ValueError as exc:
            if has_authority:
                raise NativeButtonDeclarationError(f"{cls.source}: dynamic model identity") from exc
            continue
        if model:
            by_model[model].append(cls)
        elif has_authority:
            raise NativeButtonDeclarationError(f"{cls.source}: button declaration has no unambiguous model")

    facts, errors = {}, []
    for model, classes in by_model.items():
        sources = [cls for cls in classes if _AUTHORITY_ATTRIBUTES & cls.attributes.keys()]
        if not sources:
            continue
        try:
            authority = merge_action_declarations(model, (
                ({name: cls.value(name) for name in cls.attributes}, cls.source)
                for cls in sources
            ))
        except (ValueError, TypeError) as exc:
            errors.append(f"{model}: {exc}")
            continue
        known = _method_implementations(model, by_model, by_file, set())
        for method, (fact, source) in authority.facts.items():
            if fact.implementation == "model" and method not in known:
                errors.append(f"{model}.{method}: method is unavailable through its model or mixins ({source})")
                continue
            facts[model, method] = fact, source
    return facts, errors


def audit():
    models = adopted_models()
    if not models:
        return [], ["no workflow projection profile was found"]
    workflow = declared_methods()
    buttons = native_object_buttons(models)
    facts, errors = model_declarations()
    if not buttons:
        errors.append("no native object button was found on an adopted model")
    conflicts = facts.keys() & workflow
    errors.extend(f"{model}.{method}: workflow and model declarations conflict"
                  for model, method in sorted(conflicts))
    coverage = []
    for (model, method), locations in sorted(buttons.items()):
        identity = model, method
        fact = facts.get(identity)
        if identity in conflicts:
            continue
        if fact and fact[0].surface == "business_operation":
            errors.append(f"{model}.{method}: parameterized business operation is declared as an XML button")
            continue
        if not fact and identity not in workflow:
            errors.append(f"{model}: native button {method!r} has no workflow or model declaration")
            continue
        row = {"model": model, "method": method, "occurrence_count": len(locations),
               "occurrences": [asdict(location) for location in locations]}
        if fact:
            row.update(purpose=fact[0].purpose, access_mode=fact[0].access_mode,
                       authority=fact[1], implementation=fact[0].implementation)
        else:
            row["authority"] = "workflow"
        coverage.append(row)
    return coverage, errors


def validate() -> list[str]:
    return audit()[1]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="Write generated button coverage and XML locations")
    args = parser.parse_args()
    try:
        coverage, errors = audit()
    except (profile_loader.ProfileSourceError, NativeButtonDeclarationError, SyntaxError, ET.ParseError) as exc:
        coverage, errors = [], [str(exc)]
    if errors:
        print("Native view workflow action coverage guard failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    occurrences = sum(len(row["occurrences"]) for row in coverage)
    if args.report:
        args.report.write_text(json.dumps({
            "identities": len(coverage),
            "occurrences": occurrences,
            "actions": coverage,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Native view workflow action coverage guard passed: identities={len(coverage)} occurrences={occurrences}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
