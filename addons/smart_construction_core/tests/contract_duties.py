"""Installed P1 contract duty checks, rolled back by the product fact carrier."""
import logging

from odoo import Command
from odoo.exceptions import AccessError, UserError

from .business_case import BusinessTransactionCase

_logger = logging.getLogger(__name__)
MODULE = "smart_construction_core."
CAP = MODULE + "group_sc_cap_"
DAILY = "sc.general.contract"
CHANGE = "sc.contract.change"


def assert_contract_duties(case):
    company = case.env["res.company"].create({"name": "Independent duties"})
    BusinessTransactionCase.register_business_company(company, tenant_key="duties-%s" % company.id)
    env = case.env(context=dict(case.env.context, allowed_company_ids=company.ids))
    policies = env["sc.approval.policy"]
    policies.search([
        ("target_model", "in", ["sc.business.role.change", DAILY, CHANGE]),
        ("company_id", "in", [False, company.id]),
    ]).action_archive()

    def user(name, extra=None):
        groups = env.ref("base.group_user")
        if extra:
            groups |= env.ref(CAP + extra)
        if extra == "finance_manager":
            groups |= env.ref(CAP + "contract_change_read")
        person = env["res.users"].with_context(no_reset_password=True).create({
            "login": "duties-" + name, "name": name, "company_id": company.id,
            "company_ids": [Command.set(company.ids)], "groups_id": [Command.set(groups.ids)],
        })
        return env(user=person.id, su=False)

    owner = user("admin", "business_config_admin")

    def grant(actor, group, amount=False):
        role = owner["sc.business.role"].create({
            "code": "duty_" + group, "name": group, "company_id": company.id,
            "initial_capability_group_ids": [Command.set(env.ref(CAP + group).ids)],
            "initial_user_ids": [Command.set([actor.uid])], "draft_amount_operating": amount,
        })
        case.assertTrue(actor.user.has_group(CAP + group))
        return role.assignment_ids.ensure_one()

    daily_menu = env.ref(MODULE + "menu_sc_p1_daily_contract")
    change_menu = env.ref(MODULE + "menu_sc_p1_contract_change")
    case.assertEqual(daily_menu.action.res_model, DAILY)
    case.assertEqual(change_menu.action.res_model, CHANGE)

    def check(actor, expected, writable):
        case.assertFalse(actor.su)
        visible = actor["ir.ui.menu"]._visible_menu_ids()
        for menu in (daily_menu, change_menu):
            model = menu.action.res_model
            groups = actor.user.sudo().groups_id
            case.assertEqual(bool(menu.groups_id & groups), model in expected, (actor.uid, model))
            case.assertEqual(menu.id in visible, model in expected, (actor.uid, model))
            case.assertEqual(menu.groups_id, menu.action.groups_id)
            if model in expected:
                case.assertTrue(menu.action.groups_id & groups)
                case.assertTrue(menu.parent_id.groups_id & groups)
                case.assertTrue(actor[model].check_access_rights("read"))
            for mode in ("create", "write"):
                case.assertEqual(actor[model].check_access_rights(mode, raise_exception=False),
                                 model in writable, (actor.uid, model, mode))

    operator = user("operator")
    grant(operator, "contract_user")
    check(operator, set(), set())
    approver = user("contract-manager")
    grant(approver, "contract_manager")
    check(approver, set(), set())
    reader = user("reader")
    grant(reader, "contract_read")
    for model in (DAILY, CHANGE):
        case.assertTrue(reader[model].check_access_rights("read"))
        for mode in ("write", "create", "unlink"):
            case.assertFalse(reader[model].check_access_rights(mode, raise_exception=False))
    for group, model in (("general_contract_read", DAILY), ("contract_change_read", CHANGE)):
        viewer = user(group)
        grant(viewer, group)
        check(viewer, {model}, set())
    initiator = user("initiator")
    grant(initiator, "business_initiator")
    check(initiator, {DAILY}, {DAILY})
    _logger.info("AUTH-NAV-01C independent viewers, business initiator and contract operator verified")

    daily = user("daily")
    grant(daily, "general_contract_user", amount=True)
    check(daily, {DAILY}, {DAILY})
    change = user("change")
    assignment = grant(change, "contract_change_user")
    check(change, {CHANGE}, {CHANGE})
    case.assertFalse(change.user.has_group(CAP + "contract_read"))
    case.assertFalse(change.user.has_group(CAP + "settlement_read"))
    case.assertNotIn("amount_delta", change[CHANGE].fields_get())
    case.assertFalse(change["construction.contract"].check_access_rights("write", raise_exception=False))
    partner = env["res.partner"].create({"name": "Contract counterparty"})
    project = env["project.project"].create({
        "name": "Duties project", "company_id": company.id, "user_id": change.uid,
        "operation_strategy": "direct",
    })
    base = env["construction.contract"].create({
        "subject": "Source", "type": "in", "project_id": project.id,
        "company_id": company.id, "partner_id": partner.id,
    })
    values = {"contract_name": "Daily purchase", "contract_direction": "expense",
              "company_id": company.id, "partner_id": partner.id, "amount_total": 100,
              "currency_id": company.currency_id.id}
    amendment = {"contract_id": base.id, "subject": "Scope", "change_type": "scope"}
    for model, data in ((DAILY, values), (CHANGE, amendment)):
        with case.assertRaises(AccessError), env.cr.savepoint():
            operator[model].create(data.copy())
    document = daily[DAILY].create(values.copy())
    edit = change[CHANGE].create(amendment.copy())
    document.write({"contract_name": "Updated"})
    edit.write({"subject": "Updated"})
    for record, action in ((document, "action_confirm"), (edit, "action_submit")):
        with case.assertRaises(AccessError), env.cr.savepoint():
            getattr(record.with_env(operator), action)()
        with case.assertRaises(UserError), env.cr.savepoint():
            record.with_context(allow_transition=True).write({"state": "cancel" if record == document else "effective"})
    for action in ("action_cancel", "action_signed"):
        with case.assertRaises(AccessError):
            getattr(document, action)()
    document.action_confirm()
    edit.action_submit()
    case.assertEqual(document.state, "confirmed")
    case.assertEqual(edit.state, "effective")
    case.assertFalse(document.review_ids or edit.review_ids)
    with case.assertRaises(AccessError):
        edit.action_create_settlement_adjustment()
    _logger.info("AUTH-NAV-01C no policy direct effect, action boundaries and amount separation verified")

    manager = user("daily-manager")
    grant(manager, "general_contract_manager")
    check(manager, {DAILY}, {DAILY})
    document.with_env(manager).action_signed()
    case.assertEqual(document.state, "signed")
    for model, data, state in ((DAILY, values, "signed"), (CHANGE, amendment, "effective")):
        actor = daily if model == DAILY else change
        with case.assertRaises(AccessError), env.cr.savepoint():
            actor[model].with_context(default_state=state).create(data.copy())

    other = case.env.company
    outside = case.env[DAILY].create(dict(values, company_id=other.id))
    foreign_project = case.env["project.project"].create({"name": "Outside", "company_id": other.id})
    foreign_contract = case.env["construction.contract"].create({
        "subject": "Outside", "type": "in", "project_id": foreign_project.id,
        "company_id": other.id, "partner_id": partner.id,
    })
    foreign_change = case.env[CHANGE].create(dict(amendment, contract_id=foreign_contract.id))
    for foreign, actor in ((outside, daily), (foreign_change, change)):
        case.assertFalse(actor[foreign._name].search([("id", "=", foreign.id)]))
        with case.assertRaises(AccessError), env.cr.savepoint():
            foreign.with_env(actor).write({"active": False} if foreign._name == DAILY else {"subject": "Denied"})
    _logger.info("AUTH-NAV-01C signing, state protection and cross-company denials verified")

    for model in (DAILY, CHANGE):
        policies.create({
            "name": "Rule " + model, "code": "duties_" + model.replace(".", "_"),
            "target_model": model, "company_id": company.id, "approval_required": True, "mode": "single",
            "step_ids": [Command.create({"name": "Controller", "sequence": 1,
                                         "approval_scope_key": "finance_manager"})],
        })
    reviewer = user("controller", "finance_manager")
    pending = daily[DAILY].create(values.copy())
    revision = change[CHANGE].create(amendment.copy())
    pending.action_confirm()
    revision.action_submit()
    for record, state in ((pending, "draft"), (revision, "submitted")):
        case.assertEqual(record.state, state)
        case.assertIn(record.validation_status, ("waiting", "pending"))
        case.assertFalse(record.can_review)
        case.assertTrue(record.with_env(reviewer).can_review)
    with case.assertRaises(AccessError):
        revision.action_effective()
    pending.with_env(reviewer).validate_tier()
    revision.with_env(reviewer).action_effective()
    case.assertEqual(pending.state, "confirmed")
    case.assertEqual(revision.state, "effective")
    _logger.info("AUTH-NAV-01C configured approval and independent reviewer verified")

    assignment.action_revoke()
    case.assertEqual(assignment.state, "revoked")
    check(change, set(), set())
    with case.assertRaises(AccessError), env.cr.savepoint():
        revision.write({"subject": "Revoked"})
    _logger.info("AUTH-NAV-01C same-session revocation verified")
