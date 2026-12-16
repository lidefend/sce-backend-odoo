"""Run the prototype against the disposable frontend acceptance database."""

import json
from pathlib import Path
import traceback

from odoo import api



def main(shell, capture):
    if shell.cr.dbname != "sc_frontend_acceptance":
        raise ValueError("expected the disposable frontend acceptance database")
    payment = shell.ref("smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a")
    finance = shell["res.users"].search([("login", "=", "fixture_role_finance")])
    finance.ensure_one()
    company = finance.company_id
    allowed = finance._sc_authorized_company_ids()
    if company != payment.company_id or company.id not in allowed:
        raise ValueError("payment fixture and authenticated finance company differ")
    ordered_companies = [company.id, *(company_id for company_id in allowed if company_id != company.id)]
    actor = api.Environment(shell.cr, finance.id, {"allowed_company_ids": ordered_companies, "lang": "zh_CN"})
    result = compare_payment_initialization(actor, capture["create"], capture["onchange"],
                                            capture["defaults"], capture["default_record"], capture["onchange_response"])
    result["changed_fields"] = capture["onchange"].get("changed_fields")
    result["authorized_company_count"] = len(ordered_companies)
    return result


if "env" in globals():
    try:
        report = main(env, PAYMENT_BROWSER_CAPTURE)
    except Exception as error:
        origin = traceback.extract_tb(error.__traceback__)[-1]
        report = {
            "result": "ERROR",
            "error_type": type(error).__name__,
            "origin": {"file": Path(origin.filename).name, "function": origin.name, "line": origin.lineno},
        }
    finally:
        env.cr.rollback()
    print("PAYMENT_CREATE_INIT_PROTOTYPE_JSON=" + json.dumps(report, sort_keys=True))
