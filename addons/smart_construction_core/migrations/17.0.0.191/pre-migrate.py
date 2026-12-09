# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Refresh identity declarations before default-role import runs."""
    del version
    env = api.Environment(cr, SUPERUSER_ID, {})
    result = env["sc.product.policy"].sudo().migrate_identity_declarations_from_contract()
    env.registry.clear_cache()
    return result
