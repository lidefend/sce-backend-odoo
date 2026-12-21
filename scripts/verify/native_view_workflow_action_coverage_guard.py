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
import workflow_contract_profile_loader as profile_loader  # noqa: E402
from workflow_action_semantics_completeness_guard import (  # noqa: E402
    declares_published_pair, literal_assignments, load_action_semantics_authority,
)
from workflow_inventory_profile_method_guard import workflow_inventory_methods  # noqa: E402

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


def adopted_models() -> set[str]:
    return profile_loader.adopted_models(profile_loader.load_profiles())


def workflow_declarations(profiles, actions, semantics):
    """Resolve existing workflow facts before looking at buttons in XML."""
    methods, errors = {}, []
    for model, profile in profiles.items():
        bindings = profile.get("method_by_action") or {}
        keys = set(bindings) | set(profile.get("approval_actions") or ()) | set(profile.get("action_inputs") or {})
        for state_keys in (profile.get("state_actions") or {}).values():
            keys.update(state_keys)
        for key in sorted(keys):
            spec = actions.get(key) or {}
            method = bindings.get(key, spec.get("method"))
            if not isinstance(method, str) or not method:
                errors.append(f"{model}.{key}: workflow action has no method binding")
                continue
            if not declares_published_pair(semantics, spec.get("action_semantics")):
                errors.append(f"{model}.{key}: workflow action has no valid published semantics")
            identity = model, method
            if identity in methods:
                errors.append(f"{model}.{method}: workflow actions {methods[identity]} and {key} conflict")
            else:
                methods[identity] = key
    return methods, errors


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
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        retired = next((node for node in ast.walk(tree)
                        if isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store)
                        and (node.id if isinstance(node, ast.Name) else node.attr) == _RETIRED_DECLARATION), None)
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
    profiles = profile_loader.load_profiles()
    registry, registry_errors = literal_assignments(ROOT / "addons/smart_core/models/workflow_contract.py", {"ACTIONS"})
    semantics = load_action_semantics_authority(ROOT)
    if registry_errors or not registry.get("ACTIONS") or semantics is None:
        return [], registry_errors or ["no published workflow action registry or semantics found"]
    workflow, errors = workflow_declarations(profiles, registry["ACTIONS"], semantics)
    inventory = workflow_inventory_methods()
    authorities, declaration_errors = model_declarations()
    errors.extend(declaration_errors)
    explicit = {(model, method) for model, authority in authorities.items() for method in authority.access}
    business = {(model, method) for model, authority in authorities.items() for method in authority.business_actions}
    # Check both directions, including model operations without an XML occurrence.
    conflicts = explicit & workflow.keys()
    errors.extend(f"{model}.{method}: workflow and model declarations conflict"
                  for model, method in sorted(conflicts))
    models = profiles.keys() | {model for model, _ in business}
    buttons = native_object_buttons(models)
    if not any(model in profiles for model, _ in buttons):
        errors.append("no native object button was found on an adopted model")
    coverage = []
    for identity, locations in sorted(buttons.items()):
        model, method = identity
        if identity in business:
            errors.append(f"{model}.{method}: parameterized business operation is bound as an XML button")
            continue
        if model not in profiles or identity in conflicts:
            continue
        # The existing workflow inventory is an independent completeness signal.
        # It does not grant access or assign a purpose to an ordinary button.
        if method in inventory and identity not in workflow:
            errors.append(f"{model}.{method}: inventoried workflow method has no profile binding")
            continue
        row = {"model": model, "method": method, "occurrence_count": len(locations),
               "occurrences": [asdict(location) for location in locations]}
        if identity in workflow:
            row.update(authority="workflow", workflow_action=workflow[identity])
        else:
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
