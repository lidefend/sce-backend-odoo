"""Shape consumed by the Odoo 17 native tax totals widget."""
MAX_SAFE_TAX_GROUP_ID = 2**53 - 1


def valid_native_tax_totals(value):
    if value is None or value is False:
        return True
    if not isinstance(value, dict):
        return False
    subtotals = value.get("subtotals")
    groups = value.get("groups_by_subtotal")
    if not isinstance(subtotals, list) or not isinstance(groups, dict):
        return False
    if not all(isinstance(value.get(key), str) for key in (
        "formatted_amount_untaxed", "formatted_amount_total",
    )):
        return False
    if not all(key not in value or _finite_amount(value[key]) for key in (
        "amount_untaxed", "amount_total", "rounding_amount", "amount_total_rounded",
    )):
        return False
    if not all(key not in value or type(value[key]) is bool for key in (
        "display_tax_base", "display_rounding",
    )):
        return False
    if "formatted_rounding_amount" in value and not isinstance(value["formatted_rounding_amount"], str):
        return False
    subtotal_names = set()
    group_ids = set()
    for subtotal in subtotals:
        if not isinstance(subtotal, dict) or not isinstance(subtotal.get("name"), str):
            return False
        name = subtotal["name"]
        entries = groups.get(name)
        if (not name or name in subtotal_names or not isinstance(subtotal.get("formatted_amount"), str)
                or not isinstance(entries, list) or "amount" in subtotal and not _finite_amount(subtotal["amount"])):
            return False
        subtotal_names.add(name)
        for entry in entries:
            if not _valid_group(entry) or entry["tax_group_id"] in group_ids:
                return False
            group_ids.add(entry["tax_group_id"])
    return subtotal_names == groups.keys()


def _finite_amount(amount):
    return type(amount) in (int, float) and -float("inf") < amount < float("inf")


def _valid_group(group):
    if not isinstance(group, dict):
        return False
    group_id = group.get("tax_group_id")
    return (
        type(group_id) is int and 0 < group_id <= MAX_SAFE_TAX_GROUP_ID
        and _finite_amount(group.get("tax_group_amount"))
        and ("tax_group_base_amount" not in group or _finite_amount(group["tax_group_base_amount"]))
        and ("hide_base_amount" not in group or type(group["hide_base_amount"]) is bool)
        and all(isinstance(group.get(key), str) for key in (
            "tax_group_name", "formatted_tax_group_amount", "formatted_tax_group_base_amount",
        ))
    )


def validate_native_tax_total_inputs(model, values):
    fields = getattr(model, "_fields", {})
    for name, value in values.items():
        field = fields.get(name)
        # Odoo's writable computed Binary field owns this native inverse.
        if (getattr(field, "type", None) == "binary" and getattr(field, "inverse", None) == "_inverse_tax_totals"
                and not valid_native_tax_totals(value)):
            from odoo.exceptions import ValidationError

            raise ValidationError("原生税额汇总包含无效金额或税组，请重新加载后再试。")
