#!/usr/bin/env python3
"""Build a source-derived enterprise role authority matrix without Odoo imports."""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[2]
CORE = ROOT / "addons/smart_construction_core"
PRODUCT_POLICY = CORE / "data/formal_business_product_menu_policy_v1.json"
ACL_PATHS = (
    CORE / "security/ir.model.access.csv",
    ROOT / "addons/smart_core/security/ir.model.access.csv",
)
APPROVAL_PATH = CORE / "models/support/approval_policy.py"
MANIFEST_PATH = CORE / "__manifest__.py"
OUTPUT_ROOT = ROOT / "docs/audit/init_data_04b"
MODEL_FIELD_POLICY_PATHS = (
    CORE / "models/support/contract_center.py",
    CORE / "models/core/payment_request.py",
    CORE / "models/core/payment_request_line.py",
    CORE / "models/core/material_acceptance.py",
    CORE / "models/core/material_rental.py",
)

PROJECT_AMOUNT_CAPABILITY_GROUPS = {
    "operating": "smart_construction_core.group_sc_cap_project_operation_read",
    "funding": "smart_construction_core.group_sc_cap_project_funding_read",
    "cost_profit": "smart_construction_core.group_sc_cap_project_cost_profit_read",
}
PROJECT_AMOUNT_CATEGORY_ORDER = ("operating", "funding", "cost_profit")
PROJECT_COMPANY_SCOPE_GROUPS = {
    "smart_construction_core.group_sc_cap_project_company_read",
    "smart_construction_core.group_sc_cap_project_manager",
    "smart_construction_core.group_sc_cap_finance_read",
    "smart_construction_core.group_sc_cap_business_config_admin",
}
PROJECT_MEMBER_RULE_IDS = {
    "smart_construction_core.rule_sc_project_read_project_project",
    "smart_construction_core.rule_sc_project_user_project_project",
}
PROJECT_COMPANY_RULE_IDS = {
    "smart_construction_core.rule_sc_project_company_read_project_project",
    "smart_construction_core.rule_sc_project_manager_project_project",
    "smart_construction_core.rule_sc_finance_read_project_project",
    "smart_construction_core.rule_sc_business_config_admin_project_project",
}
PROJECT_GLOBAL_RULE_ID = (
    "smart_construction_core.rule_sc_business_role_project_scope"
)
CONTRACT_FINANCIAL_RATE_FIELDS = {
    "construction.contract": {
        "settlement_rate",
        "invoice_rate",
        "cash_execution_rate",
    },
}
MATERIAL_PAYMENT_FIELD_NAMES = {
    "sc.material.settlement": {
        "payment_request_count",
        "payment_request_id",
        "payment_request_ids",
        "payment_requested_amount",
        "payment_paid_amount",
        "payment_remaining_amount",
    },
    "sc.material.rental.settlement": {
        "payment_request_id",
        "payment_request_ids",
        "payment_paid_amount",
        "payment_remaining_amount",
    },
}
PROHIBITED_RESPONSIBILITY_CHECKS = {
    "purchase_user": "不默认读取项目成本利润、合同结算或资金信息",
    "purchase_manager": "不自动获得物资审批、库存收发、财务付款、会计核算或税务申报能力",
    "material_user": "不默认读取项目成本利润、合同结算、资金支付或工资数据",
    "material_manager": "不默认读取项目成本利润、合同结算、资金支付或工资数据",
}

SPECIAL_IDENTITY_DISPOSITIONS = {
    "system_admin": "平台管理身份，不进入企业标准业务角色目录",
    "experience": "体验与演示身份，不进入企业标准业务角色目录",
    "business_full": "受控兼容身份，仅用于明确授权的特殊全业务场景",
    "temporary_finance": "专项受限财务身份，不进入企业标准业务角色目录",
}

REF_RE = re.compile(r"ref\(['\"]([^'\"]+)['\"]\)")
GROUP_RESET_RE = re.compile(r"\(6\s*,\s*0\s*,\s*\[(.*?)\]\)", re.S)
GROUP_ADD_RE = re.compile(r"\(4\s*,\s*ref\(['\"]([^'\"]+)['\"]\)\)")
GROUP_REMOVE_RE = re.compile(r"\(3\s*,\s*ref\(['\"]([^'\"]+)['\"]\)\)")


def module_for_path(path: Path) -> str:
    parts = path.relative_to(ROOT).parts
    if len(parts) >= 2 and parts[0] in {"addons", "demo_addons", "customer_addons"}:
        return parts[1]
    return ""


def xmlid_for(path: Path, record_id: str) -> str:
    module = module_for_path(path)
    return f"{module}.{record_id}" if module else record_id


def refs(text: str) -> list[str]:
    return [value for value in REF_RE.findall(text or "") if value]


def qualify_ref(value: str, path: Path) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    return text if "." in text else f"{module_for_path(path)}.{text}"


def refs_for_path(text: str, path: Path) -> list[str]:
    return [qualify_ref(value, path) for value in refs(text)]


def load_manifest_data() -> list[Path]:
    tree = ast.parse(MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest = next(
        (
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(isinstance(target, ast.Name) and target.id == "__manifest__" for target in node.targets)
        ),
        {},
    )
    return [CORE / value for value in manifest.get("data", []) if value.endswith(".xml")]


def ordered_xml_files() -> list[Path]:
    ordered = load_manifest_data()
    seen = {path.resolve() for path in ordered}
    for path in sorted((ROOT / "addons").rglob("*.xml")):
        if path.resolve() not in seen:
            ordered.append(path)
            seen.add(path.resolve())
    return ordered


def apply_group_commands(current: set[str], eval_text: str, path: Path) -> set[str]:
    text = eval_text or ""
    reset_match = GROUP_RESET_RE.search(text)
    if reset_match:
        current = set(refs_for_path(reset_match.group(1), path))
    for value in GROUP_ADD_RE.findall(text):
        current.add(qualify_ref(value, path))
    for value in GROUP_REMOVE_RE.findall(text):
        current.discard(qualify_ref(value, path))
    return current


def parse_group_graph(xml_files: list[Path]) -> dict[str, dict]:
    graph: dict[str, dict] = {}
    for path in xml_files:
        try:
            tree = ElementTree.parse(path)
        except (ElementTree.ParseError, OSError):
            continue
        for record in tree.findall(".//record"):
            if record.get("model") != "res.groups" or not record.get("id"):
                continue
            xmlid = xmlid_for(path, record.get("id"))
            row = graph.setdefault(
                xmlid,
                {
                    "xmlid": xmlid,
                    "name": "",
                    "implied_ids": set(),
                    "capability_code": "",
                    "capability_label": "",
                    "capability_description": "",
                    "capability_surface": "",
                    "sources": [],
                    "external": False,
                },
            )
            row["sources"].append(str(path.relative_to(ROOT)))
            for field in record.findall("field"):
                field_name = field.get("name")
                if field_name == "name" and (field.text or "").strip():
                    row["name"] = (field.text or "").strip()
                elif field_name == "implied_ids":
                    row["implied_ids"] = apply_group_commands(
                        row["implied_ids"],
                        field.get("eval") or "",
                        path,
                    )
                elif field_name == "sc_business_capability_code":
                    row["capability_code"] = (field.text or "").strip()
                elif field_name == "sc_business_capability_label":
                    row["capability_label"] = (field.text or "").strip()
                elif field_name == "sc_business_capability_description":
                    row["capability_description"] = (field.text or "").strip()
                elif field_name == "sc_business_capability_surface":
                    row["capability_surface"] = (field.text or "").strip()
    return graph


def closure(
    roots: set[str],
    graph: dict[str, dict],
    blocked_edges: set[tuple[str, str]] | None = None,
) -> set[str]:
    blocked = blocked_edges or set()
    found: set[str] = set()
    pending = list(roots)
    while pending:
        xmlid = pending.pop()
        if xmlid in found:
            continue
        found.add(xmlid)
        for child in graph.get(xmlid, {}).get("implied_ids", set()):
            if (xmlid, child) not in blocked:
                pending.append(child)
    return found


def capability_rows(closure_ids: set[str], graph: dict[str, dict]) -> list[dict]:
    rows = []
    for xmlid in sorted(closure_ids):
        row = graph.get(xmlid, {})
        if row.get("capability_code"):
            rows.append(
                {
                    "code": row["capability_code"],
                    "label": row.get("capability_label") or row.get("name") or "",
                    "surface": row.get("capability_surface") or "",
                    "group_xmlid": xmlid,
                }
            )
    return rows


def model_from_xmlid(value: str) -> str:
    text = str(value or "").strip()
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    if text.startswith("model_"):
        text = text[len("model_"):]
    return text.replace("_", ".")


def load_acl() -> list[dict]:
    rows = []
    for acl_path in ACL_PATHS:
        with acl_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                rows.append(
                    {
                        "acl_id": row.get("id") or "",
                        "name": row.get("name") or "",
                        "model": model_from_xmlid(row.get("model_id:id") or ""),
                        "group_xmlid": (row.get("group_id:id") or "").strip(),
                        "read": row.get("perm_read") == "1",
                        "write": row.get("perm_write") == "1",
                        "create": row.get("perm_create") == "1",
                        "unlink": row.get("perm_unlink") == "1",
                        "source": str(acl_path.relative_to(ROOT)),
                    }
                )
    return rows


def _field_group_values(node: ast.AST | None, path: Path) -> set[str] | None:
    if node is None:
        return set()
    values = []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        values = [value.strip() for value in node.value.split(",") if value.strip()]
    elif isinstance(node, (ast.List, ast.Tuple)):
        for item in node.elts:
            if not (isinstance(item, ast.Constant) and isinstance(item.value, str)):
                return None
            if item.value.strip():
                values.append(item.value.strip())
    else:
        return None
    return {qualify_ref(value, path) for value in values}


def load_model_field_facts() -> dict[str, dict[str, dict]]:
    facts: dict[str, dict[str, dict]] = {}
    for path in MODEL_FIELD_POLICY_PATHS:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            model = ""
            fields: dict[str, dict] = {}
            for statement in node.body:
                if not isinstance(statement, ast.Assign):
                    continue
                names = [
                    target.id
                    for target in statement.targets
                    if isinstance(target, ast.Name)
                ]
                if "_name" in names and isinstance(statement.value, ast.Constant):
                    model = str(statement.value.value or "").strip()
                call = statement.value
                if not (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and isinstance(call.func.value, ast.Name)
                    and call.func.value.id == "fields"
                    and call.func.attr in {"Float", "Integer", "Many2one", "Monetary", "One2many"}
                ):
                    continue
                group_node = next(
                    (
                        keyword.value
                        for keyword in call.keywords
                        if keyword.arg == "groups"
                    ),
                    None,
                )
                groups = _field_group_values(group_node, path)
                for name in names:
                    if name == "_name" or name.startswith("_"):
                        continue
                    fields[name] = {
                        "type": call.func.attr,
                        "groups": groups,
                        "source": str(path.relative_to(ROOT)),
                        "line": statement.lineno,
                    }
            if model and fields:
                facts.setdefault(model, {}).update(fields)
    return facts


def load_rules(xml_files: list[Path]) -> list[dict]:
    rows = []
    for path in xml_files:
        try:
            tree = ElementTree.parse(path)
        except (ElementTree.ParseError, OSError):
            continue
        for record in tree.findall(".//record"):
            if record.get("model") != "ir.rule" or not record.get("id"):
                continue
            row = {
                "xmlid": xmlid_for(path, record.get("id")),
                "name": "",
                "model": "",
                "groups": set(),
                "domain": "",
                "source": str(path.relative_to(ROOT)),
            }
            for field in record.findall("field"):
                field_name = field.get("name")
                if field_name == "name":
                    row["name"] = (field.text or "").strip()
                elif field_name == "model_id":
                    row["model"] = model_from_xmlid(field.get("ref") or "")
                elif field_name == "groups":
                    row["groups"] = set(refs_for_path(field.get("eval") or "", path))
                elif field_name == "domain_force":
                    row["domain"] = (field.text or "").strip()
            rows.append(row)
    return rows


def parse_xml_ref_list(value: str, path: Path) -> set[str]:
    return {
        qualify_ref(item, path)
        for item in str(value or "").split(",")
        if item.strip()
    }


def load_menu_and_action_facts(xml_files: list[Path]) -> tuple[dict, dict]:
    menus: dict[str, dict] = {}
    actions: dict[str, dict] = {}
    for path in xml_files:
        try:
            tree = ElementTree.parse(path)
        except (ElementTree.ParseError, OSError):
            continue
        for node in tree.findall(".//menuitem"):
            if not node.get("id"):
                continue
            xmlid = xmlid_for(path, node.get("id"))
            menus[xmlid] = {
                "xmlid": xmlid,
                "name": node.get("name") or "",
                "parent": qualify_ref(node.get("parent") or "", path),
                "action": qualify_ref(node.get("action") or "", path),
                "groups": parse_xml_ref_list(node.get("groups") or "", path),
                "source": str(path.relative_to(ROOT)),
            }
        for record in tree.findall(".//record"):
            model = record.get("model") or ""
            if model not in {"ir.ui.menu", "ir.actions.act_window"} or not record.get("id"):
                continue
            xmlid = xmlid_for(path, record.get("id"))
            target = menus if model == "ir.ui.menu" else actions
            row = target.setdefault(
                xmlid,
                {
                    "xmlid": xmlid,
                    "name": "",
                    "parent": "",
                    "action": "",
                    "groups": set(),
                    "source": str(path.relative_to(ROOT)),
                },
            )
            for field in record.findall("field"):
                name = field.get("name")
                if name == "name":
                    row["name"] = (field.text or "").strip()
                elif name == "parent_id":
                    row["parent"] = qualify_ref(field.get("ref") or "", path)
                elif name == "action":
                    row["action"] = qualify_ref(field.get("ref") or "", path)
                elif name == "groups_id":
                    row["groups"] = set(refs_for_path(field.get("eval") or "", path))
    return menus, actions


def menu_visible(
    menu_xmlid: str,
    role_closure: set[str],
    menus: dict[str, dict],
    actions: dict[str, dict],
) -> tuple[bool, list[str]]:
    if not menu_xmlid:
        return True, []
    unresolved = []
    current = menu_xmlid
    seen = set()
    action_xmlid = ""
    while current and current not in seen:
        seen.add(current)
        menu = menus.get(current)
        if not menu:
            unresolved.append(f"menu:{current}")
            return False, unresolved
        if menu.get("groups") and not (menu["groups"] & role_closure):
            return False, unresolved
        action_xmlid = action_xmlid or menu.get("action") or ""
        current = menu.get("parent") or ""
    if action_xmlid:
        action = actions.get(action_xmlid)
        if not action:
            unresolved.append(f"action:{action_xmlid}")
            return False, unresolved
        elif action.get("groups") and not (action["groups"] & role_closure):
            return False, unresolved
    return True, unresolved


def parse_approval_constants() -> tuple[dict, dict]:
    tree = ast.parse(APPROVAL_PATH.read_text(encoding="utf-8"))
    values = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef) or node.name != "ScApprovalPolicy":
            continue
        for item in node.body:
            if not isinstance(item, ast.Assign) or len(item.targets) != 1:
                continue
            target = item.targets[0]
            if isinstance(target, ast.Name) and target.id in {
                "APPROVAL_SCOPE_GROUP_XMLIDS",
                "APPROVAL_SCOPE_LABELS",
                "USER_VISIBLE_APPROVAL_TEMPLATES",
            }:
                values[target.id] = ast.literal_eval(item.value)
    return (
        values.get("APPROVAL_SCOPE_GROUP_XMLIDS", {}),
        values.get("USER_VISIBLE_APPROVAL_TEMPLATES", {}),
    )


def scope_facts(role_closure: set[str], scope_groups: dict, templates: dict) -> dict:
    scopes = sorted(
        key for key, group_xmlid in scope_groups.items() if group_xmlid in role_closure
    )
    visible_templates = []
    scope_set = set(scopes)
    for template_code, template in templates.items():
        template_scopes = [
            scope_key
            for _name, scope_key in template.get("steps", [])
            if scope_key in scope_set
        ]
        if template_scopes:
            visible_templates.append(
                {
                    "template_code": template_code,
                    "executable_scope_keys": sorted(set(template_scopes)),
                }
            )
    return {"scope_keys": scopes, "templates": visible_templates}


def acl_facts(role_closure: set[str], acl_rows: list[dict]) -> dict:
    by_model: dict[str, dict] = {}
    for row in acl_rows:
        if row["group_xmlid"] not in role_closure:
            continue
        target = by_model.setdefault(
            row["model"],
            {
                "model": row["model"],
                "read": False,
                "write": False,
                "create": False,
                "unlink": False,
                "grants": [],
            },
        )
        for permission in ("read", "write", "create", "unlink"):
            target[permission] = target[permission] or row[permission]
        target["grants"].append(
            {
                "acl_id": row["acl_id"],
                "group_xmlid": row["group_xmlid"],
                "source": row["source"],
            }
        )
    rows = [by_model[key] for key in sorted(by_model)]
    return {
        "model_count": len(rows),
        "read_model_count": sum(row["read"] for row in rows),
        "write_model_count": sum(row["write"] for row in rows),
        "create_model_count": sum(row["create"] for row in rows),
        "delete_model_count": sum(row["unlink"] for row in rows),
        "models": rows,
    }


def rule_tag(row: dict) -> str:
    text = f"{row.get('name', '')} {row.get('domain', '')}".lower()
    tags = []
    if "company" in text:
        tags.append("company")
    if "project" in text:
        tags.append("project")
    if "user" in text or "uid" in text or "create_uid" in text:
        tags.append("user")
    return ",".join(tags) or "other"


def data_scope_facts(role_closure: set[str], rules: list[dict]) -> dict:
    matched = []
    for row in rules:
        groups = row["groups"]
        if groups and not (groups & role_closure):
            continue
        matched.append(
            {
                "xmlid": row["xmlid"],
                "name": row["name"],
                "model": row["model"],
                "domain": row["domain"],
                "groups": sorted(groups),
                "scope_tags": rule_tag(row),
                "source": row["source"],
            }
        )
    counts = defaultdict(int)
    for row in matched:
        for tag in row["scope_tags"].split(","):
            counts[tag] += 1
    return {
        "rule_count": len(matched),
        "scope_tag_counts": dict(sorted(counts.items())),
        "rules": matched,
    }


def visible_surface_facts(
    role_closure: set[str],
    product: dict,
    menus: dict,
    actions: dict,
) -> dict:
    entries = []
    unresolved = set()
    for group in product.get("menu_groups", []):
        for menu in group.get("menus", []):
            visible, unknown = menu_visible(
                menu.get("menu_xmlid") or "",
                role_closure,
                menus,
                actions,
            )
            unresolved.update(unknown)
            if visible:
                entries.append(
                    {
                        "menu_xmlid": menu.get("menu_xmlid") or "",
                        "label": menu.get("label") or menu.get("name") or "",
                        "center_key": menu.get("center_key") or group.get("center_key") or "",
                        "center_label": group.get("group_label") or group.get("label") or "",
                        "target_scene_key": menu.get("target_scene_key") or "",
                        "model": menu.get("model") or "",
                    }
                )
    return {
        "menu_count": len(entries),
        "centers": sorted({row["center_key"] for row in entries if row["center_key"]}),
        "center_labels": sorted(
            {row["center_label"] for row in entries if row["center_label"]}
        ),
        "scenes": sorted(
            {row["target_scene_key"] for row in entries if row["target_scene_key"]}
        ),
        "entries": entries,
        "unresolved_definitions": sorted(unresolved),
    }


CONFIG_MODELS = {
    "sc.dictionary": "业务字典",
    "hr.department": "部门",
    "hr.job": "岗位",
    "hr.employee": "员工",
    "res.users": "用户账号",
    "sc.business.role": "企业业务角色",
    "sc.business.role.version": "角色权限方案",
    "sc.user.role.assignment": "用户角色分配",
    "sc.project.member.assignment": "项目数据范围",
    "sc.approval.policy": "审批策略",
    "sc.approval.scope": "审批岗位",
}

OPERATIONAL_MODELS = {
    "construction.contract",
    "construction.contract.income",
    "construction.contract.expense",
    "payment.request",
    "payment.request.line",
    "project.material.plan",
    "project.material.plan.line",
    "purchase.order",
    "sc.material.outbound",
    "sc.material.outbound.line",
    "sc.material.price",
    "sc.material.rental.order",
    "sc.material.rental.order.line",
    "sc.material.rental.settlement",
    "sc.material.rental.settlement.line",
    "sc.labor.settlement",
    "sc.labor.settlement.line",
    "sc.equipment.plan",
    "sc.equipment.plan.line",
    "sc.equipment.usage",
    "sc.equipment.settlement",
    "sc.equipment.settlement.line",
    "sc.settlement.order",
    "sc.settlement.order.line",
    "sc.hr.payroll.document",
    "sc.office.admin.document",
    "sc.document.admin.document",
    "sc.tax.filing",
    "sc.labor.subcontract.report",
}


def config_access(acl: dict) -> dict:
    by_model = {row["model"]: row for row in acl["models"]}
    result = {}
    for model, label in CONFIG_MODELS.items():
        row = by_model.get(model)
        result[model] = {
            "label": label,
            "read": bool(row and row["read"]),
            "write": bool(row and row["write"]),
            "create": bool(row and row["create"]),
            "unlink": bool(row and row["unlink"]),
        }
    return result


def role_fact(
    role_code: str,
    label: str,
    roots: set[str],
    graph: dict,
    product: dict,
    acl_rows: list[dict],
    rules: list[dict],
    menus: dict,
    actions: dict,
    scope_groups: dict,
    templates: dict,
    declared_capabilities: list[str] | None = None,
    sources: list[str] | None = None,
) -> dict:
    role_closure = closure(roots, graph)
    return role_fact_from_closure(
        role_code,
        label,
        role_closure,
        graph,
        product,
        acl_rows,
        rules,
        menus,
        actions,
        scope_groups,
        templates,
        roots=roots,
        declared_capabilities=declared_capabilities,
        sources=sources,
    )


def role_fact_from_closure(
    role_code: str,
    label: str,
    role_closure: set[str],
    graph: dict,
    product: dict,
    acl_rows: list[dict],
    rules: list[dict],
    menus: dict,
    actions: dict,
    scope_groups: dict,
    templates: dict,
    roots: set[str] | None = None,
    declared_capabilities: list[str] | None = None,
    sources: list[str] | None = None,
) -> dict:
    caps = capability_rows(role_closure, graph)
    observed_capabilities = sorted({row["code"] for row in caps})
    acl = acl_facts(role_closure, acl_rows)
    scopes = scope_facts(role_closure, scope_groups, templates)
    surface = visible_surface_facts(role_closure, product, menus, actions)
    return {
        "role_code": role_code,
        "label": label,
        "roots": sorted(roots or role_closure),
        "declared_business_capabilities": sorted(declared_capabilities or []),
        "observed_business_capabilities": observed_capabilities,
        "capability_count": len(observed_capabilities),
        "capability_rows": caps,
        "closure_groups": [
            {
                "xmlid": xmlid,
                "name": graph.get(xmlid, {}).get("name") or "",
                "external": xmlid not in graph,
            }
            for xmlid in sorted(role_closure)
        ],
        "closure_group_count": len(role_closure),
        "acl": acl,
        "data_scope": data_scope_facts(role_closure, rules),
        "visible_surface": surface,
        "approval": scopes,
        "configuration_access": config_access(acl),
        "sources": sorted(set(sources or [])),
    }


def signature(fact: dict) -> tuple:
    return (
        fact["capability_count"],
        fact["acl"]["model_count"],
        fact["visible_surface"]["menu_count"],
        tuple(fact["approval"]["scope_keys"]),
    )


def compare_fact_against_closure(
    base_fact: dict,
    role_closure: set[str],
    graph: dict,
    acl_rows: list[dict],
    rules: list[dict],
    menus: dict,
    actions: dict,
    product: dict,
    scope_groups: dict,
    templates: dict,
) -> dict:
    candidate = role_fact_from_closure(
        base_fact["role_code"],
        base_fact["label"],
        role_closure,
        graph,
        product,
        acl_rows,
        rules,
        menus,
        actions,
        scope_groups,
        templates,
        roots=set(base_fact["roots"]),
        declared_capabilities=base_fact["declared_business_capabilities"],
        sources=base_fact["sources"],
    )
    base_models = {row["model"] for row in base_fact["acl"]["models"]}
    candidate_models = {row["model"] for row in candidate["acl"]["models"]}
    return {
        "group_count": candidate["closure_group_count"],
        "capability_count": candidate["capability_count"],
        "model_permission_count": candidate["acl"]["model_count"],
        "remaining_centers": candidate["visible_surface"]["centers"],
        "remaining_scenes": candidate["visible_surface"]["scenes"],
        "remaining_approval_scopes": candidate["approval"]["scope_keys"],
        "removed_groups": sorted(set(base_fact["closure_groups"] and [
            row["xmlid"] for row in base_fact["closure_groups"]
        ]) - role_closure),
        "removed_capabilities": sorted(
            set(base_fact["observed_business_capabilities"])
            - set(candidate["observed_business_capabilities"])
        ),
        "lost_models": sorted(base_models - candidate_models),
        "lost_centers": sorted(
            set(base_fact["visible_surface"]["centers"])
            - set(candidate["visible_surface"]["centers"])
        ),
        "lost_scenes": sorted(
            set(base_fact["visible_surface"]["scenes"])
            - set(candidate["visible_surface"]["scenes"])
        ),
        "lost_approval_scopes": sorted(
            set(base_fact["approval"]["scope_keys"])
            - set(candidate["approval"]["scope_keys"])
        ),
        "configuration_access": candidate["configuration_access"],
    }


def build_business_config_assessment(
    config_fact: dict,
    roots: set[str],
    graph: dict,
    acl_rows: list[dict],
    rules: list[dict],
    menus: dict,
    actions: dict,
    product: dict,
    scope_groups: dict,
    templates: dict,
) -> dict:
    role_full_edge = ("smart_construction_core.group_sc_role_business_admin", "smart_construction_core.group_sc_business_full")
    config_full_edge = ("smart_construction_core.group_sc_cap_business_config_admin", "smart_construction_core.group_sc_cap_business_full")
    full_business_inheritance_paths = [
        {"source": source, "target": target}
        for source, target in (role_full_edge, config_full_edge)
        if target in graph.get(source, {}).get("implied_ids", set())
    ]
    scenarios = {}
    for key, blocked in {
        "remove_role_full_wrapper": {role_full_edge},
        "remove_config_full_package": {config_full_edge},
        "remove_both_full_paths": {role_full_edge, config_full_edge},
    }.items():
        scenario_closure = closure(roots, graph, blocked)
        scenarios[key] = compare_fact_against_closure(
            config_fact,
            scenario_closure,
            graph,
            acl_rows,
            rules,
            menus,
            actions,
            product,
            scope_groups,
            templates,
        )
    return {
        "current_group_count": config_fact["closure_group_count"],
        "current_capability_count": config_fact["capability_count"],
        "current_model_permission_count": config_fact["acl"]["model_count"],
        "current_visible_center_count": len(config_fact["visible_surface"]["centers"]),
        "current_visible_scene_count": len(config_fact["visible_surface"]["scenes"]),
        "current_approval_scope_count": len(config_fact["approval"]["scope_keys"]),
        "full_business_inheritance_paths": full_business_inheritance_paths,
        "full_business_inheritance_path_count": len(full_business_inheritance_paths),
        "configuration_access": config_fact["configuration_access"],
        "operational_model_permissions": sorted(
            row["model"]
            for row in config_fact["acl"]["models"]
            if row["model"] in OPERATIONAL_MODELS
        ),
        "approval_scope_keys": list(config_fact["approval"]["scope_keys"]),
        "scenarios": scenarios,
        "initial_config_admin_provisioning": {
            "mode": "external_controlled_provisioning",
            "fact": "The managed tenant bootstrap explicitly sets the initial administrator's desired group roots from its provisioning contract; product role import itself does not assign personnel.",
            "source": "scripts/ops/daily_runtime_tenant_customer_bootstrap.py",
        },
        "role_change_dependencies": [
            {
                "artifact": "addons/smart_construction_core/data/formal_business_product_menu_policy_v1.json",
                "impact": "Product default role labels, declared capabilities, identity and capability roots change.",
            },
            {
                "artifact": "addons/smart_construction_core/security/sc_role_entry_groups.xml",
                "impact": "The compatibility role wrapper and business-config capability group determine the two full-package inheritance paths.",
            },
            {
                "artifact": "addons/smart_construction_core/security/sc_role_groups.xml",
                "impact": "SC role groups determine direct identity groups and configuration-facing direct reads.",
            },
            {
                "artifact": "addons/smart_construction_core/security/sc_capability_groups.xml",
                "impact": "Capability package inheritance controls ACL, record-rule, menu and approval execution closure.",
            },
            {
                "artifact": "addons/smart_construction_core/models/support/business_role.py",
                "impact": "Role assignment authorization, target range and self-elevation guardrails.",
            },
            {
                "artifact": "addons/smart_construction_core/models/support/approval_policy.py",
                "impact": "Approval scope to group mapping must remain resolvable after role separation.",
            },
        ],
    }


def observed_project_amount_access(fact: dict) -> list[str]:
    closure_xmlids = {
        row["xmlid"] for row in fact.get("closure_groups") or []
    }
    return [
        category
        for category in PROJECT_AMOUNT_CATEGORY_ORDER
        if PROJECT_AMOUNT_CAPABILITY_GROUPS[category] in closure_xmlids
    ]


def build_project_data_scope_alignment(product_roles: list[dict]) -> list[dict]:
    rows = []
    scope_expectations = {
        "authorized_company_projects": "company_read",
        "project_identity_selection_only": "company_read",
        "assigned_projects": "assigned_projects",
        "not_applicable": "not_applicable",
    }
    for fact in product_roles:
        if fact.get("enterprise_role") is not True:
            continue
        closure = {
            row["xmlid"] for row in fact.get("closure_groups") or []
        }
        data_scope = fact.get("data_scope", {})
        rule_ids = set(data_scope.get("rule_ids") or [])
        rule_ids.update(
            row["xmlid"] for row in data_scope.get("rules") or []
        )
        company_rule_ids = sorted(rule_ids & PROJECT_COMPANY_RULE_IDS)
        member_rule_ids = sorted(rule_ids & PROJECT_MEMBER_RULE_IDS)
        if company_rule_ids:
            observed_scope = "company_read"
        elif member_rule_ids:
            observed_scope = "assigned_projects"
        else:
            observed_scope = "none"
        declared_scope = fact.get("project_data_scope") or ""
        expected_scope = scope_expectations.get(declared_scope, "unknown")
        aligned = observed_scope == expected_scope
        if declared_scope == "project_identity_selection_only":
            aligned = (
                aligned
                and not fact.get("project_amount_access")
                and not (
                    closure
                    & {
                        "smart_construction_core.group_sc_cap_project_manager",
                        "smart_construction_core.group_sc_cap_project_user",
                    }
                )
            )
        global_scope_enforced = PROJECT_GLOBAL_RULE_ID in rule_ids
        aligned = aligned and global_scope_enforced
        rows.append({
            "role_code": fact["role_code"],
            "label": fact["label"],
            "declared_scope": declared_scope,
            "observed_scope": observed_scope,
            "assigned_project_readable": observed_scope
            in {"assigned_projects", "company_read"},
            "unassigned_company_project_readable": observed_scope == "company_read",
            "unauthorized_company_project_denied": global_scope_enforced,
            "company_scope_groups": sorted(closure & PROJECT_COMPANY_SCOPE_GROUPS),
            "effective_project_rule_ids": sorted(
                company_rule_ids
                + member_rule_ids
                + ([PROJECT_GLOBAL_RULE_ID] if global_scope_enforced else [])
            ),
            "result": "aligned" if aligned else "mismatch",
        })
    return rows


def _financial_field_specs(field_facts: dict[str, dict[str, dict]]) -> dict[str, list[dict]]:
    contract_fields = []
    for model in ("construction.contract", "construction.contract.line"):
        for name, info in sorted(field_facts.get(model, {}).items()):
            if info["type"] == "Monetary" or name in CONTRACT_FINANCIAL_RATE_FIELDS.get(model, set()):
                contract_fields.append({"model": model, "field": name, **info})
    payment_fields = []
    for model in ("payment.request", "payment.request.line"):
        for name, info in sorted(field_facts.get(model, {}).items()):
            if info["type"] == "Monetary":
                payment_fields.append({"model": model, "field": name, **info})
    material_fields = []
    for model, names in MATERIAL_PAYMENT_FIELD_NAMES.items():
        for name in sorted(names):
            info = field_facts.get(model, {}).get(name)
            material_fields.append({
                "model": model,
                "field": name,
                **(
                    info
                    or {
                        "type": "missing",
                        "groups": None,
                        "source": "",
                        "line": 0,
                    }
                ),
            })
    return {
        "contract": contract_fields,
        "payment": payment_fields,
        "material": material_fields,
    }


def _model_readable(fact: dict, model: str) -> bool:
    acl = fact.get("acl", {})
    model_permissions = acl.get("model_permissions")
    if model_permissions is not None:
        return "R" in model_permissions.get(model, "")
    return any(
        row.get("model") == model and row.get("read")
        for row in acl.get("models") or []
    )


def _role_can_read_field(fact: dict, field: dict) -> bool:
    if not _model_readable(fact, field["model"]):
        return False
    groups = field.get("groups")
    if groups is None:
        return True
    if not groups:
        return True
    closure = {
        row["xmlid"] for row in fact.get("closure_groups") or []
    }
    return bool(groups & closure)


def build_prohibited_responsibility_alignment(
    product_roles: list[dict],
    field_facts: dict[str, dict[str, dict]],
) -> list[dict]:
    rows = []
    specs = _financial_field_specs(field_facts)
    for check_name, fields in (
        ("contract_financial_fields_declared", specs["contract"]),
        ("payment_request_amount_fields_declared", specs["payment"]),
        ("material_payment_fields_declared", specs["material"]),
    ):
        missing = [
            f"{field['model']}.{field['field']}"
            for field in fields
            if field.get("groups") is None or not field.get("groups")
        ]
        rows.append({
            "role_code": "*",
            "label": "全部角色",
            "prohibition": "专业经营金额不得因字段权限缺失而裸读",
            "check": check_name,
            "observed": ";".join(missing) if missing else "complete",
            "result": "aligned" if not missing else "mismatch",
        })

    roles = {fact["role_code"]: fact for fact in product_roles}
    for role_code, prohibition in PROHIBITED_RESPONSIBILITY_CHECKS.items():
        fact = roles.get(role_code)
        if not fact:
            rows.append({
                "role_code": role_code,
                "label": role_code,
                "prohibition": prohibition,
                "check": "role_present",
                "observed": "missing",
                "result": "mismatch",
            })
            continue
        payment_readable_models = sorted(
            model
            for model in ("payment.request", "payment.request.line")
            if _model_readable(fact, model)
        )
        contract_readable_fields = sorted(
            f"{field['model']}.{field['field']}"
            for field in specs["contract"]
            if _role_can_read_field(fact, field)
        )
        material_readable_fields = sorted(
            f"{field['model']}.{field['field']}"
            for field in specs["material"]
            if _role_can_read_field(fact, field)
        )
        for check_name, observed in (
            ("payment_request_model_denied", payment_readable_models),
            ("contract_amount_fields_denied", contract_readable_fields),
            ("material_payment_fields_denied", material_readable_fields),
        ):
            rows.append({
                "role_code": role_code,
                "label": fact["label"],
                "prohibition": prohibition,
                "check": check_name,
                "observed": ";".join(observed) if observed else "none",
                "result": "aligned" if not observed else "mismatch",
            })
    return rows


def build_candidates(product_roles: list[dict]) -> tuple[list[dict], list[dict]]:
    """Project the enterprise-role subset without maintaining a second catalog."""
    rows = []
    for fact in product_roles:
        if fact.get("enterprise_role") is not True:
            continue
        gaps = []
        if fact["role_code"] != "business_config_admin" and fact["capability_count"] == 0:
            gaps.append("未声明业务能力")
        if not fact["visible_surface"]["scenes"]:
            gaps.append("静态场景可见面为空")
        if (
            fact["project_amount_access"]
            != fact["observed_project_amount_access"]
        ):
            gaps.append("项目金额能力与角色闭包不一致")
        rows.append({
            "candidate_code": fact["role_code"],
            "label": fact["label"],
            "precedence": fact["precedence"],
            "domain": fact["project_data_scope"],
            "description": fact["description"],
            "prohibited_responsibilities": list(
                fact["prohibited_responsibilities"]
            ),
            "roots": list(fact["roots"]),
            "classification": (
                "标准企业角色事实完整"
                if not gaps
                else "需补齐：" + "；".join(gaps)
            ),
            "capability_count": fact["capability_count"],
            "model_permission_count": fact["acl"]["model_count"],
            "menu_count": fact["visible_surface"]["menu_count"],
            "center_count": len(fact["visible_surface"]["centers"]),
            "scene_count": len(fact["visible_surface"]["scenes"]),
            "approval_scopes": fact["approval"]["scope_keys"],
            "centers": fact["visible_surface"]["centers"],
            "scenes": fact["visible_surface"]["scenes"],
            "entries": list(fact["visible_surface"]["entries"]),
            "project_amount_access": list(fact["project_amount_access"]),
            "project_data_scope": fact["project_data_scope"],
            "approval_handling": fact["approval_handling"],
        })

    special = []
    product_codes = {row["role_code"] for row in product_roles}
    for fact in product_roles:
        if fact.get("enterprise_role") is not False:
            continue
        special.append({
            "identity": fact["role_code"],
            "label": fact["label"],
            "disposition": SPECIAL_IDENTITY_DISPOSITIONS.get(
                fact["role_code"],
                fact.get("description") or "独立特殊身份",
            ),
        })
    for code, disposition in SPECIAL_IDENTITY_DISPOSITIONS.items():
        if code in product_codes:
            continue
        special.append({
            "identity": code,
            "label": {
                "temporary_finance": "受限财务",
            }.get(code, code),
            "disposition": disposition,
        })
    return rows, special


def digest_inputs(paths: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(paths):
        digest.update(path.relative_to(ROOT).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def compact_role_matrix(payload: dict) -> dict:
    acl_catalog = {}
    rule_catalog = {}
    for group_key in ("product_roles", "sc_role_groups"):
        for role in payload[group_key]:
            acl = role["acl"]
            model_permissions = {}
            acl_ids = []
            for row in acl["models"]:
                model_permissions[row["model"]] = "".join(
                    letter
                    for permission, letter in (
                        ("read", "R"),
                        ("write", "W"),
                        ("create", "C"),
                        ("unlink", "D"),
                    )
                    if row[permission]
                )
                for grant in row["grants"]:
                    acl_catalog[grant["acl_id"]] = {
                        "model": row["model"],
                        "group_xmlid": grant["group_xmlid"],
                        "permissions": "".join(
                            letter
                            for permission, letter in (
                                ("read", "R"),
                                ("write", "W"),
                                ("create", "C"),
                                ("unlink", "D"),
                            )
                            if row[permission]
                        ),
                        "source": grant["source"],
                    }
                    acl_ids.append(grant["acl_id"])
            role["acl"] = {
                key: value
                for key, value in acl.items()
                if key != "models"
            }
            role["acl"]["model_permissions"] = model_permissions
            role["acl"]["source_acl_ids"] = sorted(set(acl_ids))

            rule_ids = []
            for rule in role["data_scope"]["rules"]:
                rule_catalog[rule["xmlid"]] = rule
                rule_ids.append(rule["xmlid"])
            role["data_scope"] = {
                "rule_count": role["data_scope"]["rule_count"],
                "scope_tag_counts": role["data_scope"]["scope_tag_counts"],
                "rule_ids": sorted(set(rule_ids)),
            }

            surface = role["visible_surface"]
            surface["menu_xmlids"] = sorted(
                {row["menu_xmlid"] for row in surface.pop("entries", [])}
            )
    payload["acl_catalog"] = acl_catalog
    payload["record_rule_catalog"] = rule_catalog
    return payload


def validate_payload(payload: dict) -> None:
    errors = []
    product_roles = payload.get("product_roles") or []
    role_groups = payload.get("sc_role_groups") or []
    candidates = payload.get("candidate_roles") or []
    enterprise_roles = [
        row for row in product_roles if row.get("enterprise_role") is True
    ]
    if not enterprise_roles:
        errors.append("enterprise role catalog is empty")
    if not role_groups:
        errors.append("SC role group catalog is empty")
    candidate_codes = {row["candidate_code"] for row in candidates}
    enterprise_codes = {row["role_code"] for row in enterprise_roles}
    if candidate_codes != enterprise_codes:
        errors.append("candidate roles do not match the enterprise role subset")
    special_codes = {
        row["identity"] for row in payload.get("special_identities") or []
    }
    if candidate_codes & special_codes:
        errors.append("special identity entered the enterprise role catalog")
    for row in product_roles:
        if row["declared_business_capabilities"] != row["observed_business_capabilities"]:
            errors.append(f"capability mismatch:{row['role_code']}")
        if len(row["acl"]["model_permissions"]) != row["acl"]["model_count"]:
            errors.append(f"ACL model count mismatch:{row['role_code']}")
        if row.get("project_amount_access") != row.get("observed_project_amount_access"):
            errors.append(
                "project amount category mismatch:" + row["role_code"]
            )
        if row.get("enterprise_role") is True:
            if not row.get("description"):
                errors.append(f"enterprise description missing:{row['role_code']}")
            if not row.get("prohibited_responsibilities"):
                errors.append(f"enterprise prohibitions missing:{row['role_code']}")
            if not row.get("project_data_scope"):
                errors.append(f"enterprise project scope missing:{row['role_code']}")
            if not row.get("approval_handling"):
                errors.append(f"enterprise approval handling missing:{row['role_code']}")
    for row in payload.get("project_data_scope_alignment") or []:
        if row.get("result") != "aligned":
            errors.append(
                "project data scope mismatch:"
                + row["role_code"]
                + ":"
                + row["declared_scope"]
                + "!="
                + row["observed_scope"]
            )
    for row in payload.get("prohibited_responsibility_alignment") or []:
        if row.get("result") != "aligned":
            errors.append(
                "prohibited responsibility mismatch:"
                + row["role_code"]
                + ":"
                + row["check"]
                + ":"
                + row["observed"]
            )
    assessment = payload["business_config_admin_assessment"]
    if assessment["full_business_inheritance_paths"]:
        errors.append("business configuration administrator still inherits a full-business path")
    if assessment["operational_model_permissions"]:
        errors.append(
            "business configuration administrator retains operational model permissions:"
            + ",".join(assessment["operational_model_permissions"])
        )
    forbidden_approval_scopes = {"business_admin", "partner_manager"}
    if forbidden_approval_scopes.intersection(assessment["approval_scope_keys"]):
        errors.append("business configuration administrator retains operational approval scope")
    project_access = next(
        (
            row
            for row in payload["product_roles"]
            if row["role_code"] == "business_config_admin"
        )
    )["acl"]["model_permissions"].get("project.project", "")
    if project_access != "R":
        errors.append(f"business configuration administrator project access={project_access or '-'} expected=R")
    required_access = {
        "hr.department": ("read", "write", "create"),
        "hr.job": ("read", "write", "create"),
        "hr.employee": ("read", "write", "create"),
        "res.users": ("read", "write", "create"),
        "sc.business.role": ("read", "write", "create", "unlink"),
        "sc.user.role.assignment": ("read", "write", "create"),
        "sc.project.member.assignment": ("read", "write", "create"),
        "sc.approval.policy": ("read", "write", "create", "unlink"),
        "sc.approval.scope": ("read", "write", "create"),
        "sc.dictionary": ("read", "write", "create", "unlink"),
    }
    for model, permissions in required_access.items():
        row = assessment["configuration_access"].get(model) or {}
        if not all(row.get(permission) for permission in permissions):
            errors.append(f"minimal config access missing:{model}")
    if errors:
        raise RuntimeError("role authority matrix validation failed: " + "; ".join(errors))


def render_markdown(payload: dict) -> str:
    lines = [
        "# INIT-DATA-04B 企业角色授权事实报告",
        "",
        "本报告由源码与配置静态提取，不修改 Odoo 运行时授权，也不把浏览器可达性当作证明。",
        "",
        f"- source_digest: `{payload['source_digest']}`",
        f"- product_identity_role_count: {len(payload['product_roles'])}",
        f"- standard_enterprise_role_count: {len(payload['candidate_roles'])}",
        f"- sc_role_group_count: {len(payload['sc_role_groups'])}",
        "",
        "## 产品身份目录",
        "",
        "| 角色 | 声明能力 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in payload["product_roles"]:
        lines.append(
            f"| {row['label']} (`{row['role_code']}`) | "
            f"{len(row['declared_business_capabilities'])} | {row['capability_count']} | "
            f"{row['closure_group_count']} | {row['acl']['model_count']} | "
            f"{len(row['visible_surface']['centers'])} | "
            f"{len(row['visible_surface']['scenes'])} | "
            f"{len(row['approval']['scope_keys'])} |"
        )
    lines.extend(
        [
            "",
            "## SC 角色组",
            "",
            "| 角色组 | 闭包能力 | 闭包组 | 模型权限 | 可见中心 | 可见场景 | 审批岗位 |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in payload["sc_role_groups"]:
        lines.append(
            f"| {row['label']} (`{row['role_code']}`) | {row['capability_count']} | "
            f"{row['closure_group_count']} | {row['acl']['model_count']} | "
            f"{len(row['visible_surface']['centers'])} | "
            f"{len(row['visible_surface']['scenes'])} | "
            f"{len(row['approval']['scope_keys'])} |"
        )
    assessment = payload["business_config_admin_assessment"]
    lines.extend(
        [
            "",
            "## 业务配置管理员专项核查",
            "",
            f"当前闭包：{assessment['current_group_count']} 个组、"
            f"{assessment['current_capability_count']} 项业务能力、"
            f"{assessment['current_model_permission_count']} 个模型权限、"
            f"{assessment['current_visible_center_count']} 个静态可见中心、"
            f"{assessment['current_visible_scene_count']} 个静态可见场景、"
            f"{assessment['current_approval_scope_count']} 个审批岗位。",
            "",
            f"全业务继承路径：**{assessment['full_business_inheritance_path_count']}**。",
            f"未授权经营模型权限：**{len(assessment['operational_model_permissions'])}**。",
            "",
            "| 全业务继承路径 |",
            "|---|",
        ]
    )
    for row in assessment["full_business_inheritance_paths"]:
        lines.append(
            f"| `{row['source']} -> {row['target']}` |"
        )
    if not assessment["full_business_inheritance_paths"]:
        lines.append("| 无 |")
    lines.extend(
        [
            "",
            "04B-03 整改前 68 个组、41 项业务能力、264 个模型权限、11 个静态候选中心、"
            "142 个静态候选场景、16 个审批岗位和 2 条全业务继承路径的历史对照，"
            "保存在 `.runtime/init-data-04b-03/pre-change-role-authority-matrix.json`；"
            "本报告的角色、能力、权限和场景数值全部由当前源码与配置重新提取。",
            "",
            "### 最小配置能力现状",
            "",
            "| 模型 | 读 | 写 | 创建 | 删除 |",
            "|---|---|---|---|---|",
        ]
    )
    minimal = assessment["configuration_access"]
    for model, row in minimal.items():
        lines.append(
            f"| {row['label']} (`{model}`) | {int(row['read'])} | {int(row['write'])} | "
            f"{int(row['create'])} | {int(row['unlink'])} |"
        )
    lines.extend(
        [
            "",
            "### 配置管理员专项回答",
            "",
            "1. 两条全业务继承路径均已移除，配置身份不再获得任何经营能力包或运营数据读取包。",
            "2. 配置入口保留部门、岗位、员工、用户、企业角色、角色版本、人员授权、项目成员范围、"
            "审批规则、业务字典、场景、系统参数和编码规则。",
            "3. 项目只保留成员范围配置所需的选择性只读权限，创建和经营办理均关闭。",
            "4. 合同、采购、物资、设备、劳务、成本、结算、财务、会计、税务和报表经营权限"
            "不进入配置管理员默认模型权限。",
            "5. `business_admin` 审批岗位映射到独立的配置审批执行组；配置管理员身份本身"
            "不再自动取得该审批资格。`partner_manager` 审批岗位也不再进入配置闭包。",
            "6. 第一个配置管理员由受管企业开通流程写入明确的初始组根，因此继承同一已降权能力闭包。",
            "",
            f"## {len(payload['candidate_roles'])} 个标准企业角色",
            "",
            "| 角色 | 分类 | 项目金额类别 | 能力 | 模型权限 | 中心 | 场景 |",
            "|---|---|---|---:|---:|---:|---:|",
        ]
    )
    for row in payload["candidate_roles"]:
        lines.append(
            f"| {row['label']} (`{row['candidate_code']}`) | {row['classification']} | "
            f"{', '.join(row['project_amount_access']) or '—'} | "
            f"{row['capability_count']} | {row['model_permission_count']} | "
            f"{row['center_count']} | {row['scene_count']} |"
        )
    lines.extend(
        [
            "",
            "## 项目数据范围对齐",
            "",
            "| 角色 | 产品声明 | 实际范围 | 已参与项目 | 未参与同公司项目 | 未授权公司项目 | 结果 |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for row in payload["project_data_scope_alignment"]:
        lines.append(
            f"| {row['label']} (`{row['role_code']}`) | "
            f"`{row['declared_scope']}` | `{row['observed_scope']}` | "
            f"{'允许' if row['assigned_project_readable'] else '拒绝'} | "
            f"{'允许' if row['unassigned_company_project_readable'] else '拒绝'} | "
            f"{'拒绝' if row['unauthorized_company_project_denied'] else '未约束'} | "
            f"{row['result']} |"
        )
    lines.extend(
        [
            "",
            "## 禁止职责与权限事实",
            "",
            "| 角色 | 禁止职责 | 检查 | 实际 | 结果 |",
            "|---|---|---|---|---|",
        ]
    )
    for row in payload["prohibited_responsibility_alignment"]:
        label = row["label"] if row["role_code"] == "*" else (
            f"{row['label']} (`{row['role_code']}`)"
        )
        lines.append(
            f"| {label} | {row['prohibition']} | `{row['check']}` | "
            f"{row['observed']} | {row['result']} |"
        )
    lines.extend(
        [
            "",
            "## 特殊身份",
            "",
            "| 身份 | 产品定位 |",
            "|---|---|",
        ]
    )
    for row in payload["special_identities"]:
        lines.append(f"| {row['label']} (`{row['identity']}`) | {row['disposition']} |")
    lines.extend(
        [
            "",
            "## 事实载体",
            "",
            "- `product_policy_menu_sync.xml`：维护中的产品角色目录、角色范围和职责产品事实。",
            "- `formal_business_product_menu_policy_v1.json`：由 XML 生成的只读契约投影。",
            "- `sc_role_groups.xml`、`sc_role_entry_groups.xml`：SC 角色组的直接身份和能力组合。",
            "- `sc_capability_groups.xml`：完整继承闭包和能力组职责。",
            "- `ir.model.access.csv`、`ir.rule`：模型权限和数据范围投影。",
            "- `approval_policy.py`：审批岗位执行组映射。",
            "- `business_role.py`：角色分配权限、目标范围和自提权边界。",
            "",
            "## 验证边界",
            "",
            "矩阵来自源码、XML、CSV、JSON 和 Python 常量的静态提取。"
            "未创建用户、未重放登录、未执行浏览器导航，也未修改任何授权事实。"
            "导航结果表示声明层面的可见面，不是浏览器实测结论；"
            "安装与契约一致性由唯一产品事实闭环证明。",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="fail when committed generated outputs differ from source facts",
    )
    args = parser.parse_args(argv)
    xml_files = ordered_xml_files()
    graph = parse_group_graph(xml_files)
    product_policy = json.loads(PRODUCT_POLICY.read_text(encoding="utf-8"))
    product = next(
        row for row in product_policy["products"] if row.get("product_key") == "construction.standard"
    )
    acl_rows = load_acl()
    field_facts = load_model_field_facts()
    rules = load_rules(xml_files)
    menus, actions = load_menu_and_action_facts(xml_files)
    scope_groups, templates = parse_approval_constants()

    product_roles = []
    for definition in product_policy["role_catalog"]["default_roles"]:
        roots = set(definition.get("group_xmlids") or []) | set(
            definition.get("capability_group_xmlids") or []
        )
        fact = role_fact(
            definition["role_code"],
            definition["label"],
            roots,
            graph,
            product,
            acl_rows,
            rules,
            menus,
            actions,
            scope_groups,
            templates,
            declared_capabilities=definition.get("business_capabilities") or [],
            sources=[
                str(PRODUCT_POLICY.relative_to(ROOT)),
                *[
                    source
                    for root in roots
                    for source in graph.get(root, {}).get("sources", [])
                ],
            ],
        )
        fact.update({
            "enterprise_role": definition.get("enterprise_role", True) is not False,
            "precedence": int(definition.get("precedence") or 10),
            "description": str(definition.get("description") or "").strip(),
            "prohibited_responsibilities": list(
                definition.get("prohibited_responsibilities") or []
            ),
            "project_amount_access": list(
                definition.get("project_amount_access") or []
            ),
            "project_data_scope": str(
                definition.get("project_data_scope") or ""
            ).strip(),
            "approval_handling": str(
                definition.get("approval_handling") or ""
            ).strip(),
            "company_scope_mode": str(
                definition.get("company_scope_mode") or ""
            ).strip(),
            "operation_strategy_scope": str(
                definition.get("operation_strategy_scope") or ""
            ).strip(),
        })
        fact["observed_project_amount_access"] = observed_project_amount_access(
            fact
        )
        product_roles.append(fact)

    role_groups = []
    for xmlid, row in sorted(graph.items()):
        if not xmlid.startswith("smart_construction_core.group_sc_role_"):
            continue
        role_groups.append(
            role_fact(
                xmlid,
                row.get("name") or xmlid,
                {xmlid},
                graph,
                product,
                acl_rows,
                rules,
                menus,
                actions,
                scope_groups,
                templates,
                sources=row.get("sources") or [],
            )
        )

    candidate_roles, special_identities = build_candidates(product_roles)
    project_scope_rows = build_project_data_scope_alignment(product_roles)
    prohibited_rows = build_prohibited_responsibility_alignment(
        product_roles,
        field_facts,
    )
    candidate_visibility_rows = []
    for row in candidate_roles:
        for entry in row.pop("entries", []):
            candidate_visibility_rows.append({
                "role_code": row["candidate_code"],
                "label": row["label"],
                "center_key": entry.get("center_key") or "",
                "center_label": entry.get("center_label") or "",
                "menu_xmlid": entry.get("menu_xmlid") or "",
                "target_scene_key": entry.get("target_scene_key") or "",
            })
    config_fact = next(
        row for row in product_roles if row["role_code"] == "business_config_admin"
    )
    config_definition = next(
        row
        for row in product_policy["role_catalog"]["default_roles"]
        if row["role_code"] == "business_config_admin"
    )
    config_roots = set(config_definition.get("group_xmlids") or []) | set(
        config_definition.get("capability_group_xmlids") or []
    )
    config_assessment = build_business_config_assessment(
        config_fact,
        config_roots,
        graph,
        acl_rows,
        rules,
        menus,
        actions,
        product,
        scope_groups,
        templates,
    )

    input_paths = [
        PRODUCT_POLICY,
        *ACL_PATHS,
        *MODEL_FIELD_POLICY_PATHS,
        APPROVAL_PATH,
        MANIFEST_PATH,
        *xml_files,
    ]
    payload = compact_role_matrix({
        "schema": "sce.init_data_04b.role_authority_matrix.v1",
        "source_digest": digest_inputs(input_paths),
        "extraction_mode": "static_source_facts",
        "permission_code_legend": {
            "R": "read",
            "W": "write",
            "C": "create",
            "D": "delete/unlink",
        },
        "product_roles": product_roles,
        "sc_role_groups": role_groups,
        "candidate_roles": candidate_roles,
        "special_identities": special_identities,
        "business_config_admin_assessment": config_assessment,
        "project_data_scope_alignment": project_scope_rows,
        "prohibited_responsibility_alignment": prohibited_rows,
        "unresolved_group_refs": sorted(
            {
                implied
                for row in graph.values()
                for implied in row["implied_ids"]
                if implied not in graph and not implied.startswith(("base.", "account.", "project.", "uom.", "hr."))
            }
        ),
        "limitations": [
            "No login, user, group assignment or browser session was created.",
            "Visible centers and scenes are static declarations derived from menu/action group constraints.",
            "Record-rule domains are reported verbatim and summarized by text heuristics.",
        ],
    })
    validate_payload(payload)

    matrix_path = OUTPUT_ROOT / "role_authority_matrix.json"
    summary_path = OUTPUT_ROOT / "role_authority_matrix_summary.csv"
    candidate_path = OUTPUT_ROOT / "candidate_role_feasibility.csv"
    standard_catalog_path = OUTPUT_ROOT / "standard_role_catalog.csv"
    visibility_path = OUTPUT_ROOT / "role_scenario_visibility_matrix.csv"
    project_amount_path = OUTPUT_ROOT / "project_amount_authorization_matrix.csv"
    project_scope_path = OUTPUT_ROOT / "project_data_scope_alignment.csv"
    prohibited_path = OUTPUT_ROOT / "role_prohibited_responsibility_alignment.csv"
    report_path = OUTPUT_ROOT / "role_authority_audit.md"

    matrix_content = (
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )
    summary_buffer = io.StringIO(newline="")
    writer = csv.writer(summary_buffer, lineterminator="\n")
    writer.writerow(
        [
            "role_scope",
            "role_code",
            "label",
            "capability_count",
            "closure_group_count",
            "model_permission_count",
            "visible_center_count",
            "visible_scene_count",
            "approval_scope_count",
            "enterprise_role",
        ]
    )
    for scope, rows in (("product_role", product_roles), ("sc_role_group", role_groups)):
        for row in rows:
            writer.writerow(
                [
                    scope,
                    row["role_code"],
                    row["label"],
                    row["capability_count"],
                    row["closure_group_count"],
                    row["acl"]["model_count"],
                    len(row["visible_surface"]["centers"]),
                    len(row["visible_surface"]["scenes"]),
                    len(row["approval"]["scope_keys"]),
                    row.get("enterprise_role", ""),
                ]
            )
    candidate_buffer = io.StringIO(newline="")
    writer = csv.writer(candidate_buffer, lineterminator="\n")
    writer.writerow(
        [
            "candidate_code",
            "label",
            "precedence",
            "domain",
            "classification",
            "description",
            "prohibited_responsibilities",
            "project_amount_access",
            "approval_handling",
            "roots",
            "capability_count",
            "model_permission_count",
            "center_count",
            "scene_count",
            "approval_scopes",
        ]
    )
    for row in candidate_roles:
        writer.writerow(
            [
                row["candidate_code"],
                row["label"],
                row["precedence"],
                row["domain"],
                row["classification"],
                row["description"],
                ";".join(row["prohibited_responsibilities"]),
                ";".join(row["project_amount_access"]),
                row["approval_handling"],
                ";".join(row["roots"]),
                row["capability_count"],
                row["model_permission_count"],
                row["center_count"],
                row["scene_count"],
                ";".join(row["approval_scopes"]),
            ]
        )

    standard_catalog_buffer = io.StringIO(newline="")
    writer = csv.writer(standard_catalog_buffer, lineterminator="\n")
    writer.writerow([
        "role_code",
        "label",
        "precedence",
        "description",
        "prohibited_responsibilities",
        "company_scope_mode",
        "operation_strategy_scope",
        "project_data_scope",
        "project_amount_access",
        "approval_handling",
        "business_capabilities",
        "capability_count",
        "visible_center_count",
        "visible_scene_count",
        "approval_scope_count",
    ])
    enterprise_roles = sorted(
        (
            row for row in product_roles
            if row.get("enterprise_role") is True
        ),
        key=lambda row: (row["precedence"], row["role_code"]),
    )
    for row in enterprise_roles:
        writer.writerow([
            row["role_code"],
            row["label"],
            row["precedence"],
            row["description"],
            ";".join(row["prohibited_responsibilities"]),
            row["company_scope_mode"],
            row["operation_strategy_scope"],
            row["project_data_scope"],
            ";".join(row["project_amount_access"]),
            row["approval_handling"],
            ";".join(row["observed_business_capabilities"]),
            row["capability_count"],
            len(row["visible_surface"]["centers"]),
            len(row["visible_surface"]["scenes"]),
            len(row["approval"]["scope_keys"]),
        ])

    visibility_buffer = io.StringIO(newline="")
    writer = csv.writer(visibility_buffer, lineterminator="\n")
    writer.writerow([
        "role_code",
        "label",
        "center_key",
        "center_label",
        "menu_xmlid",
        "target_scene_key",
    ])
    for row in sorted(
        candidate_visibility_rows,
        key=lambda item: (
            item["role_code"],
            item["center_key"],
            item["menu_xmlid"],
            item["target_scene_key"],
        ),
    ):
        writer.writerow([
            row["role_code"],
            row["label"],
            row["center_key"],
            row["center_label"],
            row["menu_xmlid"],
            row["target_scene_key"],
        ])

    project_amount_buffer = io.StringIO(newline="")
    writer = csv.writer(project_amount_buffer, lineterminator="\n")
    writer.writerow([
        "role_code",
        "label",
        "company_scope_mode",
        "operation_strategy_scope",
        "project_data_scope",
        "declared_operating",
        "declared_funding",
        "declared_cost_profit",
        "observed_operating",
        "observed_funding",
        "observed_cost_profit",
    ])
    for row in enterprise_roles:
        writer.writerow([
            row["role_code"],
            row["label"],
            row["company_scope_mode"],
            row["operation_strategy_scope"],
            row["project_data_scope"],
            int("operating" in row["project_amount_access"]),
            int("funding" in row["project_amount_access"]),
            int("cost_profit" in row["project_amount_access"]),
            int("operating" in row["observed_project_amount_access"]),
            int("funding" in row["observed_project_amount_access"]),
            int("cost_profit" in row["observed_project_amount_access"]),
        ])

    project_scope_buffer = io.StringIO(newline="")
    writer = csv.writer(project_scope_buffer, lineterminator="\n")
    writer.writerow([
        "role_code",
        "label",
        "declared_scope",
        "observed_scope",
        "assigned_project_readable",
        "unassigned_company_project_readable",
        "unauthorized_company_project_denied",
        "company_scope_groups",
        "effective_project_rule_ids",
        "result",
    ])
    for row in project_scope_rows:
        writer.writerow([
            row["role_code"],
            row["label"],
            row["declared_scope"],
            row["observed_scope"],
            int(row["assigned_project_readable"]),
            int(row["unassigned_company_project_readable"]),
            int(row["unauthorized_company_project_denied"]),
            ";".join(row["company_scope_groups"]),
            ";".join(row["effective_project_rule_ids"]),
            row["result"],
        ])

    prohibited_buffer = io.StringIO(newline="")
    writer = csv.writer(prohibited_buffer, lineterminator="\n")
    writer.writerow([
        "role_code",
        "label",
        "prohibition",
        "check",
        "observed",
        "result",
    ])
    for row in prohibited_rows:
        writer.writerow([
            row["role_code"],
            row["label"],
            row["prohibition"],
            row["check"],
            row["observed"],
            row["result"],
        ])

    report_content = render_markdown(payload)
    outputs = {
        matrix_path: matrix_content,
        summary_path: summary_buffer.getvalue(),
        candidate_path: candidate_buffer.getvalue(),
        standard_catalog_path: standard_catalog_buffer.getvalue(),
        visibility_path: visibility_buffer.getvalue(),
        project_amount_path: project_amount_buffer.getvalue(),
        project_scope_path: project_scope_buffer.getvalue(),
        prohibited_path: prohibited_buffer.getvalue(),
        report_path: report_content,
    }
    if args.check:
        mismatches = [
            str(path.relative_to(ROOT))
            for path, content in outputs.items()
            if not path.is_file() or path.read_text(encoding="utf-8") != content
        ]
        if mismatches:
            print("[role_authority_matrix] generated output is stale:")
            for path in mismatches:
                print(f"- {path}")
            return 1
    else:
        OUTPUT_ROOT.mkdir(parents=True, exist_ok=True)
        for path, content in outputs.items():
            path.write_text(content, encoding="utf-8")
    action = "checked" if args.check else "generated"
    print(
        f"[role_authority_matrix] {action} "
        f"product_roles={len(product_roles)} role_groups={len(role_groups)} "
        f"candidates={len(candidate_roles)} "
        f"unresolved_group_refs={len(payload['unresolved_group_refs'])}"
    )
    if not args.check:
        print(str(report_path.relative_to(ROOT)))
        print(str(matrix_path.relative_to(ROOT)))
        print(str(summary_path.relative_to(ROOT)))
        print(str(candidate_path.relative_to(ROOT)))
        print(str(standard_catalog_path.relative_to(ROOT)))
        print(str(visibility_path.relative_to(ROOT)))
        print(str(project_amount_path.relative_to(ROOT)))
        print(str(project_scope_path.relative_to(ROOT)))
        print(str(prohibited_path.relative_to(ROOT)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
