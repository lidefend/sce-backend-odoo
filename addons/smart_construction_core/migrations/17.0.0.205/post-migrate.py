# -*- coding: utf-8 -*-
"""Separate shipped business-baseline rows from enterprise extensions."""


PRODUCT_CONFIG_MODELS = (
    "sc.dictionary",
    "project.cost.code",
    "sc.project.stage.requirement.item",
)


def migrate(cr, version):
    if not version:
        return
    cr.execute(
        """
        ALTER TABLE sc_dictionary
        DROP CONSTRAINT IF EXISTS sc_dict_code_type_uniq
        """
    )
    for model_name in PRODUCT_CONFIG_MODELS:
        table = model_name.replace(".", "_")
        cr.execute(
            f"""
            UPDATE {table} AS policy
               SET is_product_default = TRUE
              FROM ir_model_data AS identity
             WHERE identity.module = 'smart_construction_core'
               AND identity.model = %s
               AND identity.res_id = policy.id
            """,
            (model_name,),
        )
    cr.execute(
        """
        UPDATE ir_model_data
           SET noupdate = TRUE
         WHERE module = 'smart_construction_core'
           AND model = 'ir.sequence'
        """
    )
