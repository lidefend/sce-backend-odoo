"""Activate the authorized WH/Stock project-material storage through product actions."""

from odoo.exceptions import ValidationError


def xmlid(record):
    return record.get_external_id().get(record.id, "")


user = env["res.users"].sudo().search(
    [("login", "=", "demo_full"), ("active", "=", True)]
)
if len(user) != 1:
    raise RuntimeError("governed demo_full principal is not unique")
if not user.has_group("smart_construction_core.group_sc_cap_material_manager"):
    raise RuntimeError("demo_full lacks material-manager authority")
if not user.has_group("stock.group_stock_manager"):
    raise RuntimeError("demo_full lacks stock-manager authority")

location = env["stock.location"].sudo().browse(8)
if not location.exists():
    raise RuntimeError("authorized stock location 8 does not exist")
if (
    str(location.complete_name or "") != "WH/库存"
    or location.usage != "internal"
    or not location.warehouse_id
    or location.sc_consumption_project_id
):
    raise RuntimeError("authorized stock location identity drifted")

order = env["purchase.order"].sudo().search([("name", "=", "P00020")])
if len(order) != 1:
    raise RuntimeError("preserved purchase order P00020 is not unique")
product_lines = order.order_line.filtered(
    lambda line: (line.product_id.default_code or "") == "UAT57163491"
)
if len(product_lines) != 1:
    raise RuntimeError("preserved UAT57163491 purchase line is not unique")
product = product_lines.ensure_one().product_id
project = order.project_id
if not project or project.company_id != location.company_id:
    raise RuntimeError("preserved purchase project differs from authorized location")

quant_model = env["stock.quant"]
quants = quant_model.sudo().search([
    ("product_id", "=", product.id),
    ("location_id", "=", location.id),
    "|",
    ("quantity", "!=", 0),
    ("reserved_quantity", "!=", 0),
])
if quants.filtered("reserved_quantity"):
    raise RuntimeError("authorized location has reserved stock")
native_quantity = sum(float(quant.quantity) for quant in quants)
if native_quantity != 60.0:
    raise RuntimeError(f"authorized location quantity drifted: {native_quantity}")

operating_location = (
    location
    .with_user(user)
    .with_company(user.company_id)
    .with_context(allowed_company_ids=user.company_ids.ids)
)
if location.sc_material_storage_state == "ordinary":
    operating_location.action_sc_prepare_material_storage()
    env.cr.commit()
elif location.sc_material_storage_state != "pending":
    raise RuntimeError(
        f"unexpected initial storage state: {location.sc_material_storage_state}"
    )
if location.sc_material_storage_state != "pending":
    raise RuntimeError("storage preparation did not persist pending state")

try:
    operating_location.action_sc_activate_material_storage()
    env.cr.commit()
except ValidationError as exc:
    env.cr.rollback()
    raise RuntimeError(f"protected storage activation rejected: {exc}") from exc

location.invalidate_recordset()
quants.invalidate_recordset()
if location.sc_material_storage_state != "protected":
    raise RuntimeError("storage activation did not persist protected state")
post_quants = quant_model.sudo().search([
    ("product_id", "=", product.id),
    ("location_id", "=", location.id),
    "|",
    ("quantity", "!=", 0),
    ("reserved_quantity", "!=", 0),
])
post_quantity = sum(float(quant.quantity) for quant in post_quants)
if post_quantity != native_quantity or post_quants.filtered("reserved_quantity"):
    raise RuntimeError("storage activation changed protected native quantity")
buckets, blocked = quant_model._sc_project_material_buckets(
    project, location, [product.id]
)
admitted = sum(
    float(quantity)
    for bucket, quantity in buckets.items()
    if bucket[0] == product.id and quantity > 0
)
if admitted != 60.0:
    raise RuntimeError(f"protected storage admitted quantity drifted: {admitted}")

print(
    "MATERIAL_STOCK_1496_ACTIVATION="
    + str({
        "database": env.cr.dbname,
        "user": user.login,
        "user_xmlid": xmlid(user),
        "location_id": int(location.id),
        "location": location.complete_name,
        "storage_state": location.sc_material_storage_state,
        "warehouse_id": int(location.warehouse_id.id),
        "product_id": int(product.id),
        "product_code": product.default_code,
        "native_quantity": post_quantity,
        "admitted_quantity": admitted,
        "blocked_bucket_count": len(blocked),
    })
)
