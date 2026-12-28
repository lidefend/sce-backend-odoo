# -*- coding: utf-8 -*-
from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from copy import deepcopy
from typing import Any

from xml.etree import ElementTree

from odoo import SUPERUSER_ID, api, fields
from odoo.exceptions import AccessError
from odoo.modules.registry import Registry
from odoo.addons.smart_core.core.source_authority import build_source_authority_contract
from odoo.addons.smart_core.core.contract_runtime.semantic_resolver import (
    resolve_native_view_widget,
    resolve_native_widget,
)
try:
    from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first
except Exception:  # pragma: no cover - standalone boundary tests install minimal modules.
    call_extension_hook_first = None

from .delivery_engine import DeliveryEngine
from .edition_release_snapshot_promotion_service import EditionReleaseSnapshotPromotionService
from .product_policy_service import ProductPolicyService
from .product_scene_composition import compose_product_policy
from .published_scene_surface_service import PublishedSceneSurfaceService

_logger = logging.getLogger(__name__)
from .scene_identity import native_delegate_scene_key


FREEZE_SURFACE_CONTRACT_VERSION = "edition_freeze_surface_v1"
SOURCE_KIND = "edition_release_snapshot_projection"
SOURCE_AUTHORITIES = (
    "sc.edition.release.snapshot",
    "delivery_engine_projection",
    "delivery_product_policy_projection",
)
NO_BUSINESS_FACT_AUTHORITY = True
LEGACY_DEFAULT_ROLE_SOURCE_KIND = "legacy_release_snapshot_default_role_projection"
PLATFORM_DEFAULT_RELEASE_ROLE_CODE = "owner"


def _text(value: Any) -> str:
    return str(value or "").strip()


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _to_int(value: Any) -> int:
    try:
        parsed = int(value or 0)
    except Exception:
        return 0
    return parsed if parsed > 0 else 0


def _stable_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))


class EditionReleaseSnapshotService:
    def __init__(self, env):
        self.env = env
        self.policy_service = ProductPolicyService(env)
        self.delivery_engine = DeliveryEngine(env)
        self.promotion_service = EditionReleaseSnapshotPromotionService(env)

    def _model(self):
        registry = getattr(self.env, "registry", None)
        models = getattr(registry, "models", {}) if registry is not None else {}
        if "sc.edition.release.snapshot" not in models:
            return None
        return self.env["sc.edition.release.snapshot"].sudo()

    def _model_registered(self, model_name: str) -> bool:
        token = _text(model_name)
        if not token:
            return False
        registry = getattr(self.env, "registry", None)
        models = getattr(registry, "models", {}) if registry is not None else {}
        return token in models

    def now(self):
        return fields.Datetime.now()

    @classmethod
    def source_authority_contract(cls) -> dict[str, Any]:
        return build_source_authority_contract(
            kind=SOURCE_KIND,
            authorities=SOURCE_AUTHORITIES,
            rebuildable=None,
            no_business_fact_authority=NO_BUSINESS_FACT_AUTHORITY,
            runtime_carrier="edition_release_snapshot",
            legacy_default_role_source=LEGACY_DEFAULT_ROLE_SOURCE_KIND,
        )

    @classmethod
    def legacy_default_role_source_authority_contract(cls) -> dict[str, Any]:
        return build_source_authority_contract(
            kind=LEGACY_DEFAULT_ROLE_SOURCE_KIND,
            authorities=("platform_default_role_code", "extension_hook:smart_core_default_release_snapshot_role_code"),
            rebuildable=None,
            no_business_fact_authority=True,
            legacy_compatibility=True,
        )

    def _default_release_role_code(self) -> str:
        if callable(call_extension_hook_first):
            payload = call_extension_hook_first(self.env, "smart_core_default_release_snapshot_role_code", self.env)
            value = _text(payload)
            if value:
                return value
        return PLATFORM_DEFAULT_RELEASE_ROLE_CODE

    def _compose_policy_draft(self, policy: dict[str, Any]) -> dict[str, Any]:
        return compose_product_policy(self.env, policy)

    def _freeze_role_code(self, policy: dict[str, Any], explicit_role_code: str = "") -> str:
        if _text(explicit_role_code):
            return _text(explicit_role_code)
        allowed = policy.get("allowed_role_codes") if isinstance(policy.get("allowed_role_codes"), list) else []
        for item in allowed:
            value = _text(item)
            if value:
                return value
        return self._default_release_role_code()

    def _default_requested_role_code(
        self,
        *,
        requested_product_key: str,
        explicit_role_code: str = "",
    ) -> str:
        if _text(explicit_role_code):
            return _text(explicit_role_code)
        rec = None
        if self._model_registered("sc.product.policy"):
            rec = self.env["sc.product.policy"].sudo().search([("product_key", "=", _text(requested_product_key)), ("active", "=", True)], limit=1)
        if rec and isinstance(rec.allowed_role_codes, list):
            for item in rec.allowed_role_codes:
                value = _text(item)
                if value:
                    return value
        return self._default_release_role_code()

    def _default_requested_role_context(
        self,
        *,
        requested_product_key: str,
        explicit_role_code: str = "",
    ) -> dict[str, Any]:
        role_code = self._default_requested_role_code(
            requested_product_key=requested_product_key,
            explicit_role_code=explicit_role_code,
        )
        return {
            "role_code": role_code,
            "source": "explicit" if _text(explicit_role_code) else "product_policy_or_legacy_default",
            "legacy_default_role_source_authority": (
                self.legacy_default_role_source_authority_contract() if not _text(explicit_role_code) else {}
            ),
        }

    def build_freeze_surface(
        self,
        *,
        product_key: str | None = None,
        edition_key: str | None = None,
        base_product_key: str | None = None,
        role_code: str = "",
        policy_override: dict | None = None,
    ) -> dict[str, Any]:
        requested_product_key, requested_base_product_key, requested_edition_key = self.policy_service.resolve_policy_identity(
            product_key=product_key,
            edition_key=edition_key,
            base_product_key=base_product_key,
        )
        requested_role_context = self._default_requested_role_context(
            requested_product_key=requested_product_key,
            explicit_role_code=role_code,
        )
        requested_role_code = _text(requested_role_context.get("role_code"))
        policy = (
            deepcopy(policy_override)
            if isinstance(policy_override, dict)
            else self.policy_service.get_policy(
                product_key=requested_product_key,
                edition_key=requested_edition_key,
                base_product_key=requested_base_product_key,
                role_code=requested_role_code,
                enforce_release=True,
                enforce_access=True,
                use_published_policy=False,
            )
        )
        policy = self._compose_policy_draft(_dict(policy))
        freeze_role_code = self._freeze_role_code(policy, explicit_role_code=requested_role_code)
        delivery = self.delivery_engine.build(
            data={"role_surface": {"role_code": freeze_role_code}, "scenes": [], "capabilities": []},
            product_key=requested_product_key,
            edition_key=requested_edition_key,
            base_product_key=requested_base_product_key,
            use_published_policy=False,
            policy_override=policy,
        )
        published_scene_surface = PublishedSceneSurfaceService(self.env).build(delivery)
        delivery.update(published_scene_surface)
        resolved_policy = _dict(policy)
        resolved_delivery = _dict(delivery)
        effective_product_key = _text(resolved_delivery.get("product_key")) or _text(resolved_policy.get("product_key"))
        effective_base_product_key = _text(resolved_delivery.get("base_product_key")) or _text(resolved_policy.get("base_product_key"))
        effective_edition_key = _text(resolved_delivery.get("edition_key")) or _text(resolved_policy.get("edition_key"))
        policy_rec = None
        if self._model_registered("sc.product.policy"):
            policy_rec = self.env["sc.product.policy"].sudo().search([("product_key", "=", effective_product_key), ("active", "=", True)], limit=1)
        declared_scene_bindings = (
            deepcopy(_dict(resolved_policy.get("scene_version_bindings")))
            if isinstance(policy_override, dict)
            else deepcopy(policy_rec.scene_version_bindings)
            if policy_rec and isinstance(policy_rec.scene_version_bindings, dict)
            else deepcopy(_dict(resolved_policy.get("scene_version_bindings")))
        )
        identity = {
            "product_key": effective_product_key,
            "base_product_key": effective_base_product_key,
            "edition_key": effective_edition_key,
            "label": _text(resolved_policy.get("label")),
            "version": _text(resolved_policy.get("version")) or "v1",
            "channel": "preview" if effective_edition_key == "preview" else "stable",
        }
        runtime_meta = {
            "source_authority": self.source_authority_contract(),
            "requested": {
                "product_key": requested_product_key,
                "base_product_key": requested_base_product_key,
                "edition_key": requested_edition_key,
                "role_code": freeze_role_code,
            },
            "effective": {
                "product_key": effective_product_key,
                "base_product_key": effective_base_product_key,
                "edition_key": effective_edition_key,
                "role_code": freeze_role_code,
            },
            "edition_diagnostics": _dict(resolved_policy.get("edition_diagnostics")),
            "delivery_engine_meta": _dict(resolved_delivery.get("meta")),
            "requested_role_context": requested_role_context,
        }
        snapshot = {
            "contract_version": FREEZE_SURFACE_CONTRACT_VERSION,
            "source_authority": self.source_authority_contract(),
            "identity": identity,
            "policy_snapshot_schema": "maintained_product_policy.v1",
            "policy": deepcopy(resolved_policy),
            "business_scene_composition": deepcopy(
                _dict(resolved_policy.get("business_scene_composition"))
            ),
            "nav": deepcopy(_list(resolved_delivery.get("nav"))),
            "navigation": deepcopy(_dict(resolved_delivery.get("navigation"))),
            "scene_shells": deepcopy(_list(resolved_delivery.get("scene_shells"))),
            "capabilities": deepcopy(_list(resolved_delivery.get("capabilities"))),
            "scenes": deepcopy(_list(resolved_delivery.get("scenes"))),
            "scene_version_bindings": declared_scene_bindings,
            "resolved_scene_version_bindings": deepcopy(_dict(resolved_policy.get("scene_version_bindings"))),
            "scene_binding_diagnostics": deepcopy(_dict(resolved_policy.get("scene_binding_diagnostics"))),
            "runtime_meta": runtime_meta,
        }
        return snapshot

    def _draft_pages_from_policy(self, policy: dict[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for group in _list(policy.get("menu_groups")):
            if not isinstance(group, dict):
                continue
            for menu in _list(group.get("menus")):
                if not isinstance(menu, dict):
                    continue
                page_key = _text(menu.get("page_key") or menu.get("scene_key") or menu.get("menu_key"))
                if not page_key:
                    continue
                enabled = bool(menu.get("enabled", True))
                release_state = _text(menu.get("release_state")) or ("released" if enabled else "hidden")
                route = _text(menu.get("route"))
                scene_key = _text(menu.get("scene_key"))
                # ``target_scene_key`` is an entry identity only for a declared
                # scene entry. An action menu may retain a scene association,
                # but its published target remains the native action route.
                if not scene_key and route.startswith("/s/"):
                    scene_key = _text(menu.get("target_scene_key"))
                rows.append(
                    {
                        "page_key": page_key,
                        "menu_key": _text(menu.get("menu_key")),
                        "label": _text(menu.get("page_label") or menu.get("label") or page_key),
                        "visible_menu_path": _text(menu.get("visible_menu_path")),
                        "route": route,
                        "release_state": release_state,
                        "enabled": enabled,
                        "access_level": _text(menu.get("access_level")) or _text(policy.get("access_level")) or "public",
                        "menu_id": int(menu.get("menu_id") or 0),
                        "action_id": int(menu.get("action_id") or 0),
                        "menu_xmlid": _text(menu.get("menu_xmlid")),
                        "action_xmlid": _text(menu.get("action_xmlid")),
                        "res_model": _text(menu.get("res_model")),
                        "scene_key": scene_key,
                        "entry_target_policy": _text(
                            menu.get("entry_target_policy")
                        ),
                        "target_scene_key": _text(
                            menu.get("target_scene_key")
                        ),
                        "provider_authority": _text(
                            menu.get("provider_authority")
                        ),
                        "center_key": _text(
                            menu.get("center_key")
                            or group.get("center_key")
                            or group.get("group_key")
                        ),
                        "center_label": _text(
                            menu.get("group_label")
                            or group.get("group_label")
                            or group.get("label")
                        ),
                        "center_sequence": _to_int(
                            menu.get("group_sequence")
                            or group.get("sequence")
                        ),
                    }
                )
        return rows

    @staticmethod
    def _draft_fingerprint(*, policy: dict[str, Any], pages: list[dict[str, Any]]) -> str:
        """Return the frozen identity while preserving pre-composition snapshots.

        Releases created before ``business_scene_composition`` was introduced
        are immutable and do not contain that policy key. Excluding the key only
        for those legacy policies keeps their original digest verifiable without
        weakening validation for current policies, where the normalized policy
        always carries the field.
        """
        normalized_pages = [
            {
                "page_key": _text(row.get("page_key")),
                "release_state": _text(row.get("release_state")),
                "enabled": bool(row.get("enabled")),
                "access_level": _text(row.get("access_level")),
                "route": _text(row.get("route")),
                "menu_id": int(row.get("menu_id") or 0),
                "action_id": int(row.get("action_id") or 0),
                "menu_xmlid": _text(row.get("menu_xmlid")),
                **({"action_xmlid": _text(row["action_xmlid"])} if row.get("action_xmlid") else {}),
                "res_model": _text(row.get("res_model")),
                "scene_key": _text(row.get("scene_key")),
            }
            for row in sorted(pages, key=lambda item: _text(item.get("page_key")))
        ]
        payload = {
            "product_key": _text(policy.get("product_key")),
            "state": _text(policy.get("state")),
            "access_level": _text(policy.get("access_level")),
            "allowed_role_codes": sorted(_text(item) for item in _list(policy.get("allowed_role_codes")) if _text(item)),
            "pages": normalized_pages,
        }
        if "business_scene_composition" in policy:
            payload["business_scene_composition"] = _dict(
                policy.get("business_scene_composition")
            )
        return hashlib.sha256(_stable_json(payload).encode("utf-8")).hexdigest()

    def _business_scene_composition_check(
        self,
        policy: dict[str, Any],
        published_pages: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        composition = _dict(policy.get("business_scene_composition"))
        scenarios = _list(composition.get("scenarios"))
        centers = _list(composition.get("centers"))
        published_menu_keys = {
            _text(row.get("menu_xmlid") or row.get("page_key"))
            for row in published_pages or []
            if isinstance(row, dict)
            and _text(row.get("menu_xmlid") or row.get("page_key"))
        }
        published_by_menu = {
            _text(row.get("menu_xmlid") or row.get("page_key")): row
            for row in published_pages or []
            if isinstance(row, dict)
            and _text(row.get("menu_xmlid") or row.get("page_key"))
        }
        direct_pages = _list(composition.get("direct_platform_pages"))
        direct_by_menu: dict[str, dict[str, Any]] = {}
        direct_page_keys: set[str] = set()
        issues: list[dict[str, Any]] = []
        for index, direct in enumerate(direct_pages):
            if not isinstance(direct, dict):
                issues.append({
                    "code": "DIRECT_PLATFORM_PAGE_INVALID",
                    "message": f"direct page index {index} is not an object",
                })
                continue
            menu_xmlid = _text(direct.get("menu_xmlid"))
            if not menu_xmlid:
                issues.append({
                    "code": "DIRECT_PLATFORM_MENU_MISSING",
                    "message": f"direct page index {index}",
                })
                continue
            if menu_xmlid in direct_page_keys:
                issues.append({
                    "code": "DIRECT_PLATFORM_PAGE_DUPLICATE",
                    "message": menu_xmlid,
                })
                continue
            if not _text(direct.get("center_key")):
                issues.append({
                    "code": "DIRECT_PLATFORM_CENTER_UNASSIGNED",
                    "message": menu_xmlid,
                })
                continue
            if _text(direct.get("kind")) not in {
                "workbench_direct",
                "configuration",
                "platform_initialization",
            }:
                issues.append({
                    "code": "DIRECT_PLATFORM_KIND_INVALID",
                    "message": menu_xmlid,
                })
                continue
            direct_page_keys.add(menu_xmlid)
            direct_by_menu[menu_xmlid] = direct
        if not scenarios:
            unassigned = sorted(published_menu_keys - direct_page_keys)
            issues.extend(
                {
                    "code": "BUSINESS_SCENE_PAGE_UNASSIGNED",
                    "message": menu_xmlid,
                }
                for menu_xmlid in unassigned
            )
            ready_direct = len(published_menu_keys & direct_page_keys)
            return {
                "key": "business_scene_composition",
                "label": "业务场景组合",
                "status": (
                    "fail"
                    if issues
                    else "pass"
                    if published_menu_keys
                    else "not_configured"
                ),
                "message": (
                    f"业务组合问题 {len(issues)} 个"
                    if issues
                    else f"平台直接入口 {ready_direct} 个"
                    if published_menu_keys
                    else "未声明业务场景组合"
                ),
                "blocking": bool(issues),
                "ready_binding_count": 0,
                "direct_platform_page_count": ready_direct,
                "published_page_count": len(published_menu_keys),
                "scenario_bound_page_count": 0,
                "unassigned_page_count": len(unassigned),
                "issues": issues[:20],
            }
        seen_scenarios: set[str] = set()
        ready_bindings = 0
        scenario_bound_menu_keys: set[str] = set()
        current_db = _text(getattr(getattr(self.env, "cr", None), "dbname", ""))
        composition_source_db = _text(composition.get("source_db"))
        validate_native = self._model_registered("ir.ui.menu") and (
            not composition_source_db or composition_source_db == current_db
        )
        for index, scenario in enumerate(scenarios):
            if not isinstance(scenario, dict):
                issues.append({
                    "code": "BUSINESS_SCENE_INVALID",
                    "message": f"scenario index {index} is not an object",
                })
                continue
            scenario_key = _text(scenario.get("key"))
            if not scenario_key:
                issues.append({
                    "code": "BUSINESS_SCENE_KEY_MISSING",
                    "message": f"scenario index {index} has no stable key",
                })
                continue
            if scenario_key in seen_scenarios:
                issues.append({
                    "code": "BUSINESS_SCENE_DUPLICATE",
                    "message": scenario_key,
                })
            seen_scenarios.add(scenario_key)
            bindings = scenario.get("bindings")
            if not isinstance(bindings, list):
                issues.append({
                    "code": "BUSINESS_SCENE_BINDINGS_INVALID",
                    "message": scenario_key,
                })
                continue
            active = bool(scenario.get("active", True))
            for binding_index, binding in enumerate(bindings):
                if not isinstance(binding, dict):
                    issues.append({
                        "code": "BUSINESS_SCENE_BINDING_INVALID",
                        "message": f"{scenario_key}[{binding_index}]",
                    })
                    continue
                menu_xmlid = _text(binding.get("menu_key"))
                if not menu_xmlid:
                    issues.append({
                        "code": "BUSINESS_SCENE_MENU_MISSING",
                        "message": f"{scenario_key}[{binding_index}]",
                    })
                    continue
                if not _text(binding.get("center_key")):
                    issues.append({
                        "code": "BUSINESS_SCENE_CENTER_UNASSIGNED",
                        "message": f"{scenario_key}:{menu_xmlid}",
                    })
                    continue
                if (
                    composition_source_db
                    and composition_source_db != current_db
                    and menu_xmlid.startswith("menu:")
                ):
                    issues.append({
                        "code": "BUSINESS_SCENE_MENU_UNRESOLVED",
                        "message": menu_xmlid,
                    })
                    continue
                if validate_native:
                    try:
                        menu = self._resolve_business_scene_menu(
                            menu_key=menu_xmlid,
                            binding=binding,
                            composition_source_db=_text(
                                composition.get("source_db")
                            ),
                        )
                    except Exception:
                        menu = None
                    if not menu or getattr(menu, "_name", "") != "ir.ui.menu":
                        issues.append({
                            "code": "BUSINESS_SCENE_MENU_UNRESOLVED",
                            "message": menu_xmlid,
                        })
                        continue
                    action = getattr(menu, "action", None)
                    published = published_by_menu.get(menu_xmlid) or {}
                    if not action:
                        if published and not (
                            _text(published.get("scene_key"))
                            and (
                                _text(published.get("route")).startswith("/s/")
                                or not _to_int(published.get("action_id"))
                            )
                            and _text(
                                published.get("entry_target_policy")
                            ) in {"", "scene_entry"}
                        ):
                            issues.append({
                                "code": "BUSINESS_SCENE_ACTION_MISSING",
                                "message": menu_xmlid,
                            })
                            continue
                        action = None
                    res_model = _text(getattr(action, "res_model", ""))
                    if res_model and not self._model_registered(res_model):
                        issues.append({
                            "code": "BUSINESS_SCENE_MODEL_MISSING",
                            "message": res_model,
                        })
                        continue
                if active:
                    ready_bindings += 1
                    scenario_bound_menu_keys.add(menu_xmlid)
        composed_scenarios: set[str] = set()
        for center_index, center in enumerate(centers):
            if not isinstance(center, dict):
                issues.append({
                    "code": "BUSINESS_SCENE_CENTER_INVALID",
                    "message": f"center index {center_index} is not an object",
                })
                continue
            center_key = _text(center.get("key"))
            if not center_key:
                issues.append({
                    "code": "BUSINESS_SCENE_CENTER_KEY_MISSING",
                    "message": f"center index {center_index}",
                })
                continue
            for scenario_key in _list(center.get("scenarios")):
                scenario_key = _text(scenario_key)
                if scenario_key not in seen_scenarios:
                    issues.append({
                        "code": "BUSINESS_SCENE_CENTER_REFERENCE_INVALID",
                        "message": f"{center_key}:{scenario_key}",
                    })
                    continue
                composed_scenarios.add(scenario_key)
        for scenario_key in sorted(seen_scenarios - composed_scenarios):
            issues.append({
                "code": "BUSINESS_SCENE_CENTER_REFERENCE_MISSING",
                "message": scenario_key,
            })
        if validate_native:
            for menu_xmlid, direct in direct_by_menu.items():
                published = published_by_menu.get(menu_xmlid)
                if not published:
                    continue
                try:
                    menu = self._resolve_business_scene_menu(
                        menu_key=menu_xmlid,
                        binding=direct,
                        composition_source_db=_text(composition.get("source_db")),
                    )
                except Exception:
                    menu = None
                if not menu or getattr(menu, "_name", "") != "ir.ui.menu":
                    issues.append({
                        "code": "DIRECT_PLATFORM_MENU_UNRESOLVED",
                        "message": menu_xmlid,
                    })
                    continue
                action = getattr(menu, "action", None)
                if not action and not (
                    _text(published.get("scene_key"))
                    and (
                        _text(published.get("route")).startswith("/s/")
                        or not _to_int(published.get("action_id"))
                    )
                    and _text(
                        published.get("entry_target_policy")
                    ) in {"", "scene_entry"}
                ):
                    issues.append({
                        "code": "DIRECT_PLATFORM_ACTION_MISSING",
                        "message": menu_xmlid,
                    })
                    continue
                res_model = _text(getattr(action, "res_model", ""))
                if res_model and not self._model_registered(res_model):
                    issues.append({
                        "code": "DIRECT_PLATFORM_MODEL_MISSING",
                        "message": res_model,
                    })
        unassigned_menu_keys = sorted(
            published_menu_keys - scenario_bound_menu_keys - direct_page_keys
        )
        for menu_xmlid in unassigned_menu_keys:
            issues.append({
                "code": "BUSINESS_SCENE_PAGE_UNASSIGNED",
                "message": menu_xmlid,
            })
        return {
            "key": "business_scene_composition",
            "label": "业务场景组合",
            "status": "fail" if issues else ("pass" if ready_bindings else "not_configured"),
            "message": (
                f"业务组合问题 {len(issues)} 个"
                if issues
                else f"有效业务组合入口 {ready_bindings} 个"
            ),
            "blocking": bool(issues),
            "ready_binding_count": ready_bindings,
            "direct_platform_page_count": len(
                published_menu_keys & direct_page_keys
            ),
            "published_page_count": len(published_menu_keys),
            "center_count": len(centers),
            "scenario_bound_page_count": len(
                published_menu_keys & scenario_bound_menu_keys
            ),
            "unassigned_page_count": len(unassigned_menu_keys),
            "issues": issues[:20],
        }

    def _resolve_business_scene_menu(
        self,
        *,
        menu_key: str,
        binding: dict[str, Any],
        composition_source_db: str = "",
    ):
        """Resolve a stable XMLID or same-database ``menu:<id>`` reference."""
        reference = _text(menu_key)
        execution_db = _text(
            getattr(getattr(self.env, "cr", None), "dbname", "")
        )
        source_db = _text(
            binding.get("source_db") or composition_source_db
        )
        if reference.startswith("menu:"):
            if not execution_db or not source_db or source_db != execution_db:
                return None
            try:
                menu_id = int(reference.split(":", 1)[1])
            except (TypeError, ValueError):
                return None
            declared_id = _to_int(binding.get("menu_id"))
            if declared_id and declared_id != menu_id:
                return None
            menu = self.env["ir.ui.menu"].sudo().browse(menu_id).exists()
            if not menu:
                return None
            actual_xmlid = _text(menu.get_external_id().get(menu.id))
            if actual_xmlid:
                return None
            return menu
        menu = self.env.ref(reference, raise_if_not_found=False)
        declared_id = _to_int(binding.get("menu_id"))
        if (
            declared_id
            and execution_db
            and (not source_db or source_db == execution_db)
            and int(getattr(menu, "id", 0) or 0) != declared_id
        ):
            return None
        return menu

    def _preflight_checks_from_pages(
        self,
        *,
        pages: list[dict[str, Any]],
        active_snapshot_id: int,
        policy: dict[str, Any] | None = None,
        deferred_widget_targets: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        effective_pages = [row for row in pages if bool(row.get("enabled")) and _text(row.get("release_state")) in {"released", "preview"}]
        preview_pages = [row for row in effective_pages if _text(row.get("release_state")) == "preview"]
        hidden_pages = [row for row in pages if not bool(row.get("enabled")) or _text(row.get("release_state")) in {"hidden", "retired"}]
        composition_check = self._business_scene_composition_check(
            _dict(policy),
            published_pages=effective_pages,
        )
        has_release_surface = bool(effective_pages) or (
            composition_check.get("status") == "pass"
        )
        checks = [
            {
                "key": "has_product_pages",
                "label": "产品发布范围",
                "status": "pass" if has_release_surface else "fail",
                "message": (
                    f"有效发布页面 {len(effective_pages)}/{len(pages)}；"
                    f"业务组合入口 {int(composition_check.get('ready_binding_count') or 0)}"
                ),
                "blocking": not has_release_surface,
            },
            {
                "key": "preview_pages",
                "label": "预览页面",
                "status": "warn" if preview_pages else "pass",
                "message": f"预览页面 {len(preview_pages)} 个",
                "blocking": False,
            },
            {
                "key": "hidden_pages",
                "label": "下线页面",
                "status": "warn" if hidden_pages else "pass",
                "message": f"未发布/已下线页面 {len(hidden_pages)} 个",
                "blocking": False,
            },
            {
                "key": "active_release",
                "label": "当前发布版",
                "status": "pass" if active_snapshot_id > 0 else "warn",
                "message": f"active snapshot: {active_snapshot_id or 'none'}",
                "blocking": False,
            },
        ]
        checks.append(composition_check)
        checks.append(self._target_integrity_check(effective_pages))
        widget_targets = self._widget_release_targets(pages, _dict(policy))
        if deferred_widget_targets is None:
            checks.append(self._source_target_check(widget_targets, validate_widgets=True))
        else:
            deferred_widget_targets.extend(widget_targets)
        return checks

    @staticmethod
    def _widget_release_targets(pages, policy):
        effective = [
            row for row in pages if isinstance(row, dict) and row.get("enabled")
            and _text(row.get("release_state")) in {"released", "preview"}
        ]
        known = {
            _text(row.get("menu_xmlid") or row.get("menu_key") or row.get("page_key"))
            for row in pages if isinstance(row, dict)
        }
        references = []
        composition = _dict(policy.get("business_scene_composition"))
        for scenario in _list(composition.get("scenarios")):
            if isinstance(scenario, dict) and scenario.get("active", True):
                references.extend(_list(scenario.get("bindings")))
        references.extend(_list(composition.get("direct_platform_pages")))
        for binding in references:
            if not isinstance(binding, dict):
                continue
            key = _text(binding.get("menu_xmlid") or binding.get("menu_key"))
            if not key or key in known:
                continue
            known.add(key)
            numeric_menu = _to_int(key.removeprefix("menu:")) if key.startswith("menu:") else 0
            effective.append({
                "page_key": key, "menu_xmlid": "" if numeric_menu else key,
                "menu_id": numeric_menu or _to_int(binding.get("menu_id")),
            })
        return effective

    def _page_ref(self, page: dict[str, Any]) -> dict[str, Any]:
        return {
            "page_key": _text(page.get("page_key")),
            "label": _text(page.get("label")) or _text(page.get("page_key")),
            "visible_menu_path": _text(page.get("visible_menu_path")),
            "route": _text(page.get("route")),
            "menu_id": _to_int(page.get("menu_id")),
            "action_id": _to_int(page.get("action_id")),
            "menu_xmlid": _text(page.get("menu_xmlid")),
            "action_xmlid": _text(page.get("action_xmlid")),
            "res_model": _text(page.get("res_model")),
            "scene_key": _text(page.get("scene_key")),
        }

    def _issue(self, code: str, page: dict[str, Any], message: str) -> dict[str, Any]:
        return {
            "code": code,
            "blocking": True,
            "message": message,
            **self._page_ref(page),
        }

    def _target_integrity_check(self, pages: list[dict[str, Any]]) -> dict[str, Any]:
        issues: list[dict[str, Any]] = []
        seen_keys, seen_menus = set(), set()
        for page in pages:
            if not isinstance(page, dict):
                continue
            page_key = _text(page.get("page_key"))
            route = _text(page.get("route"))
            scene_key = _text(page.get("scene_key"))
            menu_xmlid = _text(page.get("menu_xmlid"))
            menu_id = _to_int(page.get("menu_id"))
            action_id = _to_int(page.get("action_id"))
            res_model = _text(page.get("res_model"))
            if page_key in seen_keys or (menu_xmlid and menu_xmlid in seen_menus):
                issues.append(self._issue("DUPLICATE_PAGE_IDENTITY", page, "发布目录存在重复入口身份"))
            seen_keys.add(page_key)
            if menu_xmlid:
                seen_menus.add(menu_xmlid)
            if not page_key:
                issues.append(self._issue("PAGE_KEY_MISSING", page, "发布页缺少 page_key"))
            if not (route or scene_key or menu_id or action_id or menu_xmlid or _text(page.get("action_xmlid"))):
                issues.append(self._issue("TARGET_MISSING", page, "发布页缺少可打开目标"))
                continue
            if route.startswith("/a/"):
                from urllib.parse import urlsplit, parse_qs
                parsed = urlsplit(route)
                expected_path = "/a/%s" % action_id
                route_menu = parse_qs(parsed.query).get("menu_id", [])
                if parsed.path != expected_path or (route_menu and route_menu != [str(menu_id)]):
                    issues.append(self._issue("ACTION_ROUTE_IDENTITY_MISMATCH", page, "路由与菜单/动作身份不一致"))
                if scene_key:
                    issues.append(self._issue("ACTION_MENU_HAS_SCENE_KEY", page, "Odoo action 菜单不能带 scene_key"))
                if not action_id:
                    issues.append(self._issue("ACTION_ID_MISSING", page, "Odoo action 菜单缺少 action_id"))
                if not res_model:
                    issues.append(self._issue("RES_MODEL_MISSING", page, "Odoo action 菜单缺少 res_model"))
                if not menu_xmlid:
                    issues.append(self._issue("MENU_XMLID_MISSING", page, "Odoo action 菜单缺少 menu_xmlid"))
            elif route.startswith("/s/"):
                if not scene_key:
                    issues.append(self._issue("SCENE_KEY_MISSING", page, "scene 路由缺少 scene_key"))
                elif route.strip("/") != f"s/{scene_key}".strip("/"):
                    issues.append(self._issue("SCENE_ROUTE_MISMATCH", page, "scene_key 与 /s 路由不一致"))
            elif route and not (menu_id or action_id or scene_key):
                issues.append(self._issue("UNKNOWN_ROUTE_TARGET", page, "发布页路由缺少可校验目标引用"))
        status = "fail" if issues else "pass"
        return {
            "key": "page_target_integrity",
            "label": "页面目标完整性",
            "status": status,
            "message": f"目标结构问题 {len(issues)} 个",
            "blocking": bool(issues),
            "issue_count": len(issues),
            "issues": issues[:20],
        }

    def _source_db_name(self) -> str:
        context_source = _text(
            self.env.context.get("sc_release_catalog_source_db")
        )
        try:
            configured = self.env["ir.config_parameter"].sudo().get_param(
                "smart_core.release_operator.catalog_source_db",
                "",
            )
        except Exception:
            configured = ""
        execution_db = _text(getattr(getattr(self.env, "cr", None), "dbname", ""))
        return _text(configured) or context_source or execution_db

    def _source_target_check(self, pages: list[dict[str, Any]], *, validate_widgets: bool = False) -> dict[str, Any]:
        action_pages = [
            page
            for page in pages
            if isinstance(page, dict) and (
                _text(page.get("route")).startswith("/a/")
                or _to_int(page.get("action_id"))
                or _to_int(page.get("menu_id"))
                or (validate_widgets and (_text(page.get("menu_xmlid")) or _text(page.get("action_xmlid"))))
            )
        ]
        if not action_pages:
            return {
                "key": "source_action_targets",
                "label": "源库动作目标",
                "status": "pass",
                "message": "无需校验 Odoo action 目标",
                "blocking": False,
                "issue_count": 0,
                "issues": [],
            }
        source_db = self._source_db_name()
        current_db = _text(getattr(getattr(self.env, "cr", None), "dbname", ""))
        try:
            if source_db == current_db:
                issues = self._source_target_issues(self.env, action_pages, validate_widgets=validate_widgets)
            else:
                registry = Registry(source_db)
                with registry.cursor() as cr:
                    source_env = api.Environment(cr, SUPERUSER_ID, {})
                    issues = self._source_target_issues(source_env, action_pages, validate_widgets=validate_widgets)
        except Exception as exc:
            message = (
                f"源库 {source_db} 无法验证生效视图"
                if validate_widgets else f"源库 {source_db} 不可用，已跳过真实目标校验: {_text(exc)}"
            )
            return {
                "key": "source_action_targets",
                "label": "源库动作目标",
                "status": "fail" if validate_widgets else "warn",
                "message": message,
                "blocking": validate_widgets,
                "source_db": source_db,
                "issue_count": int(validate_widgets),
                "issues": [{"code": "SOURCE_ACTION_CATALOG_UNAVAILABLE", "message": message}] if validate_widgets else [],
            }
        return {
            "key": "source_action_targets",
            "label": "源库动作目标",
            "status": "fail" if issues else "pass",
            "message": f"源库动作目标问题 {len(issues)} 个",
            "blocking": bool(issues),
            "source_db": source_db,
            "issue_count": len(issues),
            "issues": issues[:20],
        }

    def _source_target_issues(self, source_env, pages: list[dict[str, Any]], *, validate_widgets: bool = False) -> list[dict[str, Any]]:
        issues: list[dict[str, Any]] = []
        for page in pages:
            menu_id = _to_int(page.get("menu_id"))
            action_id = _to_int(page.get("action_id"))
            res_model = _text(page.get("res_model"))
            menu_xmlid = _text(page.get("menu_xmlid"))
            action_xmlid = _text(page.get("action_xmlid"))
            menu_action_id = 0
            if menu_id or (validate_widgets and menu_xmlid):
                resolved_menu = source_env.ref(menu_xmlid, raise_if_not_found=False) if menu_xmlid else False
                menu = source_env["ir.ui.menu"].sudo().browse(menu_id) if menu_id else resolved_menu
                if not menu or not menu.exists() or menu._name != "ir.ui.menu":
                    issues.append(self._issue("SOURCE_MENU_NOT_FOUND", page, "源库菜单不存在"))
                    continue
                if menu_xmlid and (not resolved_menu or resolved_menu._name != "ir.ui.menu" or resolved_menu.id != menu.id):
                    issues.append(self._issue("SOURCE_MENU_XMLID_MISMATCH", page, "菜单 XMLID 与源库记录不一致"))
                menu_action_id = _to_int(getattr(menu.action, "id", 0))
            resolved_action = (
                source_env.ref(action_xmlid, raise_if_not_found=False)
                if action_xmlid and (action_id or validate_widgets) else False
            )
            if resolved_action and resolved_action._name.startswith("ir.actions."):
                if validate_widgets:
                    action_id = action_id or resolved_action.id
            elif action_xmlid and not action_id and validate_widgets:
                issues.append(self._issue("SOURCE_ACTION_NOT_FOUND", page, "源库动作 XMLID 无法解析"))
            if validate_widgets:
                action_id = action_id or menu_action_id
            if (menu_id or (validate_widgets and menu_xmlid)) and action_id and action_id != menu_action_id:
                issues.append(self._issue("SOURCE_MENU_ACTION_MISMATCH", page, "源库菜单 action 与发布页不一致"))
            if action_id:
                action = source_env["ir.actions.actions"].sudo().browse(action_id)
                if not action.exists():
                    issues.append(self._issue("SOURCE_ACTION_NOT_FOUND", page, "源库 action 不存在"))
                    continue
                if action_xmlid and (
                    not resolved_action or not resolved_action._name.startswith("ir.actions.") or resolved_action.id != action_id
                ):
                    issues.append(self._issue("SOURCE_ACTION_XMLID_MISMATCH", page, "动作 XMLID 与源库记录不一致"))
                action_type = _text(action.type)
                concrete = source_env[action_type].sudo().browse(action_id) if action_type else action
                if res_model and _text(getattr(concrete, "res_model", "")) != res_model:
                    issues.append(self._issue("SOURCE_ACTION_MODEL_MISMATCH", page, "动作模型与发布声明不一致"))
                elif validate_widgets and action_type == "ir.actions.act_window":
                    widget_page = {**page, "action_id": action_id}
                    issues.extend(self._native_action_widget_issues(source_env, concrete, widget_page))
            if res_model and res_model not in getattr(source_env.registry, "models", {}):
                issues.append(self._issue("SOURCE_MODEL_NOT_FOUND", page, "源库模型不存在"))
        return issues

    def _native_action_widget_issues(self, source_env, action, page):
        """Compare effective native view widgets with the production wire contract."""
        issues = []
        model = source_env[action.res_model]
        views = list(action.views)
        if hasattr(action, "search_view_id") and not any(kind == "search" for _, kind in views):
            views.append((getattr(action.search_view_id, "id", False), "search"))
        for view_id, view_type in views:
            identity = f"{action.res_model} / {view_type}({view_id or 'default'})"
            try:
                view = model.get_view(view_id=view_id, view_type=view_type, action_id=action.id)
                root = ElementTree.fromstring(view["arch"])
                actual_view_id = view.get("id") or view.get("view_id") or view_id
                identity = f"{action.res_model} / {view_type}({actual_view_id or 'default'})"
            except Exception:
                issues.append(self._issue("SOURCE_ACTION_VIEW_UNRESOLVED", page, identity))
                continue
            expected = self._effective_widget_facts(root)
            if not expected:
                continue
            registered = Counter()
            for (scope, locator, kind, name, widget), count in sorted(expected.items()):
                resolve = resolve_native_view_widget if kind == "embedded" else resolve_native_widget
                resolution = resolve(widget)
                if resolution["status"] == "unsupported":
                    issues.append(self._issue(
                        "SOURCE_ACTION_WIDGET_UNSUPPORTED", page,
                        f"{identity} / {locator or '/'.join(scope) or name}: {name} {widget} ({resolution['reasonCode']})",
                    ))
                else:
                    registered[scope, locator, kind, name, widget] = count
            if not registered:
                continue
            try:
                contract = self._project_release_action_view(source_env, action, view_type)
            except Exception:
                contract = None
            if not contract:
                issues.append(self._issue("SOURCE_ACTION_CONTRACT_UNRESOLVED", page, identity))
                continue
            projected = self._projected_widget_facts(contract)
            if view_type in ("tree", "list"):
                projected |= self._widget_navigation_facts(contract, registered)
            if view_type == "form":
                record_badges = Counter({
                    fact: registered[fact] for fact in registered - projected
                    if fact[2] in ("button_badge", "button_value")
                })
                if record_badges:
                    projected |= self._record_widget_badge_facts(source_env, action, model, record_badges)
            tax_totals_fields = {
                key[3] for key in registered & projected if not key[0] and key[-1] == "account-tax-totals-field"
            }
            if tax_totals_fields and not self._native_tax_totals_records_ready(source_env, action, model, tax_totals_fields):
                issues.append(self._issue(
                    "SOURCE_ACTION_WIDGET_RUNTIME_MISSING", page,
                    f"{identity} / account-tax-totals-field 缺少可消费的税额数据",
                ))
            if any(key[-1] == "kanban_activity" for key in registered & projected):
                if not self._kanban_activity_contract_ready(contract):
                    issues.append(self._issue(
                        "SOURCE_ACTION_WIDGET_RUNTIME_MISSING", page,
                        f"{identity} / kanban_activity 缺少待办执行契约",
                    ))
            for (scope, locator, kind, name, widget), count in sorted((registered - projected).items()):
                issues.append(self._issue(
                    "SOURCE_ACTION_WIDGET_NOT_DELIVERED", page,
                    f"{identity} / {locator or '/'.join(scope) or name}: {name} {widget} 缺少 {count} 处控件投影",
                ))
        return issues

    @staticmethod
    def _native_tax_totals_records_ready(source_env, action, model, fields):
        from odoo.tools.safe_eval import safe_eval
        from ..core.native_tax_totals import valid_native_tax_totals

        try:
            context = dict(source_env.context)
            scope = {
                "uid": source_env.uid, "context": context,
                "active_id": False, "active_ids": [], "active_model": action.res_model,
            }
            declared_context = safe_eval(action.context or "{}", scope)
            if not isinstance(declared_context, dict):
                return False
            context.update(declared_context)
            domain = safe_eval(action.domain or "[]", scope)
            if not isinstance(domain, (list, tuple)):
                return False
            # A clean installation may have no invoices. Verify the declaration
            # independently and sample the action's readable records when present.
            records = model.with_context(context, bin_size=False).search(domain, limit=3)
            return all(
                name in row and valid_native_tax_totals(row[name])
                for row in records.read(sorted(fields)) for name in fields
            )
        except (AccessError, TypeError, ValueError, NameError, SyntaxError):
            return False

    @staticmethod
    def _kanban_activity_contract_ready(contract):
        collaboration = _dict(_dict(contract.get("runtimeContract")).get("collaboration"))
        timeline = _dict(collaboration.get("timeline"))
        chatter = _dict(collaboration.get("chatter"))
        return (
            timeline.get("enabled") is True
            and timeline.get("intent") == "chatter.timeline"
            and "todo" in _list(timeline.get("scopes"))
            and chatter.get("enabled") is True
            and _dict(chatter.get("features")).get("activity") is True
            and any(
                row.get("intent") == "activity"
                and _dict(row.get("payload")).get("execute_intent") == "chatter.activity.schedule"
                for row in _list(chatter.get("actions")) if isinstance(row, dict)
            )
        )

    @staticmethod
    def _effective_widget_facts(root):
        facts = Counter()
        pending = [(root, (), f"/{root.tag}[1]", False)]
        while pending:
            node, scope, locator, button_context = pending.pop()
            if any(node.get(attribute) in {"1", "True", "true"}
                   for attribute in ("invisible", "column_invisible")):
                continue
            name = _text(node.get("name"))
            siblings = Counter()
            for child in node:
                siblings[child.tag] += 1
                child_scope = scope
                if node.tag == "field" and child.tag in {"tree", "list", "form", "kanban"}:
                    child_scope = (*scope, name, "tree" if child.tag == "list" else child.tag)
                pending.append((
                    child, child_scope, f"{locator}/{child.tag}[{siblings[child.tag]}]",
                    button_context or node.tag == "button",
                ))
            if node.tag == "field" and name and node.get("widget"):
                widget = _text(node.get("widget")).lower()
                kind = (
                    "button_badge" if button_context and widget == "statinfo"
                    else "button_value" if button_context and widget == "monetary"
                    else "field"
                )
                position = locator if kind != "button_badge" and (root.tag == "form" or widget == "open_move_widget") else ""
                facts[scope, position, kind, name, widget] += 1
            if node.tag == "widget" and name:
                facts[scope, "", "embedded", name.lower(), name.lower()] += 1
        return facts

    @staticmethod
    def _projected_widget_facts(contract):
        """Count projected controls, once per occurrence and relationship view."""
        facts = Counter()
        seen = set()
        layout_type = _text(_dict(contract.get("pageInfo")).get("viewType"))
        layout = _dict(contract.get("layoutContract"))
        if layout_type == "activity":
            facts.update(EditionReleaseSnapshotService._activity_widget_facts(
                _dict(layout.get("activityProfile")),
            ))
        pending = [(layout.get("containerTree"), ())]
        while pending:
            node, scope = pending.pop()
            if isinstance(node, list):
                pending.extend((child, scope) for child in node)
                continue
            if not isinstance(node, dict):
                continue
            locator = _text(node.get("nativeLocator") or node.get("native_locator"))
            ownership = _text(node.get("widgetId")) or locator
            occurrence = (scope, ownership)
            if ownership:
                if occurrence in seen:
                    continue
                seen.add(occurrence)
            for key in ("children", "widgetList"):
                pending.append((node.get(key), scope))
            if node.get("type") == "button":
                badge = _dict(_dict(node.get("action")).get("badge"))
                count_field = _text(badge.get("count_field"))
                if count_field:
                    facts[scope, "", "button_badge", count_field, "statinfo"] += 1
                if badge.get("kind") == "monetary" and badge.get("currency_field"):
                    field, position = _text(badge.get("field")), _text(badge.get("native_locator"))
                    if field and position:
                        facts[scope, position, "button_value", field, "monetary"] += 1
            config = _dict(node.get("componentConfig"))
            provenance = _dict(config.get("widgetProvenance"))
            widget = _text(config.get("nativeWidget")).lower()
            field = _dict(node.get("fieldDescriptor"))
            name = _text(node.get("fieldCode"))
            if (widget and widget != "account-tax-totals-field"
                    and node.get("type") == "widget" and config.get("widgetStatus") == "ready"):
                facts[scope, "", "embedded", widget, widget] += 1
            elif (widget and widget not in ("section_and_note_text", "open_move_widget", "autosave_many2many_tags")
                    and provenance.get("widgetSource") == "native_explicit"
                    and provenance.get("resolutionStatus") in {"ready", "fallback"}
                    and field.get("widgetType") == widget
                    and (widget != "account-tax-totals-field" or (
                        not scope and layout_type == "form"
                        and field.get("fieldType") == "binary"
                        and field.get("semanticType") == "tax_totals"
                    ))):
                position = locator if layout_type == "form" else ""
                facts[scope, position, "field", name, widget] += 1
            if scope and node.get("type") == "field":
                info = _dict(node.get("fieldInfo"))
                widget = _text(info.get("widget")).lower()
                if info.get("widget_source") == "native_explicit" and widget not in (
                        "section_and_note_text", "open_move_widget", "autosave_many2many_tags", "account-tax-totals-field"):
                    facts[scope, locator, "field", _text(node.get("name")), widget] += 1
            subview = _dict(field.get("subview"))
            if field.get("fieldType") == "many2many":
                # Only an explicit read-only color table is consumed by the
                # many2many selector. General inline subviews are not yet delivered.
                color_tree = _dict(subview.get("readonlyColorTree"))
                if _dict(field.get("relationEntry")).get("can_read") is True and color_tree:
                    facts[
                        (*scope, name, "tree"), color_tree["colorLocator"],
                        "field", color_tree["colorField"], "color_picker",
                    ] += 1
                continue
            tree = _dict(subview.get("tree") or subview.get("list"))
            for row in _list(tree.get("column_occurrences")):
                if isinstance(row, dict) and row.get("widget_source") == "native_explicit":
                    token = _text(row.get("widget")).lower()
                    if token in ("open_move_widget", "account-tax-totals-field"):
                        continue
                    if token == "autosave_many2many_tags":
                        descriptor = _dict(row.get("fieldDescriptor")) or _dict(_dict(subview.get("fields")).get(row.get("name")))
                        relation = _dict(descriptor.get("relationEntry"))
                        capabilities = _dict(tree.get("capabilities"))
                        business_columns = {
                            _text(column.get("name") if isinstance(column, dict) else column)
                            for column in _list(tree.get("columns"))
                        }
                        modifiers = _dict(row.get("modifiers"))
                        attrs = _dict(row.get("attributes"))
                        readonly = modifiers.get("readonly", attrs.get("readonly", row.get("readonly")))
                        if readonly is None:
                            readonly = descriptor.get("readonly", False)
                        if (row.get("field_type") != "many2many"
                                or field.get("fieldType") != "one2many"
                                or capabilities.get("inline_edit") is not True
                                or capabilities.get("can_write") is not True
                                or _dict(subview.get("policies")).get("inline_edit") is not True
                                or _text(row.get("name")) not in business_columns
                                or readonly in (True, 1, "1", "true", "True")
                                or modifiers.get("invisible", attrs.get("invisible")) in (True, 1, "1", "true", "True")
                                or modifiers.get("column_invisible", attrs.get("column_invisible")) in (True, 1, "1", "true", "True")
                                or relation.get("can_read") is not True):
                            continue
                    if token == "section_and_note_text" and not any(
                        _dict(column).get("name") == "display_type"
                        for column in _list(tree.get("columns_schema"))
                    ):
                        continue
                    column_locator = _text(row.get("native_locator"))
                    facts[(*scope, name, "tree"), column_locator, "field", _text(row.get("name")), token] += 1
            pending.append((_dict(subview.get("form")).get("layout"), (*scope, name, "form")))
        return facts

    @staticmethod
    def _widget_navigation_facts(contract, expected):
        """Match a native navigation widget with its action at the same XML location."""
        fields = {
            location: name
            for scope, location, kind, name, widget in expected
            if not scope and location and kind == "field" and widget == "open_move_widget"
        }
        facts = Counter()
        if not fields:
            return facts
        for rule in _list(_dict(contract.get("actionContract")).get("actionRuleList")):
            rule = _dict(rule)
            identity = _dict(rule.get("nativeIdentity"))
            locator = _text(identity.get("nativeLocator"))
            if (locator in fields and identity.get("authoritative") is True
                    and rule.get("sourceChannel") == "native_tree_row_action"
                    and rule.get("sourceWidgetId") == "page.row"
                    and _dict(rule.get("button")).get("name") == "action_open_business_doc"):
                facts[(), locator, "field", fields[locator], "open_move_widget"] += 1
        return facts

    @staticmethod
    def _activity_widget_facts(profile):
        """Match rendered Activity template fields to their validated projection."""
        facts = Counter()
        if (_dict(profile.get("sourceAuthority")).get("kind") != "native_activity_view_projection"
                or profile.get("actionCount") != 0):
            return facts
        fields = {
            row.get("native_locator"): row
            for row in _list(profile.get("fieldOccurrences")) if isinstance(row, dict)
        }
        pending = list(_list(_dict(profile.get("template")).get("nodes")))
        seen = set()
        while pending:
            node = _dict(pending.pop())
            locator = _text(node.get("native_locator"))
            attrs = _dict(node.get("attributes"))
            if not locator or locator in seen or any(
                    attrs.get(key) in ("1", "True", "true", True)
                    for key in ("invisible", "column_invisible")):
                continue
            seen.add(locator)
            pending.extend(_list(node.get("children")))
            if node.get("tag") != "field":
                continue
            field = _dict(fields.get(locator))
            name, widget = _text(field.get("name")), _text(field.get("widget"))
            if not name or attrs.get("name") != name or attrs.get("widget") != widget:
                continue
            if widget == "badge" or (
                    widget == "monetary" and field.get("field_type") == "monetary" and field.get("currency_field")):
                facts[(), "", "field", name, widget] += 1
        return facts

    def _record_widget_badge_facts(self, source_env, action, model, expected):
        """Verify the readonly layout of a record-bound action."""
        from odoo.tools.safe_eval import safe_eval

        evidence = Counter()
        # A recordless readonly layout can expose the real count slots on a
        # freshly installed model. Some forms require record-bound guidance
        # before that layout can be assembled, so use readable records there.
        try:
            contract = self._project_release_action_view(
                source_env, action, "form", render_profile="readonly",
            )
        except (AccessError, ValueError):
            contract = {}
        if not contract:
            try:
                contract = self._project_release_action_view(
                    source_env, action, "form", render_profile="readonly", widget_layout_only=True,
                )
            except (AccessError, ValueError):
                contract = {}
        evidence |= self._projected_widget_facts(contract) & expected
        if not expected - evidence:
            return evidence
        try:
            action_context = dict(source_env.context)
            scope = {"uid": source_env.uid, "context": action_context}
            declared_context = safe_eval(action.context or "{}", scope)
            if not isinstance(declared_context, dict):
                return evidence
            action_context.update(declared_context)
            domain = safe_eval(action.domain or "[]", scope)
            if not isinstance(domain, (list, tuple)):
                return evidence
            records = model.with_context(action_context).search(domain, limit=3)
        except (AccessError, TypeError, ValueError, NameError):
            return evidence
        for record in records:
            try:
                contract = self._project_release_action_view(
                    source_env, action, "form", record_id=record.id,
                )
            except (AccessError, ValueError):
                continue
            evidence |= self._projected_widget_facts(contract) & expected
            if not expected - evidence:
                break
        return evidence

    @staticmethod
    def _project_release_action_view(
        source_env, action, view_type, *, record_id=None, render_profile=None, widget_layout_only=False,
    ):
        from ..core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
        from ..handlers.ui_contract_v2 import UiContractV2Handler

        params = {
            "source_type": "scene_contract",
            "scene_key": native_delegate_scene_key(
                action_id=action.id, action_xmlid=action.get_external_id().get(action.id, ""),
            ),
            "view_type": view_type,
            "client_type": "web_pc",
            "delivery_profile": "full",
            # A structural form preflight has no record. The native create
            # contract keeps the real form layout without reading record-bound guidance.
            "render_profile": render_profile or (
                "create" if view_type == "form" and not record_id else "readonly"
            ),
            "accepted_contract_versions": ["2.7.x"],
            "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
        }
        if record_id:
            params["record_id"] = record_id
        handler = UiContractV2Handler(
            env=source_env, su_env=source_env, payload={"params": params}
        )
        result = handler.read_release_form_widget_layout() if widget_layout_only else handler.handle()
        return _dict(result.data) if result.ok else {}

    def _draft_delta(self, *, current_active, draft_pages: list[dict[str, Any]]) -> dict[str, Any]:
        active_meta = current_active.meta_json if current_active and isinstance(current_active.meta_json, dict) else {}
        active_draft = _dict(active_meta.get("release_draft"))
        active_pages = _list(active_draft.get("pages"))
        active_by_key = {_text(row.get("page_key")): row for row in active_pages if isinstance(row, dict) and _text(row.get("page_key"))}
        draft_by_key = {_text(row.get("page_key")): row for row in draft_pages if _text(row.get("page_key"))}
        added = [key for key in draft_by_key if key not in active_by_key]
        removed = [key for key in active_by_key if key not in draft_by_key]
        changed: list[str] = []
        for key, row in draft_by_key.items():
            old = active_by_key.get(key)
            if not old:
                continue
            for field in (
                "enabled",
                "release_state",
                "access_level",
                "route",
                "label",
                "center_key",
                "center_label",
                "center_sequence",
            ):
                if row.get(field) != old.get(field):
                    changed.append(key)
                    break
        return {
            "base_snapshot_id": int(current_active.id) if current_active else 0,
            "added_page_count": len(added),
            "removed_page_count": len(removed),
            "changed_page_count": len(changed),
            "sample_added_pages": added[:5],
            "sample_removed_pages": removed[:5],
            "sample_changed_pages": changed[:5],
        }

    def build_policy_draft_contract(
        self,
        *,
        product_key: str,
        policy_override: dict | None = None,
        _deferred_widget_targets: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        policy_rec = None
        if self._model_registered("sc.product.policy"):
            policy_rec = self.env["sc.product.policy"].sudo().search([("product_key", "=", _text(product_key)), ("active", "=", True)], limit=1)
        policy = (
            deepcopy(policy_override)
            if isinstance(policy_override, dict)
            else policy_rec.to_runtime_dict()
            if policy_rec
            else {}
        )
        policy = self._compose_policy_draft(policy)
        pages = self._draft_pages_from_policy(policy)
        center_index = self.policy_service.center_index(policy)
        effective_pages = [row for row in pages if bool(row.get("enabled")) and _text(row.get("release_state")) in {"released", "preview"}]
        active = None
        model = self._model()
        if model is not None:
            active = model.search(
                [
                    ("product_key", "=", _text(product_key)),
                    ("state", "=", "released"),
                    ("is_active", "=", True),
                    ("active", "=", True),
                ],
                order="released_at desc, activated_at desc, id desc",
                limit=1,
            )
        preflight = self._preflight_checks_from_pages(
            pages=pages,
            active_snapshot_id=int(active.id) if active else 0,
            policy=policy,
            deferred_widget_targets=_deferred_widget_targets,
        )
        return {
            "policy_id": int(policy_rec.id) if policy_rec else 0,
            "policy_sha256": hashlib.sha256(_stable_json(policy).encode("utf-8")).hexdigest(),
            "policy_write_date": policy_rec.write_date.isoformat() if policy_rec and policy_rec.write_date else "",
            "fingerprint": self._draft_fingerprint(policy=policy, pages=pages),
            "page_count": len(effective_pages),
            "total_page_count": len(pages),
            "preview_page_count": len([row for row in effective_pages if _text(row.get("release_state")) == "preview"]),
            "hidden_page_count": len([row for row in pages if not bool(row.get("enabled")) or _text(row.get("release_state")) in {"hidden", "retired"}]),
            "pages": pages,
            "centers": center_index.get("centers") or [],
            "preflight_checks": preflight,
            "blocking_issue_count": len([item for item in preflight if bool(item.get("blocking"))]),
            "diff_from_active": self._draft_delta(current_active=active, draft_pages=pages),
        }

    def assert_candidate_matches_current_draft(self, snapshot) -> None:
        meta = snapshot.meta_json if snapshot and isinstance(snapshot.meta_json, dict) else {}
        frozen_draft = _dict(meta.get("release_draft"))
        frozen_fingerprint = _text(frozen_draft.get("fingerprint"))
        current = self.build_policy_draft_contract(product_key=_text(snapshot.product_key))
        current_fingerprint = _text(current.get("fingerprint"))
        if (not frozen_fingerprint or frozen_fingerprint != current_fingerprint
                or not frozen_draft.get("policy_sha256")
                or frozen_draft.get("policy_sha256") != current.get("policy_sha256")):
            raise ValueError("CANDIDATE_DRAFT_OUTDATED")
        if int(frozen_draft.get("blocking_issue_count") or 0) > 0:
            blocking = [
                "%s[%s]" % (
                    _text(row.get("key")),
                    ",".join(
                        _text(issue.get("code"))
                        for issue in _list(row.get("issues"))
                        if isinstance(issue, dict) and _text(issue.get("code"))
                    ),
                )
                for row in _list(frozen_draft.get("preflight_checks"))
                if isinstance(row, dict) and row.get("blocking")
            ]
            raise ValueError(
                "CANDIDATE_PREFLIGHT_BLOCKED:" + ",".join(blocking)
            )

    def _lineage_meta(self, rec) -> dict[str, Any]:
        runtime = rec.snapshot_json
        runtime = runtime if isinstance(runtime, dict) else {}
        runtime_meta = _dict(runtime.get("runtime_meta"))
        return {
            "snapshot_id": int(rec.id),
            "product_key": _text(rec.product_key),
            "base_product_key": _text(rec.base_product_key),
            "edition_key": _text(rec.edition_key),
            "version": _text(rec.version) or "v1",
            "channel": _text(rec.channel) or "stable",
            "state": _text(rec.state) or "candidate",
            "is_active": bool(rec.is_active),
            "released_at": rec.released_at.isoformat() if rec.released_at else "",
            "approved_at": rec.approved_at.isoformat() if rec.approved_at else "",
            "frozen_at": rec.frozen_at.isoformat() if rec.frozen_at else "",
            "state_reason": _text(rec.state_reason),
            "promotion_note": _text(rec.promotion_note),
            "promoted_from_snapshot_id": int(rec.promoted_from_snapshot_id.id) if rec.promoted_from_snapshot_id else 0,
            "rollback_target_snapshot_id": int(rec.rollback_target_snapshot_id.id) if rec.rollback_target_snapshot_id else 0,
            "replaced_by_snapshot_id": int(rec.replaced_by_snapshot_id.id) if rec.replaced_by_snapshot_id else 0,
            "effective_runtime": _dict(runtime_meta.get("effective")),
        }

    def freeze_release_surface(
        self,
        *,
        product_key: str | None = None,
        edition_key: str | None = None,
        base_product_key: str | None = None,
        version: str = "v1",
        role_code: str = "",
        note: str = "",
        replace_active: bool = True,
        policy_override: dict | None = None,
    ) -> dict[str, Any]:
        payload = self.build_freeze_surface(
            product_key=product_key,
            edition_key=edition_key,
            base_product_key=base_product_key,
            role_code=role_code,
            policy_override=policy_override,
        )
        identity = _dict(payload.get("identity"))
        resolved_product_key = _text(identity.get("product_key"))
        resolved_base_product_key = _text(identity.get("base_product_key"))
        resolved_edition_key = _text(identity.get("edition_key")) or "standard"
        resolved_version = _text(version) or _text(identity.get("version")) or "v1"
        channel = _text(identity.get("channel")) or ("preview" if resolved_edition_key == "preview" else "stable")
        label = _text(identity.get("label")) or resolved_product_key
        now = self.now()
        model = self._model()
        if model is None:
            raise ValueError("SNAPSHOT_MODEL_NOT_AVAILABLE")
        current_active = model.search(
            [("product_key", "=", resolved_product_key), ("is_active", "=", True), ("active", "=", True)],
            order="activated_at desc, id desc",
            limit=1,
        )
        target = model.search(
            [("product_key", "=", resolved_product_key), ("version", "=", resolved_version), ("active", "=", True)],
            limit=1,
        )
        rollback_target_id = int(current_active.id) if current_active and (not target or int(current_active.id) != int(target.id)) else False
        policy_rec = None
        if self._model_registered("sc.product.policy"):
            policy_rec = self.env["sc.product.policy"].sudo().search([("product_key", "=", resolved_product_key), ("active", "=", True)], limit=1)
        # Immediate release validates the draft and frozen targets together at
        # the final promotion boundary. A standalone freeze still validates now.
        deferred_widget_targets = [] if replace_active else None
        draft_contract = self.build_policy_draft_contract(
            product_key=resolved_product_key,
            policy_override=policy_override,
            _deferred_widget_targets=deferred_widget_targets,
        )
        if int(draft_contract.get("blocking_issue_count") or 0) > 0:
            for check in _list(draft_contract.get("preflight_checks")):
                if not _dict(check).get("blocking"):
                    continue
                for issue in _list(check.get("issues")):
                    issue = _dict(issue)
                    _logger.warning(
                        "Release preflight blocked product=%s check=%s code=%s page=%s detail=%s",
                        resolved_product_key, check.get("key"), issue.get("code"),
                        issue.get("page_key"), issue.get("message"),
                    )
            blocking = [
                "%s[%s]" % (
                    _text(row.get("key")),
                    ",".join(
                        _text(issue.get("code"))
                        for issue in _list(row.get("issues"))
                        if isinstance(issue, dict) and _text(issue.get("code"))
                    ),
                )
                for row in _list(draft_contract.get("preflight_checks"))
                if isinstance(row, dict) and row.get("blocking")
            ]
            raise ValueError(
                "RELEASE_PREFLIGHT_BLOCKED:" + ",".join(blocking)
            )
        payload["release_draft"] = {
            "fingerprint": _text(draft_contract.get("fingerprint")),
            "policy_sha256": _text(draft_contract.get("policy_sha256")),
            "business_scene_composition_sha256": hashlib.sha256(
                _stable_json(
                    _dict(payload["policy"].get("business_scene_composition"))
                ).encode("utf-8")
            ).hexdigest(),
            "business_scenario_count": len(
                _list(
                    _dict(
                        payload["policy"].get("business_scene_composition")
                    ).get("scenarios")
                )
            ),
            "page_count": int(draft_contract.get("page_count") or 0),
            "total_page_count": int(draft_contract.get("total_page_count") or 0),
            "preview_page_count": int(draft_contract.get("preview_page_count") or 0),
            "hidden_page_count": int(draft_contract.get("hidden_page_count") or 0),
        }
        payload["policy_sha256"] = hashlib.sha256(_stable_json(payload["policy"]).encode("utf-8")).hexdigest()
        values = {
            "state": "candidate",
            "product_key": resolved_product_key,
            "base_product_key": resolved_base_product_key,
            "edition_key": resolved_edition_key,
            "label": label,
            "version": resolved_version,
            "channel": channel,
            "frozen_at": now,
            "approved_at": False,
            "released_at": False,
            "activated_at": False,
            "superseded_at": False,
            "source_policy_id": int(policy_rec.id) if policy_rec else False,
            "promoted_from_snapshot_id": False,
            "rollback_target_snapshot_id": rollback_target_id or False,
            "replaced_by_snapshot_id": False,
            "snapshot_json": payload,
            "meta_json": {
                "freeze_context": {
                    "requested_product_key": _text(_dict(_dict(payload.get("runtime_meta")).get("requested")).get("product_key")),
                    "requested_edition_key": _text(_dict(_dict(payload.get("runtime_meta")).get("requested")).get("edition_key")),
                    "effective_product_key": _text(_dict(_dict(payload.get("runtime_meta")).get("effective")).get("product_key")),
                    "effective_edition_key": _text(_dict(_dict(payload.get("runtime_meta")).get("effective")).get("edition_key")),
                    "role_code": _text(_dict(_dict(payload.get("runtime_meta")).get("requested")).get("role_code")),
                },
                "release_draft": draft_contract,
                "release_diff": _dict(draft_contract.get("diff_from_active")),
                "preflight_checks": _list(draft_contract.get("preflight_checks")),
                "rollback_basis_available": bool(rollback_target_id),
            },
            "state_reason": "frozen_release_surface_candidate",
            "promotion_note": "",
            "note": _text(note) or "frozen from edition delivery surface",
            "is_active": False,
        }
        with self.env.cr.savepoint():
            if target:
                target.write(values)
                rec = target
            else:
                rec = model.create(values)
            self.promotion_service.promote_to_approved(
                int(rec.id),
                state_reason="freeze_surface_approved",
                promotion_note="approved by freeze service",
            )
            if replace_active:
                return self.promotion_service.promote_to_released(
                    int(rec.id),
                    replace_active=True,
                    _deferred_widget_targets=deferred_widget_targets,
                    state_reason="freeze_surface_released",
                    promotion_note="released by freeze service",
                )
            return rec.to_runtime_dict()

    def list_snapshots(self, *, product_key: str | None = None) -> list[dict[str, Any]]:
        model = self._model()
        if model is None:
            return []
        domain = [("active", "=", True)]
        if _text(product_key):
            domain.append(("product_key", "=", _text(product_key)))
        return [row.to_runtime_dict() for row in model.search(domain, order="product_key asc, version desc, id desc")]

    def assert_release_native_widget_support(self, snapshot, *, additional_targets=()) -> dict[str, Any]:
        draft = _dict(_dict(snapshot.meta_json).get("release_draft"))
        policy = _dict(_dict(getattr(snapshot, "snapshot_json", {})).get("policy"))
        if not policy and not _list(draft.get("pages")):
            raise ValueError("RELEASE_WIDGET_SCOPE_UNAVAILABLE")
        targets = self._widget_release_targets(
            _list(draft.get("pages")) or self._draft_pages_from_policy(policy), policy,
        )
        if not targets or self._target_integrity_check(targets)["blocking"]:
            raise ValueError("RELEASE_WIDGET_SCOPE_UNAVAILABLE")
        # Full target rows include action/menu identities and model expectations.
        # An equal request name or an equal contract hash is not a reuse key.
        checked_targets = list({_stable_json(page): page for page in (*targets, *additional_targets)}.values())
        check = self._source_target_check(checked_targets, validate_widgets=True)
        if check.get("blocking"):
            reasons = ", ".join(
                _text(issue.get("message")) for issue in _list(check.get("issues"))
            )
            raise ValueError("RELEASE_PREFLIGHT_BLOCKED:" + (reasons or _text(check.get("message"))))
        return check

    def assert_frozen_release_integrity(self, snapshot):
        """Verify the frozen declaration independently of later draft edits."""
        meta = _dict(snapshot.meta_json)
        draft = _dict(meta.get("release_draft"))
        pages = _list(draft.get("pages"))
        frozen = _dict(snapshot.snapshot_json)
        policy = _dict(frozen.get("policy"))
        if "policy_snapshot_schema" in frozen:
            if frozen["policy_snapshot_schema"] != "maintained_product_policy.v1":
                raise ValueError("RELEASE_SNAPSHOT_POLICY_SCHEMA_UNSUPPORTED")
            digest = hashlib.sha256(_stable_json(policy).encode("utf-8")).hexdigest()
            if digest != frozen.get("policy_sha256"):
                raise ValueError("RELEASE_SNAPSHOT_POLICY_DIGEST_MISMATCH")
        if not snapshot.source_policy_id or _text(policy.get("product_key")) != snapshot.product_key:
            raise ValueError("RELEASE_SNAPSHOT_SOURCE_POLICY_MISMATCH")
        if self._draft_fingerprint(policy=policy, pages=pages) != _text(draft.get("fingerprint")):
            raise ValueError("RELEASE_SNAPSHOT_FINGERPRINT_MISMATCH")
        effective = [row for row in pages if row.get("enabled") and row.get("release_state") in {"released", "preview"}]
        composition_check = self._business_scene_composition_check(
            policy,
            published_pages=effective,
        )
        if composition_check.get("blocking"):
            raise ValueError("RELEASE_SNAPSHOT_BUSINESS_SCENE_COMPOSITION_INVALID")
        if not effective and composition_check.get("status") != "pass":
            raise ValueError("RELEASE_SNAPSHOT_HAS_NO_RELEASE_SURFACE")
        keys = [_text(row.get("page_key")) for row in pages]
        if (effective and (len(set(keys)) != len(keys) or "" in keys)):
            raise ValueError("RELEASE_SNAPSHOT_PAGE_IDENTITIES_INVALID")
        if len(effective) != int(draft.get("page_count") or 0):
            raise ValueError("RELEASE_SNAPSHOT_PAGE_COUNT_MISMATCH")
        if self._target_integrity_check(effective)["blocking"] or self._source_target_check(effective)["blocking"]:
            raise ValueError("RELEASE_SNAPSHOT_NATIVE_REFERENCE_MISMATCH")
        return {"exact_match": True, "effective_count": len(effective),
                "released_count": sum(row["release_state"] == "released" for row in effective),
                "preview_count": sum(row["release_state"] == "preview" for row in effective),
                "fingerprint": draft["fingerprint"], "source": "frozen_database_policy"}

    def resolve_active_snapshot(self, *, product_key: str) -> dict[str, Any]:
        model = self._model()
        if model is None:
            return {}
        rec = model.search(
            [
                ("product_key", "=", _text(product_key)),
                ("state", "=", "released"),
                ("is_active", "=", True),
                ("active", "=", True),
            ],
            order="activated_at desc, id desc",
            limit=1,
        )
        return rec.to_runtime_dict() if rec else {}

    def resolve_active_snapshot_lineage(self, *, product_key: str) -> dict[str, Any]:
        model = self._model()
        if model is None:
            return {}
        rec = model.search(
            [
                ("product_key", "=", _text(product_key)),
                ("state", "=", "released"),
                ("is_active", "=", True),
                ("active", "=", True),
            ],
            order="released_at desc, activated_at desc, id desc",
            limit=1,
        )
        return self._lineage_meta(rec) if rec else {}

    def rollback_to_snapshot(self, *, product_key: str, target_snapshot_id: int | None = None, note: str = "") -> dict[str, Any]:
        model = self._model()
        if model is None:
            raise ValueError("SNAPSHOT_MODEL_NOT_AVAILABLE")
        current = model.search(
            [
                ("product_key", "=", _text(product_key)),
                ("state", "=", "released"),
                ("is_active", "=", True),
                ("active", "=", True),
            ],
            order="released_at desc, activated_at desc, id desc",
            limit=1,
        )
        if not current:
            raise ValueError("ACTIVE_RELEASE_SNAPSHOT_NOT_FOUND")
        target = model.browse(int(target_snapshot_id)) if target_snapshot_id else current.rollback_target_snapshot_id
        if not target or not target.exists():
            raise ValueError("ROLLBACK_TARGET_NOT_FOUND")
        if not target.active:
            raise ValueError("ROLLBACK_TARGET_INACTIVE")
        if _text(target.product_key) != _text(product_key):
            raise ValueError("ROLLBACK_TARGET_PRODUCT_MISMATCH")
        if _text(target.state) not in {"approved", "released", "superseded"}:
            raise ValueError("ROLLBACK_TARGET_NOT_RELEASEABLE")
        self.assert_release_native_widget_support(target)
        now = self.now()
        current.write(
            {
                "state": "superseded",
                "is_active": False,
                "superseded_at": now,
                "state_reason": "rolled_back_to_previous_released_snapshot",
                "promotion_note": _text(note) or "rolled back to previous release snapshot",
            }
        )
        target.write(
            {
                "state": "released",
                "is_active": True,
                "released_at": target.released_at or now,
                "activated_at": now,
                "superseded_at": False,
                "state_reason": "rollback_reactivated_released_snapshot",
                "promotion_note": _text(note) or "rollback reactivated previous release snapshot",
                "replaced_by_snapshot_id": False,
            }
        )
        return target.to_runtime_dict()
