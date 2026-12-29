"""Synthetic approvals for the disposable browser carrier only (odoo shell)."""
import json

from odoo import Command, fields
from odoo.addons.smart_construction_acceptance_fixture.tools import frontend_productization_fixture as fx


def run(env, stage):
    fx._guard_acceptance_scope(env)
    if env.cr.dbname != "sc_frontend_acceptance":
        raise RuntimeError("expected isolated acceptance database")
    company = fx._company(env, "A")
    env = env(context=dict(env.context, allowed_company_ids=company.ids, lang="zh_CN"))
    prefix = "smart_construction_core.group_sc_cap_"

    def bind(name, obj):
        fx._bind_xmlid(env, "fe_review_" + name, obj.ensure_one())
        return obj

    def get(name):
        obj = env.ref(fx.MODULE + ".fe_review_" + name)
        if obj.company_id != company:
            raise RuntimeError("fixture company changed")
        return obj

    def step(obj):
        return obj.review_ids.sorted("sequence").ids

    if stage == "enable":
        setting = get("setting").set_enabled(True)
        return {"enabled": setting.enabled}
    if stage == "resubmit":
        contract = get("contract").with_user(get("author"))
        assert contract.validation_status == "rejected"
        assert contract.state == "draft"
        contract.action_confirm()
        assert contract.state == "under_review"
        return {"steps": step(contract)}
    if stage == "revoke":
        assert env.ref(prefix + "purchase_read") in get("granted").groups_id
        assert env.ref(prefix + "purchase_read") not in get("denied").groups_id
        action = get("grant").with_user(get("admin")).assignment_ids.action_revoke()
        record = bind("revocation", env["sc.business.role.change"].browse(action["res_id"]))
        return {"steps": step(record), "id": record.id}
    if stage == "readback":
        assert get("contract").state == "confirmed"
        assert get("grant").assignment_ids.state == "active"
        assert env.ref(prefix + "purchase_read") in get("granted").groups_id
        assert env.ref(prefix + "purchase_read") not in get("denied").groups_id
        assert get("revocation").validation_status == "rejected"
        assert get("payment0").state == "approved" and not get("payment0").is_fully_paid
        assert get("payment0").document_status_display == "审批通过"
        assert get("payment1").state == get("payment2").state == "rejected"
        assert not get("payment1").reject_reason
        assert get("payment2").reject_reason == "请补充发票"
        assert get("general").state == "confirmed" and get("subcontract").state == "rejected"
        # Remove the specific reader's access, then verify the history again in the browser.
        get("site").write({"groups_id": [Command.unlink(env.ref(prefix + "site_variation_read").id)]})
        site = get("site")
        assert env.ref(prefix + "site_variation_read") not in site.groups_id
        assert not env["sc.site.variation"].with_user(site).check_access_rights("read", raise_exception=False)
        return {"verified": True}
    if stage != "prepare":
        raise RuntimeError("unknown approval fixture operation")
    fx._ensure_multi_company_license(env, company)
    if not env["sc.edition.release.snapshot"].search_count([
        ("product_key", "=", "construction.standard"), ("state", "=", "released"),
        ("is_active", "=", True), ("active", "=", True),
    ]):
        raise RuntimeError("missing released navigation")
    fx._ensure_business_scenarios(env, company)
    scene = "business.v1:my_approval.workspace"
    setting = fx._upsert(env, "sc.scene.company.enablement", "fe_business_scene_%s_my_approval_workspace" % company.id,
               [("company_id", "=", company.id), ("scene_key", "=", scene)],
               dict(company_id=company.id, scene_key=scene, provenance=fx.MODULE))
    bind("setting", setting.set_enabled(False))
    assert not setting.enabled
    run_id = str(env["res.users"].with_context(active_test=False).search_count([]))
    data = {"actors": {}, "tasks": {}}

    def user(name, *groups, role=None):
        login = f"fixture_role_approval_{run_id}_{name}"
        data["actors"][name] = login
        access = ["smart_construction_core.group_sc_role_" + role] if role else []
        return bind(name, fx._user(env, login, "审批联验 " + name, company, company, access + [prefix + g for g in groups]))

    def task(name, record):
        record = bind("batch_" + name if record._name == "sc.business.role.change" else name, record.sudo())
        assert record.validation_status in ("pending", "waiting")
        # Derive the expected decision makers from the actual assigned reviews.
        eligible = [review._sc_current_eligible_reviewers().ids for review in record.review_ids.sorted("sequence")]
        reviewers = [[key for key in data["actors"] if get(key).id in ids] for ids in eligible]
        data["tasks"][name] = dict(model=record._name, id=record.id, steps=step(record), reviewers=reviewers)

    def policy(model, *scopes):
        rules = env["sc.approval.policy"]
        existing = rules.with_context(active_test=False).search([("company_id", "=", company.id),
                                                                ("target_model", "=", model)])
        values = dict(approval_required=True, active=True, mode="linear" if len(scopes) > 1 else "single",
                      step_ids=[Command.create(dict(name=scope, sequence=n, approval_scope_key=scope))
                                for n, scope in enumerate(scopes, 1)])
        if existing:
            if not existing.code.startswith("joint_review_"):
                raise RuntimeError("refuse to change unowned approval rule")
            steps = existing.step_ids.sorted("sequence")
            if steps.mapped("approval_scope_key") != list(scopes):
                # Only update this disposable case's own configuration between runs.
                assert len(steps) == len(scopes)
                for row, scope in zip(steps, scopes):
                    row.write({"name": scope, "approval_scope_key": scope})
            return
        rules.create(dict(values, name="审批联验 " + model, code="joint_review_" + model.replace(".", "_"),
                          target_model=model, company_id=company.id))

    author = user("author", "general_contract_user", "site_variation_user", "subcontract_variation_user")
    admin = user("admin", "business_config_admin")
    user("finance", "project_funding_read", role="finance_manager")
    user("director", role="executive")
    user("site", "site_variation_read", role="finance_manager")
    user("sub", "subcontract_variation_read", role="finance_manager")
    submitter = user("submit", "finance_user", "project_funding_read")
    policy("sc.general.contract", "finance_manager", "executive")
    policy("sc.site.variation", "finance_manager")
    policy("payment.request", "finance_manager")
    # Match FE-STD-02's enterprise choice, independent of the granting administrator.
    policy("sc.business.role.change", "finance_manager")
    supplier = env["res.partner"].create({"name": "审批联验供应商", "company_id": company.id})
    contract = env["sc.general.contract"].with_user(author).create(dict(
        contract_name="审批联验一般合同", contract_direction="expense", company_id=company.id,
        partner_id=supplier.id, amount_total=100, currency_id=company.currency_id.id))
    contract.action_confirm()
    assert contract.state == "under_review"
    task("contract", contract)
    env["ir.attachment"].create(dict(res_model=contract._name, res_id=contract.id,
                                     name="review.txt", raw=b"Joint review evidence", mimetype="text/plain"))
    project = env["project.project"].create(dict(name="审批联验 " + run_id, company_id=company.id,
                                                 funding_enabled=True, user_id=submitter.id, operation_strategy="direct"))
    project.message_subscribe(partner_ids=[submitter.partner_id.id])
    for scope in ("general", "subcontract"):
        variation = env["sc.site.variation"].with_user(author).create(dict(
            project_id=project.id, subject="审批联验 " + scope, variation_scope=scope,
            cause="调整基础尺寸", quantity_impact="增加混凝土"))
        variation.action_submit()
        task(scope, variation)
    basis = env["construction.contract"].create(dict(subject="审批联验付款依据", type="in", project_id=project.id,
                                                      partner_id=supplier.id, company_id=company.id))
    today = fields.Date.today()
    env["project.funding.baseline"].create(dict(project_id=project.id, total_amount=1000,
        period_start=today.replace(month=1, day=1), period_end=today.replace(month=12, day=31),
        line_ids=[Command.create(dict(name="审批联验预算", planned_amount=1000))])).action_activate()
    for n in range(3):
        pay = env["payment.request"].create(dict(name=f"审批联验付款 {run_id}-{n}", type="pay",
            project_id=project.id, partner_id=supplier.id, amount=100, state="draft"))
        env["payment.request.line"].create(dict(request_id=pay.id, legacy_line_id=f"JOINT-{pay.id}",
            legacy_parent_id=f"JOINT-P-{pay.id}", contract_id=basis.id, amount=100, current_pay_amount=100))
        pay.write({"contract_id": basis.id})
        if n == 0:
            pay.write(dict(payment_account_name=supplier.name, payment_bank_name="联验银行",
                           payment_account_no="SYNTHETIC-REVIEW-01"))
        pay.with_user(submitter).action_submit()
        task("payment" + str(n), pay)
    for name in ("granted", "denied"):
        person = user(name)
        role = env["sc.business.role"].with_user(admin).create(dict(name=f"联验采购查看 {run_id} {name}",
            company_id=company.id, draft_company_scope_mode="role_company", draft_operation_strategy_scope="joint",
            initial_capability_group_ids=[Command.set(env.ref(prefix + "purchase_read").ids)],
            initial_user_ids=[Command.set(person.ids)]))
        if name == "granted":
            bind("grant", role)
        action = role.action_open_role_changes()
        task(name, env["sc.business.role.change"].browse(action["res_id"]))
        assert not person.has_group(prefix + "purchase_read")
    return data


result = run(env, stage)
# Propagate the fixture transaction to the independent HTTP worker.
env.registry.clear_cache()
env.cr.commit()
env.registry.signal_changes()
print("APPROVAL_JOINT=" + json.dumps(result, ensure_ascii=True))
