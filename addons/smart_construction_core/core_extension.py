# -*- coding: utf-8 -*-
import logging
from copy import deepcopy
from typing import Any, Dict, List
from odoo.tools.safe_eval import safe_eval
from odoo.addons.smart_core.core.form_configuration_compiler import FormConfigurationError
from odoo.addons.smart_core.core.navigation_entry_target import build_compatibility_entry_target

from odoo.addons.smart_construction_core.services import role_surface_contract as _role_surface_contract
from odoo.addons.smart_construction_core.services import role_catalog_contract as _role_catalog_contract
from odoo.addons.smart_construction_core.services import product_center_policy as _product_center_policy
from odoo.addons.smart_core.core.delivery_menu_defaults import register_current_project_scope_model
from odoo.addons.smart_core.core.project_context import (
    register_business_scope_exempt_model,
    register_legacy_direct_acceptance_scope_model,
    register_legacy_project_scope_model,
    register_operation_strategy,
)
from odoo.addons.smart_core.app_config_engine.services.contract_service import (
    register_tautology_permission_guard_group_xmlid,
)
from odoo.addons.smart_core.core.release_navigation_contract_builder import register_legacy_release_navigation_leaf
from odoo.addons.smart_core.core.scene_ready_semantic_orchestration_bridge import register_advisory_handoff_family
from odoo.addons.smart_core.delivery.menu_service import (
    register_customer_acceptance_group_label,
    register_preview_group_anchor_skipped_label,
)
from odoo.addons.smart_core.model.ui_menu_config_policy import register_protected_node_excluded_fingerprint_token
from odoo.addons.smart_core.core.scene_contract_builder import (
    register_legacy_product_title,
    register_route_only_actions,
)
from odoo.addons.smart_core.core.unified_page_contract_v2_assembler import (
    _has_visible_submission_readiness_body_field,
    _suppress_notice_owned_body_fields,
    declare_container_columns,
    register_kanban_row_action,
)
from odoo.addons.smart_core.handlers.form_field_configuration import register_form_field_label_override
from odoo.addons.smart_core.utils.contract_governance import (
    register_capability_group_profile,
    register_formal_list_lock,
    register_legacy_delete_only_model,
    register_legacy_field_presentation,
    register_legacy_kanban_row_action,
    register_legacy_project_form_governance_model,
    register_legacy_project_form_profile,
    register_legacy_project_kanban_governance_model,
    register_legacy_project_kanban_profile,
    register_legacy_project_task_form_profile,
    register_legacy_project_task_form_governance_model,
    register_legacy_record_context_clear_model,
    register_legacy_standard_list_profile,
    register_scene_semantic_profile,
    register_tier_review_list_nav_action_prefix,
)
from odoo.addons.smart_core.utils.reason_codes import (
    REASON_PAYMENT_ATTACHMENTS_REQUIRED,
    REASON_PAYMENT_FUNDING_BASELINE_INVALID,
    REASON_PAYMENT_FUNDING_CAP_EXCEEDED,
    REASON_PAYMENT_FUNDING_NOT_READY,
    REASON_PAYMENT_NOT_FULLY_PAID,
    REASON_PAYMENT_SETTLEMENT_NOT_READY,
    register_legacy_business_reason_meta,
)

from odoo.addons.smart_construction_core import core_extension_project_layout as _project_layout
from odoo.addons.smart_construction_core import core_extension_contract_helpers as _contract_helpers
from odoo.addons.smart_construction_core import core_extension_policy_maps as _policy_maps
from odoo.addons.smart_construction_core import core_extension_system_init_rows as _system_init_rows
from odoo.addons.smart_construction_core import core_extension_capability_rows as _capability_rows
from odoo.addons.smart_construction_core import core_extension_hook_facts as _hook_facts
from odoo.addons.smart_construction_core import core_extension_policy_accessors as _policy_accessors
from odoo.addons.smart_construction_core import core_extension_contract_normalizers as _contract_normalizers
from odoo.addons.smart_construction_core import core_extension_intent_handlers as _intent_handlers
from odoo.addons.smart_construction_core import core_extension_service_builders as _service_builders
from odoo.addons.smart_construction_core import core_extension_actor_roles as _actor_roles
from odoo.addons.smart_construction_core import core_extension_relation_entry_policy as _relation_entry_policy
from odoo.addons.smart_construction_core import core_extension_surface_bypass as _surface_bypass
from odoo.addons.smart_construction_core.services.financial_workspace_contract import (
    build_financial_form_business_actions,
    inject_financial_workspace_runtime,
)

_logger = logging.getLogger(__name__)

register_tier_review_list_nav_action_prefix(
    "smart_construction_core.action_sc_tier_review_my_"
)
register_current_project_scope_model("project.project")
register_legacy_project_scope_model("project.project")
register_operation_strategy("direct")
register_operation_strategy("joint")
for _business_scope_exempt_model in (
    "sc.document.admin.document",
    "sc.hr.payroll.document",
    "res.partner",
):
    register_business_scope_exempt_model(_business_scope_exempt_model)
register_form_field_label_override("project.project", "manager_id", "项目经理")
register_form_field_label_override("project.project", "user_id", "项目负责人")
for _reason_code, _reason_meta in (
    (
        REASON_PAYMENT_ATTACHMENTS_REQUIRED,
        {
            "retryable": False,
            "error_category": "validation",
            "suggested_action": "upload_attachment",
        },
    ),
    (
        REASON_PAYMENT_SETTLEMENT_NOT_READY,
        {
            "retryable": False,
            "error_category": "business_state",
            "suggested_action": "complete_settlement_approval",
        },
    ),
    (
        REASON_PAYMENT_FUNDING_NOT_READY,
        {
            "retryable": False,
            "error_category": "business_state",
            "suggested_action": "setup_project_funding",
        },
    ),
    (
        REASON_PAYMENT_FUNDING_BASELINE_INVALID,
        {
            "retryable": False,
            "error_category": "business_state",
            "suggested_action": "fix_project_funding_baseline",
        },
    ),
    (
        REASON_PAYMENT_FUNDING_CAP_EXCEEDED,
        {
            "retryable": False,
            "error_category": "business_state",
            "suggested_action": "adjust_payment_amount_or_funding",
        },
    ),
    (
        REASON_PAYMENT_NOT_FULLY_PAID,
        {
            "retryable": False,
            "error_category": "business_state",
            "suggested_action": "complete_payment_execution",
        },
    ),
):
    register_legacy_business_reason_meta(_reason_code, _reason_meta)
for _capability_group_key, _capability_group_profile in (
    (
        "project_management",
        {"label": "项目管理", "icon": "briefcase", "key_prefixes": ["project.", "scene.project", "wbs.", "progress.", "tender."]},
    ),
    (
        "contract_management",
        {"label": "合同管理", "icon": "file-text", "key_prefixes": ["contract.", "settlement."]},
    ),
    (
        "cost_management",
        {"label": "成本管理", "icon": "calculator", "key_prefixes": ["cost.", "budget.", "boq."]},
    ),
    (
        "finance_management",
        {"label": "财务管理", "icon": "wallet", "key_prefixes": ["finance.", "payment.", "treasury."]},
    ),
    (
        "material_management",
        {"label": "资源管理", "icon": "boxes", "key_prefixes": ["material.", "purchase.", "stock."]},
    ),
):
    register_capability_group_profile(_capability_group_key, _capability_group_profile)
for _scene_semantic_profile in (
    {"purpose": "项目推进", "code_prefixes": ["projects."], "code_contains": ["project"]},
    {"purpose": "资金与审批", "code_prefixes": ["finance."], "code_contains": ["payment"]},
    {"purpose": "合同履约", "code_prefixes": ["contracts."], "code_contains": ["contract"]},
):
    register_scene_semantic_profile(_scene_semantic_profile)
_PROJECT_DASHBOARD_ROW_ACTION = {
    "key": "open_project_dashboard",
    "name": "open_project_dashboard",
    "label": "进入项目驾驶舱",
    "intent": "open_scene",
    "target": {
        "route": "/s/project.management",
        "scene_key": "project.management",
        "entry_intent": "project.dashboard.enter",
        "query": {"project_id": "${id}"},
    },
    "trigger": "row_click",
    "level": "row",
    "target_scope": "row",
}
register_kanban_row_action(
    "project.project",
    _PROJECT_DASHBOARD_ROW_ACTION,
)
register_legacy_kanban_row_action("project.project", _PROJECT_DASHBOARD_ROW_ACTION)
register_legacy_record_context_clear_model("project.project")
register_legacy_delete_only_model("project.task")
register_legacy_project_form_governance_model("project.project")
register_legacy_project_form_profile(
    "project.project",
    {
        "primary_fields": [
            "name",
            "project_type_id",
            "project_category_id",
            "lifecycle_state",
            "stage_id",
            "manager_id",
            "user_id",
            "owner_id",
            "company_id",
            "start_date",
            "end_date",
            "contract_no",
            "budget_total",
            "location",
        ],
        "create_hidden_fields": [
            "project_code",
            "code",
            "company_id",
            "analytic_account_id",
            "lifecycle_state",
            "stage_id",
            "last_update_status",
            "privacy_visibility",
            "rating_status",
            "rating_status_period",
        ],
        "action_priorities": ["提交", "进入下一阶段", "创建项目", "保存", "查看任务"],
        "action_noise_markers": ["设置阶段", "评分", "cron", "ir_cron", "演示", "showcase"],
        "search_noise_markers": ["活动", "评分", "status_period"],
        "action_group_labels": {
            "basic": "基础操作",
            "workflow": "流程推进",
            "drilldown": "业务查看",
            "other": "更多操作",
        },
        "max_fields": 25,
    },
)
register_legacy_project_kanban_governance_model("project.project")
register_legacy_project_kanban_profile(
    "project.project",
    {
        "title_field": "name",
        "primary_fields": ["name", "project_code", "manager_id"],
        "secondary_fields": ["stage_id", "lifecycle_state", "end_date", "budget_total"],
        "status_fields": ["lifecycle_state", "stage_id"],
        "max_meta": 4,
    },
)
register_legacy_project_task_form_governance_model("project.task")
for _product_key, _product_title in (
    ("fr1", "FR-1 项目立项"),
    ("fr2", "FR-2 项目推进"),
    ("fr3", "FR-3 成本记录"),
    ("fr4", "FR-4 支付记录"),
    ("fr5", "FR-5 结算结果"),
):
    register_legacy_product_title(_product_key, _product_title)
register_route_only_actions(
    "projects.intake",
    {
        "layout": "entry_cards",
        "primary_actions": [
            {
                "key": "quick_project_create",
                "label": "快速创建（推荐）",
                "target": {"type": "route", "route": "/s/projects.intake?intake_mode=quick", "scene_key": "projects.intake"},
            }
        ],
        "secondary_actions": [
            {
                "key": "standard_project_intake",
                "label": "标准立项",
                "target": {"type": "route", "route": "/s/projects.intake", "scene_key": "projects.intake"},
            }
        ],
    },
)
for _release_leaf in (
    {
        "key": "release.fr1.project_intake",
        "label": "FR-1 项目立项",
        "route": "/s/projects.intake",
        "scene_key": "projects.intake",
        "product_key": "fr1",
    },
    {
        "key": "release.fr2.project_flow",
        "label": "FR-2 项目推进",
        "route": "/release/fr2",
        "product_key": "fr2",
        "visible_roles": ("pm", "owner", "executive"),
    },
    {
        "key": "release.fr3.cost_tracking",
        "label": "FR-3 成本记录",
        "route": "/release/fr3",
        "product_key": "fr3",
        "visible_roles": ("pm", "owner", "executive"),
    },
    {
        "key": "release.fr4.payment_tracking",
        "label": "FR-4 支付记录",
        "route": "/release/fr4",
        "product_key": "fr4",
        "visible_roles": ("pm", "owner", "executive"),
    },
    {
        "key": "release.fr5.settlement_summary",
        "label": "FR-5 结算结果",
        "route": "/release/fr5",
        "product_key": "fr5",
        "visible_roles": ("pm", "owner", "executive"),
    },
):
    register_legacy_release_navigation_leaf(**_release_leaf)
for _advisory_handoff_family in ("payment_approval", "payment_entry"):
    register_advisory_handoff_family(_advisory_handoff_family)
for _config_menu_exclusion_token in ("用户验收", "用户数据验收", "用户核对菜单"):
    register_protected_node_excluded_fingerprint_token(_config_menu_exclusion_token)
for _acceptance_menu_group_label in ("用户核对菜单", "用户验收"):
    register_customer_acceptance_group_label(_acceptance_menu_group_label)
    register_preview_group_anchor_skipped_label(_acceptance_menu_group_label)
register_tautology_permission_guard_group_xmlid("project.group_project_manager")
register_legacy_project_task_form_profile(
    "project.task",
    {
        "fields": [
            "name",
            "project_id",
            "stage_id",
            "sc_state",
            "user_ids",
            "date_deadline",
            "priority",
            "description",
        ],
        "field_labels": {
            "name": "任务名称",
            "project_id": "所属项目",
            "stage_id": "当前阶段",
            "sc_state": "执行状态",
            "user_ids": "执行人",
            "date_deadline": "截止日期",
            "priority": "优先级",
            "description": "执行说明",
        },
        "core_group_label": "任务基础信息",
        "description_group_label": "任务说明",
        "description_fields": ["description"],
    },
)
register_legacy_field_presentation(
    "project.project",
    "is_favorite",
    {
        "label": "我的收藏",
        "widget": "boolean_favorite",
        "cell_role": "favorite",
        "mutation": {
            "type": "field_toggle",
            "operation": "record_write",
            "field": "is_favorite",
            "value_type": "boolean",
        },
    },
)
register_legacy_standard_list_profile(
    {
        "profile_key": "project.project.list",
        "model_name": "project.project",
        "columns_order": [
            "name",
            "project_code",
            "owner_id",
            "sc_partner_display_name",
            "operation_strategy",
            "lifecycle_state",
            "user_id",
            "contract_amount",
            "dashboard_progress_rate",
            "write_date",
        ],
        "column_labels": {
            "name": "项目名称",
            "project_code": "项目编号",
            "owner_id": "业主单位",
            "sc_partner_display_name": "关联单位",
            "operation_strategy": "经营方式",
            "lifecycle_state": "项目状态",
            "user_id": "项目负责人",
            "contract_amount": "合同总额",
            "dashboard_progress_rate": "进度(%)",
            "write_date": "更新时间",
        },
        "row_primary": "name",
        "row_secondary": "",
        "status_field": "lifecycle_state",
        # Keep the standard ordering and labels, while allowing the action's
        # native tree view to remain authoritative for optional columns such
        # as manager_id. A model-wide strict projection makes those columns
        # impossible to enable from the column settings UI.
        "strict_columns": False,
    }
)
register_legacy_standard_list_profile(
    {
        "profile_key": "project.task.list",
        "model_name": "project.task",
        "columns_order": [
            "name",
            "project_id",
            "user_ids",
            "stage_id",
            "sc_state",
            "date_deadline",
            "priority",
        ],
        "column_labels": {
            "name": "任务名称",
            "project_id": "所属项目",
            "user_ids": "执行人",
            "stage_id": "当前阶段",
            "sc_state": "执行状态",
            "date_deadline": "截止日期",
            "priority": "优先级",
        },
        "row_primary": "name",
        "row_secondary": "project_id",
        "status_field": "sc_state",
    }
)


def _sc_text(value) -> str:
    return str(value or "").strip()


_SC_READINESS_LABELS = {
    "ready": "可提交",
    "blocked": "待处理",
    "no_data": "暂无记录",
    "forbidden": "无权限",
}
_SC_READINESS_STATES = {
    "ready": "success",
    "blocked": "info",
    "no_data": "empty",
    "forbidden": "error",
}


def _sc_positive_int(value, fallback=0):
    try:
        parsed = int(value)
        if parsed > 0:
            return parsed
    except Exception:
        pass
    return fallback


def _sc_inject_submission_readiness_notice(env, out, source):
    """Compute and publish the submission-readiness page-header notice.

    Owned by P1 (smart_construction_core): the industry models, lifecycle
    states and the readiness service belong here, not in the P0 assembler.
    P0 keeps the generic notice contract, the visible-position traversal and
    the body-occurrence suppression helpers, which this layer reuses.
    """
    if not isinstance(out, dict) or not isinstance(source, dict):
        return
    ui = source.get("ui") if isinstance(source.get("ui"), dict) else {}
    model = _sc_text(source.get("model") or ui.get("model"))
    if model not in ("project.project", "payment.request"):
        return
    if not _has_visible_submission_readiness_body_field(out):
        return
    record_id = _sc_positive_int(
        source.get("record_id") or source.get("recordId")
        or ui.get("record_id") or ui.get("recordId"),
        0,
    )
    visible = record_id == 0
    if record_id:
        try:
            record = env[model].browse(record_id).exists()
            if model == "project.project":
                visible = (
                    _sc_text(record.lifecycle_state) == "draft"
                    and _sc_text(record.sc_approval_state) == "draft"
                )
            else:
                visible = _sc_text(record.state) in ("draft", "rejected")
        except Exception:
            visible = False
    try:
        from odoo.addons.smart_construction_core.services.baseline_readiness import build_readiness
        result = build_readiness(env, model, record_id or None)
    except Exception:
        return
    status = _sc_text(result.get("status"))
    next_step = result.get("next_step") if isinstance(result.get("next_step"), dict) else {}
    out.setdefault("noticeContract", {})["submissionReadiness"] = {
        "visible": bool(visible),
        "status": status,
        "statusLabel": _SC_READINESS_LABELS.get(status, status),
        "state": _SC_READINESS_STATES.get(status, "info"),
        "message": _sc_text(result.get("message")),
        "nextStep": _sc_text(next_step.get("label")),
        "nextStepAction": _sc_text(next_step.get("action")),
        "reasonCode": _sc_text(result.get("reason_code")),
        "sourceAuthority": "smart_construction_core.services.baseline_readiness.build_readiness",
    }
    _suppress_notice_owned_body_fields(out)


def _sc_explicit_source_view_id(source: dict, head: dict | None = None, context: dict | None = None) -> int:
    head = head if isinstance(head, dict) else {}
    context = context if isinstance(context, dict) else {}
    meta = context.get("meta") if isinstance(context.get("meta"), dict) else {}
    params = meta.get("params") if isinstance(meta.get("params"), dict) else {}
    views = source.get("views") if isinstance(source.get("views"), dict) else {}
    form = views.get("form") if isinstance(views.get("form"), dict) else {}
    form_meta = form.get("meta") if isinstance(form.get("meta"), dict) else {}
    projection_identity = (
        form_meta.get("projection_identity")
        if isinstance(form_meta.get("projection_identity"), dict)
        else {}
    )
    for value in (
        source.get("source_view_id"),
        source.get("view_id"),
        source.get("viewId"),
        head.get("source_view_id"),
        head.get("view_id"),
        head.get("viewId"),
        params.get("view_id"),
        params.get("viewId"),
        projection_identity.get("source_view_id"),
    ):
        try:
            view_id = int(value or 0)
        except (TypeError, ValueError):
            continue
        if view_id > 0:
            return view_id
    return 0


def _sc_field_code(node: dict) -> str:
    return _project_layout.sc_field_code(node)


def _sc_set_project_label(node: dict, field_name: str, label: str) -> None:
    _project_layout.sc_set_project_label(node, field_name, label)


def _sc_prune_and_label_project_nodes(value):
    return _project_layout.sc_prune_and_label_project_nodes(value)


def _sc_project_field_widget(field_name: str, label: str, field_type: str, *, relation: str = "") -> dict:
    return _project_layout.sc_project_field_widget(field_name, label, field_type, relation=relation)


def _sc_project_field_node(field_name: str, label: str, field_type: str, *, relation: str = "") -> dict:
    return _project_layout.sc_project_field_node(field_name, label, field_type, relation=relation)


def _sc_node_has_field(value, field_name: str) -> bool:
    return _project_layout.sc_node_has_field(value, field_name)


def _sc_append_project_responsibility_group(contract: dict, *, include_collaborators: bool) -> None:
    group = _project_layout.sc_append_project_responsibility_group(
        contract,
        include_collaborators=include_collaborators,
    )
    # This layer appends the group after the post-projection boundary has run,
    # so the platform's container layout declaration is published here through
    # the assembler's one rule instead of the pure helper importing a runtime.
    if group is not None:
        declare_container_columns(group)


def smart_core_finalize_unified_page_contract_v2(env, contract, context):
    if not isinstance(contract, dict):
        return None
    context = context if isinstance(context, dict) else {}
    source = context.get("source_contract") if isinstance(context.get("source_contract"), dict) else {}
    head = source.get("head") if isinstance(source.get("head"), dict) else {}
    page_info = contract.get("pageInfo") if isinstance(contract.get("pageInfo"), dict) else {}
    model = _sc_text(source.get("model") or head.get("model") or page_info.get("model"))
    view_type = _sc_text(
        source.get("view_type")
        or head.get("view_type")
        or (context or {}).get("view_type")
        or page_info.get("viewType")
    ).lower()
    out = deepcopy(contract)
    layout_contract = out.get("layoutContract") if isinstance(out.get("layoutContract"), dict) else {}
    layout_contract.pop("componentRegistry", None)
    out["layoutContract"] = layout_contract
    _sc_inject_submission_readiness_notice(env, out, source)
    if model == "construction.work.breakdown" and view_type in {"tree", "list"}:
        source_context = source.get("context") if isinstance(source.get("context"), dict) else {}
        if not source_context:
            meta = context.get("meta") if isinstance(context.get("meta"), dict) else {}
            params = meta.get("params") if isinstance(meta.get("params"), dict) else {}
            source_context = params.get("context") if isinstance(params.get("context"), dict) else {}
            if not source_context and isinstance(params.get("context_raw"), str):
                try:
                    parsed_context = safe_eval(params["context_raw"], {})
                except Exception:
                    parsed_context = {}
                source_context = parsed_context if isinstance(parsed_context, dict) else {}
        hierarchy_governance = smart_core_hierarchy_governance(
            env, model, source_context, source,
        )
        if isinstance(hierarchy_governance, dict):
            layout = out.get("layoutContract") if isinstance(out.get("layoutContract"), dict) else {}
            list_profile = layout.get("listProfile") if isinstance(layout.get("listProfile"), dict) else {}
            presentation = list_profile.get("collection_presentation") if isinstance(list_profile.get("collection_presentation"), dict) else {}
            config = presentation.get("config") if isinstance(presentation.get("config"), dict) else {}
            config["governance"] = hierarchy_governance
            presentation["config"] = config
            list_profile["collection_presentation"] = presentation
            layout["listProfile"] = list_profile
            out["layoutContract"] = layout
    _sc_apply_plan_workflow_denial(env, out, source, model=model)
    inject_financial_workspace_runtime(
        env, out, source, head, context, model, view_type, smart_core_form_business_actions,
    )
    _contract_normalizers.normalize_declared_field_presentation(
        out,
        model=model,
        view_type=view_type,
    )
    return out if out != contract else None


def smart_core_normalize_projected_contract_data(env, data, context):
    del env, context
    if not isinstance(data, dict):
        return None
    # ``general_contract_tax_contract`` is the only normalizer applied here and
    # it is a no-op unless the request is the general-contract form carrying
    # ``tax_id``.  Copying the whole projected source graph before that check
    # made every other form pay a full deepcopy for a no-op (measured at about
    # 147 ms on a record form).  Decide on the authoritative input first, then
    # isolate the graph only when the normalizer can actually change it.
    model = _sc_text(
        data.get("model")
        or ((data.get("head") or {}).get("model") if isinstance(data.get("head"), dict) else "")
    )
    fields = data.get("fields") if isinstance(data.get("fields"), dict) else {}
    if model != "sc.general.contract" or "tax_id" not in fields:
        return None
    out = deepcopy(data)
    _sc_general_contract_tax_contract(out)
    return out if out != data else None


def smart_core_normalize_unified_page_contract_v2(env, contract, context):
    del env, contract, context
    # Native Unified Page Contract V2 is already canonical.  Industry
    # projected-data compatibility normalizers must not rebuild its layout or
    # synthesize name-level widget status rows.
    return None


def _sc_field_name(node: Any) -> str:
    return _contract_helpers.sc_field_name(node)


def _sc_collect_field_nodes(nodes: Any, existing: dict[str, dict[str, Any]]) -> None:
    _contract_helpers.sc_collect_field_nodes(nodes, existing)


def _sc_hide_v2_widget_field(contract: dict[str, Any], field_name: str) -> None:
    """在 ui.contract.v2 契约的 layoutContract.containerTree 中隐藏指定字段的 widget。
    遍历所有 container 的 widgetList，找到 fieldCode 匹配的 widget，
    设置 componentConfig.surfaceRole = "hidden"。
    """
    if not isinstance(contract, dict):
        return
    layout = contract.get("layoutContract")
    if not isinstance(layout, dict):
        return
    container_tree = layout.get("containerTree")
    if not isinstance(container_tree, list):
        return

    def _hide_in_widgets(widgets: list[Any]) -> None:
        for widget in widgets:
            if not isinstance(widget, dict):
                continue
            widget_field = str(widget.get("fieldCode") or widget.get("field_code") or "").strip()
            if widget_field == field_name:
                component_config = widget.get("componentConfig")
                if not isinstance(component_config, dict):
                    component_config = {}
                component_config["surfaceRole"] = "hidden"
                component_config["technical"] = True
                widget["componentConfig"] = component_config

    def _walk_containers(containers: list[Any]) -> None:
        for container in containers:
            if not isinstance(container, dict):
                continue
            widget_list = container.get("widgetList")
            if isinstance(widget_list, list):
                _hide_in_widgets(widget_list)
            children = container.get("children")
            if isinstance(children, list):
                _walk_containers(children)

    _walk_containers(container_tree)


def _sc_set_v2_container_tree(contract: dict[str, Any], container_tree: list[Any]) -> None:
    _contract_helpers.sc_set_v2_container_tree(contract, container_tree)


def _sc_set_v2_widget_status(contract: dict[str, Any], widget_status: list[dict[str, Any]]) -> None:
    _contract_helpers.sc_set_v2_widget_status(contract, widget_status)


def _sc_set_v2_governance_patch(contract: dict[str, Any], key: str, patch: dict[str, Any]) -> None:
    _contract_helpers.sc_set_v2_governance_patch(contract, key, patch)


def _sc_replace_contract_content(contract: dict[str, Any], replacement: dict[str, Any]) -> None:
    _contract_helpers.sc_replace_contract_content(contract, replacement)


def _sc_general_contract_tax_contract(contract: dict[str, Any], source_contract: dict[str, Any] | None = None) -> None:
    _contract_normalizers.general_contract_tax_contract(contract, source_contract=source_contract)


def _sc_form_layout_governance(source_contract: dict[str, Any] | None) -> dict[str, Any]:
    return _contract_helpers.sc_form_layout_governance(source_contract)


def _sc_form_layout_columns_from_governance(governance: dict[str, Any] | None, title: str = "") -> int:
    return _contract_helpers.sc_form_layout_columns_from_governance(governance, title)


def _sc_apply_form_layout_governance_to_group(node: dict[str, Any], title: str = "", *, source_contract: dict[str, Any] | None = None) -> None:
    _contract_helpers.sc_apply_form_layout_governance_to_group(node, title, source_contract=source_contract)


def _sc_apply_plan_workflow_denial(env, contract, source, *, model):
    """P1 adds only the plan-specific delete denial; P0 owns workflow injection."""
    if model != "sc.plan" or env is None or not getattr(env, "registry", None):
        return
    record_id = (
        source.get("record_id")
        or source.get("recordId")
        or ((source.get("head") or {}).get("record_id") if isinstance(source.get("head"), dict) else None)
    )
    try:
        record_id = int(record_id or 0)
    except Exception:
        record_id = 0
    try:
        if model not in env.registry:
            return
        if record_id <= 0:
            return
        record = env[model].browse(record_id).exists()
        if not record:
            return
        denial = record._plan_unlink_denial()
    except Exception:
        _logger.exception("Failed to apply plan workflow denial for %s,%s", model, record_id)
        return
    if not denial:
        return
    delete_policy = dict((contract.get("actionContract") or {}).get("deletePolicy") or {})
    delete_policy.update({
        "allowed": False,
        "delete_mode": "none",
        "reason_code": "BUSINESS_DOCUMENT_STATE_NOT_DELETABLE",
        "message": denial,
        "denied_reason_code": "BUSINESS_DOCUMENT_STATE_NOT_DELETABLE",
        "denied_message": denial,
    })
    contract.setdefault("actionContract", {})["deletePolicy"] = delete_policy
    capabilities = (
        (contract.get("statusContract") or {})
        .get("globalStatus", {})
        .get("effectiveRecordCapabilities")
    )
    if isinstance(capabilities, dict):
        capabilities["unlink"] = False


def smart_core_workflow_contract_profiles(env):
    """P1 supplies workflow profiles; P0 owns the canonical contract shape."""
    if env is None or not getattr(env, "registry", None):
        return {}
    return env["sc.workflow.contract.service"].profile_by_model()


def smart_core_workflow_contract_evidence(env, record):
    """P1 supplies business evidence; P0 owns approval/action projection."""
    if env is None or not getattr(env, "registry", None) or not record:
        return []
    return env["sc.workflow.contract.service"]._evidence_gate(record)


def smart_core_workflow_approval_required(env, record):
    """Expose configured approval presence without coupling P0 to the P1 model."""
    if env is None or not getattr(env, "registry", None) or not record:
        return False
    if "sc.approval.policy" not in env:
        return False
    company = getattr(record, "company_id", False) or env.company
    return bool(env["sc.approval.policy"].is_approval_required(record._name, company=company))


ROLE_SURFACE_OVERRIDES = _policy_maps.ROLE_SURFACE_OVERRIDES

def _contract_role_surface_overrides() -> dict:
    """Role landing surface projected from the versioned product contract.

    The released role landing policy is contract data; the code map above keeps
    the menu/exposure declarations plus a declared baseline landing that the
    contract must cover.  Landing candidates are always taken from the contract
    so adjusting the first hop stays a metadata change with zero code drift.
    """
    overrides, _receipt = _role_surface_contract.apply_contract_role_landing(ROLE_SURFACE_OVERRIDES)
    return overrides

ROLE_GROUPS_EXPLICIT = _policy_maps.ROLE_GROUPS_EXPLICIT

ROLE_GROUPS_CAPABILITY_FALLBACK = _policy_maps.ROLE_GROUPS_CAPABILITY_FALLBACK

ROLE_PRECEDENCE = _policy_maps.ROLE_PRECEDENCE

NAV_MENU_SCENE_MAP = _policy_maps.NAV_MENU_SCENE_MAP

NAV_ACTION_SCENE_MAP = _policy_maps.NAV_ACTION_SCENE_MAP

NAV_MODEL_VIEW_SCENE_MAP = _policy_maps.NAV_MODEL_VIEW_SCENE_MAP

SERVER_ACTION_WINDOW_MAP = _policy_maps.SERVER_ACTION_WINDOW_MAP

FILE_ATTACHMENT_ALLOWED_MODEL_EXACT = _policy_maps.FILE_ATTACHMENT_ALLOWED_MODEL_EXACT
FILE_ATTACHMENT_ALLOWED_MODEL_PREFIXES = _policy_maps.FILE_ATTACHMENT_ALLOWED_MODEL_PREFIXES
FILE_ATTACHMENT_ALLOWED_LEGACY_MODEL_PREFIXES = _policy_maps.FILE_ATTACHMENT_ALLOWED_LEGACY_MODEL_PREFIXES
FILE_ATTACHMENT_EXCLUDED_MODEL_PREFIXES = _policy_maps.FILE_ATTACHMENT_EXCLUDED_MODEL_PREFIXES
FILE_UPLOAD_ALLOWED_MODELS = _policy_maps.FILE_UPLOAD_ALLOWED_MODELS
FILE_DOWNLOAD_ALLOWED_MODELS = _policy_maps.FILE_DOWNLOAD_ALLOWED_MODELS
LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL = _policy_maps.LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL
BUSINESS_LIST_DEFAULT_VISIBILITY_BY_MODEL = _policy_maps.BUSINESS_LIST_DEFAULT_VISIBILITY_BY_MODEL

register_legacy_standard_list_profile({
    "profile_key": "payment.request.list",
    "model_name": "payment.request",
    "columns_order": [
        "state", "name", "date_request",
        "project_name_display", "payee_unit_display", "payment_basis_type",
        "payee_account_completeness",
        "request_amount_display", "actual_payee_unit_display",
        "payer_unit_display", "actual_paid_amount_display", "cost_type_display",
        "note_display", "payment_account_no_display", "amount_uppercase_display",
        "payee_account_name_display", "payee_bank_name_display",
        "payee_account_no_display", "attachment_ids",
    ],
    "column_labels": {
        "state": "单据状态", "name": "单据编号",
        "date_request": "申请日期", "project_name_display": "项目名称",
        "payee_unit_display": "收款单位", "payment_basis_type": "付款依据",
        "payee_account_completeness": "账户完整度",
        "request_amount_display": "申请付款金额",
        "actual_payee_unit_display": "实际收款单位",
        "payer_unit_display": "付款单位",
        "actual_paid_amount_display": "实际付款金额",
        "cost_type_display": "类型（成本）", "note_display": "备注",
        "payment_account_no_display": "付款账号",
        "amount_uppercase_display": "金额大写", "payee_account_name_display": "户名",
        "payee_bank_name_display": "开户行", "payee_account_no_display": "账号",
        "attachment_ids": "附件",
    },
    "row_primary": "name",
    "row_secondary": "project_name_display",
    "status_field": "state",
})

register_legacy_standard_list_profile({
    "profile_key": "tax_deduction_registration.list",
    "model_name": "sc.tax.deduction.registration",
    "columns_order": [
        "state", "document_no", "is_transfer_out", "project_id",
        "partner_id", "invoice_no", "deduction_tax_amount",
        "deduction_amount", "deduction_surcharge_amount", "note",
        "creator_name", "document_date",
    ],
    "column_labels": {
        "state": "单据状态", "document_no": "单据编号",
        "is_transfer_out": "是否转出", "project_id": "项目名称",
        "partner_id": "开票单位", "invoice_no": "发票号",
        "deduction_tax_amount": "抵扣税额", "deduction_amount": "抵扣总额",
        "deduction_surcharge_amount": "抵扣附加税", "note": "备注",
        "creator_name": "录入人", "document_date": "单据日期",
    },
    "row_primary": "document_no",
    "row_secondary": "project_id",
    "status_field": "state",
})

register_legacy_standard_list_profile({
    "profile_key": "project.material.plan.list",
    "model_name": "project.material.plan",
    "columns_order": ["name", "project_id", "date_plan", "state"],
    "column_labels": {
        "name": "单号",
        "project_id": "项目",
        "date_plan": "需用日期",
        "state": "状态",
    },
    "row_primary": "name",
    "row_secondary": "project_id",
    "status_field": "state",
})

API_DATA_WRITE_ALLOWLIST = _policy_maps.API_DATA_WRITE_ALLOWLIST
API_DATA_MUTATION_POLICIES = _policy_maps.API_DATA_MUTATION_POLICIES

DRAFT_DELETE_ALLOWED_STATES = _policy_maps.DRAFT_DELETE_ALLOWED_STATES




API_DATA_DRAFT_UNLINK_POLICIES = _policy_maps.API_DATA_DRAFT_UNLINK_POLICIES
API_DATA_UNLINK_POLICIES = _policy_maps.API_DATA_UNLINK_POLICIES
API_DATA_UNLINK_ALLOWED_MODELS = _policy_maps.API_DATA_UNLINK_ALLOWED_MODELS

MODEL_CODE_MAPPING = _policy_maps.MODEL_CODE_MAPPING

CRITICAL_SCENE_TARGET_OVERRIDES = _policy_maps.CRITICAL_SCENE_TARGET_OVERRIDES

CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES = _policy_maps.CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES
INDUSTRY_CREATE_FIELD_FALLBACKS = _policy_maps.INDUSTRY_CREATE_FIELD_FALLBACKS

def _as_text(value: Any) -> str:
    return _system_init_rows.as_text(value)


def _safe_search_read(env, model_name: str, domain: List[Any], fields: List[str], limit: int = 6) -> List[Dict[str, Any]]:
    return _system_init_rows.safe_search_read(env, model_name, domain, fields, limit=limit)


def _model_has_field(env, model_name: str, field_name: str) -> bool:
    return _system_init_rows.model_has_field(env, model_name, field_name)


def _step_status_label(status: str) -> str:
    return _system_init_rows.step_status_label(status)


def _build_enterprise_enablement_contract(env, user) -> Dict[str, Any]:
    return _system_init_rows.build_enterprise_enablement_contract(env, user)


def _build_task_action_rows(env, user) -> List[Dict[str, Any]]:
    return _system_init_rows.build_task_action_rows(env, user)


def _build_payment_action_rows(env) -> List[Dict[str, Any]]:
    return _system_init_rows.build_payment_action_rows(env)


def _build_risk_action_rows(env) -> List[Dict[str, Any]]:
    return _system_init_rows.build_risk_action_rows(env)


def _build_project_action_rows(env, user) -> List[Dict[str, Any]]:
    return _system_init_rows.build_project_action_rows(env, user)


def _build_home_object_rows(env) -> List[Dict[str, Any]]:
    return _system_init_rows.build_home_object_rows(env)


def _contract_role_catalog_maps() -> tuple[dict, dict]:
    """Project the versioned role catalog over the code-declared role maps.

    The shipped default role set and every role's group binding are contract
    data; the code map below stays as the declared baseline that the contract
    must cover, and as the fail-safe fallback when the contract is unreadable.
    A runtime may therefore extend the role set (bound to real res.groups)
    without a code change, and a role can never widen real group visibility.
    """
    base = {
        "role_precedence": ROLE_PRECEDENCE,
        "role_groups_explicit": ROLE_GROUPS_EXPLICIT,
        "role_groups_capability_fallback": ROLE_GROUPS_CAPABILITY_FALLBACK,
        "role_meta": {
            role: {
                key: meta[key]
                for key in ("label", "identity_role", "exclusive_surface")
                if key in meta
            }
            for role, meta in ROLE_SURFACE_OVERRIDES.items()
            if isinstance(meta, dict)
        },
        "capability_role_codes": (),
        "capability_fallback_order": (),
        "synthetic_role_codes": (),
    }
    return _role_catalog_contract.apply_contract_role_catalog(base)


def smart_core_identity_profile(env):
    del env
    role_catalog_maps, _receipt = _contract_role_catalog_maps()
    return {
        "role_surface_map": _contract_role_surface_overrides(),
        "role_groups_explicit": role_catalog_maps.get("role_groups_explicit") or ROLE_GROUPS_EXPLICIT,
        "role_groups_capability_fallback": role_catalog_maps.get("role_groups_capability_fallback")
        or ROLE_GROUPS_CAPABILITY_FALLBACK,
        "role_precedence": role_catalog_maps.get("role_precedence") or ROLE_PRECEDENCE,
        "role_meta": role_catalog_maps.get("role_meta") or {},
        "capability_role_codes": role_catalog_maps.get("capability_role_codes") or (),
        "capability_fallback_order": role_catalog_maps.get("capability_fallback_order") or (),
        "synthetic_role_codes": role_catalog_maps.get("synthetic_role_codes") or (),
        "role_catalog_receipt": _receipt,
    }


def smart_core_nav_scene_maps(env, *, request_context=None):
    del request_context
    return {
        "menu_scene_map": dict(NAV_MENU_SCENE_MAP),
        "action_xmlid_scene_map": dict(NAV_ACTION_SCENE_MAP),
        "model_view_scene_map": dict(NAV_MODEL_VIEW_SCENE_MAP),
    }


def smart_core_surface_aliases(env):
    del env
    return {
        "construction_pm_v1": "workspace_default_v1",
    }


# P1 policy: the kernel only asks this hook, the role/stage gate lives in it.
smart_core_surface_unregistered_bypass = _surface_bypass.smart_core_surface_unregistered_bypass


def smart_core_runtime_business_config_productization_sources(env):
    del env
    return []


def smart_core_resolve_record_context_config(env, params):
    del env, params
    return {
        "model": "project.project",
        "label": "当前项目",
        "placeholder": "搜索项目名称",
        "icon": "project",
        "selected_id_param": "selected_id",
    }


def smart_core_critical_scene_target_overrides(env):
    return set(CRITICAL_SCENE_TARGET_OVERRIDES)


def smart_core_critical_scene_target_route_overrides(env):
    return dict(CRITICAL_SCENE_TARGET_ROUTE_OVERRIDES)


def get_server_action_window_map_contributions(env):
    return _policy_accessors.get_server_action_window_map_contributions(env)


def get_file_upload_allowed_model_contributions(env):
    return _policy_accessors.get_file_upload_allowed_model_contributions(env)


def get_file_download_allowed_model_contributions(env):
    return _policy_accessors.get_file_download_allowed_model_contributions(env)


def _business_attachment_allowed_models(env):
    return _policy_accessors.business_attachment_allowed_models(env)


def get_api_data_write_allowlist_contributions(env):
    return _policy_accessors.get_api_data_write_allowlist_contributions(env)


def get_api_data_mutation_policy_contribution(env, model_name: str, op: str):
    return _policy_accessors.get_api_data_mutation_policy_contribution(env, model_name, op)


def _is_contract_tax_rate_quick_create(env, vals: dict) -> bool:
    return _policy_accessors.is_contract_tax_rate_quick_create(env, vals)


def get_intent_permission_model_acl_policy_contribution(env, intent_name: str, model_name: str, access_mode: str, params: dict):
    return _policy_accessors.get_intent_permission_model_acl_policy_contribution(env, intent_name, model_name, access_mode, params)


def get_api_data_create_execution_policy_contribution(env, model_name: str, vals: dict, ctx: dict, params: dict):
    return _policy_accessors.get_api_data_create_execution_policy_contribution(env, model_name, vals, ctx, params)


def get_api_data_unlink_allowed_model_contributions(env):
    return _policy_accessors.get_api_data_unlink_allowed_model_contributions(env)


def get_model_code_mapping_contributions(env):
    return _policy_accessors.get_model_code_mapping_contributions(env)


def _dictionary_fields(env) -> List[str]:
    return _system_init_rows.dictionary_fields(env)


def _build_role_entry_contract_rows(env) -> List[Dict[str, Any]]:
    return _system_init_rows.build_role_entry_contract_rows(env)


def _build_home_block_contract_rows(env) -> List[Dict[str, Any]]:
    return _system_init_rows.build_home_block_contract_rows(env)


def get_intent_handler_contributions():
    """Return construction intent handler contributions for platform loader."""
    return _intent_handlers.get_intent_handler_contributions()


def get_platform_capability_explorer_scope(env):
    from odoo.addons.smart_construction_core.services.platform_capability_explorer_contributions import (
        get_platform_capability_explorer_scope as get_scope,
    )

    return get_scope(env)


def get_platform_capability_explorer_contributions(
    env,
    menu_ids,
    menu_xmlids,
    catalog_scope=None,
):
    from odoo.addons.smart_construction_core.services.platform_capability_explorer_contributions import (
        get_platform_capability_explorer_contributions as get_contributions,
    )

    return get_contributions(
        env,
        menu_ids,
        menu_xmlids,
        catalog_scope=catalog_scope,
    )


def smart_core_register(registry):
    """Compatibility loader for smart_core.core.extension_loader."""
    if not isinstance(registry, dict):
        return
    try:
        from odoo.addons.smart_construction_core.handlers.project_dashboard import (
            ProjectDashboardHandler,
        )

        registry["project.dashboard"] = ProjectDashboardHandler
    except Exception as exc:
        _logger.warning("[smart_core_register] skip project.dashboard explicit registration: %s", exc)
    for item in get_intent_handler_contributions():
        if not isinstance(item, dict):
            continue
        intent_name = str(item.get("intent") or "").strip()
        handler = item.get("handler")
        if intent_name and handler is not None:
            registry[intent_name] = handler


def get_capability_contributions(
    env,
    user,
    *,
    published_authority=None,
    request_context=None,
):
    try:
        from odoo.addons.smart_construction_core.services.capability_registry import (
            list_capabilities_for_user as registry_list_capabilities_for_user,
        )
    except Exception:
        return []
    try:
        capabilities = registry_list_capabilities_for_user(
            env,
            user,
            published_authority=published_authority,
            request_context=request_context,
        )
    except Exception:
        return []
    return _capability_rows.normalize_capability_rows(capabilities)


def get_capability_contributions_with_timings(
    env,
    user,
    *,
    published_authority=None,
    request_context=None,
):
    try:
        from odoo.addons.smart_construction_core.services.capability_registry import (
            list_capabilities_for_user_with_timings as registry_list_capabilities_for_user_with_timings,
        )
    except Exception:
        return [], {}
    try:
        capabilities, timings_ms = registry_list_capabilities_for_user_with_timings(
            env,
            user,
            published_authority=published_authority,
            request_context=request_context,
        )
    except Exception:
        return [], {}
    return (
        _capability_rows.normalize_capability_rows(capabilities),
        timings_ms if isinstance(timings_ms, dict) else {},
    )


def get_capability_group_contributions(env):
    del env
    try:
        from odoo.addons.smart_construction_core.services.capability_registry import CAPABILITY_GROUPS
    except Exception:
        return []
    out = []
    for item in CAPABILITY_GROUPS:
        if not isinstance(item, dict):
            continue
        row = dict(item)
        row.setdefault("source_module", "smart_construction_core")
        out.append(row)
    return out


def smart_core_list_capabilities_for_user(
    env,
    user,
    *,
    published_authority=None,
    request_context=None,
):
    """Compatibility hook consumed by smart_core capability provider."""
    return get_capability_contributions(
        env,
        user,
        published_authority=published_authority,
        request_context=request_context,
    )


def smart_core_list_capabilities_for_user_with_timings(
    env,
    user,
    *,
    published_authority=None,
    request_context=None,
):
    """Expose capability projection stages to the startup provider."""
    return get_capability_contributions_with_timings(
        env,
        user,
        published_authority=published_authority,
        request_context=request_context,
    )


def smart_core_capability_groups(env):
    """Compatibility hook consumed by smart_core capability provider."""
    return get_capability_group_contributions(env)


CREATE_DEFAULT_SKIP_FIELDS = _policy_maps.CREATE_DEFAULT_SKIP_FIELDS
get_create_field_fallback_contributions = _policy_accessors.get_create_field_fallback_contributions
smart_core_create_field_fallbacks = _policy_accessors.smart_core_create_field_fallbacks
get_create_default_skip_field_contributions = _policy_accessors.get_create_default_skip_field_contributions
smart_core_create_default_skip_fields = _policy_accessors.smart_core_create_default_skip_fields


def smart_core_form_business_actions(env, model_name, record_id, contract):
    """Return model-level business action semantics for form contracts."""
    del contract
    try:
        return build_financial_form_business_actions(env, model_name, record_id)
    except FormConfigurationError:
        raise
    except Exception:
        return None


RUNTIME_AUDIT_CAPABILITY = "governance.runtime.audit"


def _runtime_audit_authorization(env):
    try:
        from odoo.addons.smart_construction_core.services.capability_registry import (
            capability_authorization_for_user,
        )
        return capability_authorization_for_user(env.user, RUNTIME_AUDIT_CAPABILITY)
    except Exception:
        return {
            "capability": RUNTIME_AUDIT_CAPABILITY,
            "state": "deny",
            "reason_code": "AUTHORIZATION_RESOLUTION_FAILED",
            "reason": "审计区域授权解析失败",
        }


def smart_core_authorize_collaboration_audit(env, model_name, res_id):
    """Authorize timeline audit reads from the same product capability."""
    del model_name, res_id
    authorization = _runtime_audit_authorization(env)
    return {
        "allowed": authorization.get("state") == "allow",
        "authorization": authorization,
    }


def smart_core_form_structure_surface_policy(env, model_name, capabilities):
    """Declare the product form surfaces and the role entitlement of each.

    ``协作记录`` is a model-capability region.  ``历史审计`` is not: it is a
    role-gated sub-region of the collaboration surface, so a record that has
    audit events must still hide the region from a role without the audit
    capability, and an authorized role sees it even before events exist.  The
    entitlement reuses the published capability registry, which is also the
    authority behind ``system.init.capabilities``.
    """
    del model_name
    caps = capabilities if isinstance(capabilities, dict) else {}
    if not (caps.get("collaboration") or caps.get("attachments")):
        return []
    authorization = _runtime_audit_authorization(env)
    return [{
        "surface": "activity",
        "title": "协作记录",
        "role": "activity",
        "contentKind": "collaboration-panel",
        "sourceIdentity": "collaboration-panel",
        "capabilities": {
            "timeline": bool(caps.get("collaboration")),
            "remarks": bool(caps.get("remarks")),
            "attachments": bool(caps.get("attachments")),
        },
        "audit": {
            "title": "历史审计",
            "contentKind": "audit-timeline",
            "sourceIdentity": "professional-audit-timeline",
            "authorization": authorization,
        },
    }]


def smart_core_hierarchy_governance(env, model_name, context, contract):
    """Project authoritative governance facts into the generic hierarchy shell."""
    del contract
    if str(model_name or "").strip() != "construction.work.breakdown":
        return None
    context = context if isinstance(context, dict) else {}
    try:
        plan_id = int(context.get("default_plan_id") or 0)
    except (TypeError, ValueError):
        plan_id = 0
    if plan_id <= 0:
        return None
    plan = env["construction.wbs.plan"].browse(plan_id).exists()
    if not plan:
        return None
    plan.check_access_rights("read")
    plan.check_access_rule("read")
    return plan._governance_contract()


def get_system_init_fact_contributions(env, user, context=None):
    """Return construction system.init facts contribution payload."""
    context = context if isinstance(context, dict) else {}
    try:
        module_facts = {
            "role_surface_override_provider": _hook_facts.role_surface_override_provider(
                _contract_role_surface_overrides()
            ),
        }

        if context.get("include_workspace_collections") is not False:
            task_rows = _build_task_action_rows(env, user)
            payment_rows = _build_payment_action_rows(env)
            risk_rows = _build_risk_action_rows(env)
            project_rows = _build_project_action_rows(env, user)
            home_object_rows = _build_home_object_rows(env)

            module_facts["workspace_collections"] = {
                "task_items": task_rows,
                "payment_requests": payment_rows,
                "risk_actions": risk_rows,
                "project_actions": project_rows,
                "home_objects": home_object_rows,
            }
            module_facts["workspace_collection_export_keys"] = [
                "task_items",
                "payment_requests",
                "risk_actions",
                "project_actions",
                "home_objects",
            ]

            module_facts["workspace_business_source"] = {
                "task_items": len(task_rows),
                "payment_requests": len(payment_rows),
                "risk_actions": len(risk_rows),
                "project_actions": len(project_rows),
                "home_objects": len(home_object_rows),
            }

        role_entries = _build_role_entry_contract_rows(env)
        if role_entries:
            module_facts["role_entries"] = role_entries

        home_blocks = _build_home_block_contract_rows(env)
        if home_blocks:
            module_facts["home_blocks"] = home_blocks

        enterprise_enablement = _build_enterprise_enablement_contract(env, user)
        if enterprise_enablement:
            module_facts["enterprise_enablement"] = enterprise_enablement

        return {
            "module": "smart_construction_core",
            "facts": module_facts,
            "collections": module_facts.get("workspace_collections") or {},
            "meta": {
                "source": "smart_construction_core",
                "status": "active",
            },
        }
    except Exception as exc:
        _logger.warning("[get_system_init_fact_contributions] failed: %s", exc)
        return None


def smart_core_extend_system_init(data, env, user):
    """Compatibility hook: write construction facts only under data['ext_facts']."""
    if not isinstance(data, dict):
        return data

    ext_facts = data.get("ext_facts")
    if not isinstance(ext_facts, dict):
        ext_facts = {}
    module_key = "smart_construction_core"
    if not isinstance(ext_facts.get(module_key), dict):
        contribution = get_system_init_fact_contributions(env, user)
        if isinstance(contribution, dict):
            module_key = str(contribution.get("module") or module_key).strip() or module_key
            facts_payload = contribution.get("facts") if isinstance(contribution.get("facts"), dict) else {}
            ext_facts[module_key] = dict(facts_payload)
    data["ext_facts"] = ext_facts
    return _system_init_rows.apply_system_init_profile_overrides(data)


def smart_core_scenario_surface_projection(
    env,
    nav,
    route_authority=None,
    *,
    request_context=None,
):
    """Project the scenario product surface over the final authorized navigation.

    Returns ``None`` on any failure so the caller keeps the legacy navigation
    contract untouched. This hook never resolves actions, never grants
    authority and never fabricates a partial tree: it only regroups the
    authorized leaves that the P0 delivery already produced.
    """
    try:
        from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
            project_authorized_nav_with_env,
        )
        return project_authorized_nav_with_env(
            env,
            nav=nav,
            route_authority=route_authority,
            request_context=request_context,
        )
    except Exception:
        return None


def smart_core_product_scene_composition(env, policy):
    """Return the maintained P1 business-scenario composition for a product draft."""
    if not isinstance(policy, dict):
        return None
    product_key = str(policy.get("product_key") or "").strip()
    base_key = str(policy.get("base_product_key") or "").strip()
    if base_key != "construction" and not product_key.startswith("construction."):
        return None
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import (
        load_maintained_runtime_surface,
    )
    return load_maintained_runtime_surface(env)


def smart_core_business_scenario_maintenance(env, identity):
    """Declare the P1-owned maintenance entry for construction product drafts."""
    del env
    identity = identity if isinstance(identity, dict) else {}
    product_key = str(identity.get("product_key") or "").strip()
    base_key = str(identity.get("base_product_key") or "").strip()
    if base_key != "construction" and not product_key.startswith("construction."):
        return None
    return {
        "provider": "smart_construction_core",
        "action_xmlid": "smart_construction_core.action_sc_product_scenario",
        "menu_xmlid": (
            "smart_construction_core.menu_sc_product_scenario_business_config"
        ),
        "model": "sc.product.scenario",
        "scope": {
            "kind": "shared_maintenance_library",
            "label": "当前维护库共享业务场景定义",
            "applies_to": "construction_product_drafts_in_this_maintenance_database",
            "filter_by_current_product": False,
        },
    }


def smart_core_server_action_window_map(env):
    return get_server_action_window_map_contributions(env)


def smart_core_file_upload_allowed_models(env):
    return get_file_upload_allowed_model_contributions(env)


def smart_core_file_download_allowed_models(env):
    return get_file_download_allowed_model_contributions(env)


def smart_core_file_download_auth_subject(env, attachment, current_subject):
    del current_subject
    try:
        if "payment.request" not in env:
            return None
        parent_request = env["payment.request"].sudo().search(
            [("attachment_ids", "in", attachment.id)],
            limit=1,
        )
    except Exception:
        return None
    if not parent_request:
        return None
    return {"model": "payment.request", "res_id": parent_request.id}


def smart_core_legacy_visible_business_column_labels(env):
    del env
    return LEGACY_VISIBLE_BUSINESS_COLUMN_LABELS_BY_MODEL


def smart_core_business_list_default_visibility(env):
    del env
    return BUSINESS_LIST_DEFAULT_VISIBILITY_BY_MODEL


def smart_core_api_data_write_allowlist(env):
    return get_api_data_write_allowlist_contributions(env)


def smart_core_api_data_mutation_policy(env, model_name: str, op: str):
    return get_api_data_mutation_policy_contribution(env, model_name, op)


def smart_core_intent_permission_model_acl_policy(env, intent_name: str, model_name: str, access_mode: str, params: dict):
    return get_intent_permission_model_acl_policy_contribution(env, intent_name, model_name, access_mode, params)


def smart_core_api_data_create_execution_policy(env, model_name: str, vals: dict, ctx: dict, params: dict):
    return get_api_data_create_execution_policy_contribution(env, model_name, vals, ctx, params)


def smart_core_api_data_unlink_allowed_models(env):
    return get_api_data_unlink_allowed_model_contributions(env)


def smart_core_api_data_search_fields(env, model_name: str):
    return _policy_accessors.get_api_data_search_fields(env, model_name)


def smart_core_model_code_mapping(env):
    return get_model_code_mapping_contributions(env)


USER_CONFIRMED_FORMAL_LIST_ACTION_XMLIDS = {
    "smart_construction_core.action_project_material_plan",
    "smart_construction_core.action_sc_labor_usage_ticket",
    "smart_construction_core.action_sc_labor_usage_casual",
    "smart_construction_core.action_sc_equipment_usage_shift_user_confirmed",
    "smart_construction_core.action_sc_material_quote_user_confirmed",
    "smart_construction_core.action_sc_subcontract_request_user_confirmed",
    "smart_construction_core.action_payment_request_user_payment_apply",
    "smart_construction_core.action_sc_payment_execution_partner_payment",
    "smart_construction_core.action_sc_expense_claim_deduction_paid",
    "smart_construction_core.action_sc_expense_claim_deduction_paid_refund",
}


def _user_confirmed_formal_list_action_ids(env):
    ids = set()
    for xmlid in USER_CONFIRMED_FORMAL_LIST_ACTION_XMLIDS:
        rec = env.ref(xmlid, raise_if_not_found=False)
        if rec and rec.exists():
            ids.add(int(rec.id))
    return ids


# The same declaration the contract finalize hook enforces is published to the
# P0 registry, so the list-preference projection reports one verdict for the
# surface instead of a second, more permissive one.  Resolved by external id at
# read time; the industry layer owns the set, P0 only reads it.
register_formal_list_lock({
    "declaration_key": "user_confirmed_formal_list_lock",
    "action_xmlids": sorted(USER_CONFIRMED_FORMAL_LIST_ACTION_XMLIDS),
    "scope": "ui_only",
    "allow_visibility": False,
    "allow_order": False,
    "allow_width": False,
    "source": "smart_construction_core.user_confirmed_formal_list_lock",
})


def smart_core_finalize_projected_contract_data(env, data, context):
    if not isinstance(data, dict):
        return None
    head = data.get("head") if isinstance(data.get("head"), dict) else {}
    model = str(data.get("model") or head.get("model") or "").strip()
    view_type = str(data.get("view_type") or head.get("view_type") or (context or {}).get("view_type") or "").strip().lower()
    if model == "sc.plan" and view_type == "form":
        return _contract_normalizers.restrict_plan_node_structure(data)
    if model == "project.project" and (view_type == "form" or isinstance((data.get("views") or {}).get("form") if isinstance(data.get("views"), dict) else None, dict)):
        if _sc_explicit_source_view_id(data, head, context):
            return None
        projected = dict(data)
        try:
            from odoo.addons.smart_construction_core.services.contract_governance_overrides import (
                _apply_project_ledger_form_surface_governance,
            )

            _apply_project_ledger_form_surface_governance(projected, "user")
            return projected
        except Exception:
            _logger.exception("Failed to finalize project form contract surface")
            return None
    # res.partner 表单表面治理：隐藏国家/地区字段（由省/州级联 domain 自动确定）
    if model == "res.partner" and (view_type == "form" or isinstance((data.get("views") or {}).get("form") if isinstance(data.get("views"), dict) else None, dict)):
        projected = dict(data)
        try:
            from odoo.addons.smart_construction_core.services.contract_governance_overrides import (
                _apply_partner_form_surface_governance,
            )

            _apply_partner_form_surface_governance(projected, "user")
            return projected
        except Exception:
            _logger.exception("Failed to finalize partner form contract surface")
            return None
    try:
        action_id = int(data.get("action_id") or head.get("action_id") or 0)
    except Exception:
        action_id = 0
    list_profile = data.get("list_profile") if isinstance(data.get("list_profile"), dict) else {}
    column_policy = list_profile.get("column_policy") if isinstance(list_profile.get("column_policy"), dict) else {}
    configured_columns = (
        list(list_profile.get("fact_columns") or list_profile.get("columns") or [])
        if str(column_policy.get("reason") or "").strip() == "business_list_config_contract_authoritative"
        else None
    )
    if not action_id or action_id not in _user_confirmed_formal_list_action_ids(env):
        return None
    action = env["ir.actions.act_window"].sudo().browse(action_id)
    if not action.exists() or not action.res_model:
        return None
    try:
        view_contract = (
            env["app.view.config"]
            .with_context(contract_action_id=action_id, contract_projection_readonly=True)
            ._generate_from_fields_view_get(action.res_model, "tree")
            .with_user(env.user)
            .sudo()
            .with_context(contract_action_id=action_id, contract_projection_readonly=True)
            .get_contract_api(filter_runtime=True, check_model_acl=True)
        )
    except Exception:
        _logger.exception("Failed to lock user-confirmed formal list contract for action_id=%s", action_id)
        return None
    if not isinstance(view_contract, dict):
        return None
    try:
        import xml.etree.ElementTree as ET

        view = action.view_id
        arch = view.arch_db if view and view.exists() else ""
        root = ET.fromstring(arch) if arch else None
        fields_get = env[action.res_model].sudo().fields_get()
        locked_columns = []
        locked_schema = []
        locked_order = ""
        if root is not None and root.tag in ("tree", "list"):
            locked_order = str(root.get("default_order") or "").strip()
            for node in root.findall(".//field[@name]"):
                name = str(node.get("name") or "").strip()
                if not name:
                    continue
                if str(node.get("column_invisible") or "").strip() in {"1", "True", "true"}:
                    continue
                meta = fields_get.get(name) or {}
                label = str(node.get("string") or meta.get("string") or name)
                locked_columns.append(name)
                locked_schema.append({
                    "name": name,
                    "label": label,
                    "string": label,
                    "type": meta.get("type") or "char",
                    "widget": node.get("widget") or "",
                    "optional": node.get("optional") or "",
                    "sum": node.get("sum") or "",
                })
                if model == "payment.request" and name == "request_amount_display":
                    # The formal payment list presents a product-facing amount
                    # field, while payment.request.amount remains the monetary
                    # fact authority.  Preserve that relationship explicitly so
                    # the generic list runtime can calculate both the current
                    # page subtotal and the filtered result total without
                    # parsing formatted display text.
                    locked_schema[-1].update({
                        "display_field": "request_amount_display",
                        "value_field": "amount",
                        "aggregation_field": "amount",
                        "data_type": "monetary",
                        "currency_field": "currency_id",
                        "aggregate": "sum",
                        "aggregate_label": "申请付款金额合计",
                        "sort_field": "amount",
                        "filter_field": "amount",
                        "export_field": "amount",
                    })
    except Exception:
        _logger.exception("Failed to parse locked tree view for action_id=%s", action_id)
        locked_columns = []
        locked_schema = []
        locked_order = ""

    locked = dict(data)
    views = dict(locked.get("views") if isinstance(locked.get("views"), dict) else {})
    tree = dict(view_contract)
    if locked_columns:
        tree["columns"] = locked_columns
        tree["columns_schema"] = locked_schema
    if locked_order:
        tree["order"] = locked_order
        tree["default_order"] = locked_order
    if configured_columns is not None:
        # Reapply only declared display changes over the formal native baseline.
        # The existing P0 orchestration remains the configuration interpreter.
        from odoo.addons.smart_core.core.view_orchestrator import ViewOrchestrator

        native_names = {row.get("name") for row in tree.get("columns_schema") or [] if isinstance(row, dict)}
        prior_tree = views.get("tree") or views.get("list") or {}
        tree["columns_schema"] = list(tree.get("columns_schema") or []) + [
            dict(row) for row in prior_tree.get("columns_schema") or []
            if isinstance(row, dict) and row.get("name") in configured_columns and row.get("name") not in native_names
        ]
        tree = ViewOrchestrator(env).compose(
            tree, model_name=action.res_model, view_type="tree", action_id=action_id,
        )
        schema_by_name = {
            str(row.get("name") or ""): row
            for row in tree.get("columns_schema") or [] if isinstance(row, dict)
        }
        tree["columns"] = configured_columns
        tree["columns_schema"] = [schema_by_name[name] for name in configured_columns if name in schema_by_name]
    governance = dict(tree.get("governance") if isinstance(tree.get("governance"), dict) else {})
    governance["user_confirmed_formal_list_lock"] = {
        "applied": True,
        "action_id": action_id,
        "source": "action_bound_tree_view",
    }
    tree["governance"] = governance
    views["tree"] = tree
    locked["views"] = views

    fields_map = dict(locked.get("fields") if isinstance(locked.get("fields"), dict) else {})
    for row in tree.get("columns_schema") or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        descriptor = dict(fields_map.get(name) if isinstance(fields_map.get(name), dict) else {})
        label = str(row.get("label") or row.get("string") or descriptor.get("string") or name)
        descriptor.update({
            "name": name,
            "string": label,
            "label": label,
            "type": row.get("type") or descriptor.get("type") or "char",
        })
        fields_map[name] = descriptor
    locked["fields"] = fields_map

    columns = [str(col or "").strip() for col in tree.get("columns") or [] if str(col or "").strip()]
    if columns:
        locked["list_profile"] = {
            **(locked.get("list_profile") if isinstance(locked.get("list_profile"), dict) else {}),
            "columns": columns,
            "column_labels": {
                str(row.get("name") or ""): str(row.get("label") or row.get("string") or row.get("name") or "")
                for row in tree.get("columns_schema") or []
                if isinstance(row, dict) and str(row.get("name") or "").strip()
            },
            "preference_policy": {
                "allow_visibility": False,
                "allow_order": False,
                "allow_width": False,
                "locked_columns": columns,
                "must_request_columns": columns,
            },
        }
    return locked


def smart_core_scene_package_service_class(env):
    del env
    return _service_builders.scene_package_service_class()


def smart_core_scene_governance_service_class(env):
    del env
    return _service_builders.scene_governance_service_class()


def smart_core_describe_project_capabilities(env, project):
    return _service_builders.describe_project_capabilities(env, project)


def smart_core_build_portal_dashboard(env):
    return _service_builders.build_portal_dashboard(env)


def smart_core_build_capability_matrix(env):
    return _service_builders.build_capability_matrix(env)


def smart_core_get_project_insight(env, record, scene):
    return _service_builders.get_project_insight(env, record, scene)


def smart_core_native_view_widget_payload(env, request):
    from .services.project_native_view_widget_payload_service import (
        ProjectNativeViewWidgetPayloadService,
    )

    return ProjectNativeViewWidgetPayloadService(env).build(request)


def smart_core_build_portal_execute_button_contract(env, model, res_id, method):
    return _service_builders.build_portal_execute_button_contract(env, model, res_id, method)


def smart_core_build_project_execution_service(env):
    return _service_builders.build_project_execution_service(env)


def smart_core_build_project_dashboard_service(env):
    return _service_builders.build_project_dashboard_service(env)


def smart_core_build_project_plan_bootstrap_service(env):
    return _service_builders.build_project_plan_bootstrap_service(env)


def smart_core_build_cost_tracking_service(env):
    return _service_builders.build_cost_tracking_service(env)


def smart_core_build_payment_slice_service(env):
    return _service_builders.build_payment_slice_service(env)


def smart_core_build_settlement_slice_service(env):
    return _service_builders.build_settlement_slice_service(env)


def smart_core_business_config_admin_group_xmlids(env):
    del env
    return _hook_facts.business_config_admin_group_xmlids()


def smart_core_menu_config_only_exempt_group_xmlids(env):
    del env
    return ["smart_construction_core.group_sc_business_full"]


def smart_core_business_config_form_settings_refs(env):
    del env
    return _hook_facts.business_config_form_settings_refs()


def smart_core_business_config_approval_policy_refs(env):
    del env
    return _hook_facts.business_config_approval_policy_refs()


def smart_core_business_config_approval_targets(env, model):
    from .services.approval_configuration_targets import approval_configuration_targets
    return approval_configuration_targets(env, model)


def smart_core_native_config_root_menu_xmlid(env):
    del env
    return _hook_facts.native_config_root_menu_xmlid()


def smart_core_native_config_delivery_excluded_menu_xmlids(env):
    del env
    return _hook_facts.native_config_delivery_excluded_menu_xmlids()


def smart_core_native_config_action_entry_target(env, action, menu_id):
    """Bind enterprise initialization to the authenticated company record."""
    expected = env.ref(
        "smart_construction_core.action_sc_enterprise_initialization",
        raise_if_not_found=False,
    )
    if not expected or int(getattr(action, "id", 0) or 0) != int(expected.id):
        return None
    model = str(getattr(action, "res_model", "") or "").strip()
    if model != "res.company":
        return None
    return build_compatibility_entry_target(
        env=env,
        route=f"/r/{model}/{env.company.id}",
        menu_id=menu_id,
        action_id=action.id,
        model=model,
        view_modes=["form"],
        record_id=env.company.id,
        target_type="action",
        delivery_mode="native_config_record_entry",
        entry_intent="explicit_readonly",
    )


def smart_core_lowcode_system_config_menu_xmlids(env):
    del env
    return _hook_facts.lowcode_system_config_menu_xmlids()


def smart_core_lowcode_config_recovery_parent_menu_xmlids(env):
    del env
    return _hook_facts.lowcode_config_recovery_parent_menu_xmlids()


def smart_core_menu_config_recovery_menu_xmlids(env):
    del env
    return _hook_facts.menu_config_recovery_menu_xmlids()


def smart_core_business_root_menu_xmlid(env):
    del env
    return _hook_facts.business_root_menu_xmlid()


def smart_core_relation_entry_policy(env, payload):
    return _relation_entry_policy.smart_core_relation_entry_policy(env, payload)


def smart_core_model_specific_form_contract_policy(env, payload):
    del env
    return _contract_normalizers.model_specific_form_contract_policy(payload)


def smart_core_business_category_policy_bindings(env, payload):
    del env, payload
    return {
        "bindings": [
            {
                "entry_model": "construction.contract.income",
                "category_code": "contract.income",
                "policy_target_model": "construction.contract",
            },
            {
                "entry_model": "construction.contract.expense",
                "category_code": "contract.expense",
                "policy_target_model": "construction.contract",
            },
        ]
    }


def smart_core_form_field_aliases(env, payload):
    del env
    return _contract_normalizers.form_field_aliases(payload)


def smart_core_menu_delivery_token_policy(env):
    del env
    return _hook_facts.menu_delivery_token_policy()


def smart_core_business_nav_group_display_order(env):
    del env
    return _hook_facts.business_nav_group_display_order()


def smart_core_product_policy_catalog_source(env, source_env=None):
    del env
    return _hook_facts.product_policy_catalog_source(source_env=source_env)


def smart_core_product_policy_catalog_base_keys(env):
    del env
    return _hook_facts.product_policy_catalog_base_keys()


def smart_core_default_product_policy_specs(env):
    del env
    return _hook_facts.default_product_policy_specs()


def smart_core_product_policy_catalog_label(env, identity):
    del env
    return _hook_facts.product_policy_catalog_label(identity)


def smart_core_normalize_product_policy(env, policy):
    del env
    return _product_center_policy.normalize_hook_result(policy)


def smart_core_add_catalog_entry_to_product_policy(
    env,
    policy,
    params,
):
    del env
    params = params if isinstance(params, dict) else {}
    return _product_center_policy.add_catalog_entry_to_product_policy(
        policy,
        menu_id=int(params.get("menu_id") or 0),
        center_key=str(params.get("center_key") or "").strip(),
        release_state=str(params.get("release_state") or "preview").strip(),
    )


def smart_core_platform_legacy_ownership_module(env):
    del env
    return _hook_facts.platform_legacy_ownership_module()


def smart_core_resolve_release_actor_role_codes(env, user):
    del env
    return _actor_roles.resolve_release_actor_role_codes(user)


def smart_core_resolve_usage_actor_role_codes(env, user):
    return smart_core_resolve_release_actor_role_codes(env, user)


def smart_core_default_release_snapshot_role_code(env):
    del env
    return _hook_facts.default_release_snapshot_role_code()


def smart_core_industry_extension_module_names(env):
    del env
    return _hook_facts.industry_extension_module_names()


def smart_core_app_shell_contract(env):
    del env
    return _hook_facts.app_shell_contract()


def smart_core_scene_entry_orchestrator_specs(env):
    del env
    return _hook_facts.scene_entry_orchestrator_specs()


def smart_core_user_data_acceptance_nav_contract(env):
    del env
    return _hook_facts.user_data_acceptance_nav_contract()


def smart_core_authorize_work_item_origin(env, origin, **target):
    from .services.review_work_item_service import authorize_review_origin
    allowed = authorize_review_origin(env, origin, **target)
    if allowed is True:
        # Native Tier writes the assigned review under the reviewer identity;
        # its existing server-action callback owns the document transition.
        # This does not grant editing, creation or deletion of the document.
        return {"allowed": True, "record_access_mode": "read"}
    return allowed
