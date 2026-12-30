#!/usr/bin/env python3
"""Static guard for administration-center P1 wave-one navigation."""
from __future__ import annotations

import ast
import csv
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WAVE = ROOT / "addons/smart_construction_core/views/menu_product_administration_wave1.xml"
OFFICE_DOCUMENT_VIEWS = WAVE.parent / "core/office_admin_document_views.xml"
COMPLETION = WAVE.parent / "menu_product_contract_completion_v1.xml"
MODEL_ACCESS = WAVE.parent.parent / "security/ir.model.access.csv"
RECORD_RULES = MODEL_ACCESS.with_name("sc_record_rules.xml")
MANIFEST = ROOT / "addons/smart_construction_core/__manifest__.py"
ADMIN_PARENT = "smart_construction_core.menu_sc_hr_admin_center"
PAYROLL_ACTION_GROUPS = frozenset(
    {
        "smart_construction_core.group_sc_cap_business_initiator",
        "smart_construction_core.group_sc_business_full",
    }
)
EXPECTED_RECORD_MENUS = {
    "menu_sc_organization_department": ("部门管理", "10"),
    "menu_sc_employee_management": ("员工档案", "20"),
    "menu_sc_certificate_registration": ("证书管理", "40"),
}
UNPUBLISHED = {
    "menu_sc_social_person_registration",
    "menu_sc_social_registration",
    "menu_sc_company_document_archive",
    "menu_sc_document_borrow",
}


def _fields(node: ET.Element) -> dict[str, str]:
    return {field.attrib.get("name", ""): (field.text or "").strip() for field in node.findall("field")}


def _action_groups(node: ET.Element) -> set[str]:
    field = node.find("field[@name='groups_id']")
    return set(re.findall(r"ref\('([^']+)'\)", field.get("eval", "") if field is not None else ""))


def validate_office_asset_access() -> list[str]:
    action = ET.parse(COMPLETION).find(".//record[@id='action_sc_product_office_asset_v1']")
    if action is None or _fields(action).get("res_model") != "sc.office.asset":
        return ["办公资产 action must target its dedicated asset model"]
    action_groups = _action_groups(action)
    with MODEL_ACCESS.open(encoding="utf-8", newline="") as access_file:
        asset_access = [row for row in csv.DictReader(access_file) if row["model_id:id"] == "model_sc_office_asset"]
    access_groups = {row["group_id:id"] for row in asset_access if row["perm_read"] == "1"}
    if not action_groups or action_groups != access_groups or "smart_construction_core.group_sc_cap_business_config_admin" in access_groups:
        return ["办公资产 action and model must admit the same authorized asset principals"]
    return []


def validate_scoped_admin_fact(
    action_id: str,
    rule_ids: tuple[str, ...],
    model: str,
    label: str,
) -> list[str]:
    action = ET.parse(COMPLETION).find(f".//record[@id='{action_id}']")
    rules_root = ET.parse(RECORD_RULES)
    rules = [rules_root.find(f".//record[@id='{rule_id}']") for rule_id in rule_ids]
    if action is None or not rules or any(rule is None for rule in rules):
        return [f"{label} requires one native action and declared fact rules"]
    action_groups = _action_groups(action)
    if not action_groups:
        return [f"{label} action must declare authorized groups"]
    action_fields = _fields(action)
    model_id = f"model_{model.replace('.', '_')}"
    action_domain = ast.literal_eval(action_fields["domain"])
    covered_groups: set[str] = set()
    for rule in rules:
        rule_fields = _fields(rule)
        rule_model = rule.find("field[@name='model_id']")
        rule_groups = rule.find("field[@name='groups']")
        rule_unlink = rule.find("field[@name='perm_unlink']")
        declared_rule_groups = set(
            re.findall(r"ref\('([^']+)'\)", rule_groups.get("eval", ""))
            if rule_groups is not None else ""
        )
        if (
            action_fields.get("res_model") != model
            or rule_model is None
            or rule_model.get("ref") != model_id
            or not declared_rule_groups
            or not declared_rule_groups <= action_groups
            or declared_rule_groups & covered_groups
            or ast.literal_eval(rule_fields["domain_force"]) != action_domain
            or rule_unlink is None
            or rule_unlink.get("eval") != "False"
        ):
            return [f"{label} record rules must preserve the action's fact scope"]
        covered_groups.update(declared_rule_groups)
    if covered_groups != action_groups:
        return [f"{label} record rules must cover every action group exactly once"]
    with MODEL_ACCESS.open(encoding="utf-8", newline="") as access_file:
        access = [
            row for row in csv.DictReader(access_file)
            if row["model_id:id"] == model_id
            and row["group_id:id"] in action_groups
        ]
    operations = ("perm_read", "perm_write", "perm_create", "perm_unlink")
    access_groups = {row["group_id:id"] for row in access}
    if access_groups != action_groups or any(
        tuple(row[key] for key in operations) != ("1", "1", "1", "0")
        for row in access
    ):
        return [f"{label} requires scoped read, write and create access"]
    return []


def validate_payroll_action_groups(node: ET.Element | None) -> list[str]:
    if node is None:
        return ["工资薪酬 action is required"]
    missing = sorted(PAYROLL_ACTION_GROUPS - _action_groups(node))
    if not missing:
        return []
    return [
        "工资薪酬 action must authorize business-full and initiator principals; "
        f"missing={missing}"
    ]


def validate() -> list[str]:
    errors = validate_office_asset_access()
    errors.extend(validate_scoped_admin_fact(
        "action_sc_product_social_fund_v1", ("rule_sc_industry_config_social_fund",),
        "sc.hr.payroll.document", "社保公积",
    ))
    errors.extend(validate_scoped_admin_fact(
        "action_sc_product_policy_document_v1",
        (
            "rule_sc_industry_config_policy_document",
            "rule_sc_office_admin_policy_document",
        ),
        "sc.document.admin.document", "制度文件",
    ))
    if "'views/menu_product_administration_wave1.xml'" not in MANIFEST.read_text(encoding="utf-8"):
        errors.append("administration wave must be loaded by the industry module")
    root = ET.parse(WAVE).getroot()
    records = {node.attrib.get("id"): node for node in root.findall(".//record")}
    menuitems = {node.attrib.get("id"): node for node in root.findall(".//menuitem")}
    center = records.get("menu_sc_hr_admin_center")
    if center is None or (_fields(center).get("name"), _fields(center).get("sequence")) != ("行政中心", "90"):
        errors.append("administration center must use the locked primary-center name and sequence")
    native_center = ET.parse(OFFICE_DOCUMENT_VIEWS).find(".//menuitem[@id='menu_sc_hr_admin_center']")
    center_groups = set(native_center.get("groups", "").split(",")) if native_center is not None else set()
    required_center_groups = {
        "smart_construction_core.group_sc_cap_business_initiator",
        "smart_construction_core.group_sc_cap_business_config_admin",
    }
    if not required_center_groups <= center_groups:
        errors.append("administration center must admit business initiators and business configuration administrators")
    for xmlid, (name, sequence) in EXPECTED_RECORD_MENUS.items():
        node = records.get(xmlid)
        if node is None:
            errors.append(f"missing {xmlid}")
            continue
        data = _fields(node)
        parent = next((field.attrib.get("ref") for field in node.findall("field") if field.attrib.get("name") == "parent_id"), None)
        if (data.get("name"), data.get("sequence"), data.get("active"), parent) != (name, sequence, "True", ADMIN_PARENT):
            errors.append(f"{xmlid} must be an active direct administration-center L2 menu")
    # The account menu is declared here once, but belongs to product configuration.
    account_id = "menu_sc_runtime_user_management"
    account_nodes = []
    for source in ast.literal_eval(MANIFEST.read_text(encoding="utf-8"))["data"]:
        if not source.endswith(".xml"):
            continue
        path = MANIFEST.parent / source
        if account_id in path.read_text(encoding="utf-8"):
            account_nodes.extend(node for node in ET.parse(path).iter()
                                 if node.tag in {"record", "menuitem"}
                                 and node.get("id", "").split(".")[-1] == account_id)
    action_id = "action_sc_runtime_user_management"
    action = ET.parse(WAVE.parent / "support/runtime_user_management_views.xml").find(f".//record[@id='{action_id}']")
    if len(account_nodes) != 1 or action is None:
        errors.append("system users requires exactly one native menu and its original action")
    else:
        account = account_nodes[0]
        refs = {field.get("name"): field.get("ref") for field in account.findall("field")}
        values = _fields(account)
        if (values.get("name"), values.get("active"), values.get("sequence")) != ("系统用户", "True", "30") or (
            refs.get("parent_id") != "smart_construction_core.menu_sc_business_config_center"
            or refs.get("action") != f"smart_construction_core.{action_id}"
            or _action_groups(account) != _action_groups(action)
        ):
            errors.append("system users must retain its secured action under product configuration")
    payroll_action = records.get("action_sc_payroll_management")
    payroll_menu = menuitems.get("menu_sc_payroll_management")
    if payroll_action is None or payroll_menu is None:
        errors.append("工资薪酬 requires one secured aggregate action and direct L2 menu")
    else:
        errors.extend(validate_payroll_action_groups(payroll_action))
        action = _fields(payroll_action)
        domain = action.get("domain", "")
        if action.get("res_model") != "sc.hr.payroll.document" or any(item not in domain for item in ("salary_registration", "subsidy", "bonus")):
            errors.append("工资薪酬 action must aggregate salary, subsidy and bonus facts")
        if payroll_menu.attrib.get("parent") != ADMIN_PARENT or payroll_menu.attrib.get("sequence") != "60":
            errors.append("工资薪酬 must be a direct administration-center L2 menu")
    for xmlid in UNPUBLISHED:
        node = records.get(xmlid)
        if node is None or _fields(node).get("active") != "False":
            errors.append(f"incomplete administration capability must remain unpublished: {xmlid}")
    return errors


if __name__ == "__main__":
    failures = validate()
    if failures:
        print("\n".join(f"[FAIL] {item}" for item in failures))
        sys.exit(1)
    print("[PASS] P1 administration wave one publishes only closed people/admin facts")
