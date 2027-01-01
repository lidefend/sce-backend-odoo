"""Execute the owner-authorized #1496 persistent Demo stock-flow acceptance."""

import json

from odoo import fields
from odoo.exceptions import ValidationError
from odoo.tools.float_utils import float_compare


MARKER_PREFIX = "P4-1496-20270101:"


def xmlid(record):
    return record.get_external_id().get(record.id, "")


def execute():
    if env.cr.dbname != "sc_dev_demo":
        raise RuntimeError("material stock flow is restricted to sc_dev_demo")

    user = env["res.users"].sudo().search(
        [("login", "=", "demo_full"), ("active", "=", True)]
    )
    if len(user) != 1:
        raise RuntimeError("governed demo_full principal is not unique")
    if not user.has_group("smart_construction_core.group_sc_cap_material_manager"):
        raise RuntimeError("demo_full lacks material-manager authority")
    if not user.has_group("stock.group_stock_manager"):
        raise RuntimeError("demo_full lacks stock-manager authority")
    company = user.company_id

    central_location = env["stock.location"].sudo().browse(8)
    if (
        not central_location.exists()
        or str(central_location.complete_name or "") != "WH/库存"
        or central_location.company_id != company
        or central_location.usage != "internal"
        or central_location.sc_material_storage_state != "protected"
    ):
        raise RuntimeError("authorized central storage identity drifted")

    order = env["purchase.order"].sudo().search([("name", "=", "P00020")])
    if len(order) != 1 or not order.project_id:
        raise RuntimeError("preserved purchase order P00020 is not unique")
    order_lines = order.order_line.filtered(
        lambda line: (line.product_id.default_code or "") == "UAT57163491"
    )
    if len(order_lines) != 1:
        raise RuntimeError("preserved UAT57163491 purchase line is not unique")
    product = order_lines.ensure_one().product_id
    project = order.project_id
    if project.company_id != company or product.company_id != company:
        raise RuntimeError("preserved order project/product company mismatch")

    outbound_base = (
        env["sc.material.outbound"]
        .with_user(user)
        .with_company(company)
        .with_context(allowed_company_ids=user.company_ids.ids)
    )
    outbound_sudo = env["sc.material.outbound"].sudo()
    quant_model = env["stock.quant"]

    def available(location):
        return float(quant_model._get_available_quantity(product, location, strict=True))

    initial_central = available(central_location)
    if float_compare(initial_central, 60.0, precision_rounding=product.uom_id.rounding) != 0:
        raise RuntimeError(f"initial central stock drifted: {initial_central}")

    def marker(name):
        return MARKER_PREFIX + name

    existing = outbound_sudo.search([
        ("project_id", "=", project.id),
        ("purpose", "=like", MARKER_PREFIX + "%"),
    ], order="id")
    if existing:
        expected_markers = {
            marker("transfer-central-to-site-40"),
            marker("issue-site-30"),
            marker("issue-central-5"),
            marker("return-site-5"),
            marker("surplus-site-to-central-4"),
            marker("shortage-site-12-rejected"),
            marker("restore-central-to-site-4"),
        }
        if set(existing.mapped("purpose")) != expected_markers:
            raise RuntimeError("partial or foreign #1496 acceptance records already exist")

    site = env["stock.warehouse"].sudo().search([("code", "=", "S1496")])
    if len(site) > 1:
        raise RuntimeError("site warehouse code S1496 is not unique")
    if site:
        if site.company_id != company:
            raise RuntimeError("site warehouse company mismatch")
    else:
        site = env["stock.warehouse"].create({
            "name": "城东材料验收现场仓1496",
            "code": "S1496",
            "company_id": company.id,
        })

    site_name = "项目材料验收货位1496"
    site_locations = env["stock.location"].sudo().search([
        ("location_id", "=", site.lot_stock_id.id),
        ("name", "=", site_name),
        ("company_id", "=", company.id),
    ])
    if len(site_locations) > 1:
        raise RuntimeError("site protected storage is not unique")
    if site_locations:
        site_location = site_locations.ensure_one()
        if site_location.sc_material_storage_state != "protected":
            raise RuntimeError("existing site storage is not protected")
    else:
        site_location = (
            env["stock.location"]
            .with_user(user)
            .with_company(company)
            .with_context(allowed_company_ids=user.company_ids.ids)
            .create({
                "name": site_name,
                "location_id": site.lot_stock_id.id,
                "usage": "internal",
                "company_id": company.id,
                "sc_material_storage_state": "protected",
            })
        )

    marker_models = {record.purpose: record for record in existing}
    created = {}

    def document(name, kind, warehouse, location, qty, *, destination=None,
                 origin_issue_line=None):
        purpose = marker(name)
        record = marker_models.get(purpose)
        if record:
            return record
        line = {
            "product_id": product.id,
            "product_uom_id": product.uom_id.id,
            "qty": qty,
        }
        if origin_issue_line:
            line["origin_issue_line_id"] = origin_issue_line.id
        values = {
            "outbound_type": kind,
            "project_id": project.id,
            "company_id": company.id,
            "warehouse_id": warehouse.id,
            "source_location_id": location.id,
            "receiver_id": user.partner_id.id,
            "purpose": purpose,
            "line_ids": [(0, 0, line)],
        }
        if destination:
            values.update({
                "dest_warehouse_id": destination[0].id,
                "dest_location_id": destination[1].id,
            })
        record = outbound_base.create(values)
        created[name] = record
        return record

    def ensure_approved(record):
        record.invalidate_recordset()
        if record.state == "draft":
            record.action_submit()
        record.invalidate_recordset()
        if record.state != "approved":
            raise RuntimeError(
                f"outbound {record.purpose} did not reach approved: {record.state}"
            )

    def issue(record, *, expected_failure=False):
        ensure_approved(record)
        record.invalidate_recordset()
        if expected_failure:
            try:
                record.action_issue()
            except ValidationError as exc:
                record.invalidate_recordset()
                if "可用库存不足" not in str(exc):
                    raise
                return str(exc)
            raise RuntimeError(f"expected stock shortage rejection for {record.purpose}")
        if record.state != "issued":
            record.action_issue()
        record.invalidate_recordset()
        if record.state != "issued" or not record.stock_picking_id \
                or record.stock_picking_id.state != "done":
            raise RuntimeError(f"outbound {record.purpose} did not issue through native stock")
        return True

    transfer = document(
        "transfer-central-to-site-40", "transfer", central_location.warehouse_id,
        central_location, 40, destination=(site, site_location),
    )
    if transfer.state != "issued":
        issue(transfer)
    stocks = (available(central_location), available(site_location))
    if stocks != (20.0, 40.0):
        raise RuntimeError(f"stock after transfer drifted: {stocks}")

    original = document("issue-site-30", "issue", site, site_location, 30)
    if original.state != "issued":
        issue(original)
    stocks = (available(central_location), available(site_location))
    if stocks != (20.0, 10.0):
        raise RuntimeError(f"stock after site issue drifted: {stocks}")
    origin_line = original.line_ids.ensure_one()
    original_picking = original.stock_picking_id
    original_move = original_picking.move_ids.ensure_one()
    if not original_move.stock_valuation_layer_ids.filtered("quantity"):
        raise RuntimeError("original site issue lacks native stock valuation")

    central_issue = document("issue-central-5", "issue", central_location.warehouse_id,
                             central_location, 5)
    if central_issue.state != "issued":
        issue(central_issue)
    stocks = (available(central_location), available(site_location))
    if stocks != (15.0, 10.0):
        raise RuntimeError(f"stock after central issue drifted: {stocks}")
    central_picking = central_issue.stock_picking_id
    central_issue.action_issue()
    central_issue.invalidate_recordset()
    if central_issue.stock_picking_id != central_picking or (
        available(central_location), available(site_location)
    ) != (15.0, 10.0):
        raise RuntimeError("repeat confirmation was not idempotent")

    returned = document(
        "return-site-5", "return", site, site_location, 5,
        origin_issue_line=origin_line,
    )
    if returned.state != "issued":
        issue(returned)
    stocks = (available(central_location), available(site_location))
    if stocks != (15.0, 15.0):
        raise RuntimeError(f"stock after project return drifted: {stocks}")
    return_move = returned.stock_picking_id.move_ids.ensure_one()
    if return_move.origin_returned_move_id != original_move:
        raise RuntimeError("project return did not preserve native origin_returned_move_id")
    origin_line.invalidate_recordset(["returned_qty"])
    if float_compare(origin_line.returned_qty, 5.0, precision_rounding=product.uom_id.rounding) != 0:
        raise RuntimeError(f"original issue returned quantity drifted: {origin_line.returned_qty}")
    if not return_move.stock_valuation_layer_ids.filtered("quantity"):
        raise RuntimeError("project return lacks native reversal valuation")

    successful_issue_docs = original | central_issue | returned
    ledger_model = env["project.cost.ledger"].sudo()
    costs = ledger_model.search([
        ("source_model", "=", "sc.material.outbound"),
        ("source_id", "in", successful_issue_docs.ids),
        ("project_id", "=", project.id),
    ], order="id")
    if len(costs) != 3:
        raise RuntimeError(f"project consumption ledger count drifted: {len(costs)}")
    if float_compare(sum(costs.mapped("qty")), 30.0, precision_rounding=product.uom_id.rounding) != 0:
        raise RuntimeError(f"project consumption quantity drifted: {sum(costs.mapped('qty'))}")
    if set(costs.mapped("recognition_stage")) != {"consumption"}:
        raise RuntimeError("material issue ledger is not consumption stage")
    if not origin_line.consumption_cost_id:
        raise RuntimeError("original issue lacks locked consumption cost")
    return_cost = costs.filtered(lambda row: row.source_id == returned.id)
    if len(return_cost) != 1 or return_cost.qty >= 0:
        raise RuntimeError("project return did not reverse the original consumption cost")

    surplus = document(
        "surplus-site-to-central-4", "transfer", site, site_location, 4,
        destination=(central_location.warehouse_id, central_location),
    )
    if surplus.state != "issued":
        issue(surplus)
    stocks = (available(central_location), available(site_location))
    if stocks != (19.0, 11.0):
        raise RuntimeError(f"stock after surplus transfer drifted: {stocks}")

    shortage = document("shortage-site-12-rejected", "issue", site, site_location, 12)
    before_failure = (
        available(central_location),
        available(site_location),
        tuple(ledger_model.search([
            ("source_model", "=", "sc.material.outbound"),
            ("source_id", "in", successful_issue_docs.ids),
            ("project_id", "=", project.id),
        ], order="id").ids),
    )
    shortage_error = issue(shortage, expected_failure=True)
    shortage.invalidate_recordset()
    after_failure = (
        available(central_location),
        available(site_location),
        tuple(ledger_model.search([
            ("source_model", "=", "sc.material.outbound"),
            ("source_id", "in", successful_issue_docs.ids),
            ("project_id", "=", project.id),
        ], order="id").ids),
    )
    if shortage.state != "approved" or shortage.stock_picking_id \
            or before_failure != after_failure or after_failure[:2] != (19.0, 11.0):
        raise RuntimeError("stock-shortage failure did not roll back cleanly")

    restore = document(
        "restore-central-to-site-4", "transfer", central_location.warehouse_id,
        central_location, 4, destination=(site, site_location),
    )
    if restore.state != "issued":
        issue(restore)
    final_stocks = (available(central_location), available(site_location))
    if final_stocks != (15.0, 15.0):
        raise RuntimeError(f"final stock quantities drifted: {final_stocks}")

    native_moves = (
        transfer | original | central_issue | returned | surplus | restore
    ).stock_picking_id.move_ids
    valued_moves = (original | central_issue | returned).stock_picking_id.move_ids
    valuation_layers = valued_moves.sudo().stock_valuation_layer_ids.filtered("quantity")
    if any(not move.sudo().stock_valuation_layer_ids.filtered("quantity") for move in valued_moves):
        raise RuntimeError("completed issue/return moves lack valuation layers")

    return {
        "database": env.cr.dbname,
        "user": {"id": int(user.id), "login": user.login, "xmlid": xmlid(user)},
        "project": {"id": int(project.id), "name": project.display_name},
        "product": {
            "id": int(product.id),
            "code": product.default_code,
            "standard_price": float(product.standard_price),
        },
        "central_location": {
            "id": int(central_location.id),
            "name": central_location.complete_name,
        },
        "site_warehouse": {"id": int(site.id), "name": site.name, "code": site.code},
        "site_location": {
            "id": int(site_location.id),
            "name": site_location.complete_name,
            "storage_state": site_location.sc_material_storage_state,
        },
        "documents": {
            "transfer_40": {"id": int(transfer.id), "name": transfer.name, "state": transfer.state},
            "site_issue_30": {"id": int(original.id), "name": original.name, "state": original.state},
            "central_issue_5": {"id": int(central_issue.id), "name": central_issue.name, "state": central_issue.state},
            "return_5": {"id": int(returned.id), "name": returned.name, "state": returned.state},
            "surplus_4": {"id": int(surplus.id), "name": surplus.name, "state": surplus.state},
            "shortage_12": {
                "id": int(shortage.id),
                "name": shortage.name,
                "state": shortage.state,
                "stock_picking_id": int(shortage.stock_picking_id.id),
                "rejection": shortage_error,
            },
            "restore_4": {"id": int(restore.id), "name": restore.name, "state": restore.state},
        },
        "stocks": {"central": final_stocks[0], "site": final_stocks[1]},
        "project_consumption": {
            "ledger_ids": costs.ids,
            "quantity": float(sum(costs.mapped("qty"))),
            "source_amount": float(sum(costs.mapped("source_amount"))),
            "return_reversal_amount": float(return_cost.source_amount),
            "original_issue_returned_qty": float(origin_line.returned_qty),
        },
        "native_traceability": {
            "original_picking_id": int(original_picking.id),
            "repeat_issue_picking_id": int(central_picking.id),
            "return_origin_move_id": int(return_move.origin_returned_move_id.id),
            "move_count": len(native_moves),
            "valuation_layer_count": len(valuation_layers),
            "valuation_value": float(sum(valuation_layers.mapped("value"))),
        },
        "date": fields.Date.context_today(user).isoformat(),
    }


try:
    result = execute()
    env.cr.commit()
except Exception:
    env.cr.rollback()
    raise

print(
    "MATERIAL_STOCK_1496_FLOW="
    + json.dumps(result, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
)
