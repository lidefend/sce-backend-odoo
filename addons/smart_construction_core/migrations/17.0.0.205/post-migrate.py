# -*- coding: utf-8 -*-
"""Separate shipped business-baseline rows from enterprise extensions."""


PRODUCT_CONFIG_XMLIDS = {
    "sc.dictionary": (
        "seed_dict_contract_type_out",
        "seed_dict_contract_type_in",
        "seed_dict_contract_category_build",
        "seed_dict_contract_category_material",
        "seed_dict_contract_category_labor",
        "seed_dict_contract_category_machine",
        "seed_dict_contract_category_rent",
        "seed_dict_contract_category_sub",
        "seed_dict_contract_category_service",
        "seed_dict_contract_category_other",
        "seed_dict_doc_type_drawing",
        "seed_dict_doc_type_technical",
        "seed_dict_doc_type_quality",
        "seed_dict_doc_type_safety",
        "seed_dict_doc_subtype_scheme",
        "seed_dict_doc_subtype_disclosure",
        "seed_dict_doc_subtype_inspection",
        "seed_dict_doc_subtype_acceptance",
        "dict_expense_contract_category_material",
        "dict_expense_contract_category_labor",
        "dict_expense_contract_category_machine",
        "dict_expense_contract_category_rental",
        "dict_expense_contract_category_subcontract",
        "dict_expense_contract_category_other",
        "dict_settlement_stage_plan",
        "dict_settlement_stage_declared",
        "dict_settlement_stage_preliminary",
        "dict_settlement_stage_first_review",
        "dict_settlement_stage_second_review",
        "dict_settlement_stage_final",
        "dict_settlement_stage_spot_check",
        "dict_project_type_build",
        "dict_project_type_municipal",
        "dict_project_type_road",
        "dict_project_type_water",
        "dict_project_type_power",
        "dict_project_type_mep",
        "dict_project_type_fitout",
        "dict_project_type_landscape",
        "dict_project_type_other",
        "dict_project_category_direct",
        "dict_project_category_joint",
    ),
    "project.cost.code": (
        "cost_code_lab",
        "cost_code_lab_own",
        "cost_code_lab_casual",
        "cost_code_mat",
        "cost_code_mat_steel",
        "cost_code_mat_concrete",
        "cost_code_mat_aggregate",
        "cost_code_mat_installation",
        "cost_code_mat_finish",
        "cost_code_mach",
        "cost_code_mach_shift",
        "cost_code_mach_rental",
        "cost_code_mach_fuel",
        "cost_code_sub",
        "cost_code_sub_professional",
        "cost_code_sub_labor",
        "cost_code_oh",
        "cost_code_oh_salary",
        "cost_code_oh_office",
        "cost_code_oh_logistics",
        "cost_code_meas",
        "cost_code_meas_temporary",
        "cost_code_meas_safety",
        "cost_code_meas_scaffold",
        "cost_code_tax",
        "cost_code_tax_project",
        "cost_code_oth",
        "cost_code_oth_testing",
        "cost_code_oth_confirmed",
    ),
    "sc.project.stage.requirement.item": (
        "sc_stage_req_draft_owner",
        "sc_stage_req_draft_location",
        "sc_stage_req_draft_manager",
        "sc_stage_req_progress_tasks",
        "sc_stage_req_progress_cost",
        "sc_stage_req_progress_contract",
    ),
}

PRODUCT_SEQUENCE_XMLIDS = (
    "seq_sc_tax_certificate_registration",
    "seq_sc_project_document",
    "seq_project_code",
    "seq_construction_contract",
    "seq_construction_contract_income",
    "seq_construction_contract_expense",
    "seq_project_settlement",
    "seq_sc_settlement_order",
    "seq_sc_settlement_adjustment",
    "seq_sc_expense_claim",
    "seq_sc_treasury_reconciliation",
    "seq_sc_fund_account_operation",
    "seq_sc_receipt_income",
    "seq_sc_payment_execution",
    "seq_sc_invoice_registration",
    "seq_sc_output_invoice_adjustment",
    "seq_sc_tax_deduction_registration",
    "seq_sc_financing_loan",
    "seq_sc_self_funding_registration",
    "seq_sc_general_contract",
    "seq_sc_general_contract_no",
    "seq_sc_material_rental_plan",
    "seq_sc_material_rental_order",
    "seq_sc_material_rental_settlement",
    "seq_sc_construction_diary",
    "seq_sc_business_fact",
    "seq_sc_treasury_ledger",
    "seq_payment_request",
    "seq_project_material_plan",
    "seq_sc_material_acceptance",
    "seq_sc_material_purchase_request",
    "seq_sc_material_rfq",
    "seq_sc_material_settlement",
    "seq_sc_attendance_checkin",
    "seq_sc_labor_usage",
    "seq_sc_labor_request",
    "seq_sc_labor_plan",
    "seq_sc_labor_settlement",
    "seq_sc_labor_price",
    "seq_sc_equipment_plan",
    "seq_sc_equipment_request",
    "seq_sc_equipment_usage",
    "seq_sc_equipment_settlement",
    "seq_sc_equipment_price",
    "seq_sc_subcontract_plan",
    "seq_sc_subcontract_request",
    "seq_sc_subcontract_register",
    "seq_sc_subcontract_settlement",
    "seq_sc_subcontract_price",
    "seq_sc_material_inbound",
    "seq_sc_material_outbound",
    "seq_sc_material_supplier_return",
    "seq_sc_tax_filing",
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
    cr.execute(
        "DROP INDEX IF EXISTS sc_dictionary_code_type_scope_uniq"
    )
    for model_name, xmlids in PRODUCT_CONFIG_XMLIDS.items():
        table = model_name.replace(".", "_")
        cr.execute(
            f"""
            UPDATE {table} AS policy
               SET is_product_default = TRUE
              FROM ir_model_data AS identity
             WHERE identity.module = 'smart_construction_core'
               AND identity.model = %s
               AND identity.name = ANY(%s)
               AND identity.res_id = policy.id
            """,
            (model_name, list(xmlids)),
        )
    cr.execute(
        """
        UPDATE sc_dictionary AS dictionary
           SET company_id = company.id
          FROM res_company AS company
         WHERE dictionary.is_product_default IS NOT TRUE
           AND dictionary.scope_type = 'company'
           AND dictionary.company_id IS NULL
           AND dictionary.scope_ref ~ '^[0-9]+$'
           AND company.id = CAST(dictionary.scope_ref AS INTEGER)
        """
    )
    cr.execute(
        """
        WITH unique_role_owner AS (
            SELECT dictionary.id AS dictionary_id,
                   MIN(role.company_id) AS company_id
              FROM sc_dictionary AS dictionary
              JOIN sc_business_role AS role
                ON role.code = dictionary.scope_ref
             WHERE dictionary.is_product_default IS NOT TRUE
               AND dictionary.scope_type = 'role'
               AND dictionary.company_id IS NULL
             GROUP BY dictionary.id
            HAVING COUNT(DISTINCT role.company_id) = 1
        )
        UPDATE sc_dictionary AS dictionary
           SET company_id = unique_role_owner.company_id
          FROM unique_role_owner
         WHERE unique_role_owner.dictionary_id = dictionary.id
        """
    )
    cr.execute(
        """
        UPDATE sc_dictionary AS dictionary
           SET company_id = creator.company_id
          FROM res_users AS creator
         WHERE dictionary.is_product_default IS NOT TRUE
           AND dictionary.scope_type = 'role'
           AND dictionary.company_id IS NULL
           AND dictionary.create_uid = creator.id
           AND EXISTS (
               SELECT 1
                 FROM sc_business_role AS role
                WHERE role.company_id = creator.company_id
                  AND role.code = dictionary.scope_ref
           )
        """
    )
    cr.execute(
        """
        UPDATE ir_model_data
           SET noupdate = TRUE
         WHERE module = 'smart_construction_core'
           AND model = 'ir.sequence'
           AND name = ANY(%s)
        """,
        (list(PRODUCT_SEQUENCE_XMLIDS),),
    )
