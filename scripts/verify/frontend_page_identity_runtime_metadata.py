"""Export audit-only action XML-ID metadata without changing navigation contracts."""

import hashlib
import json
import os

rows = env["ir.model.data"].sudo().search([
    ("model", "in", ["ir.actions.act_window", "ir.actions.client", "ir.actions.report", "ir.actions.server"]),
])
action_xmlids = {}
for row in rows:
    key = str(row.res_id)
    xmlid = "%s.%s" % (row.module, row.name)
    current = action_xmlids.get(key)
    if not current or xmlid.startswith("smart_construction_core."):
        action_xmlids[key] = xmlid

print("FRONTEND_PAGE_IDENTITY_ACTION_XMLIDS_JSON=%s" % json.dumps(action_xmlids, ensure_ascii=True, separators=(",", ":")))

runtime_scope = os.environ.get("SC_ACCEPTANCE_RUNTIME_METADATA_SCOPE", "")
if runtime_scope not in ("", "cost_code"):
    raise RuntimeError("unsupported frontend runtime metadata scope: " + runtime_scope)

if runtime_scope == "cost_code":
    user = env["res.users"].sudo().search([
        ("login", "=", "fixture_role_config_admin"),
        ("active", "=", True),
    ])
    if len(user) != 1:
        raise RuntimeError("fixture_role_config_admin is not uniquely available")
    user.ensure_one()
    if not user.has_group(
        "smart_construction_core.group_sc_cap_business_config_admin"
    ):
        raise RuntimeError(
            "fixture_role_config_admin lacks business-configuration authority"
        )

    menu = env.ref("smart_construction_core.menu_sc_project_cost_code")
    action = env.ref("smart_construction_core.action_project_cost_code")
    if menu.with_context(lang="zh_CN").name != "成本科目":
        raise RuntimeError("cost-code menu name is not corrected")
    if action.with_context(lang="zh_CN").name != "成本科目":
        raise RuntimeError("cost-code action name is not corrected")
    if menu.action != action or action.res_model != "project.cost.code":
        raise RuntimeError("cost-code menu/action authority mismatch")
    if menu.id not in env["ir.ui.menu"].with_user(user)._visible_menu_ids():
        raise RuntimeError(
            "fixture_role_config_admin cannot see the cost-code menu"
        )

    record_env = env["project.cost.code"].with_user(
        user
    ).with_company(user.company_id)
    records = {
        code: record_env.search([("code", "=", code)], limit=1)
        for code in ("LAB", "LAB-02", "MACH", "MAT")
    }
    missing = [code for code, record in records.items() if not record]
    if missing:
        raise RuntimeError(
            "standard cost-code records are missing: " + ",".join(missing)
        )
    for record in records.values():
        record.check_access_rights("read")
        record.check_access_rule("read")
        record.check_access_rights("write")
        record.check_access_rule("write")

    menu_xmlid = menu.get_external_id().get(menu.id, "")
    action_xmlid = action.get_external_id().get(action.id, "")
    user_xmlid = user.get_external_id().get(user.id, "")
    cost_code_target = {
        "kind": "cost_code",
        "database": env.cr.dbname,
        "user": {
            "id": int(user.id),
            "login": user.login,
            "xmlid": user_xmlid,
        },
        "menu": {
            "id": int(menu.id),
            "xmlid": menu_xmlid,
            "name": "成本科目",
        },
        "action": {
            "id": int(action.id),
            "xmlid": action_xmlid,
            "name": "成本科目",
        },
        "records": {
            code: {
                "id": int(record.id),
                "code": code,
                "name": str(record.name or ""),
                "parent_code": str(record.parent_id.code or ""),
                "type": str(record.type or ""),
                "active": bool(record.active),
            }
            for code, record in records.items()
        },
    }
    cost_code_target["business_fingerprint"] = hashlib.sha256(
        json.dumps(
            cost_code_target,
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
    ).hexdigest()
    print(
        "FRONTEND_COST_CODE_TARGET=%s"
        % json.dumps(
            cost_code_target,
            ensure_ascii=True,
            separators=(",", ":"),
        )
    )
