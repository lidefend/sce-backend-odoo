"""Build project-origin stock through the same native receipt as the product."""


def protected_material_storage(env, warehouse):
    return env["stock.location"].create({
        "name": "项目材料货位", "location_id": warehouse.lot_stock_id.id,
        "usage": "internal", "company_id": warehouse.company_id.id,
        "sc_material_storage_state": "protected",
    })


def receive_project_material(
    env, project, warehouse, product, quantity, *, supplier=None, warehouse_user=None, lot=None, location=None,
):
    partner = supplier or env["res.partner"].create({"name": f"材料验收供应商 {product.id}"})
    order = env["purchase.order"].create({
        "company_id": project.company_id.id,
        "project_id": project.id,
        "partner_id": partner.id,
        "picking_type_id": warehouse.in_type_id.id,
        "order_line": [(0, 0, {
            "name": product.name,
            "project_id": project.id,
            "product_id": product.id,
            "product_qty": quantity,
            "product_uom": product.uom_id.id,
            "price_unit": product.standard_price,
        })],
    })
    order.button_confirm()
    location = location or warehouse.lot_stock_id
    if location != warehouse.lot_stock_id:
        pickings = order.picking_ids
        pickings.location_dest_id = location
        pickings.move_ids.location_dest_id = location
        pickings.move_ids.move_line_ids.location_dest_id = location
    if warehouse_user:
        env = env(user=warehouse_user.id)
    acceptance = env["sc.material.acceptance"].create({"purchase_order_id": order.id})
    acceptance.line_ids.write({
        "received_qty": quantity, "accepted_qty": quantity, "result": "accepted",
    })
    acceptance.action_submit()
    acceptance.action_accept()
    inbound = env["sc.material.inbound"].create({
        "acceptance_id": acceptance.id,
        "receipt_route": "warehouse",
        "warehouse_id": warehouse.id,
        "dest_location_id": location.id,
    })
    inbound.action_load_acceptance_lines()
    inbound.action_submit()
    inbound.action_open_purchase_receipt()
    if lot:
        inbound.stock_picking_id.move_ids.move_line_ids.lot_id = lot
    inbound.stock_picking_id.action_sc_validate_material_receipt()
    inbound.action_receive()
    return inbound
