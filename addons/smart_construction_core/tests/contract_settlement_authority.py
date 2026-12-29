"""Installed authority checks within the single product-fact transaction."""
import logging
from pathlib import Path
from runpy import run_path

from odoo import Command
from odoo.exceptions import AccessError, UserError

from .business_case import BusinessTransactionCase

_logger = logging.getLogger(__name__)
MODULE = "smart_construction_core."
CAP = MODULE + "group_sc_cap_"


def _assert_defaults(case, env, roles):
    managers = {"operation_manager", "contract_manager"}
    codes = managers | {"operation_user", "pm", "owner", "settlement_user"}
    env["sc.business.role"].import_product_default_roles(company_ids=env.company.ids, role_codes=sorted(codes))
    defaults = roles.search([("company_id", "=", env.company.id), ("code", "in", sorted(codes))])
    case.assertEqual(set(defaults.mapped("code")), codes)
    for role in defaults:
        version = role.current_version_id
        snapshot = version.sudo().authority_snapshot
        case.assertIn(CAP + "settlement_user", snapshot["capability_group_xmlids"])
        if role.code not in managers | {"settlement_user"}:
            continue
        role.action_new_version()
        draft = role.draft_version_id
        selected = set(draft.capability_group_line_ids.mapped("group_xmlid"))
        if role.code in managers:
            case.assertTrue({CAP + "contract_manager", CAP + "settlement_manager"} <= selected)
            case.assertNotIn(CAP + "settlement_user", selected)
            case.assertNotIn(CAP + "contract_user", selected)
        else:
            case.assertIn(CAP + "settlement_user", selected)
            case.assertNotIn(CAP + "contract_read", selected)
        case.assertEqual(roles.env["sc.business.role.change"]._capability_delta(
            snapshot, draft._resolve_authority()), ([], []))
        role.action_discard_draft()
        case.assertEqual(version, role.current_version_id)
    _logger.info("AUTH-NAV-01B default roles retained, editable roots and preview verified")


def _assert_access(case, actor, contract, settlement, approve=False):
    for model, writable in (
        ("construction.contract", contract), ("sc.settlement.order", settlement),
        ("sc.settlement.order.line", settlement), ("sc.settlement.adjustment", settlement),
    ):
        case.assertTrue(actor[model].check_access_rights("read"), model)
        for mode in ("write", "create"):
            case.assertEqual(actor[model].check_access_rights(mode, raise_exception=False), writable, model)
    for operation, allowed in (("submit", settlement), ("approve", approve)):
        if allowed:
            actor["sc.settlement.order"]._assert_lifecycle_role(operation)
        else:
            with case.assertRaises(AccessError):
                actor["sc.settlement.order"]._assert_lifecycle_role(operation)
    case.assertNotIn("received_amount", actor["construction.contract"].fields_get())


def assert_contract_settlement_authority(case):
    company = case.env["res.company"].create({"name": "Authority split"})
    BusinessTransactionCase.register_business_company(company, tenant_key="split-%s" % company.id)
    env = case.env(context=dict(case.env.context, allowed_company_ids=company.ids))
    env["sc.approval.policy"].create({
        "name": "Authority review", "code": "split_review",
        "target_model": "sc.business.role.change", "company_id": company.id, "approval_required": True,
        "mode": "single", "step_ids": [Command.create({
            "name": "Independent reviewer", "sequence": 1, "approval_scope_key": "finance_manager",
        })],
    })

    def principal(label, group=None):
        groups = env.ref("base.group_user")
        if group:
            groups |= env.ref(CAP + group)
        user = env["res.users"].with_context(no_reset_password=True).create({
            "login": "split-" + label, "name": label, "company_id": company.id,
            "company_ids": [Command.set(company.ids)], "groups_id": [Command.set(groups.ids)],
        })
        actor = env(user=user.id, su=False)
        case.assertFalse(actor.su)
        return actor

    owner = principal("config", "business_config_admin")
    reviewer = principal("reviewer", "finance_manager")
    roles = owner["sc.business.role"]
    _assert_defaults(case, env, roles)

    def create_role(code, group):
        return roles.create({
            "name": "Split " + code, "code": "split_" + code, "company_id": company.id,
            "initial_capability_group_ids": [Command.set(env.ref(CAP + group).ids)],
        })

    def approve(result):
        batch = reviewer[result["res_model"]].browse(result["res_id"])
        case.assertTrue(batch.can_review)
        batch.validate_tier()
        case.assertEqual(batch.validation_status, "validated")

    def grant(actor, role, group):
        action = role.action_assign_users()
        wizard = owner[action["res_model"]].with_context(action["context"]).create({
            "user_ids": [Command.set([actor.uid])],
        })
        result = wizard.action_confirm()
        case.assertFalse(actor.user.has_group(CAP + group))
        approve(result)
        case.assertTrue(actor.user.has_group(CAP + group))
        return owner["sc.user.role.assignment"].search([
            ("role_id", "=", role.id), ("user_id", "=", actor.uid),
        ]).ensure_one()

    actor = principal("operator")
    contract = create_role("contract", "contract_user")
    settlement = create_role("settlement", "settlement_user")
    first = grant(actor, contract, "contract_user")
    _assert_access(case, actor, True, False)
    second = grant(actor, settlement, "settlement_user")
    _assert_access(case, actor, True, True)
    approve(second.action_revoke())
    _assert_access(case, actor, True, False)
    approve(second.action_activate())
    approve(first.action_revoke())
    _assert_access(case, actor, False, True)
    for family in ("contract", "settlement"):
        manager = principal(family)
        group = family + "_manager"
        grant(manager, create_role(group, group), group)
        _assert_access(case, manager, family == "contract", family == "settlement", family == "settlement")
    _logger.info("AUTH-NAV-01B separate operation and approval, combined grants, warm revocations verified")

    approve(first.action_activate())
    approve(second.action_revoke())
    old = first.version_id
    frozen = old.sudo().authority_snapshot
    contract.action_new_version()
    contract.write({"draft_capability_group_line_ids": [Command.create({"group_xmlid": CAP + "settlement_user"})]})
    result = contract.action_review_draft()
    batch = owner[result["res_model"]].browse(result["res_id"])
    batch.action_preview()
    case.assertEqual(batch._capability_delta(frozen, contract.draft_version_id._resolve_authority()),
                     ([CAP + "settlement_user"], []))
    batch.action_execute()
    case.assertEqual(first.version_id, old)
    _assert_access(case, actor, True, False)
    approve(result)
    case.assertNotEqual(first.version_id, old)
    case.assertEqual(old.sudo().authority_snapshot, frozen)
    _assert_access(case, actor, True, True)
    _logger.info("AUTH-NAV-01B published snapshot immutable, explicit addition effective only after review")

    migration = Path(__file__).resolve().parents[1] / "migrations" / "17.0.0.202" / "pre-migrate.py"
    migrate = run_path(str(migration))["migrate"]
    env.flush_all()
    migrate(env.cr, "17.0.0.201")
    with env.cr.savepoint() as legacy:
        root = env.ref(CAP + "contract_user")
        target = env.ref(CAP + "settlement_user")
        root.write({"implied_ids": [Command.link(target.id)]})
        previous = create_role("legacy", "contract_user").current_version_id
        snapshot = previous.sudo().authority_snapshot
        env.flush_all()
        with case.assertRaisesRegex(UserError, "已有账号"):
            migrate(env.cr, "17.0.0.201")
        case.assertIn(target, root.implied_ids)
        root.write({"implied_ids": [Command.unlink(target.id)]})
        with case.assertRaises(UserError):
            previous._grant_roots()
        case.assertEqual(previous.sudo().authority_snapshot, snapshot)
        legacy.rollback()
    _logger.info("AUTH-NAV-01B old-edge upgrade guard and graph drift rejection verified")
    _assert_default_transition(case, env, roles, migrate)
    with env.cr.savepoint() as direct:
        _assert_without_policy(case, env, principal("direct"), contract)
        direct.rollback()


def _assert_default_transition(case, env, roles, migrate):
    role = roles.search([("company_id", "=", env.company.id), ("code", "=", "contract_manager")]).ensure_one()
    manager = env.ref(CAP + "contract_manager")
    approval = env.ref(CAP + "settlement_manager")
    identity = env.ref(MODULE + "group_sc_role_contract_admin")
    with env.cr.savepoint() as legacy:
        # Keep the same effective closure while moving the approval edge back
        # to the legacy parent. The frozen graph must still distinguish them.
        manager.write({"implied_ids": [Command.link(approval.id)]})
        identity.write({"implied_ids": [Command.unlink(approval.id)]})
        role.action_reset_product_default()
        original = role.current_version_id
        snapshot = original.sudo().authority_snapshot
        original._grant_roots()
        env.flush_all()
        with case.assertRaisesRegex(UserError, "已有账号"):
            migrate(env.cr, "17.0.0.201")
        identity.write({"implied_ids": [Command.link(approval.id)]})
        manager.write({"implied_ids": [Command.unlink(approval.id)]})
        with case.assertRaises(UserError):
            role.action_new_version()
        case.assertFalse(role.draft_version_id)
        case.assertEqual(role.current_version_id, original)
        case.assertFalse(role.assignment_ids)
        role.action_reset_product_default()
        case.assertNotEqual(role.current_version_id, original)
        role.current_version_id._grant_roots()
        case.assertEqual(original.sudo().authority_snapshot, snapshot)
        legacy.rollback()
    _logger.info("AUTH-NAV-01B old default rejected despite equal closure, explicit default reset verified")


def _assert_without_policy(case, env, actor, role):
    policies = env["sc.approval.policy"]
    for model in ("sc.business.role.change", "construction.contract", "sc.settlement.order"):
        policies.search([
            ("target_model", "=", model), ("company_id", "in", [False, env.company.id]),
        ]).action_archive()
        case.assertFalse(policies.get_active_policy(model))
    action = role.action_assign_users()
    result = role.env[action["res_model"]].with_context(action["context"]).create({
        "user_ids": [Command.set([actor.uid])],
    }).action_confirm()
    batch = role.env[result["res_model"]].browse(result["res_id"])
    case.assertEqual(batch.state, "done")
    case.assertFalse(batch.review_ids)
    _assert_access(case, actor, True, True)
    project = env["project.project"].create({
        "name": "Direct submission", "company_id": env.company.id,
        "user_id": actor.uid, "operation_strategy": "direct",
    })
    partner = env["res.partner"].create({"name": "Submission counterparty"})
    common = {
        "project_id": project.id, "partner_id": partner.id, "company_id": env.company.id,
        "currency_id": env.company.currency_id.id,
    }
    for direction in ("income", "expense"):
        model = actor.ref(MODULE + "action_construction_contract_" + direction).res_model
        contract = actor[model].create(dict(common, subject="Direct " + direction))
        contract.action_confirm()
        case.assertEqual(contract.read(["state"])[0]["state"], "confirmed")
        case.assertFalse(contract.contract_id.review_ids)
        case.assertEqual(contract.document_status, "已确认")
        display = contract._sc_selection_display_values({"state"})
        case.assertEqual(display[contract.id]["state"], {"value": "confirmed", "label": "已确认"})
        if direction == "expense":
            from pathlib import Path
            from runpy import run_path
            migration = Path(__file__).resolve().parents[1] / "migrations" / "17.0.0.203" / "post-migrate.py"
            migrate = run_path(str(migration))["migrate"]
            source = contract.contract_id.with_env(env)
            env.flush_all()
            env.cr.execute("UPDATE construction_contract SET expense_execution_status_display = %s WHERE id = %s",
                           ("审核通过", source.id))
            source.invalidate_recordset(["expense_execution_status_display"])
            migrate(env.cr, "17.0.0.202")
            case.assertEqual(source.expense_execution_status_display, "已确认")
            case.assertFalse(source.review_ids)
        if direction == "income":
            # Prepare a priced line without giving the operator amount permissions.
            base = contract.contract_id
            order = env["sc.settlement.order"].create(dict(
                common, name="Direct settlement", settlement_type="in",
                settlement_unit_id=partner.id, contract_id=base.id,
                line_ids=[Command.create({
                    "name": "Service", "contract_id": base.id, "qty": 1.0, "price_unit": 50.0,
                })],
            )).with_env(actor)
            order.action_submit()
            case.assertEqual(order.read(["state"])[0]["state"], "approve")
            case.assertEqual(order._sc_approval_state_label(), "已确认")
            case.assertFalse(order.review_ids)
    _logger.info("AUTH-NAV-01B no policy: grant, income/expense contracts and income settlement effective without reviews")
