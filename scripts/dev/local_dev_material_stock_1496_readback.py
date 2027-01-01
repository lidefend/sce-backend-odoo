"""Independent read-only readback of the authorized #1496 Demo acceptance."""

import json

from odoo.tools.float_utils import float_compare


MARKER_PREFIX = "P4-1496-20270101:"
EXPECTED_ISSUED = {
    MARKER_PREFIX + "transfer-central-to-site-40": 40.0,
    MARKER_PREFIX + "issue-site-30": 30.0,
    MARKER_PREFIX + "issue-central-5": 5.0,
    MARKER_PREFIX + "return-site-5": 5.0,
    MARKER_PREFIX + "surplus-site-to-central-4": 4.0,
    MARKER_PREFIX + "restore-central-to-site-4": 4.0,
}
EXPECTED_SHORTAGE = MARKER_PREFIX + "shortage-site-12-rejected"


def xmlid(record):
    return record.get_external_id().get(record.id, "")


if env.cr.dbname != "sc_dev_demo":
    raise RuntimeError("material stock readback is restricted to sc_dev_demo")

user = env["res.users"].sudo().search(
    [("login", "=", "demo_full"), ("active", "=", True)]
)
if len(user) != 1:
    raise RuntimeError("governed demo_full principal is not unique")
user = user.ensure_one()
company = user.company_id

central = env["stock.location"].sudo().browse(8)
if str(central.complete_name or "") != "WH/库存" or central.sc_material_storage_state != "protected":
    raise RuntimeError("central protected storage identity drifted")

site = env["stock.warehouse"].sudo().search([("code", "=", "S1496")])
if len(site) != 1 or site.company_id != company:
    raise RuntimeError("site acceptance warehouse identity drifted")
site = site.ensure_one()
site_locations = env["stock.location"].sudo().search([
    ("location_id", "=", site.lot_stock_id.id),
    ("name", "=", "项目材料验收货位1496"),
    ("company_id", "=", company.id),
])
if len(site_locations) != 1 or site_locations.sc_material_storage_state != "protected":
    raise RuntimeError("site protected storage identity drifted")
site_location = site_locations.ensure_one()

order = env["purchase.order"].sudo().search([("name", "=", "P00020")])
if len(order) != 1 or not order.project_id:
    raise RuntimeError("preserved purchase order P00020 is not unique")
order = order.ensure_one()
target_lines = order.order_line.filtered(
    lambda line: (line.product_id.default_code or "") == "UAT57163491"
)
if len(target_lines) != 1:
    raise RuntimeError("preserved UAT57163491 purchase line is not unique")
order_line = target_lines.ensure_one()
product = order_line.product_id
project = order.project_id
if float_compare(order_line.qty_received, 60.0, precision_rounding=product.uom_id.rounding) != 0:
    raise RuntimeError(f"preserved purchase received quantity drifted: {order_line.qty_received}")

quant_model = env["stock.quant"]

def available(location):
    return float(quant_model._get_available_quantity(product, location, strict=True))


central_quantity = available(central)
site_quantity = available(site_location)
if float_compare(central_quantity, 15.0, precision_rounding=product.uom_id.rounding) != 0:
    raise RuntimeError(f"final central quantity drifted: {central_quantity}")
if float_compare(site_quantity, 15.0, precision_rounding=product.uom_id.rounding) != 0:
    raise RuntimeError(f"final site quantity drifted: {site_quantity}")

outbound_model = env["sc.material.outbound"].sudo()
documents = outbound_model.search([
    ("project_id", "=", project.id),
    ("purpose", "=like", MARKER_PREFIX + "%"),
], order="id")
by_marker = {record.purpose: record for record in documents}
if set(by_marker) != set(EXPECTED_ISSUED) | {EXPECTED_SHORTAGE}:
    raise RuntimeError(f"acceptance document marker set drifted: {sorted(by_marker)}")

issued_receipts = {}
for marker, expected_quantity in EXPECTED_ISSUED.items():
    record = by_marker[marker]
    line = record.line_ids.ensure_one()
    if (
        record.state != "issued"
        or not record.stock_picking_id
        or record.stock_picking_id.state != "done"
        or line.product_id != product
        or float_compare(line.qty, expected_quantity, precision_rounding=product.uom_id.rounding) != 0
    ):
        raise RuntimeError(f"issued acceptance document drifted: {marker}")
    issued_receipts[marker] = {
        "id": int(record.id),
        "name": record.name,
        "state": record.state,
        "picking_id": int(record.stock_picking_id.id),
        "qty": float(line.qty),
    }

shortage = by_marker[EXPECTED_SHORTAGE]
if shortage.state != "approved" or shortage.stock_picking_id:
    raise RuntimeError("rejected shortage did not remain approved without a picking")

original = by_marker[MARKER_PREFIX + "issue-site-30"]
central_issue = by_marker[MARKER_PREFIX + "issue-central-5"]
returned = by_marker[MARKER_PREFIX + "return-site-5"]
origin_line = original.line_ids.ensure_one()
origin_move = original.stock_picking_id.move_ids.ensure_one()
return_move = returned.stock_picking_id.move_ids.ensure_one()
if return_move.origin_returned_move_id != origin_move:
    raise RuntimeError("returned move lost native origin_returned_move_id")
if float_compare(origin_line.returned_qty, 5.0, precision_rounding=product.uom_id.rounding) != 0:
    raise RuntimeError(f"original issue returned quantity drifted: {origin_line.returned_qty}")

successful_issue_ids = [original.id, central_issue.id, returned.id]
costs = env["project.cost.ledger"].sudo().search([
    ("source_model", "=", "sc.material.outbound"),
    ("source_id", "in", successful_issue_ids),
    ("project_id", "=", project.id),
], order="id")
if len(costs) != 3:
    raise RuntimeError(f"project consumption ledger count drifted: {len(costs)}")
consumption_quantity = float(sum(costs.mapped("qty")))
if float_compare(consumption_quantity, 30.0, precision_rounding=product.uom_id.rounding) != 0:
    raise RuntimeError(f"project consumption quantity drifted: {consumption_quantity}")
if set(costs.mapped("recognition_stage")) != {"consumption"}:
    raise RuntimeError("project consumption recognition stage drifted")
return_cost = costs.filtered(lambda row: row.source_id == returned.id)
if len(return_cost) != 1 or return_cost.qty >= 0:
    raise RuntimeError("project return cost reversal is missing")

valued_moves = (original | central_issue | returned).stock_picking_id.move_ids
valuation_layers = valued_moves.sudo().stock_valuation_layer_ids.filtered("quantity")
if any(not move.sudo().stock_valuation_layer_ids.filtered("quantity") for move in valued_moves):
    raise RuntimeError("issue/return native valuation is incomplete")

central_buckets, central_blocked = quant_model._sc_project_material_buckets(
    project, central, [product.id]
)
site_buckets, site_blocked = quant_model._sc_project_material_buckets(
    project, site_location, [product.id]
)

def admitted(buckets):
    return sorted({
        int(bucket[0])
        for bucket, quantity in buckets.items()
        if quantity > 0
    })


result = {
    "database": env.cr.dbname,
    "user": {"id": int(user.id), "login": user.login, "xmlid": xmlid(user)},
    "project": {"id": int(project.id), "name": project.display_name},
    "product": {
        "id": int(product.id),
        "code": product.default_code,
        "standard_price": float(product.standard_price),
    },
    "purchase_received": float(order_line.qty_received),
    "stocks": {"central": central_quantity, "site": site_quantity},
    "documents": {
        "issued": issued_receipts,
        "shortage": {
            "id": int(shortage.id),
            "name": shortage.name,
            "state": shortage.state,
            "stock_picking_id": int(shortage.stock_picking_id.id),
        },
    },
    "project_consumption": {
        "ledger_ids": costs.ids,
        "quantity": consumption_quantity,
        "source_amount": float(sum(costs.mapped("source_amount"))),
        "return_reversal_qty": float(return_cost.qty),
        "return_reversal_amount": float(return_cost.source_amount),
        "original_issue_returned_qty": float(origin_line.returned_qty),
    },
    "native_traceability": {
        "original_picking_id": int(original.stock_picking_id.id),
        "return_origin_move_id": int(return_move.origin_returned_move_id.id),
        "valuation_layer_count": len(valuation_layers),
        "valuation_value": float(sum(valuation_layers.mapped("value"))),
    },
    "candidate_products": {
        "central": admitted(central_buckets),
        "central_blocked_bucket_count": len(central_blocked),
        "site": admitted(site_buckets),
        "site_blocked_bucket_count": len(site_blocked),
    },
}
print(
    "MATERIAL_STOCK_1496_READBACK="
    + json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
)
