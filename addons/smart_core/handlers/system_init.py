# smart_core/handlers/system_init.py
# -*- coding: utf-8 -*-
import json
import logging
import os
import time
from typing import List

from odoo import api, SUPERUSER_ID
from odoo.exceptions import AccessError
from odoo.modules.registry import Registry

from ..core.base_handler import BaseIntentHandler
from odoo.addons.smart_core.app_config_engine.services.contract_service import ContractService
from odoo.addons.smart_core.app_config_engine.utils.misc import format_versions
from odoo.addons.smart_core.core.scene_provider import (
    load_scene_contract as provider_load_scene_contract,
    load_scenes_from_db_or_fallback as provider_load_scenes_from_db_or_fallback,
    merge_missing_scenes_from_registry as provider_merge_missing_scenes_from_registry,
    resolve_scene_channel as provider_resolve_scene_channel,
)
from odoo.addons.smart_core.core.capability_provider import (
    build_capability_groups as provider_build_capability_groups,
    load_capabilities_for_user as provider_load_capabilities_for_user,
    load_capabilities_for_user_with_timings as provider_load_capabilities_for_user_with_timings,
)
from odoo.addons.smart_core.core.intent_surface_builder import IntentSurfaceBuilder
from odoo.addons.smart_core.core.hash_utils import stable_fingerprint
from odoo.addons.smart_core.core.system_init_components_factory import SystemInitComponentsFactory
from odoo.addons.smart_core.core.request_diagnostics import RequestDiagnosticsCollector
from odoo.addons.smart_core.core.scene_channel_policy import SceneChannelPolicy
from odoo.addons.smart_core.core.scene_diagnostics_builder import SceneDiagnosticsBuilder
from odoo.addons.smart_core.core.system_init_diagnostics_helper import SystemInitDiagnosticsHelper
from odoo.addons.smart_core.core.platform_duty_contract import (
    build_capability_rows as build_platform_duty_capability_rows,
)
from odoo.addons.smart_core.core.system_init_identity_payload import SystemInitIdentityPayload
from odoo.addons.smart_core.core.system_init_payload_builder import SystemInitPayloadBuilder
from odoo.addons.smart_core.core.system_init_request_context import SystemInitRequestContext
from odoo.addons.smart_core.core.scene_component_driver_feature_flags import resolve_system_feature_flags
from odoo.addons.smart_core.security.platform_company_access import platform_feature_flags_for_user_readonly
from odoo.addons.smart_core.utils.backend_contract_boundaries import (
    MENU_CONFIG_CONFIG_ONLY_PARAM,
    MENU_CONFIG_NAV_ENABLED_PARAM,
    MENU_CONFIG_POLICY_MODEL,
    NAV_USER_DATA_ACCEPTANCE_ONLY_PARAM,
)
from odoo.addons.smart_core.core.system_init_response_meta_builder import SystemInitResponseMetaBuilder
from odoo.addons.smart_core.core.system_init_preload_builder import SystemInitPreloadBuilder
from odoo.addons.smart_core.core.scene_runtime_orchestrator import SceneRuntimeOrchestrator
from odoo.addons.smart_core.core.system_init_runtime_context import SystemInitRuntimeContext
from odoo.addons.smart_core.core.system_init_surface_context import SystemInitSurfaceContext
from odoo.addons.smart_core.core.system_init_surface_builder import SystemInitSurfaceBuilder
from odoo.addons.smart_core.core.system_init_extension_fact_merger import (
    apply_extension_fact_contributions,
    merge_extension_facts,
)
from odoo.addons.smart_core.core.system_init_scene_runtime_surface_context import SystemInitSceneRuntimeSurfaceContext
from odoo.addons.smart_core.core.system_init_scene_runtime_surface_builder import SystemInitSceneRuntimeSurfaceBuilder
from odoo.addons.smart_core.core.system_init_dictionary_data_helper import apply_dictionary_startup_data
from odoo.addons.smart_core.core.intent_execution_result import IntentExecutionResult
try:
    from odoo.addons.smart_core.core.project_context import build_record_context_contract
except ImportError:  # pragma: no cover - compatibility for lightweight boundary tests
    from odoo.addons.smart_core.core.project_context import build_project_context_contract as build_record_context_contract
from odoo.addons.smart_core.core.page_contracts_builder import build_page_contracts
from odoo.addons.smart_core.core.workspace_home_contract_builder import build_workspace_home_contract
from odoo.addons.smart_core.core.runtime_page_contract_builder import mirror_workspace_home_role_context
from odoo.addons.smart_core.core.scene_governance_payload_builder import build_scene_governance_payload
from odoo.addons.smart_core.core.system_init_contract_schema import require_valid_system_init_data
from odoo.addons.smart_core.core.ui_base_contract_asset_event_queue import get_queue_metrics
from odoo.addons.smart_core.core.platform_database_contract import (
    PlatformDatabaseContractError,
    resolve_platform_database,
)
from odoo.addons.smart_core.core.platform_minimum_nav_contract import (
    build_platform_minimum_nav_contract as build_shared_platform_minimum_nav_contract,
    is_platform_minimum_surface_mode as is_shared_platform_minimum_surface_mode,
    resolve_industry_extension_modules as resolve_shared_industry_extension_modules,
)
from odoo.addons.smart_core.core.request_params import parse_bool
from odoo.addons.smart_core.core.contract_version_negotiation import (
    ContractNegotiationError,
    negotiate_payload,
)
from odoo.addons.smart_core.core.scene_delivery_policy import (
    filter_delivery_scenes,
    resolve_delivery_policy_runtime,
)
from odoo.addons.smart_core.core.scene_nav_contract_builder import build_scene_nav_contract
from odoo.addons.smart_core.core.scene_ready_contract_builder import build_scene_ready_contract
from odoo.addons.smart_core.core.ui_base_contract_asset_repository import bind_scene_assets
from odoo.addons.smart_core.delivery.delivery_engine import DeliveryEngine
from odoo.addons.smart_core.delivery.effective_delivery_service import EffectiveDeliveryService
from odoo.addons.smart_core.delivery.menu_service import MenuService
from odoo.addons.smart_core.delivery.scene_shell_compiler import SceneShellCompiler
from odoo.addons.smart_core.delivery.edition_release_snapshot_service import EditionReleaseSnapshotService
from odoo.addons.smart_core.delivery.release_audit_trail_service import ReleaseAuditTrailService
from odoo.addons.smart_core.delivery.product_identity import LEGACY_DEFAULT_BASE_PRODUCT_KEY
from odoo.addons.smart_core.adapters.odoo_nav_adapter import OdooNavAdapter
from odoo.addons.smart_core.adapters.nav_tree_cleaner import NavTreeCleaner
from odoo.addons.smart_core.governance.scene_drift_engine import append_resolve_error as drift_append_resolve_error
from odoo.addons.smart_core.identity.identity_resolver import IdentityResolver
from odoo.addons.smart_core.utils.reason_codes import (
    REASON_OK,
    REASON_PERMISSION_DENIED,
    failure_meta_for_reason,
)
from odoo.addons.smart_core.utils.contract_governance import (
    apply_contract_governance,
    normalize_capabilities,
    resolve_contract_mode,
)
from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first
from odoo.addons.smart_core.core.extension_loader import run_extension_hooks

from odoo.addons.smart_core.delivery.effective_delivery_inputs import (
    _acceptance_surface_matchers,
    _filter_nav_by_release_gate,
    _int_set,
    _load_platform_release_gate,
    _node_is_protected_runtime_business_config_menu,
    _node_is_runtime_business_config_entry,
    _node_is_user_acceptance_surface,
    _node_release_gate_keys,
    _release_gate_page_contract_from_snapshot,
    _resolve_startup_delivery_identity,
    _resolve_user_acceptance_nav_contract,
    _runtime_business_config_productization_sources,
    _runtime_business_config_protected_menu_refs,
    _string_set,
    _text,
)

_logger = logging.getLogger(__name__)

# Contract/API version markers for client compatibility
CONTRACT_VERSION = "2.0.0"
API_VERSION = "v1"

_BUSINESS_NAV_GROUP_DISPLAY_ORDER: dict[str, int] = {}

_BUSINESS_MASTER_DATA_MENU_XMLIDS: set[str] = set()

# ===================== 工具函数（权限 / 指纹 / 导航净化） =====================

def _load_capabilities_for_user(
    env,
    user,
    *,
    published_authority=None,
    request_context=None,
) -> List[dict]:
    return provider_load_capabilities_for_user(
        env,
        user,
        published_authority=published_authority,
        request_context=request_context,
    )


def _load_capabilities_for_user_with_timings(
    env,
    user,
    *,
    published_authority=None,
    request_context=None,
) -> tuple[List[dict], dict[str, int]]:
    return provider_load_capabilities_for_user_with_timings(
        env,
        user,
        published_authority=published_authority,
        request_context=request_context,
    )


def _merge_platform_duty_capabilities(data: dict) -> dict:
    """Project the declared platform duties into the startup capability surface.

    The platform-control instance installs no product capability catalogue, so
    without this projection a verified platform administrator would receive an
    empty ``capabilities`` list even though the contract declares duties.  The
    rows are normalised with the same helpers the product catalogue uses, and
    only a ``platform-admin`` audience produces them.
    """

    if not isinstance(data, dict):
        return data
    user_dict = data.get("user") if isinstance(data.get("user"), dict) else {}
    rows = build_platform_duty_capability_rows(user_dict.get("platform_duty"))
    if not rows:
        return data
    extra = normalize_capabilities(rows)
    extra_keys = {str(item.get("key") or "") for item in extra}
    existing = [
        item
        for item in (data.get("capabilities") or [])
        if isinstance(item, dict) and str(item.get("key") or "") not in extra_keys
    ]
    data["capabilities"] = existing + extra
    platform_groups = [
        group
        for group in provider_build_capability_groups(extra)
        if str(group.get("key") or "") == "platform_control"
    ]
    other_groups = [
        group
        for group in (data.get("capability_groups") or [])
        if isinstance(group, dict) and str(group.get("key") or "") != "platform_control"
    ]
    data["capability_groups"] = other_groups + platform_groups
    return data


def _bind_scene_assets(*args, **kwargs):
    return bind_scene_assets(*args, **kwargs)


def _resolve_industry_extension_modules(env) -> list[str]:
    return resolve_shared_industry_extension_modules(env)


def _is_platform_minimum_surface_mode(env, delivery_identity: dict | None = None) -> bool:
    return is_shared_platform_minimum_surface_mode(env, delivery_identity)


def _build_platform_minimum_nav_contract() -> dict:
    return build_shared_platform_minimum_nav_contract()


def _normalize_access_suggested_action(data: dict) -> dict:
    if not isinstance(data, dict):
        return data
    access = data.get("access") if isinstance(data.get("access"), dict) else {}
    if not access:
        return data
    reason_code = str(access.get("reason_code") or "").strip()
    suggested_action = str(access.get("suggested_action") or "").strip()
    if not suggested_action and reason_code:
        suggested_action = str(failure_meta_for_reason(reason_code).get("suggested_action") or "").strip()
    if suggested_action:
        next_access = dict(access)
        next_access["suggested_action"] = suggested_action
        data["access"] = next_access
    return data


def _normalize_scene_validation_recovery_strategy(payload) -> dict:
    if not isinstance(payload, dict):
        return {}
    out = {}
    for key in ("default", "by_role", "by_company", "by_company_role"):
        value = payload.get(key)
        if isinstance(value, dict):
            out[key] = value
    return out


def _load_scene_validation_recovery_strategy(env, params: dict, data: dict) -> dict:
    inline = _normalize_scene_validation_recovery_strategy(params.get("scene_validation_recovery_strategy"))
    if inline:
        return inline
    ext_facts = data.get("ext_facts") if isinstance(data.get("ext_facts"), dict) else {}
    ext_payload = _normalize_scene_validation_recovery_strategy(ext_facts.get("scene_validation_recovery_strategy"))
    if ext_payload:
        return ext_payload
    try:
        raw = env["ir.config_parameter"].sudo().get_param("smart_core.scene_validation_recovery_strategy_json")
    except Exception:
        raw = ""
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except Exception:
        return {}
    return _normalize_scene_validation_recovery_strategy(loaded)


def _normalize_scene_action_surface_strategy(payload) -> dict:
    if not isinstance(payload, dict):
        return {}

    def _normalize_key_list(value):
        if not isinstance(value, list):
            return []
        out = []
        seen = set()
        for item in value:
            key = str(item or "").strip()
            if not key or key in seen:
                continue
            seen.add(key)
            out.append(key)
        return out

    def _normalize_rule(rule_payload):
        if not isinstance(rule_payload, dict):
            return {}
        normalized = {}
        for rule_key in ("force_primary_keys", "force_secondary_keys", "force_contextual_keys", "hide_keys"):
            key_list = _normalize_key_list(rule_payload.get(rule_key))
            if key_list:
                normalized[rule_key] = key_list
        return normalized

    out = {}
    for key in ("default", "by_role", "by_company", "by_company_role"):
        value = payload.get(key)
        if key == "default":
            normalized_default = _normalize_rule(value)
            if normalized_default:
                out[key] = normalized_default
            continue
        if not isinstance(value, dict):
            continue
        normalized_bucket = {}
        for scope, scope_rule in value.items():
            scope_key = str(scope or "").strip()
            if not scope_key:
                continue
            normalized_rule = _normalize_rule(scope_rule)
            if normalized_rule:
                normalized_bucket[scope_key] = normalized_rule
        if normalized_bucket:
            out[key] = normalized_bucket
    return out


def _load_scene_action_surface_strategy(env, params: dict, data: dict) -> dict:
    inline = _normalize_scene_action_surface_strategy(params.get("scene_action_surface_strategy"))
    if inline:
        return inline
    ext_facts = data.get("ext_facts") if isinstance(data.get("ext_facts"), dict) else {}
    ext_payload = _normalize_scene_action_surface_strategy(ext_facts.get("scene_action_surface_strategy"))
    if ext_payload:
        return ext_payload
    try:
        raw = env["ir.config_parameter"].sudo().get_param("smart_core.scene_action_surface_strategy_json")
    except Exception:
        raw = ""
    if not raw:
        return {}
    try:
        loaded = json.loads(raw)
    except Exception:
        return {}
    return _normalize_scene_action_surface_strategy(loaded)


def _strip_ui_base_contract_for_frontend(payload):
    if isinstance(payload, list):
        return [_strip_ui_base_contract_for_frontend(item) for item in payload]
    if not isinstance(payload, dict):
        return payload

    cleaned = {}
    for key, value in payload.items():
        if key in {"ui_base_contract", "ui_base_contract_ref"}:
            continue
        cleaned[key] = _strip_ui_base_contract_for_frontend(value)
    return cleaned


def _parse_with_tokens(value) -> set[str]:
    tokens: set[str] = set()
    if isinstance(value, str):
        for part in value.split(","):
            token = str(part or "").strip().lower()
            if token:
                tokens.add(token)
        return tokens
    if isinstance(value, (list, tuple, set)):
        for item in value:
            token = str(item or "").strip().lower()
            if token:
                tokens.add(token)
    return tokens


def _filter_startup_scenes_for_preload(scenes, allowed_scene_keys: list[str] | None) -> list[dict]:
    if not isinstance(scenes, list):
        return []
    allowed = {str(item or "").strip() for item in (allowed_scene_keys or []) if str(item or "").strip()}
    if not allowed:
        return [row for row in scenes if isinstance(row, dict)]
    filtered = []
    for row in scenes:
        if not isinstance(row, dict):
            continue
        scene_key = str(row.get("code") or row.get("key") or "").strip()
        if scene_key in allowed:
            filtered.append(row)
    return filtered


def _count_nav_nodes(nodes) -> int:
    total = 0
    for node in nodes if isinstance(nodes, list) else []:
        if not isinstance(node, dict):
            continue
        total += 1
        total += _count_nav_nodes(node.get("children"))
    return total


def _apply_user_menu_config_to_delivery_nav(env, nav: list[dict]) -> tuple[list[dict], dict]:
    if not isinstance(nav, list):
        return [], {"applied": False, "applied_count": 0, "hidden_count": 0, "renamed_count": 0, "reordered_count": 0}
    try:
        raw = env["ir.config_parameter"].sudo().get_param(MENU_CONFIG_NAV_ENABLED_PARAM, "")
    except Exception:
        raw = ""
    normalized = str(raw or "").strip().lower()
    if normalized in {"0", "false", "no", "off"}:
        return nav, {
            "applied": False,
            "reason": "disabled",
            MENU_CONFIG_NAV_ENABLED_PARAM: normalized,
            "applied_count": 0,
            "hidden_count": 0,
            "renamed_count": 0,
            "reordered_count": 0,
            "moved_count": 0,
        }

    def config_only_enabled() -> bool:
        try:
            raw = env["ir.config_parameter"].sudo().get_param(
                MENU_CONFIG_CONFIG_ONLY_PARAM,
                "1",
            )
        except Exception:
            raw = "1"
        return str(raw or "").strip().lower() not in {"0", "false", "no", "off"}

    try:
        policy_model = env[MENU_CONFIG_POLICY_MODEL]
    except Exception:
        config_only = config_only_enabled()
        meta = {
            "applied": False,
            "reason": "policy_model_unavailable",
            "runtime_source": MENU_CONFIG_POLICY_MODEL,
            "config_only": config_only,
            "applied_count": 0,
            "hidden_count": 0,
            "renamed_count": 0,
            "reordered_count": 0,
            "moved_count": 0,
        }
        if config_only:
            meta["unconfigured_hidden_count"] = _count_nav_nodes(nav)
            return [], meta
        return nav, meta
    overlaid, stats = policy_model.apply_runtime_overlay({"tree": nav, "flat": []}, user=env.user)
    next_nav = overlaid.get("tree") if isinstance(overlaid, dict) and isinstance(overlaid.get("tree"), list) else nav
    if not isinstance(stats, dict):
        stats = {}
    stats.setdefault("applied", True)
    return next_nav, stats


def _nav_node_label(node: dict) -> str:
    if not isinstance(node, dict):
        return ""
    return _text(node.get("label") or node.get("name") or node.get("title"))


def _nav_root_children(nav: list[dict]) -> list[dict]:
    if not isinstance(nav, list) or not nav:
        return []
    if len(nav) == 1 and isinstance(nav[0], dict):
        children = nav[0].get("children")
        if isinstance(children, list):
            return [child for child in children if isinstance(child, dict)]
    return [node for node in nav if isinstance(node, dict)]


def _release_product_center_signature(nav: list[dict]) -> list[str]:
    return [_nav_node_label(node) for node in _nav_root_children(nav) if _nav_node_label(node)]


def _apply_constrained_user_menu_config_to_released_nav(env, nav: list[dict]) -> tuple[list[dict], dict]:
    overlaid_nav, overlay_meta = _apply_user_menu_config_to_delivery_nav(env, nav)
    if not isinstance(overlay_meta, dict):
        overlay_meta = {}
    overlay_meta.setdefault("release_product_nav_constrained", True)

    before_signature = _release_product_center_signature(nav)
    after_signature = _release_product_center_signature(overlaid_nav)
    if before_signature != after_signature:
        blocked_meta = dict(overlay_meta)
        blocked_meta.update({
            "applied": False,
            "blocked": True,
            "reason": "blocked_product_center_signature_change",
            "release_product_nav_constrained": True,
            "before_center_signature": before_signature,
            "after_center_signature": after_signature,
        })
        return nav, blocked_meta

    overlay_meta["release_product_center_signature_preserved"] = True
    return overlaid_nav, overlay_meta


def _user_data_acceptance_nav_only_enabled(env) -> bool:
    try:
        raw = env["ir.config_parameter"].sudo().get_param(NAV_USER_DATA_ACCEPTANCE_ONLY_PARAM, "")
    except Exception:
        raw = ""
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on"}


def _filter_nav_for_user_data_acceptance_only(env, nav: list[dict], *, force: bool = False) -> tuple[list[dict], dict]:
    if not isinstance(nav, list) or (not force and not _user_data_acceptance_nav_only_enabled(env)):
        return nav if isinstance(nav, list) else [], {"applied": False}

    acceptance_contract = _resolve_user_acceptance_nav_contract(env)
    formal_group_labels = _string_set(acceptance_contract.get("formal_group_labels"))
    allowed_formal_labels = _string_set(acceptance_contract.get("formal_group_child_labels"))
    old_acceptance_group_labels = _string_set(acceptance_contract.get("old_acceptance_group_labels"))
    direct_acceptance_group_labels = _string_set(acceptance_contract.get("direct_acceptance_group_labels"))
    joint_acceptance_group_labels = _string_set(acceptance_contract.get("joint_acceptance_group_labels"))
    direct_acceptance_child_tokens = _string_set(acceptance_contract.get("direct_acceptance_child_tokens"))
    joint_acceptance_child_tokens = _string_set(acceptance_contract.get("joint_acceptance_child_tokens"))
    acceptance_root_labels = _string_set(acceptance_contract.get("acceptance_root_labels"))
    direct_acceptance_group_label = _text(acceptance_contract.get("direct_acceptance_group_label")) or "数据核对"
    joint_acceptance_group_label = _text(acceptance_contract.get("joint_acceptance_group_label")) or "数据核对"
    acceptance_root_group_label = _text(acceptance_contract.get("acceptance_root_group_label")) or "数据验收"
    formal_group = None
    old_acceptance_children = []
    direct_acceptance_children = []
    joint_acceptance_children = []
    acceptance_source_labels = {"old": [], "direct": [], "joint": []}
    required_old_acceptance_menu_xmlids = list(acceptance_contract.get("old_acceptance_menu_xmlids") or [])
    required_joint_acceptance_menu_xmlids = list(acceptance_contract.get("joint_acceptance_menu_xmlids") or [])
    required_contract_product_menu_xmlids = list(acceptance_contract.get("contract_product_menu_xmlids") or [])
    required_settlement_product_menu_xmlids = list(acceptance_contract.get("settlement_product_menu_xmlids") or [])
    contract_product_children = []
    settlement_product_children = []

    def has_nav_target(node: dict) -> bool:
        if not isinstance(node, dict):
            return False
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        return bool(
            node.get("route")
            or node.get("scene_key")
            or node.get("action_id")
            or node.get("model")
            or meta.get("route")
            or meta.get("scene_key")
            or meta.get("action_id")
            or meta.get("model")
        )

    def flatten_target_children(nodes: list[dict]) -> list[dict]:
        out = []
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            children = node.get("children") if isinstance(node.get("children"), list) else []
            if children:
                out.extend(flatten_target_children(children))
                continue
            if has_nav_target(node):
                out.append(node)
        return out

    def mark_acceptance_projection(nodes: list[dict], *, source_bucket: str) -> list[dict]:
        projected = []
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            next_node = dict(node)
            meta = dict(next_node.get("meta") if isinstance(next_node.get("meta"), dict) else {})
            meta["source"] = "user_data_acceptance_source_menu_projection"
            meta["acceptance_projection"] = True
            meta["acceptance_source_bucket"] = source_bucket
            next_node["meta"] = meta
            projected.append(next_node)
        return projected

    def menu_leaf_from_xmlid(xmlid: str) -> dict | None:
        try:
            menu = env.ref(xmlid, raise_if_not_found=False)
        except Exception:
            menu = None
        if not menu:
            return None
        try:
            action = menu.action
        except Exception:
            action = None
        action_id = int(getattr(action, "id", 0) or 0) if action else 0
        if action_id <= 0:
            return None
        model = _text(getattr(action, "res_model", ""))
        view_mode = _text(getattr(action, "view_mode", ""))
        view_modes = [_text(item) for item in view_mode.split(",") if _text(item)]
        menu_id = int(getattr(menu, "id", 0) or 0)
        label = _text(getattr(menu, "name", "")) or xmlid.rsplit(".", 1)[-1]
        route = f"/a/{action_id}?menu_id={menu_id}"
        sequence = int(getattr(menu, "sequence", 0) or 0)
        return {
            "key": f"runtime.acceptance.{xmlid}",
            "label": label,
            "title": label,
            "name": label,
            "menu_id": menu_id,
            "children": [],
            "route": route,
            "sequence": sequence,
            "meta": {
                "action_type": "delivery.engine",
                "menu_key": xmlid,
                "menu_xmlid": xmlid,
                "menu_id": menu_id,
                "action_id": action_id,
                "model": model,
                "view_modes": view_modes,
                "route": route,
                "delivery_bucket": "delivery_business_config",
                "source": "user_data_acceptance_only_runtime_completion",
                "source_authority": {
                    "kind": "user_data_acceptance_only_runtime_completion",
                    "authorities": ["ir.ui.menu", "ir.actions", MENU_CONFIG_POLICY_MODEL],
                    "projection_only": True,
                    "no_business_fact_authority": True,
                    "rebuildable": True,
                },
            },
        }

    def ensure_required_acceptance_children(xmlids: list[str], target_children: list[dict], source_bucket: str) -> int:
        existing_menu_ids = {
            int(node.get("menu_id") or 0)
            for node in target_children
            if isinstance(node, dict) and int(node.get("menu_id") or 0) > 0
        }
        added = 0
        for xmlid in xmlids:
            leaf = menu_leaf_from_xmlid(xmlid)
            menu_id = int((leaf or {}).get("menu_id") or 0)
            if not leaf or not menu_id or menu_id in existing_menu_ids:
                continue
            target_children.extend(mark_acceptance_projection([leaf], source_bucket=source_bucket))
            existing_menu_ids.add(menu_id)
            added += 1
        return added

    def ensure_required_old_acceptance_children() -> int:
        return ensure_required_acceptance_children(
            required_old_acceptance_menu_xmlids,
            old_acceptance_children,
            "old",
        )

    def ensure_required_joint_acceptance_children() -> int:
        return ensure_required_acceptance_children(
            required_joint_acceptance_menu_xmlids,
            joint_acceptance_children,
            "joint",
        )

    def ensure_required_product_children(xmlids: list[str], target_children: list[dict], key_prefix: str, source: str) -> int:
        existing_menu_ids = {
            int(node.get("menu_id") or 0)
            for node in target_children
            if isinstance(node, dict) and int(node.get("menu_id") or 0) > 0
        }
        added = 0
        for xmlid in xmlids:
            leaf = menu_leaf_from_xmlid(xmlid)
            menu_id = int((leaf or {}).get("menu_id") or 0)
            if not leaf or not menu_id or menu_id in existing_menu_ids:
                continue
            leaf = dict(leaf)
            leaf["key"] = f"{key_prefix}.{xmlid}"
            meta = dict(leaf.get("meta") or {})
            meta["source"] = source
            meta["delivery_bucket"] = "released_product_policy"
            leaf["meta"] = meta
            target_children.append(leaf)
            existing_menu_ids.add(menu_id)
            added += 1
        return added

    def ensure_required_contract_product_children() -> int:
        return ensure_required_product_children(
            required_contract_product_menu_xmlids,
            contract_product_children,
            "runtime.contract_product",
            "user_data_acceptance_only_contract_product_completion",
        )

    def ensure_required_settlement_product_children() -> int:
        return ensure_required_product_children(
            required_settlement_product_menu_xmlids,
            settlement_product_children,
            "runtime.settlement_product",
            "user_data_acceptance_only_settlement_product_completion",
        )

    def scan_groups(groups: list[dict]) -> None:
        nonlocal formal_group
        for group in groups or []:
            if not isinstance(group, dict):
                continue
            label = _text(group.get("label") or group.get("title") or group.get("name"))
            children = group.get("children") if isinstance(group.get("children"), list) else []
            if label in formal_group_labels:
                kept_children = [
                    child
                    for child in children
                    if isinstance(child, dict)
                    and _text(child.get("label") or child.get("title") or child.get("name")) in allowed_formal_labels
                ]
                if kept_children:
                    next_group = dict(group)
                    next_group["children"] = kept_children
                    formal_group = next_group
                continue
            if label in old_acceptance_group_labels:
                acceptance_source_labels["old"].append(label)
                old_acceptance_children.extend(
                    mark_acceptance_projection(flatten_target_children(children), source_bucket="old")
                )
                continue
            if label in acceptance_root_labels:
                for child in children:
                    if not isinstance(child, dict):
                        continue
                    child_label = _text(child.get("label") or child.get("title") or child.get("name"))
                    child_children = child.get("children") if isinstance(child.get("children"), list) else []
                    if child_label in joint_acceptance_group_labels or any(token in child_label for token in joint_acceptance_child_tokens):
                        acceptance_source_labels["joint"].append(child_label or label)
                        joint_acceptance_children.extend(
                            mark_acceptance_projection(flatten_target_children(child_children), source_bucket="joint")
                        )
                    elif child_label in direct_acceptance_group_labels or any(token in child_label for token in direct_acceptance_child_tokens):
                        acceptance_source_labels["direct"].append(child_label or label)
                        direct_acceptance_children.extend(
                            mark_acceptance_projection(flatten_target_children(child_children), source_bucket="direct")
                        )
                    else:
                        acceptance_source_labels["direct"].append(child_label or label)
                        direct_acceptance_children.extend(
                            mark_acceptance_projection(flatten_target_children([child]), source_bucket="direct")
                        )
                continue
            if label in direct_acceptance_group_labels:
                acceptance_source_labels["direct"].append(label)
                direct_acceptance_children.extend(
                    mark_acceptance_projection(flatten_target_children(children), source_bucket="direct")
                )
                continue
            if label in joint_acceptance_group_labels:
                acceptance_source_labels["joint"].append(label)
                joint_acceptance_children.extend(
                    mark_acceptance_projection(flatten_target_children(children), source_bucket="joint")
                )
                continue

    root_nodes = []
    for node in nav:
        if not isinstance(node, dict):
            continue
        children = node.get("children") if isinstance(node.get("children"), list) else []
        if children:
            scan_groups(children)
            root_nodes.append(dict(node))
        else:
            scan_groups([node])

    old_acceptance_completion_count = ensure_required_old_acceptance_children()
    joint_acceptance_completion_count = ensure_required_joint_acceptance_children()
    contract_product_completion_count = ensure_required_contract_product_children()
    settlement_product_completion_count = ensure_required_settlement_product_children()

    def acceptance_project_group(*, key: str, label: str, children: list[dict], source_bucket: str) -> dict:
        return {
            "key": key,
            "label": label,
            "title": label,
            "children": children,
            "meta": {
                "group_key": key.replace("group:", "", 1),
                "source": "user_data_acceptance_source_menu_projection",
                "acceptance_projection": True,
                "acceptance_source_bucket": source_bucket,
                "source_labels": acceptance_source_labels[source_bucket],
            },
        }

    next_children = []
    next_children.extend(old_acceptance_children)
    if direct_acceptance_children:
        next_children.append(
            acceptance_project_group(
                key="group:direct_project_data_acceptance",
                label=direct_acceptance_group_label,
                children=direct_acceptance_children,
                source_bucket="direct",
            )
        )
    if joint_acceptance_children:
        next_children.append(
            acceptance_project_group(
                key="group:joint_project_data_acceptance",
                label=joint_acceptance_group_label,
                children=joint_acceptance_children,
                source_bucket="joint",
            )
        )

    if not next_children:
        return [], {
            "applied": True,
            "formal_entry_count": 0,
            "acceptance_group_count": 0,
            "reason": "no_matching_entries",
        }

    return next_children, {
        "applied": True,
        "formal_entry_count": len(formal_group.get("children") or []) if formal_group else 0,
        "old_acceptance_entry_count": len(old_acceptance_children),
        "old_acceptance_completion_count": old_acceptance_completion_count,
        "direct_acceptance_entry_count": len(direct_acceptance_children),
        "joint_acceptance_entry_count": len(joint_acceptance_children),
        "joint_acceptance_completion_count": joint_acceptance_completion_count,
        "contract_product_entry_count": len(contract_product_children),
        "contract_product_completion_count": contract_product_completion_count,
        "settlement_product_entry_count": len(settlement_product_children),
        "settlement_product_completion_count": settlement_product_completion_count,
        "acceptance_source_labels": acceptance_source_labels,
    }


def _append_user_data_acceptance_nav_group(
    nav: list[dict], acceptance_children: list[dict], acceptance_root_group_label: str
) -> list[dict]:
    """Append the user-data-acceptance group under the first branch that has children.

    The group label belongs to the caller's acceptance contract, so it is passed in
    rather than read from another function's local scope.
    """
    if not isinstance(nav, list) or not acceptance_children:
        return nav if isinstance(nav, list) else []

    acceptance_group = {
        "key": "group:user_data_acceptance",
        "label": acceptance_root_group_label,
        "title": acceptance_root_group_label,
        "children": acceptance_children,
        "sequence": 910,
        "meta": {
            "group_key": "user_data_acceptance",
            "source": "user_data_acceptance_runtime_projection",
            "projection_only": True,
        },
    }

    next_nav = []
    inserted = False
    for node in nav:
        if not isinstance(node, dict):
            continue
        node = dict(node)
        children = node.get("children") if isinstance(node.get("children"), list) else []
        if not inserted and children:
            existing_keys = {
                str(child.get("key") or "").strip()
                for child in children
                if isinstance(child, dict)
            }
            existing_labels = {
                str(child.get("label") or child.get("title") or child.get("name") or "").strip()
                for child in children
                if isinstance(child, dict)
            }
            if acceptance_group["key"] not in existing_keys and acceptance_group["label"] not in existing_labels:
                node["children"] = children + [acceptance_group]
            inserted = True
        next_nav.append(node)

    if not inserted:
        next_nav.append(acceptance_group)
    return next_nav


def _remove_nav_groups_by_label(nav: list[dict], labels: set[str]) -> list[dict]:
    if not isinstance(nav, list) or not labels:
        return nav if isinstance(nav, list) else []
    out = []
    for node in nav:
        if not isinstance(node, dict):
            continue
        node_label = _text(node.get("label") or node.get("title") or node.get("name"))
        if node_label in labels:
            continue
        next_node = dict(node)
        children = next_node.get("children") if isinstance(next_node.get("children"), list) else []
        if children:
            next_node["children"] = _remove_nav_groups_by_label(children, labels)
        out.append(next_node)
    return out


def _unwrap_internal_nav_groups(nav: list[dict], labels: set[str]) -> list[dict]:
    if not isinstance(nav, list) or not labels:
        return nav if isinstance(nav, list) else []

    def unwrap(nodes: list[dict]) -> list[dict]:
        out = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            next_node = dict(node)
            children = next_node.get("children") if isinstance(next_node.get("children"), list) else []
            if children:
                next_node["children"] = unwrap(children)
            node_label = _text(next_node.get("label") or next_node.get("title") or next_node.get("name"))
            if node_label in labels:
                out.extend(next_node.get("children") if isinstance(next_node.get("children"), list) else [])
                continue
            out.append(next_node)
        return out

    return unwrap(nav)


def _resolve_business_nav_group_display_order(env) -> dict:
    order = dict(_BUSINESS_NAV_GROUP_DISPLAY_ORDER)
    hook_payload = call_extension_hook_first(env, "smart_core_business_nav_group_display_order", env)
    if isinstance(hook_payload, dict):
        for label, sequence in hook_payload.items():
            label = _text(label)
            if not label:
                continue
            try:
                order[label] = int(sequence)
            except Exception:
                continue
    return order


def _sort_business_nav_groups(nav: list[dict], display_order: dict | None = None) -> list[dict]:
    if not isinstance(nav, list):
        return []
    order = display_order if isinstance(display_order, dict) else _BUSINESS_NAV_GROUP_DISPLAY_ORDER

    def sequence_value(node: dict) -> int:
        try:
            return int(node.get("sequence") or 0)
        except Exception:
            return 0

    def sort_key(node: dict) -> tuple[int, int, str]:
        label = _text(node.get("label") or node.get("title") or node.get("name"))
        return (
            order.get(label, 900),
            sequence_value(node),
            label,
        )

    sorted_nodes = []
    for node in nav:
        if not isinstance(node, dict):
            continue
        next_node = dict(node)
        label = _text(next_node.get("label") or next_node.get("title") or next_node.get("name"))
        group_sequence = order.get(label)
        if group_sequence is not None:
            next_node["sequence"] = group_sequence
            meta = next_node.get("meta")
            if not isinstance(meta, dict):
                meta = {}
                next_node["meta"] = meta
            meta["sequence"] = group_sequence
        children = next_node.get("children") if isinstance(next_node.get("children"), list) else []
        if children:
            next_node["children"] = _sort_business_nav_groups(children, order)
        sorted_nodes.append(next_node)
    return sorted(sorted_nodes, key=sort_key)


def _dedupe_nav_siblings_by_identity(nav: list[dict]) -> list[dict]:
    if not isinstance(nav, list):
        return []

    def node_menu_xmlid(node: dict) -> str:
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        return _text(node.get("menu_xmlid") or meta.get("menu_xmlid") or meta.get("menu_key"))

    def node_identity(node: dict) -> str:
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        target = node.get("target") if isinstance(node.get("target"), dict) else {}
        children = node.get("children") if isinstance(node.get("children"), list) else []
        label = _text(node.get("label") or node.get("title") or node.get("name"))
        model = _text(node.get("model") or meta.get("model"))
        integration_target = _text(meta.get("integration_target"))
        entry_intent = _text(meta.get("entry_intent"))
        if (
            not children
            and label
            and model
            and (integration_target or entry_intent)
        ):
            return "semantic:%s:%s:%s:%s" % (
                label,
                model,
                integration_target,
                entry_intent,
            )
        return _text(
            node.get("menu_id")
            or meta.get("menu_id")
            or target.get("menu_id")
            or node_menu_xmlid(node)
            or node.get("key")
        )

    def merge_node(base: dict, incoming: dict) -> dict:
        merged = dict(base)
        for key, value in incoming.items():
            if key in {"children", "meta"}:
                continue
            if merged.get(key) in (None, "", [], {}):
                merged[key] = value
        base_meta = merged.get("meta") if isinstance(merged.get("meta"), dict) else {}
        incoming_meta = incoming.get("meta") if isinstance(incoming.get("meta"), dict) else {}
        if incoming_meta:
            next_meta = dict(incoming_meta)
            next_meta.update(base_meta)
            merged["meta"] = next_meta
        children = []
        if isinstance(base.get("children"), list):
            children.extend(base.get("children") or [])
        if isinstance(incoming.get("children"), list):
            children.extend(incoming.get("children") or [])
        if children:
            merged["children"] = dedupe(children)
        return merged

    def dedupe(nodes: list[dict]) -> list[dict]:
        out = []
        by_identity = {}
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            next_node = dict(node)
            children = next_node.get("children") if isinstance(next_node.get("children"), list) else []
            if children:
                next_node["children"] = dedupe(children)
            identity = node_identity(next_node)
            if identity and identity in by_identity:
                index = by_identity[identity]
                out[index] = merge_node(out[index], next_node)
                continue
            if identity:
                by_identity[identity] = len(out)
            out.append(next_node)
        return out

    return dedupe(nav)


def _rehome_business_master_data_nav_groups(nav: list[dict], display_order: dict | None = None) -> list[dict]:
    if not isinstance(nav, list):
        return []
    order = display_order if isinstance(display_order, dict) else _BUSINESS_NAV_GROUP_DISPLAY_ORDER

    extracted: list[dict] = []
    seen = set()

    def node_menu_xmlid(node: dict) -> str:
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        return _text(node.get("menu_xmlid") or meta.get("menu_xmlid") or meta.get("menu_key"))

    def node_identity(node: dict) -> str:
        meta = node.get("meta") if isinstance(node.get("meta"), dict) else {}
        return _text(node.get("menu_id") or meta.get("menu_id") or node_menu_xmlid(node) or node.get("key"))

    def remove_master_leaves(nodes: list[dict]) -> list[dict]:
        out = []
        for node in nodes:
            if not isinstance(node, dict):
                continue
            next_node = dict(node)
            children = next_node.get("children") if isinstance(next_node.get("children"), list) else []
            if children:
                next_node["children"] = remove_master_leaves(children)
                out.append(next_node)
                continue
            if node_menu_xmlid(next_node) in _BUSINESS_MASTER_DATA_MENU_XMLIDS:
                identity = node_identity(next_node)
                if identity and identity not in seen:
                    seen.add(identity)
                    extracted.append(next_node)
                continue
            out.append(next_node)
        return out

    next_nav = remove_master_leaves(nav)
    if not extracted:
        return next_nav

    extracted.sort(key=lambda node: (int(node.get("sequence") or 0), int(node.get("menu_id") or 0)))
    master_group = {
        "key": "group:catalog.基础资料",
        "label": "基础资料",
        "title": "基础资料",
        "children": extracted,
        "sequence": order["基础资料"],
        "meta": {
            "group_key": "catalog.基础资料",
            "source": "business_master_data_runtime_rehome",
            "sequence": order["基础资料"],
        },
    }

    for root in next_nav:
        if not isinstance(root, dict):
            continue
        children = root.get("children") if isinstance(root.get("children"), list) else []
        if not children:
            continue
        merged = False
        next_children = []
        for child in children:
            if not isinstance(child, dict):
                continue
            label = _text(child.get("label") or child.get("title") or child.get("name"))
            if label == "基础资料":
                child = dict(child)
                existing = child.get("children") if isinstance(child.get("children"), list) else []
                child["children"] = extracted + existing
                child["sequence"] = order["基础资料"]
                merged = True
            next_children.append(child)
        if not merged:
            next_children.append(master_group)
        root["children"] = next_children
        return next_nav

    next_nav.append(master_group)
    return next_nav


def _build_minimal_intent_surface(intents: list[str], intents_meta: dict) -> list[str]:
    minimal_order = [
        "system.init",
        "ui.contract",
        "meta.intent_catalog",
        "app.nav",
        "app.open",
        "auth.logout",
    ]
    minimal = [name for name in minimal_order if name in (intents or [])]
    _ = intents_meta
    return minimal

def _resolve_scene_channel(env, user, params: dict | None) -> tuple[str, str, str]:
    collector = RequestDiagnosticsCollector()
    return provider_resolve_scene_channel(env, user, params, get_header=collector.get_request_header)

def _load_scene_contract(env, scene_channel: str, use_pinned: bool) -> tuple[dict | None, str]:
    return provider_load_scene_contract(env, scene_channel, use_pinned, logger=_logger)

def _load_scenes_from_db_or_fallback(
    env,
    drift=None,
    logger=None,
    *,
    request_context=None,
):
    return provider_load_scenes_from_db_or_fallback(
        env,
        drift=drift,
        logger=logger or _logger,
        request_context=request_context,
    )

def _merge_missing_scenes_from_registry(
    env,
    scenes,
    warnings,
    *,
    published_authority=None,
    request_context=None,
):
    return provider_merge_missing_scenes_from_registry(
        env,
        scenes,
        warnings,
        published_authority=published_authority,
        request_context=request_context,
    )

# ===================== Handler =====================

class SystemInitHandler(BaseIntentHandler):
    """
    意图：system.init（别名：app.init）
    一次性初始化：用户/环境、导航、默认首页契约（无数据）、可选预取
    """
    EXECUTION_POLICIES = ('read',)
    EXECUTION_FAMILY = "projection_read"
    INTENT_TYPE = "system.init"
    DESCRIPTION = "系统初始化（用户/环境、导航、首页契约、可用意图清单），只读，支持细粒度 ETag"
    VERSION = "1.0.0"
    ETAG_ENABLED = True
    ALIASES = ["app.init"]
    REQUIRED_GROUPS = []  # 登录用户可用
    SOURCE_KIND = "odoo_native_startup_surface_projection"
    SOURCE_AUTHORITIES = (
        "res.users",
        "res.groups",
        "ir.ui.menu",
        "ir.actions",
        "sc.scene",
        "sc.capability",
        "ui_base_contract_asset",
        "ir.module.module",
    )

    def handle(self, payload=None, ctx=None):
        payload = payload or {}
        ts0 = time.time()
        perf0 = time.perf_counter()
        params = payload.get("params") if isinstance(payload, dict) else None
        if not isinstance(params, dict):
            params = payload if isinstance(payload, dict) else {}
        try:
            contract_negotiation = negotiate_payload(payload)
        except ContractNegotiationError as exc:
            return {
                "ok": False,
                "error": {
                    "code": 409,
                    "message": str(exc),
                    "reason_code": exc.reason_code,
                },
                "meta": {"intent": "system.init"},
            }
        build_mode = SystemInitPayloadBuilder.resolve_build_mode(params)
        with_tokens = _parse_with_tokens(params.get("with"))
        include_workspace_home = (
            build_mode == SystemInitPayloadBuilder.BUILD_MODE_PRELOAD
            or parse_bool(params.get("with_preload"), False)
            or "workspace_home" in with_tokens
        )
        startup_timings_ms: dict[str, int] = {}
        startup_subtimings_ms: dict[str, dict[str, int]] = {}

        def _mark(stage: str, started_at: float) -> float:
            startup_timings_ms[stage] = int((time.perf_counter() - started_at) * 1000)
            return time.perf_counter()

        def _mark_substage(stage: str, substage: str, started_at: float) -> float:
            stage_timings = startup_subtimings_ms.setdefault(stage, {})
            stage_timings[substage] = int((time.perf_counter() - started_at) * 1000)
            return time.perf_counter()

        contract_mode = resolve_contract_mode(params)
        trace_id = ""
        try:
            trace_id = str((self.context or {}).get("trace_id") or "")
        except Exception:
            trace_id = ""

        delivery_context = dict(self.env.context or {})
        from odoo.addons.smart_core.core.project_context import selected_company_id_from_context
        selected_company_id = selected_company_id_from_context(params, delivery_context)
        if selected_company_id:
            authorized = set(self.env.user._sc_authorized_company_ids())
            allowed = list(delivery_context.get("allowed_company_ids") or sorted(authorized))
            if selected_company_id not in authorized or selected_company_id not in allowed:
                raise AccessError("PLATFORM_COMPANY_NOT_AUTHORIZED")
            # Odoo selects env.company from the first allowed company. Bind
            # startup qualification to the same scope as record_context without
            # widening the authenticated principal's allowed-company set.
            delivery_context["allowed_company_ids"] = [selected_company_id] + [
                company_id for company_id in allowed if company_id != selected_company_id
            ]
        for key in ("product_key", "base_product_key", "edition_key", "delivery_product_key", "delivery_base_product_key", "delivery_edition_key"):
            if key in params:
                delivery_context[key] = params[key]
        env = self.env(context=delivery_context)
        from odoo.addons.smart_core.security import data_space_provisioning

        if data_space_provisioning.environment_role(env) == "customer_production":
            tenant_key = env["ir.config_parameter"].sudo().get_param("sc.tenant.bound_tenant_key")
            if tenant_key and not data_space_provisioning.onboarded_registrations(
                env, purpose=data_space_provisioning.CUSTOMER_PURPOSE,
            ).filtered_domain([("tenant_key", "=", tenant_key)]):
                return {
                    "ok": False,
                    "error": {
                        "code": 409,
                        "reason_code": "TENANT_BUSINESS_OPENING_REQUIRED",
                        "message": "当前租户待开通。请联系平台管理员在租户登记表办理「完成开通」。",
                    },
                    "meta": {"intent": "system.init"},
                }
        request_context = SystemInitRequestContext(
            env,
            request_identity={
                key: params.get(key)
                for key in ("product_key", "base_product_key", "edition_key")
            },
        )
        su_env = api.Environment(env.cr, SUPERUSER_ID, delivery_context)

        stage_ts = time.perf_counter()
        scene_channel, channel_selector, channel_source_ref = _resolve_scene_channel(env, env.user, params)
        diagnostics_collector = RequestDiagnosticsCollector()
        scene_channel_policy = SceneChannelPolicy()
        scene_channel, rollback_active = scene_channel_policy.resolve(env, params, scene_channel)
        diag_enabled, diagnostic_info = SystemInitDiagnosticsHelper.collect(diagnostics_collector, self.env, params)
        if diag_enabled:
            SystemInitDiagnosticsHelper.log_debug(
                _logger,
                self.env,
                params,
                diagnostic_info,
                self_params=getattr(self, "params", {}),
            )
        stage_ts = _mark("resolve_scene_channel", stage_ts)

        # 如果 finalize_contract 内部不读 ORM，可用 env；若会读，推荐 su_env
        cs = ContractService(su_env)

        # -------- 1) 用户/环境 --------
        scene = params.get("scene") or "web"

        user = env.user
        authorized_companies = set(user._sc_authorized_company_ids())
        if env.company.id not in authorized_companies:
            raise AccessError('PLATFORM_COMPANY_NOT_AUTHORIZED')
        identity_resolver = IdentityResolver(env)
        user_groups_xmlids = identity_resolver.user_group_xmlids(user)
        user_dict = SystemInitIdentityPayload.build(
            user,
            user_groups_xmlids,
            company=env.company,
            allowed_company_ids=sorted(
                set(env.context.get("allowed_company_ids") or authorized_companies)
                & authorized_companies
            ),
        )
        # Qualification is the common upstream fact for capabilities, navigation,
        # scenes and the landing route. Produce it once before those consumers.
        effective_delivery = EffectiveDeliveryService(env).resolve(
            params,
            request_context=request_context,
        )
        from odoo.addons.smart_core.delivery.runtime_route_authority import (
            EFFECTIVE_ROUTE_AUTHORITY_FACT,
        )
        request_context.resolve(
            EFFECTIVE_ROUTE_AUTHORITY_FACT,
            lambda: effective_delivery.route_authority,
        )

        try:
            env["sc.product.policy"]._remember_startup_route_authority(effective_delivery)
        except Exception:
            _logger.debug("Could not reuse startup route authority in this worker", exc_info=True)

        # -------- 2) 导航（消费唯一有效交付导航 + 指纹）--------
        effective_nav = effective_delivery.payload.get("nav")
        if not isinstance(effective_nav, list):
            raise RuntimeError("effective_delivery_navigation_required")
        effective_role = effective_delivery.role_surface
        nav_data = {
            "nav": effective_nav,
            "defaultRoute": SystemInitPayloadBuilder._normalize_default_route({
                "scene_key": effective_role.get("landing_scene_key"),
                "route": effective_role.get("landing_path"),
                "menu_id": effective_role.get("landing_menu_id"),
                "reason": "effective_delivery",
            }),
            "feature_flags": {"ai_enabled": True},
        }
        nav_versions = {}
        stage_ts = _mark("build_nav", stage_ts)

        nav_tree_raw = nav_data.get("nav") or []
        nav_tree = NavTreeCleaner().clean(nav_tree_raw)
        nav_adapter = OdooNavAdapter()
        nav_adapter.enrich(env, nav_tree, request_context=request_context)
        nav_fp = stable_fingerprint({"scene": scene, "nav": nav_tree})
        if nav_versions and nav_versions.get("root_filtered_fallback"):
            _logger.warning(
                "NAV_ROOT_FILTERED_FALLBACK_USED uid=%s root_xmlid=%s trace=%s",
                env.uid,
                params.get("root_xmlid"),
                self.trace_id if hasattr(self, "trace_id") else None,
            )

        default_home_action = (
            params.get("home_action_id")
            or nav_data.get("default_home_action")
            or None
        )

        # -------- 2.5) 可用意图（最小启动集合 + 独立目录引用）--------
        intents_all, intents_meta_all = IntentSurfaceBuilder().collect(env, user)
        intents = _build_minimal_intent_surface(intents_all, intents_meta_all)
        stage_ts = _mark("collect_intents", stage_ts)

        # -------- 3/4) 首页契约 + 可选预取（仅 etag，不回传整包契约）--------
        home_contract = None
        preload_items = []
        etags = {}
        parts_version = {}
        if build_mode in {SystemInitPayloadBuilder.BUILD_MODE_PRELOAD, SystemInitPayloadBuilder.BUILD_MODE_DEBUG}:
            preload_builder = SystemInitPreloadBuilder()
            home_contract, preload_items, etags, parts_version = preload_builder.build(
                env=env,
                su_env=su_env,
                params=params,
                default_home_action=default_home_action,
                contract_service=cs,
            )
        stage_ts = _mark("build_preload_refs", stage_ts)

        prepare_runtime_context_ts = time.perf_counter()

        capabilities_raw, capability_load_timings_ms = _load_capabilities_for_user_with_timings(
            env,
            user,
            published_authority=effective_delivery.route_authority,
            request_context=request_context,
        )
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "load_capabilities_for_user",
            prepare_runtime_context_ts,
        )
        if capability_load_timings_ms:
            startup_subtimings_ms["capability_load"] = dict(capability_load_timings_ms)
        capabilities = normalize_capabilities(capabilities_raw)
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "normalize_capabilities",
            prepare_runtime_context_ts,
        )
        feature_flags = resolve_system_feature_flags(
            nav_data.get("feature_flags") or {"ai_enabled": True},
            platform_feature_flags_for_user_readonly(env, user),
        )

        # -------- 5) 汇总返回（统一蛇形命名 + 导航指纹 + 动态意图）--------
        data = SystemInitPayloadBuilder.build_base(
            user_dict=user_dict,
            nav_tree=nav_tree,
            nav_meta={
                "fingerprint": nav_fp,
                **(nav_versions or {}),
                "debug_params_keys": sorted(list(params.keys())) if isinstance(params, dict) else [],
                "debug_root_xmlid": params.get("root_xmlid") if isinstance(params, dict) else None,
            },
            default_route=nav_data.get("defaultRoute") or {"menu_id": None},
            intents=intents,
            feature_flags=feature_flags,
            capabilities=capabilities,
            scene_channel=scene_channel,
            channel_selector=channel_selector,
            channel_source_ref=channel_source_ref,
            contract_mode=contract_mode,
            contract_version=CONTRACT_VERSION,
        )
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "build_base_call",
            prepare_runtime_context_ts,
        )
        # Keep explicit contract_mode mapping in handler for governance coverage guard.
        data.update({"contract_mode": contract_mode})
        scene_diagnostics = {
            **SceneDiagnosticsBuilder.initial(
                data,
                rollback_active=rollback_active,
                channel_selector=channel_selector,
                channel_source_ref=channel_source_ref,
            ),
        }
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "initialize_scene_diagnostics",
            prepare_runtime_context_ts,
        )
        components = SystemInitComponentsFactory.create()
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "create_components",
            prepare_runtime_context_ts,
        )
        scene_normalizer = components["scene_normalizer"]
        scene_drift_engine = components["scene_drift_engine"]
        auto_degrade_engine = components["auto_degrade_engine"]
        capability_surface_engine = components["capability_surface_engine"]
        contract_assembler = components["contract_assembler"]
        scene_normalizer.append_act_url_deprecations(nav_tree, scene_diagnostics["normalize_warnings"])
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "append_act_url_deprecations",
            prepare_runtime_context_ts,
        )
        if build_mode in {SystemInitPayloadBuilder.BUILD_MODE_PRELOAD, SystemInitPayloadBuilder.BUILD_MODE_DEBUG}:
            SystemInitPayloadBuilder.attach_preload(data, home_contract, etags, preload_items)
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "attach_preload_when_enabled",
            prepare_runtime_context_ts,
        )

        SystemInitPayloadBuilder.attach_platform_company_access_facts(data, env, user)
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "attach_platform_company_access_facts",
            prepare_runtime_context_ts,
        )

        # 扩展模块 facts contribution（平台 merge owner）
        apply_extension_fact_contributions(
            data, env, user,
            context=SystemInitPayloadBuilder.extension_fact_context(
                params, build_mode=build_mode, include_workspace_home=include_workspace_home,
            ),
        )
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "apply_extension_fact_contributions",
            prepare_runtime_context_ts,
        )
        merge_extension_facts(data, include_workspace_collections=False)
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "merge_extension_facts",
            prepare_runtime_context_ts,
        )
        data["scene_validation_recovery_strategy"] = _load_scene_validation_recovery_strategy(env, params, data)
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "load_scene_validation_recovery_strategy",
            prepare_runtime_context_ts,
        )
        data["scene_action_surface_strategy"] = _load_scene_action_surface_strategy(env, params, data)
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "load_scene_action_surface_strategy",
            prepare_runtime_context_ts,
        )
        data["scene_action_surface_strategy"] = _normalize_scene_action_surface_strategy(
            dict(
                action_surface_strategy=data.get("scene_action_surface_strategy")
            ).get("action_surface_strategy")
        )
        prepare_runtime_context_ts = _mark_substage(
            "prepare_runtime_context",
            "normalize_scene_action_surface_strategy",
            prepare_runtime_context_ts,
        )
        stage_ts = _mark("prepare_runtime_context", stage_ts)

        runtime_ctx = SystemInitRuntimeContext(
            env=env,
            user=user,
            params=params,
            data=data,
            nav_tree=nav_tree,
            scene_channel=scene_channel,
            rollback_active=rollback_active,
            published_authority=effective_delivery.route_authority,
            trace_id=trace_id,
            diagnostics_collector=diagnostics_collector,
            scene_diagnostics=scene_diagnostics,
            load_scene_contract_fn=_load_scene_contract,
            load_scenes_fallback_fn=_load_scenes_from_db_or_fallback,
            merge_missing_scenes_fn=_merge_missing_scenes_from_registry,
            append_resolve_error_fn=drift_append_resolve_error,
            request_context=request_context,
        )
        scene_runtime_orchestrator = SceneRuntimeOrchestrator(logger=_logger)
        runtime_ctx = scene_runtime_orchestrator.execute(
            runtime_ctx=runtime_ctx,
            scene_normalizer=scene_normalizer,
            scene_drift_engine=scene_drift_engine,
            auto_degrade_engine=auto_degrade_engine,
        )
        data = runtime_ctx.data
        scene_channel = runtime_ctx.scene_channel
        rollback_active = runtime_ctx.rollback_active
        scene_diagnostics = runtime_ctx.scene_diagnostics
        extension_context = dict(env.context or {})
        if isinstance(self.context, dict):
            extension_context.update(self.context)
        extension_env = api.Environment(env.cr, env.uid, extension_context)
        run_extension_hooks(extension_env, "smart_core_extend_system_init", data, extension_env, user)
        stage_ts = _mark("execute_scene_runtime", stage_ts)
        surface_ctx = SystemInitSurfaceContext(
            data=data,
            contract_mode=contract_mode,
            scene_diagnostics=scene_diagnostics,
            capability_surface_engine=capability_surface_engine,
            identity_resolver=identity_resolver,
            user_groups_xmlids=user_groups_xmlids,
            nav_tree=nav_tree,
            scene_diagnostics_builder=SceneDiagnosticsBuilder,
            build_capability_groups_fn=provider_build_capability_groups,
            apply_contract_governance_fn=apply_contract_governance,
        )
        data, scene_diagnostics = SystemInitSurfaceBuilder.apply(surface_ctx=surface_ctx)
        data = _merge_platform_duty_capabilities(data)
        stage_ts = _mark("apply_surface", stage_ts)
        if include_workspace_home:
            data["workspace_home"] = build_workspace_home_contract(data)
        else:
            data.pop("workspace_home", None)
        data["page_contracts"] = build_page_contracts(data)
        data["contract_negotiation"] = contract_negotiation
        mirror_workspace_home_role_context(data)
        stage_ts = _mark("build_workspace_home", stage_ts)
        role_surface = data.get("role_surface") if isinstance(data, dict) else {}
        role_surface = effective_delivery.role_surface
        data["nav"] = effective_delivery.payload["nav"]
        data["role_surface"] = role_surface
        data["default_route"] = SystemInitPayloadBuilder._normalize_default_route({
            "scene_key": role_surface["landing_scene_key"],
            "route": role_surface["landing_path"],
            "menu_id": role_surface.get("landing_menu_id"),
            "reason": "effective_delivery",
        })
        delivery_identity = effective_delivery.identity
        platform_minimum_surface_mode = _is_platform_minimum_surface_mode(env, delivery_identity=delivery_identity)
        scene_runtime_surface_ctx = SystemInitSceneRuntimeSurfaceContext(
            env=env,
            params=params,
            data=data,
            role_surface=role_surface if isinstance(role_surface, dict) else {},
            contract_mode=contract_mode,
            scene_channel=scene_channel,
            nav_tree=nav_tree,
            platform_minimum_surface_mode=platform_minimum_surface_mode,
            effective_scene_internal_actions=effective_delivery.payload["scene_internal_actions"],
            build_platform_minimum_nav_contract_fn=_build_platform_minimum_nav_contract,
            resolve_delivery_policy_runtime_fn=resolve_delivery_policy_runtime,
            filter_delivery_scenes_fn=filter_delivery_scenes,
            startup_scene_subset_resolver_fn=SystemInitPayloadBuilder.resolve_startup_scene_subset,
            filter_startup_scenes_for_preload_fn=_filter_startup_scenes_for_preload,
            bind_scene_assets_fn=_bind_scene_assets,
            build_scene_ready_contract_fn=build_scene_ready_contract,
            build_scene_nav_contract_fn=build_scene_nav_contract,
            request_context=request_context,
        )
        scene_runtime_surface_result = SystemInitSceneRuntimeSurfaceBuilder.apply(surface_ctx=scene_runtime_surface_ctx)
        data = scene_runtime_surface_result["data"]
        delivery_result = scene_runtime_surface_result["delivery_result"]
        scene_nav_contract = scene_runtime_surface_result["scene_nav_contract"]
        bind_result = scene_runtime_surface_result["bind_result"]
        data["scene_ready_contract"] = (
            data.get("scene_ready_contract")
            if isinstance(data.get("scene_ready_contract"), dict)
            else {}
        )
        nav_meta = data.get("nav_meta") if isinstance(data.get("nav_meta"), dict) else {}
        if isinstance(bind_result, dict):
            nav_meta["ui_base_contract_asset_scene_count"] = int(bind_result.get("asset_scene_count") or 0)
            nav_meta["ui_base_contract_bound_scene_count"] = int(bind_result.get("bound_scene_count") or 0)
            nav_meta["ui_base_contract_missing_scene_count"] = int(bind_result.get("missing_scene_count") or 0)
        else:
            nav_meta.setdefault("ui_base_contract_asset_scene_count", 0)
            nav_meta.setdefault("ui_base_contract_bound_scene_count", 0)
            nav_meta.setdefault("ui_base_contract_missing_scene_count", 0)
        data["nav_meta"] = nav_meta
        stage_ts = _mark("build_scene_runtime_surface", stage_ts)
        delivery_engine = DeliveryEngine(env)
        delivery_edition_key = str(delivery_identity.get("edition_key") or "standard").strip() or "standard"
        requested_product_key = str(delivery_identity.get("product_key") or "").strip()
        requested_base_product_key = str(delivery_identity.get("base_product_key") or "").strip()
        delivery_payload = effective_delivery.payload
        role_surface = effective_delivery.role_surface
        release_snapshot_service = EditionReleaseSnapshotService(env)
        release_audit_service = ReleaseAuditTrailService(env)
        edition_diagnostics = (
            delivery_payload.get("product_policy", {}).get("edition_diagnostics")
            if isinstance(delivery_payload.get("product_policy"), dict)
            else {}
        )
        effective_base_product_key = str(delivery_payload.get("base_product_key") or requested_base_product_key).strip() or requested_base_product_key
        effective_edition_key = str(delivery_payload.get("edition_key") or "standard").strip() or "standard"
        effective_product_key = str(delivery_payload.get("product_key") or f"{effective_base_product_key}.{effective_edition_key}").strip()
        release_gate = effective_delivery.release_gate
        delivery_nav, user_menu_config_meta = _apply_constrained_user_menu_config_to_released_nav(
            env, delivery_payload.get("nav") or [],
        )
        # Overlays are display preferences. The shared authority remains intact;
        # an overlay cannot introduce a new executable target.
        delivery_payload["nav"] = delivery_nav
        delivery_payload.setdefault("meta", {})["user_menu_config"] = user_menu_config_meta
        released_snapshot_lineage = release_snapshot_service.resolve_active_snapshot_lineage(product_key=effective_product_key)
        release_audit_trail_summary = release_audit_service.build_runtime_summary(product_key=effective_product_key)
        runtime_diagnostics = dict(edition_diagnostics) if isinstance(edition_diagnostics, dict) else {}
        runtime_diagnostics["platform_release_gate"] = (
            delivery_payload.get("meta", {}).get("platform_release_gate")
            if isinstance(delivery_payload.get("meta"), dict)
            else {}
        )
        if released_snapshot_lineage:
            runtime_diagnostics["released_snapshot_lineage"] = released_snapshot_lineage
            meta = delivery_payload.get("meta")
            if not isinstance(meta, dict):
                meta = {}
                delivery_payload["meta"] = meta
            meta["released_snapshot_lineage"] = released_snapshot_lineage
        if release_audit_trail_summary:
            runtime_diagnostics["release_audit_trail_summary"] = release_audit_trail_summary
            meta = delivery_payload.get("meta")
            if not isinstance(meta, dict):
                meta = {}
                delivery_payload["meta"] = meta
            meta["release_audit_trail_summary"] = release_audit_trail_summary
        data["edition_runtime"] = {
            "contract_version": "2.0.0",
            "schema_version": "2.0.0",
            "requested": {
                "product_key": requested_product_key,
                "base_product_key": requested_base_product_key,
                "edition_key": delivery_edition_key,
                "identity_source": str(delivery_identity.get("source") or ""),
            },
            "effective": {
                "product_key": effective_product_key,
                "base_product_key": effective_base_product_key,
                "edition_key": effective_edition_key,
            },
            "diagnostics": runtime_diagnostics,
        }
        delivery_nav = delivery_payload.get("nav") if isinstance(delivery_payload.get("nav"), list) else []
        if delivery_nav and not platform_minimum_surface_mode:
            delivery_nav, user_data_acceptance_meta = _filter_nav_for_user_data_acceptance_only(env, delivery_nav)
            if not user_data_acceptance_meta.get("applied"):
                user_data_acceptance_meta = {
                    "applied": False,
                    "projected": False,
                    "reason": "delivery_engine_product_navigation_authority",
                }
            else:
                source_menu_group_labels_to_hide = _string_set(
                    _resolve_user_acceptance_nav_contract(env).get("source_menu_group_labels_to_hide")
                )
                delivery_nav = _remove_nav_groups_by_label(delivery_nav, source_menu_group_labels_to_hide)
                user_data_acceptance_meta["source_user_check_menu_hidden"] = bool(source_menu_group_labels_to_hide)
            formal_product_menu_meta = {
                "applied": False,
                "reason": "delivery_engine_released_by_product_policy",
            }
            delivery_meta = delivery_payload.get("meta") if isinstance(delivery_payload.get("meta"), dict) else {}
            delivery_user_menu_config_meta = (
                delivery_meta.get("user_menu_config")
                if isinstance(delivery_meta.get("user_menu_config"), dict)
                else {
                    "applied": False,
                    "reason": "not_reported_by_delivery_pre_filter",
                }
            )
            delivery_meta["user_data_acceptance_only"] = user_data_acceptance_meta
            delivery_meta["formal_product_menu_policy"] = formal_product_menu_meta
            delivery_meta["user_menu_config"] = delivery_user_menu_config_meta
            delivery_meta["system_init_nav_boundary"] = {
                "authority": "navigation",
                "semantic_post_processing": False,
                "allowed_runtime_filters": [
                    "platform_release_gate",
                    "explicit_user_data_acceptance_only",
                    "explicit_user_menu_config_overlay",
                ],
            }
            delivery_payload["meta"] = delivery_meta
            delivery_payload["nav"] = delivery_nav
            data["nav"] = delivery_nav
            nav_meta = data.get("nav_meta") if isinstance(data.get("nav_meta"), dict) else {}
            nav_meta["nav_source"] = "navigation"
            nav_meta["platform_release_gate"] = (
                delivery_payload.get("meta", {}).get("platform_release_gate")
                if isinstance(delivery_payload.get("meta"), dict)
                else {}
            )
            nav_meta["user_data_acceptance_only"] = user_data_acceptance_meta
            nav_meta["formal_product_menu_policy"] = formal_product_menu_meta
            nav_meta["user_menu_config"] = delivery_user_menu_config_meta
            nav_meta["system_init_nav_boundary"] = {
                "authority": "navigation",
                "semantic_post_processing": False,
            }
            data["nav_meta"] = nav_meta

        default_route_payload = data.get("default_route") if isinstance(data.get("default_route"), dict) else {}
        landing_scene_key = str(default_route_payload.get("scene_key") or "").strip()
        if not landing_scene_key and isinstance(role_surface, dict):
            landing_scene_key = str(role_surface.get("landing_scene_key") or "").strip()
        if not landing_scene_key:
            landing_scene_key = "workspace.home"
        data["workspace_home_ref"] = {
            "intent": "ui.contract",
            "scene_key": landing_scene_key,
            "loaded": bool(include_workspace_home),
        }
        data["intent_catalog_ref"] = {
            "intent": "meta.intent_catalog",
            "loaded": False,
            "count": len(intents_all or []),
        }

        if build_mode == SystemInitPayloadBuilder.BUILD_MODE_DEBUG:
            data["scene_governance"] = build_scene_governance_payload(
                data=data,
                scene_diagnostics=scene_diagnostics,
                delivery_meta=delivery_result.get("meta") if isinstance(delivery_result, dict) else {},
                nav_contract_meta=scene_nav_contract.get("meta") if isinstance(scene_nav_contract, dict) else {},
                asset_queue_metrics=get_queue_metrics(env),
            )
        else:
            data.pop("scene_governance", None)
        data = _strip_ui_base_contract_for_frontend(data)
        snapshot_ext = (
            data.get("ext_facts")
            if isinstance(data.get("ext_facts"), dict)
            else {}
        )
        role_entries = []
        home_blocks = []
        for module_facts in snapshot_ext.values():
            if not isinstance(module_facts, dict):
                continue
            candidate = module_facts.get("role_entries")
            if isinstance(candidate, list) and candidate:
                role_entries = candidate
            block_candidate = module_facts.get("home_blocks")
            if isinstance(block_candidate, list) and block_candidate:
                home_blocks = block_candidate
        if isinstance(role_entries, list) and role_entries:
            data["role_entries"] = role_entries
        if isinstance(home_blocks, list) and home_blocks:
            data["home_blocks"] = home_blocks
        startup_inspect = {}
        if build_mode == SystemInitPayloadBuilder.BUILD_MODE_DEBUG:
            startup_inspect = {
                "nav_meta": data.get("nav_meta") if isinstance(data.get("nav_meta"), dict) else {},
                "delivery_policy": delivery_result.get("meta") if isinstance(delivery_result, dict) else {},
                "scene_nav_meta": scene_nav_contract.get("meta") if isinstance(scene_nav_contract, dict) else {},
                "scene_governance": data.get("scene_governance") if isinstance(data.get("scene_governance"), dict) else {},
                "asset_binding": bind_result if isinstance(bind_result, dict) else {},
                "scene_diagnostics": scene_diagnostics if isinstance(scene_diagnostics, dict) else {},
            }
        if contract_mode == "hud" and isinstance(scene_diagnostics, dict):
            data["scene_diagnostics"] = scene_diagnostics
        data = SystemInitPayloadBuilder.build_startup_surface(
            data,
            params=params,
            build_mode=build_mode,
            inspect_payload=startup_inspect,
        )
        data["nav"] = delivery_payload.get("nav") or []
        SystemInitPayloadBuilder.attach_product_identity(data)
        try:
            data = apply_dictionary_startup_data(env, data)
        except Exception:
            pass
        data = _normalize_access_suggested_action(data)
        data["record_context"] = build_record_context_contract(env, params)
        _compiled_navigation = (
            delivery_payload.get("navigation")
            if isinstance(delivery_payload.get("navigation"), dict)
            else {}
        )
        _compiled_nav = _compiled_navigation.get("nav")
        if not isinstance(_compiled_nav, list):
            raise RuntimeError("canonical navigation is unavailable")
        _scene_shells = (
            delivery_payload.get("scene_shells")
            if isinstance(delivery_payload.get("scene_shells"), list)
            else []
        )
        data["nav"] = _compiled_nav
        data["navigation"] = _compiled_navigation
        data["scene_ready_contract"] = SceneShellCompiler.merge_scene_ready_contract(
            data.get("scene_ready_contract"),
            _scene_shells,
        )
        _consumer_nav, _consumer_scene_ready = SceneShellCompiler.normalize_consumer_target_carriers(
            data["nav"],
            data["scene_ready_contract"],
        )
        data["nav"] = _consumer_nav
        if isinstance(data["navigation"], dict):
            data["navigation"]["nav"] = _consumer_nav
        data["scene_ready_contract"] = _consumer_scene_ready
        for _removed_navigation_carrier in (
            "nav",
            "nav_role_surface",
            "nav_legacy",
            "release_navigation_v1",
            "delivery_engine",
            "route_authority",
        ):
            data.pop(_removed_navigation_carrier, None)
        data["contract_mode"] = contract_mode
        data = SystemInitPayloadBuilder.project_user_response_surface(
            data,
            contract_mode=contract_mode,
        )
        if contract_mode == "user":
            data.pop("scene_diagnostics", None)
            data.pop("diagnostic", None)
            data.pop("scene_channel_selector", None)
            data.pop("scene_channel_source_ref", None)
        stage_ts = _mark("finalize_startup_surface", stage_ts)

        # 分部 etag：加入导航
        etags["nav"] = nav_fp

        elapsed_ms = int((time.time() - ts0) * 1000)
        startup_profile = {
            "build_mode": build_mode,
            "timings_ms": startup_timings_ms,
            "subtimings_ms": startup_subtimings_ms,
            "total_ms": int((time.perf_counter() - perf0) * 1000),
            "response_key_count": len(data.keys()) if isinstance(data, dict) else 0,
        }
        scene_trace_meta, meta_with_etag = SystemInitResponseMetaBuilder.build(
            contract_assembler=contract_assembler,
            data=data,
            scene_diagnostics=scene_diagnostics,
            elapsed_ms=elapsed_ms,
            nav_versions=format_versions(nav_versions),
            parts_version=parts_version,
            etags=etags,
            intent_type=self.INTENT_TYPE,
            contract_version=CONTRACT_VERSION,
            api_version=API_VERSION,
            contract_mode=contract_mode,
            nav_fp=nav_fp,
            startup_profile=startup_profile,
        )
        meta_with_etag = dict(meta_with_etag or {})
        meta_with_etag.setdefault("source_kind", self.SOURCE_KIND)
        meta_with_etag.setdefault("source_authorities", list(self.SOURCE_AUTHORITIES))
        if contract_mode == "hud":
            hud_trace = data.get("hud") if isinstance(data.get("hud"), dict) else {}
            for trace_key in ("scene_source", "scene_contract_ref", "channel_selector", "channel_source_ref"):
                trace_value = scene_trace_meta.get(trace_key)
                if str(trace_value or "").strip():
                    hud_trace[trace_key] = trace_value
            governance_payload = scene_trace_meta.get("governance")
            if isinstance(governance_payload, dict):
                hud_trace["governance"] = governance_payload
            data["hud"] = hud_trace
            if isinstance(scene_diagnostics, dict):
                data["scene_diagnostics"] = scene_diagnostics
        require_valid_system_init_data(
            data,
            contract_mode=contract_mode,
            build_mode=build_mode,
            include_workspace_home=include_workspace_home,
        )
        _ = scene_trace_meta
        _ = diag_enabled
        _ = diagnostic_info

        return IntentExecutionResult(
            ok=True,
            status="success",
            data=data,
            meta=meta_with_etag,
        )
