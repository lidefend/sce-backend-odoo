# -*- coding: utf-8 -*-
import json
from pathlib import Path


def migrate(cr, version):
    """Refresh identity declarations before default-role import runs.

    Odoo runs pre-migrations before the current model registry is available, so
    this entry is deliberately self-contained and writes the existing JSONB
    columns directly.
    """
    del version
    contract_path = (
        Path(__file__).resolve().parents[2]
        / "data"
        / "formal_business_product_menu_policy_v1.json"
    )
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    role_catalog = contract.get("role_catalog")
    if not isinstance(role_catalog, dict) or not role_catalog.get("default_roles"):
        raise RuntimeError("PRODUCT_IDENTITY_ROLE_CATALOG_MISSING")
    surfaces = {
        str(product.get("product_key") or "").strip(): product.get("role_surface")
        for product in contract.get("products") or []
        if isinstance(product, dict) and str(product.get("product_key") or "").strip()
    }
    result = {}
    for product_key in ("construction.standard", "construction.preview"):
        role_surface = surfaces.get(product_key)
        if not isinstance(role_surface, dict) or not role_surface.get("roles"):
            raise RuntimeError("PRODUCT_IDENTITY_ROLE_SURFACE_MISSING: %s" % product_key)
        cr.execute(
            """
            UPDATE sc_product_policy
               SET role_catalog = %s::jsonb,
                   role_surface = %s::jsonb,
                   write_date = NOW()
             WHERE product_key = %s
            """,
            (
                json.dumps(role_catalog, ensure_ascii=False, sort_keys=True),
                json.dumps(role_surface, ensure_ascii=False, sort_keys=True),
                product_key,
            ),
        )
        if cr.rowcount != 1:
            raise RuntimeError("PRODUCT_POLICY_IDENTITY_TARGET_INVALID: %s" % product_key)
        result[product_key] = {
            "role_count": len(role_catalog["default_roles"]),
            "role_surface_count": len(role_surface["roles"]),
        }
    return result
