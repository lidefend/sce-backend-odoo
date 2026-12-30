#!/usr/bin/env python3
from __future__ import annotations

import importlib.util
import ast
import json
from xml.etree import ElementTree as ET
from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import line_budgets  # noqa: E402


ROOT = Path(__file__).resolve().parents[2]
CORE_EXTENSION = ROOT / "addons/smart_construction_core/core_extension.py"
POLICY_MAPS = ROOT / "addons/smart_construction_core/core_extension_policy_maps.py"
FORMAL_ROLE_CATALOG = (
    ROOT
    / "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json"
)
CI = ROOT / "make/ci.mk"



def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore") if path.is_file() else ""


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def my_work_fact_errors(root: Path, policy_maps) -> list[str]:
    """Verify a native workspace entry composes identity without maintaining a route."""
    errors: list[str] = []
    scene_key = "my_work.workspace"
    if scene_key in policy_maps.CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES:
        errors.append("my-work route must be derived, not supplied by a policy-map override")
    core = root / "addons/smart_construction_core"
    relative = "views/support/my_work_views.xml"
    try:
        manifest = ast.literal_eval(_read(core / "__manifest__.py"))
        if relative not in manifest.get("data", []):
            errors.append("native my-work action/menu must be loaded by the module manifest")
        xml = ET.parse(core / relative)
        action = xml.find(".//record[@id='action_sc_my_work']")
        menu = xml.find(".//menuitem[@id='menu_sc_my_work']")
        if action is None or action.get("model") != "ir.actions.act_window":
            raise ValueError("missing native my-work action declaration")
        if menu is None or menu.get("action") != "smart_construction_core.action_sc_my_work":
            raise ValueError("native my-work menu must bind its declared action")
        name = action.find("field[@name='name']")
        context = action.find("field[@name='context']")
        if name is None or context is None:
            raise ValueError("native my-work name/context declaration is missing")
        declared = ast.literal_eval(context.text or "")
        if not isinstance(declared, dict):
            raise ValueError("native my-work context must be a mapping")
        if "sc_web_route" in declared:
            raise ValueError("native my-work route declaration is forbidden")
        # The scene extension must not reintroduce the same second authority.
        scene_extension = ast.parse(_read(root / "addons/smart_construction_scene/core_extension.py"))
        maps = [node.value for node in scene_extension.body if isinstance(node, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == "CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES"
                        for target in node.targets)]
        if len(maps) != 1 or scene_key in ast.literal_eval(maps[0]):
            errors.append("scene extension must not override the native my-work route")
        source = _load(ROOT / "addons/smart_construction_core/services/product_menu_source.py",
                       "native_my_work_product_source_under_guard")
        menu_xmlid = "smart_construction_core." + menu.get("id")
        entries = source.load_raw_source(core / "data/product_policy_menu_sync.xml")["entries"]
        bindings = [row for row in entries if row.get("menu_xmlid") == menu_xmlid
                    or row.get("target_scene_key") == scene_key]
        if (len(bindings) != 1 or bindings[0].get("menu_xmlid") != menu_xmlid
                or bindings[0].get("entry_target_policy") != "scene_entry"
                or bindings[0].get("target_scene_key") != scene_key):
            errors.append("my-work must have one exact product menu scene binding")
        projection = _load(root / "addons/smart_construction_scene/profiles/scene_registry_content.py",
                           "native_my_work_scene_projection_under_guard")
        runtime = _load(root / "addons/smart_core/core/navigation_entry_target.py",
                        "native_my_work_runtime_projection_under_guard")
        if any(row.get("code") == scene_key for row in projection.COMPOSITION_SCENE_IDENTITIES):
            errors.append("my-work must not have a second composition declaration")
        targets = [row.get("target") for row in projection.list_scene_entries() if row.get("code") == scene_key]
        route = runtime.derive_entry_route(scene_key=scene_key)
        if route != f"/s/{scene_key}" or targets != [{"route": route}]:
            errors.append("my-work must project exactly one route derived from its scene identity")
        if runtime.derive_entry_route(action_id=962, menu_id=714) != "/a/962?menu_id=714":
            errors.append("runtime entry must derive action routes from action/menu identity")
        try:
            runtime.build_web_surface_entry_target("{'sc_web_route': '/my-work'}")
        except ValueError:
            pass
        else:
            errors.append("runtime entry must reject maintained sc_web_route facts")
    except (OSError, ValueError, TypeError, SyntaxError, ET.ParseError, AttributeError) as exc:
        errors.append(f"native my-work source/projection cannot be verified: {exc}")
    return errors


def finance_payment_entry_errors(role_surface_overrides: dict) -> list[str]:
    """Require the finance role and non-finance blocks to name the active menu."""
    errors: list[str] = []
    active_menu = "smart_construction_core.menu_sc_user_payment_apply"
    retired_menu = "smart_construction_core.menu_payment_request"
    finance = role_surface_overrides.get("finance") or {}
    finance_menus = set(finance.get("menu_xmlids") or [])
    if active_menu not in finance_menus:
        errors.append("finance role must consume the active user payment-apply menu")
    if retired_menu in finance_menus:
        errors.append("finance role must not consume the retired payment-request menu")
    for role in ("project_member", "cost"):
        blocklist = set(
            (role_surface_overrides.get(role) or {}).get("menu_blocklist_xmlids")
            or []
        )
        if active_menu not in blocklist:
            errors.append(f"{role} must block the active finance payment menu")
    return errors


def expected_role_precedence(
    catalog_path: Path = FORMAL_ROLE_CATALOG,
) -> tuple[str, ...]:
    """Project the locked role order from the formal catalog precedence."""
    payload = json.loads(catalog_path.read_text(encoding="utf-8"))
    catalog = payload.get("role_catalog") if isinstance(payload, dict) else None
    rows = catalog.get("default_roles") if isinstance(catalog, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("formal role catalog has no default roles")
    capability_values = (
        catalog.get("capability_role_codes") or []
        if isinstance(catalog, dict)
        else []
    )
    if not isinstance(capability_values, list) or any(
        not isinstance(value, str) or not value.strip()
        for value in capability_values
    ):
        raise ValueError("formal role catalog capability roles are invalid")
    capability_roles = {value.strip() for value in capability_values}
    declarations: list[tuple[int, str]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("formal role catalog row is invalid")
        role_code = row.get("role_code")
        precedence = row.get("precedence")
        if not isinstance(role_code, str) or not role_code.strip():
            raise ValueError("formal role catalog role code is invalid")
        if isinstance(precedence, bool) or not isinstance(precedence, int):
            raise ValueError("formal role catalog precedence is invalid")
        normalized = role_code.strip()
        if normalized in seen:
            raise ValueError(f"formal role catalog repeats role {normalized}")
        seen.add(normalized)
        declarations.append((precedence, normalized))
    precedence = tuple(
        role_code
        for _value, role_code in sorted(declarations)
        if role_code not in capability_roles
    )
    if not precedence:
        raise ValueError("formal role catalog has no business identities")
    return precedence


def role_precedence_errors(
    role_precedence: tuple[str, ...],
    fallback_role_groups: dict,
    catalog_path: Path = FORMAL_ROLE_CATALOG,
) -> list[str]:
    try:
        # This code map is only used for native bindings known during bootstrap.
        # Catalog-only roles have no fallback group and are resolved at runtime.
        expected = tuple(
            role for role in expected_role_precedence(catalog_path)
            if fallback_role_groups.get(role)
        )
    except (OSError, TypeError, ValueError):
        return ["formal role catalog must declare role precedence"]
    return (
        []
        if tuple(role_precedence) == expected
        else ["policy maps must preserve role precedence"]
    )


def main() -> int:
    errors: list[str] = []
    core_text = _read(CORE_EXTENSION)
    policy_text = _read(POLICY_MAPS)
    ci_text = _read(CI)

    if not core_text:
        errors.append(f"missing core extension file: {CORE_EXTENSION.relative_to(ROOT)}")
    if not policy_text:
        errors.append(f"missing policy maps module: {POLICY_MAPS.relative_to(ROOT)}")

    if core_text:
        line_count = len(core_text.splitlines())
        line_budgets.advise_size("addons/smart_construction_core/core_extension.py", line_count, label="core_extension.py")
        for token in [
            "core_extension_policy_maps as _policy_maps",
            "ROLE_SURFACE_OVERRIDES = _policy_maps.ROLE_SURFACE_OVERRIDES",
            "NAV_MENU_SCENE_MAP = _policy_maps.NAV_MENU_SCENE_MAP",
            "FILE_ATTACHMENT_ALLOWED_MODEL_EXACT = _policy_maps.FILE_ATTACHMENT_ALLOWED_MODEL_EXACT",
            "API_DATA_UNLINK_POLICIES = _policy_maps.API_DATA_UNLINK_POLICIES",
            "CRITICAL_SCENE_TARGET_OVERRIDES = _policy_maps.CRITICAL_SCENE_TARGET_OVERRIDES",
            "CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES = _policy_maps.CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES",
            "INDUSTRY_CREATE_FIELD_FALLBACKS = _policy_maps.INDUSTRY_CREATE_FIELD_FALLBACKS",
            "register_legacy_standard_list_profile({",
        ]:
            if token not in core_text:
                errors.append(f"core_extension.py missing policy-map split token: {token}")

    if policy_text:
        for token in [
            "ROLE_SURFACE_OVERRIDES = {",
            "ROLE_GROUPS_EXPLICIT = {",
            "NAV_MENU_SCENE_MAP = {",
            "LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL = {",
            "DRAFT_DELETE_ALLOWED_STATES =",
            "def _state_unlink_policy(",
            "API_DATA_DRAFT_UNLINK_POLICIES = {",
            "API_DATA_UNLINK_POLICIES.update(API_DATA_DRAFT_UNLINK_POLICIES)",
            "API_DATA_UNLINK_ALLOWED_MODELS = list(API_DATA_UNLINK_POLICIES)",
            "INDUSTRY_CREATE_FIELD_FALLBACKS = {",
        ]:
            if token not in policy_text:
                errors.append(f"policy maps module missing token: {token}")
        for forbidden in ("env[", ".search(", ".write(", "requests.", "register_", "AccessError", "fields."):
            if forbidden in policy_text:
                errors.append(f"policy maps module must remain pure constants; forbidden token: {forbidden}")

    if "python3 scripts/verify/construction_core_extension_policy_maps_split_guard.py" not in ci_text:
        errors.append("ci.local.quick must run construction_core_extension_policy_maps_split_guard.py")

    if not errors:
        policy_maps = _load(POLICY_MAPS, "construction_core_extension_policy_maps_under_guard")
        errors.extend(role_precedence_errors(
            policy_maps.ROLE_PRECEDENCE, policy_maps.ROLE_GROUPS_EXPLICIT,
        ))
        if not policy_maps.ROLE_SURFACE_OVERRIDES.get("business_config_admin", {}).get("discover_installed_capabilities"):
            errors.append("business config admin must compose ACL-visible formal product capabilities")
        if policy_maps.NAV_MENU_SCENE_MAP:
            errors.append("policy maps must not retain a second menu-to-scene mapping")
        if "project.project" not in policy_maps.FILE_UPLOAD_ALLOWED_MODELS:
            errors.append("policy maps must preserve project upload model")
        if "payment.request" not in policy_maps.API_DATA_UNLINK_POLICIES:
            errors.append("policy maps must preserve payment request unlink policy")
        if policy_maps.API_DATA_UNLINK_POLICIES.get("sc.quality.rectification", {}).get("state_field") != "issue_state":
            errors.append("policy maps must preserve quality rectification state field")
        errors.extend(finance_payment_entry_errors(policy_maps.ROLE_SURFACE_OVERRIDES))
        errors.extend(my_work_fact_errors(ROOT, policy_maps))

    if errors:
        print("[construction_core_extension_policy_maps_split_guard] FAIL")
        for error in errors:
            print(f"- {error}")
        return 1
    print("[construction_core_extension_policy_maps_split_guard] PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
