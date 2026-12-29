# -*- coding: utf-8 -*-
"""Grant group-level demo seats access to the second operating company."""

from odoo import api
from odoo.exceptions import AccessError, UserError

from ..registry import SeedStep, register
from ...hooks import DEMO_COMPANY_SECOND_MEMBER_LOGINS
from ...tools.scenario_loader import _demo_project_members


def _activate_payment_role(env, principal, company):
    """Configuration administrators need a published business role for business rows."""
    admin = env.ref("smart_construction_demo.user_sc_business_config_demo")
    if not admin.active or admin == principal or admin.id == 1:
        raise UserError("Demo requires a separate active business configuration administrator.")
    acting = api.Environment(env.cr, admin.id, dict(env.context, allowed_company_ids=company.ids), su=False)
    role = acting["sc.business.role"].search([
        ("company_id", "=", company.id), ("code", "=", "finance_user"),
        ("source_kind", "=", "product_default"), ("state", "=", "enabled"),
    ])
    if len(role) != 1:
        raise UserError("Demo requires the enabled company finance operator role.")
    Assignment = acting["sc.user.role.assignment"]
    assignment = Assignment.search([("role_id", "=", role.id), ("user_id", "=", principal.id)])
    if not assignment:
        assignment = Assignment.create({
            "role_id": role.id, "user_id": principal.id, "note": "演示付款申请与所属项目读取",
        })
    assignment.ensure_one()
    if assignment.state == "draft":
        assignment.action_activate()
        assignment.invalidate_recordset()
    if assignment.state != "active":
        raise UserError("Demo payment role is not active: %s" % assignment.state)


def _sample_read(acting, row, *, secondary):
    try:
        visible = acting[row._name].search_count([("id", "=", row.id)])
    except AccessError as exc:
        # A single-company subscription rejects the secondary context before
        # any record rule runs. Preserve the exact refusal in the receipt.
        if (secondary and str(exc) == "PLATFORM_COMPANY_NOT_AUTHORIZED"
                and acting.company.id not in acting.user._sc_authorized_company_ids()):
            return "platform_denied"
        raise
    return "visible" if visible else "not_visible"


def payment_visibility(env, payment):
    """Read both rows in each actual company context, including the negative case."""
    main = env.ref("base.main_company")
    other = env.ref("smart_construction_demo.demo_company_second")
    if payment.company_id != main or payment.project_id.company_id != main or main == other:
        raise UserError("Incorrect demo payment company or project.")
    result = {}
    for login, seat in (("wutao", "user_wutao_full_product"), ("demo_full", "user_demo_full")):
        user = env.ref("smart_construction_demo." + seat)
        if user.login != login or not user.active or user.share or not (main | other) <= user.company_ids:
            raise UserError("Demo payment principal missing company membership: " + login)
        result[login] = {}
        for label, company in (("main", main), ("second", other)):
            acting = api.Environment(env.cr, user.id, dict(env.context, allowed_company_ids=company.ids), su=False)
            result[login][label] = {
                row._name: _sample_read(acting, row, secondary=company == other)
                for row in (payment, payment.project_id)
            }
    return result


def _prepare_payment_access(env):
    payment = env.ref("smart_construction_demo.sc_demo_payment_request_069_pay")
    principal = env.ref("smart_construction_demo.user_wutao_full_product")
    _demo_project_members(env, payment.project_id, ("smart_construction_demo.user_wutao_full_product",))
    _activate_payment_role(env, principal, payment.company_id)
    visibility = payment_visibility(env, payment)
    print("[demo.payment_scope] S69", visibility)
    for login, companies in visibility.items():
        if (any(value != "visible" for value in companies["main"].values())
                or any(value not in ("not_visible", "platform_denied") for value in companies["second"].values())):
            raise UserError("Demo payment or project visibility mismatch: " + login)


def _run(env):
    from odoo.addons.smart_core.security import data_space_provisioning as provisioning

    company = env.ref("smart_construction_demo.demo_company_second")
    Users = env["res.users"].sudo().with_context(active_test=False)
    missing = []
    for login in DEMO_COMPANY_SECOND_MEMBER_LOGINS:
        user = Users.search([("login", "=", login)], limit=1)
        if not user or not user.active or user.share:
            missing.append(login)
            continue
        if company.id not in user.company_ids.ids:
            user.write({"company_ids": [(4, company.id)]})
    if missing:
        raise UserError(
            "DEMO_COMPANY_SECOND_MEMBERS_MISSING:" + ",".join(missing)
        )
    # Adding company access enlarges the operator set of the second data space;
    # enroll those identities before the rest of the demo seed relies on them.
    provisioning.enroll_data_space_identities(env, purpose="demo")
    _prepare_payment_access(env)
    return company


register(
    SeedStep(
        name="demo_company_membership",
        description=(
            "Give group-level demo seats access to the second operating company "
            "and enroll them into the demo data space."
        ),
        run=_run,
    )
)
