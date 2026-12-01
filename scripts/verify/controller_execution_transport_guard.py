#!/usr/bin/env python3
"""Enforce one declared HTTP transport family for every controller route."""
from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[2]
MODULE_PATHS = (
    "addons/smart_core/controllers",
    "addons/smart_construction_core/controllers",
)
TRANSPORT_FIELD = "EXECUTION_TRANSPORT"

BUSINESS_INTENT = "business_intent"
AUTHENTICATION = "authentication"
PLATFORM_CONTROL = "platform_control"
BUSINESS_COMPATIBILITY = "business_compatibility"
PUBLIC_PRODUCT_CATALOG = "public_product_catalog"
RUNTIME_REFERENCE = "runtime_reference"
FILE_TRANSPORT = "file_transport"
EXECUTION_TRANSPORTS = frozenset({
    BUSINESS_INTENT,
    AUTHENTICATION,
    PLATFORM_CONTROL,
    BUSINESS_COMPATIBILITY,
    PUBLIC_PRODUCT_CATALOG,
    RUNTIME_REFERENCE,
    FILE_TRANSPORT,
})

# The current direct-business transport debt is frozen at these exact owners.
# New direct business routes are rejected; retiring one requires deleting the
# corresponding entry so the baseline can only shrink.
LEGACY_BUSINESS_ROUTE_BASELINE = frozenset({
    "CapabilityMatrixController.capability_matrix",
    "ExecuteController.execute_button",
    "FrontendAPI.api_menu_tree",
    "FrontendAPI.api_user_menus",
    "InsightController.get_insight",
    "MetaController.describe_model",
    "MetaController.describe_project_capabilities",
    "PortalDashboardController.portal_dashboard",
    "PortalExecuteButtonController.portal_execute_button_contract",
    "PortalExecuteButtonController.portal_execute_button",
    "PreferenceController.pref_get",
    "PreferenceController.pref_set",
    "SceneController.my_scenes",
    "SceneTemplateController.export_scenes",
    "SceneTemplateController.import_scenes",
    "UiContractController.ui_contract",
})


def _string_attr(nodes: list[ast.stmt]) -> str:
    for node in nodes:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == TRANSPORT_FIELD
                   for target in node.targets):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
            return node.value.value.strip()
    return ""


def _string_dict_attr(nodes: list[ast.stmt], name: str) -> dict[str, str]:
    for node in nodes:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == name
                   for target in node.targets):
            continue
        try:
            value = ast.literal_eval(node.value)
        except Exception:
            return {}
        if not isinstance(value, dict):
            return {}
        return {
            str(key).strip(): str(item).strip()
            for key, item in value.items()
            if str(key).strip() and str(item).strip()
        }
    return {}


def _route_methods(cls: ast.ClassDef):
    for node in cls.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if (
                isinstance(decorator, ast.Call)
                and isinstance(decorator.func, ast.Attribute)
                and decorator.func.attr == "route"
                and decorator.args
            ):
                try:
                    path = ast.literal_eval(decorator.args[0])
                except Exception:
                    path = ""
                yield node, str(path or "")
                break


def _validate_expected_family(path: str, auth: str, transport: str) -> str:
    if path == "/api/v1/intent":
        return "" if transport == BUSINESS_INTENT else "intent entry must be business_intent"
    if path.startswith("/api/v1/auth/") or path in {
        "/web/signup",
        "/web/reset_password",
        "/sc/auth/activate/<string:token>",
        "/api/login",
        "/api/logout",
        "/api/session/get",
    }:
        return "" if transport == AUTHENTICATION else "authentication route has wrong transport"
    if path.startswith(("/api/ops/", "/api/packs/")):
        return "" if transport == PLATFORM_CONTROL else "platform operation route has wrong transport"
    if path.startswith("/api/capabilities/"):
        return "" if transport == PUBLIC_PRODUCT_CATALOG else "public catalog route has wrong transport"
    if path == "/api/runtime-version":
        return "" if transport == RUNTIME_REFERENCE else "runtime reference route has wrong transport"
    if auth == "user" and transport not in {BUSINESS_INTENT, BUSINESS_COMPATIBILITY, FILE_TRANSPORT}:
        return "authenticated route must use business or file transport"
    return ""


def inspect(root: Path = ROOT) -> dict[str, Any]:
    errors: list[str] = []
    routes: list[dict[str, str]] = []
    for relative_dir in MODULE_PATHS:
        directory = root / relative_dir
        for path in sorted(directory.rglob("*.py")):
            if path.name == "__init__.py":
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            relative = path.relative_to(root).as_posix()
            for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
                class_transport = _string_attr(cls.body)
                method_transports = _string_dict_attr(
                    cls.body,
                    "EXECUTION_TRANSPORT_BY_METHOD",
                )
                for method, route_path in _route_methods(cls):
                    method_transport = (
                        _string_attr(method.body)
                        or method_transports.get(method.name, "")
                    )
                    transport = method_transport or class_transport
                    owner = f"{cls.name}.{method.name}"
                    if not transport:
                        errors.append(f"{owner}: missing {TRANSPORT_FIELD}")
                        continue
                    if transport not in EXECUTION_TRANSPORTS:
                        errors.append(f"{owner}: unsupported transport {transport}")
                        continue
                    auth = "user"
                    for decorator in method.decorator_list:
                        if not (
                            isinstance(decorator, ast.Call)
                            and isinstance(decorator.func, ast.Attribute)
                            and decorator.func.attr == "route"
                        ):
                            continue
                        for keyword in decorator.keywords:
                            if keyword.arg == "auth" and isinstance(keyword.value, ast.Constant):
                                auth = str(keyword.value.value or "user")
                    expectation = _validate_expected_family(route_path, auth, transport)
                    if expectation:
                        errors.append(f"{owner}: {expectation}")
                    routes.append({
                        "owner": owner,
                        "path": route_path,
                        "auth": auth,
                        "transport": transport,
                        "controller": relative,
                    })

    compatibility = frozenset(
        row["owner"] for row in routes if row["transport"] == BUSINESS_COMPATIBILITY
    )
    added = sorted(compatibility - LEGACY_BUSINESS_ROUTE_BASELINE)
    retired = sorted(LEGACY_BUSINESS_ROUTE_BASELINE - compatibility)
    if added:
        errors.append("new direct business transport routes: " + ", ".join(added))
    if retired and root.resolve() == ROOT.resolve():
        errors.append(
            "remove retired routes from LEGACY_BUSINESS_ROUTE_BASELINE: "
            + ", ".join(retired)
        )

    counts = Counter(row["transport"] for row in routes)
    return {
        "ok": not errors,
        "summary": {
            "route_count": len(routes),
            "transport_counts": dict(sorted(counts.items())),
            "business_compatibility_count": len(compatibility),
            "error_count": len(errors),
        },
        "routes": routes,
        "errors": errors,
    }


def main() -> int:
    payload = inspect()
    print(
        "[controller_execution_transport_guard] "
        f"routes={payload['summary']['route_count']} "
        f"compatibility={payload['summary']['business_compatibility_count']} "
        f"errors={payload['summary']['error_count']}"
    )
    for error in payload["errors"]:
        print(f"- {error}")
    return 0 if payload["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
