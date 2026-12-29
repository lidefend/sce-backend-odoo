"""Installed P1 contract duty checks, rolled back by the product fact carrier."""
import json
import logging

from odoo import Command
from odoo.exceptions import AccessError, UserError

from .business_case import BusinessTransactionCase

_logger = logging.getLogger(__name__)
MODULE = "smart_construction_core."
CAP = MODULE + "group_sc_cap_"
DAILY = "sc.general.contract"
CHANGE = "sc.contract.change"
VARIATION = "sc.site.variation"
ROLE_CHANGE = "sc.business.role.change"


def assert_contract_duties(case):
    company = case.env["res.company"].create({"name": "Independent duties"})
    BusinessTransactionCase.register_business_company(company, tenant_key="duties-%s" % company.id)
    env = case.env(context=dict(case.env.context, allowed_company_ids=company.ids))
    from ..models.support.state_machine import ScStateMachine
    case.assertEqual(env[DAILY]._fields["state"].selection, ScStateMachine.selection(DAILY))
    routed = {name for name, model in env.registry.models.items()
              if not model._abstract and not model._transient
              and getattr(model._fields.get("review_ids"), "comodel_name", None) == "tier.review"
              and "validation_status" in model._fields}
    case.assertTrue({DAILY, CHANGE, VARIATION, ROLE_CHANGE, "payment.request"} <= routed)
    for model in sorted(routed):
        case.assertTrue(callable(env[model]._sc_selection_display_values), model)
        if "construction.contract" in env[model]._inherits:
            case.assertEqual(env[model]._inherits["construction.contract"], "contract_id")
        else:
            case.assertIn(env[model]._state_field, env[model]._fields, model)
    delegated = {model for model in routed if "construction.contract" in env[model]._inherits}
    _logger.info("APPROVAL-WORKSPACE-01 installed selection projection on %s tier models and %s delegated contracts",
                 len(routed - delegated), len(delegated))
    policies = env["sc.approval.policy"]
    policies.search([
        ("target_model", "in", [ROLE_CHANGE, DAILY, CHANGE, VARIATION]),
        ("company_id", "in", [False, company.id]),
    ]).action_archive()

    def user(name, extra=None, *additional):
        groups = env.ref("base.group_user")
        if extra:
            groups |= env.ref(CAP + extra)
        for group in additional:
            groups |= env.ref(CAP + group)
        if extra == "finance_manager":
            groups |= env.ref(CAP + "contract_change_read")
        if extra == "executive_approver":
            groups |= env.ref(CAP + "general_contract_read")
        person = env["res.users"].with_context(no_reset_password=True).create({
            "login": "duties-" + name, "name": name, "company_id": company.id,
            "company_ids": [Command.set(company.ids)], "groups_id": [Command.set(groups.ids)],
        })
        return env(user=person.id, su=False)

    owner = user("admin", "business_config_admin")

    def grant(actor, group, amount=False, strategy="all"):
        role = owner["sc.business.role"].create({
            "code": f"duty_{group}_{actor.uid}", "name": f"{group} {actor.uid}",
            "draft_operation_strategy_scope": strategy, "company_id": company.id,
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
    _assert_contract_state_label(case, document, "已确认")
    direct_contract = daily[DAILY].create(values.copy())
    direct_contract.action_confirm()
    case.assertFalse(edit._sc_approval_state_label())
    with case.assertRaises(AccessError):
        edit.action_create_settlement_adjustment()
    _logger.info("AUTH-NAV-01C no policy direct effect, action boundaries and amount separation verified")

    manager = user("daily-manager")
    grant(manager, "general_contract_manager")
    check(manager, {DAILY}, {DAILY})
    document.with_env(manager).action_signed()
    case.assertEqual(document.state, "signed")
    case.assertFalse(document._sc_approval_state_label())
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

    _assert_management_scope(case, env, user, grant, values)

    def require_approval(model, scope="finance_manager"):
        steps = [Command.create({"name": scope, "sequence": 1, "approval_scope_key": scope})]
        if model == DAILY:
            steps.append(Command.create({"name": "Executive", "sequence": 2, "approval_scope_key": "executive"}))
        policies.create({
            "name": "Rule " + model, "code": "duties_" + model.replace(".", "_"),
            "target_model": model, "company_id": company.id, "approval_required": True,
            "mode": "linear" if model == DAILY else "single", "step_ids": steps,
        })

    for model in (DAILY, CHANGE, VARIATION):
        require_approval(model)
    reviewer = user("controller", "finance_manager")
    executive = user("director", "executive_approver")
    config_reviewer = user("config-reviewer", "configuration_approver")
    pending = daily[DAILY].create(values.copy())
    revision = change[CHANGE].create(amendment.copy())
    pending.action_confirm()
    revision.action_submit()
    for record, state in ((pending, "under_review"), (revision, "submitted")):
        case.assertEqual(record.state, state)
        case.assertIn(record.validation_status, ("waiting", "pending"))
        case.assertFalse(record.can_review)
        case.assertTrue(record.with_env(reviewer).can_review)
    _decide_from_work_item(case, reviewer, revision, "validate_tier")
    rejected = change[CHANGE].create(dict(amendment, subject="Reject from work item"))
    rejected.action_submit()
    _decide_from_work_item(case, reviewer, rejected, "reject_tier")
    case.assertFalse(pending.with_env(executive).can_review)
    case.assertFalse(pending.sc_approval_form_editable)
    _assert_contract_state_label(case, pending, "审批中")
    with case.assertRaises(UserError):
        pending.action_confirm()
    with case.assertRaises(UserError):
        pending.restart_validation()
    case.assertTrue(pending.review_ids)
    # Replay only the legacy persisted state in the rolled-back installation test.
    from pathlib import Path
    from runpy import run_path
    migration = Path(__file__).resolve().parents[1] / "migrations" / "17.0.0.203" / "pre-migrate.py"
    migrate = run_path(str(migration))["migrate"]
    untouched = daily[DAILY].create(values.copy())
    reviews = pending.review_ids.ids
    env.flush_all()
    env.cr.execute("UPDATE sc_general_contract SET state = 'draft' WHERE id = %s", (pending.id,))
    migrate(env.cr, "17.0.0.202")
    migrate(env.cr, "17.0.0.202")
    case.assertEqual(env.cr.rowcount, 0)
    (pending | untouched).invalidate_recordset()
    case.assertEqual(pending.state, "under_review")
    case.assertEqual(untouched.state, "draft")
    case.assertEqual(pending.review_ids.ids, reviews)
    _decide_from_work_item(case, reviewer, pending, "reject_tier", reason="补充付款依据", excluded=config_reviewer)
    case.assertEqual(pending.state, "draft")
    old_step = pending.review_ids.filtered(lambda row: row.status == "rejected").id
    pending.action_confirm()
    case.assertEqual(pending.state, "under_review")
    case.assertNotIn(old_step, pending.review_ids.ids)
    _assert_resubmitted_approval(case, daily, reviewer, pending, old_step)
    case.assertFalse(pending.with_env(executive).can_review)
    _decide_from_work_item(case, reviewer, pending, "validate_tier", reason="付款依据已核对", partial=True)
    case.assertTrue(pending.with_env(executive).can_review)
    _decide_from_work_item(case, executive, pending, "validate_tier", previous="付款依据已核对")
    _assert_contract_state_label(case, pending, "审批通过")
    # Both rows carry the same raw key and the same company now requires reviews.
    from odoo.addons.smart_core.core.field_presentation_usage import selection_display_values
    pair = direct_contract | pending
    case.assertEqual(pair.mapped("state"), ["confirmed", "confirmed"])
    projected = selection_display_values(daily[DAILY], pair.read(["state"]))
    case.assertEqual(projected[direct_contract.id]["state"]["label"], "已确认")
    case.assertEqual(projected[pending.id]["state"]["label"], "审批通过")
    _assert_contract_state_label(case, direct_contract, "已确认")
    _logger.info("APPROVAL-WORKSPACE-01 two distinct reviewers, final decision and direct confirmation display separately")
    _logger.info("AUTH-NAV-01C configured approval and independent reviewer verified")

    _measure_approval_queue(case, daily, reviewer, values)
    with env.cr.savepoint() as fixture:
        policy = policies.search([("code", "=", "duties_sc_general_contract"), ("company_id", "=", company.id)])
        policy.ensure_one().write({"mode": "single", "step_ids": [Command.create({
            "name": "Second finance review", "sequence": 3, "approval_scope_key": "finance_manager",
        })]})
        sample = daily[DAILY].create(dict(values, contract_name="Parallel eligibility"))
        sample.action_confirm()
        steps = sample.review_ids.sorted("sequence")
        case.assertEqual(len(steps), 3)
        case.assertEqual(steps.filtered(lambda step: reviewer.uid in step.reviewer_ids.ids).ids,
                         [steps[0].id, steps[2].id])
        case.assertEqual(set(sample.with_env(reviewer)._get_sequences_to_approve(reviewer.user)), {1, 3})
        for method in ("validate_tier", "reject_tier"):
            for reason in (None, "仅本步意见"):
                with env.cr.savepoint() as attempt:
                    _decide_from_work_item(case, reviewer, sample, method, reason=reason,
                                           partial=method == "validate_tier", parallel=steps)
                    attempt.rollback()
        _logger.info("APPROVAL-WORKSPACE-01 parallel steps 1 and 3, four single-step decisions and replay verified")
        fixture.rollback()
    assignment.action_revoke()
    case.assertEqual(assignment.state, "revoked")
    check(change, set(), set())
    with case.assertRaises(AccessError), env.cr.savepoint():
        revision.write({"subject": "Revoked"})
    _logger.info("AUTH-NAV-01C same-session revocation verified")

    require_approval(ROLE_CHANGE, "business_admin")
    _assert_role_grants(case, owner, config_reviewer, reviewer, user)
    _assert_signature_scopes(case, env, user)


def _measure_approval_queue(case, daily, actor, values):
    """Measure the actual projection including record rules, across the 128-step cursor."""
    from time import perf_counter
    from ..services.review_work_item_service import CurrentWorkItemService

    with daily.cr.savepoint() as fixture:
        records = daily[DAILY].create([dict(values, contract_name=f"Queue {n}") for n in range(130)])
        records.action_confirm()
        case.assertEqual(len(records.review_ids), 260)
        # Separate participants in the same company exercise the archive prefilter.
        audit = daily["sc.audit.log"].sudo()
        template = audit.search([("event_code", "=", audit._review_archive_code),
                                 ("company_id", "=", daily.company.id)], limit=1)
        case.assertTrue(template)
        rows = json.loads(template.before_json)
        for row in rows:
            row["done_by"] = False
            row["requested_by"] = daily.uid
        audit.create([{"model": DAILY, "res_id": records[n % len(records)].id,
                       "company_id": daily.company.id, "actor_uid": daily.uid,
                       "before_json": json.dumps(rows), "event_code": audit._review_archive_code}
                      for n in range(1000)])
        for name, query in (("count", {"count_only": True}), ("todo", {}),
                            ("history", {"section": "completed"})):
            actor.invalidate_all()
            start = perf_counter()
            before = actor.cr.sql_log_count
            result = CurrentWorkItemService(actor, params={"product_workspace": "approvals", **query}).build()
            _logger.info("APPROVAL_SCALE %s total=%d sql=%d ms=%.1f", name, result["total"],
                         actor.cr.sql_log_count - before, (perf_counter() - start) * 1000)
            if name == "history":
                case.assertGreater(result["total"], 0)
                case.assertLess(result["total"], 130)
            else:
                case.assertEqual(result["total"], 130)
            if name == "todo":
                case.assertEqual(len(result["sections"][0]["items"]), 25)
        fixture.rollback()


def _assert_role_grants(case, owner, reviewer, finance, user):
    capability = CAP + "purchase_read"
    for method in ("validate_tier", "reject_tier"):
        person = user("beneficiary-" + method)
        role = owner["sc.business.role"].create({
            "name": "Purchase viewer " + method, "company_id": owner.company.id,
            "draft_company_scope_mode": "role_company", "draft_operation_strategy_scope": "joint",
            "initial_capability_group_ids": [Command.set(owner.ref(capability).ids)],
            "initial_user_ids": [Command.set([person.uid])],
        })
        action = role.action_open_role_changes()
        case.assertEqual(action["res_model"], ROLE_CHANGE)
        batch = owner[ROLE_CHANGE].browse(action["res_id"])
        case.assertEqual(batch.state, "preview")
        case.assertIn(person.user.name, batch.impact_text)
        case.assertEqual(role.assignment_ids.state, "draft")
        case.assertFalse(person.user.has_group(capability))
        approved = method == "validate_tier"
        _decide_from_work_item(case, reviewer, batch, method, reason="仅限联营采购查看" if approved else None,
                               excluded=finance)
        case.assertEqual(role.assignment_ids.state, "active" if approved else "draft")
        case.assertEqual(person.user.has_group(capability), approved)
        if approved:
            revoke = role.assignment_ids.action_revoke()
            revocation = owner[ROLE_CHANGE].browse(revoke["res_id"])
            case.assertEqual(revocation.operation, "revoke")
            _decide_from_work_item(case, reviewer, revocation, "reject_tier", excluded=finance)
            case.assertEqual(role.assignment_ids.state, "active")
            case.assertTrue(person.user.has_group(capability))
        else:
            with case.assertRaises(UserError), owner.cr.savepoint():
                batch.action_execute()
            case.assertFalse(person.user.has_group(capability))
    _logger.info("APPROVAL-WORKSPACE-01 separate configuration reviewer, grant and revoke rejection preserve access")


def _assert_signature_scopes(case, env, user):
    from ..services.review_work_item_service import CurrentWorkItemService

    writer = user("signature-writer", "site_variation_user", "subcontract_variation_user")
    readers = {
        "general": user("site-review", "finance_manager", "site_variation_read"),
        "subcontract": user("sub-review", "finance_manager", "subcontract_variation_read"),
    }
    project = env["project.project"].create({
        "name": "Signature project", "company_id": env.company.id, "operation_strategy": "direct",
    })
    for method in ("validate_tier", "reject_tier"):
        documents = {}
        for scope in readers:
            document = writer[VARIATION].create({
                "project_id": project.id, "subject": scope + " " + method, "variation_scope": scope,
                "cause": "调整基础尺寸", "quantity_impact": "混凝土增加 6 立方米",
            })
            document.action_submit()
            case.assertEqual(document.state, "submitted")
            documents[scope] = document
        # Both scopes are pending under the same policy and project at the same time.
        for scope, reader in readers.items():
            params = {"product_workspace": "approvals"}
            queue = CurrentWorkItemService(reader, params=params).build()
            count = CurrentWorkItemService(reader, params={**params, "count_only": True}).build()
            case.assertEqual(count["total"], 1)
            case.assertEqual(queue["total"], 1)
            item, = next(section["items"] for section in queue["sections"] if section["key"] == "todo")
            case.assertEqual(item["target"]["record_id"], documents[scope].id)
        for scope, reader in readers.items():
            document = documents[scope]
            approved = method == "validate_tier"
            _decide_from_work_item(case, reader, document, method, reason="工程量已核实" if approved else None)
            case.assertEqual(document.sc_change_effective_by.id, reader.uid if approved else False)
    _logger.info("APPROVAL-WORKSPACE-01 isolated general and subcontract signature queues and decisions verified")


def _assert_management_scope(case, env, user, grant, values):
    def make_document(strategy):
        project = env["project.project"].create({
            "name": "Management " + strategy, "company_id": env.company.id, "operation_strategy": strategy,
        })
        document = env[DAILY].create(dict(values, project_id=project.id))
        case.assertEqual(document.project_id.operation_strategy, strategy)
        return document

    direct_manager = user("direct-manager")
    joint_handler = user("joint-handler")
    grant(direct_manager, "general_contract_manager", strategy="direct")
    grant(joint_handler, "general_contract_user", strategy="joint")

    def verify(actor, *, management, handling):
        for action, state in (("action_signed", "signed"), ("action_cancel", "cancel")):
            direct = make_document("direct").with_env(actor)
            joint = make_document("joint").with_env(actor)
            if management:
                getattr(direct, action)()
                case.assertEqual(direct.state, state)
            else:
                with case.assertRaises(AccessError), env.cr.savepoint():
                    getattr(direct, action)()
            if handling:
                joint.write({"note": "Joint processing"})
                joint.action_confirm()
                case.assertEqual(joint.state, "confirmed")
            if management and handling:
                # Both former predicates succeed, through different assignments.
                case.assertTrue(actor.user.has_group(CAP + "general_contract_manager"))
                joint.check_access_rights("write")
                joint.check_access_rule("write")
                another = make_document("direct").with_env(actor)
                with case.assertRaisesRegex(AccessError, "授权范围"):
                    getattr(another | joint, action)()
                case.assertEqual(another.state, "draft")
            with case.assertRaises(AccessError), env.cr.savepoint():
                getattr(joint, action)()
            case.assertEqual(joint.sudo().state, "confirmed" if handling else "draft")

    verify(direct_manager, management=True, handling=False)
    verify(joint_handler, management=False, handling=True)
    assignment = grant(direct_manager, "general_contract_user", strategy="joint")
    verify(direct_manager, management=True, handling=True)
    assignment.action_revoke()
    verify(direct_manager, management=True, handling=False)
    _logger.info("AUTH-NAV-01C R1 direct management + joint operation: both old predicates true, joint sign/cancel and mixed batches denied")


def _decide_from_work_item(case, actor, record, method, *, reason=None, partial=False, previous=None, excluded=None, parallel=None):
    from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES
    from odoo.addons.smart_core.handlers.execute_button import ExecuteButtonHandler
    from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
    from ..services.review_work_item_service import CurrentWorkItemService

    def items():
        workspace = CurrentWorkItemService(actor).build()
        todo = next(section for section in workspace["sections"] if section["key"] == "todo")
        return [row for row in todo["items"] if row["key"] == f"{record._name}:{record.id}"]

    case.assertFalse(actor.su)
    case.assertFalse(actor[record._name].check_access_rights("write", raise_exception=False))
    item, = items()
    target = item["target"]
    case.assertFalse(target.get("route"))
    origin = target["work_item_origin"]
    case.assertEqual(origin["source"], "tier.review")
    case.assertIn(origin["id"], record.review_ids.ids)

    def pending_approvals():
        params = {"product_workspace": "approvals", "focus_step": origin["id"]}
        workspace = CurrentWorkItemService(actor, params=params).build()
        count = CurrentWorkItemService(actor, params={**params, "count_only": True}).build()
        case.assertEqual(workspace["total"], count["total"])
        todo = next(section for section in workspace["sections"] if section["key"] == "todo")
        return [row for row in todo["items"] if row["target"]["work_item_origin"] == origin]

    approval, = pending_approvals()
    if previous:
        case.assertEqual(approval["steps"][0]["comment"], previous)
        case.assertEqual(approval["steps"][0]["status"], "approved")
        case.assertFalse(approval["steps"][1]["comment"])
    case.assertEqual(approval["target"], target)
    case.assertEqual({row["method"] for row in approval["decisions"]}, {"validate_tier", "reject_tier"})
    case.assertIn(origin["id"], [row["id"] for row in approval["steps"] if row["label"] == "待我审批"])
    facts = {fact["key"]: fact.get("value") for fact in approval["facts"]}
    if record._name == DAILY:
        case.assertIn("contract_name", facts)
    elif record._name == VARIATION:
        selection = actor[VARIATION].fields_get(["variation_scope"])["variation_scope"]["selection"]
        case.assertEqual(approval["business_type"], dict(selection)[record.variation_scope])
        case.assertEqual(facts["subject"], record.subject)
        case.assertEqual(approval["project"], record.project_id.display_name)
        for key in ("cause", "quantity_impact"):
            if record[key]:
                case.assertEqual(facts[key], record[key])
        if not actor[VARIATION].fields_get(["estimated_amount_delta"]):
            case.assertNotIn("estimated_amount_delta", facts)
    elif record._name == ROLE_CHANGE:
        selection = actor[ROLE_CHANGE].fields_get(["operation"])["operation"]["selection"]
        case.assertEqual(facts["operation"], dict(selection)[record.operation])
        case.assertEqual(facts["affected_count"], str(record.affected_count))
        case.assertEqual(facts["impact_text"], record.impact_text)
    request = {
        "op": "model", "model": target["model"], "record_id": target["record_id"],
        "view_type": "form", "render_profile": "readonly", "work_item_origin": origin,
        "delivery_profile": "full", "client_type": "web_pc", "accepted_contract_versions": ["2.7.x"],
        "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    }
    response = UiContractV2Handler(actor, su_env=case.env).handle(request)
    case.assertTrue(response.ok, response.to_legacy_dict())
    snapshot = response.data
    case.assertEqual(snapshot["pageInfo"]["model"], record._name)
    case.assertEqual(snapshot["dataContract"]["mainData"]["id"], record.id)
    from .test_approval_contract_closure import TestApprovalContractClosure

    decisions = {}
    for rule in snapshot["actionContract"]["actionRuleList"]:
        button = rule.get("button") or {}
        name = button.get("name")
        if button.get("type") == "object" and name in ("validate_tier", "reject_tier"):
            case.assertNotIn(name, decisions)
            case.assertIn(rule["intent"], ("execute", "execute_button"))
            case.assertEqual(rule["executionScope"], "record")
            case.assertTrue(all(rule.get(key) for key in ("sourceWidgetId", "actionId", "backendIdentity")))
            case.assertTrue(rule["allowed"] and rule["enabled"] and rule["entitlementEvaluated"], name)
            case.assertIs(rule["disabled"], False)
            case.assertIsNot(rule.get("businessAvailable"), False)
            status, = TestApprovalContractClosure._button_status(snapshot, rule)
            case.assertIs(status["visible"], True)
            case.assertIs(status["disabled"], False)
            decisions[name] = rule
    case.assertEqual(set(decisions), {"validate_tier", "reject_tier"})
    rule = decisions[method]
    payload = {
        "params": {"model": target["model"], "res_id": target["record_id"], "button": {
            "type": "object", "name": method, "action_id": rule["actionId"],
            "backend_identity": rule["backendIdentity"], "execution_scope": rule["executionScope"],
            "source_widget_id": rule["sourceWidgetId"], "source_channel": rule.get("sourceChannel"),
        }},
        "meta": {"work_item_origin": origin},
    }
    case.assertIs(rule["presentation"]["requires_reason"], False)
    case.assertTrue(rule["presentation"]["reason_input"]["label"])
    if reason:
        payload["params"]["action_params"] = {"reason": reason}
    case.assertFalse(ExecuteButtonHandler(record.env, payload=payload).handle().get("ok"))
    if excluded:
        other = CurrentWorkItemService(excluded, params={"product_workspace": "approvals"}).build()
        case.assertNotIn(approval["key"], [row["key"] for tab in other["sections"] for row in tab["items"]])
        case.assertFalse(ExecuteButtonHandler(excluded, payload=payload).handle().get("ok"))
    result = ExecuteButtonHandler(actor, payload=payload).handle()
    case.assertTrue(result.get("ok"), result)
    record.invalidate_recordset()
    approved = method == "validate_tier"
    step = record.review_ids.filtered(lambda row: row.id == origin["id"])
    case.assertEqual(step.comment or None, reason)
    case.assertEqual(step.done_by.id, actor.uid)
    if partial:
        case.assertIn(record.validation_status, ("waiting", "pending"))
        case.assertEqual(record.state, "under_review")
        case.assertEqual(step.status, "approved")
        case.assertFalse(record.review_ids.filtered(lambda row: row != step and row.comment))
    else:
        case.assertEqual(record.validation_status, "validated" if approved else "rejected")
    expected = {
        DAILY: "under_review" if partial else "confirmed" if approved else "draft",
        CHANGE: "effective" if approved else "rejected",
        VARIATION: "confirmed" if approved else "rejected",
        ROLE_CHANGE: "done" if approved else "preview",
    }[record._name]
    case.assertEqual(record.state, expected)
    if parallel is not None:
        case.assertEqual(step.id, parallel[2].id)
        case.assertEqual(step.status, "approved" if approved else "rejected")
        for other in parallel[:2]:
            case.assertFalse(other.done_by or other.comment)
            case.assertIn(other.status, ("pending", "waiting"))
    if parallel is not None and approved:
        remaining, = items()
        case.assertEqual(remaining["target"]["work_item_origin"]["id"], parallel[0].id)
    else:
        case.assertFalse(items())
    case.assertFalse(pending_approvals())
    case.assertFalse(ExecuteButtonHandler(actor, payload=payload).handle().get("ok"))
    history = CurrentWorkItemService(actor, params={
        "product_workspace": "approvals", "section": "completed", "result_step": origin["id"],
    }).build()
    rows = next(section["items"] for section in history["sections"] if section["key"] == "completed")
    completed, = [row for row in rows if row["key"] == approval["key"]]
    case.assertFalse(completed["decisions"] or completed["actions"])
    case.assertNotIn("work_item_origin", completed["target"])
    past, = [row for row in completed["steps"] if row["id"] == origin["id"]]
    case.assertEqual(past["comment"] or None, reason)
    case.assertEqual(past["done_by"], actor.uid)
    state = actor[record._name].fields_get(["state"])["state"]["selection"]
    business = dict(state)[expected]
    if approved and not partial and record._name in (DAILY, VARIATION):
        business = "审批通过"
    if record._name == ROLE_CHANGE and not approved:
        case.assertEqual(record.approval_progress_text, "已驳回")
        case.assertIn("原有权限保持不变", record.next_step_text)
        business = record.next_step_text
    case.assertEqual(completed["business_state"], business)
    case.assertEqual(history["outcome"], {
        "step_id": origin["id"],
        "decision": "已同意" if approved else "已驳回",
        "flow": "审批中" if partial else ("审批通过" if approved else "审批已驳回"),
        "business": business,
    })
    _logger.info("AUTH-NAV-01C R1 %s readonly todo %s -> %s, non-reviewer and replay denied",
                 record._name, method, record.state)


def _assert_contract_state_label(case, record, expected):
    """Exercise identical state codes through the list and hydrated form."""
    from odoo.addons.smart_core.core.field_presentation_usage import selection_display_values
    from odoo.addons.smart_core.handlers.ui_contract_v2 import UiContractV2Handler
    from odoo.addons.smart_core.core.contract_version_negotiation import WEB_CLIENT_CONTRACT_CAPABILITIES

    raw = record.read(["state"])
    labels = selection_display_values(record.env[record._name], raw)
    case.assertEqual(labels[record.id]["state"], {"value": record.state, "label": expected})
    response = UiContractV2Handler(record.env, su_env=case.env).handle({
        "op": "model", "model": record._name, "record_id": record.id, "view_type": "form",
        "render_profile": "edit", "delivery_profile": "full", "client_type": "web_pc",
        "accepted_contract_versions": ["2.7.x"],
        "client_contract_capabilities": list(WEB_CLIENT_CONTRACT_CAPABILITIES),
    })
    case.assertTrue(response.ok, response.to_legacy_dict())
    case.assertEqual(response.data["dataContract"]["mainData"]["state"], record.state)
    def state_labels(nodes):
        for node in nodes:
            for widget in node.get("widgetList", []):
                descriptor = widget.get("fieldDescriptor") or {}
                if descriptor.get("fieldCode") == "state" and descriptor.get("selection"):
                    yield dict(descriptor["selection"])[record.state]
            yield from state_labels(node.get("children", []))
    case.assertEqual(set(state_labels(response.data["layoutContract"]["containerTree"])), {expected})
    _logger.info("APPROVAL-WORKSPACE-01 native %s validation %s list and V2 %s",
                 record.state, record.validation_status, expected)


def _assert_resubmitted_approval(case, applicant, reviewer, record, old_step):
    from ..services.review_work_item_service import CurrentWorkItemService

    def history(actor, section):
        params = {"product_workspace": "approvals", "section": section}
        workspace = CurrentWorkItemService(actor, params=params).build()
        tab = next(row for row in workspace["sections"] if row["key"] == section)
        return [row for row in tab["items"] if row["target"]["model"] == record._name
                and row["target"]["record_id"] == record.id]

    initiated = history(applicant, "initiated")
    case.assertEqual(len(initiated), 2)
    case.assertEqual({row["steps"][0]["id"] for row in initiated}, {old_step, record.review_ids.sorted("sequence")[0].id})
    previous, = history(reviewer, "completed")
    case.assertIn(previous["key"], {row["key"] for row in initiated})
    case.assertEqual(previous["source_authority"], "sc.audit.log")
    case.assertEqual(previous["state"]["key"], "rejected")
    step, unused = previous["steps"]
    case.assertEqual(step["comment"], "补充付款依据")
    case.assertFalse(unused["done_by"] or unused["comment"])
    case.assertEqual((step["id"], step["done_by"], step["requested_by"]), (old_step, reviewer.uid, applicant.uid))
    for row in [*initiated, previous]:
        case.assertFalse(row["decisions"] or row["actions"] or row["target"].get("work_item_origin"))
    _logger.info("APPROVAL-WORKSPACE-01 rejected general contract archived and resubmitted, two distinct rounds verified")
