"""Resolve the preserved #1496 material-stock target without writes."""

import hashlib
import json


def xmlid(record):
    return record.get_external_id().get(record.id, "")


def fingerprint_payload(project, product, order, outbound_model, quant_model, move_model):
    outbounds = outbound_model.sudo().search(
        [("company_id", "=", project.company_id.id)], order="id"
    )
    quants = quant_model.sudo().search([("product_id", "=", product.id)], order="id")
    moves = move_model.sudo().search([("product_id", "=", product.id)], order="id")
    return {
        "project": {
            "id": int(project.id),
            "write_date": project.write_date.isoformat() if project.write_date else "",
        },
        "purchase": {
            "id": int(order.id),
            "name": order.name,
            "state": order.state,
            "write_date": order.write_date.isoformat() if order.write_date else "",
            "lines": [
                {
                    "id": int(line.id),
                    "product_qty": float(line.product_qty),
                    "qty_received": float(line.qty_received),
                    "write_date": line.write_date.isoformat() if line.write_date else "",
                }
                for line in order.order_line
            ],
        },
        "outbounds": [
            {
                "id": int(record.id),
                "name": record.name,
                "state": record.state,
                "outbound_type": record.outbound_type,
                "stock_picking_id": int(record.stock_picking_id.id),
                "write_date": record.write_date.isoformat() if record.write_date else "",
                "lines": [
                    {
                        "id": int(line.id),
                        "product_id": int(line.product_id.id),
                        "qty": float(line.qty),
                    }
                    for line in record.line_ids
                ],
            }
            for record in outbounds
        ],
        "quants": [
            {
                "id": int(record.id),
                "location_id": int(record.location_id.id),
                "quantity": float(record.quantity),
                "reserved_quantity": float(record.reserved_quantity),
                "lot_id": int(record.lot_id.id),
                "package_id": int(record.package_id.id),
                "owner_id": int(record.owner_id.id),
                "write_date": record.write_date.isoformat() if record.write_date else "",
            }
            for record in quants
        ],
        "moves": [
            {
                "id": int(record.id),
                "state": record.state,
                "quantity": float(record.quantity),
                "location_id": int(record.location_id.id),
                "location_dest_id": int(record.location_dest_id.id),
                "write_date": record.write_date.isoformat() if record.write_date else "",
            }
            for record in moves
        ],
    }


users = env["res.users"].sudo().search(
    [("login", "=", "demo_full"), ("active", "=", True)]
)
if len(users) != 1:
    raise RuntimeError("material stock browser principal demo_full is not unique")
user = users.ensure_one()
if not user.has_group("smart_construction_core.group_sc_cap_material_manager"):
    raise RuntimeError("demo_full lacks the material-manager capability")
if not user.has_group("stock.group_stock_manager"):
    raise RuntimeError("demo_full lacks the stock-manager capability required to activate storage protection")

menu = env.ref("smart_construction_core.menu_sc_material_outbound")
action = env.ref("smart_construction_core.action_sc_material_outbound")
outbound_model = env["sc.material.outbound"]
if menu.action != action or action.res_model != outbound_model._name:
    raise RuntimeError("material outbound menu/action authority mismatch")

outbound_env = (
    outbound_model
    .with_user(user)
    .with_company(user.company_id)
    .with_context(allowed_company_ids=user.company_ids.ids, active_test=False)
)
outbound_env.check_access_rights("read")
outbound_env.check_access_rights("create")
outbound_env.check_access_rule("read")

orders = env["purchase.order"].sudo().search([("name", "=", "P00020")])
if len(orders) != 1:
    raise RuntimeError("preserved purchase order P00020 is not unique")
order = orders.ensure_one()
target_lines = order.order_line.filtered(
    lambda line: (line.product_id.default_code or "") == "UAT57163491"
)
if len(target_lines) != 1 or not order.project_id:
    raise RuntimeError("preserved P00020 project material line is not unique")
order_line = target_lines.ensure_one()
project = order.project_id
product = order_line.product_id

quant_model = env["stock.quant"]
product_quants = quant_model.sudo().search([
    ("product_id", "=", product.id),
    ("quantity", "!=", 0),
    ("location_id.usage", "=", "internal"),
], order="id")
candidates = []
location_diagnostics = []
for location in product_quants.mapped("location_id"):
    buckets, blocked = quant_model._sc_project_material_buckets(
        project, location, [product.id]
    )
    location_diagnostics.append({
        "id": int(location.id),
        "name": str(location.complete_name or location.display_name),
        "usage": location.usage,
        "storage_state": location.sc_material_storage_state,
        "warehouse_id": int(location.warehouse_id.id),
        "native_quantity": sum(
            float(record.quantity)
            for record in product_quants.filtered(lambda quant: quant.location_id == location)
        ),
        "admitted_quantity": sum(
            float(quantity)
            for bucket, quantity in buckets.items()
            if bucket[0] == product.id and quantity > 0
        ),
        "blocked": len(blocked),
    })
    if (
        location.sc_material_storage_state != "protected"
        or not location.warehouse_id
        or location.company_id != project.company_id
    ):
        continue
    admitted = sum(
        float(quantity)
        for bucket, quantity in buckets.items()
        if bucket[0] == product.id and quantity > 0
    )
    if admitted <= 0:
        continue
    native_quantity = sum(
        float(record.quantity)
        for record in product_quants.filtered(lambda quant: quant.location_id == location)
    )
    candidates.append({
        "location": location,
        "warehouse": location.warehouse_id,
        "admitted": admitted,
        "native_quantity": native_quantity,
    })
if not candidates:
    raise RuntimeError(
        "no protected location exposes the preserved project material: "
        + json.dumps(location_diagnostics, ensure_ascii=True, sort_keys=True)
    )
candidate = max(
    candidates,
    key=lambda item: (item["admitted"], item["native_quantity"], -item["location"].id),
)
location = candidate["location"]
warehouse = candidate["warehouse"]

draft = outbound_env.new({
    "outbound_type": "issue",
    "project_id": project.id,
    "company_id": project.company_id.id,
    "warehouse_id": warehouse.id,
    "source_location_id": location.id,
})
draft._compute_project_material_products()
eligible_product_ids = draft.project_material_product_ids.ids
if product.id not in eligible_product_ids:
    buckets, blocked = quant_model._sc_project_material_buckets(
        project, location, [product.id]
    )
    raise RuntimeError(
        "preserved product is absent from the native outbound candidate: "
        + json.dumps({
            "product_type": product.type,
            "product_company_id": int(product.company_id.id),
            "product_default_code": product.default_code,
            "computed_product_ids": eligible_product_ids,
            "source_buckets": [
                {"bucket": list(bucket), "quantity": float(quantity)}
                for bucket, quantity in buckets.items()
            ],
            "blocked": [list(bucket) for bucket in blocked],
            "company_id": int(user.company_id.id),
        }, ensure_ascii=True, sort_keys=True)
    )

before = fingerprint_payload(
    project,
    product,
    order,
    outbound_model,
    quant_model,
    env["stock.move"],
)
target = {
    "database": env.cr.dbname,
    "user": {
        "id": int(user.id),
        "login": user.login,
        "xmlid": xmlid(user),
        "company_id": int(user.company_id.id),
        "data_company_ids": list(user.with_user(user)._sc_data_company_ids()),
    },
    "menu": {"id": int(menu.id), "xmlid": xmlid(menu), "label": "材料出库"},
    "action": {
        "id": int(action.id),
        "xmlid": xmlid(action),
        "model": action.res_model,
    },
    "project": {
        "id": int(project.id),
        "name": str(project.display_name or project.name),
    },
    "warehouse": {
        "id": int(warehouse.id),
        "name": str(warehouse.display_name or warehouse.name),
    },
    "location": {
        "id": int(location.id),
        "name": str(location.complete_name or location.display_name),
        "storage_state": location.sc_material_storage_state,
        "native_quantity": candidate["native_quantity"],
        "admitted_quantity": candidate["admitted"],
    },
    "product": {
        "id": int(product.id),
        "code": product.default_code or "",
        "name": str(product.display_name),
    },
    "purchase_order": {
        "id": int(order.id),
        "name": order.name,
        "line_id": int(order_line.id),
    },
    "eligible_product_ids": eligible_product_ids,
    "business_fingerprint": hashlib.sha256(
        json.dumps(before, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        .encode("utf-8")
    ).hexdigest(),
}
print(
    "MATERIAL_STOCK_1496_TARGET="
    + json.dumps(target, ensure_ascii=True, separators=(",", ":"))
)
