# -*- coding: utf-8 -*-
"""Restore shared ownership for the 15 shipped default approval policies."""


PRODUCT_DEFAULT_POLICY_XMLIDS = (
    "approval_policy_project_contract",
    "approval_policy_general_contract",
    "approval_policy_material_plan",
    "approval_policy_material_outbound",
    "approval_policy_purchase_order",
    "approval_policy_settlement_order",
    "approval_policy_payment_request",
    "approval_policy_expense_claim",
    "approval_policy_receipt_income",
    "approval_policy_payment_execution",
    "approval_policy_invoice_registration",
    "approval_policy_financing_loan",
    "approval_policy_self_funding_registration",
    "approval_policy_treasury_reconciliation",
    "approval_policy_settlement_adjustment",
)


def migrate(cr, version):
    """Move only shipped product-default records back to shared ownership.

    Odoo assigned these ``noupdate`` records to the bootstrap company on old
    installations because the seed did not declare ``company_id``.  The exact
    XMLID set is the product ownership boundary: enterprise-created policies
    and every approval step remain untouched.  The later XML-owned tier sync
    refreshes derived definitions after this ownership repair.
    """
    if not version:
        return
    cr.execute(
        """
        UPDATE sc_approval_policy AS policy
           SET company_id = NULL
          FROM ir_model_data AS identity
         WHERE identity.module = 'smart_construction_core'
           AND identity.model = 'sc.approval.policy'
           AND identity.name = ANY(%s)
           AND identity.res_id = policy.id
           AND policy.company_id IS NOT NULL
        """,
        (list(PRODUCT_DEFAULT_POLICY_XMLIDS),),
    )
