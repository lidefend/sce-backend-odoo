# -*- coding: utf-8 -*-
"""Read-only enterprise initialization domain diagnosis.

This service summarizes existing authoritative facts.  It does not persist a
completion flag, duplicate approval eligibility rules, or mutate configuration.
"""
from __future__ import annotations

from ast import literal_eval
from contextvars import ContextVar
from typing import Any


CONTRACT_VERSION = "enterprise_initialization.v1"
READ_INTENT = "enterprise.initialization.domain.get"
BUSINESS_SCOPE_ROUTE = "/admin/enterprise-initialization/business-scope"

STATUS_LABELS = {
    "ready": "已就绪",
    "not_configured": "待配置",
    "misconfigured": "需处理",
    "runtime_dependent": "待检查",
    "not_applicable": "不适用",
    "forbidden": "当前用户无权查看",
}
FACT_STATE_LABELS = {
    "satisfied": "已满足",
    "missing": "尚未配置",
    "invalid": "配置存在问题",
    "runtime_dependent": "办理时动态判断",
    "not_applicable": "不适用",
}
SEVERITY_LABELS = {
    "error": "配置问题",
    "warning": "提醒",
    "notice": "说明",
}
ISSUE_BLOCKING_LABELS = {
    True: "必须处理",
    False: "建议完善",
}
CATALOG_PRESENTATION = {
    "title": "企业初始化",
    "description": (
        "这里只检查开始使用企业系统的条件；"
        "需要持续修改配置时，请从左侧“产品配置”进入。"
    ),
    "company_context_prefix": "当前公司：",
    "refresh_label": "重新检查",
    "rechecking_label": "正在重新检查…",
    "loading_label": "正在检查企业配置…",
    "error_label": "企业配置检查失败",
    "retry_label": "重试",
    "forbidden_label": "当前账号无权查看企业初始化配置。",
    "issues_label": "需要处理的问题",
    "facts_toggle_template": "查看当前配置（%s 项）",
    "start": {
        "label": "开始使用系统",
        "ready_title": "已具备开始使用条件",
        "ready_description": "企业基础配置已可支持首次使用。",
        "blocked_title": "暂时还不能开始使用",
        "blocked_description": (
            "请先处理上方标记为“必须处理”的事项，再重新检查。"
        ),
    },
}
REQUIRED_FOR_START_REASONS = {
    "company_name": "企业必须能够被明确识别。",
    "company_currency": "企业单据和金额必须具有有效币种。",
    "cost_fact_source": "成本事实来源不能互相冲突。",
    "departments": "员工和业务数据需要归属企业组织。",
    "department_structure": "部门归属异常会导致组织和数据范围错误。",
    "job_department_scope": "岗位关联了无效部门，需要先修正。",
    "employees": "企业至少需要一名能够办理业务的实际员工。",
    "internal_users": "实际员工需要有效的登录账号。",
    "employee_user_link": "员工档案与登录账号需要正确关联。",
    "business_roles": "企业需要有效的业务角色作为授权依据。",
    "role_assignments": "实际员工需要获得业务角色后才能办理业务。",
    "approval_people": "已启用的审批规则必须具有有效审批人员。",
    "approval_execution": "已启用的审批规则必须能够形成有效审批链。",
    "required_dictionary_types": "已选择业务必需的基础字典需要可用。",
    "dictionary_scope_integrity": "范围引用错误的业务字典会产生错误配置。",
    "cost_codes": "已启用成本业务需要可用的成本科目。",
    "cost_source": "已启用成本业务需要唯一的成本归集来源。",
    "budget_types": "已启用成本业务需要可用的预算类型。",
    "product_categories": "已启用物资业务需要可用的材料分类。",
    "units_of_measure": "已启用物资业务需要有效的计量单位。",
    "warehouses": "已启用物资业务需要可用的仓库。",
    "internal_locations": "已启用物资业务需要可用的内部库位。",
    "currency": "财务相关业务必须具有有效公司币种。",
    "accounts": "财务相关业务需要可用的会计科目。",
    "journals": "财务相关业务需要可用的日记账。",
    "project_stages": "已启用项目业务需要至少一个可用项目阶段。",
    "published_scenes": "产品需要交付已发布的业务入口。",
    "installed_scenes": "当前安装需要包含可交付的业务入口。",
    "company_enabled_scenes": "企业需要明确选择准备使用的业务范围。",
    "authorized_scenes": "已选择业务需要至少一名实际员工具备办理权限。",
    "renderable_scenes": "已授权业务入口必须能够实际打开办理。",
}
_INITIALIZATION_REQUEST_CACHE: ContextVar[dict[str, Any] | None] = ContextVar(
    "enterprise_initialization_request_cache",
    default=None,
)

DOMAIN_CATALOG = (
    {
        "domain_id": "D-01",
        "key": "enterprise.identity",
        "label": "企业基本资料",
        "group_key": "foundation",
        "group_label": "企业与组织",
        "sequence": 10,
    },
    {
        "domain_id": "D-02",
        "key": "organization.department",
        "label": "组织部门",
        "group_key": "foundation",
        "group_label": "企业与组织",
        "sequence": 30,
    },
    {
        "domain_id": "D-03",
        "key": "job.management",
        "label": "岗位管理",
        "group_key": "foundation",
        "group_label": "企业与组织",
        "sequence": 40,
    },
    {
        "domain_id": "D-04",
        "key": "personnel.management",
        "label": "人员管理",
        "group_key": "people_access",
        "group_label": "人员与权限",
        "sequence": 50,
    },
    {
        "domain_id": "D-05",
        "key": "enterprise.roles",
        "label": "企业角色",
        "group_key": "people_access",
        "group_label": "人员与权限",
        "sequence": 60,
    },
    {
        "domain_id": "D-06",
        "key": "approval.configuration",
        "label": "审批配置",
        "group_key": "business_controls",
        "group_label": "业务管控",
        "sequence": 100,
    },
    {
        "domain_id": "D-07",
        "key": "dictionary.management",
        "label": "基础字典",
        "group_key": "business_foundation",
        "group_label": "业务基础配置",
        "sequence": 70,
    },
    {
        "domain_id": "D-08",
        "key": "cost.management",
        "label": "成本科目",
        "group_key": "business_foundation",
        "group_label": "业务基础配置",
        "sequence": 80,
    },
    {
        "domain_id": "D-09",
        "key": "material.management",
        "label": "物资管理",
        "group_key": "business_foundation",
        "group_label": "业务基础配置",
        "sequence": 90,
    },
    {
        "domain_id": "D-10",
        "key": "finance.settings",
        "label": "财务设置",
        "group_key": "professional_operations",
        "group_label": "专业业务配置",
        "sequence": 110,
    },
    {
        "domain_id": "D-11",
        "key": "project.management",
        "label": "项目管理",
        "group_key": "professional_operations",
        "group_label": "专业业务配置",
        "sequence": 120,
    },
    {
        "domain_id": "D-12",
        "key": "scenario.entry",
        "label": "业务范围与入口",
        "group_key": "business_scope",
        "group_label": "业务范围",
        "sequence": 20,
    },
)

DOMAIN_BY_ID = {
    row["domain_id"]: row
    for row in DOMAIN_CATALOG
}


def _company_payload(company) -> dict[str, Any]:
    return {
        "id": int(company.id or 0),
        "name": str(company.display_name or company.name or ""),
    }


def _initialization_request_cache() -> dict[str, Any] | None:
    """Return facts reused only inside one catalog request."""
    return _INITIALIZATION_REQUEST_CACHE.get()


def _selection_label(record, field_name: str, value: Any) -> str:
    if not value:
        return "未填写"
    field = getattr(record, "_fields", {}).get(field_name)
    selection = getattr(field, "selection", None) if field else None
    if callable(selection):
        selection = selection(record)
    labels = dict(selection or [])
    return str(labels.get(value) or value)


def _cost_source_label(company) -> str:
    enabled = [
        label
        for field_name, label in (
            ("sc_cost_from_account_move", "会计凭证"),
            ("sc_cost_from_purchase", "采购订单"),
            ("sc_cost_from_stock", "库存入库"),
        )
        if getattr(company, field_name, False)
    ]
    return "、".join(enabled) if enabled else "暂不自动归集"


def _observed_summary(observed: Any) -> str:
    """Return product-readable observation text without exposing payload keys."""
    if observed is None:
        return "未记录"
    if isinstance(observed, bool):
        return "是" if observed else "否"
    if isinstance(observed, (int, float)):
        return "%s 项" % observed
    if isinstance(observed, str):
        return observed.strip() or "未填写"
    if isinstance(observed, (list, tuple)):
        return "%s 项" % len(observed)
    if isinstance(observed, dict):
        if {"configured", "published"} <= set(observed):
            return "已配置 %s 个，其中已发布 %s 个" % (
                observed.get("configured", 0),
                observed.get("published", 0),
            )
        if {
            "configured_total",
            "effective_total",
            "effective_enabled",
        } <= set(observed):
            return "共 %s 条规则，当前生效 %s 条，其中已启用 %s 条" % (
                observed.get("configured_total", 0),
                observed.get("effective_total", 0),
                observed.get("effective_enabled", 0),
            )
        if {"configured", "total"} <= set(observed):
            return "已配置 %s 个，共 %s 个" % (
                observed.get("configured", 0),
                observed.get("total", 0),
            )
        if {"enabled", "blocking"} <= set(observed):
            return "已启用 %s 条，发现 %s 项执行问题" % (
                observed.get("enabled", 0),
                observed.get("blocking", 0),
            )
        if "dynamic_risks" in observed:
            return "存在 %s 项办理时判定事项" % observed.get(
                "dynamic_risks",
                0,
            )
        if {"required", "available", "missing"} <= set(observed):
            missing = list(observed.get("missing") or [])
            return "需要 %s 类，已具备 %s 类，缺少 %s 类" % (
                observed.get("required", 0),
                observed.get("available", 0),
                len(missing),
            )
        if {"projects", "without_manager"} <= set(observed):
            return "已有 %s 个项目，其中 %s 个未设置负责人" % (
                observed.get("projects", 0),
                observed.get("without_manager", 0),
            )
        if {
            "renderable",
            "runtime_dependent",
            "authorized",
        } <= set(observed):
            summary = "已授权 %s 个，已具备交付能力 %s 个，办理时判定 %s 个" % (
                observed.get("authorized", 0),
                observed.get("renderable", 0),
                observed.get("runtime_dependent", 0),
            )
            if observed.get("invalid"):
                summary += "，无法打开 %s 个" % observed["invalid"]
            return summary
        return "已记录 %s 项" % len(observed)
    return str(observed)


def _fact(
    fact_id: str,
    label: str,
    state: str,
    observed: Any,
    requirement: str | dict[str, str],
    source_ref: str,
    *,
    action_key: str = "",
    observed_label: str = "",
    issue_title: str = "",
    required_for_start: bool | None = None,
    blocking_reason: str = "",
) -> dict[str, Any]:
    if isinstance(requirement, dict):
        requirement_text = str(requirement.get(state) or "").strip()
        if not requirement_text:
            raise ValueError(
                "INITIALIZATION_FACT_REQUIREMENT_MISSING: %s:%s"
                % (fact_id, state)
            )
    else:
        requirement_text = str(requirement or "").strip()
        if not requirement_text:
            raise ValueError(
                "INITIALIZATION_FACT_REQUIREMENT_MISSING: %s" % fact_id
            )
    policy_reason = str(
        REQUIRED_FOR_START_REASONS.get(fact_id)
        or ""
    ).strip()
    effective_reason = str(
        blocking_reason or policy_reason
    ).strip()
    if required_for_start is None:
        required_for_start = bool(effective_reason)
    if required_for_start and not effective_reason:
        raise ValueError(
            "INITIALIZATION_BLOCKING_REASON_MISSING: %s" % fact_id
        )
    return {
        "fact_id": fact_id,
        "label": label,
        "state": state,
        "state_label": FACT_STATE_LABELS[state],
        "observed": observed,
        "observed_label": observed_label or _observed_summary(observed),
        "requirement": requirement_text,
        "source_ref": source_ref,
        "action_key": action_key,
        "issue_title": issue_title,
        "required_for_start": bool(required_for_start),
        "blocking_reason": (
            effective_reason if required_for_start else ""
        ),
    }


def _issue_from_fact(
    fact: dict[str, Any],
    actions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    state = fact["state"]
    if state not in {"missing", "invalid"}:
        return None
    code = {
        "missing": "INITIALIZATION_FACT_MISSING",
        "invalid": "INITIALIZATION_FACT_INVALID",
    }[state]
    severity = {
        "missing": "warning",
        "invalid": "error",
    }[state]
    title = fact.get("issue_title") or (
        "尚未配置：%s" % fact["label"]
        if state == "missing"
        else "配置存在问题：%s" % fact["label"]
    )
    blocking = bool(fact.get("required_for_start", False))
    return {
        "code": code,
        "title": title,
        "severity": severity,
        "severity_label": SEVERITY_LABELS[severity],
        "blocking": blocking,
        "blocking_label": ISSUE_BLOCKING_LABELS[blocking],
        "blocking_reason": fact.get("blocking_reason") or "",
        "message": fact["requirement"],
        "fact_id": fact["fact_id"],
        "action_key": fact.get("action_key") or "",
        "actions": actions,
    }


def _status_for_facts(facts: list[dict[str, Any]]) -> str:
    states = {fact["state"] for fact in facts}
    if "invalid" in states:
        return "misconfigured"
    if "missing" in states:
        return "not_configured"
    if "runtime_dependent" in states:
        return "runtime_dependent"
    if states and states <= {"not_applicable"}:
        return "not_applicable"
    return "ready"


def _action_map(
    env,
    keys: list[str] | None = None,
    *,
    require_writable: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """Project existing authorized native entries, without a second action map."""
    from odoo.addons.smart_core.core.native_handling_entry_catalog import (
        project_native_handling_catalog,
    )
    action = env.ref(
        "smart_construction_core.action_sc_enterprise_initialization",
        raise_if_not_found=False,
    )
    view = action.sudo().view_id if action else None
    view_xmlid = (
        view.get_external_id().get(view.id)
        if view
        else ""
    )
    if not view_xmlid:
        return {}
    cache = _initialization_request_cache()
    catalog = cache.get("native_handling_catalog") if cache is not None else None
    if catalog is None:
        catalog = project_native_handling_catalog(env, {
            "code": "enterprise.initialization",
            "extensions": {
                "native_handling_entry_source": {
                    "view_xmlid": view_xmlid,
                },
            },
        }) or {}
        if cache is not None:
            cache["native_handling_catalog"] = catalog
    wanted = set(keys or [])
    if not wanted:
        return {}
    rows: dict[str, list[dict[str, Any]]] = {
        key: []
        for key in sorted(wanted)
    }
    for group in catalog.get("groups") or []:
        for item in group.get("items") or []:
            remediation_keys = list(item.get("remediation_keys") or [])
            matched_keys = sorted(wanted.intersection(remediation_keys))
            if not matched_keys:
                continue
            action_xmlid = str(item.get("action_xmlid") or "")
            native_action = env.ref(
                action_xmlid,
                raise_if_not_found=False,
            )
            if (
                require_writable
                and native_action
                and not (
                    env[native_action.res_model].check_access_rights(
                        "write",
                        raise_exception=False,
                    )
                    or env[native_action.res_model].check_access_rights(
                        "create",
                        raise_exception=False,
                    )
                )
            ):
                continue
            action_id = int(getattr(native_action, "id", 0) or 0)
            target = dict(item.get("target") or {
                "type": "action",
                "action_xmlid": action_xmlid,
                "action_id": action_id,
            })
            if "scenario.enablement" in matched_keys:
                target["entry_target"] = {
                    "type": "admin_surface",
                    "surface": "business_config",
                    "route": BUSINESS_SCOPE_ROUTE,
                }
            action = {
                "key": action_xmlid,
                "label": str(item.get("label") or ""),
                "target": target,
            }
            for remediation_key in matched_keys:
                rows[remediation_key].append(action)
    return rows


def _identity_domain(env, company) -> dict[str, Any]:
    cost_sources = sum(
        bool(getattr(company, field_name, False))
        for field_name in (
            "sc_cost_from_account_move",
            "sc_cost_from_purchase",
            "sc_cost_from_stock",
        )
    )
    facts = [
        _fact(
            "company_name",
            "企业名称",
            "satisfied" if str(company.name or "").strip() else "invalid",
            str(company.name or ""),
            {
                "satisfied": "企业主体名称已配置。",
                "invalid": "企业主体必须有名称。",
            },
            "res.company.name",
            action_key="enterprise.info",
        ),
        _fact(
            "company_currency",
            "公司币种",
            "satisfied" if getattr(company, "currency_id", False) else "invalid",
            bool(getattr(company, "currency_id", False)),
            {
                "satisfied": "当前公司已绑定有效币种。",
                "invalid": (
                    "公司必须绑定有效币种；"
                    "该基础设置异常应由系统管理员修复。"
                ),
            },
            "res.company.currency_id",
            observed_label=(
                str(company.currency_id.display_name)
                if getattr(company, "currency_id", False)
                else "未绑定"
            ),
            issue_title="公司币种配置异常",
        ),
        _fact(
            "payment_terms",
            "默认付款条件",
            (
                "satisfied"
                if getattr(company, "sc_default_payment_terms", False)
                else "invalid"
            ),
            str(getattr(company, "sc_default_payment_terms", "") or ""),
            {
                "satisfied": "默认付款条件已通过受控系统参数配置。",
                "invalid": (
                    "默认付款条件应在受控系统参数中设置，"
                    "用于新建采购、销售等业务单据。"
                ),
            },
            "res.company.sc_default_payment_terms",
            action_key="system.parameters",
            observed_label=_selection_label(
                company,
                "sc_default_payment_terms",
                getattr(company, "sc_default_payment_terms", False),
            ),
            issue_title="尚未配置默认付款条件",
            required_for_start=False,
        ),
        _fact(
            "cost_fact_source",
            "成本事实来源",
            "satisfied" if cost_sources <= 1 else "invalid",
            cost_sources,
            {
                "satisfied": (
                    "成本台账来源配置符合规则，"
                    "可以暂不自动归集或选择一个自动归集来源。"
                ),
                "invalid": (
                    "成本台账不能同时启用多个自动归集来源；"
                    "可选择一个来源或暂不自动归集。"
                ),
            },
            "res.company._check_single_cost_fact_authority",
            action_key="system.parameters",
            observed_label=_cost_source_label(company),
            issue_title="成本事实来源配置冲突",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-01",
        facts,
        "当前公司主体与必要业务参数。",
    )


def _organization_domain(env, company) -> dict[str, Any]:
    Department = env["hr.department"].sudo()
    departments = Department.search([("company_id", "=", company.id)])
    invalid = Department.browse()
    if departments:
        invalid_parent = departments.filtered(
            lambda row: row.parent_id
            and row.parent_id.company_id
            and row.parent_id.company_id != company
        )
        invalid_manager = departments.filtered(
            lambda row: row.manager_id
            and row.manager_id.user_id
            and company not in row.manager_id.user_id.company_ids
        )
        invalid = invalid_parent | invalid_manager
    facts = [
        _fact(
            "departments",
            "目标公司有效部门",
            "satisfied" if departments else "missing",
            len(departments),
            {
                "satisfied": "当前公司已建立组织部门。",
                "missing": "当前公司尚未建立部门；可按实际组织开始配置。",
            },
            "hr.department.company_id",
            action_key="organization.department",
        ),
        _fact(
            "department_structure",
            "部门层级与负责人归属",
            "not_applicable" if not departments else ("invalid" if invalid else "satisfied"),
            len(invalid),
            {
                "satisfied": "部门层级和负责人均属于当前公司。",
                "invalid": "部门上级和负责人必须属于当前公司。",
                "not_applicable": (
                    "当前尚未建立部门，暂不需要核对部门层级与负责人。"
                ),
            },
            "hr.department.parent_id/manager_id",
            action_key="organization.department",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-02",
        facts,
        "当前公司的组织部门、层级和负责人归属。",
    )


def _job_domain(env, company) -> dict[str, Any]:
    Job = env["hr.job"].sudo()
    jobs = Job.search([("company_id", "=", company.id)])
    invalid = Job.browse()
    if jobs and "department_id" in Job._fields:
        invalid = jobs.filtered(
            lambda row: row.department_id
            and row.department_id.company_id
            and row.department_id.company_id != company
        )
    facts = [
        _fact(
            "jobs",
            "目标公司有效岗位",
            "satisfied" if jobs else "missing",
            len(jobs),
            {
                "satisfied": "当前公司已建立岗位。",
                "missing": (
                    "当前公司尚未建立岗位；标准安装不预制企业岗位。"
                ),
            },
            "hr.job.company_id",
            action_key="job.management",
        ),
        _fact(
            "job_department_scope",
            "岗位所属部门",
            "not_applicable" if not jobs else ("invalid" if invalid else "satisfied"),
            len(invalid),
            {
                "satisfied": "岗位关联的部门均属于当前公司。",
                "invalid": "岗位关联的部门必须属于当前公司。",
                "not_applicable": (
                    "当前尚未建立岗位，暂不需要核对岗位所属部门。"
                ),
            },
            "hr.job.department_id",
            action_key="job.management",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-03",
        facts,
        "当前公司岗位及岗位归属。",
    )


def _personnel_domain(env, company) -> dict[str, Any]:
    Employee = env["hr.employee"].sudo()
    User = env["res.users"].sudo()
    employees = Employee.search([
        ("company_id", "=", company.id),
        ("active", "=", True),
    ])
    users = User.search([
        ("share", "=", False),
        ("active", "=", True),
        ("company_ids", "in", [company.id]),
    ])
    internal_user_ids = set(users.ids)
    linked = employees.filtered(
        lambda row: row.user_id
        and row.user_id.id in internal_user_ids
    )
    positioned = linked.filtered(
        lambda row: row.department_id and row.job_id
    )
    facts = [
        _fact(
            "employees",
            "有效员工档案",
            "satisfied" if employees else "missing",
            len(employees),
            {
                "satisfied": "当前公司已有有效员工档案。",
                "missing": "当前公司尚未建立有效员工档案。",
            },
            "hr.employee.company_id/active",
            action_key="personnel.record",
        ),
        _fact(
            "internal_users",
            "有效内部用户账号",
            "satisfied" if users else "missing",
            len(users),
            {
                "satisfied": "当前公司已有启用的内部用户账号。",
                "missing": "当前公司尚未建立启用的内部用户账号。",
            },
            "res.users.company_ids/active/share",
            action_key="user.management",
        ),
        _fact(
            "employee_user_link",
            "员工与账号关联",
            "satisfied" if linked else "missing",
            len(linked),
            {
                "satisfied": "员工档案与有效内部账号已建立身份关联。",
                "missing": "员工档案与有效内部账号之间尚未建立身份关联。",
            },
            "hr.employee.user_id",
            action_key="personnel.record",
        ),
        _fact(
            "employee_org_position",
            "员工部门与岗位归属",
            (
                "not_applicable"
                if not linked
                else "satisfied" if positioned else "missing"
            ),
            len(positioned),
            {
                "satisfied": "已有已关联内部账号的员工同时配置部门和岗位。",
                "missing": (
                    "已关联内部账号的员工尚未同时配置部门和岗位。"
                ),
                "not_applicable": (
                    "尚无已关联内部账号的员工，暂不需要核对部门和岗位。"
                ),
            },
            "hr.employee.department_id/job_id",
            action_key="personnel.record",
            observed_label=(
                "已完成部门与岗位配置的员工 %s 名" % len(positioned)
            ),
            issue_title="员工部门或岗位未配置",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-04",
        facts,
        "确认员工档案、登录账号和组织岗位关系是否完整。",
    )


def _role_domain(env, company) -> dict[str, Any]:
    Role = env["sc.business.role"].sudo()
    Assignment = env["sc.user.role.assignment"].sudo()
    employee_users = env["hr.employee"].sudo().search([
        ("company_id", "=", company.id),
        ("active", "=", True),
        ("user_id", "!=", False),
        ("user_id.active", "=", True),
        ("user_id.company_ids", "in", [company.id]),
    ]).mapped("user_id").filtered(
        lambda user: user.has_group("base.group_user")
    )
    configured_roles = Role.search([
        ("company_id", "=", company.id),
        ("state", "=", "enabled"),
    ])
    roles = configured_roles.filtered(
        lambda row: row.current_version_id
        and row.current_version_id.state == "published"
    )
    assignments = Assignment.search([
        ("company_id", "=", company.id),
        ("state", "=", "active"),
        ("user_id", "in", employee_users.ids),
        ("user_id.active", "=", True),
        ("user_id.company_ids", "in", [company.id]),
        ("role_id.state", "=", "enabled"),
        ("role_id.current_version_id.state", "=", "published"),
        ("version_id.state", "=", "published"),
    ])
    facts = [
        _fact(
            "business_roles",
            "已启用企业角色",
            (
                "satisfied"
                if roles
                else "invalid" if configured_roles else "missing"
            ),
            {
                "configured": len(configured_roles),
                "published": len(roles),
            },
            {
                "satisfied": "当前公司已有启用且已发布的企业角色。",
                "missing": "当前公司尚未建立启用的企业角色。",
                "invalid": (
                    "已启用企业角色必须具有已发布版本后才能作为有效授权来源。"
                ),
            },
            "sc.business.role.current_version_id",
            action_key="business.role",
        ),
        _fact(
            "role_assignments",
            "有效人员角色分配",
            "satisfied" if assignments else "missing",
            len(assignments),
            {
                "satisfied": "当前公司已有有效的企业角色人员分配。",
                "missing": (
                    "请给实际员工分配对应业务的角色，"
                    "员工处理后才能真正打开相应业务。"
                ),
            },
            "sc.user.role.assignment + published role version",
            action_key="user.role.assignment",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-05",
        facts,
        "确认企业有哪些业务角色，并检查员工是否已经获得对应角色。",
    )


def _approval_domain(env, company) -> dict[str, Any]:
    Policy = env["sc.approval.policy"].sudo()
    Diagnostic = env["sc.approval.configuration.diagnostic"]
    configured_policies = Policy.search([
        ("company_id", "in", [company.id, False]),
        ("active", "=", True),
    ])
    target_models = sorted({
        policy.target_model
        for policy in configured_policies
        if policy.target_model
    })
    effective = Policy.browse()
    for target_model in target_models:
        selected = Policy.get_active_policy(
            target_model,
            company=company,
        )
        if selected:
            effective |= selected
    enabled = effective.filtered(
        lambda row: row.approval_required and row.mode != "none"
    )
    effective_not_enabled = effective - enabled
    runtime_cache = Diagnostic.prepare_runtime_cache(company)
    scope_facts = Diagnostic._scope_facts(
        Policy,
        company,
        runtime_cache,
    )
    in_flight_reviews = runtime_cache.get(
        ("in_flight_reviews", company.id)
    )
    in_flight_count = (
        len(in_flight_reviews)
        if in_flight_reviews is not None
        else 0
    )
    blocking_count = 0
    dynamic_count = 0
    for policy in enabled:
        result = Diagnostic.diagnose(
            policy,
            company=company,
            _runtime_cache=runtime_cache,
        )
        blocking_count += int(result["counts"]["blocking"])
        dynamic_count += sum(
            1
            for issue in result["issues"]
            if issue["code"] in {
                "PROJECT_OWNER_DYNAMIC",
                "SINGLE_REVIEWER_APPLICANT_RISK",
                "ADJACENT_REVIEWER_RUNTIME_DEPENDENT",
            }
        )
    configured_scopes = sum(
        1 for fact in scope_facts if fact["qualified_pool_count"] > 0
    )
    facts = [
        _fact(
            "approval_policies",
            "审批规则",
            "satisfied",
            {
                "configured_total": len(configured_policies),
                "effective_total": len(effective),
                "effective_not_enabled": len(effective_not_enabled),
                "effective_enabled": len(enabled),
            },
            {
                "satisfied": (
                    "审批规则按企业需要启用；"
                    "未启用审批规则的业务按原流程直接办理。"
                ),
            },
            "sc.approval.policy",
            action_key="approval.policy",
        ),
        _fact(
            "approval_people",
            "已配置人员的审批岗位",
            (
                "satisfied"
                if configured_scopes
                else "not_applicable" if not enabled else "missing"
            ),
            {
                "configured": configured_scopes,
                "total": len(Policy.APPROVAL_SCOPE_GROUP_XMLIDS),
            },
            {
                "satisfied": "启用审批规则所需的岗位已配置有效人员。",
                "missing": (
                    "已启用审批规则所需的岗位必须在当前公司具有有效人员。"
                ),
                "not_applicable": (
                    "当前未启用审批规则，无需配置审批岗位人员。"
                ),
            },
            "res.groups + res.users.company_ids",
            action_key="approval.scope",
        ),
        _fact(
            "approval_execution",
            "启用规则执行能力",
            (
                "not_applicable"
                if not enabled
                else "invalid" if blocking_count else "satisfied"
            ),
            {"enabled": len(enabled), "blocking": blocking_count},
            {
                "satisfied": "已启用审批规则能够形成有效审批链。",
                "invalid": (
                    "已启用审批规则存在确定性配置问题，"
                    "办理时无法形成有效审批链。"
                ),
                "not_applicable": (
                    "当前未启用审批规则，业务按原流程办理。"
                ),
            },
            "sc.approval.configuration.diagnostic",
            action_key="approval.policy",
        ),
        _fact(
            "approval_runtime",
            "项目负责人和申请人动态资格",
            (
                "runtime_dependent"
                if enabled and dynamic_count
                else "not_applicable" if not enabled else "satisfied"
            ),
            {"dynamic_risks": dynamic_count},
            {
                "satisfied": "已启用审批规则当前不存在动态审批人风险。",
                "runtime_dependent": (
                    "审批人可能依赖当前项目负责人、申请人回避或相邻步骤，"
                    "具体资格在办理时重新裁决。"
                ),
                "not_applicable": (
                    "当前未启用审批规则，无需判断审批人动态资格。"
                ),
            },
            "sc.approval.configuration.diagnostic",
            action_key="approval.scope",
        ),
        _fact(
            "approval_in_flight",
            "在途审批",
            "runtime_dependent" if in_flight_count else "satisfied",
            in_flight_count,
            {
                "satisfied": "当前没有在途审批。",
                "runtime_dependent": (
                    "在途审批保留原规则语义；"
                    "本摘要不暴露无权查看的业务记录。"
                ),
            },
            "tier.review",
            action_key="approval.policy",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-06",
        facts,
        "确认需要审批的业务是否启用了规则，并检查审批人员是否可用。",
    )


def _business_scope(env, company):
    cache = _initialization_request_cache()
    if cache is not None and "business_scope" in cache:
        return cache["business_scope"]
    scope = env[
        "sc.enterprise.initialization.diagnosis"
    ]._company_business_scope(company)
    if cache is not None:
        cache["business_scope"] = scope
    return scope


def _has_scene_family(scene_keys, prefixes=(), exact=()):
    keys = set(scene_keys or ())
    return bool(
        any(
            key.startswith(tuple(prefixes))
            for key in keys
        )
        or keys.intersection(exact)
    )


def _dictionary_requirements(env, models):
    """Derive dictionary requirements from enabled consumer field domains."""
    required = {}
    for model_name in sorted(set(models or ())):
        if model_name not in env:
            continue
        model = env[model_name].sudo()
        for field_name, field in model._fields.items():
            if (
                field.type not in {"many2one", "many2many"}
                or field.comodel_name != "sc.dictionary"
            ):
                continue
            domain = getattr(field, "domain", None)
            if isinstance(domain, str):
                try:
                    domain = literal_eval(domain)
                except (SyntaxError, ValueError):
                    domain = []
            if not isinstance(domain, (list, tuple)):
                continue
            for clause in domain:
                if (
                    not isinstance(clause, (list, tuple))
                    or len(clause) != 3
                    or clause[0] != "type"
                ):
                    continue
                operator, value = clause[1], clause[2]
                values = (
                    [value]
                    if operator == "=" and isinstance(value, str)
                    else list(value)
                    if operator == "in"
                    and isinstance(value, (list, tuple, set))
                    else []
                )
                for dictionary_type in values:
                    dictionary_type = str(dictionary_type or "").strip()
                    if not dictionary_type:
                        continue
                    required.setdefault(dictionary_type, set()).add(
                        "%s.%s" % (model_name, field_name)
                    )
    return {
        key: sorted(value)
        for key, value in required.items()
    }


def _active_domain(model, domain=None):
    effective = list(domain or [])
    if "active" in model._fields:
        effective.append(("active", "=", True))
    return effective


def _dictionary_domain(env, company) -> dict[str, Any]:
    Dictionary = env["sc.dictionary"].sudo()
    active = Dictionary.search(_active_domain(Dictionary))
    global_rows = active.filtered(lambda row: row.scope_type == "global")
    company_rows = active.filtered(
        lambda row: row.scope_type == "company"
        and str(row.scope_ref or "").strip() == str(company.id)
    )
    Role = env["sc.business.role"].sudo()
    role_codes = {
        str(row.code or "").strip()
        for row in Role.search([
            ("company_id", "=", company.id),
            ("state", "=", "enabled"),
            ("current_version_id.state", "=", "published"),
        ])
        if str(row.code or "").strip()
    }
    role_rows = active.filtered(
        lambda row: row.scope_type == "role"
        and str(row.scope_ref or "").strip() in role_codes
    )
    dangling = active.filtered(
        lambda row: row.scope_type in {"company", "role"}
        and not str(row.scope_ref or "").strip()
    )
    applicable = global_rows | company_rows | role_rows
    available_types = set(applicable.mapped("type"))
    scope = _business_scope(env, company)
    required_by_type = _dictionary_requirements(
        env,
        scope.get("models") or (),
    )
    required_types = set(required_by_type)
    missing_required = sorted(required_types - available_types)
    facts = [
        _fact(
            "global_dictionaries",
            "全局基础字典",
            "satisfied" if global_rows else "not_applicable",
            len(global_rows),
            {
                "satisfied": "全局基础字典已具备。",
                "not_applicable": (
                    "当前没有全局基础字典；"
                    "只有在业务需要时才会形成字典要求。"
                ),
            },
            "sc.dictionary.scope_type=global",
            action_key="dictionary.manage",
        ),
        _fact(
            "company_dictionaries",
            "当前公司字典覆盖",
            "not_applicable" if not company_rows else "satisfied",
            len(company_rows),
            {
                "satisfied": "当前公司已配置公司范围字典覆盖。",
                "not_applicable": "当前公司使用通用字典范围，无需额外覆盖。",
            },
            "sc.dictionary.scope_type=company",
            action_key="dictionary.manage",
        ),
        _fact(
            "role_dictionaries",
            "角色范围字典",
            "not_applicable" if not role_rows else "satisfied",
            len(role_rows),
            {
                "satisfied": "当前公司已配置角色范围字典。",
                "not_applicable": (
                    "当前没有角色范围字典，继续使用通用字典范围。"
                ),
            },
            "sc.dictionary.scope_type=role",
            action_key="dictionary.manage",
        ),
        _fact(
            "required_dictionary_types",
            "当前业务所需字典覆盖",
            (
                "not_applicable"
                if not required_types
                else "missing" if missing_required else "satisfied"
            ),
            {
                "required": len(required_types),
                "available": len(required_types - set(missing_required)),
                "missing": missing_required,
                "company_scene_keys": sorted(
                    scope.get("scene_keys") or ()
                ),
                "consumer_models": sorted(scope.get("models") or ()),
                "consumer_fields": required_by_type,
            },
            {
                "satisfied": "当前已启用业务所需的业务字典均已具备。",
                "missing": (
                    "当前已启用业务仍有业务字典未配置；"
                    "缺失类型：" + "、".join(missing_required)
                ),
                "not_applicable": (
                    "当前未启用需要业务字典的业务，无需配置业务字典。"
                ),
            },
            "enabled native action model -> sc.dictionary field domain",
            action_key="dictionary.manage",
        ),
        _fact(
            "dictionary_scope_integrity",
            "字典范围引用",
            "invalid" if dangling else "satisfied",
            len(dangling),
            {
                "satisfied": "字典范围引用完整。",
                "invalid": (
                    "公司或角色范围的字典必须声明范围标识，"
                    "不能退化为全局数据。"
                ),
            },
            "sc.dictionary.scope_type/scope_ref",
            action_key="dictionary.manage",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-07",
        facts,
        "确认当前业务需要的基础字典是否已准备好。",
    )


def _cost_domain(env, company) -> dict[str, Any]:
    scope = _business_scope(env, company)
    applicable = _has_scene_family(
        scope.get("scene_keys") or (),
        prefixes=("cost.",),
    )
    CostCode = env["project.cost.code"].sudo()
    codes = CostCode.search(_active_domain(CostCode))
    cost_sources = sum(
        bool(getattr(company, field_name, False))
        for field_name in (
            "sc_cost_from_account_move",
            "sc_cost_from_purchase",
            "sc_cost_from_stock",
        )
    )
    Budget = env["project.budget"].sudo()
    budget_types = (
        Budget._fields["target_type"].selection
        if "target_type" in Budget._fields
        else []
    )
    def state(value, invalid=False):
        if not applicable:
            return "not_applicable"
        if invalid:
            return "invalid"
        return "satisfied" if value else "missing"

    facts = [
        _fact(
            "cost_codes",
            "成本科目体系",
            state(codes),
            len(codes),
            {
                "satisfied": "成本科目体系已具备。",
                "missing": (
                    "当前企业已启用成本业务，但尚未建立成本科目。"
                ),
                "not_applicable": (
                    "当前未启用成本业务，无需配置成本科目。"
                ),
            },
            "project.cost.code",
            action_key="cost.management",
        ),
        _fact(
            "cost_source",
            "成本事实来源",
            (
                "not_applicable"
                if not applicable
                else "satisfied" if cost_sources <= 1 else "invalid"
            ),
            cost_sources,
            {
                "satisfied": (
                    "成本台账来源配置符合规则，"
                    "可以暂不自动归集或选择一个自动归集来源。"
                ),
                "invalid": (
                    "成本台账不能同时启用多个自动归集来源；"
                    "可选择一个来源或暂不自动归集。"
                ),
                "not_applicable": (
                    "当前未启用成本业务，无需配置成本事实来源。"
                ),
            },
            "res.company._check_single_cost_fact_authority",
            action_key="system.parameters",
            observed_label=_cost_source_label(company),
            issue_title="成本事实来源配置冲突",
        ),
        _fact(
            "budget_types",
            "预算类型声明",
            state(budget_types),
            len(budget_types),
            {
                "satisfied": "预算类型声明已具备。",
                "missing": "当前未发现预算类型声明。",
                "not_applicable": (
                    "当前未启用成本业务，无需核对预算类型。"
                ),
            },
            "project.budget.target_type",
            action_key="cost.management",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-08",
        facts,
        "确认成本归集来源和预算类型是否适合当前业务。",
    )


def _material_domain(env, company) -> dict[str, Any]:
    scope = _business_scope(env, company)
    scene_keys = set(scope.get("scene_keys") or ())
    applicable = _has_scene_family(
        scene_keys,
        prefixes=("supply.", "material.", "resource.rental"),
    )
    warehouse_applicable = "supply.inventory" in scene_keys
    Category = env["product.category"].sudo()
    categories = Category.search(_active_domain(Category))
    Uom = env["uom.uom"].sudo()
    units = Uom.search(_active_domain(Uom))
    Warehouse = env["stock.warehouse"].sudo()
    warehouses = Warehouse.search([
        ("company_id", "=", company.id),
        *([] if "active" not in Warehouse._fields else [("active", "=", True)]),
    ])
    Location = env["stock.location"].sudo()
    locations = Location.search([
        ("company_id", "=", company.id),
        ("usage", "=", "internal"),
    ])
    Material = env["sc.material.catalog"].sudo()
    materials = Material.search(_active_domain(
        Material,
        [("company_id", "=", company.id)],
    ))
    invalid_materials = materials.filtered(
        lambda row: not row.uom_id
        or not row.uom_po_id
        or ("product_id" in Material._fields and not row.product_id)
    )
    def state(value, invalid=False):
        if not applicable:
            return "not_applicable"
        if invalid:
            return "invalid"
        return "satisfied" if value else "missing"

    def stock_state(value, invalid=False):
        if not warehouse_applicable:
            return "not_applicable"
        return state(value, invalid=invalid)

    facts = [
        _fact(
            "product_categories",
            "材料分类",
            state(categories),
            len(categories),
            {
                "satisfied": "当前已有可用的材料分类。",
                "missing": (
                    "当前企业已启用物资业务，但尚未建立材料分类，"
                    "将影响材料归类与查询。"
                ),
                "not_applicable": (
                    "当前未启用物资业务，无需配置材料分类。"
                ),
            },
            "product.category",
            action_key="material.category",
            observed_label="可用材料分类 %s 个" % len(categories),
            issue_title="尚未配置材料分类",
        ),
        _fact(
            "units_of_measure",
            "计量单位",
            state(units),
            len(units),
            {
                "satisfied": "当前已有可用的计量单位。",
                "missing": (
                    "当前企业已启用物资业务，但尚未配置计量单位，"
                    "将影响材料数量、采购和库存计量。"
                ),
                "not_applicable": (
                    "当前未启用物资业务，无需配置计量单位。"
                ),
            },
            "uom.uom",
            action_key="material.uom",
            observed_label="可用计量单位 %s 个" % len(units),
            issue_title="尚未配置计量单位",
        ),
        _fact(
            "warehouses",
            "仓库",
            stock_state(warehouses),
            len(warehouses),
            {
                "satisfied": "当前公司已有可用仓库。",
                "missing": (
                    "当前企业已启用库存管理，但尚未建立仓库，"
                    "将影响材料入库、出库和调拨。"
                ),
                "not_applicable": (
                    "当前未启用库存业务，无需配置仓库及库位。"
                ),
            },
            "stock.warehouse.company_id",
            action_key="stock.warehouse",
            observed_label="可用仓库 %s 个" % len(warehouses),
            issue_title="尚未配置仓库",
        ),
        _fact(
            "internal_locations",
            "内部库位",
            stock_state(locations),
            len(locations),
            {
                "satisfied": "当前公司已有可用内部库位。",
                "missing": (
                    "当前企业已启用库存管理，但尚未建立内部库位，"
                    "入库、出库和调拨无法定位库存。"
                ),
                "not_applicable": (
                    "当前未启用库存业务，无需配置仓库及库位。"
                ),
            },
            "stock.location.company_id/usage",
            action_key="stock.location",
            observed_label="可用内部库位 %s 个" % len(locations),
            issue_title="尚未配置内部库位",
        ),
        _fact(
            "material_catalog",
            "材料档案",
            state(materials),
            len(materials),
            {
                "satisfied": "当前企业已有有效材料档案。",
                "missing": (
                    "当前企业已启用物资业务，但尚未建立材料档案，"
                    "将影响后续采购、入库和领用；"
                    "请由具备物资经办或物资管理角色的用户建立材料档案。"
                ),
                "not_applicable": (
                    "当前未启用物资业务，无需建立材料档案。"
                ),
            },
            "sc.material.catalog.company_id",
            action_key="material.catalog",
            observed_label="有效材料档案 %s 份" % len(materials),
            issue_title="尚未配置材料档案",
        ),
        _fact(
            "material_bindings",
            "材料单位与原生产品绑定",
            (
                "not_applicable"
                if not applicable or not materials
                else "invalid" if invalid_materials else "satisfied"
            ),
            len(invalid_materials),
            {
                "satisfied": "材料档案的单位与原生产品绑定完整。",
                "invalid": (
                    "每份材料档案必须具备库存单位、采购单位和原生产品身份。"
                ),
                "not_applicable": (
                    "当前未启用物资业务，无需核对材料绑定。"
                    if not applicable
                    else "当前尚无材料档案，暂不需要核对单位与原生产品绑定。"
                ),
            },
            "sc.material.catalog.uom_id/uom_po_id/product_id",
            action_key="material.catalog",
            observed_label="存在 %s 份材料缺少单位或原生产品绑定" % len(
                invalid_materials
            ),
            issue_title="材料档案绑定不完整",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-09",
        facts,
        "确认材料分类、单位、仓库和材料档案是否已准备好。",
    )


def _finance_domain(env, company) -> dict[str, Any]:
    scope = _business_scope(env, company)
    applicable = _has_scene_family(
        scope.get("scene_keys") or (),
        prefixes=("finance.", "tax.", "accounting."),
    )
    if not applicable:
        facts = [
            _fact(
                "currency",
                "公司币种",
                "not_applicable",
                "",
                "当前公司未启用财务、税务或会计业务。",
                "enabled finance/tax/accounting business scene",
                observed_label="不适用",
            ),
            _fact(
                "accounts",
                "当前公司会计科目",
                "not_applicable",
                0,
                "当前公司未启用财务、税务或会计业务。",
                "enabled finance/tax/accounting business scene",
                action_key="account.chart",
            ),
            _fact(
                "journals",
                "当前公司日记账",
                "not_applicable",
                0,
                "当前公司未启用财务、税务或会计业务。",
                "enabled finance/tax/accounting business scene",
                action_key="account.journal",
            ),
            _fact(
                "taxes",
                "当前公司税配置",
                "not_applicable",
                0,
                "当前公司未启用财务、税务或会计业务。",
                "enabled finance/tax/accounting business scene",
                action_key="account.tax",
            ),
            _fact(
                "payment_terms",
                "默认付款条件",
                "not_applicable",
                "",
                "当前公司未启用财务、税务或会计业务。",
                "enabled finance/tax/accounting business scene",
                action_key="system.parameters",
                observed_label="不适用",
            ),
        ]
        return _domain_result(
            env,
            company,
            "D-10",
            facts,
            "财务、税务和会计业务均未启用，本领域不适用，且不读取相关业务事实。",
        )

    Account = env["account.account"].sudo()
    Journal = env["account.journal"].sudo()
    Tax = env["account.tax"].sudo()
    accounts = Account.search(_active_domain(
        Account,
        [("company_id", "=", company.id)],
    ))
    journals = Journal.search(_active_domain(
        Journal,
        [("company_id", "=", company.id)],
    ))
    taxes = Tax.search(_active_domain(
        Tax,
        [("company_id", "=", company.id)],
    ))

    def state(value, invalid=False):
        if invalid:
            return "invalid"
        return "satisfied" if value else "missing"

    facts = [
        _fact(
            "currency",
            "公司币种",
            "satisfied" if company.currency_id else "invalid",
            company.currency_id.display_name if company.currency_id else "",
            {
                "satisfied": "当前公司已绑定有效币种。",
                "invalid": (
                    "公司必须绑定有效币种；"
                    "该基础设置异常应由系统管理员修复。"
                ),
            },
            "res.company.currency_id",
            observed_label=(
                str(company.currency_id.display_name)
                if company.currency_id
                else "未绑定"
            ),
            issue_title="公司币种配置异常",
        ),
        _fact(
            "accounts",
            "当前公司会计科目",
            state(accounts),
            len(accounts),
            {
                "satisfied": "当前公司已有可用会计科目。",
                "missing": (
                    "当前公司尚无可用会计科目，无法形成记账基础；"
                    "请由具备会计账务办理资格的用户完成会计基础配置。"
                ),
            },
            "account.account.company_id",
            action_key="account.chart",
            observed_label="可用会计科目 %s 个" % len(accounts),
            issue_title="尚未配置会计科目",
        ),
        _fact(
            "journals",
            "当前公司日记账",
            state(journals),
            len(journals),
            {
                "satisfied": "当前公司已有可用日记账。",
                "missing": (
                    "当前公司尚无可用日记账，无法形成实际记账入口；"
                    "请由具备会计账务办理资格的用户完成会计基础配置。"
                ),
            },
            "account.journal.company_id",
            action_key="account.journal",
            observed_label="可用日记账 %s 个" % len(journals),
            issue_title="尚未配置日记账",
        ),
        _fact(
            "taxes",
            "当前公司税配置",
            "not_applicable" if not taxes else "satisfied",
            len(taxes),
            {
                "satisfied": "当前公司已有可用税配置。",
                "not_applicable": (
                    "当前未发现税配置；免税或未启用税务业务时无需额外配置。"
                ),
            },
            "account.tax.company_id",
            action_key="account.tax",
            observed_label="可用税配置 %s 个" % len(taxes),
        ),
        _fact(
            "payment_terms",
            "默认付款条件",
            (
                "satisfied"
                if getattr(company, "sc_default_payment_terms", False)
                else "invalid"
            ),
            str(getattr(company, "sc_default_payment_terms", "") or ""),
            {
                "satisfied": "默认付款条件已通过受控系统参数配置。",
                "invalid": (
                    "默认付款条件应在受控系统参数中设置，"
                    "用于新建采购、销售等业务单据。"
                ),
            },
            "res.company.sc_default_payment_terms",
            action_key="system.parameters",
            observed_label=_selection_label(
                company,
                "sc_default_payment_terms",
                getattr(company, "sc_default_payment_terms", False),
            ),
            issue_title="尚未配置默认付款条件",
            required_for_start=False,
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-10",
        facts,
        "确认财务、税务和会计业务所需的基础资料是否已准备好。",
    )


def _project_domain(env, company) -> dict[str, Any]:
    scope = _business_scope(env, company)
    applicable = _has_scene_family(
        scope.get("scene_keys") or (),
        prefixes=("project.",),
    )
    if not applicable:
        facts = [
            _fact(
                "project_managers",
                "当前公司项目经理资格",
                "not_applicable",
                0,
                "当前公司未启用项目业务。",
                "enabled project business scene",
                action_key="project.creation",
            ),
            _fact(
                "project_stages",
                "项目阶段",
                "not_applicable",
                0,
                "当前公司未启用项目业务。",
                "enabled project business scene",
                action_key="project.lifecycle",
            ),
            _fact(
                "stage_requirements",
                "项目阶段要求",
                "not_applicable",
                0,
                "当前公司未启用项目业务。",
                "enabled project business scene",
                action_key="project.stage.requirements",
            ),
            _fact(
                "existing_projects",
                "已有项目",
                "not_applicable",
                0,
                "当前公司未启用项目业务；历史项目不触发初始化要求。",
                "enabled project business scene",
                action_key="project.creation",
            ),
            _fact(
                "project_manager_coverage",
                "已有项目负责人覆盖",
                "not_applicable",
                {"projects": 0, "without_manager": 0},
                "当前公司未启用项目业务。",
                "enabled project business scene",
                action_key="project.lifecycle",
            ),
            _fact(
                "project_member_scopes",
                "项目成员数据范围",
                "not_applicable",
                0,
                "当前公司未启用项目业务。",
                "sc.project.member.assignment.company_id/active",
                action_key="project.member.permission",
            ),
        ]
        return _domain_result(
            env,
            company,
            "D-11",
            facts,
            "项目业务未发布或未启用，本领域不适用，且不读取历史项目、阶段或负责人资格。",
        )

    Project = env["project.project"].sudo()
    Stage = env["project.project.stage"].sudo()
    projects = Project.search(_active_domain(
        Project,
        [("company_id", "=", company.id)],
    ))
    stages = Stage.search(_active_domain(Stage))
    Requirement = env["sc.project.stage.requirement.item"].sudo()
    requirements = Requirement.search(_active_domain(Requirement))
    manager_group = env.ref(
        "smart_construction_core.group_sc_cap_project_manager",
        raise_if_not_found=False,
    )
    managers = manager_group.sudo().users.filtered(
        lambda user: user.active
        and company in user.company_ids
    ) if manager_group else company.env["res.users"].browse()
    projects_without_manager = projects.filtered(
        lambda project: not project.manager_id and not project.user_id
    )
    MemberAssignment = env["sc.project.member.assignment"].sudo()
    member_scopes = MemberAssignment.search([
        ("company_id", "=", company.id),
        ("active", "=", True),
        ("project_id.active", "=", True),
    ])
    project_model = env["project.project"].with_user(env.user)
    can_read_projects = project_model.check_access_rights(
        "read",
        raise_exception=False,
    )
    visible_projects = (
        project_model.search_count([("id", "in", projects.ids)])
        if can_read_projects and projects
        else 0
    )
    member_action_key = (
        "project.member.permission"
        if visible_projects
        else ""
    )
    facts = [
        _fact(
            "project_managers",
            "当前公司项目经理资格",
            "satisfied" if managers else "runtime_dependent",
            len(managers),
            {
                "satisfied": "当前公司已有可用项目经理资格。",
                "runtime_dependent": (
                    "未配置固定项目经理时，项目创建服务仍按具体办理人资格回退，"
                    "因此是办理时动态条件。"
                ),
            },
            "res.groups + res.users.company_ids",
            action_key="project.creation",
        ),
        _fact(
            "project_stages",
            "项目阶段",
            "satisfied" if stages else "missing",
            len(stages),
            {
                "satisfied": "项目阶段已具备。",
                "missing": "项目模型需要至少一个可用阶段。",
            },
            "project.project.stage",
            action_key="project.lifecycle",
        ),
        _fact(
            "stage_requirements",
            "项目阶段要求",
            "not_applicable" if not requirements else "satisfied",
            len(requirements),
            {
                "satisfied": "当前已配置额外的项目阶段要求。",
                "not_applicable": (
                    "当前未配置额外阶段要求，采用模型默认流程。"
                ),
            },
            "sc.project.stage.requirement.item",
            action_key="project.stage.requirements",
        ),
        _fact(
            "existing_projects",
            "已有项目",
            "satisfied" if projects else "missing",
            len(projects),
            {
                "satisfied": "项目业务已有项目数据。",
                "missing": (
                    "项目业务已启用但尚无项目数据时记为尚未配置，"
                    "不判为配置错误。"
                ),
            },
            "project.project.company_id",
            action_key="project.creation",
            required_for_start=False,
        ),
        _fact(
            "project_manager_coverage",
            "已有项目负责人覆盖",
            (
                "not_applicable"
                if not projects
                else "runtime_dependent" if projects_without_manager else "satisfied"
            ),
            {
                "projects": len(projects),
                "without_manager": len(projects_without_manager),
            },
            {
                "satisfied": "已有项目均已设置负责人或项目经理。",
                "runtime_dependent": (
                    "已有项目尚未设置负责人；应在项目创建或后续办理中维护。"
                ),
                "not_applicable": (
                    "当前尚无项目，暂不需要核对项目负责人覆盖。"
                ),
            },
            "project.project.manager_id/user_id",
            action_key="project.lifecycle",
        ),
        _fact(
            "project_member_scopes",
            "项目成员数据范围",
            (
                "not_applicable"
                if not projects
                else "satisfied" if member_scopes else "missing"
            ),
            len(member_scopes),
            {
                "satisfied": "已有项目已配置项目成员数据范围。",
                "missing": (
                    "已有项目尚未配置项目成员数据范围；"
                    "需要由业务配置管理员在数据权限中维护项目成员授权。"
                ),
                "not_applicable": (
                    "当前尚无项目，暂不需要配置项目成员数据范围。"
                ),
            },
            "sc.project.member.assignment.company_id/active",
            action_key=member_action_key,
            observed_label="有效项目成员数据范围 %s 条" % len(
                member_scopes
            ),
            issue_title="项目成员数据范围未配置",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-11",
        facts,
        "确认项目阶段，以及已有项目的负责人和成员权限是否已准备好。",
    )


def _scenario_domain(env, company) -> dict[str, Any]:
    return env[
        "sc.enterprise.initialization.diagnosis"
    ]._evaluate_scenario_domain(company)


DOMAIN_EVALUATORS = {
    "D-01": _identity_domain,
    "D-02": _organization_domain,
    "D-03": _job_domain,
    "D-04": _personnel_domain,
    "D-05": _role_domain,
    "D-06": _approval_domain,
    "D-07": _dictionary_domain,
    "D-08": _cost_domain,
    "D-09": _material_domain,
    "D-10": _finance_domain,
    "D-11": _project_domain,
    "D-12": _scenario_domain,
}


def _domain_result(
    env,
    company,
    domain_id: str,
    facts: list[dict[str, Any]],
    summary: str,
) -> dict[str, Any]:
    definition = DOMAIN_BY_ID[domain_id]
    status = _status_for_facts(facts)
    action_keys = [
        fact["action_key"]
        for fact in facts
        if fact.get("action_key")
    ]
    actions_by_key = _action_map(
        env,
        action_keys,
        require_writable=domain_id != "D-12",
    )
    actions = []
    seen_actions = set()
    for fact in facts:
        if fact["state"] == "not_applicable":
            continue
        for action in actions_by_key.get(fact.get("action_key") or "", []):
            if action["key"] in seen_actions:
                continue
            seen_actions.add(action["key"])
            actions.append(action)
    issues = [
        issue
        for issue in (
            _issue_from_fact(
                fact,
                actions_by_key.get(fact.get("action_key") or "", []),
            )
            for fact in facts
        )
        if issue
    ]
    issues.sort(
        key=lambda issue: (
            not issue.get("blocking"),
            issue.get("severity") != "error",
        )
    )
    return {
        "domain": dict(definition),
        "status": status,
        "status_label": STATUS_LABELS[status],
        "summary": summary,
        "facts": facts,
        "issues": issues,
        "actions": actions,
    }


def enterprise_initialization_catalog(env, company) -> dict[str, Any]:
    domains = []
    blocking_issue_count = 0
    cache_token = _INITIALIZATION_REQUEST_CACHE.set({})
    try:
        for definition in sorted(
            DOMAIN_CATALOG,
            key=lambda row: row["sequence"],
        ):
            result = DOMAIN_EVALUATORS[definition["domain_id"]](env, company)
            blocking_issue_count += sum(
                1
                for issue in result["issues"]
                if issue.get("blocking")
            )
            domains.append({
                **dict(definition),
                "read_intent": READ_INTENT,
                "status": result["status"],
                "status_label": result["status_label"],
                "summary": result["summary"],
                "facts": result["facts"],
                "facts_toggle_label": (
                    CATALOG_PRESENTATION["facts_toggle_template"]
                    % len(result["facts"])
                ),
                "issues": result["issues"],
                "primary_action": next(
                    (
                        issue["actions"][0]
                        for issue in result["issues"]
                        if issue.get("actions")
                    ),
                    None,
                ),
            })
    finally:
        _INITIALIZATION_REQUEST_CACHE.reset(cache_token)
    company = _company_payload(company)
    start_ready = blocking_issue_count == 0
    presentation = {
        **CATALOG_PRESENTATION,
        "company_context": (
            CATALOG_PRESENTATION["company_context_prefix"]
            + company["name"]
            + "。"
        ),
        "blocking_notice": (
            "开始使用前，还有 %s 项必须处理。" % blocking_issue_count
            if blocking_issue_count
            else ""
        ),
        "start": {
            **CATALOG_PRESENTATION["start"],
            "title": (
                CATALOG_PRESENTATION["start"]["ready_title"]
                if start_ready
                else CATALOG_PRESENTATION["start"]["blocked_title"]
            ),
            "description": (
                CATALOG_PRESENTATION["start"]["ready_description"]
                if start_ready
                else CATALOG_PRESENTATION["start"]["blocked_description"]
            ),
        },
    }
    return {
        "contract_version": CONTRACT_VERSION,
        "company": company,
        "domains": domains,
        "blocking_issue_count": blocking_issue_count,
        "start_ready": start_ready,
        "presentation": presentation,
        "evaluated_at": str(env.cr.now()),
    }


def evaluate_enterprise_initialization_domain(
    env,
    domain_id: str,
    company,
    *,
    allowed: bool,
) -> dict[str, Any]:
    definition = DOMAIN_BY_ID.get(domain_id)
    if not definition:
        raise ValueError("ENTERPRISE_INITIALIZATION_DOMAIN_UNKNOWN")
    if not allowed:
        return {
            "contract_version": CONTRACT_VERSION,
            "company": _company_payload(company),
            "domain": dict(definition),
            "status": "forbidden",
            "status_label": STATUS_LABELS["forbidden"],
            "summary": "当前用户无权查看该企业配置领域。",
            "facts": [],
            "issues": [],
            "actions": [],
            "evaluated_at": str(env.cr.now()),
        }
    result = DOMAIN_EVALUATORS[domain_id](env, company)
    return {
        "contract_version": CONTRACT_VERSION,
        "company": _company_payload(company),
        **result,
        "evaluated_at": str(env.cr.now()),
    }
