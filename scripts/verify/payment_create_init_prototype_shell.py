"""Run the prototype against the disposable frontend acceptance database."""

import json

from odoo import api



def main(shell, capture):
    if shell.cr.dbname != "sc_frontend_acceptance":
        raise ValueError("expected the disposable frontend acceptance database")
    payment = shell.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
    finance = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    finance.ensure_one()
    actor = api.Environment(shell.cr, finance.id,
                            {"allowed_company_ids": [payment.company_id.id], "lang": "zh_CN"})
    result = compare_payment_initialization(actor, capture["create"], capture["onchange"],
                                            capture["defaults"], capture["default_record"])
    result["changed_fields"] = capture["onchange"].get("changed_fields")
    return result


if "env" in globals():
    try:
        report = main(env, PAYMENT_BROWSER_CAPTURE)
    except Exception as error:
        report = {"result": "ERROR", "error_type": type(error).__name__}
    finally:
        env.cr.rollback()
    print("PAYMENT_CREATE_INIT_PROTOTYPE_JSON=" + json.dumps(report, sort_keys=True))
