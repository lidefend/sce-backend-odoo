# -*- coding: utf-8 -*-
from __future__ import annotations

from copy import deepcopy
from typing import Any

from odoo.addons.smart_core.core.source_authority import build_source_authority_contract
from odoo.addons.smart_core.utils.extension_hooks import call_extension_hook_first

from .release_approval_policy_service import ReleaseApprovalPolicyService
from .release_audit_trail_service import ReleaseAuditTrailService
from .release_operator_contract_versions import (
    RELEASE_OPERATOR_READ_MODEL_CONTRACT_VERSION,
    RELEASE_OPERATOR_WRITE_MODEL_CONTRACT_VERSION,
)
from .platform_catalog_action_contract import add_catalog_entry_action_contract
from .platform_capability_explorer import access_layer_assessment
from .platform_management_action_contract import configured_management_action
from .product_scene_composition import canonical_sha256, compose_product_policy
from .product_identity import (
    LEGACY_DEFAULT_BASE_PRODUCT_KEY,
    default_operator_product_keys,
    resolve_product_identity,
    source_authority_contract as product_identity_source_authority_contract,
)


def _text(value: Any) -> str:
    return str(value or "").strip()


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _signed_int(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError):
        return int(default)


PAGE_CONTROL_DEFINITION = [
    {"key": "included", "label": "是否纳入产品", "meaning": "决定该用户菜单页面是否进入当前产品发布包。"},
    {"key": "release_state", "label": "发布阶段", "meaning": "released 面向正式用户；preview 仅预览；hidden/retired 不进入有效发布范围。"},
    {"key": "access_level", "label": "可见范围", "meaning": "public 全部授权用户；internal 内部；role_restricted 后续按角色策略限制。"},
    {"key": "source_identity", "label": "来源证据", "meaning": "记录真实 ir.ui.menu、action、res_model 与源数据库，保证平台管控对象与用户入口一致。"},
]

BUSINESS_SCENE_COMPOSITION_MANAGEMENT_VERSION = (
    "business_scene_composition_management.v1"
)
SCENARIO_INTENT_LABELS = {
    "handle": "办理",
    "view": "查看",
    "approve": "审批",
    "report": "报表",
    "master_data": "基础信息维护",
}


def _project_business_scene_composition(
    composition: dict[str, Any] | None,
    *,
    status: str,
    identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    status_labels = {
        "draft": "当前维护草稿",
        "candidate": "冻结候选",
        "active": "当前生效版本",
        "not_frozen": "尚未冻结候选",
        "no_active_release": "尚无生效版本",
    }
    if composition is None:
        return {
            "contract_version": BUSINESS_SCENE_COMPOSITION_MANAGEMENT_VERSION,
            "status": status,
            "status_label": status_labels.get(status, status),
            "available": False,
            "reason_code": (
                "BUSINESS_SCENE_COMPOSITION_NOT_FROZEN"
                if status == "not_frozen"
                else "BUSINESS_SCENE_COMPOSITION_NO_ACTIVE_RELEASE"
            ),
            "identity": dict(identity or {}),
            "source_db": "",
            "runtime_scope": "",
            "scenario_count": 0,
            "entry_count": 0,
            "empty": False,
            "digest": "",
            "scenarios": [],
        }
    payload = dict(composition)
    scenarios = []
    entry_count = 0
    for scenario in sorted(
        [row for row in _list(payload.get("scenarios")) if isinstance(row, dict)],
        key=lambda row: (
            int(row.get("sequence") or 0),
            _text(row.get("key")),
        ),
    ):
        entries = []
        for binding in sorted(
            [
                row
                for row in _list(scenario.get("bindings"))
                if isinstance(row, dict)
            ],
            key=lambda row: (
                int(row.get("sequence") or 0),
                _text(row.get("intent")),
                _text(row.get("menu_key")),
                int(row.get("entry_id") or 0),
            ),
        ):
            intent = _text(binding.get("intent"))
            entries.append(
                {
                    "entry_id": int(binding.get("entry_id") or 0),
                    "menu_key": _text(binding.get("menu_key")),
                    "menu_id": int(binding.get("menu_id") or 0),
                    "intent": intent,
                    "intent_label": SCENARIO_INTENT_LABELS.get(intent, intent),
                    "sequence": int(binding.get("sequence") or 0),
                    "center_key": _text(binding.get("center_key")),
                    "center_name": _text(binding.get("center_name")),
                    "center_sequence": _signed_int(
                        binding.get("center_sequence"),
                        10,
                    ),
                    "source_db": _text(binding.get("source_db")),
                }
            )
        entry_count += len(entries)
        scenarios.append(
            {
                "key": _text(scenario.get("key")),
                "name": _text(scenario.get("name"))
                or _text(scenario.get("key")),
                "active": bool(scenario.get("active", True)),
                "sequence": int(scenario.get("sequence") or 0),
                "source_db": _text(
                    scenario.get("source_db") or payload.get("source_db")
                ),
                "entries": entries,
            }
        )
    scenario_count = len(scenarios)
    return {
        "contract_version": BUSINESS_SCENE_COMPOSITION_MANAGEMENT_VERSION,
        "status": status,
        "status_label": status_labels.get(status, status),
        "available": True,
        "reason_code": (
            "BUSINESS_SCENE_COMPOSITION_EMPTY"
            if scenario_count == 0
            else "BUSINESS_SCENE_COMPOSITION_AVAILABLE"
        ),
        "identity": dict(identity or {}),
        "schema": _text(payload.get("schema")),
        "source_db": _text(payload.get("source_db")),
        "runtime_scope": _text(payload.get("runtime_scope")),
        "scenario_count": scenario_count,
        "entry_count": entry_count,
        "empty": scenario_count == 0,
        "digest": canonical_sha256(payload),
        "scenarios": scenarios,
    }


def _business_scene_composition_diff(
    left: dict[str, Any],
    right: dict[str, Any],
) -> dict[str, Any]:
    if not left.get("available") or not right.get("available"):
        return {
            "state": "unavailable",
            "changed_scenario_keys": [],
            "changed_entry_keys": [],
            "change_count": 0,
        }
    left_scenarios = {
        row["key"]: row for row in _list(left.get("scenarios")) if isinstance(row, dict)
    }
    right_scenarios = {
        row["key"]: row for row in _list(right.get("scenarios")) if isinstance(row, dict)
    }
    changed_scenarios = []
    changed_entries = []
    for key in sorted(set(left_scenarios) | set(right_scenarios)):
        before = left_scenarios.get(key) or {}
        after = right_scenarios.get(key) or {}
        if before != after:
            changed_scenarios.append(key)
        before_entries = {
            (_text(row.get("menu_key")), _text(row.get("intent")), int(row.get("sequence") or 0)): row
            for row in _list(before.get("entries"))
            if isinstance(row, dict)
        }
        after_entries = {
            (_text(row.get("menu_key")), _text(row.get("intent")), int(row.get("sequence") or 0)): row
            for row in _list(after.get("entries"))
            if isinstance(row, dict)
        }
        for entry_key in sorted(set(before_entries) | set(after_entries)):
            if before_entries.get(entry_key) != after_entries.get(entry_key):
                changed_entries.append(f"{key}:{entry_key[0]}:{entry_key[1]}")
    changed = bool(changed_scenarios or changed_entries)
    return {
        "state": "changed" if changed else "identical",
        "changed_scenario_keys": changed_scenarios,
        "changed_entry_keys": changed_entries,
        "change_count": len(changed_scenarios) + len(changed_entries),
    }


class ReleaseOperatorReadModelService:
    SOURCE_KIND = "release_operator_read_model_projection"
    SOURCE_AUTHORITIES = ("release_audit_trail_projection", "release_approval_policy_projection", "delivery_product_identity_resolver")
    NO_BUSINESS_FACT_AUTHORITY = True
    DEFAULT_EDITIONS = ("standard", "preview")

    def __init__(self, env):
        self.env = env
        self.audit_service = ReleaseAuditTrailService(env)
        self.approval_policy_service = ReleaseApprovalPolicyService(env)

    @classmethod
    def source_authority_contract(cls) -> dict[str, Any]:
        return build_source_authority_contract(
            kind=cls.SOURCE_KIND,
            authorities=cls.SOURCE_AUTHORITIES,
            no_business_fact_authority=cls.NO_BUSINESS_FACT_AUTHORITY,
            runtime_carrier="release_operator_surface",
        )

    def _default_base_product_key(self) -> tuple[str, str]:
        try:
            raw = self.env["ir.config_parameter"].sudo().get_param("smart_core.release_operator.default_base_product_key", "")
        except Exception:
            raw = ""
        configured = _text(raw)
        if configured:
            return configured, "config"
        return LEGACY_DEFAULT_BASE_PRODUCT_KEY, "platform_default"

    def _resolve_product_key(self, product_key: str = "") -> str:
        requested = _text(product_key)
        if requested:
            return resolve_product_identity(product_key=requested).get("product_key") or requested
        default_base, _source = self._default_base_product_key()
        return default_operator_product_keys(base_product_key=default_base)[0]

    def _resolve_identity(self, product_key: str = "") -> dict[str, str]:
        resolved = self._resolve_product_key(product_key=product_key)
        identity = resolve_product_identity(product_key=resolved)
        requested = _text(product_key)
        default_base, default_source = self._default_base_product_key()
        identity["requested_product_key"] = requested
        identity["default_base_product_key"] = default_base
        identity["default_base_source"] = "request" if requested else default_source
        identity["source_authority"] = product_identity_source_authority_contract()
        return identity

    def _actor_scope(self, role_context: dict[str, Any]) -> dict[str, Any]:
        user = self.env.user
        try:
            from odoo.addons.smart_core.security.platform_admin import (
                user_is_platform_control_admin,
            )

            platform_admin = bool(user_is_platform_control_admin(user))
        except Exception:
            platform_admin = False
        return {
            "user_id": int(getattr(user, "id", 0) or 0),
            "login": _text(getattr(user, "login", "")),
            "name": _text(getattr(user, "name", "")),
            "operator_kind": "platform_admin" if platform_admin else "authorized_release_operator",
            "platform_admin": platform_admin,
            "roles": list(role_context.get("actor_role_codes") or []),
            "role_source": _text(role_context.get("role_source")),
            "source_authority": role_context.get("source_authority") or {},
        }

    @staticmethod
    def _product_target_scope(identity: dict[str, Any]) -> dict[str, Any]:
        product_key = _text(identity.get("product_key"))
        return {
            "kind": "product_release",
            "scope_key": product_key,
            "product_key": product_key,
            "base_product_key": _text(identity.get("base_product_key")),
            "edition_key": _text(identity.get("edition_key")),
            "company_ids": [],
            "target_role_codes": [],
            "is_global_product_release": True,
            "meaning": "applies to all authorized enterprises consuming this product version",
            "source": "release_operator_product_identity",
        }

    @staticmethod
    def _decorate_operator_action(
        action: dict[str, Any],
        *,
        actor: dict[str, Any],
        target_scope: dict[str, Any],
        operation_object: dict[str, Any],
        confirm_required: bool | None = None,
    ) -> dict[str, Any]:
        result = dict(action)
        enabled = bool(result.get("enabled"))
        reason_code = _text(result.get("reason_code")) or ("OK" if enabled else "ACTION_BLOCKED")
        declared_confirmation = _dict(result.get("prerequisites")).get(
            "confirmation_required"
        )
        confirmation_required = (
            bool(declared_confirmation)
            if declared_confirmation is not None
            else bool(confirm_required)
        )
        result.update(
            {
                "actor": actor,
                "target_scope": target_scope,
                "operation_object": operation_object,
                "prerequisites": {
                    "satisfied": enabled,
                    "reason_code": reason_code,
                    "confirmation_required": confirmation_required,
                    "confirmation_source": (
                        "platform_action_definition"
                        if declared_confirmation is not None
                        else "dynamic_state"
                        if confirm_required is not None
                        else "none"
                    ),
                },
                "readback": {
                    "source": "release.operator.surface",
                    "mode": "authoritative_after_write",
                    "fields": list(
                        result.get("readback_fields")
                        or [
                            "current_release_state.active_snapshot",
                            "release_pipeline.change_summary",
                            "available_actions.rollback",
                        ]
                    ),
                },
            }
        )
        return result

    def _products(self, current_product_key: str) -> list[dict[str, Any]]:
        rows = []
        current_identity = self._resolve_identity(product_key=current_product_key)
        base_keys: list[str] = []
        configured_bases = self._configured_product_base_keys()
        for base_key in [current_identity.get("base_product_key"), *configured_bases]:
            token = _text(base_key)
            if token and token not in base_keys:
                base_keys.append(token)
        for item in [key for base_key in base_keys for key in default_operator_product_keys(base_product_key=base_key)]:
            identity = resolve_product_identity(product_key=item)
            rows.append(
                {
                    "product_key": item,
                    "base_product_key": identity["base_product_key"],
                    "edition_key": identity["edition_key"],
                    "label": self._product_label(identity),
                    "selected": item == current_product_key,
                }
            )
        return rows

    def _configured_product_base_keys(self) -> list[str]:
        try:
            raw = self.env["ir.config_parameter"].sudo().get_param(
                "smart_core.release_operator.product_base_keys",
                "platform",
            )
        except Exception:
            raw = "platform"
        return [_text(item) for item in str(raw or "").split(",") if _text(item)]

    def _product_label(self, identity: dict[str, str]) -> str:
        base_label = {
            "platform": "平台内核",
            "construction": "施工管理",
        }.get(_text(identity.get("base_product_key")), _text(identity.get("base_product_key")).title())
        edition_label = "标准版" if _text(identity.get("edition_key")) == "standard" else "预览版"
        return f"{base_label}{edition_label}"

    def _build_surface_copy(self, *, product_key: str) -> dict[str, Any]:
        identity = self._resolve_identity(product_key=product_key)
        edition_key = _text(identity.get("edition_key")) or "standard"
        edition_label = "标准版" if edition_key == "standard" else "预览版"
        return {
            "eyebrow": "发布运营",
            "title": "发布控制台",
            "description": f"查看 {edition_label} 当前发布状态、候选快照、待审批动作与回滚目标。",
            "error_title": "加载失败",
            "action_retry": "重试",
            "action_refresh": "刷新",
            "section_release_state": "当前发布状态",
            "section_product_delivery_console": "产品交付控制台",
            "section_control_scope": "受控内容",
            "section_policy_control": "产品策略管控",
            "section_candidate": "可晋升候选",
            "section_pending": "待审批动作",
            "section_rollback": "回滚",
            "section_history": "发布历史",
            "hint_candidate": "仅展示当前产品下候选或已批准状态的候选快照。",
            "hint_pending_count_prefix": "当前数量：",
            "hint_rollback": "仅当当前生效快照存在可回滚目标时可执行。",
            "hint_history": "最近的发布动作与发布快照。",
            "freeze_action_label": "冻结产品候选版本",
            "sync_policy_action_label": "同步产品能力",
            "save_policy_action_label": "保存产品草案",
            "policy_state_label": "发布状态",
            "policy_access_label": "访问级别",
            "metric_controlled_menus": "受控菜单",
            "metric_controlled_pages": "受控页面",
            "metric_controlled_scenes": "绑定场景",
            "metric_controlled_capabilities": "受控能力",
            "page_control_action_enable": "启用",
            "page_control_action_disable": "停用",
            "empty_candidate": "当前没有可晋升的候选快照。",
            "empty_pending": "当前没有待审批动作。",
            "metric_current_product": "当前产品",
            "metric_active_snapshot": "当前生效快照",
            "metric_latest_action": "最近发布动作",
            "metric_approval_state": "审批状态",
            "rollback_target_label": "回滚目标",
            "rollback_action_label": "回滚产品版本",
            "history_actions_title": "发布动作",
            "history_snapshots_title": "发布快照",
            "approve_action_label": "审批并执行",
        }

    def _load_product_ext_facts(self) -> dict[str, Any]:
        from odoo.addons.smart_core.core.extension_loader import run_extension_hooks

        product: dict[str, Any] = {}
        for _module_name, payload in run_extension_hooks(
            self.env, "get_system_init_fact_contributions", self.env, self.env.user, context={},
        ):
            rows = payload if isinstance(payload, list) else [payload]
            for row in rows:
                if not isinstance(row, dict) or _text(row.get("module")) != "product":
                    continue
                facts = row.get("facts")
                if isinstance(facts, dict):
                    product.update(facts)
        return product

    def _build_product_delivery_console(
        self,
        *,
        identity: dict[str, Any],
        control_scope: dict[str, Any],
        release_pipeline: dict[str, Any],
        current_release_state: dict[str, Any],
    ) -> dict[str, Any]:
        product_facts = self._load_product_ext_facts()
        bundle = _dict(product_facts.get("bundle"))
        license_payload = _dict(product_facts.get("license"))
        profile = _dict(bundle.get("profile"))
        capabilities = [row for row in _list(bundle.get("capabilities")) if isinstance(row, dict)]
        scenes = [row for row in _list(bundle.get("scenes")) if isinstance(row, dict)]
        checks = [row for row in _list(release_pipeline.get("preflight_checks")) if isinstance(row, dict)]
        blocking_count = len([row for row in checks if _text(row.get("status")) == "fail"])
        warn_count = len([row for row in checks if _text(row.get("status")) == "warn"])
        unconfigured_count = len([row for row in checks if _text(row.get("status")) == "not_configured"])
        return {
            "product_key": identity.get("product_key") or profile.get("product_key") or "",
            "base_product_key": identity.get("base_product_key") or "",
            "edition_key": identity.get("edition_key") or "",
            "profile": profile,
            "bundle": {
                "name": bundle.get("name") or "",
                "default_dashboard": bundle.get("default_dashboard") or "",
                "recommended_roles": _list(bundle.get("recommended_roles")),
                "scene_count": len(scenes),
                "capability_count": len(capabilities),
                "scenes": scenes,
                "capabilities": capabilities,
            },
            "license": license_payload,
            "readiness": {
                "status": (
                    "blocked"
                    if blocking_count
                    else "not_configured" if unconfigured_count else "warn" if warn_count else "ready"
                ),
                "blocking_count": blocking_count,
                "warn_count": warn_count,
                "unconfigured_count": unconfigured_count,
                "controlled_page_count": int(control_scope.get("page_count") or 0),
                "released_page_count": int(control_scope.get("released_page_count") or 0),
                "candidate_snapshot_count": int(_dict(release_pipeline.get("change_summary")).get("candidate_snapshot_count") or 0),
                "active_snapshot": _dict(current_release_state.get("active_snapshot")),
            },
            "acceptance_assets": _list(profile.get("acceptance_assets")),
            "source_authority": {
                "kind": "release_operator_product_delivery_console_projection",
                "authorities": ["system_init_extension_fact_contributions", "release_operator_read_model_projection"],
                "projection_only": True,
                "no_business_fact_authority": True,
            },
        }

    def _build_control_scope(self, *, product_key: str) -> dict[str, Any]:
        rec = None
        try:
            rec = self.env["sc.product.policy"].sudo().search(
                [("product_key", "=", product_key), ("active", "=", True)],
                limit=1,
            )
        except Exception:
            rec = None
        payload = rec.to_runtime_dict() if rec else {}
        payload = compose_product_policy(self.env, payload)
        menu_groups = _list(payload.get("menu_groups"))
        scenes = _list(payload.get("scenes"))
        capabilities = _list(payload.get("capabilities"))
        scene_bindings = _dict(payload.get("scene_version_bindings"))
        business_scene_composition = _dict(
            payload.get("business_scene_composition")
        )
        business_scenarios = _list(business_scene_composition.get("scenarios"))
        menu_count = 0
        enabled_menu_count = 0
        released_page_count = 0
        preview_page_count = 0
        hidden_page_count = 0
        page_rows: list[dict[str, Any]] = []
        for group in menu_groups:
            if isinstance(group, dict):
                group_label = _text(group.get("group_label"))
                group_key = _text(group.get("group_key"))
                center_key = _text(group.get("center_key") or group_key)
                group_sequence = int(group.get("sequence") or 0)
                menus = [item for item in _list(group.get("menus")) if isinstance(item, dict)]
                menu_count += len(menus)
                for menu in menus:
                    enabled = bool(menu.get("enabled", True))
                    release_state = _text(menu.get("release_state")) or ("released" if enabled else "hidden")
                    access_level = _text(menu.get("access_level")) or _text(payload.get("access_level")) or "public"
                    is_effective = bool(enabled and release_state in {"released", "preview"})
                    if is_effective:
                        enabled_menu_count += 1
                    if release_state == "released" and enabled:
                        released_page_count += 1
                    elif release_state == "preview" and enabled:
                        preview_page_count += 1
                    else:
                        hidden_page_count += 1
                    page_rows.append(
                        {
                            "group_key": group_key,
                            "group_label": group_label,
                            "center_key": center_key,
                            "center_label": group_label,
                            "center_sequence": group_sequence,
                            "menu_key": _text(menu.get("menu_key")),
                            "page_key": _text(menu.get("page_key")) or _text(menu.get("scene_key")),
                            "page_label": _text(menu.get("page_label")) or _text(menu.get("label")),
                            "label": _text(menu.get("label")),
                            "route": _text(menu.get("route")),
                            "scene_key": _text(menu.get("scene_key")),
                            "capability_key": _text(menu.get("capability_key")),
                            "visible_menu_path": _text(menu.get("visible_menu_path")) or f"{group_label} / {_text(menu.get('label'))}",
                            "control_granularity": _text(menu.get("control_granularity")) or "menu_page",
                            "enabled": enabled,
                            "release_state": release_state,
                            "access_level": access_level,
                            "policy_note": _text(menu.get("policy_note")),
                            "control_object": _text(menu.get("control_object")) or "用户可见菜单页面",
                            "source_kind": _text(menu.get("source_kind")) or "ir.ui.menu",
                            "menu_id": int(menu.get("menu_id") or 0),
                            "menu_xmlid": _text(menu.get("menu_xmlid")),
                            "action_id": int(menu.get("action_id") or 0),
                            "action_model": _text(menu.get("action_model")),
                            "res_model": _text(menu.get("res_model")),
                        }
                    )
        enabled_scene_count = len([scene for scene in scenes if isinstance(scene, dict) and bool(scene.get("enabled", True))])
        enabled_capability_count = len([cap for cap in capabilities if isinstance(cap, dict) and bool(cap.get("enabled", True))])
        return {
            "product_key": product_key,
            "policy_id": int(payload.get("id") or 0),
            "policy_state": _text(payload.get("state")),
            "access_level": _text(payload.get("access_level")),
            "allowed_role_codes": _list(payload.get("allowed_role_codes")),
            "version": _text(payload.get("version")) or "v1",
            "menu_group_count": len(menu_groups),
            "menu_count": enabled_menu_count,
            "page_count": enabled_menu_count,
            "total_menu_count": menu_count,
            "total_page_count": menu_count,
            "released_page_count": released_page_count,
            "preview_page_count": preview_page_count,
            "hidden_page_count": hidden_page_count,
            "scene_count": enabled_scene_count,
            "business_scenario_count": len(business_scenarios),
            "capability_count": enabled_capability_count,
            "scene_binding_count": len(scene_bindings),
            "menu_groups": menu_groups,
            "centers": [
                {
                    "center_key": _text(
                        group.get("center_key") or group.get("group_key")
                    ),
                    "label": _text(
                        group.get("group_label") or group.get("label")
                    ),
                    "sequence": int(group.get("sequence") or 0),
                    "entry_count": len(_list(group.get("menus"))),
                }
                for group in menu_groups
                if isinstance(group, dict)
            ],
            "pages": page_rows,
            "control_definition": _list(payload.get("control_definition")) or list(PAGE_CONTROL_DEFINITION),
            "scenes": scenes,
            "business_scene_composition": business_scene_composition,
            "business_scene_composition_digest": canonical_sha256(
                business_scene_composition
            ),
            "draft_identity": {
                "product_key": product_key,
                "policy_id": int(payload.get("id") or 0),
                "policy_state": _text(payload.get("state")),
                "version": _text(payload.get("version")) or "v1",
                "base_product_key": _text(payload.get("base_product_key")),
                "edition_key": _text(payload.get("edition_key")),
            },
            "capabilities": capabilities,
        }

    def _serialize_snapshot(self, row: dict[str, Any]) -> dict[str, Any]:
        freeze_surface = _dict(row.get("freeze_surface"))
        identity = _dict(freeze_surface.get("identity"))
        meta = _dict(row.get("meta"))
        release_draft = _dict(row.get("release_draft")) or _dict(
            meta.get("release_draft")
        )
        release_diff = _dict(meta.get("release_diff"))
        preflight_checks = _list(meta.get("preflight_checks"))
        composition = _dict(row.get("business_scene_composition"))
        if not composition:
            composition = _dict(
                row.get("business_scene_composition")
                or freeze_surface.get("business_scene_composition")
            )
        return {
            "id": int(row.get("id") or 0),
            "product_key": _text(row.get("product_key")),
            "edition_key": _text(row.get("edition_key")),
            "version": _text(row.get("version")) or "v1",
            "state": _text(row.get("state")) or "candidate",
            "is_active": bool(row.get("is_active")),
            "released_at": _text(row.get("released_at")),
            "approved_at": _text(row.get("approved_at")),
            "frozen_at": _text(row.get("frozen_at")),
            "rollback_target_snapshot_id": int(row.get("rollback_target_snapshot_id") or 0),
            "label": _text(row.get("label")) or _text(identity.get("label")) or _text(row.get("product_key")),
            "channel": _text(row.get("channel")) or "stable",
            "state_reason": _text(row.get("state_reason")),
            "business_scene_composition": composition,
            "business_scene_composition_digest": (
                canonical_sha256(composition) if composition else ""
            ),
            "release_draft": {
                "fingerprint": _text(release_draft.get("fingerprint")),
                "page_count": int(release_draft.get("page_count") or 0),
                "total_page_count": int(release_draft.get("total_page_count") or 0),
                "preview_page_count": int(release_draft.get("preview_page_count") or 0),
                "hidden_page_count": int(release_draft.get("hidden_page_count") or 0),
                "blocking_issue_count": int(release_draft.get("blocking_issue_count") or 0),
                "business_scene_composition_sha256": _text(
                    release_draft.get("business_scene_composition_sha256")
                ),
                "business_scenario_count": int(
                    release_draft.get("business_scenario_count") or 0
                ),
            },
            "release_diff": {
                "base_snapshot_id": int(release_diff.get("base_snapshot_id") or 0),
                "added_page_count": int(release_diff.get("added_page_count") or 0),
                "removed_page_count": int(release_diff.get("removed_page_count") or 0),
                "changed_page_count": int(release_diff.get("changed_page_count") or 0),
            },
            "preflight_checks": preflight_checks,
        }

    def _build_promote_actions(self, *, product_key: str, snapshots: list[dict[str, Any]]) -> list[dict[str, Any]]:
        policy = self.approval_policy_service.resolve_policy(action_type="promote_snapshot", product_key=product_key)
        role_context = self.approval_policy_service.resolve_actor_role_context(self.env.user)
        actor_roles = list(role_context.get("actor_role_codes") or [])
        allowed = self.approval_policy_service.roles_match(actor_roles, list(_list(policy.get("allowed_executor_role_codes"))))
        actions: list[dict[str, Any]] = []
        for row in snapshots:
            state = _text(row.get("state"))
            if state not in {"candidate", "approved"}:
                continue
            snapshot_id = int(row.get("id") or 0)
            if snapshot_id <= 0:
                continue
            action = configured_management_action(
                "promote",
                action_key=f"promote:{snapshot_id}",
                enabled=bool(allowed),
                reason_code=(
                    "OK" if allowed else "RELEASE_EXECUTOR_NOT_ALLOWED"
                ),
                role_context=role_context,
                params={
                    "product_key": product_key,
                    "snapshot_id": snapshot_id,
                    "replace_active": True,
                },
            )
            action["label"] = (
                f"发布产品版本 {row.get('version') or 'v1'}"
            )
            actions.append(action)
        return actions

    def _build_pending_approval_queue(self, *, product_key: str) -> dict[str, Any]:
        actions = self.env["sc.release.action"].sudo().search(
            [
                ("product_key", "=", product_key),
                ("active", "=", True),
                ("approval_required", "=", True),
                ("approval_state", "=", "pending_approval"),
                ("state", "=", "pending"),
            ],
            order="requested_at desc, id desc",
            limit=20,
        )
        rows: list[dict[str, Any]] = []
        for action in actions:
            payload = action.to_runtime_dict()
            allowed, reason_code, diagnostics = self.approval_policy_service.can_approve(action=action, user=self.env.user)
            if _text(payload.get("action_type")) == "rollback_snapshot":
                target_ready, target_reason = self._rollback_target_status(
                    _text(payload.get("product_key")),
                    int(payload.get("target_snapshot_id") or 0),
                )
                allowed = bool(allowed and target_ready)
                reason_code = (
                    target_reason
                    if reason_code == "OK" and not target_ready
                    else reason_code
                )
                diagnostics = {
                    **diagnostics,
                    "execution_target": {
                        "kind": "release_snapshot",
                        "snapshot_id": int(
                            payload.get("target_snapshot_id") or 0
                        ),
                        "eligible": target_ready,
                        "reason_code": target_reason,
                    },
                }
            rows.append(
                {
                    **payload,
                    "can_approve": bool(allowed),
                    "approve_reason_code": reason_code,
                    "approve_diagnostics": diagnostics,
                    "approve_intent": "release.operator.approve",
                    "approve_action": configured_management_action(
                        "approve",
                        action_key=f"approve:{int(action.id)}",
                        enabled=allowed,
                        reason_code=reason_code,
                        params={
                            "product_key": product_key,
                            "action_id": int(action.id),
                        },
                    ),
                }
            )
        return {
            "count": len(rows),
            "write_model_contract_version": RELEASE_OPERATOR_WRITE_MODEL_CONTRACT_VERSION,
            "actions": rows,
        }

    def _rollback_target_status(
        self,
        product_key: str,
        snapshot_id: int,
    ) -> tuple[bool, str]:
        if snapshot_id <= 0:
            return False, "ROLLBACK_TARGET_NOT_FOUND"
        try:
            target = self.env["sc.edition.release.snapshot"].sudo().browse(
                snapshot_id
            ).exists()
        except (KeyError, AttributeError):
            return False, "ROLLBACK_TARGET_NOT_FOUND"
        if not target:
            return False, "ROLLBACK_TARGET_NOT_FOUND"
        if not target.active:
            return False, "ROLLBACK_TARGET_INACTIVE"
        if _text(target.product_key) != _text(product_key):
            return False, "ROLLBACK_TARGET_PRODUCT_MISMATCH"
        if _text(target.state) not in {"approved", "released", "superseded"}:
            return False, "ROLLBACK_TARGET_NOT_RELEASEABLE"
        return True, "OK"

    def _build_rollback_action(self, *, product_key: str, active_snapshot: dict[str, Any]) -> dict[str, Any]:
        policy = self.approval_policy_service.resolve_policy(action_type="rollback_snapshot", product_key=product_key)
        role_context = self.approval_policy_service.resolve_actor_role_context(self.env.user)
        actor_roles = list(role_context.get("actor_role_codes") or [])
        allowed = self.approval_policy_service.roles_match(actor_roles, list(_list(policy.get("allowed_executor_role_codes"))))
        rollback_target_snapshot_id = int(active_snapshot.get("rollback_target_snapshot_id") or 0)
        target_ready, target_reason = self._rollback_target_status(
            product_key,
            rollback_target_snapshot_id,
        )
        enabled = bool(
            allowed and target_ready
        )
        reason_code = (
            "OK"
            if enabled
            else target_reason
            if not target_ready
            else "RELEASE_EXECUTOR_NOT_ALLOWED"
        )
        return configured_management_action(
            "rollback",
            action_key=f"rollback:{product_key}",
            enabled=enabled,
            reason_code=reason_code,
            role_context=role_context,
            params={
                "product_key": product_key,
                "target_snapshot_id": rollback_target_snapshot_id,
                "replace_active": True,
            },
        )

    def _subscription_audience_summary(self, *, product_key: str, control_scope: dict[str, Any]) -> dict[str, Any]:
        company_count = 0
        subscription_count = 0
        sample_companies: list[dict[str, Any]] = []
        try:
            subs = self.env["sc.subscription"].sudo().search(
                [("state", "in", ("trial", "active"))],
                order="start_date desc, id desc",
                limit=20,
            )
            subscription_count = len(subs)
            seen_companies: set[int] = set()
            for sub in subs:
                company = sub.company_id
                company_id = int(company.id or 0)
                if company_id and company_id not in seen_companies:
                    seen_companies.add(company_id)
                    sample_companies.append(
                        {
                            "company_id": company_id,
                            "company_name": _text(company.name),
                            "subscription_state": _text(sub.state),
                            "plan": _text(sub.plan_id.name),
                            "visible_page_count": int(control_scope.get("page_count") or 0),
                        }
                    )
            company_count = len(seen_companies)
        except Exception:
            sample_companies = []
        roles = _list(control_scope.get("allowed_role_codes"))
        return {
            "product_key": product_key,
            "company_count": company_count,
            "subscription_count": subscription_count,
            "sample_companies": sample_companies[:5],
            "role_scope": roles or ["authorized_user"],
            "visible_page_count": int(control_scope.get("page_count") or 0),
            "source": "sc.subscription" if subscription_count else "policy_default",
        }

    def _build_preflight_checks(
        self,
        *,
        product_key: str,
        control_scope: dict[str, Any],
        pending_approval_queue: dict[str, Any],
        active_snapshot: dict[str, Any],
    ) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        identity = self._resolve_identity(product_key=product_key)
        is_platform_kernel = _text(identity.get("base_product_key")) == "platform"
        total_pages = int(control_scope.get("total_page_count") or 0)
        effective_pages = int(control_scope.get("page_count") or 0)
        preview_pages = int(control_scope.get("preview_page_count") or 0)
        hidden_pages = int(control_scope.get("hidden_page_count") or 0)
        pending_count = int(pending_approval_queue.get("count") or 0)
        if total_pages <= 0 and is_platform_kernel:
            page_status = "not_configured"
            page_message = "平台内核暂不发布业务页面"
        else:
            page_status = "pass" if effective_pages > 0 else "fail"
            page_message = f"有效发布页面 {effective_pages}/{total_pages}"
        checks.append(
            {
                "key": "has_product_pages",
                "label": "产品页面范围",
                "status": page_status,
                "message": page_message,
            }
        )
        checks.append(
            {
                "key": "preview_pages",
                "label": "预览页面",
                "status": "warn" if preview_pages else "pass",
                "message": f"预览页面 {preview_pages} 个",
            }
        )
        checks.append(
            {
                "key": "hidden_pages",
                "label": "下线页面",
                "status": "warn" if hidden_pages else "pass",
                "message": f"未发布/已下线页面 {hidden_pages} 个",
            }
        )
        checks.append(
            {
                "key": "pending_approvals",
                "label": "待审批动作",
                "status": "warn" if pending_count else "pass",
                "message": f"待审批动作 {pending_count} 个",
            }
        )
        active_snapshot_id = int(active_snapshot.get("id") or 0)
        active_snapshot_version = _text(active_snapshot.get("version")) if active_snapshot_id > 0 else ""
        checks.append(
            {
                "key": "active_release",
                "label": "当前发布版",
                "status": "pass" if active_snapshot_id > 0 else "warn",
                "message": f"当前生效版本：{active_snapshot_version or '无'}",
            }
        )
        return checks

    def _build_release_pipeline(
        self,
        *,
        product_key: str,
        control_scope: dict[str, Any],
        current_release_state: dict[str, Any],
        active_snapshot_raw: dict[str, Any],
        pending_approval_queue: dict[str, Any],
        candidate_snapshots: list[dict[str, Any]],
    ) -> dict[str, Any]:
        active_snapshot = _dict(current_release_state.get("active_snapshot"))
        active_counts = _dict(_dict(_dict(active_snapshot_raw.get("freeze_surface")).get("surface_counts")))
        active_page_count = int(active_counts.get("nav") or 0)
        draft_page_count = int(control_scope.get("page_count") or 0)
        preview_page_count = int(control_scope.get("preview_page_count") or 0)
        hidden_page_count = int(control_scope.get("hidden_page_count") or 0)
        candidate_count = len(candidate_snapshots)
        checks = self._build_preflight_checks(
            product_key=product_key,
            control_scope=control_scope,
            pending_approval_queue=pending_approval_queue,
            active_snapshot=active_snapshot,
        )
        blocking_count = len([item for item in checks if item.get("status") == "fail"])
        warn_count = len([item for item in checks if item.get("status") == "warn"])
        unconfigured_count = len([item for item in checks if item.get("status") == "not_configured"])
        runtime_user_probe = self._build_runtime_user_probe(product_key=product_key)
        runtime_probe_status = _text(runtime_user_probe.get("status"))
        return {
            "product_key": product_key,
            "draft": {
                "page_count": draft_page_count,
                "released_page_count": int(control_scope.get("released_page_count") or 0),
                "preview_page_count": preview_page_count,
                "hidden_page_count": hidden_page_count,
                "policy_state": _text(control_scope.get("policy_state")),
                "access_level": _text(control_scope.get("access_level")),
                "business_scene_composition_digest": _text(
                    control_scope.get("business_scene_composition_digest")
                ),
                "business_scenario_count": int(
                    control_scope.get("business_scenario_count") or 0
                ),
            },
            "change_summary": {
                "active_page_count": active_page_count,
                "draft_page_count": draft_page_count,
                "page_count_delta": draft_page_count - active_page_count,
                "preview_page_count": preview_page_count,
                "hidden_page_count": hidden_page_count,
                "candidate_snapshot_count": candidate_count,
                "business_scene_composition_digest": _text(
                    control_scope.get("business_scene_composition_digest")
                ),
            },
            "stages": [
                {"key": "source", "label": "真实菜单源", "status": "done", "count": int(control_scope.get("total_page_count") or 0)},
                {"key": "draft", "label": "产品配置草案", "status": "active", "count": draft_page_count},
                {
                    "key": "preflight",
                    "label": "发布前检查",
                    "status": (
                        "blocked"
                        if blocking_count
                        else "not_configured" if unconfigured_count else "warn" if warn_count else "done"
                    ),
                    "count": len(checks),
                },
                {"key": "candidate", "label": "候选快照", "status": "active" if candidate_count else "pending", "count": candidate_count},
                {"key": "release", "label": "审批发布", "status": "pending" if candidate_count else "waiting", "count": int(pending_approval_queue.get("count") or 0)},
                {
                    "key": "runtime_user_probe",
                    "label": "真实用户验证",
                    "status": "done" if runtime_probe_status == "pass" else ("blocked" if runtime_probe_status == "fail" else "warn"),
                    "count": int(runtime_user_probe.get("kept_leaf_count") or 0),
                },
                {"key": "audience", "label": "公司/角色生效", "status": "preview", "count": draft_page_count},
            ],
            "preflight_checks": checks,
            "runtime_user_probe": runtime_user_probe,
            "audience_simulation": self._subscription_audience_summary(product_key=product_key, control_scope=control_scope),
        }

    def _build_runtime_user_probe(self, *, product_key: str) -> dict[str, Any]:
        try:
            from .release_runtime_user_probe_service import ReleaseRuntimeUserProbeService

            return ReleaseRuntimeUserProbeService(self.env).probe(product_key=product_key)
        except Exception as exc:
            return {
                "contract_version": "release_runtime_user_probe_v1",
                "product_key": product_key,
                "status": "warn",
                "reason_code": "RUNTIME_PROBE_UNAVAILABLE",
                "failure_count": 0,
                "failures": [],
                "error": _text(exc),
            }

    def _build_product_center_editor(
        self,
        *,
        product_key: str,
        active_snapshot_raw: dict[str, Any],
    ) -> dict[str, Any]:
        from .product_center_policy import product_center_index
        from .product_policy_normalization import normalize_product_policy_for_env

        policy = False
        try:
            policy = self.env["sc.product.policy"].sudo().search(
                [
                    ("product_key", "=", product_key),
                    ("active", "=", True),
                ],
                limit=1,
            )
        except (KeyError, AttributeError):
            policy = False
        draft_policy = (
            policy.to_runtime_dict()
            if policy
            else {
                "product_key": product_key,
                "menu_groups": [],
                "capabilities": [],
            }
        )
        draft_index = product_center_index(draft_policy)
        frozen = (
            active_snapshot_raw.get("snapshot_json")
            if isinstance(active_snapshot_raw.get("snapshot_json"), dict)
            else {}
        )
        published_policy = frozen.get("policy")
        published_index = (
            product_center_index(
                normalize_product_policy_for_env(
                    self.env,
                    published_policy,
                )
            )
            if isinstance(published_policy, dict)
            else {"centers": [], "entries": [], "by_menu": {}}
        )
        published_by_menu = {
            row["menu_xmlid"]: row
            for row in published_index.get("entries") or []
            if isinstance(row, dict)
        }
        entries = []
        changed_placements = 0
        for row in draft_index.get("entries") or []:
            published = published_by_menu.get(row["menu_xmlid"]) or {}
            changed = bool(
                published
                and (
                    published.get("center_key") != row.get("center_key")
                    or published.get("center_label") != row.get("center_label")
                    or published.get("center_sequence") != row.get("center_sequence")
                )
            )
            changed_placements += int(changed)
            entries.append(
                {
                    **row,
                    "published_center_key": _text(
                        published.get("center_key")
                    ),
                    "published_center_label": _text(
                        published.get("center_label")
                    ),
                    "changed_from_published": changed,
                }
            )
        config_ref = {
            "kind": "release_operator_action",
            "intent": "release.operator.update_policy",
            "product_key": product_key,
            "editor_contract": "product_center_editor.v1",
        }
        centers = []
        published_centers = {
            _text(row.get("center_key")): row
            for row in published_index.get("centers") or []
            if isinstance(row, dict)
        }
        for row in draft_index.get("centers") or []:
            published = published_centers.get(row["center_key"]) or {}
            centers.append(
                {
                    **row,
                    "editable_fields": ["label", "sequence"],
                    "config_ref": dict(config_ref),
                    "published_label": _text(published.get("label")),
                    "published_sequence": int(
                        published.get("sequence") or 0
                    ),
                    "changed_from_published": bool(
                        published
                        and (
                            published.get("label") != row.get("label")
                            or published.get("sequence") != row.get("sequence")
                        )
                    ),
                }
            )
        active_snapshot = self._serialize_snapshot(active_snapshot_raw)
        return {
            "contract_version": "product_center_editor.v1",
            "product_key": product_key,
            "source_authority": {
                "kind": "product_center_editor_projection",
                "authorities": [
                    "sc.product.policy.menu_groups",
                    "sc.edition.release.snapshot.policy.menu_groups",
                ],
                "draft_source": "sc.product.policy",
                "published_source": "sc.edition.release.snapshot",
                "projection_only": True,
            },
            "operation_scope": {
                "kind": "product_draft",
                "product_key": product_key,
                "published_runtime_unchanged_until_release": True,
            },
            "editable_fields": [
                {
                    "key": "label",
                    "label": "中心名称",
                    "type": "text",
                    "required": True,
                    "max_length": 80,
                },
                {
                    "key": "sequence",
                    "label": "显示顺序",
                    "type": "integer",
                    "required": True,
                    "minimum": 0,
                    "maximum": 9999,
                },
                {
                    "key": "center_key",
                    "label": "入口所属中心",
                    "type": "select",
                    "required": True,
                    "options_source": "centers",
                },
            ],
            "centers": centers,
            "entries": entries,
            "published": {
                "snapshot_id": int(active_snapshot.get("id") or 0),
                "version": _text(active_snapshot.get("version")),
                "label": _text(active_snapshot.get("label")),
                "centers": list(published_index.get("centers") or []),
            },
            "change_summary": {
                "center_count": len(centers),
                "entry_count": len(entries),
                "changed_center_count": len(
                    [
                        row
                        for row in centers
                        if row.get("changed_from_published")
                    ]
                ),
                "changed_entry_placement_count": changed_placements,
            },
            "save_action": {
                "key": f"update_policy:{product_key}",
                "intent": "release.operator.update_policy",
                "enabled": bool(policy),
                "reason_code": "OK" if policy else "PRODUCT_POLICY_NOT_FOUND",
                "params": {"product_key": product_key},
                "accepted_fields": ["center_updates", "entry_placements"],
                "readback": ["policy", "surface", "readback"],
                "confirmation_required": True,
            },
            "config_ref": config_ref,
        }

    def _build_business_scene_composition_states(
        self,
        *,
        product_key: str,
        control_scope: dict[str, Any],
        candidate_snapshots: list[dict[str, Any]],
        current_release_state: dict[str, Any],
    ) -> dict[str, Any]:
        draft_identity = {
            **_dict(control_scope.get("draft_identity")),
            "product_key": product_key,
        }
        draft = _project_business_scene_composition(
            _dict(control_scope.get("business_scene_composition")),
            status="draft",
            identity=draft_identity,
        )
        candidate_snapshot = next(
            (
                row
                for row in candidate_snapshots
                if _text(row.get("product_key")) == product_key
            ),
            None,
        )
        candidate = (
            _project_business_scene_composition(
                _dict(candidate_snapshot.get("business_scene_composition")),
                status="candidate",
                identity={
                    "product_key": product_key,
                    "snapshot_id": int(candidate_snapshot.get("id") or 0),
                    "version": _text(candidate_snapshot.get("version")),
                    "state": _text(candidate_snapshot.get("state")),
                    "frozen_at": _text(candidate_snapshot.get("frozen_at")),
                },
            )
            if candidate_snapshot
            else _project_business_scene_composition(
                None,
                status="not_frozen",
                identity={"product_key": product_key},
            )
        )
        active_snapshot = _dict(current_release_state.get("active_snapshot"))
        active = (
            _project_business_scene_composition(
                _dict(active_snapshot.get("business_scene_composition")),
                status="active",
                identity={
                    "product_key": product_key,
                    "snapshot_id": int(active_snapshot.get("id") or 0),
                    "version": _text(active_snapshot.get("version")),
                    "state": _text(active_snapshot.get("state")),
                    "released_at": _text(active_snapshot.get("released_at")),
                },
            )
            if int(active_snapshot.get("id") or 0) > 0
            else _project_business_scene_composition(
                None,
                status="no_active_release",
                identity={"product_key": product_key},
            )
        )
        return {
            "contract_version": BUSINESS_SCENE_COMPOSITION_MANAGEMENT_VERSION,
            "product_key": product_key,
            "scope": "maintained_business_scenario_composition",
            "draft": draft,
            "candidate": candidate,
            "active": active,
            "comparisons": {
                "draft_vs_candidate": _business_scene_composition_diff(
                    draft, candidate
                ),
                "draft_vs_active": _business_scene_composition_diff(draft, active),
                "candidate_vs_active": _business_scene_composition_diff(
                    candidate, active
                ),
            },
        }

    def _build_business_scenario_maintenance(
        self,
        *,
        product_key: str,
    ) -> dict[str, Any]:
        identity = self._resolve_identity(product_key=product_key)
        declaration = call_extension_hook_first(
            self.env,
            "smart_core_business_scenario_maintenance",
            self.env,
            identity,
        )
        if not isinstance(declaration, dict):
            return {
                "contract_version": "business_scenario_maintenance_entry.v1",
                "product_key": identity["product_key"],
                "applicable": False,
                "provider": "",
                "enabled": False,
                "reason_code": "SCENARIO_MAINTENANCE_NOT_APPLICABLE",
                "blockers": ["SCENARIO_MAINTENANCE_NOT_APPLICABLE"],
                "action": {
                    "xmlid": "",
                    "id": 0,
                    "name": "",
                    "res_model": "",
                    "view_mode": "",
                },
                "menu": {"xmlid": "", "id": 0, "name": ""},
                "scope": {
                    "kind": "not_applicable",
                    "label": "当前产品不消费共享施工业务场景定义",
                    "model": "",
                    "has_product_key": False,
                    "has_company_id": False,
                    "applies_to": "",
                    "filter_by_current_product": False,
                },
                "future_freeze_product_key": "",
                "access": {
                    "read_allowed": False,
                    "write_allowed": False,
                },
                "return_readback": {
                    "intent": "release.operator.surface",
                    "product_key": identity["product_key"],
                    "fields": [
                        "business_scene_composition_states.draft",
                        "business_scene_composition_states.comparisons",
                    ],
                },
            }
        action_xmlid = _text(declaration.get("action_xmlid"))
        menu_xmlid = _text(declaration.get("menu_xmlid"))
        model_name = _text(declaration.get("model")) or "sc.product.scenario"
        blockers: list[str] = []
        action = None
        menu = None
        model = None
        try:
            action = self.env.ref(action_xmlid, raise_if_not_found=False)
        except Exception:
            action = None
        try:
            menu = self.env.ref(menu_xmlid, raise_if_not_found=False)
        except Exception:
            menu = None
        try:
            model = self.env[model_name]
        except (KeyError, AttributeError):
            model = None
        if not action:
            blockers.append("SCENARIO_MAINTENANCE_ACTION_NOT_FOUND")
        if not menu:
            blockers.append("SCENARIO_MAINTENANCE_MENU_NOT_FOUND")
        if action and menu:
            menu_action = getattr(menu, "action", None)
            if int(
                getattr(menu_action, "id", 0) or 0
            ) != int(getattr(action, "id", 0) or 0):
                blockers.append("SCENARIO_MAINTENANCE_MENU_ACTION_MISMATCH")
        if model is None:
            blockers.append("SCENARIO_MAINTENANCE_MODEL_NOT_FOUND")
        held_group_ids = sorted(
            {
                int(getattr(group, "id", 0) or 0)
                for group in (
                    getattr(getattr(self.env, "user", None), "groups_id", [])
                    or []
                )
                if int(getattr(group, "id", 0) or 0) > 0
            }
        )
        menu_group_ids = sorted(
            {
                int(getattr(group, "id", 0) or 0)
                for group in (getattr(menu, "groups_id", []) or [])
                if int(getattr(group, "id", 0) or 0) > 0
            }
        )
        action_group_ids = sorted(
            {
                int(getattr(group, "id", 0) or 0)
                for group in (getattr(action, "groups_id", []) or [])
                if int(getattr(group, "id", 0) or 0) > 0
            }
        )
        menu_groups_allowed = (
            not menu_group_ids or bool(set(menu_group_ids) & set(held_group_ids))
        )
        action_groups_allowed = (
            not action_group_ids
            or bool(set(action_group_ids) & set(held_group_ids))
        )
        access = {
            "read_allowed": False,
            "write_allowed": False,
        }
        if model is not None:
            for operation in ("read", "write"):
                allowed = False
                try:
                    checker = getattr(model, "check_access_rights", None)
                    if callable(checker):
                        allowed = bool(
                            checker(operation, raise_exception=False)
                        )
                    else:
                        accessor = getattr(model, "has_access", None)
                        allowed = bool(
                            accessor(operation)
                            if callable(accessor)
                            else False
                        )
                except Exception:
                    allowed = False
                access[f"{operation}_allowed"] = allowed
                if not allowed:
                    blockers.append(
                        f"SCENARIO_MAINTENANCE_{operation.upper()}_DENIED"
                    )
        native_present = bool(
            action
            and menu
            and "SCENARIO_MAINTENANCE_MENU_ACTION_MISMATCH" not in blockers
        )
        access_assessment = access_layer_assessment(
            native_present=native_present,
            native_blockers=[],
            consumer_supported=bool(model is not None),
            held_group_ids=held_group_ids,
            acl_rows=(
                [{"read": True, "group_id": 0}]
                if access["read_allowed"]
                else []
            ),
            standard_qualified="qualified",
            enterprise_enablement={"status": "not_applicable"},
            menu_group_ids=menu_group_ids,
            action_group_ids=action_group_ids,
            menu_groups_allowed=menu_groups_allowed,
            action_groups_allowed=action_groups_allowed,
        )
        if not menu_groups_allowed:
            blockers.append("SCENARIO_MAINTENANCE_MENU_GROUP_DENIED")
        if not action_groups_allowed:
            blockers.append("SCENARIO_MAINTENANCE_ACTION_GROUP_DENIED")
        access["entry_groups_allowed"] = access_assessment[
            "entry_groups_allowed"
        ]
        access["menu_groups_allowed"] = access_assessment["menu_groups_allowed"]
        access["action_groups_allowed"] = access_assessment[
            "action_groups_allowed"
        ]
        access["model_read_allowed"] = access_assessment[
            "model_read_allowed"
        ]
        blockers = list(dict.fromkeys(blockers))
        enabled = not blockers
        metadata_model = model.sudo() if model is not None else None
        fields = (
            getattr(metadata_model, "_fields", {})
            if metadata_model is not None
            else {}
        )
        declared_scope = _dict(declaration.get("scope"))
        return {
            "contract_version": "business_scenario_maintenance_entry.v1",
            "product_key": identity["product_key"],
            "applicable": True,
            "provider": _text(declaration.get("provider")),
            "enabled": enabled,
            "reason_code": (
                "SCENARIO_MAINTENANCE_AVAILABLE"
                if enabled
                else blockers[0]
            ),
            "blockers": blockers,
            "action": {
                "xmlid": action_xmlid,
                "id": int(getattr(action, "id", 0) or 0),
                "name": _text(getattr(action, "name", "")),
                "res_model": _text(getattr(action, "res_model", "")),
                "view_mode": _text(getattr(action, "view_mode", "")),
            },
            "menu": {
                "xmlid": menu_xmlid,
                "id": int(getattr(menu, "id", 0) or 0),
                "name": _text(getattr(menu, "name", "")),
            },
            "scope": {
                "kind": _text(declared_scope.get("kind"))
                or "shared_maintenance_library",
                "label": _text(declared_scope.get("label")),
                "model": model_name,
                "has_product_key": "product_key" in fields,
                "has_company_id": "company_id" in fields,
                "applies_to": _text(declared_scope.get("applies_to")),
                "filter_by_current_product": bool(
                    declared_scope.get("filter_by_current_product")
                ),
            },
            "future_freeze_product_key": identity["product_key"],
            "access": access,
            "return_readback": {
                "intent": "release.operator.surface",
                "product_key": identity["product_key"],
                "fields": [
                    "business_scene_composition_states.draft",
                    "business_scene_composition_states.comparisons",
                ],
            },
        }

    def build_read_model(self, *, product_key: str = "", action_limit: int = 20) -> dict[str, Any]:
        from .release_operator_contract_registry import build_release_operator_contract_registry

        identity = self._resolve_identity(product_key=product_key)
        audit = self.audit_service.build_audit_trail(product_key=identity["product_key"], action_limit=action_limit)
        active_snapshot = _dict(audit.get("active_released_snapshot"))
        release_actions = [row for row in _list(audit.get("release_actions")) if isinstance(row, dict)]
        release_snapshots = [row for row in _list(audit.get("release_snapshots")) if isinstance(row, dict)]
        candidate_snapshots = [
            self._serialize_snapshot(row)
            for row in release_snapshots
            if _text(_dict(row).get("state")) in {"candidate", "approved"}
        ]
        release_history_summary = {
            "actions": release_actions[:10],
            "snapshots": [self._serialize_snapshot(row) for row in release_snapshots[:10]],
        }
        pending_approval_queue = self._build_pending_approval_queue(product_key=identity["product_key"])
        current_release_state = {
            "active_snapshot": self._serialize_snapshot(active_snapshot),
            "runtime_summary": deepcopy(_dict(_dict(audit.get("runtime")).get("release_audit_trail_summary"))),
            "released_snapshot_lineage": deepcopy(_dict(_dict(audit.get("runtime")).get("released_snapshot_lineage"))),
        }
        control_scope = self._build_control_scope(product_key=identity["product_key"])
        product_center_editor = self._build_product_center_editor(
            product_key=identity["product_key"],
            active_snapshot_raw=active_snapshot,
        )
        release_pipeline = self._build_release_pipeline(
            product_key=identity["product_key"],
            control_scope=control_scope,
            current_release_state=current_release_state,
            active_snapshot_raw=active_snapshot,
            pending_approval_queue=pending_approval_queue,
            candidate_snapshots=candidate_snapshots,
        )
        business_scene_composition_states = (
            self._build_business_scene_composition_states(
                product_key=identity["product_key"],
                control_scope=control_scope,
                candidate_snapshots=candidate_snapshots,
                current_release_state=current_release_state,
            )
        )
        business_scenario_maintenance = (
            self._build_business_scenario_maintenance(
                product_key=identity["product_key"],
            )
        )
        product_delivery_console = self._build_product_delivery_console(
            identity=identity,
            control_scope=control_scope,
            release_pipeline=release_pipeline,
            current_release_state=current_release_state,
        )
        role_context = self.approval_policy_service.resolve_actor_role_context(self.env.user)
        actor = self._actor_scope(role_context)
        target_scope = self._product_target_scope(identity)
        freeze_blocking_checks = [
            _text(check.get("key"))
            for check in _list(release_pipeline.get("preflight_checks"))
            if isinstance(check, dict)
            and _text(check.get("status")) in {"fail", "not_configured"}
            and _text(check.get("key"))
        ]
        for row in pending_approval_queue["actions"]:
            approve_action = _dict(row.get("approve_action"))
            if approve_action:
                row["approve_action"] = self._decorate_operator_action(
                    approve_action,
                    actor=actor,
                    target_scope=target_scope,
                    operation_object={
                        "kind": "release_action",
                        "product_key": identity["product_key"],
                        "action_id": int(row.get("id") or 0),
                    },
                    confirm_required=None,
                )
        available_operator_actions = {
            "write_model_contract_version": RELEASE_OPERATOR_WRITE_MODEL_CONTRACT_VERSION,
            "freeze": configured_management_action(
                "freeze",
                action_key=f"freeze:{identity['product_key']}",
                enabled=not freeze_blocking_checks,
                reason_code=(
                    "OK"
                    if not freeze_blocking_checks
                    else "RELEASE_PREFLIGHT_BLOCKED"
                ),
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                    "replace_active": False,
                },
            ),
            "sync_policy": configured_management_action(
                "sync_policy",
                action_key=f"sync_policy:{identity['product_key']}",
                enabled=True,
                reason_code="OK",
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                    "preserve_state": True,
                    "preserve_access_level": True,
                },
            ),
            "set_page_enabled": configured_management_action(
                "set_page_enabled",
                action_key=f"set_page_enabled:{identity['product_key']}",
                enabled=True,
                reason_code="OK",
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                },
            ),
            "update_page_policy": configured_management_action(
                "update_page_policy",
                action_key=f"update_page_policy:{identity['product_key']}",
                enabled=True,
                reason_code="OK",
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                },
            ),
            "update_policy": configured_management_action(
                "update_policy",
                action_key=f"update_policy:{identity['product_key']}",
                enabled=True,
                reason_code="OK",
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                },
                editor_contract="product_center_editor.v1",
            ),
            "add_catalog_entry": {
                "write_model_contract_version": RELEASE_OPERATOR_WRITE_MODEL_CONTRACT_VERSION,
                "key": f"add_catalog_entry:{identity['product_key']}",
                "label": "加入产品草案",
                **add_catalog_entry_action_contract(
                    enabled=True,
                    reason_code="OK",
                ),
                "role_context": role_context,
                "params": {
                    "product_key": identity["product_key"],
                    "release_state": "preview",
                },
                "editor_contract": "product_center_editor.v1",
            },
            "runtime_probe": configured_management_action(
                "runtime_probe",
                action_key=f"runtime_probe:{identity['product_key']}",
                enabled=True,
                reason_code="OK",
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                },
            ),
            "runtime_user_preview": configured_management_action(
                "runtime_user_preview",
                action_key=f"runtime_user_preview:{identity['product_key']}",
                enabled=True,
                reason_code="OK",
                role_context=role_context,
                params={
                    "product_key": identity["product_key"],
                },
            ),
            "promote": self._build_promote_actions(product_key=identity["product_key"], snapshots=candidate_snapshots),
            "rollback": self._build_rollback_action(product_key=identity["product_key"], active_snapshot=active_snapshot),
        }
        available_operator_actions["freeze"]["blocking_checks"] = freeze_blocking_checks
        for key, action in list(available_operator_actions.items()):
            if key == "promote":
                available_operator_actions[key] = [
                    self._decorate_operator_action(
                        item,
                        actor=actor,
                        target_scope=target_scope,
                        operation_object={
                            "kind": "release_snapshot",
                            "snapshot_id": int(
                                _dict(item.get("params")).get("snapshot_id") or 0
                            ),
                            "product_key": identity["product_key"],
                        },
                        confirm_required=None,
                    )
                    for item in action
                    if isinstance(item, dict)
                ]
                continue
            if not isinstance(action, dict) or key == "write_model_contract_version":
                continue
            operation_kind = (
                "release_snapshot"
                if key in {"rollback", "freeze", "runtime_probe", "runtime_user_preview"}
                else "product_release_policy"
            )
            available_operator_actions[key] = self._decorate_operator_action(
                action,
                actor=actor,
                target_scope=target_scope,
                operation_object={
                    "kind": operation_kind,
                    "product_key": identity["product_key"],
                    "snapshot_id": int(
                        (action.get("params") or {}).get("target_snapshot_id") or 0
                    ),
                    "page_key": _text((action.get("params") or {}).get("page_key")),
                },
                confirm_required=None,
            )
        surface_copy = self._build_surface_copy(product_key=identity["product_key"])
        return {
            "contract_version": RELEASE_OPERATOR_READ_MODEL_CONTRACT_VERSION,
            "contract_registry": build_release_operator_contract_registry(),
            "source_authority": self.source_authority_contract(),
            "copy": surface_copy,
            "identity": {
                "product_key": identity["product_key"],
                "label": self._product_label(identity),
                "base_product_key": identity["base_product_key"],
                "edition_key": identity["edition_key"],
                "source": identity.get("source") or "",
                "requested_product_key": identity.get("requested_product_key") or "",
                "default_base_product_key": identity.get("default_base_product_key") or "",
                "default_base_source": identity.get("default_base_source") or "",
                "source_authority": identity.get("source_authority") if isinstance(identity.get("source_authority"), dict) else {},
            },
            "products": self._products(identity["product_key"]),
            "actor_role_context": role_context,
            "actor_scope": actor,
            "control_scope": control_scope,
            "product_center_editor": product_center_editor,
            "business_scene_composition_states": (
                business_scene_composition_states
            ),
            "business_scenario_maintenance": business_scenario_maintenance,
            "product_delivery_console": product_delivery_console,
            "release_pipeline": release_pipeline,
            "current_release_state": current_release_state,
            "pending_approval_queue": pending_approval_queue,
            "candidate_snapshots": candidate_snapshots,
            "release_history_summary": release_history_summary,
            "available_operator_actions": available_operator_actions,
            "operation_readback": {
                "product_key": identity["product_key"],
                "active_snapshot": current_release_state.get("active_snapshot") or {},
                "draft": release_pipeline.get("draft") or {},
                "change_summary": release_pipeline.get("change_summary") or {},
                "rollback_target_snapshot_id": int(
                    _dict(current_release_state.get("active_snapshot")).get(
                        "rollback_target_snapshot_id"
                    )
                    or 0
                ),
                "audience": release_pipeline.get("audience_simulation") or {},
                "business_scene_composition_states": (
                    business_scene_composition_states
                ),
                "business_scenario_maintenance": (
                    business_scenario_maintenance
                ),
                "source_authority": {
                    "kind": "release_operator_operation_readback",
                    "authorities": [
                        "sc.edition.release.snapshot",
                        "sc.release.action",
                        "sc.product.policy",
                        *([_text(_dict(business_scenario_maintenance.get("scope")).get("model"))]
                          if _text(_dict(business_scenario_maintenance.get("scope")).get("model")) else []),
                    ],
                    "projection_only": True,
                },
            },
        }
