# -*- coding: utf-8 -*-
"""Grant group-level demo seats access to the second operating company."""

from odoo import api
from odoo.exceptions import UserError

from .step_90_verify_demo import _verify_full_product_principal
from ..registry import SeedStep, register
from ...hooks import DEMO_COMPANY_SECOND_MEMBER_LOGINS
from ...tools.scenario_loader import _demo_project_members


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

    # S69 already exists at this point. Check the declared access before expansion.
    payment = env.ref("smart_construction_demo.sc_demo_payment_request_069_pay")
    seat = "smart_construction_demo.user_wutao_full_product"
    principal = env.ref(seat)
    _demo_project_members(env, payment.project_id, (seat,))
    admin = env.ref("smart_construction_demo.user_sc_business_config_demo")
    if not admin.active or admin == principal or admin.id == 1:
        raise UserError("Demo requires a separate active business configuration administrator.")
    acting = api.Environment(env.cr, admin.id, dict(env.context, allowed_company_ids=payment.company_id.ids), su=False)
    role = acting["sc.business.role"].search([
        ("company_id", "=", payment.company_id.id), ("code", "=", "finance_user"),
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
    print("[demo.payment_scope] S69", _verify_full_product_principal(payment))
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
