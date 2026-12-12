#!/usr/bin/env python3
"""Guard the final SystemInit contract-integrity lifecycle decisions."""

from __future__ import annotations

import csv
import ast
import json
import sys
from pathlib import Path

try:
    from typescript_source_evidence import contains_source_evidence, strip_source_comments
except ModuleNotFoundError:  # pragma: no cover - package import path
    from .typescript_source_evidence import contains_source_evidence, strip_source_comments


ROOT = Path(__file__).resolve().parents[2]
MATRIX_PATH = "docs/architecture/route_authority_field_layering_v1.json"
USAGE_MATRIX_PATH = (
    "docs/audit/system-init-contract-integrity-01/"
    "route_authority_field_usage_matrix.csv"
)
BUCKETS = (
    "primary_actions",
    "role_home_actions",
    "contextual_actions",
    "admin_actions",
    "denied_actions",
    "menu_containers",
)
CRITICAL_FIELDS = {
    "contract_version",
    "schema_version",
    "route_authority.source",
    "entry.source",
    "principal_scope",
    "primary_actions",
    "role_home_actions",
    "contextual_actions",
    "admin_actions",
    "denied_actions",
    "menu_containers",
    "model",
    "view_modes",
    "view_id",
    "domain",
    "context",
    "entry_target",
    "allowed_operation",
    "required_capability",
    "action_model",
    "menu_key",
}
BOUNDARIES = {
    "startup_required",
    "session_identity",
    "authority_provenance",
    "authority_required",
    "authority_semantics",
    "page_level_transitional",
    "backend_or_diagnostic",
}
ALLOWED_USAGE_BOUNDARIES = BOUNDARIES | {
    "startup_contextual",
    "startup_display",
    "conditional",
    "diagnostic",
    "diagnostic_or_authority_evidence",
    "backend_or_release",
}
PRODUCT_CONTEXT_KEYS = {
    "product_key",
    "base_product_key",
    "edition_key",
    "delivery_product_key",
    "delivery_base_product_key",
    "delivery_edition_key",
}


def _read(root: Path, relative: str) -> str:
    path = root / relative
    if not path.is_file():
        raise FileNotFoundError(relative)
    return path.read_text(encoding="utf-8")


def consumer_evidence_errors(root: Path, matrix: dict) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    fields = matrix.get("fields")
    if not isinstance(fields, list):
        return ["route authority field matrix must contain a fields array"]
    for index, row in enumerate(fields):
        if not isinstance(row, dict):
            errors.append(f"fields[{index}] must be an object")
            continue
        field = str(row.get("field") or "").strip()
        boundary = str(row.get("boundary") or "").strip()
        if not field or field in seen:
            errors.append(f"fields[{index}] has a missing or duplicate field identity")
            continue
        seen.add(field)
        if boundary not in BOUNDARIES:
            errors.append(f"{field} has unsupported boundary {boundary!r}")
        consumers = row.get("consumers")
        if not isinstance(consumers, list):
            errors.append(f"{field} consumers must be an array")
            continue
        if boundary == "page_level_transitional" and not str(row.get("removal_gate") or "").strip():
            errors.append(f"{field} transitional field must declare a removal gate")
        if boundary == "backend_or_diagnostic":
            if consumers:
                errors.append(f"{field} is backend/diagnostic and cannot claim a Web consumer")
            if not str(row.get("retain_reason") or "").strip():
                errors.append(f"{field} must declare why it remains client-visible")
            continue
        if not consumers:
            errors.append(f"{field} boundary {boundary} requires consumer evidence")
        for consumer_index, consumer in enumerate(consumers):
            if not isinstance(consumer, dict):
                errors.append(f"{field} consumers[{consumer_index}] must be an object")
                continue
            relative = str(consumer.get("path") or "").strip()
            token = str(consumer.get("token") or "").strip()
            if not relative or not token:
                errors.append(f"{field} consumers[{consumer_index}] requires path and token")
                continue
            path = Path(relative)
            if path.is_absolute() or ".." in path.parts:
                errors.append(f"{field} consumer path is invalid: {relative}")
                continue
            try:
                source = _read(root, relative)
            except FileNotFoundError:
                errors.append(f"{field} consumer path is missing: {relative}")
                continue
            if not contains_source_evidence(source, token):
                errors.append(f"{field} consumer token is missing from {relative}: {token}")
    if seen != CRITICAL_FIELDS:
        errors.append(
            "critical route-authority fields differ from the closure matrix: "
            f"missing={sorted(CRITICAL_FIELDS - seen)} extra={sorted(seen - CRITICAL_FIELDS)}"
        )
    if tuple(matrix.get("buckets") or ()) != BUCKETS:
        errors.append(f"route authority buckets must be exactly {list(BUCKETS)}")
    return errors


def usage_matrix_errors(root: Path) -> list[str]:
    try:
        text = _read(root, USAGE_MATRIX_PATH)
    except FileNotFoundError:
        return [f"route authority usage matrix is missing: {USAGE_MATRIX_PATH}"]
    rows = list(csv.DictReader(text.splitlines()))
    if not rows:
        return ["route authority usage matrix is empty"]
    errors: list[str] = []
    fields = {str(row.get("field") or "").strip() for row in rows}
    missing = sorted({
        "model",
        "view_modes",
        "view_id",
        "domain",
        "context",
        "entry_target",
        "allowed_operation",
        "required_capability",
    } - fields)
    if "route_authority.source" not in fields:
        missing.append("route_authority.source")
    if "entry.source" not in fields:
        missing.append("entry.source")
    if missing:
        errors.append(f"route authority usage matrix omits current fields: {missing}")
    rows_by_field = {
        str(row.get("field") or "").strip(): row
        for row in rows
        if str(row.get("field") or "").strip()
    }
    route_source = rows_by_field.get("route_authority.source")
    if route_source is None:
        errors.append("route authority usage matrix omits route_authority.source")
    else:
        route_source_conclusion = str(
            route_source.get("current_conclusion") or ""
        ).lower()
        if "delivery_engine.route_authority" not in route_source_conclusion:
            errors.append("route_authority.source must document its fixed launch value")
        if "startup" not in route_source_conclusion:
            errors.append("route_authority.source must document that mismatch blocks startup")
    entry_source = rows_by_field.get("entry.source")
    if entry_source is None:
        errors.append("route authority usage matrix omits entry.source")
    else:
        entry_source_conclusion = str(
            entry_source.get("current_conclusion") or ""
        ).lower()
        if "entry-level" not in entry_source_conclusion or "compar" not in entry_source_conclusion:
            errors.append("entry.source must document navigation source consistency comparison")
    for row in rows:
        field = str(row.get("field") or "").strip()
        boundary = str(row.get("boundary_class") or "").strip()
        conclusion = str(row.get("current_conclusion") or "").strip()
        web_consumer = str(row.get("actual_web_consumer") or "").strip()
        if not field or not boundary or not conclusion:
            errors.append("route authority usage row must declare field, boundary and conclusion")
        if boundary not in ALLOWED_USAGE_BOUNDARIES:
            errors.append(f"{field} uses unsupported usage boundary {boundary!r}")
        if field in {"model", "view_modes", "view_id", "domain", "context"}:
            if not web_consumer or web_consumer.lower().startswith("no direct"):
                errors.append(f"{field} still has a page consumer and cannot be removed")
        if field in {"route_authority.source", "entry.source", "required_capability", "action_model", "menu_key"}:
            lowered = conclusion.lower()
            if not any(word in lowered for word in ("retain", "keep", "do not")):
                errors.append(f"{field} has no reviewed removal conclusion")
    return errors


def route_authority_consumer_errors(root: Path) -> list[str]:
    errors: list[str] = []
    route_source = _read(root, "frontend/apps/web/src/app/routeAuthority.ts")
    for bucket in BUCKETS:
        if not contains_source_evidence(route_source, f"{bucket}:"):
            errors.append(f"routeAuthority must normalize {bucket}")
    start = route_source.find("export function routeAuthorityEntries")
    end = route_source.find("function queryValue", start)
    body = route_source[start:end] if start >= 0 and end > start else ""
    if not body:
        errors.append("routeAuthorityEntries must remain identifiable")
    elif contains_source_evidence(body, "contract.denied_actions"):
        errors.append("denied_actions must remain a negative partition, not a positive route source")
    return errors


def _published_route_authority_cache_keys(source: str) -> list[str]:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != "ScProductPolicy":
            continue
        for method in node.body:
            if not isinstance(method, ast.FunctionDef) or method.name != "_published_route_snapshot":
                continue
            for decorator in method.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                target = decorator.func
                if not isinstance(target, ast.Attribute) or target.attr != "ormcache":
                    continue
                return [
                    str(arg.value)
                    for arg in decorator.args
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str)
                ]
    return []


def cache_identity_errors(root: Path) -> list[str]:
    source = _read(root, "addons/smart_core/models/release_management.py")
    cache_keys = _published_route_authority_cache_keys(source)
    if not cache_keys:
        return ["published_route_authority must declare a scoped tools.ormcache key"]
    required = (
        "self.env.cr.dbname",
        "self.env.user.id",
        "self.env.company.id",
        "tuple(self.env.context.get('allowed_company_ids') or ())",
        "self.env.su",
        "self._sc_route_authority_cache_key()",
    )
    errors = [
        f"published route-authority cache key is missing {token}"
        for token in required
        if token not in cache_keys
    ]
    product_context = next(
        (
            key
            for key in cache_keys
            if "self.env.context.get(key)" in key and "for key in" in key
        ),
        "",
    )
    if not product_context:
        errors.append("published route-authority cache key is missing the product-context tuple")
    else:
        missing_context_keys = sorted(
            field
            for field in PRODUCT_CONTEXT_KEYS
            if f"'{field}'" not in product_context and f'"{field}"' not in product_context
        )
        if missing_context_keys:
            errors.append(
                "published route-authority product context omits: "
                f"{missing_context_keys}"
            )
    if not any("_sc_route_authority_cache_key()" in key for key in cache_keys):
        errors.append("published route-authority cache key is missing the principal group signature")

    runtime_source = _read(
        root,
        "addons/smart_core/delivery/runtime_route_authority.py",
    )
    runtime_tree = ast.parse(runtime_source)
    signature_node = next(
        (
            node
            for node in ast.walk(runtime_tree)
            if isinstance(node, ast.FunctionDef)
            and node.name == "principal_group_signature"
        ),
        None,
    )
    if signature_node is None:
        errors.append("principal_group_signature must remain identifiable")
    else:
        if not any(isinstance(node, ast.Raise) for node in ast.walk(signature_node)):
            errors.append("unavailable principal group signature must raise, not return an empty key")
        if any(
            isinstance(node, ast.Return)
            and isinstance(node.value, ast.Constant)
            and node.value.value == ""
            for node in ast.walk(signature_node)
        ):
            errors.append("principal group signature must not fall back to an empty cache key")
    tests = _read(
        root,
        "addons/smart_core/tests/test_principal_group_signature_request_scope_orm.py",
    )
    for token in (
        "test_native_implied_group_without_xmlid_invalidates_cached_authority",
        "test_transient_resolution_failure_is_not_cached_as_denial",
        "test_unavailable_signature_bypasses_cached_authority",
    ):
        if not contains_source_evidence(tests, token):
            errors.append(f"route-authority cache identity test is missing: {token}")
    return errors


def scenario_boundary_errors(root: Path) -> list[str]:
    errors: list[str] = []
    compiler = _read(
        root,
        "addons/smart_core/delivery/navigation_contract_compiler.py",
    )
    builder = _read(
        root,
        "addons/smart_core/core/system_init_payload_builder.py",
    )
    parser = _read(root, "frontend/apps/web/src/app/scenarioSurface.ts")
    tests = _read(
        root,
        "addons/smart_core/tests/test_system_init_payload_builder_semantics.py",
    )
    compiler_tokens = (
        "navigation[\"scenario_surface\"] = scenario_surface",
        "provided_nav = scenario_surface.get(\"nav\")",
    )
    builder_tokens = (
        "contract_mode != \"user\"",
        "scenario_surface.pop(\"nav\", None)",
    )
    test_tokens = (
        "test_user_response_removes_scenario_nav_mirror_and_keeps_centers",
        "test_non_user_response_keeps_scenario_nav_mirror",
    )
    for path, source, tokens in (
        ("navigation contract compiler", compiler, compiler_tokens),
        ("SystemInit user projection", builder, builder_tokens),
        ("SystemInit scenario boundary tests", tests, test_tokens),
    ):
        for token in tokens:
            if not contains_source_evidence(source, token):
                errors.append(f"{path} is missing {token}")
    if not contains_source_evidence(parser, "Array.isArray(tree.centers)"):
        errors.append("scenarioSurface parser must consume the authoritative tree.centers")
    stripped_parser = strip_source_comments(parser)
    start = stripped_parser.find("export function parseScenarioSurface")
    end = stripped_parser.find("export function searchScenarioSurface", start)
    body = stripped_parser[start:end] if start >= 0 and end > start else ""
    if not body:
        errors.append("parseScenarioSurface must remain identifiable")
    elif "contract.nav" in body:
        errors.append("scenarioSurface parser must not fall back to the compile-time nav mirror")
    return errors


def closure_errors(root: Path = ROOT) -> list[str]:
    try:
        matrix = json.loads(_read(root, MATRIX_PATH))
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        return [f"route authority field matrix is unavailable: {exc}"]
    errors: list[str] = []
    if matrix.get("schema") != "route-authority-field-layering/v1":
        errors.append("route authority field matrix schema is invalid")
    if matrix.get("source_audit") != USAGE_MATRIX_PATH:
        errors.append("route authority field matrix points to the wrong usage audit")
    errors.extend(consumer_evidence_errors(root, matrix))
    errors.extend(usage_matrix_errors(root))
    errors.extend(route_authority_consumer_errors(root))
    errors.extend(cache_identity_errors(root))
    errors.extend(scenario_boundary_errors(root))
    return errors


def main() -> int:
    errors = closure_errors()
    if errors:
        print("[system_init_contract_closure_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print(
        "[system_init_contract_closure_guard] PASS "
        "SI-10=cache_identity SI-11=field_consumers SI-12=scenario_boundaries"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
