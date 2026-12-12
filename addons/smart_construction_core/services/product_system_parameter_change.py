# -*- coding: utf-8 -*-
"""Write/read authority for backed product system parameters.

The controlled parameter catalog declares the company fields each parameter
may update. Publish and rollback use the same backing fields.
"""

from __future__ import annotations

from typing import Any


COST_LEDGER_SOURCE_FIELD_MAP = {
    "account_move": "sc_cost_from_account_move",
    "purchase_order": "sc_cost_from_purchase",
    "stock_move": "sc_cost_from_stock",
}

COMPANY_SELECTION_FIELD_MAP = {
    "default_payment_terms": "sc_default_payment_terms",
}

def read_parameter_value(env: Any, parameter_key: str):
    """Return the current value of a backed parameter, or None if not backed."""
    key = str(parameter_key or "").strip()
    company = env.company
    if key == "cost_ledger_source":
        enabled = {
            source: bool(getattr(company, field, False))
            for source, field in COST_LEDGER_SOURCE_FIELD_MAP.items()
        }
        selected = [source for source, value in enabled.items() if value]
        return selected[0] if len(selected) == 1 else "disabled"
    field = COMPANY_SELECTION_FIELD_MAP.get(key)
    if field and hasattr(company, field):
        return getattr(company, field)
    return None


def apply_parameter_value(env: Any, parameter_key: str, value: Any):
    """Apply a backed company parameter value and return the previous value."""
    key = str(parameter_key or "").strip()
    company = env.company
    previous = read_parameter_value(env, key)
    if key == "cost_ledger_source":
        writable = company.sudo() if callable(getattr(company, "sudo", None)) else company
        writable.write(
            {
                field: value == source
                for source, field in COST_LEDGER_SOURCE_FIELD_MAP.items()
            }
        )
        return previous
    field = COMPANY_SELECTION_FIELD_MAP.get(key)
    if field and hasattr(company, field):
        writable = company.sudo() if callable(getattr(company, "sudo", None)) else company
        writable.write({field: value})
        return previous
    raise ValueError("parameter %s has no company authority backing" % key)
