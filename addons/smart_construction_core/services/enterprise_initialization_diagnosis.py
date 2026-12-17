# -*- coding: utf-8 -*-
"""Read-only enterprise initialization domain diagnosis.

This service summarizes existing authoritative facts.  It does not persist a
completion flag, duplicate approval eligibility rules, or mutate configuration.
"""
from __future__ import annotations

from typing import Any


CONTRACT_VERSION = "enterprise_initialization.v1"
READ_INTENT = "enterprise.initialization.domain.get"

STATUS_LABELS = {
    "ready": "已具备办理条件",
    "not_configured": "尚未配置",
    "misconfigured": "配置存在问题",
    "runtime_dependent": "办理时动态判断",
    "not_applicable": "当前企业不适用",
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
        "sequence": 20,
    },
    {
        "domain_id": "D-03",
        "key": "job.management",
        "label": "岗位管理",
        "group_key": "foundation",
        "group_label": "企业与组织",
        "sequence": 30,
    },
    {
        "domain_id": "D-04",
        "key": "personnel.management",
        "label": "人员管理",
        "group_key": "people_access",
        "group_label": "人员与权限",
        "sequence": 40,
    },
    {
        "domain_id": "D-05",
        "key": "enterprise.roles",
        "label": "企业角色",
        "group_key": "people_access",
        "group_label": "人员与权限",
        "sequence": 50,
    },
    {
        "domain_id": "D-06",
        "key": "approval.configuration",
        "label": "审批配置",
        "group_key": "business_controls",
        "group_label": "业务管控",
        "sequence": 60,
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


def _fact(
    fact_id: str,
    label: str,
    state: str,
    observed: Any,
    requirement: str,
    source_ref: str,
    *,
    action_key: str = "",
) -> dict[str, Any]:
    return {
        "fact_id": fact_id,
        "label": label,
        "state": state,
        "state_label": FACT_STATE_LABELS[state],
        "observed": observed,
        "requirement": requirement,
        "source_ref": source_ref,
        "action_key": action_key,
    }


def _issue_from_fact(fact: dict[str, Any]) -> dict[str, Any] | None:
    state = fact["state"]
    if state == "satisfied":
        return None
    code = {
        "missing": "INITIALIZATION_FACT_MISSING",
        "invalid": "INITIALIZATION_FACT_INVALID",
        "runtime_dependent": "INITIALIZATION_FACT_RUNTIME_DEPENDENT",
        "not_applicable": "INITIALIZATION_FACT_NOT_APPLICABLE",
        "satisfied": "",
    }[state]
    severity = {
        "missing": "notice",
        "invalid": "error",
        "runtime_dependent": "notice",
        "not_applicable": "notice",
    }[state]
    return {
        "code": code,
        "severity": severity,
        "severity_label": SEVERITY_LABELS[severity],
        "blocking": False,
        "message": fact["requirement"],
        "fact_id": fact["fact_id"],
        "action_key": fact.get("action_key") or "",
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


def _action_entries(env, keys: list[str] | None = None) -> list[dict[str, Any]]:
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
        return []
    catalog = project_native_handling_catalog(env, {
        "code": "enterprise.initialization",
        "extensions": {
            "native_handling_entry_source": {
                "view_xmlid": view_xmlid,
            },
        },
    }) or {}
    wanted = set(keys or [])
    if not wanted:
        return []
    rows = []
    for group in catalog.get("groups") or []:
        for item in group.get("items") or []:
            remediation_keys = list(item.get("remediation_keys") or [])
            if not wanted.intersection(remediation_keys):
                continue
            action_xmlid = str(item.get("action_xmlid") or "")
            native_action = env.ref(
                action_xmlid,
                raise_if_not_found=False,
            )
            action_id = int(getattr(native_action, "id", 0) or 0)
            rows.append({
                "key": action_xmlid,
                "label": str(item.get("label") or ""),
                "target": {
                    "type": "action",
                    "action_xmlid": action_xmlid,
                    "action_id": action_id,
                },
            })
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
            "企业主体必须有名称。",
            "res.company.name",
            action_key="enterprise.info",
        ),
        _fact(
            "company_currency",
            "公司币种",
            "satisfied" if getattr(company, "currency_id", False) else "invalid",
            bool(getattr(company, "currency_id", False)),
            "企业必须绑定有效币种。",
            "res.company.currency_id",
            action_key="enterprise.info",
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
            "公司应声明有效的默认付款条件。",
            "res.company.sc_default_payment_terms",
            action_key="enterprise.info",
        ),
        _fact(
            "cost_fact_source",
            "成本事实来源",
            "satisfied" if cost_sources == 1 else "invalid",
            cost_sources,
            "凭证、采购、入库三类成本事实来源必须且只能启用一个。",
            "res.company._check_single_cost_fact_authority",
            action_key="enterprise.info",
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
            "当前公司尚未建立部门；可按实际组织开始配置。",
            "hr.department.company_id",
            action_key="organization.department",
        ),
        _fact(
            "department_structure",
            "部门层级与负责人归属",
            "not_applicable" if not departments else ("invalid" if invalid else "satisfied"),
            len(invalid),
            "部门上级和负责人必须属于当前公司。",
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
            "当前公司尚未建立岗位；标准安装不预制企业岗位。",
            "hr.job.company_id",
            action_key="job.management",
        ),
        _fact(
            "job_department_scope",
            "岗位所属部门",
            "not_applicable" if not jobs else ("invalid" if invalid else "satisfied"),
            len(invalid),
            "岗位关联的部门必须属于当前公司。",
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
    linked = employees.filtered(
        lambda row: row.user_id
        and row.user_id.active
        and company in row.user_id.company_ids
    )
    facts = [
        _fact(
            "employees",
            "有效员工档案",
            "satisfied" if employees else "missing",
            len(employees),
            "当前公司尚未建立有效员工档案。",
            "hr.employee.company_id/active",
            action_key="personnel.record",
        ),
        _fact(
            "internal_users",
            "有效内部用户账号",
            "satisfied" if users else "missing",
            len(users),
            "当前公司尚未建立启用的内部用户账号。",
            "res.users.company_ids/active/share",
            action_key="user.management",
        ),
        _fact(
            "employee_user_link",
            "员工与账号关联",
            "satisfied" if linked else "missing",
            len(linked),
            "员工档案与有效内部账号之间尚未建立身份关联。",
            "hr.employee.user_id",
            action_key="personnel.record",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-04",
        facts,
        "员工、启用账号及其身份关联分别来自现有事实。",
    )


def _role_domain(env, company) -> dict[str, Any]:
    Role = env["sc.business.role"].sudo()
    Assignment = env["sc.user.role.assignment"].sudo()
    roles = Role.search([
        ("company_id", "=", company.id),
        ("state", "=", "enabled"),
    ])
    assignments = Assignment.search([
        ("company_id", "=", company.id),
        ("state", "=", "active"),
        ("user_id.active", "=", True),
        ("user_id.company_ids", "in", [company.id]),
    ])
    facts = [
        _fact(
            "business_roles",
            "已启用企业角色",
            "satisfied" if roles else "missing",
            len(roles),
            "当前公司尚无启用的企业角色。",
            "sc.business.role",
            action_key="business.role",
        ),
        _fact(
            "role_assignments",
            "有效人员角色分配",
            "satisfied" if assignments else "missing",
            len(assignments),
            "标准角色存在不等于人员已获得授权；当前尚无有效的企业角色分配。",
            "sc.user.role.assignment",
            action_key="user.role.assignment",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-05",
        facts,
        "企业角色定义与真实人员授权分开核对。",
    )


def _approval_domain(env, company) -> dict[str, Any]:
    from odoo.addons.smart_construction_core.models.support.approval_reviewer_guard import (
        _company_group_reviewers,
    )

    Policy = env["sc.approval.policy"].sudo()
    Diagnostic = env["sc.approval.configuration.diagnostic"]
    policies = Policy.search([
        ("company_id", "in", [company.id, False]),
        ("active", "=", True),
    ])
    enabled = policies.filtered(
        lambda row: row.approval_required and row.mode != "none"
    )
    drafts = policies - enabled
    blocking_count = 0
    dynamic_count = 0
    for policy in enabled:
        result = Diagnostic.diagnose(policy, company=company)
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
    in_flight_count = env["tier.review"].sudo().search_count([
        ("model", "in", enabled.mapped("target_model")),
        ("company_id", "in", [company.id, False]),
        ("status", "in", ["waiting", "pending"]),
    ]) if enabled else 0
    configured_scopes = 0
    for group_xmlid in Policy.APPROVAL_SCOPE_GROUP_XMLIDS.values():
        group = env.ref(group_xmlid, raise_if_not_found=False)
        if _company_group_reviewers(group, company):
            configured_scopes += 1
    facts = [
        _fact(
            "approval_policies",
            "审批规则",
            "satisfied" if enabled else "missing",
            {"draft": len(drafts), "enabled": len(enabled)},
            "当前没有已启用的审批规则；未启用审批的业务按原流程直接办理。",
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
            "已启用审批规则所需的岗位必须在当前公司具有有效人员。",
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
            "已启用审批规则存在确定性配置问题，办理时无法形成有效审批链。",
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
            "审批人可能依赖当前项目负责人、申请人回避或相邻步骤，具体资格在办理时重新裁决。",
            "sc.approval.configuration.diagnostic",
            action_key="approval.scope",
        ),
        _fact(
            "approval_in_flight",
            "在途审批",
            "runtime_dependent" if in_flight_count else "satisfied",
            in_flight_count,
            "在途审批保留原规则语义；本摘要不暴露无权查看的业务记录。",
            "tier.review",
            action_key="approval.policy",
        ),
    ]
    return _domain_result(
        env,
        company,
        "D-06",
        facts,
        "审批规则复用 04B 统一诊断；仅输出聚合数量和当前用户可见的处理入口。",
    )


DOMAIN_EVALUATORS = {
    "D-01": _identity_domain,
    "D-02": _organization_domain,
    "D-03": _job_domain,
    "D-04": _personnel_domain,
    "D-05": _role_domain,
    "D-06": _approval_domain,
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
    issues = [
        issue
        for issue in (_issue_from_fact(fact) for fact in facts)
        if issue
    ]
    action_keys = [
        fact["action_key"]
        for fact in facts
        if fact.get("action_key")
    ]
    return {
        "domain": dict(definition),
        "status": status,
        "status_label": STATUS_LABELS[status],
        "summary": summary,
        "facts": facts,
        "issues": issues,
        "actions": _action_entries(env, action_keys),
    }


def enterprise_initialization_catalog(env, company) -> dict[str, Any]:
    return {
        "contract_version": CONTRACT_VERSION,
        "company": _company_payload(company),
        "domains": [
            {
                **dict(row),
                "read_intent": READ_INTENT,
            }
            for row in DOMAIN_CATALOG
        ],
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
