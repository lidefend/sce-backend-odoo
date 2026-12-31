"""Resolve the preserved #1495 material-acceptance sample without writes."""

import hashlib
import json


def xmlid(record):
    return record.get_external_id().get(record.id, "")


material_user_group = env.ref(
    "smart_construction_core.group_sc_cap_material_user",
    raise_if_not_found=False,
)
material_manager_group = env.ref(
    "smart_construction_core.group_sc_cap_material_manager",
    raise_if_not_found=False,
)
users = env["res.users"].sudo().search(
    [("login", "=", "mat1"), ("active", "=", True)]
)
if len(users) != 1:
    raise RuntimeError("ordinary material clerk mat1 is not uniquely available")
user = users.ensure_one()
if not material_user_group or material_user_group not in user.groups_id:
    raise RuntimeError("mat1 lacks the material-user capability")
if material_manager_group and material_manager_group in user.groups_id:
    raise RuntimeError("mat1 unexpectedly holds the material-manager capability")

orders = env["purchase.order"].sudo().search([("name", "=", "P00020")])
if len(orders) != 1:
    raise RuntimeError("preserved purchase order P00020 is not uniquely available")
order = orders.ensure_one()
target_lines = order.order_line.filtered(
    lambda line: (line.product_id.default_code or "") == "UAT57163491"
)
if len(target_lines) != 1:
    raise RuntimeError("P00020 target material line is not uniquely available")
order_line = target_lines.ensure_one()

menu = env.ref("smart_construction_core.menu_sc_material_acceptance")
action = env.ref("smart_construction_core.action_sc_material_acceptance")
if menu.action != action or action.res_model != "sc.material.acceptance":
    raise RuntimeError("material acceptance menu/action authority mismatch")

acceptance_env = (
    env["sc.material.acceptance"]
    .with_user(user)
    .with_company(user.company_id)
    .with_context(allowed_company_ids=user.company_ids.ids)
)
acceptance_env.check_access_rights("read")
acceptance_env.check_access_rights("create")
acceptance_env.check_access_rule("read")
order_env = (
    order.with_user(user)
    .with_company(user.company_id)
    .with_context(allowed_company_ids=user.company_ids.ids)
)
order_env.check_access_rights("read")
order_env.check_access_rule("read")

acceptances = env["sc.material.acceptance"].sudo().search(
    [("purchase_order_id", "=", order.id)], order="id"
)
before = {
    "database": env.cr.dbname,
    "source_revision": str(env.context.get("sc_source_revision") or ""),
    "user": {
        "id": int(user.id),
        "login": user.login,
        "xmlid": xmlid(user),
        "company_id": int(user.company_id.id),
        "data_company_ids": list(user.with_user(user)._sc_data_company_ids()),
    },
    "menu": {"id": int(menu.id), "xmlid": xmlid(menu)},
    "action": {
        "id": int(action.id),
        "xmlid": xmlid(action),
        "model": action.res_model,
    },
    "order": {
        "id": int(order.id),
        "name": order.name,
        "state": order.state,
        "project_id": int(order.project_id.id),
        "partner_id": int(order.partner_id.id),
    },
    "order_line": {
        "id": int(order_line.id),
        "product_id": int(order_line.product_id.id),
        "product_code": order_line.product_id.default_code or "",
        "product_name": order_line.product_id.display_name,
        "product_qty": float(order_line.product_qty),
        "qty_received": float(order_line.qty_received),
    },
    "existing_acceptances": [
        {
            "id": int(acceptance.id),
            "name": acceptance.name,
            "state": acceptance.state,
            "lines": [
                {
                    "id": int(line.id),
                    "purchase_order_line_id": int(line.purchase_order_line_id.id),
                    "product_id": int(line.product_id.id),
                    "planned_qty": float(line.planned_qty),
                    "received_qty": float(line.received_qty),
                    "accepted_qty": float(line.accepted_qty),
                    "rejected_qty": float(line.rejected_qty),
                }
                for line in acceptance.line_ids
            ],
        }
        for acceptance in acceptances
    ],
}
before["business_fingerprint"] = hashlib.sha256(
    json.dumps(before, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
).hexdigest()
print(
    "MATERIAL_ACCEPTANCE_1495_TARGET="
    + json.dumps(before, ensure_ascii=True, separators=(",", ":"))
)
