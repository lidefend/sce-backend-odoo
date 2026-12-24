"""Shape consumed by the Odoo 17 native tax totals widget."""
import math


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
    for subtotal in subtotals:
        if not isinstance(subtotal, dict) or not isinstance(subtotal.get("name"), str):
            return False
        entries = groups.get(subtotal["name"])
        if not isinstance(subtotal.get("formatted_amount"), str) or not isinstance(entries, list):
            return False
        if not all(_valid_group(entry) for entry in entries):
            return False
    return True


def _valid_group(group):
    if not isinstance(group, dict):
        return False
    amount = group.get("tax_group_amount")
    return (
        type(group.get("tax_group_id")) is int
        and type(amount) in (int, float) and math.isfinite(amount)
        and all(isinstance(group.get(key), str) for key in (
            "tax_group_name", "formatted_tax_group_amount", "formatted_tax_group_base_amount",
        ))
    )
