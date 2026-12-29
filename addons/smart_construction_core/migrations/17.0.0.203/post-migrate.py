"""Refresh stored native list labels without resubmitting documents."""

from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    for name, columns in (
        ("construction.contract", ("expense_execution_status_display",)),
        ("payment.request", ("document_status_display",)),
        ("sc.invoice.registration", ("document_status_display",)),
        ("sc.material.inbound", ("document_status",)),
        ("sc.payment.execution", ("partner_payment_status_display", "company_finance_status_display")),
        ("sc.financing.loan", ("financing_loan_status_display",)),
        ("sc.tax.deduction.registration", ("deduction_bill_status_display",)),
        ("tender.guarantee", ("deposit_status_display",)),
    ):
        model = env[name]
        last_id = 0
        while True:
            rows = model.search([
                ("id", ">", last_id), "|",
                ("validation_status", "in", ["waiting", "pending"]),
                ("state", "in", ["approved", "confirmed"]),
            ], order="id", limit=500)
            if not rows:
                break
            last_id = rows.ids[-1]
            for column in columns:
                changed = rows.filtered(lambda row: row._sc_approval_state_label()
                                        and row[column] != row._sc_approval_state_label())
                if changed:
                    env.add_to_compute(model._fields[column], changed)
                    changed._recompute_recordset([column])
            rows.flush_recordset()
            rows.invalidate_recordset()
