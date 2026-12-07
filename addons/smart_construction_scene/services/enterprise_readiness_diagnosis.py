#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only enterprise readiness diagnosis service.

Evaluates the 12 approved readiness rules against authoritative business facts.
It never creates, copies, or mutates business facts and never grants roles or
permissions.  Each rule returns status, evidence, failure reason, affected
scenarios, remediation entry and a suggested responsible party.
"""

from __future__ import annotations

from typing import Any


RULE_LABELS = {
    "enterprise.identity": "企业身份", "enterprise.organization": "组织架构",
    "enterprise.positions": "岗位体系", "enterprise.users": "用户身份",
    "enterprise.employees": "员工档案", "enterprise.user_employee_link": "用户与员工关联",
    "enterprise.user_org_position": "用户与部门、岗位关系", "enterprise.roles": "系统角色",
    "enterprise.project_responsibility": "项目成员责任", "enterprise.scenario_enablement": "企业场景启用",
    "enterprise.scenario_dependencies": "场景依赖", "enterprise.role_delivery": "角色工作空间交付",
}
STATUS_LABELS = {"VERIFIED": "已验证", "CONFIGURED": "已配置",
                 "NOT_CONFIGURED": "未配置", "NOT_EVALUATED": "待业务验证"}
SECTION_DEFINITIONS = {
    "enterprise": {
        "key": "enterprise_foundation",
        "label": "企业与组织",
        "sequence": 10,
    },
    "user": {
        "key": "people_access",
        "label": "人员、账号与权限",
        "sequence": 20,
    },
    "scenario": {
        "key": "scenario_enablement",
        "label": "业务场景与启用验证",
        "sequence": 30,
    },
}
RULE_SECTIONS = {
    "enterprise.identity": "enterprise",
    "enterprise.organization": "enterprise",
    "enterprise.positions": "enterprise",
    "enterprise.users": "user",
    "enterprise.employees": "user",
    "enterprise.user_employee_link": "user",
    "enterprise.user_org_position": "user",
    "enterprise.roles": "user",
    "enterprise.project_responsibility": "user",
    "enterprise.scenario_enablement": "scenario",
    "enterprise.scenario_dependencies": "scenario",
    "enterprise.role_delivery": "scenario",
}
PROJECT_SCENARIO_KEYS = frozenset({
    "project.initiation",
    "project.tender",
    "project.planning",
    "project.delivery_record",
    "project.quality",
    "project.safety",
})


def _section(rule_key: str) -> dict[str, Any]:
    section = SECTION_DEFINITIONS.get(RULE_SECTIONS.get(rule_key, ""))
    if not section:
        raise ValueError(f"unknown enterprise readiness section for rule: {rule_key}")
    return section


def _summary(rules: list[dict[str, Any]]) -> dict[str, int]:
    applicable = [rule for rule in rules if rule["applicability"]]
    return {
        "rule_count": len(rules),
        "applicable_count": len(applicable),
        "verified_count": sum(rule["status"] == "VERIFIED" for rule in applicable),
        "configured_count": sum(rule["status"] == "CONFIGURED" for rule in applicable),
        "needs_attention_count": sum(rule["status"] == "NOT_CONFIGURED" for rule in applicable),
        "pending_business_validation_count": sum(
            rule["status"] == "NOT_EVALUATED" for rule in applicable
        ),
        "not_applicable_count": len(rules) - len(applicable),
    }


def _rule(
    *,
    rule_key: str,
    layer: str,
    applicability: bool,
    status: str,
    source: str,
    evidence: dict[str, Any],
    failure_reason: str,
    affected_scenarios: list[str],
    remediation_entry: str,
    responsible_party: str,
) -> dict[str, Any]:
    section = _section(rule_key)
    return {
        "rule_key": rule_key,
        "label": RULE_LABELS[rule_key],
        "section_key": section["key"],
        "section_label": section["label"],
        "section_sequence": section["sequence"],
        "status_label": STATUS_LABELS[status] if applicability else "不适用",
        "evaluation_layer": layer,
        "applicability": applicability,
        "status": status,
        "authoritative_source": source,
        "evidence": evidence,
        "failure_reason": failure_reason,
        "affected_scenarios": affected_scenarios,
        "remediation_entry": remediation_entry,
        "suggested_responsible_party": responsible_party,
    }


def evaluate_enterprise_readiness(env, *, company_id: int) -> dict[str, Any]:
    company = env["res.company"].browse(company_id).exists()
    company_domain = [("company_id", "=", company_id)]

    identity_status = "NOT_CONFIGURED"
    identity_reason = "企业不存在"
    if company:
        if company.name and company.currency_id:
            identity_status = "VERIFIED"
            identity_reason = ""
        else:
            identity_status = "CONFIGURED"
            identity_reason = "企业存在但必要字段未完整"

    dept_count = env["hr.department"].sudo().search_count(company_domain)
    job_count = env["hr.job"].sudo().search_count(company_domain)
    user_count = env["res.users"].sudo().search_count(
        [("share", "=", False), ("active", "=", True), ("company_ids", "in", [company_id])]
    )
    employee_count = env["hr.employee"].sudo().search_count(company_domain + [("active", "=", True)])
    linked_employee_count = env["hr.employee"].sudo().search_count(company_domain + [("active", "=", True), ("user_id.active", "=", True), ("user_id", "!=", False)])
    positioned_employee_count = env["hr.employee"].sudo().search_count(
        company_domain + [("active", "=", True), ("user_id.active", "=", True), ("user_id", "!=", False), ("department_id", "!=", False), ("job_id", "!=", False)]
    )

    assignable_group_ids = env["res.groups"].sudo().search(
        [("sc_assignable_user_permission", "=", True)]
    ).ids
    role_user_count = 0
    if assignable_group_ids:
        role_user_count = env["res.users"].sudo().search_count(
            [("share", "=", False), ("active", "=", True), ("groups_id", "in", assignable_group_ids), ("company_ids", "in", [company_id])]
        )
    project_responsibility_count = env["sc.project.member.assignment"].sudo().search_count(
        [("company_id", "=", company_id)]
    )
    project_count = env["project.project"].sudo().search_count(
        [("company_id", "=", company_id)]
    )
    from odoo.addons.smart_construction_core.services.scenario_surface_projection import load_runtime_surface
    from odoo.addons.smart_construction_scene.services.business_scene_enablement import business_key
    from odoo.addons.smart_construction_scene.services.tenant_scene_activation import read_tenant_enablement
    business_keys = [
        business_key(row["key"])
        for row in load_runtime_surface(env)["scenarios"]
        if str(row.get("key") or "").strip()
    ]
    enabled_scene_keys = [key for key in business_keys if read_tenant_enablement(env, company_id, key)]
    enabled_scene_count = len(enabled_scene_keys)
    project_enabled = any(
        business_key(key) in enabled_scene_keys
        for key in PROJECT_SCENARIO_KEYS
    )

    def _count_status(count: int, reason: str) -> str:
        if count <= 0:
            return "NOT_CONFIGURED"
        return "CONFIGURED"

    rules: list[dict[str, Any]] = [
        _rule(
            rule_key="enterprise.identity",
            layer="enterprise",
            applicability=True,
            status=identity_status,
            source="res.company",
            evidence={"company_id": company.id if company else 0},
            failure_reason=identity_reason,
            affected_scenarios=["global"],
            remediation_entry="enterprise.info",
            responsible_party="企业管理员",
        ),
        _rule(
            rule_key="enterprise.organization",
            layer="enterprise",
            applicability=True,
            status=_count_status(dept_count, "组织事实缺失"),
            source="hr.department",
            evidence={"department_count": dept_count},
            failure_reason="" if dept_count else "组织事实缺失",
            affected_scenarios=["project_management", "procurement", "finance"],
            remediation_entry="organization.department",
            responsible_party="组织管理负责人",
        ),
        _rule(
            rule_key="enterprise.positions",
            layer="enterprise",
            applicability=True,
            status=_count_status(job_count, "岗位事实缺失"),
            source="hr.job",
            evidence={"job_count": job_count},
            failure_reason="" if job_count else "岗位事实缺失",
            affected_scenarios=["project_management", "procurement", "finance"],
            remediation_entry="job.management",
            responsible_party="人力/组织负责人",
        ),
        _rule(
            rule_key="enterprise.users",
            layer="enterprise",
            applicability=True,
            status=_count_status(user_count, "用户事实缺失"),
            source="res.users",
            evidence={"user_count": user_count},
            failure_reason="" if user_count else "用户事实缺失",
            affected_scenarios=["role_delivery"],
            remediation_entry="user.management",
            responsible_party="用户管理员",
        ),
        _rule(
            rule_key="enterprise.employees",
            layer="enterprise",
            applicability=True,
            status=_count_status(employee_count, "员工档案缺失"),
            source="hr.employee",
            evidence={"employee_count": employee_count},
            failure_reason="" if employee_count else "员工档案缺失",
            affected_scenarios=["role_delivery"],
            remediation_entry="personnel.record",
            responsible_party="人力负责人",
        ),
        _rule(
            rule_key="enterprise.user_employee_link",
            layer="enterprise",
            applicability=True,
            status=_count_status(linked_employee_count, "用户与员工关联缺失"),
            source="hr.employee.user_id",
            evidence={"linked_employee_count": linked_employee_count},
            failure_reason="" if linked_employee_count else "用户与员工关联缺失",
            affected_scenarios=["role_delivery"],
            remediation_entry="personnel.record",
            responsible_party="人力/用户管理员",
        ),
        _rule(
            rule_key="enterprise.user_org_position",
            layer="enterprise",
            applicability=True,
            status=_count_status(positioned_employee_count, "部门/岗位关系缺失"),
            source="hr.employee.department_id/job_id",
            evidence={"positioned_employee_count": positioned_employee_count},
            failure_reason="" if positioned_employee_count else "部门/岗位关系缺失",
            affected_scenarios=["role_delivery"],
            remediation_entry="personnel.record",
            responsible_party="组织/人力负责人",
        ),
        _rule(
            rule_key="enterprise.roles",
            layer="user",
            applicability=True,
            status=_count_status(role_user_count, "系统角色未分配"),
            source="res.groups + sc_assignable_user_permission",
            evidence={"role_user_count": role_user_count},
            failure_reason="" if role_user_count else "系统角色未分配",
            affected_scenarios=["role_delivery"],
            remediation_entry="data.permission",
            responsible_party="业务配置管理员",
        ),
        _rule(
            rule_key="enterprise.project_responsibility",
            layer="user",
            applicability=project_enabled and project_count > 0,
            status=(
                _count_status(project_responsibility_count, "项目责任未建立")
                if project_enabled and project_count > 0
                else "NOT_EVALUATED"
            ),
            source="sc.project.member.assignment",
            evidence={
                "project_count": project_count,
                "project_responsibility_count": project_responsibility_count,
            },
            failure_reason=(
                ""
                if not project_enabled or project_responsibility_count
                else "项目成员责任未配置；请维护现有项目的成员责任"
                if project_count > 0
                else "尚未建立项目；创建项目后再配置项目成员责任"
                if project_enabled
                else ""
            ),
            affected_scenarios=sorted(PROJECT_SCENARIO_KEYS),
            remediation_entry="project.member.permission",
            responsible_party="项目负责人",
        ),
        _rule(
            rule_key="enterprise.scenario_enablement",
            layer="scenario",
            applicability=True,
            status=_count_status(enabled_scene_count, "未启用任何场景"),
            source="sc.scene.company.enablement",
            evidence={"enabled_scene_count": enabled_scene_count},
            failure_reason="" if enabled_scene_count else "未启用任何场景",
            affected_scenarios=["all"],
            remediation_entry="scenario.enablement",
            responsible_party="业务配置管理员",
        ),
        _rule(
            rule_key="enterprise.scenario_dependencies",
            layer="scenario",
            applicability=enabled_scene_count > 0,
            status=("NOT_EVALUATED" if enabled_scene_count > 0 else ""),
            source="sc.scene.company.enablement; business dependencies not evaluated",
            evidence={"enabled_scene_count": enabled_scene_count},
            failure_reason="",
            affected_scenarios=["enabled"],
            remediation_entry="readiness.diagnosis",
            responsible_party="对应业务负责人",
        ),
        _rule(
            rule_key="enterprise.role_delivery",
            layer="user",
            applicability=enabled_scene_count > 0,
            status=("NOT_EVALUATED" if enabled_scene_count > 0 and role_user_count > 0 else ("NOT_CONFIGURED" if enabled_scene_count > 0 else "")),
            source="role_surface + route authority",
            evidence={"role_user_count": role_user_count, "enabled_scene_count": enabled_scene_count},
            failure_reason="" if role_user_count else "角色未分配",
            affected_scenarios=["all"],
            remediation_entry="data.permission",
            responsible_party="业务配置管理员",
        ),
    ]

    # Bind remediation to the same authorized native entry projection as the
    # workspace. No role/action whitelist is maintained by this diagnosis.
    from odoo.addons.smart_core.core.native_handling_entry_catalog import project_native_handling_catalog
    action = env.ref(
        "smart_construction_core.action_sc_enterprise_initialization",
        raise_if_not_found=False,
    )
    view = action.sudo().view_id if action else None
    view_xmlid = view.get_external_id().get(view.id) if view else ""
    scene = {
        "code": "enterprise.setup",
        "extensions": {
            "native_handling_entry_source": {
                "view_xmlid": view_xmlid,
            },
        },
    } if view_xmlid else {}
    catalog = project_native_handling_catalog(env, scene) if scene else None
    decorate_remediation(rules, catalog)
    company_name = company.display_name if company else ""
    return {
        "contract_version": "enterprise_readiness.v2",
        "company_id": company_id,
        "company_name": company_name,
        "maintenance_scope": {
            "kind": "enterprise_configuration",
            "company_id": company_id,
            "company_name": company_name,
            "enterprise_managed": [
                "企业信息",
                "组织架构与岗位",
                "人员与账号",
                "业务角色与允许公司",
                "企业场景选择",
            ],
            "platform_managed": [
                "企业创建",
                "首个企业管理员",
                "产品版本发布",
                "平台技术配置",
            ],
            "business_validation_required": [
                "场景依赖",
                "角色工作空间交付",
            ],
        },
        "summary": _summary(rules),
        "checked_at": env.cr.now(),
        "rules": rules,
    }


def decorate_remediation(rules, catalog):
    entries = {}
    for group in (catalog or {}).get("groups", []):
        for item in group.get("items", []):
            for key in item.get("remediation_keys", []):
                if key in entries:
                    raise ValueError("READINESS_REMEDIATION_AMBIGUOUS")
                entries[key] = {"kind": "handling_entry", "key": item["key"], "label": item["label"]}
    for rule in rules:
        key = rule["remediation_entry"]
        rule["remediation"] = entries.get(key) if rule["applicability"] else None
        if key == "scenario.enablement" and rule["applicability"]:
            rule["remediation"] = {"kind": "anchor", "key": "enterprise-scenario-activation", "label": "前往场景管理"}
        # An evaluated fact is not proof of an unexecuted business journey.
        if rule["rule_key"] == "enterprise.scenario_dependencies" and rule["applicability"]:
            rule["failure_reason"] = "基础配置不代替各业务场景的实际办理验证。"
        if rule["rule_key"] == "enterprise.role_delivery" and rule["status"] == "NOT_EVALUATED":
            rule["failure_reason"] = "请使用对应业务账号验证工作入口及数据范围。"
