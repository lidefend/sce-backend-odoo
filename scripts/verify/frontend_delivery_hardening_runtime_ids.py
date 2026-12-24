"""Resolve stable FE-B06 browser targets without hard-coded database ids."""

import json
import os


def native_entry_scene_key(menu_xmlid):
    return "entry.%s" % str(menu_xmlid or "").strip()


def target(menu_xmlid, record_xmlid, *, declared_action_xmlid="", expect=None):
    menu = env.ref(menu_xmlid)
    action = menu.action
    action_xmlid = str(action.get_external_id().get(action.id, "") or "").strip()
    if declared_action_xmlid and action_xmlid != declared_action_xmlid:
        raise AssertionError(
            "declared action mismatch for %s: expected %s, resolved %s"
            % (menu_xmlid, declared_action_xmlid, action_xmlid or int(action.id))
        )
    record = env.ref(record_xmlid)
    record_identity = next(
        (
            str(value).strip()
            for field_name in ("name", "code", "number", "reference", "document_no", "contract_no", "project_code")
            if field_name in record._fields
            for value in (record[field_name],)
            if value
        ),
        str(record.display_name).strip(),
    )
    resolved = {
        "menu_id": int(menu.id),
        "menu_xmlid": menu_xmlid,
        "scene_key": native_entry_scene_key(menu_xmlid),
        "action_id": int(action.id),
        "action_xmlid": action_xmlid,
        "model": action.res_model,
        "record_id": int(record.id),
        "record_xmlid": record_xmlid,
        "record_identity": record_identity,
        "display_name": str(record.display_name),
    }
    # A lane that mutates real product state also declares the boundary it acts
    # on, so the browser probe can fail closed before its first write instead of
    # trusting whichever record the route happened to open.
    for key, value in (expect or {}).items():
        resolved[key] = value(record) if callable(value) else value
    return resolved


def wrapper_target(menu_xmlid, contract_xmlid, model, *, declared_action_xmlid=""):
    """Resolve a professional-contract wrapper (income/expense) by its delegated base contract.

    The income/expense wrapper records are created by the fixture and carry no
    stable XMLID; their stable identity is the delegated base construction.contract
    record. The resolved model is the wrapper action's res_model, and the record
    identity stays the base contract's platform number so a rebuild that renumbers
    the wrapper cannot leave the lane bound to a stale wrapper id.
    """
    menu = env.ref(menu_xmlid)
    action = menu.action
    action_xmlid = str(action.get_external_id().get(action.id, "") or "").strip()
    if declared_action_xmlid and action_xmlid != declared_action_xmlid:
        raise AssertionError(
            "declared action mismatch for %s: expected %s, resolved %s"
            % (menu_xmlid, declared_action_xmlid, action_xmlid or int(action.id))
        )
    if action.res_model != model:
        raise AssertionError(
            "wrapper model mismatch for %s: expected %s, resolved %s"
            % (menu_xmlid, model, action.res_model)
        )
    base = env.ref(contract_xmlid)
    wrapper = env[model].sudo().search([("contract_id", "=", base.id)], limit=1)
    if not wrapper:
        raise AssertionError("%s wrapper missing for %s" % (model, contract_xmlid))
    expected_type = "out" if model.endswith(".income") else "in"
    if base.type != expected_type:
        raise AssertionError(
            "contract direction mismatch for %s: %s must be type %s"
            % (contract_xmlid, base.name, expected_type)
        )
    return {
        "menu_id": int(menu.id),
        "menu_xmlid": menu_xmlid,
        "scene_key": native_entry_scene_key(menu_xmlid),
        "action_id": int(action.id),
        "action_xmlid": action_xmlid,
        "model": action.res_model,
        "record_id": int(wrapper.id),
        "record_xmlid": contract_xmlid,
        "record_identity": str(base.name or "").strip(),
        "display_name": str(base.display_name),
    }


# Browser matrix targets must be the *released* navigation entry of the role that
# owns the surface; the publication projection removes legacy menus, and a route
# missing from a role's released navigation is denied with NAVIGATION_AUTHORITY_DENIED.
# Every binding below therefore names its declared menu/action pair, and the resolver
# fails closed when the resolved pair differs from the declaration.
PROJECT_MENU_XMLID = "smart_construction_core.menu_sc_project_project"
PROJECT_ACTION_XMLID = "smart_construction_core.action_sc_project_list"
CONTRACT_MENU_XMLID = "smart_construction_core.menu_sc_p1_daily_contract"
CONTRACT_ACTION_XMLID = "smart_construction_core.action_sc_general_contract"
# construction.contract (项目合同) is a distinct model from sc.general.contract
# (综合合同); both are "contracts" in the business domain but they expose
# different forms/actions, so each gets its own resolved target.
INCOME_CONTRACT_MENU_XMLID = "smart_construction_core.menu_sc_p1_income_contract"
INCOME_CONTRACT_ACTION_XMLID = "smart_construction_core.action_construction_contract_income"
EXPENSE_CONTRACT_MENU_XMLID = "smart_construction_core.menu_sc_p1_expense_contract"
EXPENSE_CONTRACT_ACTION_XMLID = "smart_construction_core.action_construction_contract_expense"
SETTLEMENT_MENU_XMLID = "smart_construction_core.menu_sc_p1_expense_settlement"
SETTLEMENT_ACTION_XMLID = "smart_construction_core.action_sc_settlement_order_expense"
PAYMENT_REQUEST_MENU_XMLID = "smart_construction_core.menu_sc_user_payment_apply"
PAYMENT_REQUEST_ACTION_XMLID = "smart_construction_core.action_payment_request_user_payment_apply"
PAYMENT_EXECUTION_MENU_XMLID = "smart_construction_core.menu_sc_payment_execution"
PAYMENT_EXECUTION_ACTION_XMLID = "smart_construction_core.action_sc_payment_execution_actual_outflow"
LIFECYCLE_MENU_XMLID = "smart_construction_core.menu_sc_product_project_lifecycle_v1"
LIFECYCLE_ACTION_XMLID = "smart_construction_core.action_sc_product_project_lifecycle_v1"
LIFECYCLE_RECORD_XMLID = "smart_construction_acceptance_fixture.fe_project_lifecycle"
LIFECYCLE_COMPANY_XMLID = "smart_construction_acceptance_fixture.fe_company_a"

# pm's released project surface is the single 项目台账 record entry
# (menu_sc_project_project / action_sc_project_list). The duplicate
# 项目信息编辑 entry was retired and its master-data composition was carried
# into that entry's record form.
def resolve_targets(authority):
    if authority == "daily_demo":
        project = env.ref("smart_construction_demo.sc_demo_project_001")
        if (project._name != "project.project" or project.project_code != "DEMO-PJ-001"
                or project.company_id != env.ref("base.main_company")):
            raise AssertionError("Declared Demo project identity differs")
        return {
            "project": target(PROJECT_MENU_XMLID, "smart_construction_demo.sc_demo_project_001",
                declared_action_xmlid=PROJECT_ACTION_XMLID,
                expect={"company_id": lambda record: int(record.company_id.id)}),
            "companies": {"a": int(project.company_id.id)},
        }
    if authority != "fixture":
        raise AssertionError("Unknown acceptance record authority")
    payload = {
        "project": target(
            PROJECT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_project_a",
            declared_action_xmlid=PROJECT_ACTION_XMLID,
        ),
        "contract": target(
            CONTRACT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_general_contract_a",
            declared_action_xmlid=CONTRACT_ACTION_XMLID,
        ),
        "general_contract_expense": target(
            CONTRACT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_general_contract_b",
            declared_action_xmlid=CONTRACT_ACTION_XMLID,
        ),
        "construction_contract_income": wrapper_target(
            INCOME_CONTRACT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_pfl035_income_contract",
            "construction.contract.income",
            declared_action_xmlid=INCOME_CONTRACT_ACTION_XMLID,
        ),
        "construction_contract_expense": wrapper_target(
            EXPENSE_CONTRACT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_contract_a",
            "construction.contract.expense",
            declared_action_xmlid=EXPENSE_CONTRACT_ACTION_XMLID,
        ),
        "general_contract_carrier": target(
            CONTRACT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_general_contract_carrier",
            declared_action_xmlid=CONTRACT_ACTION_XMLID,
            expect={
                "company_id": lambda record: int(record.company_id.id),
                "company_xmlid": "smart_construction_acceptance_fixture.fe_company_a",
                "declared_start_state": {"state": "draft"},
            },
        ),
        "settlement": target(
            SETTLEMENT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_settlement_a",
            declared_action_xmlid=SETTLEMENT_ACTION_XMLID,
        ),
        "payment_request": target(
            PAYMENT_REQUEST_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a",
            declared_action_xmlid=PAYMENT_REQUEST_ACTION_XMLID,
        ),
        "payment_request_company_b": target(
            PAYMENT_REQUEST_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_request_c_001",
            declared_action_xmlid=PAYMENT_REQUEST_ACTION_XMLID,
        ),
        "payment_execution": target(
            PAYMENT_EXECUTION_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_execution_a",
            declared_action_xmlid=PAYMENT_EXECUTION_ACTION_XMLID,
        ),
        "journey_request": target(
            PAYMENT_REQUEST_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_delivery_hardening_payment_request_a",
            declared_action_xmlid=PAYMENT_REQUEST_ACTION_XMLID,
        ),
        "work_settlement": target(
            SETTLEMENT_MENU_XMLID,
            "smart_construction_acceptance_fixture.fe_b05_work_settlement_a",
            declared_action_xmlid=SETTLEMENT_ACTION_XMLID,
        ),
        "lifecycle_project": target(
            LIFECYCLE_MENU_XMLID,
            LIFECYCLE_RECORD_XMLID,
            declared_action_xmlid=LIFECYCLE_ACTION_XMLID,
            expect={
                "record_code": lambda record: str(record.code or "").strip(),
                "company_id": lambda record: int(record.company_id.id),
                "company_xmlid": LIFECYCLE_COMPANY_XMLID,
                "declared_start_state": {"lifecycle_state": "draft", "sc_approval_state": "draft"},
            },
        ),
    }
    approval_xmlid = "smart_construction_acceptance_fixture.fe_journey_payment_request_approval_a"
    approval = env.ref(approval_xmlid)
    reviewer = env.ref("smart_construction_acceptance_fixture.fe_user_finance_reviewer")
    review = approval.review_ids.filtered(
        lambda row: reviewer in row.reviewer_ids and row.status in ("waiting", "pending")
    )
    if len(review) == 1:
        payload["payment_approval"] = {
            **target(PAYMENT_REQUEST_MENU_XMLID, approval_xmlid, declared_action_xmlid=PAYMENT_REQUEST_ACTION_XMLID),
            "reviewer_login": reviewer.login,
            "reviewer_id": int(reviewer.id),
            "review_id": int(review.id),
        }
    payload["companies"] = {
        "a": int(env.ref("smart_construction_acceptance_fixture.fe_company_a").id),
        "b": int(env.ref("smart_construction_acceptance_fixture.fe_company_b").id),
    }
    return payload

def seed_native_payment_create(targets):
    """Only the isolated browser-journey shell may change its published fixture Action."""
    from ast import literal_eval

    if (env.cr.dbname != "sc_frontend_acceptance" or os.environ.get("SC_ENVIRONMENT") != "acceptance"
            or os.environ.get("SC_ACCEPTANCE_NATIVE_PAYMENT_FIXTURE_AUTHORIZED") != "1"):
        raise AssertionError("Native payment fixture requires its isolated acceptance database")
    action = env.ref(PAYMENT_REQUEST_ACTION_XMLID)
    contract = env.ref("smart_construction_acceptance_fixture.fe_contract_a")
    project = env.ref("smart_construction_acceptance_fixture.fe_project_a")
    if contract.type != "in" or contract.project_id != project or not contract.partner_id:
        raise AssertionError("Native payment fixture contract identity does not match the expense project")
    context = literal_eval(action.context or "{}")
    if not isinstance(context, dict) or context.get("default_type") != "pay":
        raise AssertionError("Native payment fixture action has a different direction")
    fixture_rows = [("NR08-A", 10, 20), ("NR08-B", 20, 30)]
    action.write({"context": repr({
        **context,
        "default_project_id": project.id,
        "default_partner_id": contract.partner_id.id,
        "default_outflow_line_ids": [
            (0, 0, {"source_document_no": label, "sequence": sequence, "contract_id": contract.id,
                    "amount": 100, "current_pay_amount": amount})
            for label, sequence, amount in fixture_rows
        ],
    })})
    env.cr.commit()
    targets["native_payment_create"] = {"contract_id": contract.id, "project_id": project.id,
                                        "company_id": project.company_id.id}


payload = resolve_targets(os.environ.get("SC_ACCEPTANCE_RECORD_AUTHORITY", "fixture"))
if (os.environ.get("SC_ACCEPTANCE_NATIVE_PAYMENT_CREATE") == "1"
        and os.environ.get("SC_ACCEPTANCE_NATIVE_PAYMENT_PILOT_OFF") != "1"):
    seed_native_payment_create(payload)
print("FRONTEND_DELIVERY_HARDENING_TARGETS_JSON=" + json.dumps(payload, ensure_ascii=True, separators=(",", ":")))
