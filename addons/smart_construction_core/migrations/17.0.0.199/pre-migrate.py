# -*- coding: utf-8 -*-
"""Allow the product-owned Business Scenarios target to be updated once.

Product menu XMLIDs are protected with ``noupdate`` after installation so
operator-managed menu structure survives upgrades. This release corrects the
target of the published Business Scenarios menu, so that one XMLID must be
allowed to load its reviewed native declaration before the protection is
reapplied at the end of the module load.
"""


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        UPDATE ir_model_data
           SET noupdate = false
         WHERE module = 'smart_construction_core'
           AND name = 'menu_sc_product_scenario_business_config'
           AND model = 'ir.ui.menu'
           AND noupdate = true
        """
    )
