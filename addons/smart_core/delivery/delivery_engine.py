# -*- coding: utf-8 -*-
from __future__ import annotations

from copy import deepcopy

from odoo.addons.smart_core.core.source_authority import build_source_authority_contract
from odoo.addons.smart_core.core.navigation_entry_target import (
    build_web_surface_entry_target,
    derive_entry_route,
    target_route,
)
from odoo.addons.smart_core.security.platform_admin import (
    can_discover_platform_capabilities,
    user_is_platform_control_admin,
    user_is_tenant_config_admin,
)
from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first
from .capability_service import CapabilityService
from .menu_service import MenuService
from .product_policy_service import ProductPolicyService
from .scene_service import SceneService


def _text(value) -> str:
    return str(value or "").strip()


def _to_int(value) -> int:
    try:
        parsed = int(value)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


class DeliveryEngine:
    SOURCE_KIND = "delivery_engine_projection"
    SOURCE_AUTHORITIES = ("delivery_product_policy_projection", "delivery_menu_projection", "delivery_scene_projection")
    NO_BUSINESS_FACT_AUTHORITY = True

    def __init__(self, env):
        self.env = env
        self.menu_service = MenuService(env)
        self.scene_service = SceneService(env)
        self.capability_service = CapabilityService()
        self.product_policy_service = ProductPolicyService(env)

    def _has_group(self, xmlid: str) -> bool:
        try:
            return bool(self.env.user.has_group(xmlid))
        except Exception:
            return False

    def _runtime_role_surface(self, runtime: dict) -> dict:
        role_surface = runtime.get("role_surface") if isinstance(runtime.get("role_surface"), dict) else {}
        resolved = dict(role_surface)
        # ADR-007 D6: "is_platform_admin" is platform-control authority, never a
        # bare group label.  Tenant configuration administration is published
        # separately so the product surfaces keep their own flag.
        if "is_platform_admin" not in resolved:
            resolved["is_platform_admin"] = user_is_platform_control_admin(self.env.user)
        if "is_tenant_config_admin" not in resolved:
            resolved["is_tenant_config_admin"] = user_is_tenant_config_admin(self.env.user)
        if "discover_installed_capabilities" not in resolved:
            resolved["discover_installed_capabilities"] = can_discover_platform_capabilities(
                self.env.user
            )
        if "is_business_config_admin" not in resolved:
            resolved["is_business_config_admin"] = self._has_group("smart_core.group_smart_core_business_config_admin")
        return resolved

    @classmethod
    def source_authority_contract(cls) -> dict:
        return build_source_authority_contract(
            kind=cls.SOURCE_KIND,
            authorities=cls.SOURCE_AUTHORITIES,
            no_business_fact_authority=cls.NO_BUSINESS_FACT_AUTHORITY,
            runtime_carrier="delivery_engine",
        )

    def _resolve_xmlid_record(self, xmlid: str, expected_model: str = "", expected_prefix: str = ""):
        value = _text(xmlid)
        if not value or "." not in value:
            return None
        try:
            rec = self.env.ref(value, raise_if_not_found=False)
        except Exception:
            return None
        if not rec:
            return None
        model_name = _text(getattr(rec, "_name", ""))
        if expected_model and model_name != expected_model:
            return None
        if expected_prefix and not model_name.startswith(expected_prefix):
            return None
        return rec

    def _normalize_entry_target_refs(
        self,
        *,
        entry_target: dict,
        menu_id: int,
        action_id: int,
        model: str,
        view_modes: list[str],
        route: str,
    ) -> dict:
        if not isinstance(entry_target, dict):
            entry_target = {}
        if _text(entry_target.get("type")) in {"scene", "admin_surface"}:
            next_target = dict(entry_target)
            refs = dict(next_target.get("compatibility_refs") or {})
            if menu_id:
                refs["menu_id"] = menu_id
            if action_id:
                refs["action_id"] = action_id
            if model:
                refs["model"] = model
            if view_modes:
                refs["view_modes"] = view_modes
            if refs:
                next_target["compatibility_refs"] = refs
            return next_target

        refs = dict(entry_target.get("compatibility_refs") or {})
        if menu_id:
            refs["menu_id"] = menu_id
        if action_id:
            refs["action_id"] = action_id
        if model:
            refs["model"] = model
        if view_modes:
            refs["view_modes"] = view_modes
        next_target = dict(entry_target)
        next_target.update({
            "type": "compatibility",
            "route": route or _text(entry_target.get("route")),
            "compatibility_refs": refs,
        })
        for keep in ("record_entry", "delivery_scope", "root_menu_xmlid", "presentation"):
            if entry_target.get(keep) in (None, "", [], {}):
                next_target.pop(keep, None)
            else:
                next_target[keep] = deepcopy(entry_target[keep])
        return next_target

    def _normalize_delivery_nav_node_refs(self, node: dict) -> None:
        if not isinstance(node, dict):
            return
        children = node.get("children") if isinstance(node.get("children"), list) else []
        for child in children:
            self._normalize_delivery_nav_node_refs(child)
        if children:
            return

        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        if not meta:
            return

        menu_xmlid = _text(meta.get("menu_xmlid") or node.get("menu_xmlid"))
        action_xmlid = _text(meta.get("action_xmlid") or node.get("action_xmlid"))
        menu = self._resolve_xmlid_record(menu_xmlid, expected_model="ir.ui.menu") if menu_xmlid else None
        if menu and not bool(getattr(menu, "active", False)):
            menu = None
        action = self._resolve_xmlid_record(action_xmlid, expected_prefix="ir.actions.") if action_xmlid else None
        if menu and not action:
            try:
                action = menu.action
            except Exception:
                action = None

        menu_id = _to_int(getattr(menu, "id", 0)) or _to_int(meta.get("menu_id"))
        action_id = _to_int(getattr(action, "id", 0)) or _to_int(meta.get("action_id"))
        model = _text(getattr(action, "res_model", "")) if action and _text(getattr(action, "_name", "")) == "ir.actions.act_window" else _text(meta.get("model"))
        view_mode_raw = _text(getattr(action, "view_mode", "")) if action and _text(getattr(action, "_name", "")) == "ir.actions.act_window" else ""
        view_modes = [_text(item) for item in view_mode_raw.split(",") if _text(item)]
        if not view_modes and isinstance(meta.get("view_modes"), list):
            view_modes = [_text(item) for item in meta.get("view_modes") if _text(item)]

        if not (menu or action):
            return

        if menu_id:
            node["menu_id"] = menu_id
            meta["menu_id"] = menu_id
        if action_id:
            meta["action_id"] = action_id
        if model:
            meta["model"] = model
        if view_modes:
            meta["view_modes"] = view_modes

        existing_target = node.get("entry_target") if isinstance(node.get("entry_target"), dict) else {}
        declared_surface = call_extension_hook_first(
            self.env,
            "smart_core_native_config_action_entry_target",
            self.env,
            action,
            menu_id,
        ) if action and menu_id else None
        if not isinstance(declared_surface, dict):
            declared_surface = build_web_surface_entry_target(
                getattr(action, "context", None) if action else meta.get("context"),
                menu_id=menu_id,
                action_id=action_id,
                model=model,
                view_modes=view_modes,
            )
            if isinstance(existing_target.get("record_entry"), dict) or (
                _text(existing_target.get("type")) == "scene"
                and declared_surface.get("type") != "admin_surface"
            ):
                declared_surface = {}
        route = (
            target_route(declared_surface)
            or target_route(existing_target)
            or derive_entry_route(
                scene_key=existing_target.get("scene_key"),
                action_id=action_id,
                menu_id=menu_id,
                surface=declared_surface.get("surface") or existing_target.get("surface"),
            )
        )
        if route:
            node["route"] = route
            meta["route"] = route
        if declared_surface:
            node["entry_target"] = self._normalize_entry_target_refs(
                entry_target=declared_surface,
                menu_id=menu_id,
                action_id=action_id,
                model=model,
                view_modes=view_modes,
                route=declared_surface.get("route") or route,
            )
            meta.pop("entry_target", None)
        else:
            node["entry_target"] = self._normalize_entry_target_refs(
                entry_target=existing_target,
                menu_id=menu_id,
                action_id=action_id,
                model=model,
                view_modes=view_modes,
                route=route,
            )
        node["meta"] = meta

    def _normalize_delivery_nav_refs(self, nav: list[dict]) -> list[dict]:
        for node in nav or []:
            self._normalize_delivery_nav_node_refs(node)
        return nav

    @staticmethod
    def _merge_execution_targets(
        native_authority: dict,
        product_authority: dict,
    ) -> dict:
        """Keep every native grant while borrowing released target metadata."""
        result = deepcopy(
            native_authority if isinstance(native_authority, dict) else {}
        )
        targets = {}
        for bucket in (
            "primary_actions",
            "role_home_actions",
            "contextual_actions",
            "admin_actions",
        ):
            for row in (product_authority or {}).get(bucket) or []:
                if not isinstance(row, dict):
                    continue
                pair = (
                    int(row.get("menu_id") or 0),
                    int(row.get("action_id") or 0),
                )
                if pair[0] > 0 and pair[1] > 0:
                    targets[pair] = row
        for bucket in (
            "primary_actions",
            "role_home_actions",
            "contextual_actions",
            "admin_actions",
        ):
            for row in result.get(bucket) or []:
                if not isinstance(row, dict):
                    continue
                pair = (
                    int(row.get("menu_id") or 0),
                    int(row.get("action_id") or 0),
                )
                target = targets.get(pair) or {}
                for field in (
                    "route",
                    "scene_key",
                    "entry_target",
                    "menu_key",
                    "context_requirements",
                ):
                    value = target.get(field)
                    if value not in (None, "", [], {}):
                        row[field] = deepcopy(value)
        return result

    def build(
        self,
        *,
        data: dict,
        product_key: str | None = None,
        edition_key: str | None = None,
        base_product_key: str | None = None,
        native_nav: list[dict] | None = None,
        use_published_policy: bool = True,
        policy_override: dict | None = None,
        request_context: dict | None = None,
    ) -> dict:
        runtime = data if isinstance(data, dict) else {}
        role_surface = self._runtime_role_surface(runtime)
        policy = (
            deepcopy(policy_override)
            if isinstance(policy_override, dict)
            else self.product_policy_service.get_policy(
                product_key=product_key,
                edition_key=edition_key,
                base_product_key=base_product_key,
                role_code=str(role_surface.get("role_code") or "").strip(),
                enforce_release=True,
                enforce_access=True,
                use_published_policy=use_published_policy,
            )
        )
        nav = self.menu_service.build_nav(
            policy=policy,
            role_surface=role_surface,
            native_nav=native_nav if isinstance(native_nav, list) else [],
        )
        nav = self._normalize_delivery_nav_refs(nav)
        contextual_routes = self.menu_service.build_contextual_routes(role_surface)
        product_authority = self.menu_service.build_route_authority(
            role_surface,
            nav=nav,
        )
        # Discovery must consume the native ACL/action-group and role-filtered
        # tree. Omitting nav silently drops discovered primary actions, while
        # passing the product tree would make publication a native allowlist.
        execution_nav = self.menu_service._filter_primary_native_nodes(
            self.menu_service._authorization_native_nav(role_surface, native_nav or []),
            role_surface,
        )
        # Native menu facts have no scene target. Restore only the published
        # target on the same authorized, role-filtered actionless leaf before
        # the normal route compiler runs. Never promote a filtered folder
        # or a suppressed action to an entry.
        from ..core.navigation_identity import WORKSPACE_SCENE_KEY
        declared = {
            (row["menu_id"], row["menu_xmlid"]): row
            for row in product_authority.get("role_home_actions", ())
            if row.get("source") == "nav.declared_entry" and row.get("menu_xmlid")
            # The platform already supplies its authenticated landing entry.
            and row.get("scene_key") != WORKSPACE_SCENE_KEY
            and row["menu_xmlid"] not in (role_surface.get("denied_menu_xmlids") or ())
            and row.get("menu_id") and row.get("action_id") == 0
            and row.get("scene_key") and (row.get("entry_target") or {}).get("type") == "scene"
            and row["entry_target"].get("scene_key") == row["scene_key"]
        }
        if declared and self.env is not None:
            facts = self.menu_service._menu_fact_snapshot("navigation")
            leaves = {
                (row["menu_id"], row["menu_xmlid"]) for row in facts.flat
                if row.get("has_action") is False and row.get("child_ids") == []
            }
            for _, node in self.menu_service._iter_leaf_nodes(execution_nav):
                identity = (node.get("menu_id"), node.get("menu_xmlid"))
                target = declared.get(identity)
                if target and identity in leaves and not node.get("action_id"):
                    node.update(scene_key=target["scene_key"], route=target["route"],
                                entry_target=deepcopy(target["entry_target"]))
        native_authority = self.menu_service.build_route_authority(
            role_surface, nav=execution_nav,
        )
        route_authority = self._merge_execution_targets(
            native_authority,
            product_authority,
        )
        business_scene_composition = (
            policy.get("business_scene_composition")
            if isinstance(policy.get("business_scene_composition"), dict)
            else {}
        )
        route_authority["business_scene_composition"] = deepcopy(
            business_scene_composition
        )
        scenes = self.scene_service.build_entries(policy=policy, scenes=runtime.get("scenes") or [])
        capabilities = self.capability_service.build_entries(policy=policy, capabilities=runtime.get("capabilities") or [])
        nav_meta = self.menu_service.describe_nav(nav)
        policy_source_authority = policy.get("policy_source_authority") if isinstance(policy.get("policy_source_authority"), dict) else {}
        policy_source_kind = str(policy_source_authority.get("kind") or "").strip()
        policy_empty = not (policy.get("menu_groups") or policy.get("scenes") or policy.get("capabilities"))
        policy_empty_reason = "MINIMAL_DEFAULT_PRODUCT_POLICY" if policy_source_kind == "minimal_default_product_policy_provider" else ""
        return {
            "contract_version": "2.0.0",
            "schema_version": "2.0.0",
            "source": "delivery_engine",
            "source_authority": self.source_authority_contract(),
            "product_key": str(policy.get("product_key") or "").strip(),
            "base_product_key": str(policy.get("base_product_key") or "").strip(),
            "edition_key": str(policy.get("edition_key") or "").strip(),
            "role_code": str(role_surface.get("role_code") or "").strip(),
            "role_codes": [
                str(item or "").strip()
                for item in (role_surface.get("role_codes") or [])
                if str(item or "").strip()
            ],
            "nav": nav,
            "contextual_routes": contextual_routes,
            "route_authority": route_authority,
            "scenes": scenes,
            "capabilities": capabilities,
            "product_policy": {
                "product_key": str(policy.get("product_key") or "").strip(),
                "base_product_key": str(policy.get("base_product_key") or "").strip(),
                "edition_key": str(policy.get("edition_key") or "").strip(),
                "label": str(policy.get("label") or "").strip(),
                "version": str(policy.get("version") or "").strip(),
                "policy_source_authority": policy_source_authority,
                "policy_source_kind": policy_source_kind,
                "policy_empty": bool(policy_empty),
                "policy_empty_reason": policy_empty_reason,
                "menu_keys": [
                    str(menu.get("menu_key") or "").strip()
                    for group in policy.get("menu_groups") or []
                    if isinstance(group, dict)
                    for menu in group.get("menus") or []
                    if isinstance(menu, dict) and str(menu.get("menu_key") or "").strip()
                ],
                "scene_keys": [
                    str(row.get("scene_key") or "").strip()
                    for row in policy.get("scenes") or []
                    if isinstance(row, dict) and str(row.get("scene_key") or "").strip()
                ],
                "scene_version_bindings": policy.get("scene_version_bindings") if isinstance(policy.get("scene_version_bindings"), dict) else {},
                "scene_binding_diagnostics": policy.get("scene_binding_diagnostics") if isinstance(policy.get("scene_binding_diagnostics"), dict) else {},
                "edition_diagnostics": policy.get("edition_diagnostics") if isinstance(policy.get("edition_diagnostics"), dict) else {},
                "business_scene_composition": deepcopy(business_scene_composition),
                "capability_keys": [
                    str(row.get("capability_key") or row.get("key") or "").strip()
                    for row in policy.get("capabilities") or []
                    if isinstance(row, dict) and str(row.get("capability_key") or row.get("key") or "").strip()
                ],
            },
            "meta": {
                "nav_root_count": len(nav),
                "scene_count": len(scenes),
                "capability_count": len(capabilities),
                "nav_source_authority": nav_meta.get("source_authority") if isinstance(nav_meta.get("source_authority"), dict) else {},
                "capability_source_authority": self.capability_service.source_authority_contract(),
                "group_count": int(nav_meta.get("group_count") or 0),
                "stable_group_count": int(nav_meta.get("stable_group_count") or 0),
                "native_preview_group_count": int(nav_meta.get("native_preview_group_count") or 0),
                "stable_leaf_count": int(nav_meta.get("stable_leaf_count") or 0),
                "native_preview_leaf_count": int(nav_meta.get("native_preview_leaf_count") or 0),
                "native_preview_group_key": str(nav_meta.get("native_preview_group_key") or ""),
                "nav_group_keys": nav_meta.get("group_keys") if isinstance(nav_meta.get("group_keys"), list) else [],
                "edition_diagnostics": policy.get("edition_diagnostics") if isinstance(policy.get("edition_diagnostics"), dict) else {},
                "policy_source_kind": policy_source_kind,
                "policy_empty": bool(policy_empty),
                "policy_empty_reason": policy_empty_reason,
            },
        }
