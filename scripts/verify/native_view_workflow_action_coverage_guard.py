#!/usr/bin/env python3
"""Audit view bindings, explicit button access and published workflow semantics."""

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
# Load the pure declaration protocol without importing the Odoo addon package.
_protocol = runpy.run_path(str(ROOT / "addons/smart_core/core/native_action_permission.py"))
NativeButtonDeclarationError = _protocol["NativeButtonDeclarationError"]
declared_model = _protocol["declared_model"]
merge_action_declarations = _protocol["merge_action_declarations"]
_AUTHORITY_ATTRIBUTES = _protocol["AUTHORITY_ATTRIBUTES"]
_ATTRIBUTES = {"_name", "_inherit"} | _AUTHORITY_ATTRIBUTES
_RETIRED_DECLARATION = "_sc_native_button_actions"
_RETIRED_REGISTRY = Path("config/contract/native_view_undeclared_actions.v1.json")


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


def native_object_buttons(root: Path = ROOT):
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
            if not model or arch is None:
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
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        retired = next((node for node in ast.walk(tree)
                        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store)
                        and (node.id if isinstance(node, ast.Name) else node.attr) in {_RETIRED_DECLARATION, "PROFILE_BY_MODEL"}), None)
        if retired is not None:
            raise NativeButtonDeclarationError(f"{path}:{retired.lineno}: retired ordinary button purpose declaration")
        for node in tree.body:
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


def model_declarations(root: Path = ROOT):
    """Read explicit execution declarations through the same merge as the ORM."""
    retired = root / _RETIRED_REGISTRY
    if retired.exists() or retired.is_symlink():
        raise NativeButtonDeclarationError(f"{_RETIRED_REGISTRY}: retired ordinary button registry")
    by_model = defaultdict(list)
    for cls in _classes(root):
        if not (_AUTHORITY_ATTRIBUTES & cls.attributes.keys()):
            continue
        try:
            model = cls.identity()
        except ValueError as exc:
            raise NativeButtonDeclarationError(f"{cls.source}: dynamic model identity") from exc
        if not model:
            raise NativeButtonDeclarationError(f"{cls.source}: button declaration has no unambiguous model")
        by_model[model].append(cls)

    authorities, errors = {}, []
    for model, sources in by_model.items():
        try:
            authorities[model] = merge_action_declarations(model, (
                ({name: cls.value(name) for name in cls.attributes}, cls.source)
                for cls in sources
            ))
        except (ValueError, TypeError) as exc:
            errors.append(f"{model}: {exc}")
    return authorities, errors


def audit():
    authorities, errors = model_declarations()
    business = {(model, method) for model, authority in authorities.items() for method in authority.business_actions}
    buttons = native_object_buttons()
    if not buttons:
        errors.append("no native object buttons were found")
    coverage = []
    for identity, locations in sorted(buttons.items()):
        model, method = identity
        if identity in business:
            errors.append(f"{model}.{method}: parameterized business operation is bound as an XML button")
            continue
        row = {"model": model, "method": method, "occurrence_count": len(locations),
               "occurrences": [asdict(location) for location in locations]}
        authority = authorities.get(model)
        row.update(authority="odoo_view", access_mode=authority.access_mode(method) if authority else "write")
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
    except (NativeButtonDeclarationError, SyntaxError, ET.ParseError) as exc:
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
