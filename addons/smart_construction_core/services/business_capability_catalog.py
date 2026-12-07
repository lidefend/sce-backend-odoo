# -*- coding: utf-8 -*-
"""Product business-capability catalog shown as role business duties.

The catalog is user-facing business language. Capability groups and native
groups are implementation details and are never selected by enterprise users.
"""
from __future__ import annotations

from copy import deepcopy


BUSINESS_SURFACES = (
    {"key": "workbench", "label": "工作台", "sequence": 10},
    {"key": "project", "label": "项目中心", "sequence": 20},
    {"key": "contract", "label": "合同中心", "sequence": 30},
    {"key": "cost", "label": "成本中心", "sequence": 40},
    {"key": "supply_chain", "label": "供应链与资源中心", "sequence": 50},
    {"key": "finance", "label": "财务中心", "sequence": 60},
    {"key": "accounting", "label": "会计账务中心", "sequence": 70},
    {"key": "tax", "label": "税务中心", "sequence": 80},
    {"key": "reporting", "label": "报表中心", "sequence": 90},
    {"key": "administration", "label": "行政中心", "sequence": 100},
    {"key": "product_configuration", "label": "产品配置", "sequence": 110},
)

_SURFACE_BY_KEY = {row["key"]: row for row in BUSINESS_SURFACES}
_SURFACE_BY_LABEL = {row["label"]: row for row in BUSINESS_SURFACES}
_CENTER_SURFACE = {
    "project": "project",
    "quality": "project",
    "safety": "project",
    "contract": "contract",
    "cost": "cost",
    "material": "supply_chain",
    "purchase": "supply_chain",
    "labor": "supply_chain",
    "subcontract": "supply_chain",
    "equipment": "supply_chain",
    "partner": "supply_chain",
    "finance": "finance",
    "settlement": "finance",
    "accounting": "accounting",
    "data": "reporting",
    "business": "workbench",
}


BUSINESS_CAPABILITIES = (
    {
        "key": "project.view",
        "label": "查看项目及项目进度",
        "center_key": "project",
        "center_label": "项目管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_project_read",
        "sequence": 10,
    },
    {
        "key": "project.operate",
        "label": "创建、维护并推进项目",
        "center_key": "project",
        "center_label": "项目管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_project_user",
        "sequence": 11,
    },
    {
        "key": "project.approve",
        "label": "审批项目业务",
        "center_key": "project",
        "center_label": "项目管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_project_manager",
        "sequence": 12,
    },
    {
        "key": "contract.view",
        "label": "查看合同及合同执行",
        "center_key": "contract",
        "center_label": "合同管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_contract_read",
        "sequence": 20,
    },
    {
        "key": "contract.operate",
        "label": "创建、修改并提交合同",
        "center_key": "contract",
        "center_label": "合同管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_contract_user",
        "sequence": 21,
    },
    {
        "key": "contract.approve",
        "label": "审批合同业务",
        "center_key": "contract",
        "center_label": "合同管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_contract_manager",
        "sequence": 22,
    },
    {
        "key": "cost.view",
        "label": "查看成本台账及分析",
        "center_key": "cost",
        "center_label": "成本管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_cost_read",
        "sequence": 30,
    },
    {
        "key": "cost.operate",
        "label": "维护预算、清单和成本业务",
        "center_key": "cost",
        "center_label": "成本管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_cost_user",
        "sequence": 31,
    },
    {
        "key": "cost.approve",
        "label": "审批成本业务",
        "center_key": "cost",
        "center_label": "成本管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_cost_manager",
        "sequence": 32,
    },
    {
        "key": "finance.view",
        "label": "查看付款及资金业务",
        "center_key": "finance",
        "center_label": "财务管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_finance_read",
        "sequence": 40,
    },
    {
        "key": "finance.operate",
        "label": "办理付款及资金业务",
        "center_key": "finance",
        "center_label": "财务管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_finance_user",
        "sequence": 41,
    },
    {
        "key": "finance.approve",
        "label": "审批付款及资金业务",
        "center_key": "finance",
        "center_label": "财务管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_finance_manager",
        "sequence": 42,
    },
    {
        "key": "accounting.view",
        "label": "查看会计账务",
        "center_key": "accounting",
        "center_label": "会计账务",
        "group_xmlid": "smart_construction_core.group_sc_cap_accounting_read",
        "sequence": 50,
    },
    {
        "key": "accounting.operate",
        "label": "办理会计账务",
        "center_key": "accounting",
        "center_label": "会计账务",
        "group_xmlid": "smart_construction_core.group_sc_cap_accounting_user",
        "sequence": 51,
    },
    {
        "key": "accounting.manage",
        "label": "管理会计账务",
        "center_key": "accounting",
        "center_label": "会计账务",
        "group_xmlid": "smart_construction_core.group_sc_cap_accounting_manager",
        "sequence": 52,
    },
    {
        "key": "settlement.view",
        "label": "查看结算业务",
        "center_key": "settlement",
        "center_label": "结算管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_settlement_read",
        "sequence": 60,
    },
    {
        "key": "settlement.operate",
        "label": "办理结算业务",
        "center_key": "settlement",
        "center_label": "结算管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_settlement_user",
        "sequence": 61,
    },
    {
        "key": "settlement.approve",
        "label": "审批结算业务",
        "center_key": "settlement",
        "center_label": "结算管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_settlement_manager",
        "sequence": 62,
    },
    {
        "key": "material.view",
        "label": "查看物资业务",
        "center_key": "material",
        "center_label": "物资管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_material_read",
        "sequence": 70,
    },
    {
        "key": "material.operate",
        "label": "办理物资出入库及现场业务",
        "center_key": "material",
        "center_label": "物资管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_material_user",
        "sequence": 71,
    },
    {
        "key": "material.approve",
        "label": "审批物资业务",
        "center_key": "material",
        "center_label": "物资管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_material_manager",
        "sequence": 72,
    },
    {
        "key": "purchase.view",
        "label": "查看采购业务",
        "center_key": "purchase",
        "center_label": "采购管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_purchase_read",
        "sequence": 80,
    },
    {
        "key": "purchase.operate",
        "label": "办理采购业务",
        "center_key": "purchase",
        "center_label": "采购管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_purchase_user",
        "sequence": 81,
    },
    {
        "key": "purchase.approve",
        "label": "审批采购业务",
        "center_key": "purchase",
        "center_label": "采购管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_purchase_manager",
        "sequence": 82,
    },
    {
        "key": "labor.view",
        "label": "查看劳务业务",
        "center_key": "labor",
        "center_label": "劳务管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_labor_read",
        "sequence": 90,
    },
    {
        "key": "labor.operate",
        "label": "办理劳务业务",
        "center_key": "labor",
        "center_label": "劳务管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_labor_user",
        "sequence": 91,
    },
    {
        "key": "labor.approve",
        "label": "审批劳务业务",
        "center_key": "labor",
        "center_label": "劳务管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_labor_manager",
        "sequence": 92,
    },
    {
        "key": "subcontract.view",
        "label": "查看分包业务",
        "center_key": "subcontract",
        "center_label": "分包管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_subcontract_read",
        "sequence": 100,
    },
    {
        "key": "subcontract.operate",
        "label": "办理分包业务",
        "center_key": "subcontract",
        "center_label": "分包管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_subcontract_user",
        "sequence": 101,
    },
    {
        "key": "subcontract.approve",
        "label": "审批分包业务",
        "center_key": "subcontract",
        "center_label": "分包管理",
        "group_xmlid": "smart_construction_core.group_sc_cap_subcontract_manager",
        "sequence": 102,
    },
    {
        "key": "equipment.view",
        "label": "查看机械设备业务",
        "center_key": "equipment",
        "center_label": "机械设备",
        "group_xmlid": "smart_construction_core.group_sc_cap_equipment_read",
        "sequence": 110,
    },
    {
        "key": "equipment.operate",
        "label": "办理机械设备业务",
        "center_key": "equipment",
        "center_label": "机械设备",
        "group_xmlid": "smart_construction_core.group_sc_cap_equipment_user",
        "sequence": 111,
    },
    {
        "key": "equipment.approve",
        "label": "审批机械设备业务",
        "center_key": "equipment",
        "center_label": "机械设备",
        "group_xmlid": "smart_construction_core.group_sc_cap_equipment_manager",
        "sequence": 112,
    },
    {
        "key": "quality.inspect",
        "label": "查看质量问题",
        "center_key": "quality",
        "center_label": "质量安全",
        "group_xmlid": "smart_construction_core.group_sc_cap_quality_read",
        "sequence": 120,
    },
    {
        "key": "quality.rectify",
        "label": "登记、整改并复验质量问题",
        "center_key": "quality",
        "center_label": "质量安全",
        "group_xmlid": "smart_construction_core.group_sc_cap_quality_user",
        "sequence": 121,
    },
    {
        "key": "quality.approve",
        "label": "审批质量业务",
        "center_key": "quality",
        "center_label": "质量安全",
        "group_xmlid": "smart_construction_core.group_sc_cap_quality_manager",
        "sequence": 122,
    },
    {
        "key": "safety.inspect",
        "label": "查看安全问题",
        "center_key": "safety",
        "center_label": "质量安全",
        "group_xmlid": "smart_construction_core.group_sc_cap_safety_read",
        "sequence": 130,
    },
    {
        "key": "safety.rectify",
        "label": "登记、整改并复验安全问题",
        "center_key": "safety",
        "center_label": "质量安全",
        "group_xmlid": "smart_construction_core.group_sc_cap_safety_user",
        "sequence": 131,
    },
    {
        "key": "safety.approve",
        "label": "审批安全业务",
        "center_key": "safety",
        "center_label": "质量安全",
        "group_xmlid": "smart_construction_core.group_sc_cap_safety_manager",
        "sequence": 132,
    },
    {
        "key": "data.view",
        "label": "查看企业业务数据",
        "center_key": "data",
        "center_label": "数据查看",
        "group_xmlid": "smart_construction_core.group_sc_cap_data_read",
        "sequence": 140,
    },
    {
        "key": "partner.manage",
        "label": "维护客户与供应商资料",
        "center_key": "partner",
        "center_label": "客商资料",
        "group_xmlid": "smart_construction_core.group_sc_cap_contact_manager",
        "sequence": 150,
    },
    {
        "key": "business.initiate",
        "label": "发起业务流程",
        "center_key": "business",
        "center_label": "业务发起",
        "group_xmlid": "smart_construction_core.group_sc_cap_business_initiator",
        "sequence": 160,
    },
    {
        "key": "business.executive_approve",
        "label": "管理层业务审批",
        "center_key": "business",
        "center_label": "业务审批",
        "group_xmlid": "smart_construction_core.group_sc_cap_executive_approver",
        "sequence": 161,
    },
)

_BY_KEY = {row["key"]: row for row in BUSINESS_CAPABILITIES}


def capability_rows():
    return [
        {
            **deepcopy(row),
            **_surface_for_center(row["center_key"]),
        }
        for row in BUSINESS_CAPABILITIES
    ]


def capability_choices():
    return [
        (row["key"], f'{row["surface_label"]} · {row["label"]}')
        for row in capability_rows()
    ]


def capability_definition(key):
    row = _BY_KEY.get(str(key or "").strip())
    return deepcopy(row) if row else None


def group_xmlids(keys):
    selected = []
    unknown = []
    for key in dict.fromkeys(str(value or "").strip() for value in keys or []):
        if not key:
            continue
        row = _BY_KEY.get(key)
        if not row:
            unknown.append(key)
            continue
        for group_xmlid in _row_group_xmlids(row):
            if group_xmlid not in selected:
                selected.append(group_xmlid)
    if unknown:
        raise ValueError("UNKNOWN_BUSINESS_CAPABILITY:" + ",".join(sorted(unknown)))
    return selected


def business_fact(key):
    row = _BY_KEY.get(str(key or "").strip())
    if not row:
        return None
    return {
        "label": row["label"],
        "center_label": row["center_label"],
        **_surface_for_center(row["center_key"]),
        "kind": "business_capability",
        "group_xmlids": _row_group_xmlids(row),
    }


def _row_group_xmlids(row):
    declared = row.get("group_xmlids")
    if isinstance(declared, (list, tuple)):
        return [str(value).strip() for value in declared if str(value).strip()]
    value = str(row.get("group_xmlid") or "").strip()
    return [value] if value else []


def business_surfaces():
    return [deepcopy(row) for row in BUSINESS_SURFACES]


def surface_for_center(center_key):
    return _surface_for_center(center_key)


def surface_key_for_label(label):
    row = _SURFACE_BY_LABEL.get(str(label or "").strip())
    return str(row.get("key") or "") if row else ""


def _surface_for_center(center_key):
    surface_key = _CENTER_SURFACE.get(str(center_key or "").strip())
    surface = _SURFACE_BY_KEY.get(surface_key) or {}
    return {
        "surface_key": str(surface.get("key") or ""),
        "surface_label": str(surface.get("label") or ""),
    }
